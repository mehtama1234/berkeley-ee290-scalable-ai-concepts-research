"""Evaluate a frozen repair harness on eight public calibration tasks."""
import ast
import json
import os
import subprocess
import sys
import time
import uuid
from pathlib import Path
from urllib.request import Request, urlopen

import pyarrow.parquet as pq


TASKS = [f"Python/{i}" for i in range(1, 9)]
IMAGE = os.environ["TEST_IMAGE"]
MODEL = "Qwen2.5-Coder-7B-Instruct Q4_K_M"
DATASET = "bigcode/humanevalpack@9a41762f73a8cb23bb5811b73d5aab164efcf378"


def check(row, body):
    program = "\n".join([row["import"] or "", row["prompt"] + body,
                         row["test_setup"] or "", row["test"]])
    name = "repair-" + uuid.uuid4().hex
    command = ["docker", "run", "--rm", "--name", name, "-i", "--network=none",
               "--read-only", "--cap-drop=ALL", "--security-opt=no-new-privileges",
               "--user=65534:65534", "--memory=128m", "--pids-limit=16",
               "--cpus=1", "--ulimit", "cpu=3:4", "--ulimit", "fsize=0:0",
               IMAGE, "python", "-I", "-B", "-"]
    start = time.monotonic()
    try:
        p = subprocess.run(command, input=program, text=True, capture_output=True, timeout=10)
        if p.returncode == 125:
            raise RuntimeError("Test container unavailable: " + p.stderr[-300:])
        ok = p.returncode == 0
        reason = "pass" if ok else "upstream tests failed"
    except subprocess.TimeoutExpired:
        subprocess.run(["docker", "rm", "-f", name], capture_output=True)
        ok, reason = False, "test timeout"
    return dict(passed=ok, reason=reason, elapsed_s=time.monotonic()-start)


def patch(body, content):
    # Only a single unambiguous text replacement inside the supplied buggy body.
    edit = json.loads(content)
    old, new = edit["old"], edit["new"]
    if not old or old == new or body.count(old) != 1:
        raise ValueError("old text must match exactly once and change")
    candidate = body.replace(old, new)
    tree = ast.parse("def candidate():\n" + candidate)
    if len(tree.body) != 1 or not isinstance(tree.body[0], ast.FunctionDef):
        raise ValueError("edit outside function")
    # Leave the test runner, interpreter, and module namespace outside the edit surface.
    blocked = (ast.Global, ast.Nonlocal, ast.Import, ast.ImportFrom, ast.ClassDef)
    for node in ast.walk(tree):
        if isinstance(node, blocked):
            raise ValueError("unsupported statement")
        if isinstance(node, ast.Name) and (node.id.startswith("__") or node.id in {
            "exec","eval","open","compile","globals","locals","getattr","setattr",
            "delattr","vars","exit","quit","breakpoint","help","input","print"}):
            raise ValueError("unsupported name")
        if isinstance(node, ast.Attribute) and node.attr.startswith("_"):
            raise ValueError("unsupported attribute")
    return candidate


def complete(prompt):
    schema = {"type":"object","properties":{key:{"type":"string"} for key in ("old","new")},
              "required":["old","new"],"additionalProperties":False}
    req = Request("http://127.0.0.1:8391/completion", headers={"Content-Type":"application/json"},
                  data=json.dumps(dict(prompt=prompt, json_schema=schema, n_predict=256,
                  seed=290, temperature=0, cache_prompt=True)).encode())
    with urlopen(req, timeout=300) as res:
        reply = json.load(res)
    return dict(edit=reply["content"], slot=reply["id_slot"], timings=reply["timings"])


def solve(row):
    prompt = ("<|im_start|>system\nRepair the buggy Python function. Return a JSON object with old and new "
              "strings replacing one exact substring of the function body. Minimize the edit. "
              "Include indentation only if needed to match. Do not change the tests.<|im_end|>\n"
              "<|im_start|>user\n"+row["prompt"]+row["buggy_solution"]+"<|im_end|>\n<|im_start|>assistant\n")
    start = time.monotonic()
    attempts = []
    for _ in range(2):
        answer = complete(prompt)
        try:
            candidate = patch(row["buggy_solution"], answer["edit"])
        except (ValueError, TypeError, KeyError, SyntaxError) as e:
            outcome = dict(passed=False, reason="invalid edit: "+type(e).__name__, elapsed_s=0)
        else:
            outcome = check(row, candidate)
        attempts.append(dict(**answer, **outcome))
        if outcome["passed"]:
            break
        prompt += (answer["edit"]+"<|im_end|>\n<|im_start|>user\n"+outcome["reason"]+
                   ". Revise the replacement against the original body.<|im_end|>\n<|im_start|>assistant\n")
    return dict(task=row["task_id"], attempts=attempts, latency_s=time.monotonic()-start)


def main(dataset, destination):
    table = pq.read_table(dataset, filters=[("task_id","in",TASKS)])
    rows = {r["task_id"]:r for r in table.to_pylist()}
    ledger = []
    for task in TASKS:
        row = rows[task]
        before = check(row,row["buggy_solution"])
        reference = check(row,row["canonical_solution"])
        result = solve(row)
        ledger.append(dict(**result, original=before, reference=reference))
        print(task, [a["reason"] for a in result["attempts"]], flush=True)
    first = sum(r["attempts"][0]["passed"] for r in ledger)
    final = sum(r["attempts"][-1]["passed"] for r in ledger)
    controls = all(r["reference"]["passed"] and not r["original"]["passed"] for r in ledger)
    advance = controls and first >= 2 and final >= 4 and final > first
    destination.write_text(json.dumps(dict(dataset=DATASET,model=MODEL,test_image=IMAGE,
        run_id=os.environ["GITHUB_RUN_ID"],commit=os.environ["GITHUB_SHA"],first_pass=first,
        final_pass=final,controls_pass=controls,advance=advance,tasks=ledger),indent=2)+"\n")


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
