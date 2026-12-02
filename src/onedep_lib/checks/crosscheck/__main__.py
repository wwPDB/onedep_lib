"""
Command line: python -m onedep_lib.checks.crosscheck FILE.cif [FILE.cif ...]

Exit status is 0 when no errors were found (warnings allowed), 1 when any
file has an error, and 2 when a file or the rule store cannot be read.

The pieces are reusable, so another command (e.g. onedep_lib.checks, which
also runs the dictionary check) can offer the same options and checks:
add_arguments() defines the options, load() reads the rule store once, and
check_document() runs the rules on a parsed document.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from gemmi import cif

from onedep_lib.checks.cli import CommandError, add_shared_arguments, read_document, report
from onedep_lib.checks.crosscheck.checks import Context, CrossChecker, Finding
from onedep_lib.checks.crosscheck.dictionary import DEFAULT_EXTENSION_PATH
from onedep_lib.checks.crosscheck.rules import DEFAULT_CONTEXT, DEFAULT_RULES_PATH, RuleSet, load_rules


def add_arguments(parser: argparse.ArgumentParser, shared: bool = True) -> None:
    """The crosscheck options; with shared=True also the files, --dict, --lenient and output options."""
    if shared:
        add_shared_arguments(parser)
    group = parser.add_argument_group("crosschecks")
    group.add_argument(
        "--rules",
        type=Path,
        default=DEFAULT_RULES_PATH,
        help="rule store (default: onedep_lib/schemas/cif/pdbx_data_rules.cif)",
    )
    group.add_argument(
        "--extension",
        type=Path,
        default=DEFAULT_EXTENSION_PATH,
        help="dictionary defining the rule store (default: the packaged mmcif_pdbx_data_rules_ext.dic)",
    )
    group.add_argument(
        "--rule-warnings",
        action="store_true",
        help="print rule-store warnings (e.g. items missing from the PDBx/mmCIF dictionary) to stderr",
    )
    group.add_argument(
        "--context",
        default=DEFAULT_CONTEXT,
        metavar="NAME",
        help=f"evaluation context: run the rules enabled for it, at its severities (default: {DEFAULT_CONTEXT}; "
        "the extension dictionary defines deposition and archive)",
    )
    group.add_argument(
        "--code",
        action="append",
        default=[],
        metavar="CODE",
        help="requested accession code type for experiment_code rules, e.g. PDB",
    )


def load(args: argparse.Namespace) -> tuple[RuleSet, Context]:
    """Read and check the rule store and the context; CommandError if either is unusable."""
    try:
        rules = load_rules(args.rules, args.dictionary, args.extension)
    except Exception as exc:  # noqa: BLE001 - report any rule-store failure and stop
        raise CommandError(f"Cannot load rules from {args.rules}: {exc}") from exc
    if args.rule_warnings:
        for warning in rules.warnings:
            print(f"warning: {warning}", file=sys.stderr)
    if args.context not in rules.context_names:
        raise CommandError(f"Unknown context {args.context!r}; expected one of {', '.join(rules.context_names)}")
    if not rules.in_context(args.context):
        print(f"warning: no rules are enabled in the {args.context} context", file=sys.stderr)
    return rules, Context(args.context, {c.upper() for c in args.code})


def check_document(doc: cif.Document, rules: RuleSet, context: Context) -> list[Finding]:
    """Run the rules on the first data block of a parsed document."""
    return CrossChecker(doc[0], rules, context).run()


def run(args: argparse.Namespace) -> int:
    try:
        rules, context = load(args)
    except CommandError as exc:
        print(exc, file=sys.stderr)
        return 2
    unreadable = False
    results: dict[str, list] = {}
    for path in args.files:
        try:
            doc = read_document(path, args.lenient)
        except Exception as exc:  # noqa: BLE001 - gemmi raises RuntimeError/ValueError on bad CIF
            print(f"{path}: cannot read: {exc}", file=sys.stderr)
            unreadable = True
            continue
        results[str(path)] = check_document(doc, rules, context)
    status = report(results, args.errors_only, args.json)
    return 2 if unreadable else status


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m onedep_lib.checks.crosscheck",
        description="Run the data rules in pdbx_data_rules.cif on mmCIF files (parsed with gemmi).",
    )
    add_arguments(parser)
    return run(parser.parse_args(argv))


if __name__ == "__main__":
    sys.exit(main())
