import type { DecisionFeedbackAuditProof, DecisionFeedbackExport, DecisionFeedbackReport } from "../api/client";

type JsonObject = Record<string, unknown>;

export function decodeUniqueJson(text: string): unknown {
  let offset = 0;
  const whitespace = () => { while (/\s/.test(text[offset] ?? "")) offset += 1; };
  const parseString = (): string => {
    const start = offset;
    offset += 1;
    while (offset < text.length) {
      const char = text[offset++];
      if (char === "\\") offset += 1;
      else if (char === '"') {
        try { return JSON.parse(text.slice(start, offset)) as string; }
        catch { throw Error("Invalid JSON string."); }
      }
    }
    throw Error("Unterminated JSON string.");
  };
  const parseValue = (): unknown => {
    whitespace();
    const char = text[offset];
    if (char === '"') return parseString();
    if (char === "{") {
      offset += 1;
      whitespace();
      const object = Object.create(null) as JsonObject;
      const keys = new Set<string>();
      if (text[offset] === "}") { offset += 1; return object; }
      while (offset < text.length) {
        whitespace();
        if (text[offset] !== '"') throw Error("Expected a JSON object key.");
        const key = parseString();
        if (keys.has(key)) throw Error(`Duplicate JSON property: ${key}`);
        keys.add(key);
        whitespace();
        if (text[offset++] !== ":") throw Error("Expected a colon after a JSON property.");
        Object.defineProperty(object, key, { value: parseValue(), enumerable: true, writable: true, configurable: true });
        whitespace();
        const delimiter = text[offset++];
        if (delimiter === "}") return object;
        if (delimiter !== ",") throw Error("Expected a comma between JSON properties.");
      }
      throw Error("Unterminated JSON object.");
    }
    if (char === "[") {
      offset += 1;
      whitespace();
      const array: unknown[] = [];
      if (text[offset] === "]") { offset += 1; return array; }
      while (offset < text.length) {
        array.push(parseValue());
        whitespace();
        const delimiter = text[offset++];
        if (delimiter === "]") return array;
        if (delimiter !== ",") throw Error("Expected a comma between JSON array items.");
      }
      throw Error("Unterminated JSON array.");
    }
    for (const [token, value] of [["true", true], ["false", false], ["null", null]] as const) {
      if (text.startsWith(token, offset)) { offset += token.length; return value; }
    }
    const number = /^-?(?:0|[1-9]\d*)(?:\.\d+)?(?:[eE][+-]?\d+)?/.exec(text.slice(offset));
    if (number) {
      offset += number[0].length;
      const value = Number(number[0]);
      if (!Number.isFinite(value)) throw Error("JSON number is outside the supported range.");
      return value;
    }
    throw Error("Invalid JSON value.");
  };
  const value = parseValue();
  whitespace();
  if (offset !== text.length) throw Error("Unexpected data after JSON value.");
  return value;
}

export function stableJson(value: unknown, escapeNonAscii = false): string {
  if (value === null || typeof value !== "object") {
    const encoded = JSON.stringify(value) ?? "null";
    return escapeNonAscii
      ? encoded.replace(/[^\x00-\x7f]/g, char => `\\u${char.charCodeAt(0).toString(16).padStart(4, "0")}`)
      : encoded;
  }
  if (Array.isArray(value)) return `[${value.map(item => stableJson(item, escapeNonAscii)).join(",")}]`;
  const entries = Object.entries(value).sort(([left], [right]) => left < right ? -1 : left > right ? 1 : 0);
  return `{${entries.map(([key, item]) =>
    `${stableJson(key, escapeNonAscii)}:${stableJson(item, escapeNonAscii)}`,
  ).join(",")}}`;
}

export async function sha256(text: string): Promise<string> {
  const digest = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(text));
  return Array.from(new Uint8Array(digest), byte => byte.toString(16).padStart(2, "0")).join("");
}

function object(value: unknown, label: string): JsonObject {
  if (!value || typeof value !== "object" || Array.isArray(value)) throw Error(`${label} must be a JSON object.`);
  return value as JsonObject;
}

export async function verifySavedFeedbackExport(
  exportText: string,
  proofText: string,
  currentReport?: DecisionFeedbackReport,
): Promise<{ freshness: "current" | "stale" | "not_checked" }> {
  const artifact = object(decodeUniqueJson(exportText), "Feedback export") as unknown as DecisionFeedbackExport;
  const proof = object(decodeUniqueJson(proofText), "Audit proof") as unknown as DecisionFeedbackAuditProof;
  if (artifact.schema !== "aetherstack.decision-feedback-export/1" || artifact.schema_version !== 1 ||
      typeof artifact.tenant_id !== "string" || !artifact.tenant_id) throw Error("Unsupported feedback export schema or tenant binding.");
  if (proof.schema !== "aetherstack.decision-feedback-audit-proof/1" || proof.schema_version !== 1) {
    throw Error("Unsupported feedback audit proof schema.");
  }
  if (proof.tenant_id !== artifact.tenant_id) throw Error("Export and proof tenant IDs do not match.");
  if (artifact.report.schema !== "aetherstack.decision-feedback-report/1" || artifact.report.schema_version !== 1 ||
      artifact.report.scope !== "authenticated_tenant") throw Error("Unsupported tenant feedback report schema.");
  const canonicalValue = object(decodeUniqueJson(artifact.report_canonical_json), "Canonical feedback report");
  if (stableJson(canonicalValue) !== stableJson(artifact.report)) throw Error("Canonical report text does not match the embedded report.");
  if (await sha256(artifact.report_canonical_json) !== artifact.report_sha256 ||
      proof.report_sha256 !== artifact.report_sha256) throw Error("Report or proof report digest does not match.");
  const event = object(artifact.audit_event, "Export audit event");
  if (event.tenant_id !== artifact.tenant_id || event.action !== "decision_record.feedback_report.export" ||
      !event.details || typeof event.details !== "object" ||
      (event.details as JsonObject).report_sha256 !== artifact.report_sha256 ||
      (event.details as JsonObject).report_schema_version !== 1) throw Error("Export audit event is not bound to this tenant report.");
  const unsignedEvent = Object.fromEntries(Object.entries(event).filter(([key]) => key !== "event_hash"));
  if (await sha256(stableJson(unsignedEvent, true)) !== event.event_hash) {
    throw Error("Export audit event hash does not verify.");
  }
  const artifactCore = {
    schema: artifact.schema,
    schema_version: artifact.schema_version,
    tenant_id: artifact.tenant_id,
    report_sha256: artifact.report_sha256,
    report_canonical_json: artifact.report_canonical_json,
    audit_event: artifact.audit_event,
  };
  if (await sha256(stableJson(artifactCore)) !== artifact.artifact_sha256) throw Error("Feedback export envelope digest does not verify.");
  if (proof.audit_event.event_hash !== event.event_hash || proof.audit_event.audit_id !== event.audit_id ||
      stableJson(proof.audit_event) !== stableJson(event) || proof.audit_event.details.report_sha256 !== proof.report_sha256) {
    throw Error("Audit proof event does not match the feedback export.");
  }
  if (proof.predecessor.audit_id !== event.audit_id - 1 || proof.predecessor.event_hash !== event.previous_hash ||
      proof.current_chain_head.audit_id < event.audit_id || proof.audit_chain_event_count < proof.current_chain_head.audit_id) {
    throw Error("Audit proof predecessor or chain head does not match the export event.");
  }
  if (proof.current_chain_head.audit_id === event.audit_id && proof.current_chain_head.event_hash !== event.event_hash) {
    throw Error("Audit proof current head hash does not match the export event.");
  }
  if (proof.local_chain_verified !== true || proof.issuer_authenticated !== false ||
      proof.independently_anchored !== false || proof.anti_rollback_protection !== false) {
    throw Error("Audit proof is missing its local verification or closed authorization claims.");
  }
  const unsignedProof = Object.fromEntries(Object.entries(proof).filter(([key]) => key !== "proof_sha256"));
  if (await sha256(stableJson(unsignedProof)) !== proof.proof_sha256) throw Error("Audit proof digest does not verify.");
  let freshness: "current" | "stale" | "not_checked" = "not_checked";
  if (currentReport) freshness = stableJson(currentReport) === stableJson(artifact.report) ? "current" : "stale";
  return { freshness };
}
