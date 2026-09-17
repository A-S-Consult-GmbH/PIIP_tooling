"""Adapter protocol for code generation. Implementations are additive."""
from __future__ import annotations

from pathlib import Path
from typing import Protocol

from piip.model import OntologySet


class Adapter(Protocol):
    name: str

    def generate(self, ont_set: OntologySet, out_dir: Path) -> None:
        ...


class PlaceholderAdapter:
    def __init__(self, name: str) -> None:
        self.name = name

    def generate(self, ont_set: OntologySet, out_dir: Path) -> None:
        out_dir.mkdir(parents=True, exist_ok=True)
        note = out_dir / "PLACEHOLDER.md"
        note.write_text(
            f"# {self.name}\n\nGenerator is a placeholder. "
            f"{len(ont_set.ontologies)} ontolog(y/ies) loaded.\n",
            encoding="utf-8",
        )


def get_adapter(name: str) -> Adapter:
    if name in ("cpp-std", "cpp_std"):
        return PlaceholderAdapter("cpp-std")
    raise KeyError(f"unknown adapter: {name}")
