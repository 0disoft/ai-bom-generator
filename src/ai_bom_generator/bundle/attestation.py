"""Detached, unsigned statements over a verified portable bundle."""
import json

from ai_bom_generator.bundle.store import validate, verified_contents
from ai_bom_generator.reporting.publish import publish_files
from ai_bom_generator.review.io import read_json, require


def _statement(root, model_directory=None):
    parts, report, *_ = verified_contents(root, model_directory, include_digest=True)
    summary = report["summary"]
    statement = {
        "_type": "https://in-toto.io/Statement/v1",
        "subject": [{"name": "manifest.json", "digest": {"sha256": report["manifest_sha256"]}}],
        "predicateType": "https://github.com/0disoft/ai-bom-generator/attestation/bundle/v1",
        "predicate": {
            "evidence_id": report["evidence_id"],
            "generator": summary["tool"],
            "source": parts["graph"]["source"],
            "generation_policy": summary["policy"]["decision"],
        },
    }
    validate(statement, "statement-v1")
    return statement, report


def attest(root, output):
    statement, _ = _statement(root)
    payload = json.dumps(statement, indent=2, sort_keys=True, allow_nan=False) + "\n"
    publish_files([(output, payload)], [root])


def verify_statement(root, path, model_directory):
    expected, report = _statement(root, model_directory)
    statement = read_json(path, "statement")
    require(statement == expected, "STATEMENT_MISMATCH", "statement")
    return dict(status="verified", manifest_sha256=report["manifest_sha256"], evidence_id=report["evidence_id"],
                artifacts_checked=report["artifacts_checked"], binding="matched", signature="not-checked")
