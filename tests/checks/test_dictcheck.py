import json

import pytest

pytest.importorskip("gemmi")

from gemmi import cif  # noqa: E402

from onedep_lib.checks.__main__ import main as mmcif_check  # noqa: E402
from onedep_lib.checks.crosscheck import DEFAULT_DICTIONARY_PATH  # noqa: E402
from onedep_lib.checks.dictcheck import DictionaryValidator  # noqa: E402
from onedep_lib.checks.dictcheck.__main__ import main as dictcheck  # noqa: E402

BAD = """data_test
_entry.id TEST
_exptl.entry_id TEST
_exptl.method 'NOT A METHOD'
_refine.entry_id TEST
_refine.pdbx_refine_id 'X-RAY DIFFRACTION'
_refine.ls_d_res_high abc
_cell.length_a 10
_unknown_cat.thing 1
loop_
_atom_type.symbol
C
C
"""

VALID = """data_test
_entry.id TEST
_exptl.entry_id TEST
_exptl.method 'X-RAY DIFFRACTION'
"""


@pytest.fixture(scope="module")
def validator():
    return DictionaryValidator()


def _write(tmp_path, text, name="entry.cif"):
    path = tmp_path / name
    path.write_text(text)
    return path


def test_findings_kinds_severities_and_locations(validator):
    findings = {f.kind: f for f in validator.validate(cif.read_string(BAD))}
    assert set(findings) == {"enumeration", "type", "unknown_tag", "mandatory", "category_key", "duplicate_key"}
    # Bad values make gemmi's validation fail: errors. Structural problems are warnings.
    assert {k for k, f in findings.items() if f.severity == "error"} == {"enumeration", "type"}

    enumeration = findings["enumeration"]
    assert (enumeration.item, enumeration.line, enumeration.block) == ("_exptl.method", 4, "test")
    assert enumeration.message == "'NOT A METHOD' is not one of the allowed values"
    assert "X-RAY DIFFRACTION" in enumeration.detail
    # gemmi names no item for a type error; it is found from the line.
    assert (findings["type"].item, findings["type"].line) == ("_refine.ls_d_res_high", 7)
    # An item named in the message, but without a line, is found in the file.
    assert (findings["unknown_tag"].item, findings["unknown_tag"].line) == ("_unknown_cat.thing", 9)
    assert (findings["duplicate_key"].item, findings["duplicate_key"].line) == ("atom_type", 10)
    assert findings["mandatory"].item == "_cell.entry_id"


def test_valid_file_has_no_findings(validator):
    assert validator.validate(cif.read_string(VALID)) == []


def test_validator_is_reusable(validator):
    # gemmi's Ddl.read_ddl empties the dictionary document; the validator keeps the Ddl.
    first = validator.validate(cif.read_string(BAD))
    assert validator.validate(cif.read_string(BAD)) == first


def test_types_gemmi_cannot_check_are_not_reported():
    validator = DictionaryValidator(deposition_checks=True)
    assert any("can't parse regex for 'sequence_dep'" in m for m in validator.load_messages)
    text = """data_test
_entry.id TEST
loop_
_entity_poly.entity_id
_entity_poly.type
_entity_poly.pdbx_seq_one_letter_code
1 polypeptide(L)
;MKTAYIAKQR
QISFVKSHFS
;
"""
    # gemmi itself reports every wrapped sequence as not matching the unparsable sequence_dep regex.
    raw: list[str] = []
    ddl = cif.Ddl(logger=(raw.append, 5))
    ddl.read_ddl(cif.read(str(DEFAULT_DICTIONARY_PATH)))
    ddl.use_deposition_checks = True
    ddl.validate_cif(cif.read_string(text))
    assert any("sequence_dep" in m for m in raw)
    assert not any("sequence_dep" in f.message for f in validator.validate(cif.read_string(text)))


def test_dictcheck_command(tmp_path, capsys):
    bad, good = _write(tmp_path, BAD, "bad.cif"), _write(tmp_path, VALID, "good.cif")
    assert dictcheck([str(good)]) == 0
    capsys.readouterr()
    assert dictcheck([str(bad), "--json", "--errors-only"]) == 1
    report = json.loads(capsys.readouterr().out)
    assert [f["rule_id"] for f in report[str(bad)]] == ["dictionary:enumeration", "dictionary:type"]


def test_mmcif_check_runs_both_checks(tmp_path, capsys):
    duplicate = _write(tmp_path, "data_test\n_entry.id TEST\nloop_\n_entity.id\n_entity.type\n1 polymer\n1 polymer\n")
    assert mmcif_check([str(duplicate), "--json"]) == 1
    ids = [f["rule_id"] for f in json.loads(capsys.readouterr().out)[str(duplicate)]]
    assert ids == ["dictionary:duplicate_key", "R018", "R018"]

    assert mmcif_check([str(duplicate), "--json", "--skip-crosschecks"]) == 0
    assert [f["rule_id"] for f in json.loads(capsys.readouterr().out)[str(duplicate)]] == ["dictionary:duplicate_key"]

    assert mmcif_check([str(duplicate), "--json", "--skip-dictionary"]) == 1
    assert [f["rule_id"] for f in json.loads(capsys.readouterr().out)[str(duplicate)]] == ["R018", "R018"]


def test_mmcif_check_unreadable_file(tmp_path, capsys):
    assert mmcif_check([str(tmp_path / "missing.cif")]) == 2
    assert "cannot read" in capsys.readouterr().err
