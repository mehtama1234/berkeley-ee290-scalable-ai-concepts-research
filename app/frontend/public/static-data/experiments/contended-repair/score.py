"""Validate the matched trial and score ratios, resampling complete blocks."""
import json
import random
import sys
from pathlib import Path

POLICIES = ("lru", "planner", "evict", "protect30")


def arm_totals(arm):
    rows=arm["tasks"]
    calls=[c for r in rows for c in r["calls"]]
    for task in rows:
        assert task["qualified"] == (task["accepted"] and task["latency_s"]<=180)
        assert task["accepted"] == task["attempts"][-1]["passed"]
        assert len(task["calls"]) == len(task["attempts"]) == (1 if task["attempts"][0]["passed"] else 2)
    return dict(submitted=len(rows),qualified=sum(r["qualified"] for r in rows),
                accepted=sum(r["accepted"] for r in rows),on_time=sum(r["on_time"] for r in rows),
                retries=sum(len(r["attempts"])-1 for r in rows),runner_s=arm["runner_s"],
                server_cpu_s=arm["server_cpu_s"],reused=sum(c["reused"] for c in calls),
                prefilled=sum(c["prefilled"] for c in calls),queue_s=sum(c["dispatch_s"]-c["arrival_s"] for c in calls))


def ratio(totals):
    return totals["runner_s"]/totals["qualified"] if totals["qualified"] else None


def score(blocks):
    assert sorted(b["block"] for b in blocks)==list(range(12))
    assert len({b["run_id"] for b in blocks})==1 and len({b["commit"] for b in blocks})==1
    all_ids=set()
    values=[]
    failed_controls=[]
    for b in blocks:
        ids=set(b["controls"])
        assert len(ids)==4 and not (ids & all_ids)
        all_ids.update(ids)
        assert {a["policy"] for a in b["arms"]}==set(POLICIES) and len(b["arms"])==4
        assert all({t["task"] for t in a["tasks"]}==ids and len(a["tasks"])==4 for a in b["arms"])
        failed_controls.extend(i for i,v in b["controls"].items() if v["original"]["passed"] or not v["reference"]["passed"])
        values.append({a["policy"]:arm_totals(a) for a in b["arms"]})
    assert all_ids=={f"Python/{i}" for i in range(9,57)}
    totals={p:{k:sum(b[p][k] for b in values) for k in values[0][p]} for p in POLICIES}
    for t in totals.values():
        t["runner_s_per_qualified"]=ratio(t)
    rng=random.Random(290)
    draws=[[rng.randrange(12) for _ in range(12)] for _ in range(10000)]
    comparisons={}
    for p in ("evict","protect30"):
        comparisons[p]={}
        for ref in ("lru","planner"):
            effects=[]
            for sample in draws:
                c=sum(values[i][p]["qualified"] for i in sample)
                r=sum(values[i][ref]["qualified"] for i in sample)
                if c and r:
                    effects.append(sum(values[i][p]["runner_s"] for i in sample)*r /
                                   (sum(values[i][ref]["runner_s"] for i in sample)*c)-1)
            effects.sort()
            bounds=[effects[int(q*(len(effects)-1))] for q in (.025,.975)] if effects else None
            a,base=ratio(totals[p]),ratio(totals[ref])
            delta=a/base-1 if a is not None and base else None
            comparisons[p][ref]=dict(fraction_difference=delta,interval=bounds,undefined=10000-len(effects),
                clear=bool(not failed_controls and delta is not None and delta<=-.10 and len(effects)==10000
                    and bounds[1]<0 and totals[p]["qualified"]>=totals[ref]["qualified"]))
    return dict(run_id=blocks[0]["run_id"],commit=blocks[0]["commit"],controls_failed=sorted(failed_controls),
                totals=totals,comparisons=comparisons,
                advance=[p for p,refs in comparisons.items() if all(v["clear"] for v in refs.values())])


if __name__=="__main__":
    root=Path(sys.argv[1])
    blocks=[json.loads(p.read_text()) for p in sorted(root.glob("block-*.json"))]
    Path(sys.argv[2]).write_text(json.dumps(score(blocks),indent=2)+"\n")
