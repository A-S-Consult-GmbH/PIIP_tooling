"""L2/L3 for System contracts: the keys of an Operation and the Errors it lists."""
from __future__ import annotations

from pathlib import Path

import pytest
from system_fixtures import SHOP, VERSION, errors_for, load, write_set

from piip.docs.generate import write_docs
from piip.validate.l2_schema import get_ontology_schema, run_json_schema

PING = '                    In: []\n                    Out: [ "Boolean alive" ]\n'
REVIEW_ITEM = "                - ReviewItem:\n"
LISTED = "Errors: [ NotReviewable, world:EntityNotFound ]"


def test_valid_set_passes_all_levels(tmp_path: Path) -> None:
    spec = write_set(tmp_path)
    assert run_json_schema(sorted(spec.glob("*.yaml")), get_ontology_schema()) == 0
    assert errors_for(tmp_path) == []


def test_operations_of_a_system_have_unique_names(tmp_path: Path) -> None:
    ping = "                - Ping:\n                    Doc: No input.\n" + PING
    assert ping in SHOP
    found = errors_for(tmp_path, shop=SHOP.replace(ping, ping + ping))
    assert found == ["Shop.yaml: System 'ReviewSystem': duplicate Operation 'Ping'"], found


def test_schema_errors_name_each_cause(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """Each mistake in a document is reported where it is, not as the whole document."""
    shop = SHOP.replace('                    Out: [ "Boolean alive" ]\n', "                    Note: unexpected\n")
    shop = shop.replace("Doc: Review one item.", "Doc: 5")
    spec = write_set(tmp_path, shop=shop)
    capsys.readouterr()
    assert run_json_schema([spec / "Shop.yaml"], get_ontology_schema()) == 1
    report = capsys.readouterr().out
    for cause in ("'Out' is a required property", "'Note' was unexpected", "5 is not of type 'string'"):
        assert cause in report, report
    assert max(len(line) for line in report.splitlines()) < 300, report


@pytest.mark.parametrize(
    ("new", "message"),
    [
        ("Errors: [ NotThere ]", "'NotThere' not found"),
        ("Errors: [ Verdict ]", "'Verdict' is not an error; list a ValueType that extends Error"),
        ("Errors: [ Review ]", "'Review' is not an error; list a ValueType that extends Error"),
        ("Errors: [ Error ]", "'Error' itself is the base of all errors; list a ValueType that extends Error"),
        ("Errors: [ EntityNotFound ]", "'EntityNotFound' not found"),  # defined in World: written with its prefix
    ],
)
def test_errors_are_value_types_that_extend_error(tmp_path: Path, new: str, message: str) -> None:
    assert LISTED in SHOP
    found = errors_for(tmp_path, shop=SHOP.replace(LISTED, new))
    assert any(message in e for e in found), found


def test_an_error_may_extend_another_error(tmp_path: Path) -> None:
    """An error follows the rules of ValueTypes: it may extend another error, and its name is unique in the set."""
    deeper = SHOP.replace(
        "        - NotReviewable:\n",
        "        - TooLong: {Extends: NotReviewable, Members: [ Integer length ]}\n        - NotReviewable:\n",
    )
    assert errors_for(tmp_path / "deeper", shop=deeper.replace(LISTED, "Errors: [ TooLong, NotReviewable ]")) == []
    twin = SHOP.replace("        - NotReviewable:\n", "        - EntityNotFound: {Extends: Error}\n        - NotReviewable:\n")
    found = errors_for(tmp_path / "twin", shop=twin)
    assert any("duplicate name 'EntityNotFound' defined in: World.yaml, Shop.yaml" in e for e in found), found


def test_docs_show_static_operations_and_errors(tmp_path: Path) -> None:
    assert REVIEW_ITEM in SHOP
    spec = write_set(tmp_path, shop=SHOP.replace(REVIEW_ITEM, VERSION + REVIEW_ITEM))
    pages = "\n".join(path.read_text(encoding="utf-8") for path in write_docs(load(spec), tmp_path / "doc"))
    assert "**Static:** called without an instance." in pages
    assert "**Errors:**" in pages and "NotReviewable" in pages and "EntityNotFound" in pages
