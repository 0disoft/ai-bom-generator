from contextlib import redirect_stderr, redirect_stdout
from hashlib import sha256
from io import BytesIO, StringIO
import json
from pathlib import Path
from struct import pack
import tempfile
import unittest
from unittest.mock import patch

from ai_bom_generator.cli import main
from ai_bom_generator.collectors.model_metadata import _front_matter
from ai_bom_generator.hashing import sha256_file_snapshot


def safe_file():
    header = json.dumps({
        "__metadata__": {"model_type": "llama", "quantization": "int8", "ignore": "hidden-field"},
        "hidden-tensor": {"dtype": "F32", "shape": [1], "data_offsets": [0, 4]},
    }).encode()
    return pack("<Q", len(header)) + header + bytes(4)


def string(value):
    return pack("<Q", len(value)) + value


def gguf_file(version=3):
    header = (
        pack("<4sIQQ", b"GGUF", version, 1, 4)
        + string(b"tokenizer.ggml.tokens") + pack("<IIQ", 9, 8, 1) + string(b"hidden-token")
        + string(b"general.architecture") + pack("<I", 8) + string(b"llama")
        + string(b"general.quantization_version") + pack("<II", 4, 2)
        + string(b"general.file_type") + pack("<II", 4, 0)
        + string(b"hidden-tensor") + pack("<IQIQ", 1, 1, 0, 0)
    )
    return header + bytes(-len(header) % 32) + bytes(4)


class ModelMetadataTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.out = Path(temp.name) / "out"
        self.root = Path(temp.name) / "project"
        self.root.mkdir()
        self.safe = self.root / "a.safetensors"
        self.gguf = self.root / "b.gguf"
        self.safe.write_bytes(safe_file())
        self.gguf.write_bytes(gguf_file())
        self.card = self.root / "MODEL_CARD.md"
        self.card.write_text("---\nlicense: MIT\nbase_model: [sample]\n---\nhidden-body", encoding="utf-8")
        self.local = self.root / "config.json"
        self.local.write_text('{"model_type":"mistral","architectures":["Example"],"extra":"hidden-config"}')
        self.configure("model_card=true\nconfig_json=true\nartifact_headers=true")

    def configure(self, switches):
        (self.root / "aibom.toml").write_text(
            'schema_version="1"\n[model]\nname="demo"\nmodel_type="llama"\n'
            '[artifacts]\ninclude=["*.safetensors","*.gguf"]\n'
            '[spdx]\ncreator_name="Example"\ncreator_type="Organization"\ncreated="2026-01-01T00:00:00Z"\n'
            + ("[metadata]\n" + switches if switches else ""), encoding="utf-8",
        )

    def run_cli(self, command, *extra, expected=0):
        args = [command, str(self.root)]
        if command == "check":
            args += ["--json"]
        else:
            args += ["--format", "cyclonedx-json-1.7", "--format", "spdx-ai", "--format",
                     "spdx-json-3.0.1", "--output-dir", str(self.out)]
        stdout, stderr = StringIO(), StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            code = main(args + list(extra))
        self.assertEqual(code, expected, stderr.getvalue())
        if command == "check":
            return json.loads(stdout.getvalue())

    def read(self, name):
        return json.loads((self.out / name).read_bytes())

    def claims(self):
        properties = self.read("bom.cdx.json")["metadata"]["component"]["properties"]
        return next((json.loads(x["value"]) for x in properties if x["name"] == "ai-bom:model-evidence"), [])

    def test_default_and_independent_controls(self):
        self.configure("")
        with patch("ai_bom_generator.collectors.model_metadata.open_binary_nofollow", side_effect=AssertionError):
            self.run_cli("check")
            self.run_cli("generate")
        self.assertFalse(self.claims())
        self.configure("model_card=true")
        self.run_cli("generate")
        self.assertEqual({c["source"]["path"] for c in self.claims()}, {"aibom.toml", "MODEL_CARD.md"})
        self.configure('config_json="true"')
        self.run_cli("check", expected=20)

    def test_all_formats_retain_claims_and_conflicts_without_private_fields(self):
        args = ("--fail-on", "MODEL_METADATA_CONFLICT")
        with patch("ai_bom_generator.collectors.artifacts.sha256_file_snapshot", side_effect=AssertionError):
            report = self.run_cli("check", *args, expected=10)
        self.assertEqual(report["warnings_by_code"], {"MODEL_METADATA_CONFLICT": 1})
        self.run_cli("generate", *args, "--hash-workers", "2", expected=10)
        claims = self.claims()
        for filename in ("bom.spdx-ai.json", "bom.spdx.json"):
            item = next(x for x in self.read(filename)["@graph"] if "aiBom:modelEvidence" in x or x["type"] == "ai_AIPackage")
            fields = json.loads(item["comment"]) if filename == "bom.spdx.json" else item
            self.assertEqual(fields["aiBom:modelEvidence"], claims)
        types = [c for c in claims if c["field"] == "model_type"]
        self.assertEqual(len(types), 4)
        self.assertEqual({c["origin"] for c in types}, {"declared", "observed", "parsed"})
        self.assertEqual({c["value"] for c in types}, {"mistral", "llama"})
        self.assertEqual({c["status"] for c in types}, {"conflict"})
        values = {c["field"]: c["value"] for c in claims}
        for key, value in {"format_version": "3", "ggml_type_ids": "0", "dtypes": "F32",
                           "tensor_count": "1", "quantization_version": "2", "license_declared": "MIT",
                           "architectures": "Example", "base_model": "sample"}.items():
            self.assertEqual(values[key], value)
        for path in self.out.glob("*.json"):
            self.assertNotIn(b"hidden-", path.read_bytes())
        self.run_cli("generate")
        self.assertEqual(claims, self.claims())

    def test_invalid_headers_keep_hashes_and_no_partial_claims(self):
        self.configure("artifact_headers=true")
        self.safe.write_bytes(pack("<Q", 2**63))
        self.gguf.write_bytes(gguf_file()[:-4])
        report = self.run_cli("check", "--warnings", "fail", expected=10)
        self.assertEqual(report["warnings_by_code"], {"MODEL_METADATA_LIMIT_EXCEEDED": 1, "MODEL_METADATA_INVALID": 1})
        self.run_cli("generate")
        self.assertFalse(any(c["origin"] == "observed" for c in self.claims()))
        for path in (self.safe, self.gguf):
            self.assertIn(sha256(path.read_bytes()).hexdigest(), json.dumps(self.read("bom.cdx.json")))

    def test_changed_artifact_after_hash_is_not_combined_with_new_header(self):
        self.configure("artifact_headers=true")

        def swap(path):
            result = sha256_file_snapshot(path)
            if path == self.safe:
                path.unlink()
                path.write_bytes(safe_file().replace(b"llama", b"other"))
            return result

        with patch("ai_bom_generator.collectors.artifacts.sha256_file_snapshot", side_effect=swap):
            self.run_cli("generate", "--fail-on", "MODEL_METADATA_INVALID", expected=10)
        self.assertNotIn(self.safe.name, {c["source"]["path"] for c in self.claims()})

    def test_card_boundary_and_invalid_local_inputs(self):
        data = BytesIO(b"---\nlicense: MIT\n---\nbody")
        self.assertEqual(_front_matter(data), {"license": "MIT"})
        self.assertEqual(data.read(), b"body")
        self.configure("model_card=true\nconfig_json=true")
        self.local.write_text('{"model_type":"a","model_type":"b"}')
        for body in ("license: &x MIT\nother: *x", "license: A\nlicense: B", "license: !custom test"):
            self.card.write_text("---\n" + body + "\n---\n")
            self.assertEqual(self.run_cli("check")["warnings_by_code"], {"MODEL_METADATA_INVALID": 2})
        self.card.write_bytes(b"---\n" + b"x" * 65536)
        self.local.write_bytes(b" " * (1024**2 + 1))
        self.assertEqual(self.run_cli("check")["warnings_by_code"], {"MODEL_METADATA_LIMIT_EXCEEDED": 2})

    def test_local_symlink_and_masking(self):
        self.configure("config_json=true")
        self.local.write_text('{"base_model":"sample?token=hidden-value"}')
        for mode in ("strict", "off"):
            self.run_cli("generate", "--redaction", mode)
            self.assertNotIn("hidden-value", json.dumps(self.claims()))
            self.assertIn("REDACTED", json.dumps(self.claims()))
        self.local.unlink()
        self.local.symlink_to(self.card)
        with patch("ai_bom_generator.collectors.model_metadata.open_binary_nofollow", side_effect=AssertionError):
            self.assertEqual(self.run_cli("check")["warnings_by_code"], {"MODEL_METADATA_INVALID": 1})

    def test_run_budget_is_ordered_and_bounded(self):
        self.configure("artifact_headers=true")
        self.gguf.write_bytes(gguf_file(2))
        with patch("ai_bom_generator.collectors.model_metadata.TOTAL_HEADER_BYTES", len(safe_file()) - 4):
            self.assertEqual(self.run_cli("check")["warnings_by_code"], {"MODEL_METADATA_LIMIT_EXCEEDED": 1})
            self.run_cli("generate", "--hash-workers", "2")
            self.assertNotIn("b.gguf", {c["source"]["path"] for c in self.claims()})
        self.run_cli("generate")
        self.assertIn("2", [c["value"] for c in self.claims() if c["field"] == "format_version"])

    def test_headers_reject_ambiguous_and_truncated_inputs(self):
        self.configure("artifact_headers=true")
        for raw in (b'{"x":1,"x":2}', b'{"t":{"dtype":"F32","shape":[2],"data_offsets":[0,4]}}'):
            self.safe.write_bytes(pack("<Q", len(raw)) + raw + bytes(4))
            self.gguf.write_bytes(gguf_file(99))
            self.assertEqual(self.run_cli("check")["warnings_by_code"], {"MODEL_METADATA_INVALID": 2})
        self.safe.write_bytes(safe_file())
        self.gguf.write_bytes(pack("<4sIQQ", b"GGUF", 3, 0, 1) + string(b"array") + pack("<IIQ", 9, 8, 2**63))
        self.assertEqual(self.run_cli("check")["warnings_by_code"], {"MODEL_METADATA_LIMIT_EXCEEDED": 1})
