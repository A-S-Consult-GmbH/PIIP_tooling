"""Check the labels and dictionaries of the PIIP ontology Translation, a part of piip validate.

For the type system a label is a plain string. This check looks labels up. What the ontologies alone decide is checked
always, the rest only for a delivery that is assembled. The rules are in doc/translation.md of PIIP.
"""
from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Any

from piip.instances import (
    TYPE_KEY,
    InstanceSet,
    _canonical_payload,
    _canonical_uuid,
    _resolve_component,
    _subtypes_with,
    member_types,
)
from piip.model import Ontology, OntologySet

TRANSLATION = "https://w3id.org/piip/Translation/"


@dataclass
class Payload:
    """A Component of an Entity as one file gives it. In its value every ValueType has the names of its Members."""

    component: str
    value: Any
    file: str


@dataclass
class TranslationReport:
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    labels: int = 0  # texts with a label and entries of dictionaries


def _payloads(instance_sets: list[InstanceSet], ont_set: OntologySet) -> dict[str, list[Payload]]:
    """Components by Entity. What does not resolve is left out: piip validate reports it."""
    defined_in = {id(component): ont for ont in ont_set.ontologies for component in ont.components}
    result: dict[str, list[Payload]] = defaultdict(list)
    for instance_set in instance_sets:
        for entity in instance_set.entities:
            found = result[_canonical_uuid(entity.identifier)]
            for reference, payload in entity.components.items():
                component, _error = _resolve_component(reference, instance_set, ont_set)
                if component is not None:
                    value = _canonical_payload(payload, component, instance_set, ont_set, defined_in[id(component)])
                    found.append(Payload(component.name, value, instance_set.filename))
    return result


def _labels_in(value: Any, path: str, translatable: set[str]) -> Iterator[tuple[str, str, str]]:
    """Path, text and label of every TranslatableString in a value. In a List or Set the path has a number."""
    if isinstance(value, dict) and value.get(TYPE_KEY) in translatable and value.get("label"):
        yield f"{path}.text", value["text"], value["label"]
    for key, item in value.items() if isinstance(value, dict) else enumerate(value) if isinstance(value, list) else ():
        yield from _labels_in(item, f"{path}.{key}", translatable)


def text_path_error(path: str, ont_set: OntologySet) -> str | None:
    """Why a memberPath does not lead to a String in the ontologies; None if it does."""
    types = member_types(path, ont_set)
    if isinstance(types, str):
        return types
    return None if any(t.split(":")[-1] == "String" for t in types) else f"'{path}' is a {types[0]}, not a String"


def _text_at(path: str, payloads: list[Payload]) -> str | None:
    component, *names = path.split(".")
    for payload in payloads:
        value = payload.value if payload.component == component else None
        for name in names:
            value = value.get(name) if isinstance(value, dict) else None
        if value is not None:
            return value
    return None


def check_translation(instance_sets: list[InstanceSet], ont_set: OntologySet, *, assemble: bool) -> TranslationReport:
    """Check InstanceSets whose values fit their types. With assemble they are one delivery with all its data."""
    report = TranslationReport()
    ontology = next((ont for ont in ont_set.ontologies if ont.meta.uri.startswith(TRANSLATION)), None)
    if ontology is None:
        return report
    base = next(v for v in ontology.value_types if v.name == "TranslatableString")
    translatable = {f"{ont.meta.uri}#{v.name}" for v, ont in [(base, ontology), *_subtypes_with(base, set(), ont_set)]}

    entities = _payloads(instance_sets, ont_set)
    labels: dict[tuple[str, str], dict[str, str]] = defaultdict(dict)  # (Entity, path) -> label -> file
    outside: dict[tuple[str, str], tuple[str, str]] = {}  # labels given from outside: (Entity, path) -> (label, file)
    written: dict[tuple[str, str], str] = {}  # (Entity, path) -> text in the data
    texts: dict[tuple[str, str], dict[str, str]] = defaultdict(dict)  # (label, language) -> text -> file
    for ident, payloads in entities.items():
        for payload in payloads:
            value, file, given = payload.value, payload.file, []
            if payload.component == "LabelsByMemberComponent":
                given = [(entry["entity"], value["memberPath"], entry["label"]) for entry in value["entries"]]
            elif payload.component == "LabelsByEntityComponent":
                given = [(value["entity"], entry["memberPath"], entry["label"]) for entry in value["entries"]]
            elif payload.component == "LabelsComponent":
                given = [(entry["entity"], entry["memberPath"], entry["label"]) for entry in value["entries"]]
            elif payload.component == "DictionaryComponent":
                for entry in value["entries"]:
                    texts[entry["label"], value["language"].lower()].setdefault(entry["text"], file)
            else:
                for path, text, label in _labels_in(value, payload.component, translatable):
                    labels[ident, path].setdefault(label, file)
                    written[ident, path] = text
            for entity, path, label in given:
                labels[entity, path].setdefault(label, file)
                outside.setdefault((entity, path), (label, file))

    report.labels = len(labels) + len(texts)
    errors_of: dict[str, str | None] = {}  # path -> error
    for (_entity, path), (_label, file) in outside.items():
        if path not in errors_of:
            errors_of[path] = text_path_error(path, ont_set)
            if errors_of[path]:
                report.errors.append(f"{file}: memberPath '{path}': {errors_of[path]}")
    enums = {enum.name: enum.values for ont in ont_set.ontologies for enum in ont.enums}
    for (label, _language), found in texts.items():
        enum, _, value = label.partition(".")
        if enum in enums and value not in enums[enum]:
            report.errors.append(f"{next(iter(found.values()))}: label '{label}': Enum '{enum}' has no value '{value}'")
    if not assemble:
        return report

    for (entity, path), (label, file) in outside.items():
        if entity not in entities:
            report.errors.append(f"{file}: Entity '{entity}' of label '{label}' is not in the data")
        elif not errors_of[path]:
            text = _text_at(path, entities[entity])
            if text is None:
                report.errors.append(f"{file}: Entity '{entity}' of label '{label}' has no {path}")
            else:
                written[entity, path] = text
    stands_for: dict[str, dict[str, str]] = defaultdict(dict)  # label -> text in the data -> file
    for (entity, path), found in labels.items():
        label, file = next(iter(found.items()))
        if len(found) > 1:
            report.errors.append(f"{file}: Entity '{entity}' {path} has several labels: {', '.join(sorted(found))}")
        elif (entity, path) in written:
            stands_for[label].setdefault(written[entity, path], file)

    for (label, language), found in texts.items():
        if len(found) > 1:
            file = next(iter(found.values()))
            report.errors.append(f"{file}: label '{label}' has several texts in '{language}': {' | '.join(sorted(found))}")
    known = {label for label, _language in texts}
    missing = {label: file for found in labels.values() for label, file in found.items() if label not in known}
    report.warnings += [f"{file}: no dictionary has the label '{label}'" for label, file in missing.items()]
    report.warnings += [
        f"{list(found.values())[-1]}: label '{label}' stands for several texts in the data: {' | '.join(sorted(found))}"
        for label, found in stands_for.items() if len(found) > 1
    ]
    return report
