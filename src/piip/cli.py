"""CLI entry: piip validate | docs | generate | config | lock."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import yaml

from piip.catalog import Catalog, UnresolvedUriError
from piip.codegen.protocol import get_adapter
from piip.config import (
    CONFIG_NAME,
    ConfigError,
    PiipConfig,
    load_config,
)
from piip.docs.generate import write_docs
from piip.lock import build_lock_documents, write_lock
from piip.instances import InstanceSet, collect_instance_files, load_instance_sets, run_instance_checks
from piip.model import (
    DuplicateNameError,
    DuplicateUriError,
    LoadError,
    OntologySet,
)
from piip.translation import check_translation
from piip.validate.l1_yamllint import check_bom, run_yamllint
from piip.validate.l2_schema import get_ontology_schema, run_json_schema
from piip.validate.l3_semantic import run_semantic_checks
from piip.validate.l3_systems import run_system_checks
from piip.validate.profile import run_profile_checks


def _config_from_args(args: argparse.Namespace) -> PiipConfig:
    path = Path(args.config) if getattr(args, "config", None) else None
    return load_config(path)


def _catalog(cfg: PiipConfig) -> Catalog:
    return Catalog(cfg.spec, cfg.directory)


def _entries(cfg: PiipConfig, extra: list[str] | None, cwd: Path) -> list[Path]:
    paths = list(cfg.entries)
    for item in extra or []:
        p = Path(item)
        paths.append(p if p.is_absolute() else (cwd / p).resolve())
    if not paths:
        raise ConfigError("no entry in config and no paths on the command line")
    return paths


def _load_set(
    cfg: PiipConfig, extra: list[str] | None, cwd: Path, instance_sets: list[InstanceSet] | None = None
) -> tuple[OntologySet, Catalog]:
    catalog = _catalog(cfg)
    ont_set = OntologySet.load_from_entries(_entries(cfg, extra, cwd), catalog, instance_sets or [])
    return ont_set, catalog


def cmd_validate(args: argparse.Namespace) -> int:
    cfg = _config_from_args(args)
    entries = _entries(cfg, getattr(args, "entries", None), Path.cwd())
    instance_sets = load_instance_sets(entries)
    ont_set, _catalog_obj = _load_set(cfg, getattr(args, "entries", None), Path.cwd(), instance_sets)
    instance_files = [path for entry in entries for path in collect_instance_files(entry)]
    files = ont_set.source_files() + instance_files
    if not files:
        print("No local ontology or InstanceSet files to validate.")
        return 1

    total = 0
    level = args.level
    if level in (1, 2) and (args.assemble or args.information_need is not None):
        raise ConfigError("--assemble and --information-need require L3 validation")
    run_l1 = level in (0, 1)
    run_l2 = level in (0, 2)
    run_l3 = level in (0, 3)

    if run_l1:
        print(f"=== L1: yamllint ({len(files)} files) ===")
        l1 = run_yamllint(files) + check_bom(files)
        print(f"  L1 {'FAILED' if l1 else 'passed'}: {l1} error file(s)\n" if l1 else f"  L1 passed: all {len(files)} files OK\n")
        total += l1

    if run_l2:
        print(f"=== L2: JSON Schema ({len(files)} files) ===")
        l2 = run_json_schema(files, get_ontology_schema())
        print(f"  L2 FAILED: {l2} file(s) with schema errors\n" if l2 else f"  L2 passed: all {len(files)} files OK\n")
        total += l2

    if run_l3:
        print("=== L3: Semantic checks ===")
        errors = (
            run_semantic_checks(ont_set)
            + run_system_checks(ont_set)
            + run_profile_checks(ont_set)
            + run_instance_checks(instance_sets, ont_set, assemble=args.assemble, information_need=args.information_need)
        )
        if not errors:
            translation = check_translation(instance_sets, ont_set, assemble=args.assemble)
            errors = translation.errors
            for warning in translation.warnings:
                print(f"  warning: {warning}")
            if translation.labels and not args.assemble:
                print("  note: use --assemble to check the labels and dictionaries over all files of the project")
        for e in errors:
            print(f"  {e}")
        print(
            f"  L3 FAILED: {len(errors)} semantic error(s)\n"
            if errors
            else "  L3 passed: all ontology and InstanceSet documents OK\n"
        )
        total += len(errors)

    if total:
        print(f"VALIDATION FAILED: {total} error(s)")
        return 1
    print("ALL CHECKS PASSED")
    return 0


def cmd_docs(args: argparse.Namespace) -> int:
    cfg = _config_from_args(args)
    ont_set, _c = _load_set(cfg, None, Path.cwd())
    if args.out_dir:
        out = Path(args.out_dir)
        out = out if out.is_absolute() else (Path.cwd() / out)
    else:
        out = cfg.docs_out()
    if out is None:
        raise ConfigError("no outputs.docs in config and no --out-dir")
    written = write_docs(ont_set, out)
    for path in written:
        print(f"  Generated {path}")
    return 0


def cmd_generate(args: argparse.Namespace) -> int:
    cfg = _config_from_args(args)
    ont_set, _c = _load_set(cfg, None, Path.cwd())
    targets = cfg.codegen()
    if args.adapter:
        if args.out_dir:
            out = Path(args.out_dir)
            out = out if out.is_absolute() else (Path.cwd() / out)
            targets = [(args.adapter, out)]
        else:
            targets = [(a, p) for a, p in targets if a == args.adapter]
            if not targets:
                raise ConfigError(f"adapter '{args.adapter}' not in config outputs.codegen")
    if not targets:
        raise ConfigError("no codegen targets in config and no --adapter/--out-dir")
    for name, out in targets:
        get_adapter(name).generate(ont_set, out)
        print(f"  generate {name} -> {out}")
    return 0


def cmd_config_show(args: argparse.Namespace) -> int:
    cfg = _config_from_args(args)
    print(yaml.safe_dump(cfg.spec, sort_keys=False, allow_unicode=True), end="")
    return 0


def cmd_config_init(args: argparse.Namespace) -> int:
    cwd = Path.cwd()
    path = cwd / CONFIG_NAME
    if path.exists() and not args.force:
        print(f"{path} already exists", file=sys.stderr)
        return 1
    path.write_text(
        "schema: piip-config/1\nentry:\n  - spec/\noutputs:\n  docs: gen/doc\n",
        encoding="utf-8",
    )
    print(f"wrote {path}")
    return 0


def cmd_config_resolve(args: argparse.Namespace) -> int:
    cfg = _config_from_args(args)
    loc = _catalog(cfg).resolve(args.uri)
    if loc.path is not None:
        print(str(loc.path))
    elif loc.url:
        print(loc.url)
    else:
        print(loc.uri)
    return 0


def cmd_lock(args: argparse.Namespace) -> int:
    cfg = _config_from_args(args)
    ont_set, catalog = _load_set(cfg, None, Path.cwd(), load_instance_sets(_entries(cfg, None, Path.cwd())))
    path = write_lock(cfg.directory, build_lock_documents(ont_set, catalog))
    print(f"wrote {path}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="piip", description="PIIP ontology tools")
    sub = parser.add_subparsers(dest="command", required=True)

    def add_config(p: argparse.ArgumentParser) -> None:
        p.add_argument("--config", help="path to piip_config.yaml")

    p_val = sub.add_parser("validate", help="L1-L3 validation")
    add_config(p_val)
    p_val.add_argument("entries", nargs="*", help="extra entry files or dirs (relative to cwd)")
    p_val.add_argument("--level", type=int, choices=[1, 2, 3], default=0)
    p_val.add_argument("--assemble", action="store_true", help="L3: all input InstanceSets are one delivery: combine them by UUID, check labels and dictionaries")
    p_val.add_argument("--information-need", metavar="ONTOLOGY", help="L3: check delivery requirements of this ontology")
    p_val.set_defaults(func=cmd_validate)

    p_docs = sub.add_parser("docs", help="generate markdown documentation")
    add_config(p_docs)
    p_docs.add_argument("--out-dir")
    p_docs.set_defaults(func=cmd_docs)

    p_gen = sub.add_parser("generate", help="run a code-generation adapter")
    add_config(p_gen)
    p_gen.add_argument("--adapter")
    p_gen.add_argument("--out-dir")
    p_gen.set_defaults(func=cmd_generate)

    p_cfg = sub.add_parser("config", help="show, init, or resolve config")
    cfg_sub = p_cfg.add_subparsers(dest="config_command", required=True)
    p_show = cfg_sub.add_parser("show")
    add_config(p_show)
    p_show.set_defaults(func=cmd_config_show)
    p_init = cfg_sub.add_parser("init")
    p_init.add_argument("--force", action="store_true")
    p_init.set_defaults(func=cmd_config_init)
    p_res = cfg_sub.add_parser("resolve")
    add_config(p_res)
    p_res.add_argument("uri")
    p_res.set_defaults(func=cmd_config_resolve)

    p_lock = sub.add_parser("lock", help="write piip.lock.yaml next to the config")
    add_config(p_lock)
    p_lock.set_defaults(func=cmd_lock)
    return parser


def main(argv: list[str] | None = None) -> None:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        code = args.func(args)
    except (ConfigError, LoadError, DuplicateNameError, DuplicateUriError, UnresolvedUriError, KeyError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        raise SystemExit(2) from exc
    raise SystemExit(code)
