import { readFederatedEvidenceReport, readFederatedExportStatus } from "../api/client";
import { useResult } from "./shared";

const stamp = (value: string) => {
  const date = new Date(value);
  return Number.isNaN(date.valueOf()) ? value : date.toLocaleString();
};

export function FederatedEvidenceReport() {
  const result = useResult(() => readFederatedEvidenceReport(), []);
  const exportStatus = useResult(() => readFederatedExportStatus(), []);
  if (!result) {
    return (
      <section aria-label="Federated evidence validation">
        <h2>Evidence validation report</h2>
        <p role="status">
          No local report or exported snapshot is available. This section does
          not infer that evidence is validated or comparable.
        </p>
        <p aria-label="Current export diagnostic status">
          {exportStatus
            ? `Current export diagnostic: ${exportStatus.status}; ${exportStatus.record_count} records checked; ${exportStatus.error_count} errors, ${exportStatus.warning_count} warnings; alert ${exportStatus.alert_triggered ? "triggered" : "clear"}; aggregate fingerprint ${exportStatus.aggregate_status_sha256.slice(0, 12)}.`
            : "Current export diagnostic is unavailable; no current-directory status is inferred from a snapshot."}
        </p>
      </section>
    );
  }

  const { report, source } = result;
  const { summary } = report;
  return (
    <section aria-label="Federated evidence validation">
      <h2>Evidence validation report</h2>
      <p role="status">
        {source === "live" ? "Fresh local API report" : "Static report snapshot"} · generated {stamp(report.generated_at)}.
        {source === "snapshot" && " The local API is unavailable; this snapshot may be stale."}
      </p>
      <p aria-label="Current export diagnostic status">
        {exportStatus
          ? `Current export diagnostic: ${exportStatus.status}; ${exportStatus.record_count} records checked; ${exportStatus.error_count} errors, ${exportStatus.warning_count} warnings; alert ${exportStatus.alert_triggered ? "triggered" : "clear"}; aggregate fingerprint ${exportStatus.aggregate_status_sha256.slice(0, 12)}.`
          : "Current export diagnostic is unavailable; the report or snapshot does not supply a live directory scan."}
      </p>
      <p>Reproducible report content SHA-256: <code>{report.content_sha256}</code></p>
      <div className="stats" aria-label="Evidence validation counts">
        <div><strong>{summary.validated_count}/{summary.record_count}</strong>records validated</div>
        <div><strong>{summary.source_verified_count}/{summary.record_count}</strong>sources verified</div>
        <div><strong>{summary.draft_count}</strong>draft review gates</div>
        <div><strong>{summary.decision_review_eligible_count}</strong>eligible comparisons</div>
      </div>
      <p>
        {summary.claims_allowed_true_count} records allow claims; {summary.non_comparable_count} of {summary.comparison_count} comparisons are non-comparable.
        {summary.invalid_count > 0 && ` ${summary.invalid_count} records failed validation.`}
      </p>
      <p>
        Imported GitHub evidence: {summary.imported_github_artifact_count} artifacts; {summary.imported_github_directly_referenced_count} directly cited; {summary.imported_github_adapter_linked_count} verified adapter-linked; {summary.imported_github_unreferenced_count} not directly cited or adapter-linked; {summary.imported_github_invalid_count} invalid; {summary.imported_github_unsafe_entry_count} unsafe or unrecognized entries. Adapter lineage receipts verified: {summary.adapter_lineage_verified_count}/{summary.record_count}.
      </p>
      <details>
        <summary>Inspect imported GitHub evidence reconciliation</summary>
        <div className="scroll">
          <table aria-label="Imported GitHub evidence reconciliation">
            <thead><tr><th>Content SHA-256</th><th>Blob</th><th>Receipt</th><th>Direct record link</th></tr></thead>
            <tbody>
              {report.imported_github_reconciliation.artifacts.map((artifact, index) => (
                <tr key={artifact.sha256 ?? artifact.path ?? index}>
                  <td>{artifact.sha256 ? <code>{artifact.sha256}</code> : artifact.path}</td>
                  <td>{artifact.blob_status ?? "not inspected"}</td>
                  <td>{artifact.receipt_status ?? "not inspected"}</td>
                  <td>{artifact.status === "verified_direct_reference" ? "directly cited" : artifact.status === "verified_adapter_input" ? "verified adapter input" : artifact.status === "unreferenced_by_federated_record" ? "not directly cited or adapter-linked" : artifact.status}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p>Not directly cited means no exact source URI and hash match in the current federated records. Adapter transformation lineage may exist separately; this status is not a deletion recommendation. Source URLs are omitted.</p>
      </details>
      <div className="scroll">
        <table aria-label="Federated evidence records">
          <thead><tr><th>Record</th><th>Class</th><th>Validation</th><th>Import / current source</th><th>Adapter lineage</th><th>Review gate</th></tr></thead>
          <tbody>
            {report.records.map((record) => (
              <tr key={record.record_id}>
                <td>{record.record_id}</td>
                <td>{record.evidence_class}</td>
                <td>{record.status} · {record.import_status}</td>
                <td>
                  {record.import_source_check
                    ? `import ${record.import_source_check.status} · now ${record.source_check.status}`
                    : `import ${record.import_status} · now ${record.source_check.status}`}
                </td>
                <td>{record.adapter_lineage_status}</td>
                <td>{record.review.review_status} · claims {record.review.claims_allowed ? "allowed" : "disabled"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <details>
        <summary>Inspect pairwise comparability checks</summary>
        <div className="scroll">
          <table aria-label="Federated evidence pairwise comparisons">
            <thead><tr><th>Records</th><th>Comparable</th><th>Decision eligible</th><th>Named mismatches</th><th>Review blockers and limits</th></tr></thead>
            <tbody>
              {report.pairwise_comparisons.map((comparison) => (
                <tr key={`${comparison.left_record_id}:${comparison.right_record_id}`}>
                  <td>{comparison.left_record_id} ↔ {comparison.right_record_id}</td>
                  <td>{comparison.dimensions_compatible ? "yes" : "no"}</td>
                  <td>{comparison.eligible_for_decision_review ? "yes" : "no"}</td>
                  <td>{comparison.mismatches.length ? comparison.mismatches.join(", ") : "none"}</td>
                  <td>{[...comparison.eligibility_blockers, ...comparison.limitations].join("; ")}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </details>
      <ul>
        {report.limitations.map((limitation) => <li key={limitation}>{limitation}</li>)}
      </ul>
      <p><strong>This report is local validation output; it does not authorize a production rollout.</strong></p>
    </section>
  );
}
