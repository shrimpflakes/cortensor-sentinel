# Cortensor Sentinel (`cortensor-sentinel`)

**Inspectable Cortensor Router Diagnostics & Policy-Gated Session Failover Agent built on the OpenMinion `0.1` Python SDK.**

Built for **Cortensor Hackathon #5** (*Mainnet Full Alpha Builder Round*). `Cortensor Sentinel` helps Cortensor node operators and builders automatically detect `EMPTY_URN_CONTENT` (`urn:blob` off-chain result stalls) across Router session pools, verify runtime health probes, quarantine stalled sessions behind human-in-the-loop OpenMinion policy approval, audit failover state via a bounded subagent, and emit a Pydantic-validated SRE report.

- **Narrated Demo Video (YouTube, 2m13s, 1080p)**: https://youtu.be/dQAsycVyH1M
- **GitHub Repository**: https://github.com/shrimpflakes/cortensor-sentinel

---

## Architecture & OpenMinion SDK Workflow

```mermaid
flowchart LR
    A["1. APIRuntime Bootstrap<br/>runtime_posture()"] --> B["2. Triage Agent<br/>@tool(READ_ONLY) + Session Memory"]
    B --> C["3. Failover Operator Agent<br/>Policy-Gated @tool + approval_callback"]
    C --> D["4. Bounded Subagent<br/>subagent(timeout=60s) Audit"]
    D --> E["5. Report Emitter Agent<br/>output_type=SentinelTriageReport"]
```

### Core OpenMinion `0.1` Building Blocks Exercised
1. **Shared Application Runtime (`APIRuntime`)**: Single `APIRuntime.from_config_path` shared cleanly across 5 specialized `Agent` stages with isolated `--home-root` and `--data-root`.
2. **Read-Only vs. Policy-Gated `@tool` Contracts**:
   - `inspect_router_sessions` & `verify_cortensor_health_probes` (`@tool(min_scope="READ_ONLY", idempotent=True)`) run without confirmation prompts.
   - `quarantine_stalled_session` (bare `@tool`) triggers OpenMinion's Action Policy confirmation. The workflow exercises **both** a denied turn (proving zero state mutation) and a single-shot `allow_once` callback turn.
3. **Durable Session Continuity & Isolation**: Exercises multi-turn memory recall on `cortensor-incident-001` alongside clean context isolation on `cortensor-isolated-check`.
4. **Bounded Delegation (`subagent`)**: Spawns `post-failover-auditor` with `timeout_seconds=60` to verify cluster audit logs.
5. **Typed Structured Output (`output_type`)**: Enforces `SentinelTriageReport` Pydantic validation while catching `ProviderError`, `TurnTimeoutError`, and `AgentOutputValidationError`.
6. **Dual-Protocol Real Neural Inference**: Works out-of-the-box with an embedded real HuggingFace LLM gateway (`Qwen/Qwen2.5-0.5B-Instruct` serving both **Cortensor Router `/api/v2/completions`** and **OpenAI/Portal `/v1/chat/completions`**), or connects directly to live Cortensor Portal / Router / OpenAI endpoints.

---

## Quick Start (100% Reproducible)

### 1. Setup Environment
```bash
git clone https://github.com/shrimpflakes/cortensor-sentinel.git
cd cortensor-sentinel
python -m venv .venv
# Windows PowerShell:
.venv\Scripts\Activate.ps1
# Linux / macOS:
# source .venv/bin/activate

pip install -e ./openminion-upstream
pip install -e ".[local-model,dev]"
```

### 2. Run Unit & SDK Regression Tests
```bash
pytest tests/test_sentinel_unit.py -v
pytest openminion-upstream/tests/test_cortensor_router_bugfixes.py -v
```

### 3. Run End-to-End with Real Neural Model (Zero Paid Keys Needed)
```bash
# Mode A: OpenAI / Cortensor Portal compatible protocol (/v1/chat/completions)
cortensor-sentinel --spawn-local-llm --provider openai

# Mode B: Direct Cortensor Router protocol (/api/v2/completions)
cortensor-sentinel --spawn-local-llm --provider cortensor
```

### 4. Run Against Live Cortensor Portal or Router Node
```bash
export CORTENSOR_API_KEY="your-portal-or-router-key"
openminion setup --provider cortensor-portal --model oss-20b --config ./live_agents.json --no-chat
cortensor-sentinel --config ./live_agents.json
```

---

## Hackathon Submission Docs & Bonus Fix Patch

- **Building Blocks Tested & Product Feedback (`What We Learned`)**: [`docs/BUILDING_BLOCKS_TESTED.md`](docs/BUILDING_BLOCKS_TESTED.md)
- **Upstream OpenMinion Bug Issue Reported**: https://github.com/openminion/openminion/issues/1030
- **Substantive Fix Branch (`8 passed` in `pytest`)**: https://github.com/shrimpflakes/openminion/tree/fix/cortensor-router-setup-probes-and-tools
- **Original OpenMinion Bug Reports & Substantive Fix Patch**: [`docs/BUG_REPORTS_AND_FIX_PRS.md`](docs/BUG_REPORTS_AND_FIX_PRS.md) & [`patches/0001-fix-cortensor-router-setup-probes-and-tool-turns.patch`](patches/0001-fix-cortensor-router-setup-probes-and-tool-turns.patch)
- **Latest Verified Run Artifact**: [`artifacts/latest_sentinel_run.json`](artifacts/latest_sentinel_run.json)
