"""Reiseplaner run, 2026-11-30: an agent without a file tool sent the same web search 57 times.

A call that changes nothing runs once per task; the second repeat withdraws the tool. A change
lets the same read run again. Agents also get today's date in their system prompt.
"""

from __future__ import annotations

import re

from app.db.runs import list_logs
from app.runtime.models import CompletionRequest, CompletionResult, ToolCall
from app.tools.models import ExecuteResult
from tests.run.test_harness import _drive, _linear_file_doc


def _payloads(stored: dict, message: str) -> list[dict]:
    return [row["payload"] or {} for row in list_logs(stored["id"]) if row["message"] == message]


def _record_execute(monkeypatch) -> list[dict]:
    executed: list[dict] = []

    def _execute(kind, *, config, args, secret=None, should_stop=None):
        del config, secret
        executed.append({"kind": kind, **dict(args or {})})
        return ExecuteResult(ok=True, result={"path": args.get("path") or ".", "text": "x", "bytes": 1})

    monkeypatch.setattr("app.run.turn_runtime.tools_execute.execute_first_party", _execute)
    return executed


def _call(call_id: str, arguments: str) -> CompletionResult:
    return CompletionResult(
        content=None,
        tool_calls=[ToolCall(id=call_id, name="file_access", arguments=arguments)],
        model="m",
        finish_reason="tool_calls",
    )


def test_the_same_read_runs_once_and_its_second_repeat_withdraws_the_tool(monkeypatch, api_env) -> None:
    executed = _record_execute(monkeypatch)
    seen: dict = {"rounds": 0}

    def _complete(req: CompletionRequest, should_abort=None, on_progress=None) -> CompletionResult:
        if not req.tools:
            seen["last"] = "\n".join(message.content or "" for message in req.messages)
            return CompletionResult(content="Ohne die Datei geht es nicht weiter.", model="m", finish_reason="stop")
        seen["rounds"] += 1
        # Key order differs: still the same call.
        args = '{"action":"read","path":"plan.md"}' if seen["rounds"] % 2 else '{"path":"plan.md","action":"read"}'
        return _call(f"r{seen['rounds']}", args)

    stored = _drive(monkeypatch, _complete, doc=_linear_file_doc(), user_texts=())
    assert stored["outcome"] == "succeeded", stored.get("error_message")
    assert len(executed) == 1
    assert seen["rounds"] == 3
    assert _payloads(stored, "run.agent.toolRepeated") == [
        {"name": "file_access", "count": 1},
        {"name": "file_access", "count": 2},
    ]
    assert _payloads(stored, "run.agent.toolWithdrawn") == [{"name": "file_access", "error": "tool.repeated"}]
    # The agent heard why and answered without tools.
    assert "It is withdrawn for the rest of this task" in seen["last"]
    assert "say so" in seen["last"]


def test_a_change_lets_the_same_read_run_again(monkeypatch, api_env) -> None:
    executed = _record_execute(monkeypatch)
    steps = [
        '{"action":"read","path":"a.txt"}',
        '{"action":"write","path":"a.txt","content":"neu"}',
        '{"action":"read","path":"a.txt"}',
    ]
    state = {"i": 0}

    def _complete(req: CompletionRequest, should_abort=None, on_progress=None) -> CompletionResult:
        if req.tools and state["i"] < len(steps):
            state["i"] += 1
            return _call(f"s{state['i']}", steps[state["i"] - 1])
        return CompletionResult(content="a.txt ist neu geschrieben und geprüft.", model="m", finish_reason="stop")

    stored = _drive(monkeypatch, _complete, doc=_linear_file_doc(), user_texts=())
    assert stored["outcome"] == "succeeded", stored.get("error_message")
    assert [item["action"] for item in executed] == ["read", "write", "read"]
    assert _payloads(stored, "run.agent.toolRepeated") == []


def test_the_agent_prompt_carries_today_s_date(monkeypatch, api_env) -> None:
    from datetime import date

    systems: list[str] = []

    def _complete(req: CompletionRequest, should_abort=None, on_progress=None) -> CompletionResult:
        systems.append(req.messages[0].content or "")
        return CompletionResult(content="Fertig.", model="m", finish_reason="stop")

    stored = _drive(monkeypatch, _complete, doc=_linear_file_doc(), user_texts=())
    assert stored["outcome"] == "succeeded"
    assert "# Today\nToday is " in systems[0] and date.today().isoformat() in systems[0]
    # Only the date: a time would change the prompt on every call.
    today = systems[0].split("# Today\n", 1)[1].split("\n", 1)[0]
    assert not re.search(r"\b\d{1,2}:\d{2}\b", today)


def test_an_agent_without_tools_also_answers_in_the_user_s_language(monkeypatch, api_env) -> None:
    """The architect says the run sets the language for every agent; now it does."""
    from tests.run.conftest import mini_doc

    systems: list[str] = []

    def _complete(req: CompletionRequest, should_abort=None, on_progress=None) -> CompletionResult:
        systems.append(req.messages[0].content or "")
        return CompletionResult(content="Fertig.", model="m", finish_reason="stop")

    stored = _drive(monkeypatch, _complete, doc=mini_doc(startMessage="go"), user_texts=())
    assert stored["outcome"] == "succeeded"
    assert not any("Connected tools\nAvailable on this turn" in system for system in systems)
    assert "Write the result in the user's language." in systems[0]
