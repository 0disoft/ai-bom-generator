"""Release decisions must survive the CLI's machine-readable output boundaries."""
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
from pathlib import Path
import tempfile
import unittest
import xml.etree.ElementTree as ET

from ai_bom_generator.cli import main


class ReleaseGateTests(unittest.TestCase):
    def setUp(self) -> None:
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name).resolve()
        self.model = self.root / "project"
        self.model.mkdir()
        self.config = self.model / "aibom.toml"
        self.config.write_text('schema_version="2"\n[[models]]\nid="base"\nname="Demo"\n', encoding="utf-8")

    def cli(self, *args: str | Path, code: int) -> str:
        out, err = StringIO(), StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            actual = main(list(map(str, args)))
        self.assertEqual(actual, code, err.getvalue() + out.getvalue()[:500])
        return out.getvalue()

    def test_junit_identifies_each_gate_and_unknown_rule(self) -> None:
        baseline, current, blocked = (self.root / name for name in ("previous", "current", "blocked"))
        self.cli("generate", self.model, "--bundle", baseline, code=0)
        self.config.write_text(self.config.read_text().replace("Demo", "Updated"), encoding="utf-8")
        self.cli("generate", self.model, "--bundle", current, code=0)
        self.cli("generate", self.model, "--bundle", blocked, "--fail-on", "MISSING_ARTIFACT_SELECTION", code=10)
        rules = self.root / "rules.toml"
        rules.write_text('schema_version="2"\n[[rules]]\nid="license"\nsubject="model"\n'
                         'require="model.license_declared"\n', encoding="utf-8")
        rule = "license / base / group"
        unknown = {"policy", rule}
        for label, bundle, options, failures, skipped in (
            ("advisory", current, (), set(), unknown),
            ("strict", current, ("--fail-on-unknown",), unknown, set()),
            ("change", current, ("--fail-on-change", "any"), {"comparison"}, unknown),
            ("generation", blocked, (), {"generation"}, unknown),
        ):
            with self.subTest(label=label):
                report = self.root / f"{label}.xml"
                code = 10 if failures else 0
                payload = self.cli("review", bundle, "--baseline", baseline, "--policy", rules,
                                   "--report-format", "junit", "--report-output", report, "--json",
                                   *options, code=code)
                result = json.loads(payload)
                self.assertEqual(result["exit_code"], code)
                self.assertEqual(result["status"], "blocked" if failures else "passed")
                suite = ET.parse(report).getroot()
                self.assertEqual(suite.get("tests"), "4")
                self.assertEqual(suite.get("errors"), "0")
                self.assertEqual(suite.get("failures"), str(len(failures)))
                self.assertEqual(suite.get("skipped"), str(len(skipped)))
                cases = suite.findall("testcase")
                self.assertCountEqual([case.attrib["name"] for case in cases],
                                      ["generation", "comparison", "policy", rule])
                for case in cases:
                    name = case.attrib["name"]
                    expected = ["failure"] if name in failures else ["skipped"] if name in skipped else []
                    self.assertEqual([child.tag for child in case], expected, name)
