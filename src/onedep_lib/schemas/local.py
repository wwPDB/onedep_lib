from __future__ import annotations

import json
from pathlib import Path
from typing import TYPE_CHECKING, Union

from onedep_lib.exceptions import SchemaError
from onedep_lib.schemas.types import read_cif, schema_format

if TYPE_CHECKING:
    from gemmi import cif


class LocalSchemaProvider:
    def __init__(self, cache_dir: Path, lenient: bool = True) -> None:
        """
        cache_dir - folder holding the schema files
        lenient - for CIF files, lets gemmi accept duplicate tags
        """
        self._cache_dir = cache_dir
        self._lenient = lenient

    def get_schema(self, schema_name: str) -> Union[dict, cif.Document]:
        """schema_name includes the file extension: .json, or .cif / .dic."""
        if schema_format(schema_name) == "json":
            return self.get_json_schema(schema_name)
        return self.get_cif_document(schema_name)

    def get_json_schema(self, schema_name: str) -> dict:
        cache_path = self._cache_dir / schema_name
        if cache_path.exists():
            try:
                with cache_path.open() as f:
                    return json.load(f)
            except (ValueError, OSError) as exc:
                raise SchemaError(f"Schema '{schema_name}' is corrupted or unreadable: {exc}") from exc
        raise SchemaError(f"Schema '{schema_name}' not available")

    def get_cif_document(self, schema_name: str) -> cif.Document:
        """A newly parsed document on each call (gemmi's Ddl.read_ddl empties the one it is given)."""
        cache_path = self._cache_dir / schema_name
        if cache_path.exists():
            try:
                return read_cif(str(cache_path), self._lenient)
            except (ValueError, RuntimeError, OSError) as exc:
                raise SchemaError(f"Schema '{schema_name}' is corrupted or unreadable: {exc}") from exc
        raise SchemaError(f"Schema '{schema_name}' not available")
