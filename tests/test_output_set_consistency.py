from contextlib import redirect_stderr, redirect_stdout
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
import tempfile
import unittest

from ai_bom_generator.cli import main


class OutputSetConsistencyTests(unittest.TestCase):
    def invoke(self, *args, expected=0):
        out, err = StringIO(), StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = main(list(map(str, args)))
        self.assertEqual(code, expected, err.getvalue() + out.getvalue())
        return json.loads(out.getvalue()) if out.getvalue() else None

    def test_rehashed_boms_must_describe_the_same_artifact(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            project = root / "project"
            project.mkdir()
            (project / "aibom.toml").write_text(
                'schema_version="1"\n[model]\nname="demo"\n[artifacts]\ninclude=["model.bin"]\n'
            )
            old, new = root / "old", root / "new"
            for folder, content in ((old, b"alpha"), (new, b"bravo")):
                (project / "model.bin").write_bytes(content)
                self.invoke("generate", project, "--format", "cyclonedx-json-1.7",
                            "--format", "spdx-ai", "--output-dir", folder)
                result = self.invoke("verify", folder / "manifest.json", "--json", "--model-directory", project)
                self.assertEqual(result["artifacts_checked"], 1)

            manifest = old / "manifest.json"
            data = json.loads(manifest.read_bytes())
            data["files"].sort(key=lambda item: item.get("format") != "cyclonedx-json-1.7")
            entry = next(item for item in data["files"] if item.get("format") == "spdx-ai")
            replacement = (new / "bom.spdx-ai.json").read_bytes()
            (old / "bom.spdx-ai.json").write_bytes(replacement)
            entry.update(size_bytes=len(replacement), sha256=sha256(replacement).hexdigest())
            manifest.write_text(json.dumps(data))

            result = self.invoke("verify", manifest, "--json", expected=20)
            self.assertEqual(result, {
                "status": "failed", "error": "ARTIFACT_MISMATCH", "role": "bom:spdx-ai",
                "schema_version": "ai-bom-verify/v1", "exit_code": 20,
            })
