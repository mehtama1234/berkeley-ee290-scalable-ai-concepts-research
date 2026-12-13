# AetherStack Production Kubernetes & WORM-Custody Deployment Guide

> **Gate Notice:** The manifests in `deploy/k8s/` are hardened reference templates. Applying placeholder manifests **does not** authorize production traffic, tenant onboarding, or held-out trial execution. Every workload ships with `AETHERSTACK_PRODUCTION_GATES_AUTHORIZED="false"` until all five production gates are independently verified and signed off.

## 1. Architecture & Policy References

Before deploying any manifest in this directory, review and satisfy the governing protocols:

1. **Identity, OIDC, and Internal Service Tokens:** [`vision/OIDC-TEAM-SETUP.md`](../vision/OIDC-TEAM-SETUP.md)
2. **Encrypted Backup, Audit Chain, and State Recovery:** [`vision/WORKBENCH-STATE-RECOVERY.md`](../vision/WORKBENCH-STATE-RECOVERY.md)
3. **Matched Operator Trial & Held-Out Custody Protocol:** [`vision/MATCHED-OPERATOR-TRIAL-PROTOCOL.md`](../vision/MATCHED-OPERATOR-TRIAL-PROTOCOL.md)
4. **Cloud System Boundaries & Rollout Gates:** [`vision/CLOUD-PRODUCTION-ARCHITECTURE.md`](../vision/CLOUD-PRODUCTION-ARCHITECTURE.md)

## 2. Manifest Inventory

| Manifest | Purpose |
| --- | --- |
| [`deploy/k8s/namespace-and-networkpolicy.yaml`](k8s/namespace-and-networkpolicy.yaml) | Creates `aetherstack` namespace with `restricted` Pod Security Admission and default-deny ingress/egress `NetworkPolicy` isolating `workbench-api`, `router-go`, `guardrails`, `orchestrator`, and air-gapped `verifier-sandbox` pods. |
| [`deploy/k8s/services.yaml`](k8s/services.yaml) | Hardened Deployments, dedicated ServiceAccounts (`automountServiceAccountToken: false`), and ClusterIP Services for `workbench-api` (`:8000`), `router-go` (`:8090`), `guardrails` (`:8091`), and `orchestrator` (`:8092`). |
| [`deploy/k8s/hpa-pdb-ingress.yaml`](k8s/hpa-pdb-ingress.yaml) | `autoscaling/v2` `HorizontalPodAutoscaler` (`router-go` 2–16, `workbench-api` 2–10, `guardrails` 2–12 at 70% CPU), `policy/v1` `PodDisruptionBudget` (`minAvailable: 1`), and TLS `Ingress` (`aetherstack-workbench-ingress`) with HSTS / `X-Frame-Options: DENY` / `X-Content-Type-Options: nosniff` headers routing `/` to `workbench-api` and `/v1/chat/completions` to `router-go`. |
| [`deploy/k8s/prometheus-servicemonitor.yaml`](k8s/prometheus-servicemonitor.yaml) | Prometheus Operator `ServiceMonitor` scraping `/metrics` from `router-go`, `guardrails`, and `orchestrator` while stripping high-cardinality sensitive labels. |
| [`deploy/k8s/oidc-and-custody-config.example.yaml`](k8s/oidc-and-custody-config.example.yaml) | Non-authorizing template `ConfigMap` and least-privilege `Secret` placeholders for OIDC IdP, managed PostgreSQL, S3 Object Lock (WORM), external KMS checkpoint signer, and the 7+1 internal service secrets. |
| [`deploy/db/001_aetherstack_rls_schema.sql`](db/001_aetherstack_rls_schema.sql) | Managed PostgreSQL schema with Row-Level Security (RLS) policies enforcing per-tenant isolation across `workbench-api` decision, review, and custody tables. |

## 3. Operator Pre-Deployment & Custody Checklist

### Step A — Identity & Secret Provisioning (`aetherstack:gate:identity`)
- [ ] Register a PKCE (`S256`) public browser client at the OIDC IdP with exact HTTPS callback URI and CORS origins per `vision/OIDC-TEAM-SETUP.md`.
- [ ] Configure RS256/ES256 access tokens containing `sub`, `tenant_id`, and explicit `aetherstack:*` role claims (including gate-specific and trial-specific roles; generic `aetherstack:admin` does not bypass gate checks).
- [ ] Generate **7 independent high-entropy service tokens** (>=32 non-whitespace characters) plus **1 separate `AETHERSTACK_TENANT_ASSERTION_SECRET`** (>=32 non-whitespace characters) and inject them through External Secrets Operator or your cluster secrets manager into the four least-privilege Secret objects (`aetherstack-workbench-secrets`, `aetherstack-router-secrets`, `aetherstack-guardrails-secrets`, `aetherstack-orchestrator-secrets`).
- [ ] Never apply `oidc-and-custody-config.example.yaml` directly with `REPLACE_ME_*` placeholders in any shared or production cluster.

### Step B — Network & Sandbox Isolation (`aetherstack:gate:isolation`)
- [ ] Confirm your cluster CNI enforces Kubernetes `NetworkPolicy` (e.g., Cilium or Calico).
- [ ] Replace placeholder external CIDRs in `namespace-and-networkpolicy.yaml` with your VPC endpoint / private DB subnet CIDRs.
- [ ] Verify `verifier-sandbox` pods have zero outbound connectivity (cannot reach DNS, cloud metadata `169.254.169.254`, internet, or `workbench-api`).
- [ ] Map each tenant's lowercase `SHA-256(tenant_id)` to a dedicated OpenAI-compatible worker pool in `AETHERSTACK_CHAT_TENANT_UPSTREAMS` and per-tenant bearer credentials in `AETHERSTACK_CHAT_TENANT_CREDENTIALS`.
- [ ] Apply `deploy/db/001_aetherstack_rls_schema.sql` to managed PostgreSQL and verify tenant-scoped RLS enforcement before cutting `workbench-api` over from SQLite.

### Step C — WORM Audit Retention & External KMS Custody (`aetherstack:gate:audit`)
- [ ] Provision an S3 bucket with **Object Lock enabled in `COMPLIANCE` mode** and a documented retention window (`AETHERSTACK_AUDIT_WORM_RETENTION_DAYS`).
- [ ] Provision an external KMS asymmetric signing key (`ECDSA_SHA_256`) controlled independently from cluster node operators for audit-chain checkpoint signing (`AETHERSTACK_KMS_CHECKPOINT_SIGNER_KEY_URI`).
- [ ] Confirm `orchestrator` runs in `oidc_api` team mode so raw failure prompts and verifier commands are redacted before local persistence and partitioned by `tenant_namespace`.

### Step D — Deployment, Monitoring & Rollback (`aetherstack:gate:deployment`)
- [ ] Build and pin immutable container image digests (replace `v1.0.0-placeholder` tags in `deploy/k8s/services.yaml`).
- [ ] Replace `emptyDir` state volumes on `workbench-api` and `orchestrator` with encrypted `PersistentVolumeClaim` mounts (or managed PostgreSQL backed by `deploy/db/001_aetherstack_rls_schema.sql` for `workbench-api`).
- [ ] Provision a real TLS certificate secret (`aetherstack-tls-cert`) and replace `aetherstack.example.internal` in `deploy/k8s/hpa-pdb-ingress.yaml` before exposing the Ingress.
- [ ] Apply manifests in order:
  ```bash
  kubectl apply -f deploy/k8s/namespace-and-networkpolicy.yaml
  # Apply your secrets-manager-backed ConfigMap and Secrets (NOT the example file)
  kubectl apply -f deploy/k8s/services.yaml
  kubectl apply -f deploy/k8s/hpa-pdb-ingress.yaml
  kubectl apply -f deploy/k8s/prometheus-servicemonitor.yaml
  ```
- [ ] Verify liveness/readiness probes, HPA targets (`kubectl get hpa,pdb,ingress -n aetherstack`), and Prometheus scrape targets for `router-go`, `guardrails`, and `orchestrator` (`aetherstack_flywheel_service_up == 1`).
- [ ] Rehearse rollback (`kubectl rollout undo -n aetherstack deployment/<name>`) before promoting past canary.

### Step E — Encrypted Backup, Recovery & Trial Readiness (`aetherstack:gate:recovery`)
- [ ] Follow `vision/WORKBENCH-STATE-RECOVERY.md` to execute and verify an end-to-end backup, SHA-256 chain verification, and restore into a clean environment.
- [ ] Before any held-out evaluation, complete the frozen protocol, blinding, and data-rights checks in `vision/MATCHED-OPERATOR-TRIAL-PROTOCOL.md`.
- [ ] Keep `AETHERSTACK_PRODUCTION_GATES_AUTHORIZED="false"` until all five gate reviews are recorded and verified.

## 4. Synthetic Router Load-Test Harness

Before deploying or tuning HPA thresholds for `router-go`, run the stdlib-only synthetic load-test harness to verify concurrent `/v1/chat/completions` throughput, latency percentiles (`p50_ms`, `p95_ms`, `p99_ms`), prefix KV cache hit rate, interactive RLVR lease preemption (`/v1/rlvr/lease`), and W3C `traceparent` / `X-AetherStack-Trace-Id` echo:

```bash
python3 scripts/load_test_router.py --spawn-local --requests 100 --concurrency 8
```

- `--spawn-local` compiles and starts `services/router-go` against a local deterministic mock OpenAI HTTP backend (no GPU or external API required).
- To benchmark an existing cluster or staging router, omit `--spawn-local` and pass `--router-url` (and `--service-token` or `AETHERSTACK_ROUTER_TOKEN`).
- Every JSON report is explicitly marked `"synthetic_benchmark": true` and `"production_authorized": false`; synthetic harness output does not substitute for production capacity testing or gate sign-off.
