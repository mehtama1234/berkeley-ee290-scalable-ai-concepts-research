# Flywheel Orchestrator HTTP Service

`server.py` runs the existing `FlywheelOrchestrator` as a persistent, polling HTTP service. It keeps serving when an upstream cycle fails and exposes that failure in status rather than terminating the process.

## Routes

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/healthz` | Process liveness and most recent cycle state |
| `GET` | `/metrics` | Prometheus counters for cycles, leases, and failure intake |
| `GET` | `/v1/flywheel/status` | Last cycle, error state, lease counters, and failure counts |
| `GET` | `/v1/flywheel/failures` | Aggregate intake counts; task content is not returned |
| `POST` | `/v1/flywheel/failures` | Accept a structured, verifiable failure task |

Failure requests accept `source_plane`, `category`, and an optional `prompt`. A blocked security trace without a deterministic verifier is stored in `flywheel_failure_traces.jsonl` for review and is **not** treated as a training task. Only reports that include both a non-empty `verifier_check` and a measured `observed_pass_rate` from 0 through 1 can enter the RLVR curriculum queue. The request body is limited to 20,000 bytes, individual fields have tighter character limits, and the persistent trace file is bounded to 16 MiB. Canonical SHA-256 deduplication is applied across restarts. Repeated reports return HTTP 200 with `duplicate_sha256`; new records return HTTP 201.

On startup, queue and trace JSONL files are reloaded through bounded no-follow reads that verify the file stayed stable while read. A trace file may be at most 16 MiB, with 64 MiB total across discovered trace files. A curriculum queue may be at most 64 MiB per file, with 256 MiB total across discovered queues. Oversized, symlinked, non-regular, or unstable state fails startup rather than loading a partial deduplication set. Rotate or archive state before crossing these limits; startup does not truncate records.

The cycle loop defaults to a 30-second interval. Each cycle reads router and guardrails metrics, submits them to the Workbench control plane, and requests an RLVR lease. The Go router remains authoritative for its current interactive queue and will reject/preempt the lease when interactive work is present.

## Running locally

```sh
python3 services/orchestrator/server.py \
  --host 127.0.0.1 --port 8092 \
  --router-url http://127.0.0.1:8090 \
  --guardrails-url http://127.0.0.1:8091 \
  --control-plane-url http://127.0.0.1:8000
```

Set `AETHERSTACK_ROUTER_URL`, `AETHERSTACK_GUARDRAILS_URL`, `AETHERSTACK_CONTROL_PLANE_URL`, or `AETHERSTACK_CURRICULUM_QUEUE` to override the corresponding defaults. `--disable-cycles` serves the HTTP contract without polling upstreams, for local integration checks.

When `AETHERSTACK_ORCHESTRATOR_FAILURES_URL` is set in local mode, the guardrails sidecar can send blocked prompts through a bounded asynchronous queue. Verifier and pass-rate fields are omitted, so the trace waits for review rather than becoming an RLVR task. Queue overflow and delivery failures are exported as metrics. In `oidc_api` team mode, guardrails omits prompt text and the orchestrator drops it again before persistence; redacted reports cannot be enqueued as RLVR tasks. Tenant-aware curriculum storage is still needed before learning from private prompts.

The Compose mapping binds port 8092 to host loopback. Failure traces and curriculum tasks are persisted in separate JSONL files with owner-only file permissions and owner-only state directories. The default local queue is `data/state/rlvr_curriculum_queue.jsonl`; `oidc_api` mode defaults to a separate `data/state/team/rlvr_curriculum_queue.jsonl` so it does not reuse legacy local tasks. Configure an explicit durable team path with `AETHERSTACK_CURRICULUM_QUEUE` when deploying. In `oidc_api` mode, `AETHERSTACK_ORCHESTRATOR_FROM_WORKBENCH_TOKEN` authorizes the Workbench API to read status, while `AETHERSTACK_ORCHESTRATOR_FROM_GUARDRAILS_TOKEN` authorizes Guardrails to submit failure traces; using either token on the other route returns 403. Accepted failure-trace entries record the authenticated caller in `actor_service`. `/healthz` and `/metrics` remain public for probes and scraping. The remaining router, guardrails, and telemetry credentials are destination-scoped bearer secrets. Static secrets do not encrypt transport or replace workload identity/mTLS. Use a secret manager and add encrypted transport before accepting requests outside a trusted private network. This is a research control service, not a production deployment approval system.
