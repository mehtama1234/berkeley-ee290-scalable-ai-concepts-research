import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { execFileSync } from "node:child_process";
import { mkdtemp, readFile, readdir, rm, writeFile } from "node:fs/promises";
import { chromium } from "playwright";
import { fileURLToPath } from "node:url";
import { tmpdir } from "node:os";
import { join } from "node:path";

const origin = process.env.WORKBENCH_URL || "http://127.0.0.1:3000";
const recordPath = fileURLToPath(new URL(
  "../../../data/exports/federated-evidence/signaldesk-inference-aware-test-time-scaling.json",
  import.meta.url,
));
const secondRecordPath = fileURLToPath(new URL(
  "../../../data/exports/federated-evidence/google-deepmind-roofline-mml.json",
  import.meta.url,
));
const outcomeEvidencePath = fileURLToPath(new URL("../../backend/tests/fixtures/decision-outcome-evidence-matched.json", import.meta.url));
const reviewPacketVerifierPath = fileURLToPath(new URL("../../../scripts/verify_decision_review_packet.py", import.meta.url));
const calibrationVerifierPath = fileURLToPath(new URL("../../../scripts/verify_calibration_artifact.py", import.meta.url));
const outcomeEvidenceReference = `data/evidence/synthetic-browser-outcome-${process.pid}.json`;
const outcomeEvidencePublishedPath = fileURLToPath(new URL(`../../../${outcomeEvidenceReference}`, import.meta.url));
const outcomeEvidence = await readFile(outcomeEvidencePath);
const outcomeEvidenceRecord = JSON.parse(outcomeEvidence);
const outcomeEvidenceDigest = createHash("sha256").update(outcomeEvidence).digest("hex");
const matchedMetricsPath = fileURLToPath(new URL("../../backend/tests/fixtures/decision-record-matched-block-metrics.synthetic.json", import.meta.url));
const matchedMetricsBytes = await readFile(matchedMetricsPath);
const matchedMetricsDigest = createHash("sha256").update(matchedMetricsBytes).digest("hex");
const matchedMetricsReference = "app/backend/tests/fixtures/decision-record-matched-block-metrics.synthetic.json";
const packageMetricsPath = fileURLToPath(new URL("../../backend/tests/fixtures/decision-record-feedback-package-two-blocks.synthetic.json", import.meta.url));
const packageMetricsBytes = await readFile(packageMetricsPath);
const packageMetricsDigest = createHash("sha256").update(packageMetricsBytes).digest("hex");
const packageMetricsReference = "app/backend/tests/fixtures/decision-record-feedback-package-two-blocks.synthetic.json";
const costManifestPath = fileURLToPath(new URL("../../backend/tests/fixtures/attempt-cost-evidence-manifest.synthetic.json", import.meta.url));
const costManifestBytes = await readFile(costManifestPath);
const costManifestDigest = createHash("sha256").update(costManifestBytes).digest("hex");
const taskEvidencePath = fileURLToPath(new URL("../../backend/tests/fixtures/decision-record-evidence.txt", import.meta.url));
const taskEvidenceDigest = createHash("sha256").update(await readFile(taskEvidencePath)).digest("hex");
const policyConfigurations = {};
for (const [arm, filename] of Object.entries({ incumbent: "incumbent.json", servingPlanner: "serving-planner.json", aetherstack: "aetherstack.json" })) {
  const configPath = fileURLToPath(new URL(`../../backend/tests/fixtures/arm-configs/${filename}`, import.meta.url));
  const configBytes = await readFile(configPath);
  policyConfigurations[arm] = {
    source_reference: `app/backend/tests/fixtures/arm-configs/${filename}`,
    source_sha256: createHash("sha256").update(configBytes).digest("hex"),
    policy_id: `synthetic-${arm}`,
    version: "fixture-v1",
  };
}
const trialProtocolDigest = "8e7bcdb90dcce02cc319b524186e204765d3d76b104173846f6e644779113614";
const trialProtocolTenantNamespace = "tenant-25bf8e1a2393f1108d37029b3df5593236c755742ec93465bbafa9b290bddcf6";
const trialProtocolManifestPath = fileURLToPath(new URL(
  `../../backend/tests/fixtures/frozen-trial-registrations/${trialProtocolTenantNamespace}/${trialProtocolDigest}/manifest.json`,
  import.meta.url,
));
const trialProtocolManifest = JSON.parse(await readFile(trialProtocolManifestPath, "utf-8"));
assert.equal(trialProtocolManifest.protocol_sha256, trialProtocolDigest);
assert.equal(trialProtocolManifest.execution_authorized, false);
assert.equal(trialProtocolManifest.workbench_preregistration_sha256,
  createHash("sha256").update(await readFile(fileURLToPath(new URL(
    `../../backend/tests/fixtures/frozen-trial-registrations/${trialProtocolTenantNamespace}/${trialProtocolDigest}/workbench-preregistration.json`,
    import.meta.url,
  )))).digest("hex"));
const expected = await readFile(recordPath);
const digest = createHash("sha256").update(expected).digest("hex");
const secondExpected = await readFile(secondRecordPath);
const secondDigest = createHash("sha256").update(secondExpected).digest("hex");
const secondRecord = JSON.parse(secondExpected.toString("utf-8"));
const browser = await chromium.launch();
const errors = [];
try {
  await writeFile(outcomeEvidencePublishedPath, outcomeEvidence);
  const page = await browser.newPage({ acceptDownloads: true });
  page.on("pageerror", (error) => errors.push(error.message));
  await page.goto(origin + "/");
  const workspace = page.locator('section[aria-labelledby="private-evidence-title"]');
  await workspace.getByRole("status").filter({ hasText: /Private records are scoped|No private evidence has been imported/ }).waitFor();
  const importResponse = page.waitForResponse((response) =>
    response.request().method() === "POST" && response.url().endsWith("/api/v1/private-evidence"),
  );
  await workspace.getByLabel("Import private evidence JSON").setInputFiles(recordPath);
  assert.equal((await importResponse).status(), 201);
  const row = workspace.getByRole("row").filter({ hasText: "signaldesk:sig:inference-aware-and-test-time-scaling-laws:001" });
  await row.waitFor();
  assert.equal(await row.getByRole("cell").nth(5).getByText(digest).count(), 1);
  const secondImportResponse = page.waitForResponse((response) =>
    response.request().method() === "POST" && response.url().endsWith("/api/v1/private-evidence"),
  );
  await workspace.getByLabel("Import private evidence JSON").setInputFiles(secondRecordPath);
  assert.equal((await secondImportResponse).status(), 201);
  const secondRow = workspace.getByRole("row").filter({ hasText: secondRecord.record_id });
  await secondRow.waitFor();
  assert.equal(await secondRow.getByRole("cell").nth(5).getByText(secondDigest).count(), 1);
  await workspace.getByLabel("Left evidence record").selectOption(digest);
  await workspace.getByLabel("Right evidence record").selectOption(secondDigest);
  const comparisonResponse = page.waitForResponse((response) =>
    response.request().method() === "POST" && response.url().endsWith("/api/v1/private-evidence/compare"),
  );
  await workspace.getByRole("button", { name: "Compare selected evidence" }).click();
  const compared = await comparisonResponse;
  assert.equal(compared.status(), 200);
  const comparison = await compared.json();
  assert.equal(comparison.dimensions_compatible, false);
  assert.equal(comparison.eligible_for_decision_review, false);
  assert.ok(comparison.mismatches.length > 0);
  const comparisonPanel = workspace.getByLabel("Tenant evidence comparison result");
  await comparisonPanel.getByText(/dimensions incompatible; eligible for decision review: no/).waitFor();
  await comparisonPanel.getByText(/do not establish permission to use or share the evidence/).waitFor();
  assert.deepEqual(await (await page.request.post(origin + "/api/v1/private-evidence/compare", {
    data: { left: digest, right: secondDigest },
  })).json(), comparison);
  const listed = await (await page.request.get(origin + "/api/v1/private-evidence")).json();
  const privateRecord = listed.records.find((item) => item.record_sha256 === digest);
  assert.match(privateRecord.decision_source_reference, /^aetherstack-private:\/\/sha256\/[0-9a-f]{64}$/);
  const outcomePolicyMetrics = outcomeEvidenceRecord.policies;
  await page.context().grantPermissions(["clipboard-read", "clipboard-write"], { origin });
  await row.getByRole("button", { name: "Copy source reference JSON" }).click();
  const sourcePair = JSON.parse(await page.evaluate(() => navigator.clipboard.readText()));
  assert.deepEqual(sourcePair, {
    source_reference: privateRecord.decision_source_reference,
    source_sha256: digest,
  });

  const decision = page.locator('section[aria-label="Matched three-policy decision record"]');
  await decision.getByLabel("Workload / cohort").fill("two-task local evidence-link smoke");
  await decision.getByLabel("Acceptance rule").fill("recorded checks and review");
  await decision.getByLabel("Deadline rule").fill("fixed per-task deadline");
  await decision.getByLabel("Predeclared reversal condition").fill("retain incumbent if the paired interval includes zero");
  const outcomes = {
    total_spend_usd: 12, submitted: 2, accepted: 1, on_time: 1,
    accepted_on_time: 1, human_interventions: 0,
  };
  const policies = { incumbent: outcomes, servingPlanner: outcomes, aetherstack: outcomes };
  const block = {
    block_id: "private-evidence-block", eligible_tasks: 2,
    source_reference: matchedMetricsReference, source_sha256: matchedMetricsDigest,
    source_json_pointer: "/blocks/0", policies,
  };
  const costBreakdown = {
    model_inference_usd: 4, tool_execution_usd: 1, evaluation_usd: 0.5,
    human_review_usd: 0.5, infrastructure_usd: 0, other_usd: 0,
  };
  const taskRecords = ["browser-task-1", "browser-task-2"].map((taskId, index) => ({
    task_id: taskId, block_id: "private-evidence-block",
    task_reference: "app/backend/tests/fixtures/decision-record-evidence.txt", task_sha256: taskEvidenceDigest,
    policies: Object.fromEntries(["incumbent", "servingPlanner", "aetherstack"].map(policy => {
      const accepted = index === 0;
      return [policy, {
        submitted: true, accepted, on_time: accepted, review_required: true, human_interventions: 0,
        attempts: [{
          attempt_number: 1, spend_usd: 6, cost_breakdown: costBreakdown,
          cost_source_reference: "app/backend/tests/fixtures/attempt-cost-evidence-manifest.synthetic.json",
          cost_source_sha256: costManifestDigest, automated_checks: accepted ? "passed" : "failed",
          human_review: accepted ? "accepted" : "rejected",
          ...(accepted ? { patch_reference: "app/backend/tests/fixtures/decision-record-evidence.txt", patch_sha256: taskEvidenceDigest } : {}),
          review_reference: "app/backend/tests/fixtures/decision-record-evidence.txt", review_sha256: taskEvidenceDigest,
        }],
      }];
    })),
  }));
  await decision.getByLabel("Eligible tasks in frozen cohort").fill("2");
  await decision.getByLabel("Three-arm policy configuration sources JSON").fill(JSON.stringify(policyConfigurations));
  await decision.getByLabel("Predicted policy").selectOption("aetherstack");
  await decision.getByLabel("Initial operator plan before seeing held-out results").selectOption("retain_incumbent");
  await decision.getByLabel("Why this policy is predicted").fill("The synthetic matched fixture predicts lower point cost for AetherStack.");
  await decision.getByLabel("Minimum patch acceptance rate (%)").fill("50");
  await decision.getByLabel("Minimum deadline attainment rate (%)").fill("50");
  await decision.getByLabel("Maximum acceptance decline vs incumbent (percentage points)").fill("0");
  await decision.getByLabel("Maximum deadline decline vs incumbent (percentage points)").fill("0");
  await decision.getByLabel("Minimum worthwhile cost reduction (%)").fill("0");
  const registrationResponse = page.waitForResponse((response) =>
    response.request().method() === "POST" && response.url().endsWith("/api/v1/decision-preregistrations"),
  );
  await decision.getByRole("button", { name: "Register prediction before outcomes" }).click();
  const registered = await registrationResponse;
  assert.equal(registered.status(), 201);
  const preregistration = await registered.json();
  assert.equal(preregistration.schema_version, 5);
  assert.equal(Object.hasOwn(preregistration, "lab09_scenario_configuration"), false);
  assert.deepEqual(preregistration.policy_configurations, policyConfigurations);
  await decision.getByLabel("Evidence origin (self-declared)").selectOption("synthetic");
  await decision.getByText("Add source-linked matched blocks for uncertainty").click();
  await decision.getByLabel("Matched block evidence JSON").fill(JSON.stringify([block]));
  await decision.getByLabel("Per-task attempt, cost, patch and review ledger JSON").fill(JSON.stringify(taskRecords));
  for (const name of ["Operator incumbent", "Serving planner", "AetherStack recommendation"]) {
    for (const [label, value] of [
      ["Total attributable spend (USD)", "12"], ["Submitted tasks", "2"],
      ["Accepted tasks", "1"], ["Tasks finished by deadline", "1"],
      ["Accepted and on time", "1"], ["Tasks needing human intervention", "0"],
    ]) await decision.getByLabel(`${name}: ${label}`).fill(value);
  }
  const saveResponse = page.waitForResponse((response) =>
    response.request().method() === "POST" && response.url().endsWith("/api/v1/decision-records"),
  );
  await decision.getByRole("button", { name: "Save durable record to Workbench" }).click();
  const saved = await saveResponse;
  assert.equal(saved.status(), 201);
  const decisionRecord = await saved.json();
  const decisionCreatePayload = saved.request().postDataJSON();
  assert.equal(decisionRecord.evidence_origin, "synthetic");
  assert.equal(decisionRecord.comparison.next_measurement.action, "complete_registered_sample");
  assert.equal(decisionRecord.prediction_assessment.planned_matched_blocks_complete, false);
  assert.equal(decisionRecord.prediction_assessment.prediction_check_eligible, false);
  assert.equal(decisionRecord.prediction_assessment.status, "inconclusive");
  assert.equal(decisionRecord.prediction_assessment.diagnostic_status, "inconclusive");
  assert.equal(decisionRecord.prediction_assessment.policy_configurations_match_preregistration, true);
  assert.equal(decisionRecord.prediction_assessment.complete_task_ledger, true);
  assert.equal(decisionRecord.prediction_assessment.complete_attributable_cost_ledger, true);
  assert.equal(decisionRecord.comparison.source_integrity.source_bytes_verified, true);
  assert.equal(decisionRecord.comparison.source_integrity.verified_count, 6);
  assert.equal(decisionRecord.comparison.uncertainty.block_count, 1);
  const savedRecord = await (await page.request.get(origin + "/api/v1/decision-records/" + decisionRecord.id)).json();
  assert.equal(savedRecord.matched_blocks[0].source_reference, matchedMetricsReference);
  await decision.getByRole("status").filter({ hasText: /Saved to the Workbench/ }).waitFor();
  await decision.getByText(/aetherstack:trial:decision-owner.*aetherstack:trial:outcome-reviewer/).waitFor();

  await decision.getByLabel("Operator decision").selectOption("adopt_aetherstack");
  await decision.getByLabel("Decision rationale").fill("The preregistered recommendation was adopted in this synthetic UI test.");
  const choiceResponse = page.waitForResponse((response) =>
    response.request().method() === "POST" && response.url().endsWith(`/api/v1/decision-records/${decisionRecord.id}/operator-decision`),
  );
  await decision.getByRole("button", { name: "Append operator decision" }).click();
  const choiceEvent = await choiceResponse;
  assert.equal(choiceEvent.status(), 201);
  assert.equal((await choiceEvent.json()).details.authorization_role, "local_synthetic");
  await decision.getByLabel("Implementation status").selectOption("implemented");
  await decision.getByLabel("Observed result").selectOption("confirmed");
  await decision.getByLabel("Outcome summary").fill("Synthetic matched evidence exercises the uncertainty check; it is not operator evidence.");
  await decision.getByLabel("Outcome evidence reference (optional)").fill(outcomeEvidenceReference);
  await decision.getByLabel("Outcome evidence SHA-256 (optional)").fill(outcomeEvidenceDigest);
  await decision.getByLabel("Observed metrics by policy (optional JSON)").fill(JSON.stringify(outcomePolicyMetrics));
  const preflightResponse = page.waitForResponse((response) =>
    response.request().method() === "POST" && response.url().endsWith(`/api/v1/decision-records/${decisionRecord.id}/outcomes/preflight`),
  );
  await decision.getByRole("button", { name: "Preflight outcome (no audit write)" }).click();
  const preflight = await preflightResponse;
  assert.equal(preflight.status(), 200);
  const preflightResult = await preflight.json();
  assert.equal(preflightResult.preflight_only, true);
  assert.equal(preflightResult.record_written, false);
  assert.equal(preflightResult.details.evidence_verification.status, "verified");
  assert.equal(preflightResult.details.evidence_verification.metrics_reconciliation, "verified_matches_source");
  assert.equal(preflightResult.details.reported_metric_comparison.status, "point_reversed");
  await decision.getByRole("status").filter({ hasText: /No outcome or audit event was written/ }).waitFor();
  await decision.getByLabel("Outcome summary").fill("Edited after preflight; the preview must be cleared.");
  await page.waitForFunction(() => ![...document.querySelectorAll('[role="status"]')].some(node => node.textContent.includes("No outcome or audit event was written")));
  await decision.getByLabel("Outcome summary").fill("Synthetic matched evidence exercises the uncertainty check; it is not operator evidence.");
  const refreshedPreflightResponse = page.waitForResponse((response) =>
    response.request().method() === "POST" && response.url().endsWith(`/api/v1/decision-records/${decisionRecord.id}/outcomes/preflight`),
  );
  await decision.getByRole("button", { name: "Preflight outcome (no audit write)" }).click();
  assert.equal((await refreshedPreflightResponse).status(), 200);
  await decision.getByRole("status").filter({ hasText: /No outcome or audit event was written/ }).waitFor();
  const afterPreflight = await (await page.request.get(origin + "/api/v1/decision-records/" + decisionRecord.id)).json();
  assert.equal(afterPreflight.operator_feedback.length, 1);
  const outcomeResponse = page.waitForResponse((response) =>
    response.request().method() === "POST" && response.url().endsWith(`/api/v1/decision-records/${decisionRecord.id}/outcomes`),
  );
  await decision.getByRole("button", { name: "Append outcome follow-up" }).click();
  const outcomeEvent = await outcomeResponse;
  assert.equal(outcomeEvent.status(), 201);
  const outcomeDetails = (await outcomeEvent.json()).details;
  assert.equal(outcomeDetails.authorization_role, "local_synthetic");
  assert.equal(outcomeDetails.observed_eligible_task_count, 2);
  assert.equal(outcomeDetails.evidence_verification.status, "verified");
  assert.equal(outcomeDetails.evidence_verification.source_bytes_verified, true);
  assert.equal(outcomeDetails.evidence_verification.metrics_reconciliation, "verified_matches_source");
  assert.equal(outcomeDetails.reported_metric_comparison.status, "point_reversed");
  assert.deepEqual(outcomeDetails.reported_metric_comparison, preflightResult.details.reported_metric_comparison);
  assert.equal(outcomeDetails.reported_metric_comparison.lowest_reported_cost_policy, "servingPlanner");
  const matchedOutcomeAssessment = outcomeDetails.reported_metric_comparison.matched_outcome_assessment;
  assert.equal(matchedOutcomeAssessment.evidence_status, "synthetic");
  assert.equal(matchedOutcomeAssessment.source_bytes_verified, true);
  assert.equal(matchedOutcomeAssessment.complete_task_ledger, true);
  assert.equal(matchedOutcomeAssessment.complete_attributable_cost_ledger, true);
  assert.equal(matchedOutcomeAssessment.uncertainty.block_count, 2);
  assert.equal(matchedOutcomeAssessment.prediction_check_eligible, false);
  assert.equal(matchedOutcomeAssessment.prediction_assessment.status, "inconclusive");
  assert.equal(matchedOutcomeAssessment.prediction_assessment.diagnostic_status, "reversed");
  assert.equal(matchedOutcomeAssessment.next_measurement.action, "collect_measured_outcomes");
  await decision.getByLabel("Operator decision").selectOption("adopt_serving_planner");
  await decision.getByLabel("Decision rationale").fill("Next-cycle choice after reviewing the source-reconciled result.");
  const followupChoiceResponse = page.waitForResponse((response) =>
    response.request().method() === "POST" && response.url().endsWith(`/api/v1/decision-records/${decisionRecord.id}/operator-decision`),
  );
  await decision.getByRole("button", { name: "Append operator decision" }).click();
  const followupChoice = await followupChoiceResponse;
  assert.equal(followupChoice.status(), 201);
  assert.equal((await followupChoice.json()).details.authorization_role, "local_synthetic");
  const outcomeComparison = decision.getByRole("region", { name: "Reported outcome comparison" });
  await outcomeComparison.getByText("Result: point_reversed").waitFor();
  await outcomeComparison.getByText(/servingPlanner: quality floors pass; non-inferiority pass; cost gates pass; lowest qualifying cost yes/).waitFor();
  const outcomeAssessment = outcomeComparison.getByRole("region", { name: "Uncertainty-aware matched outcome assessment" });
  await outcomeAssessment.getByText(/eligible for a decision update: no/).waitFor();
  await outcomeAssessment.getByText("Paired outcome intervals (2 blocks)").click();
  const reversalInterval = outcomeAssessment.getByText(/aetherstack_vs_servingPlanner:.*95% interval/).first();
  await reversalInterval.waitFor();
  assert.match(await reversalInterval.innerText(), /95% interval \+75\.00% to \+75\.00%/);
  const qualityIntervals = outcomeAssessment.getByText(/acceptance 95% interval.*deadline 95% interval/).first();
  await qualityIntervals.waitFor();
  assert.match(await qualityIntervals.innerText(), /acceptance 95% interval .*pp to .*pp/);
  await outcomeAssessment.getByText("Paired outcome intervals (2 blocks)").click();
  await outcomeComparison.getByText(/Next measurement \(.*; collect_measured_outcomes\): Run the preregistered comparison and record measured outcomes/).waitFor();
  await page.reload();
  await decision.getByText("Review saved tenant decision records", { exact: true }).click();
  await decision.getByLabel("Saved decision record").selectOption(decisionRecord.id);
  await decision.getByRole("button", { name: "Open saved record" }).click();
  const openedRecord = decision.getByRole("article", { name: "Opened saved decision record" });
  await openedRecord.getByText("decision_record.outcome", { exact: false }).waitFor();
  await openedRecord.getByText(/authorized as local_synthetic/).first().waitFor();
  await openedRecord.getByText("Result: point_reversed").waitFor();
  await openedRecord.getByRole("region", { name: "Saved record source integrity" })
    .getByText(/Source check: verified; source bytes verified: yes;/).waitFor();
  await openedRecord.getByRole("region", { name: "Saved record policy feasibility" })
    .getByText(/aetherstack: inconclusive/).waitFor();
  await openedRecord.getByRole("region", { name: "Saved record decision gates" })
    .getByText(/aetherstack: blocked/).waitFor();
  await openedRecord.getByText(/Next measurement \(incomplete_registered_sample\): Collect 1 more independent matched block/).waitFor();
  await openedRecord.getByText(/Outcome source check now: verified; source bytes verified: yes; metrics match source: verified_matches_source/).waitFor();
  const openedOutcomeAssessment = openedRecord.getByRole("region", { name: "Uncertainty-aware matched outcome assessment" });
  await openedOutcomeAssessment.getByText(/Frozen forecast check: inconclusive; eligible for a decision update: no/).waitFor();
  await openedOutcomeAssessment.getByText(/Next measurement \(blocked; collect_measured_outcomes\): Run the preregistered comparison and record measured outcomes/).waitFor();
  await decision.getByText(/prediction ineligible [1-9]\d*/).waitFor();
  await decision.getByText(/Outcome metrics across 1 records: 1 matched the source-reconciled point-gate policy/).waitFor();
  await decision.getByText(/Latest-record calibration .*synthetic: eligible 0\/1, confirmed 0, reversed 0, excluded unverified 1/).waitFor();
  await decision.getByText(/synthetic: eligible 0\/1/).waitFor();
  const calibrationDownloadReady = page.waitForEvent("download");
  await decision.getByRole("button", { name: "Download frozen-cohort calibration artifact" }).click();
  const calibrationDownload = await calibrationDownloadReady;
  const calibrationPath = await calibrationDownload.path();
  const calibrationArtifact = JSON.parse(await readFile(calibrationPath, "utf-8"));
  assert.equal(calibrationArtifact.artifact_type, "aetherstack.cohort_calibration");
  assert.equal(calibrationArtifact.authorization.held_out_execution_authorized, false);
  const calibrationVerification = JSON.parse(execFileSync("python3", [calibrationVerifierPath, calibrationPath], { encoding: "utf-8" }));
  assert.equal(calibrationVerification.valid, true);
  assert.equal(calibrationVerification.eligible_binary_outcome_count, 0);

  await writeFile(outcomeEvidencePublishedPath, Buffer.concat([
    outcomeEvidence, Buffer.from("\nchanged after the append-only outcome event\n"),
  ]));
  await page.reload();
  await decision.getByText("Review saved tenant decision records", { exact: true }).click();
  await decision.getByLabel("Saved decision record").selectOption(decisionRecord.id);
  await decision.getByRole("button", { name: "Open saved record" }).click();
  const refreshedOpenedRecord = decision.getByRole("article", { name: "Opened saved decision record" });
  await refreshedOpenedRecord.getByText(/Outcome source check now: hash_mismatch; source bytes verified: no; metrics match source: not_checked_source_unverified \(recorded as verified\)/).waitFor();
  await decision.getByText(/Outcome metrics across 1 records: 0 matched the source-reconciled point-gate policy,.*1 did not reconcile to source/).waitFor();
  await decision.getByText(/unreconciled_source:.*hash_mismatch/).waitFor();
  await decision.getByText(/Latest-record calibration .*unreconciled_source: eligible 0\/1, confirmed 0, reversed 0, excluded unverified 1/).waitFor();

  const reviewPacketDownloadReady = page.waitForEvent("download");
  await refreshedOpenedRecord.getByRole("button", { name: "Download decision review packet" }).click();
  const reviewPacketDownload = await reviewPacketDownloadReady;
  const reviewPacketPath = await reviewPacketDownload.path();
  const reviewPacket = JSON.parse(await readFile(reviewPacketPath, "utf-8"));
  assert.equal(reviewPacket.packet_type, "aetherstack.decision_review");
  assert.equal(reviewPacket.evidence_origin_mappings_verified, false);
  assert.ok(Array.isArray(reviewPacket.evidence_origin_mappings));
  assert.equal(reviewPacket.record.evidence_status, "measured");
  assert.ok(reviewPacket.record.comparison.uncertainty);
  assert.equal(reviewPacket.record.task_records, undefined);
  assert.equal(reviewPacket.authorization.held_out_execution_authorized, false);
  const packetVerification = JSON.parse(execFileSync("python3", [reviewPacketVerifierPath, reviewPacketPath], { encoding: "utf-8" }));
  assert.equal(packetVerification.valid, true);
  const mappingReview = refreshedOpenedRecord.getByRole("region", { name: "Evidence origin and rights mapping qualifiers" });
  await mappingReview.getByText(/Data rights verified: no; held-out execution authorized: no/).waitFor();
  await mappingReview.getByText(/unmapped/).first().waitFor();
  const packetOutcome = reviewPacket.feedback_events.find(event => event.action === "decision_record.outcome");
  assert.equal(packetOutcome.details.evidence_verification.status, "verified");
  assert.equal(packetOutcome.current_evidence_verification.status, "hash_mismatch");
  await refreshedOpenedRecord.getByLabel("Operator decision").selectOption("adopt_aetherstack");
  await refreshedOpenedRecord.getByLabel("Reason for this decision").fill("The evidence packet was reviewed after the source changed; the choice is still bounded by current verification.");
  const packetLinkedDecisionResponse = page.waitForResponse(response =>
    response.request().method() === "POST" && response.url().endsWith(`/api/v1/decision-records/${decisionRecord.id}/operator-decision`),
  );
  await refreshedOpenedRecord.getByRole("button", { name: "Append packet-linked operator decision" }).click();
  const packetLinkedDecision = await packetLinkedDecisionResponse;
  assert.equal(packetLinkedDecision.status(), 201, await packetLinkedDecision.text());
  const packetLinkedDecisionBody = packetLinkedDecision.request().postDataJSON();
  assert.match(packetLinkedDecisionBody.reviewed_packet_basis_sha256, /^[0-9a-f]{64}$/);
  assert.equal(typeof packetLinkedDecisionBody.review_basis_feedback_cursor, "number");

  await page.goto(origin + "/decisions");
  const decisionReview = page.locator('section[aria-label="Tenant decision record review"]');
  const selectedReviewRecord = decisionReview.getByLabel("Saved tenant decision");
  await selectedReviewRecord.waitFor();
  await selectedReviewRecord.selectOption(decisionRecord.id);
  const packetDecision = decisionReview.getByRole("region", { name: "Packet-linked operator decision" });
  await packetDecision.getByRole("button", { name: "Load current review basis" }).click();
  await packetDecision.getByText(/Review basis SHA-256 [0-9a-f]{64} · feedback cursor \d+/).waitFor();
  await packetDecision.getByLabel("Decision rationale").fill("Synthetic review verifies stale-basis rejection before the new basis is accepted.");
  const beforeStaleAttempt = await (await page.request.get(origin + `/api/v1/decision-records/${decisionRecord.id}`)).json();
  const operatorDecisionCountBeforeStaleAttempt = beforeStaleAttempt.operator_feedback.filter((event) => event.action === "decision_record.operator_decision").length;
  const concurrentOutcome = await page.request.post(origin + `/api/v1/decision-records/${decisionRecord.id}/outcomes`, {
    data: { status: "not_run", result: "not_measured", summary: "Synthetic concurrent update used to stale the open review basis." },
  });
  assert.equal(concurrentOutcome.status(), 201);
  const staleDecisionResponse = page.waitForResponse((response) =>
    response.request().method() === "POST" && response.url().endsWith(`/api/v1/decision-records/${decisionRecord.id}/operator-decision`),
  );
  await packetDecision.getByRole("button", { name: "Append packet-linked operator decision" }).click();
  assert.equal((await staleDecisionResponse).status(), 409);
  await decisionReview.getByRole("status").getByText(/Decision review packet is stale/).waitFor();
  const afterStaleAttempt = await (await page.request.get(origin + `/api/v1/decision-records/${decisionRecord.id}`)).json();
  assert.equal(afterStaleAttempt.operator_feedback.filter((event) => event.action === "decision_record.operator_decision").length, operatorDecisionCountBeforeStaleAttempt);

  await packetDecision.getByRole("button", { name: "Load current review basis" }).click();
  await packetDecision.getByText(/Review basis SHA-256 [0-9a-f]{64} · feedback cursor \d+/).waitFor();
  await packetDecision.getByLabel("Operator choice").selectOption(
    decisionRecord.prediction_assessment.predicted_policy === "aetherstack" ? "adopt_serving_planner" : "adopt_aetherstack",
  );
  await packetDecision.getByLabel("Decision rationale").fill("Synthetic follow-up deliberately changes the registered recommendation after reviewing fresh outcomes.");
  const currentDecisionResponse = page.waitForResponse((response) =>
    response.request().method() === "POST" && response.url().endsWith(`/api/v1/decision-records/${decisionRecord.id}/operator-decision`),
  );
  await packetDecision.getByRole("button", { name: "Append packet-linked operator decision" }).click();
  const currentDecision = await currentDecisionResponse;
  assert.equal(currentDecision.status(), 201, await currentDecision.text());
  assert.equal((await currentDecision.json()).details.recommendation_effect, "changed_recommendation");
  await decisionReview.getByRole("status").getByText(/Packet-linked decision recorded \(changed recommendation\)/).waitFor();

  const packageReview = decisionReview.getByRole("region", { name: "Recommendation feedback package review" });
  await packageReview.getByText("Optional signed preflight verification (provide all ten files together)", { exact: true }).waitFor();
  await packageReview.getByText("Optional deployment pin provenance (provide all four files together)", { exact: true }).waitFor();
  await packageReview.getByText("Optional deployment pin provenance (provide all four files together)", { exact: true }).click();
  assert.equal(await packageReview.getByLabel("Deployment pin provenance receipt").count(), 1);
  assert.equal(await packageReview.getByLabel("Deployment pin provenance owner signature").count(), 1);
  assert.equal(await packageReview.getByLabel("Deployment pin provenance owner public key").count(), 1);
  assert.equal(await packageReview.getByLabel("Deployment pin provenance trust manifest").count(), 1);
  assert.equal(await packageReview.getByLabel("Trial input preflight signer public key").count(), 1);
  const trustStatusResponse = await page.request.get(
    origin + "/api/v1/decision-records/recommendation-feedback-package/trust-status",
  );
  assert.equal(trustStatusResponse.status(), 200);
  assert.match(trustStatusResponse.headers()["cache-control"], /(?:^|,\s*)no-store(?:,|$)/);
  const trustStatus = await trustStatusResponse.json();
  assert.ok(["not_configured", "blocked", "verified_read_only_runtime_pin"].includes(trustStatus.status));
  assert.equal(trustStatus.pin_origin_independently_authenticated, false);
  assert.equal(trustStatus.data_rights_verified, false);
  assert.equal(trustStatus.held_out_execution_authorized, false);
  assert.equal(trustStatus.production_access_granted, false);
  const feedbackFixtureDir = await mkdtemp(join(tmpdir(), "aetherstack-feedback-e2e-"));
  const packageBlockMetrics = JSON.parse(packageMetricsBytes.toString("utf-8"));
  const packageDecisionPayload = structuredClone(decisionCreatePayload);
  packageDecisionPayload.evidence_status = "synthetic";
  packageDecisionPayload.matched_blocks = packageBlockMetrics.blocks.map((metrics, index) => ({
    ...metrics, source_reference: packageMetricsReference, source_sha256: packageMetricsDigest,
    source_json_pointer: `/blocks/${index}`,
  }));
  packageDecisionPayload.task_records = packageDecisionPayload.task_records.map((task, index) => ({
    ...task, block_id: packageBlockMetrics.blocks[index].block_id,
  }));
  const packageDecisionResponse = await page.request.post(origin + "/api/v1/decision-records", {
    data: packageDecisionPayload,
  });
  assert.equal(packageDecisionResponse.status(), 201, await packageDecisionResponse.text());
  const packageDecision = await packageDecisionResponse.json();
  assert.equal(packageDecision.evidence_status, "synthetic");
  assert.equal(packageDecision.matched_blocks.length, 2);
  assert.equal(packageDecision.comparison.uncertainty.block_count, 2);
  const packageBeforeResponse = await page.request.get(
    origin + `/api/v1/decision-records/${packageDecision.id}/review-packet`,
  );
  assert.equal(packageBeforeResponse.status(), 200);
  const packageBeforePacketBytes = await packageBeforeResponse.body();
  const packageBeforePacket = JSON.parse(packageBeforePacketBytes.toString("utf-8"));
  await page.goto(origin + "/decisions");
  await selectedReviewRecord.waitFor();
  await selectedReviewRecord.selectOption(packageDecision.id);
  await packetDecision.getByRole("button", { name: "Load current review basis" }).click();
  await packetDecision.getByText(/Review basis SHA-256 [0-9a-f]{64} · feedback cursor \d+/).waitFor();
  await packetDecision.getByLabel("Operator choice").selectOption("adopt_serving_planner");
  await packetDecision.getByLabel("Decision rationale").fill("Synthetic package journey records a changed choice from the exported current basis.");
  const packageDecisionEventResponse = page.waitForResponse((response) =>
    response.request().method() === "POST" && response.url().endsWith(`/api/v1/decision-records/${packageDecision.id}/operator-decision`),
  );
  await packetDecision.getByRole("button", { name: "Append packet-linked operator decision" }).click();
  assert.equal((await packageDecisionEventResponse).status(), 201);
  await decisionReview.getByRole("status").getByText(/Packet-linked decision recorded \(changed recommendation\)/).waitFor();
  const packageAfterResponse = await page.request.get(
    origin + `/api/v1/decision-records/${packageDecision.id}/review-packet`,
  );
  assert.equal(packageAfterResponse.status(), 200);
  const packageAfterPacketBytes = await packageAfterResponse.body();
  const packageAfterPacket = JSON.parse(packageAfterPacketBytes.toString("utf-8"));
  const packageDecisionAudit = packageAfterPacket.feedback_events.find((event) =>
    event.action === "decision_record.operator_decision",
  );
  assert.ok(packageDecisionAudit, "package review decision was not exported");
  assert.equal(packageDecisionAudit.details.reviewed_packet_basis_sha256,
    packageBeforePacket.review_basis_sha256, JSON.stringify({ before: packageBeforePacket.review_basis_sha256, event: packageDecisionAudit }));
  assert.equal(packageDecisionAudit.details.review_basis_feedback_cursor,
    packageBeforePacket.review_basis_feedback_cursor, JSON.stringify({ before: packageBeforePacket.review_basis_feedback_cursor, event: packageDecisionAudit }));
  assert.equal(packageDecisionAudit.details.authorization_role, "local_synthetic", JSON.stringify(packageDecisionAudit));
  assert.deepEqual(packageAfterPacket.record, packageBeforePacket.record);
  assert.equal(packageAfterPacket.feedback_events.length, packageBeforePacket.feedback_events.length + 1);
  await writeFile(join(feedbackFixtureDir, "review-before-live.json"), packageBeforePacketBytes);
  await writeFile(join(feedbackFixtureDir, "review-after-live.json"), packageAfterPacketBytes);
  const feedbackFixtureScript = `
import json, runpy, sys
from pathlib import Path
root = Path(sys.argv[1])
before_path, after_path = Path(sys.argv[2]), Path(sys.argv[3])
helpers = runpy.run_path("app/backend/tests/test_recommendation_feedback_package.py")
paths = helpers["_inputs"](root)
before, after = json.loads(before_path.read_text()), json.loads(after_path.read_text())
record = after["record"]
outcome = json.loads(paths[2].read_text(encoding="utf-8"))
outcome["evidence_status"] = record["evidence_status"]
outcome["matched_block_count"] = len(record["matched_blocks"])
outcome["planned_matched_block_count"] = record["planned_matched_block_count"]
outcome["matched_block_plan_matches"] = True
outcome["prediction_assessment"] = record["prediction_assessment"]
outcome["uncertainty"] = record["comparison"]["uncertainty"]
paths[2].write_text(json.dumps(outcome), encoding="utf-8")
paths[4].write_text(json.dumps(before), encoding="utf-8")
paths[5].write_text(json.dumps(after), encoding="utf-8")
package = helpers["build_package"](
    trial_input_manifest_path=paths[0], source_preflight_path=paths[1], outcome_preflight_path=paths[2],
    outcome_evidence_path=paths[3], review_packet_before_path=paths[4], review_packet_after_path=paths[5],
)
(root / "recommendation-feedback-package.json").write_text(json.dumps(package), encoding="utf-8")
`;
  try {
    execFileSync("python3", ["-c", feedbackFixtureScript, feedbackFixtureDir,
      join(feedbackFixtureDir, "review-before-live.json"), join(feedbackFixtureDir, "review-after-live.json")], {
      cwd: fileURLToPath(new URL("../../../", import.meta.url)), encoding: "utf-8",
    });
    const artifactPaths = [
      join(feedbackFixtureDir, "recommendation-feedback-package.json"),
      join(feedbackFixtureDir, "manifest.json"),
      join(feedbackFixtureDir, "source-preflight.json"),
      join(feedbackFixtureDir, "outcome-preflight.json"),
      join(feedbackFixtureDir, "outcome.json"),
      join(feedbackFixtureDir, "review-before.json"),
      join(feedbackFixtureDir, "review-after.json"),
    ];
    const artifactLabels = [
      "Recommendation feedback package", "Trial input manifest", "Trial input preflight report",
      "Decision outcome preflight report", "Outcome evidence", "Review packet before operator feedback",
      "Review packet after operator feedback",
    ];
    const beforePackageReview = await (await page.request.get(origin + `/api/v1/decision-records/${packageDecision.id}`)).json();
    const tempArtifactsBefore = new Set((await readdir(tmpdir()))
      .filter((name) => name.startsWith("aetherstack-feedback-review-")));
    for (let index = 0; index < artifactLabels.length; index++) {
      await packageReview.getByLabel(artifactLabels[index]).setInputFiles(artifactPaths[index]);
    }
    const packageReviewResponse = page.waitForResponse((response) =>
      response.request().method() === "POST" && response.url().endsWith(
        `/api/v1/decision-records/${packageDecision.id}/recommendation-feedback-package/review`,
      ),
    );
    await packageReview.getByRole("button", { name: "Review package" }).click();
    const packageReviewHttp = await packageReviewResponse;
    assert.equal(packageReviewHttp.status(), 200, await packageReviewHttp.text());
    assert.match(packageReviewHttp.headers()["cache-control"], /(?:^|,\s*)no-store(?:,|$)/);
    const packageReviewResult = await packageReviewHttp.json();
    assert.equal(packageReviewResult.status, "verified");
    assert.equal(packageReviewResult.record_id, packageDecision.id);
    assert.equal(packageReviewResult.after_packet_matches_current_audit_snapshot, true);
    assert.equal(packageReviewResult.deployment_pin_provenance_verified, false);
    assert.equal(packageReviewResult.deployment_trust_manifest_origin_independently_verified, false);
    assert.equal(packageReviewResult.held_out_execution_authorized, false);
    assert.equal(packageReviewResult.data_rights_verified, false);
    assert.equal(packageReviewResult.production_access_granted, false);
    await packageReview.getByText("Verified package replay").waitFor();
    await packageReview.getByText(/Deployment pin provenance verified: false/).waitFor();
    const afterPackageReview = await (await page.request.get(origin + `/api/v1/decision-records/${packageDecision.id}`)).json();
    assert.equal(afterPackageReview.operator_feedback.length, beforePackageReview.operator_feedback.length);
    assert.deepEqual(afterPackageReview.operator_feedback, beforePackageReview.operator_feedback);
    const tempArtifactsAfter = new Set((await readdir(tmpdir()))
      .filter((name) => name.startsWith("aetherstack-feedback-review-")));
    assert.deepEqual([...tempArtifactsAfter].sort(), [...tempArtifactsBefore].sort());
  } finally {
    await rm(feedbackFixtureDir, { recursive: true, force: true });
  }

  // Hardening checks for DecisionReviewPage: whitespace rejection, SHA-256 normalization, and synchronous pending-write locks.
  const outcomeSection = decisionReview.getByRole("region", { name: "Decision outcome follow-up" });
  const preflightBtn = outcomeSection.getByRole("button", { name: "Preflight outcome (no audit write)" });
  const appendOutcomeBtn = outcomeSection.getByRole("button", { name: "Append outcome follow-up" });
  await outcomeSection.getByLabel("Outcome summary").fill("   \t  ");
  assert.equal(await preflightBtn.isDisabled(), true);
  assert.equal(await appendOutcomeBtn.isDisabled(), true);
  await outcomeSection.getByLabel("Outcome summary").fill("  Hardening check for normalized SHA-256 and pending-write locks.  ");
  await outcomeSection.getByLabel("Outcome evidence reference").fill(`  ${outcomeEvidenceReference}  `);
  await outcomeSection.getByLabel("Outcome evidence SHA-256 (optional)").fill(`  ${outcomeEvidenceDigest.toUpperCase()}  `);
  const preflightUrl = origin + `/api/v1/decision-records/${packageDecision.id}/outcomes/preflight`;
  let preflightRequests = 0;
  let preflightBody = null;
  let releasePreflight;
  const preflightGate = new Promise((resolve) => { releasePreflight = resolve; });
  await page.route(preflightUrl, async (route) => {
    preflightRequests += 1;
    preflightBody = route.request().postDataJSON();
    await preflightGate;
    await route.continue();
  });
  await preflightBtn.evaluate((button) => { button.click(); button.click(); });
  await outcomeSection.getByRole("button", { name: "Checking outcome…" }).waitFor();
  assert.equal(await appendOutcomeBtn.isDisabled(), true);
  assert.equal(await selectedReviewRecord.isDisabled(), true);
  assert.equal(preflightRequests, 1);
  assert.equal(preflightBody.summary, "Hardening check for normalized SHA-256 and pending-write locks.");
  assert.equal(preflightBody.evidence_reference, outcomeEvidenceReference);
  assert.equal(preflightBody.evidence_sha256, outcomeEvidenceDigest);
  releasePreflight();
  await outcomeSection.getByRole("status").filter({ hasText: /Read-only outcome preflight:/ }).waitFor();
  await page.unroute(preflightUrl);

  const appendOutcomeUrl = origin + `/api/v1/decision-records/${packageDecision.id}/outcomes`;
  let appendOutcomeRequests = 0;
  let appendOutcomeBody = null;
  let releaseAppendOutcome;
  const appendOutcomeGate = new Promise((resolve) => { releaseAppendOutcome = resolve; });
  await page.route(appendOutcomeUrl, async (route) => {
    appendOutcomeRequests += 1;
    appendOutcomeBody = route.request().postDataJSON();
    await appendOutcomeGate;
    await route.continue();
  });
  await appendOutcomeBtn.evaluate((button) => { button.click(); button.click(); });
  await outcomeSection.getByRole("button", { name: "Appending outcome…" }).waitFor();
  assert.equal(await preflightBtn.isDisabled(), true);
  assert.equal(await selectedReviewRecord.isDisabled(), true);
  assert.equal(appendOutcomeRequests, 1);
  assert.equal(appendOutcomeBody.evidence_sha256, outcomeEvidenceDigest);
  releaseAppendOutcome();
  await decisionReview.getByRole("status").filter({ hasText: /Outcome follow-up appended/ }).waitFor();
  await page.unroute(appendOutcomeUrl);

  await packetDecision.getByRole("button", { name: "Load current review basis" }).click();
  await packetDecision.getByText(/Review basis SHA-256 [0-9a-f]{64} · feedback cursor \d+/).waitFor();
  const appendDecisionBtn = packetDecision.getByRole("button", { name: "Append packet-linked operator decision" });
  await packetDecision.getByLabel("Decision rationale").fill("   \n  ");
  assert.equal(await appendDecisionBtn.isDisabled(), true);
  await packetDecision.getByLabel("Decision rationale").fill("Hardening check verifies synchronous pending-write lock on operator decisions.");
  const operatorDecisionUrl = origin + `/api/v1/decision-records/${packageDecision.id}/operator-decision`;
  let operatorDecisionRequests = 0;
  let releaseOperatorDecision;
  const operatorDecisionGate = new Promise((resolve) => { releaseOperatorDecision = resolve; });
  await page.route(operatorDecisionUrl, async (route) => {
    operatorDecisionRequests += 1;
    await operatorDecisionGate;
    await route.continue();
  });
  await appendDecisionBtn.evaluate((button) => { button.click(); button.click(); });
  await packetDecision.getByRole("button", { name: "Recording decision…" }).waitFor();
  assert.equal(operatorDecisionRequests, 1);
  releaseOperatorDecision();
  await decisionReview.getByRole("status").filter({ hasText: /Packet-linked decision recorded/ }).waitFor();
  await page.unroute(operatorDecisionUrl);

  await page.goto(origin + "/");
  await workspace.getByRole("status").filter({ hasText: /Private records are scoped/ }).waitFor();

  // Hardening checks for PrivateEvidenceWorkspace: synchronous lock on compare and SHA-256 validation/normalization.
  const compareBtn = workspace.getByRole("button", { name: "Compare selected evidence" });
  const compareUrl = origin + "/api/v1/private-evidence/compare";
  let compareRequests = 0;
  let releaseCompare;
  const compareGate = new Promise((resolve) => { releaseCompare = resolve; });
  await page.route(compareUrl, async (route) => {
    compareRequests += 1;
    await compareGate;
    await route.continue();
  });
  await compareBtn.evaluate((button) => { button.click(); button.click(); });
  await workspace.getByRole("button", { name: "Comparing evidence…" }).waitFor();
  assert.equal(compareRequests, 1);
  releaseCompare();
  await workspace.getByLabel("Tenant evidence comparison result").waitFor();
  await page.unroute(compareUrl);

  const bundleSection = workspace.getByRole("region", { name: "Provider review evidence bundle" });
  await bundleSection.getByText("Reconcile stored package", { exact: true }).click();
  await bundleSection.getByLabel("Provider review bundle SHA-256").fill("not-a-valid-sha256");
  await bundleSection.getByLabel("Provider review preregistration ID").fill("prereg-test-1");
  assert.equal(await bundleSection.getByRole("button", { name: "Reconcile package as authorized reviewer" }).isDisabled(), true);
  await bundleSection.getByRole("button", { name: "Load reconciliation history" }).click();
  await workspace.getByRole("status").filter({ hasText: /Enter a 64-character hexadecimal SHA-256 bundle digest/ }).waitFor();
  const uppercaseDigest = "A".repeat(64);
  const lowercaseDigest = "a".repeat(64);
  await bundleSection.getByLabel("Provider review bundle SHA-256").fill(`  ${uppercaseDigest}  `);
  assert.equal(await bundleSection.getByRole("button", { name: "Reconcile package as authorized reviewer" }).isDisabled(), false);
  let requestedHistoryUrl = "";
  const historyRoutePattern = `${origin}/api/v1/private-evidence/bundles/${lowercaseDigest}/reconciliations*`;
  await page.route(historyRoutePattern, async (route) => {
    requestedHistoryUrl = route.request().url();
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        tenant_id: "local",
        bundle_sha256: lowercaseDigest,
        audit_chain_integrity: "verified",
        current_policy_sequence: null,
        current_policy_sha256: null,
        attempts: [],
        attempt_count_total: 0,
        attempt_count_returned: 0,
        history_truncated: false,
        before_audit_id: null,
        next_before_audit_id: null,
        has_older_attempts: false,
        evidence_use_authorized: false,
        held_out_execution_authorized: false,
        production_access_granted: false,
      }),
    });
  });
  await bundleSection.getByRole("button", { name: "Load reconciliation history" }).click();
  await workspace.getByRole("status").filter({ hasText: /No provider-review reconciliation attempts/ }).waitFor();
  assert.ok(requestedHistoryUrl.includes(`/api/v1/private-evidence/bundles/${lowercaseDigest}/reconciliations`));
  await page.unroute(historyRoutePattern);

  const downloadReady = page.waitForEvent("download");
  await row.getByRole("button", { name: "Download JSON" }).click();
  const download = await downloadReady;
  assert.equal(download.suggestedFilename(), digest + ".json");
  assert.deepEqual(await readFile(await download.path()), expected);
  const deleteResponse = page.waitForResponse((response) =>
    response.request().method() === "DELETE" && response.url().endsWith("/api/v1/private-evidence/" + digest),
  );
  page.on("dialog", (dialog) => dialog.accept());
  await row.getByRole("button", { name: "Delete record" }).click();
  assert.equal((await deleteResponse).status(), 204);
  await workspace.getByRole("status").filter({ hasText: "Evidence bytes deleted" }).waitFor();
  assert.equal(await workspace.getByRole("row").count(), 2);
  const secondDeleteResponse = page.waitForResponse((response) =>
    response.request().method() === "DELETE" && response.url().endsWith("/api/v1/private-evidence/" + secondDigest),
  );
  await secondRow.getByRole("button", { name: "Delete record" }).click();
  assert.equal((await secondDeleteResponse).status(), 204);
  await secondRow.waitFor({ state: "detached" });
  assert.equal(await workspace.getByRole("row").count(), 0);
  assert.deepEqual(await (await page.request.get(origin + "/api/v1/private-evidence")).json(), { records: [] });
  const trustStatusUrl = origin + "/api/v1/decision-records/recommendation-feedback-package/trust-status";
  let trustStatusFailure = 404;
  await page.route(trustStatusUrl, (route) => route.fulfill({
    status: trustStatusFailure,
    contentType: "application/json",
    body: JSON.stringify({ detail: "synthetic trust status failure" }),
  }));
  await page.goto(origin + "/decisions");
  const signedPreflightDisclosure = page.getByText(
    "Optional signed preflight verification (provide all ten files together)",
    { exact: true },
  );
  await signedPreflightDisclosure.click();
  const unavailableTrustReadout = page.getByText(
    "Server runtime trust pin status is unavailable. Configuration and signed-report verification status could not be determined.",
    { exact: true },
  );
  await unavailableTrustReadout.waitFor();
  trustStatusFailure = 503;
  await page.reload();
  await page.getByText(
    "Optional signed preflight verification (provide all ten files together)",
    { exact: true },
  ).click();
  await unavailableTrustReadout.waitFor();
  await page.unroute(trustStatusUrl);
  assert.deepEqual(errors, []);
  console.log("Private evidence -> tenant-scoped comparison -> preregistered matched record -> operator choice -> cohort-matched outcomes -> reload/review -> exact-byte export/deletion passed.");
} finally {
  await rm(outcomeEvidencePublishedPath, { force: true });
  await browser.close();
}
