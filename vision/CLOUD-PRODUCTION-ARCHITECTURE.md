# AetherStack Cloud Production Architecture

**Status: proposed architecture.** This document defines a gated direction for production deployment. The repository currently contains a local Compose workbench, a policy advisor, a routing-decision service with an optional configurable chat proxy, a guardrails sidecar, and a persistent flywheel orchestrator. It does not contain a deployed Kubernetes/GPU fleet, tenant isolation layer, or production worker pool. Any architecture described below remains a proposal until the corresponding service is implemented, tested, and operated against a representative workload.

## Product objective

The platform recommends a policy that minimizes attributable cost per acceptable coding-agent patch delivered by its deadline. It reports the task population, acceptance rule, costs, uncertainty, predicted winner, and condition that would reverse the recommendation. A policy is infeasible when it violates a declared quality, deadline, security, budget, or capacity constraint.

The platform may explain how kernel/runtime, training, post-training, serving, or harness mechanisms affect that decision. The five planes are evidence-producing mechanisms. They do not become five production services merely by appearing in the architecture model.

## Proposed system boundaries

```mermaid
flowchart LR
  Client[Workbench and decision owner] --> Decision[Decision API]
  Decision --> Evidence[Evidence registry]
  Decision --> Telemetry[Telemetry and policy evaluator]
  Telemetry --> Serving[Serving router and worker pools]
  Telemetry --> Guard[Guardrails and harness]
  Guard --> Trace[Failure trace intake]
  Trace --> Review[Human verification and task review]
  Review --> Curriculum[Optional RLVR curriculum]
  Serving --> Evidence
  Guard --> Evidence
  Adapters[Versioned repository adapters] --> Evidence
  Evidence --> Decision
```

### Workbench and decision API

The Workbench provides experiment setup, evidence inspection, and policy comparison. The decision API accepts a frozen workload definition, candidate policies, feasibility rules, and cost attribution. It returns candidate outcomes and uncertainty, and it explains whether the data is measured, modeled, or proposed. It does not independently deploy models, alter policy thresholds, or authorize a production rollout.

### Evidence registry and federation

Store evidence records as immutable, content-addressed objects. The registry indexes records but does not merge unlike metrics or treat a shared repository index as proof of comparability. Every adapter validates records against `vision/schemas/evidence-record-v1.schema.json`, preserves origin commit and source hashes, and rejects missing review metadata or unknown schema versions.

Companion repositories are separate producers. Adapters for the Berkeley research repository, DeepMind scaling work, MLSys, and Signal-Desk should import records through this contract. Each imported record retains its source repository, revision, file or URL, SHA-256, inspection scope, and original review state. A change to source bytes creates a new record revision.

### Telemetry and policy evaluator

Ingest Prometheus/OpenMetrics samples and structured task events through bounded, versioned endpoints. Reject invalid values and identify the original source and observation time. Stale or missing measurements cause the relevant policy to be marked unknown or infeasible; they must not silently inherit the last healthy value as current evidence.

The policy evaluator applies preregistered limits and reports blockers, thresholds, and the data used for each alert. It gives recommendation output to a human decision owner. Production rollout remains a separate approval and deployment system with its own access control and rollback path.

### Serving plane

The Go router owns request routing, bounded admission, streaming proxying, cancellation, in-flight accounting, and interactive-over-RLVR priority. Worker pools are configured explicitly with OpenAI-compatible endpoints, protocol checks, per-pool concurrency limits, and health observations. Prefill/decode disaggregation, RDMA, KV residency, and accelerator scheduling are enabled only where hardware and workload measurements show they are available and useful.

Use Kubernetes Deployments or StatefulSets for stateless router/API workers and accelerator-specific worker pools. Schedule GPU workers using explicit accelerator class, memory, interconnect, topology, and capacity labels. Keep GPU device plugins and vendor drivers in the node lifecycle layer. Separate prefill and decode pools only when the measured handoff cost and SLO results support it. Provide a colocated fallback when disaggregation is infeasible.

### Harness, guardrails, and failure intake

The guardrails sidecar blocks a request synchronously. Failure reporting is asynchronous, bounded, and best-effort; a reporting failure must not turn a blocked request into an allowed request. Store blocked traces as review records. Promote a trace to a training task only after a deterministic verifier and observed pass-rate measurement are supplied and validated. Do not infer task difficulty from a security block.

The harness records task-level attempts, tool waits, verifier outcomes, deadlines, interventions, and cost inputs. Retain only the smallest data needed for the evaluation and honor tenant retention controls. Never use protected task or customer text for training without explicit authorization and a documented retention policy.

### Lifecycle training and RLVR

The orchestrator may offer idle capacity to RLVR only when the serving policy says the lease is allowed and the router confirms no interactive work is waiting or active. Interactive work preempts or defers a lease. Queue admission is bounded and idempotent. Curriculum records retain their source trace, verifier, observed difficulty, and review state. Model updates require separate validation, security review, and deployment approval.

## Multi-tenant isolation and data handling

These controls are proposed requirements for any multi-tenant deployment:

- Authenticate every user and service identity; authorize actions by tenant and role. Do not rely on network location as identity.
- Isolate tenant queues, cache namespaces, model adapters, evidence visibility, and object-store access. Avoid cross-tenant prefix-cache reuse unless an explicit security review approves a design that cannot leak content or timing information.
- Encrypt service traffic in transit and persistent objects at rest. Keep signing keys, endpoint credentials, and model credentials in a secrets manager; never place them in evidence records or frontend bundles.
- Apply request-size, concurrency, queue-depth, and per-tenant quota limits. Return explicit overload responses and export rejection counts.
- Make retention and deletion rules explicit for prompts, tool traces, logs, caches, and experiment ledgers. Support tenant-level deletion without altering immutable public-source records.
- Redact credentials and direct identifiers from operational logs. Restrict raw prompt and response access to authorized reviewers with an audit trail.

## Reliability, deployment, and rollback

Run stateless control services behind health-checked Services. Separate liveness from readiness: a process may remain live while an upstream cycle is degraded, but its status and recommendation freshness must show the failure. Do not schedule a rollout from stale or missing telemetry.

Deploy changes through staged environments: unit/integration tests, fake-worker protocol tests, a representative replay or shadow run, canary, then explicit operator approval. Keep the prior router and policy configuration available for rollback. Version request/response contracts and evidence schemas; reject incompatible schema versions instead of silently coercing them.

Persist queue and evidence state outside container filesystems. Use append-only, checksummed objects for evidence and a durable, idempotent queue for failure intake. Define backup, recovery, and replay procedures before calling the service persistent in production. Compose files are development and smoke-test topology, not a production deployment specification.

The local Workbench decision database and tenant-private evidence now have an integrity-checked backup/restore utility (`scripts/workbench_state_backup.py`) and an operator procedure in `WORKBENCH-STATE-RECOVERY.md`. With the configured curriculum queue path supplied, it also packages matching orchestrator queue and failure-trace files, including tenant-partitioned copies. It verifies the local SQLite audit chain and content-addressed evidence, then restores into a new directory. The bundle is plaintext, has no external signature or retention service, excludes worker state and deployment/identity configuration, and does not establish production recovery objectives or a live cutover plan.

## Observability and cost attribution

Record service health, telemetry freshness, request queue depth, active upstream requests, rejected requests, cancellation, upstream errors, RLVR leases/preemptions, guardrail blocks, and trace delivery outcomes. Keep cardinality bounded and avoid raw prompts in metric labels.

Attribute cost once. The task-level numerator may include model endpoint charges, tool execution, retries, verifier execution, and allocated idle capacity, but must not count a provider invoice and the underlying GPU allocation twice. Report the total cost, number of acceptable on-time tasks, all submitted tasks, acceptance rate, deadline attainment, and human interventions together. If no task qualifies, cost per qualifying task is undefined.

## Versioned evidence federation contract

The proposed `aetherstack.evidence/1.0` record in `vision/schemas/evidence-record-v1.schema.json` carries:

- schema version, record identity, source repository and commit;
- source path or URI, SHA-256, and honest inspection scope;
- an explicit `measured`, `modeled`, or `proposed` classification;
- workload and population, task acceptance rule, deadline, and cost attribution when applicable;
- metric name, unit, reference, candidate, and uncertainty where a comparison exists;
- the preregistered decision rule and resulting advance/stop/inconclusive verdict;
- MML review status and `claims_allowed` so federation cannot promote an unreviewed draft.

Adapters must preserve evidence classification and review fields. Missing values remain missing; a source without compatible task populations, cost units, or acceptance criteria cannot be directly ranked against another source. The decision API may use such records as context, but it must identify the comparison as non-comparable.

## Rollout gates

1. **Research workbench:** deterministic labs, provenance checks, and reproducible public trials. No production claims.
2. **Observed local services:** persistent orchestrator, router proxy against fake workers, guardrail trace intake, and honest service health. No model-generation performance claim until a real worker is configured.
3. **Shadow workload:** representative, permissioned workload traces; no policy changes applied automatically. Validate queue, cost, acceptance, and deadline instrumentation.
4. **Partner trial:** preregister a held-out comparison against the operator's incumbent and serving planner. Confirm data rights, acceptance review, cost attribution, and rollback.
5. **Limited production recommendation:** proceed only if a held-out, decision-relevant gain clears the preregistered threshold and replication supports transfer. Keep deployment approval separate from recommendation.

At every gate, stop or narrow scope if simpler methods make the same decisions within uncertainty, the quality constraint fails, the recommendation does not change an operator action, or evidence collection costs more than the decision is worth.
