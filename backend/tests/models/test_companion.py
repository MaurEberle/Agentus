"""Models with a second file (Qwen4 n-gram table) and tags the registry knows (analysis 2026-12-08)."""

from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest

from app.db import init
from app.llm import companion, downloads, hub
from app.llm.blobs import _referenced
from app.llm.downloads import DownloadCreate, enqueue, list_downloads, pull_error_key
from app.llm.gguf_merge import llama_cpp_layout, parse_header, read_header
from app.runtime.errors import RuntimeApiError, load_error_key
from tests.models.test_gguf_merge import _floats, write_gguf

REPO = "anik-jha/Qwen4-35B-A3B-Uncensored-16GB-GGUF"
TABLE = "Qwen4-35B-A3B-Uncensored-ngram-table-Q5_0.gguf_file"


def test_the_registry_tag_runs_from_the_quant_to_the_end_of_the_name() -> None:
    assert hub.pull_label("Qwen3-24B-Ablit-Heretic-Neo-D_AU-Q4_K_M-imat.gguf") == "Q4_K_M-imat"
    assert hub.pull_label("Model.i1-Q4_K_M.gguf") == "Q4_K_M"
    assert hub.pull_label("Qwen4-35B-A3B-UD-Q4_K_XL.gguf") == "Q4_K_XL"
    assert hub.quant_token("Qwen3-24B-D_AU-Q4_K_M-imat.gguf") == "Q4_K_M"


def test_repo_files_lists_the_second_file_and_split_models(monkeypatch) -> None:
    tree = [
        {"type": "file", "path": "Qwen4-35B-A3B-Uncensored-16GB-REAP50-Q4_K_M.gguf", "size": 12133900000},
        {"type": "file", "path": TABLE, "size": 14080315584},
        {"type": "file", "path": "Big-Q8_0-00001-of-00002.gguf", "size": 40},
        {"type": "file", "path": "Big-Q8_0-00002-of-00002.gguf", "size": 20},
        {"type": "file", "path": "Model-D_AU-Q4_K_M-imat.gguf", "size": 10},
        {"type": "file", "path": "README.md", "size": 1},
    ]

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/tree/main"):
            return httpx.Response(200, json=tree)
        return httpx.Response(200, json={"id": REPO, "pipeline_tag": "text-generation"})

    monkeypatch.setitem(hub._COOLDOWN, "until", 0.0)
    monkeypatch.setattr(hub, "_CACHE", {})
    monkeypatch.setattr(hub, "_installed_keys", set)
    monkeypatch.setattr(hub, "client", lambda **_: httpx.Client(transport=httpx.MockTransport(handler)))
    files = hub.repo_files(REPO)
    by_name = {item.filename: item for item in files.quants}
    assert set(by_name) == {"Qwen4-35B-A3B-Uncensored-16GB-REAP50-Q4_K_M.gguf", "Big-Q8_0-00001-of-00002.gguf", "Model-D_AU-Q4_K_M-imat.gguf"}
    assert by_name["Model-D_AU-Q4_K_M-imat.gguf"].tag == f"hf.co/{REPO}:Q4_K_M-imat"
    assert by_name["Big-Q8_0-00001-of-00002.gguf"].parts == 2
    assert [(item.path, item.size_bytes) for item in files.companions] == [(TABLE, 14080315584)]


def test_the_tag_is_the_quant_scheme_or_else_the_whole_file_name() -> None:
    """The registry refuses "IQ1experts" or "Qwen4-35B-A3B-SHI4" as tags, but finds any file by name."""
    names = [
        "Qwen4-35B-A3B-backbone-Q6skel-IQ1experts.gguf",
        "Qwen4-35B-A3B-SHI4.gguf",
        "Model-D_AU-Q4_K_M-imat.gguf",
        "Qwen4-35B-A3B-AP-Q4_K_XL-noPLE.gguf",
        "a-Q8_0.gguf",
        "b-Q8_0.gguf",
        "c-IQ2_XXS.gguf",
        "d-bf16.gguf",
    ]
    labels = [hub.pull_label(name) for name in names]
    tags = {name: hub.pull_tag(name, labels) for name in names}
    assert tags == {
        "Qwen4-35B-A3B-backbone-Q6skel-IQ1experts.gguf": "Qwen4-35B-A3B-backbone-Q6skel-IQ1experts.gguf",
        "Qwen4-35B-A3B-SHI4.gguf": "Qwen4-35B-A3B-SHI4.gguf",
        "Model-D_AU-Q4_K_M-imat.gguf": "Q4_K_M-imat",
        "Qwen4-35B-A3B-AP-Q4_K_XL-noPLE.gguf": "Q4_K_XL-noPLE",
        "a-Q8_0.gguf": "a-Q8_0.gguf",  # two files share Q8_0
        "b-Q8_0.gguf": "b-Q8_0.gguf",
        "c-IQ2_XXS.gguf": "IQ2_XXS",
        "d-bf16.gguf": "bf16",
    }


def test_a_file_whose_name_is_too_long_for_a_tag_is_not_installable(monkeypatch) -> None:
    long_name = "Very-" + "Long-" * 16 + "Model-Name-experts.gguf"
    tree = [
        {"type": "file", "path": "Qwen4-35B-A3B-SHI4.gguf", "size": 10},
        {"type": "file", "path": long_name, "size": 10},
    ]

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/tree/main"):
            return httpx.Response(200, json=tree)
        return httpx.Response(200, json={"id": "acme/Plain-GGUF", "pipeline_tag": "text-generation"})

    monkeypatch.setitem(hub._COOLDOWN, "until", 0.0)
    monkeypatch.setattr(hub, "_CACHE", {})
    monkeypatch.setattr(hub, "_installed_keys", lambda: {hub.tag_key("hf.co/acme/Plain-GGUF:Qwen4-35B-A3B-SHI4.gguf")})
    monkeypatch.setattr(hub, "client", lambda **_: httpx.Client(transport=httpx.MockTransport(handler)))
    files = {item.filename: item for item in hub.repo_files("acme/Plain-GGUF").quants}
    shi4 = files["Qwen4-35B-A3B-SHI4.gguf"]
    assert (shi4.tag, shi4.reachable, shi4.installed) == ("hf.co/acme/Plain-GGUF:Qwen4-35B-A3B-SHI4.gguf", True, True)
    assert len(long_name) > hub.OLLAMA_TAG_MAX
    assert (files[long_name].reachable, files[long_name].installed) == (False, False)
    assert hub.valid_pull_model(files[long_name].tag) is False


def _gguf_bytes(tmp_path: Path, names: list[str]) -> bytes:
    path = tmp_path / "probe.gguf"
    write_gguf(
        path,
        [("general.architecture", 8, "qwen4exp"), ("tokenizer.ggml.tokens", 9, [f"t{index}" for index in range(500)])],
        [(name, _floats(4, index)) for index, name in enumerate(names)],
    )
    return path.read_bytes()


def _registry(monkeypatch, blob: bytes, *, manifest_status: int = 200) -> list[httpx.Request]:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if "/manifests/" in request.url.path:
            if manifest_status != 200:
                return httpx.Response(manifest_status, json={"error": "The specified tag is not a valid quantization scheme"})
            layers = [{"mediaType": "application/vnd.ollama.image.model", "digest": "sha256:" + "ab" * 32, "size": len(blob)}]
            return httpx.Response(200, json={"schemaVersion": 2, "layers": layers})
        if request.url.path.endswith("/blobs/sha256:" + "ab" * 32):
            return httpx.Response(302, headers={"Location": "https://cdn.example/blob"})
        assert request.url.host == "cdn.example"
        return httpx.Response(206, content=blob)

    monkeypatch.setattr(hub, "client", lambda **_: httpx.Client(transport=httpx.MockTransport(handler)))
    return seen


def test_a_gguf_built_for_another_engine_is_refused_before_the_download(tmp_path: Path, monkeypatch) -> None:
    """chrisjaustin/Qwen4-35B-A3B-SHI4-GGUF: Shifter formats under text.layers.N.*, a few blk.* stand-ins."""
    names = [f"text.layers.{layer}.moe.experts.{expert}.down.signs" for layer in range(4) for expert in range(5)]
    seen = _registry(monkeypatch, _gguf_bytes(tmp_path, names + ["blk.0.ffn_down_exps.weight"]))
    assert hub.pull_check("hf.co/acme/Shifter-GGUF:Model.gguf") == hub.PullCheck(problem="models.pull.notLlamaCpp")
    assert seen[-1].headers["Range"] == f"bytes=0-{hub._HEADER_LIMIT - 1}"


def test_a_llama_cpp_gguf_passes_the_check(tmp_path: Path, monkeypatch) -> None:
    _registry(monkeypatch, _gguf_bytes(tmp_path, ["token_embd.weight", "blk.0.attn_q.weight", "output.weight"]))
    assert hub.pull_check("hf.co/acme/Model-GGUF:Q4_K_M") == hub.PullCheck(needs_table=False)
    _registry(monkeypatch, b"not a gguf at all")
    assert hub.pull_check("hf.co/acme/Model-GGUF:Q4_K_M") == hub.PullCheck()  # cannot be told: the pull decides
    _registry(monkeypatch, b"", manifest_status=400)
    assert hub.pull_check("hf.co/acme/Model-GGUF:Q6skel") == hub.PullCheck(problem="models.pull.tagMissing")


def test_the_header_tells_whether_a_qwen4_file_lacks_its_table(tmp_path: Path, monkeypatch) -> None:
    """ShoggothAnalytics backbones: llama.cpp tensors, ple.ngram_size set, the table in a second file."""
    path = tmp_path / "backbone.gguf"
    write_gguf(
        path,
        [("general.architecture", 8, "qwen4exp"), ("qwen4exp.ple.ngram_size", 4, 3)],
        [("token_embd.weight", _floats(4, 1)), ("blk.0.attn_q.weight", _floats(4, 2))],
    )
    _registry(monkeypatch, path.read_bytes())
    assert hub.pull_check("hf.co/acme/Qwen4-GGUF:Q4_K_M") == hub.PullCheck(needs_table=True)
    whole = tmp_path / "whole.gguf"
    write_gguf(
        whole,
        [("general.architecture", 8, "qwen4exp"), ("qwen4exp.ple.ngram_size", 4, 3)],
        [("token_embd.weight", _floats(4, 1)), ("per_layer_token_embd.weight", _floats(4, 3))],
    )
    _registry(monkeypatch, whole.read_bytes())
    assert hub.pull_check("hf.co/acme/Qwen4-GGUF:Q4_K_M") == hub.PullCheck(needs_table=False)


def test_a_table_named_like_a_model_file_is_a_second_file_in_a_qwen4_repo(monkeypatch) -> None:
    assert hub.companion_file("Qwen4-35B-A3B-ple-IQ4_NL.gguf", "qwen4exp") is True
    assert hub.companion_file("engram/Qwen4-35B-A3B-engram-Q8_0.gguf_file") is True
    assert hub.companion_file("Qwen4-35B-A3B-ple-IQ4_NL.gguf", "llama") is False  # a model may be called that
    assert hub.companion_file("Purple-7B-Q4_K_M.gguf", "qwen4exp") is False
    tree = [
        {"type": "file", "path": "Qwen4-35B-A3B-backbone-Q6skel-Q2Kexperts.gguf", "size": 13720875232},
        {"type": "file", "path": "Qwen4-35B-A3B-ple-IQ4_NL.gguf", "size": 11520260992},
        {"type": "file", "path": "Qwen4-35B-A3B-ple-Q8_0.gguf", "size": 21760490368},
        {"type": "file", "path": "imatrix-qwen4-35b-a3b.gguf", "size": 1},
    ]

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/tree/main"):
            return httpx.Response(200, json=tree)
        return httpx.Response(200, json={"id": "acme/Qwen4-GGUF", "gguf": {"architecture": "qwen4exp"}})

    monkeypatch.setitem(hub._COOLDOWN, "until", 0.0)
    monkeypatch.setattr(hub, "_CACHE", {})
    monkeypatch.setattr(hub, "_installed_keys", set)
    monkeypatch.setattr(hub, "client", lambda **_: httpx.Client(transport=httpx.MockTransport(handler)))
    files = hub.repo_files("acme/Qwen4-GGUF")
    assert [item.filename for item in files.quants] == ["Qwen4-35B-A3B-backbone-Q6skel-Q2Kexperts.gguf"]
    assert files.quants[0].tag == "hf.co/acme/Qwen4-GGUF:Qwen4-35B-A3B-backbone-Q6skel-Q2Kexperts.gguf"
    assert [item.filename for item in files.companions] == ["Qwen4-35B-A3B-ple-IQ4_NL.gguf", "Qwen4-35B-A3B-ple-Q8_0.gguf"]


def test_the_header_is_read_from_a_stream_in_small_pieces(tmp_path: Path) -> None:
    data = _gguf_bytes(tmp_path, ["token_embd.weight", "blk.0.attn_q.weight"])
    pieces = [data[index : index + 7] for index in range(0, len(data), 7)]
    header = parse_header(hub._ChunkReader(pieces))
    assert [tensor.name for tensor in header.tensors] == ["token_embd.weight", "blk.0.attn_q.weight"]
    assert header.data_start == read_header(tmp_path / "probe.gguf").data_start
    assert llama_cpp_layout(header) is True


def test_a_tag_the_registry_does_not_know_is_refused_when_queued(api_env, monkeypatch) -> None:
    init()
    monkeypatch.setattr("app.llm.downloads.pull_check", lambda model: hub.PullCheck(problem="models.pull.tagMissing"))
    with pytest.raises(RuntimeApiError) as caught:
        enqueue(DownloadCreate(model="hf.co/acme/Model-GGUF:Q4_K_M", label="Model"))
    assert caught.value.error_key == "models.pull.tagMissing"
    assert list_downloads().items == []


def test_the_second_file_is_queued_with_the_model(api_env) -> None:
    init()
    listed = enqueue(
        DownloadCreate(model=f"hf.co/{REPO}:Q4_K_M", label="Qwen4", companion=TABLE, companion_bytes=14080315584)
    )
    assert [(item.model, item.companion) for item in listed.items] == [(f"hf.co/{REPO}:Q4_K_M", TABLE)]
    with pytest.raises(RuntimeApiError) as caught:
        enqueue(DownloadCreate(model=f"hf.co/{REPO}:Q8_0", label="x", companion="../secret.gguf_file"))
    assert caught.value.error_key == "models.pull.companionInvalid"


def test_the_header_decides_whether_the_second_file_is_needed(api_env, monkeypatch) -> None:
    """agentionai: half the files carry the table, half ("-noPLE") need the second file."""
    init()
    monkeypatch.setattr("app.llm.downloads.pull_check", lambda model: hub.PullCheck(needs_table=False))
    listed = enqueue(DownloadCreate(model=f"hf.co/{REPO}:Q4_K_XL", label="with table", companion=TABLE))
    assert [item.companion for item in listed.items] == [None]  # no 14 GB for nothing
    monkeypatch.setattr("app.llm.downloads.pull_check", lambda model: hub.PullCheck(needs_table=True))
    with pytest.raises(RuntimeApiError) as caught:
        enqueue(DownloadCreate(model=f"hf.co/{REPO}:Q4_K_XL-noPLE", label="without"))
    assert caught.value.error_key == "models.pull.tableMissing"
    listed = enqueue(DownloadCreate(model=f"hf.co/{REPO}:Q4_K_XL-noPLE", label="without", companion=TABLE))
    assert sorted(str(item.companion) for item in listed.items) == ["None", TABLE]


def test_ollama_errors_of_a_pull_get_their_own_key() -> None:
    assert pull_error_key(['pull model manifest: 400: {"error":"The specified tag is not available in the repository."}']) == "models.pull.tagMissing"
    assert pull_error_key(["write F:\\Models\\blobs\\x: There is not enough space on the disk."]) == "models.pull.noSpace"
    assert pull_error_key(["stream ended without success"]) == "models.pull.failed"
    assert pull_error_key([]) == "models.pull.failed"


def test_model_load_errors_say_what_is_wrong() -> None:
    assert load_error_key("error loading model vocabulary: unknown pre-tokenizer type: 'qwen4'") == "runtime.modelNeedsNewerRuntime"
    assert load_error_key("error loading model: unknown model architecture: 'qwen9'") == "runtime.modelNeedsNewerRuntime"
    assert load_error_key("check_tensor_dims: tensor 'per_layer_token_embd.weight' not found") == "runtime.modelNeedsTable"
    assert load_error_key("check_tensor_dims: tensor 'blk.3.ffn_up.weight' not found") == "runtime.modelIncomplete"
    assert load_error_key("done_getting_tensors: wrong number of tensors; expected 882, got 881") == "runtime.modelIncomplete"
    assert load_error_key("CUDA out of memory") is None
    assert load_error_key(None) is None


def test_manifests_of_ollama_0_40_21_count_as_references(tmp_path: Path) -> None:
    digest = "sha256:" + "a" * 64
    old = "sha256:" + "b" * 64
    (tmp_path / "manifests-v2" / "hf.co" / "x").mkdir(parents=True)
    (tmp_path / "manifests-v2" / "hf.co" / "x" / "Q4_K_M").write_text(json.dumps({"layers": [{"digest": digest}]}))
    (tmp_path / "manifests" / "registry").mkdir(parents=True)
    (tmp_path / "manifests" / "registry" / "latest").write_text(json.dumps({"layers": [{"digest": old}]}))
    assert _referenced(tmp_path) == {digest, old}


def _setup_models(tmp_path: Path) -> tuple[Path, Path]:
    root = tmp_path / "models"
    (root / "blobs").mkdir(parents=True)
    main = root / "blobs" / ("sha256-" + "c" * 64)
    write_gguf(main, [("general.architecture", 8, "qwen4exp")], [("token_embd.weight", _floats(16, 1))])
    table = tmp_path / "table.gguf_file"
    write_gguf(table, [("split.no", 4, 0), ("split.count", 4, 1)], [("per_layer_token_embd.weight", _floats(32, 2))])
    return root, table


def test_install_downloads_joins_and_registers(tmp_path: Path, monkeypatch) -> None:
    root, table = _setup_models(tmp_path)
    content = table.read_bytes()
    requests: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "huggingface.co":
            assert request.url.path == f"/{REPO}/resolve/main/{TABLE}"
            return httpx.Response(302, headers={"Location": "https://cdn.example/table"})
        if request.url.host == "cdn.example":
            start = int(request.headers.get("Range", "bytes=0-")[6:].rstrip("-") or 0)
            return httpx.Response(206 if start else 200, content=content[start:])
        requests.append(json.loads(request.content))
        return httpx.Response(200, json={"status": "success"})

    monkeypatch.setattr(companion, "models_dir", lambda: root)
    monkeypatch.setattr(companion, "client", lambda **_: httpx.Client(transport=httpx.MockTransport(handler)))
    monkeypatch.setattr(
        companion,
        "_show",
        lambda model: {"modelfile": f"FROM {root / 'blobs' / ('sha256-' + 'c' * 64)}", "parameters": 'temperature 1\nstop "<|im_end|>"'},
    )
    # A partly downloaded table from an earlier attempt is continued.
    partial = companion.staging_file("job1", TABLE, root)
    partial.parent.mkdir(parents=True)
    partial.write_bytes(content[:100])
    phases: list[str] = []
    companion.install(
        "job1", f"hf.co/{REPO}:Q4_K_M", TABLE, len(content),
        should_stop=lambda: False, on_progress=lambda phase, done, total: phases.append(phase),
    )
    assert {"companion", "merge", "create"} <= set(phases)
    created = requests[-1]
    assert created["model"] == f"hf.co/{REPO}:Q4_K_M"
    assert created["parameters"] == {"temperature": 1, "stop": ["<|im_end|>"]}
    joined = root / "blobs" / created["files"]["model.gguf"].replace(":", "-")
    assert [tensor.name for tensor in read_header(joined).tensors] == ["token_embd.weight", "per_layer_token_embd.weight"]
    # The pulled GGUF is part of the joined file; it and the staging files are gone.
    assert not (root / "blobs" / ("sha256-" + "c" * 64)).exists()
    assert not companion.staging_dir(root).exists()


def test_the_drive_must_hold_the_join(tmp_path: Path, monkeypatch) -> None:
    root, _table = _setup_models(tmp_path)
    monkeypatch.setattr(companion, "models_dir", lambda: root)
    monkeypatch.setattr(companion, "_show", lambda model: {"modelfile": f"FROM {root / 'blobs' / ('sha256-' + 'c' * 64)}"})
    monkeypatch.setattr(companion, "_free_bytes", lambda path: 10)
    with pytest.raises(companion.CompanionError) as caught:
        companion.install("job2", f"hf.co/{REPO}:Q4_K_M", TABLE, 1 << 30, should_stop=lambda: False, on_progress=lambda *a: None)
    assert caught.value.key == "models.pull.noSpace"


def test_the_queue_runs_the_second_file_after_the_pull(api_env, monkeypatch) -> None:
    init()
    calls: list[tuple] = []
    monkeypatch.setattr(downloads.companions, "install", lambda *args, **kwargs: calls.append(args))
    assert downloads._install_companion("job3", f"hf.co/{REPO}:Q4_K_M", {"path": TABLE, "bytes": 5}) is None
    assert calls == [("job3", f"hf.co/{REPO}:Q4_K_M", TABLE, 5)]

    def broken(*args, **kwargs):
        raise companion.CompanionError("models.pull.companionDownload", "HTTP 404")

    monkeypatch.setattr(downloads.companions, "install", broken)
    assert downloads._install_companion("job3", f"hf.co/{REPO}:Q4_K_M", {"path": TABLE}) == "models.pull.companionDownload"
