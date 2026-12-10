"""
Command line: python -m onedep_lib.checks.dictcheck FILE.cif [FILE.cif ...]

Exit status is 0 when no errors were found (warnings allowed), 1 when any
file has an error, and 2 when a file or the dictionary cannot be read.

As in onedep_lib.checks.crosscheck, the pieces are reusable: add_arguments()
defines the options, load() reads the dictionary once, and check_document()
validates a parsed document.
"""

from __future__ import annotations

import argparse
import sys

from gemmi import cif

from onedep_lib.checks.cli import CommandError, add_shared_arguments, read_document, report
from onedep_lib.checks.dictcheck.validator import DictionaryFinding, DictionaryValidator


def add_arguments(parser: argparse.ArgumentParser, shared: bool = True) -> None:
    """The dictionary-check options; with shared=True also the files, --dict, --lenient and output options."""
    if shared:
        add_shared_arguments(parser)
    group = parser.add_argument_group("dictionary check")
    group.add_argument(
        "--deposition-checks",
        action="store_true",
        help="also run gemmi's checks for PDB deposition (e.g. stricter enumerations and ranges)",
    )
    group.add_argument(
        "--skip-deposition-mandatory",
        action="store_true",
        help="do not check the items the dictionary marks as mandatory for deposition (missing, or without a value)",
    )
    group.add_argument(
        "--dictionary-warnings",
        action="store_true",
        help="print problems gemmi found in the dictionary itself to stderr",
    )


def load(args: argparse.Namespace) -> DictionaryValidator:
    """Read the dictionary once; CommandError if it cannot be read."""
    try:
        validator = DictionaryValidator(args.dictionary, args.deposition_checks, not args.skip_deposition_mandatory)
    except Exception as exc:  # noqa: BLE001 - report any dictionary failure and stop
        raise CommandError(f"Cannot read the dictionary {args.dictionary}: {exc}") from exc
    if args.dictionary_warnings:
        for message in validator.load_messages:
            print(f"warning: {message}", file=sys.stderr)
    return validator


def check_document(doc: cif.Document, validator: DictionaryValidator) -> list[DictionaryFinding]:
    return validator.validate(doc)


def run(args: argparse.Namespace) -> int:
    try:
        validator = load(args)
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
        results[str(path)] = check_document(doc, validator)
    status = report(results, args.errors_only, args.json)
    return 2 if unreadable else status


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m onedep_lib.checks.dictcheck",
        description="Validate mmCIF files against the PDBx/mmCIF dictionary (gemmi's DDL2 validation).",
    )
    add_arguments(parser)
    return run(parser.parse_args(argv))


if __name__ == "__main__":
    sys.exit(main())
