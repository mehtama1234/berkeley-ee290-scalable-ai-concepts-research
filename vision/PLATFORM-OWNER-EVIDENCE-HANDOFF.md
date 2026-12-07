# Platform owner evidence handoff

Use this checklist to route the evidence packet to the people who control the systems and records being reviewed. Assign real owner names and secure artifact locations out of band. Do not paste keys, credentials, tokens, private workload data, or private evidence into this repository.

| Packet category | Responsible owner | Evidence to supply | Local verification boundary |
| --- | --- | --- | --- |
| `issuer_jwks_control` | Identity provider owner | Approved issuer and JWKS configuration evidence, including the source of the configuration and its review date | Checks submitted byte digests and any configured issuer/JWKS bindings; does not prove the owner or configuration origin |
| `runtime_policy_claim_issuance` | Runtime identity or workload platform owner | Claim contract, workload identity and revision source, and a redacted sample or verifier report | Checks declared claims and bindings; does not grant a workload permission |
| `checkpoint_key_custody` | Checkpoint key custodian plus independent reviewer | Key custody, signer-role, rotation, revocation, and independent pin records; never provide private keys | Verifies signatures and key policy where supplied; does not establish physical custody or independent root origin |
| `provenance_registry_custody` | Provenance registry custodian | Exact registry, signed checkpoint, checkpoint signature, trust policy and digest, mount observation, and current-head pin | Checks byte binding, chain succession, path safety, and read-only observation when provided |
| `deployment_mount_observation` | Deployment/runtime operator | Workload and revision identity, resolved deployment configuration, observed mount report, and image digest | Checks supplied configuration and observation bindings; does not attest the deployment channel independently |
| `recovery_procedure_and_drill` | Recovery custodian | Approved recovery procedure, recovery trust policy, signed drill receipt, and observed restore result for the intended environment | Verifies the provided receipt and exact artifacts; a synthetic drill is mechanics-only |
| `signer_lifecycle_review` | Trust policy reviewer | Current lifecycle snapshot, complete append-only governance index, every indexed acknowledgement receipt and signature, reviewer public key/policy/pin, and reconciliation report | Requires the report to state `accepted_current` for the exact latest snapshot and complete indexed-proof coverage; owner must independently inspect and authenticate the source artifacts |

## Review sequence

1. Assign each responsible owner and confirm that the proposed evidence may be shared in the approved review channel.
2. Collect source artifacts in a controlled evidence root. Preserve original bytes and record the exact path, digest, and source owner. Use redacted attestations for secrets and private workload material.
3. For signer lifecycle review, rerun `scripts/reconcile_signer_rotation_review_acknowledgements.py` against the exact latest snapshot and governance index, supplying a signed proof for every indexed acknowledgement. Retain every input beside the generated report.
4. Build and verify the packet with `scripts/build_platform_owner_evidence_packet.py`, supplying the lifecycle snapshot, governance index, and every indexed signed acknowledgement proof. The packet retains those input references and reruns reconciliation at build and verify time; changed bytes, missing proofs, or a stale result fail closed. It does not independently authenticate the reviewer policy's root origin or establish evidence meaning.
5. Have the responsible platform owner review the source contents, source authority, expiry, and role separation before creating a signed, expiring accept or revoke receipt through `scripts/platform_owner_evidence_acceptance.py`.
6. Checkpoint and pin the acceptance registry using its documented workflow. Record a separate responsible decision for each production gate; the packet receipt alone opens none.

## Gate boundary

Keep production identity, authorization, data rights, private workload evidence, deployment, and recovery false until the responsible operators review or explicitly accept real environment evidence. A complete packet, a valid signature, a current lifecycle acknowledgement, or a successful synthetic test is not by itself production authorization. If an owner cannot supply a source, record it as missing and leave the related gate closed.
