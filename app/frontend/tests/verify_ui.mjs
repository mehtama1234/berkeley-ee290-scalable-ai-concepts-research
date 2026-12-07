import assert from "node:assert/strict";
import { createHash, generateKeyPairSync, randomUUID, sign as cryptoSign } from "node:crypto";
import { readdir, readFile, unlink, writeFile } from "node:fs/promises";
import { chromium } from "playwright";

const evidenceReference = "app/backend/tests/fixtures/decision-record-evidence.txt";
const evidenceBytes = await readFile(
  new URL("../../../app/backend/tests/fixtures/decision-record-evidence.txt", import.meta.url),
);
const evidenceHash = createHash("sha256").update(evidenceBytes).digest("hex");
const digestText = (value) => createHash("sha256").update(value).digest("hex");
const stableJson = (value) => Array.isArray(value) ? `[${value.map(stableJson).join(",")}]` :
  value && typeof value === "object" ? `{${Object.keys(value).sort().map(key => `${JSON.stringify(key)}:${stableJson(value[key])}`).join(",")}}` : JSON.stringify(value);
function signedArtifactKey() {
  const { privateKey, publicKey } = generateKeyPairSync("ed25519");
  const pem = publicKey.export({ type: "spki", format: "pem" }).toString();
  const der = publicKey.export({ type: "spki", format: "der" });
  return { privateKey, pem, keyId: digestText(der), pemSha256: digestText(pem) };
}
function signedBody(value, privateKey, keyId, digestField, domain, signatureSchema) {
  value[digestField] = digestText(stableJson(value));
  value.signature = {
    ...(signatureSchema ? { schema: signatureSchema } : {}), algorithm: "Ed25519", key_id: keyId,
    signature_base64: cryptoSign(null, Buffer.from(domain + value[digestField]), privateKey).toString("base64"),
  };
  return value;
}
function feedbackRetentionFixtures(rotate = false) {
  const previousCustodian = rotate ? signedArtifactKey() : null;
  const custodian = rotate ? signedArtifactKey() : signedArtifactKey();
  const reviewer = rotate ? signedArtifactKey() : null;
  const provider = signedArtifactKey();
  const attestor = signedArtifactKey();
  const now = new Date();
  const createdAt = now.toISOString().replace(/\.\d{3}Z$/, "Z");
  const anchorCore = { schema: "aetherstack.decision-feedback-audit-anchor/1",
    custodian_id: rotate ? "synthetic-custodian-v2" : "synthetic-custodian", sequence: rotate ? 2 : 1,
    created_at: createdAt, previous_anchor_sha256: null, proof_sha256: "1".repeat(64),
    tenant_id: "synthetic-team", report_sha256: "2".repeat(64), audit_event_id: 2, audit_event_hash: "3".repeat(64),
    audit_chain_head_id: 2, audit_chain_head_hash: "3".repeat(64) };
  let previousAnchorText;
  let transitionText;
  if (rotate) {
    const previousAnchor = { ...anchorCore, custodian_id: "synthetic-custodian", sequence: 1,
      previous_anchor_sha256: null, created_at: createdAt };
    previousAnchor.anchor_sha256 = digestText(stableJson(previousAnchor));
    previousAnchor.signature = { algorithm: "Ed25519", key_id: previousCustodian.keyId,
      signature_base64: cryptoSign(null, Buffer.from("aetherstack-decision-feedback-audit-anchor-v1\0" + previousAnchor.anchor_sha256), previousCustodian.privateKey).toString("base64") };
    previousAnchorText = JSON.stringify(previousAnchor);
    const transition = {
      schema: "aetherstack.feedback-anchor-key-transition/1", transition_id: randomUUID(),
      previous_anchor_sha256: previousAnchor.anchor_sha256, previous_sequence: 1,
      previous_custodian_id: previousAnchor.custodian_id, previous_key_id: previousCustodian.keyId,
      successor_custodian_id: anchorCore.custodian_id, successor_key_id: custodian.keyId,
      sequence: 2, effective_at: new Date(now.getTime() - 1000).toISOString(),
      reviewer_id: "synthetic-reviewer", reason: "synthetic rotation test",
      anchor_activation_changed: false, production_access_granted: false,
    };
    transition.transition_sha256 = digestText(stableJson(transition));
    const transitionMessage = Buffer.from("aetherstack-feedback-anchor-key-transition-v1\0" + transition.transition_sha256);
    transition.signatures = [
      ["previous_custodian", previousCustodian], ["successor_custodian", custodian], ["independent_reviewer", reviewer],
    ].map(([role, signer]) => ({ role, key_id: signer.keyId,
      signature_base64: cryptoSign(null, transitionMessage, signer.privateKey).toString("base64") }));
    transitionText = JSON.stringify(transition);
    anchorCore.previous_anchor_sha256 = previousAnchor.anchor_sha256;
    anchorCore.key_transition_sha256 = transition.transition_sha256;
  }
  const anchor = anchorCore;
  anchor.anchor_sha256 = digestText(stableJson(anchor));
  anchor.signature = { algorithm: "Ed25519", key_id: custodian.keyId,
    signature_base64: cryptoSign(null, Buffer.from("aetherstack-decision-feedback-audit-anchor-v1\0" + anchor.anchor_sha256), custodian.privateKey).toString("base64") };
  const anchorText = JSON.stringify(anchor);
  const anchorFileSha = digestText(anchorText);
  const retentionUntil = new Date(now.getTime() + 60 * 86400000).toISOString().replace(/\.\d{3}Z$/, "Z");
  const receiptText = JSON.stringify({ synthetic_receipt: "stored" });
  const observation = signedBody({
    schema: "aetherstack.external-audit-provider-readback-observation/1", provider_id: "synthetic-store",
    external_receipt_id: "receipt-one", object_identity: "object://synthetic/anchor-one",
    checkpoint_sha256: anchor.anchor_sha256, stored_artifact_sha256: anchorFileSha,
    retention_until: retentionUntil, observed_at: now.toISOString().replace(".000", ""),
    retrieval_reference: "object://synthetic/anchor-one",
  }, provider.privateKey, provider.keyId, "receipt_sha256",
  "aetherstack-external-audit-provider-retention-receipt-v1\0", "aetherstack.external-audit-provider-retention-signature/1");
  const observationText = JSON.stringify(observation);
  const attestation = signedBody({
    schema: "aetherstack.external-audit-retention-attestation/1", attestation_id: randomUUID(),
    provider_id: observation.provider_id, external_receipt_id: observation.external_receipt_id,
    custodian_id: "synthetic-custodian", recorded_at: now.toISOString().replace(".000", ""),
    retrieved_at: observation.observed_at, retention_until: retentionUntil,
    checkpoint_sha256: anchor.anchor_sha256, checkpoint_artifact_sha256: anchorFileSha,
    retrieved_artifact_sha256: anchorFileSha, provider_receipt_evidence_sha256: digestText(receiptText),
    provider_observation_sha256: digestText(observationText), provider_signer_key_id: provider.keyId,
    object_identity: observation.object_identity, retrieval_reference: observation.retrieval_reference,
  }, attestor.privateKey, attestor.keyId, "attestation_sha256",
  "aetherstack-external-audit-retention-attestation-v1\0", "aetherstack.external-audit-retention-attestation-signature/1");
  return { anchorText, previousAnchorText, transitionText, observationText, receiptText,
    attestationText: JSON.stringify(attestation), custodian, previousCustodian, reviewer,
    provider, attestor, anchorSha256: anchor.anchor_sha256 };
}
const feedbackRetention = feedbackRetentionFixtures();
const feedbackRetentionRotation = feedbackRetentionFixtures(true);
const origin = process.env.WORKBENCH_URL || "http://127.0.0.1:8000";
const browser = await chromium.launch();
const errors = [];
const temporaryCostManifests = [];
let visits = 0;
try {
  const dist = new URL("../dist/", import.meta.url);
  for (const file of await readdir(dist, { recursive: true })) {
    if (!/\.(js|css|html)$/.test(file)) continue;
    const asset = await readFile(
      new URL(file.replaceAll("\\", "/"), dist),
      "utf8",
    );
    assert.doesNotMatch(
      asset,
      /https?:\/\/(?:cdn\.jsdelivr\.net|unpkg\.com|cdnjs\.cloudflare\.com|fonts\.(?:googleapis|gstatic)\.com)/i,
    );
  }
  for (const [width, height] of [
    [1280, 800],
    [390, 844],
  ])
    for (const colorScheme of ["light", "dark"]) {
      const ctx = await browser.newContext({
        viewport: { width, height },
        colorScheme,
      });
      const page = await ctx.newPage();
      page.on("console", (msg) => {
        // Chromium emits this URL-less console message for the intentional local governance 403;
        // the response listener below validates that only this one route is allowlisted.
        if (msg.type() === "error" && msg.text() !== "Failed to load resource: the server responded with a status of 403 (Forbidden)") errors.push(msg.text());
      });
      page.on("pageerror", (err) => errors.push(err.message));
      page.on("requestfailed", (req) => {
        const errorText = req.failure()?.errorText ?? "unknown";
        // Route changes intentionally cancel background status reads in Chromium.
        if (errorText === "net::ERR_ABORTED") return;
        errors.push("Failed request " + req.method() + " " + req.url() + " (" + errorText + ")");
      });
      page.on("response", (res) => {
        const expectedLocalGovernanceDeny = res.status() === 403 &&
          new URL(res.url()).pathname === "/api/v1/governance/signer-rotation-lifecycle";
        if (res.status() >= 400 && !expectedLocalGovernanceDeny) errors.push(res.status() + " " + res.url());
      });
      page.on("request", (req) => {
        if (!req.url().startsWith(origin) && !req.url().startsWith("data:"))
          errors.push("External " + req.url());
      });
      const planes = await (
        await ctx.request.get(origin + "/api/v1/vision/planes")
      ).json();
      const readinessResponse = await ctx.request.get(origin + "/api/v1/trial/readiness");
      assert.equal(readinessResponse.status(), 200);
      const readinessReport = await readinessResponse.json();
      assert.equal(readinessReport.registration_fields_complete, false);
      const readinessSummary = `Registration incomplete · ${readinessReport.completed_field_count}/${readinessReport.required_field_count} fields filled`;
      const readinessMissingSummary = `Inspect ${readinessReport.missing_or_placeholder_fields.length} blank or placeholder fields`;
      for (const path of [
        "/decisions",
        "/",
        "/papers",
        "/lab",
        ...planes.planes.map((p) => "/planes/" + p.id),
        "/learn",
      ]) {
        await page.goto(origin + path);
        await page.locator("h1").waitFor();
        if (path === "/decisions") {
          await page.getByRole("heading", { name: "Decision review" }).waitFor();
          await page.getByRole("status").getByText(/recent records are scoped to the authenticated tenant/).waitFor();
          if (await page.getByText("No saved tenant decisions are available.", { exact: true }).count()) {
            await page.getByText("No saved tenant decisions are available.", { exact: true }).waitFor();
          } else {
            const savedDecision = page.getByRole("combobox", { name: "Saved tenant decision" });
            await savedDecision.waitFor();
            await page.getByRole("heading", { name: "Recommendation check" }).waitFor();
            await page.getByRole("heading", { name: "Operator feedback" }).waitFor();
            const packageReview = page.getByRole("region", { name: "Recommendation feedback package review" });
            await packageReview.getByRole("heading", { name: "Verify recommendation feedback package" }).waitFor();
            await packageReview.getByLabel("Recommendation feedback package").waitFor();
            await packageReview.getByRole("button", { name: "Review package" }).waitFor();
            const packetDownload = page.waitForEvent("download");
            await page.getByRole("button", { name: "Download review packet" }).click();
            const packet = await packetDownload;
            assert.match(packet.suggestedFilename(), /^aetherstack-decision-review-.+\.json$/);
            const outcomeFollowup = page.locator('section[aria-label="Decision outcome follow-up"]');
            await outcomeFollowup.getByLabel("Outcome summary").fill("Read-only UI smoke preflight.");
            await outcomeFollowup.getByRole("button", { name: "Preflight outcome (no audit write)" }).click();
            await outcomeFollowup.getByRole("status").getByText(/No audit event was written/).waitFor();
          }
          await page.getByRole("link", { name: "Decision review" }).waitFor();
        }
        if (path === "/") {
          await page.getByRole("heading", { name: "Make the next coding-agent decision with evidence you can review." }).waitFor();
          await page.getByRole("link", { name: "Review tenant decisions" }).waitFor();
          await page.getByRole("link", { name: "Explore tradeoff labs" }).waitFor();
          const privateWorkspace = page.locator('section[aria-labelledby="private-evidence-title"]');
          await privateWorkspace.getByText("Local mode uses the shared", { exact: false }).waitFor();
          const retentionReview = privateWorkspace.locator('section[aria-label="Provider review evidence bundle"]');
          await retentionReview.getByText("Verify retained history checkpoint", { exact: true }).click();
          const retentionButton = retentionReview.getByRole("button", { name: "Verify tenant retention receipt" });
          assert.equal(await retentionButton.isDisabled(), true, "local mode must not present provider-review OIDC authority");
          await retentionReview.getByText(/This action requires the aetherstack:trial:provider-review-package-reviewer OIDC role/).waitFor();
          await privateWorkspace.getByText(/Retention is indefinite until a tenant member deletes a record/).waitFor();
          await privateWorkspace.getByRole("status").filter({ hasText: /Private records are scoped|No private evidence has been imported/ }).waitFor();
          if (width === 1280 && colorScheme === "light") {
            const bundleUpload = page.waitForResponse((response) =>
              response.request().method() === "POST" && response.url().endsWith("/api/v1/private-evidence/bundles"),
            );
            const bundleHistoryLoad = page.waitForResponse((response) =>
              response.request().method() === "GET" && /\/api\/v1\/private-evidence\/bundles\/[0-9a-f]{64}\/reconciliations(?:\?.*)?$/.test(response.url()),
            );
            await privateWorkspace.getByLabel("Import provider review package artifacts").setInputFiles([
              { name: "provider-review.json", mimeType: "application/json", buffer: Buffer.from('{"synthetic":"review artifact"}') },
              { name: "source-receipt.json", mimeType: "application/json", buffer: Buffer.from('{"synthetic":"receipt artifact"}') },
            ]);
            const uploadedBundleResponse = await bundleUpload;
            const historyResponse = await bundleHistoryLoad;
            assert.equal(uploadedBundleResponse.status(), 201);
            assert.equal(historyResponse.status(), 200);
            assert.equal((await historyResponse.json()).attempt_count_returned, 0);
            const uploadedBundle = await uploadedBundleResponse.json();
            assert.equal(uploadedBundle.status, "stored_unverified_bundle");
            assert.equal(uploadedBundle.artifact_count, 2);
            assert.equal(uploadedBundle.evidence_use_authorized, false);
            assert.equal(uploadedBundle.production_access_granted, false);
            const readbackResponse = await page.request.get(
              origin + "/api/v1/private-evidence/bundles/" + uploadedBundle.bundle_sha256,
            );
            assert.equal(readbackResponse.status(), 200);
            const storedBundle = await readbackResponse.json();
            assert.equal(storedBundle.bundle_sha256, uploadedBundle.bundle_sha256);
            assert.deepEqual(storedBundle.artifacts.map((artifact) => artifact.name), ["provider-review.json", "source-receipt.json"]);
            await privateWorkspace.getByText(/Current tenant bundle SHA-256:/).waitFor();
            await privateWorkspace.getByText("Reconcile stored package", { exact: true }).click();
            const historyPanel = privateWorkspace.getByLabel("Provider review reconciliation history");
            await historyPanel.getByText(/No provider-review reconciliation attempts/).waitFor();
            const historyDownload = page.waitForEvent("download");
            await historyPanel.getByRole("button", { name: "Download current history page" }).click();
            const historyArtifactDownload = await historyDownload;
            assert.match(historyArtifactDownload.suggestedFilename(), /^provider-review-history-[0-9a-f]{12}\.json$/);
            const historyArtifact = JSON.parse(await readFile(await historyArtifactDownload.path(), "utf8"));
            const { artifact_sha256: historyArtifactDigest, ...historyArtifactCore } = historyArtifact;
            assert.equal(historyArtifact.schema, "aetherstack.provider-review-history-export/2");
            assert.equal(historyArtifact.pages.length, 1);
            assert.equal(historyArtifact.tenant_id, "local");
            assert.equal(historyArtifact.pages[0].bundle_sha256, uploadedBundle.bundle_sha256);
            assert.equal(historyArtifactDigest, digestText(stableJson(historyArtifactCore)));
            assert.equal(historyArtifact.pages[0].production_access_granted, false);
            const reconcile = privateWorkspace.getByRole("button", { name: "Reconcile package as authorized reviewer" });
            assert.equal(await reconcile.isDisabled(), true, "reconciliation requires a tenant preregistration");
          }
          const flywheelStatus = page.locator(
            'aside[aria-label="Persistent flywheel service status"]',
          );
          await flywheelStatus.getByText("RUNNING", { exact: true }).waitFor();
          const federated = page.locator(
            'section[aria-label="Federated evidence validation"]',
          );
          await federated.getByText("Fresh local API report", { exact: false }).waitFor();
          await federated.getByLabel("Current export diagnostic status").getByText(/Current export diagnostic: clear; 4 records checked; 0 errors, 0 warnings; alert clear; aggregate fingerprint [0-9a-f]{12}\./).waitFor();
          await federated.getByText(/Reproducible report content SHA-256:/).waitFor();
          await federated.getByText(/Imported GitHub evidence: 5 artifacts; 2 directly cited; 3 verified adapter-linked; 0 not directly cited or adapter-linked; 0 invalid; 0 unsafe or unrecognized entries\. Adapter lineage receipts verified: 4\/4\./).waitFor();
          await federated.getByText("Inspect imported GitHub evidence reconciliation").click();
          const githubInventory = federated.getByRole("table", { name: "Imported GitHub evidence reconciliation" });
          assert.equal(await githubInventory.locator("tbody tr").count(), 5);
          assert.equal(await githubInventory.getByText("verified adapter input", { exact: true }).count(), 3);
          const federatedRecords = federated.getByRole("table", {
            name: "Federated evidence records",
          });
          assert.equal(await federatedRecords.locator("tbody tr").count(), 4);
          await federatedRecords.getByText("import verified · now verified", { exact: true }).first().waitFor();
          assert.equal(await federatedRecords.getByText("verified", { exact: true }).count(), 4);
          const readiness = page.locator(
            'section[aria-label="Matched operator trial readiness"]',
          );
          await readiness.getByText(readinessSummary, { exact: true }).waitFor();
          await readiness.getByText(readinessMissingSummary, { exact: true }).click();
          const checklist = readiness.locator("details").filter({ hasText: "Open owner queues" });
          await checklist.locator("summary").click();
          for (const [owner, actions] of Object.entries(readinessReport.actions_by_owner)) {
            const ownerQueue = checklist.getByRole("region", { name: `${owner} assigned readiness actions` });
            assert.equal(await ownerQueue.locator("li").count(), actions.length, `${owner} queue matches API`);
            for (const action of actions) {
              assert.equal(await ownerQueue.getByText(action.field, { exact: true }).count(), 1);
            }
          }
          const rightsQueues = Object.entries(readinessReport.actions_by_owner)
            .filter(([, actions]) => actions.some(action => action.field === "Data rights and access authorization"));
          assert.equal(rightsQueues.length, 2, "data rights field remains jointly assigned");
          await checklist.getByText("Data rights and access authorization", { exact: true }).first().waitFor();
          await readiness
            .getByText(/Data rights verified: no\. Held-out execution authorized: no\./)
            .waitFor();
          const trialReviews = page.locator('section[aria-label="Trial rights and custody review register"]');
          await trialReviews.getByText(/audit records only/).first().waitFor();
          await trialReviews.getByText("Data rights verified: no. Held-out execution authorized: no.", { exact: false }).waitFor();
          assert.equal(await trialReviews.locator("article").count(), 2);
          assert.equal(await trialReviews.getByRole("button", { name: "Append trial review" }).count(), 0);
          const productionGates = page.locator('section[aria-label="Production gate review register"]');
          await productionGates.getByText(/These entries do not verify the referenced bytes/).waitFor();
          await productionGates.locator("article").first().waitFor();
          assert.equal(await productionGates.locator("article").count(), 5);
          await productionGates.getByText("Production access granted: no.").waitFor();
          assert.equal(await productionGates.getByRole("button", { name: "Append operator review" }).count(), 0);
          const restoreAcceptance = page.locator('section[aria-label="Tenant-scoped restore acceptance"]');
          await restoreAcceptance.getByText(/Completion records checklist status only/).waitFor();
          assert.equal(await restoreAcceptance.getByRole("button", { name: "Append recovery statement" }).count(), 0);
          await restoreAcceptance.getByRole("button", { name: "Load tenant history" }).waitFor();
          await federated.getByText("Inspect pairwise comparability checks").click();
          assert.equal(
            await federated
              .getByRole("table", { name: "Federated evidence pairwise comparisons" })
              .locator("tbody tr")
              .count(),
            6,
          );
          await federated
            .getByRole("table", { name: "Federated evidence pairwise comparisons" })
            .getByText(/do not establish permission to use or share the evidence/)
            .first()
            .waitFor();
          await federated
            .getByText("This report is local validation output; it does not authorize a production rollout.")
            .waitFor();
          const harness = page.locator(
            'section[aria-label="Context compaction and step-verification harness trial"]',
          );
          assert.equal(await harness.getByRole("note").count(), 1);
          const evidenceComparison = harness.getByRole("table", {
            name: "Deterministic and live Qwen harness results",
          });
          await evidenceComparison.waitFor();
          const structuredRow = evidenceComparison
            .locator("tbody tr")
            .filter({ hasText: "Structured state compaction" });
          const structuredText = await structuredRow.innerText();
          assert.match(structuredText, /13\.961524/);
          assert.match(structuredText, /36\.601200/);
          assert.match(structuredText, /-19\.4071%/);
          assert.match(structuredText, /-15\.4253%/);
          assert.match(structuredText, /31\.624575/);
          assert.match(structuredText, /-8\.3326% \(-13\.7027% to -3\.1086%\)/);
          assert.match(structuredText, /Does not clear gate/);
          await harness
            .getByText(/Live replication 47194727242 evidence boundary/)
            .click();
          await harness
            .getByText(/same fixed Eval\/0–Eval\/31 task definitions/)
            .waitFor();
          await harness
            .getByText(/No arm cleared all registered gates/)
            .waitFor();
          const trial = page.locator("#public-patch-trial");
          assert.equal(await trial.getByRole("note").count(), 3);
          await trial.getByRole("table", {name: "Measured public task costs"}).waitFor();
          await trial.getByRole("table", {name: "Work-conserving queue measurements"}).waitFor();
          await trial.getByRole("table", {name: "Held-out repair policy costs"}).waitFor();
          await trial.getByText("Inspect calibration attempts").click();
          assert.equal(await trial.getByRole("table", {name: "Calibration task outcomes"}).locator("tbody tr").count(), 8);
          await trial.getByText("Inspect calibration attempts").click();
          await trial.getByText("Inspect patches and server counters").click();
          await trial.getByLabel("Measured policy").selectOption("evict");
          await trial.getByText(/bitcount .* run 1/).click();
          await trial.getByText(/Call 1: slot/).first().waitFor();
          await trial.getByText("Inspect patches and server counters").click();
          const replay = page.locator("#cache-retention");
          assert.equal(await replay.getByRole("note").count(), 2);
          const week = replay.getByTestId("five-day-validation");
          await week
            .getByRole("table", { name: "Five-day policy win counts" })
            .waitFor();
          await week
            .getByLabel("Overlap reuse assumption")
            .selectOption("maximum_credit");
          await week.getByText("Inspect each validation day").click();
          assert.equal(
            await week
              .locator(
                "table[aria-label='Daily replay winners and switch points'] tbody tr",
              )
              .count(),
            5,
          );
          await week
            .getByLabel("Overlap reuse assumption")
            .selectOption("main");
          const winner = replay.getByTestId("holdout-winner");
          await winner
            .getByText("Retain 30 seconds", { exact: true })
            .waitFor();
          await replay.getByRole("slider").press("Home");
          await winner.getByText("Retain 5 minutes", { exact: true }).waitFor();
          await replay.getByRole("slider").press("End");
          await winner
            .getByText("Evict immediately", { exact: true })
            .waitFor();
          await replay
            .getByText("15,852 of 32,161 calls", { exact: false })
            .waitFor();
          await replay.getByText("Inspect sampling and exclusions").click();
          await replay
            .getByRole("cell", { name: "4,477", exact: true })
            .waitFor();
          await replay
            .getByRole("heading", { name: "What partner data must establish" })
            .waitFor();
          await page
            .getByText("Lifecycle cost index", { exact: false })
            .first()
            .waitFor();
          await page
            .getByLabel("Candidate intervention")
            .selectOption({ label: "Compact context" });
          await page
            .getByRole("heading", { name: "Rerun matched coding tasks" })
            .waitFor();
          const decision = page.locator(
            'section[aria-label="Matched three-policy decision record"]',
          );
          await decision
            .getByText(/Register the eligible cohort, acceptance, deadline, non-inferiority, and minimum-cost gates/)
            .waitFor();
          for (const [field, value] of [
            ["Workload / cohort", "UI matched-task fixture"],
            ["Acceptance rule", "tests and human review"],
            ["Deadline rule", "60 seconds"],
            ["Predeclared reversal condition", "reverse if held-out interval crosses zero"],
          ]) {
            await decision.getByLabel(field).fill(value);
          }
          await decision.getByLabel("Eligible tasks in frozen cohort").fill("6");
          await decision.getByLabel("Minimum patch acceptance rate (%)").fill("50");
          await decision.getByLabel("Minimum deadline attainment rate (%)").fill("50");
          await decision
            .getByLabel("Maximum acceptance decline vs incumbent (percentage points)")
            .fill("0");
          await decision
            .getByLabel("Maximum deadline decline vs incumbent (percentage points)")
            .fill("0");
          await decision
            .getByLabel("Minimum worthwhile cost reduction (%)")
            .fill("15");
          await decision.getByLabel("Maximum verifier false-accept upper 95% (%)").fill("100");
          await decision.getByLabel("Maximum verifier false-reject upper 95% (%)").fill("100");
          await decision.getByLabel("Planned independent matched blocks").fill("3");
          await decision.getByLabel("Predicted policy").selectOption("aetherstack");
          await decision.getByLabel("Initial operator plan before seeing held-out results").selectOption("retain_incumbent");
          await decision.getByLabel("Why this policy is predicted").fill("The registered fixture predicts a lower qualifying cost for AetherStack.");
          const armConfigurationFiles = {
            incumbent: "incumbent.json",
            servingPlanner: "serving-planner.json",
            aetherstack: "aetherstack.json",
          };
          const armConfigurations = {};
          for (const [arm, filename] of Object.entries(armConfigurationFiles)) {
            const reference = `app/backend/tests/fixtures/arm-configs/${filename}`;
            const bytes = await readFile(
              new URL(`../../../app/backend/tests/fixtures/arm-configs/${filename}`, import.meta.url),
            );
            armConfigurations[arm] = {
              source_reference: reference,
              source_sha256: createHash("sha256").update(bytes).digest("hex"),
            };
          }
          await decision
            .getByLabel("Three-arm policy configuration sources JSON")
            .fill(JSON.stringify(armConfigurations));
          const lab09TrialValues = {
            interactive_batch_size: 48,
            large_model_single_sample_success_pct: 55,
            compact_model_single_sample_success_pct: 31,
            compact_attempt_cost_ratio: 0.08,
            test_time_samples: 6,
            verifier_noise_penalty_pct: 20,
          };
          await decision
            .getByLabel("Lab 09 scenario configuration JSON (explicit choices; required for v6)")
            .fill(JSON.stringify(lab09TrialValues));
          const preregistrationResponse = page.waitForResponse((response) =>
            response.request().method() === "POST" && response.url().endsWith("/api/v1/decision-preregistrations"),
          );
          await decision.getByRole("button", { name: "Register prediction before outcomes" }).click();
          const registeredThresholdResponse = await preregistrationResponse;
          assert.equal(registeredThresholdResponse.status(), 201);
          const registeredThresholds = await registeredThresholdResponse.json();
          assert.equal(registeredThresholds.schema_version, 6);
          assert.deepEqual(registeredThresholds.lab09_scenario_configuration, lab09TrialValues);
          assert.deepEqual(registeredThresholds.verifier_quality_thresholds, {
            maximum_false_accept_upper_95_pct: 100,
            maximum_false_reject_upper_95_pct: 100,
          });
          await decision.getByText("Outcome data (unlocks after preregistration)").waitFor();
          for (const [policy, spend] of [
            ["Operator incumbent", "24"],
            ["Serving planner", "30"],
            ["AetherStack recommendation", "18"],
          ]) {
            for (const [field, value] of [
              ["Total attributable spend (USD)", spend],
              ["Submitted tasks", "6"],
              ["Accepted tasks", "4"],
              ["Tasks finished by deadline", "4"],
              ["Accepted and on time", "3"],
              ["Tasks needing human intervention", "1"],
            ]) {
              await decision.getByLabel(`${policy}: ${field}`).fill(value);
            }
          }
          await decision
            .getByText(/Lowest point cost among policies meeting the registered rate floors: AetherStack recommendation \(\$6\.00/)
            .waitFor();
          const blockSizes = [1, 1, 4];
          const matchedBlocks = blockSizes.map((submitted, index) => {
            const accepted = [1, 1, 2][index];
            const qualified = [1, 1, 1][index];
            const human = [0, 1, 0][index];
            const outcome = (spend) => ({
              total_spend_usd: spend,
              submitted,
              accepted,
              on_time: accepted,
              accepted_on_time: qualified,
              human_interventions: human,
            });
            return {
              block_id: `ui-block-${index}`,
              eligible_tasks: submitted,
              source_reference: evidenceReference,
              source_sha256: evidenceHash,
              policies: {
                incumbent: outcome(8),
                servingPlanner: outcome(10),
                aetherstack: outcome(6),
              },
            };
          });
          const matchedBlockReference = `data/evidence/ui-matched-blocks-${randomUUID()}.json`;
          const matchedBlockUrl = new URL(`../../../${matchedBlockReference}`, import.meta.url);
          const matchedBlockPayloads = matchedBlocks.map(({ block_id, eligible_tasks, policies }) => ({
            block_id, eligible_tasks, policies,
          }));
          const matchedBlockBytes = Buffer.from(`${JSON.stringify({ blocks: matchedBlockPayloads }, null, 2)}\n`);
          const matchedBlockSha256 = createHash("sha256").update(matchedBlockBytes).digest("hex");
          matchedBlocks.forEach((block, index) => {
            block.source_reference = matchedBlockReference;
            block.source_sha256 = matchedBlockSha256;
            block.source_json_pointer = `/blocks/${index}`;
          });
          await writeFile(matchedBlockUrl, matchedBlockBytes, { flag: "wx", mode: 0o600 });
          temporaryCostManifests.push(matchedBlockUrl);
          const taskRecords = [];
          const blockTaskOutcomes = [
            [{ accepted: true, onTime: true, human: 0 }],
            [{ accepted: true, onTime: true, human: 1 }],
            [
              { accepted: true, onTime: true, human: 0 },
              { accepted: true, onTime: false, human: 0 },
              { accepted: false, onTime: true, human: 0 },
              { accepted: false, onTime: false, human: 0 },
            ],
          ];
          const policySpend = { incumbent: 8, servingPlanner: 10, aetherstack: 6 };
          matchedBlocks.forEach((block, blockIndex) => {
            blockTaskOutcomes[blockIndex].forEach((state, taskIndex) => {
              const policies = {};
              for (const [policy, spend] of Object.entries(policySpend)) {
                const retry = policy === "aetherstack" && blockIndex === 2 && taskIndex === 3;
                const makeAttempt = (number, amount, final) => ({
                  attempt_number: number,
                  spend_usd: amount,
                  cost_breakdown: {
                    model_inference_usd: Number((amount * 0.5).toFixed(6)),
                    tool_execution_usd: Number((amount * 0.2).toFixed(6)),
                    evaluation_usd: Number((amount * 0.1).toFixed(6)),
                    human_review_usd: Number((amount * 0.1).toFixed(6)),
                    infrastructure_usd: Number((amount * 0.05).toFixed(6)),
                    other_usd: Number((amount * 0.05).toFixed(6)),
                  },
                  automated_checks: final && state.accepted ? "passed" : "failed",
                  human_review: final
                    ? state.accepted ? "accepted" : "rejected"
                    : "not_reviewed",
                  ...(final ? {
                    patch_reference: evidenceReference,
                    patch_sha256: evidenceHash,
                    review_reference: evidenceReference,
                    review_sha256: evidenceHash,
                  } : {}),
                });
                const taskSpend = spend / blockSizes[blockIndex];
                policies[policy] = {
                  submitted: true,
                  accepted: state.accepted,
                  on_time: state.onTime,
                  review_required: true,
                  human_interventions: state.human,
                  attempts: retry
                    ? [makeAttempt(1, taskSpend / 2, false), makeAttempt(2, taskSpend / 2, true)]
                    : [makeAttempt(1, taskSpend, true)],
                };
              }
              taskRecords.push({
                task_id: `ui-task-${blockIndex}-${taskIndex}`,
                block_id: block.block_id,
                task_reference: evidenceReference,
                task_sha256: evidenceHash,
                policies,
              });
            });
          });
          const costManifestReference = `data/evidence/ui-cost-manifest-${randomUUID()}.json`;
          const costManifestUrl = new URL(`../../../${costManifestReference}`, import.meta.url);
          const costSourceReference = `data/evidence/ui-cost-source-${randomUUID()}.json`;
          const costSourceUrl = new URL(`../../../${costSourceReference}`, import.meta.url);
          const costEntries = taskRecords.flatMap((task) => Object.entries(task.policies).flatMap(([policy, result]) =>
            result.attempts.map((attempt) => ({
              task_id: task.task_id, policy, attempt_number: attempt.attempt_number,
              spend_usd: attempt.spend_usd, cost_breakdown: attempt.cost_breakdown,
            })),
          ));
          const costSourceBytes = Buffer.from(`${JSON.stringify({
            schema_version: 1,
            entries: costEntries.map(({ task_id, policy, attempt_number, cost_breakdown }) => ({
              task_id, policy, attempt_number, components: cost_breakdown,
            })),
          }, null, 2)}\n`);
          const costSourceSha256 = createHash("sha256").update(costSourceBytes).digest("hex");
          const costManifest = {
            schema_version: 3,
            entries: costEntries.map((entry, entryIndex) => ({
              ...entry,
              component_evidence: Object.entries(entry.cost_breakdown).map(([component, amount_usd]) => ({
                component, amount_usd, source_reference: costSourceReference,
                source_sha256: costSourceSha256,
                source_json_pointer: `/entries/${entryIndex}/components/${component}`,
                allocation_basis: "synthetic per-attempt component allocation",
              })),
            })),
          };
          const costManifestBytes = Buffer.from(`${JSON.stringify(costManifest, null, 2)}\n`);
          const costManifestSha256 = createHash("sha256").update(costManifestBytes).digest("hex");
          for (const task of taskRecords) {
            for (const policy of Object.values(task.policies)) {
              for (const attempt of policy.attempts) {
                attempt.cost_source_reference = costManifestReference;
                attempt.cost_source_sha256 = costManifestSha256;
              }
            }
          }
          await writeFile(costSourceUrl, costSourceBytes, { flag: "wx", mode: 0o600 });
          temporaryCostManifests.push(costSourceUrl);
          await writeFile(costManifestUrl, costManifestBytes, { flag: "wx", mode: 0o600 });
          temporaryCostManifests.push(costManifestUrl);
          await decision.getByText("Add source-linked matched blocks for uncertainty").click();
          await decision
            .getByLabel("Matched block evidence JSON")
            .fill(JSON.stringify(matchedBlocks));
          await decision
            .getByLabel("Per-task attempt, cost, patch and review ledger JSON")
            .fill(JSON.stringify(taskRecords));
          await decision
            .getByRole("button", { name: "Save durable record to Workbench" })
            .click();
          const savedStatus = decision.getByText(/Saved to the Workbench as/);
          await savedStatus.waitFor();
          await decision
            .getByText(/AetherStack paired 95% block-bootstrap interval:/)
            .waitFor();
          const recordUrl = await savedStatus.locator("a").getAttribute("href");
          const persisted = await page.request.get(new URL(recordUrl, origin).toString());
          assert.equal(persisted.status(), 200);
          const storedRecord = await persisted.json();
          assert.equal(storedRecord.comparison.lowest_observed_cost_policy, "aetherstack");
          assert.equal(storedRecord.comparison.uncertainty.block_count, 3);
          assert.equal(storedRecord.comparison.source_integrity.status, "verified");
          assert.equal(storedRecord.comparison.source_integrity.source_bytes_verified, true);
          assert.equal(
            storedRecord.comparison.uncertainty.verifier_audit.quality_threshold_assessment.status,
            "pending_independent_operator_approval",
          );
          assert.equal(
            storedRecord.comparison.uncertainty.verifier_audit.quality_threshold_assessment.approval_status,
            "not_approved",
          );
          assert.equal(storedRecord.comparison.source_integrity.cost_evidence_checks.length, 19);
          assert.equal(storedRecord.comparison.source_integrity.matched_block_metrics_verified, true);
          assert.equal(storedRecord.comparison.source_integrity.matched_block_checks.length, 3);
          assert(storedRecord.comparison.source_integrity.matched_block_checks.every((check) =>
            check.status === "verified_matches_source",
          ));
          assert(storedRecord.comparison.source_integrity.cost_evidence_checks.every((check) =>
            check.status === "verified_matches_source" &&
            check.component_source_checks.every((component) => component.status === "verified"),
          ));
          assert.equal(
            storedRecord.comparison.uncertainty.comparisons.aetherstack.registered_reduction_gate_clear,
            true,
          );
          assert.equal(
            storedRecord.comparison.registered_decision_gates.aetherstack.clear,
            true,
            JSON.stringify(storedRecord.comparison.registered_decision_gates.aetherstack),
          );
          assert.equal(
            storedRecord.comparison.absolute_quality_feasibility.aetherstack.status,
            "feasible",
          );
          assert.equal(storedRecord.comparison.task_audit.task_count, 6);
          assert.equal(storedRecord.comparison.task_audit.by_policy.aetherstack.retries, 1);
          const feedbackDownloads = [];
          let finishFeedbackDownloads;
          const twoFeedbackDownloads = new Promise((resolve) => { finishFeedbackDownloads = resolve; });
          const collectFeedbackDownload = (download) => {
            feedbackDownloads.push(download);
            if (feedbackDownloads.length === 2) finishFeedbackDownloads();
          };
          page.on("download", collectFeedbackDownload);
          await decision.getByRole("button", { name: "Download tenant feedback report and audit proof" }).click();
          await twoFeedbackDownloads;
          page.off("download", collectFeedbackDownload);
          const [feedbackReportDownload, feedbackProofDownload] = feedbackDownloads;
          assert.equal(feedbackReportDownload.suggestedFilename(), "aetherstack-decision-feedback-v1.json");
          assert.equal(feedbackProofDownload.suggestedFilename(), "aetherstack-decision-feedback-audit-proof-v1.json");
          const feedbackExport = JSON.parse(await readFile(await feedbackReportDownload.path(), "utf8"));
          const feedbackProof = JSON.parse(await readFile(await feedbackProofDownload.path(), "utf8"));
          assert.equal(feedbackExport.schema, "aetherstack.decision-feedback-export/1");
          assert.equal(feedbackProof.schema, "aetherstack.decision-feedback-audit-proof/1");
          assert.equal(feedbackProof.report_sha256, feedbackExport.report_sha256);
          assert.equal(feedbackProof.audit_event.event_hash, feedbackExport.audit_event.event_hash);
          assert.equal(feedbackProof.local_chain_verified, true);
          assert.equal(feedbackProof.issuer_authenticated, false);
          assert.equal(feedbackProof.anti_rollback_protection, false);
          await decision.getByRole("status").filter({ hasText: /Report freshness: current/ }).waitFor();
          await decision.getByRole("status").filter({ hasText: /independent anti-rollback remain unavailable/ }).waitFor();
          await page.getByLabel("Saved tenant feedback report JSON").setInputFiles(await feedbackReportDownload.path());
          await page.getByLabel("Saved audit proof JSON").setInputFiles(await feedbackProofDownload.path());
          await decision.getByRole("button", { name: "Verify saved report and audit proof" }).click();
          await decision.getByRole("status").filter({ hasText: /Saved files verified; freshness current/ }).waitFor();
          await page.getByLabel("Saved tenant feedback report JSON").setInputFiles({
            name: "duplicate-property.json", mimeType: "application/json",
            buffer: Buffer.from('{"schema":"one","schema":"two"}'),
          });
          await decision.getByRole("button", { name: "Verify saved report and audit proof" }).click();
          await decision.getByRole("status").filter({ hasText: /Unverified: Duplicate JSON property/ }).waitFor();
          await decision.getByText("Verify detached audit anchor and retention evidence").click();
          await page.getByLabel("Feedback audit anchor JSON").setInputFiles({ name: "anchor.json", mimeType: "application/json", buffer: Buffer.from(feedbackRetention.anchorText) });
          await page.getByLabel("Retention attestation JSON").setInputFiles({ name: "retention.json", mimeType: "application/json", buffer: Buffer.from(feedbackRetention.attestationText) });
          await page.getByLabel("Provider readback observation JSON").setInputFiles({ name: "observation.json", mimeType: "application/json", buffer: Buffer.from(feedbackRetention.observationText) });
          await page.getByLabel("Provider receipt evidence file").setInputFiles({ name: "receipt.json", mimeType: "application/json", buffer: Buffer.from(feedbackRetention.receiptText) });
          await page.getByLabel("Anchor custodian public key PEM").setInputFiles({ name: "custodian.pem", mimeType: "text/plain", buffer: Buffer.from(feedbackRetention.custodian.pem) });
          await page.getByLabel("Retention attestor public key PEM").setInputFiles({ name: "attestor.pem", mimeType: "text/plain", buffer: Buffer.from(feedbackRetention.attestor.pem) });
          await page.getByLabel("Provider public key PEM").setInputFiles({ name: "provider.pem", mimeType: "text/plain", buffer: Buffer.from(feedbackRetention.provider.pem) });
          await page.getByLabel("Anchor custodian PEM SHA-256").fill(feedbackRetention.custodian.pemSha256);
          await page.getByLabel("Expected latest anchor SHA-256").fill(feedbackRetention.anchorSha256);
          await page.getByLabel("Attestor PEM SHA-256").fill(feedbackRetention.attestor.pemSha256);
          await page.getByLabel("Provider PEM SHA-256").fill(feedbackRetention.provider.pemSha256);
          await page.getByRole("button", { name: "Verify anchor and retention files" }).click();
          await decision.getByRole("status").filter({ hasText: /Signatures and file bindings verified for anchor sequence 1/ }).waitFor();
          await decision.getByRole("status").filter({ hasText: /native receipt authenticity, independent storage durability/ }).waitFor();
          await page.getByLabel("Expected latest anchor SHA-256").fill("0".repeat(64));
          await page.getByRole("button", { name: "Verify anchor and retention files" }).click();
          await decision.getByRole("status").filter({ hasText: /Unverified: Anchor digest does not match/ }).waitFor();
          await page.getByLabel("Feedback audit anchor JSON").setInputFiles({ name: "rotated-anchor.json", mimeType: "application/json", buffer: Buffer.from(feedbackRetentionRotation.anchorText) });
          await page.getByLabel("Prior feedback anchor JSON (sequence 2+)").setInputFiles({ name: "prior-anchor.json", mimeType: "application/json", buffer: Buffer.from(feedbackRetentionRotation.previousAnchorText) });
          await page.getByLabel("Custodian key-transition receipt JSON (key change only)").setInputFiles({ name: "key-transition.json", mimeType: "application/json", buffer: Buffer.from(feedbackRetentionRotation.transitionText) });
          await page.getByLabel("Provider readback observation JSON").setInputFiles({ name: "rotated-observation.json", mimeType: "application/json", buffer: Buffer.from(feedbackRetentionRotation.observationText) });
          await page.getByLabel("Retention attestation JSON").setInputFiles({ name: "rotated-retention.json", mimeType: "application/json", buffer: Buffer.from(feedbackRetentionRotation.attestationText) });
          await page.getByLabel("Provider receipt evidence file").setInputFiles({ name: "rotated-receipt.json", mimeType: "application/json", buffer: Buffer.from(feedbackRetentionRotation.receiptText) });
          await page.getByLabel("Anchor custodian public key PEM").setInputFiles({ name: "successor-custodian.pem", mimeType: "text/plain", buffer: Buffer.from(feedbackRetentionRotation.custodian.pem) });
          await page.getByLabel("Previous custodian public key PEM (key change only)").setInputFiles({ name: "previous-custodian.pem", mimeType: "text/plain", buffer: Buffer.from(feedbackRetentionRotation.previousCustodian.pem) });
          await page.getByLabel("Transition reviewer public key PEM").setInputFiles({ name: "transition-reviewer.pem", mimeType: "text/plain", buffer: Buffer.from(feedbackRetentionRotation.reviewer.pem) });
          await page.getByLabel("Retention attestor public key PEM").setInputFiles({ name: "rotated-attestor.pem", mimeType: "text/plain", buffer: Buffer.from(feedbackRetentionRotation.attestor.pem) });
          await page.getByLabel("Provider public key PEM").setInputFiles({ name: "rotated-provider.pem", mimeType: "text/plain", buffer: Buffer.from(feedbackRetentionRotation.provider.pem) });
          await page.getByLabel("Anchor custodian PEM SHA-256").fill(feedbackRetentionRotation.custodian.pemSha256);
          await page.getByLabel("Previous custodian PEM SHA-256").fill(feedbackRetentionRotation.previousCustodian.pemSha256);
          await page.getByLabel("Reviewer PEM SHA-256").fill(feedbackRetentionRotation.reviewer.pemSha256);
          await page.getByLabel("Expected latest anchor SHA-256").fill(feedbackRetentionRotation.anchorSha256);
          await page.getByLabel("Attestor PEM SHA-256").fill(feedbackRetentionRotation.attestor.pemSha256);
          await page.getByLabel("Provider PEM SHA-256").fill(feedbackRetentionRotation.provider.pemSha256);
          await page.getByRole("button", { name: "Verify anchor and retention files" }).click();
          const rotationStatus = decision.getByText("Verify detached audit anchor and retention evidence", { exact: true })
            .locator("xpath=..").locator("p[role=status]").filter({ hasText: /Unverified:|Signatures and file bindings verified/ });
          await rotationStatus.waitFor({ timeout: 10_000 });
          assert.match(await rotationStatus.textContent(), /Signatures and file bindings verified for anchor sequence 2 \([0-9a-f]{64}\); custodian key transition verified/);
          await decision.getByText("Review saved tenant decision records").click();
          await decision.getByText("Current cost component checks (19 attempts)").click();
          await decision.getByText(/attempt 1: verified_matches_source/).first().waitFor();
          await decision.getByText("Current matched-block checks (3 blocks)").click();
          await decision.getByText("ui-block-0: verified_matches_source.", { exact: true }).waitFor();
          await decision.getByText("Current matched-block checks (3 blocks)").click();
          await decision.getByText("Current cost component checks (19 attempts)").click();
          await decision.getByText("Review saved tenant decision records").click();
          const [decisionDownload] = await Promise.all([
            page.waitForEvent("download"),
            decision.getByRole("button", { name: "Export decision record (JSON)" }).click(),
          ]);
          assert.equal(decisionDownload.suggestedFilename(), "aetherstack-matched-policy-decision.json");
          const exportedRecord = JSON.parse(await readFile(await decisionDownload.path(), "utf8"));
          assert.equal(exportedRecord.matched_blocks.length, 3);
          assert.equal(exportedRecord.task_records.length, 6);
          assert.equal(exportedRecord.eligible_task_count, 6);
          assert.equal(exportedRecord.minimum_acceptance_rate_pct, 50);
          assert.equal(exportedRecord.acceptance_noninferiority_margin_pct, 0);
          await decision.getByLabel("Operator incumbent: Accepted tasks").fill("0");
          await decision.getByLabel("Operator incumbent: Tasks finished by deadline").fill("0");
          await decision.getByLabel("Operator incumbent: Accepted and on time").fill("0");
          await decision
            .getByText(/Undefined cost per qualifying task: zero accepted/)
            .first()
            .waitFor();
          await decision
            .getByRole("button", { name: "Export decision record (JSON)" })
            .waitFor();
        }
        if (path === "/lab") {
          await page.locator(".chart svg").first().waitFor();
          const before = await page.locator(".chart").innerHTML();
          await page
            .getByRole("slider", { name: "batch_M", exact: true })
            .press("Home");
          await page.getByText("Breakpoint tripped", { exact: true }).waitFor();
          assert.notEqual(await page.locator(".chart").innerHTML(), before);
          await page
            .getByRole("button", { name: "Reset to verified baseline" })
            .click();
          await page.locator(".alert").waitFor({ state: "hidden" });
          for (let i = 2; i <= 8; i++) {
            await page
              .getByRole("button", { name: "Lab 0" + i, exact: true })
              .click();
            await page.locator(".chart").waitFor();
            await page
              .getByRole("button", { name: "Trigger breakpoint preset" })
              .click();
            await page.locator(".alert").waitFor();
            await page.waitForLoadState("networkidle");
          }
          await page.getByRole("button", { name: "Lab 09", exact: true }).click();
          const runtimeReview = page.locator('section[aria-label="Lab 09 runtime pin review status"]');
          await runtimeReview.getByRole("heading", { name: "Runtime trust review · operator status" }).waitFor();
          await runtimeReview.getByRole("status").getByText(/No externally pinned calibration estimate is configured/).waitFor();
          await runtimeReview.getByText("Trust-root origin: no · Registry origin: no · Checkpoint origin: no · Head-pin origin: no · Rollback protection: not verified · Held-out: no · Production: no", { exact: true }).waitFor();
        }
        if (path === "/learn") {
          for (const item of await page.locator("article").all()) {
            await item.getByRole("button").click();
            await item.getByText("NotebookLM kit", { exact: true }).click();
            assert.equal(
              await item.locator('a[href*="static-data/documents"]').count(),
              4,
            );
          }
        }
        assert.equal(
          await page.locator("html").getAttribute("data-theme"),
          colorScheme,
        );
        const overflow = await page.evaluate(() => ({
          pageWidth: document.documentElement.scrollWidth,
          elements: [...document.querySelectorAll("body *")]
            .filter((element) => element.scrollWidth > element.clientWidth + 1)
            .slice(0, 8)
            .map((element) => ({
              tag: element.tagName,
              className: typeof element.className === "string" ? element.className : "",
              text: (element.textContent || "").trim().slice(0, 100),
              clientWidth: element.clientWidth,
              scrollWidth: element.scrollWidth,
            })),
          outside: [...document.querySelectorAll("body *")]
            .filter((element) => element.getBoundingClientRect().right > innerWidth + 1)
            .slice(0, 8)
            .map((element) => ({
              tag: element.tagName,
              className: typeof element.className === "string" ? element.className : "",
              text: (element.textContent || "").trim().slice(0, 80),
              right: Math.round(element.getBoundingClientRect().right),
              width: Math.round(element.getBoundingClientRect().width),
            })),
        }));
        assert(
          overflow.pageWidth <= width,
          path + " overflows at " + width + ": " + JSON.stringify({ outside: overflow.outside, overflowing: overflow.elements }),
        );
        visits++;
      }
      const isolatedDecisionPage = await ctx.newPage();
      let unrelatedHealthRequested = false;
      await isolatedDecisionPage.route("**/api/v1/health", (route) => {
        unrelatedHealthRequested = true;
        return route.fulfill({ status: 503, contentType: "application/json", body: JSON.stringify({ detail: "unrelated catalog unavailable" }) });
      });
      await isolatedDecisionPage.goto(origin + "/decisions");
      await isolatedDecisionPage.getByRole("heading", { name: "Decision review" }).waitFor();
      assert.equal(unrelatedHealthRequested, false, "tenant decision review must not depend on the research health endpoint");
      await isolatedDecisionPage.close();
      const routeDependencyOutages = [
        { path: "/", api: "health" },
        { path: "/papers", api: "papers" },
        { path: "/lab", api: "labs" },
        { path: "/planes/" + planes.planes[0].id, api: "labs" },
        { path: "/learn", api: "mml" },
      ];
      for (const { path, api } of routeDependencyOutages) {
        const outagePage = await ctx.newPage();
        let requests = 0;
        await outagePage.route("**/api/v1/" + api + "**", (route) => {
          requests += 1;
          return route.fulfill({
            status: 503,
            contentType: "application/json",
            body: JSON.stringify({ detail: `synthetic ${api} outage` }),
          });
        });
        await outagePage.goto(origin + path);
        const outageAlert = outagePage.getByRole("alert");
        await outageAlert.getByText(`synthetic ${api} outage`, { exact: false }).waitFor();
        assert.equal(await outagePage.getByText(/Offline static snapshot/).count(), 0,
          `${path} must not disguise a live API failure as an offline snapshot`);
        await outageAlert.getByRole("button", { name: "Retry this view" }).click();
        await outageAlert.getByText(`synthetic ${api} outage`, { exact: false }).waitFor();
        assert.equal(requests, 2, `${path} retry must re-fetch its failed ${api} dependency`);
        await outagePage.close();
      }
      await ctx.close();
    }
  const completedReadinessPage = await browser.newPage();
  const completedReadinessSource = await (await completedReadinessPage.request.get(origin + "/api/v1/trial/readiness")).json();
  const completedReadinessFixture = {
    ...completedReadinessSource,
    status: "fields_complete_review_required",
    completed_field_count: completedReadinessSource.required_field_count,
    missing_or_placeholder_fields: [],
    missing_required_fields: [],
    next_actions: [],
    actions_by_owner: {},
    duplicate_fields: [],
    registration_fields_complete: true,
    data_rights_verified: false,
    held_out_execution_authorized: false,
  };
  await completedReadinessPage.route("**/api/v1/trial/readiness", (route) =>
    route.fulfill({ contentType: "application/json", body: JSON.stringify(completedReadinessFixture) }),
  );
  await completedReadinessPage.goto(origin + "/");
  const completedReadiness = completedReadinessPage.locator(
    'section[aria-label="Matched operator trial readiness"]',
  );
  await completedReadiness.getByText("All registration fields are filled; human review is still required.", { exact: true }).waitFor();
  assert.equal(await completedReadiness.getByText(/Open owner queues/).count(), 0);
  await completedReadiness.getByText("Data rights verified: no. Held-out execution authorized: no.").waitFor();
  await completedReadinessPage.close();
  // Simulate an HTML-only static host. Verify every offline scenario against the API.
  const page = await browser.newPage();
  page.on("pageerror", (err) => errors.push(err.message));
  await page.route(origin + "/", async (route) => {
    const response = await route.fetch();
    const html = await response.text();
    await route.fulfill({
      response,
      body: html.replace('<meta name="workbench-api" content="live">', ""),
    });
  });
  await page.route("**/api/v1/**", (route) => {
    return route.fulfill({ contentType: "text/html", body: "<!doctype html>" });
  });
  await page.goto(origin + "/#/lab");
  await page.getByText(/Offline static snapshot/).waitFor();
  for (let i = 1; i <= 9; i++) {
    await page.getByRole("button", { name: "Lab 0" + i, exact: true }).click();
    await page.locator(".chart svg").first().waitFor();
    if (i === 9) {
      await page.getByText(/mechanism simulation, not measured evaluation or deployment evidence/).waitFor();
      await page.getByRole("heading", { name: /partially source pinned assumptions unverified/i }).waitFor();
      await page.getByText("Production claims allowed: no.", { exact: true }).waitFor();
      await page.getByText(/H100 SXM.*source/i).first().waitFor();
      await page.getByText("Default evidence by input", { exact: true }).waitFor();
      await page.getByText(/Large-model single-sample success probability: 62%.*illustrative assumption no numeric source.*No source pin/).waitFor();
      await page.getByText(/Test-time sample count: 8.*source pinned method value unvalidated/).waitFor();
      await page.getByText(/excluded sku scope mismatch.*H100 NVL/i).waitFor();
      await page.getByText("Unverified assumptions", { exact: true }).waitFor();
      await page.getByRole("heading", { name: /matched evaluation: design only not preregistered/i }).waitFor();
      await page.getByText(/Data rights verified: false\. Held-out execution authorized: false\. Production claims allowed: false\./).waitFor();
      await page.getByRole("link", { name: "Open matched evaluation protocol" }).waitFor();
    }
    const id = "lab0" + i;
    const live = await (
      await page.request.post(origin + "/api/v1/labs/" + id + "/simulate", {
        data: { params: {} },
      })
    ).json();
    for (const p of live.series) {
      const value = await page
        .locator(".chart svg")
        .nth(live.series.indexOf(p))
        .getAttribute("aria-label");
      assert(
        Math.abs(Number(value.split(" scenario ")[1]) - p.simulated) <
          1e-7 * Math.max(1, p.simulated),
        id + " " + p.metric,
      );
    }
    await page
      .getByRole("button", { name: "Trigger breakpoint preset" })
      .click();
    await page.locator(".alert").waitFor();
  }
  await page
    .getByRole("link", { name: "Coding-agent decisions", exact: true })
    .click();
  await page.getByText("Cross-plane what-if", { exact: true }).waitFor();
  const snapshotReport = page.locator(
    'section[aria-label="Federated evidence validation"]',
  );
  await snapshotReport.getByText("Static report snapshot", { exact: false }).waitFor();
  await snapshotReport.getByText(/snapshot may be stale/).waitFor();
  await snapshotReport.getByLabel("Current export diagnostic status").getByText(/Current export diagnostic is unavailable/).waitFor();
  assert.equal(
    await snapshotReport
      .getByRole("table", { name: "Federated evidence records" })
      .locator("tbody tr")
      .count(),
    4,
  );
  await page.getByRole("table", { name: "Measured public task costs" }).waitFor();
  await page.getByRole("table", { name: "Five-day switch movement" }).waitFor();
  await page
    .getByTestId("holdout-winner")
    .getByText("Retain 30 seconds", { exact: true })
    .waitFor();
  await page.getByLabel("Step-verified harness").check();
  const expected = await (
    await page.request.post(origin + "/api/v1/vision/flywheel-calc", {
      data: { use_harness: true },
    })
  ).json();
  await page
    .getByText(
      expected.task_success_pct.toLocaleString("en-US", {
        maximumFractionDigits: 2,
      }),
      { exact: true },
    )
    .waitFor();
  const unavailableApiPage = await browser.newPage();
  await unavailableApiPage.route("**/api/v1/health", (route) =>
    route.fulfill({
      status: 503,
      contentType: "application/json",
      body: JSON.stringify({ detail: "synthetic backend outage" }),
    }),
  );
  await unavailableApiPage.goto(origin + "/");
  const apiFailure = unavailableApiPage.getByRole("alert");
  await apiFailure.getByText(/synthetic backend outage/).waitFor();
  assert.equal(await unavailableApiPage.getByText(/Offline static snapshot/).count(), 0);
  await unavailableApiPage.close();
  const missingRoutePage = await browser.newPage();
  await missingRoutePage.route("**/api/v1/health", (route) =>
    route.fulfill({ status: 404, contentType: "application/json", body: "{}" }),
  );
  await missingRoutePage.goto(origin + "/");
  const missingRoute = missingRoutePage.getByRole("alert");
  await missingRoute.getByText(/API route is unavailable for health/).waitFor();
  assert.equal(await missingRoutePage.getByText(/Offline static snapshot/).count(), 0);
  await missingRoutePage.close();
  assert.deepEqual(errors, []);
  console.log(
    visits +
      " live route/viewport/theme checks and 9 offline labs passed. Zero errors or overflow.",
  );
} finally {
  for (const manifest of temporaryCostManifests) await unlink(manifest);
  await browser.close();
}
