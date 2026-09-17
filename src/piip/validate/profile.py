"""URI profile checks: public w3id vs closed http(s)."""
from __future__ import annotations

from piip.model import OntologySet

W3ID_PREFIX = "https://w3id.org/piip/"


def uri_profile(uri: str) -> str:
    if uri.startswith(W3ID_PREFIX):
        return "public"
    return "closed"


def run_profile_checks(ont_set: OntologySet) -> list[str]:
    errors: list[str] = []
    for ont in ont_set.ontologies:
        uri = ont.meta.uri
        if not (uri.startswith("http://") or uri.startswith("https://")):
            errors.append(f"{ont.filename}: Meta.Uri must be an http(s) URI")
            continue
        profile = uri_profile(uri)
        if profile == "public" and not uri.startswith(W3ID_PREFIX):
            errors.append(f"{ont.filename}: public URI must start with {W3ID_PREFIX}")
        if profile == "closed" and uri.startswith(W3ID_PREFIX):
            errors.append(f"{ont.filename}: closed URI must not use {W3ID_PREFIX}")
    return errors
