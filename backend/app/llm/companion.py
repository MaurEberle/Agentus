"""Models that need a second file: download it, join both into one GGUF, register it in Ollama.

Qwen4 builds keep the n-gram table in ``*.gguf_file``; llama-server loads it with ``--ple``,
which Ollama never passes, so the pulled model alone does not start ("tensor
'per_layer_token_embd.weight' not found", analysis 2026-12-08). After the Ollama pull the
table is downloaded from Hugging Face, joined with the pulled GGUF, and the joined file
replaces the model under the same name. The separate files are removed afterwards.
"""

from __future__ import annotations

import json
import logging
import os
import re
import shutil
from collections.abc import Callable
from pathlib import Path
from urllib.parse import quote

from app.common.http import client
from app.llm.blobs import blob_path, discard_blob_files, models_dir, show_blob
from app.llm.gguf_merge import GgufError, MergeCancelled, merge, missing_tensors
from app.runtime.urls import ollama_native_root, settings_roots

log = logging.getLogger("agentus.downloads")

HUB = "https://huggingface.co"
STAGING = "agentus-staging"
# Room left on the drive after the join; Windows and Ollama need some.
SPARE_BYTES = 1 << 30
_CHUNK = 4 * 1024 * 1024
_SAFE_PATH = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/+-]{0,400}$")

Progress = Callable[[str, int, int], None]  # phase, done bytes, total bytes


class CompanionError(Exception):
    def __init__(self, key: str, detail: str = "") -> None:
        super().__init__(key)
        self.key = key
        self.detail = detail


class CompanionCancelled(Exception):
    pass


def valid_companion_path(path: str) -> bool:
    text = (path or "").strip()
    return (
        bool(_SAFE_PATH.match(text))
        and ".." not in text
        and not text.startswith("/")
        and text.lower().endswith((".gguf_file", ".gguf"))
    )


def repo_of(model: str) -> str | None:
    """``user/repo`` of ``hf.co/user/repo:tag``."""
    text = (model or "").strip()
    if not text.startswith("hf.co/"):
        return None
    body = text[len("hf.co/") :].split(":", 1)[0]
    return body if body.count("/") == 1 else None


def staging_dir(root: Path | None = None) -> Path:
    """Next to the blobs, on the same drive: the joined file is moved, not copied, into place."""
    return (root or models_dir()) / STAGING


def staging_file(download_id: str, path: str, root: Path | None = None) -> Path:
    return staging_dir(root) / f"{download_id}-{path.rsplit('/', 1)[-1]}"


def cleanup_staging(download_id: str, root: Path | None = None) -> None:
    folder = staging_dir(root)
    if not folder.is_dir():
        return
    for path in folder.glob(f"{download_id}-*"):
        try:
            path.unlink()
        except OSError:
            log.warning("could not remove %s", path)
    try:
        folder.rmdir()  # only when empty
    except OSError:
        pass


def _ollama_root() -> str:
    return settings_roots()[0] or ollama_native_root("")


def _show(model: str) -> dict:
    with client(timeout_sec=60.0) as http:
        response = http.post(f"{_ollama_root()}/api/show", json={"model": model})
    if response.status_code != 200:
        raise CompanionError("models.pull.companionShow", response.text[:300])
    payload = response.json()
    return payload if isinstance(payload, dict) else {}


def model_blob(show: dict, root: Path | None = None) -> Path:
    """The GGUF of a model, from the ``FROM`` line Ollama writes into ``modelfile``."""
    path = show_blob(show, root)
    if path is None:
        raise CompanionError("models.pull.companionShow", "no model blob")
    return path


def _parameters(text: object) -> dict[str, object]:
    """``ollama show`` parameters (``top_k 20`` per line) as /api/create wants them."""
    out: dict[str, object] = {}
    for line in str(text or "").splitlines():
        parts = line.strip().split(None, 1)
        if len(parts) != 2:
            continue
        key, raw = parts[0], parts[1].strip()
        if raw.startswith('"') and raw.endswith('"'):
            value: object = raw[1:-1]
        else:
            try:
                value = int(raw)
            except ValueError:
                try:
                    value = float(raw)
                except ValueError:
                    value = raw
        if key == "stop":
            out.setdefault("stop", [])
            out["stop"].append(value)  # type: ignore[union-attr]
        else:
            out[key] = value
    return out


def _free_bytes(path: Path) -> int:
    probe = path
    while not probe.exists() and probe.parent != probe:
        probe = probe.parent
    return shutil.disk_usage(probe).free


def download_file(
    repo: str,
    path: str,
    dest: Path,
    *,
    expected: int | None,
    should_stop: Callable[[], bool],
    on_progress: Callable[[int, int], None],
) -> None:
    """Download ``path`` of ``repo`` to ``dest``; a file already there is continued (Range)."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    have = dest.stat().st_size if dest.exists() else 0
    if expected and have == expected:
        on_progress(have, expected)
        return
    if expected and have > expected:
        dest.unlink()
        have = 0
    url = f"{HUB}/{repo}/resolve/main/{quote(path)}"
    headers = {"Range": f"bytes={have}-"} if have else {}
    try:
        with client(timeout_sec=60.0) as http:
            # Hugging Face answers with a redirect to its file storage.
            with http.stream("GET", url, headers=headers, follow_redirects=True) as response:
                if response.status_code == 416 and expected and have >= expected:
                    return
                if response.status_code not in {200, 206}:
                    raise CompanionError("models.pull.companionDownload", f"HTTP {response.status_code}")
                if response.status_code == 200:
                    have = 0  # the server sent the whole file
                length = response.headers.get("content-length")
                total = expected or (have + int(length) if length and length.isdigit() else 0)
                with open(dest, "ab" if have else "wb") as out:
                    for chunk in response.iter_bytes(_CHUNK):
                        if should_stop():
                            raise CompanionCancelled
                        out.write(chunk)
                        have += len(chunk)
                        on_progress(have, total)
    except (CompanionError, CompanionCancelled):
        raise
    except Exception as exc:
        raise CompanionError("models.pull.companionDownload", str(exc)[:300]) from exc
    if expected and dest.stat().st_size != expected:
        raise CompanionError("models.pull.companionDownload", f"size {dest.stat().st_size} != {expected}")


def register(model: str, digest_hex: str, show: dict) -> None:
    """Point ``model`` at the joined blob. The chat template comes from the GGUF itself."""
    body: dict[str, object] = {
        "model": model,
        "files": {"model.gguf": f"sha256:{digest_hex}"},
        "stream": False,
    }
    parameters = _parameters(show.get("parameters"))
    if parameters:
        body["parameters"] = parameters
    if show.get("license"):
        body["license"] = show["license"]
    if show.get("system"):
        body["system"] = show["system"]
    # Ollama reads the whole file once to check it: minutes for 25 GB.
    with client(timeout_sec=3600.0) as http:
        response = http.post(f"{_ollama_root()}/api/create", json=body)
    if response.status_code != 200:
        raise CompanionError("models.pull.companionCreate", response.text[:300])
    try:
        payload = response.json()
    except json.JSONDecodeError:
        payload = {}
    if isinstance(payload, dict) and payload.get("error"):
        raise CompanionError("models.pull.companionCreate", str(payload["error"])[:300])


def install(
    download_id: str,
    model: str,
    companion: str,
    companion_bytes: int | None,
    *,
    repo: str | None = None,
    should_stop: Callable[[], bool],
    on_progress: Progress,
) -> None:
    """After the Ollama pull: download ``companion``, join, register. Raises on failure.

    ``repo`` is where the file lies when that is not the model's own repo: a table the model
    card names, or one for an installed model being repaired.
    """
    from app.llm import ple

    source = repo or repo_of(model)
    if source is None or not valid_companion_path(companion):
        raise CompanionError("models.pull.companionInvalid")
    root = models_dir()
    show = _show(model)
    main = model_blob(show, root)
    table = staging_file(download_id, companion, root)
    info = show.get("model_info")
    shape = ple.table_shape(info) if isinstance(info, dict) else None
    done = bool(companion_bytes and table.exists() and table.stat().st_size == companion_bytes)
    if shape is not None and not done:
        # 11 to 41 GB: the header says first whether the table fits this model.
        dims = ple.remote_table_dims(source, companion)
        if dims is not None and not ple.fits(dims, shape):
            raise CompanionError("models.pull.tableMismatch", f"{dims} != {shape}")
    # Download, join and the old blob together: the drive needs both sizes twice.
    main_bytes = main.stat().st_size
    still = max(0, (companion_bytes or 0) - (table.stat().st_size if table.exists() else 0))
    if _free_bytes(root) < still + main_bytes + (companion_bytes or 0) + SPARE_BYTES:
        raise CompanionError("models.pull.noSpace")

    download_file(
        source,
        companion,
        table,
        expected=companion_bytes,
        should_stop=should_stop,
        on_progress=lambda done, total: on_progress("companion", done, total),
    )
    try:
        missing = missing_tensors(main, [table])
    except GgufError as exc:
        raise CompanionError("models.pull.companionInvalid", str(exc)) from exc
    if not missing:
        # Joined before (the app stopped before the row was marked done).
        cleanup_staging(download_id, root)
        return

    joined = staging_dir(root) / f"{download_id}-joined.gguf"
    try:
        digest = merge(
            main,
            [table],
            joined,
            on_progress=lambda done, total: on_progress("merge", done, total),
            should_stop=should_stop,
        )
    except MergeCancelled as exc:
        raise CompanionCancelled from exc
    except GgufError as exc:
        raise CompanionError("models.pull.companionInvalid", str(exc)) from exc
    target = blob_path(f"sha256:{digest}", root=root)
    os.replace(joined, target)
    on_progress("create", 0, 0)
    old_digest = "sha256:" + main.name.split("-", 1)[1]
    register(model, digest, show)
    from app.runtime.ollama import forget_show

    forget_show(model)  # the name points at the joined file now
    cleanup_staging(download_id, root)
    # The pulled GGUF is part of the joined file now; it goes unless another model names it.
    discard_blob_files([old_digest], root=root)
    log.info("joined %s with %s into %s", model, companion, target.name)
