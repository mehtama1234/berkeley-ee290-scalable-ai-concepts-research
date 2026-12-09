# OIDC Team Setup Handoff

This is a configuration checklist for connecting the implemented Workbench login to an OIDC provider. It is not evidence that a provider, team domain, role mapping, or external audit sink is configured. Do not switch `AETHERSTACK_AUTH_MODE` to `oidc_api` until the values below are supplied and reviewed.

## Provider application

Register a browser **public client** for authorization-code flow with PKCE (`S256`). Do not issue a client secret to the browser. Register the Workbench callback URI exactly, including the trailing slash if used. For a root deployment, the application currently uses a callback such as:

```text
https://<team-workbench-host>/
```

The API requires the callback to use HTTPS and its origin to appear exactly in `AETHERSTACK_CORS_ORIGINS`. The OIDC authorization and token endpoints and the provider JWKS endpoint must use HTTPS. The browser validates discovery issuer equality, PKCE state, nonce, the RS256 ID-token signature, issuer, audience, expiration, `nbf` when present, and authorized party when applicable. Future `nbf` values beyond five seconds of clock skew are rejected. The API separately verifies the bearer token signature and its configured issuer and audience.

Allow the Workbench origin for the provider's token exchange CORS policy. The API's `AETHERSTACK_CORS_ORIGINS` is a comma-separated list of exact origins only; do not include paths, wildcards, credentials, query strings, or fragments. Remote HTTP origins are rejected.

## Required values and claims

Configure these environment variables in the Workbench API and Compose environment:

| Variable | Provider/deployment value |
| --- | --- |
| `AETHERSTACK_AUTH_MODE` | `oidc_api` |
| `AETHERSTACK_OIDC_ISSUER` | Exact JWT issuer URL from discovery |
| `AETHERSTACK_OIDC_AUDIENCE` | Expected `aud` claim for the access token sent to the API |
| `AETHERSTACK_OIDC_JWKS_URL` | Provider signing-key endpoint, absolute HTTPS URL |
| `AETHERSTACK_OIDC_CLIENT_ID` | Public browser-client ID |
| `AETHERSTACK_OIDC_REDIRECT_URI` | Exact registered HTTPS callback URI |
| `AETHERSTACK_CORS_ORIGINS` | Exact Workbench HTTPS origin(s), comma-separated |

The API access token must be signed with RS256 or ES256 and contain:

- a stable `sub` value;
- a stable `tenant_id` assigned by the identity provider's trusted organization mapping;
- a `roles` string array containing `aetherstack:read`, `aetherstack:write`, or `aetherstack:admin` as appropriate;
- valid `iss`, `aud`, `iat`, `nbf` when present, and `exp` claims.

The API's authenticated identity retains the configured issuer as well as the token's `sub`. The tenant-scoped trial-review audit record stores `actor_issuer` beside `actor_sub` and the authorization role, so a subject value is interpreted only inside its issuer namespace. Review writes fail closed if the validated identity has no issuer. This binds the recorded review to the configured OIDC issuer and signed role claim; it does not prove that the operator selected the correct human account or that the provider's group-to-role mapping is appropriate. Those values still require responsible operator review.

### Pinning provider-audit reviewer identities

For the offline provider-audit receipt flow, the API has an opt-in issuer/tenant/subject/role roster. Start with `vision/templates/provider-audit-oidc-review-roster-v1.json` and set all five packet roles to distinct reviewer IDs, OIDC `sub` values and signed role claims. All five reviewers must belong to one tenant. `issuer` and `audience` must exactly match the Workbench's OIDC configuration. Configure the exact UTF-8 roster JSON in `AETHERSTACK_PROVIDER_AUDIT_REVIEW_ROSTER` and its lowercase SHA-256 in `AETHERSTACK_PROVIDER_AUDIT_REVIEW_ROSTER_SHA256`. Keep the digest under independent deployment control from the roster content. The API rejects an absent, expired, malformed or mismatched roster; this feature stays unavailable unless both values match.

Before deployment, run `python scripts/check_provider_audit_oidc_review_roster.py ROSTER.json --issuer <configured-issuer> --audience <configured-audience> --sha256 <independently-controlled-roster-sha256>`. A passing result verifies schema, role coverage, identity uniqueness, issuer/audience, validity interval and exact bytes against the supplied digest. It cannot verify that the digest itself came from an independent authority; the result explicitly reports `independent_pin_origin_verified:false`.

After a reviewer signs and indexes their offline packet attestation, they can bind its declared receipt digest with `POST /api/v1/provider-audit/review-identity-bindings`, authenticated by the OIDC bearer token. The API checks the roster's reviewer ID, tenant, issuer, subject and role claim, then appends the binding to the tenant-scoped decision audit chain. `GET /api/v1/provider-audit/review-identity-bindings/{packet_sha256}` lists those identity records to mapped reviewers or tenant admins. This endpoint binds a claim to an authenticated OIDC identity; it does not read or verify the offline receipt file or signature. Reconcile those bytes separately with `scripts/reconcile_provider_audit_operator_reviews.py`. Audit and production gates stay false.

The production gate review register requires explicit gate-specific roles in addition to the ordinary API roles. Assign only to the operator responsible for each review; a generic `aetherstack:admin` claim does not bypass this check:

| Gate | Required role |
|---|---|
| Production identity and role mapping | `aetherstack:gate:identity` |
| Tenant, worker, and network isolation | `aetherstack:gate:isolation` |
| Protected audit retention | `aetherstack:gate:audit` |
| Deployment, monitoring, and rollback | `aetherstack:gate:deployment` |
| Encrypted backup and tested recovery | `aetherstack:gate:recovery` |

The signer lifecycle Workbench view is a separate read-only governance route. Map `aetherstack:governance:reviewer` only to authorized reviewers of lifecycle snapshots and acknowledgement proofs. It does not grant any production gate role or policy-activation authority.

The real operator feedback routes also require explicit trial roles in addition to `aetherstack:write`. A generic writer or administrator claim does not bypass these checks:

| Action | Required role |
|---|---|
| Record the decision owner's adoption, retain, or defer choice | `aetherstack:trial:decision-owner` |
| Submit source-linked measured or modeled outcomes | `aetherstack:trial:outcome-reviewer` |
| Append a scoped data-rights review statement | `aetherstack:trial:data-steward` |
| Map or revoke a source's origin and rights scope against exact source/approval bytes | `aetherstack:trial:data-steward` |
| Advance or revoke a tenant's signed source-rights trust-manifest pin | `aetherstack:trial:source-evidence-rights-owner` |
| Append a held-out custody and blinding review statement | `aetherstack:trial:custodian` |

The assigned readiness checklist has a separate citation-only endpoint. Map the claim for the responsible readiness owner; these roles can append a source reference and claimed SHA-256 to an open field action, but they cannot edit the protocol or attest rights:

| Readiness owner | Required role |
|---|---|
| Decision Owner | `aetherstack:trial:readiness:decision-owner` |
| Policy Owner | `aetherstack:trial:readiness:policy-owner` |
| Data Steward | `aetherstack:trial:readiness:data-steward` |
| Reviewers | `aetherstack:trial:readiness:reviewers` |
| Trial Coordinator | `aetherstack:trial:readiness:coordinator` |
| Trial Analyst | `aetherstack:trial:readiness:analyst` |
| Workbench Freezer | `aetherstack:trial:readiness:freezer` |
| Custodian | `aetherstack:trial:readiness:custodian` |
| Data Owner | `aetherstack:trial:readiness:data-owner` |
| Cost Owner | `aetherstack:trial:readiness:cost-owner` |
| Cost Owners | `aetherstack:trial:readiness:cost-owners` |

These references are tenant-scoped, append-only audit events bound to the current protocol digest and exact field-owner assignment. On review, the Workbench re-hashes supported local references with bounded no-follow reads under approved evidence roots or the signed tenant's private evidence store; remote and outside-root references are never fetched. A digest match establishes byte identity only, not content truth, approval, or rights. References do not complete checklist values, set `data_rights_verified`, or authorize held-out execution. Local development cannot append them.

Map these roles only after the decision owner and data steward identify the responsible people. The rights/custody register records operator statements in the audit chain but never changes the readiness checklist, verifies bytes, grants access to held-out data, or authorizes deployment. Local development mode bypasses the feedback role checks and cannot append trial rights/custody reviews; local work is synthetic/local verification only.

These roles authorize an operator to append a tenant-scoped review statement to the Workbench audit chain. A satisfied or accepted-exception gate review must name the exact environment/configuration scope, bind the statement to a frozen protocol SHA-256, provide a timezone-aware expiry, and cite a reference plus SHA-256 digest. Before accepting and whenever displaying the review, the Workbench verifies that the content-addressed protocol bundle exists, belongs to the signed tenant, passes its protocol/preregistration consistency checks, and matches that tenant's latest Workbench preregistration. The separate source-origin mapping pins the exact source and approval bytes under approved evidence roots, requires a current frozen protocol and expiry, and can be revoked by the same role. These checks establish byte identity and attributable operator statements, not the legal truth of the review or approval. Expired, changed, revoked, or invalid entries remain visible in audit history but are not current. Neither register configures identity, changes runtime policy, grants held-out trial access, sets `data_rights_verified`, or authorizes deployment. Local development mode cannot create trial-rights or origin attestations. Configure these role mappings only after identifying the responsible operators and retain independent audit checkpoints as documented in `WORKBENCH-STATE-RECOVERY.md`.

The API caches the provider JWKS for 60 seconds and does not keep a non-expiring per-key cache. Existing keys can be checked against that cached set until it expires. An unknown `kid` forces a fresh JWKS fetch; after the current key set updates, a removed signing key is rejected. If a fetch is needed and the provider is unavailable, authentication fails closed instead of accepting without a key. Local tests cover new-key acceptance, removed-key rejection, and provider outage handling. The live provider's overlap/retirement timing still needs operator verification.

Do not accept `tenant_id` or roles from browser-controlled headers or request bodies. Map provider groups to the allowed role strings at the provider or a trusted token-claim mapping layer. The current implementation does not invent a group-to-tenant policy.

## Internal service tokens

Generate seven independent high-entropy service tokens (at least 32 non-whitespace characters) and one separate tenant assertion signing secret of at least 32 non-whitespace characters. Inject them through the deployment secret manager. Never commit them to `.env`, source control, logs, or this handoff.

| Secret variable | Validates calls to | Current senders |
| --- | --- | --- |
| `AETHERSTACK_ROUTER_TOKEN` | Go router's routing and lease API | Orchestrator |
| `AETHERSTACK_ROUTER_FROM_WORKBENCH_TOKEN` | Go router's chat completion API | Workbench API |
| `AETHERSTACK_GUARDRAILS_TOKEN` | Guardrails service | Orchestrator |
| `AETHERSTACK_ORCHESTRATOR_FROM_WORKBENCH_TOKEN` | Orchestrator status routes | Workbench API |
| `AETHERSTACK_ORCHESTRATOR_FROM_GUARDRAILS_TOKEN` | Orchestrator failure intake | Guardrails |
| `AETHERSTACK_GUARDRAILS_FROM_WORKBENCH_TOKEN` | Guardrails check route | Workbench API |
| `AETHERSTACK_WORKBENCH_TOKEN` | Workbench telemetry ingestion route | Orchestrator |
| `AETHERSTACK_TENANT_ASSERTION_SECRET` | Signs short-lived internal tenant assertions | Workbench API; shared verifier key in Guardrails, Orchestrator, and Router |

## Tenant-specific model workers

In `oidc_api` mode, set `AETHERSTACK_CHAT_TENANT_UPSTREAMS` to a JSON object keyed by the lowercase SHA-256 hex digest of each trusted `tenant_id` claim. Each value is a list of 1–16 OpenAI-compatible worker base URLs. For example, a generated deployment manifest should have this shape: `{"<sha256-tenant-a>":["https://worker-a.example"],"<sha256-tenant-b>":["https://worker-b.example"]}`. The actual map keys must be 64 hexadecimal characters. Configure the map on `router-go`, preserve the bounded worker network policy, and do not place real private endpoints in public examples.

The Router rejects the legacy shared `AETHERSTACK_CHAT_UPSTREAMS` in team mode, rejects invalid or cross-tenant duplicate destinations, and denies a verified tenant that has no configured pool. Optional `AETHERSTACK_CHAT_TENANT_CREDENTIALS` is a JSON object from those same digests to bearer-token strings. Every configured credential must have a pool and contain at least 32 non-whitespace characters. Inject these values through the deployment secret manager; do not put real credentials in this file, source control, or logs. The credential is added after caller and internal credentials are removed. This controls which configured URL and bearer token the local Router selects. It does not prove tenant isolation inside a shared worker, GPU, provider account, or network, and it is not a substitute for workload identity, TLS, or provider-specific authorization.

Each worker must expose an authenticated or network-protected health endpoint. The Router probes `GET /health` every five seconds (at most 16 simultaneous probes), adds the worker to its tenant pool only after a 2xx response, and removes it after a failed probe. Set `AETHERSTACK_CHAT_HEALTH_PATH` for a different absolute endpoint and tune `--chat-health-interval` / `--chat-health-timeout` when operating the Router. The configured worker bearer token is used for probes. `/healthz` reports aggregate healthy-worker counts; protect that endpoint with the deployment network policy if the counts are sensitive. A successful health response does not establish generation quality, capacity, or GPU health.

Private evidence records can be linked to a matched decision record for the same verified tenant. The evidence list returns an opaque `aetherstack-private://sha256/<digest>` source reference; copy its reference/hash JSON into a matched block. At verification, the API resolves that token only inside the authenticated tenant's configured `AETHERSTACK_PRIVATE_EVIDENCE_ROOT`, checks the imported receipt, and re-hashes the bytes. The private root can be a separate mounted directory outside the repository; its filesystem path is never sent to the browser or stored in the decision record. Another tenant's token and unreceipted files remain unverified and cannot clear the evidence gate. This preserves a local evidence link; it does not attest that a human's interpretation or the evidence claim is correct.

Before enabling team mode, run `python3 scripts/check_private_evidence_root.py --root "$AETHERSTACK_PRIVATE_EVIDENCE_ROOT"`. The preflight requires an existing no-follow directory owned by the service UID with mode `0700`. It also checks each parent directory is root/service-owned and not group/other-writable, except a root/service-owned sticky shared directory, and inspects the effective mount flags. Only after those checks pass and the mount is not read-only does it create, fsync, and remove a short-lived `0600` probe file. It never repairs permissions or creates the configured root. A `ready` result means this process can use the local directory safely for its private-file operations; it does not certify encryption, durability, backup custody, or recovery.

Compose binds the host path in `AETHERSTACK_PRIVATE_EVIDENCE_HOST_ROOT` (default `./data/state/private-evidence`) at the container path in `AETHERSTACK_PRIVATE_EVIDENCE_ROOT` (default `/workspace/data/state/private-evidence`). The host directory must already exist; Compose is configured not to create it. Set `AETHERSTACK_WORKBENCH_UID` and `AETHERSTACK_WORKBENCH_GID` to the numeric service identity that owns the vault. In `oidc_api` mode, Compose runs the preflight before Uvicorn starts, and the API lifespan repeats it so non-Compose launch paths also fail closed. Compose uses `--summary` so container logs report check statuses without the vault path or owner UID; use the full command above for detailed local diagnostics. Local mode does not enforce the team-mode preflight.

The lifecycle governance bundle uses a separate bind mount. Set `AETHERSTACK_OPERATOR_GOVERNANCE_HOST_ROOT` to an existing protected host directory and `AETHERSTACK_OPERATOR_GOVERNANCE_ROOT` to its container target (default `/workspace/data/state/operator-governance`). The source is mounted read-only. In team mode, the directory must be owned/accessibly readable by the Workbench service identity and have no group/other permissions; the Compose entrypoint checks its effective mount flags before Uvicorn starts. Alternate orchestrators must run `scripts/check_operator_governance_root_mount.py` in the API container entrypoint before starting the server. The tenant bundle publisher creates private tenant subdirectories below this root. Do not place the governance data only in the general `/workspace` bind; the dedicated read-only mount must cover the exact configured target. For release handoff, set `AETHERSTACK_WORKBENCH_API_IMAGE` to the immutable registry image reference `name@sha256:<digest>`; the local `:local` default is not release evidence. A production Compose overlay should remove the local build bind mounts and preserve this dedicated read-only governance mount.

Startup checks reject duplicate token values across the configured service credential set. Orchestrator caller credentials now map to a named caller and least-privilege route: the Workbench can read status, while Guardrails can submit traces, and accepted trace entries record the caller in `actor_service`. The router and Guardrails ingress credentials remain destination-scoped. These are static shared secrets, not short-lived workload identities; they do not encrypt HTTP transport or replace mTLS.

## Before enabling team mode

1. Provide the provider discovery document, JWKS URI, expected access-token audience, client ID, team origin, callback URI, and trusted tenant/role mapping.
2. Verify the provider's actual access and ID tokens with `npm run verify:oidc` still passing. Its mocked browser flow rotates the JWKS, authorizes with the new key, and rejects a token signed by the removed key, a token with future `nbf`, and state/signature attacks. The backend suite also covers JWKS rotation and provider outage. Verify the provider's key-overlap and retirement schedule, revoked/expired tokens, and outage behavior against the live provider.
3. Configure external, access-controlled audit retention. The current SQLite hash chain detects edits and fails closed on corruption but cannot stop an administrator rewriting the database.
4. Use an approved durable database backup and migration plan. Existing local decision records stay in the `local` tenant.
5. Keep private task prompts out of traces and route only text chat through the guarded inference endpoint. Team mode currently redacts failure prompts and therefore skips their automatic curriculum enqueue. The Workbench mints 60-second maximum HS256 assertions only after validating the OIDC bearer identity; Guardrails checks its audience and consumes each assertion once, then mints an Orchestrator-audience assertion. Orchestrator checks the assertion and accompanying opaque tenant namespace before writing. Queue and trace JSONL files use hashed tenant directories, with 0700 directories and 0600 files. The local `POST /api/v1/chat/completions` endpoint rejects tool calls and non-text inputs, caps the prechecked prompt at 14 KiB, returns a guardrail denial before inference, and streams model-worker responses through the Go router. Configure per-tenant worker pools above: the Router derives its selection key from the signed tenant assertion, rejects missing tenant pools, and strips caller/service/tenant/assertion headers before adding only that tenant's optional worker bearer token. Run `python scripts/e2e_tenant_inference_smoke.py` to verify tenant-specific dispatch with mocked identity and separate fake workers. This verifies URL and credential selection in the local Router; it does not establish isolation inside a shared model worker, provider account, or network.
6. Do not ingest held-out coding-agent tasks until the data steward confirms data rights and the decision owner completes and freezes the preregistered trial protocol.

Passing setup validation or the mocked OIDC test does not authorize production use. Require human review of the real provider claims, access policy, audit retention, recovery, workload acceptance/deadline outcomes, attributable cost, uncertainty, and reversal condition.
# Offline OIDC reviewer binding reconciliation

The tenant-scoped `GET /api/v1/provider-audit/review-identity-bindings/{packet_sha256}` report can be captured and made reproducible with `scripts/export_provider_audit_identity_bindings.py api-response.json --output private-report.json`. The exporter validates tenant/packet scope and closed authorization/production claims, serializes deterministic canonical JSON, writes a SHA-256 summary, creates the output owner-only, and refuses to overwrite an existing path. It preserves superseded bindings from prior roster versions as history; only rows marked as bound to the current roster must match its issuer and digest. Treat the export as sensitive identity data. Pass it to `scripts/reconcile_provider_audit_operator_reviews.py --oidc-identity-bindings private-report.json --expected-roster-sha256 SHA256`. The reconciler checks packet and receipt digests, receipt ID, reviewer role and ID, tenant, issuer, subject-to-actor binding, current-roster binding, and unchanged authorization/production flags. It rejects identity rows for receipts absent from the packet’s append-only supersession history. Only current receipt heads count toward `oidc_identity_reconciled`; prior receipt bindings remain available in the source API report as history.

The expected roster digest is operator-supplied, and the report explicitly leaves `roster_pin_origin_independently_verified` false. This is a digest comparison, not proof of who controls the pin, nor does the API verify offline receipt bytes. The report does not grant access, complete deployment, or satisfy audit-retention or data-rights gates.

### Signed roster provenance and rotation

An operator custodian can maintain a signed provenance chain for roster versions:

```sh
python scripts/provider_audit_roster_provenance.py create roster-v1.json \
  --private-key /secure/operator-roster-custody.pem \
  --custodian-id 'Security Custodian' --output roster-provenance-v1.json
python scripts/provider_audit_roster_provenance.py create roster-v2.json \
  --private-key /secure/new-operator-roster-custody.pem \
  --previous-private-key /secure/operator-roster-custody.pem \
  --custodian-id 'New Security Custodian' --previous-chain roster-provenance-v1.json \
  --output roster-provenance-v2.json
```

The signed chain binds each exact roster byte digest, issuer, audience, roster ID, custodian, custody key ID, and previous provenance digest. During key handoff, the new custodian signs the new record with the new key, and the prior custodian signs the same record with the previous key. Verification requires the separately pinned root public key and confirms the current roster file matches the chain head:

```sh
python scripts/provider_audit_roster_provenance.py verify roster-provenance-v2.json \
  --public-key /secure/operator-roster-custody.pub \
  --public-key-sha256 <externally-configured-key-digest> --roster roster-v2.json
```

Pass the same chain, current roster, root public key, root digest pin, and expected current roster digest to `scripts/reconcile_provider_audit_operator_reviews.py` using `--roster-provenance-chain`, `--roster`, `--roster-custody-public-key`, and `--roster-custody-key-sha256`. The report records the verified chain-head digest, depth, and latest custody key ID. The verifier marks `trust_key_pin_origin_independently_verified` false: an operator must establish and protect the root pin through an independent channel, and real production key custody remains unverified here.

For handoff and recovery, create one canonical custody package containing the signed chain, root public key, current roster digest, and chain head:

```sh
python scripts/provider_audit_roster_provenance.py package roster-provenance-v2.json \
  --root-public-key /secure/operator-roster-custody-root.pub \
  --roster roster-v2.json --output roster-custody-package.json
python scripts/provider_audit_roster_provenance.py verify-package roster-custody-package.json \
  --package-sha256 <digest-recorded-through-independent-channel> --roster roster-v2.json
```

The package contains no private key or reviewer subject list. Its digest must be recorded by two responsible custodians through a separate, access-controlled channel and recoverable from a separate failure domain. To rehearse recovery, restore the package, roster, and recorded digest into a clean directory, run `verify-package`, compare its result with the independently recorded digest, then run offline reconciliation against the restored package. Record who performed and witnessed the drill, when it ran, which backup was restored, and whether any mismatch occurred. On key rotation, include the prior custodian handoff signature in the new package before updating either independent record. Do not discard the prior key or package until the approved retention and recovery window has elapsed. Offline reconciliation accepts the package with `--roster-custody-package` and `--roster-custody-package-sha256` (and the current `--roster`); the supplied package digest remains an input whose independent custody is not established by this tool.

Capture a witnessed recovery as a signed review artifact with `scripts/provider_audit_roster_recovery_drill.py`. Start from [`provider-audit-roster-recovery-drill-claims-v1.json`](templates/provider-audit-roster-recovery-drill-claims-v1.json) and fill the drill, custodian, backup, and failure-domain identifiers. `create` also requires the restored custody package, its independently recorded digest, the restored roster, and a successful offline reconciliation output. It verifies those artifacts, derives the expected/restored package and roster digests, and adds digests for the package and reconciliation output as evidence:

```sh
python scripts/provider_audit_roster_recovery_drill.py create recovery-claims.json \
  --custody-package restored/roster-custody-package.json \
  --custody-package-sha256 <digest-from-independent-record> \
  --roster restored/roster.json \
  --reconciliation-report restored/reconciliation.json \
  --output recovery-drill.json
```

Have the primary custodian and a distinct witness independently sign the same record:

```sh
python scripts/provider_audit_roster_recovery_drill.py sign recovery-drill.json \
  --private-key /secure/primary-custodian.pem --signer-id '<primary-id>' \
  --signer-role primary_custodian --output primary-signature.json
python scripts/provider_audit_roster_recovery_drill.py sign recovery-drill.json \
  --private-key /secure/witness-custodian.pem --signer-id '<witness-id>' \
  --signer-role witness_custodian --output witness-signature.json
```

Add `--recovery-drill`, `--recovery-primary-signature`, `--recovery-primary-public-key`, `--recovery-primary-key-sha256`, and the corresponding `--recovery-witness-*` flags to offline governance reconciliation. `verify` checks both Ed25519 signatures against separately supplied public-key pins and validates that the result matches the recorded checks. A failed drill can still be signed and recorded, but must not be counted as a successful recovery. The signatures prove which keys signed the assertions; they do not independently prove that the named people performed the work or that the source backup truly came from a separate failure domain. Preserve the drill record, both signatures, public keys, and pin provenance as governance evidence.

Offline reconciliation can consume that artifact with `--recovery-drill`, `--recovery-primary-signature`, `--recovery-primary-public-key`, `--recovery-primary-key-sha256`, and the matching four `--recovery-witness-*` inputs. It requires an already verified custody package, matches the drill’s expected and restored package/roster digests to the current artifacts, then reports signature validity, reconciliation, and pass/fail separately. `recovery_drill_operator_observation_independently_verified` remains false because signatures authenticate claims but do not establish that the witnessed actions occurred as described.
