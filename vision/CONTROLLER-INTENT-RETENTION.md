# Controller Intent Ledger Retention Verification

Use this verifier to check that a signed checkpoint covers the current controller intent ledger and that a signed retention attestation binds the checkpoint to a provider readback. It is read-only and never authorizes release or deployment.

## Inputs

Collect the controller ledger and its signed checkpoint, retrieved checkpoint artifact, checkpoint public key and independently recorded PEM digest, provider receipt evidence and signed provider readback observation, provider public key and independent digest, plus the signed custodian retention attestation and its public key and digest. For custodian-key ownership claims, also provide the complete custody receipt, signature, signing key, trust manifest, and its independently held digest.

Use `scripts/signer_rotation_controller.py checkpoint-ledger` to create a signed checkpoint after consumption. Retrieve the exact checkpoint from the external retention provider and keep its receipt and provider-signed observation beside it. Create the retention attestation with `scripts/external_audit_retention.py attest` only after checking those source artifacts and key pins.

## Verify the complete path

Run:

```sh
python3 scripts/verify_controller_intent_retention.py \
  --ledger /secure/controller/intent-ledger.jsonl \
  --checkpoint /secure/audit/intent-ledger-checkpoint.json \
  --retrieved-checkpoint /secure/audit/retrieved-checkpoint.json \
  --checkpoint-public-key /secure/audit/checkpoint-public.pem \
  --checkpoint-public-key-sha256 <independently-recorded-checkpoint-key-digest> \
  --attestation /secure/audit/retention-attestation.json \
  --provider-receipt-evidence /secure/audit/provider-receipt.json \
  --provider-observation /secure/audit/provider-observation.json \
  --provider-public-key /secure/audit/provider-public.pem \
  --provider-public-key-sha256 <independently-recorded-provider-key-digest> \
  --attestor-public-key /secure/audit/custodian-public.pem \
  --attestor-public-key-sha256 <independently-recorded-custodian-key-digest>
```

The verifier checks the ledger hash chain, checkpoint signature and key pin, and requires the checkpoint to cover the **current complete ledger**. A checkpoint with valid later appends is rejected by this workflow until a new checkpoint is made. It then verifies the retrieved artifact, provider-signed readback observation, source-bound retention attestation, current retention window, and distinct custodian signature. Expired retention is a verification failure. Changed retrieved bytes, substituted provider evidence, or a mismatched custodian public-key pin also fail. Add `--custody-receipt`, `--custody-signature`, `--custody-signer-public-key`, `--custody-trust-manifest`, and `--custody-trust-manifest-sha256` together to verify the custodian signing-key ownership receipt.

The JSON output reports local ledger integrity, current-ledger checkpoint coverage, retention-attestation validity, provider signature verification, custodian key custody, and independent-verification states separately. A valid provider signature authenticates the signing key's statement; it does not independently prove provider identity or that the object will remain retained. `external_anchor_independently_observed` and `provider_retention_independently_verified` remain false because this tool has no independent view into the provider's control plane. Preserve provider and custodian evidence in the organization's separate audit system and have its responsible owner review that evidence.

All authorization outputs remain false. A valid report is audit evidence only; it does not grant production access, held-out access, or deployment permission.

For the responsible provider/audit owner evidence request and key-custody requirements, see [External Audit Owner Evidence Handoff](EXTERNAL-AUDIT-OWNER-HANDOFF.md).

Before running this verifier on an owner response, create and verify its role-indexed, digest-pinned file inventory with `scripts/external_audit_evidence_inventory.py`. The inventory requires each expected evidence role to be either an exact file or an explicit owner-attributed unknown; complete inventory status does not prove content validity or external retention.

When all roles are present, `scripts/verify_external_audit_evidence_package.py` resolves the files by role, validates the secret-free provider intake, and cross-checks its provider ID, signing-key digest, object identity, receipt ID, and minimum retention period against the signed retention artifacts. It requires an independently recorded inventory digest and key/trust pins. An optional signed pin-origin reviewer sidecar can bind the exact inventory and four pins to source references under a separately pinned reviewer policy. The report separates `reviewer_receipt_verified` from `pin_origin_independently_verified`, which remains false because the verifier does not authenticate those source references. Provider identity and retention also remain unverified; see [External Audit Owner Evidence Handoff](EXTERNAL-AUDIT-OWNER-HANDOFF.md) for the command and interpretation.

The operator trial status command accepts the same package and pin inputs. It reports internal package validity separately from provider identity and retention, which remain false until separately confirmed by responsible external reviewers.
