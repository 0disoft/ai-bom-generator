from __future__ import annotations

import argparse
import configparser
from email.parser import BytesParser
from email.policy import default as default_email_policy
import importlib
import io
import os
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile
import zipfile

from packaging.requirements import Requirement
from packaging.utils import canonicalize_name


REQUIRED_WHEEL_FILES = {
    "ai_bom_generator/config/schema/aibom-config-v2.schema.json",
    "ai_bom_generator/config/schema/aibom-config-v2.1.schema.json",
    "ai_bom_generator/bundle/schema/aibom-mapping-v1.schema.json",
    "ai_bom_generator/bundle/schema/aibom-coverage-v1.schema.json",
    "ai_bom_generator/bundle/schema/aibom-compose-plan-v1.schema.json",
    "ai_bom_generator/bundle/schema/aibom-composition-v1.schema.json",
    "ai_bom_generator/bundle/schema/aibom-review-v1.schema.json",
    "ai_bom_generator/bundle/schema/aibom-check-v3.schema.json",
    "ai_bom_generator/bundle/schema/aibom-policy-v1.schema.json",
    "ai_bom_generator/bundle/schema/aibom-policy-v2.schema.json",
    "ai_bom_generator/bundle/schema/aibom-policy-report-v2.schema.json",
    "ai_bom_generator/bundle/schema/aibom-diff-detailed-v2.schema.json",
    "ai_bom_generator/bundle/schema/aibom-review-v2.schema.json",
    "ai_bom_generator/bundle/schema/aibom-output-manifest-v3.schema.json",
    "ai_bom_generator/bundle/schema/aibom-evidence-graph-v1.schema.json",
    "ai_bom_generator/collectors/dependency_parsers/poetry_lock.py",
    "ai_bom_generator/collectors/dependency_parsers/pipenv_lock.py",
    "ai_bom_generator/config/schema/aibom-config-v1.schema.json",
    "ai_bom_generator/exporters/cyclonedx_json/schema/bom-1.7.schema.json",
    "ai_bom_generator/exporters/cyclonedx_json/schema/LICENSE",
    "ai_bom_generator/exporters/cyclonedx_json/schema/__init__.py",
    "ai_bom_generator/exporters/spdx_ai/schema/aibom-spdx-ai-preview.schema.json",
    "ai_bom_generator/exporters/spdx_ai/schema/__init__.py",
}
REQUIRED_SDIST_FILES = {
    "tests/fixtures/conda-lock-corpus/official-shapes-v1.yml",
    "tests/fixtures/poetry-lock/aibom.toml",
    "tests/fixtures/poetry-lock/poetry.lock",
    "tests/fixtures/poetry-lock-corpus/README.md",
    "tests/fixtures/poetry-lock-corpus/poetry-2.0.lock",
    "tests/fixtures/poetry-lock-corpus/poetry-2.1.lock",
    "tests/fixtures/pipenv-lock/README.md",
    "tests/fixtures/pipenv-lock/Pipfile.lock",
    "tests/fixtures/pipenv-lock/aibom.toml",
    "tests/fixtures/pipenv-lock-corpus/README.md",
    "tests/fixtures/pipenv-lock-corpus/pipenv-2023.12.1.lock",
    "tests/fixtures/pipenv-lock-corpus/pipenv-2026.6.2.lock",
    "tests/fixtures/ml-ecosystem-dependencies/MODEL_CARD.md",
    "tests/fixtures/ml-ecosystem-dependencies/aibom.toml",
    "tests/fixtures/ml-ecosystem-dependencies/lockfiles/conda/conda-lock.yml",
    "tests/fixtures/ml-ecosystem-dependencies/lockfiles/transformers/uv.lock",
    "tests/fixtures/ml-ecosystem-dependencies/models/model.onnx",
    "tests/fixtures/ml-ecosystem-dependencies/requirements/gguf.txt",
    "tests/fixtures/ml-ecosystem-dependencies/requirements/onnx.txt",
    "tests/fixtures/ml-ecosystem-dependencies/requirements/pytorch-cu128.txt",
}

ENTRY_POINT_GROUP = "console_scripts"
ENTRY_POINT_NAME = "ai-bom"
ENTRY_POINT_TARGET = "ai_bom_generator.cli:main"
REQUIRED_RUNTIME_REQUIREMENTS = {
    "packaging": "<27,>=24",
    "referencing": "<1,>=0.35",
    "pyyaml": "<7,>=6.0.3",
}
ROOT = Path(__file__).resolve().parents[1]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Verify AI-BOM Generator distribution contents.")
    parser.add_argument(
        "dist_dir",
        type=Path,
        help="Directory containing exactly one built wheel and source distribution.",
    )
    args = parser.parse_args(argv)

    sdist_result = _verify_sdist(args.dist_dir)
    if sdist_result:
        return sdist_result

    wheels = sorted(args.dist_dir.glob("*.whl"))
    if len(wheels) != 1:
        print(f"expected exactly one wheel in {args.dist_dir}, found {len(wheels)}", file=sys.stderr)
        return 1

    wheel = wheels[0]
    with zipfile.ZipFile(wheel) as archive:
        names = set(archive.namelist())
        packaged = {Path(name).name: name for name in names if "/schema/aibom-" in name and name.endswith(".schema.json")}
        public = {path.name: path for path in (ROOT / "schemas").glob("aibom-*.schema.json")}
        if packaged.keys() != public.keys() or any(
                archive.read(packaged[name]) != path.read_bytes() for name, path in public.items()):
            print("Wheel schemas differ from public contracts", file=sys.stderr)
            return 1
        missing = sorted(REQUIRED_WHEEL_FILES - names)
        if missing:
            print(f"wheel {wheel.name} is missing required files: {', '.join(missing)}", file=sys.stderr)
            return 1

        entry_points = _read_entry_points(archive)
        actual_target = entry_points.get(ENTRY_POINT_GROUP, ENTRY_POINT_NAME, fallback=None)
        if actual_target != ENTRY_POINT_TARGET:
            print(
                f"wheel {wheel.name} is missing console script entry point: "
                f"{ENTRY_POINT_NAME} = {ENTRY_POINT_TARGET}",
                file=sys.stderr,
            )
            return 1

        runtime_requirements = _read_runtime_requirements(archive)
        for name, expected_specifier in REQUIRED_RUNTIME_REQUIREMENTS.items():
            requirement = runtime_requirements.get(name)
            if requirement is None or str(requirement.specifier) != expected_specifier:
                actual = str(requirement.specifier) if requirement else "missing"
                print(
                    f"wheel {wheel.name} runtime requirement mismatch for {name}: "
                    f"expected {expected_specifier}, got {actual}",
                    file=sys.stderr,
                )
                return 1

    return _verify_installed_entry_point(wheel)


def _verify_sdist(dist_dir: Path) -> int:
    sdists = sorted(dist_dir.glob("*.tar.gz"))
    if len(sdists) != 1:
        print(f"expected exactly one source distribution in {dist_dir}, found {len(sdists)}", file=sys.stderr)
        return 1

    sdist = sdists[0]
    with tarfile.open(sdist, mode="r:gz") as archive:
        names = {
            "/".join(Path(member.name).parts[1:])
            for member in archive.getmembers()
            if len(Path(member.name).parts) > 1
        }
    missing = sorted(REQUIRED_SDIST_FILES - names)
    if missing:
        print(f"source distribution {sdist.name} is missing required files: {', '.join(missing)}", file=sys.stderr)
        return 1
    return 0


def _verify_installed_entry_point(wheel: Path) -> int:
    with tempfile.TemporaryDirectory() as temp:
        venv = Path(temp) / "venv"
        subprocess.run([sys.executable, "-m", "venv", str(venv)], check=True)
        python = _venv_python(venv)
        console = _venv_console(venv)

        install = subprocess.run(
            [
                str(python),
                "-m",
                "pip",
                "install",
                "--disable-pip-version-check",
                "--no-deps",
                str(wheel),
            ],
            text=True,
            encoding="utf-8",
            errors="replace",
            capture_output=True,
        )
        if install.returncode != 0:
            print(install.stdout, file=sys.stderr)
            print(install.stderr, file=sys.stderr)
            print(f"failed to install wheel {wheel.name} into isolated venv", file=sys.stderr)
            return install.returncode

        env = _runtime_env_with_locked_dependencies()
        source_check = subprocess.run(
            [
                str(python),
                "-c",
                "from pathlib import Path; import ai_bom_generator; print(Path(ai_bom_generator.__file__).resolve())",
            ],
            text=True,
            encoding="utf-8",
            errors="replace",
            capture_output=True,
            env=env,
        )
        if source_check.returncode != 0:
            print(source_check.stderr, file=sys.stderr)
            return source_check.returncode
        imported_from = Path(source_check.stdout.strip())
        if _is_relative_to(imported_from, ROOT / "src"):
            print(f"installed wheel imported package from source tree: {imported_from}", file=sys.stderr)
            return 1

        help_check = subprocess.run(
            [str(console), "--help"],
            text=True,
            encoding="utf-8",
            errors="replace",
            capture_output=True,
            env=env,
        )
        if help_check.returncode != 0 or "generate" not in help_check.stdout:
            print(help_check.stdout, file=sys.stderr)
            print(help_check.stderr, file=sys.stderr)
            print("installed ai-bom console script did not render help", file=sys.stderr)
            return help_check.returncode or 1

        metadata_check = subprocess.run(
            [
                str(python),
                "-I",
                "-c",
                "import importlib.metadata; print(importlib.metadata.version('ai-bom-generator'))",
            ],
            text=True,
            encoding="utf-8",
            errors="replace",
            capture_output=True,
            env=env,
        )
        if metadata_check.returncode != 0:
            print(metadata_check.stdout, file=sys.stderr)
            print(metadata_check.stderr, file=sys.stderr)
            print("installed wheel version metadata could not be read", file=sys.stderr)
            return metadata_check.returncode

        expected_version_output = f"ai-bom-generator {metadata_check.stdout.strip()}\n"
        version_check = subprocess.run(
            [str(console), "--version"],
            text=True,
            encoding="utf-8",
            errors="replace",
            capture_output=True,
            env=env,
        )
        if (
            version_check.returncode != 0
            or version_check.stdout != expected_version_output
            or version_check.stderr
        ):
            print(version_check.stdout, file=sys.stderr)
            print(version_check.stderr, file=sys.stderr)
            print("installed ai-bom console script did not render package version", file=sys.stderr)
            return version_check.returncode or 1

        for shell, marker in (("bash", "complete -o default"), ("powershell", "Register-ArgumentCompleter")):
            completion = subprocess.run(
                [str(console), "completion", shell], text=True, capture_output=True, env=env,
            )
            if completion.returncode != 0 or marker not in completion.stdout:
                print("installed completion generation failed", completion.stderr, file=sys.stderr)
                return 1

        out = Path(temp) / "out"
        out.mkdir()
        smoke = subprocess.run(
            [
                str(console),
                "generate",
                str(ROOT / "tests" / "fixtures" / "complete-project"),
                "--format",
                "cyclonedx-json-1.7",
                "--output",
                str(out / "bom.cdx.json"),
                "--warning-report",
                str(out / "warnings.json"),
                "--summary",
                str(out / "summary.json"),
            ],
            text=True,
            encoding="utf-8",
            errors="replace",
            capture_output=True,
            env=env,
        )
        if smoke.returncode != 0:
            print(smoke.stdout, file=sys.stderr)
            print(smoke.stderr, file=sys.stderr)
            print("installed ai-bom console script smoke failed", file=sys.stderr)
            return smoke.returncode
        bundle = str(out / "model.aibom")
        policy = out / "policy.toml"
        policy.write_text('[[rules]]\nsubject="model"\nrequire="model.name"\n', encoding="utf-8")
        rules = out / "rules-v2.toml"
        rules.write_text('schema_version="2"\n[[rules]]\nid="name"\nsubject="model"\nrequire="model.name"\n', encoding="utf-8")
        cache = str(out / "cache")
        extra = out / "extra"
        extra.mkdir()
        (extra / "aibom.toml").write_text('schema_version="2"\n[[models]]\nid="extra"\nname="Extra"\n', encoding="utf-8")
        plan = out / "release.toml"
        plan.write_text('schema_version="1"\n[[sources]]\nid="base"\npath="model.aibom"\n'
                        '[[sources]]\nid="extra"\npath="extra.aibom"\n', encoding="utf-8")
        second, merged = str(out / "extra.aibom"), str(out / "merged.aibom")
        for args in (["generate", str(ROOT / "tests/fixtures/complete-project"), "--bundle", bundle, "--cache-dir", cache],
                     ["init", str(extra), "--v2", "--model-id", "embedding"],
                     ["init", str(extra), "--v2", "--multi-model"],
                     ["check", str(extra), "--explain", "--json"],
                     ["generate", str(extra), "--bundle", second],
                     ["compose", "--plan", str(plan), "--dry-run"],
                     ["compose", bundle, second, "--output", merged, "--link", "extra:derived-from:root"],
                     ["verify", str(ROOT / "tests/fixtures/bundle-v1.8.0")],
                     ["verify", bundle, "--recollect", "--model-directory", str(ROOT / "tests/fixtures/complete-project"),
                      "--config", str(ROOT / "tests/fixtures/complete-project/aibom.toml"), "--json"],
                     ["attest", bundle, "--output", str(out / "statement.json")],
                     ["verify", bundle, "--statement", str(out / "statement.json"), "--json"],
                     ["inspect", bundle, "--mapping", "--json"],
                     ["report", merged, "--output", str(out / "release.html")],
                     ["verify", merged], ["coverage", merged, "--by-subject", "--json"],
                     ["lineage", bundle, "--subject", "root"], ["impact", bundle, "--changed", "weights"],
                     ["review", bundle, "--policy", str(rules), "--baseline", bundle, "--detailed", "--impact", "--explain", "--json"],
                     ["policy", bundle, "--policy", str(policy), "--fail-on-unknown"],
                     ["review", bundle, "--policy", str(policy), "--baseline", bundle, "--detailed", "--json"],
                     ["diff", bundle, bundle, "--detailed", "--fail-on-change", "any"],
                     ["verify", bundle], ["diff", bundle, bundle, "--fail-on-change", "any"],
                     ["verify", str(out / "summary.json.manifest.json")],
                     ["diff", str(out / "bom.cdx.json"), str(out / "bom.cdx.json"), "--fail-on-change", "any"]):
            review = subprocess.run([str(console), *args], text=True, capture_output=True, env=env)
            if review.returncode:
                print("installed review failed", review.stderr, file=sys.stderr)
                return 1
        for path in (out / "bom.cdx.json", out / "warnings.json", out / "summary.json", out / "release.html"):
            if not path.is_file() or path.stat().st_size == 0:
                print(f"installed ai-bom smoke did not create non-empty output: {path}", file=sys.stderr)
                return 1

    return 0


def _read_entry_points(archive: zipfile.ZipFile) -> configparser.ConfigParser:
    matches = [name for name in archive.namelist() if name.endswith(".dist-info/entry_points.txt")]
    if len(matches) != 1:
        raise RuntimeError(f"expected exactly one entry_points.txt, found {len(matches)}")
    parser = configparser.ConfigParser()
    parser.read_file(io.StringIO(archive.read(matches[0]).decode("utf-8")))
    return parser


def _read_runtime_requirements(archive: zipfile.ZipFile) -> dict[str, Requirement]:
    matches = [name for name in archive.namelist() if name.endswith(".dist-info/METADATA")]
    if len(matches) != 1:
        raise RuntimeError(f"expected exactly one METADATA file, found {len(matches)}")
    metadata = BytesParser(policy=default_email_policy).parsebytes(archive.read(matches[0]))
    requirements: dict[str, Requirement] = {}
    for value in metadata.get_all("Requires-Dist", []):
        requirement = Requirement(value)
        requirements[canonicalize_name(requirement.name)] = requirement
    return requirements


def _venv_python(venv: Path) -> Path:
    if sys.platform == "win32":
        return venv / "Scripts" / "python.exe"
    return venv / "bin" / "python"


def _venv_console(venv: Path) -> Path:
    if sys.platform == "win32":
        return venv / "Scripts" / "ai-bom.exe"
    return venv / "bin" / "ai-bom"


def _is_relative_to(path: Path, parent: Path) -> bool:
    try:
        path.relative_to(parent.resolve())
        return True
    except ValueError:
        return False


def _runtime_env_with_locked_dependencies() -> dict[str, str]:
    env = os.environ.copy()
    dependency_roots = _locked_dependency_roots()
    existing = env.get("PYTHONPATH")
    env["PYTHONPATH"] = os.pathsep.join([*map(str, dependency_roots), existing] if existing else map(str, dependency_roots))
    return env


def _locked_dependency_roots() -> list[Path]:
    roots: set[Path] = set()
    for module_name in ("attrs", "jsonschema", "jsonschema_specifications", "packaging", "referencing", "rpds", "yaml"):
        module = importlib.import_module(module_name)
        module_file = getattr(module, "__file__", None)
        if module_file is None:
            continue
        root = Path(module_file).resolve().parent.parent
        if _is_relative_to(root, ROOT / "src"):
            continue
        roots.add(root)
    return sorted(roots)


if __name__ == "__main__":
    raise SystemExit(main())
