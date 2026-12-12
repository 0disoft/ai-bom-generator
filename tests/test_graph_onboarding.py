from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
from pathlib import Path
import struct
import tempfile
import tomllib
import unittest
from unittest.mock import patch

from ai_bom_generator.bundle.store import validate
from ai_bom_generator.cli import main
from ai_bom_generator.collectors.artifacts import resolve_ownership


class GraphOnboardingTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.project = self.root / "project"
        self.project.mkdir()
        self.config = self.project / "aibom.toml"
        self.bundle = self.root / "release"

    def invoke(self, command, *args, code=0):
        out, err = StringIO(), StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            actual = main([command, str(self.project), *map(str, args)])
        self.assertEqual(actual, code, err.getvalue() + out.getvalue()[:400])
        return out.getvalue()

    def explain(self, *args, code=0):
        report = json.loads(self.invoke("check", "--explain", "--json", *args, code=code))
        validate(report, "check-v3")
        self.assertFalse(report["artifacts_hashed"])
        self.assertFalse(report["bom_validated"])
        return report

    def test_direct_single_model_and_argument_contracts(self):
        (self.project / "requirements.txt").write_text("example==1.0\n")
        (self.project / "x.bin").write_bytes(b"abc")
        with patch("ai_bom_generator.bundle.migration.convert", side_effect=AssertionError):
            text = self.invoke("init", "--v2", "--model-id", "embedding")
        data = tomllib.loads(text)
        self.assertEqual(data["models"], [{"id": "embedding", "name": "embedding"}])
        self.assertEqual(data["dependencies"][0]["id"], "embedding-dependencies-0")
        self.config.write_text(text)
        self.assertEqual(self.explain()["subjects"], ["embedding"])
        self.assertEqual(json.loads(self.invoke("check", "--json"))["schema_version"], "ai-bom-check/v2")
        for args in (("--model-id", "x"), ("--multi-model",), ("--v2", "--model-id", "Bad ID"),
                     ("--v2", "--model-id", "x", "--multi-model"), ("--v2", "--output", self.config)):
            self.invoke("init", *args, code=20)
        self.assertEqual(self.config.read_text(), text)

    def test_multi_model_shards_collisions_and_explicit_ownership(self):
        for name in ("models/A B/one.bin", "models/a-b/two.bin", "c-00001-of-00002.gguf",
                     "c-00002-of-00002.gguf", ".hidden/ignored.pt", "build/ignored.bin"):
            path = self.project / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"abc")
        with patch("ai_bom_generator.collectors.artifacts.sha256_file_snapshot", side_effect=AssertionError):
            text = self.invoke("init", "--v2", "--multi-model")
            self.assertEqual(text, self.invoke("init", "--v2", "--multi-model"))
            self.assertFalse(self.config.exists())
            self.invoke("init", "--v2", "--multi-model", "--output", self.config)
            report = self.explain()
        self.assertNotIn("ignored", text)
        self.assertEqual(set(report["subjects"]), {"a-b", "a-b-2", "c"})
        self.assertEqual(report["reference_counts"]["model"], 3)
        self.assertEqual(report["artifact_count"], 4)
        self.assertEqual({m["id"]: m["artifact_count"] for m in report["explanation"]["models"]},
                         {"a-b": 1, "a-b-2": 1, "c": 2})
        summary = json.loads(self.invoke("generate", "--bundle", self.bundle))
        self.assertEqual(len(summary["exports"]), 3)
        self.assertEqual(summary["artifact_count"], 4)

    def test_shared_header_claims_are_isolated_and_sizes_are_unique(self):
        header = json.dumps({"__metadata__": {"architecture": "llama"},
                             "w": {"dtype": "F32", "shape": [1], "data_offsets": [0, 4]}}).encode()
        raw = struct.pack("<Q", len(header)) + header + bytes(4)
        (self.project / "shared.safetensors").write_bytes(raw)
        self.config.write_text('''schema_version="2"
[metadata]
artifact_headers=true
[[models]]
id="base"
architecture="llama"
[[models]]
id="tuned"
model_type="other"
[[artifacts]]
id="original"
owner="base"
include=["*.safetensors","shared.safetensors"]
[[artifacts]]
id="adapter"
owner="tuned"
include=["shared.safetensors"]
[[datasets]]
id="training"
name="Training"
owner="base"
[[datasets]]
id="orphan"
name="Other"
''')
        result = self.explain("--fail-on", "MODEL_METADATA_CONFLICT", code=10)
        self.assertEqual(result["estimated_hash_bytes"], len(raw))
        detail = result["explanation"]
        self.assertEqual(detail["unlinked_references"], ["orphan"])
        self.assertEqual(len(detail["overlapping_patterns"][0]["matches"]), 3)
        self.assertEqual([row["estimated_hash_bytes"] for row in detail["models"]], [len(raw)] * 2)
        self.assertEqual(result["warnings_by_code"]["MODEL_METADATA_CONFLICT"], 1)
        with patch("ai_bom_generator.collectors.pipeline.resolve_ownership", wraps=resolve_ownership) as resolve:
            self.invoke("generate", "--bundle", self.bundle)
            resolve.assert_called_once()
        claims = json.loads((self.bundle / "evidence/claims.json").read_text())["claims"]
        observed = [(c["subject"], c["status"]) for c in claims if c["origin"] == "observed" and c["field"] == "model_type"]
        self.assertEqual(sorted(observed), [("base", "reported"), ("tuned", "conflict")])

    def test_list_comparison_preserves_raw_order_and_excludes_unknowns(self):
        (self.project / "config.json").write_text('{"architectures":["A","B"],"license":"MIT"}')
        self.config.write_text('''schema_version="2"
[coverage]
profile="sample"
fields=["architectures","license_declared"]
[metadata]
config_json=true
[[models]]
id="base"
architectures=["B","A"]
license_declared="NOASSERTION"
''')
        summary = json.loads(self.invoke("generate", "--bundle", self.bundle))
        self.assertEqual(summary["coverage"]["satisfied"], 2)
        rows = json.loads((self.bundle / "evidence/claims.json").read_text())["claims"]
        values = {r["origin"]: r["value"] for r in rows if r["field"] == "architectures"}
        self.assertEqual(values, {"declared": ["B", "A"], "parsed": ["A", "B"]})
        self.assertNotIn("MODEL_METADATA_CONFLICT", self.explain()["warnings_by_code"])
        (self.project / "config.json").write_text('{"architectures":["A","C"]}')
        self.assertEqual(self.explain()["warnings_by_code"]["MODEL_METADATA_CONFLICT"], 1)
        changed = json.loads(self.invoke("generate", "--bundle", self.root / "changed"))
        self.assertEqual(changed["coverage"]["conflicted"], 1)

    def test_legacy_explanation_keeps_selection_budgets_and_default_output(self):
        self.config.write_text('schema_version="1"\n[artifacts]\ninclude=["*.bin","a.bin"]\n')
        (self.project / "a.bin").write_bytes(b"abc")
        (self.project / "b.bin").write_bytes(b"def")
        result = self.explain("--max-total-artifact-bytes", "3")
        self.assertEqual(result["explanation"]["models"], [{"id": "root", "artifact_count": 1, "estimated_hash_bytes": 3}])
        self.assertEqual(result["explanation"]["overlapping_patterns"][0]["path"], "a.bin")
        default = json.loads(self.invoke("check", "--json"))
        self.assertNotIn("explanation", default)
        self.assertEqual(default["schema_version"], "ai-bom-check/v1")
        self.assertIn("Overlapping paths   1", self.invoke("check", "--explain"))

    def test_empty_template_and_invalid_discovery_boundaries(self):
        draft = tomllib.loads(self.invoke("init", "--v2", "--multi-model"))
        self.assertEqual(len(draft["models"]), 2)
        (self.project / "only.bin").touch()
        self.invoke("init", "--v2", "--multi-model", code=20)
        for i in range(32):
            (self.project / f"x{i}.bin").touch()
        self.invoke("init", "--v2", "--multi-model", "--output", self.config, code=20)
        self.assertFalse(self.config.exists())
