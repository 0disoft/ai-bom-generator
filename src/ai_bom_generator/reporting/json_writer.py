from __future__ import annotations

from contextlib import ExitStack, contextmanager
import errno
import hashlib
import json
import os
from pathlib import Path
import tempfile
from typing import Any, Iterable, TextIO
import uuid


JsonFilePayload = tuple[Path, Any]
JsonOutputPayload = tuple[str, Path, Any]


class OutputSetLockedError(RuntimeError):
    pass


def write_json_file(path: Path, payload: Any, *, compact: bool = False) -> None:
    write_json_files_atomically([(path, payload)], compact=compact)


def write_json_files_atomically(items: Iterable[JsonFilePayload], *, compact: bool = False) -> None:
    staged: list[tuple[Path, Path]] = []
    replaced: list[Path] = []
    try:
        for path, payload in items:
            path.parent.mkdir(parents=True, exist_ok=True)
            temp_path = _create_temp_path(path)
            staged.append((temp_path, path))
            _write_temp_json_file(temp_path, payload, compact=compact)
        for temp_path, path in staged:
            os.replace(temp_path, path)
            replaced.append(path)
    except Exception:
        for path in replaced:
            try:
                path.unlink(missing_ok=True)
            except OSError:
                pass
        raise
    finally:
        for temp_path, _ in staged:
            try:
                temp_path.unlink(missing_ok=True)
            except OSError:
                pass


def write_json_output_set(items: Iterable[JsonOutputPayload], manifest_path: Path, *, manifest_builder=None) -> None:
    staged: list[tuple[str, Path, Path]] = []
    records: list[tuple[str, Path, str, int]] = []
    try:
        for role, path, payload in items:
            path.parent.mkdir(parents=True, exist_ok=True)
            temp_path = _create_temp_path(path)
            staged.append((role, temp_path, path))
            digest, size = _write_temp_json_file(temp_path, payload)
            records.append((role, path, digest, size))

        manifest_path.parent.mkdir(parents=True, exist_ok=True)
        manifest_payload = (manifest_builder or _build_output_manifest)(records)
        manifest_temp_path = _create_temp_path(manifest_path)
        staged.append(("manifest", manifest_temp_path, manifest_path))
        _write_temp_json_file(manifest_temp_path, manifest_payload)

        with _output_set_lock([path for _, _, path in staged]):
            _commit_staged_output_set(staged)
    finally:
        for _, temp_path, _ in staged:
            try:
                temp_path.unlink(missing_ok=True)
            except OSError:
                pass


def _commit_staged_output_set(staged: list[tuple[str, Path, Path]]) -> None:
    backups: list[tuple[Path, Path]] = []
    publishing = False
    try:
        # The manifest is staged last. Withdraw it first and restore it last.
        for _, _, path in reversed(staged):
            if not path.exists():
                continue
            backup_path = _create_temp_path(path)
            backup_path.unlink()
            # Register first. An interrupt may arrive after the OS rename
            # but before the next Python instruction.
            backups.append((backup_path, path))
            os.replace(path, backup_path)

        publishing = True
        for _, temp_path, path in staged:
            os.replace(temp_path, path)
    except BaseException as failure:
        errors = []
        _, marker_temp, marker = staged[-1]
        if publishing and not marker_temp.exists():
            # The final rename took effect. Never roll data back under a live commit marker.
            try:
                marker.unlink(missing_ok=True)
            except OSError as exc:
                retained = ", ".join(str(backup) for backup, _ in backups)
                detail = f"Rollback stopped: cannot withdraw {marker}: {exc}. Backups: {retained}"
                if isinstance(failure, Exception):
                    raise OSError(f"{failure}. {detail}") from failure
                failure.add_note(detail)
                raise failure from exc
        original_paths = {path for _, path in backups}
        for _, temp_path, path in staged[:-1]:
            if not publishing or path in original_paths or temp_path.exists():
                continue  # Existing destinations are restored from backups below.
            try:
                path.unlink(missing_ok=True)
            except OSError as exc:
                errors.append(f"cannot remove {path}: {exc}")
        for backup_path, path in reversed(backups):
            if not publishing and not backup_path.exists() and path.exists():
                continue  # The original was never moved.
            if path == staged[-1][2] and errors:
                errors.append(f"manifest retained at {backup_path}")
                continue
            try:
                os.replace(backup_path, path)
            except OSError as exc:
                errors.append(f"cannot restore {path} from {backup_path}: {exc}")
        if errors:
            detail = "Rollback incomplete: " + "; ".join(errors)
            if isinstance(failure, Exception):
                raise OSError(f"{failure}. {detail}") from failure
            failure.add_note(detail)
        raise
    else:
        for backup_path, _ in backups:
            try:
                backup_path.unlink(missing_ok=True)
            except OSError:
                pass


@contextmanager
def _output_set_lock(output_paths: Iterable[Path]):
    unique_paths: dict[str, Path] = {}
    for path in output_paths:
        resolved = path.resolve(strict=False)
        unique_paths[os.path.normcase(os.fspath(resolved))] = resolved
    paths = sorted(unique_paths.values(), key=lambda path: os.path.normcase(os.fspath(path)))
    with ExitStack() as stack:
        for path in paths:
            stack.enter_context(_output_path_lock(path))
        yield


@contextmanager
def _output_path_lock(output_path: Path):
    lock_path = output_path.with_name(f".{output_path.name}.ai-bom.lock")
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    if lock_path.is_symlink():
        raise OutputSetLockedError(f"Output lock path must not be a symlink: {lock_path}")
    with lock_path.open("a+b") as handle:
        handle.seek(0, os.SEEK_END)
        if handle.tell() == 0:
            handle.write(b"\0")
            handle.flush()
        handle.seek(0)
        try:
            _lock_file(handle)
        except OSError as exc:
            if exc.errno in (errno.EAGAIN, errno.EWOULDBLOCK) or (os.name == "nt" and exc.errno == errno.EACCES):
                raise OutputSetLockedError(f"Output path is already being committed: {output_path}") from exc
            raise OutputSetLockedError(f"Cannot acquire output lock for {output_path}: {exc}") from exc
        try:
            yield
        except BaseException as failure:
            try:
                _unlock_file(handle)
            except OSError as exc:
                detail = f"Cannot release output lock {lock_path}: {exc}"
                if isinstance(failure, Exception):
                    raise OSError(f"{failure}. {detail}") from failure
                failure.add_note(detail)
            raise
        else:
            _unlock_file(handle)


def _lock_file(handle: Any) -> None:
    if os.name == "nt":
        import msvcrt

        msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        return
    import fcntl

    fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)


def _unlock_file(handle: Any) -> None:
    handle.seek(0)
    if os.name == "nt":
        import msvcrt

        msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
        return
    import fcntl

    fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


def write_json_stream(stream: TextIO, payload: Any) -> None:
    stream.write(_stable_json(payload))
    stream.write("\n")


def _stable_json(payload: Any) -> str:
    return json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True)


def _build_output_manifest(records: list[tuple[str, Path, str, int]]) -> dict[str, object]:
    return {
        "schema_version": (
            "ai-bom-output-manifest/v2" if any(role.startswith("bom:") for role, _, _, _ in records)
            else "ai-bom-output-manifest/v1"
        ),
        "generation_id": uuid.uuid4().hex,
        "status": "committed",
        "files": [
            {
                "role": "bom" if role.startswith("bom:") else role,
                **({"format": role.removeprefix("bom:")} if role.startswith("bom:") else {}),
                "path": final_path.as_posix(),
                "sha256": digest,
                "size_bytes": size,
            }
            for role, final_path, digest, size in records
        ],
    }


def _create_temp_path(path: Path) -> Path:
    handle, name = tempfile.mkstemp(
        prefix=f".{path.name}.",
        suffix=".tmp",
        dir=path.parent,
        text=True,
    )
    os.close(handle)
    return Path(name)


def json_size(payload: Any) -> int:
    encoder = json.JSONEncoder(ensure_ascii=False, indent=2, sort_keys=True)
    return sum(len(block) for block in _json_blocks(encoder.iterencode(payload)))


def _write_temp_json_file(path: Path, payload: Any, *, compact: bool = False) -> tuple[str, int]:
    encoder = json.JSONEncoder(ensure_ascii=False, indent=None if compact else 2, sort_keys=True,
                               separators=(",", ":") if compact else None)
    digest = hashlib.sha256()
    size = 0
    with path.open("wb") as handle:
        for block in _json_blocks(encoder.iterencode(payload)):
            handle.write(block)
            digest.update(block)
            size += len(block)
        handle.flush()
        os.fsync(handle.fileno())
    return digest.hexdigest(), size


def _json_blocks(parts: Iterable[str]) -> Iterable[bytes]:
    pending = []
    length = 0
    for part in parts:
        pending.append(part)
        length += len(part)
        if length >= 64 * 1024:
            yield "".join(pending).encode("utf-8")
            pending.clear()
            length = 0
    pending.append("\n")
    yield "".join(pending).encode("utf-8")
