"""Stop ends a running terminal command and the knowledge index (analysis 2026-12-07, E1).

Before, stop() gave up after 10 s while the command ran to its timeout (up to 600 s) and
every new start was refused with run.busy until then.
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

import pytest

from app.db import init
from app.db.engine import utc_now
from app.db.network_rag import get_collection
from app.db.networks import NetworkRow, upsert_network
from app.run.graph_models import GraphNode
from app.run.knowledge import index_node
from app.runtime import embeddings
from app.runtime.errors import RuntimeApiError
from app.runtime.models import EmbedRequest, EmbedResult
from app.tools import terminal_tool


def test_stop_kills_a_running_command(tmp_path: Path) -> None:
    (tmp_path / "slow.py").write_text(
        "import pathlib, time\ntime.sleep(4)\npathlib.Path('DONE').write_text('x')\n", encoding="utf-8"
    )
    start = time.monotonic()
    result = terminal_tool._spawn(
        tmp_path, [sys.executable, "slow.py"], 60, should_stop=lambda: time.monotonic() - start > 0.5
    )
    assert result.error_key == "tools.terminal.cancelled"
    assert time.monotonic() - start < 3
    time.sleep(4.5)
    assert not (tmp_path / "DONE").exists()  # the process is gone, not just left behind


def test_a_command_without_stop_still_ends_normally(tmp_path: Path) -> None:
    result = terminal_tool._spawn(tmp_path, [sys.executable, "-c", "print('ok')"], 30, should_stop=lambda: False)
    assert result.ok and result.result["stdout"].strip() == "ok"


def test_embedding_stops_between_batches(monkeypatch) -> None:
    calls: list[int] = []

    def _once(req: EmbedRequest) -> EmbedResult:
        calls.append(len(req.texts))
        return EmbedResult(vectors=[[1.0] for _ in req.texts], dimension=1, model=req.model)

    monkeypatch.setattr(embeddings, "_embed_once", _once)
    request = EmbedRequest(texts=["t"] * 200, model="m")
    with pytest.raises(RuntimeApiError) as caught:
        embeddings.embed(request, should_stop=lambda: len(calls) >= 1)
    assert caught.value.error_key == "run.cancelled"
    assert calls == [64]


def _knowledge(tmp_path: Path) -> GraphNode:
    upsert_network(
        NetworkRow(
            id="net-stop",
            name="kb",
            description=None,
            tags=[],
            document={"schemaVersion": 1, "name": "kb", "nodes": [], "edges": []},
            updated_at=utc_now(),
            last_used_at=None,
            last_run_id=None,
        )
    )
    folder = tmp_path / "notes"
    folder.mkdir()
    for index in range(3):
        (folder / f"note{index}.md").write_text(f"# Note {index}\ntext", encoding="utf-8")
    return GraphNode(
        id="k1",
        type="knowledge",
        position={"x": 0, "y": 0},
        data={"sourcePath": str(folder), "embeddingModel": "nomic-embed-text"},
    )


def test_stop_before_the_index_leaves_it_untouched(monkeypatch, api_env, tmp_path: Path) -> None:
    init()
    node = _knowledge(tmp_path)
    monkeypatch.setattr("app.runtime.embeddings.embed", lambda req, **_kwargs: pytest.fail("embedded after stop"))
    state = index_node("net-stop", node, data_dir=str(tmp_path / "appdata"), force=True, should_stop=lambda: True)
    assert state == "cancelled"
    assert get_collection("net-stop", "k1") is None  # not marked as failed


def test_stop_during_embedding_is_cancelled_not_failed(monkeypatch, api_env, tmp_path: Path) -> None:
    init()
    node = _knowledge(tmp_path)
    stopped = {"now": False}

    def _embed(req, *, should_stop=None):
        stopped["now"] = True  # Stop arrives while the batches run
        assert should_stop is not None and should_stop()
        raise RuntimeApiError("run.cancelled")

    monkeypatch.setattr("app.runtime.embeddings.embed", _embed)
    state = index_node(
        "net-stop", node, data_dir=str(tmp_path / "appdata"), force=True, should_stop=lambda: stopped["now"]
    )
    assert state == "cancelled"
    assert get_collection("net-stop", "k1") is None
