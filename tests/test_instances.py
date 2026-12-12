from __future__ import annotations

from pathlib import Path

import pytest

from piip.cli import main
from piip.instances import load_instance_sets, run_instance_checks
from piip.model import OntologySet
from piip.validate.l2_schema import get_ontology_schema, run_json_schema

from conftest import DEMO_YAML, CORE_YAML, write_config, write_ontology


INSTANCE_YAML = """
- InstanceSet:
    Name: DemoInstanceSet
    LinkedOntologies:
        - Core:
            Uri: https://w3id.org/piip/Core/1
        - Demo:
            Uri: https://example.org/piip-example/Demo/1
            Prefix: demo
    Entities:
        - Id: 11111111-1111-4111-8111-111111111111
          Components:
            NameComponent:
                name: Demo entity
            demo:DemoComponent:
                label: demo
"""


def _tree(tmp_path: Path) -> Path:
    write_ontology(tmp_path / "spec" / "Core.yaml", CORE_YAML)
    write_ontology(tmp_path / "spec" / "Demo.yaml", DEMO_YAML)
    write_ontology(tmp_path / "spec" / "DemoInstances.yaml", INSTANCE_YAML)
    return tmp_path


def test_instance_schema_and_semantics(tmp_path: Path) -> None:
    root = _tree(tmp_path)
    instance_path = root / "spec" / "DemoInstances.yaml"
    assert run_json_schema([instance_path], get_ontology_schema()) == 0

    ont_set = OntologySet.load_from_entries([root / "spec"], catalog=None)
    instance_sets = load_instance_sets([root / "spec"])
    assert run_instance_checks(instance_sets, ont_set) == []


def test_instance_schema_rejects_malformed_uuid(tmp_path: Path) -> None:
    path = write_ontology(
        tmp_path / "DemoInstances.yaml",
        INSTANCE_YAML.replace("11111111-1111-4111-8111-111111111111", "not-a-uuid"),
    )
    assert run_json_schema([path], get_ontology_schema()) == 1


def test_instance_unknown_member_is_rejected(tmp_path: Path) -> None:
    root = _tree(tmp_path)
    path = root / "spec" / "DemoInstances.yaml"
    path.write_text(INSTANCE_YAML.replace("label: demo", "unknown: demo"), encoding="utf-8")
    ont_set = OntologySet.load_from_entries([root / "spec"], catalog=None)
    errors = run_instance_checks(load_instance_sets([root / "spec"]), ont_set)
    assert any("unknown member 'unknown'" in error for error in errors)


def test_cli_validates_instance_files_in_entry_directory(tmp_path: Path) -> None:
    root = _tree(tmp_path)
    config = write_config(
        root / "piip_config.yaml",
        """
schema: piip-config/1
entry:
  - spec/
""",
    )
    with pytest.raises(SystemExit) as exc:
        main(["validate", "--config", str(config)])
    assert exc.value.code == 0


SHAPE_YAML = """
- Ontology:
    Name: Shape
    Doc: Fixture for typed values of ValueTypes with Extends.
    Meta:
        Uri: https://example.org/piip-example/Shape/1
        Organization: Fixture Org
        OrganizationUri: https://example.org/org
        Version: 1.0.0
    LinkedOntologies:
        - Core:
            Uri: https://w3id.org/piip/Core/1
    ValueTypes:
        - Segment:
            Members:
                - Member:
                    Name: label
                    Type: String
        - Line:
            Extends: Segment
            Members:
                - Member:
                    Name: kind
                    Type: String
        - DashedLine:
            Extends: Line
            Members:
                - Member:
                    Name: pattern
                    Type: String
        - Note:
            Members:
                - Member:
                    Name: text
                    Type: String
    Components:
        - ShapeComponent:
            Members:
                - Member:
                    Name: segment
                    Type: Segment
"""

SHAPE_INSTANCE_YAML = """
- InstanceSet:
    Name: ShapeInstances
    LinkedOntologies:
        - Core:
            Uri: https://w3id.org/piip/Core/1
        - Shape:
            Uri: https://example.org/piip-example/Shape/1
            Prefix: shape
    Entities:
        - Id: 22222222-2222-4222-8222-222222222222
          Components:
            shape:ShapeComponent:
                segment: SEGMENT
"""


def _shape_errors(tmp_path: Path, segment: str) -> list[str]:
    write_ontology(tmp_path / "spec" / "Core.yaml", CORE_YAML)
    write_ontology(tmp_path / "spec" / "Shape.yaml", SHAPE_YAML)
    write_ontology(tmp_path / "spec" / "ShapeInstances.yaml", SHAPE_INSTANCE_YAML.replace("SEGMENT", segment))
    ont_set = OntologySet.load_from_entries([tmp_path / "spec"], catalog=None)
    return run_instance_checks(load_instance_sets([tmp_path / "spec"]), ont_set)


@pytest.mark.parametrize(
    "segment",
    [
        "{label: a}",
        "{Type: Segment, label: a}",
        "{Type: Line, label: a, kind: straight}",
        "{Type: shape:Line, label: a, kind: straight}",
        "{Type: DashedLine, label: a, kind: straight, pattern: '- -'}",
    ],
)
def test_typed_value_of_declared_type_or_subtype_is_accepted(tmp_path: Path, segment: str) -> None:
    assert _shape_errors(tmp_path, segment) == []


@pytest.mark.parametrize(
    ("segment", "message"),
    [
        ("{label: a, kind: straight}", "unknown member of ValueType 'Segment'"),
        ("{Type: Note, text: x}", "ValueType 'Note' does not extend 'Segment'"),
        ("{Type: Circle, label: a}", "unknown ValueType 'Circle'"),
        ("{Type: Line, pattern: '- -'}", "unknown member of ValueType 'Line'"),
        ("{Type: Line, kind: straight}", "label: required member is missing"),
    ],
)
def test_typed_value_errors(tmp_path: Path, segment: str, message: str) -> None:
    errors = _shape_errors(tmp_path, segment)
    assert any(message in error for error in errors), errors


def _errors_with(tmp_path: Path, archetypes: str) -> list[str]:
    root = _tree(tmp_path)
    path = root / "spec" / "DemoInstances.yaml"
    path.write_text(
        INSTANCE_YAML.replace(
            "        - Id: 11111111-1111-4111-8111-111111111111\n",
            "        - Id: 11111111-1111-4111-8111-111111111111\n          Archetypes: " + archetypes + "\n",
        ),
        encoding="utf-8",
    )
    assert run_json_schema([path], get_ontology_schema()) == 0
    ont_set = OntologySet.load_from_entries([root / "spec"], catalog=None)
    return run_instance_checks(load_instance_sets([root / "spec"]), ont_set)


def test_declared_archetype_fulfilled(tmp_path: Path) -> None:
    assert _errors_with(tmp_path, "[ demo:DemoArchetype, NamedArchetype ]") == []


def test_declared_archetype_unknown(tmp_path: Path) -> None:
    errors = _errors_with(tmp_path, "[ demo:NoSuchArchetype ]")
    assert any("unknown Archetype 'demo:NoSuchArchetype'" in e for e in errors)


def test_declared_archetype_not_fulfilled(tmp_path: Path) -> None:
    root_errors = _errors_with(tmp_path, "[ demo:DemoArchetype ]")
    assert root_errors == []
    path = tmp_path / "spec" / "DemoInstances.yaml"
    path.write_text(path.read_text(encoding="utf-8").replace(
        "            NameComponent:\n                name: Demo entity\n", ""), encoding="utf-8")
    ont_set = OntologySet.load_from_entries([tmp_path / "spec"], catalog=None)
    errors = run_instance_checks(load_instance_sets([tmp_path / "spec"]), ont_set)
    assert any("does not fulfil declared Archetype 'demo:DemoArchetype': missing NameComponent" in e for e in errors)


def test_composition_across_files_is_explicit(tmp_path: Path) -> None:
    from copy import deepcopy

    spec = _tree(tmp_path) / "spec"
    ont = OntologySet.load_from_entries([spec], catalog=None)
    first, = load_instance_sets([spec])
    second = deepcopy(first)
    second.filename = "Names.yaml"
    entity = first.entities[0]
    entity.archetypes = ["demo:DemoArchetype"]
    del entity.components["NameComponent"]
    del second.entities[0].components["demo:DemoComponent"]
    assert any("missing NameComponent" in msg for msg in run_instance_checks([first, second], ont))
    assert not run_instance_checks([first, second], ont, assemble=True)
    entity.components["NameComponent"] = {"name": "Demo entity"}
    assert not run_instance_checks([first, second], ont, assemble=True)
    entity.components["NameComponent"]["name"] = "Different"
    assert any("conflicting Component" in msg for msg in run_instance_checks([first, second], ont, assemble=True))


@pytest.mark.parametrize("rule", ["MustHave", "OneOf", "AnyOf"])
def test_delivery_is_separate_from_membership(tmp_path: Path, rule: str) -> None:
    spec = _tree(tmp_path) / "spec"
    minimal = DEMO_YAML.replace("            Includes: [ NamedArchetype ]", "")
    write_ontology(spec / "Demo.yaml", minimal + f"""
    InformationNeed:
        DemoArchetype:
            {rule}: [ NameComponent ]
""")
    ont = OntologySet.load_from_entries([spec], catalog=None)
    sets = load_instance_sets([spec])
    assert not run_instance_checks(sets, ont, information_need="Demo")
    entity = sets[0].entities[0]
    del entity.components["NameComponent"]
    assert not run_instance_checks(sets, ont)
    assert "InformationNeed" in run_instance_checks(sets, ont, information_need="Demo")[0]
    entity.archetypes = ["demo:DemoArchetype"]
    assert not run_instance_checks(sets, ont)
    assert "InformationNeed" in run_instance_checks(sets, ont, information_need="Demo")[0]
    assert "No InformationNeed" in run_instance_checks(sets, ont, information_need="Unknown")[0]


@pytest.mark.parametrize("archetypes", ["[ 5 ]", "5", "[ {a: 1} ]"])
def test_malformed_archetypes_are_left_to_the_schema(tmp_path: Path, archetypes: str) -> None:
    root = _tree(tmp_path)
    path = root / "spec" / "DemoInstances.yaml"
    text = INSTANCE_YAML.replace(
        "        - Id: 11111111-1111-4111-8111-111111111111\n",
        "        - Id: 11111111-1111-4111-8111-111111111111\n          Archetypes: " + archetypes + "\n",
    )
    assert text != INSTANCE_YAML
    path.write_text(text, encoding="utf-8")
    assert run_json_schema([path], get_ontology_schema()) == 1
    ont_set = OntologySet.load_from_entries([root / "spec"], catalog=None)
    run_instance_checks(load_instance_sets([root / "spec"]), ont_set)  # reported by L2; L3 does not fail on it
