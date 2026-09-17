from __future__ import annotations

from pathlib import Path

from piip.catalog import Catalog, split_iri_tail
from piip.config import load_default_spec
from piip.model import OntologySet

from conftest import CORE_YAML, DEMO_YAML, write_config, write_ontology


def test_split_iri_tail() -> None:
    assert split_iri_tail("Core/1") == ("Core", "1", False)
    assert split_iri_tail("Core/1.0.0") == ("Core", "1.0.0", True)
    assert split_iri_tail("Rail/Signaling/1") == ("Rail/Signaling", "1", False)


def test_default_catalog_resolve_major() -> None:
    catalog = Catalog(load_default_spec(), Path("."))
    loc = catalog.resolve("https://w3id.org/piip/Core/1")
    assert loc.url is not None
    assert loc.url.endswith("/spec/Core.yaml")
    assert "/main/" in loc.url


def test_default_catalog_resolve_snapshot() -> None:
    catalog = Catalog(load_default_spec(), Path("."))
    loc = catalog.resolve("https://w3id.org/piip/Core/1.0.0")
    assert loc.url is not None
    assert "/v1.0.0/" in loc.url


def test_file_map_follow(tmp_path: Path) -> None:
    public = write_ontology(tmp_path / "public" / "Core.yaml", CORE_YAML)
    closed = tmp_path / "closed"
    write_ontology(closed / "Demo.yaml", DEMO_YAML)
    write_config(
        tmp_path / "piip_config.yaml",
        f"""
schema: piip-config/1
entry:
  - closed/
catalog:
  maps:
    - uri: https://w3id.org/piip/Core/1
      path: public/Core.yaml
""",
    )
    catalog = Catalog(
        {
            "catalog": {
                "maps": [{"uri": "https://w3id.org/piip/Core/1", "path": "public/Core.yaml"}]
            }
        },
        tmp_path,
    )
    ont_set = OntologySet.load_from_entries([closed], catalog)
    names = {o.name for o in ont_set.ontologies}
    assert names == {"Core", "Demo"}
    assert ont_set.by_uri("https://w3id.org/piip/Core/1") is not None
    assert public.exists()


def test_http_follow_mocked(tmp_path: Path) -> None:
    write_ontology(tmp_path / "closed" / "Demo.yaml", DEMO_YAML)

    def fetch(url: str) -> str:
        assert "Core.yaml" in url
        return CORE_YAML

    catalog = Catalog(
        {
            "catalog": {
                "prefixes": [
                    {
                        "prefix": "https://w3id.org/piip/",
                        "locate": "https://example.invalid/{ref}/spec/{path}.yaml",
                        "ref_major": "main",
                    }
                ]
            }
        },
        tmp_path,
        fetcher=fetch,
    )
    ont_set = OntologySet.load_from_entries([tmp_path / "closed"], catalog)
    assert ont_set.by_name("Core") is not None
    assert ont_set.by_name("Core").source_path is None
