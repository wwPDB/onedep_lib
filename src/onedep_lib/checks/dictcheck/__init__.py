"""
Dictionary validation of mmCIF files using gemmi.

Each file is validated against the PDBx/mmCIF dictionary
(onedep_lib/schemas/cif/mmcif_pdbx_v50.dic) with gemmi's DDL2 validation:
item types and enumerations, ranges, mandatory items, category keys and
parent-child links. The data rules are checked separately, by
onedep_lib.checks.crosscheck.
"""

from onedep_lib.checks.dictcheck.validator import DictionaryFinding, DictionaryValidator, validate

__all__ = ["DictionaryFinding", "DictionaryValidator", "validate"]
