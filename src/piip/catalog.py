"""URI locators: maps, prefixes, default w3id rewrite."""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable
from urllib.request import Request, urlopen

_VERSION_MAJOR = re.compile(r"^\d+$")
_VERSION_SNAP = re.compile(r"^\d+\.\d+\.\d+$")

Fetcher = Callable[[str], str]


@dataclass
class Locator:
    uri: str
    path: Path | None = None
    url: str | None = None


class UnresolvedUriError(LookupError):
    pass


def split_iri_tail(rest: str) -> tuple[str, str, bool]:
    """Return (path, version, is_snapshot) from the part after a catalog prefix."""
    rest = rest.strip("/")
    if not rest:
        return "", "", False
    parts = rest.split("/")
    last = parts[-1]
    if _VERSION_SNAP.fullmatch(last):
        return "/".join(parts[:-1]), last, True
    if _VERSION_MAJOR.fullmatch(last):
        return "/".join(parts[:-1]), last, False
    return rest, "", False


def default_http_fetch(url: str) -> str:
    req = Request(url, headers={"User-Agent": "piip/0.1"})
    with urlopen(req, timeout=30) as resp:
        raw = resp.read()
    if raw.startswith(b"\xef\xbb\xbf"):
        raw = raw[3:]
    return raw.decode("utf-8")


class Catalog:
    def __init__(
        self,
        spec: dict[str, Any],
        config_dir: Path,
        fetcher: Fetcher | None = None,
    ) -> None:
        catalog = spec.get("catalog") or {}
        self.maps: list[dict[str, Any]] = list(catalog.get("maps") or [])
        self.prefixes: list[dict[str, Any]] = list(catalog.get("prefixes") or [])
        self.config_dir = config_dir
        self.fetcher = fetcher or default_http_fetch

    def resolve(self, uri: str) -> Locator:
        for item in self.maps:
            if item.get("uri") == uri:
                return self._from_item(uri, item, path_part="", version="", snapshot=False)
        for item in self.prefixes:
            prefix = item.get("prefix") or ""
            if prefix and uri.startswith(prefix):
                path_part, version, snapshot = split_iri_tail(uri[len(prefix) :])
                if not path_part:
                    continue
                return self._from_item(uri, item, path_part, version, snapshot)
        raise UnresolvedUriError(uri)

    def _from_item(
        self,
        uri: str,
        item: dict[str, Any],
        path_part: str,
        version: str,
        snapshot: bool,
    ) -> Locator:
        mapping = {
            "path": path_part,
            "version": version,
            "major": version.split(".")[0] if version else "",
            "ref": "",
        }
        if snapshot:
            mapping["ref"] = (item.get("ref_snapshot") or "v{version}").format(**mapping)
        else:
            mapping["ref"] = item.get("ref_major") or "main"
        if item.get("path"):
            rel = item["path"].format(**mapping)
            return Locator(uri=uri, path=(self.config_dir / rel).resolve())
        if item.get("locate"):
            url = item["locate"].format(**mapping)
            return Locator(uri=uri, url=url)
        raise UnresolvedUriError(uri)

    def fetch_text(self, locator: Locator) -> str:
        if locator.path is not None:
            data = locator.path.read_bytes()
            if data.startswith(b"\xef\xbb\xbf"):
                data = data[3:]
            return data.decode("utf-8")
        if locator.url:
            return self.fetcher(locator.url)
        raise UnresolvedUriError(locator.uri)
