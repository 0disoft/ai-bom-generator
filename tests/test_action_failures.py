from contextlib import redirect_stderr
from io import StringIO
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from scripts import github_action_entrypoint as action


class ActionFailureTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        (self.root / "model").mkdir()
        self.outputs = self.root / "step.txt"
        env = {
            "GITHUB_WORKSPACE": str(self.root),
            "RUNNER_TEMP": str(self.root),
            "INPUT_MODEL_DIRECTORY": "model",
            "GITHUB_OUTPUT": str(self.outputs),
        }
        self.enterContext(patch.dict(os.environ, env, clear=True))

    def test_missing_commit_marker_cannot_publish_success(self):
        for code in (0, 10):
            with self.subTest(code=code):
                self.outputs.unlink(missing_ok=True)
                child = subprocess.CompletedProcess(["uv"], code)
                with patch.object(action.subprocess, "run", return_value=child), redirect_stderr(StringIO()) as err:
                    self.assertEqual(action.main(), 70)
                self.assertIn("verification failed", err.getvalue())
                data = self.outputs.read_text(encoding="utf-8")
                self.assertIn("exit-code<<", data)
                self.assertIn("\n70\n", data)
                self.assertNotIn("bom-path<<", data)
                self.assertNotIn("status<<", data)

    def test_runner_launch_failure_reports_internal_exit_without_output_paths(self):
        for failure in (FileNotFoundError(2, "runner absent"), PermissionError(13, "runner denied")):
            with self.subTest(failure=failure):
                self.outputs.unlink(missing_ok=True)
                with patch.object(action.subprocess, "run", side_effect=failure), redirect_stderr(StringIO()) as err:
                    self.assertEqual(action.main(), 70)
                self.assertIn("Could not start uv", err.getvalue())
                self.assertIn(failure.strerror, err.getvalue())
                data = self.outputs.read_text(encoding="utf-8")
                self.assertIn("\n70\n", data)
                self.assertNotIn("bom-path<<", data)
