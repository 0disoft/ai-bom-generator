from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from ai_bom_generator.cli import main
from ai_bom_generator.hashing import sha256_file_snapshot

HEADER = '''schema_version="2"
[spdx]
creator_name="Example"
creator_type="Organization"
created="2026-01-01T00:00:00Z"
'''
FORMATS = ("--format", "cyclonedx-json-1.7", "--format", "spdx-ai", "--format", "spdx-json-3.0.1")
LINK = ("--link", "tuned:derived-from:base")


def model(name):
    return f'''[[models]]
id="{name}"
name="{name}"
[[artifacts]]
id="{name}-weights"
owner="{name}"
include=["{name}.bin"]
'''


class IncrementalTests(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name).resolve()
        self.project = self.root / "project"
        self.project.mkdir()
        self.config = self.project / "aibom.toml"
        self.cache = self.root / "cache"
        self.cached = ("--cache-dir", self.cache)
        self.a = self.root / "a"
        self.b = self.root / "b"
        self.output = self.root / "merged"
        for name in ("base", "tuned"):
            (self.project / f"{name}.bin").write_bytes(name.encode())

    def cli(self, *args, code=0):
        out, err = StringIO(), StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            actual = main(list(map(str, args)))
        self.stderr = err.getvalue()
        self.assertEqual(actual, code, self.stderr + out.getvalue()[:300])
        return json.loads(out.getvalue()) if out.getvalue() else {}

    def generate(self, output, config, *flags, code=0):
        self.config.write_text(HEADER + config, encoding="utf-8")
        return self.cli("generate", self.project, "--bundle", output, *flags, code=code)

    def test_cache_rehashes_bytes_and_only_rebuilds_changed_subject(self):
        config = model("base") + model("tuned")
        first = self.generate(self.a, config, *self.cached, *FORMATS)
        self.assertIn("reused=0 built=6", self.stderr)
        with patch("ai_bom_generator.collectors.artifacts.sha256_file_snapshot", wraps=sha256_file_snapshot) as hashed:
            second = self.generate(self.b, config, *self.cached, *FORMATS, "--hash-workers", "2")
            self.assertEqual(hashed.call_count, 2)
        self.assertIn("reused=6 built=0", self.stderr)
        self.assertEqual(second["evidence_id"], first["evidence_id"])
        artifact = self.project / "base.bin"
        st = artifact.stat()
        artifact.write_bytes(b"edit")
        os.utime(artifact, ns=(st.st_atime_ns, st.st_mtime_ns))
        changed = self.generate(self.output, config, *self.cached, *FORMATS)
        self.assertIn("reused=3 built=3", self.stderr)
        self.assertNotEqual(changed["evidence_id"], first["evidence_id"])
        clean = self.root / "full"
        self.assertEqual(self.generate(clean, config, *FORMATS), changed)
        for entry in changed["exports"]:
            self.assertEqual((self.output / entry["path"]).read_bytes(), (clean / entry["path"]).read_bytes())
        verified = self.cli("verify", self.output, "--model-directory", self.project, "--json")
        self.assertEqual(verified["artifacts_checked"], 2)

    def test_document_metadata_corruption_and_forced_refresh(self):
        config = model("base")
        self.generate(self.a, config, *self.cached, *FORMATS)
        self.generate(self.b, config, *self.cached, *FORMATS, "--document-created", "2026-02-01T00:00:00Z")
        self.assertIn("reused=2 built=1", self.stderr)
        for entry in self.cache.glob("*.json"):
            entry.write_text("broken")
        self.generate(self.output, config, *self.cached, *FORMATS)
        self.assertIn("reused=0 built=3", self.stderr)
        self.generate(self.root / "forced", config, *self.cached, *FORMATS, "--refresh-cache")
        self.assertIn("reused=0 built=3", self.stderr)

    def test_cache_boundaries_and_failed_cache_write(self):
        for flags in (("--refresh-cache",), ("--cache-dir", self.project / "cache"),
                      ("--cache-dir", self.a), (*self.cached, "--redaction", "off")):
            self.generate(self.a, model("base"), *flags, code=20)
        self.assertFalse(self.a.exists())
        with patch("ai_bom_generator.bundle.cache.write_json_file", side_effect=OSError):
            self.generate(self.b, model("base"), *self.cached)
        self.assertIn("cache_write_errors=1", self.stderr)
        self.assertEqual(self.cli("verify", self.b, "--json")["status"], "verified")

    def test_composition_matches_full_collection_and_retains_crosswalk(self):
        self.generate(self.a, model("base"), *FORMATS)
        self.generate(self.b, model("tuned"), *FORMATS)
        first = self.cli("compose", self.a, self.b, *LINK, "--output", self.output)
        reverse = self.cli("compose", self.b, self.a, *LINK, "--output", self.root / "reverse")
        self.assertEqual(first, reverse)
        self.assertEqual(len(first["exports"]), 6)
        full = self.root / "full"
        config = model("base") + model("tuned") + '[[relationships]]\nfrom="tuned"\nto="base"\ntype="derived-from"\n'
        self.assertEqual(self.generate(full, config, *FORMATS)["evidence_id"], first["evidence_id"])
        self.assertEqual((full / "reports/identities.json").read_bytes(), (self.output / "reports/identities.json").read_bytes())
        result = self.cli("verify", self.output, "--model-directory", self.project, "--json")
        self.assertEqual(result["artifacts_checked"], 2)
        impact = self.cli("impact", self.output, "--changed", "base-weights", "--json")
        self.assertEqual(impact["nodes"][-1]["path"], ["base-weights", "base", "tuned"])
        self.assertEqual(self.cli("diff", full, self.output, "--detailed", "--json")["changes"], [])

    def test_conflicts_cycles_and_invalid_inputs_never_publish(self):
        self.generate(self.a, model("base"))
        self.generate(self.b, model("tuned"))
        for inputs in ((self.a, self.a), (self.a, self.b, "--link", "bad"),
                       (self.a, self.b, *LINK, "--link", "base:derived-from:tuned"),
                       (self.a, self.b, "--link", "tuned:derived-from:missing")):
            self.cli("compose", *inputs, "--output", self.output, code=20)
            self.assertFalse(self.output.exists())
        self.cli("compose", self.a, self.b, "--output", self.a / "inside", code=20)
        self.cli("compose", self.a, self.b, "--output", self.a, code=20)
        (self.b / "evidence/claims.json").write_text("{}")
        self.cli("compose", self.a, self.b, "--output", self.output, code=20)
        self.assertFalse(self.output.exists())
        self.assertEqual(self.cli("verify", self.a, "--json")["status"], "verified")

    def test_conflicting_artifact_bytes_and_blocked_source(self):
        self.generate(self.a, model("base"))
        (self.project / "base.bin").write_bytes(b"edit")
        self.generate(self.b, model("tuned").replace("tuned.bin", "base.bin"))
        self.cli("compose", self.a, self.b, "--output", self.output, code=20)
        self.assertFalse(self.output.exists())
        blocked = self.root / "blocked"
        self.generate(blocked, model("tuned").replace("tuned.bin", "missing.bin"), "--warnings", "fail", code=10)
        result = self.cli("compose", self.a, blocked, "--output", self.output, code=10)
        self.assertEqual(result["policy"]["decision"], "blocked")
        self.assertTrue(result["matched_warning_ids"])
        self.assertEqual(self.cli("verify", self.output, "--json")["status"], "verified")

    def test_shared_generation_context_is_deduplicated_or_rejected(self):
        marker = self.project / ".git"
        marker.mkdir()
        head = marker / "HEAD"
        head.write_text("a" * 40 + "\n")
        self.generate(self.a, model("base"))
        self.generate(self.b, model("tuned"))
        self.cli("compose", self.a, self.b, "--output", self.output)
        records = json.loads((self.output / "evidence/observations.json").read_text())["observations"]
        self.assertEqual(sum(row["kind"] == "git" for row in records), 1)
        head.write_text("b" * 40 + "\n")
        self.generate(self.root / "new", model("tuned"))
        self.cli("compose", self.a, self.root / "new", "--output", self.root / "invalid", code=20)
        self.assertIn("INCOMPATIBLE_CONTEXT", self.stderr)

    def test_shared_packages_hashed_once_and_revision_is_format_local(self):
        from ai_bom_generator.bundle import cache
        from ai_bom_generator.domain.dependency import DependencyPackage

        config = model("base") + model("tuned") + '[[dependencies]]\nid="deps"\npath="requirements.txt"\ntype="pip"\n'
        for name in ("base", "tuned"):
            config += f'[[relationships]]\nfrom="{name}"\nto="deps"\ntype="depends-on"\n'
        deps = self.project / "requirements.txt"
        deps.write_text("example==1.0\n")
        with patch.object(cache, "_component", wraps=cache._component) as encode:
            self.generate(self.a, config, *self.cached, *FORMATS)
            packages = [call.args[0] for call in encode.call_args_list if isinstance(call.args[0], DependencyPackage)]
            self.assertEqual([p.name for p in packages], ["example"])
        with patch.dict(cache.REVISIONS, {"spdx-ai": cache.REVISIONS["spdx-ai"] + 1}):
            self.generate(self.b, config, *self.cached, *FORMATS)
            self.assertIn("reused=4 built=2", self.stderr)
            deps.write_text("example==2.0\n")
            self.generate(self.output, config, *self.cached, *FORMATS)
            self.assertIn("reused=0 built=6", self.stderr)

    def plan(self, extra=""):
        path = self.root / "release.toml"
        path.write_text('schema_version="1"\n[[sources]]\nid="encoder"\npath="a"\n'
                        '[[sources]]\nid="decoder"\npath="b"\n' + extra, encoding="utf-8")
        return path

    def test_namespaced_legacy_ids_and_artifacts_are_order_independent(self):
        for bundle, file in ((self.a, "base"), (self.b, "tuned")):
            self.config.write_text(f'schema_version="1"\n[model]\nname="root"\n[artifacts]\ninclude=["{file}.bin"]\n'
                                   '[[datasets]]\nname="weights"\nlicense_declared="MIT"\n')
            self.cli("generate", self.project, "--bundle", bundle)
        left, right = ("--source", f"encoder={self.a}"), ("--source", f"decoder={self.b}")
        link = ("--link", "decoder.root:derived-from:encoder.root")
        preview = self.cli("compose", *left, *right, *link, "--dry-run", "--output", self.output)
        self.assertFalse(self.output.exists())
        summary = self.cli("compose", *right, *left, *link, "--report", "--output", self.output)
        self.assertEqual(preview["summary"], summary)
        self.assertEqual(json.loads((self.output / "reports/composition.json").read_bytes()), preview)
        self.assertNotIn("composition.json", (self.output / "manifest.json").read_text())
        self.assertNotIn(str(self.root), json.dumps(preview))
        self.assertEqual(preview["sources"][0]["nodes"]["datasets-0"], "decoder-datasets-0")
        result = self.cli("verify", self.output, "--model-directory", self.project, "--json")
        self.assertEqual(result["artifacts_checked"], 2)
        impact = self.cli("impact", self.output, "--changed", "encoder-weights", "--json")
        self.assertEqual(impact["nodes"][-1]["path"], ["encoder-weights", "encoder-root", "decoder-root"])
        self.cli("compose", self.a, self.b, "--dry-run", code=20)
        self.assertIn("DUPLICATE_ID", self.stderr)

    def test_plan_shared_declarations_and_all_projection_formats(self):
        (self.project / "requirements.txt").write_text("example==1.0\n")
        config = model("base") + ('[[datasets]]\nid="data"\nowner="base"\nname="base"\nlicense_declared="MIT"\n'
                                  '[[dependencies]]\nid="deps"\nowner="base"\npath="requirements.txt"\ntype="pip"\n')
        self.generate(self.a, config, *FORMATS)
        self.generate(self.b, config.replace("base.bin", "tuned.bin"), *FORMATS)
        plan = self.plan('[[shared]]\nid="common"\nmembers=["encoder.data","decoder.data"]\n'
                         '[[links]]\nfrom="decoder.base"\ntype="derived-from"\nto="encoder.base"\n')
        report = self.cli("compose", "--plan", plan, "--dry-run")
        self.assertEqual([s["nodes"]["data"] for s in report["sources"]], ["common", "common"])
        self.assertEqual(report["shared"], ["common"])
        self.assertEqual(report["summary"], self.cli("compose", "--plan", plan, "--output", self.output))
        self.assertFalse((self.output / "reports/composition.json").exists())
        self.cli("verify", self.output, "--model-directory", self.project, "--json")
        graph = json.loads((self.output / "evidence/graph.json").read_bytes())
        self.assertEqual(sum(n["kind"] == "datasets" for n in graph["components"]), 1)
        self.assertEqual({r["from"] for r in graph["relationships"] if r["to"] == "common"},
                         {"decoder-base", "encoder-base"})
        records = json.loads((self.output / "evidence/observations.json").read_bytes())["observations"]
        self.assertEqual([r["references"] for r in records if r["kind"] == "dependency"],
                         [["decoder-deps", "encoder-deps"]])
        for export in report["summary"]["exports"]:
            data = json.loads((self.output / export["path"]).read_bytes())
            if "components" in data:
                self.assertEqual(data["metadata"]["component"]["name"], "base")
                refs = [r for r in data["components"] if r["type"] == "data"]
            elif data.get("aiBom:format"):
                refs = [r for r in data["@graph"] if r["type"] == "aiBom_Reference"]
            else:
                doc = next(n for n in data["@graph"] if n["type"] == "SpdxDocument")
                refs = json.loads(doc["comment"])["declaredReferences"]
            self.assertEqual({r["name"] for r in refs}, {"common", export["subject"].split("-")[0] + "-deps"})

    def test_replacement_pins_and_change_preview(self):
        self.generate(self.a, model("base"))
        original = self.generate(self.b, model("tuned"))
        plan = self.plan()
        initial = self.cli("compose", "--plan", plan, "--output", self.output)
        changed = self.root / "updated"
        (self.project / "tuned.bin").write_bytes(b"new")
        self.generate(changed, model("tuned"))
        args = ("--plan", plan, "--replace", f"decoder={changed}")
        preview = self.cli("compose", *args, "--dry-run", "--baseline", self.output)
        self.assertEqual(preview["comparison"]["previous"], initial["evidence_id"])
        self.assertEqual(preview["comparison"]["counts"], {"content-changed": 1})
        self.assertEqual([r["id"] for r in preview["sources"] if r["replaced"]], ["decoder"])
        self.assertEqual(preview["summary"], self.cli("compose", *args, "--output", self.root / "new"))
        self.plan(f'evidence_id="{original["evidence_id"]}"\n')
        self.assertEqual(self.cli("compose", "--plan", plan, "--dry-run")["summary"], initial)
        self.cli("compose", *args, "--dry-run", code=20)
        self.assertIn("SOURCE_PIN_MISMATCH", self.stderr)

    def test_plan_rejects_ambiguous_or_unverified_sharing(self):
        self.generate(self.a, model("base"))
        self.generate(self.b, model("base").replace("base.bin", "tuned.bin"))
        for members, reason in [('["encoder.base","decoder.base"]', "CANNOT_SHARE_MODEL"),
                                ('["encoder.base-weights","decoder.base-weights"]', "SHARED_MISMATCH"),
                                ('["encoder.unknown","decoder.base-weights"]', "UNKNOWN_SHARED_MEMBER")]:
            plan = self.plan(f'[[shared]]\nid="shared"\nmembers={members}\n')
            self.cli("compose", "--plan", plan, "--output", self.output, "--report", code=20)
            self.assertIn(reason, self.stderr)
            self.assertFalse(self.output.exists())
        plan = self.plan()
        for args in (("--replace", "absent=a"), ("--link", "encoder.base:derived-from:decoder.base"),
                     ("--source", f"more={self.a}"), ("--replace", "decoder=a", "--replace", "decoder=b")):
            self.cli("compose", "--plan", plan, "--dry-run", *args, code=20)
        plan.write_text(plan.read_text().replace('path="a"', 'path="../a"'))
        self.cli("compose", "--plan", plan, "--dry-run", code=20)
        self.assertIn("INVALID_SOURCE_PATH", self.stderr)
        plan.write_bytes(b"x" * (1024 * 1024 + 1))
        self.cli("compose", "--plan", plan, "--dry-run", code=20)
        self.assertIn("INVALID_PLAN", self.stderr)

    def test_long_namespace_blocked_policy_and_path_conflict(self):
        self.generate(self.a, model("base"))
        self.generate(self.b, model("tuned").replace("tuned.bin", "missing.bin"), "--warnings", "fail", code=10)
        prefix = "x" * 63
        args = ("--source", f"{prefix}a={self.a}", "--source", f"{prefix}b={self.b}")
        result = self.cli("compose", *args, "--dry-run", code=10)
        ids = [key for source in result["sources"] for key in source["nodes"].values()]
        self.assertEqual(len(set(ids)), 4)
        self.assertTrue(all(len(key) == 64 for key in ids))
        self.assertEqual(result["summary"]["policy"]["decision"], "blocked")
        (self.project / "base.bin").write_bytes(b"different")
        changed = self.root / "changed"
        self.generate(changed, model("base"))
        self.cli("compose", "--source", f"lhs={self.a}", "--source", f"rhs={changed}", "--dry-run", code=20)
        self.assertIn("ARTIFACT_MISMATCH", self.stderr)

    def test_report_rolls_back_with_the_bundle_and_dry_run_never_stages(self):
        self.generate(self.a, model("base"))
        self.generate(self.b, model("tuned"))
        args = ("compose", "--plan", self.plan(), "--report", "--output", self.output)
        with patch("ai_bom_generator.reporting.json_writer._create_temp_path",
                   side_effect=AssertionError("Preview attempted to stage files")):
            self.cli(*args, "--dry-run")
        self.assertFalse(self.output.exists())
        replace = os.replace

        def fail_manifest(source, target):
            if target == self.output / "manifest.json":
                self.assertTrue((self.output / "reports/composition.json").is_file())
                raise OSError("simulated manifest failure")
            return replace(source, target)

        with patch("ai_bom_generator.reporting.json_writer.os.replace", side_effect=fail_manifest):
            self.cli(*args, code=20)
        self.assertIn("COMPOSITION_IO_ERROR", self.stderr)
        self.assertFalse(list(self.output.rglob("*.json")))
        for source in (self.a, self.b):
            self.cli("verify", source, "--json")

    def test_shared_dependency_rejects_mismatched_observed_packages(self):
        config = model("base") + '[[dependencies]]\nid="deps"\npath="requirements.txt"\ntype="pip"\n'
        for bundle, version in ((self.a, "1.0"), (self.b, "2.0")):
            (self.project / "requirements.txt").write_text(f"example=={version}\n")
            self.generate(bundle, config)
        plan = self.plan('[[shared]]\nid="common"\nmembers=["encoder.deps","decoder.deps"]\n')
        self.cli("compose", "--plan", plan, "--dry-run", code=20)
        self.assertIn("SHARED_MISMATCH", self.stderr)
