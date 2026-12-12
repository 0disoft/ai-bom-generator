"""Standard-library-only output checks shared with the composite Action."""
from __future__ import annotations

from hashlib import sha256
import json
from pathlib import Path
import re

from ai_bom_generator.security.file_io import open_binary_nofollow, snapshot_stat

MAX_REPORT = 64 * 1024**2
MAX_MANIFEST = 256 * 1024
POLICIES = ("any", "artifact", "dependency", "dependency-removal", "metadata", "reference", "evidence-loss")
DETAIL_POLICIES = ("moved", "content-changed", "origin-changed", "relationship-changed",
                   "evidence-lost", "conflict-introduced", "updated")


class ReviewError(ValueError):
    def __init__(self, code: str, role: str = "input"):
        super().__init__(code)
        self.code = code
        self.role = role


def require(ok, code="INVALID_BOM", role="bom"):
    if not ok:
        raise ReviewError(code, role)


def _unique(items):
    obj = {}
    for key, value in items:
        if key in obj:
            raise ValueError
        obj[key] = value
    return obj


def _invalid_number(_):
    raise ValueError


def decode(raw: bytes | str, role="bom"):
    try:
        text = raw.decode("utf-8") if isinstance(raw, bytes) else raw
        return json.loads(text, object_pairs_hook=_unique, parse_constant=_invalid_number)
    except (ValueError, TypeError, RecursionError) as exc:
        raise ReviewError("INVALID_JSON", role) from exc


def read_json(path: Path, role="bom", entry=None):
    """Check and parse exactly the same bytes, even if a pathname is replaced."""
    data = decode(_read_text(path, role, entry), role)
    require(isinstance(data, dict), "INVALID_JSON", role)
    return data


def read_manifest_with_digest(path: Path):
    text = _read_text(path, "manifest", None)
    data = decode(text, "manifest")
    require(isinstance(data, dict), "INVALID_JSON", "manifest")
    return data, sha256(text.encode("utf-8")).hexdigest()


def _read_text(path: Path, role, entry) -> str:
    # Release the verified byte buffer before building the JSON object tree.
    limit = MAX_MANIFEST if role == "manifest" else MAX_REPORT
    try:
        require(not path.is_symlink(), "UNSAFE_PATH", role)
        with open_binary_nofollow(path) as handle:
            before = snapshot_stat(handle.fileno())
            if entry is not None:
                require(before.size == entry["size_bytes"], "SIZE_MISMATCH", role)
            require(before.size <= limit, "SIZE_LIMIT", role)
            raw = handle.read(before.size)
            require(len(raw) == before.size and before == snapshot_stat(handle.fileno()), "FILE_CHANGED", role)
    except FileNotFoundError as exc:
        raise ReviewError("MISSING_FILE", role) from exc
    except OSError as exc:
        raise ReviewError("UNREADABLE_FILE", role) from exc
    if entry is not None:
        require(sha256(raw).hexdigest() == entry["sha256"], "HASH_MISMATCH", role)
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ReviewError("INVALID_JSON", role) from exc


def manifest_entries(data: dict) -> dict[str, dict]:
    version = data.get("schema_version")
    multi = version == "ai-bom-output-manifest/v2"
    valid = (multi or version == "ai-bom-output-manifest/v1") and data.get("status") == "committed"
    require(valid and re.fullmatch("[0-9a-f]{32}", str(data.get("generation_id"))), "INVALID_MANIFEST", "manifest")
    files = data.get("files")
    if not isinstance(files, list) or not 2 <= len(files) <= 5:
        raise ReviewError("INVALID_ROLES", "manifest")
    entries = {}
    for item in files:
        require(isinstance(item, dict), "INVALID_MANIFEST", "manifest")
        key = item.get("role")
        require(key in ("bom", "summary", "warning_report"), "INVALID_ROLES", "manifest")
        if multi and key == "bom":
            key = "bom:" + str(item.get("format", ""))
        require(key not in entries, "INVALID_ROLES", "manifest")
        require(isinstance(item.get("path"), str) and type(item.get("size_bytes")) is int
                and re.fullmatch("[0-9a-f]{64}", str(item.get("sha256"))), "INVALID_MANIFEST", "manifest")
        entries[key] = item
    required = {"warning_report", "summary"} if multi else {"warning_report", "bom"}
    require(required <= entries.keys() and (len(entries) >= 4 if multi else len(entries) <= 3),
            "INVALID_ROLES", "manifest")
    return entries
