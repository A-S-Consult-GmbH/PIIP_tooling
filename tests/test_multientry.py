from __future__ import annotations

from pathlib import Path
from urllib.error import HTTPError

import pytest

from piip.catalog import Catalog
from piip.catalog import UnresolvedUriError
from piip.cli import main
from piip.instances import load_instance_sets, run_instance_checks
from piip.model import DuplicateNameError, DuplicateUriError, LoadError, OntologySet
from piip.validate.l3_semantic import run_semantic_checks
from piip.validate.profile import run_profile_checks, uri_profile

from conftest import ALT_CORE_YAML, CORE_YAML, DEMO_YAML, write_ontology


def test_closed_plus_public_file_locator(tmp_path: Path) -> None:
    write_ontology(tmp_path / "public" / "Core.yaml", CORE_YAML)
    write_ontology(tmp_path / "closed" / "Demo.yaml", DEMO_YAML)
    catalog = Catalog(
        {
            "catalog": {
                "maps": [{"uri": "https://w3id.org/piip/Core/1", "path": "public/Core.yaml"}]
            }
        },
        tmp_path,
    )
    ont_set = OntologySet.load_from_entries([tmp_path / "closed"], catalog)
    errors = run_semantic_checks(ont_set) + run_profile_checks(ont_set)
    assert errors == []
    assert uri_profile("https://w3id.org/piip/Core/1") == "public"
    assert uri_profile("https://example.org/piip-example/Demo/1") == "closed"


def test_duplicate_uri_raises(tmp_path: Path) -> None:
    write_ontology(tmp_path / "a" / "Core.yaml", CORE_YAML)
    write_ontology(tmp_path / "b" / "Core2.yaml", ALT_CORE_YAML)
    with pytest.raises(DuplicateUriError):
        OntologySet.load_from_entries([tmp_path / "a", tmp_path / "b"], catalog=None)



def test_duplicate_name_raises(tmp_path: Path) -> None:
    write_ontology(tmp_path / "a" / "Core.yaml", CORE_YAML)
    duplicate = ALT_CORE_YAML.replace(
        "https://w3id.org/piip/Core/1", "https://example.org/other-core/1"
    )
    write_ontology(tmp_path / "b" / "Core2.yaml", duplicate)
    with pytest.raises(DuplicateNameError):
        OntologySet.load_from_entries([tmp_path / "a", tmp_path / "b"], catalog=None)

def test_unresolved_link_raises(tmp_path: Path) -> None:
    write_ontology(tmp_path / "closed" / "Demo.yaml", DEMO_YAML)
    catalog = Catalog({"catalog": {"maps": [], "prefixes": []}}, tmp_path)
    with pytest.raises(UnresolvedUriError):
        OntologySet.load_from_entries([tmp_path / "closed"], catalog)


DATA_YAML = """
- InstanceSet:
    Name: Data
    LinkedOntologies:
        - Core:
            Uri: https://w3id.org/piip/Core/1
    Entities:
        - Id: 11111111-1111-4111-8111-111111111111
          Archetypes: [ NamedArchetype ]
          Components:
            NameComponent: { name: a name }
"""


def _data_project(tmp_path: Path, catalog: str) -> Path:
    """A project that holds only data."""
    write_ontology(tmp_path / "public" / "Core.yaml", CORE_YAML)
    write_ontology(tmp_path / "data" / "Data.yaml", DATA_YAML)
    config = tmp_path / "piip_config.yaml"
    config.write_text("schema: piip-config/1\nentry:\n  - data/\n" + catalog, encoding="utf-8")
    return config


def _run(command: str, config: Path) -> int:
    with pytest.raises(SystemExit) as end:
        main([command, "--config", str(config)])
    return end.value.code


CORE_MAP = "catalog:\n  maps:\n    - uri: https://w3id.org/piip/Core/1\n      path: {path}\n"


def test_ontology_that_only_data_link_is_loaded(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    config = _data_project(tmp_path, CORE_MAP.format(path="public/Core.yaml"))
    assert _run("validate", config) == 0, capsys.readouterr().out
    assert _run("lock", config) == 0
    assert "https://w3id.org/piip/Core/1" in (tmp_path / "piip.lock.yaml").read_text(encoding="utf-8")


def test_ontology_that_cannot_be_read_is_named(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    config = _data_project(tmp_path, CORE_MAP.format(path="public/Missing.yaml"))
    assert _run("validate", config) == 2
    message = capsys.readouterr().err
    assert "Data.yaml: LinkedOntology 'Core' URI 'https://w3id.org/piip/Core/1' cannot be read from" in message
    assert "Missing.yaml" in message


def test_address_that_is_not_found_is_named(tmp_path: Path) -> None:
    _data_project(tmp_path, "")

    def fetch(url: str) -> str:
        raise HTTPError(url, 404, "Not Found", None, None)

    prefixes = [{"prefix": "https://w3id.org/piip/", "locate": "https://example.invalid/{path}.yaml"}]
    catalog = Catalog({"catalog": {"prefixes": prefixes}}, tmp_path, fetcher=fetch)
    with pytest.raises(LoadError, match="Data.yaml: .*https://example.invalid/Core.yaml: HTTP Error 404"):
        OntologySet.load_from_entries([tmp_path / "data"], catalog, load_instance_sets([tmp_path / "data"]))


def test_data_link_unknown_to_the_catalog_is_a_semantic_error(tmp_path: Path) -> None:
    write_ontology(tmp_path / "public" / "Core.yaml", CORE_YAML)
    write_ontology(tmp_path / "data" / "Data.yaml", DATA_YAML.replace(
        "    Entities:", "        - Other:\n            Uri: https://example.org/Other/1\n            Prefix: o\n    Entities:"))
    entries = [tmp_path / "public", tmp_path / "data"]
    instance_sets = load_instance_sets(entries)
    ont_set = OntologySet.load_from_entries(entries, Catalog({}, tmp_path), instance_sets)
    assert run_instance_checks(instance_sets, ont_set) == ["Data.yaml: LinkedOntology 'Other' not found"]


@pytest.mark.parametrize("major, errors", [("0", 0), ("1", 1)])
def test_stable_ontology_does_not_link_a_draft(tmp_path: Path, major: str, errors: int) -> None:
    write_ontology(tmp_path / "Core.yaml", CORE_YAML)
    write_ontology(tmp_path / "Draft.yaml", DEMO_YAML.replace("Demo", "Draft").replace("Draft/1", "Draft/0"))
    link = "        - Draft:\n            Uri: https://example.org/piip-example/Draft/0\n            Prefix: dr\n"
    write_ontology(tmp_path / "User.yaml", f"""
- Ontology:
    Name: User
    Meta:
        Uri: https://example.org/User/{major}
        Organization: Fixture Org
        OrganizationUri: https://example.org/org
        Version: {major}.1.0
    LinkedOntologies:
        - Core:
            Uri: https://w3id.org/piip/Core/1
{link}""")
    found = [e for e in run_semantic_checks(OntologySet.load_from_entries([tmp_path])) if "draft" in e]
    assert len(found) == errors
