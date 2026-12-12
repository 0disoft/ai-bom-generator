from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from jsonschema import Draft7Validator
from jsonschema.exceptions import SchemaError

from ai_bom_generator.validation.json_schema import SchemaValidationError, validate_with_draft7


class SchemaReuseTests(unittest.TestCase):
    def test_reuse_checks_content_and_still_validates_every_document(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "schema.json"
            original = '{"title":"' + path.parent.name + '","type":"string"}'
            path.write_text(original, encoding="utf-8")
            with patch.object(Draft7Validator, "check_schema", wraps=Draft7Validator.check_schema) as check:
                validate_with_draft7("ok", path, "first")
                with self.assertRaises(SchemaValidationError) as caught:
                    validate_with_draft7(7, path, "second")
                self.assertEqual(caught.exception.schema_name, "second")
                self.assertEqual(check.call_count, 1)

                path.write_text(original.replace("string", "number"), encoding="utf-8")
                validate_with_draft7(7, path, "changed")
                self.assertEqual(check.call_count, 2)
                with self.assertRaises(SchemaValidationError):
                    validate_with_draft7("old", path, "changed")
                path.write_text(original.replace("string", "broken"), encoding="utf-8")
                with self.assertRaises(SchemaError):
                    validate_with_draft7("old", path, "invalid")
