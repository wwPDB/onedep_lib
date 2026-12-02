import json
from pathlib import Path

import pytest

from onedep_lib.exceptions import SchemaError
from onedep_lib.schemas.local import LocalSchemaProvider

SAMPLE_SCHEMA = {"$schema": "https://json-schema.org/draft/2020-12/schema", "type": "object"}
SAMPLE_CIF = "data_rules\n_pdbx_data_rule.id R001\n"


def test_reads_schema_from_cache(tmp_path: Path):
    (tmp_path / "required_files.json").write_text(json.dumps(SAMPLE_SCHEMA))
    assert LocalSchemaProvider(tmp_path).get_schema("required_files.json") == SAMPLE_SCHEMA


def test_missing_schema_raises_schema_error(tmp_path: Path):
    with pytest.raises(SchemaError):
        LocalSchemaProvider(tmp_path).get_schema("absent.json")


def test_schema_name_needs_a_known_extension(tmp_path: Path):
    (tmp_path / "required_files.json").write_text(json.dumps(SAMPLE_SCHEMA))
    with pytest.raises(SchemaError, match="unrecognized file extension"):
        LocalSchemaProvider(tmp_path).get_schema("required_files")


def test_corrupted_schema_raises_schema_error(tmp_path: Path):
    # A corrupted cache file must surface as SchemaError (the provider contract),
    # not a raw json.JSONDecodeError - matching RemoteSchemaProvider.
    (tmp_path / "required_files.json").write_text("{ not valid json")
    with pytest.raises(SchemaError):
        LocalSchemaProvider(tmp_path).get_schema("required_files.json")


def test_reads_cif_document(tmp_path: Path):
    pytest.importorskip("gemmi")
    (tmp_path / "rules.cif").write_text(SAMPLE_CIF)
    provider = LocalSchemaProvider(tmp_path)
    document = provider.get_schema("rules.cif")
    assert document.sole_block().find_value("_pdbx_data_rule.id") == "R001"
    # Each call parses the file again, so callers may consume the document.
    assert provider.get_cif_document("rules.cif") is not document


def test_corrupted_cif_raises_schema_error(tmp_path: Path):
    pytest.importorskip("gemmi")
    (tmp_path / "broken.dic").write_text("data_x\nloop_\n_a.b\n_a.c\n1\n")
    with pytest.raises(SchemaError, match="corrupted or unreadable"):
        LocalSchemaProvider(tmp_path).get_schema("broken.dic")
