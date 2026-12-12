import tempfile
import unittest
from pathlib import Path

from ai_bom_generator.collectors.dependency_files import DependencyParseError, parse_dependency_file
from ai_bom_generator.security import Redactor


class DependencyInputErrors(unittest.TestCase):
    def parse(self, kind: str, text: str):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "lock"
            path.write_text(text, encoding="utf-8")
            return parse_dependency_file(path, path.name, kind, Redactor("strict"))

    def test_malformed_locators_report_partial_evidence(self):
        for kind, text, expected in (
            ("requirements", "bad @ https://[bad/path\ngood==1", ["good"]),
            ("uv", '[[package]]\nname="demo"\nsource={git="https://[bad/path"}', ["demo"]),
            ("pipenv", '{"_meta":{"pipfile-spec":6},"default":{"demo":{"file":"https://[bad/path"}}}', ["demo"]),
            ("conda-lock", 'version: 1\nmetadata: {channels: [], platforms: [linux-64]}\npackage:\n'
             '- {name: demo, version: "1", platform: linux-64, manager: pip, url: "https://[bad/path"}', []),
        ):
            with self.subTest(kind=kind):
                result = self.parse(kind, text)
                self.assertEqual(result.skipped_entries, 1)
                self.assertEqual([package.name for package in result.packages], expected)
                self.assertTrue(all(package.source_locator is None for package in result.packages))

    def test_malformed_conda_channel_is_a_file_error(self):
        with self.assertRaisesRegex(DependencyParseError, r"channel\[0\]"):
            self.parse("conda-lock", 'version: 1\nmetadata: {channels: ["https://[bad"], platforms: [linux-64]}\n'
                       'package:\n- {name: demo, version: "1", manager: conda, platform: linux-64, '
                       'url: "https://example.invalid/x", hash: {md5: "' + "a" * 32 + '"}}')
