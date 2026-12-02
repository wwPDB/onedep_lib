from __future__ import annotations

import json
from pathlib import Path
from typing import TYPE_CHECKING, Union

import requests

from onedep_lib.exceptions import SchemaError
from onedep_lib.schemas.types import read_cif, schema_format

if TYPE_CHECKING:
    from gemmi import cif


class RemoteSchemaProvider:
    def __init__(self, base_url: str, cache_dir: Path, lenient: bool = True) -> None:
        """
        base_url - where schema files are served, as {base_url}/{schema_name}
        cache_dir - local folder the fetched files are cached in
        lenient - for CIF files, lets gemmi accept duplicate tags
        """
        self._base_url = base_url.rstrip("/")
        self._cache_dir = cache_dir
        self._lenient = lenient
        self._cache_dir.mkdir(parents=True, exist_ok=True)

    def get_schema(self, schema_name: str) -> Union[dict, cif.Document]:
        """schema_name includes the file extension: .json, or .cif / .dic."""
        if schema_format(schema_name) == "json":
            return self.get_json_schema(schema_name)
        return self.get_cif_document(schema_name)

    def get_json_schema(self, schema_name: str) -> dict:
        cache_path = self._cache_dir / schema_name
        if not cache_path.exists():
            text = self._fetch(schema_name)
            try:
                schema = json.loads(text)
            except ValueError as exc:
                raise SchemaError(f"Invalid JSON in schema '{schema_name}' from {self._url(schema_name)}") from exc
            cache_path.write_text(json.dumps(schema))
            return schema
        try:
            with cache_path.open() as f:
                return json.load(f)
        except (ValueError, OSError) as exc:
            raise SchemaError(f"Schema '{schema_name}' is corrupted or unreadable: {exc}") from exc

    def get_cif_document(self, schema_name: str) -> cif.Document:
        """A newly parsed document on each call (gemmi's Ddl.read_ddl empties the one it is given)."""
        cache_path = self._cache_dir / schema_name
        if not cache_path.exists():
            cache_path.write_text(self._fetch(schema_name))
        try:
            return read_cif(str(cache_path), self._lenient)
        except (ValueError, RuntimeError, OSError) as exc:
            raise SchemaError(f"Schema '{schema_name}' is corrupted or unreadable: {exc}") from exc

    def _url(self, schema_name: str) -> str:
        return f"{self._base_url}/{schema_name}"

    def _fetch(self, schema_name: str) -> str:
        url = self._url(schema_name)
        try:
            response = requests.get(url, timeout=10)
            response.raise_for_status()
        except requests.RequestException as exc:
            raise SchemaError(f"Failed to fetch schema '{schema_name}' from {url}: {exc}") from exc
        return response.text
