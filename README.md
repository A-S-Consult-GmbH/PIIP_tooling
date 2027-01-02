# PIIP tooling

Python tools for PIIP ontology YAML: validation, documentation, code generation.

This repository contains **no ontologies**. The public specification lives in [A-S-Consult-GmbH/PIIP](https://github.com/A-S-Consult-GmbH/PIIP). Usage without a spec checkout is documented in [PIIP_example](https://github.com/A-S-Consult-GmbH/PIIP_example).

The validator accepts ontology YAML and `InstanceSet` YAML. Ontologies define
the vocabulary; `InstanceSet` documents store UUID-identified Entities and
their Component values.

License: Apache 2.0.

## Registration, assembly and delivery

Ordinary validation checks each InstanceSet independently. To validate a single
delivery split across files, use `piip validate --assemble`. Components with the
same entity UUID are combined for declared archetype checks. Repeated payloads
must agree as values: a `Type` counts by the ValueType it names, whatever the
prefix of the file, an omitted `Type` as the declared type, a value by order as
the one with names, UUIDs without case and Sets without order. Do not assemble
unrelated examples.

With `--assemble`, labels and dictionaries of the PIIP ontology Translation are checked over all files too. What is checked
is explained in [Translation](https://github.com/A-S-Consult-GmbH/PIIP/blob/main/doc/translation.md#checking).

Use `piip validate --information-need GeoSystems` to additionally check the
selected ontology's MustHave (all), AnyOf (at least one) and OneOf (exactly one)
component lists. The target is selected by component presence, including
transitive requirements, not by an exhaustive declaration. Combine with
--assemble for a split delivery. Both flags require L3. Member-level domain
rules, link resolution and completeness of the delivery population remain
separate checks.

## Systems

`piip validate` checks System contracts:

- Operations declare `In` and `Out`.
- `Errors` lists ValueTypes that extend `Error`.
- A constructor is a static Operation (`Static: true`) whose only output is the `Handle` of its own System.
  Only a constructor returns a Handle. Its Handle inputs are not wrapped in a container, and all constructors
  of a System take Handles of the same Systems.
- `Handle<S>` names a System, and a System is passed as `Handle<S>`. Neither is a Member of a Component,
  ValueType or BaseType.

A generic BaseType says what its value is: a single value with `Type` (`Link<>: Type: Core:UUID`) or a record
with `Members` (`Handle<>`). `Members` on a BaseType that is not generic, and `Type` or `Members` on
`Optional<>`, `Set<>` or `List<>`, are errors. InstanceSets check a `Link<T>` value against the `Type` of
`Link<>`; a Core without it means a UUID.

An InstanceSet resolves the Member types of Components and ValueTypes in the ontology that declares them, so
it links only the ontologies whose names it writes. Members of a subtype without `Type` are reported with the
subtypes that have them.

A value of a ValueType can be a list with one entry per Member, inherited ones first ("Values by order" in the PIIP
syntax). Errors in it name the Member of the entry.

## Install

```text
pip install piip
```

Until PyPI: `pip install git+https://github.com/A-S-Consult-GmbH/PIIP_tooling.git@v0.3.0`

Editable from a sibling clone: `pip install -e ./PIIP_tooling`

## Usage

```text
pip install piip
piip validate --config pfad/piip_config.yaml
piip docs --config pfad/piip_config.yaml
piip generate --config pfad/piip_config.yaml
```

Without `--config`, `piip` uses `piip_config.yaml` in the current directory or the nearest parent. Relative paths in that file are resolved against the **config file directory**. Extra validate paths on the command line are relative to the process cwd.

```text
piip config show
piip config init
piip config resolve https://w3id.org/piip/Core/1
piip lock
```

`LinkedOntologies` is the composition graph. `piip validate` and `piip lock` also load an ontology that only an InstanceSet links. `piip_config.yaml` names entries, URI locators, and output paths. The package ships a default catalog that maps `https://w3id.org/piip/` to GitHub raw YAML. The w3id IRI itself may stay a human HTML page.

## Layout of a consumer project

```yaml
schema: piip-config/1
entry:
  - example_spec/
# The entry may contain ontology and InstanceSet YAML files.
outputs:
  docs: gen/doc
  codegen:
    - adapter: cpp-std
      out: gen/code/cpp-std
```

Locator overrides belong in the same `piip_config.yaml` under `catalog`. Omit `catalog` to use the packaged w3id default. An override can lead an address to a local file (`path`) or to one commit on GitHub (`locate`):

```yaml
catalog:
  maps:
    - uri: https://w3id.org/piip/Translation/0
      path: ../PIIP/spec/Translation.yaml
```
