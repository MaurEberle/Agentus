"""Qwen4's n-gram table: found in other repos, joined into installed models, counted apart (2026-12-08)."""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path
from urllib.parse import unquote

import httpx
import pytest

from app.db import init
from app.llm import companion, downloads, hub, ple
from app.llm.downloads import DownloadCreate, enqueue
from app.llm.gguf_merge import PLE_TABLE, header_values, read_header
from app.runtime import ollama, vram_est
from app.runtime.errors import RuntimeApiError
from tests.models.test_gguf_merge import _floats, write_gguf

PLE_KVS = [
    ("general.architecture", 8, "qwen4exp"),
    ("qwen4exp.ple.ngram_size", 4, 3),
    ("qwen4exp.embedding_length_per_layer_input", 4, 4),
    ("qwen4exp.ple.layers", 9, [1]),
    ("qwen4exp.ple.head_vocab_sizes", 9, [3, 2]),
]
INFO = {
    "general.architecture": "qwen4exp",
    "qwen4exp.ple.ngram_size": 3,
    "qwen4exp.embedding_length_per_layer_input": 4,
    "qwen4exp.ple.layers": [1],
    "qwen4exp.ple.head_vocab_sizes": [3, 2],
}
BACKBONE = [("token_embd.weight", _floats(4, 1)), ("blk.0.attn_q.weight", _floats(4, 2))]
# 4 wide, 5 n-gram rows padded to 8, as the 160,003,086 rows of Qwen4-35B-A3B are padded to 160,003,584.
TABLE = (PLE_TABLE, _floats(32, 3), (4, 8))


def _table_bytes(tmp_path: Path, name: str, dims: tuple[int, int]) -> bytes:
    path = tmp_path / name.replace("/", "_")
    write_gguf(path, [("general.architecture", 8, "qwen4exp")], [(PLE_TABLE, _floats(dims[0] * dims[1], 5), dims)])
    return path.read_bytes()


def test_the_header_tells_whether_the_table_is_inside_and_what_it_weighs(tmp_path: Path) -> None:
    joined = tmp_path / "joined.gguf"
    write_gguf(joined, PLE_KVS, [*BACKBONE, TABLE])
    header = read_header(joined)
    values = header_values(header)
    assert values["qwen4exp.ple.head_vocab_sizes"] == [3, 2] and values["general.architecture"] == "qwen4exp"
    assert ple.table_shape(values) == (4, 5)
    assert ple.table_state(header) == ple.TableState(needs_table=False, parameters=32, size_bytes=128)
    backbone = tmp_path / "backbone.gguf"
    write_gguf(backbone, PLE_KVS, BACKBONE)
    assert ple.table_state(read_header(backbone)) == ple.TableState(needs_table=True)
    plain = tmp_path / "plain.gguf"
    write_gguf(plain, [("general.architecture", 8, "llama")], BACKBONE)
    assert ple.table_state(read_header(plain)) is None


def test_a_table_fits_by_width_and_padded_rows() -> None:
    assert ple.fits((4, 8), (4, 5)) is True
    assert ple.fits((128, 160_003_584), (128, 160_003_086)) is True  # the real Qwen4-35B-A3B table
    assert ple.fits((4, 4), (4, 5)) is False
    assert ple.fits((4, 5 + 1024), (4, 5)) is False  # another model's vocabularies
    assert ple.fits((8, 8), (4, 5)) is False
    assert ple.fits(None, (4, 5)) is False


def _installed(tmp_path: Path, tensors: list, total: int) -> dict:
    blob = tmp_path / "blobs" / ("sha256-" + "c" * 64)
    blob.parent.mkdir(parents=True, exist_ok=True)
    write_gguf(blob, PLE_KVS, tensors)
    return {"modelfile": f"# made by ollama\nFROM {blob}\nTEMPLATE x", "model_info": {**INFO, "general.parameter_count": total}}


def test_an_installed_model_is_read_once_and_counted_without_its_table(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(ple, "_LOCAL", {})
    payload = _installed(tmp_path, [*BACKBONE, TABLE], 35_896_231_808 + 32)
    assert ple.local_table_state(payload, tmp_path) == ple.TableState(needs_table=False, parameters=32, size_bytes=128)
    monkeypatch.setattr(ple, "read_header", lambda path: pytest.fail("read twice"))
    assert ple.backbone_parameter_size(payload, tmp_path) == "35.9B"  # as Hugging Face counts the backbone
    assert ple.local_table_state({"model_info": {"general.architecture": "llama"}}, tmp_path) is None
    elsewhere = {**payload, "modelfile": "FROM /other/machine/blobs/sha256-" + "d" * 64}
    assert ple.local_table_state(elsewhere, tmp_path) is None  # another Ollama: nothing to read


def test_the_model_list_shows_the_backbone_count(monkeypatch) -> None:
    monkeypatch.setattr(ple, "backbone_parameter_size", lambda payload: "35.9B")
    assert ollama._backbone_size({"model_info": INFO}) == "35.9B"
    assert ollama._backbone_size({"model_info": {"general.architecture": "llama"}}) is None
    assert ollama._backbone_size(None) is None


def test_a_name_registered_anew_is_shown_anew(monkeypatch) -> None:
    key = ollama._cache_key("m:latest", None)
    monkeypatch.setitem(ollama._show_payloads, key, {"modelfile": "FROM old"})
    ollama._show_seen.add(key)
    ollama.forget_show("m:latest")
    assert key not in ollama._show_payloads and key not in ollama._show_seen


def _hub(monkeypatch, *, card: str, trees: dict[str, list], files: dict[str, bytes], base: list) -> list[str]:
    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        seen.append(path)
        if path.endswith("/raw/main/README.md"):
            return httpx.Response(200, text=card)
        if path == "/api/models":
            return httpx.Response(200, json=base)
        if "/tree/main" in path:
            return httpx.Response(200, json=trees.get(path[len("/api/models/") :].split("/tree/")[0], []))
        if "/resolve/main/" in path:
            repo, name = path[1:].split("/resolve/main/")
            data = files.get(f"{repo}:{unquote(name)}")
            return httpx.Response(206, content=data) if data is not None else httpx.Response(404)
        return httpx.Response(404)

    transport = httpx.MockTransport(handler)
    monkeypatch.setitem(hub._COOLDOWN, "until", 0.0)
    monkeypatch.setattr(hub, "_CARD_CACHE", {})
    monkeypatch.setattr(ple, "_FOUND", {})
    monkeypatch.setattr(hub, "client", lambda **_: httpx.Client(transport=transport))
    monkeypatch.setattr(ple, "client", lambda **_: httpx.Client(transport=transport))
    return seen


def _row(path: str, size: int) -> dict:
    return {"type": "file", "path": path, "size": size}


def test_tables_are_found_in_the_card_and_in_gguf_repos_of_the_base(tmp_path: Path, monkeypatch) -> None:
    """banyohavlusu23 Fable-5: the card names the author's table; unsloth has more under engram/."""
    card = (
        "---\nbase_model: Org/Base\n---\n# Model\n"
        "Pair it with [the table](https://huggingface.co/acme/Table-GGUF). "
        "Data: https://huggingface.co/datasets/acme/traces\n"
    )
    trees = {
        "acme/Model-GGUF": [_row("Model-Q4_K_M.gguf", 100), _row("imatrix_acme.gguf_file", 5)],
        "acme/Table-GGUF": [_row("Model-PLE-Q8_0.gguf", 50), _row("Other-ple-Q4.gguf", 20)],
        "big/Base-GGUF": [
            {"type": "directory", "path": "engram"},
            _row("engram/Base-engram-BF16.gguf_file", 90),
            _row("engram/Base-engram-IQ4_NL.gguf_file", 30),
        ],
    }
    files = {
        "acme/Table-GGUF:Model-PLE-Q8_0.gguf": _table_bytes(tmp_path, "a", (4, 8)),
        "acme/Table-GGUF:Other-ple-Q4.gguf": _table_bytes(tmp_path, "b", (8, 8)),  # another model's
        "big/Base-GGUF:engram/Base-engram-BF16.gguf_file": _table_bytes(tmp_path, "c", (4, 8)),
        "big/Base-GGUF:engram/Base-engram-IQ4_NL.gguf_file": _table_bytes(tmp_path, "d", (4, 8)),
    }
    seen = _hub(monkeypatch, card=card, trees=trees, files=files, base=[{"id": "big/Base-GGUF"}])
    found = ple.find_tables("acme/Model-GGUF", (4, 5), "qwen4exp")
    assert [(item.source, item.repo, item.path) for item in found] == [
        ("card", "acme/Table-GGUF", "Model-PLE-Q8_0.gguf"),
        ("base", "big/Base-GGUF", "engram/Base-engram-IQ4_NL.gguf_file"),  # the smaller first
        ("base", "big/Base-GGUF", "engram/Base-engram-BF16.gguf_file"),
    ]
    assert not any("imatrix" in path or "datasets" in path for path in seen)
    asked = len(seen)
    assert ple.find_tables("acme/Model-GGUF", (4, 5), "qwen4exp") == found
    assert len(seen) == asked  # half an hour from memory


def test_an_installed_model_without_its_table_gets_the_tables_that_fit(monkeypatch) -> None:
    calls: list[tuple] = []
    table = ple.TableFile(repo="acme/Table-GGUF", path="T-PLE.gguf", filename="T-PLE.gguf", size_bytes=50, source="card")
    monkeypatch.setattr(ple, "installed_show", lambda model: {"model_info": INFO})
    monkeypatch.setattr("app.llm.catalog.card_repo", lambda name, payload: "acme/Model-GGUF")
    monkeypatch.setattr(ple, "find_tables", lambda *args: calls.append(args) or [table])
    monkeypatch.setattr(ple, "local_table_state", lambda payload: ple.TableState(needs_table=True))
    check = ple.table_check("hf.co/acme/Model-GGUF:Q4_K_M", installed=True)
    assert (check.needs_table, check.tables) == (True, [table])
    assert calls == [("acme/Model-GGUF", (4, 5), "qwen4exp", None)]
    monkeypatch.setattr(ple, "local_table_state", lambda payload: ple.TableState(needs_table=False, parameters=32))
    assert ple.table_check("hf.co/acme/Model-GGUF:Q4_K_M", installed=True).needs_table is False
    monkeypatch.setattr(ple, "installed_show", lambda model: None)
    assert ple.table_check("x", installed=True).message_key == "runtime.modelInfoFailed"


def test_a_repair_fetches_the_table_and_pulls_nothing(api_env, monkeypatch) -> None:
    init()
    monkeypatch.setattr(downloads, "installed_table_state", lambda model: ple.TableState(needs_table=True))
    body = DownloadCreate(
        model="hf.co/acme/Model-GGUF:Q4_K_M",
        label="Model",
        repair=True,
        companion="Model-PLE-Q8_0.gguf",
        companionBytes=50,
        companionRepo="acme/Table-GGUF",
    )
    listed = enqueue(body)
    assert [(item.repair, item.companion) for item in listed.items] == [(True, "Model-PLE-Q8_0.gguf")]
    with pytest.raises(RuntimeApiError) as caught:
        enqueue(DownloadCreate(model="qwen4-local:latest", label="x", repair=True, companion="T-PLE.gguf"))
    assert caught.value.error_key == "models.pull.companionInvalid"  # no repo to take it from
    monkeypatch.setattr(downloads, "installed_table_state", lambda model: ple.TableState(needs_table=False))
    with pytest.raises(RuntimeApiError) as caught:
        enqueue(DownloadCreate(model="qwen4-local:latest", label="x", repair=True, companion="T-PLE.gguf", companionRepo="a/b"))
    assert caught.value.error_key == "models.repair.notNeeded"

    installs: list[tuple] = []
    finished: list[tuple] = []
    monkeypatch.setattr(downloads, "pull_events", lambda *args: pytest.fail("a repair pulled"))
    monkeypatch.setattr(downloads, "_install_companion", lambda *args: installs.append(args))
    monkeypatch.setattr(downloads, "_finish", lambda *args: finished.append(args))
    extra = {"path": "Model-PLE-Q8_0.gguf", "bytes": 50, "repo": "acme/Table-GGUF", "repair": True}
    downloads._process({"id": "r1", "model": "hf.co/acme/Model-GGUF:Q4_K_M", "companion": json.dumps(extra)})
    assert installs == [("r1", "hf.co/acme/Model-GGUF:Q4_K_M", extra)]
    assert finished == [("r1", "done")]


def test_a_table_of_another_model_is_refused_before_the_download(tmp_path: Path, monkeypatch) -> None:
    payload = _installed(tmp_path, BACKBONE, 100)
    monkeypatch.setattr(companion, "models_dir", lambda: tmp_path)
    monkeypatch.setattr(companion, "_show", lambda model: payload)
    monkeypatch.setattr(companion, "_free_bytes", lambda path: 1 << 50)
    monkeypatch.setattr(companion, "download_file", lambda *args, **kwargs: pytest.fail("downloaded"))
    asked: list[tuple] = []
    monkeypatch.setattr(ple, "remote_table_dims", lambda repo, path: asked.append((repo, path)) or (8, 8))
    with pytest.raises(companion.CompanionError) as caught:
        companion.install(
            "d1", "qwen4-local:latest", "T-PLE.gguf", 50, repo="acme/Table-GGUF", should_stop=lambda: False, on_progress=lambda *a: None
        )
    assert caught.value.key == "models.pull.tableMismatch"
    assert asked == [("acme/Table-GGUF", "T-PLE.gguf")]


def test_the_joined_table_counts_against_ram_not_vram(monkeypatch) -> None:
    from tests.runtime.test_vram_est import _qwen_moe

    payload = _qwen_moe()
    monkeypatch.setattr(vram_est, "_fetch_show", lambda tag, base_url: payload)
    monkeypatch.setattr(vram_est, "_size_bytes", lambda tag, base_url: 30_000_000_000)
    monkeypatch.setattr(vram_est, "_table_bytes", lambda payload: 10_000_000_000)
    profile = vram_est.vram_profile("qwen4:latest")
    assert profile is not None
    assert (profile.weight_bytes, profile.host_bytes) == (20_000_000_000, 10_000_000_000)
    pool = 8 * 1024**3
    with_table = vram_est.fit_moe(profile, num_ctx=4096, pool_bytes=pool)
    without = vram_est.fit_moe(replace(profile, host_bytes=0), num_ctx=4096, pool_bytes=pool)
    assert with_table is not None and without is not None
    assert with_table.gpu_bytes == without.gpu_bytes
    assert with_table.ram_bytes - without.ram_bytes == 10_000_000_000


def test_files_that_are_no_table_are_not_offered_as_one() -> None:
    assert hub.companion_file("imatrix_unsloth.gguf_file") is False
    assert hub.companion_file("mmproj-Qwen4-ple-F16.gguf", "qwen4exp") is False
    assert hub.companion_file("engram/Qwen4-35B-A3B-engram-Q8_0.gguf_file") is True
