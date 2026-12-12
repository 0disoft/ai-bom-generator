from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
from pathlib import Path
import tempfile
import unittest

from ai_bom_generator.bundle.store import validate
from ai_bom_generator.cli import main


GRAPH = """schema_version="2"
[[models]]
id="base"
name="Base"
[[models]]
id="tuned"
name="Tuned"
[[datasets]]
id="data"
name="Samples"
license_declared="MIT"
[[datasets]]
id="unused"
name="Unused"
[[artifacts]]
id="weights"
owner="base"
include=["*.bin"]
[[relationships]]
from="base"
to="data"
type="trained-on"
[[relationships]]
from="tuned"
to="base"
type="derived-from"
"""
LICENSE = '''[[rules]]
subject="model"
relationship="trained-on"
require="dataset.license_declared"
origin=["declared","parsed"]
'''
HASH = '''[[rules]]
subject="model"
id="base"
relationship="contains"
require="artifact.sha256"
origin=["observed"]
'''
BASE = '''[[rules]]
subject="model"
id="tuned"
relationship="derived-from"
require="model.unchanged"
'''


class AnalysisTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.project = self.root / "project"
        self.project.mkdir()
        self.file = self.project / "a.bin"
        self.file.write_bytes(b"abc")
        self.rules = self.root / "policy.toml"

    def cli(self, *args, code=0):
        out, err = StringIO(), StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            status = main([str(a) for a in args])
        self.assertEqual(status, code, err.getvalue() + out.getvalue()[:500])
        if "--json" in args:
            report = json.loads(out.getvalue())
            self.assertEqual(report["exit_code"], status)
            name = report["schema_version"].split("/")[0].removeprefix("ai-bom-")
            if name in ("policy", "impact", "lineage", "diff-detailed", "review"):
                version = report["schema_version"].split("/")[1]
                validate(report, ("policy-report" if name == "policy" else name) + "-" + version)
            return report
        return out.getvalue()

    def generate(self, name, config=GRAPH, fmt="cyclonedx-json-1.7"):
        (self.project / "aibom.toml").write_text(config, encoding="utf-8")
        bundle = self.root / name
        self.cli("generate", self.project, "--bundle", bundle, "--format", fmt)
        return bundle

    def policy(self, bundle, rules, *args, code=0):
        self.rules.write_text(rules, encoding="utf-8")
        return self.cli("policy", bundle, "--policy", self.rules, "--json", *args, code=code)

    def test_traversal_handles_cycle_and_preserves_unlinked_nodes(self):
        bundle = self.generate("a", GRAPH + '[[relationships]]\nfrom="data"\nto="tuned"\ntype="depends-on"\n')
        forward = self.cli("lineage", bundle, "--subject", "tuned", "--json")
        self.assertEqual(forward["unlinked_components"], ["unused"])
        self.assertEqual(len(forward["relationships"]), 4)
        paths = {n["id"]: n["path"] for n in forward["nodes"]}
        self.assertEqual(paths, {"base": ["tuned", "base"], "weights": ["tuned", "base", "weights"],
                                 "data": ["tuned", "base", "data"]})
        reverse = self.cli("impact", bundle, "--changed", "data", "--json")
        self.assertEqual([(n["id"], n["scope"]) for n in reverse["nodes"]], [("base", "direct"), ("tuned", "indirect")])
        self.assertEqual(reverse["evidence_id"], forward["evidence_id"])
        self.assertEqual(self.cli("impact", bundle, "--changed", "unused", "--json")["nodes"], [])
        self.assertEqual(self.cli("lineage", bundle, "--subject", "missing", "--json", code=20)["error"], "UNKNOWN_NODE")

    def test_cross_format_move_content_and_ambiguous_duplicates(self):
        a = self.generate("a")
        b = self.generate("b", fmt="spdx-ai")
        self.assertEqual(self.cli("diff", a, b, "--detailed", "--json", "--fail-on-change", "any")["changes"], [])
        self.file.rename(self.project / "b.bin")
        c = self.generate("c")
        moved = self.cli("diff", b, c, "--json", "--detailed", "--fail-on-change", "moved", code=10)
        self.assertEqual(moved["counts"], {"moved": 1})
        self.assertEqual(moved["changes"][0]["before"], "a.bin")
        self.assertEqual(self.cli("diff", a, c, "--fail-on-change", "moved", "--json", code=20)["error"], "DETAILED_REQUIRED")
        self.file.write_bytes(b"abc")
        d = self.generate("d")
        self.file.rename(self.project / "x.bin")
        (self.project / "b.bin").rename(self.project / "y.bin")
        e = self.generate("e")
        self.assertEqual(self.cli("diff", d, e, "--detailed", "--json")["counts"], {"added": 2, "removed": 2})
        (self.project / "y.bin").write_bytes(b"xyz")
        f = self.generate("f")
        self.assertEqual(self.cli("diff", e, f, "--detailed", "--json")["counts"], {"content-changed": 1})

    def test_package_update_and_removed_evidence(self):
        config = GRAPH + '[[dependencies]]\nid="deps"\npath="requirements.txt"\ntype="pip"\n'
        deps = self.project / "requirements.txt"
        deps.write_text("example==1.0\n")
        a = self.generate("a", config)
        deps.write_text("example==2.0\n")
        b = self.generate("b", config.replace('license_declared="MIT"', '').replace('to="data"', 'to="unused"'))
        changes = self.cli("diff", a, b, "--detailed", "--json", "--fail-on-change", "evidence-loss", code=10)
        self.assertEqual(changes["counts"], {"updated": 1, "evidence-lost": 1, "relationship-changed": 2})
        package = next(row for row in changes["changes"] if row["change"] == "updated")
        self.assertEqual((package["name"], package["before"], package["after"]), ("example", "1.0", "2.0"))

    def test_origins_and_conflicts(self):
        config = 'schema_version="2"\n[[models]]\nid="base"\nname="Base"\n'
        a = self.generate("a", config + 'model_type="llama"\n')
        (self.project / "config.json").write_text('{"model_type":"llama"}')
        metadata = '[metadata]\nconfig_json=true\n'
        b = self.generate("b", config + metadata)
        self.assertIn("origin-changed", self.cli("diff", a, b, "--detailed", "--json")["counts"])
        c = self.generate("c", config + 'model_type="other"\n' + metadata)
        self.assertIn("conflict-introduced", self.cli("diff", b, c, "--detailed", "--json")["counts"])
        rule = '[[rules]]\nsubject="model"\nrequire="model.model_type"\norigin=["parsed"]\n'
        self.assertEqual(self.policy(a, rule, code=10)["results"][0]["reason"], "origin-mismatch")
        self.assertEqual(self.policy(b, rule)["status"], "allowed")
        self.assertEqual(self.policy(c, rule, code=10)["results"][0]["reason"], "conflict")

    def test_policy_checks_all_targets_and_missing_proofs(self):
        config = GRAPH + '[[relationships]]\nfrom="base"\nto="unused"\ntype="trained-on"\n'
        a = self.generate("a", config)
        result = self.policy(a, LICENSE + HASH)
        self.assertEqual(result["counts"], {"allowed": 2, "unknown": 2})
        self.assertEqual(result["status"], "unknown")
        self.assertEqual(self.policy(a, LICENSE, "--fail-on-unknown", code=10)["status"], "blocked")
        self.assertEqual(self.policy(a, HASH)["results"][0]["reason"], "observed")
        self.assertEqual(self.policy(a, BASE)["status"], "unknown")
        self.assertEqual(self.policy(a, BASE, "--baseline", a)["status"], "allowed")
        b = self.generate("b", GRAPH.rsplit("[[relationships]]", 1)[0])
        self.assertEqual(self.policy(b, BASE, "--baseline", a, code=10)["results"][0]["reason"], "base-changed")

    def test_invalid_rules_and_tampered_bundle_fail_closed(self):
        a = self.generate("a")
        for text in ("", "[", HASH + 'typo=true', HASH.replace("observed", "declared"), BASE.replace("derived-from", "contains")):
            self.assertEqual(self.policy(a, text, code=20)["status"], "failed")
        (a / "evidence/claims.json").write_text("{}")
        self.assertEqual(self.policy(a, HASH, code=20)["status"], "failed")
        self.assertEqual(self.cli("impact", a, "--changed", "base", "--json", code=20)["status"], "failed")
        self.assertEqual(self.cli("diff", a, a, "--detailed", "--json", code=20)["status"], "failed")

    def test_imported_exports_cannot_supply_graph_proofs(self):
        legacy = Path(__file__).parent / "fixtures/complete-project"
        old, imported = self.root / "old", self.root / "imported"
        self.cli("generate", legacy, "--output-dir", old, "--format", "spdx-ai", "--format", "cyclonedx-json-1.7")
        self.cli("migrate", "bundle", old / "manifest.json", "--output", imported)
        for result in (self.cli("lineage", imported, "--subject", "root", "--json", code=20),
                       self.cli("diff", imported, imported, "--detailed", "--json", code=20),
                       self.policy(imported, HASH, code=20)):
            self.assertEqual(result["error"], "RECOLLECT_BASELINE")

    def test_diamond_preserves_both_paths_as_edges_and_one_witness(self):
        links = '[[relationships]]\nfrom="tuned"\nto="data"\ntype="evaluated-with"\n'
        a = self.generate("a", GRAPH + links)
        result = self.cli("impact", a, "--changed", "data", "--json")
        self.assertEqual(len(result["relationships"]), 3)
        self.assertEqual([n["path"] for n in result["nodes"]], [["data", "base"], ["data", "tuned"]])
        self.assertEqual(self.cli("impact", a, "--changed", "data", "--json"), result)
        self.assertIn("direct data -> tuned", self.cli("impact", a, "--changed", "data"))
        self.assertEqual(self.policy(a, HASH.replace('id="base"', 'id="tuned"'))["status"], "unknown")

    def test_change_impact_uses_both_snapshots_and_unique_models(self):
        old = self.generate("old")
        self.file.write_bytes(b"changed")
        new = self.generate("new", GRAPH.replace('license_declared="MIT"', '').replace('to="data"', 'to="unused"'))
        diff = self.cli("diff", old, new, "--detailed", "--impact", "--fail-on-change", "any", "--json", code=10)
        self.assertEqual(diff["schema_version"], "ai-bom-diff-detailed/v2")
        self.assertEqual(diff["changes"], self.cli("diff", old, new, "--detailed", "--json")["changes"])
        impact = diff["impact"]
        self.assertEqual(impact["model_count"], 2)
        self.assertEqual(impact["unattributed"], [])
        base, tuned = impact["models"]
        self.assertEqual((base["id"], base["scope"]), ("base", "direct"))
        paths = {(w["snapshot"], tuple(w["path"])): w for w in tuned["paths"]}
        self.assertEqual(paths["previous", ("data", "base", "tuned")]["relationships"], ["trained-on", "derived-from"])
        self.assertEqual(paths["current", ("weights", "base", "tuned")]["scope"], "indirect")
        self.assertEqual(self.cli("diff", old, old, "--detailed", "--impact", "--json")["impact"]["models"], [])
        self.assertEqual(self.cli("diff", old, new, "--impact", "--json", code=20)["error"], "DETAILED_REQUIRED")

    def test_dependency_impact_cancels_unmodified_package_variants(self):
        config = GRAPH
        for model in ("base", "tuned"):
            config += f'[[dependencies]]\nid="{model}-deps"\nowner="{model}"\npath="{model}.txt"\ntype="pip"\n'
            (self.project / f"{model}.txt").write_text("example==1.0\n")
        old = self.generate("old", config)
        (self.project / "tuned.txt").write_text("example==2.0\n")
        new = self.generate("new", config)
        report = self.cli("diff", old, new, "--detailed", "--impact", "--json")
        self.assertEqual(report["counts"], {"updated": 1})
        self.assertEqual([m["id"] for m in report["impact"]["models"]], ["tuned"])
        self.assertEqual(report["impact"]["models"][0]["paths"][0]["path"], ["tuned-deps", "tuned"])

    def test_deleted_node_and_unlinked_change(self):
        old = self.generate("old")
        new = self.generate("new", GRAPH.replace('[[datasets]]\nid="data"\nname="Samples"\nlicense_declared="MIT"\n', '')
                            .replace('[[relationships]]\nfrom="base"\nto="data"\ntype="trained-on"\n', '')
                            .replace('name="Unused"', 'name="Renamed"'))
        report = self.cli("diff", old, new, "--detailed", "--impact", "--json")
        self.assertEqual([report["changes"][i]["name"] for i in report["impact"]["unattributed"]], ["unused:name"])
        self.assertEqual({p["snapshot"] for m in report["impact"]["models"] for p in m["paths"]}, {"previous"})

    def test_path_quantifiers_strict_unknown_and_explanations(self):
        bundle = self.generate("a", GRAPH + '[[relationships]]\nfrom="base"\nto="unused"\ntype="trained-on"\n')
        rules = ('schema_version="2"\n[[rules]]\nid="training-license"\nsubject="model"\nmodel_id="tuned"\n'
                 'path=["derived-from","trained-on"]\nrequire="dataset.license_declared"\n')
        result = self.policy(bundle, rules, "--explain")
        self.assertEqual(result["schema_version"], "ai-bom-policy/v2")
        self.assertEqual(result["status"], "unknown")
        good, missing = result["results"][0]["targets"]
        self.assertEqual(good["path"], ["tuned", "base", "data"])
        self.assertEqual(len(good["evidence_ids"]), 3)
        self.assertEqual(good["sources"][0]["source"]["field"], "data.license_declared")
        self.assertEqual(missing["reason"], "insufficient-evidence")
        self.assertIn("aibom.toml", missing["guidance"])
        self.assertNotIn("MIT", json.dumps(result))
        self.assertEqual(self.policy(bundle, rules + 'quantifier="any"', "--fail-on-unknown")["status"], "allowed")
        self.assertEqual(self.policy(bundle, rules + 'quantifier="none"', code=10)["status"], "blocked")
        self.assertEqual(self.policy(bundle, rules + 'on_unknown="block"', code=10)["status"], "blocked")
        self.assertEqual(self.policy(bundle, rules, "--fail-on-unknown", code=10)["status"], "blocked")
        terminal = self.cli("policy", bundle, "--policy", self.rules, "--explain")
        self.assertIn("tuned -> base -> data", terminal)
        self.assertIn("data.license_declared", terminal)
        self.assertIn("aibom.toml", terminal)

    def test_revision_content_and_evidence_gates(self):
        old = self.generate("old")
        self.file.rename(self.project / "b.bin")
        moved = self.generate("moved")
        (self.project / "b.bin").write_bytes(b"different")
        new = self.generate("new", GRAPH.replace('name="Base"', ''))
        rules = ('schema_version="2"\n[[rules]]\nid="weights"\nsubject="model"\nmodel_id="base"\n'
                 'path=["contains"]\nrequire="artifact.content_unchanged"\nchanged_only=true\n'
                 '[[rules]]\nid="revision"\nsubject="model"\nmodel_id="base"\nrequire="model.revision_unchanged"\n'
                 '[[rules]]\nid="fields"\nsubject="model"\nmodel_id="base"\nrequire="model.evidence_preserved"\n')
        self.assertEqual(self.policy(old, rules)["counts"], {"unknown": 3})
        self.assertEqual(self.policy(old, rules, "--baseline", old)["counts"], {"allowed": 2, "skipped": 1})
        self.assertEqual(self.policy(moved, rules, "--baseline", old)["counts"], {"allowed": 3})
        decision = self.policy(new, rules, "--baseline", old, "--explain", code=10)
        self.assertEqual([r["targets"][0]["reason"] for r in decision["results"]],
                         ["content-changed", "revision-changed", "evidence-lost"])
        result = self.cli("review", new, "--baseline", old, "--policy", self.rules, "--explain",
                          "--detailed", "--impact", "--json", code=10)
        self.assertEqual(result["schema_version"], "ai-bom-review/v2")
        self.assertEqual(result["policy"], decision)
        self.assertEqual(result["comparison"], self.cli("diff", old, new, "--detailed", "--impact", "--json"))

    def test_rule_bounds_and_legacy_explain(self):
        bundle = self.generate("a")
        rule = '[[rules]]\nid="check"\nsubject="model"\nrequire="model.name"\n'
        for text in (rule + rule, rule + 'path=["contains","contains","contains","contains","contains"]',
                     rule + 'path=["invalid"]', rule + 'quantifier="some"', rule + 'on_unknown="ignore"',
                     rule.replace("model.name", "artifact.sha256") + 'path=["trained-on"]'):
            self.policy(bundle, 'schema_version="2"\n' + text, code=20)
        old = self.policy(bundle, LICENSE)
        self.assertEqual(old["schema_version"], "ai-bom-policy/v1")
        explained = self.policy(bundle, LICENSE, "--explain")
        self.assertEqual(old["counts"], explained["counts"])
        self.assertEqual(explained["results"][0]["path"], ["base", "data"])
        self.assertEqual(explained["results"][1]["reason"], "missing-target")

    def test_conflicts_and_removed_targets_cannot_silently_pass(self):
        (self.project / "config.json").write_text('{"model_type":"first"}')
        model = 'schema_version="2"\n[[models]]\nid="base"\nmodel_type="second"\n[metadata]\nconfig_json=true\n'
        conflict = self.generate("conflict", model)
        rules = 'schema_version="2"\n[[rules]]\nid="arch"\nsubject="model"\nrequire="model.model_type"\n'
        target = self.policy(conflict, rules, "--explain", code=10)["results"][0]["targets"][0]
        self.assertEqual(target["reason"], "conflict")
        self.assertEqual({s["origin"] for s in target["sources"]}, {"declared", "parsed"})
        self.assertIn("Reconcile", target["guidance"])
        old = self.generate("old")
        new = self.generate("new", GRAPH.replace('to="data"', 'to="unused"'))
        rule = ('schema_version="2"\n[[rules]]\nid="datasets"\nsubject="model"\nmodel_id="base"\n'
                'path=["trained-on"]\nrequire="dataset.name"\nchanged_only=true\non_unknown="block"')
        decision = self.policy(new, rule, "--baseline", old, "--explain", code=10)
        self.assertEqual({t["reason"] for t in decision["results"][0]["targets"]}, {"reported", "target-removed"})
