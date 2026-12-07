import { useRef, useState } from "react";
import {
  readRestoreAcceptance,
  exportRestoreAcceptancePacket,
  recordRestoreAcceptance,
  type RestoreAcceptanceReport,
  type RestoreAcceptanceStage,
  type RestoreAcceptanceStageId,
} from "../api/client";

const stageIds: RestoreAcceptanceStageId[] = [
  "archive_custody",
  "audit_checkpoint_custody",
  "tenant_identity_mapping",
  "isolated_service_restore",
  "data_rights_separation",
  "decision_owner_acceptance",
];

const SHA256_RE = /^[0-9a-fA-F]{64}$/;
const newRestoreId = () => crypto.randomUUID();

export function RestoreAcceptancePanel() {
  const [restoreId, setRestoreId] = useState("");
  const [report, setReport] = useState<RestoreAcceptanceReport>();
  const [message, setMessage] = useState("Enter the restore ID from the approved recovery change record.");
  const [loading, setLoading] = useState(false);
  const [pendingStages, setPendingStages] = useState<Partial<Record<RestoreAcceptanceStageId, boolean>>>({});
  const pendingActionRef = useRef(false);
  const pendingStagesRef = useRef(new Set<RestoreAcceptanceStageId>());
  const loadSequenceRef = useRef(0);

  const anyStagePending = Object.keys(pendingStages).length > 0;

  async function loadHistory(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (pendingActionRef.current || pendingStagesRef.current.size > 0) return;
    const requestedId = restoreId.trim();
    if (!requestedId) {
      setMessage("Enter a valid restore UUID before loading tenant history.");
      return;
    }
    const sequence = ++loadSequenceRef.current;
    pendingActionRef.current = true;
    setLoading(true);
    try {
      const current = await readRestoreAcceptance(requestedId);
      if (sequence !== loadSequenceRef.current) return;
      setReport(current);
      setMessage(current
        ? "Append-only statements are loaded from this tenant’s audit history."
        : "Live restore history is unavailable; no operator status was inferred from the preview.");
    } catch (error) {
      if (sequence !== loadSequenceRef.current) return;
      setReport(undefined);
      setMessage(error instanceof Error ? error.message : "Unable to load restore acceptance history.");
    } finally {
      pendingActionRef.current = false;
      setLoading(false);
    }
  }

  async function submit(stage: RestoreAcceptanceStageId, form: HTMLFormElement) {
    if (!report || pendingActionRef.current || pendingStagesRef.current.has(stage)) return;
    const values = new FormData(form);
    const status = String(values.get("status")) as "accepted" | "blocked";
    const rationale = String(values.get("rationale") ?? "").trim();
    const reviewScope = String(values.get("review_scope") ?? "").trim();
    const evidenceReference = String(values.get("evidence_reference") ?? "").trim();
    const evidenceSha256 = String(values.get("evidence_sha256") ?? "").trim();
    if (!rationale || !reviewScope || !evidenceReference) {
      setMessage("Provide non-empty rationale, exact scope, and evidence reference.");
      return;
    }
    if (!SHA256_RE.test(evidenceSha256)) {
      setMessage("Evidence SHA-256 must be a 64-character hexadecimal digest.");
      return;
    }
    const boundRestoreId = report.restore_id;
    pendingStagesRef.current.add(stage);
    setPendingStages((current) => ({ ...current, [stage]: true }));
    setMessage("Appending this owner’s recovery statement…");
    try {
      const updated = await recordRestoreAcceptance(boundRestoreId, stage, {
        status,
        rationale,
        review_scope: reviewScope,
        evidence_reference: evidenceReference,
        evidence_sha256: evidenceSha256.toLowerCase(),
      });
      setReport(updated);
      form.reset();
      setMessage("Recovery statement appended to the tenant audit history.");
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "Unable to append recovery statement.");
    } finally {
      pendingStagesRef.current.delete(stage);
      setPendingStages((current) => {
        const next = { ...current };
        delete next[stage];
        return next;
      });
    }
  }

  async function downloadPacket() {
    if (!report || pendingActionRef.current || pendingStagesRef.current.size > 0) return;
    const boundRestoreId = report.restore_id;
    pendingActionRef.current = true;
    setLoading(true);
    try {
      const blob = await exportRestoreAcceptancePacket(boundRestoreId);
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = `restore-acceptance-${boundRestoreId}.json`;
      anchor.click();
      window.setTimeout(() => URL.revokeObjectURL(url), 1000);
      setMessage("Tenant-scoped recovery packet downloaded. Verify its SHA-256 before sharing.");
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "Unable to export recovery packet.");
    } finally {
      pendingActionRef.current = false;
      setLoading(false);
    }
  }

  return <section aria-label="Tenant-scoped restore acceptance">
    <h2>Restore acceptance</h2>
    <p>Collect independent owner checks for one isolated recovery instance. Each statement is append-only and tenant-scoped. Completion records checklist status only; production access and held-out execution remain unauthorized.</p>
    <form className="restore-id-form" onSubmit={(event) => void loadHistory(event)}>
      <label htmlFor="restore-acceptance-id">Restore ID from the recovery change record</label>
      <div className="controls">
        <input
          id="restore-acceptance-id"
          name="restore_id"
          value={restoreId}
          onChange={(event) => {
            loadSequenceRef.current += 1;
            setRestoreId(event.target.value);
            setReport(undefined);
          }}
          pattern="[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"
          required
          aria-describedby="restore-acceptance-id-help"
          placeholder="xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx"
        />
        <button
          type="button"
          disabled={loading || anyStagePending}
          onClick={() => {
            loadSequenceRef.current += 1;
            setRestoreId(newRestoreId());
            setReport(undefined);
          }}
        >
          Generate restore ID
        </button>
        <button type="submit" disabled={loading || anyStagePending}>
          {loading ? "Loading history…" : "Load tenant history"}
        </button>
      </div>
      <small id="restore-acceptance-id-help">All responsible operators must use the same UUID from the change record. Generate it once, then share it through the approved recovery record.</small>
    </form>
    <p role="status">{message}</p>
    {report && <>
      <p>Restore ID: <code>{report.restore_id}</code></p>
      <p>Owner checklist: <strong>{report.owner_checklist_complete ? "complete" : "incomplete"}</strong>. Production access granted: no. Held-out execution authorized: no.</p>
      <button type="button" onClick={() => void downloadPacket()} disabled={loading || anyStagePending}>Download integrity-checkable packet</button>
      <div className="restore-stages">
        {stageIds.map((stage) => {
          const value = report.stages[stage];
          const stagePending = Boolean(pendingStages[stage]);
          return <RestoreStageCard
            key={stage}
            stage={stage}
            value={value}
            events={report.events.filter((event) => event.stage === stage)}
            disabled={loading || stagePending}
            pending={stagePending}
            onSubmit={(form) => void submit(stage, form)}
          />;
        })}
      </div>
      <p>{report.note}</p>
    </>}
  </section>;
}

function RestoreStageCard({
  value, events, disabled, pending, onSubmit,
}: {
  stage: RestoreAcceptanceStageId;
  value: RestoreAcceptanceStage;
  events: RestoreAcceptanceReport["events"];
  disabled: boolean;
  pending: boolean;
  onSubmit: (form: HTMLFormElement) => void;
}) {
  return <article aria-label={value.title}>
    <h3>{value.title}</h3>
    <p>Status: <strong>{value.status}</strong></p>
    <p>Required OIDC role: <code>{value.required_role}</code></p>
    {value.actor_sub && <p>Latest statement by <code>{value.actor_sub}</code> at {value.occurred_at}.</p>}
    {value.rationale && <p>Rationale: {value.rationale}</p>}
    {value.review_scope && <p>Reviewed scope: {value.review_scope}</p>}
    {value.evidence_reference && <p>Evidence: <code>{value.evidence_reference}</code> · SHA-256 recorded, bytes not independently checked here.</p>}
    {value.can_record
      ? <form onSubmit={(event) => { event.preventDefault(); onSubmit(event.currentTarget); }}>
          <label>Status for {value.title}
            <select name="status" defaultValue="accepted">
              <option value="accepted">Owner check accepted</option>
              <option value="blocked">Blocked / needs follow-up</option>
            </select>
          </label>
          <label>Review rationale<textarea name="rationale" required maxLength={4000} /></label>
          <label>Exact scope<input name="review_scope" required maxLength={500} placeholder="Recovery ID, environment, and configuration" /></label>
          <label>Evidence reference<input name="evidence_reference" required maxLength={2000} placeholder="Change record or approved evidence reference" /></label>
          <label>Evidence SHA-256<input name="evidence_sha256" required pattern="[0-9a-fA-F]{64}" /></label>
          <button type="submit" disabled={disabled}>
            {pending ? "Appending statement…" : "Append recovery statement"}
          </button>
        </form>
      : <p>Recording requires <code>{value.required_role}</code> and <code>aetherstack:write</code>.</p>}
    {events.length > 0 && <details>
      <summary>Append-only history ({events.length})</summary>
      <ol>
        {events.map((event) => <li key={event.audit_id}>
          {event.status} · <code>{event.actor_sub}</code> · {event.occurred_at}
          <p>{event.rationale}</p>
          <p>{event.evidence_reference} · SHA-256 <code>{event.evidence_sha256}</code></p>
        </li>)}
      </ol>
    </details>}
  </article>;
}
