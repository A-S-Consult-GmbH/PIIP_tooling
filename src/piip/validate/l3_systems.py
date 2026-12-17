"""L3 checks for System contracts: the keys of an Operation, the Errors it lists, constructors and Handles."""
from __future__ import annotations

from collections.abc import Iterator

from piip.model import Member, Ontology, OntologySet, Operation, System
from piip.types import TypeError_, TypeExpr, is_error, parse_type, resolve_name

_IN_DATA = (
    "a System is passed to an Operation as Handle<> and not stored in data; "
    "record the systemId (UUID) if the instance must be named"
)


def _walk(expr: TypeExpr) -> Iterator[tuple[str, TypeExpr]]:
    """Each node of a type expression with the kind of its parent ("" for the outermost)."""
    parent = ""
    node: TypeExpr | None = expr
    while node is not None:
        yield parent, node
        parent, node = node.kind, node.arg


def _handle_of(expr: TypeExpr) -> TypeExpr | None:
    """The System of a plain Handle<S>."""
    if expr.kind == "Handle" and expr.arg is not None and expr.arg.category == "system":
        return expr.arg
    return None


def _holds_system(expr: TypeExpr) -> bool:
    """A Handle, or a System that is not the target of a Link or Data (reported by the semantic checks)."""
    return any(
        node.kind == "Handle" or (node.kind == "named" and node.category == "system" and parent not in ("Link", "Data"))
        for parent, node in _walk(expr)
    )


def _member_types(members: list[Member], ont: Ontology, ont_set: OntologySet) -> dict[str, TypeExpr]:
    """Member types that resolve; the others are reported where the member is declared."""
    result: dict[str, TypeExpr] = {}
    for member in members:
        try:
            result[member.name] = parse_type(member.type_ref, ont, ont_set)
        except TypeError_:
            continue
    return result


def _is_constructor(operation: Operation, ont: Ontology, system: System, ont_set: OntologySet) -> bool:
    """A static Operation whose only output is a Handle of the System itself."""
    if not operation.static or len(operation.outputs) != 1:
        return False
    outputs = list(_member_types(operation.outputs, ont, ont_set).values())
    target = _handle_of(outputs[0]) if outputs else None
    return target is not None and (target.ontology, target.name) == (ont.name, system.name)


def _check_handles(expr: TypeExpr, where: str, errors: list[str], *, plain: bool = False) -> None:
    """Handle<S> names a System, a System is passed as Handle<S>, and where plain is set the Handle is not wrapped."""
    for depth, (parent, node) in enumerate(_walk(expr)):
        if node.kind == "Handle":
            if _handle_of(node) is None:
                errors.append(f"{where}: {node} needs a System")
            elif plain and depth:
                errors.append(f"{where}: write a plain {node} here, not {expr}")
            return
        if node.kind == "named" and node.category == "system" and parent not in ("Link", "Data"):
            errors.append(f"{where}: System '{node}' must be wrapped in Handle<>")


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


def _check_system(ont: Ontology, system: System, ont_set: OntologySet, ctx: str) -> list[str]:
    """Handles in Operations, and constructors: static, returning only the Handle of the System, taking the same Systems."""
    errors: list[str] = []
    own = (ont.name, system.name)
    held: dict[str, list[TypeExpr]] = {}
    for operation in system.operations:
        octx = f"{ctx} Operation '{operation.name}'"
        inputs = _member_types(operation.inputs, ont, ont_set)
        outputs = _member_types(operation.outputs, ont, ont_set)
        constructor = _is_constructor(operation, ont, system, ont_set)
        for name, expr in inputs.items():
            _check_handles(expr, f"{octx} In '{name}'", errors, plain=constructor)
        for name, expr in outputs.items():
            _check_handles(expr, f"{octx} Out '{name}'", errors)
        returned = [node.arg for expr in outputs.values() for _parent, node in _walk(expr) if node.kind == "Handle"]
        returns_own = any(arg is not None and (arg.ontology, arg.name) == own for arg in returned)
        if constructor:
            held[operation.name] = sorted(
                (target for expr in inputs.values() if (target := _handle_of(expr)) is not None),
                key=lambda target: (target.ontology, target.name),
            )
        elif returns_own and operation.static:
            errors.append(f"{octx}: a constructor returns the Handle of its System and nothing else")
        elif returns_own:
            errors.append(f"{octx}: returns the Handle of its System but is not Static; a constructor is a static Operation")
        elif returned:
            errors.append(f"{octx}: only a constructor returns a Handle, so that every instance has one scope that created it")
    if len({tuple((t.ontology, t.name) for t in targets) for targets in held.values()}) > 1:
        detail = "; ".join(
            f"'{name}' takes {', '.join(str(t) for t in targets) or 'none'}" for name, targets in held.items()
        )
        errors.append(f"{ctx}: the constructors of a System take the same Handles, but {detail}")
    return errors


def run_system_checks(ont_set: OntologySet) -> list[str]:
    errors: list[str] = []
    for ont in ont_set.ontologies:
        for label, owners in (("BaseType", ont.base_types), ("Component", ont.components), ("ValueType", ont.value_types)):
            for owner in owners:
                for name, expr in _member_types(owner.members, ont, ont_set).items():
                    if _holds_system(expr):
                        errors.append(f"{ont.filename}: {label} '{owner.name}', Member '{name}': {_IN_DATA}")
        for system in ont.systems:
            ctx = f"{ont.filename}: System '{system.name}'"
            errors.extend(_check_system(ont, system, ont_set, ctx))
            names = [operation.name for operation in system.operations]
            errors.extend(f"{ctx}: duplicate Operation '{name}'" for name in sorted({n for n in names if names.count(n) > 1}))
            for operation in system.operations:
                octx = f"{ctx} Operation '{operation.name}'"
                errors.extend(_check_errors(operation, ont, ont_set, octx))
    return errors
