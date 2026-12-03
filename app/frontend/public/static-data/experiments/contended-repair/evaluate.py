"""Matched two-slot policy evaluation using the frozen calibrated repair interfaces."""
import concurrent.futures
import io
import json
import os
import platform
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path
from urllib.request import Request, urlopen

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"repair-calibration"))
import calibrate
import revision
import adapter


POLICIES = ["lru", "planner", "evict", "protect30"]
context = threading.local()


def checked(row, body):
    # A candidate that exits the interpreter successfully still has to finish
    # the upstream checks. The host verifies a fresh completion marker.
    token = uuid.uuid4().hex
    program = "\n".join([row["import"] or "", row["prompt"] + body,
                         row["test_setup"] or "", row["test"], f"print({token!r})"])
    name = "patch-" + uuid.uuid4().hex
    command = ["docker", "run", "--rm", "--name", name, "-i", "--network=none",
               "--read-only", "--cap-drop=ALL", "--security-opt=no-new-privileges",
               "--user=65534:65534", "--memory=128m", "--pids-limit=16", "--cpus=1",
               "--ulimit", "cpu=3:4", "--ulimit", "fsize=0:0", calibrate.IMAGE,
               "python", "-I", "-B", "-"]
    start = time.monotonic()
    try:
        result = subprocess.run(command, input=program, text=True, capture_output=True, timeout=10)
        if result.returncode == 125:
            raise RuntimeError("Cannot start test container")
        ok = result.returncode == 0 and result.stdout.splitlines()[-1:] == [token]
        reason = "pass" if ok else "upstream tests failed"
    except subprocess.TimeoutExpired:
        subprocess.run(["docker", "rm", "-f", name], capture_output=True)
        ok, reason = False, "test timeout"
    return dict(passed=ok, reason=reason, elapsed_s=time.monotonic()-start)


def erase(i):
    req = Request(f"http://127.0.0.1:8391/slots/{i}?action=erase",data=b"{}",
                  headers={"Content-Type":"application/json"})
    with urlopen(req, timeout=30) as res:
        return json.load(res)["n_erased"]


class Pool:
    def __init__(self, policy):
        self.policy = policy
        self.changed = threading.Condition()
        self.failed = False
        self.slots = [dict(owner=None, busy=False, expires=0., last=0., size=0) for _ in range(2)]

    def acquire(self, owner):
        with self.changed:
            while True:
                if self.failed:
                    raise RuntimeError("Serving failed in another request")
                now = time.monotonic()
                eligible = []
                for i,s in enumerate(self.slots):
                    if not s["busy"] and (s["owner"] == owner or s["expires"] <= now):
                        victim = s["size"] if self.policy == "planner" else s["last"]
                        eligible.append((s["owner"] != owner, victim, s["last"], i))
                if eligible:
                    i = min(eligible)[-1]
                    s = self.slots[i]
                    # Expiry must erase stale state even if the returning owner gets its old slot.
                    expired = self.policy == "protect30" and 0 < s["expires"] <= now
                    s.update(owner=owner, busy=True, expires=0.)
                    return i, expired
                wake = [s["expires"] for s in self.slots if not s["busy"] and s["expires"]>now]
                self.changed.wait(max(0,min(wake)-now) if wake else None)

    def release(self, i, size):
        now=time.monotonic()
        with self.changed:
            self.slots[i].update(busy=False, last=now, size=size,
                                 expires=now+30 if self.policy=="protect30" else 0.)
            self.changed.notify_all()

    def finish(self, owner):
        with self.changed:
            for s in self.slots:
                if s["owner"] == owner:
                    s["expires"]=0.
            self.changed.notify_all()


def routed_completion(request, timeout):
    pool, owner, start, calls = context.state
    arrived=time.monotonic()
    slot, expired=pool.acquire(owner)
    dispatch=time.monotonic()
    options=json.loads(request.data)
    options["id_slot"]=slot
    erased=erase(slot) if expired else 0
    req=Request(request.full_url,headers={"Content-Type":"application/json"},data=json.dumps(options).encode())
    with urlopen(req,timeout=timeout) as res:
        raw=res.read()
    reply=json.loads(raw)
    timing=reply["timings"]
    size=timing["cache_n"]+timing["prompt_n"]+timing["predicted_n"]
    if pool.policy=="evict":
        erased+=erase(slot)
        size=0
    calls.append(dict(arrival_s=arrived-start,dispatch_s=dispatch-start,finish_s=time.monotonic()-start,
                      slot=reply["id_slot"],reused=timing["cache_n"],prefilled=timing["prompt_n"],
                      generated=timing["predicted_n"],erased=erased))
    pool.release(slot,size)
    return io.BytesIO(raw)


def solve(row, pool, start):
    owner=row["task_id"]
    calls=[]
    context.state=pool,owner,start,calls
    prompt=("<|im_start|>system\nRepair the buggy Python function. Return a JSON object with old and new "
            "strings replacing one exact substring of the function body. Minimize the edit. "
            "Include indentation only if needed to match. Do not change the tests.<|im_end|>\n"
            "<|im_start|>user\n"+row["prompt"]+row["buggy_solution"]+"<|im_end|>\n<|im_start|>assistant\n")
    try:
        reply=calibrate.complete(prompt)
        try:
            fixed=calibrate.patch(row["buggy_solution"],reply["edit"])
        except (ValueError,TypeError,KeyError,SyntaxError) as e:
            outcome=dict(passed=False,reason="invalid edit: "+type(e).__name__,elapsed_s=0)
        else:
            outcome=calibrate.check(row,fixed)
        attempts=[dict(**reply,**outcome)]
        if not outcome["passed"]:
            attempts.append(adapter.retry(row,attempts[0]))
        latency=time.monotonic()-start
    except BaseException:
        with pool.changed:
            pool.failed = True
            pool.changed.notify_all()
        raise
    finally:
        pool.finish(owner)
    accepted=attempts[-1]["passed"]
    return dict(task=owner,attempts=attempts,calls=calls,latency_s=latency,accepted=accepted,
                on_time=latency<=180,qualified=accepted and latency<=180)


def cpu(pid):
    ticks=Path(f"/proc/{pid}/stat").read_text().rsplit(")",1)[1].split()
    return (int(ticks[11])+int(ticks[12]))/os.sysconf("SC_CLK_TCK")


def run(dataset,pid,block,output):
    calibrate.check=checked
    ids=[f"Python/{i}" for i in range(9+4*block,13+4*block)]
    rows={r["task_id"]:r for r in calibrate.pq.read_table(dataset,filters=[("task_id","in",ids)]).to_pylist()}
    controls={task:dict(original=calibrate.check(rows[task],rows[task]["buggy_solution"]),
                        reference=calibrate.check(rows[task],rows[task]["canonical_solution"])) for task in ids}
    calibrate.urlopen=routed_completion
    revision.urlopen=routed_completion
    arms=[]
    for offset in range(4):
        arm=POLICIES[(block+offset)%4]
        for i in range(2):
            erase(i)
        pool=Pool(arm)
        initial=cpu(pid)
        start=time.monotonic()
        with concurrent.futures.ThreadPoolExecutor(4) as executor:
            jobs=[executor.submit(solve,rows[task],pool,start) for task in ids]
            tasks=[job.result() for job in jobs]
        arms.append(dict(policy=arm,runner_s=time.monotonic()-start,server_cpu_s=cpu(pid)-initial,tasks=tasks))
        print(block,arm,[t["qualified"] for t in tasks],flush=True)
    cpu_name=next(l for l in Path("/proc/cpuinfo").read_text().splitlines() if l.startswith("model name"))
    output.write_text(json.dumps(dict(run_id=os.environ["GITHUB_RUN_ID"],commit=os.environ["GITHUB_SHA"],
        block=block,platform=platform.platform(),cpu=cpu_name,image=calibrate.IMAGE,controls=controls,arms=arms),indent=2)+"\n")


if __name__=="__main__":
    run(Path(sys.argv[1]),int(sys.argv[2]),int(sys.argv[3]),Path(sys.argv[4]))
