# Controller Fetch Identity Administrator Handoff

**Purpose:** collect the external identity-provider evidence needed for the signed `controller_fetch_identity_acceptance` receipt and verify the live read-only token path. This is an operator worksheet, not an authorization. Use a non-production environment and synthetic/public records until all relevant owners approve otherwise.

## Owners and evidence package

The identity administrator owns issuer configuration and token claims. The Workbench operator owns the deployed API configuration and audit export. The controller operator owns the short-lived token delivery and live fetch. Keep the evidence package access-controlled; include references, timestamps, and SHA-256 digests, never bearer tokens, client secrets, or private signing keys.

| Acceptance field | Identity administrator supplies | Independent live check |
|---|---|---|
| Environment and reviewer | Environment identifier; administrator identity and review timestamp | Match the environment configured on the controller and the signed receipt reviewer |
| Issuer and JWKS URL | Discovery document URL and captured document; exact `issuer`, `jwks_uri`; approved signing algorithms and key rotation/removal procedure | Require HTTPS; compare exact URLs with the API/controller configuration. Confirm the endpoint serves current keys and the documented removed-key behavior |
| Audience | API resource registration showing the exact access-token audience | Decode claims locally without logging the token; verify one exact `aud` value and successful API validation |
| Service subject | Service principal/client registration and the exact stable `sub` expected for this controller | Make an authenticated `GET /api/v1/production-gates`; the response identity must show that subject |
| Tenant namespace | Trusted issuer-side organization-to-`tenant_id` mapping and approved tenant identifier | The response tenant namespace must equal SHA-256 of that tenant identifier; do not put raw tenant IDs in public reports |
| Role set | Issuer-side mapping showing this principal receives only `aetherstack:read` for this API | The response role list must be exactly `['aetherstack:read']`; any write/admin role fails acceptance |
| Token lifetime | Client/token policy showing maximum lifetime of 300 seconds for this service audience | The API response reports observed lifetime; verify it is positive and no greater than 300 seconds |
| Revocation procedure | Versioned runbook and evidence for disabling the service principal/client, removing a compromised signing key, cache expiry (60 seconds), and behavior during issuer/JWKS outage | Exercise in a non-production tenant: disabled subject is rejected; removed key is rejected after JWKS refresh; unavailable JWKS fails closed |
| Secret delivery | Secret-manager item reference, owner, access policy, rotation schedule, and workload mount/injection configuration | Verify the controller obtains a short-lived token at runtime; inspect configuration and logs for absence of token contents |

For every row, record source reference, exact digest where bytes are available, observation time, owner, and any limitation. Discovery and JWKS captures establish what those endpoints returned at capture time; they do not prove provider control, correct human assignment, or future behavior. Ask the identity administrator to attest those facts in the signed receipt only after reviewing the evidence.

## Live controller check

Run the existing receipt verifier with the receipt, its signature/public key, independently pinned trust manifest, exact runbook bytes/version, environment, issuer, JWKS URL, audience, service subject, and tenant ID. The command and flags are documented in [Operator Trial: Start Here](OPERATOR-TRIAL-START-HERE.md#read-only-controller-fetch-identity).

For a local mechanics check without contacting an issuer or Workbench, run `python3 -m pytest -q app/backend/tests/test_controller_fetch_identity_acceptance.py app/backend/tests/test_operator_trial_status_summary.py app/backend/tests/test_signer_rotation_controller.py app/backend/tests/test_controller_fetch_identity_e2e.py`. The end-to-end synthetic fixture carries a signed acceptance through status generation and controller intent creation/consumption against a mocked gate export, then verifies a consumed ledger through a signed checkpoint and mocked provider-retention readback. It requires a current checkpoint to cover the complete ledger and reports independent external retention as false. Between creation and consumption it also changes the receipt bytes, revokes its trust-manifest signer, changes the revocation runbook, and alters the live tenant or role; every drift case must fail before a ledger is written. This confirms code paths only; it is not evidence of a real provider, deployed secret manager, audit retention, or production identity.

Then exercise both controller transitions against the intended Workbench environment: `create` a synthetic decision intent and `consume` it. Both must fetch the gate endpoint over HTTPS using the injected short-lived service token. Preserve the controller output, Workbench audit export/checkpoint containing `production_gate.export_read`, request timestamp, and a redacted token-claim summary. Confirm the audit event binds issuer, subject, tenant scope, method, and resource without recording credentials. Repeat the negative checks for wrong audience, wrong tenant, extra role, expired/overlong token, revoked subject, and JWKS outage; each must fail closed.

Receipt verification and a successful live request prove local policy matching and observed API behavior for that run. They do not independently prove the issuer-side evidence, secret-manager custody, protected audit retention, production readiness, or deployment approval. Keep production identity, authorization, and deployment gates false until their separate responsible owners review and accept their own evidence.

## Handoff completion record

- Identity administrator and reviewer:
- Workbench/controller environment:
- Receipt ID and SHA-256:
- Evidence package reference and SHA-256:
- Live `create` / `consume` observations and audit checkpoint reference:
- Negative checks completed and results:
- Unresolved exceptions and owner:
- Explicitly accepted limits and expiry/review date:

Missing evidence remains missing; do not substitute local fixtures or synthetic keys for issuer-side proof.
