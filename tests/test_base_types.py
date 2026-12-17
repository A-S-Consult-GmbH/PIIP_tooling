"""A generic BaseType gives the value it stands for: a single value by Type, a record by Members."""
from __future__ import annotations

from pathlib import Path

import pytest

from piip.docs.generate import write_docs
from piip.instances import load_instance_sets, run_instance_checks
from piip.model import OntologySet
from piip.validate.l2_schema import get_ontology_schema, run_json_schema
from piip.validate.l3_semantic import run_semantic_checks
from piip.validate.l3_systems import run_system_checks

from conftest import write_ontology

GENERIC_BASE_TYPES = """
        - Link<>:
            Type: Core:UUID
            Doc: UUID of an Entity expected to fulfil Archetype T.
        - Handle<>:
            Doc: A System instance by value.
            Members:
                - Optional<Uri> endpoint
                - UUID systemId
                - Uri contractUri
"""

CORE = """
- Ontology:
    Name: Core
    Doc: Fixture core with generic BaseTypes that give their value.
    Meta:
        Uri: https://w3id.org/piip/Core/1
        Organization: Fixture Org
        OrganizationUri: https://example.org/org
        Version: 1.0.0
    BaseTypes:
        - UUID:
            Type: Core:UUID
        - Uri:
            Type: xsd:string
        - String:
            Type: xsd:string
        - Optional<>:
        - Set<>:
        - List<>:
""" + GENERIC_BASE_TYPES + """
    Components:
        - NameComponent:
            Members:
                - String name
        - RefComponent:
            Members:
                - Link<NamedArchetype> target
    Archetypes:
        - NamedArchetype:
            Components: [ NameComponent ]
"""

INSTANCES = """
- InstanceSet:
    Name: Refs
    LinkedOntologies:
        - Core:
            Uri: https://w3id.org/piip/Core/1
    Entities:
        - Id: 11111111-1111-4111-8111-111111111111
          Components:
            RefComponent:
                target: TARGET
"""


def _core(tmp_path: Path, old: str = "", new: str = "") -> Path:
    return write_ontology(tmp_path / "spec" / "Core.yaml", CORE.replace(old, new) if old else CORE)


def _l3(tmp_path: Path) -> list[str]:
    ont_set = OntologySet.load_from_entries([tmp_path / "spec"], catalog=None)
    return run_semantic_checks(ont_set) + run_system_checks(ont_set)


def test_link_type_and_handle_members_are_valid(tmp_path: Path) -> None:
    path = _core(tmp_path)
    assert run_json_schema([path], get_ontology_schema()) == 0
    assert _l3(tmp_path) == []
    ont_set = OntologySet.load_from_entries([tmp_path / "spec"], catalog=None)
    handle = next(bt for bt in ont_set.by_name("Core").base_types if bt.name == "Handle<>")
    assert [(m.type_ref, m.name) for m in handle.members] == [
        ("Optional<Uri>", "endpoint"), ("UUID", "systemId"), ("Uri", "contractUri"),
    ]


@pytest.mark.parametrize(
    "new",
    [
        "        - Handle<>:\n            Type: Core:UUID\n            Members: [ UUID systemId ]\n",
        "        - Handle<>:\n            Unit: m\n            Members: [ UUID systemId ]\n",
        "        - Handle<>:\n            Members: []\n",
    ],
)
def test_schema_rejects_members_with_type_or_unit_and_empty_members(tmp_path: Path, new: str) -> None:
    path = _core(tmp_path, GENERIC_BASE_TYPES, new)
    assert run_json_schema([path], get_ontology_schema()) == 1


@pytest.mark.parametrize(
    ("old", "new", "message"),
    [
        (
            "        - String:\n            Type: xsd:string\n",
            "        - String:\n            Members: [ UUID id ]\n",
            "BaseType 'String': only a generic BaseType has Members; a record type is a ValueType",
        ),
        (
            "        - Optional<>:\n",
            "        - Optional<>:\n            Type: Core:UUID\n",
            "BaseType 'Optional<>' says how many values of T there are and has no value of its own",
        ),
        (
            "        - List<>:\n",
            "        - List<>:\n            Members: [ UUID id ]\n",
            "BaseType 'List<>' says how many values of T there are",
        ),
        (
            "                - UUID systemId\n",
            "                - Instance systemId\n",
            "BaseType 'Handle<>', Member 'systemId': type 'Instance' not found",
        ),
        (
            "                - UUID systemId\n",
            "                - NamedArchetype systemId\n",
            "BaseType 'Handle<>', Member 'systemId': Archetype 'NamedArchetype' must be wrapped in Link<> or Data<>",
        ),
    ],
)
def test_members_of_a_base_type_are_checked_like_value_type_members(
    tmp_path: Path, old: str, new: str, message: str
) -> None:
    _core(tmp_path, old, new)
    errors = _l3(tmp_path)
    if message:
        assert any(message in error for error in errors), errors
    else:
        assert errors == []


def test_a_handle_is_not_a_member_of_a_base_type(tmp_path: Path) -> None:
    _core(
        tmp_path,
        "                - Uri contractUri\n",
        "                - Uri contractUri\n                - Handle<Registry> registry\n",
    )
    path = tmp_path / "spec" / "Core.yaml"
    path.write_bytes(
        path.read_bytes()
        + b"    Systems:\r\n        - Registry:\r\n            Doc: Fixture.\r\n            Operations: []\r\n"
    )
    errors = _l3(tmp_path)
    assert any(
        "BaseType 'Handle<>', Member 'registry': a System is passed to an Operation as Handle<> and not stored in data"
        in error
        for error in errors
    ), errors


@pytest.mark.parametrize(
    ("link", "target", "message"),
    [
        ("Type: Core:UUID", "22222222-2222-4222-8222-222222222222", None),
        ("Type: Core:UUID", "not-a-uuid", "expected UUID for Link<NamedArchetype>"),
        ("Type: xsd:string", "not-a-uuid", None),
    ],
)
def test_the_value_of_a_link_is_the_type_core_gives(tmp_path: Path, link: str, target: str, message: str | None) -> None:
    _core(tmp_path, "Type: Core:UUID\n            Doc: UUID of", f"{link}\n            Doc: UUID of")
    write_ontology(tmp_path / "spec" / "Refs.yaml", INSTANCES.replace("TARGET", target))
    ont_set = OntologySet.load_from_entries([tmp_path / "spec"], catalog=None)
    errors = run_instance_checks(load_instance_sets([tmp_path / "spec"]), ont_set)
    if message is None:
        assert errors == []
    else:
        assert any(message in error for error in errors), errors


def test_a_link_without_type_in_core_is_a_uuid(tmp_path: Path) -> None:
    _core(tmp_path, "            Type: Core:UUID\n            Doc: UUID of", "            Doc: UUID of")
    write_ontology(tmp_path / "spec" / "Refs.yaml", INSTANCES.replace("TARGET", "not-a-uuid"))
    ont_set = OntologySet.load_from_entries([tmp_path / "spec"], catalog=None)
    errors = run_instance_checks(load_instance_sets([tmp_path / "spec"]), ont_set)
    assert any("expected UUID for Link<NamedArchetype>" in error for error in errors), errors


def test_docs_show_the_value_of_a_generic_base_type(tmp_path: Path) -> None:
    _core(tmp_path)
    ont_set = OntologySet.load_from_entries([tmp_path / "spec"], catalog=None)
    write_docs(ont_set, tmp_path / "doc")
    page = (tmp_path / "doc" / "ontologies" / "_Core.md").read_text(encoding="utf-8")
    assert '<a id="link<>"></a>**`Link<>`**' in page
    assert "  Type: `Core:UUID`" in page
    assert '<a id="handle<>"></a>**`Handle<>`**' in page
    assert "[`UUID`](#uuid) `systemId`" in page
    assert page.count('<a id="handle<>"></a>') == 1
