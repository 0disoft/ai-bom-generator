from contextlib import redirect_stderr, redirect_stdout
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import xml.etree.ElementTree as ET

from ai_bom_generator.bundle import store
from ai_bom_generator.cli import main

PROJECT = '''schema_version="2"
[coverage]
profile="release"
fields=["version","license_declared"]
[spdx]
creator_name="Example"
creator_type="Organization"
created="2026-01-01T00:00:00Z"
[[models]]
id="base"
name="Research"
version="1.0"
domain="classification"
custom_field="internal example"
[[models]]
id="tuned"
name="Fine tuned"
version="1.0"
license_declared="MIT"
[[artifacts]]
id="weights"
owner="base"
include=["*.bin"]
[[relationships]]
from="tuned"
to="base"
type="derived-from"
'''
FORMATS = ("cyclonedx-json-1.7", "spdx-ai", "spdx-json-3.0.1")


class ReleaseReports(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name).resolve()
        self.project = self.root / "model"
        self.project.mkdir()
        self.config = self.project / "aibom.toml"
        self.config.write_text(PROJECT, encoding="utf-8")
        self.weights = self.project / "model.bin"
        self.weights.write_bytes(b"synthetic")
        self.rules = self.root / "release.toml"
        self.rules.write_text('schema_version="2"\n[[rules]]\nid="license"\nsubject="model"\n'
                              'require="model.license_declared"\non_unknown="block"\n', encoding="utf-8")
        self.bundle = self.root / "current"

    def cli(self, *args, code=0):
        out, err = StringIO(), StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            status = main(list(map(str, args)))
        self.assertEqual(status, code, err.getvalue() + out.getvalue()[:500])
        return out.getvalue()

    def generate(self, bundle, formats=FORMATS[:1]):
        return json.loads(self.cli("generate", self.project, "--bundle", bundle,
                                   *(arg for name in formats for arg in ("--format", name))))

    def test_html_explains_blocked_release_and_searches_sources(self):
        old = self.root / "before"
        self.generate(old)
        self.weights.write_bytes(b"changed")
        self.generate(self.bundle)
        target = self.root / "release.html"
        with patch.object(store, "verified_contents", wraps=store.verified_contents) as reads:
            self.cli("report", self.bundle, "--output", target, "--policy", self.rules, "--baseline", old, code=10)
            self.assertEqual(reads.call_count, 2)
        page = target.read_text(encoding="utf-8")
        for part in ("blocked", "content-changed", "1/2 · 50%", "weights → base → tuned", "indirect",
                     "insufficient-evidence", "derived-from", "aibom.toml", 'id="search"', "Content-Security-Policy"):
            self.assertIn(part, page)
        self.assertNotIn("internal example", page)
        self.assertNotIn("<script src", page)
        self.assertNotIn(str(self.root), page)

    def test_markup_and_code_fences_cannot_escape_cells(self):
        text = '</td><script>throw 1</script>@example|`'
        self.config.write_text(PROJECT.replace("custom_field", json.dumps(text)), encoding="utf-8")
        self.generate(self.bundle)
        for fmt in ("html", "markdown"):
            path = self.root / fmt
            self.cli("report", self.bundle, "--format", fmt, "--output", path)
            output = path.read_text(encoding="utf-8")
            self.assertNotIn(text, output)
            if fmt == "html":
                self.assertIn("&lt;script&gt;", output)
                self.assertEqual(output.count("<script>"), 1)
            else:
                self.assertNotIn("@example", output)
                self.assertIn("### Evidence", output)

    def test_ci_summary_junit_and_existing_review_are_consistent(self):
        self.generate(self.bundle)
        step, xml = self.root / "summary.md", self.root / "junit.xml"
        args = ("review", self.bundle, "--policy", self.rules, "--explain", "--json")
        expected = self.cli(*args, code=10)
        with patch.object(store, "verified_contents", wraps=store.verified_contents) as reads:
            self.assertEqual(self.cli(*args, "--step-summary-output", step, "--report-format", "junit",
                                      "--report-output", xml, code=10), expected)
            self.assertEqual(reads.call_count, 1)
        suite = ET.parse(xml).getroot()
        self.assertEqual(int(suite.attrib["failures"]), len(suite.findall("testcase/failure")))
        self.assertIn("insufficient-evidence", xml.read_text())
        self.assertIn("### Evidence gaps", step.read_text())
        self.assertIn("`base`", step.read_text())
        self.assertIn("`license`", step.read_text())

    def test_outputs_are_fresh_disjoint_and_rolled_back(self):
        self.generate(self.bundle)
        target = self.root / "existing.md"
        target.write_text("retained")
        self.cli("report", self.bundle, "--output", target, code=20)
        self.assertEqual(target.read_text(), "retained")
        self.cli("report", self.bundle, "--output", self.bundle / "inside.html", code=20)
        self.assertFalse((self.bundle / "inside.html").exists())
        double = self.root / "double.md"
        self.cli("review", self.bundle, "--report-format", "markdown", "--report-output", double,
                 "--step-summary-output", double, "--json", code=20)
        self.assertFalse(double.exists())
        (self.bundle / "evidence/graph.json").write_text("{}")
        self.cli("report", self.bundle, "--output", double, code=20)
        self.assertFalse(double.exists())

    def test_mapping_distinguishes_format_fields_and_uses_verified_payloads(self):
        self.generate(self.bundle, FORMATS)
        with patch.object(store, "parse_bom", wraps=store.parse_bom) as parse:
            report = json.loads(self.cli("inspect", self.bundle, "--mapping", "--json"))
            self.assertEqual(parse.call_count, 6)
        store.validate(report, "mapping-v1")
        fields = {(e["format"], f["field"]): f["status"] for e in report["exports"] if e["subject"] == "base"
                  for f in e["fields"]}
        self.assertEqual(fields[FORMATS[0], "custom_field"], "transformed")
        self.assertEqual(fields[FORMATS[1], "custom_field"], "unsupported")
        self.assertEqual(fields[FORMATS[2], "domain"], "transformed")
        for fmt in FORMATS:
            self.assertEqual(fields[fmt, "artifact.sha256"], "preserved")
            self.assertEqual(fields[fmt, "version"], "preserved")
        self.assertNotIn("internal example", json.dumps(report))

    def test_mapping_detects_drift_after_manifest_checksum_is_updated(self):
        self.generate(self.bundle)
        manifest = self.bundle / "manifest.json"
        data = json.loads(manifest.read_bytes())
        entry = next(r for r in data["files"] if r.get("subject") == "base")
        export = self.bundle / entry["path"]
        doc = json.loads(export.read_bytes())
        model = doc["metadata"]["component"]
        model["version"] = "2.0"
        model["properties"] = [p for p in model["properties"] if p["name"] != "ai-bom:model:custom_field"]
        raw = json.dumps(doc).encode()
        export.write_bytes(raw)
        self.cli("inspect", self.bundle, "--mapping", code=20)
        entry.update(sha256=sha256(raw).hexdigest(), size_bytes=len(raw))
        manifest.write_text(json.dumps(data))
        report = json.loads(self.cli("inspect", self.bundle, "--mapping", "--json"))
        statuses = {f["field"]: f["status"] for f in report["exports"][0]["fields"]}
        self.assertEqual(statuses["version"], "mismatch")
        self.assertEqual(statuses["custom_field"], "missing")
