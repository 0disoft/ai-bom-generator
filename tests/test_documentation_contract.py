from pathlib import Path
import json
import re
import subprocess
import tomllib
import unittest

import yaml

from ai_bom_generator import __version__
from ai_bom_generator.exporters.registry import EXPORTERS


ROOT = Path(__file__).resolve().parents[1]


class DocumentationContractTests(unittest.TestCase):
    def test_security_support_tracks_current_minor(self):
        project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
        minor = ".".join(project["version"].split(".")[:2]) + ".x"
        policy = (ROOT / "SECURITY.md").read_text(encoding="utf-8")
        supported = re.findall(r"^\|\s*([^|]+?)\s*\|\s*Yes\s*\|$", policy, re.MULTILINE)
        self.assertEqual(supported, [minor], "Security support must match the current minor line")

    def test_inventory_covers_tracked_markdown_without_promoting_proposals(self):
        inventory = json.loads((ROOT / "docs/document-status.json").read_text(encoding="utf-8"))
        entries = inventory["documents"]
        paths = [entry["path"] for entry in entries]
        self.assertEqual(len(paths), len(set(paths)))
        tracked = subprocess.run(["git", "ls-files", "*.md"], cwd=ROOT, text=True,
                                 capture_output=True, check=True, timeout=10).stdout.splitlines()
        self.assertEqual(set(paths), {p for p in tracked if not p.startswith(".llmnav/")})
        for entry in entries:
            text = (ROOT / entry["path"]).read_text(encoding="utf-8")
            if entry["kind"] in {"template", "proposal"}:
                self.assertIn("Status: Draft", text)
            elif entry["kind"] != "historical-note":
                self.assertNotIn("Status: Draft", text, entry["path"])
                self.assertNotIn("UNASSIGNED", text, entry["path"])

    def test_config_required_properties_and_runtime_schema_match(self):
        source = json.loads((ROOT / "schemas/aibom-config-v1.schema.json").read_text(encoding="utf-8"))
        runtime = json.loads((ROOT / "src/ai_bom_generator/config/schema/aibom-config-v1.schema.json").read_text(encoding="utf-8"))
        self.assertEqual(source, runtime)
        doc = (ROOT / "docs/contracts/config-v1.md").read_text(encoding="utf-8")
        required = doc.split("## Required Properties\n", 1)[1].split("## Sections\n", 1)[0]
        self.assertEqual(set(re.findall(r"^- `([^`]+)`", required, re.MULTILINE)), set(source["required"]))

    def test_action_documentation_matches_all_metadata_inputs_and_outputs(self):
        action = yaml.safe_load((ROOT / "action.yml").read_text(encoding="utf-8"))
        doc = (ROOT / "docs/github-action/inputs-and-outputs.md").read_text(encoding="utf-8")
        inputs = doc.split("## Inputs\n", 1)[1].split("## Outputs\n", 1)[0]
        outputs = doc.split("## Outputs\n", 1)[1].split("## Review Blockers\n", 1)[0]
        for key, section in [("inputs", inputs), ("outputs", outputs)]:
            self.assertEqual(set(re.findall(r"^- `([^`]+)`", section, re.MULTILINE)), set(action[key]))
        self.assertEqual(action["branding"], {"icon": "package", "color": "blue"})

    def test_guides_reference_the_action_toolchain_declaration(self):
        for name in ("product/02-spec.md", "github-action/README.md",
                     "github-action/action-contract.md", "ops/ci.md"):
            text = (ROOT / "docs" / name).read_text(encoding="utf-8")
            self.assertIn("`action.yml`", text, name)
            self.assertNotRegex(text, r"\buv\s+`?\d+\.\d+\.\d+", name)

    def test_current_formats_and_package_versions_do_not_drift(self):
        for path in ["README.md", "docs/cli/command-contract.md", "docs/github-action/inputs-and-outputs.md",
                     "docs/product/02-spec.md", "docs/product/01-roadmap.md"]:
            doc = (ROOT / path).read_text(encoding="utf-8")
            for value in EXPORTERS:
                self.assertIn(value, doc, path)
        project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
        lock = tomllib.loads((ROOT / "uv.lock").read_text(encoding="utf-8"))
        package = next(p for p in lock["package"] if p["name"] == project["name"])
        self.assertEqual(project["version"], package["version"])
        self.assertEqual(project["version"], __version__)
