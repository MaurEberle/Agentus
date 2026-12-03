"""Architect model list, 2026-12-03: models Ollama had not reported yet counted as models without tools.

Unknown is not "no tools": the start check waits for the chosen model, the draft check gives
no tools hint, list_models says null, and the LLM setup waits for the model's kind.
"""

from __future__ import annotations

import json

from app.architect import session as sessions
from app.architect.draft import Lookup, compile_draft
from app.architect.llm_setup import setup_llm_nodes
from app.architect.tools import ToolContext, run_tool
from app.llm.catalog import InstalledModel, InstalledResponse

PENDING = InstalledModel(name="big:27b", parameter_size="27.0B", info_missing=True)
READY = InstalledModel(name="big:27b", parameter_size="27.0B", tools=True, context_length=65536)


def test_the_start_check_waits_for_a_model_ollama_has_not_reported(client, monkeypatch) -> None:
    answers = iter([InstalledResponse(items=[PENDING]), InstalledResponse(items=[READY])])
    monkeypatch.setattr("app.llm.catalog.list_installed", lambda: next(answers))
    waited: list[tuple[str, float | None]] = []

    def _ensure(name: str, **kwargs) -> bool:
        waited.append((name, kwargs.get("wait")))
        return True

    monkeypatch.setattr("app.runtime.ollama.ensure_model_show", _ensure)
    assert sessions.check_model("ollama", "big:27b", None).ok
    assert waited == [("big:27b", sessions.MODEL_INFO_WAIT_SEC)]
    # Still not reported after the wait: its own reason, not "no tools".
    monkeypatch.setattr("app.llm.catalog.list_installed", lambda: InstalledResponse(items=[PENDING]))
    assert sessions.check_model("ollama", "big:27b", None).reasons == ["architect.model.infoMissing"]


def test_the_draft_check_gives_no_tools_hint_for_an_unknown_model() -> None:
    draft = {
        "name": "Lokal",
        "description": "Liest Dateien.",
        "nodes": [
            {"ref": "chat", "type": "chat_input"},
            {"ref": "dev", "type": "agent", "data": {"systemPrompt": "x"}},
            {"ref": "model", "type": "llm", "data": {"model": "big:27b"}},
            {"ref": "web", "type": "tool", "data": {"kind": "datetime"}},
            {"ref": "end", "type": "end"},
        ],
        "links": [["chat", "dev"], ["model", "dev"], ["web", "dev"], ["dev", "end"]],
    }

    def hints(tools: bool | None) -> str:
        lookup = Lookup(installed={"big:27b": {"name": "big:27b", "tools": tools, "pending": tools is None}})
        return " | ".join(problem.text for problem in compile_draft(draft, lookup).hints)

    assert "cannot call tools" in hints(False)
    assert "cannot call tools" not in hints(None)


def test_the_llm_setup_waits_for_the_kind_of_an_unknown_model(monkeypatch) -> None:
    monkeypatch.setattr("app.architect.llm_setup._moe_split", lambda tag, ctx, kv: None)
    installed = {"big:27b": {"name": "big:27b", "tools": None, "pending": True, "moe": False, "context": None}}
    draft = {"nodes": [{"ref": "m", "type": "llm", "data": {"provider": "ollama", "model": "big:27b"}}]}
    notes = setup_llm_nodes(draft, installed)
    assert "modelKind" not in draft["nodes"][0]["data"]
    assert any("has not reported big:27b yet" in note for note in notes)
    # Reported now: the next draft change sets it up.
    installed["big:27b"].update(pending=False, tools=True, moe=True, context=65536)
    setup_llm_nodes(draft, installed, {"nodes": [dict(draft["nodes"][0])]})
    assert draft["nodes"][0]["data"]["modelKind"] == "moe"


def test_list_models_says_null_for_what_ollama_has_not_reported(client, monkeypatch) -> None:
    from app.architect.loop import available_tools
    from app.db import architect as store

    monkeypatch.setattr("app.llm.catalog.list_installed", lambda: InstalledResponse(items=[PENDING, READY.model_copy(update={"name": "mid:14b"})]))
    monkeypatch.setattr("app.architect.tools._gpus", lambda: [])
    row = sessions.create("ollama", "mid:14b", None)
    ctx = ToolContext(session=store.get_session(row.id), cloud=False, lookup=lambda: Lookup())
    result = json.loads(run_tool(available_tools(), ctx, "list_models", "{}").content)
    rows = {item["name"]: item for item in result["models"]}
    assert rows["big:27b"]["tools"] is None and rows["big:27b"]["kind"] is None
    assert rows["mid:14b"]["tools"] is True
    assert "call list_models again" in result["note"]
