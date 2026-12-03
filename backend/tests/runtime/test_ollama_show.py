"""Architect model list, 2026-12-03: from a cold disk Ollama took up to 39 s for /api/show.

The list gave up after 5 s, and every model looked like one without tools. Now one show per
model runs in the background with a long timeout; the list waits a little and marks the
models not read yet as unknown; a required lookup waits for the answer.
"""

from __future__ import annotations

import json
import threading

import httpx
import pytest

from app.llm.catalog import list_installed
from app.runtime import ollama as ollama_mod
from tests.runtime.transport import install_transport

TAGS = {"models": [{"name": "slow:8b"}, {"name": "fast:8b"}]}
SHOW = {
    "capabilities": ["completion", "tools"],
    "model_info": {"general.architecture": "llama", "llama.block_count": 16},
}


def _clear() -> None:
    for cache in (
        ollama_mod._block_counts,
        ollama_mod._moe_flags,
        ollama_mod._show_seen,
        ollama_mod._show_payloads,
        ollama_mod._show_running,
    ):
        cache.clear()


@pytest.fixture(autouse=True)
def _fresh(monkeypatch):
    _clear()
    monkeypatch.setattr(ollama_mod, "_LIST_SHOW_WAIT_SEC", 0.3)
    monkeypatch.setattr(ollama_mod, "_SHOW_WAIT_SEC", 0.2)
    monkeypatch.setattr("app.llm.catalog.all_model_tags", lambda: {})
    yield
    _clear()


def _ollama(monkeypatch, release: threading.Event) -> list[str]:
    """Ollama with one model whose show waits for ``release``."""
    shows: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path.endswith("/api/tags"):
            return httpx.Response(200, json=TAGS)
        if path.endswith("/api/ps"):
            return httpx.Response(200, json={"models": []})
        model = json.loads(request.content.decode("utf-8"))["model"]
        shows.append(model)
        if model == "slow:8b":
            release.wait(10)
        return httpx.Response(200, json=SHOW)

    install_transport(monkeypatch, handler)
    return shows


def _running(name: str) -> object:
    return ollama_mod._show_running[ollama_mod._cache_key(name, None)]


def test_a_slow_show_leaves_the_model_unknown_not_without_tools(monkeypatch) -> None:
    release = threading.Event()
    shows = _ollama(monkeypatch, release)
    try:
        first = {item.name: item for item in list_installed().items}
        assert first["fast:8b"].tools is True and first["fast:8b"].info_missing is False
        assert first["slow:8b"].info_missing is True
        # The next list does not ask again while the first show still runs.
        list_installed()
        assert shows.count("slow:8b") == 1 and shows.count("fast:8b") == 1
    finally:
        release.set()
    _running("slow:8b").result(timeout=5)
    later = {item.name: item for item in list_installed().items}
    assert later["slow:8b"].tools is True and later["slow:8b"].info_missing is False
    assert shows.count("slow:8b") == 1


def test_a_required_lookup_waits_for_the_answer_and_a_quick_one_gives_up(monkeypatch) -> None:
    release = threading.Event()
    shows = _ollama(monkeypatch, release)
    # Not required: gives up after its short wait, the request goes on.
    assert ollama_mod.model_block_count("slow:8b") is None
    timer = threading.Timer(0.3, release.set)
    timer.start()
    try:
        # Required (a run start): waits for the same request instead of failing.
        assert ollama_mod.model_is_moe("slow:8b") is False
    finally:
        timer.cancel()
        release.set()
    assert ollama_mod.model_block_count("slow:8b") == 16
    assert shows == ["slow:8b"]


def test_a_failed_show_is_asked_again(monkeypatch) -> None:
    answers = iter([httpx.Response(500, json={"error": "busy"}), httpx.Response(200, json=SHOW)])

    def handler(request: httpx.Request) -> httpx.Response:
        return next(answers)

    install_transport(monkeypatch, handler)
    assert ollama_mod.model_block_count("fast:8b") is None
    assert ollama_mod.model_block_count("fast:8b") == 16
