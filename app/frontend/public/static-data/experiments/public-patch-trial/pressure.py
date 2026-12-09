"""Measure a retained slot's admission delay and its owner's later prefill.

Two warm owners occupy two slots. At third-request submission, compare
immediate admission with a five-second protected lease, reserving slot 1
for its other owner throughout. The first owner returns after two seconds.
The pressure-aware planner admits immediately to minimize third-request
queueing. Repeat each policy twice, in reverse order on repetition two.
This separate microbenchmark uses actual completions and controlled arrivals.
"""
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from trial import call, counters, erase


def probe(suite, pid, lease):
    tasks = ["bitcount", "gcd", "find_first_in_sorted"]
    prompts = ["Explain the following Python program.\n" +
               (suite / "python_programs" / (task + ".py")).read_text() for task in tasks]
    for slot in range(2):
        erase(slot)
    with ThreadPoolExecutor(2) as pool:
        warm = [pool.submit(call, prompts[i], "pinned", i, time.monotonic()) for i in range(2)]
        for job in warm:
            job.result()
        start = time.monotonic()
        before = counters(pid)

        def complete(index, arrival, admission):
            time.sleep(max(0, start + admission - time.monotonic()))
            return call(prompts[index] + "\nSummarize.", "pinned", 0, start)

        # Schedule sequential admissions on the contested slot. A protected
        # owner's return may use its slot before the lease expires.
        first, second = [(0, 2, 2), (2, 0, 5)] if lease else [(2, 0, 0), (0, 2, 2)]
        records = {}
        for idx, arrival, admission in (first, second):
            result = complete(idx, arrival, admission)
            records[tasks[idx]] = dict(arrival_s=arrival, queue_s=result["start_s"]-arrival, **result)
    return dict(policy="protect_5s" if lease else "admit_now", calls=records,
                cpu_s=sum(b-a for a,b in zip(before,counters(pid))))


if __name__ == "__main__":
    import os
    suite, pid, output = Path(sys.argv[1]), int(sys.argv[2]), Path(sys.argv[3])
    blocks = [probe(suite, pid, lease) for lease in [False, True, True, False]]
    output.write_text(json.dumps(dict(run_id=os.environ["GITHUB_RUN_ID"], blocks=blocks), indent=2)+"\n")
