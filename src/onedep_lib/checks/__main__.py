"""
Command line: python -m onedep_lib.checks FILE.cif [FILE.cif ...]
(installed as the mmcif-check command).

Runs both mmCIF checks on each file: validation against the PDBx/mmCIF
dictionary (onedep_lib.checks.dictcheck) and the data rules
(onedep_lib.checks.crosscheck). Each file is read once. --skip-dictionary or
--skip-crosschecks runs only one of them; each also has its own command
(python -m onedep_lib.checks.dictcheck / .crosscheck).

Exit status is 0 when no errors were found (warnings allowed), 1 when any
file has an error, and 2 when a file, the dictionary or the rule store cannot
be read.
"""

from __future__ import annotations

import argparse
import sys


def build_parser() -> argparse.ArgumentParser:
    from onedep_lib.checks import cli
    from onedep_lib.checks.crosscheck import __main__ as crosscheck
    from onedep_lib.checks.dictcheck import __main__ as dictcheck

    parser = argparse.ArgumentParser(
        prog="mmcif-check",
        description="Check mmCIF files against the PDBx/mmCIF dictionary and the data rules (parsed with gemmi).",
    )
    cli.add_shared_arguments(parser)
    parser.add_argument("--skip-dictionary", action="store_true", help="do not run the dictionary check")
    parser.add_argument("--skip-crosschecks", action="store_true", help="do not run the data-rule checks")
    dictcheck.add_arguments(parser, shared=False)
    crosscheck.add_arguments(parser, shared=False)
    return parser


def run(args: argparse.Namespace) -> int:
    from onedep_lib.checks import cli
    from onedep_lib.checks.crosscheck import __main__ as crosscheck
    from onedep_lib.checks.dictcheck import __main__ as dictcheck

    try:
        validator = None if args.skip_dictionary else dictcheck.load(args)
        crosschecks = None if args.skip_crosschecks else crosscheck.load(args)
    except cli.CommandError as exc:
        print(exc, file=sys.stderr)
        return 2
    unreadable = False
    results: dict[str, list] = {}
    for path in args.files:
        try:
            doc = cli.read_document(path, args.lenient)
        except Exception as exc:  # noqa: BLE001 - gemmi raises RuntimeError/ValueError on bad CIF
            print(f"{path}: cannot read: {exc}", file=sys.stderr)
            unreadable = True
            continue
        findings: list = []
        if validator is not None:
            findings += dictcheck.check_document(doc, validator)
        if crosschecks is not None:
            findings += crosscheck.check_document(doc, *crosschecks)
        results[str(path)] = findings
    status = cli.report(results, args.errors_only, args.json)
    return 2 if unreadable else status


def main(argv: list[str] | None = None) -> int:
    try:
        import gemmi  # noqa: F401 - the mmCIF checks need it
    except ImportError:
        print('mmcif-check needs gemmi: pip install "onedep_lib[gemmi]"', file=sys.stderr)
        return 2
    return run(build_parser().parse_args(argv))


if __name__ == "__main__":
    sys.exit(main())
