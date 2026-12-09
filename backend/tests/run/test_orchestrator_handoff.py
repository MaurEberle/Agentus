"""Reiseplaner runs 54ecbe7f and ec4df62a (2026-12-08/09): the Excel export failed, the write tool
was withdrawn, and the orchestrator handed the export to the web-search agent "Urlaubsort".

Four causes: every Excel error said "not a folder"; different MCP errors counted as one; the
notes asked a tool-calling model for "one JSON object" and listed call_agent first; nothing
stopped a call to an agent without the tools for the work that had just failed.
"""

from __future__ import annotations

import json

from app.db.runs import list_logs
from app.run import orchestrator_decide as decide
from app.run.compile import compile_document
from app.run.graph_models import AgentNetworkDocument
from app.runtime.models import CompletionResult, ToolCall
from app.tools.models import ExecuteResult
from tests.run.test_harness import _drive, _orch_files_doc


def _ok(text: str) -> CompletionResult:
    return CompletionResult(content=text, model="m", finish_reason="stop")


def _calls(*items: tuple[str, str]) -> CompletionResult:
    return CompletionResult(
        content=None,
        tool_calls=[ToolCall(id=f"c{i}", name=name, arguments=args) for i, (name, args) in enumerate(items)],
        model="m",
        finish_reason="tool_calls",
    )


def _is_orch(req) -> bool:
    return "You orchestrate" in (req.messages[0].content or "")


def _payloads(stored: dict, message: str) -> list[dict]:
    return [row["payload"] or {} for row in list_logs(stored["id"]) if row["message"] == message]


def _mcp_error(text: str) -> str:
    return json.dumps({"ok": False, "errorKey": "mcp.call.failed", "error": text})


def test_mcp_errors_count_as_the_same_only_with_the_same_message() -> None:
    rows_a = decide._error_parts(_mcp_error("number of rows in data (8) does not match range size (9)"))
    rows_b = decide._error_parts(_mcp_error("number of rows in data (25) does not match range size (20)"))
    sheet = decide._error_parts(_mcp_error("sheet not found: Budget"))
    assert rows_a[0] == rows_b[0]  # the same mistake with other numbers
    assert sheet[0] != rows_a[0]
    assert rows_a[1] == "number of rows in data (8) does not match range size (9)"  # the note shows the words
    first_party = json.dumps({"ok": False, "errorKey": "tools.fileAccess.notFound"})
    assert decide._error_parts(first_party) == ("tools.fileAccess.notFound", "tools.fileAccess.notFound")
    assert decide._error_of(json.dumps({"ok": False, "errorKey": "mcp.call.failed"})) == "mcp.call.failed"


def test_notes_name_the_way_the_model_decides_and_hold_back_a_handoff() -> None:
    assert "JSON" not in decide._REPEATED_DETAIL
    assert decide._REPEATED_DETAIL.index("ask_user") < decide._REPEATED_DETAIL.index("call_agent")
    tools = decide._WITHDRAWN_NOTE.format(name="excel_write_to_sheet", count=3, error="x", decide=decide._decide(True))
    assert "JSON" not in tools and "is withdrawn for the rest of this decision" in tools
    assert "do not pass it on" in tools
    json_note = decide._WITHDRAWN_NOTE.format(name="file_access", count=3, error="x", decide=decide._decide(False))
    assert "one JSON object" in json_note


def _agent_with(doc: dict, kind: str) -> dict:
    data = {"kind": kind, "rootPath": "C:/stories"}
    doc["nodes"].append({"id": "agent-tool", "type": "tool", "position": {"x": 0, "y": 0}, "data": data})
    doc["edges"].append({"id": "eat", "source": "agent-tool", "sourceHandle": "tool", "target": "ag", "targetHandle": "tool"})
    return doc


def test_an_agent_with_the_failed_tool_is_no_handoff_problem(api_env) -> None:
    from app.db import init

    init()
    compiled = compile_document(AgentNetworkDocument.model_validate(_orch_files_doc()), network_id="n", network_name="n")
    assert decide._lacking_tools(compiled, "ag", {"file_access"}) == ["file_access"]
    assert decide._lacking_tools(compiled, "ag", set()) == []
    with_tool = compile_document(
        AgentNetworkDocument.model_validate(_agent_with(_orch_files_doc(), "file_access")), network_id="n", network_name="n"
    )
    assert decide._lacking_tools(with_tool, "ag", {"file_access"}) == []
    mcp = "mcp__b7b5050f_2511_4504_b39c_0d1239e8e183__excel_write_to_sheet"
    assert decide._lacking_tools(compiled, "ag", {mcp}) == ["excel_write_to_sheet"]
    # The Excel server wired to the agent as well: the agent can do the export.
    doc = _orch_files_doc()
    doc["nodes"].append(
        {
            "id": "excel",
            "type": "mcp",
            "position": {"x": 0, "y": 0},
            "data": {"mcpServerId": "b7b5050f-2511-4504-b39c-0d1239e8e183", "displayName": "Excel-Export"},
        }
    )
    doc["edges"].append({"id": "eax", "source": "excel", "sourceHandle": "tool", "target": "ag", "targetHandle": "tool"})
    with_excel = compile_document(AgentNetworkDocument.model_validate(doc), network_id="n", network_name="n")
    assert decide._lacking_tools(with_excel, "ag", {mcp}) == []


def _failing_files(monkeypatch) -> None:
    def _execute(kind, *, config, args, secret=None, should_stop=None):
        return ExecuteResult(ok=False, error_key="tools.fileAccess.notFound")

    monkeypatch.setattr("app.run.turn_runtime.tools_execute.execute_first_party", _execute)


def test_the_failed_work_is_not_handed_to_an_agent_without_the_tool(monkeypatch, api_env) -> None:
    _failing_files(monkeypatch)
    agent_calls: list[str] = []
    seen: dict = {}

    def _complete(req, should_abort=None, on_progress=None):
        if not _is_orch(req):
            agent_calls.append("agent")
            return _ok("erledigt")
        blob = "\n".join(message.content or "" for message in req.messages)
        if "Not sent: Schreiber has no tool for file_access" in blob:
            seen["guard"] = blob
            return _ok('{"action":"finish","text":"Die Datei ließ sich nicht schreiben."}')
        if "is withdrawn for the rest of this decision" in blob:
            seen["withdrawn"] = blob
            return _ok('{"action":"call","agent":"Schreiber","task":"Schreib die Datei plan.xlsx"}')
        return _calls(*[("file_access", f'{{"action":"write","path":"plan{i}.xlsx","content":"x"}}') for i in range(3)])

    stored = _drive(monkeypatch, _complete, doc=_orch_files_doc())
    assert stored["outcome"] == "succeeded", stored.get("error_message")
    assert agent_calls == []  # the agent never ran
    assert _payloads(stored, "run.orchestrator.callGuarded") == [{"agent": "Schreiber", "tools": "file_access"}]
    # All own tools gone: the next turn decides in JSON, and the note says so.
    assert "decide with one JSON object" in seen["withdrawn"]
    assert "do not pass it on" in seen["guard"]


def test_a_second_call_after_the_hint_goes_through(monkeypatch, api_env) -> None:
    _failing_files(monkeypatch)
    agent_calls: list[str] = []

    def _complete(req, should_abort=None, on_progress=None):
        if not _is_orch(req):
            agent_calls.append("agent")
            return _ok("erledigt")
        blob = "\n".join(message.content or "" for message in req.messages)
        if "erledigt" in blob:
            return _ok('{"action":"finish","text":"Fertig."}')
        if "is withdrawn for the rest of this decision" in blob:
            # The model insists: the user may know better than the roster.
            return _ok('{"action":"call","agent":"Schreiber","task":"Schreib die Datei plan.xlsx"}')
        return _calls(*[("file_access", f'{{"action":"write","path":"plan{i}.xlsx","content":"x"}}') for i in range(3)])

    stored = _drive(monkeypatch, _complete, doc=_orch_files_doc())
    assert stored["outcome"] == "succeeded", stored.get("error_message")
    assert len(_payloads(stored, "run.orchestrator.callGuarded")) == 1
    assert agent_calls == ["agent"]


def test_an_agent_that_has_the_tool_gets_the_work_at_once(monkeypatch, api_env) -> None:
    _failing_files(monkeypatch)
    agent_calls: list[str] = []

    def _complete(req, should_abort=None, on_progress=None):
        if not _is_orch(req):
            agent_calls.append("agent")
            return _ok("erledigt")
        blob = "\n".join(message.content or "" for message in req.messages)
        if "erledigt" in blob:
            return _ok('{"action":"finish","text":"Fertig."}')
        if "is withdrawn for the rest of this decision" in blob:
            return _ok('{"action":"call","agent":"Schreiber","task":"Schreib die Datei plan.xlsx"}')
        return _calls(*[("file_access", f'{{"action":"write","path":"plan{i}.xlsx","content":"x"}}') for i in range(3)])

    stored = _drive(monkeypatch, _complete, doc=_agent_with(_orch_files_doc(), "file_access"))
    assert stored["outcome"] == "succeeded", stored.get("error_message")
    assert _payloads(stored, "run.orchestrator.callGuarded") == []
    assert agent_calls and agent_calls[0] == "agent"
