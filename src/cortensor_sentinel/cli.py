"""CLI entrypoint for Cortensor Sentinel (supports live Cortensor Router/Portal or embedded Qwen2.5 LLM)."""

from __future__ import annotations

import argparse
import json
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from .workflow import run_sentinel_workflow


def _find_free_port(preferred: int = 18080) -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        if s.connect_ex(("127.0.0.1", preferred)) != 0:
            return preferred
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def write_provider_config(
    config_path: Path,
    *,
    workspace_dir: Path,
    provider: str,
    base_url: str,
    model_name: str,
) -> Path:
    payload: dict[str, object] = {
        "agents": {
            "sentinel": {
                "name": "sentinel",
                "provider": provider,
                "default_channel": "console",
            }
        },
        "default_agent": "sentinel",
        "enabled_channels": ["console"],
        "enabled_plugins": ["validate"],
        "runtime": {"log_level": "WARNING"},
        "storage": {"path": str(workspace_dir / ".om_runtime" / "state" / "sentinel.db")},
        "providers": {
            "cortensor": {
                "api_key": "",
                "api_key_env": "CORTENSOR_API_KEY",
                "api_mode": "cortensor_completion",
                "base_url": base_url,
                "http_connection_reuse_enabled": True,
                "model": model_name,
                "prompt_type": 1,
                "session_id": 102,
                "session_ids": [102, 205],
                "session_pool": "auto",
                "tool_call_strategy": "hybrid",
                "timeout_seconds": 60,
                "precommit_timeout_seconds": 20,
            },
            "openai": {
                "api_key": "local-sentinel-key",
                "api_key_env": "OPENAI_API_KEY",
                "base_url": base_url,
                "http_connection_reuse_enabled": True,
                "model": model_name,
                "tool_call_strategy": "hybrid",
                "timeout_seconds": 60,
            },
        },
    }
    config_path.parent.mkdir(parents=True, exist_ok=True)
    config_path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return config_path


def _start_embedded_gateway(port: int, model_id: str, log_path: Path) -> subprocess.Popen[bytes]:
    log_fh = open(log_path, "w", encoding="utf-8")
    proc = subprocess.Popen(
        [sys.executable, "-m", "cortensor_sentinel.local_llm_gateway", "--port", str(port), "--model", model_id],
        stdout=log_fh,
        stderr=subprocess.STDOUT,
    )
    client = httpx.Client(trust_env=False, timeout=2.0)
    try:
        deadline = time.time() + 60.0
        while time.time() < deadline:
            if proc.poll() is not None:
                raise RuntimeError(f"Gateway exited prematurely with code {proc.returncode}")
            try:
                r = client.get(f"http://127.0.0.1:{port}/health")
                if r.status_code == 200:
                    return proc
            except Exception:
                time.sleep(0.3)
    finally:
        client.close()
    proc.terminate()
    raise RuntimeError("Embedded real-LLM gateway failed to become healthy within 60s")


def main() -> int:
    os.environ["NO_PROXY"] = "127.0.0.1,localhost"
    os.environ["no_proxy"] = "127.0.0.1,localhost"
    for _proxy_var in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy"):
        os.environ.pop(_proxy_var, None)
    parser = argparse.ArgumentParser(description="Cortensor Sentinel — OpenMinion 0.1 SDK Agent")
    parser.add_argument("--config", default="", help="Optional existing OpenMinion agents.json path")
    parser.add_argument("--provider", choices=("cortensor", "openai"), default="openai")
    parser.add_argument("--base-url", default="", help="Router or Portal URL if not spawning embedded LLM")
    parser.add_argument("--model", default="Qwen/Qwen2.5-0.5B-Instruct", help="Model ID")
    parser.add_argument("--spawn-local-llm", action="store_true", help="Boot local HuggingFace Qwen2.5 gateway")
    parser.add_argument("--workspace", default=".", help="Workspace directory for runtime state & artifacts")
    args = parser.parse_args()

    console = Console()
    ws = Path(args.workspace).resolve()
    server: subprocess.Popen[bytes] | None = None

    try:
        if args.config:
            cfg_path = Path(args.config).resolve()
        else:
            port = _find_free_port(18080)
            if args.spawn_local_llm:
                console.print(f"[bold cyan]Booting real neural LLM gateway ({args.model}) on 127.0.0.1:{port}...[/]")
                (ws / "artifacts").mkdir(parents=True, exist_ok=True)
                server = _start_embedded_gateway(port, args.model, ws / "artifacts" / "gateway.log")
            endpoint = args.base_url or (
                f"http://127.0.0.1:{port}/api/v2/completions"
                if args.provider == "cortensor"
                else f"http://127.0.0.1:{port}/v1"
            )
            cfg_path = write_provider_config(
                ws / ".om_runtime" / "agents.json",
                workspace_dir=ws,
                provider=args.provider,
                base_url=endpoint,
                model_name=args.model,
            )

        console.print(Panel.fit("[bold green]Cortensor Sentinel[/] · Executing 5-Stage OpenMinion 0.1 SDK Workflow"))
        summary = run_sentinel_workflow(config_path=cfg_path, workspace_dir=ws, agent_id="sentinel")

        out_file = ws / "artifacts" / "latest_sentinel_run.json"
        out_file.parent.mkdir(parents=True, exist_ok=True)
        out_file.write_text(json.dumps(summary, indent=2), encoding="utf-8")

        rep = summary["stages"]["5_structured_report"]
        tbl = Table(title="Cortensor Sentinel Triage Outcome (Validated via OpenMinion)")
        tbl.add_column("Field", style="cyan", no_wrap=True)
        tbl.add_column("Value", style="white")
        tbl.add_row("Overall Health", str(rep["overall_health"]))
        tbl.add_row("New Primary Session", str(rep["primary_session_id"]))
        tbl.add_row("Quarantined Sessions", str(rep["quarantined_sessions"]))
        tbl.add_row("Root Cause", str(rep["root_cause_summary"]))
        tbl.add_row("Recommended Action", str(rep["recommended_operator_action"]))
        tbl.add_row("Artifact Saved", str(out_file))
        console.print(tbl)
        return 0
    finally:
        if server is not None and server.poll() is None:
            server.terminate()
            try:
                server.wait(timeout=5)
            except Exception:
                server.kill()
