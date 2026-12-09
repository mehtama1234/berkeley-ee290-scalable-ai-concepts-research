# Per-attempt cost ledger workflow

The Workbench decision metric uses attributable cost per accepted, on-time task. Each attempted task under each of the three policies must provide six nonnegative USD components: model inference, tool execution, evaluation, human review, infrastructure, and other. Their sum must match `spend_usd` within the API's numeric tolerance.

## Prepare and attach the source manifest

Write one manifest containing exactly one entry for each task, policy, and attempt in the decision export. The historical v1 contract is [`attempt-cost-evidence-manifest-v1.schema.json`](schemas/attempt-cost-evidence-manifest-v1.schema.json). Version 2 adds a pinned source reference and allocation basis in [`attempt-cost-evidence-manifest-v2.schema.json`](schemas/attempt-cost-evidence-manifest-v2.schema.json). Version 3 in [`attempt-cost-evidence-manifest-v3.schema.json`](schemas/attempt-cost-evidence-manifest-v3.schema.json) adds a JSON Pointer to a numeric USD claim. For preregistered recommendation checks, use v4 in [`attempt-cost-evidence-manifest-v4.schema.json`](schemas/attempt-cost-evidence-manifest-v4.schema.json): each component row records resource, unit, measured quantity, unit rate, and a JSON Pointer into the source-pinned rate card. Each entry still repeats the attempt's `spend_usd` and `cost_breakdown`; component amounts must sum to the component amount.

Each component row names a local or tenant-private source reference and SHA-256 plus a short `allocation_basis`. V3/v4 `source_json_pointer` must resolve to the exact numeric `amount_usd` in its pinned UTF-8 usage source. V4's `rate_card_json_pointer` must resolve to an object with the exact `resource`, `unit`, and `unit_cost_usd`; the verifier checks `quantity × unit_rate_usd = amount_usd` and matches the card digest to the preregistered input manifest. The attach command checks each source and requires `--registered-rate-card-sha256` for v4. Decision-outcome preflight rechecks the rate card against the frozen trial-input manifest and blocks measured prediction eligibility unless every attempt reconciles. It does not interpret arbitrary invoices, confirm that reported usage is truthful, or decide whether an allocation is fair; a cost owner and trial analyst must review those issues. V1-v3 remain readable for historical and exploratory records, but they do not satisfy the v4 rate application gate.

Place the manifest under `data/evidence/` or `data/exports/`, then attach it to a copy of the decision export:

```sh
python scripts/attach_attempt_cost_manifest.py \
  --record data/exports/decision-draft.json \
  --manifest data/evidence/attempt-cost-manifest.json \
  --reference data/evidence/attempt-cost-manifest.json \
  --output data/exports/decision-source-pinned.json
```

The command rejects duplicate JSON keys, invalid manifest schema, missing or extra task/policy/attempt entries, value mismatches, missing/unreadable/hash-mismatched component sources, unsafe references, and conflicting pre-existing pins. It writes a new owner-only output file and never overwrites the input. The output includes the manifest reference and SHA-256 on every attempt; submit that file to the Workbench.

For a v4 manifest, add `--registered-rate-card-sha256 <digest>` using the `cost_rate_card` digest from the verified trial-input manifest. This is the frozen registration pin, not a digest copied from the cost manifest itself.

For v3, retain the provider's amount field and point directly to it. For example, if a permitted provider export contains:

```json
{"invoice_id":"redacted-provider-invoice","line_items":[{"usage":"model tokens","amount_usd":1.25}]}
```

the component row can use `source_json_pointer: "/line_items/0/amount_usd"` and `amount_usd: 1.25`, with the source file's SHA-256. The pointer verifies the amount recorded in those bytes. V4 additionally records the provider's usage quantity and points to the matching resource/unit/rate row in the preregistered card. Neither version certifies provider authenticity.

At outcome review, the verifier re-hashes the manifest, usage sources, and rate card; validates the schema; and checks every entry against the task record. The source hash reader walks parent directories through open descriptors without following links, reads only regular files within the 32 MiB bound, and fails closed if the opened file changes during hashing. The pins prove which source bytes support the submitted ledger, not that the source is truthful, rates were authorized, or human/infrastructure allocations were independently reviewed. Those remain explicit operator responsibilities. V1-v3 remain accepted for exploratory and historical records; a preregistered prediction check requires v4 quantities and rate-card reconciliation.
