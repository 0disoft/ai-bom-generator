from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
from pathlib import Path
import re
import tempfile
import tomllib
import unittest
from unittest.mock import patch

from ai_bom_generator.cli import build_parser, main
from ai_bom_generator.completion import completion_spec
from ai_bom_generator.domain.warning import WARNING_CODES
from ai_bom_generator.validation import validate_with_schema


ROOT = Path(__file__).resolve().parents[1]


class OnboardingTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.work = Path(temp.name)
        self.project = self.work / "model"
        self.project.mkdir()
        self.config = self.project / "aibom.toml"
        self.bom = self.work / "bom.json"
        self.report = self.work / "warnings.json"

    def invoke(self, command, *args, expected=0):
        out, err = StringIO(), StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = main([command, str(self.project), *map(str, args)])
        self.assertEqual(code, expected, err.getvalue())
        return out.getvalue()

    def check(self, *args, expected=0):
        data = json.loads(self.invoke("check", "--json", *args, expected=expected))
        schema = "check" if expected in (0, 10) else "error-report"
        validate_with_schema(data, ROOT / "schemas" / f"aibom-{schema}-v1.schema.json", schema)
        self.assertEqual(data["exit_code"], expected)
        return data

    def generate(self, *args, expected=0):
        return json.loads(self.invoke("generate", "--output", self.bom, "--warning-report", self.report,
                                      *args, expected=expected))

    def test_init_uses_known_names_and_template_roundtrips(self):
        for name in ("MODEL_CARD.md", "requirements.txt", "test.bin", "private.txt"):
            (self.project / name).write_text("example==1.0", encoding="utf-8")
        text = self.invoke("init")
        self.assertFalse(self.config.exists())
        self.assertNotIn("example==1.0", text)
        self.assertNotIn("private.txt", text)
        config = tomllib.loads(text)
        self.assertEqual(config["model"]["model_card"], "MODEL_CARD.md")
        self.assertEqual(config["dependencies"], [{"path": "requirements.txt"}])
        self.assertEqual(self.invoke("init", "--output", self.config), "")
        self.assertEqual(self.config.read_bytes(), text.encode())
        result = self.check()
        self.assertEqual(result["status"], "ready")
        self.assertEqual(result["dependency_package_count"], 1)
        self.assertEqual(self.generate()["artifact_count"], 1)

    def test_init_empty_root_external_template_and_no_overwrite(self):
        external = self.work / "starter.toml"
        self.invoke("init", "--output", external)
        self.assertEqual(external.read_text(), self.invoke("init"))
        self.invoke("init", "--output", self.project / "model.bin", expected=20)
        self.assertEqual(list(self.project.iterdir()), [])
        self.config.write_bytes(b"original")
        self.invoke("init", "--output", self.config, expected=20)
        self.assertEqual(self.config.read_bytes(), b"original")

    def test_init_skips_symlink_inputs_and_rejects_symlink_output(self):
        target = self.work / "outside"
        target.write_bytes(b"private")
        try:
            (self.project / "uv.lock").symlink_to(target)
            self.config.symlink_to(target)
        except OSError as exc:
            self.skipTest(str(exc))
        self.assertNotIn("uv.lock", self.invoke("init"))
        self.invoke("init", "--output", self.config, expected=20)
        self.assertEqual(target.read_bytes(), b"private")

    def test_check_never_hashes_or_exports_and_respects_selection_budgets(self):
        self.config.write_text('schema_version="1"\n[artifacts]\ninclude=["*.bin","a.bin"]\n', encoding="utf-8")
        (self.project / "a.bin").write_bytes(b"1234")
        (self.project / "b.bin").write_bytes(b"56789")
        before = set(self.work.rglob("*"))
        args = ("--max-total-artifact-bytes", "6")
        with (
            patch("ai_bom_generator.collectors.artifacts.sha256_file_snapshot", side_effect=AssertionError),
            patch("ai_bom_generator.app.write_json_output_set", side_effect=AssertionError),
            patch("ai_bom_generator.app.prepare_exporter") as prepare,
        ):
            result = self.check(*args)
            prepare.return_value.assert_not_called()
        self.assertEqual(before, set(self.work.rglob("*")))
        self.assertEqual(result["artifact_count"], 1)
        self.assertEqual(result["estimated_hash_bytes"], 4)
        self.assertFalse(result["artifacts_hashed"])
        self.assertFalse(result["bom_validated"])
        self.assertEqual(result["warnings_by_code"]["ARTIFACT_TOTAL_SIZE_LIMIT_EXCEEDED"], 1)
        summary = self.generate(*args)
        self.assertEqual(result["warnings"], summary["warnings"])
        self.assertEqual(result["artifact_count"], summary["artifact_count"])

    def test_check_detects_invalid_and_optional_inputs_and_redacts(self):
        self.config.write_text('schema_version="1"\n[[dependencies]]\npath="missing.lock"\n', encoding="utf-8")
        self.check(expected=20)
        self.config.write_text('schema_version="1"\n[[prompts]]\npath="token=private-value"\n', encoding="utf-8")
        result = self.check()
        self.assertIn("MISSING_PROMPTS_REFERENCE_FILE", result["warnings_by_code"])
        self.assertNotIn("private-value", json.dumps(result))
        text = self.invoke("check")
        self.assertIn("Preflight only", text)
        self.assertNotIn("private-value", text)
        self.check("--format", "spdx-json-3.0.1", expected=20)
        self.check("--format", "unsupported", expected=40)
        self.check("--max-scan-entries", "0", expected=20)

    def test_policy_overrides_config_and_keeps_all_warnings_and_outputs(self):
        self.config.write_text('schema_version="1"\n[warning_policy]\nmissing_metadata="fail"\n', encoding="utf-8")
        self.check(expected=10)
        self.check("--warnings", "allow")
        self.check("--fail-on", "DEPENDENCY_PARSE_FAILED")
        self.generate("--fail-on", "MISSING_ARTIFACT")
        args = ("--fail-on", "MISSING_ARTIFACT", "--fail-on", "MISSING_ARTIFACT_SELECTION")
        result = self.check(*args, expected=10)
        summary = self.generate(*args, expected=10)
        self.assertEqual(summary["warnings"], result["warnings"])
        self.assertEqual(summary["warning_count"], 2)
        self.assertEqual(summary["status"], "failed")
        self.assertTrue(self.bom.exists())
        self.assertTrue(self.report.exists())
        self.assertTrue(self.bom.with_name("bom.json.manifest.json").exists())

    def test_unknown_or_conflicting_policy_is_invalid_before_generation(self):
        for args in (("--fail-on", "TYPO"), ("--fail-on", "MISSING_ARTIFACT", "--warnings", "fail")):
            self.check(*args, expected=20)
            self.invoke("generate", "--output", self.bom, "--warning-report", self.report, *args, expected=20)
        self.assertFalse(self.bom.exists())

    def test_help_completion_and_warning_taxonomy_agree(self):
        taxonomy = (ROOT / "docs/contracts/warning-taxonomy-v1.md").read_text(encoding="utf-8")
        self.assertEqual(set(WARNING_CODES), set(re.findall(r"\x60([A-Z_]+)\x60", taxonomy)))
        spec = completion_spec(build_parser())
        for cmd in ("check", "generate"):
            self.assertEqual(spec[cmd]["choices"]["--fail-on"], list(WARNING_CODES))
            self.assertIn("--fail-on", self.invoke(cmd, "--help"))
        self.assertIn("--output", spec["init"]["paths"])

    def test_run_budget_keeps_references_and_stops_at_first_overflow(self):
        from ai_bom_generator.collectors.dependency_files import DependencyBudget

        files = ["one", "two", "three"]
        self.config.write_text(
            'schema_version="1"\n[model]\nname="demo"\n[artifacts]\ninclude=["model.bin"]\n'
            + "".join(f'[[dependencies]]\npath="requirements-{name}.txt"\n' for name in files),
            encoding="utf-8",
        )
        (self.project / "model.bin").write_bytes(b"data")
        for name, text in zip(files, ["a==1\n", "b==1\nc==1\n", "d==1\n"], strict=True):
            (self.project / f"requirements-{name}.txt").write_bytes(text.encode())
        code = "DEPENDENCY_RUN_LIMIT_EXCEEDED"
        with patch("ai_bom_generator.collectors.dependencies.DependencyBudget",
                   side_effect=lambda: DependencyBudget(remaining_packages=2)):
            result = self.check("--fail-on", code, expected=10)
            self.assertEqual(result["dependency_package_count"], 1)
            self.assertEqual(result["dependency_file_count"], 3)
            self.assertEqual(result["warnings_by_code"], {code: 1})
            self.assertIn("requirements-two.txt", json.dumps(result["warnings"]))
            summary = self.generate("--warnings", "fail", expected=10)
            self.assertEqual(summary["warnings"], result["warnings"])
            self.assertIn("requirements-three.txt", self.bom.read_text(encoding="utf-8"))
        self.assertEqual(self.check()["dependency_package_count"], 4)
