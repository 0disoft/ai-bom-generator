from contextlib import redirect_stderr, redirect_stdout
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
import shutil
import tempfile
import unittest

from ai_bom_generator.cli import main
from ai_bom_generator.review import verify

ROOT = Path(__file__).resolve().parents[1]
FORMATS = {"cyclonedx-json-1.7": "bom.cdx.json", "spdx-ai": "bom.spdx-ai.json", "spdx-json-3.0.1": "bom.spdx.json"}


class ReviewTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.work = Path(temp.name).resolve()
        self.project = self.work / "model"
        shutil.copytree(ROOT / "tests/fixtures/complete-project", self.project)
        self.config = self.project / "aibom.toml"
        self.config.write_text(self.config.read_text().replace("NOASSERTION", "MIT") +
                               '\n[spdx]\ncreator_name="Example"\ncreator_type="Organization"\n'
                               'created="2026-01-01T00:00:00Z"\n', encoding="utf-8")
        self.artifact = self.project / "models/model.safetensors"
        self.old, self.new = self.work / "old", self.work / "new"
        self.manifest = self.old / "manifest.json"

    def invoke(self, *args, expected=0):
        out, err = StringIO(), StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            result = main(list(map(str, args)))
        self.assertEqual(result, expected, out.getvalue() + err.getvalue())
        return json.loads(out.getvalue()) if out.getvalue() else None

    def multi(self, folder):
        self.invoke("generate", self.project, "--output-dir", folder,
                    *(x for fmt in FORMATS for x in ("--format", fmt)))

    def check(self, code=None, *extra):
        data = self.invoke("verify", self.manifest, "--json", *extra, expected=20 if code else 0)
        self.assertEqual(data.get("error"), code)
        return data

    def edit(self, role, edit):
        data = json.loads(self.manifest.read_bytes())
        item = next(i for i in data["files"] if i["role"] == role)
        path = Path(item["path"])
        payload = json.loads(path.read_bytes())
        edit(payload)
        path.write_bytes(json.dumps(payload).encode())
        item.update(size_bytes=path.stat().st_size, sha256=sha256(path.read_bytes()).hexdigest())
        self.manifest.write_bytes(json.dumps(data).encode())

    def test_runtime_schemas_match(self):
        schemas = list((Path(verify.__file__).parent / "schema").glob("*.json"))
        self.assertEqual(len(schemas), 5)
        for path in schemas:
            self.assertEqual(path.read_bytes(), (ROOT / "schemas" / path.name).read_bytes())

    def test_single_without_summary_and_split_destinations(self):
        self.invoke("generate", self.project, "--manifest", self.manifest, "--output", self.old / "bom.json",
                    "--warning-report", self.work / "warnings.json")
        self.check("UNSAFE_PATH")
        self.assertEqual(self.check(None, "--output-root", self.work)["files"], 2)

    def test_multi_rehash_and_artifact_drift(self):
        self.multi(self.old)
        args = ("--model-directory", self.project)
        self.assertEqual(self.check(None, *args)["artifacts_checked"], 1)
        self.artifact.write_bytes(b"x" * self.artifact.stat().st_size)
        self.check("HASH_MISMATCH", *args)
        self.check()
        self.artifact.unlink()
        self.check("MISSING_FILE", *args)

    def test_file_errors_are_distinct(self):
        self.multi(self.old)
        path = self.old / "bom.cdx.json"
        path.write_bytes(b"x" * path.stat().st_size)
        self.check("HASH_MISMATCH")
        path.write_bytes(b"{}")
        self.check("SIZE_MISMATCH")
        path.unlink()
        self.check("MISSING_FILE")
        path.symlink_to(self.old / "summary.json")
        self.check("UNSAFE_PATH")

    def test_schema_role_path_and_semantics(self):
        self.multi(self.old)
        original = self.manifest.read_bytes()
        for code, mutate in (
            ("INVALID_SCHEMA", lambda doc: doc.update(extra=True)),
            ("INVALID_ROLES", lambda doc: doc["files"].append(doc["files"][0])),
            ("UNSAFE_PATH", lambda doc: doc["files"][0].update(path="../outside.json")),
            ("DUPLICATE_PATH", lambda doc: doc["files"][0].update(path=doc["files"][1]["path"])),
        ):
            data = json.loads(original)
            mutate(data)
            self.manifest.write_text(json.dumps(data))
            self.check(code)
        self.manifest.write_bytes(original)
        self.edit("summary", lambda data: data.update(artifact_count=42))
        self.check("REPORT_MISMATCH")
        self.edit("bom", lambda data: data.clear())
        self.check("UNSUPPORTED_FORMAT")

    def test_namespace_time_and_order_do_not_change_diff(self):
        self.multi(self.old)
        self.config.write_text(self.config.read_text().replace("2026-01", "2026-02"))
        self.multi(self.new)
        for filename in FORMATS.values():
            path = self.new / filename
            doc = json.loads(path.read_bytes())
            doc["components" if "components" in doc else "@graph"].reverse()
            path.write_text(json.dumps(doc))
            result = self.invoke("diff", self.old / filename, path, "--json", "--fail-on-change", "any")
            self.assertEqual(result["changes"], [])

    def test_versions_artifacts_and_evidence_loss_across_formats(self):
        self.multi(self.old)
        self.artifact.write_bytes(b"updated")
        (self.project / "requirements.lock").write_text("example-package==0.0.2\nadded==1\n")
        self.config.write_text(self.config.read_text().replace('license_declared = "MIT"', "", 1))
        self.multi(self.new)
        for filename in FORMATS.values():
            args = ("diff", self.old / filename, self.new / filename, "--json")
            result = self.invoke(*args, "--fail-on-change", "dependency-removal")
            self.assertEqual(result["counts"], dict(updated=1, added=1, removed=0, changed=1, lost=1))
            change = next(c for c in result["changes"] if c["change"] == "updated")
            self.assertEqual((change["before"], change["after"]), ("0.0.1", "0.0.2"))
            self.assertEqual(self.invoke(*args, "--fail-on-change", "evidence-loss", expected=10)["status"], "blocked")
            self.invoke("diff", self.new / filename, self.old / filename, "--json",
                        "--fail-on-change", "dependency-removal", expected=10)

    def test_ambiguous_versions_are_not_paired(self):
        path = self.project / "requirements.lock"
        path.write_text("a==1\na==2\n")
        self.multi(self.old)
        path.write_text("a==3\na==4\n")
        self.multi(self.new)
        result = self.invoke("diff", self.old / "bom.cdx.json", self.new / "bom.cdx.json", "--json")
        self.assertEqual(result["counts"], dict(updated=0, added=2, removed=2, changed=0, lost=0))

    def test_incompatible_and_damaged_boms(self):
        self.multi(self.old)
        args = ("diff", self.old / "bom.cdx.json", self.old / "bom.spdx.json", "--json")
        self.assertEqual(self.invoke(*args, expected=20)["error"], "FORMAT_MISMATCH")
        (self.old / "bom.spdx.json").write_bytes(b'{"a":0,"a":1}')
        self.assertEqual(self.invoke(*args, expected=20)["error"], "INVALID_JSON")

    def test_broken_relationship_rejected_even_with_recomputed_digest(self):
        self.multi(self.old)
        manifest = json.loads(self.manifest.read_bytes())
        manifest["files"].sort(key=lambda item: item.get("format") != "spdx-json-3.0.1")
        self.manifest.write_text(json.dumps(manifest))
        self.edit("bom", lambda data: next(n for n in data["@graph"] if n["type"] == "Relationship").update(to=[]))
        self.check("INVALID_BOM")

    def test_invalid_policy_is_a_json_error(self):
        data = self.invoke("diff", "a", "b", "--fail-on-change", "typo", "--json", expected=20)
        self.assertEqual(data["error"], "INVALID_ARGUMENT")
