"""
Deposition-mandatory items for gemmi's dictionary check.

The PDBx/mmCIF dictionary marks items required for PDB deposition with
_pdbx_item.mandatory_code yes, but gemmi only enforces _item.mandatory_code,
and only checks that a mandatory tag is present, not that it has a value.

- apply_pdbx_mandatory copies _pdbx_item.mandatory_code yes into
  _item.mandatory_code, so gemmi reports a deposition-mandatory item that is
  missing from a category the file has.
- unfilled_values finds the deposition-mandatory items that are present but
  have no value (?, . or blank).

gemmi's Python API cannot create save frames (there is no add_new_frame), and
definitions read from a second dictionary document with Ddl.read_ddl do not
change which items gemmi treats as mandatory. So the dictionary is changed in
place, before it is given to read_ddl.
"""

from __future__ import annotations

import sys
from collections.abc import Iterator
from pathlib import Path

from gemmi import cif

from onedep_lib.checks.crosscheck.dictionary import DEFAULT_DICTIONARY_PATH


def _deposition_mandatory_rows(dictionary: cif.Document) -> Iterator[cif.Table.Row]:
    """The _item rows (name, mandatory_code) of the items with _pdbx_item.mandatory_code yes."""
    for entry in dictionary.sole_block():
        frame = entry.frame
        if frame is None:
            continue
        # _pdbx_item.name is sometimes left out; the record is then for the frame's own item.
        mandatory = {
            (cif.as_string(row[1]) if row.has(1) else frame.name).lower()
            for row in frame.find("_pdbx_item.", ["mandatory_code", "?name"])
            if cif.as_string(row[0]).lower() == "yes"
        }
        if not mandatory:
            continue
        items = frame.find("_item.", ["name", "mandatory_code"])
        for row in items:
            # A frame that defines one item: the record is for that item, whatever _pdbx_item.name says
            # (in _em_helical_entity.axial_rise_per_subunit it names the neighbouring item by mistake).
            # A frame with an _item loop defines several items: only those named in _pdbx_item.name.
            if len(items) == 1 or cif.as_string(row[0]).lower() in mandatory:
                yield row


def deposition_mandatory_items(dictionary: cif.Document) -> list[str]:
    """The names of the items with _pdbx_item.mandatory_code yes."""
    return [cif.as_string(row[0]) for row in _deposition_mandatory_rows(dictionary)]


def apply_pdbx_mandatory(dictionary: cif.Document) -> list[str]:
    """
    Set _item.mandatory_code to yes for every item with _pdbx_item.mandatory_code yes.

    Changes dictionary in place and returns the names of the items changed.
    """
    changed = []
    for row in _deposition_mandatory_rows(dictionary):
        if cif.as_string(row[1]).lower() != "yes":
            row[1] = "yes"
            changed.append(cif.as_string(row[0]))
    return changed


def is_unfilled(value: str) -> bool:
    """True for ?, . and blank values, quoted or not (as PDBe's validator treats them)."""
    return all(c in ".? " for c in cif.as_string(value))


def unfilled_values(block: cif.Block, items: list[str]) -> list[tuple[str, int | None, str]]:
    """
    (item, 1-based loop row or None for a key-value item, value) for each value
    of one of the items that is ?, . or blank. Items not in the block are skipped
    (a missing mandatory item is reported by gemmi).
    """
    found = []
    for item in items:
        column = block.find_values(item)
        in_loop = column.get_loop() is not None
        found += [(item, i + 1 if in_loop else None, value) for i, value in enumerate(column) if is_unfilled(value)]
    return found


if __name__ == "__main__":
    # Usage: python -m onedep_lib.checks.dictcheck.mandatory FILE.cif [DICTIONARY.dic]
    target = Path(sys.argv[1]).expanduser()
    dictionary = cif.read(str(Path(sys.argv[2]).expanduser() if len(sys.argv) > 2 else DEFAULT_DICTIONARY_PATH))
    mandatory_items = deposition_mandatory_items(dictionary)
    print(f"{len(apply_pdbx_mandatory(dictionary))} items made mandatory")

    messages: list[str] = []
    ddl = cif.Ddl(logger=(messages.append, 5))  # level 5: validation messages only, not dictionary notes
    ddl.read_ddl(dictionary)  # read_ddl empties the document it is given
    document = cif.read(str(target))
    is_valid = ddl.validate_cif(document)

    print(f"Valid: {is_valid}")
    for message in messages:
        print(message)
    for item, row, value in unfilled_values(document.sole_block(), mandatory_items):
        print(f"no value for mandatory tag: {item} ({value})" + (f", row {row}" if row else ""))
