# AetherStack Native Non-GIL Disaggregated Prefill-Decode & Prefix-Aware Router (Go)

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
  --rdma-gbps 400
```

Or run directly without a separate build step:

```bash
go run . --addr :8090 --prefill-workers 4 --decode-workers 4 --rdma-gbps 400
```

## HTTP Endpoints

- `GET /healthz` — JSON health status (`go_version`, `gomaxprocs`, worker pool sizes, `rdma_gbps`).
- `GET /metrics` — Standard Prometheus text format exposition:
  - `aetherstack_router_requests_total`
  - `aetherstack_router_prefix_hits_total`
  - `aetherstack_router_disagg_total`
  - `aetherstack_router_colocated_total`
  - `aetherstack_router_rlvr_leased_total`
  - `aetherstack_router_p99_overhead_us`
  - `aetherstack_router_cpu_goroutines`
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
