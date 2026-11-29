"""
Command line: python -m onedep_lib.checks.crosscheck FILE.cif [FILE.cif ...]

Exit status is 0 when no errors were found (warnings allowed), 1 when any
file has an error, and 2 when a file or the rule store cannot be read.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from onedep_lib.checks.crosscheck.checks import Context, validate
from onedep_lib.checks.crosscheck.dictionary import DEFAULT_DICTIONARY_PATH, DEFAULT_EXTENSION_PATH
from onedep_lib.checks.crosscheck.rules import DEFAULT_CONTEXT, DEFAULT_RULES_PATH, load_rules


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m onedep_lib.checks.crosscheck",
        description="Run the data rules in pdbx_data_rules.cif on mmCIF files (parsed with gemmi).",
    )
    parser.add_argument("files", nargs="+", type=Path, help="mmCIF files to check")
    parser.add_argument(
        "--rules",
        type=Path,
        default=DEFAULT_RULES_PATH,
        help="rule store (default: onedep_lib/schemas/cif/pdbx_data_rules.cif)",
    )
    parser.add_argument(
        "--dict",
        dest="dictionary",
        type=Path,
        default=DEFAULT_DICTIONARY_PATH,
        help="PDBx/mmCIF dictionary for item types and enumerations (default: the packaged mmcif_pdbx_v50.dic)",
    )
    parser.add_argument(
        "--extension",
        type=Path,
        default=DEFAULT_EXTENSION_PATH,
        help="dictionary defining the rule store (default: the packaged mmcif_pdbx_data_rules_ext.dic)",
    )
    parser.add_argument(
        "--rule-warnings",
        action="store_true",
        help="print rule-store warnings (e.g. items missing from the PDBx/mmCIF dictionary) to stderr",
    )
    parser.add_argument(
        "--context",
        default=DEFAULT_CONTEXT,
        metavar="NAME",
        help=f"evaluation context: run the rules enabled for it, at its severities (default: {DEFAULT_CONTEXT}; "
        "the extension dictionary defines deposition and archive)",
    )
    parser.add_argument(
        "--code",
        action="append",
        default=[],
        metavar="CODE",
        help="requested accession code type for experiment_code rules, e.g. PDB",
    )
    parser.add_argument(
        "--lenient", action="store_true", help="accept duplicate tags instead of rejecting the file (no .gz support)"
    )
    parser.add_argument("--json", action="store_true", help="print findings as JSON")
    parser.add_argument("--errors-only", action="store_true", help="omit warnings and info findings")
    args = parser.parse_args(argv)

    try:
        rules = load_rules(args.rules, args.dictionary, args.extension)
    except Exception as exc:  # noqa: BLE001 - report any rule-store failure and stop
        print(f"Cannot load rules from {args.rules}: {exc}", file=sys.stderr)
        return 2
    if args.rule_warnings:
        for warning in rules.warnings:
            print(f"warning: {warning}", file=sys.stderr)

    if args.context not in rules.context_names:
        print(f"Unknown context {args.context!r}; expected one of {', '.join(rules.context_names)}", file=sys.stderr)
        return 2
    if not rules.in_context(args.context):
        print(f"warning: no rules are enabled in the {args.context} context", file=sys.stderr)
    context = Context(args.context, {c.upper() for c in args.code})

    status = 0
    report = {}
    for path in args.files:
        try:
            findings = validate(
                path,
                context=context,
                rules=rules,
                lenient=args.lenient,
            )
        except Exception as exc:  # noqa: BLE001 - gemmi raises RuntimeError/ValueError on bad CIF
            print(f"{path}: cannot read: {exc}", file=sys.stderr)
            status = 2
            continue
        if args.errors_only:
            findings = [f for f in findings if f.severity == "error"]
        if any(f.severity == "error" for f in findings):
            status = max(status, 1)
        if args.json:
            report[str(path)] = [f.as_dict() for f in findings]
            continue
        print(f"{path}: {len(findings)} issue(s)")
        for f in findings:
            print(f)
        print()

    if args.json:
        print(json.dumps(report, indent=2))
    return status


if __name__ == "__main__":
    sys.exit(main())
