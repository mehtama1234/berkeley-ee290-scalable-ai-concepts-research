"""Accept a full function wrapper only if the declared interface matches."""
import ast
import json
import textwrap
from pathlib import Path

import calibrate
import revision


def wrapped_candidate(row, content):
    if "```python" not in content:
        raise ValueError("missing Python block")
    code=content.split("```python",1)[1].split("```",1)[0].strip("\n")
    module=ast.parse(textwrap.dedent(code))
    original=ast.parse(row["prompt"]+row["buggy_solution"])
    expected=next(n for n in original.body if isinstance(n,ast.FunctionDef) and n.name==row["entry_point"])
    functions=[n for n in module.body if isinstance(n,ast.FunctionDef)]
    if len(functions)!=1:
        raise ValueError("one matching function required")
    fn=functions[0]
    allowed_imports={ast.dump(n) for n in original.body if isinstance(n,(ast.Import,ast.ImportFrom))}
    if any(n is not fn and ast.dump(n) not in allowed_imports for n in module.body):
        raise ValueError("extra module-level statement")
    if fn.name!=expected.name or ast.dump(fn.args)!=ast.dump(expected.args) or fn.decorator_list:
        raise ValueError("function interface differs")
    body=fn.body
    if ast.get_docstring(fn,clean=False) is not None:
        body=body[1:]
    if not body:
        raise ValueError("empty body")
    lines=textwrap.dedent(code).splitlines(keepends=True)
    fragment="".join(lines[body[0].lineno-1:body[-1].end_lineno])
    fixed=textwrap.indent(textwrap.dedent(fragment).rstrip()+"\n","    ")
    return calibrate.patch(row["buggy_solution"],json.dumps(dict(old=row["buggy_solution"],new=fixed)))


def score_reply(row, reply):
    if not reply["reason"].startswith("invalid full body"):
        return reply
    try:
        candidate=wrapped_candidate(row,reply["edit"])
    except (SyntaxError,TypeError,ValueError,IndexError):
        return reply
    return dict(reply, **calibrate.check(row,candidate), wrapper_accepted=True)


def retry(row, first):
    return score_reply(row, revision.revision(row,first))


if __name__=="__main__":
    import os
    import sys
    dataset,baseline_file,revision_file,output=map(Path,sys.argv[1:])
    baseline=json.loads(baseline_file.read_text())
    raw=json.loads(revision_file.read_text())
    rows={r["task_id"]:r for r in calibrate.pq.read_table(dataset,filters=[("task_id","in",calibrate.TASKS)]).to_pylist()}
    tasks=[]
    for task in raw["tasks"]:
        result=score_reply(rows[task["task"]],task["retry"]) if task["retry"] else None
        tasks.append(dict(task=task["task"],first_pass=task["first_pass"],retry=result))
    first=sum(t["first_pass"] for t in tasks)
    recovered=sum(bool(t["retry"] and t["retry"]["passed"]) for t in tasks)
    advance=baseline["controls_pass"] and first>=2 and first+recovered>=4 and recovered>0
    output.write_text(json.dumps(dict(run_id=os.environ["GITHUB_RUN_ID"],commit=os.environ["GITHUB_SHA"],
        original_run=baseline["run_id"],revision_run=raw["run_id"],first_pass=first,recovered=recovered,
        final_pass=first+recovered,advance=advance,tasks=tasks),indent=2)+"\n")
