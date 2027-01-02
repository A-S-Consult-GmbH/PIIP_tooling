"""Runtime representation of PIIP ECS ontologies and URI-following load."""
from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any

import yaml

from piip.catalog import Catalog, Locator, UnresolvedUriError

if TYPE_CHECKING:
    from piip.instances import InstanceSet

_SHORTHAND_RE = re.compile(r"^(?P<type>\S+)\s+(?P<name>\S+)$")
_SKIP_MARKERS = (".glossary.", ".translation.")


class DuplicateUriError(ValueError):
    pass


class DuplicateNameError(ValueError):
    pass


class LoadError(ValueError):
    pass


def _extract_item(raw: Any) -> tuple[str, dict]:
    if isinstance(raw, str):
        return raw, {}
    if isinstance(raw, dict):
        for key, val in raw.items():
            return str(key), (val if isinstance(val, dict) else {})
    return str(raw), {}


@dataclass
class Meta:
    uri: str
    organization: str
    organization_uri: str
    version: str
    creators: list[str] = field(default_factory=list)

    @classmethod
    def from_raw(cls, raw: dict) -> Meta:
        return cls(
            uri=raw.get("Uri", ""),
            organization=raw.get("Organization", ""),
            organization_uri=raw.get("OrganizationUri", ""),
            version=raw.get("Version", ""),
            creators=raw.get("Creators") or [],
        )


@dataclass
class LinkedOntology:
    name: str
    uri: str
    prefix: str = ""

    @classmethod
    def list_from_raw(cls, items: list | None) -> list[LinkedOntology]:
        result: list[LinkedOntology] = []
        for item in items or []:
            if not isinstance(item, dict):
                continue
            for name, body in item.items():
                body = body if isinstance(body, dict) else {}
                result.append(cls(
                    name=str(name),
                    uri=body.get("Uri", ""),
                    prefix=body.get("Prefix", ""),
                ))
        return result


@dataclass
class BaseType:
    """A primitive type, or a generic one (name ends in '<>').

    A value is a single value of mapped_type, or the record of members; a generic
    BaseType that gives neither, such as Optional<>, has no value of its own.
    """

    name: str
    mapped_type: str = ""
    doc: str = ""
    members: list[Member] = field(default_factory=list)

    @property
    def generic(self) -> bool:
        return self.name.endswith("<>")

    @classmethod
    def from_raw(cls, item: Any) -> BaseType:
        name, body = _extract_item(item)
        return cls(
            name=name,
            mapped_type=body.get("Type", ""),
            doc=body.get("Doc", ""),
            members=Member.list_from_raw(body.get("Members")),
        )


@dataclass
class Enum:
    name: str
    doc: str = ""
    values: list[str] = field(default_factory=list)

    @classmethod
    def from_raw(cls, item: Any) -> Enum:
        name, body = _extract_item(item)
        return cls(name=name, doc=body.get("Doc", ""), values=body.get("Values", []))


@dataclass
class Member:
    name: str
    type_ref: str
    doc: str = ""

    @classmethod
    def from_raw(cls, raw: Any) -> Member:
        if isinstance(raw, str):
            m = _SHORTHAND_RE.match(raw.strip())
            if m:
                return cls(name=m.group("name"), type_ref=m.group("type"))
            return cls(name="", type_ref=raw.strip())
        if isinstance(raw, dict):
            if "Member" in raw:
                mem = raw["Member"]
                return cls(
                    name=mem.get("Name", ""),
                    type_ref=mem.get("Type", ""),
                    doc=mem.get("Doc", ""),
                )
            for key, val in raw.items():
                m = _SHORTHAND_RE.match(key.strip())
                if m:
                    return cls(name=m.group("name"), type_ref=m.group("type"))
                return cls(name=str(val) if val else "", type_ref=str(key))
        return cls(name="", type_ref=str(raw))

    @classmethod
    def list_from_raw(cls, items: list | None) -> list[Member]:
        return [cls.from_raw(m) for m in items] if items else []


@dataclass
class ValueType:
    name: str
    doc: str = ""
    extends: str = ""
    members: list[Member] = field(default_factory=list)

    @classmethod
    def from_raw(cls, item: Any) -> ValueType:
        name, body = _extract_item(item)
        return cls(
            name=name,
            doc=body.get("Doc", ""),
            extends=body.get("Extends", ""),
            members=Member.list_from_raw(body.get("Members")),
        )


@dataclass
class Component:
    name: str
    doc: str = ""
    members: list[Member] = field(default_factory=list)

    @classmethod
    def from_raw(cls, item: Any) -> Component:
        name, body = _extract_item(item)
        return cls(
            name=name,
            doc=body.get("Doc", ""),
            members=Member.list_from_raw(body.get("Members")),
        )


@dataclass
class Archetype:
    name: str
    doc: str = ""
    includes: list[str] = field(default_factory=list)
    components: list[str] = field(default_factory=list)

    @classmethod
    def from_raw(cls, item: Any) -> Archetype:
        name, body = _extract_item(item)
        return cls(
            name=name,
            doc=body.get("Doc", ""),
            includes=body.get("Includes") or [],
            components=body.get("Components") or [],
        )


@dataclass
class InformationNeedEntry:
    archetype_ref: str
    doc: str = ""
    one_of: list[str] = field(default_factory=list)
    any_of: list[str] = field(default_factory=list)
    must_have: list[str] = field(default_factory=list)

    @classmethod
    def from_raw(cls, ref: str, body: Any) -> InformationNeedEntry:
        body = body if isinstance(body, dict) else {}
        return cls(
            archetype_ref=ref,
            doc=body.get("Doc", ""),
            one_of=body.get("OneOf") or [],
            any_of=body.get("AnyOf") or [],
            must_have=body.get("MustHave") or [],
        )


@dataclass
class Operation:
    name: str
    doc: str = ""
    inputs: list[Member] = field(default_factory=list)
    outputs: list[Member] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)  # references to ValueTypes that extend Core.Error
    static: bool = False  # called without an instance

    @classmethod
    def from_raw(cls, item: Any) -> Operation:
        name, body = _extract_item(item)
        return cls(
            name=name,
            doc=body.get("Doc", ""),
            inputs=Member.list_from_raw(body.get("In")),
            outputs=Member.list_from_raw(body.get("Out")),
            errors=[str(e) for e in (body.get("Errors") or [])],
            static=body.get("Static") is True,
        )


@dataclass
class System:
    name: str
    doc: str = ""
    operations: list[Operation] = field(default_factory=list)

    @classmethod
    def from_raw(cls, item: Any) -> System:
        name, body = _extract_item(item)
        return cls(
            name=name,
            doc=body.get("Doc", ""),
            operations=[Operation.from_raw(o) for o in (body.get("Operations") or [])],
        )


@dataclass
class Ontology:
    name: str
    filename: str
    subfolder: str = ""
    meta: Meta = field(default_factory=lambda: Meta("", "", "", ""))
    doc: str = ""
    linked_ontologies: list[LinkedOntology] = field(default_factory=list)
    base_types: list[BaseType] = field(default_factory=list)
    enums: list[Enum] = field(default_factory=list)
    value_types: list[ValueType] = field(default_factory=list)
    components: list[Component] = field(default_factory=list)
    archetypes: list[Archetype] = field(default_factory=list)
    information_needs: list[InformationNeedEntry] = field(default_factory=list)
    systems: list[System] = field(default_factory=list)
    source_path: Path | None = None

    @classmethod
    def from_raw(
        cls,
        raw: dict,
        filename: str,
        source_path: Path | None = None,
        subfolder: str = "",
    ) -> Ontology:
        return cls(
            name=raw["Name"],
            filename=filename,
            subfolder=subfolder,
            meta=Meta.from_raw(raw.get("Meta", {})),
            doc=raw.get("Doc", ""),
            linked_ontologies=LinkedOntology.list_from_raw(raw.get("LinkedOntologies")),
            base_types=[BaseType.from_raw(bt) for bt in (raw.get("BaseTypes") or [])],
            enums=[Enum.from_raw(e) for e in (raw.get("Enums") or [])],
            value_types=[ValueType.from_raw(vt) for vt in (raw.get("ValueTypes") or [])],
            components=[Component.from_raw(c) for c in (raw.get("Components") or [])],
            archetypes=[Archetype.from_raw(a) for a in (raw.get("Archetypes") or [])],
            information_needs=[
                InformationNeedEntry.from_raw(ref, body)
                for ref, body in (raw.get("InformationNeed") or {}).items()
            ],
            systems=[System.from_raw(s) for s in (raw.get("Systems") or [])],
            source_path=source_path,
        )

    @classmethod
    def from_text(
        cls,
        text: str,
        filename: str,
        source_path: Path | None = None,
        subfolder: str = "",
    ) -> Ontology:
        data = yaml.safe_load(text)
        raw: dict | None = None
        if isinstance(data, list):
            for item in data:
                if isinstance(item, dict) and "Ontology" in item:
                    raw = item["Ontology"]
                    break
        if raw is None:
            raise LoadError(f"No Ontology root found in {filename}")
        return cls.from_raw(raw, filename, source_path=source_path, subfolder=subfolder)

    @classmethod
    def from_yaml(cls, path: Path, spec_dir: Path | None = None) -> Ontology:
        text = path.read_text(encoding="utf-8-sig")
        subfolder = ""
        if spec_dir:
            try:
                rel = path.relative_to(spec_dir)
                subfolder = rel.parent.as_posix()
                if subfolder == ".":
                    subfolder = ""
            except ValueError:
                pass
        return cls.from_text(text, path.name, source_path=path, subfolder=subfolder)

    @property
    def linked_names(self) -> list[str]:
        return [lo.name for lo in self.linked_ontologies]

    @property
    def linked_prefixes(self) -> dict[str, str]:
        return {lo.name: lo.prefix for lo in self.linked_ontologies if lo.prefix}

    def type_names(self) -> set[str]:
        names: set[str] = set()
        for bt in self.base_types:
            names.add(bt.name)
        for e in self.enums:
            names.add(e.name)
        for vt in self.value_types:
            names.add(vt.name)
        for c in self.components:
            names.add(c.name)
        for a in self.archetypes:
            names.add(a.name)
        for s in self.systems:
            names.add(s.name)
        return names


def collect_ontology_files(entry: Path) -> list[Path]:
    if not entry.exists():
        raise LoadError(f"entry not found: {entry}")
    if entry.is_file():
        data = yaml.safe_load(entry.read_text(encoding="utf-8-sig"))
        if isinstance(data, list) and any(
            isinstance(item, dict) and "InstanceSet" in item for item in data
        ):
            return []
        return [entry]
    files = []
    for path in sorted(entry.rglob("*.yaml")):
        if any(m in path.name for m in _SKIP_MARKERS):
            continue
        data = yaml.safe_load(path.read_text(encoding="utf-8-sig"))
        if isinstance(data, list) and any(
            isinstance(item, dict) and "InstanceSet" in item for item in data
        ):
            continue
        files.append(path)
    return files


def _add_ontology(loaded: dict[str, Ontology], ont: Ontology) -> None:
    uri = ont.meta.uri
    if not uri:
        raise LoadError(f"{ont.filename}: Meta.Uri is empty")
    existing = loaded.get(uri)
    if existing is not None:
        same = existing.source_path and ont.source_path and existing.source_path == ont.source_path
        if not same:
            raise DuplicateUriError(
                f"duplicate Meta.Uri '{uri}' in {existing.filename} and {ont.filename}"
            )
        return
    loaded[uri] = ont


def _ontology_from_locator(catalog: Catalog, locator: Locator) -> Ontology:
    if locator.path is not None:
        return Ontology.from_yaml(locator.path)
    text = catalog.fetch_text(locator)
    name = locator.uri.rstrip("/").split("/")[-2] if locator.url else "remote.yaml"
    filename = f"{name}.yaml"
    return Ontology.from_text(text, filename)


@dataclass
class OntologySet:
    ontologies: list[Ontology]
    _by_name: dict[str, Ontology] = field(default_factory=dict, repr=False)
    _by_uri: dict[str, Ontology] = field(default_factory=dict, repr=False)

    def __post_init__(self) -> None:
        self._by_name = {}
        for ont in self.ontologies:
            existing = self._by_name.get(ont.name)
            if existing is not None:
                raise DuplicateNameError(
                    f"duplicate ontology name '{ont.name}' in "
                    f"{existing.filename} and {ont.filename}"
                )
            self._by_name[ont.name] = ont
        self._by_uri = {o.meta.uri: o for o in self.ontologies}

    @classmethod
    def from_ontologies(cls, raw: list[Ontology]) -> OntologySet:
        by_name: dict[str, Ontology] = {}
        for ont in raw:
            existing = by_name.get(ont.name)
            if existing is not None:
                raise DuplicateNameError(
                    f"duplicate ontology name '{ont.name}' in "
                    f"{existing.filename} and {ont.filename}"
                )
            by_name[ont.name] = ont
        visited: set[str] = set()
        order: list[str] = []

        def visit(name: str) -> None:
            if name in visited or name not in by_name:
                return
            visited.add(name)
            for dep in by_name[name].linked_names:
                visit(dep)
            order.append(name)

        for name in by_name:
            visit(name)
        return cls(ontologies=[by_name[n] for n in order])

    @classmethod
    def load_from_entries(
        cls,
        entries: list[Path],
        catalog: Catalog | None = None,
        instance_sets: Iterable[InstanceSet] = (),
    ) -> OntologySet:
        """Load the ontologies in the entries and, through the catalog, all they link to.

        Ontologies that only the given InstanceSets link are loaded too. If the catalog does not know such a
        URI, the semantic check of the InstanceSet reports it.
        """
        loaded: dict[str, Ontology] = {}
        for entry in entries:
            for path in collect_ontology_files(entry):
                ont = Ontology.from_yaml(path, spec_dir=entry if entry.is_dir() else entry.parent)
                _add_ontology(loaded, ont)

        if catalog is not None:
            pending = True
            while pending:
                pending = False
                for source in [*loaded.values(), *instance_sets]:
                    for lo in source.linked_ontologies:
                        if not lo.uri or lo.uri in loaded:
                            continue
                        try:
                            locator = catalog.resolve(lo.uri)
                        except UnresolvedUriError:
                            if isinstance(source, Ontology):
                                raise
                            continue
                        try:
                            dep = _ontology_from_locator(catalog, locator)
                        except OSError as exc:  # file or address not found, no connection
                            raise LoadError(
                                f"{source.filename}: LinkedOntology '{lo.name}' URI "
                                f"'{lo.uri}' cannot be read from {locator.path or locator.url}: {exc}"
                            ) from exc
                        if dep.meta.uri != lo.uri:
                            raise LoadError(
                                f"{source.filename}: LinkedOntology '{lo.name}' URI "
                                f"'{lo.uri}' resolved to '{dep.meta.uri}'"
                            )
                        _add_ontology(loaded, dep)
                        pending = True

        if not loaded:
            raise LoadError("no ontology YAML files found")
        return cls.from_ontologies(list(loaded.values()))

    def by_name(self, name: str) -> Ontology | None:
        return self._by_name.get(name)

    def by_uri(self, uri: str) -> Ontology | None:
        return self._by_uri.get(uri)

    def source_files(self) -> list[Path]:
        return [o.source_path for o in self.ontologies if o.source_path is not None]
