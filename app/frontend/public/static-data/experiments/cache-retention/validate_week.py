"""Run from any directory: python validate_week.py CACHE_DIR [--fetch]"""
import argparse
import hashlib
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from statistics import median

ROOT = Path(__file__).resolve().parent
COMMIT = "35735b5650ebf3b1aa8f7c3bde0c15e995d12e5f"
DAYS = [f"2026-06-{d:02d}" for d in range(2, 7)]
PAIRS = ["30-300", "0-30"]


def frozen_inputs():
    # Use normalized source text so Windows checkout line endings are portable.
    files = ["replay.py","fetch_trace.py","serial-results.json","results.json"]
    expected = json.loads((ROOT/"frozen-inputs.json").read_text())
    for name in files:
        digest = hashlib.sha256((ROOT/name).read_text(encoding="utf8").encode()).hexdigest()
        if digest != expected[name]:
            raise ValueError(f"Frozen input changed: {name}")
    return expected


def validate(cache, download):
    frozen = frozen_inputs()
    from replay import compact_sessions, crosses, replay_day, winner, TTLS
    from fetch_trace import fetch
    initial = json.loads((ROOT/"results.json").read_text())
    prices = [p for p,_ in initial["calibration_predictions"]]
    cache.mkdir(parents=True,exist_ok=True)
    original = {m["day"]:m for m in initial["source"]}

    def load_sample(day):
        path = cache/(day+".jsonl")
        record = cache/(day+".manifest.json")
        if download and (not path.exists() or day not in original and not record.exists()):
            meta = fetch(day,cache)
            record.write_text(json.dumps(meta,indent=2))
        meta = original[day] if day in original else json.loads(record.read_text())
        with path.open("rb") as f:
            if hashlib.file_digest(f,"sha256").hexdigest()!=meta["sample_sha256"]:
                raise ValueError(f"Bad sample hash for {day}")
        return meta

    with ThreadPoolExecutor(max_workers=2) as pool:
        manifests = {m["day"]:m for m in pool.map(load_sample,[*original,*DAYS])}
    seen = set()
    for day in original:
        with (cache/(day+".jsonl")).open("rb") as source:
            seen.update(sid for sid,_ in compact_sessions(source))
    days = {}
    for day in DAYS:
        sessions, _, audit, ids, bonus = replay_day(cache/(day+".jsonl"),day,seen)
        seen.update(ids)
        totals = sessions.sum(axis=0)
        upper = totals.copy()
        upper[:,0] += bonus
        def scenario(values):
            switches = crosses(values)
            return dict(winners=[winner(values,p) for p in prices], switches=switches,
                middle_on_frontier=0<switches["30-300"]<switches["0-30"],
                credited_tokens=values[:,0].astype(int).tolist())
        days[day] = dict(audit=audit, idle_token_seconds=totals[:,1].tolist(),
                         main=scenario(totals), maximum_credit=scenario(upper))
        print(day, json.dumps(days[day]),flush=True)
    output = dict(commit=COMMIT,frozen_hashes=frozen,source=[manifests[d] for d in DAYS],
                  prices=prices, ttls=TTLS, days=days, summary={})
    for mode,key in [("main","pairwise_break_even"),("maximum_credit","sensitivity_cross")]:
        counts = [[sum(d[mode]["winners"][i]==ttl for d in days.values()) for ttl in TTLS]
                  for i in range(len(prices))]
        ranges = {}
        for pair in PAIRS:
            values = [d[mode]["switches"][pair] for d in days.values()]
            ref = initial["days"]["2026-06-01"][key][pair]
            ranges[pair] = dict(calibration=ref,minimum=min(values),median=median(values),
                maximum=max(values),min_change=min(values)-ref,max_change=max(values)-ref)
        output["summary"][mode] = dict(win_counts=counts, switch_ranges=ranges)
    (ROOT/"five-day-results.json").write_text(json.dumps(output,indent=2)+"\n",encoding="utf8",newline="\n")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cache",type=Path)
    parser.add_argument("--fetch",action="store_true")
    args=parser.parse_args()
    validate(args.cache,args.fetch)
