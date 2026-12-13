#!/usr/bin/env python3
"""Synthetic Load-Test & Concurrency Harness for AetherStack router-go (Plane 4).

Drives concurrent OpenAI-compatible POST /v1/chat/completions requests alongside
concurrent POST /v1/rlvr/lease probes to verify:
  - End-to-end throughput and p50/p95/p99 latency
  - Prefix KV cache affinity hit rate (X-AetherStack-Prefix-Hit)
  - Interactive preemption of off-peak RLVR leases (/v1/rlvr/lease)
  - W3C traceparent propagation and X-AetherStack-Trace-Id echo

Supports --spawn-local to build and launch services/router-go against a local
deterministic mock OpenAI HTTP backend (stdlib-only, completes in <5s).
All outputs are explicitly tagged `synthetic_benchmark: true` and
`production_authorized: false`.
"""
from __future__ import annotations

import argparse
import concurrent.futures
import http.server
import json
import math
import os
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _percentile(sorted_values: list[float], pct: float) -> float:
    if not sorted_values:
        return 0.0
    idx = max(0, min(len(sorted_values) - 1, math.ceil((pct / 100.0) * len(sorted_values)) - 1))
    return round(sorted_values[idx], 3)


def _start_mock_openai_server(port: int, latency_ms: float) -> tuple[http.server.ThreadingHTTPServer, threading.Thread]:
    delay_s = max(0.0, latency_ms / 1000.0)

    class MockOpenAIHandler(http.server.BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            return

        def do_GET(self) -> None:  # noqa: N802
            if self.path == "/health":
                body = b'{"status":"ok"}'
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            body = b'{"error":"not_found"}'
            self.send_response(404)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_POST(self) -> None:  # noqa: N802
            content_len = int(self.headers.get("Content-Length", "0"))
            raw_body = self.rfile.read(content_len) if content_len > 0 else b"{}"
            if self.path != "/v1/chat/completions":
                body = b'{"error":"not_found"}'
                self.send_response(404)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return

            if delay_s > 0:
                time.sleep(delay_s)

            try:
                payload = json.loads(raw_body.decode("utf-8"))
            except Exception:
                payload = {}
            model = str(payload.get("model") or "aetherstack-synthetic-mock")
            resp = {
                "id": f"chatcmpl-{secrets.token_hex(6)}",
                "object": "chat.completion",
                "created": int(time.time()),
                "model": model,
                "choices": [
                    {
                        "index": 0,
                        "message": {
                            "role": "assistant",
                            "content": "Synthetic mock completion for router-go load benchmark.",
                        },
                        "finish_reason": "stop",
                    }
                ],
                "usage": {
                    "prompt_tokens": 192,
                    "completion_tokens": 12,
                    "total_tokens": 204,
                },
            }
            body = json.dumps(resp).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    server = http.server.ThreadingHTTPServer(("127.0.0.1", port), MockOpenAIHandler)
    server.daemon_threads = True
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, thread


def _wait_for_router(router_url: str, timeout_s: float = 15.0) -> None:
    deadline = time.monotonic() + timeout_s
    last_err = ""
    while time.monotonic() < deadline:
        try:
            req = urllib.request.Request(f"{router_url}/healthz", method="GET")
            with urllib.request.urlopen(req, timeout=1.5) as resp:
                if resp.status == 200:
                    data = json.loads(resp.read().decode("utf-8"))
                    if data.get("status") == "ok" and int(data.get("chat_healthy_workers", 0)) >= 1:
                        return
                    last_err = f"unhealthy_workers={data.get('chat_healthy_workers')}"
        except Exception as exc:
            last_err = str(exc)
        time.sleep(0.1)
    raise RuntimeError(f"router-go did not become ready with healthy workers at {router_url}: {last_err}")


def _build_chat_payload(req_index: int, prefix_pool_size: int) -> dict[str, Any]:
    bucket = req_index % max(1, prefix_pool_size)
    # Long deterministic shared system prefix (>128 estimated tokens) to exercise
    # disaggregated routing and radix/prefix KV cache affinity reuse.
    shared_prefix = (
        f"You are AetherStack serving workload bucket-{bucket}. "
        + " ".join(f"context_block_{bucket}_{i}" for i in range(96))
    )
    return {
        "model": "aetherstack-synthetic-mock",
        "messages": [
            {"role": "system", "content": shared_prefix},
            {"role": "user", "content": f"Synthetic benchmark request #{req_index}: summarize prefix reuse."},
        ],
        "max_tokens": 16,
        "temperature": 0.0,
    }


def _send_chat_request(
    router_url: str,
    service_token: str,
    req_index: int,
    prefix_pool_size: int,
    timeout_s: float,
) -> dict[str, Any]:
    trace_id = secrets.token_hex(16)
    span_id = secrets.token_hex(8)
    traceparent = f"00-{trace_id}-{span_id}-01"
    payload = _build_chat_payload(req_index, prefix_pool_size)
    data = json.dumps(payload).encode("utf-8")
    headers = {
        "Content-Type": "application/json",
        "traceparent": traceparent,
    }
    if service_token:
        headers["X-AetherStack-Service-Token"] = service_token

    req = urllib.request.Request(
        f"{router_url}/v1/chat/completions",
        data=data,
        headers=headers,
        method="POST",
    )
    t0 = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            _ = resp.read()
            latency_ms = (time.perf_counter() - t0) * 1000.0
            echoed_trace = (resp.headers.get("X-AetherStack-Trace-Id") or "").strip().lower()
            prefix_hit = (resp.headers.get("X-AetherStack-Prefix-Hit") or "").strip().lower() == "true"
            return {
                "ok": 200 <= resp.status < 300,
                "status": resp.status,
                "latency_ms": latency_ms,
                "prefix_hit": prefix_hit,
                "trace_echoed": echoed_trace == trace_id,
            }
    except urllib.error.HTTPError as exc:
        _ = exc.read()
        latency_ms = (time.perf_counter() - t0) * 1000.0
        return {
            "ok": False,
            "status": exc.code,
            "latency_ms": latency_ms,
            "prefix_hit": False,
            "trace_echoed": False,
        }
    except Exception:
        latency_ms = (time.perf_counter() - t0) * 1000.0
        return {
            "ok": False,
            "status": 0,
            "latency_ms": latency_ms,
            "prefix_hit": False,
            "trace_echoed": False,
        }


def _send_rlvr_probe(
    router_url: str,
    service_token: str,
    probe_index: int,
    timeout_s: float,
) -> dict[str, Any]:
    payload = {"rollout_id": f"rlvr-load-{probe_index}", "batch_size": 4}
    data = json.dumps(payload).encode("utf-8")
    headers = {"Content-Type": "application/json"}
    if service_token:
        headers["X-AetherStack-Service-Token"] = service_token

    req = urllib.request.Request(
        f"{router_url}/v1/rlvr/lease",
        data=data,
        headers=headers,
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            body = json.loads(resp.read().decode("utf-8"))
            return {
                "ok": resp.status == 200,
                "preempted": bool(body.get("preempted", False)),
                "admitted": bool(body.get("admitted", False)),
            }
    except Exception:
        return {"ok": False, "preempted": False, "admitted": False}


def run_benchmark(
    router_url: str,
    service_token: str,
    total_requests: int,
    concurrency: int,
    rlvr_probes: int,
    prefix_pool_size: int,
    timeout_s: float,
    spawn_local: bool,
) -> dict[str, Any]:
    chat_results: list[dict[str, Any]] = []
    rlvr_results: list[dict[str, Any]] = []

    start = time.perf_counter()
    max_workers = max(2, concurrency + min(4, rlvr_probes))
    with concurrent.futures.ThreadPoolExecutor(max_workers=max_workers) as pool:
        chat_futures = [
            pool.submit(_send_chat_request, router_url, service_token, i, prefix_pool_size, timeout_s)
            for i in range(total_requests)
        ]
        rlvr_futures = [
            pool.submit(_send_rlvr_probe, router_url, service_token, j, timeout_s)
            for j in range(rlvr_probes)
        ]
        for fut in concurrent.futures.as_completed(chat_futures):
            chat_results.append(fut.result())
        for fut in concurrent.futures.as_completed(rlvr_futures):
            rlvr_results.append(fut.result())
    elapsed_s = max(1e-6, time.perf_counter() - start)

    succeeded = sum(1 for r in chat_results if r["ok"])
    failed = total_requests - succeeded
    latencies = sorted(r["latency_ms"] for r in chat_results if r["ok"])
    prefix_hits = sum(1 for r in chat_results if r["ok"] and r["prefix_hit"])
    trace_ids_echoed = sum(1 for r in chat_results if r["ok"] and r["trace_echoed"])
    rlvr_preemptions = sum(1 for r in rlvr_results if r["ok"] and r["preempted"])
    rlvr_admitted = sum(1 for r in rlvr_results if r["ok"] and r["admitted"])

    return {
        "total_requests": total_requests,
        "succeeded": succeeded,
        "failed": failed,
        "throughput_rps": round(succeeded / elapsed_s, 2),
        "p50_ms": _percentile(latencies, 50.0),
        "p95_ms": _percentile(latencies, 95.0),
        "p99_ms": _percentile(latencies, 99.0),
        "prefix_hit_rate": round(prefix_hits / succeeded, 4) if succeeded > 0 else 0.0,
        "rlvr_preemptions_observed": rlvr_preemptions,
        "trace_ids_echoed": trace_ids_echoed,
        "synthetic_benchmark": True,
        "production_authorized": False,
        "metadata": {
            "router_url": router_url,
            "spawn_local": spawn_local,
            "concurrency": concurrency,
            "prefix_pool_size": prefix_pool_size,
            "rlvr_probes_sent": rlvr_probes,
            "rlvr_admitted": rlvr_admitted,
            "elapsed_s": round(elapsed_s, 3),
        },
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Synthetic load-test harness for AetherStack router-go.")
    parser.add_argument("--router-url", default="http://127.0.0.1:8090", help="Target router-go base URL (ignored when --spawn-local is set)")
    parser.add_argument("--service-token", default=os.getenv("AETHERSTACK_ROUTER_TOKEN", ""), help="Optional X-AetherStack-Service-Token header value")
    parser.add_argument("--requests", type=int, default=100, help="Number of concurrent /v1/chat/completions requests")
    parser.add_argument("--concurrency", type=int, default=8, help="Concurrent chat worker threads")
    parser.add_argument("--rlvr-probes", type=int, default=None, help="Number of concurrent /v1/rlvr/lease probes (default: max(8, requests // 4))")
    parser.add_argument("--prefix-pool-size", type=int, default=6, help="Distinct shared prompt prefixes to exercise KV prefix cache hits")
    parser.add_argument("--timeout", type=float, default=10.0, help="Per-request HTTP timeout in seconds")
    parser.add_argument("--spawn-local", action="store_true", help="Build and start local router-go with a deterministic mock OpenAI backend")
    parser.add_argument("--mock-latency-ms", type=float, default=4.0, help="Simulated per-request latency (ms) in --spawn-local mock backend")
    parser.add_argument("--output", default="", help="Optional path to write JSON summary")
    args = parser.parse_args(argv)

    if args.requests <= 0:
        raise SystemExit("--requests must be > 0")
    if args.concurrency <= 0:
        raise SystemExit("--concurrency must be > 0")
    rlvr_probes = args.rlvr_probes if args.rlvr_probes is not None else max(8, args.requests // 4)

    if not args.spawn_local:
        summary = run_benchmark(
            router_url=args.router_url.rstrip("/"),
            service_token=args.service_token,
            total_requests=args.requests,
            concurrency=args.concurrency,
            rlvr_probes=rlvr_probes,
            prefix_pool_size=args.prefix_pool_size,
            timeout_s=args.timeout,
            spawn_local=False,
        )
    else:
        go_binary = os.getenv("AETHERSTACK_GO_BINARY") or shutil.which("go")
        if not go_binary:
            raise SystemExit("Go toolchain not found; install Go or set AETHERSTACK_GO_BINARY")

        mock_port = _find_free_port()
        router_port = _find_free_port()
        mock_url = f"http://127.0.0.1:{mock_port}"
        router_url = f"http://127.0.0.1:{router_port}"
        service_token = secrets.token_urlsafe(36)

        mock_server, _ = _start_mock_openai_server(mock_port, args.mock_latency_ms)
        proc: subprocess.Popen[bytes] | None = None
        try:
            with tempfile.TemporaryDirectory(prefix="aetherstack-loadtest-") as tmp:
                router_bin = Path(tmp) / "router-go"
                subprocess.run(
                    [go_binary, "build", "-o", str(router_bin), "."],
                    cwd=ROOT / "services/router-go",
                    check=True,
                )
                env = os.environ.copy()
                env["AETHERSTACK_AUTH_MODE"] = "local"
                env["AETHERSTACK_ROUTER_TOKEN"] = service_token
                proc = subprocess.Popen(
                    [
                        str(router_bin),
                        "--addr", f"127.0.0.1:{router_port}",
                        "--prefill-workers", "4",
                        "--decode-workers", "4",
                        "--rdma-gbps", "400",
                        "--chat-upstreams", mock_url,
                        "--chat-max-in-flight", str(max(16, args.concurrency)),
                        "--chat-max-queued", str(max(64, args.requests)),
                        "--chat-health-path", "/health",
                        "--chat-health-interval", "250ms",
                        "--chat-health-timeout", "150ms",
                    ],
                    env=env,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
                _wait_for_router(router_url)
                summary = run_benchmark(
                    router_url=router_url,
                    service_token=service_token,
                    total_requests=args.requests,
                    concurrency=args.concurrency,
                    rlvr_probes=rlvr_probes,
                    prefix_pool_size=args.prefix_pool_size,
                    timeout_s=args.timeout,
                    spawn_local=True,
                )
        finally:
            if proc is not None and proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
            mock_server.shutdown()
            mock_server.server_close()

    rendered = json.dumps(summary, indent=2)
    if args.output:
        Path(args.output).write_text(rendered + "\n", encoding="utf-8")
    print(rendered)
    return 0 if summary["failed"] == 0 and summary["succeeded"] == summary["total_requests"] else 1


if __name__ == "__main__":
    sys.exit(main())
