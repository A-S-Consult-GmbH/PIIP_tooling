"""L3 checks for System contracts: the keys of an Operation and the Errors it lists."""
from __future__ import annotations

from piip.model import Ontology, OntologySet, Operation
from piip.types import TypeError_, is_error, resolve_name


def _check_errors(operation: Operation, ont: Ontology, ont_set: OntologySet, ctx: str) -> list[str]:
    """Every entry of Errors is a ValueType that extends Error."""
    errors: list[str] = []
    for ref in operation.errors:
        try:
            e_ont, _bare, category, decl = resolve_name(ref, ont, ont_set)
        except TypeError_ as exc:
            errors.append(f"{ctx} Errors: {exc}")
            continue
        if category != "value" or not is_error(e_ont, decl, ont_set):
            base = " itself is the base of all errors" if (e_ont.name, decl.name) == ("Core", "Error") else " is not an error"
            errors.append(f"{ctx} Errors: '{ref}'{base}; list a ValueType that extends Error")
    return errors


def run_system_checks(ont_set: OntologySet) -> list[str]:
    errors: list[str] = []
    for ont in ont_set.ontologies:
        for system in ont.systems:
            ctx = f"{ont.filename}: System '{system.name}'"
            names = [operation.name for operation in system.operations]
            errors.extend(f"{ctx}: duplicate Operation '{name}'" for name in sorted({n for n in names if names.count(n) > 1}))
            for operation in system.operations:
                octx = f"{ctx} Operation '{operation.name}'"
                errors.extend(_check_errors(operation, ont, ont_set, octx))
    return errors
