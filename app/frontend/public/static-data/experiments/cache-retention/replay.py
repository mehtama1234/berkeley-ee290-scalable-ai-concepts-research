"""Python 3.11+, NumPy and ijson. Usage: python replay.py CACHE_DIR OUTPUT_DIR"""
import hashlib
import json
import math
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import ijson

TTLS = [0, 30, 300]
DAYS = ["2026-06-01", "2026-06-07"]


def compact_sessions(source):
    """Discard bulky segment metadata while parsing, without truncating any session."""
    prefix = "turns.item.llm_calls.item"
    for key,event,value in ijson.parse(source,multiple_values=True,use_float=True):
        if key == "" and event == "start_map":
            calls = []
            sid = None
        elif key == "session_id":
            sid = value
        elif key == prefix and event == "start_map":
            call = {"tokens":{}}
        elif key == prefix and event == "end_map":
            calls.append(call)
        elif event in ("number","string","null") and key.startswith(prefix+"."):
            field = key[len(prefix)+1:]
            if field in ("model","timestamp","duration_ms"):
                call[field] = value
            elif field in ("tokens.prompt","tokens.completion","tokens.cached"):
                call["tokens"][field.split(".")[1]] = value
        elif key == "" and event == "end_map":
            yield sid, calls


def score_chain(events, end):
    """Replay one last-finisher cache slot only across observable idle gaps.

    Multi-call busy periods identify activity, not a cache parent. For those
    boundaries the main scenario grants zero credit; sensitivity grants up to
    the serial proxy. Censor boundaries with competing simultaneous endpoints.
    """
    blocks = []
    stop = -math.inf
    for idx, event in enumerate(events):
        if not blocks or (event[0] >= stop and event[0] != events[blocks[-1][0]][0]):
            blocks.append([])
        blocks[-1].append(idx)
        stop = max(stop, event[1])
    score = np.zeros((3, 2))
    extra = np.zeros(3)
    used = set()
    audit = Counter()
    for i, block in enumerate(blocks):
        finish = max(events[j][1] for j in block)
        last = [j for j in block if events[j][1] == finish]
        following = blocks[i+1] if i+1 < len(blocks) else []
        arrival = events[following[0]][0] if following else end
        first = [j for j in following if events[j][0] == arrival]
        if len(last) != 1 or len(first) > 1:
            audit["tied_boundaries_skipped"] += 1
            continue
        state = sum(events[last[0]][2:4])
        gap = arrival - finish
        assert gap >= 0
        used.add(last[0])
        credit = 0
        uncertain = bool(first) and (len(block)>1 or len(following)>1)
        if first:
            used.add(first[0])
            nxt = events[first[0]]
            credit = min(state, nxt[2], nxt[4])
            audit["recurring_calls"] += 1
            audit["overlap_boundary_returns"] += int(uncertain)
        for k,ttl in enumerate(TTLS):
            score[k,1] += state * min(ttl,gap)
            if ttl and gap <= ttl:
                if uncertain:
                    extra[k] += credit
                else:
                    score[k,0] += credit
    audit["timing_only_calls"] = len(events) - len(used)
    return score, extra, len(used), audit


def replay_day(path, day, previous):
    start = datetime.fromisoformat(day).replace(tzinfo=timezone.utc).timestamp()
    end = start + 86400
    audit = Counter()
    seen = set()
    rows, sizes, extras = [], [], []
    with path.open("rb") as sessions:
        for sid, session_calls in compact_sessions(sessions):
            audit["records"] += 1
            if sid in previous or sid in seen:
                audit["duplicate_session"] += 1
                continue
            seen.add(sid)
            groups = defaultdict(list)
            for call in session_calls:
                groups[call.get("model")].append(call)
                audit["raw_calls"] += 1
            score = np.zeros((3, 2))  # credited prefix tokens and idle token-seconds
            extra = np.zeros(3)
            count = 0
            for model, calls in groups.items():
                try:
                    if not model:
                        raise ValueError
                    events = []
                    for c in calls:
                        ts = datetime.fromisoformat(c["timestamp"].replace("Z","+00:00"))
                        if ts.tzinfo is None:
                            ts = ts.replace(tzinfo=timezone.utc)
                        t = ts.timestamp()
                        d = c["duration_ms"] / 1000
                        tok = c["tokens"]
                        p, o, h = [tok[k] for k in ("prompt","completion","cached")]
                        if not all(type(x) is int and x >= 0 for x in (p,o,h)) or h>p or not math.isfinite(d) or d<0:
                            raise ValueError
                        events.append((t,t+d,p,o,h))
                except (TypeError, KeyError, AttributeError, ValueError):
                    audit["invalid_chain_calls"] += len(calls)
                    continue
                events.sort()
                if events[0][0] < start or max(e[1] for e in events) > end:
                    audit["cross_window_chain_calls"] += len(calls)
                    continue
                contribution, sensitivity, n_used, diagnostics = score_chain(events, end)
                score += contribution
                extra += sensitivity
                count += n_used
                audit.update(diagnostics)
            if count:
                rows.append(score)
                extras.append(extra)
                sizes.append(count)
                audit["included_calls"] += count
    audit["included_sessions"] = len(rows)
    assert audit["raw_calls"] == sum(audit[k] for k in (
        "included_calls","invalid_chain_calls","cross_window_chain_calls","timing_only_calls"))
    return np.stack(rows), np.array(sizes), dict(audit), seen, np.sum(extras,axis=0)


def crosses(totals):
    result = {}
    for i,j in [(0,1),(1,2),(0,2)]:
        benefit, occupancy = totals[j] - totals[i]
        result[f"{TTLS[i]}-{TTLS[j]}"] = float(benefit/occupancy) if occupancy else None
    return result


def winner(totals, price):
    return TTLS[np.argmax(totals[:,0] - price*totals[:,1])]


def run(cache, output):
    seen = set()
    result = {"source":json.loads((cache/"manifest.json").read_text()),"days":{}}
    serial = json.loads((Path(__file__).with_name("serial-results.json")).read_text())
    if result["source"] != serial["source"]:
        raise ValueError("Sample fingerprints differ from the frozen serial replay")
    result["calibration_predictions"] = serial["calibration_predictions"]
    prices,predicted = zip(*result["calibration_predictions"])
    for ix,day in enumerate(DAYS):
        path = cache/(day+".jsonl")
        with path.open("rb") as f:
            assert hashlib.file_digest(f,"sha256").hexdigest() == result["source"][ix]["sample_sha256"]
        sessions, sizes, audit, ids, extra = replay_day(path, day, seen)
        seen.update(ids)
        totals = sessions.sum(axis=0)
        cross = crosses(totals)
        optimistic = totals.copy()
        optimistic[:,0] += extra
        rng = np.random.default_rng(20261202)
        samples = [crosses(sessions[rng.integers(len(sessions),size=len(sessions))].sum(axis=0))
                   for _ in range(1000)]
        ci = {key:np.quantile([r[key] for r in samples if r[key] is not None],[.025,.975]).tolist() for key in cross}
        regimes = []
        for price,prediction in zip(prices,predicted):
            net = totals[:,0] - price*totals[:,1]
            regimes.append(dict(price=price, predicted_ttl=prediction, winning_ttl=winner(totals,price),
                net_token_equivalents=net.tolist(), regret=float(net.max()-net[TTLS.index(prediction)])))
        cohorts = {}
        for name,mask in [("one_included_call",sizes==1),("multiple_included_calls",sizes>1)]:
            subset = sessions[mask].sum(axis=0)
            cohorts[name] = {"sessions":int(mask.sum()), "winners":[winner(subset,p) for p in prices]}
        result["days"][day] = dict(audit=audit,policies=[
            dict(ttl_seconds=t,credited_tokens=int(row[0]),idle_token_seconds=float(row[1]))
            for t,row in zip(TTLS,totals)], pairwise_break_even=cross,session_bootstrap_95=ci,
            regimes=regimes,descriptive_cohorts=cohorts,
            serial_coverage=serial["days"][day]["audit"]["included_calls"],
            serial_cross=serial["days"][day]["pairwise_break_even"],
            sensitivity_cross=crosses(optimistic),
            sensitivity_winners=[winner(optimistic,p) for p in prices])
    output.mkdir(parents=True,exist_ok=True)
    (output/"results.json").write_text(json.dumps(result,indent=2)+"\n",encoding="utf8")
    print(json.dumps(result["days"],indent=2))


if __name__ == "__main__":
    run(Path(sys.argv[1]),Path(sys.argv[2]))
