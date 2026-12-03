"""Use the frozen first attempt, then allow a full-body revision on failure."""
import json
import os
import sys
import textwrap
import time
from pathlib import Path
from urllib.request import Request, urlopen

import calibrate as v1


def revision(row, first):
    prompt = ("<|im_start|>system\nRepair the Python function after a failed edit. "
              "Explain the failure briefly, then write the complete corrected function body "
              "in a fenced python block. Start at body indentation zero. Include every return "
              "path. Do not include the function declaration.<|im_end|>\n<|im_start|>user\n"
              +row["prompt"]+row["buggy_solution"]+"\nRejected edit:\n"+first["edit"]
              +"\nReason: "+first["reason"]+"\nReview boundary cases and return the corrected body."
              +"<|im_end|>\n<|im_start|>assistant\n")
    options=dict(prompt=prompt,n_predict=512,temperature=0,seed=290,cache_prompt=True)
    req=Request("http://127.0.0.1:8391/completion",headers={"Content-Type":"application/json"},
                data=json.dumps(options).encode())
    with urlopen(req,timeout=300) as res:
        reply=json.load(res)
    content=reply["content"]
    try:
        block=content.split("```python",1)[1].split("```",1)[0]
        body=textwrap.indent(textwrap.dedent(block.strip("\n")).rstrip()+"\n","    ")
        edit=json.dumps(dict(old=row["buggy_solution"],new=body))
        candidate=v1.patch(row["buggy_solution"],edit)
    except (IndexError, ValueError, TypeError, SyntaxError) as exc:
        outcome=dict(passed=False,reason="invalid full body: "+type(exc).__name__,elapsed_s=0)
    else:
        outcome=v1.check(row,candidate)
    return dict(edit=content,slot=reply["id_slot"],timings=reply["timings"],**outcome)


def main(dataset, original, output):
    # Condition on the actual frozen first attempts. This is a retry calibration,
    # not a new cold end-to-end latency or resource-cost measurement.
    baseline=json.loads(original.read_text())
    rows={r["task_id"]:r for r in v1.pq.read_table(dataset,filters=[("task_id","in",v1.TASKS)]).to_pylist()}
    ledger=[]
    for previous in baseline["tasks"]:
        task=previous["task"]
        first=previous["attempts"][0]
        retry=None
        if not first["passed"]:
            start=time.monotonic()
            retry=revision(rows[task],first)
            retry["elapsed_total_s"]=time.monotonic()-start
        ledger.append(dict(task=task,first_pass=first["passed"],retry=retry))
    first=sum(t["first_pass"] for t in ledger)
    recovered=sum(bool(t["retry"] and t["retry"]["passed"]) for t in ledger)
    advance=baseline["controls_pass"] and first>=2 and first+recovered>=4 and recovered>0
    output.write_text(json.dumps(dict(run_id=os.environ["GITHUB_RUN_ID"],commit=os.environ["GITHUB_SHA"],
        first_run=baseline["run_id"],test_image=v1.IMAGE,first_pass=first,recovered=recovered,
        final_pass=first+recovered,advance=advance,tasks=ledger),indent=2)+"\n")


if __name__=="__main__":
    main(*map(Path,sys.argv[1:]))
