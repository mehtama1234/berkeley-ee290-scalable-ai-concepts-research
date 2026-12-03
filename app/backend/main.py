from contextlib import asynccontextmanager
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from pydantic import ValidationError

from .control_plane.router import router as control_plane_router
from .flywheel import calculate
from .loaders import ROOT, Repository
from .schemas import LABS, FlywheelInputs, SimulationRequest, SimulationResponse
from .simulators import simulate

DIST = ROOT / "app/frontend/dist"


@asynccontextmanager
async def lifespan(app):
    app.state.repo = Repository()
    yield


app = FastAPI(title="AetherStack Workbench", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
                   allow_methods=["GET", "POST"], allow_headers=["Content-Type"])
API = "/api/v1"
app.include_router(control_plane_router)


@app.get(API + "/health")
def health(request: Request):
    return request.app.state.repo.health


@app.get(API + "/papers")
def papers(request: Request, theme: str = "", lens: str = "", limit: str = "", plane: str = "", q: str = ""):
    return request.app.state.repo.papers_result(theme=theme, lens=lens, limit=limit, plane=plane, q=q)


@app.get(API + "/findings/summary")
def findings(request: Request):
    return request.app.state.repo.findings


@app.get(API + "/vision/planes")
def vision(request: Request):
    return request.app.state.repo.vision


@app.get(API + "/mml")
def mml(request: Request, limit: str = "", theme: str = ""):
    repo = request.app.state.repo
    return {"packets": [p for p in repo.summaries if (not theme or p["slug"] == theme) and
                       (not limit or p["fundamental_limit"] == limit)], "drive_url": repo.drive_url}


@app.get(API + "/mml/{slug}")
def packet(request: Request, slug: str):
    if slug not in request.app.state.repo.packets:
        raise HTTPException(404, "Unknown packet")
    return request.app.state.repo.packets[slug]


@app.get(API + "/labs")
def labs(request: Request):
    return {key: {"report": request.app.state.repo.labs[key], "fields": cls.model_json_schema()["properties"]}
            for key, cls in LABS.items()}


@app.post(API + "/labs/{lab_id}/simulate", response_model=SimulationResponse)
def run(request: Request, lab_id: str, body: SimulationRequest):
    if lab_id not in LABS:
        raise HTTPException(404, "Unknown lab")
    try:
        return simulate(request.app.state.repo, lab_id, body.params)
    except ValidationError as exc:
        raise HTTPException(422, exc.errors()) from exc


@app.post(API + "/vision/flywheel-calc")
def flywheel(body: FlywheelInputs):
    return calculate(body)


@app.get(API + "/fleet/intelligence")
def fleet_intelligence():
    path = ROOT / "data/exports/cross-atlas-intelligence.json"
    if not path.is_file():
        raise HTTPException(404, "Cross-atlas intelligence export not found")
    return FileResponse(path, media_type="application/json")


@app.get("/static-data/documents/{name}")
def document(request: Request, name: str):
    if name not in request.app.state.repo.documents:
        raise HTTPException(404)
    return FileResponse(request.app.state.repo.documents[name], media_type="text/plain; charset=utf-8")


@app.get("/api/{path:path}", include_in_schema=False)
def unknown_api(path: str):
    raise HTTPException(404)


if DIST.is_dir():
    for folder in ("assets", "static-data"):
        app.mount("/" + folder, StaticFiles(directory=DIST / folder), name=folder)

    @app.get("/{path:path}", include_in_schema=False)
    def frontend(path: str):
        page = (DIST / "index.html").read_text(encoding="utf-8")
        return HTMLResponse(page.replace("<head>", '<head><meta name="workbench-api" content="live">', 1))
