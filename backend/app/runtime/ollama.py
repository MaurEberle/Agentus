"""Native Ollama: tags, ps, show, generate keep_alive, chat URL via completions."""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Iterable
from concurrent.futures import Future
from concurrent.futures import TimeoutError as FutureTimeout
from concurrent.futures import wait as wait_futures
from typing import Any

from app.common.http import client
from app.runtime.errors import (
    RuntimeApiError,
    is_transport_error,
    raise_for_status,
    raise_transport,
    response_json,
)

log = logging.getLogger("agentus.runtime")
from app.runtime.models import OllamaModel, PingResult
from app.runtime.urls import ollama_native_root, settings_roots
from app.common.numbers import positive_int as _positive_layer


_block_counts: dict[str, int] = {}
_moe_flags: dict[str, bool] = {}
_show_seen: set[str] = set()
_show_payloads: dict[str, dict[str, Any]] = {}

# /api/show reads the GGUF header. From a cold disk Ollama took up to 39 s per model with
# eight at once (2026-12-03), so a short timeout made every model look like one without
# tools. One request per model runs in the background with a long timeout; callers wait
# only as long as they can afford, and a model not read yet stays unknown.
_SHOW_TIMEOUT_SEC = 120.0
_SHOW_WAIT_SEC = 5.0
_LIST_SHOW_WAIT_SEC = 8.0
_show_slots = threading.BoundedSemaphore(8)
_show_lock = threading.Lock()
_show_running: dict[str, Future[None]] = {}


def _root(base_url: str | None) -> str:
    if base_url:
        return ollama_native_root(base_url)
    return settings_roots()[0]


def _arch_count(payload: object, field: str) -> int | None:
    """``{architecture}.{field}`` from ``/api/show``; else the largest ``x.{field}`` of one level."""
    if not isinstance(payload, dict):
        return None
    info = payload.get("model_info")
    if not isinstance(info, dict):
        return None
    arch = info.get("general.architecture")
    if isinstance(arch, str) and arch.strip():
        exact = _positive_layer(info.get(f"{arch.strip()}.{field}"))
        if exact:
            return exact
    best: int | None = None
    suffix = f".{field}"
    for key, value in info.items():
        name = str(key)
        if not name.endswith(suffix) or "." in name[: -len(suffix)]:
            continue
        count = _positive_layer(value)
        if count:
            best = count if best is None else max(best, count)
    return best


def parse_block_count(payload: object) -> int | None:
    """Transformer layers: ``{architecture}.block_count``, never ``leading_dense_block_count``."""
    return _arch_count(payload, "block_count")


def gpu_layers_for_percent(percent: int, block_count: int | None) -> int:
    """Map 10–100 % offload to transformer layers (UI/VRAM). Unknown size → 999."""
    pct = max(10, min(100, int(percent)))
    if not isinstance(block_count, int) or block_count < 1:
        return 999
    if pct >= 100:
        return block_count
    return max(1, min(block_count, (block_count * pct + 50) // 100))


def clamp_gpu_layers(count: int, block_count: int | None) -> int:
    """Keep a transformer offload on ``1..block_count``. Unknown size keeps the count."""
    n = max(1, int(count))
    if isinstance(block_count, int) and block_count > 0:
        return min(n, block_count)
    return n


def _expert_count(payload: object) -> int | None:
    """``{architecture}.expert_count``. A count of 1 is not a mixture of experts."""
    return _arch_count(payload, "expert_count")


def moe_omits_num_gpu(
    *,
    is_moe: bool,
    placement: str | None,
    offload_layers: int | None,
    block_count: int | None,
) -> bool:
    """MoE automatic placement must not send a dense ``num_gpu``.

    ``placement == "layers"`` is an explicit whole-layer choice. A stored count
    below ``block_count`` is one too. A count equal to ``block_count`` is the
    old inspector default and stays automatic.
    """
    if not is_moe or placement == "layers":
        return False
    if isinstance(block_count, int) and block_count > 0:
        if isinstance(offload_layers, int) and offload_layers < block_count:
            return False
        return True
    if isinstance(offload_layers, int) and 0 < offload_layers < 999:
        return False
    return True


def ollama_num_gpu(offload: int, block_count: int | None) -> int:
    """llama.cpp ``-ngl``: repeating layers plus the output slot.

    Graph and inspector count transformer blocks (``1..block_count``).
    llama-server counts those plus the output layer, so full offload is
    ``block_count + 1``. ``0`` stays CPU-only. ``999`` stays max/unknown.
    """
    n = int(offload)
    if n <= 0:
        return 0
    if n >= 999:
        return 999
    if not isinstance(block_count, int) or block_count < 1:
        return n + 1
    return min(max(1, n), block_count) + 1


def _cache_key(tag: str, base_url: str | None) -> str:
    return f"{_root(base_url)}|{(tag or '').strip()}"


def _remember_show(key: str, payload: object) -> None:
    if isinstance(payload, dict):
        _show_payloads[key] = payload
    experts = _expert_count(payload)
    _moe_flags[key] = bool(experts and experts > 1)
    count = parse_block_count(payload)
    if count:
        _block_counts[key] = count
    _show_seen.add(key)


def _fetch_show(tag: str, base_url: str | None, *, timeout_sec: float = _SHOW_TIMEOUT_SEC) -> object:
    url = f"{_root(base_url)}/api/show"
    try:
        with client(timeout_sec=timeout_sec) as http:
            response = http.post(url, json={"model": tag})
        raise_for_status(response)
        return response_json(response)
    except RuntimeApiError:
        raise
    except Exception as exc:
        if is_transport_error(exc):
            raise_transport(exc)
        raise RuntimeApiError("runtime.modelInfoFailed", detail=tag) from exc


def _load_show(name: str, base_url: str | None, key: str, future: Future[None]) -> None:
    try:
        with _show_slots:
            payload = _fetch_show(name, base_url)
        _remember_show(key, payload)
    except Exception as exc:
        log.error("ollama /api/show failed model=%s key=%s", name, getattr(exc, "error_key", type(exc).__name__))
        future.set_exception(exc)
    else:
        future.set_result(None)


def _show_future(name: str, base_url: str | None) -> Future[None]:
    """The running ``/api/show`` for ``name``, or a new one: never two at once for a model."""
    key = _cache_key(name, base_url)
    with _show_lock:
        running = _show_running.get(key)
        if running is not None and not running.done():
            return running
        future: Future[None] = Future()
        _show_running[key] = future
    # A daemon thread: a request Ollama is still working on must not hold up quitting the app.
    threading.Thread(target=_load_show, args=(name, base_url, key, future), name="ollama-show", daemon=True).start()
    return future


def ensure_model_show(
    tag: str,
    *,
    base_url: str | None = None,
    required: bool = False,
    wait: float | None = None,
) -> bool:
    """Read ``/api/show`` once.

    Waits ``wait`` seconds; by default 5, or until Ollama answers when ``required``. The
    request goes on after a wait runs out, and a later call finds its result. A required
    failure raises ``runtime.modelInfoFailed``.
    """
    name = (tag or "").strip()
    if not name:
        if required:
            raise RuntimeApiError("runtime.modelInfoFailed")
        return False
    key = _cache_key(name, base_url)
    if key in _show_seen:
        return True
    budget = wait if wait is not None else (_SHOW_TIMEOUT_SEC + 5.0 if required else _SHOW_WAIT_SEC)
    try:
        _show_future(name, base_url).result(timeout=budget)
    except FutureTimeout:
        log.warning("ollama /api/show still running model=%s after %.0f s", name, budget)
        if required:
            raise RuntimeApiError("runtime.modelInfoFailed", detail=name) from None
        return False
    except RuntimeApiError as exc:
        if not required:
            return False
        if exc.error_key == "runtime.modelInfoFailed":
            raise
        raise RuntimeApiError("runtime.modelInfoFailed", status=exc.status, detail=name) from exc
    return True


def forget_show(tag: str, *, base_url: str | None = None) -> None:
    """Drop what /api/show said about ``tag``: a model registered anew under the same name."""
    key = _cache_key(tag, base_url)
    with _show_lock:
        _show_payloads.pop(key, None)
        _show_seen.discard(key)
        _moe_flags.pop(key, None)
        _block_counts.pop(key, None)


def cached_show(tag: str, *, base_url: str | None = None) -> dict[str, Any] | None:
    """Last ``/api/show`` body for ``tag``, after ``ensure_model_show`` or a list."""
    payload = _show_payloads.get(_cache_key(tag, base_url))
    return payload if isinstance(payload, dict) else None


def model_block_count(tag: str, *, base_url: str | None = None) -> int | None:
    name = (tag or "").strip()
    if not name:
        return None
    key = _cache_key(name, base_url)
    cached = _block_counts.get(key)
    if cached:
        return cached
    if not ensure_model_show(name, base_url=base_url, required=False):
        return None
    return _block_counts.get(key)


def model_is_moe(tag: str, *, base_url: str | None = None) -> bool:
    """True when ``/api/show`` reports ``expert_count > 1``.

    Fetches the show payload itself. A failed show raises
    ``runtime.modelInfoFailed`` instead of looking like a dense model.
    """
    name = (tag or "").strip()
    if not name:
        return False
    key = _cache_key(name, base_url)
    if key not in _show_seen:
        ensure_model_show(name, base_url=base_url, required=True)
    return bool(_moe_flags.get(key, False))


def ping_ollama(*, base_url: str | None = None, timeout_sec: float = 3.0) -> PingResult:
    url = f"{_root(base_url)}/api/tags"
    try:
        with client(timeout_sec=timeout_sec) as http:
            response = http.get(url)
    except Exception:
        return PingResult(ok=False, message_key="runtime.unreachable")
    if response.status_code != 200:
        from app.runtime.errors import map_http_status

        return PingResult(ok=False, message_key=map_http_status(response.status_code))
    return PingResult(ok=True)


def list_ollama_models(*, base_url: str | None = None) -> list[OllamaModel]:
    url = f"{_root(base_url)}/api/tags"
    try:
        with client(timeout_sec=5.0) as http:
            response = http.get(url)
        raise_for_status(response)
        payload = response_json(response)
    except RuntimeApiError:
        raise
    except Exception as exc:
        raise_transport(exc)
    models = payload.get("models") if isinstance(payload, dict) else None
    if not isinstance(models, list):
        return []
    out: list[OllamaModel] = []
    for item in models:
        if not isinstance(item, dict):
            continue
        name = item.get("name") or item.get("model")
        if not isinstance(name, str) or not name:
            continue
        size = item.get("size")
        size_bytes = int(size) if isinstance(size, int) else None
        digest = item.get("digest")
        modified = item.get("modified_at")
        details = item.get("details") if isinstance(item.get("details"), dict) else {}
        parameters = details.get("parameter_size")
        quantization = details.get("quantization_level")
        out.append(
            OllamaModel(
                name=name,
                size_bytes=size_bytes,
                digest=digest if isinstance(digest, str) else None,
                modified_at=modified if isinstance(modified, str) else None,
                parameter_size=parameters.strip() if isinstance(parameters, str) and parameters.strip() else None,
                quantization=quantization.strip() if isinstance(quantization, str) and quantization.strip() else None,
            )
        )
    if not out:
        return out
    unread = [item.name for item in out if _cache_key(item.name, base_url) not in _show_seen]
    if unread:
        _, pending = wait_futures([_show_future(name, base_url) for name in unread], timeout=_LIST_SHOW_WAIT_SEC)
        if pending:
            log.info("ollama /api/show not answered yet for %d of %d models", len(pending), len(out))
    # A model whose show is not read yet stays a normal model; cached_show() says it is unknown.
    return [
        item.model_copy(
            update={
                "moe": _moe_flags.get(_cache_key(item.name, base_url), False),
                "parameter_size": _backbone_size(_show_payloads.get(_cache_key(item.name, base_url)))
                or item.parameter_size,
            }
        )
        for item in out
    ]


def _backbone_size(payload: dict[str, Any] | None) -> str | None:
    """Without a Qwen4 n-gram table joined into the file, as Hugging Face counts the model."""
    info = payload.get("model_info") if isinstance(payload, dict) else None
    if not isinstance(info, dict) or not any(str(key).endswith(".ple.ngram_size") for key in info):
        return None
    from app.llm.ple import backbone_parameter_size

    try:
        return backbone_parameter_size(payload)
    except Exception:
        log.warning("could not read the n-gram table of a model", exc_info=True)
        return None


def tag_key(name: str) -> str:
    text = (name or "").strip().lower()
    if text.endswith(":latest"):
        text = text[: -len(":latest")]
    return text


def list_loaded_models(*, base_url: str | None = None) -> list[str]:
    url = f"{_root(base_url)}/api/ps"
    try:
        with client(timeout_sec=5.0) as http:
            response = http.get(url)
        raise_for_status(response)
        payload = response_json(response)
    except RuntimeApiError:
        raise
    except Exception as exc:
        raise_transport(exc)
    models = payload.get("models") if isinstance(payload, dict) else None
    if not isinstance(models, list):
        return []
    names: list[str] = []
    for item in models:
        if not isinstance(item, dict):
            continue
        name = item.get("name") or item.get("model")
        if isinstance(name, str) and name:
            names.append(name)
    return names


def resident_index(*, base_url: str | None = None) -> dict[str, tuple[int | None, int | None]]:
    """``tag_key`` → ``(size, size_vram)``. An unreachable daemon yields an empty map."""
    url = f"{_root(base_url)}/api/ps"
    try:
        with client(timeout_sec=5.0) as http:
            response = http.get(url)
        raise_for_status(response)
        payload = response_json(response)
    except Exception:
        return {}
    models = payload.get("models") if isinstance(payload, dict) else None
    if not isinstance(models, list):
        return {}
    out: dict[str, tuple[int | None, int | None]] = {}
    for item in models:
        if not isinstance(item, dict):
            continue
        name = item.get("name") or item.get("model")
        if not isinstance(name, str) or not name.strip():
            continue
        size = item.get("size")
        vram = item.get("size_vram")
        out[tag_key(name)] = (
            int(size) if isinstance(size, int) else None,
            int(vram) if isinstance(vram, int) else None,
        )
    return out


def loaded_memory(tag: str, *, base_url: str | None = None) -> tuple[int | None, int | None]:
    """Resident ``(size, size_vram)`` from ``/api/ps``. Missing model is ``(None, None)``."""
    url = f"{_root(base_url)}/api/ps"
    try:
        with client(timeout_sec=5.0) as http:
            response = http.get(url)
        raise_for_status(response)
        payload = response_json(response)
    except Exception:
        return None, None
    models = payload.get("models") if isinstance(payload, dict) else None
    if not isinstance(models, list):
        return None, None
    wanted = tag_key(tag)
    for item in models:
        if not isinstance(item, dict):
            continue
        name = item.get("name") or item.get("model")
        if not isinstance(name, str) or tag_key(name) != wanted:
            continue
        size = item.get("size")
        vram = item.get("size_vram")
        return (
            int(size) if isinstance(size, int) else None,
            int(vram) if isinstance(vram, int) else None,
        )
    return None, None


def ensure_loaded(
    tag: str, *, base_url: str | None = None, keep_alive: str = "5m"
) -> None:
    loaded = list_loaded_models(base_url=base_url)
    wanted = tag_key(tag)
    if any(tag_key(name) == wanted for name in loaded):
        return
    _generate(tag, keep_alive=keep_alive, base_url=base_url)


def unload(tag: str, *, base_url: str | None = None, wait: bool = True) -> None:
    try:
        _generate(tag, keep_alive=0, base_url=base_url)
    except RuntimeApiError as exc:
        if exc.error_key == "runtime.modelNotFound":
            return
        raise
    if wait:
        _wait_absent(tag, base_url=base_url)


def keep_only(keep: Iterable[str], *, base_url: str | None = None) -> list[str]:
    """Unload every resident model that is not in ``keep``. Returns dropped tags."""
    keep_keys = {tag_key(item) for item in keep if str(item).strip()}
    dropped: list[str] = []
    try:
        loaded = list_loaded_models(base_url=base_url)
    except Exception:
        return dropped
    for name in loaded:
        if tag_key(name) in keep_keys:
            continue
        try:
            unload(name, base_url=base_url)
        except Exception:
            continue
        dropped.append(name)
    return dropped


def _wait_absent(tag: str, *, base_url: str | None, timeout_sec: float = 20.0) -> None:
    wanted = tag_key(tag)
    deadline = time.monotonic() + timeout_sec
    while time.monotonic() < deadline:
        try:
            names = list_loaded_models(base_url=base_url)
        except Exception:
            return
        if all(tag_key(name) != wanted for name in names):
            return
        time.sleep(0.25)


def _generate(
    tag: str, *, keep_alive: str | int, base_url: str | None, timeout_sec: float = 180.0
) -> None:
    url = f"{_root(base_url)}/api/generate"
    body: dict[str, Any] = {"model": tag, "prompt": "", "keep_alive": keep_alive}
    try:
        with client(timeout_sec=timeout_sec) as http:
            response = http.post(url, json=body)
    except Exception as exc:
        if is_transport_error(exc):
            raise_transport(exc)
        raise
    raise_for_status(response)
