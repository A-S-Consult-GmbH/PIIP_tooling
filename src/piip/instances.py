"""PIIP InstanceSet loading and semantic validation."""
from __future__ import annotations

import re
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from piip.model import Component, LinkedOntology, Ontology, OntologySet
from piip.types import TypeError_, resolve_name, value_type_chain

_PREFIX_RE = re.compile(r"^(?P<prefix>[^:]+):(?P<name>.+)$")
_CONTAINER_RE = re.compile(r"^(?P<kind>Optional|Set|List|Link|Data)<(?P<inner>.+)>$")


class InstanceLoadError(ValueError):
    """Raised when an InstanceSet document cannot be loaded."""


def _names(raw: Any) -> list[str]:
    """A list of names as written; anything else is left to the schema check (L2)."""
    return [name for name in raw if isinstance(name, str)] if isinstance(raw, list) else []


@dataclass
class EntityInstance:
    identifier: str
    components: dict[str, Any] = field(default_factory=dict)
    archetypes: list[str] = field(default_factory=list)


@dataclass
class InstanceSet:
    name: str
    filename: str
    linked_ontologies: list[LinkedOntology] = field(default_factory=list)
    entities: list[EntityInstance] = field(default_factory=list)
    source_path: Path | None = None

    @classmethod
    def from_raw(
        cls,
        raw: dict[str, Any],
        filename: str,
        source_path: Path | None = None,
    ) -> InstanceSet:
        return cls(
            name=raw.get("Name", ""),
            filename=filename,
            linked_ontologies=LinkedOntology.list_from_raw(raw.get("LinkedOntologies")),
            entities=[
                EntityInstance(
                    identifier=str(entity.get("Id", "")),
                    components=entity.get("Components") or {},
                    archetypes=_names(entity.get("Archetypes")),
                )
                for entity in (raw.get("Entities") or [])
                if isinstance(entity, dict)
            ],
            source_path=source_path,
        )

    @classmethod
    def from_yaml(cls, path: Path) -> InstanceSet:
        text = path.read_text(encoding="utf-8-sig")
        data = yaml.safe_load(text)
        if not isinstance(data, list):
            raise InstanceLoadError(f"No InstanceSet root found in {path.name}")
        for item in data:
            if isinstance(item, dict) and "InstanceSet" in item:
                raw = item["InstanceSet"]
                if not isinstance(raw, dict):
                    raise InstanceLoadError(f"InstanceSet body is not a mapping in {path.name}")
                return cls.from_raw(raw, path.name, source_path=path)
        raise InstanceLoadError(f"No InstanceSet root found in {path.name}")


def _is_instance_file(path: Path) -> bool:
    data = yaml.safe_load(path.read_text(encoding="utf-8-sig"))
    return isinstance(data, list) and any(
        isinstance(item, dict) and "InstanceSet" in item for item in data
    )


def collect_instance_files(entry: Path) -> list[Path]:
    """Collect InstanceSet YAML files without treating them as ontologies."""
    if not entry.exists():
        raise InstanceLoadError(f"entry not found: {entry}")
    candidates = [entry] if entry.is_file() else sorted(entry.rglob("*.yaml"))
    return [
        path
        for path in candidates
        if not any(marker in path.name for marker in (".glossary.", ".translation."))
        and _is_instance_file(path)
    ]


def load_instance_sets(entries: list[Path]) -> list[InstanceSet]:
    result: list[InstanceSet] = []
    for entry in entries:
        for path in collect_instance_files(entry):
            result.append(InstanceSet.from_yaml(path))
    return result


def _linked_sources(instance_set: InstanceSet, ont_set: OntologySet):
    for link in instance_set.linked_ontologies:
        target = ont_set.by_name(link.name)
        if target is not None:
            yield link, target


def _resolve_component(
    reference: str,
    instance_set: InstanceSet,
    ont_set: OntologySet,
) -> tuple[Component | None, str | None]:
    if not isinstance(reference, str):
        return None, "Component name must be a string"
    match = _PREFIX_RE.match(reference)
    if match:
        prefix = match.group("prefix")
        name = match.group("name")
        for link, target in _linked_sources(instance_set, ont_set):
            if link.prefix == prefix:
                component = next((c for c in target.components if c.name == name), None)
                if component is None:
                    return None, f"Component '{name}' not found in '{link.name}'"
                return component, None
        return None, f"unknown ontology prefix '{prefix}'"

    matches = [
        component
        for _link, target in _linked_sources(instance_set, ont_set)
        for component in target.components
        if component.name == reference
    ]
    if not matches:
        return None, f"Component '{reference}' not found in linked ontologies"
    if len(matches) > 1:
        return None, f"Component '{reference}' is ambiguous; use an ontology prefix"
    return matches[0], None


def _resolve(
    reference: str,
    scope: Any,
    ont_set: OntologySet,
    category: str,
) -> tuple[Any, Ontology] | None:
    """Resolve a name in the document that writes it; return the definition and the ontology that defines it.

    scope is the InstanceSet for a name written in an instance, and the defining Ontology for the
    type of a member: its prefixes are those of that ontology, not of the InstanceSet.
    """
    if isinstance(scope, Ontology):
        try:
            owner, _bare_name, found, item = resolve_name(reference, scope, ont_set)
        except TypeError_:
            return None
        return (item, owner) if found == category else None

    instance_set = scope
    match = _PREFIX_RE.match(reference)
    if match:
        prefix = match.group("prefix")
        name = match.group("name")
        for link, target in _linked_sources(instance_set, ont_set):
            if link.prefix != prefix:
                continue
            collections = {
                "base": target.base_types,
                "enum": target.enums,
                "value": target.value_types,
                "archetype": target.archetypes,
            }
            for item in collections.get(category, []) if category else sum(collections.values(), []):
                if item.name == name:
                    return item, target
            return None
        return None

    collections_by_category = {
        "base": lambda source: source.base_types,
        "enum": lambda source: source.enums,
        "value": lambda source: source.value_types,
        "archetype": lambda source: source.archetypes,
    }
    sources = [target for _link, target in _linked_sources(instance_set, ont_set)]
    matches = [
        (item, source)
        for source in sources
        for item in (
            collections_by_category[category](source)
            if category
            else [*source.base_types, *source.enums, *source.value_types, *source.archetypes]
        )
        if item.name == reference
    ]
    return matches[0] if len(matches) == 1 else None


def _resolve_type(reference: str, scope: Any, ont_set: OntologySet, category: str) -> Any:
    resolved = _resolve(reference, scope, ont_set, category)
    return resolved[0] if resolved is not None else None


def _bare(reference: str) -> str:
    return reference.split(":", 1)[1] if ":" in reference else reference


def _required_components(archetype: Any, ont_set: OntologySet, seen: set[str] | None = None) -> set[str]:
    """Bare names of all Components an Archetype requires, including those of included Archetypes."""
    seen = seen if seen is not None else set()
    if archetype.name in seen:
        return set()
    seen.add(archetype.name)
    required = {_bare(component) for component in archetype.components}
    for include in archetype.includes:
        included = next(
            (a for ont in ont_set.ontologies for a in ont.archetypes if a.name == _bare(include)), None
        )
        if included is not None:
            required |= _required_components(included, ont_set, seen)
    return required


def _check_declared_archetypes(
    entity: EntityInstance, instance_set: InstanceSet, ont_set: OntologySet, tag: str, present: set[str]
) -> list[str]:
    """Declared Archetypes must exist and be fulfilled. The list is not exhaustive (Open World)."""
    errors: list[str] = []
    for reference in entity.archetypes:
        archetype = _resolve_type(reference, instance_set, ont_set, "archetype")
        if archetype is None:
            errors.append(f"{tag}: Entity '{entity.identifier}' Archetypes: unknown Archetype '{reference}'")
            continue
        missing = sorted(_required_components(archetype, ont_set) - present)
        if missing:
            errors.append(
                f"{tag}: Entity '{entity.identifier}' does not fulfil declared Archetype '{reference}': "
                f"missing {', '.join(missing)}"
            )
    return errors


def _is_uuid(value: Any) -> bool:
    if not isinstance(value, str):
        return False
    try:
        uuid.UUID(value)
    except (ValueError, AttributeError):
        return False
    return True


def _is_optional(type_ref: str) -> bool:
    return type_ref.startswith("Optional<") and type_ref.endswith(">")


def _value_type_members(value_type: Any, owner: Ontology, ont_set: OntologySet) -> list[tuple[Any, Ontology]]:
    """Inherited and own members in declaration order, each with the ontology that declares it."""
    chain = value_type_chain(owner, value_type, ont_set)
    return [(member, declares) for declares, declared in reversed(chain) for member in declared.members]


def _by_name(value: list[Any], members: dict[str, Any]) -> dict[str, Any] | None:
    """A value written by order as the one with names; None unless it has one entry per Member.

    null leaves a Member out.
    """
    if len(value) != len(members):
        return None
    return {name: item for name, item in zip(members, value) if item is not None}


TYPE_KEY = "Type"


def _extends(value_type: Any, owner: Ontology, base: Any, ont_set: OntologySet) -> bool:
    """True if value_type is base or inherits from it via Extends (transitively)."""
    return any(declared is base for _ont, declared in value_type_chain(owner, value_type, ont_set))


def _subtypes_with(base: Any, names: set[str], ont_set: OntologySet) -> list[tuple[Any, Ontology]]:
    """Subtypes of base that have all the named members, each with the ontology that defines it."""
    return [
        (candidate, ont)
        for ont in ont_set.ontologies
        for candidate in ont.value_types
        if candidate is not base
        and _extends(candidate, ont, base, ont_set)
        and names <= {member.name for member, _owner in _value_type_members(candidate, ont, ont_set)}
    ]


def _written_name(item: Any, ont: Ontology, instance_set: InstanceSet) -> str | None:
    """The name of a definition of ont as the InstanceSet writes it; None if the InstanceSet does not link ont."""
    for link in instance_set.linked_ontologies:
        if link.name == ont.name:
            return f"{link.prefix}:{item.name}" if link.prefix else item.name
    return None


def _shown(item: Any, ont: Ontology, instance_set: InstanceSet) -> str:
    """A definition named for the author of the InstanceSet."""
    written = _written_name(item, ont, instance_set)
    return f"'{written}'" if written else f"'{item.name}' of {ont.name}"


def _unwrapped(type_ref: str) -> str:
    return type_ref[len("Optional<"):-1] if type_ref.startswith("Optional<") else type_ref


def member_types(path: str, ont_set: OntologySet) -> list[str] | str:
    """The types of the Member a MemberPath leads to, without Optional<>, or the reason why there is none.

    Subtypes can have a Member of the same name with different types, so there can be several.
    """
    where, *names = path.split(".")
    members = next(([(m, ont) for m in c.members] for ont in ont_set.ontologies for c in ont.components if c.name == where), None)
    if members is None:
        return f"there is no Component '{where}'"
    types: list[tuple[str, Ontology]] = []
    for name in names:
        found = [(_unwrapped(member.type_ref), ont) for member, ont in members if member.name == name]
        if not found and types and not members:
            in_list = types[0][0].startswith(("List<", "Set<"))
            return f"'{where}' is a {types[0][0]}" + (", a path cannot lead into it" if in_list else " and has no Members")
        if not found:
            return f"'{where}' has no Member '{name}'"
        where, types = f"{where}.{name}", found
        declared = [d for type_ref, scope in types if (d := _resolve(type_ref, scope, ont_set, "value"))]
        members = [m for d in declared for v in [d, *_subtypes_with(d[0], set(), ont_set)] for m in _value_type_members(*v, ont_set)]
    return [type_ref for type_ref, _ont in types] or "it names no Member"


def _validate_value(
    value: Any,
    type_ref: str,
    instance_set: InstanceSet,
    ont_set: OntologySet,
    path: str,
    scope: Any,
) -> list[str]:
    """Check a value against type_ref; scope is the document that writes type_ref."""
    errors: list[str] = []
    match = _CONTAINER_RE.match(type_ref)
    if match:
        kind = match.group("kind")
        inner = match.group("inner")
        if kind == "Optional":
            if value is None:
                return []
            return _validate_value(value, inner, instance_set, ont_set, path, scope)
        if kind in ("Set", "List"):
            if not isinstance(value, list):
                return [f"{path}: expected {kind} value"]
            for index, item in enumerate(value):
                errors.extend(
                    _validate_value(item, inner, instance_set, ont_set, f"{path}[{index}]", scope)
                )
            return errors
        if kind == "Link":
            # Core gives the value of a Link as Type; a Core without it (before 1.2) means a UUID.
            link = _resolve_type("Link<>", scope, ont_set, "base")
            mapped = link.mapped_type if link is not None and link.mapped_type else "Core:UUID"
            if _check_base_value(value, "Link<>", mapped):
                return [f"{path}: expected {_bare(mapped)} for Link<{inner}>"]
            return []
        if kind == "Data":
            if not isinstance(value, dict):
                return [f"{path}: expected mapping for Data<{inner}>"]
            return []

    if _resolve_type(type_ref, scope, ont_set, "archetype") is not None:
        return [f"{path}: Archetype '{type_ref}' must be wrapped in Link<> or Data<>"]

    enum = _resolve_type(type_ref, scope, ont_set, "enum")
    if enum is not None:
        if value not in enum.values:
            return [f"{path}: '{value}' is not a value of Enum '{type_ref}'"]
        return []

    declared = _resolve(type_ref, scope, ont_set, "value")
    if declared is not None:
        value_type, owner = declared
        shown = _shown(value_type, owner, instance_set)
        if not isinstance(value, (dict, list)):
            return [f"{path}: expected mapping or list for ValueType {shown}"]
        if isinstance(value, dict) and TYPE_KEY in value:
            # Type is written in the instance: its prefix is one of the InstanceSet.
            concrete_ref = value[TYPE_KEY]
            concrete = (
                _resolve(concrete_ref, instance_set, ont_set, "value")
                if isinstance(concrete_ref, str)
                else None
            )
            if concrete is None:
                return [f"{path}.{TYPE_KEY}: unknown ValueType '{concrete_ref}'"]
            if not _extends(concrete[0], concrete[1], value_type, ont_set):
                return [f"{path}.{TYPE_KEY}: ValueType '{concrete_ref}' does not extend {shown}"]
            (value_type, owner), shown = concrete, f"'{concrete_ref}'"
        members = {
            member.name: (member, declares)
            for member, declares in _value_type_members(value_type, owner, ont_set)
        }
        if isinstance(value, list):
            named = _by_name(value, members)
            if named is None:
                has_subtypes = _subtypes_with(value_type, set(), ont_set)
                return [
                    f"{path}: expected one entry per Member of ValueType {shown} "
                    f"({', '.join(members) or 'none'}), got {len(value)}"
                    + (f"; a subtype is written with names and {TYPE_KEY}" if has_subtypes else "")
                ]
            value = named
        unknown = [name for name in value if name != TYPE_KEY and name not in members]
        subtypes = _subtypes_with(value_type, set(value) - {TYPE_KEY}, ont_set) if unknown and TYPE_KEY not in value else []
        if subtypes:
            names = ", ".join(f"'{name}'" for name in unknown)
            written = [_written_name(item, ont, instance_set) for item, ont in subtypes]
            hint = ", ".join(name or item.name for (item, _ont), name in zip(subtypes, written))
            unlinked = sorted({ont.name for (_item, ont), name in zip(subtypes, written) if name is None})
            errors.append(
                f"{path}: {names} not in ValueType {shown}; add {TYPE_KEY} to name the subtype ({hint})"
                + (f"; link {', '.join(unlinked)} to write it" if unlinked else "")
            )
        else:
            errors.extend(f"{path}.{name}: unknown member of ValueType {shown}" for name in unknown)
        for name, (member, declares) in members.items():
            if name not in value:
                if not _is_optional(member.type_ref):
                    errors.append(f"{path}.{name}: required member is missing")
            else:
                errors.extend(
                    _validate_value(value[name], member.type_ref, instance_set, ont_set, f"{path}.{name}", declares)
                )
        return errors

    base_type = _resolve_type(type_ref, scope, ont_set, "base")
    if base_type is None:
        return [f"{path}: unknown type '{type_ref}'"]
    expected = _check_base_value(value, type_ref, base_type.mapped_type)
    if expected:
        return [f"{path}: expected {expected}"]
    if _bare(type_ref) == "MemberPath" and isinstance(reason := member_types(value, ont_set), str):
        return [f"{path}: '{value}': {reason}"]
    return []


def _check_base_value(value: Any, type_ref: str, mapped: str) -> str | None:
    """The kind of value expected if value does not fit the BaseType, else None."""
    if type_ref in ("UUID", "Entity") or mapped.endswith(":UUID"):
        if not _is_uuid(value):
            return "UUID"
    elif mapped.endswith("string") or type_ref in ("String", "VersionId", "Uri", "Json"):
        if not isinstance(value, str):
            return "string"
    elif mapped.endswith("language"):
        # YAML reads no (Norwegian) as false
        if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z]{2,3}(-[A-Za-z0-9]{1,8})*", value):
            return "language tag such as de or en-GB, in quotes if YAML reads it as another value (\"no\")"
    elif mapped.endswith("boolean") or type_ref == "Boolean":
        if not isinstance(value, bool):
            return "boolean"
    elif mapped.endswith("integer") or type_ref in ("Integer", "Index"):
        if not isinstance(value, int) or isinstance(value, bool):
            return "integer"
    elif mapped.endswith("double") or type_ref in (
        "Real",
        "AngleValue",
        "LengthValue",
        "CurvatureValue",
        "SlopeValue",
        "SpeedValue",
    ):
        if not isinstance(value, (int, float)) or isinstance(value, bool):
            return "number"
    return None


def _canonical_uuid(value: Any) -> Any:
    return str(uuid.UUID(value)) if _is_uuid(value) else value


def _order_key(value: Any) -> str:
    """A text that is the same for equal values, to compare Sets without their order."""
    if isinstance(value, dict):
        return "{" + ",".join(sorted(f"{key!r}:{_order_key(item)}" for key, item in value.items())) + "}"
    if isinstance(value, list):
        return "[" + ",".join(_order_key(item) for item in value) + "]"
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return repr(float(value))
    return repr(value)


def _canonical(value: Any, type_ref: str, instance_set: InstanceSet, ont_set: OntologySet, scope: Any) -> Any:
    """The value of type_ref independent of how a file writes it; scope is the document that writes type_ref.

    A ValueType names its concrete type by IRI, whether Type gives it with any prefix or leaves the declared
    type implied, and its Members, also if they are written by order. UUIDs compare without case, Sets
    without order. What does not fit its type stays as written: the value checks report it.
    """
    match = _CONTAINER_RE.match(type_ref)
    if match:
        kind, inner = match.group("kind"), match.group("inner")
        if kind == "Optional":
            return None if value is None else _canonical(value, inner, instance_set, ont_set, scope)
        if kind in ("Set", "List") and isinstance(value, list):
            items = [_canonical(item, inner, instance_set, ont_set, scope) for item in value]
            return sorted(items, key=_order_key) if kind == "Set" else items
        if kind == "Link":
            return _canonical_uuid(value)
        return value

    declared = _resolve(type_ref, scope, ont_set, "value")
    if declared is not None and isinstance(value, (dict, list)):
        value_type, owner = declared
        if isinstance(value, dict) and TYPE_KEY in value:
            # Type is written in the instance: its prefix is one of the InstanceSet.
            concrete_ref = value[TYPE_KEY]
            concrete = (
                _resolve(concrete_ref, instance_set, ont_set, "value") if isinstance(concrete_ref, str) else None
            )
            if concrete is None:
                return value
            value_type, owner = concrete
        members = {
            member.name: (member, declares)
            for member, declares in _value_type_members(value_type, owner, ont_set)
        }
        if isinstance(value, list):
            named = _by_name(value, members)
            if named is None:
                return value
            value = named
        result: dict[str, Any] = {TYPE_KEY: f"{owner.meta.uri}#{value_type.name}"}
        for name, item in value.items():
            if name == TYPE_KEY:
                continue
            if name in members:
                member, declares = members[name]
                result[name] = _canonical(item, member.type_ref, instance_set, ont_set, declares)
            else:
                result[name] = item
        return result

    base_type = _resolve_type(type_ref, scope, ont_set, "base")
    if base_type is not None and (type_ref in ("UUID", "Entity") or (base_type.mapped_type or "").endswith(":UUID")):
        return _canonical_uuid(value)
    return value


def _canonical_payload(
    payload: Any, component: Component, instance_set: InstanceSet, ont_set: OntologySet, scope: Ontology
) -> Any:
    """A Component payload as a value, so that copies written differently in two files compare equal."""
    if not isinstance(payload, dict):
        return payload
    members = {member.name: member for member in component.members}
    return {
        name: _canonical(item, members[name].type_ref, instance_set, ont_set, scope) if name in members else item
        for name, item in payload.items()
    }


def run_instance_checks(
    instance_sets: list[InstanceSet], ont_set: OntologySet, *,
    assemble: bool = False, information_need: str | None = None,
) -> list[str]:
    """Validate independent examples by default. Assembly and delivery checks are explicit."""
    errors: list[str] = []
    # L3 enforces global type-name uniqueness. Resolve aliases in the originating file
    # before combining payloads; a prefix in one file need not exist in another.
    # Copies of a Component are compared as values (_canonical_payload), not as written.
    groups: dict[tuple[int, str], dict[str, Any]] = {}
    fragments = []
    # A member type is written in the ontology of its Component: that document gives the prefixes.
    declared_in = {id(component): ont for ont in ont_set.ontologies for component in ont.components}
    for instance_set in instance_sets:
        tag = instance_set.filename
        for link in instance_set.linked_ontologies:
            target = ont_set.by_name(link.name)
            if target is None:
                errors.append(f"{tag}: LinkedOntology '{link.name}' not found")
            elif link.uri and link.uri != target.meta.uri:
                errors.append(
                    f"{tag}: LinkedOntology '{link.name}' references URI '{link.uri}' "
                    f"but actual URI is '{target.meta.uri}'"
                )

        identifiers: set[str] = set()
        for entity in instance_set.entities:
            ident = str(entity.identifier).lower()
            if not _is_uuid(entity.identifier):
                errors.append(f"{tag}: Entity Id '{entity.identifier}' is not a UUID")
            elif ident in identifiers:
                errors.append(f"{tag}: duplicate Entity Id '{entity.identifier}'")
            identifiers.add(ident)

            if not isinstance(entity.components, dict):
                errors.append(
                    f"{tag}: Entity '{entity.identifier}' Components must be a mapping"
                )
                continue

            key = (0 if assemble else id(instance_set), ident)
            payloads = groups.setdefault(key, {})
            fragments.append((entity, instance_set, key))

            for reference, payload in entity.components.items():
                component, component_error = _resolve_component(reference, instance_set, ont_set)
                if component_error:
                    errors.append(f"{tag}: Entity '{entity.identifier}' Components: {component_error}")
                    continue
                assert component is not None
                value = _canonical_payload(payload, component, instance_set, ont_set, declared_in[id(component)])
                if component.name in payloads and payloads[component.name] != value:
                    errors.append(f"{tag}: Entity '{entity.identifier}' conflicting Component '{component.name}'")
                payloads[component.name] = value
                if not isinstance(payload, dict):
                    errors.append(
                        f"{tag}: Entity '{entity.identifier}' Component '{reference}' must be a mapping"
                    )
                    continue
                members = {member.name: member for member in component.members}
                for member_name in payload:
                    if member_name not in members:
                        errors.append(
                            f"{tag}: Entity '{entity.identifier}' Component '{reference}': "
                            f"unknown member '{member_name}'"
                        )
                for member_name, member in members.items():
                    if member_name not in payload:
                        if not _is_optional(member.type_ref):
                            errors.append(
                                f"{tag}: Entity '{entity.identifier}' Component '{reference}': "
                                f"required member '{member_name}' is missing"
                            )
                    else:
                        errors.extend(
                            _validate_value(
                                payload[member_name],
                                member.type_ref,
                                instance_set,
                                ont_set,
                                f"{tag}: Entity '{entity.identifier}' Component '{reference}'.{member_name}",
                                declared_in[id(component)],
                            )
                        )
    for entity, source, key in fragments:
        errors.extend(_check_declared_archetypes(entity, source, ont_set, source.filename, set(groups[key])))

    if information_need is not None:
        profile = ont_set.by_name(information_need)
        if not profile or not profile.information_needs:
            return errors + [f"No InformationNeed defined by ontology '{information_need}'"]
        archetypes = {a.name: a for ont in ont_set.ontologies for a in ont.archetypes}
        for need in profile.information_needs:
            archetype = archetypes.get(_bare(need.archetype_ref))
            if archetype is None:
                errors.append(f"Unknown InformationNeed target '{need.archetype_ref}'")
                continue
            required = _required_components(archetype, ont_set)
            for (_, ident), components in groups.items():
                # Match by composition, even without an explicit declaration.
                if not required.issubset(components):
                    continue
                label = f"{profile.name} InformationNeed '{archetype.name}', Entity '{ident}'"
                missing = {_bare(c) for c in need.must_have} - components.keys()
                if missing:
                    errors.append(f"{label}: missing {', '.join(sorted(missing))}")
                if need.any_of and not any(_bare(c) in components for c in need.any_of):
                    errors.append(f"{label}: expected at least one of {need.any_of}")
                if need.one_of and sum(_bare(c) in components for c in need.one_of) != 1:
                    errors.append(f"{label}: expected exactly one of {need.one_of}")
    return errors
