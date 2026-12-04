"""
Pieces shared by the mmCIF check commands (crosscheck, dictcheck and the
combined onedep_lib.checks): the input-file and output options, reading an
mmCIF file with gemmi, and printing findings with an exit status.

Findings printed here need .severity ("error", "warning" or "info"),
.as_dict() and a str() for the text report.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from gemmi import cif

from onedep_lib.checks.crosscheck.dictionary import DEFAULT_DICTIONARY_PATH


class CommandError(Exception):
    """A problem that stops a command before any file is checked (exit status 2)."""


def add_shared_arguments(parser: argparse.ArgumentParser) -> None:
    """Options for any mmCIF check command: input files, dictionary, reading and output."""
    parser.add_argument("files", nargs="+", type=Path, help="mmCIF files to check")
    parser.add_argument(
        "--dict",
        dest="dictionary",
        type=Path,
        default=DEFAULT_DICTIONARY_PATH,
        help="PDBx/mmCIF dictionary (default: the packaged mmcif_pdbx_v50.dic)",
    )
    parser.add_argument(
        "--lenient", action="store_true", help="accept duplicate tags instead of rejecting the file (no .gz support)"
    )
    parser.add_argument("--json", action="store_true", help="print findings as JSON")
    parser.add_argument("--errors-only", action="store_true", help="omit warnings and info findings")


def read_document(path: Path, lenient: bool) -> cif.Document:
    """Read an mmCIF file with gemmi; lenient accepts duplicate tags (the last value wins)."""
    return cif.read_file(str(path), check_level=0) if lenient else cif.read(str(path))


def report(results: dict[str, list], errors_only: bool, as_json: bool) -> int:
    """
    Print findings per file, as text or JSON, and return the exit status:
    1 if any file has an error, else 0.
    """
    status = 0
    shown: dict[str, list] = {}
    for path, findings in results.items():
        shown[path] = [f for f in findings if f.severity == "error"] if errors_only else list(findings)
        if any(f.severity == "error" for f in findings):
            status = 1
        if not as_json:
            print(f"{path}: {len(shown[path])} issue(s)")
            for f in shown[path]:
                print(f)
            print()
    if as_json:
        print(json.dumps({path: [f.as_dict() for f in findings] for path, findings in shown.items()}, indent=2))
    return status
