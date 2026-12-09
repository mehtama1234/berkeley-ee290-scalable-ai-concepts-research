"""FastAPI APIRouter for Horizon 2 Live Telemetry Ingestion & 5-Plane Policy Advisor."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request
from pydantic import ValidationError

from .ingestor import parse_prometheus_text
from .policy_engine import evaluate_snapshot
from .schemas import ControlPlaneReport, TelemetrySnapshot

router = APIRouter(prefix="/api/v1/control-plane", tags=["control-plane"])


class _ControlPlaneStore:
    def __init__(self) -> None:
        self.snapshot: TelemetrySnapshot = TelemetrySnapshot(
            snapshot_id="default-healthy-baseline",
            source="default",
        )

    def reset(self) -> None:
        self.snapshot = TelemetrySnapshot(
            snapshot_id="default-healthy-baseline",
            source="default",
        )


_store = _ControlPlaneStore()


def reset_state() -> None:
    """Reset the in-memory control plane state to the default healthy baseline."""
    _store.reset()


@router.get("/state", response_model=ControlPlaneReport)
def get_state() -> ControlPlaneReport:
    """Return the current telemetry snapshot and evaluated 5-plane control report."""
    return evaluate_snapshot(_store.snapshot)


@router.post("/ingest/prometheus", response_model=ControlPlaneReport)
async def ingest_prometheus(request: Request) -> ControlPlaneReport:
    """Ingest raw Prometheus/OpenMetrics text, update live state, and return evaluated report."""
    raw_bytes = await request.body()
    payload = raw_bytes.decode("utf-8", errors="replace")
    try:
        updated = parse_prometheus_text(payload, base=_store.snapshot)
    except (ValueError, ValidationError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    _store.snapshot = updated
    return evaluate_snapshot(_store.snapshot)


@router.post("/evaluate", response_model=ControlPlaneReport)
def evaluate_only(snapshot: TelemetrySnapshot) -> ControlPlaneReport:
    """Evaluate a TelemetrySnapshot JSON payload without mutating stored state."""
    return evaluate_snapshot(snapshot)
