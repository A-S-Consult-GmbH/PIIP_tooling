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
