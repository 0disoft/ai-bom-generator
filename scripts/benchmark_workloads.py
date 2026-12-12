"""Offline workload regressions. Fixture construction and verification are untimed."""
from __future__ import annotations

import argparse
from collections.abc import Callable
from hashlib import sha256
import gc
import json
from pathlib import Path
from statistics import median
import tempfile
import time
import tracemalloc

from ai_bom_generator.cli import main
from ai_bom_generator.collectors.artifacts import ArtifactEstimate, collect_artifacts
from ai_bom_generator.collectors.dependency_files import parse_dependency_file
from ai_bom_generator.config import LoadedConfig
from ai_bom_generator.hashing import sha256_file_snapshot
from ai_bom_generator.security import PathPolicy, Redactor

MIB = 1024**2
# Seconds and traced MiB. Large workloads are observational until hosted baselines exist.
CI_LIMITS = {"hash": (3, 4), "shards": (3, 4), "collection": (5, 10), "scan": (5, 12),
             "uv-lock": (5, 24), "spdx": (6, 32), "multi": (10, 64)}


def measure(name: str, size: int, unit: str, run: Callable[[], None], full: bool) -> dict:
    samples = []
    for _ in range(3):
        gc.collect()
        start = time.perf_counter()
        run()
        samples.append(time.perf_counter() - start)
    gc.collect()
    tracemalloc.start()
    try:
        run()
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    seconds = median(samples)
    limit, memory = CI_LIMITS[name]
    passed = seconds <= limit and peak <= memory * MIB
    return {
        "name": name, "size": size, "unit": unit, "median_seconds": round(seconds, 6),
        "peak_bytes": peak,
        "status": "measured" if full else ("passed" if passed else "failed"),
        "budget": None if full else {"median_seconds": limit, "peak_bytes": memory * MIB},
    }


def hash_case(root: Path, count: int, size: int, full: bool) -> dict:
    paths = [root / f"model-{i}.bin" for i in range(count)]
    for path in paths:
        with path.open("wb") as handle:
            handle.truncate(size)

    def run():
        for path in paths:
            if sha256_file_snapshot(path).size != size:
                raise RuntimeError("Unexpected artifact size")

    case = measure("hash" if count == 1 else "shards", count * size, "bytes", run, full)
    case["files"] = count
    for path in paths:
        path.unlink()
    return case


def parallel_case(root: Path, workers: int, full: bool) -> dict:
    size = (64 if full else 1) * MIB
    paths = [root / f"shard-{i}.bin" for i in range(16)]
    for path in paths:
        with path.open("wb") as handle:
            handle.truncate(size)
    digest = sha256()
    block = bytes(MIB)
    for _ in range(size // MIB):
        digest.update(block)
    expected = digest.hexdigest()
    config = LoadedConfig(None, {"artifacts": {"include": ["shard-*.bin"]}})
    policy = PathPolicy(root)

    def run():
        warnings = []
        artifacts = collect_artifacts(config, policy, warnings, hash_workers=workers)
        if warnings or len(artifacts) != len(paths) or any(a.digest != expected for a in artifacts):
            raise RuntimeError("Unexpected shard collection")

    case = measure("collection", len(paths) * size, "bytes", run, full)
    case.update(files=len(paths), workers=workers)
    for path in paths:
        path.unlink()
    return case


def scan_case(root: Path, entries: int, full: bool) -> dict:
    # Exactly 100 entries per group including its directory.
    for i in range(entries // 100):
        folder = root / str(i)
        folder.mkdir()
        for j in range(99):
            (folder / ("model.bin" if (i, j) == (0, 0) else f"{j}.txt")).touch()
    config = LoadedConfig(None, {"artifacts": {"include": ["**/*.bin"], "limits": {"visited_entries": entries}}})
    policy = PathPolicy(root)

    def run():
        estimate = ArtifactEstimate()
        warnings = []
        collect_artifacts(config, policy, warnings, estimate=estimate)
        if warnings or estimate.count != 1:
            raise RuntimeError("Unexpected scan selection")

    return measure("scan", entries, "entries", run, full)


def lock_case(project: Path, count: int, full: bool) -> dict:
    path = project / "uv.lock"
    path.write_text("".join(
        f'[[package]]\nname="synthetic-{i}"\nversion="1.0"\nsource={{registry="https://pypi.org/simple"}}\n'
        for i in range(count)
    ), encoding="utf-8", newline="\n")

    def run():
        result = parse_dependency_file(path, path.name, "uv", Redactor("strict"))
        if result.skipped_entries or len(result.packages) != count:
            raise RuntimeError("Unexpected lockfile result")

    return measure("uv-lock", count, "packages", run, full)


def export_case(project: Path, output: Path, count: int, multi: bool, full: bool) -> dict:
    args = ["generate", str(project), "--format", "spdx-json-3.0.1", "--warnings", "fail"]
    if multi:
        args.extend(["--format", "cyclonedx-json-1.7", "--output-dir", str(output)])
    else:
        args.extend(["--output", str(output / "bom.spdx.json"), "--summary", str(output / "summary.json"),
                     "--manifest", str(output / "manifest.json"), "--warning-report", str(output / "warnings.json")])

    def run():
        if main(args) != 0:
            raise RuntimeError("Workload generation failed")

    case = measure("multi" if multi else "spdx", count, "packages", run, full)
    graph = json.loads((output / "bom.spdx.json").read_bytes())["@graph"]
    if sum(item["type"] == "software_Package" for item in graph) != count:
        raise RuntimeError("Incomplete SPDX output")
    if multi:
        components = json.loads((output / "bom.cdx.json").read_bytes())["components"]
        if sum(item["type"] == "library" for item in components) != count:
            raise RuntimeError("Incomplete CycloneDX output")
    case["output_bytes"] = sum(path.stat().st_size for path in output.glob("*.json"))
    return case


def benchmark(full: bool = False) -> dict:
    cases = []
    with tempfile.TemporaryDirectory(prefix="ai-bom-workloads-") as temp:
        root = Path(temp)
        for size in ((1024, 4096) if full else (16,)):
            cases.append(hash_case(root, 1, size * MIB, full))
        for files in ((10, 100) if full else (10,)):
            cases.append(hash_case(root, files, (8 if full else 1) * MIB, full))
        for workers in (1, 4):
            cases.append(parallel_case(root, workers, full))
        for entries in ((10_000, 100_000) if full else (1000,)):
            tree = root / str(entries)
            tree.mkdir()
            cases.append(scan_case(tree, entries, full))
        project = root / "project"
        project.mkdir()
        (project / "model.bin").write_bytes(b"synthetic")
        (project / "aibom.toml").write_text(
            'schema_version="1"\n[model]\nname="synthetic"\n[artifacts]\ninclude=["model.bin"]\n'
            '[[dependencies]]\npath="uv.lock"\n[spdx]\ncreator_type="Organization"\n'
            'creator_name="Benchmark"\ncreated="2026-01-01T00:00:00Z"\n', encoding="utf-8",
        )
        count = 5000 if full else 100
        cases.append(lock_case(project, count, full))
        for multi in (False, True):
            cases.append(export_case(project, root / str(multi), count, multi, full))
    return {
        "schema_version": "ai-bom-workloads/v1", "profile": "full" if full else "ci",
        "time_repeats": 3, "memory_repeats": 1, "cases": cases,
        "status": "measured" if full else ("failed" if any(c["status"] == "failed" for c in cases) else "passed"),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--full", action="store_true", help="Measure large fixtures without CI thresholds.")
    mode.add_argument("--check", action="store_true", help="Fail on a CI budget regression.")
    options = parser.parse_args()
    result = benchmark(options.full)
    print(json.dumps(result, indent=2, sort_keys=True))
    raise SystemExit(1 if options.check and result["status"] == "failed" else 0)
