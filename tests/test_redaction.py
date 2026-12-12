from __future__ import annotations

import unittest
from unittest.mock import patch

from ai_bom_generator.errors import InvalidInputError
from ai_bom_generator.reporting.error_report import build_error_report
from ai_bom_generator.security import redaction
from ai_bom_generator.security.redaction import Redactor


class RedactionTests(unittest.TestCase):
    def test_strict_redaction_masks_sensitive_keys_regardless_of_value_shape(self) -> None:
        redactor = Redactor("strict")
        payload = {
            "password": "ordinary-looking-value",
            "hf_token": "not-provider-shaped",
            "aws_secret_access_key": "also-ordinary-looking",
            "metadata": {"authorization": "Plain local-dev-token"},
            "safe_name": "public-model",
        }

        redacted = redactor.redact_json(payload)

        self.assertEqual(redacted["password"], "REDACTED")
        self.assertEqual(redacted["hf_token"], "REDACTED")
        self.assertEqual(redacted["aws_secret_access_key"], "REDACTED")
        self.assertEqual(redacted["metadata"]["authorization"], "REDACTED")
        self.assertEqual(redacted["safe_name"], "public-model")

    def test_repeated_fields_reuse_key_decisions_but_process_every_value(self) -> None:
        rows = [{"name": f"pkg-{index}", "serviceToken": str(index)} for index in range(100)]
        rows[-1]["name"] = "token=sample"
        with patch.object(redaction, "_is_sensitive_key", wraps=redaction._is_sensitive_key) as classify:
            result = Redactor("strict").redact_json(rows)
            self.assertEqual(classify.call_count, 2)
        self.assertEqual([row["name"] for row in result],
                         [f"pkg-{index}" for index in range(99)] + ["token=REDACTED"])
        self.assertTrue(all(row["serviceToken"] == "REDACTED" for row in result))

    def test_sensitive_keys_keep_word_boundaries_across_casing_styles(self) -> None:
        strict = Redactor("strict")
        for key in ("apiKey", "APIKey", "serviceAccessToken", "ClientSecret", "privateKey", "PaSsWoRd", "aPi_KeY"):
            with self.subTest(key=key):
                data = {"metadata": [{key: "sample"}]}
                self.assertEqual(strict.redact_json(data), {"metadata": [{key: "REDACTED"}]})
                self.assertEqual(Redactor("off").redact_json(data), data)
        public = {"tokenCount": 7, "modelKey": "sample", "tokenizerName": "demo"}
        self.assertEqual(strict.redact_json(public), public)

    def test_query_fields_use_structured_sensitive_key_rules(self) -> None:
        strict = Redactor("strict")
        for key in ("hf_token", "serviceAccessToken", "aws_secret_access_key", "hf%5Ftoken"):
            with self.subTest(key=key):
                url = f"https://example.invalid/?tokenCount=2&{key}=sample&version=1"
                expected = url.replace("=sample", "=REDACTED")
                self.assertEqual(strict.redact_text(url), expected)
                self.assertEqual(strict.redact_text(expected), expected)
                self.assertEqual(Redactor("off").redact_text(url), url)
                self.assertNotIn("sample", str(build_error_report(InvalidInputError(url), strict)))
        first = "https://example.invalid/?hf_token=sample&modelKey=ok"
        self.assertEqual(strict.redact_text(first), first.replace("=sample", "=REDACTED"))

    def test_sensitive_assignments_in_urls_and_failure_diagnostics(self) -> None:
        strict = Redactor("strict")
        for key in ("client_secret", "refresh_token", "id_token", "private_key",
                    "accessKey", "client-secret", "credentials"):
            with self.subTest(key=key):
                url = f"https://example.invalid/model?{key}=sample&version=1"
                masked = f"https://example.invalid/model?{key}=REDACTED&version=1"
                self.assertEqual(strict.redact_text(url), masked)
                self.assertEqual(Redactor("off").redact_text(url), url)
                error = InvalidInputError(f"Invalid input {key}=sample")
                self.assertNotIn("sample", str(build_error_report(error, strict)))
        public = "token_count=42 version=2 monkey=demo"
        self.assertEqual(strict.redact_text(public), public)

    def test_github_prefixes_in_urls_and_error_reports(self) -> None:
        strict = Redactor("strict")
        for prefix in ("ghp_", "gho_", "ghu_", "ghs_", "ghr_", "github_pat_", "ghp-"):
            with self.subTest(prefix=prefix):
                url = f"https://example.invalid/{prefix}public-example-label/model"
                expected = "https://example.invalid/REDACTED/model"
                self.assertEqual(strict.redact_text(url), expected)
                self.assertEqual(build_error_report(InvalidInputError(url), strict)["error"], {
                    "code": "INVALID_INPUT", "stage": "input", "message": expected,
                })
                self.assertEqual(Redactor("off").redact_text(url), url)

    def test_strict_redaction_masks_provider_token_shapes(self) -> None:
        redactor = Redactor("strict")
        value = (
            "hf_abcdefghijklmnopqrstuvwxyz123456 "
            "ya29.abcdefghijklmnopqrstuvwxyz123456 "
            "password=ordinary-looking-value "
            "credential=plain-value"
        )

        redacted = redactor.redact_text(value)

        self.assertNotIn("hf_abcdefghijklmnopqrstuvwxyz123456", redacted)
        self.assertNotIn("ya29.abcdefghijklmnopqrstuvwxyz123456", redacted)
        self.assertNotIn("ordinary-looking-value", redacted)
        self.assertNotIn("plain-value", redacted)
        self.assertIn("REDACTED", redacted)

    def test_password_only_uri_userinfo_is_redacted(self) -> None:
        strict = Redactor("strict")
        for scheme in ("https", "redis", "git+https"):
            with self.subTest(scheme=scheme):
                url = f"{scheme}://:public-example-label@example.invalid/model"
                self.assertEqual(strict.redact_text(url), f"{scheme}://REDACTEDexample.invalid/model")
                self.assertNotIn("public-example-label", str(build_error_report(InvalidInputError(url), strict)))
                self.assertEqual(Redactor("off").redact_text(url), url)
        public = "https://example.invalid:8443/model@v1"
        self.assertEqual(strict.redact_text(public), public)

    def test_strict_redaction_masks_userinfo_for_hierarchical_uris(self) -> None:
        redactor = Redactor("strict")

        for value in (
            "postgresql://alice:supersecret@db.internal/app",
            "mysql://user:p%40ss@db.internal/app",
            "redis://default:short@cache.internal/0",
            "ssh://git:credential@[2001:db8::1]/repo",
        ):
            with self.subTest(value=value):
                redacted = redactor.redact_text(value)
                self.assertNotIn(value.split("://", 1)[1].split("@", 1)[0], redacted)
                self.assertIn("://REDACTED", redacted)

        self.assertEqual(
            redactor.redact_text("postgresql://db.internal/app"),
            "postgresql://db.internal/app",
        )

    def test_redaction_off_preserves_sensitive_key_values(self) -> None:
        redactor = Redactor("off")

        redacted = redactor.redact_json({"password": "ordinary-looking-value"})

        self.assertEqual(redacted["password"], "ordinary-looking-value")


if __name__ == "__main__":
    unittest.main()
