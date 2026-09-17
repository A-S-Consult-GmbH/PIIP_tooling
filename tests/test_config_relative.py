from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from piip.catalog import Catalog
from piip.cli import main
from piip.config import load_config
from piip.model import OntologySet

from conftest import CORE_YAML, DEMO_YAML, write_config, write_ontology


def _track_and_ground(tmp_path: Path) -> tuple[Path, Path]:
    write_ontology(tmp_path / "public" / "Core.yaml", CORE_YAML)
    write_ontology(tmp_path / "track" / "spec" / "Demo.yaml", DEMO_YAML)
    write_ontology(
        tmp_path / "ground" / "spec" / "Demo.yaml",
        DEMO_YAML.replace(
            "https://example.org/piip-example/Demo/1",
            "https://example.org/piip-ground/Demo/1",
        ).replace("Name: Demo", "Name: GroundDemo"),
    )
    catalog = """
catalog:
  maps:
    - uri: https://w3id.org/piip/Core/1
      path: ../public/Core.yaml
"""
    write_config(
        tmp_path / "track" / "piip_config.yaml",
        f"""
schema: piip-config/1
entry:
  - spec/
outputs:
  docs: gen/doc
{catalog}
""",
    )
    write_config(
        tmp_path / "ground" / "piip_config.yaml",
        f"""
schema: piip-config/1
entry:
  - spec/
outputs:
  docs: gen/doc
{catalog}
""",
    )
    return tmp_path / "track" / "piip_config.yaml", tmp_path / "ground" / "piip_config.yaml"


def test_paths_relative_to_config_file(tmp_path: Path) -> None:
    track_cfg, ground_cfg = _track_and_ground(tmp_path)
    track = load_config(track_cfg)
    ground = load_config(ground_cfg)
    assert track.entries[0] == (tmp_path / "track" / "spec").resolve()
    assert ground.entries[0] == (tmp_path / "ground" / "spec").resolve()
    assert track.docs_out() == (tmp_path / "track" / "gen" / "doc").resolve()
    assert ground.docs_out() == (tmp_path / "ground" / "gen" / "doc").resolve()


def test_two_configs_do_not_mix_entries(tmp_path: Path) -> None:
    track_cfg, ground_cfg = _track_and_ground(tmp_path)
    track = load_config(track_cfg)
    ground = load_config(ground_cfg)
    t_set = OntologySet.load_from_entries(track.entries, Catalog(track.spec, track.directory))
    g_set = OntologySet.load_from_entries(ground.entries, Catalog(ground.spec, ground.directory))
    t_names = {o.name for o in t_set.ontologies}
    g_names = {o.name for o in g_set.ontologies}
    assert "Demo" in t_names
    assert "GroundDemo" not in t_names
    assert "GroundDemo" in g_names
    assert "Demo" not in g_names


def test_project_catalog_overrides_prefix(tmp_path: Path) -> None:
    write_config(
        tmp_path / "piip_config.yaml",
        """
schema: piip-config/1
entry:
  - closed/
catalog:
  prefixes:
    - prefix: https://w3id.org/piip/
      path: local_spec/{path}.yaml
""",
    )
    cfg = load_config(tmp_path / "piip_config.yaml")
    dumped = yaml.safe_dump(cfg.spec)
    assert "local_spec/{path}.yaml" in dumped
    prefixes = cfg.spec["catalog"]["prefixes"]
    assert prefixes[0]["path"] == "local_spec/{path}.yaml"


def test_cli_config_show_uses_config_arg(tmp_path: Path) -> None:
    write_config(
        tmp_path / "piip_config.yaml",
        """
schema: piip-config/1
entry:
  - spec/
""",
    )
    with pytest.raises(SystemExit) as exc:
        main(["config", "show", "--config", str(tmp_path / "piip_config.yaml")])
    assert exc.value.code == 0
