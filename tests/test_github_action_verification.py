from __future__ import annotations

from pathlib import Path
import os
import sys
import tempfile
import unittest
from unittest.mock import patch


SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))

from verify_github_action import (  # noqa: E402
    _require_exact_action_pin,
    _verify_external_action_pins,
)
import github_action_entrypoint  # noqa: E402

from ai_bom_generator.reporting.json_writer import write_json_output_set  # noqa: E402


class GitHubActionVerificationTests(unittest.TestCase):
    def test_repository_external_actions_are_sha_pinned(self) -> None:
        _verify_external_action_pins()

    def test_clarissimi_cannot_use_the_moving_v0_channel(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            workflows = root / ".github" / "workflows"
            workflows.mkdir(parents=True)
            (workflows / "clarissimi.yml").write_text("uses: 0disoft/clarissimi@v0\n", encoding="utf-8")
            with (
                patch("verify_github_action.ROOT", root),
                patch("verify_github_action.WORKFLOWS", workflows),
                self.assertRaisesRegex(AssertionError, "clarissimi.yml"),
            ):
                _verify_external_action_pins()

    def test_nonzero_exit_does_not_publish_verified_stale_summary_state(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            work = Path(temp)
            output = work / "bom.json"
            warning_report = work / "warnings.json"
            summary = work / "summary.json"
            manifest = work / "manifest.json"
            error_report = work / "error.json"
            github_output = work / "github-output.txt"
            write_json_output_set(
                [
                    ("bom", output, {"old_run": True}),
                    ("warning_report", warning_report, {"warning_count": 0}),
                    (
                        "summary",
                        summary,
                        {
                            "status": "success",
                            "warning_count": 0,
                            "completeness_status": "complete",
                            "format": "cyclonedx-json-1.7",
                        },
                    ),
                ],
                manifest,
            )
            previous = os.environ.get("GITHUB_OUTPUT")
            os.environ["GITHUB_OUTPUT"] = str(github_output)
            try:
                github_action_entrypoint._write_outputs(
                    output,
                    warning_report,
                    summary,
                    manifest,
                    error_report,
                    exit_code=40,
                )
            finally:
                if previous is None:
                    os.environ.pop("GITHUB_OUTPUT", None)
                else:
                    os.environ["GITHUB_OUTPUT"] = previous

            text = github_output.read_text(encoding="utf-8")
            self.assertIn("\n40\n", text)
            self.assertNotIn("status<<", text)
            self.assertNotIn("warning-count<<", text)
            self.assertNotIn("completeness-status<<", text)
            self.assertNotIn("format<<", text)

    def test_relative_output_path_is_resolved_against_workspace(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            workspace = Path(temp).resolve()
            previous = os.environ.get("INPUT_OUTPUT")
            os.environ["INPUT_OUTPUT"] = "artifacts/bom.json"
            try:
                resolved = github_action_entrypoint._input_path(
                    "INPUT_OUTPUT",
                    workspace / "fallback.json",
                    workspace,
                )
            finally:
                if previous is None:
                    os.environ.pop("INPUT_OUTPUT", None)
                else:
                    os.environ["INPUT_OUTPUT"] = previous

            self.assertEqual(resolved, workspace / "artifacts" / "bom.json")

    def test_preflight_rejects_all_unsafe_roles_before_cleanup_or_creation(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            work = Path(temp)
            project = work / "model"
            project.mkdir()
            protected = project / "input"
            protected.write_bytes(b"model evidence")
            previous = work / "previous"
            previous.write_bytes(b"previous output")
            env = {
                "GITHUB_WORKSPACE": str(work),
                "RUNNER_TEMP": str(work / "temp"),
                "INPUT_MODEL_DIRECTORY": "model",
                "INPUT_OUTPUT": "previous",
                "INPUT_WARNING_REPORT": "new/warnings",
            }
            cases = [
                {role: "model/input"} for role in (
                    "INPUT_OUTPUT", "INPUT_WARNING_REPORT", "INPUT_SUMMARY",
                    "INPUT_MANIFEST", "INPUT_ERROR_REPORT",
                )
            ]
            cases.extend([
                {"INPUT_MANIFEST": "new/warnings"},
                {"INPUT_ERROR_REPORT": "new"},
                {"INPUT_SUMMARY": "model/new/summary"},
                {"INPUT_MODEL_DIRECTORY": "missing"},
            ])
            for case in cases:
                with self.subTest(case=case):
                    self._assert_preflight_failure(env | case)
                    self.assertEqual(protected.read_bytes(), b"model evidence")
                    self.assertEqual(previous.read_bytes(), b"previous output")
                    for path in (work / "new", work / "temp", project / "new"):
                        self.assertFalse(path.exists())

    def test_preflight_checks_leaf_symlinks_and_resolved_parents(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            work = Path(temp)
            project = work / "model"
            project.mkdir()
            previous = work / "previous"
            previous.write_bytes(b"previous output")
            try:
                (work / "leaf").symlink_to(previous)
                (work / "alias").symlink_to(project, target_is_directory=True)
            except OSError as exc:
                self.skipTest(f"symlink creation is unavailable: {exc}")
            for candidate in ("leaf", "alias/new/report"):
                self._assert_preflight_failure({
                    "GITHUB_WORKSPACE": str(work),
                    "INPUT_MODEL_DIRECTORY": "model",
                    "INPUT_OUTPUT": candidate,
                })
                self.assertEqual(previous.read_bytes(), b"previous output")
                self.assertTrue((work / "leaf").is_symlink())
                self.assertFalse((project / "new").exists())

    def _assert_preflight_failure(self, env: dict[str, str]) -> None:
        with (
            patch.dict(os.environ, env, clear=True),
            patch.object(github_action_entrypoint.subprocess, "run") as run,
            patch.object(github_action_entrypoint, "_write_basic_outputs") as outputs,
            patch.object(github_action_entrypoint, "_remove_stale_action_outputs") as cleanup,
        ):
            self.assertEqual(github_action_entrypoint.main(), 20)
            outputs.assert_called_once_with(exit_code=20)
            cleanup.assert_not_called()
            run.assert_not_called()

    def test_baseline_is_protected_before_cleanup(self):
        with tempfile.TemporaryDirectory() as temp:
            work = Path(temp)
            (work / "model").mkdir()
            baseline = work / "previous.json"
            baseline.write_bytes(b"original")
            env = {"GITHUB_WORKSPACE": temp, "INPUT_MODEL_DIRECTORY": "model"}
            self._assert_preflight_failure({**env, "INPUT_BASELINE": baseline.name, "INPUT_OUTPUT": baseline.name})
            self._assert_preflight_failure({**env, "INPUT_FAIL_ON_CHANGE": "artifact"})
            self._assert_preflight_failure({**env, "INPUT_BASELINE": baseline.name, "INPUT_FAIL_ON_CHANGE": "typo"})
            self.assertEqual(baseline.read_bytes(), b"original")

    def test_stale_output_cleanup_failure_is_not_ignored(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            stale = Path(temp) / "stale.json"
            stale.write_text('{"stale":true}\n', encoding="utf-8", newline="\n")

            with patch.object(Path, "unlink", side_effect=OSError("blocked cleanup")):
                with self.assertRaisesRegex(OSError, "blocked cleanup"):
                    github_action_entrypoint._remove_stale_action_outputs((stale,))

    def test_exact_action_pin_accepts_sha_with_version_comment(self) -> None:
        sha = "11f9893b081a58869d3b5fccaea48c9e9e46f990"
        text = f"  uses: astral-sh/setup-uv@{sha} # v8.3.2\n"

        ref = _require_exact_action_pin(text, "astral-sh/setup-uv")

        self.assertEqual(ref, sha)

    def test_exact_action_pin_rejects_floating_major_tag(self) -> None:
        text = "  uses: astral-sh/setup-uv@v8\n"

        with self.assertRaisesRegex(AssertionError, "full commit SHA"):
            _require_exact_action_pin(text, "astral-sh/setup-uv")

    def test_exact_action_pin_rejects_sha_without_version_comment(self) -> None:
        text = "  uses: astral-sh/setup-uv@11f9893b081a58869d3b5fccaea48c9e9e46f990\n"

        with self.assertRaisesRegex(AssertionError, "semver comment"):
            _require_exact_action_pin(text, "astral-sh/setup-uv")

    def test_exact_action_pin_rejects_duplicate_uses(self) -> None:
        text = (
            "  uses: astral-sh/setup-uv@11f9893b081a58869d3b5fccaea48c9e9e46f990 # v8.3.1\n"
            "  uses: astral-sh/setup-uv@11f9893b081a58869d3b5fccaea48c9e9e46f990 # v8.3.2\n"
        )

        with self.assertRaisesRegex(AssertionError, "found 2"):
            _require_exact_action_pin(text, "astral-sh/setup-uv")


if __name__ == "__main__":
    unittest.main()
