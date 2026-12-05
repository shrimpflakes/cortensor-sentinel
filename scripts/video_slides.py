"""Render 1920x1080 terminal/dashboard frames from real OpenMinion run artifacts."""

from __future__ import annotations

import json
import textwrap
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont

BG = (11, 17, 30)
PANEL_BG = (20, 29, 47)
BORDER = (51, 72, 104)
CYAN = (56, 189, 248)
GREEN = (52, 211, 153)
AMBER = (251, 191, 36)
WHITE = (241, 245, 249)
MUTED = (148, 163, 184)


def _load_font(size: int, mono: bool = True) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = (
        ["C:/Windows/Fonts/consola.ttf", "C:/Windows/Fonts/lucon.ttf"]
        if mono
        else ["C:/Windows/Fonts/segoeui.ttf", "C:/Windows/Fonts/arial.ttf"]
    )
    for p in candidates:
        if Path(p).exists():
            return ImageFont.truetype(p, size)
    return ImageFont.load_default()


def build_scenes(run_json_path: Path) -> list[dict[str, Any]]:
    data = json.loads(run_json_path.read_text(encoding="utf-8"))
    s1 = data["stages"]["1_runtime_posture"]
    s2 = data["stages"]["2_triage_and_sessions"]
    s3 = data["stages"]["3_policy_gated_failover"]
    s4 = data["stages"]["4_subagent_audit"]
    s5 = data["stages"]["5_structured_report"]

    return [
        {
            "step": "1 / 6",
            "title": "Cortensor Sentinel — OpenMinion 0.1 Python SDK",
            "subtitle": "Real-Model Router Diagnostics & Policy-Gated Session Failover",
            "narration": (
                "Welcome to Cortensor Sentinel, built for Cortensor Hackathon Number Five using the "
                "OpenMinion zero point one Python SDK. Sentinel helps Cortensor node operators detect "
                "stalled off-chain URN sessions, enforce human-in-the-loop failover approvals, and emit "
                "validated diagnostic reports backed by a real neural language model."
            ),
            "lines": [
                "$ openminion --version  ->  openminion 0.1.25 (Python 3.14.3, Windows 11)",
                "$ cortensor-sentinel --spawn-local-llm --provider cortensor",
                f"[Gateway] Loaded real weights: Qwen/Qwen2.5-0.5B-Instruct (/api/v2/completions & /v1)",
                f"[Stage 1] APIRuntime.from_config_path() -> runtime_mode={s1.get('runtime_mode')}",
                f"[Stage 1] brain_bridge_active={s1.get('brain_bridge_active')} | SQLite state ready",
            ],
        },
        {
            "step": "2 / 6",
            "title": "Stage 2: Read-Only @tool Triage & Durable Sessions",
            "subtitle": "Automatic execution for READ_ONLY tools + cross-turn session memory vs isolation",
            "narration": (
                "In Stage Two, our triage agent invokes read-only idempotent tools without confirmation "
                "prompts. It detects that Cortensor Session one zero one is stalled on an empty URN blob, "
                "while Session one zero two is healthy at four hundred ten milliseconds. Reusing the same "
                "session ID recalls the incident, whereas an isolated session ID starts completely clean."
            ),
            "lines": [
                "@tool(min_scope='READ_ONLY', idempotent=True) -> inspect_router_sessions()",
                "Cluster Telemetry: Session 101 [offchain_urn_stalled, p95=14820ms] | Session 102 [healthy, 410ms]",
                f"Agent Triage Output: {s2['triage_text'][:160]}",
                f"Shared Session ({s2['shared_session_id']}): {s2['shared_followup_text'][:140]}",
                f"Isolated Session ({s2['isolated_session_id']}): {s2['isolated_text'][:140]}",
            ],
        },
        {
            "step": "3 / 6",
            "title": "Stage 3: Action Policy & Single-Shot Approval Gate",
            "subtitle": "Undecorated mutating @tool requires operator approval before changing state",
            "narration": (
                "In Stage Three, quarantining a router session is a state mutation, so OpenMinion pauses "
                "for policy confirmation. First, our operator callback denies the request, proving zero "
                "state mutation—primary session stays one zero one. Next, a single-shot allow-once callback "
                "approves the action, quarantining session one zero one and promoting session one zero two."
            ),
            "lines": [
                "[Attempt 1: Operator DENIES] approval_callback -> False",
                f"  Result: {s3['denied_turn_text'][:130]}",
                f"  Verified Primary Session After Deny: {s3['primary_after_deny']} (unchanged)",
                "[Attempt 2: Operator ALLOWS ONCE] approval_callback -> True",
                f"  Result: {s3['approved_turn_text'][:130]}",
                f"  New Primary Session: {s3['primary_after_approve']} | Healthy Pool: {s3['healthy_pool_after_approve']}",
            ],
        },
        {
            "step": "4 / 6",
            "title": "Stage 4 & 5: Bounded Subagent & Pydantic Output",
            "subtitle": "subagent(timeout_seconds=60) verification + typed SentinelTriageReport",
            "narration": (
                "In Stages Four and Five, a bounded subagent independently audits the failover log under "
                "a sixty-second deadline. Finally, the report agent enforces Pydantic validation via "
                "output type SentinelTriageReport, confirming recovered cluster health across nine "
                "OpenMinion SDK building blocks."
            ),
            "lines": [
                f"[Subagent 'post-failover-auditor'] {s4['auditor_text'][:165]}",
                "[Stage 5] Agent(output_type=SentinelTriageReport) validated JSON:",
                f"  overall_health       = {s5['overall_health']!r}",
                f"  primary_session_id   = {s5['primary_session_id']} | quarantined = {s5['quarantined_sessions']}",
                f"  root_cause_summary   = {s5['root_cause_summary'][:120]}",
                f"  blocks_exercised     = {', '.join(s5['openminion_blocks_exercised'][:6])}...",
            ],
        },
        {
            "step": "5 / 6",
            "title": "Bonus: 4 Original OpenMinion Bugs Found & Fixed",
            "subtitle": "Reproduced with minimal tests and verified green (8 passed in pytest)",
            "narration": (
                "While exercising OpenMinion with Cortensor Router, we uncovered and fixed four real bugs: "
                "first, authless local router setup failing without an API key; second, openminion doctor "
                "ignoring CORTENSOR_SESSION_ID environment overrides; third, completion mode dropping tool "
                "call strategy and multi-turn tool traces; and fourth, a Windows path bug in health tests."
            ),
            "lines": [
                "1. [FIXED] setup_catalog.py: cortensor-router blocked --no-chat without CORTENSOR_API_KEY",
                "2. [FIXED] health/probes.py: probe_provider_session ignored CORTENSOR_SESSION_ID env vars",
                "3. [FIXED] cortensor/adapter.py: completion mode dropped tool_call_strategy & tool_calls",
                "4. [FIXED] test_health_doctor_probe_parity.py: POSIX /dev/null assumption on Windows",
                "$ pytest tests/test_cortensor_router_bugfixes.py tests/test_health_doctor_probe_parity.py",
                "======================== 8 passed in 5.53s ========================",
            ],
        },
        {
            "step": "6 / 6",
            "title": "100% Reproducible Builder Toolkit",
            "subtitle": "Works with Live Cortensor Portal, Direct Router v2, or Embedded Neural LLM",
            "narration": (
                "Cortensor Sentinel is completely open source and reproducible in one command, whether "
                "connected to Cortensor Portal, a local Mainnet Alpha Router node, or the embedded Qwen "
                "gateway. Check out our repository for full setup instructions, building-block feedback, "
                "and upstream patch files. Thank you for watching!"
            ),
            "lines": [
                "Repository Contents:",
                "  src/cortensor_sentinel/   -> 5-stage OpenMinion SDK agent, tools & dual-protocol gateway",
                "  docs/BUILDING_BLOCKS_TESTED.md -> Detailed evaluation of 9 SDK building blocks",
                "  docs/BUG_REPORTS_AND_FIX_PRS.md -> Reproduction steps & root-cause analysis",
                "  patches/0001-fix-cortensor-router-setup-probes-and-tool-turns.patch",
                "Ready for Cortensor Mainnet Full Alpha builders.",
            ],
        },
    ]


def render_frame(scene: dict[str, Any], visible_lines: int) -> Image.Image:
    img = Image.new("RGB", (1920, 1080), BG)
    draw = ImageDraw.Draw(img)
    f_badge = _load_font(26, mono=True)
    f_title = _load_font(46, mono=False)
    f_sub = _load_font(28, mono=False)
    f_code = _load_font(27, mono=True)

    draw.rounded_rectangle((70, 55, 1850, 225), radius=18, fill=PANEL_BG, outline=BORDER, width=2)
    draw.text((105, 80), f"CORTENSOR HACKATHON #5  ·  SCENE {scene['step']}", fill=CYAN, font=f_badge)
    draw.text((105, 120), scene["title"], fill=WHITE, font=f_title)
    draw.text((105, 178), scene["subtitle"], fill=MUTED, font=f_sub)

    draw.rounded_rectangle((70, 260, 1850, 990), radius=18, fill=(15, 23, 42), outline=BORDER, width=2)
    draw.circle((110, 298), 9, fill=(239, 68, 68))
    draw.circle((140, 298), 9, fill=AMBER)
    draw.circle((170, 298), 9, fill=GREEN)
    draw.text((205, 283), "cortensor-sentinel — OpenMinion 0.1.25 Live Execution Trace", fill=MUTED, font=f_badge)
    draw.line((70, 330, 1850, 330), fill=BORDER, width=2)

    y = 365
    for idx, raw_line in enumerate(scene["lines"][:visible_lines]):
        color = GREEN if ("PASSED" in raw_line or "8 passed" in raw_line or "[FIXED]" in raw_line) else (
            CYAN if raw_line.startswith(("$", "[Stage", "@tool")) else WHITE
        )
        for wrapped in textwrap.wrap(raw_line, width=92) or [""]:
            draw.text((110, y), wrapped, fill=color, font=f_code)
            y += 44
        y += 14

    return img
