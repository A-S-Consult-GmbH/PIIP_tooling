from __future__ import annotations

from pathlib import Path

CORE_YAML = """
- Ontology:
    Name: Core
    Doc: Fixture core ontology.
    Meta:
        Uri: https://w3id.org/piip/Core/1
        Organization: Fixture Org
        OrganizationUri: https://example.org/org
        Version: 1.0.0
    BaseTypes:
        - String:
            Type: xsd:string
        - Optional<>:
        - Link<>:
    Components:
        - NameComponent:
            Doc: Human-readable name.
            Members:
                - Member:
                    Name: name
                    Type: String
    Archetypes:
        - NamedArchetype:
            Components: [ NameComponent ]
"""

DEMO_YAML = """
- Ontology:
    Name: Demo
    Doc: Closed fixture ontology.
    Meta:
        Uri: https://example.org/piip-example/Demo/1
        Organization: Fixture Org
        OrganizationUri: https://example.org/org
        Version: 1.0.0
    LinkedOntologies:
        - Core:
            Uri: https://w3id.org/piip/Core/1
    Components:
        - DemoComponent:
            Doc: Demo payload.
            Members:
                - Member:
                    Name: label
                    Type: String
    Archetypes:
        - DemoArchetype:
            Includes: [ NamedArchetype ]
            Components: [ DemoComponent ]
"""

ALT_CORE_YAML = """
- Ontology:
    Name: Core
    Doc: Duplicate URI fixture.
    Meta:
        Uri: https://w3id.org/piip/Core/1
        Organization: Fixture Org
        OrganizationUri: https://example.org/org
        Version: 1.0.0
    BaseTypes:
        - String:
            Type: xsd:string
    Components:
        - OtherComponent:
            Members:
                - Member:
                    Name: x
                    Type: String
    Archetypes:
        - OtherArchetype:
            Components: [ OtherComponent ]
"""


def write_ontology(path: Path, body: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = body.strip() + "\n"
    data = ("\ufeff" + text).replace("\n", "\r\n").encode("utf-8")
    path.write_bytes(data)
    return path


def write_config(path: Path, body: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body.strip() + "\n", encoding="utf-8")
    return path
