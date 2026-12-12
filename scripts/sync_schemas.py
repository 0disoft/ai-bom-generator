"""Check or copy public schema bytes into their runtime packages."""
import argparse
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / "src/ai_bom_generator"
LEGACY = {"output-manifest-v1", "output-manifest-v2", "summary-v1", "summary-v2", "warning-report-v1"}


def package_path(source):
    name = source.name.removeprefix("aibom-").removesuffix(".schema.json")
    if name.startswith("config-"):
        module = "config"
    elif name == "spdx-ai-preview":
        module = "exporters/spdx_ai"
    elif name in LEGACY:
        module = "review"
    else:
        module = "bundle"
    return PACKAGE / module / "schema" / source.name


def schema_pairs():
    return {package_path(src): src for src in sorted((ROOT / "schemas").glob("aibom-*.schema.json"))}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true", help="Update runtime copies from schemas/.")
    args = parser.parse_args()
    pairs = schema_pairs()
    unexpected = set(PACKAGE.rglob("schema/aibom-*.schema.json")) - pairs.keys()
    for dest, src in pairs.items():
        data = src.read_bytes()
        if not dest.exists() or dest.read_bytes() != data:
            if args.write:
                dest.write_bytes(data)
            else:
                unexpected.add(dest)
    for path in sorted(unexpected):
        print("Schema mismatch", path.relative_to(ROOT))
    return int(bool(unexpected))


if __name__ == "__main__":
    raise SystemExit(main())
