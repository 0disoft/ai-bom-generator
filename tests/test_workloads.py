from hashlib import sha256
import json
from pathlib import Path
import tempfile
import unittest

from jsonschema import Draft7Validator

from ai_bom_generator.collectors.dependency_files import (
    DependencyBudget, DependencyParseError, DependencyRunLimitError, parse_dependency_file,
)
from ai_bom_generator.reporting.json_writer import write_json_output_set
from ai_bom_generator.security import Redactor
from ai_bom_generator.validation.json_schema import _ReferencedDraft7


class WorkloadTests(unittest.TestCase):
    def test_bytes_reserved_even_on_parse_failure_and_exact_hash_limit(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "uv.lock"

            def parse(budget):
                return parse_dependency_file(path, path.name, "uv", Redactor("strict"), budget=budget)

            path.write_bytes(b"!!")
            budget = DependencyBudget(remaining_bytes=2)
            with self.assertRaises(DependencyParseError):
                parse(budget)
            with self.assertRaisesRegex(DependencyRunLimitError, "byte"):
                parse(budget)

            data = (b'[[package]]\nname="demo"\nversion="1"\n'
                    b'wheels=[{url="https://example.invalid/file.whl",hash="sha256:abc123"}]\n')
            path.write_bytes(data)
            budget = DependencyBudget(len(data), 1, 1)
            self.assertEqual(len(parse(budget).packages), 1)
            self.assertEqual(budget, DependencyBudget(0, 0, 0))
            budget = DependencyBudget(remaining_hashes=0)
            with self.assertRaisesRegex(DependencyRunLimitError, "hash"):
                parse(budget)
            self.assertEqual(budget.remaining_packages, 10_000)

    def test_json_blocks_preserve_unicode_and_trailing_lf(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "bom.json"
            manifest = Path(temp) / "manifest.json"
            data = [{"z": "모델" * 100, "a": i} for i in range(1000)]
            write_json_output_set([("bom", path, data)], manifest)
            expected = (json.dumps(data, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode()
            self.assertEqual(path.read_bytes(), expected)
            record = json.loads(manifest.read_bytes())["files"][0]
            self.assertEqual(record["sha256"], sha256(expected).hexdigest())
            self.assertEqual(record["size_bytes"], len(expected))

    def test_reference_fast_path_matches_draft7_equality_and_item_validation(self):
        schema = {"uniqueItems": True, "items": {"type": "object"}}
        for items in (
            [{"bom-ref": "a"}, {"bom-ref": "b"}],
            [{"bom-ref": "a"}, {"bom-ref": "a"}],
            [{"bom-ref": "a"}, {"bom-ref": "a", "extra": 1}],
            [{"value": 1}, {"value": True}], [{"value": 1}, {"value": 1.0}],
            [{"bom-ref": "a"}, None],
        ):
            self.assertEqual(_ReferencedDraft7(schema).is_valid(items), Draft7Validator(schema).is_valid(items))
        schema["items"]["required"] = ["name"]
        self.assertFalse(_ReferencedDraft7(schema).is_valid([{"bom-ref": "a"}, {"bom-ref": "b"}]))
