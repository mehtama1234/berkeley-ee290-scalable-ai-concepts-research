"""Tests verifying the Cross-Atlas Fleet Intelligence export invariants."""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]


def test_cross_atlas_export_conservation_and_integrity() -> None:
    path = ROOT / "data" / "exports" / "cross-atlas-intelligence.json"
    assert path.is_file(), "cross-atlas-intelligence.json must exist"
    data = json.loads(path.read_text(encoding="utf-8"))
    totals = data["totals"]
    assert totals["repos_scanned"] >= 1
    assert totals["mml_packets"] >= 8
    assert totals["lab_scripts"] >= 9
    assert sum(data["by_fundamental_limit"].values()) == totals["mml_packets"]
    assert sum(data["by_aetherstack_plane"].values()) == totals["mml_packets"]
    assert sum(data["by_review_status"].values()) == totals["mml_packets"]
    # Verify berkeley-ee290-scalable-ai-concepts-research is present with 8 MML & 9 labs
    by_name = {r["repo"]: r for r in data["repos"]}
    assert "berkeley-ee290-scalable-ai-concepts-research" in by_name
    me = by_name["berkeley-ee290-scalable-ai-concepts-research"]
    assert me["mml_packets"] == 8
    assert me["lab_scripts"] == 9
    assert (ROOT / "analysis" / "cross-atlas" / "FLEET-INTELLIGENCE.md").is_file()
