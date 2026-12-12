from contextlib import redirect_stderr, redirect_stdout
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from ai_bom_generator.bundle.store import validate
from ai_bom_generator.cli import main
from ai_bom_generator.security import open_binary_nofollow


CONFIG = '''schema_version="2.1"
[coverage]
profile="release"
fields=["model_type","license_declared","base_model"]
[[models]]
id="base"
name="Base"
[models.metadata]
config_json="base/config.json"
model_card="shared.md"
shard_index="base/model.safetensors.index.json"
[[models]]
id="tuned"
name="Tuned"
architecture="mistral"
[models.metadata]
config_json="tuned/config.json"
model_card="shared.md"
[[artifacts]]
id="weights"
owner="base"
include=["base/a.safetensors"]
[[artifacts]]
id="other"
owner="tuned"
include=["base/b.safetensors"]
[spdx]
creator_name="Example"
creator_type="Organization"
created="2026-01-01T00:00:00Z"
'''


class ModelSourceTests(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name).resolve()
        self.project = self.root / "project"
        self.bundle = self.root / "release"
        self.config = self.project / "aibom.toml"
        for key, kind in (("base", "llama"), ("tuned", "bert")):
            path = self.project / key
            path.mkdir(parents=True)
            (path / "config.json").write_text(json.dumps({"model_type": kind, "hidden": "ignored-secret"}))
        self.card = self.project / "shared.md"
        self.card.write_text("---\nlicense: MIT\n---\nprivate-body")
        self.index = self.project / "base/model.safetensors.index.json"
        self.index.write_text('{"weight_map":{"private-tensor":"a.safetensors","other-tensor":"a.safetensors"}}')
        for file in ("a", "b"):
            (self.project / f"base/{file}.safetensors").write_bytes(b"model")
        self.config.write_text(CONFIG)

    def cli(self, *args, code=0):
        out, err = StringIO(), StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            actual = main(list(map(str, args)))
        self.assertEqual(actual, code, err.getvalue() + out.getvalue()[:300])
        result = json.loads(out.getvalue())
        if args[0] == "coverage":
            validate(result, "coverage-v1")
        return result

    def generate(self, *args, code=0):
        return self.cli("generate", self.project, "--bundle", self.bundle, *args, code=code)

    def claims(self):
        return json.loads((self.bundle / "evidence/claims.json").read_text())["claims"]

    def test_shared_read_isolated_sources_and_coverage(self):
        with patch("ai_bom_generator.collectors.model_metadata.open_binary_nofollow",
                   wraps=open_binary_nofollow) as opened:
            summary = self.generate("--format", "cyclonedx-json-1.7", "--format", "spdx-ai", "--format", "spdx-json-3.0.1")
            self.assertEqual([call.args[0] for call in opened.call_args_list].count(self.card), 1)
        self.assertEqual(len(summary["exports"]), 6)
        report = self.cli("coverage", self.bundle, "--by-subject", "--json")
        self.assertEqual(report["completion_percent"], 50)
        self.assertEqual(report["profile"], "release")
        for field in ("satisfied", "required", "conflicted", "unknown"):
            self.assertEqual(report[field], summary["coverage"][field])
        base, tuned = report["subjects"]
        self.assertEqual(base["completion_percent"], 66.67)
        self.assertEqual(base["shard_status"], "complete")
        self.assertIsNone(tuned["shard_status"])
        self.assertEqual(tuned["fields"][0]["status"], "conflicted")
        self.assertEqual(len(tuned["fields"][0]["evidence"]), 2)
        self.assertTrue(tuned["fields"][2]["guidance"])
        self.assertEqual(tuned["fields"][2]["evidence"], [])
        self.assertNotIn("mistral", json.dumps(report))
        self.assertEqual(self.cli("coverage", self.bundle, "--json")["subjects"], [])
        rows = self.claims()
        self.assertEqual({(r["subject"], r["value"]) for r in rows
                          if r["origin"] == "parsed" and r["field"] == "model_type"},
                         {("base", "llama"), ("tuned", "bert")})
        self.assertEqual({r["subject"] for r in rows if r["field"] == "license_declared"}, {"base", "tuned"})
        by_field = {r["field"]: r for r in rows if r["subject"] == "base"}
        self.assertEqual(by_field["shard_count"]["value"], 1)
        self.assertEqual(by_field["shard_index_sha256"]["value"], sha256(self.index.read_bytes()).hexdigest())
        self.assertEqual(by_field["shard_index_sha256"]["source"]["path"], "base/model.safetensors.index.json")
        for path in self.bundle.rglob("*.json"):
            content = path.read_text()
            for private in ("private-body", "ignored-secret", "private-tensor", "other-tensor"):
                self.assertNotIn(private, content)
        for export in summary["exports"]:
            document = (self.bundle / export["path"]).read_text()
            self.assertNotIn("tuned/config.json" if export["subject"] == "base" else "base/config.json", document)

    def test_missing_unselected_and_duplicate_shards_remain_distinct(self):
        self.config.write_text(CONFIG + '\n[[artifacts]]\nid="again"\nowner="base"\ninclude=["base/a.safetensors"]\n')
        self.index.write_text(json.dumps({"weight_map": {n: n + ".safetensors" for n in ("a", "b", "missing")}}))
        with patch("ai_bom_generator.collectors.artifacts.sha256_file_snapshot", side_effect=AssertionError):
            check = self.cli("check", self.project, "--json", "--fail-on", "SHARD_UNSELECTED", code=10)
        for code in ("SHARD_DUPLICATE", "SHARD_MISSING", "SHARD_UNSELECTED"):
            self.assertEqual(check["warnings_by_code"][code], 1)
        result = self.generate("--fail-on", "SHARD_MISSING", code=10)
        self.assertEqual(result["artifact_count"], 2)
        report = self.cli("coverage", self.bundle, "--by-subject", "--json")
        self.assertEqual(report["incomplete_shards"], ["base"])
        self.assertEqual(report["subjects"][0]["shard_status"], "incomplete")
        self.assertNotIn("missing.safetensors", (self.bundle / "evidence/observations.json").read_text())

    def test_reject_invalid_indices_without_following_or_expanding_selection(self):
        for raw in ('{"weight_map":{"x":"../a.safetensors"}}', '{"weight_map":{"x":"/a.safetensors"}}',
                    '{"weight_map":{"x":"a.safetensors","x":"b.safetensors"}}',
                    '{"weight_map":{"x":"a.py"}}', '{"weight_map":{}}', '{}', 'not-json'):
            with self.subTest(raw=raw):
                self.index.write_text(raw)
                report = self.cli("check", self.project, "--json", "--fail-on", "SHARD_INDEX_INVALID", code=10)
                self.assertEqual(report["artifact_count"], 2)
                self.assertEqual(report["warnings_by_code"]["SHARD_INDEX_INVALID"], 1)
        self.generate()
        self.assertFalse(any(r["field"].startswith("shard_") for r in self.claims()))

    def test_run_budget_invalid_paths_and_shared_failures(self):
        with patch("ai_bom_generator.collectors.model_metadata.TOTAL_SOURCE_BYTES", 1):
            check = self.cli("check", self.project, "--json")
        self.assertEqual(check["warnings_by_code"]["MODEL_METADATA_LIMIT_EXCEEDED"], 4)
        self.card.write_text("bad card")
        self.assertEqual(self.cli("check", self.project, "--json")["warnings_by_code"]["MODEL_METADATA_INVALID"], 1)
        for path in ("../outside", "/outside", "x/../outside", "C:/outside"):
            self.config.write_text(CONFIG.replace("shared.md", path))
            self.cli("check", self.project, "--json", code=20)
        self.config.write_text(CONFIG.replace("config_json=", "typo="))
        self.cli("check", self.project, "--json", code=20)

    def test_v2_metadata_is_inert_and_unassessed_coverage_has_no_percentage(self):
        self.config.write_text(CONFIG.replace('"2.1"', '"2"').replace(
            '[coverage]\nprofile="release"\nfields=["model_type","license_declared","base_model"]\n', ''))
        with patch("ai_bom_generator.collectors.model_metadata.open_binary_nofollow", side_effect=AssertionError):
            self.generate()
        report = self.cli("coverage", self.bundle, "--by-subject", "--json")
        self.assertIsNone(report["completion_percent"])
        self.assertEqual(report["status"], "not-assessed")
        (self.bundle / "evidence/claims.json").write_text("{}")
        self.assertEqual(self.cli("coverage", self.bundle, "--json", code=20)["status"], "failed")

    def test_single_model_and_unselected_shard_are_read_only(self):
        base = CONFIG.split('[[models]]\nid="tuned"')[0]
        weights = CONFIG[CONFIG.index('[[artifacts]]'):].split('[[artifacts]]\nid="other"')[0]
        self.config.write_text(base + weights)
        self.index.write_text('{"weight_map":{"x":"b.safetensors"}}')
        result = self.generate("--fail-on", "SHARD_UNSELECTED", code=10)
        self.assertEqual(result["artifact_count"], 1)
        self.assertEqual({r["value"] for r in self.claims() if r["field"] == "model_type"}, {"llama"})
        self.assertNotIn("b.safetensors", (self.bundle / "evidence/observations.json").read_text())

    def test_shared_index_has_different_owner_results_and_conflicts_identify_subject(self):
        self.config.write_text(CONFIG.replace('config_json="tuned/config.json"',
                                             'config_json="tuned/config.json"\nshard_index="base/model.safetensors.index.json"'))
        with patch("ai_bom_generator.collectors.model_metadata.open_binary_nofollow",
                   wraps=open_binary_nofollow) as opened:
            self.generate()
            self.assertEqual([call.args[0] for call in opened.call_args_list].count(self.index), 1)
        report = self.cli("coverage", self.bundle, "--by-subject", "--json")
        self.assertEqual(report["incomplete_shards"], ["tuned"])
        warnings = json.loads((self.bundle / "reports/warnings.json").read_text())["warnings"]
        self.assertEqual({w["object_id"] for w in warnings}, {"tuned", "tuned:model_type"})

    def test_symlinks_are_not_followed_and_config_schema_is_packaged(self):
        root = Path(__file__).resolve().parents[1]
        name = "aibom-config-v2.1.schema.json"
        self.assertEqual((root / "schemas" / name).read_bytes(),
                         (root / "src/ai_bom_generator/config/schema" / name).read_bytes())
        target = self.root / "outside"
        target.write_text("---\nlicense: private-body\n---\n")
        self.card.unlink()
        try:
            self.card.symlink_to(target)
        except OSError as exc:
            self.skipTest(str(exc))
        self.generate("--fail-on", "MODEL_METADATA_INVALID", code=10)
        self.assertFalse(any(r["field"] == "license_declared" and r["origin"] == "parsed" for r in self.claims()))
