import { useEffect, useRef, useState } from "react";
import { readProductionGates, recordProductionGateAttestation } from "../api/client";
import type { ProductionGate } from "../api/client";
import { attestationExpiryError } from "../utils/attestationExpiry";

export function ProductionGatePanel() {
  const [gates, setGates] = useState<ProductionGate[]>();
  const [message, setMessage] = useState("Loading tenant-scoped review entries…");
  const [reviewStatuses, setReviewStatuses] = useState<Record<string, "satisfied" | "accepted_exception" | "open">>({});
  const pendingGateIds = useRef(new Set<string>());
  const [pendingGates, setPendingGates] = useState<Record<string, boolean>>({});

  useEffect(() => {
    let active = true;
    readProductionGates().then((result) => {
      if (!active) return;
      setGates(result?.gates ?? []);
      setMessage(result
        ? "Review history is read from the verified tenant audit chain."
        : "Production gate review requires the live Workbench API; no status was inferred from the static preview.");
    }).catch((error) => {
      if (!active) return;
      setMessage(error instanceof Error ? error.message : "Unable to load production gate review.");
    });
    return () => { active = false; };
  }, []);

  async function submit(gate: ProductionGate, event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (pendingGateIds.current.has(gate.id)) return;
    const form = event.currentTarget;
    const values = new FormData(form);
    const status = String(values.get("status")) as "satisfied" | "accepted_exception" | "open";
    const rationale = String(values.get("rationale") ?? "").trim();
    const reviewScope = String(values.get("review_scope") ?? "").trim();
    const expiresAt = String(values.get("expires_at") ?? "").trim();
    const evidenceReference = String(values.get("evidence_reference") ?? "").trim();
    const evidenceSha256 = String(values.get("evidence_sha256") ?? "").trim();
    if (Boolean(evidenceReference) !== Boolean(evidenceSha256)) {
      setMessage("Provide both evidence reference and SHA-256, or leave both empty.");
      return;
    }
    if (status !== "open" && (!evidenceReference || !evidenceSha256)) {
      setMessage("Satisfied and accepted-exception reviews require an evidence reference and SHA-256.");
      return;
    }
    const expiryError = attestationExpiryError(expiresAt, status !== "open");
    if (expiryError) {
      setMessage(expiryError);
      return;
    }
    pendingGateIds.current.add(gate.id);
    setPendingGates((current) => ({ ...current, [gate.id]: true }));
    setMessage(`Recording ${gate.title} review…`);
    try {
      const updated = await recordProductionGateAttestation(gate.id, {
        status, rationale,
        ...(status !== "open" ? { review_scope: reviewScope, expires_at: expiresAt } : {}),
        ...(evidenceReference ? { evidence_reference: evidenceReference } : {}),
        ...(evidenceSha256 ? { evidence_sha256: evidenceSha256 } : {}),
      });
      const current = await readProductionGates();
      if (current) setGates(current.gates);
      else setGates((previous) => previous?.map((item) => item.id === gate.id ? updated : item));
      form.reset();
      setMessage(`${gate.title} review was appended to the tenant audit history.`);
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "Unable to record gate review.");
    } finally {
      pendingGateIds.current.delete(gate.id);
      setPendingGates((current) => {
        const next = { ...current };
        delete next[gate.id];
        return next;
      });
    }
  }

  return <section aria-label="Production gate review register">
    <h2>Production gate review</h2>
    <p>Record a responsible operator’s review of identity, tenant isolation, audit, deployment, and recovery controls. These entries do not verify the referenced bytes, grant held-out access, change service behavior, or authorize deployment.</p>
    <p role="status">{message}</p>
    {gates && <>
      {gates.map((gate) => {
        const selectedStatus = reviewStatuses[gate.id] ?? "open";
        return <article key={gate.id} aria-label={gate.title}>
          <h3>{gate.title}</h3>
          <p>Status: <strong>{gate.status === "accepted_exception" ? "accepted with exception" : gate.status}</strong>{gate.status === "expired" && ` (previously ${gate.recorded_status})`}</p>
          <p>Required OIDC role: <code>{gate.required_role}</code></p>
          {gate.actor_sub && <p>Last reviewed by <code>{gate.actor_sub}</code> at {gate.occurred_at}.</p>}
          {gate.rationale && <p>Review note: {gate.rationale}</p>}
          {gate.review_scope && <p>Review scope: {gate.review_scope}</p>}
          {gate.expires_at && <p>Review expiry: {gate.expires_at}</p>}
          {gate.evidence_reference && <p>Evidence reference: <code>{gate.evidence_reference}</code> · SHA-256 recorded, bytes unverified.</p>}
          {gate.can_record && <form onSubmit={(event) => void submit(gate, event)}>
            <label>Status for {gate.id}
              <select name="status" value={selectedStatus} onChange={(event) => setReviewStatuses((current) => ({ ...current, [gate.id]: event.target.value as "satisfied" | "accepted_exception" | "open" }))}>
                <option value="open">Reopen / not accepted</option>
                <option value="satisfied">Reviewed as satisfied</option>
                <option value="accepted_exception">Accepted with exception</option>
              </select>
            </label>
            <label>Review rationale<textarea name="rationale" required maxLength={4000} /></label>
            <label>Environment / configuration scope<input name="review_scope" required={selectedStatus !== "open"} maxLength={500} placeholder="Name the exact environment and configuration reviewed" /></label>
            <label>Review expiry (ISO 8601 with timezone)<input name="expires_at" required={selectedStatus !== "open"} placeholder="2030-01-31T23:59:59Z" /></label>
            <label>Evidence reference<input name="evidence_reference" required={selectedStatus !== "open"} maxLength={2000} /></label>
            <label>Evidence SHA-256<input name="evidence_sha256" required={selectedStatus !== "open"} pattern="[0-9a-fA-F]{64}" /></label>
            <button type="submit" disabled={Boolean(pendingGates[gate.id])}>{pendingGates[gate.id] ? "Recording review…" : "Append operator review"}</button>
          </form>}
        </article>;
      })}
      <p>Production access granted: no. Gate review status is advisory and remains separate from identity configuration, held-out execution, and deployment controls.</p>
    </>}
  </section>;
}
