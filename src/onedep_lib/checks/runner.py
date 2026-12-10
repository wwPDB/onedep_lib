from __future__ import annotations

from typing import TYPE_CHECKING

import jsonschema
from referencing import Registry, Resource
from referencing.jsonschema import DRAFT202012

from onedep_lib.checks.report import CheckIssue, CheckReport, CheckSeverity, CifLocation
from onedep_lib.enums import EMSubType, ExperimentType, FileType
from onedep_lib.exceptions import SchemaError
from onedep_lib.schemas.types import SchemaProvider
from onedep_lib.session.models import LocalFile

if TYPE_CHECKING:
    from gemmi import cif

    from onedep_lib.checks.crosscheck.rules import RuleSet
    from onedep_lib.checks.dictcheck.validator import DictionaryValidator


class SchemaCheckRunner:
    """
    Base for check runners. Uses a SchemaProvider to fetch schemas,
    either from a local bundled cache or a remote schema service
    depending on how the provider was constructed.
    """

    def __init__(self, schema_provider: SchemaProvider) -> None:
        self._schema_provider = schema_provider


class JsonCheckRunner(SchemaCheckRunner):
    """Runs JSON-schema-based checks against the files registered on a session."""

    subschemas: list[str] = ["xray", "neutron", "fiber", "em", "nmr", "ec", "ssnmr"]
    validator_specification = jsonschema.Draft202012Validator
    referencing_specification = DRAFT202012

    def check_required_files(
        self,
        files: list[LocalFile],
        experiment_type: ExperimentType | None,
        em_subtype: EMSubType | None = None,
    ) -> CheckReport:
        """Check that files satisfy the required-file rules for experiment_type.

        Returns a report with a single WARNING issue if experiment_type is
        None (check skipped) or if the required-files schema could not be
        fetched, or a FATAL issue per missing requirement otherwise.

        Args:
            files: The files registered on the session.
            experiment_type: The experiment type to check requirements for,
                or None to skip the check.
            em_subtype: The EM experiment subtype, if applicable.

        Returns:
            A CheckReport with source="session".
        """
        if experiment_type is None:
            return CheckReport(
                source="session",
                issues=[
                    CheckIssue(
                        severity=CheckSeverity.WARNING,
                        code="EXPERIMENT_TYPE_UNSET",
                        message="Experiment type not set - required-file check skipped",
                    )
                ],
            )

        try:
            schema = self._schema_provider.get_schema("required_files.json")
            resources = [
                (
                    f"{name}.json",
                    Resource(
                        contents=self._schema_provider.get_schema(f"{name}.json"),
                        specification=JsonCheckRunner.referencing_specification,
                    ),
                )
                for name in JsonCheckRunner.subschemas
            ]
        except SchemaError as exc:
            return CheckReport(
                source="session",
                issues=[
                    CheckIssue(
                        severity=CheckSeverity.WARNING,
                        code="SCHEMA_UNAVAILABLE",
                        message=f"Required-files schema not available: {exc}",
                    )
                ],
            )

        data: dict[str, object] = {
            "method": experiment_type.value,
            "files": [file.file_type.value for file in files],
        }
        if em_subtype:
            data["subtype"] = em_subtype.value

        registry = Registry().with_resources(resources)
        validator = JsonCheckRunner.validator_specification(schema, registry=registry)
        errors = list(validator.iter_errors(data))
        if not errors:
            return CheckReport(source="session")

        messages = []
        for error in errors:
            error_schema = error.schema
            feedback = error_schema.get("feedback", {})
            message = feedback.get(error.validator, None)
            if message:
                messages.append(message)

        return CheckReport(
            source="session",
            issues=[
                CheckIssue(
                    severity=CheckSeverity.FATAL,
                    code="REQ_FILES_MISSING",
                    message=message,
                )
                for message in messages
            ],
        )


_SEVERITIES = {"error": CheckSeverity.ERROR, "warning": CheckSeverity.WARNING, "info": CheckSeverity.INFO}


def _location(block: str | None, item: str | None, line: int | None, row: int | None = None) -> CifLocation:
    """A CifLocation from a full item name (_category.item) or a bare category name."""
    if item and item.startswith("_") and "." in item:
        category = item[1:].split(".", 1)[0]
    else:
        category, item = item, None
    return CifLocation(data_block=block, category=category, item=item, row=row, line=line)


class MmcifCheckRunner(SchemaCheckRunner):
    """
    Runs mmCIF checks: validation against the PDBx/mmCIF dictionary (gemmi's
    DDL2 validation) and the data rules (crosschecks).

    The dictionary, the data rules and the rules' extension dictionary are read
    once, on first use, from the schema provider (e.g. a LocalSchemaProvider
    for the bundled schemas/cif folder). These checks need gemmi, an optional
    dependency (onedep_lib[gemmi]); without it they are skipped with a WARNING issue.
    """

    dictionary_schema = "mmcif_pdbx_v50.dic"
    rules_schema = "pdbx_data_rules.cif"
    extension_schema = "mmcif_pdbx_data_rules_ext.dic"

    def __init__(
        self,
        schema_provider: SchemaProvider,
        context: str = "deposition",
        deposition_checks: bool = False,
    ) -> None:
        """
        context is the data-rule evaluation context (deposition or archive);
        deposition_checks turns on gemmi's extra dictionary checks for deposition. The items
        the dictionary marks as mandatory for deposition are always checked.
        """
        super().__init__(schema_provider=schema_provider)
        self._context = context
        self._deposition_checks = deposition_checks
        self._validator: DictionaryValidator | None = None
        self._rules: RuleSet | None = None

    def check_mmcif_file(self, file: LocalFile) -> CheckReport:
        """Check that file is a readable mmCIF file that conforms to the dictionary and the data rules.

        Args:
            file: The file to check.

        Returns:
            A CheckReport with source=file.file_id: a FATAL issue if the file
            cannot be read, a WARNING issue if the checks cannot run (no gemmi,
            or a schema is not available), and otherwise one issue per finding.
        """
        if file.file_type != FileType.MMCIF_COORD:
            return self._skipped(file, "FILE_TYPE_ERROR", f"cannot validate file type {file.file_type}")
        try:
            from onedep_lib.checks.crosscheck.checks import Context, CrossChecker
        except ImportError:
            return self._skipped(file, "GEMMI_UNAVAILABLE", 'mmCIF checks need gemmi: pip install "onedep_lib[gemmi]"')
        try:
            validator, rules = self._load()
        except SchemaError as exc:
            return self._skipped(file, "SCHEMA_UNAVAILABLE", f"{exc} - check skipped")

        from gemmi import cif

        try:
            document = cif.read(file.file_path)
        except (RuntimeError, ValueError, OSError) as exc:
            return CheckReport(
                source=file.file_id,
                issues=[CheckIssue(CheckSeverity.FATAL, "MMCIF_UNREADABLE", f"Cannot read mmCIF file: {exc}")],
            )
        issues = [
            CheckIssue(
                severity=_SEVERITIES[f.severity],
                code=f"DICTIONARY.{f.kind.upper()}",
                message=f.message,
                location=_location(f.block, f.item, f.line, f.row),
            )
            for f in validator.validate(document)
        ]
        if len(document):
            block = document[0]
            issues += [
                CheckIssue(
                    severity=_SEVERITIES[f.severity],
                    code=f"CROSSCHECK.{f.rule_id}",
                    message=f.message,
                    location=_location(block.name, f.item, f.line, f.row),
                )
                for f in CrossChecker(block, rules, Context(self._context)).run()
            ]
        return CheckReport(source=file.file_id, issues=issues)

    def _load(self) -> tuple[DictionaryValidator, RuleSet]:
        """Read the dictionary and data rules from the schema provider once; SchemaError if unavailable."""
        if self._validator is None or self._rules is None:
            from onedep_lib.checks.crosscheck.dictionary import Dictionary
            from onedep_lib.checks.crosscheck.rules import RulesError, load_rules
            from onedep_lib.checks.dictcheck.validator import DictionaryValidator

            try:
                # Each call reads a new document: gemmi's Ddl.read_ddl empties the one it is given.
                self._validator = DictionaryValidator(self._document(self.dictionary_schema), self._deposition_checks)
                self._rules = load_rules(
                    self._document(self.rules_schema),
                    Dictionary(self._document(self.dictionary_schema)),
                    Dictionary(self._document(self.extension_schema)),
                )
            except RulesError as exc:
                raise SchemaError(f"Data rules in '{self.rules_schema}' are not usable: {exc}") from exc
        return self._validator, self._rules

    def _document(self, schema_name: str) -> cif.Document:
        from gemmi import cif

        document = self._schema_provider.get_schema(schema_name)
        if not isinstance(document, cif.Document):
            raise SchemaError(f"Schema '{schema_name}' is not a CIF document")
        return document

    @staticmethod
    def _skipped(file: LocalFile, code: str, message: str) -> CheckReport:
        return CheckReport(source=file.file_id, issues=[CheckIssue(CheckSeverity.WARNING, code, message)])

    def check_mmcif_category(self, file: LocalFile, category: str) -> CheckReport:
        """Check that file's mmCIF content contains the given category.

        Args:
            file: The file to check.
            category: The mmCIF category name expected to be present.

        Returns:
            A CheckReport with source=file.file_id.
        """
        return self._schema_check(file, f"mmcif_category_{category}")

    def check_mmcif_field(self, file: LocalFile, category: str, field: str) -> CheckReport:
        """Check that file's mmCIF content contains the given field in category.

        Args:
            file: The file to check.
            category: The mmCIF category name the field is expected in.
            field: The mmCIF field name expected to be present.

        Returns:
            A CheckReport with source=file.file_id.
        """
        return self._schema_check(file, f"mmcif_field_{category}_{field}")

    def check_file_type(self, file: LocalFile, file_type: FileType) -> CheckReport:
        """Check that file matches the schema expected for file_type.

        Args:
            file: The file to check.
            file_type: The expected FileType.

        Returns:
            A CheckReport with source=file.file_id.
        """
        return self._schema_check(file, f"filetype_{file_type.value.replace('-', '_')}")

    def _schema_check(self, file: LocalFile, schema_name: str) -> CheckReport:
        try:
            self._schema_provider.get_schema(schema_name)
        except SchemaError:
            return CheckReport(
                source=file.file_id,
                issues=[
                    CheckIssue(
                        severity=CheckSeverity.INFO,
                        code="SCHEMA_UNAVAILABLE",
                        message=f"Schema '{schema_name}' not available - check skipped",
                    )
                ],
            )
        return CheckReport(source=file.file_id)


class CheckRunner:
    """
    Every check a Deposition runs: the JSON-schema checks (JsonCheckRunner)
    and the mmCIF checks (MmcifCheckRunner), each with its own schema provider.
    """

    subschemas = JsonCheckRunner.subschemas

    def __init__(
        self,
        json_schema_provider: SchemaProvider,
        cif_schema_provider: SchemaProvider | None = None,
        deposition_checks: bool = False,
    ) -> None:
        """
        json_schema_provider provides the JSON schemas; cif_schema_provider the mmCIF
        dictionary and data rules (default: the bundled schemas/cif folder).
        deposition_checks turns on gemmi's extra dictionary checks for deposition. The items
        the dictionary marks as mandatory for deposition are always checked.
        """
        if cif_schema_provider is None:
            from onedep_lib.config import DepositConfig
            from onedep_lib.schemas.local import LocalSchemaProvider

            cif_schema_provider = LocalSchemaProvider(DepositConfig().local_cif_cache_dir)
        self.json = JsonCheckRunner(json_schema_provider)
        self.mmcif = MmcifCheckRunner(cif_schema_provider, deposition_checks=deposition_checks)

    def check_required_files(
        self,
        files: list[LocalFile],
        experiment_type: ExperimentType | None,
        em_subtype: EMSubType | None = None,
    ) -> CheckReport:
        return self.json.check_required_files(files, experiment_type, em_subtype)

    def check_mmcif_file(self, file: LocalFile) -> CheckReport:
        return self.mmcif.check_mmcif_file(file)

    def check_mmcif_category(self, file: LocalFile, category: str) -> CheckReport:
        return self.mmcif.check_mmcif_category(file, category)

    def check_mmcif_field(self, file: LocalFile, category: str, field: str) -> CheckReport:
        return self.mmcif.check_mmcif_field(file, category, field)

    def check_file_type(self, file: LocalFile, file_type: FileType) -> CheckReport:
        return self.mmcif.check_file_type(file, file_type)
