from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
from pathlib import Path
from struct import pack
import tempfile
import unittest

from ai_bom_generator.cli import main


class HeaderLimitTests(unittest.TestCase):
    def invoke(self, *args, expected=0):
        out, err = StringIO(), StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = main(list(map(str, args)))
        self.assertEqual(code, expected, err.getvalue() + out.getvalue())
        return json.loads(out.getvalue()) if out.getvalue() else None

    def test_header_cap_limits_evidence_but_preserves_all_artifacts(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            project = root / "model"
            project.mkdir()
            (project / "aibom.toml").write_text(
                'schema_version="1"\n[model]\nname="demo"\nmodel_type="llama"\n'
                '[artifacts]\ninclude=["shard-06*.safetensors","shard-*.safetensors"]\n'
                '[metadata]\nartifact_headers=true\n'
            )
            names = [f"shard-{i:03}.safetensors" for i in range(65)]
            for count in (64, 65):
                for i in reversed(range(count)):
                    header = json.dumps({
                        "__metadata__": {"model_type": "llama" if i < 64 else "mistral"},
                        "x": {"dtype": "F32", "shape": [1], "data_offsets": [0, 4]},
                    }).encode()
                    (project / names[i]).write_bytes(pack("<Q", len(header)) + header + pack("<f", i))

                limit = "MODEL_METADATA_LIMIT_EXCEEDED"
                expected = 10 if count > 64 else 0
                check = self.invoke("check", project, "--json", "--fail-on", limit, expected=expected)
                self.assertEqual(check["artifact_count"], count)
                self.assertEqual(check["warnings_by_code"], {limit: 1} if count > 64 else {})
                if count > 64:
                    self.assertEqual(check["warnings"][0]["object_id"], names[64])

                for workers in ("1", "4"):
                    with self.subTest(count=count, workers=workers):
                        out = root / f"out-{count}-{workers}"
                        self.invoke("generate", project, "--output-dir", out, "--format", "cyclonedx-json-1.7",
                                    "--format", "spdx-ai", "--hash-workers", workers, "--fail-on", limit, expected=expected)
                        summary = json.loads((out / "summary.json").read_bytes())
                        self.assertEqual(summary["warnings"], check["warnings"])
                        verified = self.invoke("verify", out / "manifest.json", "--json", "--model-directory", project)
                        self.assertEqual(verified["artifacts_checked"], count)
                        bom = json.loads((out / "bom.cdx.json").read_bytes())
                        props = bom["metadata"]["component"]["properties"]
                        claims = json.loads(next(p["value"] for p in props if p["name"] == "ai-bom:model-evidence"))
                        observed = [c for c in claims if c["origin"] == "observed"]
                        self.assertEqual({c["source"]["path"] for c in observed}, set(names[:64]))
                        self.assertEqual({c["value"] for c in observed if c["field"] == "model_type"}, {"llama"})
