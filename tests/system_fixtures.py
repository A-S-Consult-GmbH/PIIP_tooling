"""A small, self-contained ontology set with System contracts for the tests."""
from __future__ import annotations

from pathlib import Path

from conftest import write_ontology

from piip.model import OntologySet
from piip.validate.l3_semantic import run_semantic_checks
from piip.validate.l3_systems import run_system_checks

CORE = """
- Ontology:
    Name: Core
    Doc: Fixture core.
    Meta: {Uri: "https://w3id.org/piip/Core/1", Organization: Fixture, OrganizationUri: "https://example.org/", Version: 1.0.0}
    BaseTypes:
        - UUID: {Type: "Core:UUID"}
        - String: {Type: "xsd:string"}
        - Integer: {Type: "xsd:integer"}
        - Boolean: {Type: "xsd:boolean"}
        - Optional<>:
        - List<>:
        - Link<>:
        - Data<>:
        - Handle<>:
    ValueTypes:
        - Error:
            Members:
                - String message
"""

WORLD = """
- Ontology:
    Name: World
    Doc: Fixture world contract.
    Meta: {Uri: "https://w3id.org/piip/World/1", Organization: Fixture, OrganizationUri: "https://example.org/", Version: 1.0.0}
    LinkedOntologies:
        - Core: {Uri: "https://w3id.org/piip/Core/1"}
    ValueTypes:
        - EntityNotFound: {Extends: Error}
    Archetypes:
        - EntityArchetype:
            Doc: Any Entity.
    Systems:
        - WorldSystem:
            Doc: Holds entities.
            Operations:
                - Get:
                    Doc: Read an entity.
                    In: [ "Link<EntityArchetype> entity" ]
                    Out: [ "Data<EntityArchetype> entity" ]
                    Errors: [ EntityNotFound ]
"""

SHOP = """
- Ontology:
    Name: Shop
    Doc: Fixture domain and system ontology.
    Meta: {Uri: "https://example.org/Shop/1", Organization: Fixture, OrganizationUri: "https://example.org/", Version: 1.0.0}
    LinkedOntologies:
        - Core: {Uri: "https://w3id.org/piip/Core/1"}
        - World: {Uri: "https://w3id.org/piip/World/1", Prefix: world}
    Enums:
        - Verdict:
            Values: [ ACCEPTED, REJECTED ]
    ValueTypes:
        - Shape:
            Members:
                - String label
        - Review:
            Members:
                - Verdict verdict
                - Optional<String> note
        - NotReviewable:
            Doc: The item cannot be reviewed.
            Extends: Error
            Members:
                - Optional<String> reason
    Components:
        - ItemComponent:
            Doc: A shop item.
            Members:
                - Shape shape
    Archetypes:
        - ItemArchetype:
            Components: [ ItemComponent ]
    Systems:
        - ReviewSystem:
            Doc: Reviews items.
            Operations:
                - Create:
                    Doc: Binds the world the items are read from.
                    Static: true
                    In: [ "Handle<world:WorldSystem> world" ]
                    Out: [ "Handle<ReviewSystem> handle" ]
                - ReviewItem:
                    Doc: Review one item.
                    In:
                        - Data<ItemArchetype> item
                        - Optional<String> hint
                    Out:
                        - Review review
                    Errors: [ NotReviewable, world:EntityNotFound ]
                - Ping:
                    Doc: No input.
                    In: []
                    Out: [ "Boolean alive" ]
"""

VERSION = """                - Version:
                    Doc: A static Operation that is no constructor.
                    Static: true
                    In: []
                    Out: [ "String version" ]
"""

CREATE_INPUT = 'In: [ "Handle<world:WorldSystem> world" ]'

CREATE_OUTPUT = 'Out: [ "Handle<ReviewSystem> handle" ]'

FIRST_OPERATION = """                - ReviewItem:
"""

STRICT = """                - Strict:
                    Doc: A second constructor, with a value.
                    Static: true
                    In: [ "Handle<world:WorldSystem> world", "Integer limit", "Optional<String> label" ]
                    Out: [ "Handle<ReviewSystem> handle" ]
"""


def write_set(root: Path, *, shop: str = SHOP, world: str = WORLD) -> Path:
    spec = root / "spec"
    write_ontology(spec / "Core.yaml", CORE)
    write_ontology(spec / "World.yaml", world)
    write_ontology(spec / "Shop.yaml", shop)
    return spec


def load(spec: Path) -> OntologySet:
    return OntologySet.load_from_entries([spec], catalog=None)


def errors_for(root: Path, **changes: str) -> list[str]:
    ont_set = load(write_set(root, **changes))
    return run_semantic_checks(ont_set) + run_system_checks(ont_set)
