import { useCallback, useEffect, useState } from "react";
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

export function PrivateEvidenceWorkspace() {
  const [records, setRecords] = useState<EvidenceReceipt[]>([]);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("Loading tenant evidence…");
  const [compareLeft, setCompareLeft] = useState("");
  const [compareRight, setCompareRight] = useState("");
  const [comparison, setComparison] = useState<EvidenceComparison | null>(null);
  const refresh = useCallback(async () => {
    if (!isApiLive()) {
      setMessage("Private evidence is unavailable from a static snapshot; connect to the live API.");
      return;
    }
    try {
      const response = await apiFetch(base + "api/v1/private-evidence");
      if (!response.ok) throw Error(`Request rejected (${response.status})`);
      const body = (await response.json()) as { records: EvidenceReceipt[] };
      setRecords(body.records);
      setCompareLeft((current) => body.records.some((record) => record.record_sha256 === current)
        ? current : body.records[0]?.record_sha256 ?? "");
      setCompareRight((current) => body.records.some((record) => record.record_sha256 === current)
        ? current : body.records[1]?.record_sha256 ?? "");
      setMessage(body.records.length ? "Private records are scoped to your verified tenant." : "No private evidence has been imported for this tenant.");
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "Private evidence is unavailable.");
    }
  }, []);
  useEffect(() => { void refresh(); }, [refresh]);

  async function compareRecords() {
    if (!compareLeft || !compareRight || compareLeft === compareRight) return;
    setBusy(true);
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
      setBusy(false);
    }
  }

  async function importFile(file?: File) {
    if (!file) return;
    setBusy(true);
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
      setBusy(false);
    }
  }

  async function downloadRecord(record: EvidenceReceipt) {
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
    }
  }

  async function deleteRecord(record: EvidenceReceipt) {
    if (!window.confirm(`Delete ${record.record_id} from this tenant workspace? The hash-only local audit and tombstone metadata will remain.`)) return;
    setBusy(true);
    try {
      const response = await apiFetch(base + "api/v1/private-evidence/" + record.record_sha256, { method: "DELETE" });
      if (!response.ok) throw Error(`Delete rejected (${response.status})`);
      setComparison(null);
      await refresh();
      setMessage("Evidence bytes deleted. Hash-only audit and tombstone metadata remain.");
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "Private evidence deletion failed.");
    } finally {
      setBusy(false);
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
                <td>{record.decision_source_reference ? <><code>{record.decision_source_reference}</code><br /><button disabled={busy} onClick={() => void copyDecisionSource(record)}>Copy source reference JSON</button></> : "Validated reference unavailable"}</td>
                <td>
                  <button disabled={busy} onClick={() => void downloadRecord(record)}>Download JSON</button>{" "}
                  <button disabled={busy} onClick={() => void deleteRecord(record)}>Delete record</button>
                </td>
              </tr>
            ))}</tbody>
          </table>
        </div>
      )}
      {records.length >= 2 && <section aria-label="Compare tenant evidence">
        <h3>Compare evidence in this tenant</h3>
        <label>Left record
          <select aria-label="Left evidence record" value={compareLeft} disabled={busy} onChange={(event) => setCompareLeft(event.currentTarget.value)}>
            {records.map((record) => <option key={record.record_sha256} value={record.record_sha256}>{record.record_id}</option>)}
          </select>
        </label>{" "}
        <label>Right record
          <select aria-label="Right evidence record" value={compareRight} disabled={busy} onChange={(event) => setCompareRight(event.currentTarget.value)}>
            {records.map((record) => <option key={record.record_sha256} value={record.record_sha256}>{record.record_id}</option>)}
          </select>
        </label>{" "}
        <button disabled={busy || !compareLeft || !compareRight || compareLeft === compareRight} onClick={() => void compareRecords()}>
          Compare selected evidence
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
