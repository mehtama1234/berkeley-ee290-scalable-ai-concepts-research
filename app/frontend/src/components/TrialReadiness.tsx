import { useEffect, useRef, useState } from "react";
import { fetchTrialReadinessHandoff, fetchTrialReadinessHandoffChangePacket, readEvidenceOriginMappings, readTrialReadiness, readTrialReadinessEvidenceReferences, readTrialReadinessHandoffAcknowledgements, readTrialReadinessHandoffChangeSummary, readTrialReviews, recordEvidenceOriginMapping, recordTrialReadinessEvidenceReference, recordTrialReadinessHandoffAcknowledgement, recordTrialReviewAttestation, type EvidenceOriginMapping, type EvidenceOriginMappingReport, type TrialReadinessEvidenceReferenceReport, type TrialReadinessHandoffAcknowledgementReport, type TrialReadinessHandoffChangeSummary, type TrialReview, type TrialReviewReport } from "../api/client";
import type { TrialReadinessReport } from "../api/types";
import { useResult } from "./shared";
import { attestationExpiryError } from "../utils/attestationExpiry";

export function TrialReadiness() {
  const report = useResult(() => readTrialReadiness(), []);
  return <>
    <section aria-label="Matched operator trial readiness">
      <h2>Matched operator trial readiness</h2>
      {!report ? (
        <p role="status">
          Live protocol status is unavailable. Run{" "}
          <code>python3 scripts/check_matched_trial_readiness.py</code> in the
          repository to inspect the registration template.
        </p>
      ) : (
        <>
          <p role="status">
            {report.status === "incomplete"
              ? `Registration incomplete · ${report.completed_field_count}/${report.required_field_count} fields filled`
              : "All registration fields are filled; human review is still required."}
          </p>
          {report.missing_or_placeholder_fields.length > 0 && (
            <details>
              <summary>
                Inspect {report.missing_or_placeholder_fields.length} blank or
                placeholder fields
              </summary>
              <ul>
                {report.missing_or_placeholder_fields.map((field) => (
                  <li key={field}>{field}</li>
                ))}
              </ul>
            </details>
          )}
          {report.next_actions.length > 0 && (
            <details>
              <summary>
                Open owner queues ({Object.keys(report.actions_by_owner).length} roles · {report.next_actions.length} fields)
              </summary>
              {Object.entries(report.actions_by_owner).map(([owner, actions]) => (
                <section key={owner} aria-label={`${owner} assigned readiness actions`}>
                  <h3>{owner}</h3>
                  <ul>
                    {actions.map((item) => (
                      <li key={item.field}>
                        <strong>{item.field}</strong>
                        {item.status === "definition_missing" && " · required row missing"}
                        <p>{item.guidance}</p>
                      </li>
                    ))}
                  </ul>
                </section>
              ))}
            </details>
          )}
          {report.missing_required_fields.length > 0 && (
            <p>
              Required field definitions missing: {report.missing_required_fields.join(", ")}
            </p>
          )}
          {report.duplicate_fields.length > 0 && (
            <p>Duplicate fields: {report.duplicate_fields.join(", ")}</p>
          )}
          <p>
            Protocol: <code>{report.protocol}</code> · SHA-256: <code>{report.protocol_sha256}</code>
          </p>
          <p>
            Data rights verified: no. Held-out execution authorized: no. This
            checker reports table completeness only.
          </p>
        </>
      )}
    </section>
    {report && <ReadinessEvidenceReferenceRegister report={report} />}
    <TrialReviewRegister />
    <EvidenceOriginRegister />
  </>;
}

function ReadinessEvidenceReferenceRegister({ report }: { report: TrialReadinessReport }) {
  const [references, setReferences] = useState<TrialReadinessEvidenceReferenceReport>();
  const [acknowledgements, setAcknowledgements] = useState<TrialReadinessHandoffAcknowledgementReport>();
  const [changeSummary, setChangeSummary] = useState<TrialReadinessHandoffChangeSummary>();
  const [reviewedHandoff, setReviewedHandoff] = useState<{ protocol_sha256: string; handoff_sha256: string } | null>(null);
  const [message, setMessage] = useState("Loading readiness evidence references…");
  const pendingLocks = useRef(new Set<string>());
  const [pendingActions, setPendingActions] = useState<Record<string, boolean>>({});

  function beginPending(key: string) {
    if (pendingLocks.current.has(key)) return false;
    pendingLocks.current.add(key);
    setPendingActions((current) => ({ ...current, [key]: true }));
    return true;
  }

  function finishPending(key: string) {
    pendingLocks.current.delete(key);
    setPendingActions((current) => {
      const next = { ...current };
      delete next[key];
      return next;
    });
  }
  useEffect(() => {
    let active = true;
    readTrialReadinessEvidenceReferences().then((value) => {
      if (!active) return;
      setReferences(value);
      setMessage(value ? "References are tenant-scoped append-only citations." : "Live evidence references are unavailable.");
    }).catch((error) => {
      if (!active) return;
      setMessage(error instanceof Error ? error.message : "Unable to load readiness evidence references.");
    });
    return () => { active = false; };
  }, []);
  useEffect(() => {
    let active = true;
    readTrialReadinessHandoffAcknowledgements().then((value) => {
      if (active) setAcknowledgements(value);
    }).catch((error) => {
      if (active) setMessage(error instanceof Error ? error.message : "Unable to load coordinator acknowledgements.");
    });
    return () => { active = false; };
  }, []);
  useEffect(() => {
    let active = true;
    readTrialReadinessHandoffChangeSummary().then((value) => {
      if (active) setChangeSummary(value);
    }).catch((error) => {
      if (active) setMessage(error instanceof Error ? error.message : "Unable to load handoff change summary.");
    });
    return () => { active = false; };
  }, []);

  async function refreshChangeSummary() {
    try {
      setChangeSummary(await readTrialReadinessHandoffChangeSummary());
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "Unable to refresh handoff change summary.");
    }
  }

  async function exportChangePacket() {
    setMessage("Preparing the sanitized handoff change packet…");
    try {
      const blob = await fetchTrialReadinessHandoffChangePacket();
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = "aetherstack-trial-readiness-change-packet-v1.json";
      anchor.click();
      window.setTimeout(() => URL.revokeObjectURL(url), 1000);
      setMessage("Digest-pinned change packet downloaded. It contains no private reference strings or evidence bytes.");
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "Unable to export handoff change packet.");
    }
  }

  async function recheckReferences() {
    setMessage("Rechecking cited source bytes against their recorded SHA-256 values…");
    try {
      const value = await readTrialReadinessEvidenceReferences();
      if (!value) throw Error("Readiness source preflight is unavailable.");
      setReferences(value);
      setAcknowledgements(await readTrialReadinessHandoffAcknowledgements());
      setChangeSummary(await readTrialReadinessHandoffChangeSummary());
      setMessage("Current cited-source checks refreshed. A matching digest establishes byte identity only, not content validity or rights.");
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "Unable to recheck cited sources.");
    }
  }

  async function exportCoordinatorHandoff() {
    setMessage("Preparing the tenant-scoped coordinator handoff…");
    try {
      const blob = await fetchTrialReadinessHandoff();
      const handoff = JSON.parse(await blob.text()) as { protocol_sha256?: unknown; handoff_sha256?: unknown };
      if (typeof handoff.protocol_sha256 !== "string" || !/^[0-9a-f]{64}$/.test(handoff.protocol_sha256) ||
          typeof handoff.handoff_sha256 !== "string" || !/^[0-9a-f]{64}$/.test(handoff.handoff_sha256)) {
        throw Error("The coordinator handoff did not contain valid protocol and snapshot digests.");
      }
      setReviewedHandoff({ protocol_sha256: handoff.protocol_sha256, handoff_sha256: handoff.handoff_sha256 });
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = "aetherstack-trial-readiness-handoff-v1.json";
      anchor.click();
      window.setTimeout(() => URL.revokeObjectURL(url), 1000);
      setMessage("Coordinator handoff downloaded. It contains citation metadata only; data rights and held-out execution remain unauthorized.");
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "Unable to export coordinator handoff.");
    }
  }

  async function acknowledgeCoordinatorHandoff(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!reviewedHandoff) {
      setMessage("Download and review the current coordinator handoff before acknowledging it.");
      return;
    }
    const pendingKey = "coordinator-acknowledgement";
    if (!beginPending(pendingKey)) return;
    const form = event.currentTarget;
    const values = new FormData(form);
    setMessage("Checking that the reviewed coordinator handoff is still current…");
    try {
      await recordTrialReadinessHandoffAcknowledgement({
        protocol_sha256: reviewedHandoff.protocol_sha256,
        handoff_sha256: reviewedHandoff.handoff_sha256,
        disposition: "reviewed",
        rationale: String(values.get("acknowledgement_rationale") ?? "").trim(),
      });
      setAcknowledgements(await readTrialReadinessHandoffAcknowledgements());
      setChangeSummary(await readTrialReadinessHandoffChangeSummary());
      form.reset();
      setReviewedHandoff(null);
      setMessage("Review acknowledgement recorded for the current handoff digest. It does not approve data rights or held-out execution.");
    } catch (error) {
      const detail = error instanceof Error ? error.message : "Unable to record coordinator acknowledgement.";
      if (/readiness handoff changed/i.test(detail)) {
        setReviewedHandoff(null);
        try { setAcknowledgements(await readTrialReadinessHandoffAcknowledgements()); } catch { /* keep the stale-handoff guidance */ }
        try { setChangeSummary(await readTrialReadinessHandoffChangeSummary()); } catch { /* keep the stale-handoff guidance */ }
        setMessage("The handoff changed after the downloaded review. Current status was refreshed; export and review the new snapshot before acknowledging.");
      } else if (/trial coordinator oidc role is required/i.test(detail)) {
        setMessage("The server denied this acknowledgement because the Trial Coordinator role is missing. No acknowledgement was recorded.");
      } else {
        setMessage(detail);
      }
    } finally {
      finishPending(pendingKey);
    }
  }

  async function submit(fieldName: string, owner: string, event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const pendingKey = `citation:${owner}:${fieldName}`;
    if (!beginPending(pendingKey)) return;
    const form = event.currentTarget;
    const values = new FormData(form);
    try {
      const appended = await recordTrialReadinessEvidenceReference({
        protocol_sha256: report.protocol_sha256,
        field_name: fieldName,
        owner,
        evidence_reference: String(values.get("evidence_reference") ?? "").trim(),
        evidence_sha256: String(values.get("evidence_sha256") ?? "").trim(),
        rationale: String(values.get("rationale") ?? "").trim(),
      });
      const updated = await readTrialReadinessEvidenceReferences();
      if (!updated) throw Error("Readiness evidence references are unavailable after append.");
      setReferences(updated);
      setChangeSummary(await readTrialReadinessHandoffChangeSummary());
      form.reset();
      const current = updated.references.find((item) => item.audit_id === appended.audit_id);
      setMessage(`${owner} reference appended for ${fieldName}. Current source check: ${current?.source_check_status ?? "unavailable"}. The field remains incomplete until the protocol value is supplied.`);
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "Unable to append readiness evidence reference.");
    } finally {
      finishPending(pendingKey);
    }
  }

  const actions = report.next_actions.flatMap((action) => action.owners.map((owner) => ({
    field: action.field, owner, guidance: action.guidance,
  })));
  return <section aria-label="Readiness evidence reference register">
    <h2>Readiness evidence references</h2>
    <p>References are review pointers. Current source checks use bounded no-follow reads from approved evidence roots and the signed tenant's private evidence store; remote and outside-root references are not fetched. A matching digest verifies byte identity only. It does not validate content or establish data rights or held-out authorization.</p>
    <p role="status">{message}</p>
    {references && <>
      <button type="button" onClick={() => void recheckReferences()}>Recheck cited sources</button>
      <h3>Coordinator coverage</h3>
      <button type="button" onClick={() => void exportCoordinatorHandoff()}>Export coordinator handoff (JSON)</button>
      {acknowledgements && <section aria-label="Coordinator handoff acknowledgement">
        <h4>Coordinator review acknowledgement</h4>
        {acknowledgements.acknowledgements.length === 0
          ? <p>No coordinator review acknowledgement recorded.</p>
          : <p>Latest review: {acknowledgements.acknowledgements.at(-1)?.is_current ? "current handoff" : "stale; review the latest export again"} · coordinator <code>{acknowledgements.acknowledgements.at(-1)?.actor_sub}</code> · digest <code>{acknowledgements.acknowledgements.at(-1)?.handoff_sha256}</code></p>}
        {acknowledgements.can_acknowledge && <details>
          <summary>Acknowledge reviewed handoff</summary>
          <p>Download and review the current JSON first. The server binds this statement to the current digest and your authenticated Trial Coordinator identity. Any protocol, citation, or source-check change makes it stale.</p>
          {reviewedHandoff
            ? <p>Downloaded review snapshot: <code>{reviewedHandoff.handoff_sha256}</code> · protocol <code>{reviewedHandoff.protocol_sha256}</code>.</p>
            : <p>Export the coordinator handoff to enable an acknowledgement tied to the packet you reviewed.</p>}
          <form onSubmit={(event) => void acknowledgeCoordinatorHandoff(event)}>
            <label>Review note<textarea name="acknowledgement_rationale" required maxLength={2000} /></label>
            <button type="submit" disabled={!reviewedHandoff || Boolean(pendingActions["coordinator-acknowledgement"])}>{pendingActions["coordinator-acknowledgement"] ? "Recording coordinator review…" : "Record coordinator review"}</button>
          </form>
        </details>}
        {!acknowledgements.can_acknowledge && <p role="note">Acknowledgement is available only to the assigned Trial Coordinator role. Ask your tenant administrator to assign that role; the current snapshot remains read-only for this session.</p>}
        <p>Coordinator review is an audit statement only. Data rights verified: no. Held-out execution authorized: no.</p>
      </section>}
      {changeSummary && <section aria-label="Changes since coordinator review">
        <h4>Changes since coordinator review</h4>
        <p role="status">{changeSummary.status === "no_acknowledgement"
          ? "No reviewed handoff is available as a comparison baseline."
          : changeSummary.status === "current"
            ? "The latest acknowledged handoff still matches current readiness."
            : `${changeSummary.change_count} changes since the latest coordinator review.`}</p>
        <button type="button" onClick={() => void refreshChangeSummary()}>Refresh change summary</button>
        <button type="button" onClick={() => void exportChangePacket()} disabled={changeSummary.status === "no_acknowledgement"}>Download digest-pinned change packet (JSON)</button>
        {changeSummary.changes.length > 0 && <ul>
          {changeSummary.changes.map((change, index) => <li key={`${change.category}:${change.field_name ?? ""}:${change.owner ?? ""}:${index}`}>
            <strong>{change.category}</strong>{change.field_name ? ` · ${change.field_name}` : ""}{change.owner ? ` · ${change.owner}` : ""}
            {change.before !== undefined || change.after !== undefined ? ` · ${JSON.stringify(change.before)} → ${JSON.stringify(change.after)}` : ""}
          </li>)}
        </ul>}
        <p>This compares citation metadata and current byte-check results only. It includes no private source bytes and does not authorize held-out execution.</p>
      </section>}
      <p>
        {references.coverage_summary.actions_with_references}/{references.coverage_summary.open_owner_actions} open owner actions have citations · {references.coverage_summary.latest_byte_pins_verified} latest citations currently match their claimed byte pins · {references.coverage_summary.historical_references} append-only citations recorded.
      </p>
      <p>Coverage is calculated only for open field-owner actions. The latest citation is shown per action; older citations remain in the audit history.</p>
      <table aria-label="Readiness evidence reference coverage by field and owner">
        <thead><tr><th>Field</th><th>Owner</th><th>Citations</th><th>Latest source check</th></tr></thead>
        <tbody>{references.coverage.map((item) => <tr key={`${item.field_name}:${item.owner}`}>
          <td>{item.field_name}</td><td>{item.owner}</td><td>{item.reference_count}</td>
          <td>{item.latest_source_check_status}{item.latest_source_bytes_verified ? " · byte pin matches" : " · bytes not verified"}</td>
        </tr>)}</tbody>
      </table>
      {actions.map(({ field, owner, guidance }) => {
        const matches = references.references.filter((item) => item.field_name === field && item.owner === owner);
        const canRecord = references.can_record_owners.includes(owner);
        const pendingKey = `citation:${owner}:${field}`;
        return <article key={`${field}:${owner}`} aria-label={`${owner}: ${field}`}>
          <h3>{field} · {owner}</h3>
          <p>{guidance}</p>
          {matches.length === 0 ? <p>No evidence reference submitted.</p> : <ul>
            {matches.map((item) => <li key={item.audit_id}>
              <p><code>{item.evidence_reference}</code> · SHA-256 <code>{item.evidence_sha256}</code></p>
              <p>Submitted by <code>{item.actor_sub}</code> as <code>{item.authorization_role}</code> at {item.occurred_at}.</p>
              <p>{item.rationale}</p>
              <p>Current source check: <strong>{item.source_check_status}</strong>{item.source_bytes_verified ? " · pinned bytes match" : " · bytes not verified"}. This check does not assess content truth or permission.</p>
            </li>)}
          </ul>}
          {canRecord && <details>
            <summary>Attach evidence reference as {owner}</summary>
            <form onSubmit={(event) => void submit(field, owner, event)}>
              <label>Evidence reference<input name="evidence_reference" required maxLength={2000} /></label>
              <label>Evidence SHA-256<input name="evidence_sha256" required pattern="[0-9a-f]{64}" maxLength={64} /></label>
              <label>Why this reference supports the field<textarea name="rationale" required maxLength={2000} /></label>
              <button type="submit" disabled={Boolean(pendingActions[pendingKey])}>{pendingActions[pendingKey] ? "Appending reference…" : "Append reference"}</button>
            </form>
          </details>}
        </article>;
      })}
      <p>Data rights verified: no. Held-out execution authorized: no. {references.note}</p>
    </>}
  </section>;
}

function EvidenceOriginRegister() {
  const [report, setReport] = useState<EvidenceOriginMappingReport>();
  const [message, setMessage] = useState("Loading tenant evidence-origin mappings…");
  const pendingLocks = useRef(new Set<string>());
  const [pendingActions, setPendingActions] = useState<Record<string, boolean>>({});

  function beginPending(key: string) {
    if (pendingLocks.current.has(key)) return false;
    pendingLocks.current.add(key);
    setPendingActions((current) => ({ ...current, [key]: true }));
    return true;
  }

  function finishPending(key: string) {
    pendingLocks.current.delete(key);
    setPendingActions((current) => {
      const next = { ...current };
      delete next[key];
      return next;
    });
  }
  useEffect(() => {
    let active = true;
    readEvidenceOriginMappings().then(value => {
      if (!active) return;
      setReport(value);
      setMessage(value ? "Mappings are tenant-scoped append-only Data Steward statements." : "Live evidence-origin mappings are unavailable.");
    }).catch(error => {
      if (!active) return;
      setMessage(error instanceof Error ? error.message : "Unable to load evidence-origin mappings.");
    });
    return () => { active = false; };
  }, []);

  async function refresh(messageText: string) {
    const value = await readEvidenceOriginMappings();
    setReport(value);
    setMessage(messageText);
  }

  async function attest(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const pendingKey = "origin-attestation";
    if (!beginPending(pendingKey)) return;
    const form = event.currentTarget;
    const values = new FormData(form);
    const expiry = String(values.get("expires_at") ?? "");
    setMessage("Recording source-byte-bound Data Steward mapping…");
    try {
      const body = {
        status: "attested",
        source_reference: String(values.get("source_reference") ?? "").trim(),
        source_sha256: String(values.get("source_sha256") ?? "").trim(),
        evidence_origin: String(values.get("evidence_origin") ?? "operator_supplied"),
        rights_scope: String(values.get("rights_scope") ?? "restricted"),
        review_scope: String(values.get("review_scope") ?? "").trim(),
        protocol_sha256: String(values.get("protocol_sha256") ?? "").trim(),
        rationale: String(values.get("rationale") ?? "").trim(),
        expires_at: expiry ? new Date(expiry).toISOString() : "",
        approval_reference: String(values.get("approval_reference") ?? "").trim(),
        approval_sha256: String(values.get("approval_sha256") ?? "").trim(),
      };
      await recordEvidenceOriginMapping(body);
      form.reset();
      await refresh("Origin and rights-scope statement appended. Rights verification and execution authorization remain false.");
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "Unable to record evidence-origin mapping.");
    } finally {
      finishPending(pendingKey);
    }
  }

  async function revoke(mapping: EvidenceOriginMapping, event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const pendingKey = `origin-revocation:${mapping.source_sha256}`;
    if (!beginPending(pendingKey)) return;
    const rationale = String(new FormData(event.currentTarget).get("rationale") ?? "").trim();
    setMessage("Appending revocation for the exact source mapping…");
    try {
      await recordEvidenceOriginMapping({
        status: "revoked", source_reference: mapping.source_reference,
        source_sha256: mapping.source_sha256, evidence_origin: mapping.evidence_origin,
        rights_scope: mapping.rights_scope, review_scope: mapping.review_scope,
        protocol_sha256: mapping.protocol_sha256, rationale,
        ...(mapping.expires_at ? { expires_at: mapping.expires_at } : {}),
        ...(mapping.approval_reference ? { approval_reference: mapping.approval_reference } : {}),
        ...(mapping.approval_sha256 ? { approval_sha256: mapping.approval_sha256 } : {}),
      });
      await refresh("Revocation appended. Existing audit history remains intact; all authorization gates remain false.");
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "Unable to revoke evidence-origin mapping.");
    } finally {
      finishPending(pendingKey);
    }
  }

  return <section aria-label="Evidence origin and rights mapping">
    <h2>Evidence origin and rights-scope mappings</h2>
    <p>Only the authenticated <code>aetherstack:trial:data-steward</code> role can append or revoke a mapping. Each mapping pins exact source bytes, approval bytes, and the frozen trial protocol. A recorded conclusion is not independent legal verification and never changes production, data-rights, or held-out authorization gates.</p>
    <p role="status">{message}</p>
    {report && <>
      {report.mappings.map(mapping => <article key={mapping.source_sha256} aria-label={`Evidence mapping ${mapping.source_sha256}`}>
        <h3>{mapping.evidence_origin} · {mapping.rights_scope}</h3>
        <p>Status: <strong>{mapping.status}</strong> (recorded {mapping.recorded_status}) · source bytes verified: {mapping.source_bytes_verified ? "yes" : "no"} · frozen protocol: {mapping.frozen_protocol_integrity}</p>
        <p>Source <code>{mapping.source_reference}</code> · SHA-256 <code>{mapping.source_sha256}</code></p>
        <p>Review scope: {mapping.review_scope} · expires: {mapping.expires_at || "not applicable"} · by <code>{mapping.actor_sub}</code> using <code>{mapping.authorization_role}</code></p>
        <p>Approval source: <code>{mapping.approval_reference || "none"}</code> · rights verified: no</p>
        {report.can_record && mapping.recorded_status === "attested" && <form onSubmit={event => void revoke(mapping, event)}>
          <label>Revocation rationale<textarea name="rationale" required minLength={1} maxLength={4000} /></label>
          <button type="submit" disabled={Boolean(pendingActions[`origin-revocation:${mapping.source_sha256}`])}>{pendingActions[`origin-revocation:${mapping.source_sha256}`] ? "Recording revocation…" : "Revoke this source mapping"}</button>
        </form>}
      </article>)}
      {report.can_record && <form onSubmit={event => void attest(event)}>
        <h3>Append a Data Steward source mapping</h3>
        <label>Source reference<input name="source_reference" required maxLength={2000} /></label>
        <label>Source SHA-256<input name="source_sha256" required pattern="[0-9a-f]{64}" /></label>
        <label>Attested origin<select name="evidence_origin"><option value="operator_supplied">Operator supplied</option><option value="public">Public</option><option value="synthetic">Synthetic</option></select></label>
        <label>Rights scope conclusion<select name="rights_scope"><option value="restricted">Restricted</option><option value="permitted_within_scope">Permitted within named scope</option><option value="not_permitted">Not permitted</option></select></label>
        <label>Exact review scope<input name="review_scope" required maxLength={500} /></label>
        <label>Frozen protocol SHA-256<input name="protocol_sha256" required pattern="[0-9a-f]{64}" /></label>
        <label>Attestation expiry<input name="expires_at" type="datetime-local" required /></label>
        <label>Approval evidence reference<input name="approval_reference" required maxLength={2000} /></label>
        <label>Approval evidence SHA-256<input name="approval_sha256" required pattern="[0-9a-f]{64}" /></label>
        <label>Rationale<textarea name="rationale" required maxLength={4000} /></label>
        <button type="submit" disabled={Boolean(pendingActions["origin-attestation"])}>{pendingActions["origin-attestation"] ? "Recording origin mapping…" : "Append origin and rights mapping"}</button>
      </form>}
      <p>{report.note} Data rights verified: no. Held-out execution authorized: no. Production access granted: no.</p>
    </>}
  </section>;
}

function TrialReviewRegister() {
  const [report, setReport] = useState<TrialReviewReport>();
  const [message, setMessage] = useState("Loading trial rights and custody review entries…");
  const [statuses, setStatuses] = useState<Record<string, "satisfied" | "accepted_exception" | "open">>({});
  const pendingReviewIds = useRef(new Set<string>());
  const [pendingReviews, setPendingReviews] = useState<Record<string, boolean>>({});
  useEffect(() => {
    let active = true;
    readTrialReviews().then((value) => {
      if (!active) return;
      setReport(value);
      setMessage(value ? "Review statements are read from the verified tenant audit chain." : "Trial review register requires the live Workbench API.");
    }).catch((error) => {
      if (!active) return;
      setMessage(error instanceof Error ? error.message : "Unable to load trial review entries.");
    });
    return () => { active = false; };
  }, []);

  async function submit(review: TrialReview, event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (pendingReviewIds.current.has(review.id)) return;
    const form = event.currentTarget;
    const values = new FormData(form);
    const status = String(values.get("status")) as "satisfied" | "accepted_exception" | "open";
    const rationale = String(values.get("rationale") ?? "").trim();
    const reviewScope = String(values.get("review_scope") ?? "").trim();
    const expiresAt = String(values.get("expires_at") ?? "").trim();
    const evidenceReference = String(values.get("evidence_reference") ?? "").trim();
    const evidenceSha256 = String(values.get("evidence_sha256") ?? "").trim();
    const protocolSha256 = String(values.get("protocol_sha256") ?? "").trim();
    if (Boolean(evidenceReference) !== Boolean(evidenceSha256)) {
      setMessage("Provide both approval reference and SHA-256, or leave both empty.");
      return;
    }
    if (status !== "open" && (!evidenceReference || !evidenceSha256)) {
      setMessage("Satisfied and accepted-exception trial reviews require an approval reference and SHA-256.");
      return;
    }
    const expiryError = attestationExpiryError(expiresAt, status !== "open");
    if (expiryError) {
      setMessage(expiryError);
      return;
    }
    pendingReviewIds.current.add(review.id);
    setPendingReviews((current) => ({ ...current, [review.id]: true }));
    setMessage(`Recording ${review.title} review…`);
    try {
      await recordTrialReviewAttestation(review.id, {
        status, rationale,
        ...(status !== "open" ? { review_scope: reviewScope, expires_at: expiresAt } : {}),
        ...(status !== "open" ? { protocol_sha256: protocolSha256 } : {}),
        ...(evidenceReference ? { evidence_reference: evidenceReference } : {}),
        ...(evidenceSha256 ? { evidence_sha256: evidenceSha256 } : {}),
      });
      const updated = await readTrialReviews();
      setReport(updated);
      form.reset();
      setMessage(`${review.title} review was appended. Readiness and held-out authorization remain separate.`);
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "Unable to record trial review.");
    } finally {
      pendingReviewIds.current.delete(review.id);
      setPendingReviews((current) => {
        const next = { ...current };
        delete next[review.id];
        return next;
      });
    }
  }

  return <section aria-label="Trial rights and custody review register">
    <h2>Trial rights and custody reviews</h2>
    <p>Role-scoped review statements are audit records only. They do not set the readiness checklist, verify evidence bytes, establish legal rights by themselves, or authorize held-out access.</p>
    <p role="status">{message}</p>
    {report && <>
      {report.reviews.map((review) => {
        const selectedStatus = statuses[review.id] ?? "open";
        return <article key={review.id} aria-label={review.title}>
        <h3>{review.title}</h3>
        <p>Status: <strong>{review.status === "accepted_exception" ? "accepted with exception" : review.status === "protocol_invalid" ? "protocol bundle invalid" : review.status}</strong>{(review.status === "expired" || review.status === "protocol_invalid") && ` (previously ${review.recorded_status})`}</p>
        {review.protocol_integrity && <p>Frozen protocol bundle integrity: <strong>{review.protocol_integrity}</strong>.</p>}
        <p>Required OIDC role: <code>{review.required_role}</code></p>
        {review.actor_sub && <p>Last reviewed by <code>{review.actor_sub}</code> at {review.occurred_at} · authorized as <code>{review.authorization_role || "not recorded"}</code>.</p>}
        {review.rationale && <p>Review note: {review.rationale}</p>}
        {review.review_scope && <p>Review scope: {review.review_scope}</p>}
        {review.protocol_sha256 && <p>Frozen protocol SHA-256: <code>{review.protocol_sha256}</code></p>}
        {review.expires_at && <p>Review expiry: {review.expires_at}</p>}
        {review.evidence_reference && <p>Evidence reference: <code>{review.evidence_reference}</code> · SHA-256 recorded, bytes unverified.</p>}
        {review.can_record && <form onSubmit={(event) => void submit(review, event)}>
          <label>Status for {review.id}
            <select name="status" value={selectedStatus} onChange={(event) => setStatuses((current) => ({ ...current, [review.id]: event.target.value as "satisfied" | "accepted_exception" | "open" }))}>
              <option value="open">Reopen / not accepted</option>
              <option value="satisfied">Reviewed as satisfied</option>
              <option value="accepted_exception">Accepted with exception</option>
            </select>
          </label>
          <label>Review rationale<textarea name="rationale" required maxLength={4000} /></label>
          <label>Environment / trial scope<input name="review_scope" required={selectedStatus !== "open"} maxLength={500} placeholder="Name the exact trial, source set, and permitted use reviewed" /></label>
          <label>Frozen protocol SHA-256<input name="protocol_sha256" required={selectedStatus !== "open"} pattern="[0-9a-f]{64}" placeholder="64 lowercase hexadecimal characters" /></label>
          <label>Review expiry (ISO 8601 with timezone)<input name="expires_at" required={selectedStatus !== "open"} placeholder="2030-01-31T23:59:59Z" /></label>
          <label>Approval reference<input name="evidence_reference" required={selectedStatus !== "open"} maxLength={2000} /></label>
          <label>Approval SHA-256<input name="evidence_sha256" required={selectedStatus !== "open"} pattern="[0-9a-fA-F]{64}" /></label>
          <button type="submit" disabled={Boolean(pendingReviews[review.id])}>{pendingReviews[review.id] ? "Recording trial review…" : "Append trial review"}</button>
        </form>}
      </article>;
      })}
      <p>Data rights verified: no. Held-out execution authorized: no. {report.note}</p>
    </>}
  </section>;
}
