"""Recompute the public policy decision from independent matched-batch ledgers."""
import importlib.util
import json
from pathlib import Path


def test_heldout_public_decision():
    root=Path(__file__).resolve().parents[1]/"public/static-data/experiments/contended-repair"
    spec=importlib.util.spec_from_file_location("heldout_score",root/"score.py")
    scorer=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(scorer)
    # Preserve the published scorer's filename ordering to replay the seeded resamples.
    books=[json.loads(p.read_text()) for p in sorted(root.glob("block-*.json"))]
    assert scorer.score(books)==json.loads((root/"score.json").read_text())
    for b in books:
        for arm in b["arms"]:
            for task in arm["tasks"]:
                assert task["on_time"]==(task["latency_s"]<=180)
                for attempt,call in zip(task["attempts"],task["calls"]):
                    assert attempt["timings"]["cache_n"]==call["reused"]
                    assert attempt["timings"]["prompt_n"]==call["prefilled"]
                    assert call["arrival_s"]<=call["dispatch_s"]<=call["finish_s"]<=task["latency_s"]
