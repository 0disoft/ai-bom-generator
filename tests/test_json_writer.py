from __future__ import annotations

import errno
from hashlib import sha256
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from ai_bom_generator.reporting import json_writer
from ai_bom_generator.reporting.json_writer import (
    OutputSetLockedError,
    write_json_output_set,
)


class JsonWriterTests(unittest.TestCase):
    def test_output_set_lock_rejects_overlapping_commit(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            work = Path(temp)
            output = work / "bom.json"
            manifest = work / "manifest.json"

            with json_writer._output_set_lock([output, manifest]):
                with self.assertRaises(OutputSetLockedError):
                    write_json_output_set([("bom", output, {"run": "B"})], manifest)

            self.assertFalse(output.exists())
            self.assertFalse(manifest.exists())

    def test_shared_output_path_is_locked_across_different_manifests(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            work = Path(temp)
            output = work / "bom.json"
            first_manifest = work / "manifest-a.json"
            second_manifest = work / "manifest-b.json"

            with json_writer._output_set_lock([output, first_manifest]):
                with self.assertRaisesRegex(OutputSetLockedError, "bom.json"):
                    write_json_output_set([("bom", output, {"run": "B"})], second_manifest)

            self.assertFalse(output.exists())
            self.assertFalse(first_manifest.exists())
            self.assertFalse(second_manifest.exists())

    def test_interrupt_after_rename_restores_set_before_propagating(self) -> None:
        for phase in ("backup", "publish", "new-file", "manifest"):
            with self.subTest(phase=phase), tempfile.TemporaryDirectory() as temp:
                root = Path(temp)
                bom, extra, manifest = (root / name for name in ("bom", "extra", "manifest"))
                write_json_output_set([("bom", bom, 1)], manifest)
                previous = {path: path.read_bytes() for path in (bom, manifest)}
                replace = json_writer.os.replace
                interrupted = False

                def interrupt(src: Path, dst: Path) -> None:
                    nonlocal interrupted
                    replace(src, dst)
                    targets = {"publish": bom, "new-file": extra, "manifest": manifest}
                    if not interrupted and (src == bom if phase == "backup" else dst == targets[phase]):
                        interrupted = True
                        raise KeyboardInterrupt

                with patch.object(json_writer.os, "replace", side_effect=interrupt):
                    with self.assertRaises(KeyboardInterrupt):
                        write_json_output_set([("bom", bom, 2), ("summary", extra, 2)], manifest)
                self.assertFalse(extra.exists())
                self.assertEqual(previous, {path: path.read_bytes() for path in previous})
                self.assertEqual(list(root.glob(".*.tmp")), [])

    def test_failed_restore_retains_backup_and_withholds_manifest(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            bom, warnings, manifest = (root / name for name in ("bom", "warnings", "manifest"))
            write_json_output_set([("bom", bom, 1), ("warning_report", warnings, 1)], manifest)
            original = bom.read_bytes()
            old_manifest = manifest.read_bytes()
            replace = json_writer.os.replace
            publishing_failed = False

            def fail_twice(src: Path, dst: Path) -> None:
                nonlocal publishing_failed
                if dst == warnings and not publishing_failed:
                    publishing_failed = True
                    raise OSError("publish blocked")
                if publishing_failed and dst == bom:
                    raise OSError("restore blocked")
                replace(src, dst)

            with patch.object(json_writer.os, "replace", side_effect=fail_twice):
                with self.assertRaisesRegex(OSError, "publish blocked.*restore blocked") as caught:
                    write_json_output_set([("bom", bom, 2), ("warning_report", warnings, 2)], manifest)
            self.assertFalse(manifest.exists())
            self.assertEqual(json.loads(warnings.read_bytes()), 1)
            for name, expected in (("bom", original), ("manifest", old_manifest)):
                backup, = root.glob(f".{name}.*.tmp")
                self.assertEqual(backup.read_bytes(), expected)
                self.assertIn(str(backup), str(caught.exception))

    def test_interrupt_after_manifest_rename_with_failed_data_restore(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            bom, warnings, manifest = (root / name for name in ("bom", "warnings", "manifest"))
            write_json_output_set([("bom", bom, 1), ("warning_report", warnings, 1)], manifest)
            old = {path: path.read_bytes() for path in (bom, manifest)}
            replace = json_writer.os.replace
            interrupted = False

            def interrupt_then_fail(src: Path, dst: Path) -> None:
                nonlocal interrupted
                if interrupted and dst == bom:
                    self.assertFalse(manifest.exists())
                    raise OSError("restore blocked")
                replace(src, dst)
                if dst == manifest:
                    interrupted = True
                    raise KeyboardInterrupt

            with patch.object(json_writer.os, "replace", side_effect=interrupt_then_fail):
                with self.assertRaises(KeyboardInterrupt) as caught:
                    write_json_output_set([("bom", bom, 2), ("warning_report", warnings, 2)], manifest)
            self.assertFalse(manifest.exists())
            self.assertEqual(json.loads(warnings.read_bytes()), 1)
            for path, content in old.items():
                backup, = root.glob(f".{path.name}.*.tmp")
                self.assertEqual(backup.read_bytes(), content)
                self.assertIn(str(backup), " ".join(caught.exception.__notes__))

    def test_failed_manifest_withdrawal_keeps_new_set_and_previous_backups(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            bom, warnings, manifest = (root / name for name in ("bom", "warnings", "manifest"))
            write_json_output_set([("bom", bom, 1), ("warning_report", warnings, 1)], manifest)
            previous = {path: path.read_bytes() for path in (bom, warnings, manifest)}
            replace, unlink = json_writer.os.replace, Path.unlink

            def interrupt_after_publish(src: Path, dst: Path) -> None:
                replace(src, dst)
                if dst == manifest:
                    raise KeyboardInterrupt

            def refuse_withdrawal(path: Path, missing_ok: bool = False) -> None:
                if path == manifest:
                    raise PermissionError("withdrawal denied")
                unlink(path, missing_ok=missing_ok)

            with patch.object(json_writer.os, "replace", interrupt_after_publish), patch.object(
                Path, "unlink", refuse_withdrawal
            ):
                with self.assertRaises(KeyboardInterrupt) as caught:
                    write_json_output_set([("bom", bom, 2), ("warning_report", warnings, 2)], manifest)

            details = " ".join(caught.exception.__notes__)
            self.assertIn("withdrawal denied", details)
            current = json.loads(manifest.read_bytes())
            self.assertEqual(current["status"], "committed")
            self.assertNotEqual(current["generation_id"], json.loads(previous[manifest])["generation_id"])
            self.assertEqual(len(current["files"]), 2)
            entries = {entry["role"]: entry for entry in current["files"]}
            for role, path in (("bom", bom), ("warning_report", warnings)):
                data = path.read_bytes()
                self.assertEqual(json.loads(data), 2)
                self.assertEqual(entries[role]["path"], path.as_posix())
                self.assertEqual(entries[role]["size_bytes"], len(data))
                self.assertEqual(entries[role]["sha256"], sha256(data).hexdigest())
            for path, content in previous.items():
                backup, = root.glob(f".{path.name}.*.tmp")
                self.assertEqual(backup.read_bytes(), content)
                self.assertIn(str(backup), details)

    def test_unlock_error_preserves_rollback_diagnostics_and_interrupts(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            output = Path(temp) / "bom.json"
            failure = OSError("Rollback incomplete: backup at old.tmp")
            with patch.object(json_writer, "_unlock_file", side_effect=OSError("unlock failed")):
                with self.assertRaisesRegex(OSError, "Rollback incomplete.*old.tmp.*unlock failed") as caught:
                    with json_writer._output_set_lock([output]):
                        raise failure
                self.assertIs(caught.exception.__cause__, failure)
                with self.assertRaises(KeyboardInterrupt) as interrupted:
                    with json_writer._output_set_lock([output]):
                        raise KeyboardInterrupt
                self.assertIn("unlock failed", " ".join(interrupted.exception.__notes__))
                with self.assertRaisesRegex(OSError, "unlock failed"):
                    with json_writer._output_set_lock([output]):
                        pass

    def test_lock_resource_error_is_not_reported_as_concurrent_writer(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            bom, manifest = root / "bom.json", root / "manifest.json"
            write_json_output_set([("bom", bom, 1)], manifest)
            old = {path: path.read_bytes() for path in (bom, manifest)}
            failure = OSError(errno.ENOLCK, "no locks available")
            with patch.object(json_writer, "_lock_file", side_effect=failure):
                with self.assertRaisesRegex(OutputSetLockedError, "bom.json.*no locks available") as caught:
                    write_json_output_set([("bom", bom, 2)], manifest)
            self.assertIs(caught.exception.__cause__, failure)
            self.assertNotIn("already being committed", str(caught.exception))
            self.assertEqual(old, {path: path.read_bytes() for path in old})
            self.assertEqual([], list(root.glob(".*.tmp")))

    def test_manifest_build_failure_leaves_no_stage_files(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            bom, manifest = root / "bom.json", root / "manifest.json"
            write_json_output_set([("bom", bom, 1)], manifest)
            old = {path: path.read_bytes() for path in (bom, manifest)}
            with patch.object(json_writer, "_build_output_manifest", side_effect=ValueError("invalid manifest")):
                with self.assertRaisesRegex(ValueError, "invalid manifest"):
                    write_json_output_set([("bom", bom, 2)], manifest)
            self.assertEqual(old, {path: path.read_bytes() for path in old})
            self.assertEqual([], list(root.glob(".*.tmp")))

    def test_replace_failure_restores_previous_committed_set(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            work = Path(temp)
            output = work / "bom.json"
            warning_report = work / "warnings.json"
            manifest = work / "manifest.json"
            write_json_output_set(
                [
                    ("bom", output, {"run": "old"}),
                    ("warning_report", warning_report, {"run": "old"}),
                ],
                manifest,
            )
            old_manifest = json.loads(manifest.read_text(encoding="utf-8"))
            real_replace = json_writer.os.replace
            failed = False

            def fail_new_warning_once(source: Path | str, destination: Path | str) -> None:
                nonlocal failed
                destination_path = Path(destination)
                source_path = Path(source)
                if not failed and destination_path == warning_report and source_path.name.startswith(".warnings.json."):
                    failed = True
                    raise OSError("blocked replacement")
                real_replace(source, destination)

            with patch.object(json_writer.os, "replace", side_effect=fail_new_warning_once):
                with self.assertRaisesRegex(OSError, "blocked replacement"):
                    write_json_output_set(
                        [
                            ("bom", output, {"run": "new"}),
                            ("warning_report", warning_report, {"run": "new"}),
                        ],
                        manifest,
                    )

            self.assertEqual(json.loads(output.read_text(encoding="utf-8")), {"run": "old"})
            self.assertEqual(json.loads(warning_report.read_text(encoding="utf-8")), {"run": "old"})
            self.assertEqual(json.loads(manifest.read_text(encoding="utf-8")), old_manifest)
            self.assertEqual([], list(work.glob(".*.tmp")))


if __name__ == "__main__":
    unittest.main()
