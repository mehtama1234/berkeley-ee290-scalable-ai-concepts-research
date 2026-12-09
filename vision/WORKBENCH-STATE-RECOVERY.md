# Workbench State Backup and Recovery

**Status: local procedure, not a production disaster-recovery service.** This procedure protects reviewable decision records, their SQLite audit history, and tenant-private evidence from accidental local loss. It does not provide an external trust anchor, encryption, off-site replication, or a recovery-time guarantee.

The Workbench decision-store runtime pins its SQLite parent directory through `/proc/self/fd` while opening writable and read-only connections; run that service on Linux with procfs mounted. The checkpoint verifier and backup procedure use the same pinned parent for read-only verification and online snapshot. This prevents parent-path substitution during SQLite open/WAL handling and keeps checkpoint comparison within one database connection. It does not prevent a same-UID actor with write access to the owner-only database directory from replacing the final database entry, and it is not production custody protection.

## Repeatable local recovery drill

Run `python3 scripts/e2e_workbench_recovery_smoke.py` to exercise the documented CLI sequence with disposable synthetic state. The main Workbench CI workflow runs the same drill on every push and pull request. The drill creates a local audit event, five explicitly synthetic production-gate reviews, two open trial-rights/custody reviews with their exact role attribution, one prior restore-acceptance event, valid tenant-private evidence, local and tenant-partitioned orchestrator files, and a detached audit checkpoint; it then invokes the real `backup`, `verify`, `restore`, and tenant-mapping checker commands in subprocesses. It checks the separately passed archive digest, restored audit chain and checkpoint, append-only restore-acceptance history, owner-tenant evidence reads and different-tenant denial, and byte-for-byte copies of private evidence and orchestrator state. After restore, it reads both review classes through their API handlers: production access and evidence-byte verification remain false, trial reviews remain open, and data-rights verification and held-out execution authorization remain false. The archive, key, checkpoint, identity export, mapping, and restore destination live in a temporary directory and are removed when the command exits. This checks local mechanics only: it neither uses nor validates production data, identity-provider mapping, encryption, retention, off-site custody, recovery time, or live service cutover.

## Contents and boundary

The bundle contains:

- the Workbench decision database, captured with SQLite's online backup API so committed WAL data is included;
- the full configured `AETHERSTACK_PRIVATE_EVIDENCE_ROOT`, including evidence objects, receipts, and deletion tombstones;
- a manifest with path, size, and SHA-256 for every bundled file, plus the audit-chain verification result.
- optionally, a detached audit checkpoint. Pass both `--audit-checkpoint` and `--audit-key-file` to backup creation; the checkpoint is checked against the transaction-consistent database snapshot before packaging. `verify` and `restore` require the separate key when this component is present.

When `--trial-registrations-root` is supplied, the bundle also contains SHA-256-addressed frozen matched-trial protocol bundles, including tenant-derived namespace directories. The backup validator requires each tenant namespace hash to agree with the manifest stored for its protocol bundles. The directory must exist; backup validates each protocol against its directory digest and manifest, and restore repeats those checks before publishing the destination. The manifest continues to state that data rights are unverified and held-out execution is unauthorized; backing up a registration does not approve or authorize a trial. New bundles use backup schema v3; the verifier and restore path still accept existing v2 bundles.

When `--curriculum-queue` is supplied, it also includes that configured queue, its adjacent `flywheel_failure_traces.jsonl`, and matching files under the adjacent `tenants/<namespace>/` directories. This covers the local Flywheel orchestrator's durable deduplication and review records. The tool only includes these named files; other files in the state directory are not captured.

Trial registration and orchestrator state discovery now lists each directory through a pinned descriptor, classifies entries without following symlinks, and enforces entry-count limits. Frozen registration protocol, manifest, and preregistration reads use stable no-follow file descriptors with 8 MiB, 1 MiB, and 64 KiB limits respectively. Orchestrator discovery only includes the configured queue and trace names at the root and tenant namespace levels. If a directory is replaced during discovery, the operation fails closed instead of following the replacement.

Private evidence backup discovery also walks by opening each directory without following symlinks, with a 64-level depth limit and 100,000 total entry limit. Each content-addressed object is hashed through a stable bounded descriptor; subsequent archive streaming repeats a no-follow open and verifies the exact inventory digest. A directory replaced between listing and descent aborts backup creation.

Private evidence verification now requires the live store layout: the configured root must exist, each top-level tenant namespace is exactly the lowercase SHA-256 namespace used by `PrivateEvidenceStore`, and each namespace contains only flat content-addressed objects, validated receipts, and deletion tombstones. A missing mount now fails backup instead of silently producing an archive without private evidence. Objects must match their SHA-256 filenames and pinned evidence-record schema; each object must have one matching receipt, whose record ID, evidence class, and review agree with the object. Tombstoned hashes cannot retain live objects or receipts, and tombstones survive restore to prevent evidence resurrection. Both archive verification and restore check these invariants before reporting success or publishing restored state. A restore smoke reopens the result through `PrivateEvidenceStore` and verifies the evidence is available to its owner and unavailable to a different tenant. This checks namespace mechanics; because tenant IDs are hashed, it cannot prove the operator has restored the right tenant-to-identity mapping.

During backup creation, each discovered component is hashed through a bounded, stable no-follow read. The archiver reopens it through a no-follow descriptor and checks the streamed bytes against the inventory digest; a changed, replaced, oversized, symlinked, or non-regular component aborts the backup rather than publishing a mismatched archive. The backup still requires quiescing writers for a cross-component point-in-time snapshot.

Verification and restore open the supplied archive once through a bounded no-follow descriptor and stage it in a private temporary directory before their multi-pass tar checks and extraction. Both workflows reuse that same staged archive for manifest validation, database/checkpoint extraction, and the final archive digest. If the source changes or its path is redirected during staging, the operation fails closed. Staging needs temporary disk space up to the archive size limit (2 GiB); this does not remove the need for an independently recorded digest or encryption.

The tool rejects a broken audit chain, symlinks, content-addressed evidence whose bytes do not match its filename, malformed manifests, unsafe archive paths, and restored databases whose audit chain fails verification. It refuses an existing backup file or restore destination; restore publication uses Linux `renameat2` with no-replace semantics and fails closed if that operation is unavailable. Files are written with owner-only permissions where the platform supports POSIX modes.

Detached audit checkpoint key and artifact reads/writes walk each directory component through open directory descriptors with no-follow flags. Verification reads a bounded regular checkpoint file from its already-open descriptor, so replacing a parent path with a symlink cannot redirect key or checkpoint access between a path check and the file operation. Audit verification for checkpoint creation and checking also uses SQLite `mode=ro` with `query_only`; it bypasses the Workbench store connector that initializes tables and WAL state.

The archive contains tenant data in plaintext. Store it only in an approved encrypted location with restricted access. Its hashes detect accidental changes; an attacker who can rewrite the archive can also rewrite the manifest. They do not replace a signature or independently retained audit anchor.

## Anchor the audit history outside the database

The SQLite hash chain detects edits that break its links. It cannot detect a database owner who rewrites every event and recomputes every hash. Create a detached HMAC checkpoint at a review boundary and retain both the checkpoint and the key in separately controlled stores. The checkpoint contains only a timestamp, event count, tail hash, and HMAC; it contains no tenant event details. The key file must contain at least 32 random bytes and have owner-only permissions. The destination must be a new file; the tool refuses to overwrite a checkpoint.

Create a key in a restricted secret location and a checkpoint in the approved audit retention location:

```sh
(umask 077; set -o noclobber; openssl rand 32 > /approved/secret-store/aetherstack-audit.key)
python3 scripts/audit_checkpoint.py create \
  --database /var/lib/aetherstack/aetherstack_decisions.sqlite3 \
  --key-file /approved/secret-store/aetherstack-audit.key \
  --checkpoint /approved/immutable-audit/aetherstack-audit-000001.json
```

Retain the key separately from the database operator and retain each checkpoint in append-only or otherwise independently controlled storage. Verify a restored or live database against the checkpoint:

```sh
python3 scripts/audit_checkpoint.py verify \
  --database /var/lib/aetherstack/aetherstack_decisions.sqlite3 \
  --key-file /approved/secret-store/aetherstack-audit.key \
  --checkpoint /approved/immutable-audit/aetherstack-audit-000001.json
```

Verification checks the local chain, checkpoint HMAC, and that the database still contains the exact checkpointed tail, while allowing later appended events. A valid checkpoint only anchors the history up to its recorded event count. It does not establish truth of event details, key custody, retention, or production readiness. If the key and checkpoint are held by the same party who controls the database, the independent tamper-evidence benefit is lost.

## Make and verify a backup

Stop or quiesce Workbench and orchestrator writes while collecting a cross-component snapshot. SQLite's database snapshot is transaction-consistent, but private evidence and orchestrator JSONL files are separate filesystem stores; a write between component copies can otherwise produce a mixed-time bundle.

```sh
python3 scripts/workbench_state_backup.py backup \
  --database /var/lib/aetherstack/aetherstack_decisions.sqlite3 \
  --private-evidence-root /var/lib/aetherstack/private-evidence \
  --trial-registrations-root /var/lib/aetherstack/registrations \
  --curriculum-queue /var/lib/aetherstack/rlvr_curriculum_queue.jsonl \
  --audit-checkpoint /approved/immutable-audit/aetherstack-audit-000001.json \
  --audit-key-file /approved/secret-store/aetherstack-audit.key \
  --output /approved/encrypted-backups/aetherstack-state-2026-12-05.tar
```

The command prints the archive SHA-256 and verified audit event count. Copy the archive and that digest to separate approved records. Do not place the bundle in the repository, a public static-data directory, or an unencrypted shared folder.

Verify a copied archive without writing any state:

```sh
python3 scripts/workbench_state_backup.py verify \
  --archive /approved/encrypted-backups/aetherstack-state-2026-12-05.tar \
  --audit-key-file /approved/secret-store/aetherstack-audit.key \
  --expected-sha256 RECORDED_SHA256_FROM_BACKUP_OUTPUT
```

This compares the copied archive with the separately recorded digest, then rechecks every file hash and the SQLite audit chain. It prints the archive digest and component counts. Keep the expected digest in a separate trusted record; a digest stored beside the archive is not an independent trust anchor. Verify recoverability by restoring into a new, empty directory:

```sh
python3 scripts/workbench_state_backup.py restore \
  --archive /approved/encrypted-backups/aetherstack-state-2026-12-05.tar \
  --audit-key-file /approved/secret-store/aetherstack-audit.key \
  --destination /var/tmp/aetherstack-restore-check
```

The restore command checks each manifest entry, re-verifies the audit chain, content-addressed evidence, and frozen trial protocols, and leaves the restored files in the chosen new directory. With orchestrator state included, it restores those files under `orchestrator-state/` while preserving their relative paths. Frozen protocols are restored under `trial-registrations/<protocol-sha256>/`. Point stopped services at the restored locations for an operator-reviewed recovery check; do not overwrite live state as part of the verification.

## Reconcile restored tenant identities

Private evidence folders use `SHA256(tenant_id)` as their directory name. The hash is an isolation key, not a reversible identity mapping. Before a restored vault is attached to a team-mode service, the **identity owner** must compare every tenant ID to the reviewed identity-provider export and create an owner-only mapping file outside the repository. The file includes the export reference and SHA-256, the identity-owner review reference/time, and the exact tenant IDs:

```json
{
  "schema": "aetherstack.private-tenant-restore-map/1",
  "identity_source": {
    "reference": "change-record:restore-42/identity-export",
    "sha256": "<64 lowercase hex characters>"
  },
  "review": {
    "role": "aetherstack:gate:identity",
    "reviewer_reference": "identity-owner:review-17",
    "reviewed_at": "2026-12-06T12:00:00Z"
  },
  "tenants": [
    {"tenant_id": "<exact tenant ID from the reviewed export>"}
  ]
}
```

The angle-bracket values are placeholders. Keep the completed file mode `0600`; it contains sensitive identity data. Validate exact namespace coverage and the restored vault contents without printing tenant IDs:

```sh
chmod 0600 /approved/restore-inputs/tenant-map.json
python3 scripts/check_private_tenant_restore_map.py \
  --private-evidence-root /var/tmp/aetherstack-restore-check/private-evidence \
  --mapping /approved/restore-inputs/tenant-map.json
```

The command rejects duplicate tenant IDs, missing or extra namespaces, malformed hashed directories, and evidence-store integrity failures. Its output records the map and identity-export hashes plus counts without printing tenant IDs. It does not authenticate the export or reviewer, establish that the mapped IDs are entitled to the contents, or grant access. Record the output with the restore change record, then have the identity owner attest that the mapping was compared to the cited export. The report explicitly leaves identity mapping unverified and production/held-out authorization false.

## Human restore acceptance

Treat restore as accepted only after these owners record their own evidence in the incident/change record; the local checker is a mechanics check, not an approval engine:

| Owner | Required evidence |
|---|---|
| Backup custodian | Archive reference and SHA-256 match an independently held record; encrypted destination, access policy, retention, and key recovery are identified. |
| Audit custodian | Detached checkpoint and separately held HMAC key verify the restored chain; the checkpoint source and custody are recorded. |
| Identity owner (`aetherstack:gate:identity`) | Tenant IDs in the private mode-`0600` map were reconciled to a reviewed export; exact namespace coverage output is attached. |
| Service owner | Restore was tested in an isolated destination; evidence reads were checked for owner and non-owner tenants; rollback target and recovery time are recorded. |
| Decision owner / data steward | Any workload, data-rights, or held-out use remains separately reviewed; restore itself is not approval to ingest or execute a trial. |

The owner records must include reviewer reference, UTC time, result, and evidence reference. A failed or incomplete row means the restored copy remains an isolated recovery artifact. Restore acceptance does not change the production readiness checklist or authorize held-out access.

The API can retain those stage statements as tenant-scoped audit events. Use one UUID `restore_id` for the recovery instance. `POST /api/v1/restore-acceptances/{restore_id}/{stage}` accepts the statement fields in [`restore-acceptance-v1.schema.json`](schemas/restore-acceptance-v1.schema.json); the caller must have both `aetherstack:write` and the stage-specific role below. `GET /api/v1/restore-acceptances/{restore_id}` returns the complete append-only history and latest status per stage for the authenticated tenant.

| Stage | Required role |
|---|---|
| `archive_custody` | `aetherstack:gate:recovery` |
| `audit_checkpoint_custody` | `aetherstack:gate:audit` |
| `tenant_identity_mapping` | `aetherstack:gate:identity` |
| `isolated_service_restore` | `aetherstack:gate:deployment` |
| `data_rights_separation` | `aetherstack:trial:data-steward` |
| `decision_owner_acceptance` | `aetherstack:trial:decision-owner` |

Each event binds the `restore_id`, stage, reviewer subject, role, status, scope, rationale, and evidence reference/hash into the existing audit chain. A later `blocked` event changes the latest checklist value but does not erase earlier statements. `owner_checklist_complete` means only that the latest status at every listed stage is `accepted`; acceptance events do not perform a restore or approve live cutover, and they never change `production_access_granted`, data-rights verification, or held-out authorization, which remain false.

After extraction, orchestrator-state discovery uses descriptor-based directory listings, rejects symlinks and special files, and enforces the same 64-level depth and 100,000-entry limits used for private-tree backup discovery. This check protects the later restore publication step from following an unexpected namespace substitution; it does not extend the boundary to privileged or same-UID actors that can mutate the private staging area.

The matched-trial readiness checker also reads source protocol and preregistration inputs with bounded stable no-follow descriptors before it freezes a bundle. Oversized, symlinked, non-regular, or changing inputs fail closed. This protects local intake mechanics only; it does not grant data rights, operator identity, or held-out execution authorization.

## Before production use

This tool does not back up worker state, deployment configuration, identity-provider configuration, or external object stores. It has no encryption key management, scheduled retention, off-site replication, signed manifests, automated live cutover, or production restore drill. A production operator must define the full system inventory, encrypted destination, access policy, retention, backup cadence, restore owner, recovery point/time objectives, key recovery, and a tested service cutover before treating the platform as recoverable in production. Keep these gates separate from the local software procedure.

The Visionary Workbench now includes a Restore acceptance panel for these stages. Operators enter the shared restore UUID from the recovery change record and load the tenant-scoped audit history. The API's `can_record` value, derived from the authenticated OIDC roles and team-mode API, controls which stage forms appear. Static/offline preview does not infer acceptance and exposes no append actions. The panel records scoped rationale and evidence references, and makes clear that checklist completion does not grant production or held-out access.

## Export and verify a recovery handoff packet

From the authenticated Workbench Restore acceptance panel, load the shared restore UUID and download its JSON packet. The equivalent tenant-scoped endpoint is `GET /api/v1/restore-acceptances/{restore_id}/packet`; it returns the append-only statements, latest stage summary, server audit-chain verification result, terminal audit hash, and explicit false production/held-out authorization and live-cutover fields. Its schema and offline verifier reject a packet that interprets a completed owner checklist as live cutover approval. Treat the download as sensitive: it contains tenant identity, reviewer subjects, rationales, and evidence references.

Verify packet consistency offline:

```sh
python3 scripts/verify_restore_acceptance_packet.py /approved/recovery/restore-acceptance-<uuid>.json
```

The verifier recomputes the canonical packet digest, each included event hash, consecutive event links where available, and the stage/checklist summaries. To anchor the export to the detached HMAC checkpoint, also supply the restored decision database and the separately held checkpoint and owner-only key:

```sh
python3 scripts/verify_restore_acceptance_packet.py \
  /approved/recovery/restore-acceptance-<uuid>.json \
  --database /var/tmp/aetherstack-restore-check/decision.sqlite3 \
  --checkpoint /approved/recovery/audit-checkpoint.json \
  --key-file /approved/secret-store/aetherstack-audit.key
```

This combined check succeeds only when the checkpoint HMAC and database chain validate and the checkpoint count and terminal hash exactly match the packet's export anchor. Keep checkpoint/key custody separate from the packet reviewer. A bare packet digest detects edits but does not authenticate who issued the packet; do not represent it as a signature. The packet and every verification route leave production access and held-out execution unauthorized.
