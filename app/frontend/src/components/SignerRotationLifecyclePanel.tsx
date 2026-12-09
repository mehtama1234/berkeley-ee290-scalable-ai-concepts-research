import { useEffect, useState } from "react";
import { readSignerRotationLifecycleView } from "../api/client";
import type { SignerRotationLifecycleView } from "../api/client";

export function SignerRotationLifecyclePanel() {
  const [view, setView] = useState<SignerRotationLifecycleView>();
  const [message, setMessage] = useState("Loading tenant-scoped signer lifecycle review…");
  useEffect(() => {
    let active = true;
    readSignerRotationLifecycleView().then((result) => {
      if (!active) return;
      setView(result);
      setMessage(result ? (result.available ? "Verified tenant governance bundle loaded." : "No tenant governance bundle is configured.") : "The live Workbench API is unavailable; no governance status was inferred.");
    }).catch((error) => {
      if (active) setMessage(error instanceof Error ? error.message : "Unable to verify signer lifecycle review.");
    });
    return () => { active = false; };
  }, []);
  const review = view?.lifecycle_review;
  const reconciliation = view?.reconciliation;
  const feedbackTransitions = view?.feedback_anchor_transition_review;
  return <section aria-label="Signer rotation lifecycle review">
    <h2>Signer rotation lifecycle review</h2>
    <p>Read-only, tenant-scoped view. Signed reviewer statements describe review disposition; they do not activate a policy or grant runtime access.</p>
    <p role="status">{message}</p>
    {view?.available && <>
      <p>Snapshot: <code>{view.snapshot_sha256}</code> · captured {view.captured_at}</p>
      <h3>Key lifecycle</h3>
      {(review?.keys ?? []).map((key, index) => <article key={String(key.key_id ?? index)}>
        <strong>{String(key.key_id ?? "Unidentified key")}</strong>
        <p>Lifecycle state: {String(key.rotation_state ?? "not reported")}</p>
        <p>Custody attestation authenticated: {key.custody_attestation_authenticated === true ? "yes" : "no"}; recovery covered: {key.recovery_covered === true ? "yes" : "no"}.</p>
      </article>)}
      <h3>Reviewer acknowledgement</h3>
      {reconciliation?.current_acknowledgement
        ? <p>Current snapshot disposition: <strong>{reconciliation.current_acknowledgement.disposition}</strong> by {reconciliation.current_acknowledgement.approver_id} (receipt {reconciliation.current_acknowledgement.receipt_id}).</p>
        : <p>No verified acknowledgement is bound to this exact snapshot.</p>}
      <p>Stale acknowledgements: {reconciliation?.stale_acknowledgements.length ?? 0}; indexed proofs not supplied or verified: {reconciliation?.unverified_indexed_acknowledgements.length ?? 0}.</p>
      <h3>Feedback-anchor custodian transitions</h3>
      {feedbackTransitions?.transitions?.length ? <>
        <p>Transition signatures and anchor-chain continuity verified with the supplied public-key pins: {feedbackTransitions.all_signatures_verified && feedbackTransitions.chain_continuity_verified ? "yes" : "no"}. Reviewer identity and independence remain unverified.</p>
        {feedbackTransitions.transitions.map((transition) => <article key={transition.transition_sha256}>
          <strong>Anchor sequence {transition.sequence}</strong>
          <p>{transition.previous_custodian_id} → {transition.successor_custodian_id}; reviewer claim: {transition.reviewer_id_claim}; effective time reached: {transition.effective ? "yes" : "no"}.</p>
          <p>Transition digest: <code>{transition.transition_sha256}</code></p>
        </article>)}
      </> : <p>No feedback-anchor custodian transitions are included in this bundle.</p>}
      <p>Policy activation observed: no. Production access granted: no. Authorization changed: no.</p>
    </>}
  </section>;
}
