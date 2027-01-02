"""Labels in and under subtypes, labels given twice, other notations of Ids, and language tags."""
from __future__ import annotations

from pathlib import Path

import pytest

from conftest import write_ontology
from piip.cli import main
from test_translation import CORE, LINK, LINK_TR, META, ONE, THREE, TRANSLATION, TWO, messages

DOMAIN = META.format(name="Domain", uri="https://example.org/Domain/0") + LINK + LINK_TR + """
    ValueTypes:
        - Result:
            Doc: Base of a result.
        - NumberResult:
            Extends: Result
            Members: [ Real value ]
        - TextResult:
            Extends: Result
            Members: [ String value ]
        - Term:
            Extends: tr:TranslatableString
            Members: [ Optional<String> source ]
    Components:
        - ResultComponent:
            Members: [ Result result ]
        - MaterialComponent:
            Members: [ tr:TranslatableString material ]
        - TermsComponent:
            Members: [ List<Term> terms ]
"""
LINKS = LINK + LINK_TR + "        - Domain: { Uri: https://example.org/Domain/0, Prefix: d }\n"


def _run(tmp_path: Path, capsys: pytest.CaptureFixture[str], entities: dict[str, str]):
    """Exit code and messages of piip validate --assemble. entities: Components by Entity, one per line."""
    data = "\n- InstanceSet:" + LINKS + "    Entities:\n"
    for ident, components in entities.items():
        data += f"        - Id: {ident}\n          Components:\n" + "".join(f"            {line}\n" for line in components.splitlines())
    for name, text in (("Core", CORE), ("Translation", TRANSLATION), ("Domain", DOMAIN), ("Data", data)):
        write_ontology(tmp_path / "all" / f"{name}.yaml", text)
    (tmp_path / "piip_config.yaml").write_text("schema: piip-config/1\nentry:\n  - all/\n", encoding="utf-8")
    with pytest.raises(SystemExit) as end:
        main(["validate", "--level", "3", "--assemble", "--config", str(tmp_path / "piip_config.yaml")])
    return end.value.code, messages(capsys.readouterr().out)


def _dictionary(*entries: str, language: str = "de") -> str:
    return f"tr:DictionaryComponent: {{ language: {language}, entries: [ {', '.join(entries)} ] }}"


def test_subtypes_with_a_member_of_the_same_name(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """value is a Real in one subtype and a String in the other one: the path is correct."""
    code, lines = _run(tmp_path, capsys, {
        ONE: "d:ResultComponent: { result: { Type: d:TextResult, value: passed } }\n"
             "tr:LabelsByEntityComponent: { entity: " + ONE + ", entries: [ [ ResultComponent.result.value, demo.passed ] ] }",
        TWO: _dictionary("[ demo.passed, bestanden ]")})
    assert (code, lines) == (0, [])


def test_label_inside_and_from_outside(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    code, lines = _run(tmp_path, capsys, {
        ONE: "d:MaterialComponent: { material: [ steel, material.steel ] }\n"
             "tr:LabelsByEntityComponent: { entity: " + ONE + ", entries: [ [ MaterialComponent.material.text, other.steel ] ] }",
        TWO: _dictionary("[ material.steel, Stahl ]", "[ other.steel, Eisen ]")})
    assert code == 1
    assert lines == [f"Data.yaml: Entity '{ONE}' MaterialComponent.material.text has several labels: material.steel, other.steel"]


def test_one_label_for_different_texts_is_a_warning(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """Typical for a copied line. It is right only if the texts are written in different languages."""
    code, lines = _run(tmp_path, capsys, {
        ONE: "d:MaterialComponent: { material: [ steel, material.steel ] }",
        TWO: "d:MaterialComponent: { material: [ concrete, material.steel ] }",
        THREE: _dictionary("[ material.steel, Stahl ]")})
    assert code == 0
    assert lines == ["warning: Data.yaml: label 'material.steel' stands for several texts in the data: concrete | steel"]


def test_label_in_a_subtype_of_translatable_string(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    code, lines = _run(tmp_path, capsys, {ONE: "d:TermsComponent: { terms: [ [ steel, material.steel, DIN ] ] }"})
    assert (code, lines[0]) == (0, "warning: Data.yaml: no dictionary has the label 'material.steel'")


@pytest.mark.parametrize("entity", [ONE.replace("-", ""), f"urn:uuid:{ONE}"])
def test_uuid_in_another_notation(tmp_path: Path, capsys: pytest.CaptureFixture[str], entity: str) -> None:
    code, _lines = _run(tmp_path, capsys, {
        ONE: "NameComponent: { name: bridge }",
        TWO: f"tr:LabelsByMemberComponent: {{ memberPath: NameComponent.name, entries: [ [ '{entity}', demo.bridge ] ] }}",
        THREE: _dictionary("[ demo.bridge, Bruecke ]")})
    assert code == 0


def test_languages_compare_without_case(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    code, lines = _run(tmp_path, capsys, {ONE: _dictionary("[ a, x ]"), TWO: _dictionary("[ a, y ]", language="DE")})
    assert (code, lines[0]) == (1, "Data.yaml: label 'a' has several texts in 'de': x | y")


@pytest.mark.parametrize("language", ["no", "42", "null", "[ de, en ]", "Deutsch", "de_DE"])
def test_language_that_is_no_language_tag(tmp_path: Path, capsys: pytest.CaptureFixture[str], language: str) -> None:
    """YAML reads no (Norwegian) as false. The list has to be an error too, not a crash."""
    entities = {ONE: _dictionary("[ a, x ]", language=language)}
    code, lines = _run(tmp_path, capsys, entities)
    assert code == 1 and "expected language tag" in lines[0]
