#!/usr/bin/env python3
"""Run Workbench browser journeys against isolated local services and state."""
from __future__ import annotations

import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from urllib.error import URLError
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
FRONTEND = ROOT / "app/frontend"
FRONTEND_DIST = FRONTEND / "dist/index.html"
FIXTURES = ROOT / "app/backend/tests/fixtures"
REGISTRATIONS = FIXTURES / "frozen-trial-registrations"
UI_TEST = FRONTEND / "tests/verify_ui.mjs"
OIDC_TEST = FRONTEND / "tests/verify_oidc.mjs"
PRIVATE_EVIDENCE_TEST = FRONTEND / "tests/verify_private_evidence.mjs"


def free_loopback_port() -> int:
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        return int(listener.getsockname()[1])


def wait_for_http(url: str, processes: list[subprocess.Popen[bytes]], timeout: float = 30) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        for process in processes:
            if process.poll() is not None:
                raise RuntimeError(f"service exited early with status {process.returncode}")
        try:
            with urlopen(url, timeout=1) as response:
                if response.status == 200:
                    return
        except (OSError, URLError):
            time.sleep(0.1)
    raise RuntimeError(f"service did not become ready: {url}")


def stop_processes(processes: list[subprocess.Popen[bytes]]) -> None:
    for process in reversed(processes):
        if process.poll() is None:
            process.terminate()
    for process in reversed(processes):
        if process.poll() is None:
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()


def run_browser_test(name: str, script: Path, environment: dict[str, str]) -> None:
    result = subprocess.run(
        ["node", str(script)], cwd=ROOT, env=environment,
        text=True, capture_output=True, timeout=240,
    )
    if result.stdout:
        print(result.stdout, end="")
    if result.stderr:
        print(result.stderr, end="", file=sys.stderr)
    if result.returncode:
        raise RuntimeError(f"{name} failed with status {result.returncode}")


def main() -> int:
    required_files = (FRONTEND_DIST, UI_TEST, OIDC_TEST, PRIVATE_EVIDENCE_TEST)
    if any(not path.is_file() for path in required_files):
        print("frontend build or browser test files are missing; build the frontend first", file=sys.stderr)
        return 2
    if shutil.which("node") is None:
        print("node is required to run Workbench browser journeys", file=sys.stderr)
        return 2
    if not REGISTRATIONS.is_dir():
        print("frozen trial registration fixtures are missing", file=sys.stderr)
        return 2

    workbench_port, orchestrator_port = free_loopback_port(), free_loopback_port()
    while workbench_port == orchestrator_port:
        orchestrator_port = free_loopback_port()
    workbench_url = f"http://127.0.0.1:{workbench_port}"
    state_context = tempfile.TemporaryDirectory(prefix="aetherstack-browser-state-")
    state = Path(state_context.name)
    private_root = state / "private-evidence"
    logs = {
        "orchestrator": (state / "orchestrator.log").open("w"),
        "workbench": (state / "workbench.log").open("w"),
    }
    environment = os.environ.copy()
    environment.update({
        "AETHERSTACK_AUTH_MODE": "local",
        "AETHERSTACK_DECISION_DB_PATH": str(state / "decisions.sqlite3"),
        "AETHERSTACK_PRIVATE_EVIDENCE_ROOT": str(private_root),
        "AETHERSTACK_TRIAL_REGISTRATIONS_ROOT": str(REGISTRATIONS),
        "AETHERSTACK_ORCHESTRATOR_STATUS_URL": (
            f"http://127.0.0.1:{orchestrator_port}/v1/flywheel/status"
        ),
        "WORKBENCH_URL": workbench_url,
    })
    processes: list[subprocess.Popen[bytes]] = []
    run_ui_only = "--ui-only" in sys.argv[1:]
    try:
        private_root.mkdir(mode=0o700)
        os.chmod(private_root, 0o700)
        private_root_check = subprocess.run(
            [sys.executable, str(ROOT / "scripts/check_private_evidence_root.py"), "--root", str(private_root)],
            cwd=ROOT, env=environment, text=True, capture_output=True,
        )
        if private_root_check.returncode != 0:
            raise RuntimeError(
                "private evidence root preflight failed: "
                + private_root_check.stdout + private_root_check.stderr
            )
        print("Private evidence root preflight passed for the external temporary vault.")
        processes.append(subprocess.Popen(
            [sys.executable, str(ROOT / "services/orchestrator/server.py"),
             "--host", "127.0.0.1", "--port", str(orchestrator_port),
             "--disable-cycles", "--queue-path", str(state / "queue.jsonl")],
            cwd=ROOT, env=environment, stdout=logs["orchestrator"], stderr=subprocess.STDOUT,
        ))
        processes.append(subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "app.backend.main:app",
             "--host", "127.0.0.1", "--port", str(workbench_port)],
            cwd=ROOT, env=environment, stdout=logs["workbench"], stderr=subprocess.STDOUT,
        ))
        wait_for_http(f"http://127.0.0.1:{orchestrator_port}/healthz", processes)
        wait_for_http(workbench_url + "/api/v1/health", processes)
        run_browser_test("Workbench UI sweep", UI_TEST, environment)
        if not run_ui_only:
            run_browser_test("OIDC browser flow", OIDC_TEST, environment)
            run_browser_test("private evidence and decision flow", PRIVATE_EVIDENCE_TEST, environment)
        return 0
    except (OSError, RuntimeError, subprocess.TimeoutExpired) as exc:
        print(f"Workbench browser smoke failed: {exc}", file=sys.stderr)
        for name, handle in logs.items():
            handle.flush()
            content = Path(handle.name).read_text(errors="replace").splitlines()
            if content:
                print(f"--- {name} log (last 60 lines) ---", file=sys.stderr)
                print("\n".join(content[-60:]), file=sys.stderr)
        return 1
    finally:
        stop_processes(processes)
        for handle in logs.values():
            handle.close()
        shutil.rmtree(private_root, ignore_errors=True)
        state_context.cleanup()


if __name__ == "__main__":
    raise SystemExit(main())
