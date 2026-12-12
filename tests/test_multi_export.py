from contextlib import redirect_stderr, redirect_stdout
from hashlib import sha256
from io import StringIO
import json
import os
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

from ai_bom_generator.cli import main
from ai_bom_generator.collectors import collect_evidence
from ai_bom_generator.errors import ExporterError
from ai_bom_generator.exporters.registry import EXPORTERS
from ai_bom_generator.hashing.sha256 import sha256_file_snapshot
from ai_bom_generator.validation import SchemaValidationError, validate_with_schema

ROOT = Path(__file__).resolve().parents[1]
CDX = "cyclonedx-json-1.7"
SPDX = "spdx-json-3.0.1"
PREVIEW = "spdx-ai"


class MultiExportTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.work = Path(temp.name).resolve()
        self.project = self.work / "model"
        self.out = self.work / "out"
        shutil.copytree(ROOT / "tests/fixtures/complete-project", self.project)
        self.config = self.project / "aibom.toml"
        self.original = self.config.read_text(encoding="utf-8")
        self.metadata = ('\n[spdx]\ncreator_name="Example"\ncreator_type="Organization"\n'
                         'created="2026-01-01T00:00:00Z"\n')
        self.config.write_text(self.original + self.metadata, encoding="utf-8")

    def invoke(self, *args, expected=0):
        stdout, stderr = StringIO(), StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            code = main(["generate", str(self.project), *map(str, args)])
        self.assertEqual(code, expected, stderr.getvalue())
        return stdout.getvalue()

    def multi(self, *formats, extra=(), expected=0):
        args = [arg for name in formats for arg in ("--format", name)]
        self.assertEqual(self.invoke(*args, "--output-dir", self.out, *extra, expected=expected), "")

    def read(self, name):
        return json.loads((self.out / name).read_text(encoding="utf-8"))

    def snapshot(self):
        return {path.name: path.read_bytes() for path in self.out.iterdir()}

    def test_all_formats_one_collection_and_same_bytes_as_single(self):
        with (
            patch("ai_bom_generator.app.collect_evidence", wraps=collect_evidence) as collect,
            patch("ai_bom_generator.collectors.artifacts.sha256_file_snapshot", wraps=sha256_file_snapshot) as digest,
        ):
            self.multi(CDX, SPDX, PREVIEW)
            collect.assert_called_once()
            digest.assert_called_once()
        summary = self.read("summary.json")
        manifest = self.read("manifest.json")
        validate_with_schema(summary, ROOT / "schemas/aibom-summary-v2.schema.json", "summary v2")
        schema = ROOT / "schemas/aibom-output-manifest-v2.schema.json"
        validate_with_schema(manifest, schema, "manifest v2")
        self.assertEqual(set(summary["bom_paths"]), set(EXPORTERS))
        self.assertEqual(len(manifest["files"]), 5)
        for item in manifest["files"]:
            data = Path(item["path"]).read_bytes()
            self.assertEqual(item["sha256"], sha256(data).hexdigest())
            self.assertEqual(item["size_bytes"], len(data))
            if item["role"] == "bom":
                self.assertEqual(item["path"], summary["bom_paths"][item["format"]])
                path = self.work / "single.json"
                single = json.loads(self.invoke("--format", item["format"], "--output", path,
                                                "--warning-report", self.work / "w.json"))
                self.assertEqual(single["schema_version"], "1")
                self.assertEqual(data, path.read_bytes())
        manifest["files"][1]["format"] = manifest["files"][0]["format"]
        with self.assertRaises(SchemaValidationError):
            validate_with_schema(manifest, schema, "duplicate formats")

    def test_compatible_export_does_not_invoke_preview_or_its_schema(self):
        with patch("ai_bom_generator.exporters.spdx_ai.mapper._validate_spdx_ai_preview", side_effect=AssertionError):
            self.multi(CDX, SPDX)
        graph = self.read("bom.spdx.json")["@graph"]
        self.assertEqual({e["relationshipType"] for e in graph if e["type"] == "Relationship"},
                         {"contains", "hasEvidence"})

    def test_metadata_checked_before_collection_and_timestamp_scoped_to_compatible_format(self):
        self.config.write_text(self.original, encoding="utf-8")
        with patch("ai_bom_generator.app.collect_evidence") as collect:
            self.multi(CDX, SPDX, expected=20)
            self.multi(PREVIEW, CDX, extra=("--document-created", "2026-01-01T00:00:00Z"), expected=20)
            collect.assert_not_called()
        self.assertFalse(self.out.exists())
        self.config.write_text(self.original + self.metadata, encoding="utf-8")
        self.multi(SPDX, CDX, extra=("--document-created", "2026-03-01T10:00:00+09:00"))
        creation = next(x for x in self.read("bom.spdx.json")["@graph"] if x["type"] == "CreationInfo")
        self.assertEqual(creation["created"], "2026-03-01T01:00:00Z")

    def test_invalid_combinations_and_unsafe_paths_do_not_write(self):
        self.multi(CDX, expected=20)
        self.multi(CDX, CDX, expected=20)
        self.multi(CDX, "unsupported", expected=40)
        for option in ("--output", "--summary", "--manifest", "--warning-report"):
            self.multi(CDX, SPDX, extra=(option, self.work / "other"), expected=20)
        self.multi(CDX, SPDX, extra=("--error-report", self.out / "bom.spdx.json"), expected=20)
        self.invoke("--format", CDX, "--format", SPDX, "--output", self.work / "bom",
                    "--warning-report", self.work / "w", expected=20)
        self.assertFalse(self.out.exists())
        self.out = self.project / "nested"
        self.multi(CDX, PREVIEW, expected=20)
        self.assertFalse(self.out.exists())

    def test_symlink_output_rejected_without_overwrite(self):
        self.out.mkdir()
        try:
            (self.out / "bom.spdx.json").symlink_to(self.config)
        except OSError as exc:
            self.skipTest(str(exc))
        self.multi(CDX, SPDX, expected=20)
        self.assertFalse((self.out / "bom.cdx.json").exists())
        self.assertEqual(self.config.read_text(encoding="utf-8"), self.original + self.metadata)

    def test_second_export_and_commit_failures_restore_previous_set(self):
        self.multi(CDX, PREVIEW)
        previous = self.snapshot()
        with patch("ai_bom_generator.exporters.spdx_ai.mapper._validate_spdx_ai_preview",
                   side_effect=ExporterError("bad preview", "exporter")):
            self.multi(CDX, PREVIEW, expected=40)
        self.assertEqual(previous, self.snapshot())
        replace = os.replace
        def fail_manifest_once(source, dest):
            if Path(dest) == self.out / "manifest.json" and not getattr(fail_manifest_once, "failed", False):
                fail_manifest_once.failed = True
                raise OSError("blocked manifest replacement")
            replace(source, dest)
        with patch("ai_bom_generator.reporting.json_writer.os.replace", side_effect=fail_manifest_once):
            self.multi(CDX, PREVIEW, expected=70)
        self.assertEqual(previous, self.snapshot())

    def test_warning_failure_commits_every_output(self):
        self.config.write_text('schema_version="1"\n', encoding="utf-8")
        self.multi(CDX, PREVIEW, extra=("--fail-on", "MISSING_ARTIFACT_SELECTION"), expected=10)
        self.assertEqual(self.read("summary.json")["exit_code"], 10)
        self.assertEqual(self.read("manifest.json")["status"], "committed")
        self.assertEqual(len(self.read("manifest.json")["files"]), 4)

    def test_standard_fields_preserve_evidence_boundaries(self):
        self.config.write_text(self.original.replace(
            "[model]", '[model]\ntask="classification"\nmodel_architecture="Example"\n'
            'architecture_family="Transformer"\ndomain="vision"\nlimitation="Synthetic"'
        ) + self.metadata + '\n[[dependencies]]\npath="uv.lock"\n', encoding="utf-8")
        digest = "a" * 64
        (self.project / "uv.lock").write_text(
            '[[package]]\nname="Sample_Pkg"\nversion="1.2"\nsource={registry="https://pypi.org/simple"}\n'
            'wheels=[{url="https://example.invalid/pkg.whl",hash="sha256:' + digest + '"},'
            '{url="https://example.invalid/alt.whl?token=private-value",hash="sha256:' + digest + '"}]\n'
            '[[package]]\nname="private"\nversion="1"\nsource={registry="https://example.invalid/simple"}\n',
            encoding="utf-8",
        )
        self.multi(CDX, SPDX)
        bom = self.read("bom.cdx.json")
        model = bom["metadata"]["component"]
        self.assertEqual(model["version"], "0.1.0")
        self.assertEqual(model["externalReferences"][0]["url"], "MODEL_CARD.md")
        self.assertEqual(model["modelCard"]["modelParameters"], {
            "task": "classification", "architectureFamily": "Transformer", "modelArchitecture": "Example",
        })
        libraries = [item for item in bom["components"] if item["type"] == "library"]
        self.assertEqual([x["purl"] for x in libraries if "purl" in x], ["pkg:pypi/sample-pkg@1.2"])
        package = next(x for x in libraries if x["name"] == "sample-pkg")
        self.assertNotIn("hashes", package)
        self.assertEqual(package["externalReferences"], [{
            "type": "distribution", "url": "https://example.invalid/pkg.whl",
            "hashes": [{"alg": "SHA-256", "content": digest}],
        }])
        graph = self.read("bom.spdx.json")["@graph"]
        ai = next(x for x in graph if x["type"] == "ai_AIPackage")
        self.assertEqual(ai["ai_domain"], ["vision"])
        self.assertEqual(ai["ai_limitation"], "Synthetic")
        ids = [i["identifier"] for x in graph for i in x.get("externalIdentifier", [])]
        self.assertEqual(ids, ["pkg:pypi/sample-pkg@1.2"])
        self.assertNotIn("private-value", json.dumps([bom, graph]))

    def test_parallel_batches_preserve_output_and_abort_on_size_change(self):
        from ai_bom_generator.hashing.sha256 import FileHashSnapshot

        self.config.write_text(
            self.original.replace("models/model.safetensors", "models/*.safetensors") + self.metadata,
            encoding="utf-8",
        )
        for i in range(7):
            (self.project / f"models/{i}.safetensors").write_bytes(bytes([i]))
        self.multi(CDX, SPDX)
        before = self.snapshot()
        with patch("ai_bom_generator.collectors.artifacts.sha256_file_snapshot", wraps=sha256_file_snapshot) as digest:
            self.multi(CDX, SPDX, extra=("--hash-workers", "4"))
            self.assertEqual(digest.call_count, 8)
        for name in ("bom.cdx.json", "bom.spdx.json", "warnings.json"):
            self.assertEqual(self.snapshot()[name], before[name])
        previous = self.snapshot()
        with patch("ai_bom_generator.collectors.artifacts.sha256_file_snapshot",
                   return_value=FileHashSnapshot(500, "a" * 64)):
            self.multi(CDX, SPDX, extra=("--hash-workers", "2"), expected=30)
        for value in ("0", "5"):
            self.multi(CDX, SPDX, extra=("--hash-workers", value), expected=20)
        self.assertEqual(self.snapshot(), previous)
