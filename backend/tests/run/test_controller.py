from __future__ import annotations

import time

from fastapi.testclient import TestClient

from app.db.networks import NetworkRow, upsert_network
from app.db.engine import utc_now
from app.run.controller import get_controller
from app.run.help_bridge import get_help_degraded
from app.settings.models import AppSettingsPatch
from app.settings.service import is_run_busy, patch_settings
from tests.run.conftest import keeps, mini_doc


def _save_mini(active: bool = True, **chat: object) -> str:
    doc = mini_doc(**chat)
    upsert_network(
        NetworkRow(
            id="net-1",
            name="mini",
            description=None,
            tags=[],
            document=doc,
            updated_at=utc_now(),
            last_used_at=None,
            last_run_id=None,
        )
    )
    if active:
        patch_settings(AppSettingsPatch(active_network_id="net-1"))
    return "net-1"


def test_start_without_active(client: TestClient) -> None:
    response = client.post("/api/run/start")
    assert response.status_code == 409
    assert response.json()["messageKey"] == "run.noActiveNetwork"


def test_finished_snapshot_carries_outcome(client: TestClient) -> None:
    _save_mini(startMessage="go")
    response = client.post("/api/run/start")
    assert response.status_code == 200
    thread = get_controller().thread
    if thread:
        thread.join(timeout=5)
    time.sleep(0.05)
    snap = get_controller().snapshot
    assert snap is not None
    assert snap.outcome == "succeeded"
    assert snap.service_status == "stopped"
    body = client.get("/api/run").json()
    assert body["outcome"] == "succeeded"


def test_start_succeeds_and_teardown_unloads(client: TestClient) -> None:
    _save_mini(startMessage="go")
    response = client.post("/api/run/start")
    assert response.status_code == 200
    run_id = response.json()["runId"]
    thread = get_controller().thread
    if thread:
        thread.join(timeout=5)
    time.sleep(0.05)
    listed = client.get("/api/runs")
    items = listed.json()["items"]
    assert items[0]["id"] == run_id
    assert items[0]["outcome"] == "succeeded"
    assert keeps  # extras released at start and teardown
    assert get_help_degraded() is False


def test_knowledge_index_is_visible_while_starting(client: TestClient, tmp_path, monkeypatch) -> None:
    folder = tmp_path / "docs"
    folder.mkdir()
    (folder / "a.md").write_text("# Titel\nText", encoding="utf-8")
    doc = mini_doc(startMessage="go")
    doc["nodes"].append(
        {
            "id": "kn",
            "type": "knowledge",
            "position": {"x": 0, "y": 0},
            "data": {
                "displayName": "Akten",
                "sourcePath": str(folder),
                "embeddingModel": "nomic-embed-text",
            },
        }
    )
    doc["edges"].append(
        {
            "id": "ek",
            "source": "kn",
            "sourceHandle": "knowledge",
            "target": "ag",
            "targetHandle": "knowledge",
        }
    )
    upsert_network(
        NetworkRow(
            id="net-1",
            name="mini",
            description=None,
            tags=[],
            document=doc,
            updated_at=utc_now(),
            last_used_at=None,
            last_run_id=None,
        )
    )
    patch_settings(AppSettingsPatch(active_network_id="net-1"))
    seen: dict[str, object] = {}

    def _index(network_id, node, *, data_dir, force=False, on_progress=None, should_stop=None):
        del network_id, data_dir, force
        if on_progress:
            on_progress("read", {})
            on_progress("embed", {"chunks": 2, "model": "nomic-embed-text"})
        ctrl = get_controller()
        assert ctrl.snapshot is not None
        runtime = ctrl.snapshot.nodes_runtime[node.id]
        seen["status"] = ctrl.service_status
        seen["wait"] = runtime.wait_reason
        seen["current"] = list(ctrl.snapshot.activity.current_node_ids)
        seen["phase"] = ctrl.slice().phase
        seen["label"] = ctrl.slice().phase_label
        return "ready"

    monkeypatch.setattr("app.run.controller.index_node", _index)
    response = client.post("/api/run/start")
    assert response.status_code == 200, response.json()
    assert seen == {
        "status": "starting",
        "wait": "index",
        "current": ["kn"],
        "phase": "index",
        "label": "Akten",
    }
    run_id = response.json()["runId"]
    thread = get_controller().thread
    if thread:
        thread.join(timeout=5)
    logs = client.get(f"/api/runs/{run_id}/logs").json()["items"]
    messages = [row["message"] for row in logs]
    assert "run.knowledgeIndex.start" in messages
    assert "run.knowledgeIndex.embed" in messages
    assert "run.knowledgeIndex.ready" in messages
    assert get_controller().slice().phase is None


def test_run_persists_logs_steps_and_chat(client: TestClient) -> None:
    _save_mini(startMessage="go")
    response = client.post("/api/run/start")
    assert response.status_code == 200
    run_id = response.json()["runId"]
    thread = get_controller().thread
    if thread:
        thread.join(timeout=5)
    time.sleep(0.05)
    logs = client.get(f"/api/runs/{run_id}/logs").json()["items"]
    messages = [row["message"] for row in logs]
    assert "run.start" in messages
    assert "run.chat.user" in messages
    assert "run.llm.start" in messages
    assert "run.agent.done" in messages
    assert "run.succeeded" in messages
    assert any(row.get("nodeId") for row in logs)
    detail = client.get(f"/api/runs/{run_id}").json()
    assert detail["steps"]
    assert detail["calls"]
    assert detail["chat"]


def test_start_busy(client: TestClient) -> None:
    _save_mini(requireInput=True)
    first = client.post("/api/run/start")
    assert first.status_code == 200
    second = client.post("/api/run/start")
    assert second.status_code == 409
    assert second.json()["messageKey"] == "run.busy"
    assert is_run_busy() is True
    client.post("/api/run/stop")


def test_finish_does_not_overwrite_cancelled(client: TestClient) -> None:
    _save_mini(requireInput=True)
    client.post("/api/run/start")
    run_id = get_controller().run_id
    client.post("/api/run/stop")
    get_controller().finish("succeeded")
    listed = client.get("/api/runs").json()["items"]
    assert listed[0]["id"] == run_id
    assert listed[0]["outcome"] == "cancelled"


def test_stop_while_waiting(client: TestClient) -> None:
    _save_mini(requireInput=True)
    client.post("/api/run/start")
    assert get_help_degraded() is False
    stop = client.post("/api/run/stop")
    assert stop.status_code == 200
    assert stop.json()["serviceStatus"] == "stopped"
    listed = client.get("/api/runs").json()["items"]
    assert listed[0]["outcome"] == "cancelled"
    assert get_help_degraded() is False


def test_chat_persisted_while_running(client: TestClient) -> None:
    _save_mini(requireInput=True)
    start = client.post("/api/run/start")
    assert start.status_code == 200
    run_id = get_controller().run_id
    assert run_id
    deadline = time.time() + 5
    while time.time() < deadline:
        snap = client.get("/api/run").json()
        if snap and snap.get("serviceStatus") == "running":
            break
        time.sleep(0.05)
    chat = client.post("/api/run/chat", json={"text": "hello from user"})
    assert chat.status_code == 204
    stored = client.get(f"/api/runs/{run_id}").json()
    assert isinstance(stored.get("chat"), list)
    assert stored["chat"][0]["role"] == "user"
    assert "hello from user" in stored["chat"][0]["content"]
    live = client.get("/api/run").json()
    messages = (live.get("chat") or {}).get("messages") or []
    assert messages and messages[0]["role"] == "user"
    client.post("/api/run/stop")


def test_chat_without_chat_input(client: TestClient) -> None:
    doc = mini_doc()
    doc["nodes"] = [n for n in doc["nodes"] if n["id"] != "in"]
    doc["edges"] = [e for e in doc["edges"] if e["source"] != "in"]
    upsert_network(
        NetworkRow(
            id="net-1",
            name="batch",
            description=None,
            tags=[],
            document=doc,
            updated_at=utc_now(),
            last_used_at=None,
            last_run_id=None,
        )
    )
    patch_settings(AppSettingsPatch(active_network_id="net-1"))
    start = client.post("/api/run/start")
    assert start.status_code == 200
    chat = client.post("/api/run/chat", json={"text": "hi"})
    assert chat.status_code == 409
    get_controller().thread and get_controller().thread.join(timeout=5)
    client.post("/api/run/stop")


def test_data_location_busy(client: TestClient) -> None:
    _save_mini(requireInput=True)
    client.post("/api/run/start")
    response = client.post("/api/data-location", json={"path": "C:/tmp/x", "copy": False})
    assert response.status_code == 409
    assert response.json()["messageKey"] == "dataDir.busy"
    client.post("/api/run/stop")


def test_unexpected_start_error_is_start_failed(client: TestClient, monkeypatch) -> None:
    _save_mini(startMessage="go")

    def boom():
        raise RuntimeError("boom sk-abcdefghijk")

    monkeypatch.setattr("app.run.controller.load_settings", boom)
    response = client.post("/api/run/start")
    assert response.status_code == 500
    body = response.json()
    assert body["messageKey"] == "run.startFailed"
    assert body["messageKey"] != "run.invalidNetwork"
    assert "sk-***" in body["message"]
    assert "sk-abcdefghijk" not in body["message"]
    assert get_controller().is_busy() is False


def test_persist_error_on_start_keeps_its_key(client: TestClient, monkeypatch) -> None:
    from app.db.errors import PersistError

    _save_mini(startMessage="go")

    def boom():
        raise PersistError("store.locked")

    monkeypatch.setattr("app.run.controller.load_settings", boom)
    response = client.post("/api/run/start")
    assert response.status_code == 400
    assert response.json()["messageKey"] == "store.locked"
    assert get_controller().is_busy() is False


def test_clip_log_strings_keeps_valid_json() -> None:
    from app.run.controller import _clip_log_strings

    long_text = "a" * 50
    clipped = _clip_log_strings({"text": long_text, "n": 1}, limit=10)
    assert isinstance(clipped, dict)
    assert clipped["text"] == "aaaaaaaaaa..."
    assert clipped["n"] == 1
    nested = _clip_log_strings({"body": {"text": long_text}}, limit=8)
    assert nested["body"]["text"].endswith("...")
    assert len(nested["body"]["text"]) == 11


def test_start_refuses_while_old_harness_alive(client: TestClient) -> None:
    import threading

    _save_mini()
    release = threading.Event()
    lingering = threading.Thread(target=release.wait, daemon=True)
    lingering.start()
    ctrl = get_controller()
    ctrl.thread = lingering
    try:
        response = client.post("/api/run/start")
        assert response.status_code == 409
        assert response.json()["messageKey"] == "run.busy"
    finally:
        release.set()
        lingering.join(timeout=2)
        ctrl.thread = None
