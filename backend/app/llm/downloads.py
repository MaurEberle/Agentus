"""One-at-a-time Hugging Face pulls. The queue survives a restart."""

from __future__ import annotations

import logging
import os
import threading
import time
import uuid
from collections import deque
from typing import Any

from pydantic import Field

from app.common.http import client
from app.db.engine import json_dumps, json_loads, locked, transaction, utc_now
from app.http.app import ApiModel
from app.llm import companion as companions
from app.llm.blobs import discard_blob_files, fetch_manifest_digests, stored_digests
from app.llm.hub import pull_check, valid_pull_model, valid_repo_id
from app.llm.ple import installed_table_state
from app.llm.pull import pull_events
from app.llm.usage import model_usages
from app.runtime.errors import RuntimeApiError
from app.runtime.ollama import resident_index, tag_key
from app.runtime.urls import ollama_native_root, settings_roots

log = logging.getLogger("agentus.downloads")

_LOCK = threading.Lock()
_CANCEL = threading.Event()
_THREAD: threading.Thread | None = None
_PROGRESS: dict[str, dict[str, int | float]] = {}
_SAMPLES: deque[tuple[float, int]] = deque()


class DownloadJob(ApiModel):
    id: str
    model: str
    label: str
    publisher: str | None = None
    size_bytes: int | None = Field(default=None, alias="sizeBytes")
    status: str
    error_key: str | None = Field(default=None, alias="errorKey")
    completed: int | None = None
    total: int | None = None
    rate_bps: int | None = Field(default=None, alias="rateBps")
    # model (Ollama pull), companion (second file), merge (joining both), create (registering).
    phase: str | None = None
    # File name of the second file a model needs (Qwen4 n-gram table), when it has one.
    companion: str | None = None
    # Only the table for an installed model: no pull, download and join (2026-12-08).
    repair: bool = False


class DownloadList(ApiModel):
    paused: bool = False
    items: list[DownloadJob] = Field(default_factory=list)


class DownloadCreate(ApiModel):
    model: str
    label: str = ""
    publisher: str | None = None
    size_bytes: int | None = Field(default=None, alias="sizeBytes")
    # Repo path of a second file to download and join (``*.gguf_file``), from the hub.
    companion: str | None = None
    companion_bytes: int | None = Field(default=None, alias="companionBytes")
    # The repo that file is in, when not the model's own (a table named in the model card).
    companion_repo: str | None = Field(default=None, alias="companionRepo")
    # The model is installed and lacks its table: fetch and join that, pull nothing.
    repair: bool = False


class DownloadIds(ApiModel):
    ids: list[str] = Field(default_factory=list)


def _companion(row: Any) -> dict[str, Any] | None:
    try:
        raw = row["companion"]
    except (IndexError, KeyError):
        return None
    loaded = json_loads(raw, default=None) if raw else None
    return loaded if isinstance(loaded, dict) and isinstance(loaded.get("path"), str) else None


def _row_job(row: Any) -> DownloadJob:
    progress = _PROGRESS.get(str(row["id"]), {})
    completed = progress.get("completed")
    total = progress.get("total")
    rate = progress.get("rate")
    extra = _companion(row)
    return DownloadJob(
        id=str(row["id"]),
        model=str(row["model"]),
        label=str(row["label"]),
        publisher=str(row["publisher"]) if row["publisher"] else None,
        size_bytes=int(row["size_bytes"]) if isinstance(row["size_bytes"], int) else None,
        status=str(row["status"]),
        error_key=str(row["error_key"]) if row["error_key"] else None,
        completed=int(completed) if isinstance(completed, (int, float)) else None,
        total=int(total) if isinstance(total, (int, float)) else None,
        rate_bps=int(rate) if isinstance(rate, (int, float)) and rate > 0 else None,
        phase=str(progress["phase"]) if isinstance(progress.get("phase"), str) else None,
        companion=str(extra["path"]).rsplit("/", 1)[-1] if extra else None,
        repair=bool(extra and extra.get("repair")),
    )


def _gate_paused(conn: Any) -> bool:
    row = conn.execute("SELECT paused FROM download_gate WHERE id = 1").fetchone()
    return bool(row and int(row["paused"]))


def list_downloads() -> DownloadList:
    with locked("workspace") as conn:
        paused = _gate_paused(conn)
        rows = conn.execute(
            """
            SELECT * FROM model_downloads
            ORDER BY
              CASE status
                WHEN 'running' THEN 0
                WHEN 'queued' THEN 1
                WHEN 'paused' THEN 2
                WHEN 'error' THEN 3
                WHEN 'stopped' THEN 4
                ELSE 5
              END,
              position ASC,
              created_at ASC
            """
        ).fetchall()
    return DownloadList(paused=paused, items=[_row_job(row) for row in rows])


def _next_position(conn: Any) -> int:
    row = conn.execute("SELECT COALESCE(MAX(position), 0) AS n FROM model_downloads").fetchone()
    return int(row["n"]) + 1


def _front_position(conn: Any) -> int:
    row = conn.execute("SELECT COALESCE(MIN(position), 1) AS n FROM model_downloads").fetchone()
    return int(row["n"]) - 1


def _installed_before(model: str) -> bool:
    """M19: True when Ollama already has this tag, or when that cannot be told.

    Unknown counts as installed: removing the entry then never deletes a model.
    """
    root = settings_roots()[0] or ollama_native_root("")
    try:
        with client(timeout_sec=5.0) as http:
            response = http.get(f"{root}/api/tags")
        if response.status_code != 200:
            return True
        payload = response.json()
    except Exception:
        return True
    rows = payload.get("models") if isinstance(payload, dict) else None
    if not isinstance(rows, list):
        return True
    wanted = tag_key(model)
    for row in rows:
        if isinstance(row, dict) and tag_key(str(row.get("name") or row.get("model") or "")) == wanted:
            return True
    return False


def _companion_json(path: str, body: DownloadCreate, source: str | None) -> str | None:
    if not path:
        return None
    data: dict[str, Any] = {"path": path, "bytes": body.companion_bytes if (body.companion_bytes or 0) > 0 else None}
    if source:
        data["repo"] = source
    if body.repair:
        data["repair"] = True
    return json_dumps(data)


def enqueue(body: DownloadCreate) -> DownloadList:
    model = body.model.strip()
    extra = (body.companion or "").strip()
    if extra and not companions.valid_companion_path(extra):
        raise RuntimeApiError("models.pull.companionInvalid")
    source = (body.companion_repo or "").strip() or None
    if source and not valid_repo_id(source):
        raise RuntimeApiError("models.pull.companionInvalid")
    if body.repair:
        # Installed under any name, from Hugging Face or not; only its table is fetched.
        if not model or len(model) > 300:
            raise RuntimeApiError("models.pull.invalid")
        if not extra or (source is None and companions.repo_of(model) is None):
            raise RuntimeApiError("models.pull.companionInvalid")
        state = installed_table_state(model)
        if state is None or not state.needs_table:
            raise RuntimeApiError("models.repair.notNeeded")
        preinstalled = True
    else:
        if not valid_pull_model(model):
            raise RuntimeApiError("models.pull.invalid")
        # A tag the registry does not know failed only once the queue reached it, without a
        # word in any log (DavidAU "…-Q4_K_M-imat.gguf", analysis 2026-12-08); a GGUF made
        # for another engine or a Qwen4 file without its n-gram table downloaded in full and
        # never loaded. Whatever cannot be told passes.
        check = pull_check(model)
        if check.problem:
            raise RuntimeApiError(check.problem)
        if check.needs_table is False:
            extra = ""  # the file has its table: the hub offers the second file for the whole repo
        elif check.needs_table and not extra:
            raise RuntimeApiError("models.pull.tableMissing")
        preinstalled = _installed_before(model)
    companion_json = _companion_json(extra, body, source)
    label = body.label.strip() or model
    now = utc_now()
    with transaction("workspace") as conn:
        existing = conn.execute(
            "SELECT id FROM model_downloads WHERE model = ? AND status IN ('queued', 'running', 'paused')",
            (model,),
        ).fetchone()
        if existing is None:
            conn.execute(
                """
                INSERT INTO model_downloads (
                  id, model, label, publisher, size_bytes, status, position, created_at, updated_at,
                  preinstalled, companion
                ) VALUES (?, ?, ?, ?, ?, 'queued', ?, ?, ?, ?, ?)
                """,
                (
                    uuid.uuid4().hex,
                    model,
                    label[:180],
                    (body.publisher or "").strip() or None,
                    body.size_bytes if isinstance(body.size_bytes, int) and body.size_bytes > 0 else None,
                    _next_position(conn),
                    now,
                    now,
                    1 if preinstalled else 0,
                    companion_json,
                ),
            )
    ensure_worker()
    return list_downloads()


def _set_status(conn: Any, download_id: str, status: str, *, front: bool = False) -> None:
    position = _front_position(conn) if front else None
    if position is None:
        conn.execute(
            "UPDATE model_downloads SET status = ?, updated_at = ? WHERE id = ?",
            (status, utc_now(), download_id),
        )
        return
    conn.execute(
        "UPDATE model_downloads SET status = ?, position = ?, updated_at = ? WHERE id = ?",
        (status, position, utc_now(), download_id),
    )


def _running_id(conn: Any) -> str | None:
    row = conn.execute("SELECT id FROM model_downloads WHERE status = 'running' LIMIT 1").fetchone()
    return str(row["id"]) if row else None


def pause_all() -> DownloadList:
    with transaction("workspace") as conn:
        conn.execute("UPDATE download_gate SET paused = 1 WHERE id = 1")
        running = _running_id(conn)
        if running:
            _set_status(conn, running, "queued", front=True)
    _CANCEL.set()
    return list_downloads()


def resume_all() -> DownloadList:
    """Open the gate and put paused rows back in line. The first one starts."""
    with transaction("workspace") as conn:
        conn.execute("UPDATE download_gate SET paused = 0 WHERE id = 1")
        conn.execute(
            "UPDATE model_downloads SET status = 'queued', updated_at = ? WHERE status = 'paused'",
            (utc_now(),),
        )
    ensure_worker()
    return list_downloads()


def pause_one(download_id: str) -> DownloadList:
    with transaction("workspace") as conn:
        row = conn.execute("SELECT status FROM model_downloads WHERE id = ?", (download_id,)).fetchone()
        if row and row["status"] in {"running", "queued"}:
            _set_status(conn, download_id, "paused")
            if row["status"] == "running":
                _CANCEL.set()
    return list_downloads()


def resume_one(download_id: str) -> DownloadList:
    with transaction("workspace") as conn:
        row = conn.execute("SELECT status FROM model_downloads WHERE id = ?", (download_id,)).fetchone()
        if row and row["status"] in {"paused", "stopped", "error"}:
            _set_status(conn, download_id, "queued", front=True)
    ensure_worker()
    return list_downloads()


def stop_one(download_id: str) -> DownloadList:
    with transaction("workspace") as conn:
        row = conn.execute("SELECT status FROM model_downloads WHERE id = ?", (download_id,)).fetchone()
        if row and row["status"] in {"running", "queued", "paused"}:
            _set_status(conn, download_id, "stopped")
            if row["status"] == "running":
                _CANCEL.set()
    return list_downloads()


def _save_digests(download_id: str, digests: set[str]) -> None:
    with transaction("workspace") as conn:
        conn.execute(
            "UPDATE model_downloads SET digests = ?, updated_at = ? WHERE id = ?",
            (json_dumps(sorted(digests)), utc_now(), download_id),
        )


def _forget_installed(model: str) -> None:
    if model_usages(model) or tag_key(model) in resident_index():
        return
    root = settings_roots()[0] or ollama_native_root("")
    if not root:
        return
    try:
        with client(timeout_sec=120.0) as http:
            response = http.request("DELETE", f"{root}/api/delete", json={"model": model})
        if response.status_code not in {200, 404}:
            return
    except Exception:
        return


def _discard(model: str, remembered: list[str], *, preinstalled: bool = False) -> None:
    digests = list(dict.fromkeys([*remembered, *fetch_manifest_digests(model)]))
    if not preinstalled:
        _forget_installed(model)
    # Blobs a manifest still names stay; only partial and orphaned files go.
    discard_blob_files(digests)


def remove_downloads(ids: list[str]) -> DownloadList:
    clean = [item.strip() for item in ids if item.strip()]
    if not clean:
        return list_downloads()
    with transaction("workspace") as conn:
        marks = ",".join("?" for _ in clean)
        rows = conn.execute(
            f"SELECT id, model, digests, status, preinstalled FROM model_downloads WHERE id IN ({marks})",
            clean,
        ).fetchall()
        running = _running_id(conn)
        if running and running in clean:
            _set_status(conn, running, "stopped")
            _CANCEL.set()
        conn.execute(f"DELETE FROM model_downloads WHERE id IN ({marks})", clean)
    cancelled = any(row["status"] == "running" for row in rows)
    if cancelled:
        time.sleep(0.4)
    for row in rows:
        companions.cleanup_staging(str(row["id"]))
        if row["status"] == "done":
            continue
        remembered = stored_digests(str(row["digests"]) if row["digests"] is not None else "[]")
        _discard(str(row["model"]), remembered, preinstalled=bool(row["preinstalled"]))
    return list_downloads()


def recover_after_restart() -> None:
    """A kill mid-pull leaves status running. A paused gate keeps that job queued."""
    with transaction("workspace") as conn:
        running = _running_id(conn)
        if not running:
            return
        if _gate_paused(conn):
            _set_status(conn, running, "queued", front=True)


def _claim() -> Any | None:
    with transaction("workspace") as conn:
        if _gate_paused(conn):
            return None
        row = conn.execute(
            "SELECT * FROM model_downloads WHERE status = 'running' ORDER BY position ASC LIMIT 1"
        ).fetchone()
        if row is None:
            row = conn.execute(
                "SELECT * FROM model_downloads WHERE status = 'queued' ORDER BY position ASC, created_at ASC LIMIT 1"
            ).fetchone()
            if row is None:
                return None
            conn.execute(
                "UPDATE model_downloads SET status = 'running', updated_at = ? WHERE id = ?",
                (utc_now(), row["id"]),
            )
        return row


def _finish(download_id: str, status: str, error_key: str | None = None) -> None:
    with transaction("workspace") as conn:
        current = conn.execute("SELECT status FROM model_downloads WHERE id = ?", (download_id,)).fetchone()
        if current is None or current["status"] != "running":
            return
        conn.execute(
            "UPDATE model_downloads SET status = ?, error_key = ?, updated_at = ? WHERE id = ?",
            (status, error_key, utc_now(), download_id),
        )
    _PROGRESS.pop(download_id, None)


def _note_progress(download_id: str, completed: int | None, total: int | None, phase: str = "model") -> None:
    now = time.monotonic()
    if completed is None:
        return
    if _SAMPLES and (completed < _SAMPLES[-1][1] or _PROGRESS.get(download_id, {}).get("phase") != phase):
        _SAMPLES.clear()
    _SAMPLES.append((now, completed))
    while _SAMPLES and now - _SAMPLES[0][0] > 4:
        _SAMPLES.popleft()
    rate = 0.0
    if len(_SAMPLES) >= 2:
        span = _SAMPLES[-1][0] - _SAMPLES[0][0]
        delta = _SAMPLES[-1][1] - _SAMPLES[0][1]
        if span > 0.2 and delta >= 0:
            rate = delta / span
    _PROGRESS[download_id] = {"completed": completed, "total": total or 0, "rate": rate, "phase": phase}


_PULL_ERRORS = (
    ("not available in the repository", "models.pull.tagMissing"),
    ("file does not exist", "models.pull.tagMissing"),
    ("manifest unknown", "models.pull.tagMissing"),
    ("no space left", "models.pull.noSpace"),
    ("not enough space", "models.pull.noSpace"),
    ("there is not enough space", "models.pull.noSpace"),
)


def pull_error_key(messages: list[str]) -> str:
    """The message key for Ollama's error text of a failed pull."""
    text = " ".join(messages).lower()
    for needle, key in _PULL_ERRORS:
        if needle in text:
            return key
    return "models.pull.failed"


def _loop() -> None:
    while True:
        try:
            row = _claim()
        except Exception:
            # Store closed or busy (e.g. data-dir switch): back off, never let the worker die.
            log.warning("download queue unavailable; retrying", exc_info=True)
            time.sleep(2.0)
            continue
        if row is None:
            time.sleep(0.4)
            continue
        _process(row)


def _process(row: Any) -> None:
    """One claimed row: the Ollama pull, then the second file if it has one."""
    download_id = str(row["id"])
    _CANCEL.clear()
    _SAMPLES.clear()
    _PROGRESS[download_id] = {"completed": 0, "total": 0, "rate": 0}

    seen_digests: set[str] = set()

    def on_event(event: dict[str, object]) -> None:
        completed = event.get("completed")
        total = event.get("total")
        digest = event.get("digest")
        if isinstance(digest, str) and digest.startswith("sha256:") and digest not in seen_digests:
            seen_digests.add(digest)
            _save_digests(download_id, seen_digests)
        _note_progress(
            download_id,
            completed if isinstance(completed, int) else None,
            total if isinstance(total, int) else None,
        )

    errors: list[str] = []
    extra = _companion(row)
    if extra is not None and extra.get("repair"):
        outcome = "success"  # installed already: only the table is missing
    else:
        try:
            outcome = pull_events(str(row["model"]), _CANCEL, on_event, errors)
        except Exception as exc:
            outcome = "error"
            errors.append(f"{type(exc).__name__}: {exc}")
    error_key: str | None = None
    if outcome == "success":
        if extra is not None:
            error_key = _install_companion(download_id, str(row["model"]), extra)
    else:
        error_key = pull_error_key(errors)
        log.warning("download of %s failed: %s", row["model"], " | ".join(errors) or "no message")
    if _CANCEL.is_set():
        _PROGRESS.pop(download_id, None)
        return
    try:
        if error_key is None:
            _finish(download_id, "done")
        else:
            _finish(download_id, "error", error_key)
    except Exception:
        log.warning("could not record download %s outcome", download_id, exc_info=True)


def _install_companion(download_id: str, model: str, extra: dict[str, Any]) -> str | None:
    """Download, join and register the second file; the error key, or None when it worked."""
    size = extra.get("bytes")
    source = extra.get("repo")
    try:
        companions.install(
            download_id,
            model,
            str(extra["path"]),
            int(size) if isinstance(size, int) and size > 0 else None,
            repo=source if isinstance(source, str) else None,
            should_stop=_CANCEL.is_set,
            on_progress=lambda phase, done, total: _note_progress(download_id, done, total, phase),
        )
    except companions.CompanionCancelled:
        return None  # the loop sees _CANCEL and leaves the row as pause or stop set it
    except companions.CompanionError as exc:
        log.warning("second file of %s failed: %s %s", model, exc.key, exc.detail)
        return exc.key
    except Exception:
        log.exception("second file of %s failed", model)
        return "models.pull.failed"
    return None


def ensure_worker() -> None:
    global _THREAD
    if os.environ.get("PYTEST_CURRENT_TEST"):
        return
    with _LOCK:
        if _THREAD is not None and _THREAD.is_alive():
            return
        try:
            recover_after_restart()
        except Exception:
            return
        _THREAD = threading.Thread(target=_loop, name="model-downloads", daemon=True)
        _THREAD.start()
