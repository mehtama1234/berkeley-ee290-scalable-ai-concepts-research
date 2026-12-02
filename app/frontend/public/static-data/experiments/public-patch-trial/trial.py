"""Run a matched public-benchmark pilot against the loopback llama.cpp server.

python trial.py QUIXBUGS_DIR SERVER_PID OUTPUT_JSON ; Linux process counters.
"""
import argparse
import concurrent.futures
import difflib
import json
import os
import platform
import resource
import subprocess
import sys
import threading
import time
from collections import Counter
from pathlib import Path
from urllib.request import Request, urlopen

POLICIES = ["native", "evict", "30s", "300s"]
TTL = {"evict": 0, "30s": 30, "300s": 300}
SUITE = "4257f44b0ff1181dedaedee6a447e133219fcebf"
PAIRS = [("bitcount","gcd"), ("is_valid_parenthesization","find_first_in_sorted")]
# A generic local mutation family for each identified statement. All generated
# lines must match the grammar and allowlist before any candidate is executed.
EDITS = {
    "bitcount": ("n ^= n - 1", [f"n {op}= n {sign} 1" for op in "&^|" for sign in "+-"]),
    "gcd": ("return gcd(a % b, b)", [f"return gcd({x}, {y})" for x in ["a","b","a % b"] for y in ["a","b","a % b"]]),
    "is_valid_parenthesization": ("return True", ["return True","return False"] + [f"return depth {op} 0" for op in ["==","!=",">","<",">=","<="]]),
    "find_first_in_sorted": ("while lo <= hi:", [f"while lo {op} hi:" for op in ["<","<=",">",">=","!=","=="]]),
}


def api(path, body):
    req = Request("http://127.0.0.1:8391"+path, data=json.dumps(body).encode(),
                  headers={"Content-Type":"application/json"})
    with urlopen(req, timeout=120) as res:
        return json.load(res)


def erase(slot):
    return api(f"/slots/{slot}?action=erase", {})["n_erased"]


def call(prompt, policy, slot, start, grammar=None):
    options = dict(prompt=prompt, n_predict=32 if grammar else 12, temperature=0,
                   seed=290, cache_prompt=True, stream=False)
    if policy != "native":
        options["id_slot"] = slot
    if grammar:
        options["grammar"] = grammar
    begin = time.monotonic()
    result = api("/completion",options)
    timing = result["timings"]
    return dict(start_s=begin-start, finish_s=time.monotonic()-start,
                slot=result["id_slot"], reused=timing["cache_n"], prefilled=timing["prompt_n"],
                prefill_ms=timing["prompt_ms"], generated=timing["predicted_n"],
                output=result["content"])


CHECK = """
import json,sys
data=json.load(sys.stdin)
scope={}
exec(compile(data['source'],'candidate.py','exec'),scope)
count=0
for args,expected in data['cases']:
    try: value=scope[data['task']](*args)
    except (Exception,RecursionError) as e:
        print(json.dumps([False,count,type(e).__name__]));break
    if value!=expected:
        print(json.dumps([False,count,'wrong result']));break
    count+=1
else: print(json.dumps([True,count,'pass']))
"""


def run_tests(task, source, cases):
    try:
        proc = subprocess.run([sys.executable,"-I","-c",CHECK],input=json.dumps(
            dict(task=task,source=source,cases=cases)),capture_output=True,text=True,timeout=2)
    except subprocess.TimeoutExpired:
        return False, None, "test timeout"
    if proc.returncode:
        raise RuntimeError(proc.stderr[-500:])
    return json.loads(proc.stdout)


def solve(suite, task, policy, slot, wait, start):
    source = (suite/"python_programs"/(task+".py")).read_text()
    cases = [json.loads(s) for s in (suite/"json_testcases"/(task+".json")).read_text().splitlines() if s.strip()]
    original, choices = EDITS[task]
    assert source.count(original)==1 and cases
    grammar = "root ::= " + " | ".join(json.dumps(x) for x in choices)
    prompt = ("<|im_start|>system\nYou repair Python algorithms. Read the specification and "
              "identify the invariant violated by the marked statement.<|im_end|>\n"
              "<|im_start|>user\n"+source+"\nFault location: "+original+
              "\nBriefly diagnose this bug.<|im_end|>\n<|im_start|>assistant\n")
    diagnosis = call(prompt,policy,slot,start)
    calls = [diagnosis]
    erasures, attempts = [], []

    def idle(delay):
        # Eager expiry while the task is idle, even when no replacement request arrives.
        nonlocal erasures
        expiry = TTL.get(policy)
        since = start + calls[-1]["finish_s"]
        resume = time.monotonic()+delay
        if expiry is not None and resume >= since+expiry:
            time.sleep(max(0,since+expiry-time.monotonic()))
            erasures.append(dict(at_s=time.monotonic()-start,tokens=erase(slot)))
        time.sleep(max(0,resume-time.monotonic()))

    idle(wait)
    prompt += diagnosis["output"]+"<|im_end|>\n<|im_start|>user\nWrite only the corrected replacement statement.<|im_end|>\n<|im_start|>assistant\n"
    passed = False
    for attempt in range(2):
        reply = call(prompt,policy,slot,start,grammar)
        calls.append(reply)
        edit = reply["output"].strip()
        if edit in choices:
            candidate=source.replace(original,edit)
            ok,note_count,note=run_tests(task,candidate,cases)
            passed=bool(ok and edit!=original)
            patch="".join(difflib.unified_diff(source.splitlines(True),candidate.splitlines(True),
                                               fromfile=task+".py",tofile=task+".py",n=1))
        else:
            passed,note_count,note,patch=False,0,"invalid or truncated edit",""
        attempts.append(dict(attempt=attempt+1,edit=edit,diff=patch,passed=passed,
                             passed_cases_before_stop=note_count,cases=len(cases),feedback=note))
        if passed or attempt==1:
            break
        idle(0)
        prompt += edit+"<|im_end|>\n<|im_start|>user\nThe proposed change failed ("+note+"). Try another corrected statement.<|im_end|>\n<|im_start|>assistant\n"
    elapsed=time.monotonic()-start
    return dict(task=task,policy=policy,slot=slot,scheduled_idle_s=wait,latency_s=elapsed,
                accepted=passed,on_time=elapsed<=60,qualified=passed and elapsed<=60,
                erasures=erasures,calls=calls,attempts=attempts)


def counters(pid):
    # /proc stat starts with pid and a parenthesized process name.
    fields=Path(f"/proc/{pid}/stat").read_text().rsplit(")",1)[1].split()
    server=(int(fields[11])+int(fields[12]))/os.sysconf("SC_CLK_TCK")
    driver=time.process_time()
    kids=resource.getrusage(resource.RUSAGE_CHILDREN)
    return server,driver,kids.ru_utime+kids.ru_stime


def main(suite,pid,destination):
    revision=subprocess.check_output(["git","-C",str(suite),"rev-parse","HEAD"],text=True).strip()
    assert revision==SUITE
    blocks=[]
    for rep in range(2):
        for pair_id,pair in enumerate(PAIRS):
            order=POLICIES if rep==0 else list(reversed(POLICIES))
            # Offset the second task pair to avoid always testing one policy first.
            order=order[pair_id*2:]+order[:pair_id*2]
            for policy in order:
                for slot in range(2):
                    erase(slot)
                before=counters(pid)
                start=time.monotonic()
                with concurrent.futures.ThreadPoolExecutor(2) as pool:
                    futures=[pool.submit(solve,suite,task,policy,(i+rep)%2,
                                         (2,35)[(i+rep)%2],start) for i,task in enumerate(pair)]
                    rows=[f.result() for f in futures]
                wall=time.monotonic()-start
                cpu=[b-a for a,b in zip(before,counters(pid))]
                blocks.append(dict(policy=policy,pair=pair_id,repetition=rep,runner_s=wall,
                    server_cpu_s=cpu[0],driver_cpu_s=cpu[1],test_cpu_s=cpu[2],cpu_s=sum(cpu),tasks=rows))
                print(policy,pair_id,rep,[r["qualified"] for r in rows],round(wall,2),flush=True)
    summary={}
    for policy in POLICIES:
        own=[b for b in blocks if b["policy"]==policy]
        tasks=[r for b in own for r in b["tasks"]]
        calls=[c for r in tasks for c in r["calls"]]
        qualified=sum(r["qualified"] for r in tasks)
        cpu=sum(b["cpu_s"] for b in own)
        wall=sum(b["runner_s"] for b in own)
        summary[policy]=dict(submitted=len(tasks),accepted=sum(r["accepted"] for r in tasks),
            on_time=sum(r["on_time"] for r in tasks),qualified=qualified,
            reused=sum(c["reused"] for c in calls),prefilled=sum(c["prefilled"] for c in calls),
            retries=sum(len(r["attempts"])-1 for r in tasks),cpu_s=cpu,runner_s=wall,
            cpu_per_qualified=cpu/qualified if qualified else None,
            runner_s_per_qualified=wall/qualified if qualified else None)
    decision={}
    for policy in POLICIES[1:]:
        paired=[]
        for b in [b for b in blocks if b["policy"]==policy]:
            ref=next(n for n in blocks if n["policy"]=="native" and (n["pair"],n["repetition"])==(b["pair"],b["repetition"]))
            paired.append(b["cpu_s"]-ref["cpu_s"])
        wins=[]
        for i in range(len(PAIRS)):
            def unit_cost(arm):
                bs=[b for b in blocks if b["pair"]==i and b["policy"]==arm]
                q=sum(t["qualified"] for b in bs for t in b["tasks"])
                return sum(b["cpu_s"] for b in bs)/q if q else float("inf")
            wins.append(unit_cost(policy)<unit_cost("native"))
        a,n=summary[policy],summary["native"]
        decision[policy]=dict(paired_cpu_difference_range=[min(paired),max(paired)],lower_cost_by_pair=wins,
            advance=bool(n["qualified"] and a["qualified"]>=n["qualified"] and
                a["cpu_per_qualified"]<n["cpu_per_qualified"] and all(wins)))
    rss=next(l for l in Path(f"/proc/{pid}/status").read_text().splitlines() if l.startswith("VmHWM:"))
    cpu_model=next(l.split(":",1)[1].strip() for l in Path("/proc/cpuinfo").read_text().splitlines() if l.startswith("model name"))
    report=dict(suite_commit=revision,platform=platform.platform(),cpu_model=cpu_model,
                logical_cpus=len(os.sched_getaffinity(0)),peak_server_rss=rss,run_id=os.environ.get("GITHUB_RUN_ID"),
                experiment_commit=os.environ.get("GITHUB_SHA"),summary=summary,decision=decision,blocks=blocks)
    destination.write_text(json.dumps(report,indent=2)+"\n")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("suite",type=Path)
    parser.add_argument("pid",type=int)
    parser.add_argument("output",type=Path)
    args=parser.parse_args()
    main(args.suite,args.pid,args.output)
