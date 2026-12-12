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

    def test_invalid_yaml_date_is_a_file_error(self):
        with self.assertRaisesRegex(DependencyParseError, "conda-lock file"):
            self.parse("conda-lock", "version: 1\nmetadata: {channels: [], platforms: []}\n"
                       "package: []\ncreated: 2026-02-30\n")

    def test_toml_integer_conversion_is_a_lockfile_error(self):
        import sys

        previous = sys.get_int_max_str_digits()
        self.addCleanup(sys.set_int_max_str_digits, previous)
        sys.set_int_max_str_digits(640)
        for kind in ("uv", "poetry"):
            with self.subTest(kind=kind), self.assertRaisesRegex(DependencyParseError, "not valid UTF-8 TOML"):
                self.parse(kind, "version=" + "1" * 641 + "\npackage=[]")

    def test_json_integer_conversion_error_is_a_file_error(self):
        import sys

        limit = sys.get_int_max_str_digits()
        if limit == 0:
            self.skipTest("Python integer conversion limit is disabled")
        with self.assertRaisesRegex(DependencyParseError, "Pipfile.lock is not valid"):
            self.parse("pipenv", '{"_meta":{"pipfile-spec":6},"default":{},"x":' + "1" * (limit + 1) + "}")
