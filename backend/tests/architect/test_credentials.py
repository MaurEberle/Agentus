"""The architect sees the credentials by purpose, fills the only fitting one and the check flags the rest."""

from __future__ import annotations

import json

from app.architect import catalog_view
from app.architect import session as sessions
from app.architect.catalog_view import credential_overview_lines
from app.architect.credential_setup import setup_credentials
from app.architect.loop import available_tools
from app.architect.prompt import system_prompt
from app.architect.tools import ToolContext, app_lookup, run_tool
from app.db import architect as store
from app.settings.models import CredentialCreate
from app.settings.service import create_credential


def test_the_prompt_lists_credentials_by_purpose(monkeypatch) -> None:
    rows = [
        {"name": "Anthropic privat", "kind": "anthropic"},
        {"name": "Brave", "kind": "brave"},
        {"name": "Tavily", "kind": "tavily"},
        {"name": "GitHub", "kind": "github"},
    ]
    lines = credential_overview_lines(rows)
    assert lines[0].startswith("- Cloud language models: 'Anthropic privat' (anthropic). Use: data.credential")
    assert lines[1].startswith("- Web search: 'Brave' (brave), 'Tavily' (tavily). Use:")
    assert any(line.startswith("- Other services: 'GitHub' (github).") for line in lines)
    assert not any("Generic tokens" in line for line in lines)
    assert all(name in lines[-1] for name in ("brave", "tavily", "exa", "searxng"))
    empty = credential_overview_lines([])
    assert "Only local Ollama models can run" in empty[0] and "SearXNG" in empty[1]

    monkeypatch.setattr(catalog_view, "credentials", lambda: rows)
    prompt = system_prompt(locale="de", tool_names=set(), brief={}, draft=None, check=None)
    assert "## Credentials set up in this app (names and kinds only)" in prompt and "'Tavily' (tavily)" in prompt
    assert "Ask only when there is a real choice" in prompt and "credentialSetup" in prompt


def _node(ref: str, node_type: str, **data) -> dict:
    return {"ref": ref, "type": node_type, "data": data}


def test_a_missing_credential_is_filled_when_exactly_one_fits() -> None:
    stored = [
        {"id": "c1", "name": "Anthropic privat", "kind": "anthropic"},
        {"id": "c2", "name": "OpenAI A", "kind": "openai"},
        {"id": "c3", "name": "OpenAI B", "kind": "openai"},
        {"id": "c4", "name": "Tavily", "kind": "tavily"},
    ]
    draft = {
        "nodes": [
            _node("claude", "llm", provider="anthropic", model="claude-x"),
            _node("gpt", "llm", provider="openai", model="gpt-x"),  # two fit: the user chooses
            _node("chosen", "llm", provider="anthropic", model="claude-x", credential="Mein Konto"),
            _node("local", "llm", provider="ollama", model="qwen3:14b"),
            _node("search", "tool", kind="web_search"),  # no service yet: the one search credential decides
            _node("brave", "tool", kind="web_search", searchProvider="brave"),  # none for brave
            _node("searx", "tool", kind="web_search", searchProvider="searxng"),
            _node("docs", "knowledge", embeddingProvider="openai"),
        ]
    }
    notes = setup_credentials(draft, stored)
    data = {node["ref"]: node["data"] for node in draft["nodes"]}
    assert data["claude"]["credential"] == "Anthropic privat"
    assert "credential" not in data["gpt"] and data["chosen"]["credential"] == "Mein Konto"
    assert "credential" not in data["local"]
    assert (data["search"]["searchProvider"], data["search"]["credential"]) == ("tavily", "Tavily")
    assert "credential" not in data["brave"] and "credential" not in data["searx"]
    assert "embeddingCredential" not in data["docs"]
    assert len(notes) == 2 and "the only one for anthropic" in notes[0]


def test_drafting_fills_the_only_credential_and_the_check_flags_the_rest(client) -> None:
    create_credential(CredentialCreate(name="Anthropic privat", kind="anthropic", secret="sk-ant-000000000000"))
    create_credential(CredentialCreate(name="Brave", kind="brave", secret="brave-key-000000000"))
    row = sessions.create("ollama", "qwen3:14b", None)
    ctx = ToolContext(session=store.get_session(row.id), cloud=False, lookup=app_lookup)
    draft = {
        "name": "Recherche",
        "description": "Sucht im Web und fasst zusammen.",
        "nodes": [
            _node("chat", "chat_input"),
            _node("researcher", "agent", displayName="Rechercheur", systemPrompt="Suche und fasse zusammen."),
            _node("model", "llm", provider="anthropic", model="claude-x"),
            _node("search", "tool", kind="web_search"),
            _node("end", "end"),
        ],
        "links": [["chat", "researcher"], ["model", "researcher"], ["search", "researcher"], ["researcher", "end"]],
    }
    result = json.loads(run_tool(available_tools(), ctx, "draft_set", json.dumps({"draft": draft})).content)
    assert result["ok"] is True, result["errors"]
    assert len(result["credentialSetup"]) == 2
    nodes = {node["ref"]: node["data"] for node in ctx.session.draft["nodes"]}
    assert nodes["model"]["credential"] == "Anthropic privat"
    assert (nodes["search"]["searchProvider"], nodes["search"]["credential"]) == ("brave", "Brave")

    # No Tavily credential and a credential of the wrong kind: both are errors of the check.
    patched = json.loads(
        run_tool(
            available_tools(),
            ctx,
            "draft_patch",
            json.dumps(
                {
                    "upsertNodes": [
                        {"ref": "search", "data": {"searchProvider": "tavily", "credential": None}},
                        {"ref": "model", "data": {"credential": "Brave"}},
                    ]
                }
            ),
        ).content
    )
    keys = {item.get("key") for item in patched["errors"]}
    assert keys == {"graph.webSearch.credential", "graph.credential.kind"}, patched["errors"]


def test_the_prompt_asks_for_the_date_tool_when_time_matters() -> None:
    """Reiseplaner run, 2026-11-30: no date tool, and every search asked for April 2025."""
    prompt = system_prompt(locale="de", tool_names=set(), brief={}, draft=None, check=None)
    assert "- Time: when the work depends on today's date" in prompt
    assert "connect a datetime tool" in prompt and "get today's date with it first" in prompt
