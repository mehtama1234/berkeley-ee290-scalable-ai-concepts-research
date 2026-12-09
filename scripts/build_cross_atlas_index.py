#!/usr/bin/env python3
"""Cross-Atlas Fleet Intelligence Aggregator for AetherStack.

Scans all mounted mehtama1234/* repositories under the organization root, indexes
every MML packet (mml/*.json and analysis/why-ladder/*.json) and Zero-GPU lab
verification result (data/exports/lab-verification-results.json), maps each asset
onto the 6 Fundamental Limits and 5 AetherStack Product Planes, and emits:
  - data/exports/cross-atlas-intelligence.json
  - analysis/cross-atlas/FLEET-INTELLIGENCE.md
"""
from __future__ import annotations

import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
ORG_ROOT = ROOT.parent

VALID_LIMITS = {
    "information",
    "waiting_or_movement",
    "feedback_or_delay",
    "sample_support",
    "boundary_constraint",
    "incentive_or_proxy_gap",
}


def classify_plane(repo_name: str, slug: str, limit: str) -> str:
    text = f"{repo_name} {slug}".lower()
    if any(k in text for k in ("guardrail", "safety", "mech", "interp", "harness", "context-eng", "agent", "cs146s", "cs329a", "11768")):
        return "plane-5-verified-harness-security-os"
    if any(k in text for k in ("disagg", "serving", "inference", "kv-cache", "kv-serving", "dynamo", "vllm", "sglang", "65940", "efficient-ai")):
        return "plane-4-disaggregated-serving-plane"
    if any(k in text for k in ("rlvr", "posttraining", "post-training", "rlhf", "cs329h", "rl-first", "reward", "preference")):
        return "plane-3-rollout-posttraining-studio"
    if any(k in text for k in ("parallel", "fsdp", "zero", "pretraining", "pre-training", "scaling", "optimizer", "cs336", "cs149", "65840", "distributed", "financing")):
        return "plane-2-lifecycle-training-fabric"
    if any(k in text for k in ("roofline", "flash", "sonicmoe", "kernel", "tiling", "moe", "latent-kv", "10714", "tpu", "gpu")):
        return "plane-1-silicon-aware-runtime"
    # Fallback by fundamental limit
    if limit == "waiting_or_movement":
        return "plane-1-silicon-aware-runtime"
    if limit == "feedback_or_delay":
        return "plane-3-rollout-posttraining-studio"
    if limit == "incentive_or_proxy_gap":
        return "plane-5-verified-harness-security-os"
    return "foundations-theory-and-physics"


def build_index(org_root: Path = ORG_ROOT) -> dict[str, Any]:
    repos = sorted([p for p in org_root.iterdir() if p.is_dir() and (p / ".git").exists()])
    limit_counts: Counter[str] = Counter()
    plane_counts: Counter[str] = Counter()
    review_counts: Counter[str] = Counter()
    repo_rows = []
    total_mml = 0
    total_labs = 0
    claims_allowed_true = 0

    for repo in repos:
        mml_files = sorted(
            list((repo / "mml").glob("*.json"))
            + list((repo / "analysis" / "why-ladder").glob("*.json"))
        )
        lab_files = sorted(list((repo / "labs").glob("lab*.py")))
        lab_results_path = repo / "data" / "exports" / "lab-verification-results.json"
        verified_labs = 0
        if lab_results_path.is_file():
            try:
                lr = json.loads(lab_results_path.read_text(encoding="utf-8"))
                verified_labs = int(lr.get("lab_count", len(lr.get("labs", []))))
            except Exception:
                verified_labs = 0

        repo_limits: Counter[str] = Counter()
        repo_planes: Counter[str] = Counter()
        for mf in mml_files:
            try:
                pkt = json.loads(mf.read_text(encoding="utf-8"))
            except Exception:
                continue
            lim = (pkt.get("why_ladder") or {}).get("fundamental_limit") or "unspecified"
            if lim not in VALID_LIMITS:
                lim = "unspecified"
            plane = classify_plane(repo.name, mf.stem, lim)
            rev = (pkt.get("revision_data") or {}).get("review_status") or "unknown"
            if (pkt.get("revision_data") or {}).get("claims_allowed") is True:
                claims_allowed_true += 1
            limit_counts[lim] += 1
            plane_counts[plane] += 1
            review_counts[rev] += 1
            repo_limits[lim] += 1
            repo_planes[plane] += 1
            total_mml += 1

        total_labs += len(lab_files)
        primary_plane = repo_planes.most_common(1)[0][0] if repo_planes else classify_plane(repo.name, "", "unspecified")
        repo_rows.append({
            "repo": repo.name,
            "mml_packets": len(mml_files),
            "lab_scripts": len(lab_files),
            "verified_lab_results": verified_labs,
            "primary_plane": primary_plane,
            "top_limit": repo_limits.most_common(1)[0][0] if repo_limits else "none",
        })

    return {
        "generated_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "org_root": str(org_root),
        "totals": {
            "repos_scanned": len(repos),
            "mml_packets": total_mml,
            "lab_scripts": total_labs,
            "claims_allowed_true": claims_allowed_true,
            "draft_awaiting_meaning_review": review_counts.get("draft_awaiting_meaning_review", 0),
        },
        "by_fundamental_limit": dict(limit_counts.most_common()),
        "by_aetherstack_plane": dict(plane_counts.most_common()),
        "by_review_status": dict(review_counts.most_common()),
        "repos": repo_rows,
    }


def render_markdown(payload: dict[str, Any]) -> str:
    t = payload["totals"]
    lines = [
        "# AetherStack Cross-Atlas Fleet Intelligence",
        "",
        f"> **Generated:** `{payload['generated_at']}` | **Repos Scanned:** `{t['repos_scanned']}` | **Validated MML Packets:** `{t['mml_packets']}` | **Zero-GPU Lab Scripts:** `{t['lab_scripts']}` | **Awaiting Human Meaning Review:** `{t['draft_awaiting_meaning_review']}` (`claims_allowed: true` count: `{t['claims_allowed_true']}`)",
        "",
        "## 1. Fleet Distribution Across the 5 AetherStack Product Planes",
        "",
        "| AetherStack Plane | MML Packets | Share |",
        "|---|---:|---:|",
    ]
    denom = max(1, t["mml_packets"])
    for plane, cnt in payload["by_aetherstack_plane"].items():
        lines.append(f"| `{plane}` | {cnt} | {100.0 * cnt / denom:.1f}% |")

    lines += [
        "",
        "## 2. Fleet Distribution Across the 6 Fundamental Limits",
        "",
        "| Fundamental Limit | MML Packets | Share |",
        "|---|---:|---:|",
    ]
    for lim, cnt in payload["by_fundamental_limit"].items():
        lines.append(f"| `{lim}` | {cnt} | {100.0 * cnt / denom:.1f}% |")

    lines += [
        "",
        "## 3. Repository Coverage Matrix (Top & Active Repositories)",
        "",
        "| Repository | MML Packets | Lab Scripts | Verified Lab Results | Primary Plane | Dominant Limit |",
        "|---|---:|---:|---:|---|---|",
    ]
    for r in sorted(payload["repos"], key=lambda x: (-x["lab_scripts"], -x["mml_packets"], x["repo"])):
        lines.append(
            f"| `{r['repo']}` | {r['mml_packets']} | {r['lab_scripts']} | {r['verified_lab_results']} | `{r['primary_plane']}` | `{r['top_limit']}` |"
        )
    return "\n".join(lines) + "\n"


def main() -> int:
    payload = build_index(ORG_ROOT)
    out_json = ROOT / "data" / "exports" / "cross-atlas-intelligence.json"
    out_md = ROOT / "analysis" / "cross-atlas" / "FLEET-INTELLIGENCE.md"
    out_json.parent.mkdir(parents=True, exist_ok=True)
    out_md.parent.mkdir(parents=True, exist_ok=True)
    out_json.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    out_md.write_text(render_markdown(payload), encoding="utf-8")
    print(json.dumps(payload["totals"], indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
