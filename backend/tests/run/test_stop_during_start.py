"""Reiseplaner GG, 2026-12-03: Stop while the start still checked the models.

stop() ended a run that had no id yet; the start then wrote the row, saw the stop and left
the row "running" for good, without a log line. Now a stop before the row skips it, and a
row written in the same moment is closed. The history also lists the orchestrator's model.
"""

from __future__ import annotations

import threading

from fastapi.testclient import TestClient

from app.db.runs import get_run, list_runs
from app.run import controller as controller_mod
from app.run.controller import get_controller
from app.runtime.models import OllamaModel
from tests.run.test_controller import _save_mini


def _finished_run(client: TestClient) -> str:
    response = client.post("/api/run/start")
    assert response.status_code == 200
    thread = get_controller().thread
    if thread:
        thread.join(timeout=5)
    return response.json()["runId"]


def _runs() -> list[dict]:
    listed = list_runs(limit=20)
    return listed[0] if isinstance(listed, tuple) else listed


def test_a_stop_while_the_models_are_checked_records_no_run(client: TestClient, monkeypatch) -> None:
    _save_mini(startMessage="go")
    last = _finished_run(client)
    ctrl = get_controller()
    checking = threading.Event()
    release = threading.Event()
    real = controller_mod.RunController._vram_start

    def _slow(self, compiled, settings):
        checking.set()
        release.wait(5)
        return real(self, compiled, settings)

    monkeypatch.setattr(controller_mod.RunController, "_vram_start", _slow)
    result: dict = {}
    starter = threading.Thread(target=lambda: result.update(ctrl.start()))
    starter.start()
    assert checking.wait(5)
    assert ctrl.run_id is None  # the last run is no longer the current one
    assert ctrl.stop() == {"serviceStatus": "stopped"}
    release.set()
    starter.join(5)
    assert result == {"serviceStatus": "stopped"}
    assert [row["id"] for row in _runs()] == [last]
    assert get_run(last)["outcome"] == "succeeded"
    # The view of the last run keeps its outcome.
    assert ctrl.snapshot is not None and ctrl.snapshot.run_id == last and ctrl.snapshot.outcome == "succeeded"
    assert ctrl.service_status == "stopped"


def test_a_stop_right_when_the_row_is_written_closes_it(client: TestClient, monkeypatch) -> None:
    _save_mini(startMessage="go")
    ctrl = get_controller()
    real = controller_mod.insert_run

    def _insert_then_stop(**fields):
        real(**fields)
        # The stop lands after the row, before the run has its id.
        ctrl.stop()

    monkeypatch.setattr(controller_mod, "insert_run", _insert_then_stop)
    result = ctrl.start()
    assert result["serviceStatus"] == "stopped"
    row = get_run(result["runId"])
    assert row["outcome"] == "cancelled" and row["ended_at"]
    assert [item["outcome"] for item in _runs()] == ["cancelled"]


def test_the_history_lists_the_orchestrator_s_model(client: TestClient, monkeypatch) -> None:
    from tests.run.test_validate import _orchestrator_doc

    doc = _orchestrator_doc()
    doc["nodes"].append(
        {"id": "chief", "type": "llm", "position": {"x": 0, "y": 0}, "data": {"provider": "ollama", "model": "qwen3:8b"}}
    )
    for edge in doc["edges"]:
        if edge["target"] == "orch" and edge["targetHandle"] == "llm":
            edge["source"] = "chief"
    monkeypatch.setattr(
        "app.runtime.ollama.list_ollama_models",
        lambda *a, **k: [OllamaModel(name="llama3.2:1b"), OllamaModel(name="qwen3:8b")],
    )
    from app.db.engine import utc_now
    from app.db.networks import NetworkRow, upsert_network
    from app.settings.models import AppSettingsPatch
    from app.settings.service import patch_settings

    upsert_network(
        NetworkRow(id="net-o", name="team", description=None, tags=[], document=doc, updated_at=utc_now(), last_used_at=None, last_run_id=None)
    )
    patch_settings(AppSettingsPatch(active_network_id="net-o"))
    response = client.post("/api/run/start")
    assert response.status_code == 200, response.json()
    models = get_run(response.json()["runId"])["models"]
    client.post("/api/run/stop")
    assert models == [
        {"provider": "ollama", "model": "qwen3:8b"},
        {"provider": "ollama", "model": "llama3.2:1b"},
    ]
