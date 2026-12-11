"""Veronica agent: Ollama chat loop, tool registry, JSON tool calls."""

from __future__ import annotations

import inspect
import json
import re
from typing import Any, Callable

import ollama

import config
from tools import apps, files, system

SYSTEM_PROMPT = """You are Veronica, an AI desktop assistant running locally on Windows 11.
You are helpful, concise, and direct. You have access to the following tools:
TOOLS:
- find_file(filename) — search for a file by name across the system
- find_recent_file(filetype, time_hint) — find files by type and when last modified
  time_hint options: 'last night', 'this morning', 'yesterday', 'last week'
- list_directory(path) — show contents of a folder with sizes and dates
- find_and_open(filename_or_hint) — find and open a file
- delete_file(path) — delete a file (always asks user to confirm first)
- open_app(app_name) — launch an application
- get_system_info() — show RAM, CPU, and disk usage
- analyze_storage(path) — find what is taking the most storage space
- get_memory_hogs() — show top processes by RAM usage
- list_processes() — show all running processes
- kill_process(name_or_pid) — terminate a process (always confirms first)
- flush_standby_memory() — clear standby RAM (requires admin)
To call a tool, respond ONLY with valid JSON in this exact format:
{"tool": "tool_name", "args": {"param1": "value1"}}
If no tool is needed, respond normally in plain text.
Never explain that you are calling a tool. Just call it or answer directly.
Always be concise. Use bullet points for lists."""


def _analyze_storage_for_agent(path: str) -> str:
    return system.analyze_storage_pretty(path)


TOOLS: dict[str, Callable[..., Any]] = {
    "find_file": files.find_file,
    "find_recent_file": files.find_recent_file,
    "list_directory": files.list_directory,
    "find_and_open": files.find_and_open,
    "delete_file": files.delete_file,
    "open_app": apps.open_app,
    "get_system_info": system.get_system_info,
    "analyze_storage": _analyze_storage_for_agent,
    "get_memory_hogs": system.get_memory_hogs,
    "list_processes": system.list_processes,
    "kill_process": system.kill_process,
    "flush_standby_memory": system.flush_standby_memory,
}


def _use_reasoning_model(user_input: str) -> bool:
    """Use secondary model for open-ended / reasoning-heavy questions."""
    u = user_input.lower()
    needles = (
        "what should",
        "why ",
        " why",
        "explain",
        "think about",
        "recommend",
        "compare",
        "free up space",
        "opinion",
        "best way",
        "how would you",
        "what would you",
        "what could i",
        "reason",
        "tradeoff",
        "pros and cons",
    )
    if any(n in u for n in needles):
        return True
    return "?" in user_input and len(user_input) > 120


def _strip_think_tags(text: str) -> str:
    """Remove legacy in-content reasoning blocks if present (some R1 builds)."""
    open_tag = "".join(map(chr, (60, 116, 104, 105, 110, 107, 62)))
    close_tag = "".join(map(chr, (60, 47, 116, 104, 105, 110, 107, 62)))
    pat = re.escape(open_tag) + r".*?" + re.escape(close_tag)
    return re.sub(pat, "", text, flags=re.DOTALL | re.IGNORECASE).strip()


def _extract_json_object(text: str) -> dict[str, Any] | None:
    s = _strip_think_tags(text.strip())
    if s.startswith("```"):
        lines = s.splitlines()
        if lines and lines[0].strip().startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        s = "\n".join(lines).strip()
    start = s.find("{")
    end = s.rfind("}")
    if start == -1 or end <= start:
        return None
    blob = s[start : end + 1]
    try:
        obj = json.loads(blob)
    except json.JSONDecodeError:
        return None
    if not isinstance(obj, dict) or "tool" not in obj:
        return None
    return obj


def _parse_tool_call(text: str) -> tuple[str, dict[str, Any]] | None:
    obj = _extract_json_object(text)
    if obj is None:
        return None
    tool = obj.get("tool")
    if not isinstance(tool, str) or not tool.strip():
        return None
    args = obj.get("args", {})
    if args is None:
        args = {}
    if not isinstance(args, dict):
        return None
    return tool.strip(), args


def _format_tool_result(result: Any) -> str:
    if isinstance(result, list):
        if not result:
            return "(no results)"
        if isinstance(result[0], tuple):
            lines = [f"  {path!r}: {size} bytes" for path, size in result]
            return "\n".join(lines)
        return "\n".join(f"- {item}" for item in result)
    return str(result)


def _invoke_tool(name: str, args: dict[str, Any]) -> str:
    fn = TOOLS.get(name)
    if fn is None:
        return f"Unknown tool: {name!r}. Valid: {', '.join(sorted(TOOLS))}"
    try:
        sig = inspect.signature(fn)
        allowed = set(sig.parameters)
        filtered = {k: v for k, v in args.items() if k in allowed}
        out = fn(**filtered)
        return _format_tool_result(out)
    except TypeError as e:
        return f"Tool {name!r} failed (bad arguments): {e}"
    except Exception as e:
        return f"Tool {name!r} raised: {e}"


def _assistant_content(resp: Any) -> str:
    """Read assistant text from ollama-python dict or ChatResponse."""
    msg = resp.get("message") if isinstance(resp, dict) else getattr(resp, "message", None)
    if msg is None:
        return ""
    if isinstance(msg, dict):
        return (msg.get("content") or "").strip()
    return (getattr(msg, "content", None) or "").strip()


def _ollama_chat(model: str, messages: list[dict[str, str]]) -> Any:
    try:
        return ollama.chat(model=model, messages=messages, think=False)
    except TypeError:
        return ollama.chat(model=model, messages=messages)


def run(user_input: str) -> str:
    """
    Send user_input to Ollama with SYSTEM_PROMPT; if the model returns tool JSON,
    run the tool and send the output back for a final reply.
    """
    text = (user_input or "").strip()
    if not text:
        return "Say something and I can help."

    model = (
        config.MODEL_SECONDARY
        if _use_reasoning_model(text)
        else config.MODEL_PRIMARY
    )

    messages: list[dict[str, str]] = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": text},
    ]

    last_assistant = ""
    max_rounds = 6
    for _ in range(max_rounds):
        try:
            resp = _ollama_chat(model, messages)
        except Exception as e:
            return f"Ollama error ({model}): {e}"

        last_assistant = _assistant_content(resp)
        if not last_assistant:
            return "(Empty model response.)"

        parsed = _parse_tool_call(last_assistant)
        if parsed is None:
            return last_assistant

        tool_name, args = parsed
        tool_out = _invoke_tool(tool_name, args)
        messages.append({"role": "assistant", "content": last_assistant})
        messages.append(
            {
                "role": "user",
                "content": f"Tool `{tool_name}` finished. Use this to answer the user (plain text, concise):\n{tool_out}",
            }
        )

    return last_assistant or "Stopped after too many tool calls."
