"""
Top-down: the mmCIF checks reached through the dsp facade (deposit_init /
deposit_resume -> Deposition.add_file -> Deposition.check_mmcif_file), with
the default check runner and the bundled schemas.
"""

import pytest

pytest.importorskip("gemmi")

from onedep_lib import dsp  # noqa: E402
from onedep_lib.checks.report import CheckSeverity  # noqa: E402
from onedep_lib.config import DepositConfig  # noqa: E402
from onedep_lib.enums import Country, ExperimentType, FileType  # noqa: E402
from tests.unit.apis.deposit.test_stub_api_client import StubApiClient  # noqa: E402

DUPLICATE_ENTITY = """data_test
_entry.id TEST
loop_
_entity.id
_entity.type
1 polymer
1 polymer
"""

VALID = """data_test
_entry.id TEST
_exptl.entry_id TEST
_exptl.method 'X-RAY DIFFRACTION'
"""


def _deposit(tmp_path, config=None):
    return dsp.deposit_init(
        email="test@example.org",
        users=["0000-0000-0000-0000"],
        country=Country.USA,
        config=config or DepositConfig(),
        experiment_type=ExperimentType.XRAY,
        _base_dir=tmp_path / "sessions",
        _api_client=StubApiClient(),
    )


def _file(tmp_path, text, name="model.cif"):
    path = tmp_path / name
    path.write_text(text)
    return str(path)


def test_check_mmcif_file_through_deposition(tmp_path):
    with _deposit(tmp_path) as dep:
        file_id = dep.add_file(_file(tmp_path, DUPLICATE_ENTITY), FileType.MMCIF_COORD)
        report = dep.check_mmcif_file(file_id)
    assert report.source == file_id
    assert report.ok is False
    issues = {(i.code, i.severity, i.location.row) for i in report.issues}
    assert ("DICTIONARY.DUPLICATE_KEY", CheckSeverity.WARNING, None) in issues
    assert ("CROSSCHECK.R018", CheckSeverity.ERROR, 1) in issues
    assert ("CROSSCHECK.R018", CheckSeverity.ERROR, 2) in issues


def test_valid_file_passes(tmp_path):
    with _deposit(tmp_path) as dep:
        report = dep.check_mmcif_file(dep.add_file(_file(tmp_path, VALID), FileType.MMCIF_COORD))
    assert report.ok is True
    assert report.issues == []


def test_check_mmcif_file_after_resume(tmp_path):
    with _deposit(tmp_path) as dep:
        session_id = dep.session_id
        file_id = dep.add_file(_file(tmp_path, DUPLICATE_ENTITY), FileType.MMCIF_COORD)
    with dsp.deposit_resume(session_id, config=DepositConfig(), _base_dir=tmp_path / "sessions") as dep:
        report = dep.check_mmcif_file(file_id)
    assert any(i.code == "CROSSCHECK.R018" for i in report.issues)


def test_deposition_checks_from_config(tmp_path):
    # 'FEI TITAN KRIOS' is in the dictionary's enumeration of _em_imaging.microscope_model,
    # but not in the stricter list gemmi's deposition checks use.
    text = VALID + "_em_imaging.id 1\n_em_imaging.microscope_model 'FEI TITAN KRIOS'\n"
    for enabled in (False, True):
        with _deposit(tmp_path / str(enabled), DepositConfig(mmcif_deposition_checks=enabled)) as dep:
            report = dep.check_mmcif_file(dep.add_file(_file(tmp_path, text), FileType.MMCIF_COORD))
        microscope = [i for i in report.issues if i.location.item == "_em_imaging.microscope_model"]
        assert bool(microscope) is enabled


def test_items_mandatory_for_deposition_with_the_default_config(tmp_path):
    # mmcif_deposition_checks is off by default; the deposition-mandatory items are checked anyway.
    text = VALID + "_pdbx_database_status.entry_id TEST\n_pdbx_database_status.status_code PROC\n"
    text += "_citation.id primary\n_citation.title ?\n"
    with _deposit(tmp_path) as dep:
        report = dep.check_mmcif_file(dep.add_file(_file(tmp_path, text), FileType.MMCIF_COORD))
    issues = {(i.code, i.location.item) for i in report.issues}
    assert ("DICTIONARY.MANDATORY", "_pdbx_database_status.dep_release_code_coordinates") in issues
    assert ("DICTIONARY.MANDATORY_VALUE", "_citation.title") in issues
    # Warnings only: the report is still ok.
    assert report.ok is True
