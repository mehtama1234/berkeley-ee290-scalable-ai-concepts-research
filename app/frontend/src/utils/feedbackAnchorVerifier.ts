import { decodeUniqueJson, sha256, stableJson } from "./feedbackExportVerifier";

type JsonObject = Record<string, unknown>;
export type FeedbackRetentionVerificationInput = {
  anchorText: string;
  retentionAttestationText: string;
  providerObservationText: string;
  providerReceiptBytes: Uint8Array;
  custodianPublicKeyPem: string;
  expectedCustodianPemSha256: string;
  expectedLatestAnchorSha256: string;
  attestorPublicKeyPem: string;
  expectedAttestorPemSha256: string;
  providerPublicKeyPem: string;
  expectedProviderPemSha256: string;
  previousAnchorText?: string;
  keyTransitionText?: string;
  previousCustodianPublicKeyPem?: string;
  expectedPreviousCustodianPemSha256?: string;
  reviewerPublicKeyPem?: string;
  expectedReviewerPemSha256?: string;
};

function object(value: unknown, label: string): JsonObject {
  if (!value || typeof value !== "object" || Array.isArray(value)) throw Error(`${label} must be a JSON object.`);
  return value as JsonObject;
}

function parseObject(text: string, label: string): JsonObject {
  try { return object(decodeUniqueJson(text), label); }
  catch (error) { throw Error(`${label}: ${error instanceof Error ? error.message : "invalid JSON"}`); }
}

function canonicalCore(value: JsonObject, excluded: string[]): JsonObject {
  return Object.fromEntries(Object.entries(value).filter(([key]) => !excluded.includes(key)));
}

async function sha256Bytes(bytes: Uint8Array): Promise<string> {
  const result = await crypto.subtle.digest("SHA-256", bytes as BufferSource);
  return Array.from(new Uint8Array(result), byte => byte.toString(16).padStart(2, "0")).join("");
}

function publicKeyDer(pem: string, label: string): Uint8Array {
  const body = pem.replace(/-----BEGIN PUBLIC KEY-----|-----END PUBLIC KEY-----|\s/g, "");
  if (!body || !/^[A-Za-z0-9+/]+={0,2}$/.test(body)) throw Error(`${label} is not a PEM public key.`);
  return Uint8Array.from(atob(body), char => char.charCodeAt(0));
}

async function verifyEd25519(pem: string, expectedPemSha256: string, signature: JsonObject,
                             domain: string, digest: string, label: string, requireAlgorithm = true): Promise<void> {
  if (await sha256(pem) !== expectedPemSha256) throw Error(`${label} public-key file pin does not match.`);
  const der = publicKeyDer(pem, label);
  if (await sha256Bytes(der) !== signature.key_id || (requireAlgorithm && signature.algorithm !== "Ed25519")) {
    throw Error(`${label} signer key does not match the pinned key.`);
  }
  let key: CryptoKey;
  try { key = await crypto.subtle.importKey("spki", der as BufferSource, "Ed25519", false, ["verify"]); }
  catch { throw Error("This browser does not support Ed25519 verification."); }
  if (typeof signature.signature_base64 !== "string") throw Error(`${label} signature is missing.`);
  let signatureBytes: Uint8Array;
  try { signatureBytes = Uint8Array.from(atob(signature.signature_base64), char => char.charCodeAt(0)); }
  catch { throw Error(`${label} signature encoding is invalid.`); }
  const valid = await crypto.subtle.verify("Ed25519", key, signatureBytes as BufferSource,
    new TextEncoder().encode(domain + digest) as BufferSource);
  if (!valid) throw Error(`${label} signature does not verify.`);
}

async function checkAnchor(anchor: JsonObject, pem: string, pemPin: string, latestPin: string,
                           previous?: JsonObject, keyTransition?: JsonObject,
                           previousPem?: string, previousPemPin?: string,
                           reviewerPem?: string, reviewerPemPin?: string): Promise<string> {
  if (anchor.schema !== "aetherstack.decision-feedback-audit-anchor/1") throw Error("Unsupported feedback audit anchor schema.");
  if (typeof anchor.sequence !== "number" || anchor.sequence < 1 ||
      (anchor.sequence > 1 && !previous)) throw Error("A prior anchor is required for this sequence.");
  const digest = await sha256(stableJson(canonicalCore(anchor, ["anchor_sha256", "signature"])));
  if (digest !== anchor.anchor_sha256 || digest !== latestPin) throw Error("Anchor digest does not match its content or independently supplied latest pin.");
  await verifyEd25519(pem, pemPin, object(anchor.signature, "Anchor signature"),
    "aetherstack-decision-feedback-audit-anchor-v1\0", digest, "Feedback anchor");
  if (!previous) {
    if (anchor.sequence !== 1 || anchor.previous_anchor_sha256 !== null || keyTransition || anchor.key_transition_sha256) {
      throw Error("Anchor predecessor is missing or a transition was supplied without a predecessor.");
    }
  } else {
    const previousDigest = await sha256(stableJson(canonicalCore(previous, ["anchor_sha256", "signature"])));
    if (previous.schema !== anchor.schema || previousDigest !== previous.anchor_sha256 ||
        anchor.sequence !== (previous.sequence as number) + 1 || anchor.previous_anchor_sha256 !== previousDigest ||
        (anchor.audit_chain_head_id as number) < (previous.audit_chain_head_id as number) ||
        (anchor.audit_chain_head_id === previous.audit_chain_head_id && anchor.audit_chain_head_hash !== previous.audit_chain_head_hash)) {
      throw Error("Anchor history link or audit-head monotonicity does not verify.");
    }
    const currentKeyId = object(anchor.signature, "Anchor signature").key_id;
    const previousKeyId = object(previous.signature, "Previous anchor signature").key_id;
    if (currentKeyId === previousKeyId) {
      if (anchor.custodian_id !== previous.custodian_id || keyTransition || anchor.key_transition_sha256) {
        throw Error("Anchor custodian changed without a key transition.");
      }
      await verifyEd25519(pem, pemPin, object(previous.signature, "Previous anchor signature"),
        "aetherstack-decision-feedback-audit-anchor-v1\0", previousDigest, "Previous feedback anchor");
    } else {
      if (!keyTransition || !previousPem || !previousPemPin || !reviewerPem || !reviewerPemPin ||
          anchor.key_transition_sha256 !== keyTransition.transition_sha256) {
        throw Error("A signed custodian key transition and old/reviewer pins are required.");
      }
      const transitionDigest = await sha256(stableJson(canonicalCore(keyTransition, ["transition_sha256", "signatures"])));
      if (keyTransition.schema !== "aetherstack.feedback-anchor-key-transition/1" ||
          transitionDigest !== keyTransition.transition_sha256 || transitionDigest !== anchor.key_transition_sha256 ||
          keyTransition.previous_anchor_sha256 !== previousDigest || keyTransition.previous_sequence !== previous.sequence ||
          keyTransition.previous_custodian_id !== previous.custodian_id || keyTransition.previous_key_id !== previousKeyId ||
          keyTransition.successor_custodian_id !== anchor.custodian_id || keyTransition.successor_key_id !== currentKeyId ||
          keyTransition.sequence !== anchor.sequence || !Number.isFinite(Date.parse(String(keyTransition.effective_at))) ||
          Date.parse(String(keyTransition.effective_at)) > Date.now()) {
        throw Error("Key transition does not bind the old and successor anchors or is not yet effective.");
      }
      const approvals = keyTransition.signatures;
      if (!Array.isArray(approvals) || approvals.length !== 3) throw Error("Key transition needs three signatures.");
      const byRole = new Map(approvals.map(item => [(item as JsonObject).role, item as JsonObject]));
      if (byRole.size !== 3 || !["previous_custodian", "successor_custodian", "independent_reviewer"].every(role => byRole.has(role)) ||
          new Set(approvals.map(item => (item as JsonObject).key_id)).size !== 3) throw Error("Key transition signers must be distinct.");
      await verifyEd25519(previousPem, previousPemPin, byRole.get("previous_custodian")!,
        "aetherstack-feedback-anchor-key-transition-v1\0", transitionDigest, "Previous custodian approval", false);
      await verifyEd25519(pem, pemPin, byRole.get("successor_custodian")!,
        "aetherstack-feedback-anchor-key-transition-v1\0", transitionDigest, "Successor key possession", false);
      await verifyEd25519(reviewerPem, reviewerPemPin, byRole.get("independent_reviewer")!,
        "aetherstack-feedback-anchor-key-transition-v1\0", transitionDigest, "Independent reviewer signature", false);
      await verifyEd25519(previousPem, previousPemPin, object(previous.signature, "Previous anchor signature"),
        "aetherstack-decision-feedback-audit-anchor-v1\0", previousDigest, "Previous feedback anchor");
    }
  }
  return digest;
}

export async function verifySavedFeedbackRetention(input: FeedbackRetentionVerificationInput): Promise<{
  anchorSha256: string;
  sequence: number;
  keyTransitionVerified: boolean;
}> {
  const anchorBytes = new TextEncoder().encode(input.anchorText);
  const anchor = parseObject(input.anchorText, "Feedback audit anchor");
  const previous = input.previousAnchorText
    ? parseObject(input.previousAnchorText, "Previous feedback audit anchor") : undefined;
  const keyTransition = input.keyTransitionText
    ? parseObject(input.keyTransitionText, "Feedback anchor key transition") : undefined;
  const anchorSha = await checkAnchor(anchor, input.custodianPublicKeyPem, input.expectedCustodianPemSha256,
    input.expectedLatestAnchorSha256, previous, keyTransition,
    input.previousCustodianPublicKeyPem, input.expectedPreviousCustodianPemSha256,
    input.reviewerPublicKeyPem, input.expectedReviewerPemSha256);
  const artifactSha = await sha256Bytes(anchorBytes);

  const observationBytes = new TextEncoder().encode(input.providerObservationText);
  const observation = parseObject(input.providerObservationText, "Provider readback observation");
  if (observation.schema !== "aetherstack.external-audit-provider-readback-observation/1") throw Error("Unsupported provider observation schema.");
  const receiptDigest = await sha256(stableJson(canonicalCore(observation, ["receipt_sha256", "signature"])));
  if (receiptDigest !== observation.receipt_sha256) throw Error("Provider observation digest does not verify.");
  const providerSignature = object(observation.signature, "Provider observation signature");
  if (providerSignature.schema !== "aetherstack.external-audit-provider-retention-signature/1") {
    throw Error("Provider observation signature schema is unsupported.");
  }
  await verifyEd25519(input.providerPublicKeyPem, input.expectedProviderPemSha256, providerSignature,
    "aetherstack-external-audit-provider-retention-receipt-v1\0", receiptDigest, "Provider observation");
  if (observation.checkpoint_sha256 !== anchorSha || observation.stored_artifact_sha256 !== artifactSha) {
    throw Error("Provider observation does not bind the uploaded anchor bytes.");
  }

  const retention = parseObject(input.retentionAttestationText, "Retention attestation");
  if (retention.schema !== "aetherstack.external-audit-retention-attestation/1") throw Error("Unsupported retention attestation schema.");
  const retentionDigest = await sha256(stableJson(canonicalCore(retention, ["attestation_sha256", "signature"])));
  const receiptEvidenceSha = await sha256Bytes(input.providerReceiptBytes);
  if (retentionDigest !== retention.attestation_sha256 || retention.checkpoint_sha256 !== anchorSha ||
      retention.checkpoint_artifact_sha256 !== artifactSha || retention.retrieved_artifact_sha256 !== artifactSha ||
      retention.provider_observation_sha256 !== await sha256Bytes(observationBytes) ||
      retention.provider_receipt_evidence_sha256 !== receiptEvidenceSha ||
      retention.provider_signer_key_id !== providerSignature.key_id || retention.provider_id !== observation.provider_id ||
      retention.external_receipt_id !== observation.external_receipt_id || retention.object_identity !== observation.object_identity ||
      retention.retrieval_reference !== observation.retrieval_reference || retention.retrieved_at !== observation.observed_at ||
      retention.retention_until !== observation.retention_until) {
    throw Error("Retention attestation does not bind the uploaded anchor, provider observation, or receipt evidence.");
  }
  const attestorSignature = object(retention.signature, "Retention attestation signature");
  if (attestorSignature.schema !== "aetherstack.external-audit-retention-attestation-signature/1" ||
      attestorSignature.key_id === object(anchor.signature, "Anchor signature").key_id) {
    throw Error("Retention attestor signature schema is unsupported or its key is not distinct from the anchor custodian.");
  }
  await verifyEd25519(input.attestorPublicKeyPem, input.expectedAttestorPemSha256, attestorSignature,
    "aetherstack-external-audit-retention-attestation-v1\0", retentionDigest, "Retention attestation");
  return { anchorSha256: anchorSha, sequence: anchor.sequence as number, keyTransitionVerified: Boolean(keyTransition) };
}
