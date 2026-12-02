"""Generate the static snapshot and browser implementation from canonical sources."""
import json
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from pscript import py2js
from app.backend import equations
from app.backend.loaders import ROOT, Repository
from app.backend.schemas import LABS


def export():
    repo = Repository()
    if repo.errors:
        raise ValueError(f"Integrity failure: {repo.errors}")
    frontend = ROOT / "app/frontend"
    data = frontend / "public/static-data"
    (data / "documents").mkdir(parents=True, exist_ok=True)
    bundles = {"health": repo.health, "papers": repo.papers_result(), "vision-planes": repo.vision,
               "findings-summary": repo.findings, "mml": {"packets": repo.summaries, "drive_url": repo.drive_url},
               "labs": {key: {"report": repo.labs[key], "fields": cls.model_json_schema()["properties"]}
                        for key, cls in LABS.items()}}
    bundles.update({"mml-" + slug: packet for slug, packet in repo.packets.items()})
    for name, value in bundles.items():
        (data / (name + ".json")).write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")
    for name, path in repo.documents.items():
        shutil.copyfile(path, data / "documents" / name)
    compiled = py2js(Path(equations.__file__).read_text(encoding="utf-8"))
    javascript = "\n".join(line.rstrip() for line in str(compiled).splitlines())
    (frontend / "src/api/equations.js").write_text(javascript + "\nexport { scenario, flywheel };\n",
                                                    encoding="utf-8", newline="\n")


if __name__ == "__main__":
    export()
