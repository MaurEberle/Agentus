from __future__ import annotations

import json
import logging
import queue
import threading
import uuid
from typing import Any

from app.common.secrets import mask_content, mask_obj, mask_text
from app.common.types import ServiceStatus
from app.db.engine import utc_now
from app.db.networks import get_network, touch_network
from app.db.errors import PersistError, StoreUnavailable
from app.db.runs import complete_run, get_run, insert_log, insert_run, update_run, upsert_step
from app.http.errors import AppError, persist_status
from app.run.compile import CompiledGraph, compile_document
from app.run.channels import normalize_channel_edges
from app.run.graph_models import AgentNetworkDocument
from app.run.help_bridge import set_help_degraded
from app.run.knowledge import index_node
from app.run.limits import LOG_PAYLOAD_MAX
from app.run.mcp_bridge import get_mcp, validation_kwargs
from app.run.models import (
    Activity,
    ActivityDag,
    ActivityTokens,
    ChatMessage,
    LogEvent,
    NodeRuntime,
    RunGraph,
    RunGraphEdge,
    RunGraphNode,
    RunSnapshot,
    WaitAsk,
)
from app.run.resources import start_resources, stop_resources
from app.run.run_stats import RunStats
from app.run.sse import publish
from app.run.validate import validate_document
from app.settings.service import RunSlice, load_settings, set_run_slice_provider

log = logging.getLogger("agentus.run")

_controller: RunController | None = None


def get_controller() -> RunController:
    global _controller
    if _controller is None:
        _controller = RunController()
    return _controller


class RunController:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        # M4: one lock for read-modify-write of the snapshot. Harness, token watch
        # thread and HTTP threads all patch it.
        self.snap_lock = threading.RLock()
        # M1: a start() in flight counts as busy until it returns.
        self._starting = False
        # M2: model cleanup of a finished run runs in the background; a new start
        # waits for it and bumps the generation so a late cleanup skips its work.
        self._run_gen = 0
        self._cleanup_lock = threading.Lock()
        # Set by stop(closing=True): whoever finishes the run skips the help preload.
        self._closing = False
        self.service_status: ServiceStatus = "stopped"
        self.run_id: str | None = None
        self.started_at: str | None = None
        self.network_id: str | None = None
        # Earlier run chosen with the first chat message; the orchestrator gets a briefing on it.
        self.previous_run_id: str | None = None
        self.snapshot: RunSnapshot | None = None
        self.stop_event = threading.Event()
        self.abort_generation = threading.Event()
        self.chat_input_queue: queue.Queue[str] = queue.Queue()
        self.thread: threading.Thread | None = None
        self.compiled: CompiledGraph | None = None
        self.conversation: list[ChatMessage] = []
        self._unloads: list[str] = []
        self._help_model: str | None = None
        self.last_error_node_id: str | None = None
        self.fail_message: str | None = None
        self.fail_class: str | None = None
        self.tokens_in = 0
        self.tokens_out = 0
        self._phase = None
        self._phase_label = None
        self._wait_ask: WaitAsk | None = None
        # Per tool node for this run: calls made, and nodes that refused a call (maxCalls).
        self.tool_calls: dict[str, int] = {}
        self.llm_calls = 0
        # Model calls this run may make; None means MAX_RUN_LLM_CALLS (orchestrator maxLlmCalls).
        self.llm_budget: int | None = None
        # Tool nodes switched off for this run after a configuration error (node id -> error key).
        self.broken_tools: dict[str, str] = {}
        # Rejected terminal commands per agent (kind -> line); they start every later call.
        self.terminal_lessons: dict[str, dict[str, str]] = {}
        self.tool_refused: set[str] = set()
        # B7: tally of the log lines of this run, for run.summary.
        self.stats = RunStats()
        set_run_slice_provider(self.slice)

    def reset(self) -> None:
        self.stop_event.set()
        self.wait_cleanup(timeout=10)
        if self.thread and self.thread.is_alive():
            self.thread.join(timeout=2)
        self.service_status = "stopped"
        self._starting = False
        self.run_id = None
        self.started_at = None
        self.network_id = None
        self.previous_run_id = None
        self.snapshot = None
        self.compiled = None
        self.thread = None
        self.conversation = []
        self._unloads = []
        self._help_model = None
        self.last_error_node_id = None
        self.fail_message = None
        self.fail_class = None
        self.tokens_in = 0
        self.tokens_out = 0
        self._phase = None
        self._phase_label = None
        self._wait_ask: WaitAsk | None = None
        self.stop_event = threading.Event()
        self.abort_generation = threading.Event()
        set_run_slice_provider(self.slice)

    def slice(self) -> RunSlice:
        wait = self._wait_ask.model_dump(by_alias=True) if self._wait_ask else None
        return RunSlice(
            service_status=self.service_status,
            run_id=self.run_id,
            started_at=self.started_at,
            phase=self._phase,
            phase_label=self._phase_label,
            wait_ask=wait,
        )

    def set_wait_ask(self, *, speaker: str, excerpt: str, node_id: str | None) -> WaitAsk:
        ask = WaitAsk(
            id=str(uuid.uuid4()),
            speaker=speaker,
            excerpt=excerpt,
            node_id=node_id,
        )
        self._wait_ask = ask
        if self.service_status == "running":
            self._phase = "ask"
            self._phase_label = speaker
        with self.snap_lock:
            if self.snapshot is not None:
                self.snapshot = self.snapshot.model_copy(update={"wait_ask": ask})
        return ask

    def clear_wait_ask(self, *, publish_run: bool = False) -> None:
        self._wait_ask = None
        if self._phase == "ask":
            self._phase = None
            self._phase_label = None
        with self.snap_lock:
            if self.snapshot is None:
                return
            self.snapshot = self.snapshot.model_copy(update={"wait_ask": None})
            payload = self.snapshot.model_dump(by_alias=True)
        if publish_run:
            publish("run", payload)

    def is_busy(self) -> bool:
        return self._starting or self.service_status in {"starting", "running", "stopping"}

    def should_abort(self) -> bool:
        """Model calls stop on Stop and on "stop generating" in the chat (M6)."""
        return self.stop_event.is_set() or self.abort_generation.is_set()

    def start(self) -> dict[str, str]:
        with self.lock:
            if self.is_busy():
                raise AppError("run.busy", status_code=409)
            # stop() gives up waiting after 10 s while a tool call may still run. Clearing
            # stop_event now would revive that harness and let it write into the new run.
            if self.thread is not None and self.thread.is_alive():
                raise AppError("run.busy", status_code=409)
            # M1: Stop during a long start sets the status to stopped while this call
            # still runs. Without the gate a second start() cleared stop_event and both
            # went on to launch a harness.
            self._starting = True
            self._run_gen += 1
        try:
            return self._start()
        finally:
            with self.lock:
                self._starting = False

    def _start(self) -> dict[str, str]:
        with self.lock:
            self.service_status = "starting"
            self._closing = False
            # The new run has no id until its row exists: a Stop before that, and the log
            # lines of the checks, must not land in the last run.
            self.run_id = None
            self.stop_event.clear()
            self.abort_generation.clear()
            self.chat_input_queue = queue.Queue()
            self.conversation = []
            self.previous_run_id = None
            self.last_error_node_id = None
            self.fail_message = None
            self.fail_class = None
            self.tokens_in = 0
            self.tokens_out = 0
            self._wait_ask = None
            self.tool_calls = {}
            self.tool_refused = set()
            self.llm_calls = 0
            self.llm_budget = None
            self.broken_tools = {}
            self.terminal_lessons = {}
            self.stats = RunStats()
        publish("service", {"serviceStatus": "starting"})
        try:
            settings = load_settings()
            network_id = settings.active_network_id
            if not network_id:
                raise AppError("run.noActiveNetwork", status_code=409)
            row = get_network(network_id)
            if row is None:
                raise AppError("networks.notFound", status_code=409)
            from app.db.engine import get_bootstrap

            data_dir = str(get_bootstrap().data_dir)
            mcp = get_mcp()
            doc = normalize_channel_edges(AgentNetworkDocument.model_validate(row.document))
            from app.run.graph_models import is_mcp_node, normalize_mcp_nodes

            doc = normalize_mcp_nodes(doc)
            has_mcp = any(is_mcp_node(n) for n in doc.nodes)
            if has_mcp and mcp is None:
                raise AppError("graph.mcp.unavailable", status_code=409)
            errors = validate_document(
                doc,
                data_dir=data_dir,
                **validation_kwargs(),
            )
            if errors:
                keys = ",".join(e.message_key for e in errors[:8])
                raise AppError("run.invalidNetwork", status_code=409, message=keys)
            compiled = compile_document(doc, network_id=row.id, network_name=row.name)
            fallback_missing = self._vram_start(compiled, settings)
            if self.stop_event.is_set():
                # Stopped while the network and its models were checked: nothing to record.
                return self._cancel_start(None)
            run_id = str(uuid.uuid4())
            started = utc_now()
            models: list[dict[str, str]] = []
            seen_models: set[str] = set()
            # The orchestrator's model first: the history lists every model the run used.
            configs = [compiled.orchestrator.llm] if compiled.orchestrator else []
            configs += [agent.llm for agent in compiled.agents.values()]
            for llm in configs:
                if not llm.model or llm.model in seen_models:
                    continue
                seen_models.add(llm.model)
                models.append({"provider": llm.provider, "model": llm.model})
            insert_run(
                id=run_id,
                network_id=row.id,
                network_name=row.name,
                started_at=started,
                outcome="running",
                graph_snapshot=doc.model_dump(by_alias=True),
                models=models,
            )
            touch_network(row.id, last_used_at=started, last_run_id=run_id)
            snapshot = _build_snapshot(compiled, run_id, started, "starting")
            with self.lock:
                self.run_id = run_id
                self.started_at = started
                self.network_id = row.id
                self.compiled = compiled
                self.snapshot = snapshot
                stopped_early = self.stop_event.is_set()
                if not stopped_early:
                    self.service_status = "starting"
            if stopped_early:
                return self._cancel_start(run_id)
            _seed_steps(compiled, run_id)
            publish("run", snapshot.model_dump(by_alias=True))
            self._index_knowledge(compiled, data_dir)
            if self.stop_event.is_set():
                return self._cancel_start(run_id)
            mcp_bindings = [item for ag in compiled.agents.values() for item in ag.mcp]
            if compiled.orchestrator:
                mcp_bindings.extend(compiled.orchestrator.mcp)
            server_ids = [sid for sid, _names, _cred in mcp_bindings if sid]
            cred_overrides = {
                sid: cred for sid, _names, cred in mcp_bindings if sid and cred
            }
            from app.run.graph_models import is_mcp_node

            root_overrides: dict[str, str] = {}
            for node in compiled.by_id.values():
                if not is_mcp_node(node):
                    continue
                sid = str(node.data.get("mcpServerId") or "").strip()
                root = str(node.data.get("rootPath") or "").strip()
                if sid and root:
                    root_overrides[sid] = root
            if server_ids and mcp is not None:
                try:
                    mcp.open_for(
                        list(dict.fromkeys(server_ids)),
                        cred_overrides or None,
                        root_overrides or None,
                    )
                except AppError:
                    raise
                except Exception as exc:
                    if isinstance(exc, PersistError):
                        raise AppError(exc.message_key, status_code=409) from exc
                    raise AppError(
                        "mcp.ping.failed",
                        status_code=409,
                        message=mask_text(str(exc)[:240]),
                    ) from exc
            self._phase = None
            self._phase_label = None
            with self.lock:
                stopped_early = self.stop_event.is_set()
                if not stopped_early:
                    self.service_status = "running"
            if stopped_early:
                return self._cancel_start(run_id)
            with self.snap_lock:
                if self.snapshot is not None:
                    self.snapshot = self.snapshot.model_copy(update={"service_status": "running"})
                    snapshot = self.snapshot
            publish("service", {"serviceStatus": "running"})
            publish("run", snapshot.model_dump(by_alias=True))
            if fallback_missing:
                emit_log("warn", "run.help.fallbackMissing")
            emit_log(
                "info",
                "run.start",
                payload={"networkId": row.id, "networkName": row.name},
            )
            start_resources()
            from app.run.orchestrator_loop import run_harness

            self.thread = threading.Thread(
                target=run_harness, args=(self, compiled), name="run-harness", daemon=True
            )
            self.thread.start()
            return {"serviceStatus": "running", "runId": run_id}
        except AppError as exc:
            self._fail_start(exc.message_key, exc.message)
            raise
        except PersistError as exc:
            self._fail_start(exc.message_key, None)
            raise AppError(exc.message_key, status_code=persist_status(exc.message_key)) from exc
        except Exception as exc:
            detail = mask_text(str(exc))[:240]
            log.exception("run start failed")
            self._fail_start("run.startFailed", detail or None)
            raise AppError("run.startFailed", status_code=500, message=detail or None) from exc

    def _cancel_start(self, run_id: str | None) -> dict[str, str]:
        """Stop arrived during start. stop() may have finished the run already (M1).

        ``run_id`` is None when the stop came before the run's row was written.
        """
        with self.lock:
            stopped = self.service_status == "stopped"
        if stopped:
            if run_id:
                # stop() finished before this run had its id, so it could not close the row
                # (Reiseplaner GG, 2026-12-03: "running" for good, without a log line).
                try:
                    complete_run(run_id, outcome="cancelled", ended_at=utc_now())
                except Exception:
                    log.exception("closing the cancelled run failed run=%s", run_id)
            # finish() ran before start() opened MCP sessions; close them here.
            mcp = get_mcp()
            if mcp is not None:
                try:
                    mcp.close_all()
                except Exception:
                    pass
        else:
            self.finish("cancelled")
        return {"serviceStatus": "stopped", "runId": run_id} if run_id else {"serviceStatus": "stopped"}

    def _fail_start(self, message_key: str | None = None, message: str | None = None) -> None:
        run_id = self.run_id
        if run_id:
            try:
                row = get_run(run_id)
                if row and row.get("outcome") == "running":
                    if message_key:
                        emit_log("error", message_key)
                    complete_run(
                        run_id,
                        outcome="failed",
                        ended_at=utc_now(),
                        error_class="unknown",
                        error_message=message_key or message,
                    )
            except Exception:
                pass
        self._phase = None
        self._phase_label = None
        self._wait_ask = None
        self.teardown(outcome=None, preload_help=False)
        with self.lock:
            self.service_status = "stopped"
            self.run_id = None
        publish("service", {"serviceStatus": "stopped"})

    def _knowledge_ids(self, compiled: CompiledGraph) -> list[str]:
        ordered: list[str] = []
        seen: set[str] = set()
        for agent in compiled.agents.values():
            for node_id in agent.knowledge_node_ids:
                if node_id in seen:
                    continue
                seen.add(node_id)
                ordered.append(node_id)
        return ordered

    def _index_knowledge(self, compiled: CompiledGraph, data_dir: str) -> None:
        for node_id in self._knowledge_ids(compiled):
            if self.stop_event.is_set():
                return
            node = compiled.by_id.get(node_id)
            if node is None:
                continue
            name = node_label(compiled, node_id) or node_id
            worked = False
            failure: dict = {}

            def on_progress(
                phase: str,
                payload: dict,
                *,
                node_id: str = node_id,
                name: str = name,
            ) -> None:
                nonlocal worked
                extra = {"name": name, **payload}
                if phase == "error":
                    failure.update(payload)
                    return
                if phase == "limit":
                    emit_log("warn", "run.knowledgeIndex.limit", node_id=node_id, payload=extra)
                    return
                if phase == "cached":
                    emit_log("info", "run.knowledgeIndex.cached", node_id=node_id, payload=extra)
                    return
                if phase in {"read", "embed"}:
                    worked = True
                    self._phase = "index"
                    self._phase_label = name
                    self._mark_indexing(node_id)
                    key = "run.knowledgeIndex.embed" if phase == "embed" else "run.knowledgeIndex.start"
                    emit_log("info", key, node_id=node_id, payload=extra)

            state = index_node(
                compiled.network_id,
                node,
                data_dir=data_dir,
                on_progress=on_progress,
                should_stop=self.stop_event.is_set,
            )
            if state == "cancelled":
                # Stop during the index: the start is cancelled right after this.
                return
            if state == "error":
                self._phase = "index"
                self._phase_label = name
                self._node_status(node_id, "error", error="run.knowledge.failed")
                emit_log(
                    "error",
                    "run.knowledgeIndex.failed",
                    node_id=node_id,
                    # M22: with the reason (embedding error key), not just "failed".
                    payload={"name": name, **failure},
                )
                raise AppError("run.knowledge.failed", status_code=409)
            if worked:
                emit_log(
                    "info",
                    "run.knowledgeIndex.ready",
                    node_id=node_id,
                    payload={"name": name},
                )
                self._clear_indexing(node_id)
        self._phase = None
        self._phase_label = None

    def _node_status(
        self,
        node_id: str,
        status: str,
        *,
        wait: str | None = None,
        error: str | None = None,
    ) -> None:
        from app.run.turn_runtime import _set_node

        _set_node(self, node_id, status, wait=wait, error=error)

    def _mark_indexing(self, node_id: str) -> None:
        self._node_status(node_id, "running", wait="index")
        with self.snap_lock:
            if self.snapshot is None:
                return
            activity = self.snapshot.activity.model_copy(update={"current_node_ids": [node_id]})
            self.snapshot = self.snapshot.model_copy(update={"activity": activity})
            payload = self.snapshot.model_dump(by_alias=True)
        publish("run", payload)

    def _clear_indexing(self, node_id: str) -> None:
        self._node_status(node_id, "idle")
        with self.snap_lock:
            if self.snapshot is None:
                return
            activity = self.snapshot.activity.model_copy(update={"current_node_ids": []})
            self.snapshot = self.snapshot.model_copy(update={"activity": activity})
            payload = self.snapshot.model_dump(by_alias=True)
        publish("run", payload)

    def stop(self, *, closing: bool = False) -> dict[str, str]:
        """``closing``: the app window closes; do not load the help model again (M2)."""
        with self.lock:
            if self.service_status in {"stopped", "disconnected"}:
                return {"serviceStatus": "stopped"}
            self.service_status = "stopping"
            run_id = self.run_id
            if closing:
                # The harness may finish the run before this call does.
                self._closing = True
        publish("service", {"serviceStatus": "stopping"})
        self.stop_event.set()
        self.abort_generation.set()
        if run_id:
            try:
                complete_run(run_id, outcome="cancelled", ended_at=utc_now())
            except Exception:
                pass
        thread = self.thread
        if thread and thread.is_alive():
            thread.join(timeout=10)
        with self.lock:
            already = self.service_status == "stopped"
        if not already:
            self.finish("cancelled", preload_help=not closing)
        return {"serviceStatus": "stopped"}

    def finish(
        self,
        outcome: str,
        *,
        error_message: str | None = None,
        error_class: str | None = None,
        error_node_id: str | None = None,
        error_node_name: str | None = None,
        preload_help: bool = True,
    ) -> None:
        run_id = self.run_id
        if run_id:
            try:
                row = get_run(run_id)
            except StoreUnavailable:
                row = None
            chat = [item.model_dump(by_alias=True, exclude_none=True) for item in self.conversation] or None
            if row is None or row.get("outcome") == "running":
                fields: dict[str, Any] = {
                    "outcome": outcome,
                    "ended_at": utc_now(),
                    "chat": chat,
                }
                if error_message:
                    fields["error_message"] = error_message
                if error_class:
                    fields["error_class"] = error_class
                if error_node_id:
                    fields["error_node_id"] = error_node_id
                if error_node_name:
                    fields["error_node_name"] = error_node_name
                try:
                    complete_run(run_id, **fields)
                except StoreUnavailable:
                    pass
            elif chat and row.get("outcome") == "cancelled" and not row.get("chat"):
                try:
                    update_run(run_id, chat=chat)
                except StoreUnavailable:
                    pass
        with self.lock:
            if self.service_status == "stopped":
                return
        self.clear_wait_ask()
        # M2: unloading models and loading the help model take up to minutes. The
        # status goes to stopped first; that part runs in the background.
        self.teardown(outcome=outcome, preload_help=preload_help and not self._closing)
        with self.lock:
            self.service_status = "stopped"
        payload = None
        with self.snap_lock:
            # A stop before the new run had its id ends no run: the last run's view keeps its outcome.
            if self.snapshot and self.snapshot.run_id == run_id:
                patch: dict[str, Any] = {"service_status": "stopped", "outcome": outcome}
                if error_message:
                    patch["error_message"] = error_message
                self.snapshot = self.snapshot.model_copy(update=patch)
                payload = self.snapshot.model_dump(by_alias=True)
        if payload is not None:
            publish("run", payload)
        publish("service", {"serviceStatus": "stopped"})

    def teardown(self, outcome: str | None, *, preload_help: bool = True) -> None:
        self.stop_event.set()
        mcp = get_mcp()
        if mcp is not None:
            try:
                mcp.close_all()
            except Exception:
                pass
        # H3: a run without an Ollama model loaded nothing there; do not wait on a
        # daemon that may not even be installed.
        if _uses_ollama(self.compiled):
            self._release_models(self.compiled, preload_help=preload_help)
        self._unloads.clear()
        self._help_model = None
        set_help_degraded(False)
        stop_resources()

    def _release_models(self, compiled: CompiledGraph | None, *, preload_help: bool) -> None:
        """M2: unload the run's models and preload the help model in the background.

        A start() in between bumps ``_run_gen``; the cleanup then leaves Ollama alone,
        and the new start waits on ``_cleanup_lock`` before it touches models.
        """
        gen = self._run_gen

        def work() -> None:
            from app.run.vram import release_network
            from app.runtime.ollama import ensure_loaded
            from app.settings.service import load_settings

            with self._cleanup_lock:
                if self._run_gen != gen:
                    return
                try:
                    settings = load_settings()
                except Exception:
                    return
                release_network(settings, compiled)
                if not preload_help or self._run_gen != gen:
                    return
                help_chat = settings.help_chat
                primary = (help_chat.model or "").strip()
                if help_chat.provider == "ollama" and primary:
                    try:
                        ensure_loaded(primary)
                    except Exception:
                        pass

        self._cleanup = threading.Thread(target=work, name="run-cleanup", daemon=True)
        self._cleanup.start()

    def wait_cleanup(self, timeout: float | None = None) -> None:
        """Tests and shutdown: wait for the background model cleanup."""
        thread = getattr(self, "_cleanup", None)
        if thread is not None and thread.is_alive():
            thread.join(timeout=timeout)

    def _vram_start(self, compiled: CompiledGraph, settings: Any) -> bool:
        from app.runtime.errors import RuntimeApiError
        from app.runtime.ollama import list_ollama_models
        from app.run.vram import release_others

        if not _uses_ollama(compiled):
            # H3: a network of cloud models must start without Ollama.
            set_help_degraded(False)
            return False
        with self._cleanup_lock:
            # M2: the last run's model cleanup is done (or skipped) before this one loads.
            pass
        from app.runtime.ollama_own import wait_own_ollama

        # Right after the app start the own Ollama copy may still be starting.
        wait_own_ollama(timeout_sec=60)
        try:
            installed = {item.name for item in list_ollama_models()}
        except RuntimeApiError as exc:
            raise AppError(exc.error_key, status_code=409) from exc
        seen: set[str] = set()
        for agent in compiled.agents.values():
            if agent.llm.provider != "ollama" or not agent.llm.model:
                continue
            tag = agent.llm.model
            if tag in seen:
                continue
            seen.add(tag)
            if tag not in installed and f"{tag}:latest" not in installed:
                raise AppError("runtime.modelNotFound", status_code=409, message=tag)
            _require_model_show(tag)
        if compiled.orchestrator and compiled.orchestrator.llm.provider == "ollama":
            tag = compiled.orchestrator.llm.model
            if tag and tag not in seen and tag not in installed and f"{tag}:latest" not in installed:
                raise AppError("runtime.modelNotFound", status_code=409, message=tag)
            if tag and tag not in seen:
                _require_model_show(tag)
        set_help_degraded(False)
        release_others(settings, compiled, current=None)
        return False

    def _chat_payload(self) -> list[dict[str, Any]]:
        return [item.model_dump(by_alias=True, exclude_none=True) for item in self.conversation]

    def flush_chat(self, *, generating: bool | None = None) -> None:
        payload = self._chat_payload()
        run_id = self.run_id
        if run_id:
            try:
                update_run(run_id, chat=payload or None)
            except StoreUnavailable:
                pass
        with self.snap_lock:
            snap = self.snapshot
            if snap is None:
                return
            prev = snap.chat if isinstance(snap.chat, dict) else {}
            gen = bool(prev.get("generating")) if generating is None else generating
            self.snapshot = snap.model_copy(
                update={"chat": {"messages": payload, "generating": gen}}
            )

    def generating(self) -> bool:
        with self.snap_lock:
            snap = self.snapshot
            chat = snap.chat if snap is not None and isinstance(snap.chat, dict) else {}
            return bool(chat.get("generating"))

    def remember_chat(self, msg: ChatMessage, *, generating: bool | None = None) -> None:
        # N11: agent and orchestrator answers went out unmasked, and the client's
        # broad mask turned code such as ``token = get_token()`` into ``token = ***``.
        # Every chat line now gets the narrow mask here; real secrets still go.
        # User lines keep the broad mask from send_chat on top.
        update: dict = {}
        if msg.content:
            update["content"] = mask_content(msg.content)
        if msg.message_params:
            # The chat shows the parameters too (the briefing text is one); they get the same mask.
            update["message_params"] = {
                key: mask_content(value) if isinstance(value, str) else value
                for key, value in msg.message_params.items()
            }
        if update:
            msg = msg.model_copy(update=update)
        with self.lock:
            self.conversation.append(msg)
            run_id = self.run_id or ""
        self.flush_chat(generating=generating)
        publish("chat", {"runId": run_id, "message": msg.model_dump(by_alias=True, exclude_none=True)})

    def send_chat(self, text: str, previous_run_id: str | None = None) -> None:
        with self.lock:
            if self.service_status != "running" or not self.compiled or not self.compiled.chat_input:
                raise AppError("run.busy", status_code=409)
            run_id = self.run_id or ""
            if previous_run_id:
                from app.run.previous_run import check_previous

                # Only with the first message, and only for a run with an orchestrator.
                first = not any(msg.role == "user" for msg in self.conversation)
                if (
                    not first
                    or self.compiled.orchestrator is None
                    or not check_previous(previous_run_id, self.network_id, run_id)
                ):
                    raise AppError("run.previousInvalid", status_code=400)
                self.previous_run_id = previous_run_id
        self.clear_wait_ask(publish_run=True)
        # M6: a new message ends an earlier "stop generating".
        self.abort_generation.clear()
        self.chat_input_queue.put(text)
        msg = ChatMessage(
            id=str(uuid.uuid4()),
            run_id=run_id,
            role="user",
            content=mask_text(text),
            created_at=utc_now(),
        )
        self.remember_chat(msg, generating=True)

    def abort_chat(self) -> None:
        """M6: stop the model call that answers the chat; the run then waits for the user.

        Only acts while something generates. Set during a wait, the flag would cut off
        the answer to the next message.
        """
        if self.service_status == "running" and self.generating():
            self.abort_generation.set()
        self.flush_chat(generating=False)


def _uses_ollama(compiled: CompiledGraph | None) -> bool:
    """True when an agent or the orchestrator of this network runs on Ollama."""
    if compiled is None:
        return False
    for agent in compiled.agents.values():
        if agent.llm.provider == "ollama" and agent.llm.model:
            return True
    orch = compiled.orchestrator
    return bool(orch is not None and orch.llm.provider == "ollama" and orch.llm.model)


def _require_model_show(tag: str) -> None:
    """Refuse to start when Ollama cannot describe the model.

    Guessing a dense full offload after a failed ``/api/show`` loads MoE
    weights onto the GPU and crashes the run.
    """
    from app.runtime.errors import RuntimeApiError
    from app.runtime.ollama import model_is_moe

    try:
        model_is_moe(tag)
    except RuntimeApiError as exc:
        raise AppError(exc.error_key, status_code=409, message=tag) from exc


def node_label(compiled: CompiledGraph | None, node_id: str | None) -> str | None:
    if compiled is None or not node_id:
        return None
    node = compiled.by_id.get(node_id)
    if node is None:
        return None
    name = str(node.data.get("displayName") or "").strip()
    return name or node.type


def _seed_steps(compiled: CompiledGraph, run_id: str) -> None:
    for node in compiled.doc.nodes:
        role = str(node.data.get("role") or "").strip() or None
        upsert_step(
            run_id=run_id,
            node_id=node.id,
            node_name=node_label(compiled, node.id),
            role=role,
            type=node.type,
            status="idle",
        )


def _clip_log_strings(value: object, limit: int) -> object:
    if isinstance(value, str):
        if len(value) <= limit:
            return value
        return value[:limit] + "..."
    if isinstance(value, dict):
        return {str(key): _clip_log_strings(item, limit) for key, item in value.items()}
    if isinstance(value, list):
        return [_clip_log_strings(item, limit) for item in value]
    return value


def emit_log(
    level: str,
    message: str,
    *,
    node_id: str | None = None,
    node_name: str | None = None,
    payload: object | None = None,
    stack: str | None = None,
) -> None:
    ctrl = get_controller()
    run_id = ctrl.run_id or ""
    if node_name is None:
        node_name = node_label(ctrl.compiled, node_id)
    if payload is not None:
        payload = json.loads(
            json.dumps(
                _clip_log_strings(mask_obj(payload), LOG_PAYLOAD_MAX),
                ensure_ascii=False,
                default=str,
            )
        )
    stats = getattr(ctrl, "stats", None)
    if stats is not None and run_id:
        try:
            stats.observe(level, message, payload)
        except Exception:
            log.exception("run stats failed key=%s", message)
    event = LogEvent(
        id=str(uuid.uuid4()),
        ts=utc_now(),
        level=level,  # type: ignore[arg-type]
        run_id=run_id,
        node_id=node_id,
        node_name=node_name,
        message=mask_text(message),
        payload=payload,
        stack=mask_text(stack) if stack else None,
    )
    if run_id:
        insert_log(
            run_id=run_id,
            message=event.message,
            id=event.id,
            ts=event.ts,
            level=level,
            node_id=node_id,
            node_name=node_name,
            payload=payload,
            stack=event.stack,
        )
    publish("log", event.model_dump(by_alias=True))


def _build_snapshot(
    compiled: CompiledGraph, run_id: str, started: str, status: ServiceStatus
) -> RunSnapshot:
    nodes = []
    for node in compiled.doc.nodes:
        data = {k: v for k, v in node.data.items() if k.lower() not in {"secret", "password", "token", "apikey"}}
        nodes.append(
            RunGraphNode(id=node.id, type=node.type, position=node.position, data=data)
        )
    edges = [
        RunGraphEdge(
            id=e.id,
            source=e.source,
            source_handle=e.source_handle,
            target=e.target,
            target_handle=e.target_handle,
        )
        for e in compiled.doc.edges
    ]
    runtime = {n.id: NodeRuntime(status="idle") for n in compiled.doc.nodes}
    chat = None
    if compiled.chat_input:
        chat = {"messages": [], "generating": False}
    total = len(compiled.agents) + len(compiled.end_ids) + len(compiled.routers)
    return RunSnapshot(
        run_id=run_id,
        network_id=compiled.network_id,
        network_name=compiled.network_name,
        started_at=started,
        service_status=status,
        outcome="running",
        graph=RunGraph(nodes=nodes, edges=edges),
        nodes_runtime=runtime,
        activity=Activity(
            current_node_ids=[],
            dag=ActivityDag(
                completed=0,
                total=total,
                pending_node_ids=list(compiled.agents),
            ),
            tokens=ActivityTokens(out=0),
        ),
        chat=chat,
    )


get_controller()
