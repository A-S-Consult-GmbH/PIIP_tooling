from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from piip.cli import main
from piip.instances import InstanceSet, load_instance_sets, run_instance_checks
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


@pytest.mark.parametrize(("line", "errors"), [("", 0), ('    Name: ""\n', 1)])
def test_the_name_of_an_instance_set_is_optional(tmp_path: Path, line: str, errors: int) -> None:
    root = _tree(tmp_path)
    path = write_ontology(
        root / "spec" / "DemoInstances.yaml", INSTANCE_YAML.replace("    Name: DemoInstanceSet\n", line)
    )
    assert run_json_schema([path], get_ontology_schema()) == errors

    ont_set = OntologySet.load_from_entries([root / "spec"], catalog=None)
    instance_sets = load_instance_sets([root / "spec"])
    assert len(instance_sets) == 1
    assert run_instance_checks(instance_sets, ont_set) == []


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
        (  # members of a subtype without Type: one error that names the subtypes having them
            "{label: a, kind: straight}",
            "segment: 'kind' not in ValueType 'shape:Segment'; add Type to name the subtype (shape:Line, shape:DashedLine)",
        ),
        ("{label: a, nope: x}", "segment.nope: unknown member of ValueType 'shape:Segment'"),  # no subtype has it
        ("{Type: Segment, label: a, kind: straight}", "segment.kind: unknown member of ValueType 'Segment'"),
        ("{Type: Note, text: x}", "ValueType 'Note' does not extend 'shape:Segment'"),
        ("{Type: Circle, label: a}", "unknown ValueType 'Circle'"),
        ("{Type: Line, pattern: '- -'}", "unknown member of ValueType 'Line'"),
        ("{Type: Line, kind: straight}", "label: required member is missing"),
    ],
)
def test_typed_value_errors(tmp_path: Path, segment: str, message: str) -> None:
    errors = _shape_errors(tmp_path, segment)
    assert any(message in error for error in errors), errors


def test_a_missing_type_is_reported_once(tmp_path: Path) -> None:
    errors = _shape_errors(tmp_path, "{label: a, kind: straight, pattern: '- -'}")
    assert len(errors) == 1 and "'kind', 'pattern' not in ValueType 'shape:Segment'" in errors[0], errors
    assert errors[0].endswith("(shape:DashedLine)")  # the only subtype with both


PLAN_YAML = """
- Ontology:
    Name: Plan
    Doc: Fixture that uses Shape under a prefix of its own.
    Meta:
        Uri: https://example.org/piip-example/Plan/1
        Organization: Fixture Org
        OrganizationUri: https://example.org/org
        Version: 1.0.0
    LinkedOntologies:
        - Core:
            Uri: https://w3id.org/piip/Core/1
        - Shape:
            Uri: https://example.org/piip-example/Shape/1
            Prefix: shp
    ValueTypes:
        - Outline:
            Members:
                - shp:Segment first
                - List<shp:Segment> rest
        - Arc:
            Extends: shp:Segment
            Members:
                - shp:Note note
    Components:
        - PlanComponent:
            Members:
                - Outline outline
                - Optional<shp:Segment> axis
"""

PLAN_INSTANCE_YAML = """
- InstanceSet:
    Name: PlanInstances
    LinkedOntologies:
        - Core:
            Uri: https://w3id.org/piip/Core/1
        - Plan:
            Uri: https://example.org/piip-example/Plan/1
            Prefix: plan
LINK
    Entities:
        - Id: 33333333-3333-4333-8333-333333333333
          Components:
            plan:PlanComponent:
                outline:
                    first: {label: a}
                    rest: REST
AXIS
"""

SHAPE_LINK = """        - Shape:
            Uri: https://example.org/piip-example/Shape/1
            Prefix: PREFIX
"""


def _plan_errors(tmp_path: Path, rest: str, *, prefix: str | None = None, axis: str = "") -> list[str]:
    write_ontology(tmp_path / "spec" / "Core.yaml", CORE_YAML)
    write_ontology(tmp_path / "spec" / "Shape.yaml", SHAPE_YAML)
    write_ontology(tmp_path / "spec" / "Plan.yaml", PLAN_YAML)
    text = PLAN_INSTANCE_YAML.replace("LINK\n", SHAPE_LINK.replace("PREFIX", prefix) if prefix else "")
    text = text.replace("REST", rest).replace("AXIS\n", f"                axis: {axis}\n" if axis else "")
    path = write_ontology(tmp_path / "spec" / "PlanInstances.yaml", text)
    assert run_json_schema([path], get_ontology_schema()) == 0
    ont_set = OntologySet.load_from_entries([tmp_path / "spec"], catalog=None)
    return run_instance_checks(load_instance_sets([tmp_path / "spec"]), ont_set)


@pytest.mark.parametrize(
    ("rest", "prefix", "axis"),
    [
        ("[]", None, ""),  # the InstanceSet does not link Shape: Plan resolves 'shp:Segment' itself
        ("[ {label: b} ]", "s", ""),  # ... or links it under another prefix
        ("[ {Type: s:Line, label: b, kind: straight} ]", "s", "{label: c}"),  # Type uses the prefix of the InstanceSet
        ("[ {Type: plan:Arc, label: b, note: {text: x}} ]", None, ""),  # Extends and a member across ontologies
    ],
)
def test_member_types_resolve_in_the_ontology_that_declares_them(
    tmp_path: Path, rest: str, prefix: str | None, axis: str
) -> None:
    assert _plan_errors(tmp_path, rest, prefix=prefix, axis=axis) == []


@pytest.mark.parametrize(
    ("rest", "prefix", "message"),
    [
        # 'shp' is a prefix of Plan; an instance cannot write it
        ("[ {Type: shp:Line, label: b, kind: straight} ]", "s", "rest[0].Type: unknown ValueType 'shp:Line'"),
        ("[ {label: b, kind: straight} ]", "s", "rest[0]: 'kind' not in ValueType 's:Segment'; add Type to name the subtype (s:Line, s:DashedLine)"),
        (  # the subtypes are in Shape, which the InstanceSet does not link
            "[ {label: b, kind: straight} ]",
            None,
            "rest[0]: 'kind' not in ValueType 'Segment' of Shape; add Type to name the subtype (Line, DashedLine); link Shape to write it",
        ),
        ("[ {Type: plan:Arc, label: b, note: {txt: x}} ]", None, "rest[0].note.txt: unknown member of ValueType 'Note' of Shape"),
        ("[ {label: 1} ]", None, "rest[0].label: expected string"),
    ],
)
def test_member_type_errors_across_ontologies(tmp_path: Path, rest: str, prefix: str | None, message: str) -> None:
    errors = _plan_errors(tmp_path, rest, prefix=prefix)
    assert any(message in error for error in errors), errors


SOUNDING_YAML = """
- Ontology:
    Name: Sounding
    Doc: Fixture for values by order, with an inherited, an optional and a nested Member.
    Meta:
        Uri: https://example.org/piip-example/Sounding/1
        Organization: Fixture Org
        OrganizationUri: https://example.org/org
        Version: 1.0.0
    LinkedOntologies:
        - Core:
            Uri: https://w3id.org/piip/Core/1
        - Shape:
            Uri: https://example.org/piip-example/Shape/1
            Prefix: shp
    BaseTypes:
        - Real: { Type: xsd:double }
    ValueTypes:
        - Step:
            Members:
                - Real depth
        - Reading:
            Extends: Step
            Members:
                - Real resistance
                - Optional<Real> friction
                - Optional<shp:Note> note
    Components:
        - SoundingComponent:
            Members:
                - List<Reading> readings
"""

SOUNDING_INSTANCE_YAML = """
- InstanceSet:
    Name: SoundingInstances
    LinkedOntologies:
        - Core:
            Uri: https://w3id.org/piip/Core/1
        - Sounding:
            Uri: https://example.org/piip-example/Sounding/1
            Prefix: snd
    Entities:
        - Id: 55555555-5555-4555-8555-555555555555
          Components:
            snd:SoundingComponent: PAYLOAD
"""


def _sounding(tmp_path: Path, *payloads: str, assemble: bool = False) -> tuple[int, list[str]]:
    """Schema errors and semantic errors of one file per payload."""
    spec = tmp_path / "spec"
    write_ontology(spec / "Core.yaml", CORE_YAML)
    write_ontology(spec / "Shape.yaml", SHAPE_YAML)
    write_ontology(spec / "Sounding.yaml", SOUNDING_YAML)
    paths = [
        write_ontology(spec / f"File{number}.yaml", SOUNDING_INSTANCE_YAML.replace("PAYLOAD", payload))
        for number, payload in enumerate(payloads, start=1)
    ]
    ont = OntologySet.load_from_entries([spec], catalog=None)
    return run_json_schema(paths, get_ontology_schema()), run_instance_checks(
        load_instance_sets([spec]), ont, assemble=assemble
    )


@pytest.mark.parametrize(
    "readings",
    [
        "[ [0.9, 12.5, 0.1, null] ]",  # the inherited depth comes first; null leaves out an optional Member
        "[ [0.9, 12.5, null, [wet]] ]",  # a nested value by order, of a ValueType of Shape
        "[ [0.9, 12.5, null, {text: wet}], {depth: 1.0, resistance: 12.4, note: [wet]} ]",  # both forms mixed
    ],
)
def test_a_value_by_order_is_accepted(tmp_path: Path, readings: str) -> None:
    assert _sounding(tmp_path, f"{{ readings: {readings} }}") == (0, [])


@pytest.mark.parametrize(
    ("readings", "message"),
    [
        (
            "[ [0.9, 12.5, 0.1] ]",
            "readings[0]: expected one entry per Member of ValueType 'snd:Reading' "
            "(depth, resistance, friction, note), got 3",
        ),
        ("[ [0.9, 12.5, 0.1, null, 1.0] ]", "readings[0]: expected one entry per Member"),
        ("[ [0.9, null, 0.1, null] ]", "readings[0].resistance: required member is missing"),
        ("[ [0.9, 12.5, wet, null] ]", "readings[0].friction: expected number"),  # the error names the Member
        ("[ [0.9, 12.5, null, [5]] ]", "readings[0].note.text: expected string"),
        ("[ 0.9, 12.5 ]", "readings[0]: expected mapping or list for ValueType 'snd:Reading'"),
        ("[ {0.9, 12.5, 0.1, null} ]", "readings[0].0.9: unknown member of ValueType 'snd:Reading'"),
    ],
)
def test_value_by_order_errors(tmp_path: Path, readings: str, message: str) -> None:
    _schema, errors = _sounding(tmp_path, f"{{ readings: {readings} }}")
    assert any(message in error for error in errors), errors


@pytest.mark.parametrize(
    ("segment", "errors"),
    [
        ("[ a ]", []),
        ("[ Type ]", []),  # an entry, not the key that names a subtype
        (
            "[ a, straight ]",
            ["(label), got 2; a subtype is written with names and Type"],
        ),
    ],
)
def test_a_value_by_order_is_of_the_declared_type(tmp_path: Path, segment: str, errors: list[str]) -> None:
    found = _shape_errors(tmp_path, segment)
    assert len(found) == len(errors) and all(text in error for text, error in zip(errors, found)), found


def test_a_component_payload_has_names(tmp_path: Path) -> None:
    schema, errors = _sounding(tmp_path, "[ [ [0.9, 12.5, 0.1, null] ] ]")
    assert schema == 1
    assert any("Component 'snd:SoundingComponent' must be a mapping" in error for error in errors), errors


@pytest.mark.parametrize(
    ("reading", "conflict"),
    [
        ("[0.9, 12.5, null, [wet]]", False),
        ("[12.5, 0.9, null, [wet]]", True),  # another order is another value
        ("[0.9, 12.5, 0.1, [wet]]", True),
    ],
)
def test_a_copy_by_order_is_the_same_value(tmp_path: Path, reading: str, conflict: bool) -> None:
    named = "{ readings: [ {depth: 0.9, resistance: 12.5, note: {text: wet}} ] }"
    _schema, errors = _sounding(tmp_path, named, f"{{ readings: [ {reading} ] }}", assemble=True)
    assert [error for error in errors if "conflicting Component 'SoundingComponent'" in error] == errors
    assert bool(errors) is conflict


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


SURVEY_YAML = """
- Ontology:
    Name: Survey
    Doc: Fixture for copies of one Component in several files of a delivery.
    Meta:
        Uri: https://example.org/piip-example/Survey/1
        Organization: Fixture Org
        OrganizationUri: https://example.org/org
        Version: 1.0.0
    LinkedOntologies:
        - Core:
            Uri: https://w3id.org/piip/Core/1
        - Shape:
            Uri: https://example.org/piip-example/Shape/1
            Prefix: shp
    Components:
        - SurveyComponent:
            Members:
                - Optional<shp:Segment> segment
                - Optional<Set<String>> tags
                - Optional<List<String>> steps
                - Optional<Set<Link<NamedArchetype>>> surveyors
"""

SURVEYED = "44444444-4444-4444-8444-444444444444"
SURVEYOR = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
LINE = {"label": "a", "kind": "straight"}


def _survey_file(prefix: str, member: str, value: Any) -> InstanceSet:
    """One file of a delivery: the SurveyComponent of one Entity, with Shape linked under prefix."""
    return InstanceSet.from_raw(
        {
            "Name": f"Survey {prefix}",
            "LinkedOntologies": [
                {"Core": {"Uri": "https://w3id.org/piip/Core/1"}},
                {"Shape": {"Uri": "https://example.org/piip-example/Shape/1", "Prefix": prefix}},
                {"Survey": {"Uri": "https://example.org/piip-example/Survey/1", "Prefix": "sv"}},
            ],
            "Entities": [{"Id": SURVEYED, "Components": {"sv:SurveyComponent": {member: value}}}],
        },
        f"{prefix}.yaml",
    )


@pytest.mark.parametrize(
    ("member", "first", "second", "conflict"),
    [
        ("segment", {"Type": "s:Line", **LINE}, {"Type": "t:Line", **LINE}, False),  # the prefix of each file
        ("segment", {"Type": "s:Line", **LINE}, {"Type": "Line", **LINE}, False),  # with and without prefix
        ("segment", {"label": "a"}, {"Type": "t:Segment", "label": "a"}, False),  # the declared type, implied
        ("tags", ["x", "y"], ["y", "x"], False),  # a Set has no order
        ("surveyors", [SURVEYOR.upper()], [SURVEYOR], False),  # a UUID has no case
        ("segment", {"Type": "s:Line", **LINE}, {"Type": "t:Line", **LINE, "kind": "curved"}, True),
        ("segment", {"label": "a"}, {"Type": "t:Line", **LINE}, True),  # another type
        ("steps", ["x", "y"], ["y", "x"], True),  # a List has an order
        ("tags", ["x"], ["x", "y"], True),
    ],
)
def test_assembled_copies_compare_as_values(
    tmp_path: Path, member: str, first: Any, second: Any, conflict: bool
) -> None:
    spec = tmp_path / "spec"
    write_ontology(spec / "Core.yaml", CORE_YAML)
    write_ontology(spec / "Shape.yaml", SHAPE_YAML)
    write_ontology(spec / "Survey.yaml", SURVEY_YAML)
    ont = OntologySet.load_from_entries([spec], catalog=None)
    files = [_survey_file("s", member, first), _survey_file("t", member, second)]
    errors = run_instance_checks(files, ont, assemble=True)
    assert errors == ([f"t.yaml: Entity '{SURVEYED}' conflicting Component 'SurveyComponent'"] if conflict else [])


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
