from contextlib import redirect_stderr, redirect_stdout
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from ai_bom_generator.bundle.store import validate
from ai_bom_generator.cli import main


ROOT = Path(__file__).resolve().parents[1]
PRIOR = ROOT / "tests/fixtures/bundle-v1.8.0"


class ReleaseEvidence(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name).resolve()
        self.model = self.root / "model"
        shutil.copytree(ROOT / "tests/fixtures/complete-project", self.model)
        self.config = self.model / "aibom.toml"
        self.bundle = self.root / "bundle"
        self.statement = self.root / "statement.json"

    def cli(self, *args, code=0):
        out, err = StringIO(), StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            actual = main(list(map(str, args)))
        self.assertEqual(actual, code, err.getvalue() + out.getvalue()[:500])
        return out.getvalue()

    def verify(self, bundle, *args, code=0):
        report = json.loads(self.cli("verify", bundle, *args, "--json", code=code))
        self.assertEqual(report["exit_code"], code)
        schema = "recollect" if "--recollect" in args else "statement-check"
        validate(report, schema + "-v1")
        return report

    def collect(self, bundle=PRIOR, code=0):
        return self.verify(bundle, "--model-directory", self.model, "--config", self.config, "--recollect", code=code)

    def test_previous_release_and_schema_copies(self):
        subprocess.run([sys.executable, str(ROOT / "scripts/sync_schemas.py")], check=True)
        old = json.loads(self.cli("verify", PRIOR, "--json"))
        self.assertEqual(old["summary"]["tool"], "ai-bom-generator 1.8.0")
        self.assertEqual(len(old["formats"]), 3)
        self.assertNotIn("manifest_sha256", old)
        result = self.collect()
        self.assertTrue(result["identity_match"])
        self.assertFalse(result["generator_matches"])
        self.assertEqual(result["recollected_id"], old["evidence_id"])
        self.cli("generate", self.model, "--bundle", self.bundle)
        self.cli("review", self.bundle, "--baseline", PRIOR, "--detailed", "--fail-on-change", "any")
        self.assertTrue(self.collect(self.bundle)["generator_matches"])

    def test_equivalent_source_relocation(self):
        other = self.model / "alternate.toml"
        self.config.rename(other)
        self.config = other
        result = self.collect()
        self.assertFalse(result["identity_match"])
        self.assertTrue(result["semantic_match"])
        self.assertEqual(result["changes"], {})

    def test_distinct_artifact_dependency_and_metadata_changes(self):
        (self.model / "models/model.safetensors").write_bytes(b"new")
        (self.model / "requirements.lock").write_text("example-package==1.2.3\n")
        self.config.write_text(self.config.read_text().replace("example-model", "private-label"))
        result = self.collect(code=10)
        self.assertFalse(result["semantic_match"])
        self.assertEqual(set(result["changes"]), {"artifacts", "dependencies", "metadata"})
        self.assertEqual(result["changes"]["artifacts"], {"added": 1, "removed": 1})
        self.assertNotIn("private-label", json.dumps(result))

    def test_relationship_direction_and_extra_selection(self):
        self.config.write_text('schema_version="2"\n[[models]]\nid="base"\nname="Base"\n'
                               '[[models]]\nid="tuned"\nname="Tuned"\n[[artifacts]]\nid="files"\n'
                               'owner="base"\ninclude=["models/*.safetensors"]\n[[relationships]]\n'
                               'from="tuned"\nto="base"\ntype="derived-from"\n')
        self.cli("generate", self.model, "--bundle", self.bundle)
        self.assertTrue(self.collect(self.bundle)["identity_match"])
        self.config.write_text(self.config.read_text().split("[[relationships]]")[0])
        (self.model / "models/extra.safetensors").write_bytes(b"additional")
        result = self.collect(self.bundle, code=10)
        self.assertEqual(result["changes"]["relationships"], {"added": 0, "removed": 1})
        self.assertEqual(result["changes"]["artifacts"], {"added": 1, "removed": 0})

    def test_requires_caller_inputs(self):
        self.verify(PRIOR, "--recollect", code=20)
        self.verify(PRIOR, "--recollect", "--model-directory", self.model, code=20)
        self.config = self.root / "outside.toml"
        self.config.write_text('schema_version="1"')
        self.collect(code=20)
        self.cli("verify", PRIOR, "--config", self.config, code=20)

    def test_unsigned_binding_uses_exact_manifest_bytes(self):
        shutil.copytree(PRIOR, self.bundle)
        self.cli("attest", self.bundle, "--output", self.statement)
        original = self.statement.read_bytes()
        statement = json.loads(original)
        validate(statement, "statement-v1")
        manifest = self.bundle / "manifest.json"
        self.assertEqual(statement["subject"][0]["digest"]["sha256"], sha256(manifest.read_bytes()).hexdigest())
        self.assertEqual(statement["predicate"]["generator"], "ai-bom-generator 1.8.0")
        result = self.verify(self.bundle, "--statement", self.statement, "--model-directory", self.model)
        self.assertEqual(result["signature"], "not-checked")
        self.assertEqual(result["artifacts_checked"], 1)
        self.assertEqual(result["evidence_id"], statement["predicate"]["evidence_id"])
        statement["predicate"]["generator"] = "other"
        self.statement.write_text(json.dumps(statement))
        self.verify(self.bundle, "--statement", self.statement, code=20)
        self.statement.write_bytes(original)
        manifest.write_bytes(manifest.read_bytes() + b"\n")
        self.cli("verify", self.bundle)
        self.assertEqual(self.verify(self.bundle, "--statement", self.statement, code=20)["error"], "STATEMENT_MISMATCH")

    def test_no_overwrite_or_invalid_attestation(self):
        shutil.copytree(PRIOR, self.bundle)
        self.cli("attest", self.bundle, "--output", self.bundle / "statement.json", code=20)
        self.statement.write_text("preserve")
        self.cli("attest", self.bundle, "--output", self.statement, code=20)
        self.assertEqual(self.statement.read_text(), "preserve")
        self.statement.unlink()
        (self.bundle / "evidence/graph.json").write_text("{}")
        self.cli("attest", self.bundle, "--output", self.statement, code=20)
        self.assertFalse(self.statement.exists())
        self.collect(self.bundle, code=20)
