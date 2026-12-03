"""Prompts in the brief are edited like the goal (architect page, 2026-12-03)."""

from __future__ import annotations

from app.architect import session as sessions
from app.architect.prompt import _state, system_prompt
from app.db import architect as store
from tests.architect.test_closing import DRAFT, _installed, _tool


def _patch(client, session_id: str, prompts: dict) -> object:
    return client.patch(f"/api/architect/sessions/{session_id}", json={"prompts": prompts})


def test_the_user_edits_an_agent_s_prompt(client, monkeypatch) -> None:
    _installed(monkeypatch)
    row = sessions.create("ollama", "qwen3:14b", None)
    _tool(row.id, "draft_set", DRAFT)
    response = _patch(client, row.id, {"writer": "  # Rolle\nDu schreibst kurze Texte auf Deutsch.  "})
    assert response.status_code == 200, response.text
    body = response.json()
    writer = next(node for node in body["draft"]["nodes"] if node["ref"] == "writer")
    # Trimmed; the other data of the node stays.
    assert writer["data"] == {"displayName": "Schreiber", "systemPrompt": "# Rolle\nDu schreibst kurze Texte auf Deutsch."}
    # The compiled document and the check follow the new prompt.
    agent = next(node for node in body["document"]["nodes"] if node["type"] == "agent")
    assert agent["data"]["systemPrompt"].startswith("# Rolle")
    assert body["check"]["ok"] is True
    # The architect's next turn sees the user's version, and the rule to keep it.
    assert "Du schreibst kurze Texte auf Deutsch." in _state({}, store.get_session(row.id).draft, None)
    prompt = system_prompt(locale="de", tool_names=set(), brief={}, draft=None, check=None)
    assert "the system prompts of the orchestrator and the agents directly" in prompt
    assert "never put back an earlier wording of yours" in prompt


def test_only_existing_agents_get_a_prompt_and_never_an_empty_one(client, monkeypatch) -> None:
    _installed(monkeypatch)
    row = sessions.create("ollama", "qwen3:14b", None)
    _tool(row.id, "draft_set", DRAFT)
    for ref in ("missing", "model"):
        response = _patch(client, row.id, {ref: "Text"})
        assert response.status_code == 404 and response.json()["messageKey"] == "architect.prompt.unknown"
    empty = _patch(client, row.id, {"writer": "   "})
    assert empty.status_code == 400 and empty.json()["messageKey"] == "architect.prompt.empty"
    writer = next(node for node in store.get_session(row.id).draft["nodes"] if node["ref"] == "writer")
    assert writer["data"]["systemPrompt"] == "Schreibe."
