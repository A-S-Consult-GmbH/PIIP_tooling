"""Load and merge piip_config.yaml relative to the config file directory."""
from __future__ import annotations

import copy
from dataclasses import dataclass, field
from importlib.resources import files
from pathlib import Path
from typing import Any

import jsonschema
import yaml

CONFIG_NAME = "piip_config.yaml"


class ConfigError(ValueError):
    pass


def _read_yaml(path: Path) -> dict[str, Any]:
    text = path.read_text(encoding="utf-8-sig")
    data = yaml.safe_load(text)
    if data is None:
        return {}
    if not isinstance(data, dict):
        raise ConfigError(f"{path}: expected a mapping")
    return data


def _load_packaged(name: str) -> dict[str, Any]:
    raw = files("piip.data").joinpath(name).read_text(encoding="utf-8")
    data = yaml.safe_load(raw) if name.endswith((".yaml", ".yml")) else None
    if name.endswith(".json"):
        import json

        return json.loads(raw)
    if not isinstance(data, dict):
        raise ConfigError(f"packaged {name} is not a mapping")
    return data


def _merge_catalog(base: dict[str, Any], overlay: dict[str, Any]) -> dict[str, Any]:
    merged = copy.deepcopy(base) if base else {}
    over = overlay or {}
    merged["prefixes"] = list(over.get("prefixes") or []) + list(merged.get("prefixes") or [])
    merged["maps"] = list(over.get("maps") or []) + list(merged.get("maps") or [])
    return merged


def merge_specs(*specs: dict[str, Any]) -> dict[str, Any]:
    """Left-to-right overlay. Later specs win for scalars; catalog lists prepend."""
    out: dict[str, Any] = {}
    for spec in specs:
        if not spec:
            continue
        if "schema" in spec:
            out["schema"] = spec["schema"]
        if "entry" in spec:
            out["entry"] = list(spec["entry"])
        if "outputs" in spec:
            out["outputs"] = copy.deepcopy(spec["outputs"])
        if "requires" in spec:
            req = dict(out.get("requires") or {})
            req.update(spec["requires"] or {})
            out["requires"] = req
        if "catalog" in spec:
            out["catalog"] = _merge_catalog(out.get("catalog") or {}, spec.get("catalog") or {})
    return out


def find_config(start: Path | None = None) -> Path | None:
    cur = (start or Path.cwd()).resolve()
    if cur.is_file():
        cur = cur.parent
    for folder in [cur, *cur.parents]:
        candidate = folder / CONFIG_NAME
        if candidate.is_file():
            return candidate
    return None


def load_config_schema() -> dict[str, Any]:
    return _load_packaged("config.schema.json")


def validate_project_spec(spec: dict[str, Any], path: Path) -> None:
    schema = load_config_schema()
    validator = jsonschema.Draft202012Validator(schema)
    errors = sorted(validator.iter_errors(spec), key=lambda e: list(e.path))
    if errors:
        err = errors[0]
        loc = ".".join(str(p) for p in err.absolute_path) or "(root)"
        raise ConfigError(f"{path}: {loc}: {err.message}")


@dataclass
class PiipConfig:
    path: Path
    directory: Path
    spec: dict[str, Any] = field(default_factory=dict)

    @property
    def entries(self) -> list[Path]:
        result: list[Path] = []
        for item in self.spec.get("entry") or []:
            result.append((self.directory / item).resolve())
        return result

    def docs_out(self) -> Path | None:
        docs = (self.spec.get("outputs") or {}).get("docs")
        if not docs:
            return None
        return (self.directory / docs).resolve()

    def codegen(self) -> list[tuple[str, Path]]:
        items = (self.spec.get("outputs") or {}).get("codegen") or []
        return [(i["adapter"], (self.directory / i["out"]).resolve()) for i in items]


def load_default_spec() -> dict[str, Any]:
    return _load_packaged("default_catalog.yaml")


def load_config(config_path: Path | None = None, cwd: Path | None = None) -> PiipConfig:
    cwd = (cwd or Path.cwd()).resolve()
    if config_path is None:
        found = find_config(cwd)
        if found is None:
            raise ConfigError(
                f"no {CONFIG_NAME} found from {cwd}; pass --config"
            )
        config_path = found
    else:
        config_path = config_path if config_path.is_absolute() else (cwd / config_path)
        config_path = config_path.resolve()
        if not config_path.is_file():
            raise ConfigError(f"config not found: {config_path}")

    directory = config_path.parent
    project = _read_yaml(config_path)
    validate_project_spec(project, config_path)
    spec = merge_specs(load_default_spec(), project)
    return PiipConfig(path=config_path, directory=directory, spec=spec)
