"""Work-conserving release of two protected warm slots under a third arrival."""
import json
import os
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from trial import call, counters, erase


class Pool:
    def __init__(self, warm, start, protect):
        self.changed = threading.Condition()
        self.slots = [dict(owner=name, busy=False, until=start+(5 if protect else 0),
                           last=start) for name in warm]

    def acquire(self, owner):
        with self.changed:
            while True:
                now = time.monotonic()
                candidates = [(s["owner"] != owner, s["last"], i) for i,s in enumerate(self.slots)
                              if not s["busy"] and (s["owner"] == owner or s["until"] <= now)]
                if candidates:
                    i = min(candidates)[-1]
                    self.slots[i].update(owner=owner,busy=True)
                    return i
                deadlines = [s["until"] for s in self.slots if not s["busy"] and s["until"] > now]
                self.changed.wait(max(0,min(deadlines)-now) if deadlines else None)

    def finish(self, slot):
        with self.changed:
            self.slots[slot].update(busy=False,until=0,last=time.monotonic())
            self.changed.notify_all()


def run(suite, pid, protect, owner_delay):
    names = ["bitcount","gcd","find_first_in_sorted"]
    prompts = {n:"Explain the following Python program.\n"+
               (suite/"python_programs"/(n+".py")).read_text() for n in names}
    for i,name in enumerate(names[:2]):
        erase(i)
        call(prompts[name],"pinned",i,time.monotonic())
    start=time.monotonic()
    pool=Pool(names[:2],start,protect)
    before=counters(pid)

    def submit(name, delay):
        time.sleep(max(0,start+delay-time.monotonic()))
        arrival=time.monotonic()
        slot=pool.acquire(name)
        admitted=time.monotonic()
        try:
            reply=call(prompts[name]+"\nSummarize.","pinned",slot,start)
        finally:
            pool.finish(slot)
        return dict(task=name,scheduled_s=delay,arrival_s=arrival-start,dispatch_s=admitted-start,
                    queue_s=admitted-arrival,reply=reply)

    with ThreadPoolExecutor(2) as executor:
        jobs=[executor.submit(submit,names[2],0),executor.submit(submit,names[0],owner_delay)]
        rows=[j.result() for j in jobs]
    return dict(policy="protect_5s" if protect else "admit_on_pressure", owner_delay_s=owner_delay,
                cpu_s=sum(b-a for a,b in zip(before,counters(pid))),calls=rows)


if __name__ == "__main__":
    pairs=[(p,d) for d in (2,7) for p in (False,True)]
    blocks=[run(Path(sys.argv[1]),int(sys.argv[2]),p,d) for p,d in pairs+list(reversed(pairs))]
    Path(sys.argv[3]).write_text(json.dumps(dict(run_id=os.environ["GITHUB_RUN_ID"],
        commit=os.environ["GITHUB_SHA"],blocks=blocks),indent=2)+"\n")
