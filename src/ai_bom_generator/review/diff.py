"""Compare the meaning of local evidence, ignoring run and document identities."""
from collections import Counter
import json

from ai_bom_generator.review.bom import parse_bom
from ai_bom_generator.review.io import read_json, require
from ai_bom_generator.security import Redactor


def _remaining(before, after):
    # Cancel identical records first, including multiplicities. Never pair
    # ambiguous variants simply because their document order happens to match.
    left = Counter(json.dumps(item, sort_keys=True) for item in before)
    right = Counter(json.dumps(item, sort_keys=True) for item in after)
    return [json.loads(i) for i in sorted((left - right).elements())], [
        json.loads(i) for i in sorted((right - left).elements())]


def _change(category, name, old, new):
    if new is None:
        action = "lost" if category == "metadata" else "removed"
    elif old is None:
        action = "added"
    else:
        action = "changed"
    change = {"category": category, "name": name, "change": action}
    if category == "dependency":
        change.update(before=(old or {}).get("version"), after=(new or {}).get("version"))
        if old and new and change["before"] != change["after"]:
            change["change"] = "updated"
    if old is not None and new is not None:
        change["fields"] = sorted(k for k in old.keys() | new.keys() if old.get(k) != new.get(k))
        if category == "metadata" and old.get("value") not in (None, "", "NOASSERTION") and new.get("value") in ("", "NOASSERTION"):
            change["change"] = "lost"
    return change


def _matches(change, policies):
    return ("any" in policies or change["category"] in policies
            or ("dependency-removal" in policies and change["category"] == "dependency" and change["change"] == "removed")
            or ("evidence-loss" in policies and change["change"] == "lost"))


def compare(previous, current, policies):
    left = parse_bom(read_json(previous, "baseline"))
    right = parse_bom(read_json(current, "current"))
    require(left.format == right.format, "FORMAT_MISMATCH")
    return compare_records(left, right, policies)


def record_changes(left, right):
    """Retain the cancelled record pair for consumers needing exact graph references."""
    for category, name in sorted(left.records.keys() | right.records.keys()):
        key = (category, name)
        old, new = _remaining(left.records.get(key, []), right.records.get(key, []))
        if len(old) == len(new) == 1:
            yield _change(category, name, old[0], new[0]), old[0], new[0]
        else:
            for item in old:
                yield _change(category, name, item, None), item, None
            for item in new:
                yield _change(category, name, None, item), None, item


def compare_records(left, right, policies):
    changes = [change for change, _, _ in record_changes(left, right)]
    counts = Counter(c["change"] for c in changes)
    blocked = any(_matches(c, policies) for c in changes)
    return {"status": "blocked" if blocked else "changed" if changes else "unchanged",
            "format": left.format, "counts": {k: counts[k] for k in ("added", "removed", "changed", "updated", "lost")},
            "changes": Redactor("strict").redact_json(changes)}
