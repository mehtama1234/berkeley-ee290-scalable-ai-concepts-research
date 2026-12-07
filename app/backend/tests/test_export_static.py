import json
from pathlib import Path

import pytest

from app.backend import export_static


class _Repository:
    errors = []
    health = {"status": "ok"}
    vision = {"planes": []}
    findings = {"findings": []}
    summaries = []
    drive_url = ""
    packets = {}
    labs = {key: {} for key in export_static.LABS}

    def __init__(self, document):
        self.documents = {document.name: document}

    def papers_result(self):
        return {"papers": []}


def _prepare(root: Path, monkeypatch, document: Path):
    monkeypatch.setattr(export_static, "build_federated_report", lambda **_kwargs: {"records": []})
    return _Repository(document)


def test_static_export_publishes_bundles_documents_and_javascript_atomically(tmp_path, monkeypatch):
    root = tmp_path / "repo"
    document = tmp_path / "operator-guide.md"
    document.write_text("guide bytes\n", encoding="utf-8")
    repository = _prepare(root, monkeypatch, document)

    export_static.export(root=root, repository=repository)

    data = root / "app/frontend/public/static-data"
    assert json.loads((data / "health.json").read_text()) == {"status": "ok"}
    assert json.loads((data / "evidence-federated-report.json").read_text()) == {"records": []}
    assert (data / "documents/operator-guide.md").read_bytes() == b"guide bytes\n"
    javascript = (root / "app/frontend/src/api/equations.js").read_text()
    assert "export { scenario, flywheel };" in javascript


def test_static_export_refuses_symlink_output_without_changing_external_target(tmp_path, monkeypatch):
    root = tmp_path / "repo"
    data = root / "app/frontend/public/static-data"
    data.mkdir(parents=True)
    outside = tmp_path / "outside.json"
    outside.write_text("preserve", encoding="utf-8")
    (data / "health.json").symlink_to(outside)
    document = tmp_path / "operator-guide.md"
    document.write_text("guide bytes\n", encoding="utf-8")
    repository = _prepare(root, monkeypatch, document)

    with pytest.raises(ValueError, match="symlink or non-regular"):
        export_static.export(root=root, repository=repository)
    assert outside.read_text(encoding="utf-8") == "preserve"
