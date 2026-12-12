from contextlib import redirect_stdout, redirect_stderr
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
import shutil
import struct
import tempfile
import tomllib
import unittest
from unittest.mock import patch

from ai_bom_generator.bundle import store
from ai_bom_generator.bundle.snapshot import VerifiedBundle
from ai_bom_generator.bundle.store import validate
from ai_bom_generator.cli import main


ROOT = Path(__file__).resolve().parents[1]
CONFIG = """schema_version = "2"
[coverage]
profile="release"
fields=["size", "license_declared"]
[[models]]
id="base"
name="Shared"
model_type="llama"
size=42
flags=[true, false]
options={rank=16}
license_declared="MIT"
[[models]]
id="tuned"
name="Shared"
model_type="mistral"
size="42"
[[artifacts]]
id="original"
owner="base"
include=["a.safetensors"]
[[artifacts]]
id="adapter"
owner="tuned"
include=["b.safetensors"]
[[relationships]]
from="tuned"
type="derived-from"
to="base"
[metadata]
artifact_headers=true
[spdx]
creator_name="Example"
creator_type="Organization"
created="2026-01-01T00:00:00Z"
"""


class BundleTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.project = self.root / "project"
        self.project.mkdir()
        self.config = self.project / "aibom.toml"
        self.config.write_text(CONFIG)
        self.a = self.root / "a"
        self.b = self.root / "b"
        self.write_model("a", "llama")
        self.write_model("b", "mistral")

    def write_model(self, name, model_type):
        header = json.dumps({"__metadata__": {"model_type": model_type},
                             "w": {"dtype": "F32", "shape": [1], "data_offsets": [0, 4]}}).encode()
        (self.project / f"{name}.safetensors").write_bytes(struct.pack("<Q", len(header)) + header + bytes(4))

    def run_cli(self, *args, code=0):
        out, err = StringIO(), StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            result = main([str(x) for x in args])
        self.assertEqual(result, code, err.getvalue() + out.getvalue())
        return json.loads(out.getvalue()) if out.getvalue() else None

    def test_portable_scoped_exports_and_typed_coverage(self):
        check = self.run_cli("check", self.project, "--json")
        validate(check, "check-v2")
        self.assertEqual(check["subjects"], ["base", "tuned"])
        self.assertFalse(check["artifacts_hashed"])
        formats = ("cyclonedx-json-1.7", "spdx-ai", "spdx-json-3.0.1")
        report = self.run_cli("generate", self.project, "--bundle", self.a,
                              *(arg for fmt in formats for arg in ("--format", fmt)))
        self.assertEqual(len(report["exports"]), 6)
        self.assertEqual(report["warning_count"], 0)
        self.assertEqual(report["coverage"], {"status": "assessed", "profile": "release", "required": 4,
                                              "satisfied": 3, "unknown": 1, "conflicted": 0})
        for item in report["exports"]:
            text = (self.a / item["path"]).read_text()
            self.assertIn(report["evidence_id"], text)
            first = item["subject"] == "base"
            self.assertIn("a.safetensors" if first else "b.safetensors", text)
            self.assertNotIn("b.safetensors" if first else "a.safetensors", text)
        claims = json.loads((self.a / "evidence/claims.json").read_bytes())["claims"]
        values = {(c["subject"], c["field"]): c["value"] for c in claims}
        self.assertEqual(values["base", "size"], 42)
        self.assertEqual(values["tuned", "size"], "42")
        self.assertEqual(values["base", "options"], {"rank": 16})
        self.assertEqual(values["base", "flags"], [True, False])
        self.a.rename(self.b)
        result = self.run_cli("verify", self.b, "--json", "--model-directory", self.project)
        self.assertEqual(result["artifacts_checked"], 2)
        self.assertEqual(result["summary"], report)

    def test_reproducible_identity_and_changed_artifact(self):
        left = self.run_cli("generate", self.project, "--bundle", self.a)
        right = self.run_cli("generate", self.project, "--bundle", self.b, "--hash-workers", "4", "--format", "spdx-ai")
        self.assertEqual(left["evidence_id"], right["evidence_id"])
        result = self.run_cli("diff", self.a, self.b, "--json", "--fail-on-change", "any")
        validate(result, "diff-v2")
        self.assertEqual(result["changes"], [])
        self.write_model("a", "mistral")
        changed = self.run_cli("generate", self.project, "--bundle", self.b, "--format", "spdx-ai",
                               "--fail-on", "MODEL_METADATA_CONFLICT", code=10)
        self.assertEqual(changed["generation"], "success")
        self.assertEqual(changed["policy"], {"decision": "blocked", "matched": ["MODEL_METADATA_CONFLICT"]})
        warnings = json.loads((self.b / "reports/warnings.json").read_bytes())
        self.assertEqual(changed["matched_warning_ids"], [warnings["warnings"][0]["warning_id"]])
        self.assertNotEqual(changed["evidence_id"], left["evidence_id"])
        result = self.run_cli("diff", self.a, self.b, "--json", "--fail-on-change", "artifact", code=10)
        self.assertEqual(result["status"], "blocked")
        self.assertTrue(any(c["category"] == "artifact" for c in result["changes"]))
        self.run_cli("verify", self.a, "--json", "--model-directory", self.project, code=20)

    def test_unknown_id_cycle_and_overlapping_destinations(self):
        for text in (CONFIG.replace('to="base"', 'to="missing"'), CONFIG.replace('id="adapter"', 'id="base"'),
                     CONFIG + '\n[[relationships]]\nfrom="base"\nto="tuned"\ntype="derived-from"\n'):
            self.config.write_text(text)
            self.run_cli("generate", self.project, "--bundle", self.a, code=20)
            self.assertFalse(self.a.exists())
        self.config.write_text(CONFIG)
        self.run_cli("generate", self.project, "--bundle", self.project / "out", code=20)
        self.run_cli("generate", self.project, "--bundle", self.a, "--output", self.b, code=20)
        self.run_cli("generate", self.project, "--bundle", self.a, "--error-report", self.a / "manifest.json", code=20)

    def test_rehashed_claims_do_not_match_evidence_identity(self):
        self.run_cli("generate", self.project, "--bundle", self.a)
        manifest = self.a / "manifest.json"
        data = json.loads(manifest.read_bytes())
        entry = next(e for e in data["files"] if e["role"] == "claims")
        path = self.a / entry["path"]
        document = json.loads(path.read_bytes())
        document["claims"].pop()
        path.write_text(json.dumps(document))
        entry.update(sha256=sha256(path.read_bytes()).hexdigest(), size_bytes=path.stat().st_size)
        manifest.write_text(json.dumps(data))
        self.assertEqual(self.run_cli("verify", self.a, "--json", code=20)["error"], "EVIDENCE_MISMATCH")
        entry["path"] = "../claims.json"
        manifest.write_text(json.dumps(data))
        self.assertEqual(self.run_cli("verify", self.a, "--json", code=20)["error"], "UNSAFE_PATH")

    def test_config_and_legacy_set_migration_preserve_source(self):
        legacy = self.root / "old"
        shutil.copytree(ROOT / "tests/fixtures/complete-project", legacy)
        config = legacy / "aibom.toml"
        original = config.read_bytes()
        target = legacy / "v2.toml"
        self.run_cli("migrate", "config", config, "--output", target)
        self.assertEqual(tomllib.loads(target.read_text())["models"][0]["id"], "root")
        self.assertEqual(config.read_bytes(), original)
        self.run_cli("migrate", "config", config, "--output", target, code=20)
        self.run_cli("generate", legacy, "--output-dir", self.a, "--format", "spdx-ai", "--format", "cyclonedx-json-1.7")
        self.run_cli("migrate", "bundle", self.a / "manifest.json", "--output", self.b)
        info = self.run_cli("migrate", "inspect", self.b)
        self.assertEqual(info["source"], "imported")
        self.assertEqual(info["relationships"], [])
        self.assertEqual(info["summary"]["policy"]["decision"], "not-assessed")
        result = self.run_cli("verify", self.b, "--model-directory", legacy, "--json")
        self.assertEqual(result["artifacts_checked"], 1)
        self.assertEqual(self.run_cli("diff", self.b, self.b, "--json", code=20)["error"], "RECOLLECT_BASELINE")

    def test_migration_and_format_changes_preserve_evidence(self):
        source = self.root / "legacy"
        shutil.copytree(ROOT / "tests/fixtures/complete-project", source)
        first = self.run_cli("generate", source, "--bundle", self.a)
        converted = source / "converted.toml"
        self.run_cli("migrate", "config", source / "aibom.toml", "--output", converted)
        converted.replace(source / "aibom.toml")
        second = self.run_cli("generate", source, "--bundle", self.b, "--format", "spdx-ai")
        self.assertEqual(first["evidence_id"], second["evidence_id"])
        observations = json.loads((self.b / "evidence/observations.json").read_bytes())
        package, = [r for r in observations["observations"] if r["kind"] == "dependency"]
        self.assertEqual(package["references"], ["dependencies-0"])
        self.assertEqual(self.run_cli("verify", self.b / "manifest.json", "--json")["summary"], second)

    def test_bundle_rejects_redirected_subdirectory_and_masked_metadata_is_not_coverage(self):
        self.config.write_text(CONFIG.replace('fields=["size", "license_declared"]', 'fields=["password"]')
                               .replace('size=42', 'size=42\npassword="private fixture value"'))
        self.a.mkdir()
        target = self.root / "target"
        target.mkdir()
        (self.a / "exports").symlink_to(target, target_is_directory=True)
        self.run_cli("generate", self.project, "--bundle", self.a, code=20)
        self.assertEqual(list(target.iterdir()), [])
        summary = self.run_cli("generate", self.project, "--bundle", self.b)
        report = self.run_cli("check", self.project, "--json")
        self.assertEqual(report["warnings_by_code"]["SENSITIVE_CONFIG_KEY"], 1)
        self.assertEqual(summary["coverage"]["unknown"], 2)
        self.assertEqual(summary["coverage"]["satisfied"], 0)
        for path in self.b.rglob("*.json"):
            self.assertNotIn(b"private fixture value", path.read_bytes())

    def test_packaged_contracts_match_sources(self):
        for path in (ROOT / "src/ai_bom_generator/bundle/schema").glob("*.json"):
            self.assertEqual((ROOT / "schemas" / path.name).read_bytes(), path.read_bytes())
        self.assertEqual((ROOT / "schemas/aibom-config-v2.schema.json").read_bytes(),
                         (ROOT / "src/ai_bom_generator/config/schema/aibom-config-v2.schema.json").read_bytes())

    def test_review_matches_standalone_and_verifies_each_directory_once(self):
        rules = self.root / "rules.toml"
        rules.write_text('[[rules]]\nsubject="model"\nrequire="model.license_declared"\n')
        self.run_cli("generate", self.project, "--bundle", self.a)
        self.write_model("a", "new")
        self.run_cli("generate", self.project, "--bundle", self.b)
        opts = ("--baseline", self.a, "--policy", rules, "--fail-on-unknown", "--json")
        for flags in ((), ("--detailed",)):
            with patch.object(store, "verified_contents", wraps=store.verified_contents) as checks, \
                    patch.object(store, "read_json", wraps=store.read_json) as reads:
                report = self.run_cli("review", self.b, *opts, *flags, "--fail-on-change", "any",
                                      "--model-directory", self.project, code=10)
                self.assertEqual(checks.call_count, 2)
                self.assertEqual(reads.call_count, 18)
            validate(report, "review-v1")
            self.assertEqual(report["status"], "blocked")
            self.assertEqual(report["verification"], self.run_cli(
                "verify", self.b, "--model-directory", self.project, "--json"))
            self.assertEqual(report["policy"], self.run_cli("policy", self.b, *opts, code=10))
            self.assertEqual(report["comparison"], self.run_cli(
                "diff", self.a, self.b, *flags, "--fail-on-change", "any", "--json", code=10))

    def test_review_gates_and_invalid_inputs(self):
        self.run_cli("generate", self.project, "--bundle", self.a)
        report = self.run_cli("review", self.a, "--json")
        validate(report, "review-v1")
        self.assertIsNone(report["policy"])
        self.assertIsNone(report["comparison"])
        for args, reason in [(("--detailed",), "BASELINE_REQUIRED"),
                             (("--fail-on-change", "any"), "BASELINE_REQUIRED"),
                             (("--fail-on-unknown",), "POLICY_REQUIRED"),
                             (("--baseline", self.a, "--fail-on-change", "moved"), "DETAILED_REQUIRED"),
                             (("--policy", self.b), "INVALID_POLICY")]:
            error = self.run_cli("review", self.a, *args, "--json", code=20)
            validate(error, "review-v1")
            self.assertEqual(error["error"], reason)
        (self.project / "a.safetensors").unlink()
        self.run_cli("generate", self.project, "--bundle", self.b, "--warnings", "fail", code=10)
        blocked = self.run_cli("review", self.b, "--json", code=10)
        self.assertEqual(blocked["verification"]["status"], "verified")
        (self.a / "manifest.json").write_text("{}")
        failure = self.run_cli("review", self.b, "--baseline", self.a, "--json", code=20)
        self.assertEqual(failure["role"], "baseline")
        self.assertNotIn("verification", failure)

    def test_snapshot_indexes_are_read_only_and_request_local(self):
        self.run_cli("generate", self.project, "--bundle", self.a)
        snapshot = VerifiedBundle.read(self.a)
        edge = snapshot.edges["tuned", "derived-from", "base"]
        self.assertIn(edge, snapshot.forward["tuned"])
        self.assertIn(edge, snapshot.reverse["base"])
        with self.assertRaises(TypeError):
            edge["to"] = "tuned"
        with self.assertRaises(TypeError):
            snapshot.graph["subjects"][0]["id"] = "different"
        with patch.object(store, "verified_contents", wraps=store.verified_contents) as checks:
            self.run_cli("review", self.a, "--baseline", self.a, "--json")
            self.assertEqual(checks.call_count, 1)
        (self.a / "manifest.json").unlink()
        self.run_cli("review", self.a, "--json", code=20)
