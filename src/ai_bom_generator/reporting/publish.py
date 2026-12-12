"""Publish fresh local reports without overwriting existing files."""
import os
from pathlib import Path
import tempfile

from ai_bom_generator.review.io import MAX_REPORT, ReviewError, require


def publish_files(files, protected):
    staged, committed = [], []
    roots = [p.resolve() for p in protected if p]
    try:
        for path, text in files:
            require(not path.is_symlink() and not path.exists() and
                    not any(path.resolve().is_relative_to(p) for p in roots), "INVALID_REPORT_OUTPUT", "output")
            raw = text.encode("utf-8")
            require(len(raw) <= MAX_REPORT, "SIZE_LIMIT", "output")
            path.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
                staged.append((Path(stream.name), path))
                stream.write(raw)
                stream.flush()
                os.fsync(stream.fileno())
        for temp, path in staged:
            os.link(temp, path)
            committed.append((temp, path))
    except BaseException as error:
        for temp, path in committed:
            if path.exists() and path.samefile(temp):
                path.unlink()
        if isinstance(error, (OSError, RuntimeError)):
            raise ReviewError("REPORT_WRITE_FAILED", "output") from error
        raise
    finally:
        for temp, _ in staged:
            temp.unlink(missing_ok=True)
