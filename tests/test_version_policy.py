from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
from pathlib import Path
import tempfile
import unittest

from ai_bom_generator.cli import main


class VersionPolicyTests(unittest.TestCase):
    def invoke(self, *args, expected=0):
        out, err = StringIO(), StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = main(list(map(str, args)))
        self.assertEqual(code, expected, err.getvalue() + out.getvalue())
        return json.loads(out.getvalue()) if out.getvalue() else None

    def test_shared_version_is_cancelled_before_policy_evaluation(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            project = root / "project"
            project.mkdir()
            (project / "aibom.toml").write_text(
                'schema_version="1"\n[model]\nname="demo"\n'
                '[[dependencies]]\npath="requirements.lock"\ntype="pip"\n'
                '[spdx]\ncreator_name="Example"\ncreator_type="Organization"\ncreated="2026-01-01T00:00:00Z"\n'
            )
            for folder, versions in (("old", "a==1\na==2\n"), ("new", "a==3\na==1\n"), ("reduced", "a==1\n")):
                (project / "requirements.lock").write_text(versions)
                self.invoke("generate", project, "--output-dir", root / folder, "--format", "cyclonedx-json-1.7",
                            "--format", "spdx-ai", "--format", "spdx-json-3.0.1")

            for filename in ("bom.cdx.json", "bom.spdx-ai.json", "bom.spdx.json"):
                with self.subTest(filename=filename):
                    args = ("diff", root / "old" / filename, root / "new" / filename, "--json", "--fail-on-change")
                    result = self.invoke(*args, "dependency-removal")
                    self.assertEqual(result["status"], "changed")
                    change, = result["changes"]
                    self.assertEqual((change["category"], change["name"], change["change"]), ("dependency", "a", "updated"))
                    self.assertEqual((change["before"], change["after"]), ("2", "3"))
                    blocked = self.invoke(*args, "dependency", expected=10)
                    self.assertEqual(blocked["status"], "blocked")
                    self.assertEqual(blocked["changes"], result["changes"])

                    removed = self.invoke("diff", root / "old" / filename, root / "reduced" / filename,
                                          "--json", "--fail-on-change", "dependency-removal", expected=10)
                    self.assertEqual(removed["status"], "blocked")
                    self.assertEqual(removed["changes"], [{
                        "category": "dependency", "name": "a", "change": "removed", "before": "2", "after": None,
                    }])
