from __future__ import annotations

from typing import TYPE_CHECKING, Protocol, Union

from onedep_lib.exceptions import SchemaError

if TYPE_CHECKING:
    # gemmi is an optional dependency (onedep_lib[gemmi]); only mmCIF schemas need it.
    from gemmi import cif

JSON_EXTENSIONS = (".json",)
CIF_EXTENSIONS = (".cif", ".dic")


class SchemaProvider(Protocol):
    def get_schema(self, schema_name: str) -> Union[dict, cif.Document]: ...
    def get_json_schema(self, schema_name: str) -> dict: ...
    def get_cif_document(self, schema_name: str) -> cif.Document: ...


def schema_format(schema_name: str) -> str:
    """'json' or 'cif', from the schema file's extension; SchemaError for anything else."""
    if schema_name.endswith(JSON_EXTENSIONS):
        return "json"
    if schema_name.endswith(CIF_EXTENSIONS):
        return "cif"
    raise SchemaError(f"Schema '{schema_name}' has unrecognized file extension")


def read_cif(path: str, lenient: bool) -> cif.Document:
    """Read a CIF file with gemmi; lenient accepts duplicate tags (last value wins)."""
    try:
        from gemmi import cif
    except ImportError as exc:
        raise SchemaError('Reading CIF schemas needs gemmi: pip install "onedep_lib[gemmi]"') from exc
    return cif.read_file(path, check_level=0) if lenient else cif.read(path)
