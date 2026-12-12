from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Iterator

from ai_bom_generator.domain.reference import DeclaredReference
from ai_bom_generator.domain.source_location import SourceLocation
from ai_bom_generator.domain.warning import Warning
from ai_bom_generator.security import PathPolicy, open_binary_nofollow

_GIT_SHA_RE = re.compile(r"^[0-9a-fA-F]{40}$")
_MAX_GIT_METADATA_BYTES = 1024 * 1024


def collect_git(policy: PathPolicy, warnings: list[Warning]) -> list[DeclaredReference]:
    git_path = policy.root / ".git"
    if git_path.is_symlink():
        warnings.append(
            Warning(
                code="SKIPPED_GIT_SYMLINK",
                severity="warning",
                object_kind="git",
                object_id=".git",
                message="Git metadata symlink was skipped.",
                source=SourceLocation(path=".git", collector="git"),
                remediation="Use a target project with an in-root .git directory.",
            )
        )
        return []
    if not git_path.exists():
        return []
    if git_path.is_file():
        warnings.append(
            Warning(
                code="UNSUPPORTED_GIT_METADATA_FILE",
                severity="warning",
                object_kind="git",
                object_id=".git",
                message="Git metadata file was skipped because MVP only reads in-root .git directories.",
                source=SourceLocation(path=".git", collector="git"),
                remediation="Run against a checkout with an in-root .git directory or omit Git evidence.",
            )
        )
        return []
    if not git_path.is_dir():
        return []

    git_head = git_path / "HEAD"
    try:
        text = _read_git_text_file(git_head).strip()
    except OSError as exc:
        warnings.append(
            Warning(
                code="GIT_HEAD_UNREADABLE",
                severity="warning",
                object_kind="git",
                object_id="HEAD",
                message=f"Git HEAD could not be read: {exc}",
                source=SourceLocation(path=".git/HEAD", collector="git"),
                remediation="Check the local Git metadata or omit Git evidence.",
            )
        )
        return []

    values = {"head": text}
    if _GIT_SHA_RE.fullmatch(text):
        values["commit"] = text.lower()
    elif text.startswith("ref: "):
        ref_name = text.removeprefix("ref: ").strip()
        values["ref"] = ref_name
        commit = _resolve_git_ref(git_path, ref_name)
        if commit:
            values["commit"] = commit
        else:
            warnings.append(
                Warning(
                    code="GIT_REF_UNRESOLVED",
                    severity="warning",
                    object_kind="git",
                    object_id=ref_name,
                    message=f"Git ref could not be resolved to a commit: {ref_name}",
                    source=SourceLocation(path=".git/HEAD", collector="git"),
                    remediation="Ensure the referenced Git ref exists as a loose or packed ref.",
                )
            )
    else:
        warnings.append(
            Warning(
                code="GIT_HEAD_UNSUPPORTED",
                severity="warning",
                object_kind="git",
                object_id="HEAD",
                message="Git HEAD did not contain a detached commit or symbolic ref.",
                source=SourceLocation(path=".git/HEAD", collector="git"),
                remediation="Use a standard Git HEAD format.",
            )
        )

    return [
        DeclaredReference(
            kind="git",
            object_id="HEAD",
            values=tuple(sorted(values.items())),
            source=SourceLocation(path=".git/HEAD", collector="git"),
        )
    ]


def _resolve_git_ref(git_dir: Path, ref_name: str) -> str | None:
    if ref_name.startswith("/") or "\\" in ref_name:
        return None

    loose_ref = git_dir / ref_name
    try:
        loose_ref.resolve(strict=False).relative_to(git_dir.resolve(strict=True))
    except (OSError, ValueError):
        return None
    if loose_ref.exists() and not loose_ref.is_symlink() and loose_ref.is_file():
        try:
            text = _read_git_text_file(loose_ref).strip()
        except OSError:
            return None
        if _GIT_SHA_RE.fullmatch(text):
            return text.lower()

    packed_refs = git_dir / "packed-refs"
    if packed_refs.exists() and not packed_refs.is_symlink() and packed_refs.is_file():
        try:
            for line in _iter_git_text_lines(packed_refs):
                if not line or line.startswith("#") or line.startswith("^"):
                    continue
                commit, _, packed_ref = line.partition(" ")
                if packed_ref == ref_name and _GIT_SHA_RE.fullmatch(commit):
                    return commit.lower()
        except OSError:
            return None
    return None


def _read_git_text_file(path: Path) -> str:
    with open_binary_nofollow(path) as handle:
        if os.fstat(handle.fileno()).st_size > _MAX_GIT_METADATA_BYTES:
            raise OSError("Git metadata file exceeds the 1 MiB read limit")
        return handle.read(_MAX_GIT_METADATA_BYTES + 1).decode("utf-8")


def _iter_git_text_lines(path: Path) -> Iterator[str]:
    text = _read_git_text_file(path)
    for line in text.splitlines():
        yield line
