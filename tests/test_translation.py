from __future__ import annotations

from pathlib import Path

import pytest

from piip.cli import main

from conftest import write_ontology

META = """
- Ontology:
    Name: {name}
    Meta:
        Uri: {uri}
        Organization: Fixture Org
        OrganizationUri: https://example.org/org
        Version: 1.0.0
"""
CORE = META.format(name="Core", uri="https://w3id.org/piip/Core/1") + """
    BaseTypes:
        - UUID: { Type: Core:UUID }
        - Entity: { Type: Core:UUID }
        - String: { Type: xsd:string }
        - Real: { Type: xsd:double }
        - MemberPath: { Type: xsd:string }
        - Optional<>:
        - Set<>:
        - List<>:
        - Link<>: { Type: Core:UUID }
    Components:
        - NameComponent:
            Members: [ String name ]
"""
LINK = """
    LinkedOntologies:
        - Core:
            Uri: https://w3id.org/piip/Core/1
"""
LINK_TR = """        - Translation:
            Uri: https://w3id.org/piip/Translation/0
            Prefix: tr
"""
TRANSLATION = META.format(name="Translation", uri="https://w3id.org/piip/Translation/0") + LINK + """
    BaseTypes:
        - LanguageCode: { Type: xsd:language }
        - Label: { Type: xsd:string }
    ValueTypes:
        - TranslatableString:
            Members: [ String text, Optional<Label> label ]
        - LabelledEntity:
            Members: [ Entity entity, Label label ]
        - LabelledMember:
            Members: [ MemberPath memberPath, Label label ]
        - LabelledText:
            Members: [ Entity entity, MemberPath memberPath, Label label ]
        - DictionaryEntry:
            Members: [ Label label, String text ]
    Components:
        - LabelsByMemberComponent:
            Members: [ MemberPath memberPath, Set<LabelledEntity> entries ]
        - LabelsByEntityComponent:
            Members: [ Entity entity, Set<LabelledMember> entries ]
        - LabelsComponent:
            Members: [ Set<LabelledText> entries ]
        - DictionaryComponent:
            Members: [ LanguageCode language, Set<DictionaryEntry> entries ]
"""
DOMAIN = META.format(name="Domain", uri="https://example.org/Domain/0") + LINK + LINK_TR + """
    Enums:
        - State:
            Values: [ GOOD, BAD ]
    ValueTypes:
        - Report:
            Members: [ Real grade, Optional<String> note, List<String> hints ]
        - LongReport:
            Extends: Report
            Members: [ String summary ]
        - Part:
            Members: [ State state, Optional<tr:TranslatableString> material ]
    Components:
        - ReportComponent:
            Members: [ Report report ]
        - PartsComponent:
            Members: [ List<Part> parts ]
"""
ONE, TWO, THREE = (f"00000000-0000-4000-8000-00000000000{n}" for n in (1, 2, 3))
DATA = f"""
- InstanceSet:
    Name: Data
    LinkedOntologies:
        - Core:
            Uri: https://w3id.org/piip/Core/1
        - Domain:
            Uri: https://example.org/Domain/0
            Prefix: d
    Entities:
        - Id: {ONE}
          Components:
            NameComponent: {{ name: bridge }}
            d:ReportComponent: {{ report: [ 1.5, all fine, [] ] }}
            d:PartsComponent: {{ parts: [ [ GOOD, [ steel, material.steel ] ], {{ state: BAD }} ] }}
        - Id: {TWO}
          Components:
            d:ReportComponent: {{ report: {{ Type: d:LongReport, grade: 2.0, hints: [], summary: short }} }}
"""
TEXTS = [("demo.bridge", "Bruecke"), ("demo.note", "alles gut"), ("demo.summary", "kurz"), ("material.steel", "Stahl"), ("State.GOOD", "gut")]
BY_ENTITY = {ONE: [("ReportComponent.report.note", "demo.note")], TWO: [("ReportComponent.report.summary", "demo.summary")]}


def messages(output: str) -> list[str]:
    """What the semantic check prints, without its summary."""
    lines = [line.strip() for line in output.split("=== L3")[1].splitlines()[1:]]
    return [line for line in lines if line and not line.startswith(("L3 ", "ALL CHECKS", "VALIDATION"))]


def _run(tmp_path: Path, capsys: pytest.CaptureFixture[str], by_member=("NameComponent.name", ONE, "demo.bridge"), by_entity=None, texts=None,
         single=None, assemble=True):
    """Exit code and messages of piip validate for a project, by default one without mistakes."""
    for name, text in (("Core", CORE), ("Translation", TRANSLATION), ("Domain", DOMAIN), ("Data", DATA)):
        write_ontology(tmp_path / "all" / f"{name}.yaml", text)
    path, entity, label = by_member
    text = "\n- InstanceSet:\n    Name: Labels" + LINK + LINK_TR + "    Entities:\n"
    text += f"""        - Id: {THREE}
          Components:
            tr:LabelsByMemberComponent: {{ memberPath: {path}, entries: [ [ {entity}, {label} ] ] }}
            tr:DictionaryComponent:
                language: de
                entries:
""" + "".join(f"                    - [ {key}, {value} ]\n" for key, value in (TEXTS if texts is None else texts))
    for number, (ident, entries) in enumerate((BY_ENTITY if by_entity is None else by_entity).items(), 4):
        text += f"        - Id: {ONE[:-1]}{number}\n          Components:\n            tr:LabelsByEntityComponent:\n"
        text += f"                entity: {ident}\n                entries:\n"
        text += "".join(f"                    - {{ memberPath: {key}, label: {value} }}\n" for key, value in entries)
    if single:
        text += f"        - Id: {ONE[:-1]}8\n          Components:\n            tr:LabelsComponent: {{ entries: [ [ {', '.join(single)} ] ] }}\n"
    write_ontology(tmp_path / "all" / "Labels.yaml", text)
    (tmp_path / "piip_config.yaml").write_text("schema: piip-config/1\nentry:\n  - all/\n", encoding="utf-8")
    with pytest.raises(SystemExit) as end:
        main(["validate", "--level", "3", "--config", str(tmp_path / "piip_config.yaml"), *(["--assemble"] if assemble else [])])
    return end.value.code, messages(capsys.readouterr().out)


def test_correct_labels(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """Names, paths through a ValueType by order and through a subtype, a TranslatableString in a List, an Enum value."""
    assert _run(tmp_path, capsys) == (0, [])


NOTE = "note: use --assemble to check the labels and dictionaries over all files of the project"


def test_files_that_are_not_assembled(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """Without the other files nobody can say whether an Entity exists. Paths and Enum values are checked."""
    assert _run(tmp_path, capsys, by_member=("NameComponent.name", ONE[:-1] + "9", "demo.bridge"), assemble=False) == (0, [NOTE])
    code, lines = _run(tmp_path, capsys, by_member=("ReportComponent.report", ONE, "demo.bridge"), texts=[*TEXTS, ("State.GOD", "gut")], assemble=False)
    assert (code, lines[0], len(lines)) == (1, NOTE, 3)


@pytest.mark.parametrize("path, message", [
    ("NamComponent.name", "there is no Component 'NamComponent'"),
    ("NameComponent.nam", "'NameComponent' has no Member 'nam'"),
    ("NameComponent", "it names no Member"),
    ("NameComponent.name.text", "'NameComponent.name' is a String and has no Members"),
    ("ReportComponent.report.not", "'ReportComponent.report' has no Member 'not'"),
    ("PartsComponent.parts.state", "'PartsComponent.parts' is a List<Part>, a path cannot lead into it"),
])
def test_path_that_is_not_in_the_ontologies(tmp_path: Path, capsys: pytest.CaptureFixture[str], path: str, message: str) -> None:
    code, lines = _run(tmp_path, capsys, by_member=(path, ONE, "demo.bridge"))
    assert code == 1
    assert len(lines) == 1 and lines[0].endswith(f".memberPath: '{path}': {message}")


@pytest.mark.parametrize("path, message", [
    ("ReportComponent.report", "'ReportComponent.report' is a Report, not a String"),
    ("ReportComponent.report.grade", "'ReportComponent.report.grade' is a Real, not a String"),
    ("PartsComponent.parts", "'PartsComponent.parts' is a List<Part>, not a String"),
])
def test_path_to_something_else_than_a_text(tmp_path: Path, capsys: pytest.CaptureFixture[str], path: str, message: str) -> None:
    """The Member exists, so the path is valid. But a label needs a text."""
    code, lines = _run(tmp_path, capsys, by_member=(path, ONE, "demo.bridge"))
    assert code == 1
    assert lines == [f"Labels.yaml: memberPath '{path}': {message}"]


@pytest.mark.parametrize("change, message", [
    ({"by_member": ("NameComponent.name", TWO, "demo.bridge")}, f"Entity '{TWO}' of label 'demo.bridge' has no NameComponent.name"),
    ({"by_member": ("NameComponent.name", ONE[:-1] + "9", "demo.bridge")}, f"Entity '{ONE[:-1]}9' of label 'demo.bridge' is not in the data"),
    ({"by_entity": {**BY_ENTITY, TWO: [*BY_ENTITY[TWO], ("ReportComponent.report.note", "demo.note")]}},
     f"Entity '{TWO}' of label 'demo.note' has no ReportComponent.report.note"),
    ({"by_entity": {**BY_ENTITY, ONE: [*BY_ENTITY[ONE], ("NameComponent.name", "demo.note")]}},
     f"Entity '{ONE}' NameComponent.name has several labels: demo.bridge, demo.note"),
    ({"single": (ONE, "NameComponent.name", "demo.note")}, f"Entity '{ONE}' NameComponent.name has several labels: demo.bridge, demo.note"),
    ({"single": (TWO, "NameComponent.name", "demo.note")}, f"Entity '{TWO}' of label 'demo.note' has no NameComponent.name"),
    ({"texts": [*TEXTS, ("material.steel", "Eisen")]}, "label 'material.steel' has several texts in 'de': Eisen | Stahl"),
    ({"texts": [*TEXTS, ("State.GOD", "gut")]}, "label 'State.GOD': Enum 'State' has no value 'GOD'"),
])
def test_mistake_in_labels_or_dictionary(tmp_path: Path, capsys: pytest.CaptureFixture[str], change: dict, message: str) -> None:
    code, lines = _run(tmp_path, capsys, **change)
    assert code == 1
    assert lines == [f"Labels.yaml: {message}"]


def test_label_without_an_entry_is_a_warning(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    code, lines = _run(tmp_path, capsys, texts=[entry for entry in TEXTS if entry[0] != "material.steel"])
    assert code == 0
    assert lines == ["warning: Data.yaml: no dictionary has the label 'material.steel'"]
