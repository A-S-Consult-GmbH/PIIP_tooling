from __future__ import annotations

from pathlib import Path

import pytest

from piip.catalog import Catalog
from piip.cli import main
from piip.docs.generate import write_docs
from piip.model import OntologySet
from piip.validate.l1_yamllint import check_bom, run_yamllint
from piip.validate.l2_schema import get_ontology_schema, run_json_schema
from piip.validate.l3_semantic import run_semantic_checks
from piip.validate.profile import run_profile_checks

from conftest import CORE_YAML, DEMO_YAML, write_config, write_ontology


def _public_tree(tmp_path: Path) -> Path:
    write_ontology(tmp_path / "spec" / "Core.yaml", CORE_YAML)
    write_config(
        tmp_path / "piip_config.yaml",
        """
schema: piip-config/1
entry:
  - spec/
outputs:
  docs: gen/doc
  codegen:
    - adapter: cpp-std
      out: gen/code/cpp-std
""",
    )
    return tmp_path


def _union_tree(tmp_path: Path) -> Path:
    write_ontology(tmp_path / "public" / "Core.yaml", CORE_YAML)
    write_ontology(tmp_path / "example_spec" / "Demo.yaml", DEMO_YAML)
    write_config(
        tmp_path / "piip_config.yaml",
        """
schema: piip-config/1
entry:
  - example_spec/
outputs:
  docs: gen/doc
  codegen:
    - adapter: cpp-std
      out: gen/code/cpp-std
catalog:
  maps:
    - uri: https://w3id.org/piip/Core/1
      path: public/Core.yaml
""",
    )
    return tmp_path


def test_public_fixture_l1_l3(tmp_path: Path) -> None:
    root = _public_tree(tmp_path)
    ont_set = OntologySet.load_from_entries([root / "spec"], catalog=None)
    files = ont_set.source_files()
    assert check_bom(files) == 0
    assert run_yamllint(files) == 0
    assert run_json_schema(files, get_ontology_schema()) == 0
    assert run_semantic_checks(ont_set) == []
    assert run_profile_checks(ont_set) == []


def test_cli_validate_public(tmp_path: Path) -> None:
    root = _public_tree(tmp_path)
    with pytest.raises(SystemExit) as exc:
        main(["validate", "--config", str(root / "piip_config.yaml")])
    assert exc.value.code == 0


def test_docs_write_only_to_out_dir(tmp_path: Path) -> None:
    root = _union_tree(tmp_path)
    from piip.config import load_config

    cfg = load_config(root / "piip_config.yaml")
    catalog = Catalog(cfg.spec, cfg.directory)
    ont_set = OntologySet.load_from_entries(cfg.entries, catalog)
    out = cfg.docs_out()
    assert out is not None
    written = write_docs(ont_set, out)
    assert all(str(p).startswith(str(out)) for p in written)
    names = {p.name for p in written}
    assert "_Demo.md" in names
    assert "_Core.md" in names
    assert "_generated_ontologies.md" in names
    tooling_src = Path(__file__).resolve().parents[1] / "src" / "piip"
    assert not (tooling_src / "doc").exists()


def test_cli_docs_and_generate(tmp_path: Path) -> None:
    root = _union_tree(tmp_path)
    with pytest.raises(SystemExit) as exc:
        main(["docs", "--config", str(root / "piip_config.yaml")])
    assert exc.value.code == 0
    assert (root / "gen" / "doc" / "_generated_ontologies.md").is_file()
    with pytest.raises(SystemExit) as exc:
        main(["generate", "--config", str(root / "piip_config.yaml")])
    assert exc.value.code == 0
    assert (root / "gen" / "code" / "cpp-std" / "PLACEHOLDER.md").is_file()


def test_cli_resolve_default_catalog(tmp_path: Path) -> None:
    write_config(
        tmp_path / "piip_config.yaml",
        """
schema: piip-config/1
entry:
  - spec/
""",
    )
    with pytest.raises(SystemExit) as exc:
        main(
            [
                "config",
                "resolve",
                "--config",
                str(tmp_path / "piip_config.yaml"),
                "https://w3id.org/piip/Core/1",
            ]
        )
    assert exc.value.code == 0


def test_prefixed_structural_refs_are_category_aware_and_operation_prefixes(
    tmp_path: Path,
) -> None:
    write_ontology(
        tmp_path / "spec" / "Other.yaml",
        """
- Ontology:
    Name: Other
    Meta:
        Uri: https://example.org/other/1
        Organization: Fixture Org
        OrganizationUri: https://example.org/org
        Version: 1.0.0
    Components:
        - OtherComponent: {}
    Archetypes:
        - OtherArchetype: {}
""",
    )
    write_ontology(
        tmp_path / "spec" / "Consumer.yaml",
        """
- Ontology:
    Name: Consumer
    Meta:
        Uri: https://example.org/consumer/1
        Organization: Fixture Org
        OrganizationUri: https://example.org/org
        Version: 1.0.0
    LinkedOntologies:
        - Other:
            Uri: https://example.org/other/1
            Prefix: other
    ValueTypes:
        - ConsumerValueType:
            Extends: other:OtherArchetype
    Components:
        - ConsumerComponent: {}
    Archetypes:
        - ConsumerArchetype:
            Includes: [other:OtherComponent]
            Components: [other:OtherArchetype]
    InformationNeed:
        other:OtherComponent:
            OneOf: [other:OtherArchetype]
    Systems:
        - ConsumerSystem:
            Operations:
                - Process:
                    Input:
                        - Member:
                            Name: input
                            Type: OtherComponent
                    Output:
                        - Member:
                            Name: output
                            Type: other:OtherComponent
""",
    )

    errors = run_semantic_checks(
        OntologySet.load_from_entries([tmp_path / "spec"], catalog=None)
    )

    assert any("Includes" in error and "OtherComponent" in error for error in errors)
    assert any("Components" in error and "OtherArchetype" in error for error in errors)
    assert any("Extends" in error and "OtherArchetype" in error for error in errors)
    assert any("InformationNeed key" in error and "OtherComponent" in error for error in errors)
    assert any("InformationNeed" in error and "OneOf" in error for error in errors)
    assert any("Operation 'Process' Input 'input'" in error and "must be qualified" in error for error in errors)
    assert not any("Operation 'Process' Output 'output'" in error and "must be qualified" in error for error in errors)
    assert not any("Operation 'Process' Output 'output': type" in error for error in errors)


def test_core_member_refs_must_exist_in_loaded_core(tmp_path: Path) -> None:
    write_ontology(tmp_path / "spec" / "Core.yaml", CORE_YAML)
    write_ontology(
        tmp_path / "spec" / "Consumer.yaml",
        """
- Ontology:
    Name: Consumer
    Meta:
        Uri: https://example.org/consumer/1
        Organization: Fixture Org
        OrganizationUri: https://example.org/org
        Version: 1.0.0
    LinkedOntologies:
        - Core:
            Uri: https://w3id.org/piip/Core/1
    Components:
        - ConsumerComponent:
            Members:
                - Member:
                    Name: valid
                    Type: Core:String
                - Member:
                    Name: invalid
                    Type: Core:DoesNotExist
""",
    )

    errors = run_semantic_checks(
        OntologySet.load_from_entries([tmp_path / "spec"], catalog=None)
    )

    assert any("Member 'invalid'" in error and "DoesNotExist" in error for error in errors)
    assert not any("Member 'valid'" in error for error in errors)


def test_value_type_member_named_type_is_reserved(tmp_path: Path) -> None:
    write_ontology(tmp_path / "spec" / "Core.yaml", CORE_YAML)
    write_ontology(
        tmp_path / "spec" / "Reserved.yaml",
        """
- Ontology:
    Name: Reserved
    Doc: Fixture with a reserved member name.
    Meta:
        Uri: https://example.org/piip-example/Reserved/1
        Organization: Fixture Org
        OrganizationUri: https://example.org/org
        Version: 1.0.0
    LinkedOntologies:
        - Core:
            Uri: https://w3id.org/piip/Core/1
    ValueTypes:
        - Tagged:
            Members:
                - Member:
                    Name: Type
                    Type: String
""",
    )
    errors = run_semantic_checks(OntologySet.load_from_entries([tmp_path / "spec"], catalog=None))
    assert any("member name 'Type' is reserved" in error for error in errors)
