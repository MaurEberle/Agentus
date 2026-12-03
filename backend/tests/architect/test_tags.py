"""The architect tags a finished network, preferring tags already in use (architect page, 2026-12-03)."""

from __future__ import annotations

import json

from app.architect import session as sessions
from app.architect.catalog_view import tag_overview_lines, tags_in_use
from app.architect.draft import MAX_TAG_LENGTH, MAX_TAGS, clean_tags
from app.architect.prompt import _state, system_prompt
from app.db import architect as store
from tests.architect.test_closing import DRAFT, _installed, _network, _tool

UNTAGGED = {key: value for key, value in DRAFT.items() if key != "tags"}


def _url(session_id: str) -> str:
    return f"/api/architect/sessions/{session_id}"


def test_tags_are_trimmed_and_kept_once() -> None:
    assert clean_tags(["  Recherche ", "recherche", "Web   Suche", "", None, 7]) == ["Recherche", "Web Suche", "7"]
    assert clean_tags(["x" * 80]) == ["x" * MAX_TAG_LENGTH]
    assert len(clean_tags([f"t{index}" for index in range(40)])) == MAX_TAGS
    assert clean_tags("Recherche") == [] and clean_tags(None) == []


def test_tags_in_use_are_counted_ignoring_case(client, monkeypatch) -> None:
    _installed(monkeypatch)
    assert tags_in_use() == []
    assert tag_overview_lines() == ["- None yet: choose short tags of your own in the user's language."]
    _network(client, {**DRAFT, "name": "Eins", "tags": ["Recherche", "Web"]})
    _network(client, {**DRAFT, "name": "Zwei", "tags": ["recherche", "Text"]})
    _network(client, {**DRAFT, "name": "Drei", "tags": ["Recherche"]})
    assert tags_in_use() == [("Recherche", 3), ("Text", 1), ("Web", 1)]
    assert tag_overview_lines() == ["- Recherche (3), Text (1), Web (1)"]
    many = [(f"t{index:02}", 1) for index in range(65)]
    assert tag_overview_lines(many)[0].endswith(", t59 (1) and 5 more")


def test_the_prompt_lists_the_tags_in_use_and_the_rule(client, monkeypatch) -> None:
    _installed(monkeypatch)
    _network(client, {**DRAFT, "tags": ["Recherche", "Web"]})
    prompt = system_prompt(locale="de", tool_names=set(), brief={}, draft=None, check=None)
    section = prompt.split("## Tags of the user's networks", 1)[1]
    assert section.split("\n", 2)[1] == "- Recherche (1), Web (1)"
    assert "give it 2 to 5 tags with draft_patch before you propose closing" in prompt
    assert "Take them from the tags of the user's networks below first, spelled exactly as there" in prompt
    # The architect sees the draft's tags next to name and description.
    row = sessions.create("ollama", "qwen3:14b", None)
    _tool(row.id, "draft_set", {"draft": DRAFT})
    assert "Text" in _state({}, store.get_session(row.id).draft, None).split("nodes", 1)[0]


def test_a_proposal_without_tags_is_refused_and_names_the_tags_in_use(client, monkeypatch) -> None:
    _installed(monkeypatch)
    _network(client, {**DRAFT, "name": "Vorhanden", "tags": ["Recherche", "Text"]})
    row = sessions.create("ollama", "qwen3:14b", None)
    assert _tool(row.id, "draft_set", {"draft": UNTAGGED}).ok
    refused = _tool(row.id, "propose_create", {"summary": "Eine Kette."})
    assert not refused.ok and refused.key == "architect.tool.proposeNoTags"
    assert json.loads(refused.content)["tagsInUse"] == ["Recherche", "Text"]
    assert store.get_session(row.id).proposal is None

    assert _tool(row.id, "draft_patch", {"tags": ["Text", " text ", "Kette"]}).ok
    assert store.get_session(row.id).draft["tags"] == ["Text", "Kette"]
    assert _tool(row.id, "propose_create", {"summary": "Eine Kette."}).ok
    applied = client.post(f"{_url(row.id)}/apply", json={}).json()
    saved = client.get(f"/api/networks/{applied['networkId']}").json()
    assert saved["tags"] == ["Text", "Kette"]


def test_the_user_sets_tags_above_the_brief(client, monkeypatch) -> None:
    _installed(monkeypatch)
    row = sessions.create("ollama", "qwen3:14b", None)
    # Tags alone already make a draft head, as name and description do.
    head = client.patch(_url(row.id), json={"network": {"tags": [" Recherche ", "recherche", "Web"]}})
    assert head.status_code == 200, head.text
    assert head.json()["draft"]["tags"] == ["Recherche", "Web"]
    # The architect's draft_set without tags keeps them, as it keeps name and description.
    _tool(row.id, "draft_set", {"draft": UNTAGGED})
    kept = store.get_session(row.id).draft
    assert kept["tags"] == ["Recherche", "Web"] and kept["nodes"]
    # Changing the tags leaves the rest of the draft alone.
    changed = client.patch(_url(row.id), json={"network": {"tags": ["Web"]}}).json()["draft"]
    assert changed["tags"] == ["Web"] and changed["name"] == DRAFT["name"] and len(changed["nodes"]) == len(kept["nodes"])

    empty = sessions.create("ollama", "qwen3:14b", None)
    client.patch(_url(empty.id), json={"network": {"tags": ["Web"]}})
    assert client.patch(_url(empty.id), json={"network": {"tags": []}}).json()["draft"] is None
