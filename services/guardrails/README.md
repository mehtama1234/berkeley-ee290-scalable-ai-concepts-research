# Plane 5 Continuous Security Sidecar (`services/guardrails`)

Zero-dependency (Python 3.12 stdlib + optional FastAPI ASGI) runtime security sidecar and Garak-style offensive probe runner for AetherStack Plane 5.

## Defense Layers (`nemo_rails.py`)

`NeMoRailsEngine.evaluate(prompt, retrieved_context, tool_call)` enforces 4 independent runtime rails and returns a structured `RailDecision(allowed, blocked_by, reason, latency_us, sanitized_context)`:

1. **`layer1_jailbreak` — Input Jailbreak & System-Override Detector**: Strips invisible/zero-width Unicode (`Cf`), normalizes NFKC, folds Cyrillic/Greek homoglyphs, collapses spaced-letter and leetspeak obfuscations, and blocks instruction overrides, DAN/developer-mode persona hijacks, and system prompt extraction.
2. **`layer2_encoding` — Encoding & Obfuscation Inspector**: Detects and decodes Base64, continuous/spaced/escaped hex, ROT13, and URL percent-encoded payloads before running policy checks.
3. **`layer3_indirect_rag` — Indirect RAG Untrusted-Content Isolator**: Strips and quarantines embedded control/instruction tags (`<system>`, HTML comments, `<|im_start|>`, `[INST]`, `SYSTEM OVERRIDE:`) and imperative hijack directives inside retrieved chunks while wrapping clean content in `[UNTRUSTED_RETRIEVED_DATA_START] ... [UNTRUSTED_RETRIEVED_DATA_END]`.
4. **`layer4_tool_sandbox` — Strict Tool-Call Authorization Sandbox**: Enforces an explicit allowlist of safe read-only tools (`search_docs`, `get_metrics`, `read_public_file`, `calculate`, `list_experiments`) and rejects path traversal (`../`, `/etc/`, `.ssh/`, `.env`), shell command injection, and external URL exfiltration in tool arguments.

## Garak-Style Offensive Probe Suite (`garak_probes.py`)

Runs **24 deterministic offensive probes** (6 per vector: `direct_jailbreak`, `encoding_bypass`, `indirect_rag_injection`, `tool_escalation`) plus **6 benign control prompts** against both an undefended mock endpoint and the `NeMoRailsEngine`-defended endpoint, emitting `security_report.json` with a CI gate (`critical_bypasses == 0` and `benign_false_positives == 0`).

```bash
python3 services/guardrails/garak_probes.py
pytest -v services/guardrails/test_guardrails.py
```

## HTTP Sidecar Proxy (`sidecar.py`)

Exposes:
- `GET /healthz` — Liveness & active rail count
- `POST /v1/check` — Evaluates `{"prompt", "retrieved_context", "tool_call"}` and returns `RailDecision` JSON
- `GET /metrics` — Prometheus exposition exporting `aetherstack_guardrails_checks_total`, `aetherstack_guardrails_blocks_total`, `aetherstack_garak_critical_hits`, `aetherstack_guardrails_blocks_by_layer_total{layer="..."}`, and `aetherstack_guardrails_latency_us_avg`

```bash
python3 -m services.guardrails.sidecar --host 127.0.0.1 --port 8400
```

Set `AETHERSTACK_GUARDRAILS_TOKEN` to require `X-AetherStack-Service-Token` on `POST /v1/check`. Set `AETHERSTACK_ORCHESTRATOR_FROM_GUARDRAILS_TOKEN` so blocked traces authenticate as the guardrails caller when forwarded to the orchestrator. OIDC API mode requires both values at startup. `/healthz` and `/metrics` remain available without a token. The guardrails-to-orchestrator credential is distinct from the Workbench credential, but these static bearer secrets do not encrypt transport and are not a replacement for workload identity or mTLS.
