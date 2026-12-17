"""L2 — JSON Schema structural validation via jsonschema (in-process)."""
from __future__ import annotations

import json
from pathlib import Path

import jsonschema
import yaml

_VALIDATOR_DIR = Path(__file__).resolve().parent
ONTOLOGY_SCHEMA_PATH = _VALIDATOR_DIR / "piip_schema.json"

_ontology_schema: dict | None = None

def get_ontology_schema() -> dict:
    global _ontology_schema
    if _ontology_schema is None:
        with open(ONTOLOGY_SCHEMA_PATH, encoding="utf-8") as f:
            _ontology_schema = json.load(f)
    return _ontology_schema # type: ignore

def _causes(error: jsonschema.ValidationError) -> list[jsonschema.ValidationError]:
    """The errors of the alternative the author meant.

    A document is one of several root types and a value one of several forms. The alternative whose
    errors reach deepest into the document is the one the author meant; all its errors are reported.
    """
    if not error.context:
        return [error]
    alternatives: dict[object, list[jsonschema.ValidationError]] = {}
    for sub in error.context:
        alternatives.setdefault(sub.relative_schema_path[0], []).append(sub)
    meant = max(alternatives.values(), key=lambda subs: max(len(sub.absolute_path) for sub in subs))
    return [cause for sub in meant for cause in _causes(sub)]


def run_json_schema(files: list[Path], schema: dict) -> int:
    """Validate each file against a JSON Schema. Returns number of files with errors."""
    validator = jsonschema.Draft202012Validator(
        schema,
        format_checker=jsonschema.FormatChecker(),
    )
    errors = 0
    for f in files:
        with open(f, encoding="utf-8-sig") as fh:
            data = yaml.safe_load(fh)
        file_errors = list(validator.iter_errors(data))
        if file_errors:
            printed: set[str] = set()
            for err in file_errors:
                for cause in _causes(err):
                    path = ".".join(str(p) for p in cause.absolute_path) or "(root)"
                    line = f"  {f.name}::{path}: {cause.message}"
                    if line not in printed:
                        printed.add(line)
                        print(line)
            errors += 1
        else:
            print(f"  ok: {f.name}")
    return errors
