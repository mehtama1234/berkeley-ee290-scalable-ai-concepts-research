"""Read-only, git-backed artifact repository."""
import hashlib
import json
import re
import subprocess
from pathlib import Path

from .schemas import FlywheelEdge, MMLPacketSummary, PaperEntry, ProductPlane

ROOT = Path(__file__).resolve().parents[2]


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def sections(path):
    text = path.read_text(encoding="utf-8")
    for section in re.split(r"(?m)^## ", text)[1:]:
        heading, body = section.split("\n", 1)
        yield heading, body.strip().removesuffix("---").strip()


class Repository:
    def __init__(self, root=ROOT):
        self.root = root
        self.errors = []
        self.papers = [PaperEntry.model_validate(p).model_dump() for p in
                       read_json(root / "papers/catalog.json")["papers"]]
        for paper in self.papers:
            self.verify(paper["pinned_local_source"], paper["source_sha256"])
        self.vision = read_json(root / "vision/planes.json")
        for plane in self.vision["planes"]:
            ProductPlane.model_validate(plane)
        for edge in self.vision["flywheels"]:
            FlywheelEdge.model_validate(edge)
        topology = (root / "vision/NORTH-STAR-VISION.md").read_text(encoding="utf-8")
        ids = {str(p["order"]): p["id"] for p in self.vision["planes"]}
        self.vision["handoffs"] = [
            {"from_plane": ids[a], "to_plane": ids[b], "mechanism": mechanism}
            for a, mechanism, b in re.findall(
                r'P(\d)(?:\[[^\n]*?\])? -->\|"([^"]+)"\| P(\d)', topology)
        ]
        self.labs = {lab["lab_id"][:5]: lab for lab in read_json(
            root / "data/exports/lab-verification-results.json")["labs"]}
        for lab in self.labs.values():
            evidence = lab.get("evidence", {})
            for item in evidence.get("default_evidence", []):
                if item.get("source") and item.get("sha256"):
                    self.verify(item["source"], item["sha256"])
        self.packets = {}
        self.summaries = []
        self.documents = {}
        for path in sorted((root / "mml").glob("*.json")):
            packet = read_json(path)
            evidence = packet["evidence"]
            self.verify(evidence["source"], evidence["source_sha256"])
            survey = root / evidence["source"]
            kit = sorted((root / "data/exports/notebooklm").glob(path.stem + "-*"))
            for doc in [survey, *kit]:
                if doc.is_file():
                    self.documents[doc.name] = doc
            summary = MMLPacketSummary(slug=path.stem, title=packet["title"],
                fundamental_limit=packet["why_ladder"]["fundamental_limit"], **packet["revision_data"]).model_dump()
            self.summaries.append(summary)
            self.packets[path.stem] = {**packet, **summary, "deep_survey": survey.name,
                                      "notebooklm": [doc.name for doc in kit]}
        self.documents["LAB09-MATCHED-EVALUATION-PROTOCOL.md"] = (
            root / "vision/LAB09-MATCHED-EVALUATION-PROTOCOL.md"
        )
        folder = read_json(root / "data/state/gdrive_sync_state.json")["subfolder_id"]
        self.drive_url = "https://drive.google.com/drive/folders/" + folder
        contradictions = []
        for title, body in sections(root / "findings/CONTRADICTIONS-AND-GAPS.md"):
            parts = re.split(r"(?m)^- \*\*[^\n]*?:\*\* ", body)[1:]
            contradictions.append(dict(zip(["title", "hype", "reality", "rule"],
                                            [title, *(p.strip() for p in parts)], strict=True)))
        groups = {title.split("`")[1]: [{"title": title, "body": body}] for title, body in
                  sections(root / "findings/BY-LIMIT.md")}
        self.findings = {"by_limit": groups, "contradictions": contradictions}
        commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=root, text=True).strip()
        self.health = dict(status="degraded" if self.errors else "ok", repo_commit=commit,
            papers_count=len(self.papers), mml_count=len(self.packets), labs_count=len(self.labs),
            course_pdf_count=len(read_json(root / "raw-material/auto-ingested/index.json")),
            sha256_integrity_ok=not self.errors, integrity_errors=self.errors)

    def verify(self, relative, expected):
        source = (self.root / relative).resolve()
        if not source.is_relative_to(self.root) or not source.is_file() or hashlib.sha256(
                source.read_bytes()).hexdigest() != expected:
            self.errors.append(relative)

    def papers_result(self, **filters):
        fields = dict(theme="theme_slug", lens="lens", limit="fundamental_limit", plane="product_plane")
        applied = {k: v for k, v in filters.items() if v}
        matches = [p for p in self.papers if all(p[field] == applied[key] for key, field in
                   fields.items() if key in applied) and applied.get("q", "").casefold() in
                   " ".join(str(v) for v in p.values()).casefold()]
        return {"total": len(matches), "filters_applied": applied, "papers": matches}
