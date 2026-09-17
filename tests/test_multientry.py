from __future__ import annotations

from pathlib import Path

import pytest

from piip.catalog import Catalog
from piip.catalog import UnresolvedUriError
from piip.model import DuplicateNameError, DuplicateUriError, OntologySet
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
