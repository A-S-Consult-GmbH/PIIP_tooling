"""Write piip.lock.yaml next to the chosen config."""
from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

import yaml

from piip.catalog import Catalog
from piip.model import OntologySet

LOCK_NAME = "piip.lock.yaml"


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def build_lock_documents(ont_set: OntologySet, catalog: Catalog) -> list[dict[str, Any]]:
    docs: list[dict[str, Any]] = []
    for ont in ont_set.ontologies:
        item: dict[str, Any] = {"uri": ont.meta.uri, "name": ont.name}
        if ont.source_path is not None:
            item["path"] = str(ont.source_path)
            item["sha256"] = _sha256_file(ont.source_path)
        else:
            try:
                loc = catalog.resolve(ont.meta.uri)
            except Exception:
                loc = None
            if loc and loc.url:
                item["locate"] = loc.url
        docs.append(item)
    return docs


def write_lock(config_dir: Path, documents: list[dict[str, Any]]) -> Path:
    path = config_dir / LOCK_NAME
    payload = {"schema": "piip-lock/1", "documents": documents}
    path.write_text(
        yaml.safe_dump(payload, sort_keys=False, allow_unicode=True),
        encoding="utf-8",
    )
    return path
