"""Reiseplaner, 2026-11-30: 'Test' for xAI, Brave and OpenAI and 'test' for Tavily.

Every spelling used to give the same credential, so the architect never reached Brave and
never set the search service. Now the kind that fits the node wins, then the spelling; the
search service follows the credential; errors name the credential and the fitting ones.
"""

from __future__ import annotations

import json

from app.architect import session as sessions
from app.architect.catalog_view import credential_overview_lines
from app.architect.draft import Lookup, credential_fit, decompile, resolve_named
from app.architect.loop import available_tools
from app.architect.tools import ToolContext, app_lookup, run_tool
from app.db import architect as store
from app.settings.models import CredentialCreate
from app.settings.service import create_credential

ROWS = [
    {"id": "tavily-1", "name": "test", "kind": "tavily"},
    {"id": "xai-1", "name": "Test", "kind": "xai"},
    {"id": "brave-1", "name": "Test", "kind": "brave"},
    {"id": "openai-1", "name": "Test", "kind": "openai"},
    {"id": "ant-1", "name": "agentus_pc", "kind": "anthropic"},
    {"id": "oai-2", "name": "agentus_pc", "kind": "openai"},
]
LOOKUP = Lookup(credentials=ROWS)


def _resolve(name: str, node_type: str, data: dict) -> tuple[str | None, str | None]:
    return resolve_named("credentialId", name, LOOKUP, credential_fit(node_type, "credentialId", data))


def test_the_kind_that_fits_the_node_wins_then_the_spelling() -> None:
    search = {"kind": "web_search"}
    assert _resolve("test", "tool", {**search, "searchProvider": "brave"}) == ("brave-1", None)
    # No service chosen: every search credential fits, the spelling decides.
    assert _resolve("test", "tool", search) == ("tavily-1", None)
    assert _resolve("Test", "tool", search) == ("brave-1", None)
    assert _resolve("agentus_pc", "llm", {"provider": "anthropic"}) == ("ant-1", None)
    assert _resolve("Test", "llm", {"provider": "openai"}) == ("openai-1", None)
    assert _resolve("brave-1", "tool", {"kind": "http"}) == ("brave-1", None)
    # HTTP takes any kind: three with the same spelling stay unclear, with kind and id.
    found, error = _resolve("Test", "tool", {"kind": "http"})
    assert found is None
    assert "fits several: 'Test' (xai, id xai-1), 'Test' (brave, id brave-1), 'Test' (openai, id openai-1)" in error
    assert "Write the id" in error


def test_the_prompt_shows_ids_where_names_repeat() -> None:
    lines = credential_overview_lines(ROWS)
    text = "\n".join(lines)
    assert "'Test' (brave, id brave-1)" in text and "'test' (tavily, id tavily-1)" in text
    assert "Some credentials share a name" in lines[-1]
    single = credential_overview_lines([{"id": "a", "name": "Claude", "kind": "anthropic"}])
    assert "'Claude' (anthropic)" in single[0] and not any("share a name" in line for line in single)


def test_a_network_read_in_keeps_the_id_where_names_repeat() -> None:
    document = {
        "schemaVersion": 1,
        "name": "Suche",
        "description": "Sucht.",
        "nodes": [
            {"id": "s", "type": "tool", "position": {"x": 0, "y": 0},
             "data": {"kind": "web_search", "searchProvider": "brave", "credentialId": "brave-1"}},
            {"id": "m", "type": "llm", "position": {"x": 0, "y": 0},
             "data": {"provider": "xai", "model": "grok", "credentialId": "xai-1"}},
        ],
        "edges": [],
    }
    unique = Lookup(credentials=[{"id": "xai-1", "name": "Grok", "kind": "xai"}, *ROWS[2:3]])
    data = {node["ref"]: node["data"] for node in decompile(document, LOOKUP).draft["nodes"]}
    assert all(item["credential"] in {"brave-1", "xai-1"} for item in data.values())
    data = {node["ref"]: node["data"] for node in decompile(document, unique).draft["nodes"]}
    assert sorted(item["credential"] for item in data.values()) == ["Grok", "Test"]


def test_drafting_with_the_reiseplaner_credentials(client) -> None:
    for name, kind in (("test", "tavily"), ("Test", "xai"), ("Test", "brave"), ("Test", "openai")):
        create_credential(CredentialCreate(name=name, kind=kind, secret=f"{kind}-key-0000000000000"))
    row = sessions.create("ollama", "qwen3:14b", None)
    ctx = ToolContext(session=store.get_session(row.id), cloud=False, lookup=app_lookup)
    draft = {
        "name": "Suche",
        "description": "Sucht im Web.",
        "nodes": [
            {"ref": "chat", "type": "chat_input"},
            {"ref": "sucher", "type": "agent", "data": {"displayName": "Sucher", "systemPrompt": "Suche."}},
            {"ref": "model", "type": "llm", "data": {"provider": "xai", "model": "grok-x", "credential": "Test"}},
            # What the architect wrote: the Tavily credential, no service.
            {"ref": "search", "type": "tool", "data": {"kind": "web_search", "credential": "test"}},
            {"ref": "end", "type": "end"},
        ],
        "links": [["chat", "sucher"], ["model", "sucher"], ["search", "sucher"], ["sucher", "end"]],
    }
    result = json.loads(run_tool(available_tools(), ctx, "draft_set", json.dumps({"draft": draft})).content)
    assert result["ok"] is True, result["errors"]
    assert "'search': web search with tavily, the kind of credential 'test'." in result["credentialSetup"]
    search = next(node for node in ctx.session.draft["nodes"] if node["ref"] == "search")
    assert search["data"]["searchProvider"] == "tavily"

    # A service that does not fit the credential: the error says which one it got and what fits.
    patched = json.loads(
        run_tool(
            available_tools(),
            ctx,
            "draft_patch",
            json.dumps({"upsertNodes": [{"ref": "search", "data": {"searchProvider": "exa"}}]}),
        ).content
    )
    texts = [item["text"] for item in patched["errors"] if item.get("key") == "graph.credential.kind"]
    assert len(texts) == 1
    assert "credential 'test' (tavily, id " in texts[0] and "does not fit web search with exa" in texts[0]
    assert "No stored credential fits" in texts[0] and "Or set searchProvider to tavily" in texts[0]


def test_the_prompt_says_how_language_folders_and_reports_work() -> None:
    """Reiseplaner, 2026-11-30: wrong advice on the output language, invented folders, changes claimed but not made."""
    from app.architect.prompt import system_prompt

    prompt = system_prompt(locale="de", tool_names=set(), brief={}, draft=None, check=None)
    assert "- Language: the run tells the orchestrator and every agent to answer in the user's language" in prompt
    assert "Name a fixed language in a prompt only when an output must always be in it" in prompt
    assert "- Folders:" in prompt and "Ask the user for it; never invent a path and never use a relative one." in prompt
    assert "C:\\Users\\name\\Documents\\Project" in prompt
    assert "- Report only what you did:" in prompt and "quote the changed line" in prompt
    assert "never mention nodes, agents or tools it does not have" in prompt
    assert "appear by name, or by id where names repeat" in prompt
