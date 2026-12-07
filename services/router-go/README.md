# AetherStack Native Non-GIL Disaggregated Prefill-Decode & Prefix-Aware Router (Go)

## OpenAI-Compatible Chat Proxy

`POST /v1/chat/completions` forwards requests to configured workers in round-robin order. In local mode, set `AETHERSTACK_CHAT_UPSTREAMS` to a comma-separated list of OpenAI-compatible base URLs, such as `http://llama-server:8080,http://vllm-worker:8000`. In `oidc_api` team mode, configure `AETHERSTACK_CHAT_TENANT_UPSTREAMS` as a JSON object from the SHA-256 hex digest of each tenant ID to a list of 1–16 worker base URLs. Example: `{"<sha256-tenant-a>":["http://worker-a:8000"],"<sha256-tenant-b>":["http://worker-b:8000"]}`. Team mode refuses the shared `AETHERSTACK_CHAT_UPSTREAMS` list, requires at least one tenant pool, and returns 403 before worker dispatch when a verified tenant has no pool. A destination cannot occur in multiple tenant pools. The route preserves the upstream path, streams response chunks, and cancels upstream work when the client request is canceled.

The proxy defaults to 8 concurrent upstream requests, 32 queued requests, and a 5-second queue wait. Configure these limits with `--chat-max-in-flight`, `--chat-max-queued`, and `--chat-queue-timeout`. Requests over 32 MiB are rejected. Queue saturation and queue timeouts return HTTP 503 with `Retry-After`; the proxy exports current queue and in-flight gauges under `/metrics`.

The executable actively probes each configured worker with `GET /health` at startup and every 5 seconds. Set `AETHERSTACK_CHAT_HEALTH_PATH` if workers use another absolute path, and tune `--chat-health-interval` and `--chat-health-timeout` (default 5 seconds and 1 second). Probes are limited to 16 concurrent checks and use that tenant's configured bearer token when present. A worker stays out of its tenant's routing pool until a probe returns 2xx; if no worker for that tenant is healthy, chat returns HTTP 503. `/healthz` and Prometheus expose aggregate configured/healthy worker counts without tenant labels. This checks the worker's declared health endpoint; it does not verify generation quality, GPU state, capacity, or whether a green health endpoint masks a broken completion route.

When `AETHERSTACK_ROUTER_TOKEN` is configured, routing and lease API routes require `X-AetherStack-Service-Token`; `/healthz` and `/metrics` remain open. In `oidc_api` mode, chat completions use the separate `AETHERSTACK_ROUTER_FROM_WORKBENCH_TOKEN` and require a short-lived `aetherstack-router` tenant assertion signed by the Workbench key. The router rejects expired, malformed, wrong-audience, or replayed assertions and selects the pool using only the verified assertion's tenant ID (hashed to the namespace key). It strips caller bearer, service token, tenant-ID, and assertion headers before forwarding. An optional `AETHERSTACK_CHAT_TENANT_CREDENTIALS` JSON object maps the same namespace digests to worker bearer-token values; those tokens are injected only after inbound credentials are removed. Credential entries must have a matching pool and contain at least 32 non-whitespace characters. Store these JSON values in a secret manager for deployment; do not commit real credentials. Team mode fails closed when configuration is absent or invalid. Static credentials and a shared HMAC key do not provide workload identity or transport encryption.

From the repository root, run `python scripts/e2e_tenant_inference_smoke.py` to exercise a mocked Workbench identity through Guardrails and the real Go router to separate fake workers. The smoke checks tenant-specific dispatch and credentials, worker failure and recovery, guardrail denial, unknown-tenant rejection, and streaming. It needs a Go toolchain; set `AETHERSTACK_GO_BINARY` if the `go` executable is not on `PATH`.

Every admitted chat request enters the router's interactive queue before waiting for a worker slot. That immediately clears active RLVR leases; subsequent leases are rejected while interactive requests remain queued or in flight. The proxy does not claim to benchmark model generation. Test against local fake workers first; production latency, throughput, GPU cost, and worker health require representative real-worker measurements.

A zero-external-dependency Go 1.22+ HTTP request router implementing Horizon 2 Track 2 for `berkeley-ee290-scalable-ai-concepts-research`. It directly addresses:

1. **Host-CPU GIL Starvation (`sglang#21061`):** Replaces single-core Python GIL-bound routing (~150 req/s cap in `lab06`) with a native multi-core Go router using `sync.RWMutex` and lock-free atomic counters/ring buffers.
2. **Disaggregated Serving Economics (NVIDIA Dynamo & `lab06`):** Enforces a physics-grounded disaggregation gate so long prompts on high-bandwidth RDMA (>= 100 Gbps) separate prefill from decode while short prompts (< 128 tokens) or low-bandwidth interconnects (e.g., 10 Gbps Ethernet) automatically collapse to colocated execution.
3. **Radix / Longest-Prefix KV Affinity:** Thread-safe prefix trie (`PrefixAffinityTable`) mapping ordered prompt prefix hash chains to preferred decode workers for KV cache reuse.
4. **Elastic Off-Peak RLVR Rollout Leasing (Flywheel 2):** `RouteRLVR()` leases idle decode worker slots to Plane 3 RLVR rollouts strictly when `interactive_queue_depth == 0`, immediately preempting and deferring RLVR admissions whenever interactive traffic arrives.
5. **Prometheus Exposition (`/metrics`):** Emits standard Prometheus text format metrics compatible with Horizon 2 Track 1's Prometheus parser.

## Build & Run

```bash
cd services/router-go
go build -o aetherstack-router-go .
./aetherstack-router-go \
  --addr :8090 \
  --prefill-workers 4 \
  --decode-workers 4 \
  --rdma-gbps 400 \
  --decode-urls http://127.0.0.1:8001,http://127.0.0.1:8002 \
  --prefill-urls http://127.0.0.1:8003 \
  --guardrails-url http://127.0.0.1:8400
```

Or run directly without a separate build step:

```bash
go run . \
  --addr :8090 \
  --rdma-gbps 400 \
  --decode-urls http://127.0.0.1:8001,http://127.0.0.1:8002 \
  --guardrails-url http://127.0.0.1:8400
```

### Proxy CLI Flags & Environment Variables

| Flag | Environment Variable | Description |
| --- | --- | --- |
| `--decode-urls` | `AETHERSTACK_DECODE_URLS` | Comma-separated OpenAI-compatible decode worker base URLs (mapped by radix prefix affinity from `Router.Route()`). |
| `--prefill-urls` | `AETHERSTACK_PREFILL_URLS` | Comma-separated OpenAI-compatible prefill worker base URLs for disaggregated prefill-decode routing. |
| `--chat-upstreams` | `AETHERSTACK_CHAT_UPSTREAMS` | Legacy/alias comma-separated OpenAI-compatible worker base URLs (used when `--decode-urls` is empty). |
| `--guardrails-url` | `AETHERSTACK_GUARDRAILS_URL` | Optional Plane 5 guardrails sidecar base URL; calls `POST <url>/v1/check` before proxying and returns HTTP `403` when `allowed == false`. |
| `--guardrails-timeout` | — | Timeout for inline guardrails `/v1/check` calls (default `5s`). |
| `--shadow-url` | `AETHERSTACK_SHADOW_URL` | Optional shadow-mirror OpenAI-compatible upstream base URL for detached background evaluation. |
| `--shadow-sample-rate` | `AETHERSTACK_SHADOW_SAMPLE_RATE` | Probability in `[0.0, 1.0]` of dispatching a non-blocking shadow request (default `0.0`). |
| `--shadow-max-inflight` | `AETHERSTACK_SHADOW_MAX_INFLIGHT` | Maximum concurrent background shadow requests; excess shadows are dropped without blocking primary traffic (default `8`). |

## W3C Distributed Tracing, Streaming Accounting & Shadow Mirroring

- **W3C `traceparent` Tracing:** Incoming valid `traceparent` headers (`00-<32-hex-trace-id>-<16-hex-span-id>-01`) preserve the `trace-id` while minting a fresh child `span-id`; missing or invalid headers generate a fresh valid `traceparent`. The router forwards `traceparent` to decode/prefill workers, inline guardrails `/v1/check`, and shadow upstreams, and echoes `X-AetherStack-Trace-Id` on every client response.
- **Zero-Buffered SSE & JSON TTFT/TPOT/Token Accounting:** A custom `http.ResponseWriter` wrapper preserves `http.Flusher` so SSE streams remain zero-buffered while measuring `ttft_ms` (dispatch to first non-empty response byte), `streamed_tokens` (from SSE `usage.completion_tokens` or non-empty `choices[0].delta.content` chunks, or JSON `usage.completion_tokens`), and `tpot_ms` (`(total_ms - ttft_ms) / max(1, completion_tokens - 1)`).
- **Bounded Non-Blocking Shadow-Mirror Evaluation:** When `--shadow-url` and `--shadow-sample-rate > 0` are configured, sampled requests dispatch a detached background goroutine guarded by a bounded semaphore (`--shadow-max-inflight`); if the semaphore is full, shadow execution is dropped immediately without blocking primary responses. All sensitive credentials (`Authorization`, `X-AetherStack-Service-Token`, `X-AetherStack-Tenant-Assertion`, `X-Tenant-ID`, `Cookie`) are stripped before forwarding to the shadow upstream. Primary vs. shadow outcomes (HTTP status, latency, TTFT/TPOT, token counts, and divergences) are stored in a bounded 100-entry ring buffer exposed via `GET /v1/shadow/summary`.

## HTTP Endpoints

- `GET /healthz` — JSON health status (`go_version`, `gomaxprocs`, worker pool sizes, `rdma_gbps`, proxy worker counts).
- `GET /metrics` — Standard Prometheus text format exposition:
  - `aetherstack_router_requests_total`
  - `aetherstack_router_prefix_hits_total`
  - `aetherstack_router_disagg_total`
  - `aetherstack_router_colocated_total`
  - `aetherstack_router_rlvr_leased_total`
  - `aetherstack_router_p99_overhead_us`
  - `aetherstack_router_cpu_goroutines`
  - `aetherstack_router_interactive_queue_depth`
  - `aetherstack_router_inflight_interactive`
  - `aetherstack_router_proxy_requests_total`
  - `aetherstack_router_guardrails_blocked_total`
  - `aetherstack_router_ttft_ms_sum` & `aetherstack_router_ttft_ms_count`
  - `aetherstack_router_streamed_tokens_total`
  - `aetherstack_router_shadow_requests_total`
  - `aetherstack_router_shadow_divergences_total`
- `POST /v1/chat/completions` — Live OpenAI-compatible reverse proxy with prompt-token estimation, SHA-256 radix prefix affinity, Disaggregation Gate routing, live atomic in-flight interactive tracking (automatically preempting Plane 3 RLVR leases), W3C `traceparent` forwarding, zero-buffered SSE/JSON TTFT & token accounting, optional inline guardrails enforcement, and optional non-blocking shadow mirroring. Emits `X-AetherStack-Trace-Id`, `X-AetherStack-Mode`, `X-AetherStack-Worker`, and `X-AetherStack-Prefix-Hit` response headers:
  ```bash
  curl -i -s -X POST http://localhost:8090/v1/chat/completions \
    -H 'Content-Type: application/json' \
    -d '{"model":"llama-3-70b","max_tokens":64,"messages":[{"role":"system","content":"You are a systems assistant."},{"role":"user","content":"Explain disaggregated serving."}]}'
  ```
- `GET /v1/shadow/summary` — Bounded 100-entry ring buffer and aggregate counters of primary-vs-shadow evaluations (protected by `X-AetherStack-Service-Token` when `AETHERSTACK_ROUTER_TOKEN` is configured):
  ```bash
  curl -s http://localhost:8090/v1/shadow/summary \
    -H "X-AetherStack-Service-Token: $AETHERSTACK_ROUTER_TOKEN"
  ```
- `POST /v1/route` — Disaggregation Gate + Radix Prefix Affinity routing:
  ```bash
  curl -s -X POST http://localhost:8090/v1/route \
    -H 'Content-Type: application/json' \
    -d '{"request_id":"req-1","prompt_tokens":4096,"rdma_link_gbps":400,"prefill_ms_est":120,"prefix_hashes":["sys_v1","doc_alpha"]}'
  ```
- `POST /v1/rlvr/lease` — Elastic off-peak RLVR rollout slot leasing / interactive preemption:
  ```bash
  curl -s -X POST http://localhost:8090/v1/rlvr/lease \
    -H 'Content-Type: application/json' \
    -d '{"rollout_id":"rlvr-batch-1","batch_size":8}'
  ```

## Disaggregation Gate Formula

Using `lab06_disaggregated_inference_and_kv_serving.py`'s default KV footprint (`245,760` bytes/token = `2 * 60 layers * 8 GQA KV heads * 128 head_dim * 2 bytes BF16`), estimated RDMA transfer time is:

```
kv_gb = (prompt_tokens * kv_bytes_per_token) / 1e9
rdma_transfer_ms = (kv_gb / (rdma_link_gbps / 8.0)) * 1000.0
```

A request routes to **`disaggregated`** mode if and only if:
- `prompt_tokens >= 128`
- `rdma_link_gbps >= 100`
- `rdma_transfer_ms < 0.25 * prefill_ms_est`

Otherwise, it auto-collapses to **`colocated`** mode on the prefix-matched (or least-loaded) worker.

## Verification & Benchmark Results

Run the full unit and race-detector suite:

```bash
go test -v -race ./...
```

Run the 20,000-request concurrent throughput measurement and parallel Go benchmark:

```bash
WRITE_BENCH_RESULTS=1 go test -v -run TestConcurrentThroughputMeasurement ./...
go test -bench=BenchmarkRouteConcurrent -benchmem -run=^$ ./...
```

### Measured Results (`bench_results.json`)

Measured on `go1.24.3` (`linux/amd64`, 2 CPU cores, 16 concurrent goroutines, 20,000 mixed route requests: 15,000 disaggregated + 5,000 colocated):

| Metric | Measured Value |
| --- | --- |
| Throughput | **1,018,599.53 req/s** |
| P50 Router Overhead | **1.726 µs** |
| P99 Router Overhead | **5.532 µs** |
| Prefix Hit Rate | **99.97%** (19,993 / 20,000) |
| Parallel `BenchmarkRouteConcurrent-2` | **1,228 ns/op** (176 B/op, 8 allocs/op) |
| Speedup vs. `sglang#21061` GIL baseline (150 req/s) | **6,790.66x** |
