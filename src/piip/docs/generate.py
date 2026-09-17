"""Write generated ontology markdown to an output directory."""
from __future__ import annotations

from pathlib import Path

from piip.docs.markdown_gen import (
    ONTOLOGIES_DOC_DIR,
    generate_ontologies_lookup,
    generate_ontology_markdown,
)
from piip.model import OntologySet


def write_docs(ont_set: OntologySet, out_dir: Path) -> list[Path]:
    out_dir = out_dir.resolve()
    ont_dir = out_dir / ONTOLOGIES_DOC_DIR
    ont_dir.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    for ont in ont_set.ontologies:
        path = ont_dir / f"_{Path(ont.filename).stem}.md"
        path.write_text(generate_ontology_markdown(ont, ont_set), encoding="utf-8")
        written.append(path)
    lookup = out_dir / "_generated_ontologies.md"
    lookup.write_text(generate_ontologies_lookup(ont_set), encoding="utf-8")
    written.append(lookup)
    return written
