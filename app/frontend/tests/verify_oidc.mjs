import assert from "node:assert/strict";
import { createHash, createSign, generateKeyPairSync } from "node:crypto";
import { spawn } from "node:child_process";
import { readFile } from "node:fs/promises";
import { chromium } from "playwright";

const frontend = new URL("../", import.meta.url);
const origin = "http://127.0.0.1:4175";
const issuer = "https://identity.example.test/";
const clientId = "aetherstack-browser";
const redirectUri = "https://workbench.example.test/";
const retiredPrivateKey = generateKeyPairSync("rsa", { modulusLength: 2048 }).privateKey;
const initialKeyPair = generateKeyPairSync("rsa", { modulusLength: 2048 });
let activeSigningKey = {
  privateKey: initialKeyPair.privateKey,
  jwk: { ...initialKeyPair.publicKey.export({ format: "jwk" }), kid: "mock-key", alg: "RS256", use: "sig" },
};
const files = new Map([
  ["health", "health.json"],
  ["vision/planes", "vision-planes.json"],
  ["findings/summary", "findings-summary.json"],
  ["papers", "papers.json"],
  ["labs", "labs.json"],
  ["mml", "mml.json"],
  ["evidence/federated-report", "evidence-federated-report.json"],
  ["fleet/intelligence", "cross-atlas-intelligence.json"],
]);
const snapshots = new Map();
for (const [route, file] of files) {
  snapshots.set(route, await readFile(new URL(`../public/static-data/${file}`, import.meta.url), "utf8"));
}
const demo = JSON.parse(await readFile(new URL("../public/static-data/control-plane-demo.json", import.meta.url), "utf8"));
const readiness = {
  status: "incomplete", protocol: "vision/MATCHED-OPERATOR-TRIAL-PROTOCOL.md", protocol_sha256: "0".repeat(64),
  completed_field_count: 0, required_field_count: 36, expected_required_field_count: 36,
  missing_or_placeholder_fields: ["Data rights and access authorization"], missing_required_fields: [],
  next_actions: [{ field: "Data rights and access authorization", owner: "Decision owner + data steward", owners: ["Decision Owner", "Data Steward"], guidance: "Cite the scoped approval reference.", status: "value_missing" }],
  actions_by_owner: {
    "Decision Owner": [{ field: "Data rights and access authorization", guidance: "Cite the scoped approval reference.", status: "value_missing" }],
    "Data Steward": [{ field: "Data rights and access authorization", guidance: "Cite the scoped approval reference.", status: "value_missing" }],
  }, duplicate_fields: [],
  registration_fields_complete: false, data_rights_verified: false, held_out_execution_authorized: false,
};
const vite = spawn(process.execPath, ["node_modules/vite/bin/vite.js", "--host", "127.0.0.1", "--port", "4175", "--strictPort"], {
  cwd: frontend, stdio: "ignore",
});
let browser;
let loginCodeChallenge;
let loginNonce;
let tamperNextState = false;
let tamperNextSignature = false;
let signNextIdTokenWithRetiredKey = false;
let setNextIdTokenNotBeforeInFuture = false;
let tokenExchanges = 0;
let productionGateStatus = "open";
let submittedGateAttestation;
let trialReviewStatus = "open";
let submittedTrialReviewAttestation;
const submittedReadinessReferences = [];
const submittedHandoffAcknowledgements = [];
const submittedEvidenceOriginMappings = [];
let mockHandoffDigest = "e".repeat(64);
let denyNextHandoffAcknowledgement = false;
let sourceCheckStatus = "verified";
const missingApiMocks = [];
try {
  let ready = false;
  for (let attempt = 0; attempt < 100; attempt++) {
    if (vite.exitCode !== null) throw Error("Vite exited before becoming ready");
    try {
      const response = await fetch(origin);
      ready = response.ok;
      if (ready) break;
    } catch { /* Wait for Vite to bind. */ }
    await new Promise((resolve) => setTimeout(resolve, 100));
  }
  assert.ok(ready, "Vite did not become ready");
  browser = await chromium.launch();
  const context = await browser.newContext();
  const page = await context.newPage();
  const protectedRequests = [];
  const submittedRestoreAcceptances = [];
  await page.route("**/api/v1/**", async (route) => {
    const url = new URL(route.request().url());
    const path = url.pathname.replace(/^\/api\/v1\//, "");
    if (path === "auth/config") {
      await route.fulfill({ contentType: "application/json", body: JSON.stringify({ enabled: true, issuer, client_id: clientId, redirect_uri: redirectUri, scopes: ["openid", "profile", "email"] }) });
      return;
    }
    protectedRequests.push({ path, method: route.request().method(), authorization: route.request().headers().authorization });
    if (path === "auth/session") {
      await route.fulfill({ contentType: "application/json", body: JSON.stringify({
        draft_scope: createHash("sha256").update(`aetherstack-draft-v1\0mock-tenant-${tokenExchanges}\0mock-operator`).digest("hex"),
        trial_action_permissions: { can_record_operator_decision: false, can_report_outcomes: false, can_review_provider_packages: true },
      }) });
      return;
    }
    if (path === "vision/flywheel-calc") {
      await route.fulfill({ contentType: "application/json", body: JSON.stringify({
        bottleneck_plane: 1, lifecycle_cost_index: 1, p99_itl_ms: 100,
        task_success_pct: 50, tokens_per_success: 1000,
        recommendations: ["Synthetic OIDC mechanics fixture."],
        assumptions: "This fixture verifies authenticated frontend wiring only.",
      }) });
      return;
    }
    if (path === "trial/reviews") {
      const baseReview = (id, title, role) => ({
        id, title, required_role: `aetherstack:trial:${role}`,
        status: id === "data_rights" ? trialReviewStatus : "open",
        recorded_status: id === "data_rights" ? trialReviewStatus : "open",
        review_scope: submittedTrialReviewAttestation?.review_scope ?? null,
        expires_at: submittedTrialReviewAttestation?.expires_at ?? null,
        rationale: submittedTrialReviewAttestation?.rationale ?? null,
        evidence_reference: submittedTrialReviewAttestation?.evidence_reference ?? null,
        evidence_sha256: submittedTrialReviewAttestation?.evidence_sha256 ?? null,
        protocol_sha256: submittedTrialReviewAttestation?.protocol_sha256 ?? null,
        protocol_integrity: id === "data_rights" && trialReviewStatus !== "open" ? "verified" : null,
        actor_sub: null, occurred_at: null, authorization_role: null,
        can_record: id === "data_rights", evidence_bytes_verified: false,
      });
      await route.fulfill({ contentType: "application/json", body: JSON.stringify({
        reviews: [
          baseReview("data_rights", "Trial data rights and access authorization", "data-steward"),
          baseReview("held_out_custody", "Held-out split and custodian", "custodian"),
        ],
        data_rights_verified: false, held_out_execution_authorized: false,
        note: "Operator review only; does not authorize held-out access.",
      }) });
      return;
    }
    if (path.startsWith("trial/reviews/") && route.request().method() === "POST") {
      submittedTrialReviewAttestation = JSON.parse(route.request().postData() ?? "{}");
      trialReviewStatus = submittedTrialReviewAttestation.status;
      await new Promise((resolve) => setTimeout(resolve, 250));
      await route.fulfill({ status: 201, contentType: "application/json", body: JSON.stringify({
        ...submittedTrialReviewAttestation,
        actor_sub: "mock-operator", occurred_at: "2026-12-05T00:00:00+00:00",
        authorization_role: "aetherstack:trial:data-steward", protocol_integrity: "verified",
      }) });
      return;
    }
    if (path === "production-gates") {
      const gateRoles = {
        identity: "identity", tenant_isolation: "isolation", audit_retention: "audit",
        deployment: "deployment", recovery: "recovery",
      };
      const gateTitles = {
        identity: "Production identity and role mapping",
        tenant_isolation: "Tenant, worker, and network isolation",
        audit_retention: "Protected audit retention",
        deployment: "Deployment, monitoring, and rollback",
        recovery: "Encrypted backup and tested recovery",
      };
      await route.fulfill({ contentType: "application/json", body: JSON.stringify({
        production_access_granted: false,
        note: "Operator review only",
        gates: Object.entries(gateRoles).map(([id, role]) => ({
          id, title: gateTitles[id], required_role: `aetherstack:gate:${role}`,
          status: id === "identity" ? productionGateStatus : "open",
          recorded_status: id === "identity" ? productionGateStatus : "open",
          review_scope: id === "identity" ? submittedGateAttestation?.review_scope ?? null : null,
          expires_at: id === "identity" ? submittedGateAttestation?.expires_at ?? null : null,
          rationale: id === "identity" && productionGateStatus !== "open" ? submittedGateAttestation?.rationale : null,
          evidence_reference: id === "identity" ? submittedGateAttestation?.evidence_reference ?? null : null,
          evidence_sha256: id === "identity" ? submittedGateAttestation?.evidence_sha256 ?? null : null,
          actor_sub: id === "identity" && productionGateStatus !== "open" ? "mock-operator" : null,
          occurred_at: id === "identity" && productionGateStatus !== "open" ? "2026-12-05T00:00:00+00:00" : null,
          can_record: id === "identity", evidence_bytes_verified: false,
        })),
      }) });
      return;
    }
    if (path.startsWith("production-gates/") && route.request().method() === "POST") {
      submittedGateAttestation = JSON.parse(route.request().postData() ?? "{}");
      productionGateStatus = submittedGateAttestation.status;
      await new Promise((resolve) => setTimeout(resolve, 250));
      await route.fulfill({ status: 201, contentType: "application/json", body: JSON.stringify({
        ...submittedGateAttestation, actor_sub: "mock-operator", occurred_at: "2026-12-05T00:00:00+00:00",
      }) });
      return;
    }
    if (path === "trial/evidence-origin-mappings" && route.request().method() === "POST") {
      const input = JSON.parse(route.request().postData() ?? "{}");
      const mapping = {
        ...input,
        status: input.status,
        recorded_status: input.status,
        actor_sub: "mock-data-steward",
        occurred_at: "2026-12-07T00:00:00+00:00",
        authorization_role: "aetherstack:trial:data-steward",
        source_bytes_verified: false,
        frozen_protocol_integrity: "verified",
        mapping_claim_attested: input.status === "attested",
        data_rights_verified: false,
      };
      const index = submittedEvidenceOriginMappings.findIndex((item) => item.source_sha256 === mapping.source_sha256);
      if (index < 0) submittedEvidenceOriginMappings.push(mapping);
      else submittedEvidenceOriginMappings[index] = mapping;
      await new Promise((resolve) => setTimeout(resolve, 250));
      await route.fulfill({ status: 201, contentType: "application/json", body: JSON.stringify(mapping) });
      return;
    }
    if (path.startsWith("restore-acceptances/")) {
      const parts = path.split("/");
      const restoreId = parts[1];
      const stageId = parts[2];
      const makeReport = (events) => {
        const stageDefs = [
          ["archive_custody", "Backup archive custody", "aetherstack:recovery:archive"],
          ["audit_checkpoint_custody", "Audit checkpoint custody", "aetherstack:recovery:audit"],
          ["tenant_identity_mapping", "Tenant identity mapping", "aetherstack:recovery:identity"],
          ["isolated_service_restore", "Isolated service restore", "aetherstack:recovery:platform"],
          ["data_rights_separation", "Data rights separation", "aetherstack:recovery:steward"],
          ["decision_owner_acceptance", "Decision owner acceptance", "aetherstack:recovery:owner"],
        ];
        const stages = Object.fromEntries(stageDefs.map(([id, title, required_role]) => {
          const latest = [...events].reverse().find((item) => item.stage === id);
          return [id, {
            title, required_role,
            status: latest ? latest.status : "open",
            can_record: id === "archive_custody",
            actor_sub: latest?.actor_sub ?? null,
            occurred_at: latest?.occurred_at ?? null,
            rationale: latest?.rationale ?? null,
            review_scope: latest?.review_scope ?? null,
            evidence_reference: latest?.evidence_reference ?? null,
            evidence_sha256: latest?.evidence_sha256 ?? null,
          }];
        }));
        return {
          restore_id: restoreId,
          owner_checklist_complete: false,
          production_access_granted: false,
          held_out_execution_authorized: false,
          note: "Synthetic OIDC restore fixture; no recovery custody or production access is verified.",
          stages,
          events,
        };
      };
      if (route.request().method() === "GET" && parts.length === 2) {
        await route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(makeReport(submittedRestoreAcceptances)) });
        return;
      }
      if (route.request().method() === "POST" && parts.length === 3) {
        const input = JSON.parse(route.request().postData() ?? "{}");
        const entry = {
          audit_id: submittedRestoreAcceptances.length + 1,
          stage: stageId,
          status: input.status,
          actor_sub: "mock-recovery-owner",
          occurred_at: "2026-12-07T12:00:00+00:00",
          rationale: input.rationale,
          review_scope: input.review_scope,
          evidence_reference: input.evidence_reference,
          evidence_sha256: input.evidence_sha256,
        };
        submittedRestoreAcceptances.push(entry);
        await new Promise((resolve) => setTimeout(resolve, 250));
        await route.fulfill({ status: 201, contentType: "application/json", body: JSON.stringify(makeReport(submittedRestoreAcceptances)) });
        return;
      }
    }
    let body = snapshots.get(path);
    if (path === "flywheel/status") body = JSON.stringify({ status: "running", cycle_status: "disabled", failure_traces: { received: 0, enqueued: 0, deduplicated: 0 } });
    if (path === "trial/evidence-origin-mappings") body = JSON.stringify({
      mappings: submittedEvidenceOriginMappings, can_record: true, data_rights_verified: false,
      held_out_execution_authorized: false, production_access_granted: false,
      note: "Synthetic OIDC mechanics fixture; no origin mapping is verified.",
    });
    if (path === "trial/readiness") body = JSON.stringify(readiness);
    if (path === "trial/readiness/handoff") {
      await route.fulfill({ status: 200, contentType: "application/json", headers: {
        "Content-Disposition": 'attachment; filename="aetherstack-trial-readiness-handoff-v1.json"',
      }, body: JSON.stringify({
        schema: "aetherstack.trial-readiness-coordinator-handoff/1",
        protocol_sha256: readiness.protocol_sha256,
        authorization: { data_rights_verified: false, held_out_execution_authorized: false, production_access_granted: false },
        open_actions: [], handoff_sha256: mockHandoffDigest,
      }) });
      return;
    }
    if (path === "trial/readiness/handoff/acknowledgements" && route.request().method() === "GET") {
      await route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({
        protocol_sha256: readiness.protocol_sha256,
        current_handoff_sha256: mockHandoffDigest,
        can_acknowledge: true,
        acknowledgements: submittedHandoffAcknowledgements.map((item) => ({ ...item, is_current: item.handoff_sha256 === mockHandoffDigest })),
        data_rights_verified: false, held_out_execution_authorized: false,
      }) });
      return;
    }
    if (path === "trial/readiness/handoff/acknowledgements" && route.request().method() === "POST") {
      const input = JSON.parse(route.request().postData() ?? "{}");
      if (input.protocol_sha256 !== readiness.protocol_sha256 || input.handoff_sha256 !== mockHandoffDigest) {
        await route.fulfill({ status: 409, contentType: "application/json", body: JSON.stringify({ detail: "Readiness handoff changed; export and review the current snapshot before acknowledging" }) });
        return;
      }
      if (denyNextHandoffAcknowledgement) {
        denyNextHandoffAcknowledgement = false;
        await route.fulfill({ status: 403, contentType: "application/json", body: JSON.stringify({ detail: "The Trial Coordinator OIDC role is required to acknowledge this handoff" }) });
        return;
      }
      const acknowledgement = {
        ...input, audit_id: submittedHandoffAcknowledgements.length + 1,
        occurred_at: "2026-12-06T00:00:00+00:00", actor_sub: "mock-coordinator",
        authorization_role: "aetherstack:trial:readiness:coordinator",
      };
      submittedHandoffAcknowledgements.push(acknowledgement);
      await new Promise((resolve) => setTimeout(resolve, 250));
      await route.fulfill({ status: 201, contentType: "application/json", body: JSON.stringify(acknowledgement) });
      return;
    }
    if (path === "trial/readiness/handoff/change-summary") {
      const changed = submittedHandoffAcknowledgements.length > 0 && mockHandoffDigest !== submittedHandoffAcknowledgements.at(-1).handoff_sha256;
      await route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({
        status: changed ? "changed_since_review" : submittedHandoffAcknowledgements.length ? "current" : "no_acknowledgement",
        acknowledgement: submittedHandoffAcknowledgements.length ? {
          audit_id: submittedHandoffAcknowledgements.at(-1).audit_id,
          actor_sub: submittedHandoffAcknowledgements.at(-1).actor_sub,
          occurred_at: submittedHandoffAcknowledgements.at(-1).occurred_at,
          protocol_sha256: readiness.protocol_sha256,
          handoff_sha256: mockHandoffDigest,
          is_current: true,
        } : null,
        current_protocol_sha256: readiness.protocol_sha256,
        current_handoff_sha256: mockHandoffDigest,
        change_count: changed ? 1 : 0,
        changes: changed ? [{ category: "latest_source_check_changed", field_name: "Data rights and access authorization", owner: "Data Steward", before: { status: "verified", bytes_verified: true }, after: { status: "hash_mismatch", bytes_verified: false } }] : [],
        data_rights_verified: false, held_out_execution_authorized: false,
      }) });
      return;
    }
    if (path === "trial/readiness/handoff/change-packet") {
      const ack = submittedHandoffAcknowledgements.at(-1);
      const packet = {
        schema: "aetherstack.trial-readiness-handoff-change-packet/1",
        acknowledgement: ack ? {
          audit_id: ack.audit_id, actor_sub: ack.actor_sub, occurred_at: ack.occurred_at,
          protocol_sha256: ack.protocol_sha256, handoff_sha256: ack.handoff_sha256,
          is_current: ack.handoff_sha256 === mockHandoffDigest,
        } : null,
        current_protocol_sha256: readiness.protocol_sha256,
        current_handoff_sha256: mockHandoffDigest,
        status: "changed_since_review", change_count: 1,
        changes: [{ category: "latest_source_check_changed", field_name: "Data rights and access authorization", owner: "Data Steward" }],
        authorization: { data_rights_verified: false, held_out_execution_authorized: false, production_access_granted: false },
        evidence_boundary: "Sanitized change metadata only; no evidence bytes or private references.",
        change_packet_sha256: "a".repeat(64),
      };
      await route.fulfill({ status: 200, contentType: "application/json", headers: {
        "Content-Disposition": 'attachment; filename="aetherstack-trial-readiness-change-packet-v1.json"',
      }, body: JSON.stringify(packet) });
      return;
    }
    if (path === "trial/readiness/evidence-references" && route.request().method() === "GET") {
      if (submittedHandoffAcknowledgements.length > 0) {
        sourceCheckStatus = "hash_mismatch";
        mockHandoffDigest = "9".repeat(64);
      }
      const currentReferences = submittedReadinessReferences.map((item) => ({
        ...item, source_check_status: sourceCheckStatus,
        source_bytes_verified: sourceCheckStatus === "verified",
      }));
      const coverage = readiness.next_actions.flatMap((action) => action.owners.map((owner) => {
        const matches = currentReferences.filter((item) => item.field_name === action.field && item.owner === owner);
        const latest = matches.at(-1);
        return {
          field_name: action.field, owner, guidance: action.guidance,
          reference_count: matches.length,
          latest_source_check_status: latest?.source_check_status ?? "no_reference",
          latest_source_bytes_verified: latest?.source_bytes_verified ?? false,
          latest_audit_id: latest?.audit_id ?? null,
        };
      }));
      body = JSON.stringify({
        protocol_sha256: readiness.protocol_sha256,
        references: currentReferences,
        coverage,
        coverage_summary: {
          open_owner_actions: coverage.length,
          actions_with_references: coverage.filter((item) => item.reference_count > 0).length,
          actions_without_references: coverage.filter((item) => item.reference_count === 0).length,
          latest_byte_pins_verified: coverage.filter((item) => item.latest_source_bytes_verified).length,
          latest_byte_pins_unverified: coverage.filter((item) => item.reference_count > 0 && !item.latest_source_bytes_verified).length,
          historical_references: currentReferences.length,
        },
        can_record_owners: ["Data Steward"],
        evidence_bytes_verified: false, data_rights_verified: false,
        held_out_execution_authorized: false,
        note: "Citations only; source bytes are not checked.",
      });
    }
    if (path === "trial/readiness/evidence-references" && route.request().method() === "POST") {
      const input = JSON.parse(route.request().postData() ?? "{}");
      const reference = {
        ...input, audit_id: submittedReadinessReferences.length + 1,
        record_id: "c".repeat(64), actor_sub: "mock-operator",
        occurred_at: "2026-12-06T00:00:00+00:00",
        authorization_role: "aetherstack:trial:readiness:data-steward",
        source_check_status: "verified", source_bytes_verified: true,
        data_rights_verified: false,
        held_out_execution_authorized: false,
      };
      submittedReadinessReferences.push(reference);
      await new Promise((resolve) => setTimeout(resolve, 250));
      await route.fulfill({ status: 201, contentType: "application/json", body: JSON.stringify(reference) });
      return;
    }
    if (path === "control-plane/evaluate") body = JSON.stringify(demo.scenarios[demo.default_scenario].report);
    if (path === "control-plane/ingest/prometheus") {
      await route.fulfill({ status: 401, contentType: "application/json", body: JSON.stringify({ detail: "expired token" }) });
      return;
    }
    if (body === undefined) {
      missingApiMocks.push({ path, method: route.request().method() });
      await route.fulfill({ status: 404, contentType: "application/json", body: "{}" });
      return;
    }
    await route.fulfill({ contentType: "application/json", body });
  });
  await page.route("https://identity.example.test/**", async (route) => {
    const url = new URL(route.request().url());
    const cors = { "Access-Control-Allow-Origin": "*", "Access-Control-Allow-Methods": "GET, POST, OPTIONS", "Access-Control-Allow-Headers": "Content-Type" };
    if (route.request().method() === "OPTIONS") {
      await route.fulfill({ status: 204, headers: cors, body: "" });
    } else if (url.pathname === "/.well-known/openid-configuration") {
      await route.fulfill({ headers: cors, contentType: "application/json", body: JSON.stringify({
        issuer, authorization_endpoint: issuer + "authorize", token_endpoint: issuer + "token", jwks_uri: issuer + "keys",
      }) });
    } else if (url.pathname === "/keys") {
      await route.fulfill({ headers: cors, contentType: "application/json", body: JSON.stringify({ keys: [activeSigningKey.jwk] }) });
    } else if (url.pathname === "/authorize") {
      loginNonce = url.searchParams.get("nonce");
      const state = url.searchParams.get("state");
      loginCodeChallenge = url.searchParams.get("code_challenge");
      assert.ok(loginNonce && state, "authorization request omitted nonce or state");
      assert.equal(url.searchParams.get("code_challenge_method"), "S256");
      const returnedState = tamperNextState ? state + "-tampered" : state;
      tamperNextState = false;
      await route.fulfill({ contentType: "text/html", body: `<script>location.replace(${JSON.stringify(origin + "/?code=mock-code&state=" + encodeURIComponent(returnedState))})</script>` });
    } else if (url.pathname === "/token") {
      tokenExchanges += 1;
      const form = new URLSearchParams(route.request().postData() ?? "");
      assert.equal(form.get("grant_type"), "authorization_code");
      assert.equal(form.get("client_id"), clientId);
      assert.equal(form.get("redirect_uri"), redirectUri);
      assert.ok(form.get("code_verifier"), "token exchange omitted the PKCE verifier");
      assert.equal(createHash("sha256").update(form.get("code_verifier")).digest("base64url"), loginCodeChallenge);
      const now = Math.floor(Date.now() / 1000);
      const signingKey = signNextIdTokenWithRetiredKey
        ? { privateKey: retiredPrivateKey, kid: "retired-key" }
        : { privateKey: activeSigningKey.privateKey, kid: activeSigningKey.jwk.kid };
      signNextIdTokenWithRetiredKey = false;
      const header = Buffer.from(JSON.stringify({ alg: "RS256", kid: signingKey.kid, typ: "JWT" })).toString("base64url");
      const nbf = setNextIdTokenNotBeforeInFuture ? now + 300 : now - 1;
      setNextIdTokenNotBeforeInFuture = false;
      const claims = Buffer.from(JSON.stringify({ iss: issuer, aud: clientId, nonce: loginNonce, sub: "mock-operator", iat: now, nbf, exp: now + 300 })).toString("base64url");
      const signingInput = `${header}.${claims}`;
      const signer = createSign("RSA-SHA256");
      signer.update(signingInput);
      signer.end();
      const signature = signer.sign(signingKey.privateKey);
      if (tamperNextSignature) {
        signature[0] ^= 1;
        tamperNextSignature = false;
      }
      const idToken = `${signingInput}.${signature.toString("base64url")}`;
      await route.fulfill({ headers: cors, contentType: "application/json", body: JSON.stringify({ access_token: "mock-access-token", id_token: idToken, token_type: "Bearer" }) });
    } else {
      await route.fulfill({ status: 404, headers: cors, body: "not found" });
    }
  });
  await page.goto(origin);
  await page.getByRole("heading", { name: "Decide what works before it reaches production." }).waitFor();
  await page.getByText("Sign-in does not authorize held-out data access or production deployment.", { exact: false }).waitFor();
  await page.getByRole("button", { name: "Sign in" }).click();
  await page.getByRole("button", { name: "Sign out" }).waitFor({ timeout: 15_000 });
  await page.getByLabel("Trial feedback permissions").getByText(/requires aetherstack:trial:decision-owner; outcome review: requires aetherstack:trial:outcome-reviewer/).waitFor();
  const retainedHistoryReview = page.locator('section[aria-label="Provider review evidence bundle"]');
  await retainedHistoryReview.getByText("Verify retained history checkpoint", { exact: true }).click();
  assert.equal(await retainedHistoryReview.getByText(/This action requires the aetherstack:trial:provider-review-package-reviewer OIDC role/).count(), 0,
    "the OIDC session's provider-review permission should reach the retention review control");
  const readinessEvidence = page.locator('section[aria-label="Readiness evidence reference register"]');
  await readinessEvidence.waitFor();
  await readinessEvidence.getByText("References are tenant-scoped append-only citations.").waitFor();
  assert.match(await readinessEvidence.innerText(), /Data rights and access authorization/, `${await readinessEvidence.innerText()}\nRequests: ${JSON.stringify(protectedRequests)}\nMissing mocks: ${JSON.stringify(missingApiMocks)}`);
  await readinessEvidence.getByRole("table", { name: "Readiness evidence reference coverage by field and owner" }).waitFor();
  assert.match(await readinessEvidence.innerText(), /Coordinator coverage[\s\S]*0\/\d+ open owner actions have citations/);
  const acknowledgementSection = readinessEvidence.getByRole("region", { name: "Coordinator handoff acknowledgement" });
  await acknowledgementSection.getByText("Acknowledge reviewed handoff", { exact: true }).click();
  const appendCoordinatorAcknowledgement = acknowledgementSection.getByRole("button", { name: "Record coordinator review" });
  assert.equal(await appendCoordinatorAcknowledgement.isDisabled(), true,
    "coordinator acknowledgement must stay disabled until the exact downloaded packet is available");
  const handoffDownload = page.waitForEvent("download");
  await readinessEvidence.getByRole("button", { name: "Export coordinator handoff (JSON)" }).click();
  assert.equal((await handoffDownload).suggestedFilename(), "aetherstack-trial-readiness-handoff-v1.json");
  await acknowledgementSection.getByText(/Downloaded review snapshot:/).waitFor();
  const stewardAction = readinessEvidence.locator('article[aria-label="Data Steward: Data rights and access authorization"]');
  await stewardAction.getByText("Attach evidence reference as Data Steward", { exact: true }).click();
  await stewardAction.getByLabel("Evidence reference").fill("synthetic/review-pointer.json");
  await stewardAction.getByLabel("Evidence SHA-256").fill("d".repeat(64));
  await stewardAction.getByLabel("Why this reference supports the field").fill("Synthetic OIDC mechanics fixture; referenced bytes remain unavailable.");
  const appendReadinessReference = stewardAction.getByRole("button", { name: "Append reference" });
  await appendReadinessReference.click();
  await page.waitForFunction(() => [...document.querySelectorAll("button")].some((button) =>
    button.disabled && button.textContent?.includes("Appending reference")));
  await readinessEvidence.getByText(/Data Steward reference appended for Data rights and access authorization/).waitFor();
  assert.equal(submittedReadinessReferences.length, 1);
  assert.equal(submittedReadinessReferences[0].owner, "Data Steward");
  assert.equal(submittedReadinessReferences[0].source_bytes_verified, true);
  assert.equal(submittedReadinessReferences[0].data_rights_verified, false);
  await readinessEvidence.getByRole("button", { name: "Recheck cited sources" }).click();
  await readinessEvidence.getByText(/Current cited-source checks refreshed/).waitFor();
  await stewardAction.getByText("verified", { exact: true }).waitFor();
  await acknowledgementSection.getByLabel("Review note").fill("Synthetic coordinator reviewed the downloaded handoff.");
  mockHandoffDigest = "f".repeat(64);
  await appendCoordinatorAcknowledgement.click();
  await readinessEvidence.getByText(/handoff changed after the downloaded review/, { exact: false }).waitFor();
  assert.equal(submittedHandoffAcknowledgements.length, 0, "stale downloaded handoff must not be recorded");
  assert.equal(await appendCoordinatorAcknowledgement.isDisabled(), true, "stale packet must require a fresh export before retry");
  const refreshedHandoffDownload = page.waitForEvent("download");
  await readinessEvidence.getByRole("button", { name: "Export coordinator handoff (JSON)" }).click();
  assert.equal((await refreshedHandoffDownload).suggestedFilename(), "aetherstack-trial-readiness-handoff-v1.json");
  await acknowledgementSection.getByText(/Downloaded review snapshot:/).waitFor();
  denyNextHandoffAcknowledgement = true;
  await appendCoordinatorAcknowledgement.click();
  await readinessEvidence.getByText(/Trial Coordinator role is missing/, { exact: false }).waitFor();
  assert.equal(submittedHandoffAcknowledgements.length, 0, "403 coordinator denial must not append an acknowledgement");
  await appendCoordinatorAcknowledgement.click();
  await page.waitForFunction(() => [...document.querySelectorAll("button")].some((button) =>
    button.disabled && button.textContent?.includes("Recording coordinator review")));
  await readinessEvidence.getByText(/Review acknowledgement recorded for the current handoff digest/).waitFor();
  await acknowledgementSection.getByText(/Latest review: current handoff/).waitFor();
  assert.equal(submittedHandoffAcknowledgements[0].handoff_sha256, mockHandoffDigest);
  await readinessEvidence.getByRole("button", { name: "Recheck cited sources" }).click();
  await readinessEvidence.getByText(/Current cited-source checks refreshed/).waitFor();
  const changesSinceReview = readinessEvidence.getByRole("region", { name: "Changes since coordinator review" });
  await changesSinceReview.getByText(/changes since the latest coordinator review/).waitFor();
  await changesSinceReview.getByText("latest_source_check_changed", { exact: true }).waitFor();
  await acknowledgementSection.getByText(/Latest review: stale/).waitFor();
  const changePacketDownload = page.waitForEvent("download");
  await changesSinceReview.getByRole("button", { name: "Download digest-pinned change packet (JSON)" }).click();
  assert.equal((await changePacketDownload).suggestedFilename(), "aetherstack-trial-readiness-change-packet-v1.json");
  assert.ok(protectedRequests.some((request) => request.path === "trial/readiness/evidence-references" && request.method === "POST" && request.authorization === "Bearer mock-access-token"), "readiness reference omitted bearer authentication");
  assert.ok(protectedRequests.some((request) => request.path === "trial/readiness/handoff/acknowledgements" && request.method === "POST" && request.authorization === "Bearer mock-access-token"), "coordinator acknowledgement omitted bearer authentication");
  assert.ok(protectedRequests.some((request) => request.path === "trial/readiness/handoff/change-packet" && request.method === "GET" && request.authorization === "Bearer mock-access-token"), "change packet omitted bearer authentication");
  const trialReview = page.locator('section[aria-label="Trial rights and custody review register"]');
  const dataRightsReview = trialReview.locator('article[aria-label="Trial data rights and access authorization"]');
  await dataRightsReview.getByLabel("Status for data_rights").selectOption("satisfied");
  assert.equal(await dataRightsReview.getByLabel("Approval reference").evaluate((input) => input.required), true);
  assert.equal(await dataRightsReview.getByLabel("Approval SHA-256").evaluate((input) => input.required), true);
  await dataRightsReview.getByLabel("Review rationale").fill("Reviewed synthetic source permissions.");
  await dataRightsReview.getByLabel("Environment / trial scope").fill("synthetic trial source set and permitted internal use");
  await dataRightsReview.getByLabel("Frozen protocol SHA-256").fill("a".repeat(64));
  await dataRightsReview.getByLabel("Review expiry (ISO 8601 with timezone)").fill("2099-12-31T23:59:59Z");
  await dataRightsReview.getByLabel("Approval reference").fill("approval:trial-rights-smoke");
  await dataRightsReview.getByLabel("Approval SHA-256").fill(createHash("sha256").update("synthetic trial approval").digest("hex"));
  const appendTrialReview = dataRightsReview.getByRole("button", { name: "Append trial review" });
  await appendTrialReview.click();
  await page.waitForFunction(() => [...document.querySelectorAll("button")].some((button) =>
    button.disabled && button.textContent?.includes("Recording trial review")));
  await trialReview.getByText(/Trial data rights and access authorization review was appended/).waitFor();
  assert.equal(trialReviewStatus, "satisfied");
  assert.equal(submittedTrialReviewAttestation.protocol_sha256, "a".repeat(64));
  assert.ok(protectedRequests.some((request) => request.path === "trial/reviews/data_rights" && request.method === "POST" && request.authorization === "Bearer mock-access-token"), "trial review omitted bearer authentication");
  await dataRightsReview.getByLabel("Review rationale").fill("Past-expiry preflight case.");
  await dataRightsReview.getByLabel("Environment / trial scope").fill("synthetic trial source set");
  await dataRightsReview.getByLabel("Frozen protocol SHA-256").fill("a".repeat(64));
  await dataRightsReview.getByLabel("Review expiry (ISO 8601 with timezone)").fill("2000-01-01T00:00:00Z");
  await dataRightsReview.getByLabel("Approval reference").fill("approval:expired-trial-review");
  await dataRightsReview.getByLabel("Approval SHA-256").fill(createHash("sha256").update("expired trial approval").digest("hex"));
  await dataRightsReview.getByRole("button", { name: "Append trial review" }).click();
  await trialReview.getByRole("status").getByText("Active review expiry must be in the future.", { exact: true }).waitFor();
  assert.equal(protectedRequests.filter((request) => request.path === "trial/reviews/data_rights" && request.method === "POST").length, 1,
    "past active trial review expiry must be rejected before the protected API request");
  await dataRightsReview.getByLabel("Status for data_rights").selectOption("open");
  await dataRightsReview.getByLabel("Review rationale").fill("Reopened review; partial evidence must remain local.");
  await dataRightsReview.getByLabel("Approval reference").fill("approval:incomplete-trial-review");
  await dataRightsReview.getByLabel("Approval SHA-256").fill("");
  await dataRightsReview.getByRole("button", { name: "Append trial review" }).click();
  await trialReview.getByRole("status").getByText("Provide both approval reference and SHA-256, or leave both empty.", { exact: true }).waitFor();
  assert.equal(protectedRequests.filter((request) => request.path === "trial/reviews/data_rights" && request.method === "POST").length, 1,
    "incomplete trial review evidence pair must be rejected before the protected API request");
  await dataRightsReview.getByLabel("Approval reference").fill("");
  await dataRightsReview.getByLabel("Review expiry (ISO 8601 with timezone)").fill("2030-12-31T23:59:59");
  await dataRightsReview.getByRole("button", { name: "Append trial review" }).click();
  await trialReview.getByRole("status").getByText(/explicit timezone/, { exact: false }).waitFor();
  assert.equal(protectedRequests.filter((request) => request.path === "trial/reviews/data_rights" && request.method === "POST").length, 1,
    "timezone-free trial review expiry must be rejected before the protected API request");
  const gateReview = page.locator('section[aria-label="Production gate review register"]');
  const identityGate = gateReview.locator('article[aria-label="Production identity and role mapping"]');
  await identityGate.getByLabel("Status for identity").selectOption("satisfied");
  assert.equal(await identityGate.getByLabel("Evidence reference").evaluate((input) => input.required), true);
  assert.equal(await identityGate.getByLabel("Evidence SHA-256").evaluate((input) => input.required), true);
  await identityGate.getByLabel("Status for identity").selectOption("open");
  await identityGate.getByLabel("Review rationale").fill("Reopened review; incomplete optional evidence must remain local.");
  await identityGate.getByLabel("Evidence reference").fill("approval:incomplete-smoke");
  await identityGate.getByRole("button", { name: "Append operator review" }).click();
  await gateReview.getByRole("status").getByText("Provide both evidence reference and SHA-256, or leave both empty.", { exact: true }).waitFor();
  assert.equal(protectedRequests.filter((request) => request.path === "production-gates/identity" && request.method === "POST").length, 0,
    "incomplete evidence pair must be rejected before the protected API request");
  await identityGate.getByLabel("Evidence reference").fill("");
  await identityGate.getByLabel("Review expiry (ISO 8601 with timezone)").fill("2030-12-31T23:59:59");
  await identityGate.getByRole("button", { name: "Append operator review" }).click();
  await gateReview.getByRole("status").getByText(/explicit timezone/, { exact: false }).waitFor();
  assert.equal(protectedRequests.filter((request) => request.path === "production-gates/identity" && request.method === "POST").length, 0,
    "timezone-free production review expiry must be rejected before the protected API request");
  await identityGate.getByLabel("Status for identity").selectOption("satisfied");
  await identityGate.getByLabel("Review rationale").fill("Reviewed the mocked provider role mapping.");
  await identityGate.getByLabel("Environment / configuration scope").fill("synthetic staging OIDC configuration");
  await identityGate.getByLabel("Review expiry (ISO 8601 with timezone)").fill("2099-12-31T23:59:59Z");
  await identityGate.getByLabel("Evidence reference").fill("approval:oidc-smoke");
  await identityGate.getByLabel("Evidence SHA-256").fill(createHash("sha256").update("mock approval").digest("hex"));
  const appendProductionReview = identityGate.getByRole("button", { name: "Append operator review" });
  await appendProductionReview.click();
  await page.waitForFunction(() => [...document.querySelectorAll("button")].some((button) =>
    button.disabled && button.textContent?.includes("Recording review")));
  await gateReview.getByText("Production identity and role mapping review was appended to the tenant audit history.").waitFor();
  await gateReview.getByText(/Production access granted: no\./).waitFor();
  assert.equal(productionGateStatus, "satisfied");
  assert.equal(submittedGateAttestation.evidence_reference, "approval:oidc-smoke");
  assert.ok(protectedRequests.some((request) => request.path === "production-gates/identity" && request.method === "POST" && request.authorization === "Bearer mock-access-token"), "production gate review omitted bearer authentication");
  for (const [title, requiredRole] of [
    ["Tenant, worker, and network isolation", "aetherstack:gate:isolation"],
    ["Protected audit retention", "aetherstack:gate:audit"],
    ["Deployment, monitoring, and rollback", "aetherstack:gate:deployment"],
    ["Encrypted backup and tested recovery", "aetherstack:gate:recovery"],
  ]) {
    const gate = gateReview.locator(`article[aria-label="${title}"]`);
    await gate.getByText(requiredRole, { exact: true }).waitFor();
    assert.equal(await gate.getByRole("button", { name: "Append operator review" }).count(), 0,
      `${title} review form was exposed without ${requiredRole}`);
  }
  const originMappings = page.locator('section[aria-label="Evidence origin and rights mapping"]');
  await originMappings.getByLabel("Source reference").fill("synthetic/source.json");
  await originMappings.getByLabel("Source SHA-256").fill("f".repeat(64));
  await originMappings.getByLabel("Attested origin").selectOption("synthetic");
  await originMappings.getByLabel("Rights scope conclusion").selectOption("restricted");
  await originMappings.getByLabel("Exact review scope").fill("synthetic OIDC mechanics fixture only");
  await originMappings.getByLabel("Frozen protocol SHA-256").fill("a".repeat(64));
  await originMappings.getByLabel("Attestation expiry").fill("2099-12-31T23:59");
  await originMappings.getByLabel("Approval evidence reference").fill("synthetic/approval.json");
  await originMappings.getByLabel("Approval evidence SHA-256").fill("b".repeat(64));
  await originMappings.getByLabel("Rationale").fill("Synthetic UI mechanics only; no source bytes or rights are verified.");
  const appendOriginMapping = originMappings.getByRole("button", { name: "Append origin and rights mapping" });
  await appendOriginMapping.click();
  await page.waitForFunction(() => [...document.querySelectorAll("button")].some((button) =>
    button.disabled && button.textContent?.includes("Recording origin mapping")));
  await originMappings.getByText(/Origin and rights-scope statement appended/).waitFor();
  assert.equal(submittedEvidenceOriginMappings.length, 1);
  assert.equal(submittedEvidenceOriginMappings[0].source_bytes_verified, false);
  const revokeOriginMapping = originMappings.getByRole("button", { name: "Revoke this source mapping" });
  await revokeOriginMapping.waitFor();
  await originMappings.getByLabel("Revocation rationale").fill("Synthetic test revocation; no real source permission claim.");
  await revokeOriginMapping.click();
  await page.waitForFunction(() => [...document.querySelectorAll("button")].some((button) =>
    button.disabled && button.textContent?.includes("Recording revocation")));
  await originMappings.getByText(/Revocation appended/).waitFor();
  assert.equal(submittedEvidenceOriginMappings.length, 1);
  assert.equal(submittedEvidenceOriginMappings[0].recorded_status, "revoked");
  assert.ok(protectedRequests.filter((request) => request.path === "trial/evidence-origin-mappings" && request.method === "POST")
    .every((request) => request.authorization === "Bearer mock-access-token"));
  const restoreSection = page.locator('section[aria-label="Tenant-scoped restore acceptance"]');
  const restoreUuid = "11111111-2222-4333-8444-555555555555";
  await restoreSection.getByLabel("Restore ID from the recovery change record").fill(restoreUuid);
  await restoreSection.getByRole("button", { name: "Load tenant history" }).click();
  const archiveStage = restoreSection.locator('article[aria-label="Backup archive custody"]');
  await archiveStage.waitFor();
  await archiveStage.getByLabel("Review rationale").fill("   ");
  await archiveStage.getByLabel("Exact scope").fill("isolated-staging-restore");
  await archiveStage.getByLabel("Evidence reference").fill("synthetic/restore-check.json");
  await archiveStage.getByLabel("Evidence SHA-256").fill("C".repeat(64));
  await archiveStage.getByRole("button", { name: "Append recovery statement" }).click();
  await restoreSection.getByText(/Provide non-empty rationale, exact scope, and evidence reference/).waitFor();
  assert.equal(submittedRestoreAcceptances.length, 0);
  await archiveStage.getByLabel("Review rationale").fill("Synthetic UI lock test; no real backup custody or production access verified.");
  const appendRestoreBtn = archiveStage.getByRole("button", { name: "Append recovery statement" });
  await appendRestoreBtn.click();
  await page.waitForFunction(() => [...document.querySelectorAll("button")].some((button) =>
    button.disabled && button.textContent?.includes("Appending statement")));
  await restoreSection.getByText(/Recovery statement appended to the tenant audit history/).waitFor();
  assert.equal(submittedRestoreAcceptances.length, 1);
  assert.equal(submittedRestoreAcceptances[0].evidence_sha256, "c".repeat(64));
  assert.ok(protectedRequests.filter((request) => request.path === `restore-acceptances/${restoreUuid}/archive_custody` && request.method === "POST")
    .every((request) => request.authorization === "Bearer mock-access-token"));
  const firstTenantScope = createHash("sha256").update("aetherstack-draft-v1\0mock-tenant-1\0mock-operator").digest("hex");
  const workloadInput = page.getByLabel("Workload / cohort");
  await workloadInput.fill("tenant-one-private-draft");
  await page.waitForFunction((key) => localStorage.getItem(key)?.includes("tenant-one-private-draft"), `aetherstack-matched-policy-decision-v1:${firstTenantScope}`);
  const controlPlane = page.locator('section[aria-label="Five-plane control plane and policy advisor"]');
  await controlPlane.getByRole("button").first().click();
  await controlPlane.getByText("Ingest raw Prometheus / OpenMetrics payload").click();
  await controlPlane.getByRole("button", { name: "Ingest & Evaluate Prometheus" }).click();
  await page.getByRole("button", { name: "Sign in" }).waitFor({ timeout: 5_000 });
  assert.ok(protectedRequests.length > 0, "authenticated UI made no protected API requests");
  assert.ok(protectedRequests.every((request) => request.authorization === "Bearer mock-access-token"), "a protected API request omitted its bearer token");
  assert.ok(protectedRequests.some((request) => request.path === "control-plane/evaluate" && request.method === "POST"), "control-plane evaluation did not use the authenticated API client");
  assert.ok(protectedRequests.some((request) => request.path === "control-plane/ingest/prometheus" && request.method === "POST"), "Prometheus ingestion did not use the authenticated API client");
  assert.equal(new URL(page.url()).search, "", "OIDC callback parameters remained in the browser URL");
  const exchangeCount = tokenExchanges;

  const rotatedKeyPair = generateKeyPairSync("rsa", { modulusLength: 2048 });
  activeSigningKey = {
    privateKey: rotatedKeyPair.privateKey,
    jwk: { ...rotatedKeyPair.publicKey.export({ format: "jwk" }), kid: "rotated-key", alg: "RS256", use: "sig" },
  };
  await page.getByRole("button", { name: "Sign in" }).click();
  await page.getByRole("button", { name: "Sign out" }).waitFor({ timeout: 15_000 });
  assert.equal(tokenExchanges, exchangeCount + 1, "the browser did not complete sign-in after key rotation");
  const secondTenantScope = createHash("sha256").update("aetherstack-draft-v1\0mock-tenant-2\0mock-operator").digest("hex");
  assert.notEqual(firstTenantScope, secondTenantScope);
  assert.equal(await page.getByLabel("Workload / cohort").inputValue(), "", "a second tenant loaded another tenant's browser draft");
  assert.equal(await page.evaluate((key) => localStorage.getItem(key)?.includes("tenant-one-private-draft") ?? false, `aetherstack-matched-policy-decision-v1:${firstTenantScope}`), true, "the first tenant's draft was not retained in its own storage scope");
  await page.locator('section[aria-label="Readiness evidence reference register"]').getByText("No evidence reference submitted.").waitFor();
  const rotatedRequestCount = protectedRequests.length;
  assert.ok(rotatedRequestCount > 0, "the rotated signing key did not authorize protected API requests");

  await page.getByRole("button", { name: "Sign out" }).click();
  signNextIdTokenWithRetiredKey = true;
  await page.getByRole("button", { name: "Sign in" }).click();
  await page.getByRole("heading", { name: "Sign-in could not be completed" }).waitFor();
  assert.equal(tokenExchanges, exchangeCount + 2);
  assert.equal(protectedRequests.length, rotatedRequestCount, "a retired signing key reached protected APIs");

  await page.goto(origin);
  await page.getByRole("button", { name: "Sign in" }).waitFor();
  setNextIdTokenNotBeforeInFuture = true;
  await page.getByRole("button", { name: "Sign in" }).click();
  await page.getByRole("heading", { name: "Sign-in could not be completed" }).waitFor();
  assert.equal(tokenExchanges, exchangeCount + 3);
  assert.equal(protectedRequests.length, rotatedRequestCount, "an ID token that is not yet valid reached protected APIs");

  await page.goto(origin);
  await page.getByRole("button", { name: "Sign in" }).waitFor();
  tamperNextState = true;
  await page.getByRole("button", { name: "Sign in" }).click();
  await page.getByRole("heading", { name: "Sign-in could not be completed" }).waitFor();
  assert.equal(new URL(page.url()).search, "", "failed OIDC state validation left callback parameters in the URL");
  assert.equal(tokenExchanges, exchangeCount + 3, "the client exchanged a code after a state mismatch");
  assert.equal(protectedRequests.length, rotatedRequestCount, "state mismatch reached protected APIs");

  await page.goto(origin);
  await page.getByRole("button", { name: "Sign in" }).waitFor();
  tamperNextSignature = true;
  await page.getByRole("button", { name: "Sign in" }).click();
  await page.getByRole("heading", { name: "Sign-in could not be completed" }).waitFor();
  assert.equal(tokenExchanges, exchangeCount + 4);
  assert.equal(protectedRequests.length, rotatedRequestCount, "an invalid ID-token signature reached protected APIs");
  console.log(`Mock OIDC passed: ${rotatedRequestCount} protected requests authenticated after key rotation; retired-key, future-nbf, state and signature attacks rejected.`);
} finally {
  await browser?.close();
  vite.kill("SIGTERM");
}
