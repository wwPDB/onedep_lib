"""
Validate mmCIF files against the PDBx/mmCIF dictionary with gemmi's DDL2
validation (gemmi.cif.Ddl).

gemmi reports problems only as text through a logger, e.g.

    entry.cif:7 [1ABC] _refine.ls_d_res_high: 'abc' does not match the float regex
    [1ABC] missing mandatory tag: _cell.entry_id

so each message is parsed into a DictionaryFinding: its kind, the item or
category it names (or, from the line number, the item at that line), and a
severity. The severity follows gemmi's own verdict: kinds that make
Ddl.validate_cif() fail (bad values: enumeration, type, range, and items for
PDB internal use) are errors; kinds it only reports (missing mandatory items
and category keys, duplicate keys, missing parents, unknown tags) are
warnings.

The items the dictionary marks as mandatory for PDB deposition
(_pdbx_item.mandatory_code yes) are also checked, unless deposition_mandatory
is False (see mandatory.py): gemmi reports them when missing (kind mandatory),
and each of their values that is ?, . or blank is reported as kind
mandatory_value, a warning. This is separate from deposition_checks, gemmi's
own stricter checks for deposition, which are off by default.

Notes:
- Ddl.read_ddl() empties the document it is given, so a DictionaryValidator
  reads the dictionary once and is then reused for any number of files.
- Problems in the dictionary itself (e.g. a type regex gemmi cannot parse)
  are kept in DictionaryValidator.load_messages. A value failing a type
  whose regex could not be parsed is not reported, since gemmi could not
  really check it.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import cast

from gemmi import cif

from onedep_lib.checks.crosscheck.dictionary import DEFAULT_DICTIONARY_PATH
from onedep_lib.checks.dictcheck.mandatory import apply_pdbx_mandatory, deposition_mandatory_items, unfilled_values

# Logger thresholds: validation problems are logged at level 5 or below,
# notes about the dictionary and about category contexts at level 6.
_VALIDATION_LEVEL = 5
_LOAD_LEVEL = 6

# (kind, text that identifies it), checked in order.
_KINDS = (
    ("enumeration", "is not one of the allowed values"),
    ("type", "does not match the"),
    ("type", "expected number"),
    ("range", "value out of expected range"),
    ("internal_use", "is for pdb internal use"),
    ("unknown_tag", "unknown tag "),
    ("mandatory", "missing mandatory tag"),
    ("category_key", "missing category key"),
    ("duplicate_key", "duplicated key"),
    ("parent", "missing parent"),
    ("parent", "parent tag of"),
    ("parent", "\n  parent of"),
)
# Kinds that make Ddl.validate_cif() return False; the others are only reported.
ERROR_KINDS = {"enumeration", "type", "range", "internal_use", "other"}

_MESSAGE = re.compile(
    r"^(?:(?P<source>.+?):(?P<line>\d+) )?\[(?P<block>[^\]]*)\] (?:(?P<tag>_[^\s:]+): )?(?P<text>.*)$", re.DOTALL
)
_TAG = re.compile(r"_[\w\[\]%-]+\.[\w\[\]%-]+")
_CATEGORY = re.compile(r"category (\S+) ")
_TYPE_FAILURE = re.compile(r" does not match the (\S+) regex")
_UNPARSABLE_TYPE = re.compile(r"can't parse regex for '([^']+)'")


@dataclass
class DictionaryFinding:
    severity: str  # "error" or "warning"
    kind: str  # e.g. enumeration, type, range, mandatory, mandatory_value, unknown_tag, parent; "other" if unknown
    message: str  # first line of gemmi's message, with long values shortened
    item: str | None = None  # full item name, or a category name, when known
    line: int | None = None
    block: str | None = None
    detail: str | None = None  # the rest of gemmi's message (e.g. the allowed values)
    row: int | None = None  # 1-based loop row, for a finding about one value in a loop

    @property
    def rule_id(self) -> str:
        return f"dictionary:{self.kind}"

    def as_dict(self) -> dict:
        return {**asdict(self), "rule_id": self.rule_id}

    def __str__(self) -> str:
        where = f"line {self.line}" if self.line else "line ?"
        if self.row:
            where += f", row {self.row}"
        return f"{self.severity.upper()}: {self.item or self.block or '?'} ({where}) [{self.rule_id}]\n  {self.message}"


def _shorten(value: str, limit: int = 40) -> str:
    value = " ".join(value.split())
    return value if len(value) <= limit else value[: limit - 3] + "..."


@dataclass
class _BlockIndex:
    """Where each item of a data block is: (line, item or loop category) by line, and line by item or category."""

    positions: list[tuple[int, str]]
    lines: dict[str, int]

    @classmethod
    def of(cls, block: cif.Block) -> _BlockIndex:
        positions, lines = [], {}
        for entry in block:
            if entry.pair is not None:
                tag = cast("tuple[str, str]", entry.pair)[0]
                positions.append((entry.line_number, tag))
                lines[tag.lower()] = entry.line_number
                lines.setdefault(tag[1:].split(".", 1)[0].lower(), entry.line_number)
            elif entry.loop is not None and entry.loop.tags:
                category = entry.loop.tags[0][1:].split(".", 1)[0]
                positions.append((entry.line_number, category))
                lines.update((tag.lower(), entry.line_number) for tag in entry.loop.tags)
                lines.setdefault(category.lower(), entry.line_number)
        return cls(sorted(positions), lines)

    def item_at(self, line: int) -> str | None:
        """The item (or, inside a loop, the category) whose value is at the line."""
        found = None
        for start, name in self.positions:
            if start > line:
                break
            found = name
        return found


class DictionaryValidator:
    """gemmi's DDL2 validation against one dictionary, read once and reused for many documents."""

    def __init__(
        self,
        dictionary: Path | cif.Document | None = None,
        deposition_checks: bool = False,
        deposition_mandatory: bool = True,
    ):
        """
        dictionary is the dictionary file (default: the packaged mmcif_pdbx_v50.dic)
        or a document already parsed by gemmi, which reading empties.
        deposition_checks turns on gemmi's extra checks for PDB deposition.
        deposition_mandatory checks the items mandatory for deposition (missing, or without a value).
        """
        document = (
            dictionary if isinstance(dictionary, cif.Document) else cif.read(str(dictionary or DEFAULT_DICTIONARY_PATH))
        )
        # Before read_ddl, which empties the document.
        self._mandatory_items: list[str] = []
        if deposition_mandatory:
            self._mandatory_items = deposition_mandatory_items(document)
            apply_pdbx_mandatory(document)
        self.load_messages: list[str] = []
        self._messages: list[str] = []
        self._ddl = cif.Ddl(logger=(self.load_messages.append, _LOAD_LEVEL))
        self._ddl.read_ddl(document)
        self._ddl.set_logger((self._messages.append, _VALIDATION_LEVEL))
        self._ddl.use_deposition_checks = deposition_checks
        # Types whose regex gemmi could not parse: values of these types are not really checked.
        unparsable = (_UNPARSABLE_TYPE.search(message) for message in self.load_messages)
        self._unchecked_types = {m.group(1) for m in unparsable if m}

    def validate(self, document: cif.Document) -> list[DictionaryFinding]:
        """Findings for every data block of the document."""
        self._messages.clear()
        self._ddl.validate_cif(document)
        indexes = {block.name: _BlockIndex.of(block) for block in document}
        findings = []
        for raw in self._messages:
            finding = self._finding(raw, indexes)
            if finding is not None:
                findings.append(finding)
        for block in document:
            for item, row, value in unfilled_values(block, self._mandatory_items):
                findings.append(
                    DictionaryFinding(
                        "warning",
                        "mandatory_value",
                        f"no value for mandatory tag: {item} ({value})",
                        item,
                        indexes[block.name].lines.get(item.lower()),
                        block.name,
                        row=row,
                    )
                )
        return findings

    def _finding(self, raw: str, indexes: dict[str, _BlockIndex]) -> DictionaryFinding | None:
        m = _MESSAGE.match(raw)
        if m is None:
            return DictionaryFinding("error", "other", _shorten(raw, 200))
        text = m.group("text")
        kind = next((k for k, needle in _KINDS if needle in text), "other")
        type_failure = _TYPE_FAILURE.search(text)
        if type_failure and type_failure.group(1) in self._unchecked_types:
            return None  # gemmi could not parse this type's regex, so the value was not really checked
        if type_failure:
            value, rest = text.rsplit(" does not match the ", 1)
            message, detail = f"{_shorten(value)} does not match the {rest}", ""
        else:
            first, _, detail = text.partition("\n")
            message = _shorten(first.rstrip(":"), 200)
        line = int(m.group("line")) if m.group("line") else None
        block = m.group("block")
        item = m.group("tag")
        if item is None:
            tag, category = _TAG.search(text), _CATEGORY.search(text)
            item = tag.group(0) if tag else category.group(1) if category else None
        index = indexes.get(block)
        if index is not None:
            if item is None and line is not None:
                item = index.item_at(line)
            elif item is not None and line is None:
                # An item that is not in the file (e.g. a missing mandatory tag): the line of its category.
                line = index.lines.get(item.lower()) or index.lines.get(item[1:].split(".", 1)[0].lower())
        severity = "error" if kind in ERROR_KINDS else "warning"
        return DictionaryFinding(severity, kind, message, item, line, block, detail.strip() or None)


def validate(
    path: Path,
    dictionary: Path | cif.Document | None = None,
    deposition_checks: bool = False,
    lenient: bool = False,
    deposition_mandatory: bool = True,
) -> list[DictionaryFinding]:
    """Validate an mmCIF file against the dictionary (the packaged v50 by default)."""
    document = cif.read_file(str(path), check_level=0) if lenient else cif.read(str(path))
    return DictionaryValidator(dictionary, deposition_checks, deposition_mandatory).validate(document)
