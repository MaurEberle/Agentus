"""Join GGUF files into one: a model and the files that carry more of its tensors.

Qwen4 builds keep the n-gram table (``per_layer_token_embd.weight``) in a second file
that llama-server loads with ``--ple``. Ollama passes no such option and its model format
has no place for a second file, so the model never starts (analysis 2026-12-08). Joined
into one file it is the layout the original Qwen4 GGUFs have.

The metadata comes from the first file; ``split.*`` keys go. The tensor data is copied
byte for byte; only the offsets of the added tensors change.
"""

from __future__ import annotations

import hashlib
import struct
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

MAGIC = b"GGUF"
DEFAULT_ALIGNMENT = 32
CHUNK_BYTES = 8 * 1024 * 1024
_SCALAR_BYTES = {0: 1, 1: 1, 2: 2, 3: 2, 4: 4, 5: 4, 6: 4, 7: 1, 10: 8, 11: 8, 12: 8}
_STRING = 8
_ARRAY = 9
_UINT32 = 4


class GgufError(Exception):
    """A file is no GGUF this code can join, or the files do not fit together."""


class MergeCancelled(Exception):
    pass


@dataclass
class Tensor:
    name: str
    info: bytes  # name, dimensions and type as stored; the offset is written anew
    offset: int  # relative to the start of the file's data section


@dataclass
class Header:
    version: int
    kvs: list[tuple[str, bytes]] = field(default_factory=list)  # key and the whole entry as stored
    tensors: list[Tensor] = field(default_factory=list)
    alignment: int = DEFAULT_ALIGNMENT
    data_start: int = 0
    size: int = 0


class _Reader:
    def __init__(self, handle) -> None:
        self.handle = handle
        self.count = 0  # bytes read: a stream has no tell()

    def take(self, count: int) -> bytes:
        data = self.handle.read(count)
        if len(data) != count:
            raise GgufError("gguf.truncated")
        self.count += count
        return data

    def unpack(self, fmt: str) -> tuple:
        return struct.unpack("<" + fmt, self.take(struct.calcsize("<" + fmt)))

    def string(self) -> tuple[str, bytes]:
        raw_len = self.take(8)
        (length,) = struct.unpack("<Q", raw_len)
        if length > 1 << 24:
            raise GgufError("gguf.badString")
        raw = self.take(length)
        return raw.decode("utf-8", errors="replace"), raw_len + raw

    def value(self, kind: int) -> tuple[object, bytes]:
        if kind == _STRING:
            text, raw = self.string()
            return text, raw
        if kind == _ARRAY:
            head = self.take(12)
            inner, count = struct.unpack("<IQ", head)
            if inner == _STRING:
                parts = [head]
                for _ in range(count):
                    parts.append(self.string()[1])
                return None, b"".join(parts)
            if inner not in _SCALAR_BYTES:
                raise GgufError("gguf.badType")
            return None, head + self.take(_SCALAR_BYTES[inner] * count)
        if kind not in _SCALAR_BYTES:
            raise GgufError("gguf.badType")
        raw = self.take(_SCALAR_BYTES[kind])
        if kind == _UINT32:
            return struct.unpack("<I", raw)[0], raw
        return None, raw


def _align(value: int, alignment: int) -> int:
    return value + (-value % alignment)


def parse_header(handle) -> Header:
    """Metadata, tensor list and alignment from anything with ``read(n)``, a download too.

    Reads no further than the end of the tensor list; ``size`` stays 0.
    """
    reader = _Reader(handle)
    if reader.take(4) != MAGIC:
        raise GgufError("gguf.notGguf")
    (version,) = reader.unpack("I")
    if version < 2:
        raise GgufError("gguf.oldVersion")
    tensor_count, kv_count = reader.unpack("QQ")
    header = Header(version=version)
    for _ in range(kv_count):
        key, raw_key = reader.string()
        raw_kind = reader.take(4)
        (kind,) = struct.unpack("<I", raw_kind)
        value, raw_value = reader.value(kind)
        if key == "general.alignment" and isinstance(value, int) and value > 0:
            header.alignment = value
        header.kvs.append((key, raw_key + raw_kind + raw_value))
    for _ in range(tensor_count):
        name, raw_name = reader.string()
        raw_dims = reader.take(4)
        (dims,) = struct.unpack("<I", raw_dims)
        if dims > 8:
            raise GgufError("gguf.badTensor")
        raw_shape = reader.take(8 * dims)
        raw_type = reader.take(4)
        (offset,) = reader.unpack("Q")
        header.tensors.append(Tensor(name=name, info=raw_name + raw_dims + raw_shape + raw_type, offset=offset))
    header.data_start = _align(reader.count, header.alignment)
    return header


def read_header(path: Path) -> Header:
    """Metadata, tensor list, alignment and where the data starts."""
    with open(path, "rb") as handle:
        header = parse_header(handle)
        handle.seek(0, 2)
        header.size = handle.tell()
    if header.size < header.data_start:
        raise GgufError("gguf.truncated")
    return header


def llama_cpp_layout(header: Header) -> bool:
    """Tensors named the way llama.cpp (and so Ollama) loads them.

    Its models have ``token_embd.weight`` and keep nearly all weights in ``blk.N.*``
    (bartowski Qwen3-0.6B: 308 of 311). A GGUF built for another engine keeps its own
    names: ``chrisjaustin/Qwen4-35B-A3B-SHI4-GGUF`` stores ``text.layers.N.*`` in Shifter
    formats for ``shifter-780m``, with 82 ``blk.*`` stand-ins among 1762 tensors and no
    ``token_embd.weight`` (2026-12-08).
    """
    names = [tensor.name for tensor in header.tensors]
    if not names or "token_embd.weight" in names:
        return True
    return 2 * sum(name.startswith("blk.") for name in names) >= len(names)


PLE_TABLE = "per_layer_token_embd.weight"
# struct formats of the GGUF scalar types (uint8 … float64); 8 is a string, 9 an array.
_SCALAR_FORMATS = {0: "B", 1: "b", 2: "H", 3: "h", 4: "I", 5: "i", 6: "f", 7: "?", 10: "Q", 11: "q", 12: "d"}


def _entry_value(raw: bytes) -> object:
    """The value of one stored metadata entry. Lists of text (the vocabulary) stay None."""
    (key_len,) = struct.unpack_from("<Q", raw, 0)
    at = 8 + key_len
    (kind,) = struct.unpack_from("<I", raw, at)
    at += 4
    if kind == _STRING:
        (length,) = struct.unpack_from("<Q", raw, at)
        return raw[at + 8 : at + 8 + length].decode("utf-8", errors="replace")
    if kind == _ARRAY:
        inner, count = struct.unpack_from("<IQ", raw, at)
        fmt = _SCALAR_FORMATS.get(inner)
        return list(struct.unpack_from(f"<{count}{fmt}", raw, at + 12)) if fmt else None
    fmt = _SCALAR_FORMATS.get(kind)
    return struct.unpack_from(f"<{fmt}", raw, at)[0] if fmt else None


def header_values(header: Header) -> dict[str, object]:
    """The metadata as Python values, keyed like ``model_info`` in Ollama's /api/show."""
    return {key: _entry_value(raw) for key, raw in header.kvs}


def tensor_dims(tensor: Tensor) -> tuple[int, ...]:
    (name_len,) = struct.unpack_from("<Q", tensor.info, 0)
    (dims,) = struct.unpack_from("<I", tensor.info, 8 + name_len)
    return struct.unpack_from(f"<{dims}Q", tensor.info, 12 + name_len)


def tensor_bytes(header: Header, name: str) -> int | None:
    """Bytes a tensor takes in the file, alignment padding included; None without the file size."""
    ordered = sorted(header.tensors, key=lambda tensor: tensor.offset)
    for index, tensor in enumerate(ordered):
        if tensor.name != name:
            continue
        if index + 1 < len(ordered):
            return ordered[index + 1].offset - tensor.offset
        return header.size - header.data_start - tensor.offset if header.size else None
    return None


def missing_tensors(main: Path, extras: list[Path]) -> list[str]:
    """Names in the extra files the main file does not have yet; empty once joined."""
    have = {tensor.name for tensor in read_header(main).tensors}
    wanted: list[str] = []
    for extra in extras:
        wanted.extend(tensor.name for tensor in read_header(extra).tensors if tensor.name not in have)
    return wanted


def merge(
    main: Path,
    extras: list[Path],
    dest: Path,
    *,
    on_progress: Callable[[int, int], None] | None = None,
    should_stop: Callable[[], bool] | None = None,
) -> str:
    """Write ``main`` plus the tensors of ``extras`` to ``dest``; returns its sha256 (hex)."""
    first = read_header(main)
    others = [read_header(path) for path in extras]
    names = {tensor.name for tensor in first.tensors}
    for other in others:
        if other.alignment != first.alignment:
            raise GgufError("gguf.alignment")
        for tensor in other.tensors:
            if tensor.name in names:
                raise GgufError("gguf.duplicateTensor")
            names.add(tensor.name)

    # Offsets of the added tensors: after the main data, each file's block aligned.
    main_data = first.size - first.data_start
    bases: list[int] = []
    cursor = _align(main_data, first.alignment)
    for other in others:
        bases.append(cursor)
        cursor = _align(cursor + (other.size - other.data_start), first.alignment)

    kvs = [raw for key, raw in first.kvs if not key.startswith("split.")]
    header = bytearray(MAGIC)
    header += struct.pack("<IQQ", first.version, len(first.tensors) + sum(len(o.tensors) for o in others), len(kvs))
    for raw in kvs:
        header += raw
    for tensor in first.tensors:
        header += tensor.info + struct.pack("<Q", tensor.offset)
    for other, base in zip(others, bases, strict=True):
        for tensor in other.tensors:
            header += tensor.info + struct.pack("<Q", base + tensor.offset)
    header += b"\0" * (-len(header) % first.alignment)

    total = len(header) + cursor
    digest = hashlib.sha256()
    written = 0

    def emit(out, data: bytes) -> None:
        nonlocal written
        out.write(data)
        digest.update(data)
        written += len(data)
        if on_progress is not None:
            on_progress(written, total)

    def copy(out, path: Path, start: int, length: int) -> None:
        with open(path, "rb") as source:
            source.seek(start)
            left = length
            while left > 0:
                if should_stop is not None and should_stop():
                    raise MergeCancelled
                chunk = source.read(min(CHUNK_BYTES, left))
                if not chunk:
                    raise GgufError("gguf.truncated")
                emit(out, chunk)
                left -= len(chunk)

    try:
        with open(dest, "wb") as out:
            emit(out, bytes(header))
            copy(out, main, first.data_start, main_data)
            data_pos = main_data
            for other, base, path in zip(others, bases, extras, strict=True):
                emit(out, b"\0" * (base - data_pos))
                length = other.size - other.data_start
                copy(out, path, other.data_start, length)
                data_pos = base + length
            emit(out, b"\0" * (cursor - data_pos))
    except BaseException:
        dest.unlink(missing_ok=True)
        raise
    return digest.hexdigest()
