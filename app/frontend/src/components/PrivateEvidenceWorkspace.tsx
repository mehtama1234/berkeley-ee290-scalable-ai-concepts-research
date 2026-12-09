import { useCallback, useEffect, useRef, useState } from "react";
import { apiFetch, base, isApiLive } from "../api/client";

type EvidenceReceipt = {
  record_id: string;
  evidence_class: string;
  record_sha256: string;
  decision_source_reference: string | null;
  source_check: { status: string };
  review: { review_status: string; claims_allowed: boolean };
  created_at: string;
};

type EvidenceComparison = {
  left_record_id: string;
  right_record_id: string;
  left_source_check: { status: string };
  right_source_check: { status: string };
  dimensions_compatible: boolean;
  eligible_for_decision_review: boolean;
  mismatches: string[];
  eligibility_blockers: string[];
  limitations: string[];
};

type WorkspaceAction =
  | "import_bundle"
  | "reconcile_bundle"
  | "verify_retention"
  | "import_file"
  | "compare"
  | "download"
  | "delete";

const MAX_BUNDLE_ARTIFACTS = 64;
const MAX_BUNDLE_BYTES = 4 * 1024 * 1024;
const SHA256_RE = /^[0-9a-fA-F]{64}$/;

function normalizeSha256(value: string): string | null {
  const trimmed = value.trim();
  return SHA256_RE.test(trimmed) ? trimmed.toLowerCase() : null;
}

type ReconciliationHistory = {
  tenant_id: string;
  bundle_sha256: string;
  audit_chain_integrity: string;
  current_policy_sequence: number | null;
  current_policy_sha256: string | null;
  attempts: Array<{
    audit_id: number;
    occurred_at: string;
    actor_sub: string;
    audit_event_sha256: string;
    audit_event: {
      audit_id: number;
      occurred_at: string;
      actor_sub: string;
      tenant_id: string;
      action: string;
      record_id: string;
      previous_hash: string;
      details: Record<string, unknown>;
      event_hash: string;
    };
    attempt_sequence: number;
    attempt_sha256: string;
    outcome: "accepted" | "rejected";
    reason_code: string | null;
    report_sha256: string | null;
    preregistration_id: string;
    preregistration_sha256: string;
    policy_sequence: number | null;
    policy_sha256: string | null;
    is_latest_attempt: boolean;
    current_basis_matched: boolean;
    status: "current" | "stale";
  }>;
  attempt_count_total: number;
  attempt_count_returned: number;
  history_truncated: boolean;
  before_audit_id: number | null;
  next_before_audit_id: number | null;
  has_older_attempts: boolean;
  evidence_use_authorized: false;
  held_out_execution_authorized: false;
  production_access_granted: false;
};

function toBase64(bytes: Uint8Array) {
  let binary = "";
  const chunkSize = 0x8000;
  for (let offset = 0; offset < bytes.length; offset += chunkSize) {
    binary += String.fromCharCode(...bytes.subarray(offset, offset + chunkSize));
  }
  return btoa(binary);
}

async function sha256(bytes: ArrayBuffer) {
  return Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256", bytes)))
    .map((value) => value.toString(16).padStart(2, "0")).join("");
}

function canonicalJson(value: unknown): string {
  if (Array.isArray(value)) return `[${value.map(canonicalJson).join(",")}]`;
  if (value && typeof value === "object") {
    const entries = Object.entries(value as Record<string, unknown>).sort(([left], [right]) => left < right ? -1 : left > right ? 1 : 0);
    return `{${entries.map(([key, item]) => `${JSON.stringify(key)}:${canonicalJson(item)}`).join(",")}}`;
  }
  return JSON.stringify(value);
}

function ProviderReviewBundleWorkflow({ busy, activeAction, beginAction, endAction, setMessage, canVerifyRetention }: {
  busy: boolean;
  activeAction: WorkspaceAction | null;
  beginAction: (action: WorkspaceAction) => boolean;
  endAction: () => void;
  setMessage: (value: string) => void;
  canVerifyRetention: boolean;
}) {
  const [bundleDigest, setBundleDigest] = useState("");
  const [preregistrationId, setPreregistrationId] = useState("");
  const [reviewArtifact, setReviewArtifact] = useState("provider-review.json");
  const [rightsManifestArtifact, setRightsManifestArtifact] = useState("");
  const [rightsManifestDigest, setRightsManifestDigest] = useState("");
  const [captureManifestArtifact, setCaptureManifestArtifact] = useState("");
  const [captureManifestDigest, setCaptureManifestDigest] = useState("");
  const [identityKeyArtifact, setIdentityKeyArtifact] = useState("");
  const [identityManifestArtifact, setIdentityManifestArtifact] = useState("");
  const [identityManifestDigest, setIdentityManifestDigest] = useState("");
  const [revocationReceiptArtifact, setRevocationReceiptArtifact] = useState("");
  const [revocationSignatureArtifact, setRevocationSignatureArtifact] = useState("");
  const [result, setResult] = useState<Record<string, unknown> | null>(null);
  const [history, setHistory] = useState<ReconciliationHistory | null>(null);
  const [historyPages, setHistoryPages] = useState<ReconciliationHistory[]>([]);
  const [historyBusy, setHistoryBusy] = useState(false);
  const [historyAction, setHistoryAction] = useState<"load" | "older" | null>(null);
  const historyPendingRef = useRef(false);
  const historySequenceRef = useRef(0);
  const [providerBundleDigest, setProviderBundleDigest] = useState("");
  const [retentionReceiptArtifact, setRetentionReceiptArtifact] = useState("retention-receipt.json");
  const [retentionSignatureArtifact, setRetentionSignatureArtifact] = useState("retention-signature.json");
  const [retentionCheckpointArtifact, setRetentionCheckpointArtifact] = useState("checkpoint.json");
  const [retentionExportArtifact, setRetentionExportArtifact] = useState("history-export.json");
  const [retentionPublicKeyArtifact, setRetentionPublicKeyArtifact] = useState("retention-service-public.pem");
  const [retentionPublicKeySha256, setRetentionPublicKeySha256] = useState("");
  const [retentionServiceId, setRetentionServiceId] = useState("");
  const [lastSeenArtifact, setLastSeenArtifact] = useState("");
  const [retentionResult, setRetentionResult] = useState<Record<string, unknown> | null>(null);

  async function loadHistory(digest: string, beforeAuditId?: number, append = false, allowSupersede = false) {
    if (!allowSupersede && historyPendingRef.current) return;
    const normalizedDigest = normalizeSha256(digest);
    if (!normalizedDigest) {
      historySequenceRef.current += 1;
      setHistory(null);
      setHistoryPages([]);
      setMessage("Enter a 64-character hexadecimal SHA-256 bundle digest to inspect reconciliation history.");
      return;
    }
    const sequence = ++historySequenceRef.current;
    historyPendingRef.current = true;
    setHistoryBusy(true);
    setHistoryAction(append ? "older" : "load");
    try {
      const query = new URLSearchParams({ limit: "25" });
      if (beforeAuditId !== undefined) query.set("before_audit_id", String(beforeAuditId));
      const response = await apiFetch(base + `api/v1/private-evidence/bundles/${encodeURIComponent(normalizedDigest)}/reconciliations?${query}`);
      if (!response.ok) {
        const detail = (await response.json().catch(() => ({}))) as { detail?: string };
        throw Error(detail.detail ?? `Reconciliation history unavailable (${response.status})`);
      }
      const value = await response.json() as ReconciliationHistory;
      if (sequence !== historySequenceRef.current) return;
      setHistoryPages((current) => (
        !append || current[0]?.bundle_sha256 !== normalizedDigest ? [value] : [...current, value]
      ));
      setHistory((current) => {
        if (!append || current?.bundle_sha256 !== normalizedDigest) return value;
        const attempts = [...current.attempts, ...value.attempts];
        return { ...value, attempts, attempt_count_returned: attempts.length };
      });
      setMessage(value.attempts.length
        ? `${value.attempts.length} tenant reconciliation attempts loaded. Current-basis and stale status are calculated against the latest policy and preregistration.`
        : "No provider-review reconciliation attempts have been recorded for this tenant bundle.");
    } catch (error) {
      if (sequence !== historySequenceRef.current) return;
      if (!append) {
        setHistory(null);
        setHistoryPages([]);
      }
      setMessage(error instanceof Error ? error.message : "Reconciliation history could not be loaded.");
    } finally {
      if (sequence === historySequenceRef.current) {
        historyPendingRef.current = false;
        setHistoryBusy(false);
        setHistoryAction(null);
      }
    }
  }

  async function downloadHistory() {
    if (!history) return;
    const core = {
      schema: "aetherstack.provider-review-history-export/2",
      schema_version: 2,
      tenant_id: history.tenant_id,
      pages: historyPages,
    };
    const canonical = canonicalJson(core);
    // The envelope digest covers the exact UTF-8 JSON value through canonical key ordering.
    const artifact = { ...core, artifact_sha256: await sha256(new TextEncoder().encode(canonical).buffer) };
    const blob = new Blob([JSON.stringify(artifact, null, 2) + "\n"], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = `provider-review-history-${history.bundle_sha256.slice(0, 12)}.json`;
    link.click();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
    setMessage(`${historyPages.length} tenant history page${historyPages.length === 1 ? "" : "s"} exported with event proofs and cursor links. Local proofs are not an external signature or independent audit anchor.`);
  }

  async function importBundle(files: FileList | null) {
    if (!files?.length) return;
    if (!beginAction("import_bundle")) return;
    setResult(null);
    try {
      const selected = Array.from(files);
      if (selected.length > MAX_BUNDLE_ARTIFACTS) throw Error(`Select at most ${MAX_BUNDLE_ARTIFACTS} artifact files.`);
      const names = new Set<string>();
      const artifacts = [];
      let decodedBytes = 0;
      for (const file of selected) {
        if (!/^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$/.test(file.name) || file.name === "." || file.name === "..") {
          throw Error(`Artifact name “${file.name}” must use letters, numbers, dot, underscore, or hyphen.`);
        }
        if (names.has(file.name)) throw Error(`Duplicate artifact name: ${file.name}`);
        names.add(file.name);
        const bytes = await file.arrayBuffer();
        if (!bytes.byteLength) throw Error(`${file.name} is empty and cannot be imported.`);
        decodedBytes += bytes.byteLength;
        if (decodedBytes > MAX_BUNDLE_BYTES) throw Error("Combined artifact bytes exceed the 4 MiB decoded limit.");
        artifacts.push({ name: file.name, content_base64: toBase64(new Uint8Array(bytes)), sha256: await sha256(bytes) });
      }
      const body = new TextEncoder().encode(JSON.stringify({ schema: "aetherstack.private-evidence-bundle-upload/1", artifacts }));
      if (body.byteLength > MAX_BUNDLE_BYTES) throw Error("Encoded bundle exceeds the backend 4 MiB upload limit. Select fewer or smaller files.");
      const digest = await sha256(body.buffer as ArrayBuffer);
      const response = await apiFetch(base + "api/v1/private-evidence/bundles", {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-AetherStack-Content-SHA256": digest },
        body,
      });
      if (!response.ok) {
        const detail = (await response.json().catch(() => ({}))) as { detail?: string };
        throw Error(detail.detail ?? `Bundle import rejected (${response.status})`);
      }
      const receipt = await response.json() as { bundle_sha256: string; artifact_count: number; decoded_size_bytes: number; status: string };
      setBundleDigest(receipt.bundle_sha256);
      setMessage(`Stored ${receipt.artifact_count} bundle artifacts (${receipt.decoded_size_bytes.toLocaleString()} decoded bytes) in this tenant. Bundle integrity is not evidence authorization.`);
      await loadHistory(receipt.bundle_sha256, undefined, false, true);
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "Private evidence bundle import failed.");
    } finally { endAction(); }
  }

  async function reconcileBundle() {
    const normalizedBundleDigest = normalizeSha256(bundleDigest);
    const trimmedPreregistrationId = preregistrationId.trim();
    if (!normalizedBundleDigest) {
      setMessage("Enter a 64-character hexadecimal SHA-256 bundle digest before reconciling.");
      return;
    }
    if (!trimmedPreregistrationId) {
      setMessage("Enter a non-empty preregistration ID before reconciling.");
      return;
    }
    const optionalDigests: Array<[string, string]> = [
      ["rights_trust_manifest_sha256", rightsManifestDigest],
      ["capture_trust_manifest_sha256", captureManifestDigest],
      ["identity_trust_manifest_sha256", identityManifestDigest],
    ];
    const normalizedOptionalDigests: Record<string, string> = {};
    for (const [key, rawValue] of optionalDigests) {
      if (!rawValue.trim()) continue;
      const normalized = normalizeSha256(rawValue);
      if (!normalized) {
        setMessage("Optional trust manifest SHA-256 fields must be 64-character hexadecimal digests.");
        return;
      }
      normalizedOptionalDigests[key] = normalized;
    }
    if (!beginAction("reconcile_bundle")) return;
    setResult(null);
    setMessage("Reconciling the tenant bundle against the current reviewer policy and preregistration…");
    try {
      const body: Record<string, string> = {
        preregistration_id: trimmedPreregistrationId,
        review_artifact: reviewArtifact.trim() || "provider-review.json",
        ...normalizedOptionalDigests,
      };
      const optionalArtifacts: Array<[string, string]> = [
        ["rights_trust_manifest_artifact", rightsManifestArtifact],
        ["capture_trust_manifest_artifact", captureManifestArtifact],
        ["identity_authority_public_key_artifact", identityKeyArtifact],
        ["identity_trust_manifest_artifact", identityManifestArtifact],
        ["revocation_registry_receipt_artifact", revocationReceiptArtifact],
        ["revocation_registry_signature_artifact", revocationSignatureArtifact],
      ];
      for (const [key, value] of optionalArtifacts) if (value.trim()) body[key] = value.trim();
      const response = await apiFetch(base + `api/v1/private-evidence/bundles/${encodeURIComponent(normalizedBundleDigest)}/reconcile`, {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
      });
      const payload = await response.json().catch(() => ({})) as Record<string, unknown>;
      if (!response.ok && !(response.status === 422 && payload.outcome === "rejected")) {
        throw Error(typeof payload.detail === "string" ? payload.detail : `Bundle reconciliation rejected (${response.status})`);
      }
      setResult(payload);
      setMessage(response.ok ? "Provider-review reconciliation completed. It does not authorize evidence use or production access." : "Provider-review bundle was rejected and the attempt was recorded in the tenant audit trail.");
      await loadHistory(normalizedBundleDigest, undefined, false, true);
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "Provider-review bundle reconciliation failed.");
    } finally { endAction(); }
  }

  async function verifyRetentionReceipt() {
    const normalizedBundleDigest = normalizeSha256(bundleDigest);
    const normalizedProviderDigest = normalizeSha256(providerBundleDigest);
    const normalizedKeySha256 = normalizeSha256(retentionPublicKeySha256);
    const trimmedReceipt = retentionReceiptArtifact.trim();
    const trimmedSignature = retentionSignatureArtifact.trim();
    const trimmedCheckpoint = retentionCheckpointArtifact.trim();
    const trimmedExport = retentionExportArtifact.trim();
    const trimmedPublicKey = retentionPublicKeyArtifact.trim();
    const trimmedServiceId = retentionServiceId.trim();
    if (!normalizedBundleDigest || !normalizedProviderDigest || !normalizedKeySha256) {
      setMessage("Bundle, provider-review bundle, and service public-key SHA-256 values must be 64-character hexadecimal digests.");
      return;
    }
    if (!trimmedReceipt || !trimmedSignature || !trimmedCheckpoint || !trimmedExport || !trimmedPublicKey || !trimmedServiceId) {
      setMessage("Provide non-empty artifact names and expected service identifier before verifying a retention receipt.");
      return;
    }
    if (!beginAction("verify_retention")) return;
    setRetentionResult(null);
    setMessage("Verifying the tenant-held retention receipt and its exact checkpoint/export bindings…");
    try {
      const body: Record<string, string> = {
        receipt_artifact: trimmedReceipt,
        signature_artifact: trimmedSignature,
        checkpoint_artifact: trimmedCheckpoint,
        export_artifact: trimmedExport,
        service_public_key_artifact: trimmedPublicKey,
        service_public_key_sha256: normalizedKeySha256,
        expected_service_id: trimmedServiceId,
        provider_bundle_sha256: normalizedProviderDigest,
      };
      if (lastSeenArtifact.trim()) body.last_seen_pin_artifact = lastSeenArtifact.trim();
      const response = await apiFetch(base + `api/v1/private-evidence/bundles/${encodeURIComponent(normalizedBundleDigest)}/retention/verify`, {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
      });
      const payload = await response.json().catch(() => ({})) as Record<string, unknown>;
      if (!response.ok) throw Error(typeof payload.detail === "string" ? payload.detail : `Retention receipt verification rejected (${response.status})`);
      setRetentionResult(payload);
      setMessage("Receipt mechanics verified under the supplied key and tenant scope. This does not authenticate the service or establish external durability, latest-head status, or rollback protection.");
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "Retention receipt verification failed.");
    } finally { endAction(); }
  }

  const normalizedBundleDigest = normalizeSha256(bundleDigest);
  const retentionInputsValid = Boolean(
    normalizedBundleDigest &&
    normalizeSha256(providerBundleDigest) &&
    normalizeSha256(retentionPublicKeySha256) &&
    retentionServiceId.trim() &&
    retentionReceiptArtifact.trim() &&
    retentionSignatureArtifact.trim() &&
    retentionCheckpointArtifact.trim() &&
    retentionExportArtifact.trim() &&
    retentionPublicKeyArtifact.trim(),
  );

  return <section className="provider-review-bundle" aria-label="Provider review evidence bundle">
    <h3>Provider-review package</h3>
    <p>Upload the package’s individual artifact files. The API stores exact bytes under this tenant; reconciliation requires the <code>aetherstack:trial:provider-review-package-reviewer</code> OIDC role and a tenant preregistration. A stored or accepted package does not authorize evidence use or production access.</p>
    <label>Import package artifact files
      <input aria-label="Import provider review package artifacts" type="file" multiple disabled={busy || !isApiLive()} onChange={(event) => {
        void importBundle(event.currentTarget.files);
        event.currentTarget.value = "";
      }} />
    </label>
    {bundleDigest && <p>Current tenant bundle SHA-256: <code>{bundleDigest}</code></p>}
    <label>Bundle SHA-256 for reconciliation history
      <input aria-label="Provider review bundle SHA-256" value={bundleDigest} disabled={busy} onChange={(event) => {
        historySequenceRef.current += 1;
        historyPendingRef.current = false;
        setHistoryBusy(false);
        setHistoryAction(null);
        setBundleDigest(event.currentTarget.value);
        setHistory(null);
        setHistoryPages([]);
      }} />
    </label>
    <button type="button" disabled={historyBusy || busy || !isApiLive()} onClick={() => void loadHistory(bundleDigest)}>
      {historyAction === "load" ? "Loading history…" : "Load reconciliation history"}
    </button>
    {history && <section aria-label="Provider review reconciliation history">
      <h4>Tenant audit history</h4>
      <button type="button" disabled={historyBusy || busy} onClick={() => void downloadHistory()}>Download current history page</button>
      <p>Audit-chain integrity: <strong>{history.audit_chain_integrity}</strong>. Latest policy: sequence {history.current_policy_sequence ?? "not configured"} · <code>{history.current_policy_sha256 || "not pinned"}</code>.</p>
      {history.attempts.length ? <ol>{history.attempts.map((attempt) => <li key={attempt.audit_id}>
        <strong>{attempt.outcome}</strong> · {attempt.status === "current" ? "matches current review basis" : "stale or superseded"} · {new Date(attempt.occurred_at).toLocaleString()} · reviewer <code>{attempt.actor_sub}</code>
        <p>Attempt {attempt.attempt_sequence} · preregistration {attempt.preregistration_id} ({attempt.current_basis_matched ? "current digest" : "basis changed"}) · policy {attempt.policy_sequence ?? "none"} ({attempt.policy_sha256 || "not pinned"})</p>
        <p>{attempt.reason_code ? `Reason: ${attempt.reason_code}.` : `Report SHA-256: ${attempt.report_sha256 || "not recorded"}.`} Attempt SHA-256: <code>{attempt.attempt_sha256}</code>.</p>
      </li>)}</ol> : <p>No provider-review reconciliation attempts have been recorded for this tenant bundle.</p>}
      {history.history_truncated && <p>Showing the most recent {history.attempt_count_returned} of {history.attempt_count_total} attempts.</p>}
      {history.has_older_attempts && history.next_before_audit_id !== null && <button type="button" disabled={historyBusy || busy || !isApiLive()} onClick={() => void loadHistory(bundleDigest, history.next_before_audit_id!, true)}>
        {historyAction === "older" ? "Loading older attempts…" : "Load older attempts"}
      </button>}
      <p>Evidence use authorized: no. Held-out execution authorized: no. Production access granted: no.</p>
    </section>}
    <details>
      <summary>Reconcile stored package</summary>
      <p>Use the preregistration ID created by the coding-decision workflow. Optional trust and identity references must name exact files included in this bundle.</p>
      <label>Preregistration ID<input aria-label="Provider review preregistration ID" value={preregistrationId} disabled={busy} onChange={(event) => setPreregistrationId(event.currentTarget.value)} /></label>
      <label>Review artifact name<input aria-label="Provider review artifact name" value={reviewArtifact} disabled={busy} onChange={(event) => setReviewArtifact(event.currentTarget.value)} /></label>
      <label>Rights trust manifest artifact<input aria-label="Rights trust manifest artifact" value={rightsManifestArtifact} disabled={busy} onChange={(event) => setRightsManifestArtifact(event.currentTarget.value)} /></label>
      <label>Rights trust manifest SHA-256<input aria-label="Rights trust manifest SHA-256" value={rightsManifestDigest} disabled={busy} onChange={(event) => setRightsManifestDigest(event.currentTarget.value)} /></label>
      <label>Capture trust manifest artifact<input aria-label="Capture trust manifest artifact" value={captureManifestArtifact} disabled={busy} onChange={(event) => setCaptureManifestArtifact(event.currentTarget.value)} /></label>
      <label>Capture trust manifest SHA-256<input aria-label="Capture trust manifest SHA-256" value={captureManifestDigest} disabled={busy} onChange={(event) => setCaptureManifestDigest(event.currentTarget.value)} /></label>
      <label>Identity authority public key artifact<input aria-label="Identity authority public key artifact" value={identityKeyArtifact} disabled={busy} onChange={(event) => setIdentityKeyArtifact(event.currentTarget.value)} /></label>
      <label>Identity trust manifest artifact<input aria-label="Identity trust manifest artifact" value={identityManifestArtifact} disabled={busy} onChange={(event) => setIdentityManifestArtifact(event.currentTarget.value)} /></label>
      <label>Identity trust manifest SHA-256<input aria-label="Identity trust manifest SHA-256" value={identityManifestDigest} disabled={busy} onChange={(event) => setIdentityManifestDigest(event.currentTarget.value)} /></label>
      <label>Revocation registry receipt artifact<input aria-label="Revocation registry receipt artifact" value={revocationReceiptArtifact} disabled={busy} onChange={(event) => setRevocationReceiptArtifact(event.currentTarget.value)} /></label>
      <label>Revocation registry signature artifact<input aria-label="Revocation registry signature artifact" value={revocationSignatureArtifact} disabled={busy} onChange={(event) => setRevocationSignatureArtifact(event.currentTarget.value)} /></label>
      <button type="button" disabled={busy || !normalizedBundleDigest || !preregistrationId.trim() || !isApiLive()} onClick={() => void reconcileBundle()}>
        {activeAction === "reconcile_bundle" ? "Reconciling package…" : "Reconcile package as authorized reviewer"}
      </button>
    </details>
    {result && <pre aria-label="Provider review reconciliation result">{JSON.stringify(result, null, 2)}</pre>}
    <details>
      <summary>Verify retained history checkpoint</summary>
      <p>This review reads the exact artifacts from this tenant’s stored evidence bundle and writes a hash-only access event to the tenant audit chain. It makes no network call. Obtain the service identifier, service public-key digest, and any last-seen head from separately controlled configuration. A signature check under a supplied key does not authenticate the service or prove independent retention.</p>
      <label>Provider-review bundle SHA-256 in the signed history<input aria-label="Retention provider-review bundle SHA-256" value={providerBundleDigest} disabled={busy} onChange={(event) => setProviderBundleDigest(event.currentTarget.value)} /></label>
      <label>Retention receipt artifact<input aria-label="Retention receipt artifact" value={retentionReceiptArtifact} disabled={busy} onChange={(event) => setRetentionReceiptArtifact(event.currentTarget.value)} /></label>
      <label>Retention signature artifact<input aria-label="Retention signature artifact" value={retentionSignatureArtifact} disabled={busy} onChange={(event) => setRetentionSignatureArtifact(event.currentTarget.value)} /></label>
      <label>Signed checkpoint artifact<input aria-label="Retention checkpoint artifact" value={retentionCheckpointArtifact} disabled={busy} onChange={(event) => setRetentionCheckpointArtifact(event.currentTarget.value)} /></label>
      <label>Complete history export artifact<input aria-label="Retention history export artifact" value={retentionExportArtifact} disabled={busy} onChange={(event) => setRetentionExportArtifact(event.currentTarget.value)} /></label>
      <label>Service public-key artifact<input aria-label="Retention service public-key artifact" value={retentionPublicKeyArtifact} disabled={busy} onChange={(event) => setRetentionPublicKeyArtifact(event.currentTarget.value)} /></label>
      <label>Expected service public-key file SHA-256<input aria-label="Retention expected service public-key SHA-256" value={retentionPublicKeySha256} disabled={busy} onChange={(event) => setRetentionPublicKeySha256(event.currentTarget.value)} /></label>
      <label>Expected service identifier<input aria-label="Retention expected service identifier" value={retentionServiceId} disabled={busy} onChange={(event) => setRetentionServiceId(event.currentTarget.value)} /></label>
      <label>Optional last-seen head pin artifact<input aria-label="Retention last-seen pin artifact" value={lastSeenArtifact} disabled={busy} onChange={(event) => setLastSeenArtifact(event.currentTarget.value)} /></label>
      <p>A last-seen pin must bind this tenant and provider bundle, the expected service ID and key ID, generation, checkpoint sequence, and checkpoint digest. A pin stored in this same artifact bundle is only a local comparison and does not establish rollback protection.</p>
      {!canVerifyRetention && <p>This action requires the <code>aetherstack:trial:provider-review-package-reviewer</code> OIDC role.</p>}
      <button type="button" disabled={busy || !canVerifyRetention || !isApiLive() || !retentionInputsValid} onClick={() => void verifyRetentionReceipt()}>
        {activeAction === "verify_retention" ? "Verifying retention receipt…" : "Verify tenant retention receipt"}
      </button>
      {retentionResult && <pre aria-label="Provider review retention verification result">{JSON.stringify(retentionResult, null, 2)}</pre>}
      <p>Service identity authenticated: no. External durability verified: no. Independent latest-head assurance: no. Rollback protection: no. Evidence use, held-out execution, and production access: not authorized.</p>
    </details>
  </section>;
}

export function PrivateEvidenceWorkspace({ canVerifyRetention = false }: { canVerifyRetention?: boolean }) {
  const [records, setRecords] = useState<EvidenceReceipt[]>([]);
  const [activeAction, setActiveAction] = useState<WorkspaceAction | null>(null);
  const [pendingDeleteSha, setPendingDeleteSha] = useState<string | null>(null);
  const [message, setMessage] = useState("Loading tenant evidence…");
  const [compareLeft, setCompareLeft] = useState("");
  const [compareRight, setCompareRight] = useState("");
  const [comparison, setComparison] = useState<EvidenceComparison | null>(null);
  const pendingActionRef = useRef(false);
  const refreshSequenceRef = useRef(0);
  const busy = activeAction !== null;

  const beginAction = useCallback((action: WorkspaceAction) => {
    if (pendingActionRef.current) return false;
    pendingActionRef.current = true;
    setActiveAction(action);
    return true;
  }, []);

  const endAction = useCallback(() => {
    pendingActionRef.current = false;
    setActiveAction(null);
  }, []);

  const refresh = useCallback(async () => {
    const sequence = ++refreshSequenceRef.current;
    if (!isApiLive()) {
      setMessage("Private evidence is unavailable from a static snapshot; connect to the live API.");
      return;
    }
    try {
      const response = await apiFetch(base + "api/v1/private-evidence");
      if (!response.ok) throw Error(`Request rejected (${response.status})`);
      const body = (await response.json()) as { records: EvidenceReceipt[] };
      if (sequence !== refreshSequenceRef.current) return;
      setRecords(body.records);
      setCompareLeft((current) => body.records.some((record) => record.record_sha256 === current)
        ? current : body.records[0]?.record_sha256 ?? "");
      setCompareRight((current) => body.records.some((record) => record.record_sha256 === current)
        ? current : body.records[1]?.record_sha256 ?? "");
      setMessage(body.records.length ? "Private records are scoped to your verified tenant." : "No private evidence has been imported for this tenant.");
    } catch (error) {
      if (sequence !== refreshSequenceRef.current) return;
      setMessage(error instanceof Error ? error.message : "Private evidence is unavailable.");
    }
  }, []);
  useEffect(() => {
    void refresh();
    return () => { refreshSequenceRef.current += 1; };
  }, [refresh]);

  async function compareRecords() {
    if (!compareLeft || !compareRight || compareLeft === compareRight) return;
    if (!beginAction("compare")) return;
    setComparison(null);
    setMessage("Rechecking sources and comparing this tenant's evidence records…");
    try {
      const response = await apiFetch(base + "api/v1/private-evidence/compare", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ left: compareLeft, right: compareRight }),
      });
      if (!response.ok) {
        const detail = (await response.json().catch(() => ({}))) as { detail?: string };
        throw Error(detail.detail ?? `Comparison rejected (${response.status})`);
      }
      const report = (await response.json()) as EvidenceComparison;
      setComparison(report);
      setMessage("Tenant-scoped comparison complete. This checks compatibility, not claim truth.");
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "Evidence comparison failed.");
    } finally {
      endAction();
    }
  }

  async function importFile(file?: File) {
    if (!file) return;
    if (!beginAction("import_file")) return;
    setMessage("Validating and importing exact file bytes…");
    try {
      const bytes = await file.arrayBuffer();
      const digest = Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256", bytes)))
        .map((value) => value.toString(16).padStart(2, "0")).join("");
      const response = await apiFetch(base + "api/v1/private-evidence", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-AetherStack-Content-SHA256": digest,
        },
        body: bytes,
      });
      if (!response.ok) {
        const detail = (await response.json().catch(() => ({}))) as { detail?: string };
        throw Error(detail.detail ?? `Import rejected (${response.status})`);
      }
      setMessage("Evidence validated and stored for this tenant.");
      await refresh();
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "Private evidence import failed.");
    } finally {
      endAction();
    }
  }

  async function downloadRecord(record: EvidenceReceipt) {
    if (!beginAction("download")) return;
    try {
      const response = await apiFetch(base + "api/v1/private-evidence/" + record.record_sha256);
      if (!response.ok) throw Error(`Download rejected (${response.status})`);
      const blob = await response.blob();
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = record.record_sha256 + ".json";
      link.click();
      window.setTimeout(() => URL.revokeObjectURL(url), 1000);
      setMessage("Exact evidence bytes exported from this tenant workspace.");
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "Private evidence export failed.");
    } finally {
      endAction();
    }
  }

  async function deleteRecord(record: EvidenceReceipt) {
    if (pendingActionRef.current) return;
    if (!window.confirm(`Delete ${record.record_id} from this tenant workspace? The hash-only local audit and tombstone metadata will remain.`)) return;
    if (!beginAction("delete")) return;
    setPendingDeleteSha(record.record_sha256);
    try {
      const response = await apiFetch(base + "api/v1/private-evidence/" + record.record_sha256, { method: "DELETE" });
      if (!response.ok) throw Error(`Delete rejected (${response.status})`);
      setComparison(null);
      await refresh();
      setMessage("Evidence bytes deleted. Hash-only audit and tombstone metadata remain.");
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "Private evidence deletion failed.");
    } finally {
      setPendingDeleteSha(null);
      endAction();
    }
  }

  async function copyDecisionSource(record: EvidenceReceipt) {
    if (!record.decision_source_reference) {
      setMessage("This evidence has no validated tenant-scoped decision reference and cannot be attached to a decision record.");
      return;
    }
    try {
      await navigator.clipboard.writeText(JSON.stringify({
        source_reference: record.decision_source_reference,
        source_sha256: record.record_sha256,
      }, null, 2));
      setMessage("Copied tenant-scoped decision source reference and SHA-256.");
    } catch {
      setMessage("Clipboard access is unavailable. Copy the source reference and SHA-256 from this row.");
    }
  }

  return (
    <section aria-labelledby="private-evidence-title">
      <header className="title">
        <small>Tenant-scoped workspace</small>
        <h2 id="private-evidence-title">Private evidence</h2>
      </header>
      <p>
        Upload a schema-valid evidence JSON envelope. The API verifies its content hash and stores exact bytes inside the authenticated tenant namespace. Copied decision references are opaque and work with a separately mounted private-evidence root. Local mode uses the shared <code>local</code> namespace; it does not identify a person.
      </p>
      <p>
        Retention is indefinite until a tenant member deletes a record; no automatic expiry is configured. Deletion removes the evidence and receipt while retaining its content hash and deletion time in local tombstone and audit metadata.
      </p>
      <p>When the API reports a decision source path, you can attach that private record to a matched block. Decision saving re-hashes bytes only within the caller's own tenant directory.</p>
      <ProviderReviewBundleWorkflow
        busy={busy}
        activeAction={activeAction}
        beginAction={beginAction}
        endAction={endAction}
        setMessage={setMessage}
        canVerifyRetention={canVerifyRetention}
      />
      <label>
        Import evidence JSON
        <input
          aria-label="Import private evidence JSON"
          type="file"
          accept="application/json,.json"
          disabled={busy || !isApiLive()}
          onChange={(event) => {
            void importFile(event.currentTarget.files?.[0]);
            event.currentTarget.value = "";
          }}
        />
      </label>
      <p role="status">{message}</p>
      {records.length > 0 && (
        <div className="table-wrap">
          <table>
            <thead><tr><th>Record</th><th>Class</th><th>Source check</th><th>Review</th><th>Claims</th><th>Content SHA-256</th><th>Decision source</th><th>Actions</th></tr></thead>
            <tbody>{records.map((record) => (
              <tr key={record.record_sha256}>
                <td>{record.record_id}</td>
                <td>{record.evidence_class}</td>
                <td>{record.source_check.status}</td>
                <td>{record.review.review_status}</td>
                <td>{record.review.claims_allowed ? "allowed" : "not allowed"}</td>
                <td><code>{record.record_sha256}</code></td>
                <td>{record.decision_source_reference ? <><code>{record.decision_source_reference}</code><br /><button type="button" disabled={busy} onClick={() => void copyDecisionSource(record)}>Copy source reference JSON</button></> : "Validated reference unavailable"}</td>
                <td>
                  <button type="button" disabled={busy} onClick={() => void downloadRecord(record)}>Download JSON</button>{" "}
                  <button type="button" disabled={busy} onClick={() => void deleteRecord(record)}>{pendingDeleteSha === record.record_sha256 ? "Deleting…" : "Delete record"}</button>
                </td>
              </tr>
            ))}</tbody>
          </table>
        </div>
      )}
      {records.length >= 2 && <section aria-label="Compare tenant evidence">
        <h3>Compare evidence in this tenant</h3>
        <label>Left record
          <select aria-label="Left evidence record" value={compareLeft} disabled={busy} onChange={(event) => { setCompareLeft(event.currentTarget.value); setComparison(null); }}>
            {records.map((record) => <option key={record.record_sha256} value={record.record_sha256}>{record.record_id}</option>)}
          </select>
        </label>{" "}
        <label>Right record
          <select aria-label="Right evidence record" value={compareRight} disabled={busy} onChange={(event) => { setCompareRight(event.currentTarget.value); setComparison(null); }}>
            {records.map((record) => <option key={record.record_sha256} value={record.record_sha256}>{record.record_id}</option>)}
          </select>
        </label>{" "}
        <button type="button" disabled={busy || !compareLeft || !compareRight || compareLeft === compareRight} onClick={() => void compareRecords()}>
          {activeAction === "compare" ? "Comparing evidence…" : "Compare selected evidence"}
        </button>
        {comparison && <div aria-label="Tenant evidence comparison result">
          <p>
            {comparison.left_record_id} ↔ {comparison.right_record_id}: dimensions {comparison.dimensions_compatible ? "compatible" : "incompatible"};
            eligible for decision review: {comparison.eligible_for_decision_review ? "yes" : "no"};
            source checks: {comparison.left_source_check.status} / {comparison.right_source_check.status}.
          </p>
          {comparison.mismatches.length > 0 && <p>Dimension mismatches: {comparison.mismatches.join(", ")}.</p>}
          {comparison.eligibility_blockers.length > 0 && <p>Decision review blockers: {comparison.eligibility_blockers.join("; ")}.</p>}
          <ul aria-label="Comparison limitations">
            {comparison.limitations.map((limitation) => <li key={limitation}>{limitation}</li>)}
          </ul>
        </div>}
      </section>}
      <p className="muted">
        The hash-linked lifecycle audit is stored locally beside decision records and is not protected from a database administrator rewriting the entire database. Production identity, encrypted service transport, and administrator-resistant audit retention are still separate gates.
      </p>
    </section>
  );
}
