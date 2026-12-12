"""Build reviewable configuration drafts. Recursive discovery requires explicit opt-in."""
import json
from pathlib import Path
import re
import tomllib

from ai_bom_generator.collectors.artifacts import ArtifactEstimate, collect_artifacts
from ai_bom_generator.collectors.dependency_files import detect_dependency_format
from ai_bom_generator.config.graph import project
from ai_bom_generator.config.loader import DISCOVERED_CONFIG_NAME, MAX_CONFIG_BYTES, LoadedConfig, _validate_config_schema
from ai_bom_generator.errors import InvalidInputError
from ai_bom_generator.security import PathPolicy, Redactor

_DEPENDENCY_NAMES = (
    "uv.lock", "poetry.lock", "Pipfile.lock", "requirements.txt",
    "requirements.lock", "conda-lock.yml", "conda-lock.yaml",
)


def _present(policy: PathPolicy, name: str) -> bool:
    path = policy.root / name
    return not path.is_symlink() and path.is_file()


def _dependencies(policy: PathPolicy):
    return [name for name in _DEPENDENCY_NAMES if _present(policy, name) and detect_dependency_format(name, None)]


def starter_config(policy: PathPolicy) -> str:
    lines = [
        'schema_version = "1"',
        "",
        "[model]",
        '# name = "your-model-name"',
        '# version = "your-model-version"',
    ]
    if _present(policy, "MODEL_CARD.md"):
        lines.append('model_card = "MODEL_CARD.md"')
    lines.extend([
        "",
        "[artifacts]",
        "# Use bounded discovery, or set discovery = false and specify include patterns.",
        "discovery = true",
        '# include = ["models/*.safetensors"]',
    ])
    for name in _dependencies(policy):
        lines.extend(["", "[[dependencies]]", f'path = "{name}"'])
    return "\n".join(lines) + "\n"


def write_starter_config(policy: PathPolicy, output: Path, text: str) -> None:
    """Only the explicit creation of a root aibom.toml may write inside a project."""
    try:
        parent = output.parent.resolve(strict=True)
        destination = parent / output.name
        if policy.is_inside_root(destination) and destination != policy.root / DISCOVERED_CONFIG_NAME:
            raise InvalidInputError("Inside the model directory, init may only create aibom.toml.", "input")
        with destination.open("x", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
    except FileExistsError as exc:
        raise InvalidInputError(f"Refusing to overwrite existing path: {output}", "output") from exc
    except OSError as exc:
        raise InvalidInputError(f"Cannot create config at {output}: {exc}", "output") from exc


def _unique_id(label: str, used: set[str]) -> str:
    stem = re.sub("[^a-z0-9_-]+", "-", label.lower()).strip("-_") or "model"
    if not stem[0].isalpha():
        stem = "model-" + stem
    candidate = stem[:64]
    index = 1
    while candidate in used:
        index += 1
        suffix = f"-{index}"
        candidate = stem[:64-len(suffix)] + suffix
    used.add(candidate)
    return candidate


def _discover_models(policy: PathPolicy) -> dict[str, list[str]]:
    estimate = ArtifactEstimate()
    warnings = []
    collect_artifacts(LoadedConfig(None, {"artifacts": {"discovery": True}}), policy, warnings, estimate=estimate)
    if any(w.code not in ("SKIPPED_SYMLINK", "MISSING_ARTIFACT") for w in warnings) or len(estimate.sizes) > 256:
        raise InvalidInputError("Discovery exceeds the starter limits. Narrow the project or declare groups manually.")
    groups: dict[str, list[str]] = {}
    redactor = Redactor("strict")
    for relative in sorted(estimate.sizes):
        if (not relative.isprintable() or any(c in relative for c in "*?[]\\")
                or redactor.redact_text(relative) != relative):
            raise InvalidInputError("A discovered filename cannot be safely represented. Declare groups manually.")
        policy.validate_relative_glob(relative, "Starter")
        path = Path(relative)
        if path.parent == Path(".") or path.parent == Path("models"):
            # Keep numbered shards of a flat model in one group.
            stem = re.sub(r"-\d+-of-\d+$", "", path.stem)
            key = f"file:{path.parent}/{stem}"
        else:
            key = "dir:" + ("/".join(path.parts[:2]) if path.parts[0] == "models" else path.parts[0])
        groups.setdefault(key, []).append(relative)
    if not groups:
        return {"model-a": [], "model-b": []}
    if not 2 <= len(groups) <= 32:
        raise InvalidInputError("Expected 2 to 32 model groups. Use --model-id for a single model.")
    used: set[str] = set()
    return {_unique_id(Path(key.split(":", 1)[1]).name, used): paths for key, paths in groups.items()}


def graph_starter(policy: PathPolicy, model_id: str | None, multi: bool) -> str:
    if model_id is not None and not re.fullmatch("[a-z][a-z0-9_-]{0,63}", model_id):
        raise InvalidInputError("Use a lowercase model ID starting with a letter and up to 64 characters.")
    groups = _discover_models(policy) if multi else {model_id or "root": []}
    used = set(groups)
    lines = ['schema_version = "2"', "", "# Review IDs and ownership before generation."]
    for key in groups:
        lines.extend(["[[models]]", f'id = "{key}"'])
        if multi or model_id:
            lines.append(f'name = "{key}"')
        if not multi and _present(policy, "MODEL_CARD.md"):
            lines.append('model_card = "MODEL_CARD.md"')
        lines.append("")
    if multi:
        for key, paths in groups.items():
            if not paths:
                lines.append(f'# Add an [[artifacts]] group owned by "{key}".')
                continue
            group = _unique_id(f"{key}-weights", used)
            lines.extend(["[[artifacts]]", f'id = "{group}"', f'owner = "{key}"',
                          f"include = {json.dumps(paths, ensure_ascii=False)}", ""])
    else:
        lines.extend(["[selection]", "discovery = true", ""])
    for i, path in enumerate(_dependencies(policy)):
        label = f"{model_id}-dependencies-{i}" if model_id else f"dependencies-{i}"
        key = _unique_id(label, used)
        lines.extend(["[[dependencies]]", f'id = "{key}"', f'path = "{path}"', ""])
    text = "\n".join(lines) + "\n"
    if len(text.encode()) > MAX_CONFIG_BYTES:
        raise InvalidInputError("Starter exceeds the configuration size limit.")
    data = tomllib.loads(text)
    _validate_config_schema(data)
    project(data)
    return text
