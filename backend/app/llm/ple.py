"""Qwen4's n-gram table (PLE): whether a model has it, which files fit, what it costs.

Qwen4 looks tokens up in a per-layer n-gram table (``per_layer_token_embd.weight``; in
Qwen4-35B-A3B 128 x 160,003,584 weights, 20.5B). llama.cpp keeps it in system RAM, never
on the GPU. Many repos ship the model without it (``--no-ple``) and the table as a file of
its own, sometimes in another repo: banyohavlusu23's Fable-5 build points to
``banyohavlusu23/Qwen4-35B-A3B-PLE-Q8_0-GGUF`` (2026-12-08). Ollama takes one file, so
Agentus joins the two (``app.llm.companion``).

The joined file has the parameter count of the whole model (56.4B for 35B-A3B, the same as
unsloth's complete GGUF). The "35B" of the name and the count Hugging Face shows for a
backbone leave the table out, so Agentus shows the backbone plus the table.
"""

from __future__ import annotations

import logging
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import quote

from pydantic import Field

from app.common.http import client
from app.http.app import ApiModel
from app.llm.blobs import show_blob
from app.llm.companion import repo_of, valid_companion_path
from app.llm.gguf_merge import PLE_TABLE, GgufError, Header, header_values, read_header, tensor_bytes, tensor_dims
from app.runtime.errors import RuntimeApiError

log = logging.getLogger("agentus.models")

HUB = "https://huggingface.co"
_SOURCES_MAX = 6  # repos searched for a table
_CHECK_MAX = 10  # table files whose header is read
_BASE_REPOS = 3  # GGUF repos of the base model, the most downloaded first
_FOUND_SEC = 1800.0
_SOURCE_ORDER = {"repo": 0, "card": 1, "base": 2}
_CARD_LINK = re.compile(r"(?:huggingface\.co|hf\.co)/([A-Za-z0-9][A-Za-z0-9._-]*/[A-Za-z0-9][A-Za-z0-9._-]*)")
_NOT_OWNERS = {"datasets", "spaces", "docs", "blog", "papers", "collections", "models", "settings", "organizations"}
# The table's rows are the n-gram vocabularies padded up: 160,003,086 in the metadata of
# Qwen4-35B-A3B, 160,003,584 rows (a multiple of 512) in every table file (2026-12-08).
_ROW_PADDING = 1024
_BASE_URL = re.compile(r"^https?://(?:www\.)?(?:huggingface\.co|hf\.co)/([A-Za-z0-9][A-Za-z0-9._-]*/[A-Za-z0-9][A-Za-z0-9._-]*)/?$")


@dataclass(frozen=True)
class TableState:
    needs_table: bool  # the model looks up a table its file does not hold
    parameters: int | None = None  # weights of the table inside the file
    size_bytes: int | None = None  # its bytes in the file: system RAM, not VRAM


class TableFile(ApiModel):
    repo: str
    path: str
    filename: str
    size_bytes: int | None = Field(default=None, alias="sizeBytes")
    # repo: the model's own repo; card: named in its model card; base: a GGUF repo of its base model.
    source: str


class TableCheck(ApiModel):
    """What a model needs before it starts: a table, and which files fit it."""

    needs_table: bool | None = Field(default=None, alias="needsTable")
    # An error key: the file cannot be pulled or never loads (models.pull.*).
    problem: str | None = None
    tables: list[TableFile] = Field(default_factory=list)
    message_key: str | None = Field(default=None, alias="messageKey")


def ple_arch(info: dict[str, Any]) -> str | None:
    """The architecture when the model looks tokens up in an n-gram table."""
    arch = info.get("general.architecture")
    if isinstance(arch, str) and f"{arch}.ple.ngram_size" in info:
        return arch
    return None


def table_shape(info: dict[str, Any]) -> tuple[int, int] | None:
    """(width, rows before padding) of the table, from the model's metadata (/api/show or the header)."""
    arch = ple_arch(info)
    if arch is None:
        return None
    width = info.get(f"{arch}.embedding_length_per_layer_input")
    sizes = info.get(f"{arch}.ple.head_vocab_sizes")
    if not isinstance(width, int) or width <= 0 or not isinstance(sizes, list) or not sizes:
        return None
    if not all(isinstance(size, int) and size > 0 for size in sizes):
        return None
    layers = info.get(f"{arch}.ple.layers")
    count = len(layers) if isinstance(layers, list) and layers else 1
    return width * count, sum(sizes)


def fits(dims: tuple[int, ...] | None, shape: tuple[int, int]) -> bool:
    """A table of the same width whose rows are the model's n-gram vocabularies, padded."""
    if dims is None or len(dims) != 2 or dims[0] != shape[0]:
        return False
    return 0 <= dims[1] - shape[1] < _ROW_PADDING


def table_state(header: Header) -> TableState | None:
    """None for a model without an n-gram table."""
    if ple_arch(header_values(header)) is None:
        return None
    table = next((tensor for tensor in header.tensors if tensor.name == PLE_TABLE), None)
    if table is None:
        return TableState(needs_table=True)
    count = 1
    for dim in tensor_dims(table):
        count *= dim
    return TableState(needs_table=False, parameters=count, size_bytes=tensor_bytes(header, PLE_TABLE))


_LOCAL_LOCK = threading.Lock()
_LOCAL: dict[str, TableState | None] = {}  # blob file name -> state; a blob never changes


def local_table_state(payload: object, root: Path | None = None) -> TableState | None:
    """The table state of an installed model, from its GGUF header. None when it has no table
    or the file is not on this machine (another Ollama)."""
    info = payload.get("model_info") if isinstance(payload, dict) else None
    if not isinstance(info, dict) or ple_arch(info) is None:
        return None
    blob = show_blob(payload, root)
    if blob is None:
        return None
    with _LOCAL_LOCK:
        if blob.name in _LOCAL:
            return _LOCAL[blob.name]
    try:
        state = table_state(read_header(blob))
    except (OSError, GgufError):
        log.warning("could not read the GGUF header of %s", blob.name, exc_info=True)
        state = None
    with _LOCAL_LOCK:
        _LOCAL[blob.name] = state
    return state


def backbone_parameter_size(payload: object, root: Path | None = None) -> str | None:
    """"35.9B" for a model whose file holds its table; None when Ollama's count stands."""
    state = local_table_state(payload, root)
    if state is None or not state.parameters:
        return None
    info = payload.get("model_info") if isinstance(payload, dict) else None
    total = info.get("general.parameter_count") if isinstance(info, dict) else None
    if not isinstance(total, int) or total <= state.parameters:
        return None
    from app.llm.hub import format_parameter_count

    return format_parameter_count(total - state.parameters)


def remote_table_dims(repo: str, path: str) -> tuple[int, ...] | None:
    """The shape of the table in a Hub file, from its header; None if unreadable or absent."""
    from app.llm import hub

    url = f"{HUB}/{repo}/resolve/main/{quote(path)}"
    try:
        with client(timeout_sec=20.0) as http:
            header = hub._remote_header(http, url)
    except Exception:
        return None
    if header is None:
        return None
    table = next((tensor for tensor in header.tensors if tensor.name == PLE_TABLE), None)
    return tensor_dims(table) if table is not None else None


def _source_repos(repo: str | None, base: str | None) -> list[tuple[str, str]]:
    """Where a table may lie: the model's repo, repos its card names, GGUF repos of its base."""
    from app.llm import hub

    found: list[tuple[str, str]] = []

    def add(candidate: object, source: str) -> None:
        if not isinstance(candidate, str):
            return
        name = candidate.strip().rstrip(".")
        if hub.valid_repo_id(name) and all(name.lower() != have.lower() for have, _ in found):
            found.append((name, source))

    if repo:
        add(repo, "repo")
        card = hub.repo_card(repo)
        for link in _CARD_LINK.findall(card.markdown or ""):
            if link.split("/", 1)[0].lower() not in _NOT_OWNERS:
                add(link, "card")
        base = base or card.base_model
    if base and hub.valid_repo_id(base):
        try:
            rows = hub._get_json(f"{HUB}/api/models?filter=base_model:quantized:{base}&sort=downloads&limit={_BASE_REPOS}")
        except RuntimeApiError:
            rows = []
        for row in rows if isinstance(rows, list) else []:
            if isinstance(row, dict):
                add(row.get("id") or row.get("modelId"), "base")
    return found[:_SOURCES_MAX]


def _table_files(repo: str, source: str, arch: str) -> list[TableFile]:
    from app.llm import hub

    try:
        rows = hub._get_json(f"{HUB}/api/models/{repo}/tree/main?recursive=true")
    except RuntimeApiError:
        return []
    out: list[TableFile] = []
    for row in rows if isinstance(rows, list) else []:
        if not isinstance(row, dict) or row.get("type") == "directory":
            continue
        path = row.get("path")
        if isinstance(path, str) and hub.companion_file(path, arch) and valid_companion_path(path):
            out.append(
                TableFile(
                    repo=repo,
                    path=path,
                    filename=path.rsplit("/", 1)[-1],
                    size_bytes=hub._file_size(row),
                    source=source,
                )
            )
    return out


_FOUND_LOCK = threading.Lock()
_FOUND: dict[tuple[str, tuple[int, int]], tuple[float, list[TableFile]]] = {}


def find_tables(repo: str | None, shape: tuple[int, int], arch: str, base: str | None = None) -> list[TableFile]:
    """Table files whose header has exactly the shape the model needs.

    The model's own repo first, then repos its card names (the author's pick), then GGUF
    repos of the base model; within each, the smallest file first.
    """
    key = (f"{(repo or '').lower()}|{(base or '').lower()}", shape)
    now = time.monotonic()
    with _FOUND_LOCK:
        cached = _FOUND.get(key)
        if cached and now - cached[0] < _FOUND_SEC:
            return list(cached[1])
    candidates: list[TableFile] = []
    for source_repo, source in _source_repos(repo, base):
        candidates.extend(_table_files(source_repo, source, arch))
    candidates.sort(key=lambda item: (_SOURCE_ORDER.get(item.source, 9), item.size_bytes or 0))
    candidates = candidates[:_CHECK_MAX]
    with ThreadPoolExecutor(max_workers=4) as pool:
        dims = list(pool.map(lambda item: remote_table_dims(item.repo, item.path), candidates))
    found = [item for item, got in zip(candidates, dims, strict=True) if fits(got, shape)]
    with _FOUND_LOCK:
        _FOUND[key] = (now, found)
    return found


def _base_from_info(info: dict[str, Any]) -> str | None:
    match = _BASE_URL.match(str(info.get("general.base_model.0.repo_url") or ""))
    return match.group(1) if match else None


def installed_show(model: str) -> dict[str, Any] | None:
    from app.runtime.ollama import cached_show, ensure_model_show

    ensure_model_show(model, wait=20.0)
    return cached_show(model)


def installed_table_state(model: str) -> TableState | None:
    return local_table_state(installed_show(model))


def table_check(model: str, *, installed: bool) -> TableCheck:
    """For the hub (a file to pull) or an installed model: does it need a table, which fit."""
    from app.llm import hub

    name = (model or "").strip()
    if installed:
        from app.llm.catalog import card_repo

        payload = installed_show(name)
        if payload is None:
            return TableCheck(message_key="runtime.modelInfoFailed")
        info = payload.get("model_info") if isinstance(payload.get("model_info"), dict) else {}
        state = local_table_state(payload)
        repo = card_repo(name, payload)
    else:
        if not hub.valid_pull_model(name):
            return TableCheck(problem="models.pull.invalid")
        problem, header = hub.remote_model_header(name)
        if problem:
            return TableCheck(problem=problem)
        if header is None:
            return TableCheck()
        info = header_values(header)
        state = table_state(header)
        repo = repo_of(name)
    arch = ple_arch(info)
    if arch is None:
        return TableCheck(needs_table=False)
    if state is None:
        return TableCheck()  # the file could not be read: nothing is known
    if not state.needs_table:
        return TableCheck(needs_table=False)
    shape = table_shape(info)
    if shape is None:
        return TableCheck(needs_table=True)
    try:
        tables = find_tables(repo, shape, arch, _base_from_info(info))
    except RuntimeApiError as exc:
        key, _wait = hub.hub_error(exc)
        return TableCheck(needs_table=True, message_key=key)
    return TableCheck(needs_table=True, tables=tables)
