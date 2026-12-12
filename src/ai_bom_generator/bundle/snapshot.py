"""Request-local indexes over a single verified collection."""
from collections import defaultdict
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path
from types import MappingProxyType

from ai_bom_generator.bundle.graph import digest
from ai_bom_generator.bundle.store import load
from ai_bom_generator.review.io import require


class _Record(dict):
    """Keep evidence JSON-serializable for hashing and record comparison."""

    def _readonly(self, *args, **kwargs):
        raise TypeError("Verified evidence is read-only")

    __setitem__ = __delitem__ = clear = pop = popitem = setdefault = update = __ior__ = _readonly


def _freeze(value):
    if isinstance(value, dict):
        return _Record((key, _freeze(item)) for key, item in value.items())
    if isinstance(value, list):
        return tuple(map(_freeze, value))
    return value


def edge_key(edge):
    return edge["from"], edge["type"], edge["to"]


def _groups(rows, key):
    groups = defaultdict(list)
    for row in rows:
        groups[key(row)].append(row)
    return MappingProxyType({k: tuple(v) for k, v in groups.items()})


@dataclass(frozen=True)
class VerifiedBundle:
    parts: dict
    report: dict

    @classmethod
    def read(cls, path: Path, model_directory: Path | None = None):
        parts, report = load(path, model_directory)
        return cls.from_checked(parts, report)

    @classmethod
    def from_checked(cls, parts, report):
        require(parts["graph"]["source"] == "collected", "RECOLLECT_BASELINE", "graph")
        return cls(_freeze(parts), _freeze(report))

    @property
    def identity(self):
        return self.report["evidence_id"]

    @property
    def graph(self):
        return self.parts["graph"]

    @cached_property
    def models(self):
        return tuple(sorted(n["id"] for n in self.graph["subjects"]))

    @cached_property
    def nodes(self):
        return MappingProxyType({n["id"]: n for n in self.graph["subjects"] + self.graph["components"]})

    @cached_property
    def edges(self):
        return MappingProxyType({edge_key(e): e for e in sorted(self.graph["relationships"], key=edge_key)})

    @cached_property
    def forward(self):
        return _groups(self.edges.values(), lambda e: e["from"])

    @cached_property
    def reverse(self):
        return _groups(self.edges.values(), lambda e: e["to"])

    @cached_property
    def links(self):
        groups = defaultdict(dict)
        for (source, relation, target), edge in self.edges.items():
            groups[source, relation][target] = digest(edge)
        return MappingProxyType({k: MappingProxyType(v) for k, v in groups.items()})

    @cached_property
    def claims(self):
        return _groups(self.parts["claims"]["claims"], lambda r: (r["subject"], r["field"]))

    @cached_property
    def observations(self):
        return _groups(self.parts["observations"]["observations"], lambda r: r["kind"])

    @cached_property
    def artifacts(self):
        return _groups(self.observations.get("artifact", ()), lambda r: (r["owner"], r["logical_id"]))

    @cached_property
    def subject_claims(self):
        return _groups(self.parts["claims"]["claims"], lambda r: r["subject"])
