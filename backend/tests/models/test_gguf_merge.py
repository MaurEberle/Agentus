"""Joining a model and its second file (Qwen4 n-gram table) into one GGUF (analysis 2026-12-08)."""

from __future__ import annotations

import hashlib
import struct
from pathlib import Path

import pytest

from app.llm.gguf_merge import GgufError, MergeCancelled, merge, missing_tensors, read_header

F32 = 0


def _string(text: str) -> bytes:
    raw = text.encode("utf-8")
    return struct.pack("<Q", len(raw)) + raw


def write_gguf(path: Path, kvs: list[tuple[str, int, object]], tensors: list[tuple], alignment: int = 32) -> None:
    """A small GGUF v3: kvs as (key, type, value); F32 tensors as (name, data) or (name, data, dims).

    Type 9 is an array: of strings, or of uint32 when the items are numbers.
    """
    out = bytearray(b"GGUF") + struct.pack("<IQQ", 3, len(tensors), len(kvs))
    for key, kind, value in kvs:
        out += _string(key) + struct.pack("<I", kind)
        if kind == 8:
            out += _string(str(value))
        elif kind == 4:
            out += struct.pack("<I", int(value))
        elif kind == 9:
            items = list(value)  # type: ignore[arg-type]
            if items and isinstance(items[0], int):
                out += struct.pack("<IQ", 4, len(items)) + struct.pack(f"<{len(items)}I", *items)
            else:
                out += struct.pack("<IQ", 8, len(items)) + b"".join(_string(item) for item in items)
    offset = 0
    for item in tensors:
        name, data = item[0], item[1]
        dims = tuple(item[2]) if len(item) > 2 else (len(data) // 4,)
        out += _string(name) + struct.pack("<I", len(dims)) + struct.pack(f"<{len(dims)}Q", *dims) + struct.pack("<I", F32)
        out += struct.pack("<Q", offset)
        offset += len(data) + (-len(data) % alignment)
    out += b"\0" * (-len(out) % alignment)
    for item in tensors:
        data = item[1]
        out += data + b"\0" * (-len(data) % alignment)
    path.write_bytes(bytes(out))


def _tensor_bytes(path: Path) -> dict[str, bytes]:
    header = read_header(path)
    raw = path.read_bytes()
    out: dict[str, bytes] = {}
    for tensor in header.tensors:
        (count,) = struct.unpack("<Q", tensor.info[-12:-4])
        start = header.data_start + tensor.offset
        out[tensor.name] = raw[start : start + count * 4]
    return out


def _floats(count: int, seed: int) -> bytes:
    return b"".join(struct.pack("<f", float(seed * 1000 + index)) for index in range(count))


def test_the_table_file_joins_the_model(tmp_path: Path) -> None:
    main = tmp_path / "model.gguf"
    table = tmp_path / "table.gguf_file"
    write_gguf(
        main,
        [("general.architecture", 8, "qwen4exp"), ("tokenizer.ggml.tokens", 9, ["a", "b"]), ("qwen4exp.block_count", 4, 2)],
        [("token_embd.weight", _floats(7, 1)), ("output.weight", _floats(9, 2))],
    )
    write_gguf(
        table,
        [("split.no", 4, 0), ("split.count", 4, 1), ("split.tensors.count", 4, 3)],
        [("per_layer_token_embd.weight", _floats(13, 3))],
    )
    assert missing_tensors(main, [table]) == ["per_layer_token_embd.weight"]
    seen: list[tuple[int, int]] = []
    dest = tmp_path / "joined.gguf"
    digest = merge(main, [table], dest, on_progress=lambda done, total: seen.append((done, total)))

    assert digest == hashlib.sha256(dest.read_bytes()).hexdigest()
    joined = read_header(dest)
    assert [tensor.name for tensor in joined.tensors] == ["token_embd.weight", "output.weight", "per_layer_token_embd.weight"]
    assert [key for key, _raw in joined.kvs] == ["general.architecture", "tokenizer.ggml.tokens", "qwen4exp.block_count"]
    assert all(tensor.offset % 32 == 0 for tensor in joined.tensors)
    data = _tensor_bytes(dest)
    assert data == {**_tensor_bytes(main), **_tensor_bytes(table)}
    assert seen[-1][0] == seen[-1][1] == dest.stat().st_size
    # Joined once, nothing is missing any more: a second run must not join again.
    assert missing_tensors(dest, [table]) == []


def test_a_tensor_in_both_files_is_refused(tmp_path: Path) -> None:
    main = tmp_path / "model.gguf"
    other = tmp_path / "other.gguf"
    write_gguf(main, [("general.architecture", 8, "x")], [("a.weight", _floats(4, 1))])
    write_gguf(other, [], [("a.weight", _floats(4, 2))])
    with pytest.raises(GgufError):
        merge(main, [other], tmp_path / "out.gguf")
    assert not (tmp_path / "out.gguf").exists()


def test_stop_removes_the_half_written_file(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr("app.llm.gguf_merge.CHUNK_BYTES", 16)
    main = tmp_path / "model.gguf"
    table = tmp_path / "table.gguf_file"
    write_gguf(main, [("general.architecture", 8, "x")], [("a.weight", _floats(64, 1))])
    write_gguf(table, [], [("b.weight", _floats(64, 2))])
    calls = {"n": 0}

    def stop() -> bool:
        calls["n"] += 1
        return calls["n"] > 3

    with pytest.raises(MergeCancelled):
        merge(main, [table], tmp_path / "out.gguf", should_stop=stop)
    assert not (tmp_path / "out.gguf").exists()


def test_not_a_gguf_is_refused(tmp_path: Path) -> None:
    bad = tmp_path / "bad.gguf"
    bad.write_bytes(b"NOPE" + b"\0" * 64)
    with pytest.raises(GgufError):
        read_header(bad)
