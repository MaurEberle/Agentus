"""The orchestrator's own tools and its decisions as tool calls.

Every tool connected to the orchestrator is open from the first decision. Writing,
the terminal and the other tools used to open only after an agent call failed; in the
Reiseplaner run (2026-11-30) no agent had file access, so the chief could not write the
plan its agents had researched and sent the file to agents without a file tool. The role
prompt keeps the agents' work with the agents (orchestrate._ROLE).
"""

from __future__ import annotations

import json

# File actions that change nothing; repeating one of them with the same arguments is pointless.
READ_FILE_ACTIONS = frozenset({"list", "stat", "read", "read_many", "search", "tree"})

NOT_OFFERED_DETAIL = (
    "This tool is not open to you on this turn. Call only a tool listed under Connected tools as available."
)


# Decisions as native tools. A tool-tuned model with tools offered answers with a tool
# call, never with the JSON decision; it read one file 43 times while writing "now I
# call the Junior" (Dev Team run, 2026-11-17). These four let it decide in tool mode.
DECISION_TOOLS: dict[str, str] = {
    "call_agent": "call",
    "ask_user": "ask",
    "reply": "reply",
    "finish": "finish",
}


def decision_schemas() -> list[dict]:
    def _fn(name: str, description: str, properties: dict, required: list[str]) -> dict:
        return {
            "type": "function",
            "function": {
                "name": name,
                "description": description,
                "parameters": {
                    "type": "object",
                    "additionalProperties": False,
                    "required": required,
                    "properties": properties,
                },
            },
        }

    text = {"type": "string", "description": "In the user's language."}
    return [
        _fn(
            "call_agent",
            "Decide: send one short task to one agent. The runtime runs the agent and shows you its result. "
            "Ends your turn.",
            {
                "agent": {"type": "string", "description": "Name or id from the roster."},
                "task": {"type": "string", "description": "A short instruction of a few sentences."},
                "source": {
                    "type": "string",
                    "description": 'Optional: id or name of an agent whose stored text is attached, or "none".',
                },
                "retry": {"type": "boolean", "description": "True when the same agent answered with text only."},
            },
            ["agent", "task"],
        ),
        _fn("ask_user", "Decide: ask the user a question and wait for the answer. Ends your turn.", {"text": text}, ["text"]),
        _fn("reply", "Decide: tell the user something in the chat without waiting. Ends your turn.", {"text": text}, ["text"]),
        _fn(
            "finish",
            "Decide: end the run with this final message, only when the task is done. Ends your turn.",
            {"text": text},
            ["text"],
        ),
    ]


def decision_from_calls(calls) -> tuple[str, str] | None:
    """``(tool name, decision JSON)`` for the first decision tool call, or None."""
    for call in calls or []:
        name = str(call.name or "")
        action = DECISION_TOOLS.get(name)
        if action is None:
            continue
        try:
            args = json.loads(call.arguments or "{}")
        except ValueError:
            args = {}
        if not isinstance(args, dict):
            args = {}
        decision: dict = {"action": action}
        if action == "call":
            decision["agent"] = str(args.get("agent") or "")
            decision["task"] = str(args.get("task") or "")
            if args.get("source"):
                decision["source"] = str(args.get("source"))
            if args.get("retry") is True:
                decision["retry"] = True
        else:
            decision["text"] = str(args.get("text") or "")
        return name, json.dumps(decision, ensure_ascii=False)
    return None


def call_key(name: str, arguments: str) -> tuple[str, str]:
    """A call's identity in one decision: tool name plus arguments, key order ignored."""
    try:
        value = json.loads(arguments or "{}")
    except ValueError:
        return name, " ".join((arguments or "").split())
    return name, json.dumps(value, sort_keys=True, ensure_ascii=False)


def schemas(orch) -> list[dict]:
    """Tool schemas of everything connected to the orchestrator."""
    from app.run import turn_runtime

    return turn_runtime._tool_schemas(
        orch.tool_kinds,
        orch.mcp,
        orch.file_actions,
        terminal_programs=orch.terminal_programs,
        terminal_unrestricted=orch.terminal_unrestricted,
    )


def file_action(arguments: str) -> str:
    try:
        value = json.loads(arguments or "{}")
    except ValueError:
        return ""
    if not isinstance(value, dict):
        return ""
    return str(value.get("action") or "").strip().lower()


def locked(call_name: str, offered_names: list[str]) -> tuple[str, str] | None:
    """``(error_key, detail)`` when this call is not offered on this turn, else None.

    Models call what they remember: a withdrawn tool, or one from an earlier turn.
    Nothing that is not offered may run.
    """
    if call_name not in offered_names:
        return "tool.notOffered", NOT_OFFERED_DETAIL
    return None
