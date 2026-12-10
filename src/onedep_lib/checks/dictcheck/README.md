# dictcheck

Validates mmCIF files against the PDBx/mmCIF dictionary
(`onedep_lib/schemas/cif/mmcif_pdbx_v50.dic`) with gemmi's DDL2 validation
(`gemmi.cif.Ddl`): item types and enumerations, ranges, mandatory items,
category keys and parent-child links. The data rules are checked separately,
by `onedep_lib.checks.crosscheck`; the combined command `mmcif-check`
(`python -m onedep_lib.checks`) runs both.

## Findings

gemmi reports problems only as text, so each message is parsed into a
`DictionaryFinding` with a `kind`, the item (or category) and line it
concerns, the data block, and a severity. The severity follows gemmi's own
verdict, i.e. whether the problem makes `Ddl.validate_cif()` fail:

| Kind | Severity | Example |
|---|---|---|
| `enumeration` | error | `'NOT A METHOD' is not one of the allowed values` |
| `type` | error | `expected number, got: abc` |
| `range` | error | `value out of expected range: 129.622` |
| `internal_use` | error | `_pdbx_database_status.date_coordinates is for pdb internal use` |
| `mandatory` | warning | `missing mandatory tag: _cell.entry_id` |
| `mandatory_value` | warning | `no value for mandatory tag: _citation.title (?)` |
| `category_key` | warning | `missing category key: _cell.entry_id` |
| `duplicate_key` | warning | `category atom_type has 1 duplicated key` |
| `parent` | warning | `1 missing parent(s) of _atom_site.label_asym_id in _struct_asym.id` |
| `unknown_tag` | warning | `unknown tag _unknown_cat.thing` |
| `other` | error | anything not recognised |

When gemmi gives a line but no item (e.g. for type errors), the item at that
line is used; when it names an item but no line, the item's line in the file
is used; for an item that is not in the file, the line of its category. The
full message (e.g. the list of allowed values) is in `detail`, and `row` is
the 1-based loop row of a `mandatory_value` finding in a loop.

## Notes

- `gemmi.cif.Ddl.read_ddl()` empties the document it is given, so a
  `DictionaryValidator` reads the dictionary once and is reused for any
  number of files.
- gemmi reports problems in the dictionary itself (e.g. a type regex it
  cannot parse) while reading it; they are in
  `DictionaryValidator.load_messages` (`--dictionary-warnings`). In v50,
  gemmi cannot parse the regex of the `sequence_dep` type, so with
  `--deposition-checks` it reports every wrapped polymer sequence as not
  matching it; those findings are dropped, since the value was not really
  checked.
- The items the dictionary marks as mandatory for deposition
  (`_pdbx_item.mandatory_code yes`; see `mandatory.py`) are always checked,
  unless `--skip-deposition-mandatory` is given:
  - gemmi only enforces `_item.mandatory_code`, so those items are made
    mandatory in the dictionary before gemmi reads it, and gemmi reports one
    that is missing from a category the file has (`mandatory`);
  - gemmi only checks that a mandatory tag is present, so each of their
    values that is `?`, `.` or blank is reported as `mandatory_value`.
  The same items may also be checked by a data rule (e.g. R134 for the EM
  defocus values), and are then reported by both checks.
- `--deposition-checks` turns on gemmi's own extra checks for PDB deposition
  (e.g. stricter enumerations such as `_em_imaging.microscope_model`).

## Command line

```bash
python -m onedep_lib.checks.dictcheck path/to/entry.cif
python -m onedep_lib.checks.dictcheck --deposition-checks --errors-only --json entry.cif
```

Exit status: `0` no errors (warnings allowed), `1` at least one error, `2` a
file or the dictionary could not be read.

## Use from Python

```python
from gemmi import cif
from onedep_lib.checks.dictcheck import DictionaryValidator

validator = DictionaryValidator()  # reads the packaged v50 dictionary once
for f in validator.validate(cif.read("entry.cif")):
    print(f.severity, f.kind, f.item, f.line, f.message)
```
