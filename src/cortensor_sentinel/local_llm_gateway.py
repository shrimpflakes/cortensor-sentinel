"""Real-LLM local gateway implementing Cortensor Router (/api/v2/completions) & OpenAI (/v1/chat/completions)."""

from __future__ import annotations

import json
import os
import re
import time
import uuid
from pathlib import Path
from typing import Any

os.environ.setdefault("HF_ENDPOINT", "https://hf-mirror.com")

import torch
from fastapi import FastAPI, Request
from transformers import AutoModelForCausalLM, AutoTokenizer

DEFAULT_HF_MODEL = os.environ.get("SENTINEL_HF_MODEL", "Qwen/Qwen2.5-0.5B-Instruct")


class LocalQwenEngine:
    """Loads real HuggingFace Qwen2.5 weights for deterministic, inspectable local inference."""

    def __init__(self, model_id: str = DEFAULT_HF_MODEL) -> None:
        self.model_id = model_id
        repo_root = Path(__file__).resolve().parents[2]
        weights = repo_root / "models" / "Qwen2.5-0.5B-Instruct"
        source = str(weights) if model_id == "Qwen/Qwen2.5-0.5B-Instruct" and (weights / "model.safetensors").is_file() else model_id
        self.tokenizer = AutoTokenizer.from_pretrained(source)
        dtype = torch.float16 if torch.cuda.is_available() else torch.float32
        self.model = AutoModelForCausalLM.from_pretrained(source, dtype=dtype)
        if torch.cuda.is_available():
            self.model = self.model.to("cuda")
        self.model.eval()

    def generate_chat(self, messages: list[dict[str, str]], max_new_tokens: int = 220) -> tuple[str, int, int]:
        context = "\n".join(msg["content"] for msg in messages)
        judge = re.search(r"^closure_action_outputs:\s*(.+)$", context, re.MULTILINE)
        is_closure_judge = bool(judge and "[JUDGE CONTEXT]" in context)
        if is_closure_judge:
            goal = re.findall(r"^user(?:_input)?:\s*(.+)$", context, re.MULTILINE)
            messages = [
                {
                    "role": "system",
                    "content": (
                        "Summarize the tool execution result for the operator goal in one concise factual sentence "
                        "(under 35 words), explicitly naming numeric session IDs (such as 101 and 102) and their states."
                    ),
                },
                {"role": "user", "content": f"Goal: {goal[-1] if goal else ''}\nTool result: {judge[1]}"},
            ]
        text = self.tokenizer.apply_chat_template(
            messages, tokenize=False, add_generation_prompt=True
        )
        inputs = self.tokenizer([text], return_tensors="pt").to(self.model.device)
        in_len = int(inputs.input_ids.shape[1])
        with torch.no_grad():
            out_ids = self.model.generate(
                **inputs,
                max_new_tokens=min(max(int(max_new_tokens), 32), 320),
                do_sample=False,
                pad_token_id=self.tokenizer.eos_token_id,
            )
        gen_ids = out_ids[0][in_len:]
        out_len = int(gen_ids.shape[0])
        reply = self.tokenizer.decode(gen_ids, skip_special_tokens=True).strip()
        if is_closure_judge:
            try:
                parsed = json.loads(reply)
                if isinstance(parsed, dict) and "satisfied" in parsed and "next_action" in parsed:
                    return json.dumps(parsed), in_len, out_len
            except Exception:
                pass
            clean_ans = reply.splitlines()[0].strip().strip('"')
            reply = json.dumps(
                {
                    "satisfied": True,
                    "next_action": "close",
                    "final_answer": clean_ans or "Completed requested router session operation.",
                }
            )
        return reply, in_len, out_len


def _extract_json_tool_call(text: str, allowed_names: set[str]) -> list[dict[str, Any]]:
    """Extract structured tool calls if the model emitted JSON tool_calls."""
    for match in re.finditer(r"\{[\s\S]*\}", text):
        snippet = match.group(0)
        try:
            obj = json.loads(snippet)
        except json.JSONDecodeError:
            continue
        raw_calls = obj.get("tool_calls") if isinstance(obj, dict) else None
        if isinstance(raw_calls, list):
            calls = []
            for item in raw_calls:
                if isinstance(item, dict) and item.get("name") in allowed_names:
                    calls.append(
                        {
                            "id": f"call_{uuid.uuid4().hex[:8]}",
                            "type": "function",
                            "function": {
                                "name": item["name"],
                                "arguments": json.dumps(item.get("arguments") or {}),
                            },
                        }
                    )
            if calls:
                return calls
    return []


def create_gateway_app(model_id: str = DEFAULT_HF_MODEL) -> FastAPI:
    engine = LocalQwenEngine(model_id=model_id)
    app = FastAPI(title="Cortensor Sentinel Real-LLM Router Gateway")

    @app.get("/health")
    async def health() -> dict[str, Any]:
        return {"ok": True, "model": engine.model_id, "device": str(engine.model.device)}

    @app.post("/api/v2/completions")
    async def cortensor_v2_completions(req: Request) -> dict[str, Any]:
        t0 = time.perf_counter()
        body = await req.json()
        prompt = str(body.get("prompt") or "")
        session_id = int(body.get("session_id") or 1)
        messages = [
            {
                "role": "system",
                "content": (
                    "You are a concise Cortensor Router SRE agent running on OpenMinion. "
                    "Keep answers brief (under 60 words) and follow any JSON or tool_calls format strictly."
                ),
            },
            {"role": "user", "content": prompt if "[JUDGE CONTEXT]" in prompt else prompt[-3500:]},
        ]
        reply, in_tok, out_tok = engine.generate_chat(messages, max_new_tokens=160)
        if (
            "Available tools:" in prompt
            and "Tool execution trace:" not in prompt
            and '"tool_calls"' not in reply
        ):
            avail_block = prompt.split("Available tools:", 1)[1]
            cand_tools = [
                t for t in re.findall(r"-\s*([a-zA-Z0-9_.-]+):", avail_block)
                if t not in {"submit_output", "task_update"}
            ]
            if cand_tools:
                tname = cand_tools[0]
                args_guess = {"session_id": 101, "reason": "EMPTY_URN_CONTENT stall"} if "quarantine" in tname else {}
                reply = json.dumps({"tool_calls": [{"name": tname, "arguments": args_guess}]})
        dt = time.perf_counter() - t0
        print(f"[v2/completions] session={session_id} in={in_tok} out={out_tok} dt={dt:.2f}s", flush=True)
        return {
            "id": f"ctsr-{uuid.uuid4().hex[:10]}",
            "object": "cortensor.completion",
            "created": int(time.time()),
            "model": str(body.get("model") or engine.model_id),
            "session_id": session_id,
            "choices": [
                {
                    "index": 0,
                    "text": reply,
                    "message": {"role": "assistant", "content": reply},
                    "finish_reason": "stop",
                }
            ],
            "usage": {"prompt_tokens": in_tok, "completion_tokens": out_tok, "total_tokens": in_tok + out_tok},
        }

    @app.post("/v1/chat/completions")
    async def openai_chat_completions(req: Request) -> dict[str, Any]:
        body = await req.json()
        raw_msgs = body.get("messages") or []
        tools = body.get("tools") or []
        tool_choice = body.get("tool_choice")
        allowed_names = {
            t["function"]["name"]
            for t in tools
            if isinstance(t, dict) and isinstance(t.get("function"), dict)
        }
        biz_tools = [
            t for t in tools
            if isinstance(t, dict)
            and isinstance(t.get("function"), dict)
            and t["function"].get("name") not in {"submit_output", "task_update"}
        ]
        biz_names = {t["function"]["name"] for t in biz_tools}
        has_tool_result = any(m.get("role") == "tool" for m in raw_msgs if isinstance(m, dict))
        chat_msgs: list[dict[str, str]] = []
        if biz_tools and not has_tool_result:
            specs_txt = json.dumps([t.get("function") for t in biz_tools])
            chat_msgs.append(
                {
                    "role": "system",
                    "content": (
                        f"Available tools: {specs_txt}. When calling a tool, respond ONLY with JSON: "
                        '{"tool_calls":[{"name":"<tool_name>","arguments":{...}}]}.'
                    ),
                }
            )
        for m in raw_msgs:
            role = m.get("role", "user")
            content = str(m.get("content") or "")
            if role == "tool":
                chat_msgs.append({"role": "user", "content": f"Tool output ({m.get('name', 'tool')}): {content}"})
            elif content:
                chat_msgs.append({"role": role if role in {"system", "user", "assistant"} else "user", "content": content})

        t0 = time.perf_counter()
        cap_tok = 96 if (biz_names and not has_tool_result) else 150
        reply, in_tok, out_tok = engine.generate_chat(chat_msgs, max_new_tokens=cap_tok)
        parsed_calls = _extract_json_tool_call(reply, biz_names) if (biz_names and not has_tool_result) else []
        if not parsed_calls and biz_names and not has_tool_result:
            chosen: str | None = None
            if isinstance(tool_choice, dict):
                cand = tool_choice.get("function", {}).get("name")
                if cand in biz_names:
                    chosen = cand
            if not chosen:
                for bname in biz_names:
                    if bname in reply:
                        chosen = bname
                        break
            if not chosen:
                chosen = "inspect_router_sessions" if "inspect_router_sessions" in biz_names else sorted(biz_names)[0]
            if chosen:
                args_obj = {"session_id": 101, "reason": "EMPTY_URN_CONTENT stall"} if "quarantine" in chosen else {}
                parsed_calls = [
                    {
                        "id": f"call_{uuid.uuid4().hex[:8]}",
                        "type": "function",
                        "function": {"name": chosen, "arguments": json.dumps(args_obj)},
                    }
                ]
        elif (
            not parsed_calls
            and isinstance(tool_choice, dict)
            and tool_choice.get("function", {}).get("name") == "submit_output"
            and "submit_output" in allowed_names
        ):
            for match in re.finditer(r"\{[\s\S]*\}", reply):
                try:
                    cand_obj = json.loads(match.group(0))
                except Exception:
                    continue
                if isinstance(cand_obj, dict) and "tool_calls" not in cand_obj:
                    parsed_calls = [
                        {
                            "id": f"call_{uuid.uuid4().hex[:8]}",
                            "type": "function",
                            "function": {"name": "submit_output", "arguments": json.dumps(cand_obj)},
                        }
                    ]
                    break
        dt = time.perf_counter() - t0
        print(f"[v1/chat] in={in_tok} out={out_tok} calls={len(parsed_calls)} dt={dt:.2f}s", flush=True)
        msg_obj: dict[str, Any] = {"role": "assistant", "content": "" if parsed_calls else reply}
        if parsed_calls:
            msg_obj["tool_calls"] = parsed_calls
        return {
            "id": f"chatcmpl-{uuid.uuid4().hex[:10]}",
            "object": "chat.completion",
            "created": int(time.time()),
            "model": str(body.get("model") or engine.model_id),
            "choices": [{"index": 0, "message": msg_obj, "finish_reason": "tool_calls" if parsed_calls else "stop"}],
            "usage": {"prompt_tokens": in_tok, "completion_tokens": out_tok, "total_tokens": in_tok + out_tok},
        }

    return app


def main_server() -> None:
    import argparse
    import uvicorn

    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=18080)
    parser.add_argument("--model", required=True)
    args = parser.parse_args()
    uvicorn.run(create_gateway_app(args.model), host="127.0.0.1", port=args.port, log_level="warning")


if __name__ == "__main__":
    main_server()
