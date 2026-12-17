"""Names written in an ontology, resolved to the ontology that defines them."""
from __future__ import annotations

import re
from typing import Any

from piip.model import Ontology, OntologySet

_PREFIX_RE = re.compile(r"^(\w+):(.+)$")


class TypeError_(ValueError):
    """A name that cannot be resolved."""


def definition(ont: Ontology, name: str) -> tuple[str, Any] | None:
    """Return (category, definition) of a name defined in ont."""
    for category, items in (
        ("base", ont.base_types),
        ("enum", ont.enums),
        ("value", ont.value_types),
        ("component", ont.components),
        ("archetype", ont.archetypes),
        ("system", ont.systems),
    ):
        for item in items:
            if item.name == name:
                return category, item
    return None


def resolve_name(ref: str, scope: Ontology, ont_set: OntologySet) -> tuple[Ontology, str, str, Any]:
    """Resolve a possibly prefixed name written in scope.

    Returns (defining ontology, bare name, category, definition).
    """
    pm = _PREFIX_RE.match(ref)
    if pm:
        prefix, bare = pm.group(1), pm.group(2)
        links = [lo for lo in scope.linked_ontologies if lo.prefix == prefix]
        if not links:
            raise TypeError_(f"unknown prefix '{prefix}'")
        candidates = []
    else:
        bare = ref
        links = [lo for lo in scope.linked_ontologies if not lo.prefix]
        candidates = [scope]
    for lo in links:
        target = ont_set.by_name(lo.name)
        if target is None:
            raise TypeError_(f"linked ontology '{lo.name}' not loaded")
        candidates.append(target)
    for ont in candidates:
        found = definition(ont, bare)
        if found is not None:
            return ont, bare, found[0], found[1]
    raise TypeError_(f"'{ref}' not found")


def value_type_chain(ont: Ontology, value_type: Any, ont_set: OntologySet) -> list[tuple[Ontology, Any]]:
    """The ValueType and its bases, most derived first, each with the ontology that defines it.

    Extends resolves in the ontology that writes it. The chain ends at a base that does not resolve;
    the semantic checks report that base.
    """
    chain: list[tuple[Ontology, Any]] = []
    seen: set[tuple[str, str]] = set()
    while (ont.name, value_type.name) not in seen:
        seen.add((ont.name, value_type.name))
        chain.append((ont, value_type))
        if not value_type.extends:
            break
        try:
            ont, _bare, category, value_type = resolve_name(value_type.extends, ont, ont_set)
        except TypeError_:
            break
        if category != "value":
            break
    return chain


def is_error(ont: Ontology, value_type: Any, ont_set: OntologySet) -> bool:
    """An error is a ValueType that extends Core.Error, directly or through other ValueTypes. Error itself is none."""
    chain = value_type_chain(ont, value_type, ont_set)
    return any(base_ont.name == "Core" and base.name == "Error" for base_ont, base in chain[1:])
