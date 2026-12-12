from __future__ import annotations

from dataclasses import dataclass
import hashlib
from pathlib import Path

from ai_bom_generator.errors import CollectorError
from ai_bom_generator.security.file_io import StableFileStat, open_binary_nofollow, snapshot_stat as _snapshot_stat


@dataclass(frozen=True)
class FileHashSnapshot:
    size: int
    digest: str
    digest_algorithm: str = "sha256"
    identity: StableFileStat | None = None


def sha256_file(path: Path, chunk_size: int = 1024 * 1024) -> str:
    return sha256_file_snapshot(path, chunk_size).digest


def sha256_file_snapshot(path: Path, chunk_size: int = 1024 * 1024) -> FileHashSnapshot:
    if chunk_size <= 0:
        raise CollectorError("chunk_size must be positive for SHA-256 hashing.", "hash")

    digest = hashlib.sha256()
    try:
        with open_binary_nofollow(path) as handle:
            before = _snapshot_stat(handle.fileno())
            buffer = memoryview(bytearray(chunk_size))
            while count := handle.readinto(buffer):
                digest.update(buffer[:count])
            after = _snapshot_stat(handle.fileno())
    except OSError as exc:
        raise CollectorError(f"Failed to hash artifact {path}: {exc}", "hash") from exc
    if before != after:
        raise CollectorError(
            f"Artifact changed while hashing and cannot be represented as a stable snapshot: {path}",
            "hash",
        )
    return FileHashSnapshot(size=after.size, digest=digest.hexdigest(), identity=after)
