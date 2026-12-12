"""Read bounded container metadata only. Never deserialize tensors."""
from __future__ import annotations

import json
import re
from typing import BinaryIO


class MetadataLimit(ValueError):
    pass


def require(condition: bool) -> None:
    if not condition:
        raise ValueError("Invalid metadata")


def bounded(value: int, maximum: int) -> int:
    if value > maximum:
        raise MetadataLimit
    return value


def unique_mapping(items):
    result = {}
    for key, value in items:
        require(isinstance(key, str) and key not in result)
        result[key] = value
    return result


def _invalid_constant(_):
    raise ValueError("Invalid JSON constant")


def json_object(raw: bytes) -> dict:
    result = json.loads(raw.decode("utf-8"), object_pairs_hook=unique_mapping, parse_constant=_invalid_constant)
    require(isinstance(result, dict))
    return result


class Reader:
    def __init__(self, stream: BinaryIO, limit: int):
        self.stream = stream
        self.remaining = limit

    def read(self, size: int) -> bytes:
        self.remaining -= bounded(size, self.remaining)
        data = self.stream.read(size)
        require(len(data) == size)
        return data

    def number(self, size: int) -> int:
        return int.from_bytes(self.read(size), "little")

    def string(self, maximum: int) -> str:
        return self.read(bounded(self.number(8), maximum)).decode("utf-8")


_DTYPE_BYTES = {
    "F32": 4, "F64": 8, "F16": 2, "BF16": 2, "I32": 4, "I64": 8, "I16": 2,
    "U8": 1, "I8": 1, "BOOL": 1, "U16": 2, "U32": 4, "U64": 8, "F8_E4M3": 1, "F8_E5M2": 1,
}


def safetensors(reader: Reader, size: int) -> dict:
    length = reader.number(8)
    raw = reader.read(length)
    require(raw.startswith(b"{"))
    tensors = json_object(raw)
    metadata = tensors.pop("__metadata__", {})
    require(isinstance(metadata, dict) and all(isinstance(v, str) for v in metadata.values()))
    bounded(len(tensors), 50_000)
    types = set()
    spans = []
    for tensor in tensors.values():
        require(isinstance(tensor, dict))
        dtype, shape, offsets = (tensor.get(k) for k in ("dtype", "shape", "data_offsets"))
        require(isinstance(dtype, str) and bool(re.fullmatch("[A-Z0-9_]{1,24}", dtype)))
        require(isinstance(shape, list) and all(type(n) is int and n >= 0 for n in shape))
        require(isinstance(offsets, list) and len(offsets) == 2 and all(type(n) is int for n in offsets))
        start, end = offsets
        require(0 <= start <= end <= size - 8 - length)
        width = _DTYPE_BYTES.get(dtype)
        bounded(len(shape), 64)
        if width is not None:
            for dimension in shape:
                require(dimension < 2**64)
                width *= dimension
            require(width == end - start)
        spans.append((start, end))
        types.add(dtype)
        bounded(len(types), 32)
    cursor = 0
    for start, end in sorted(spans):
        require(start == cursor)
        cursor = end
    require(cursor == size - 8 - length)
    fields = {"format": "safetensors", "tensor_count": str(len(tensors))}
    if types:
        fields["dtypes"] = ",".join(sorted(types))
    for key in ("model_type", "architecture", "quantization", "quantization_method"):
        if key in metadata:
            fields[f"__metadata__.{key}"] = metadata[key]
    return fields


# GGUF metadata scalar type codes and their byte widths.
_WIDTH = {0: 1, 1: 1, 2: 2, 3: 2, 4: 4, 5: 4, 6: 4, 7: 1, 10: 8, 11: 8, 12: 8}


def _skip_value(reader: Reader, kind: int) -> None:
    count = 1
    if kind == 9:
        kind = reader.number(4)
        count = bounded(reader.number(8), 262_144)
    if kind == 8:
        for _ in range(count):
            reader.read(reader.number(8))
    else:
        require(kind in _WIDTH)
        reader.read(_WIDTH[kind] * count)


def gguf(reader: Reader, size: int) -> dict:
    require(reader.read(4) == b"GGUF")
    version = reader.number(4)
    require(version in (2, 3))
    count = bounded(reader.number(8), 50_000)
    pairs = bounded(reader.number(8), 4096)
    fields = {"format": "gguf", "format_version": str(version), "tensor_count": str(count)}
    keys = set()
    alignment = 32
    for _ in range(pairs):
        key = reader.string(65535)
        require(bool(key) and key not in keys)
        keys.add(key)
        kind = reader.number(4)
        if key in ("general.architecture", "general.license"):
            require(kind == 8)
            fields[key] = reader.string(256)
        elif key in ("general.file_type", "general.quantization_version", "general.alignment"):
            require(kind == 4)
            value = reader.number(4)
            if key == "general.alignment":
                require(value > 0 and value % 8 == 0)
                alignment = value
            else:
                fields[key] = str(value)
        else:
            _skip_value(reader, kind)
    names, types = set(), set()
    last = 0
    for _ in range(count):
        name = reader.string(64)
        require(bool(name) and name not in names)
        names.add(name)
        dimensions = reader.number(4)
        require(1 <= dimensions <= 4)
        require(all(reader.number(8) > 0 for _ in range(dimensions)))
        types.add(reader.number(4))
        bounded(len(types), 32)
        offset = reader.number(8)
        require(offset % alignment == 0)
        last = max(last, offset)
    if types:
        position = reader.stream.tell()
        require(position + (-position % alignment) + last < size)
        fields["ggml_type_ids"] = ",".join(map(str, sorted(types)))
    return fields
