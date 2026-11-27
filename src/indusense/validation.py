"""Validation des contrats bronze, **avant** toute écriture en base (consigne 01, §3).

Le validateur renvoie la liste complète des problèmes, chacun localisé (fichier du
contrat + chemin de la clé fautive). Il ne lève pas d'exception : une erreur de
source est une valeur, pas une trace.

| Règle | Vérification |
| ----- | ------------ |
| 1     | Conformité au JSON Schema (faite par `ContractRepository`) |
| 2     | Unicité des `target_name` (colonnes + dérivées) |
| 3     | `operate_on_columns` référence une colonne déclarée |
| 4     | Pas de collision avec les miroirs `<target>_raw` ni les colonnes techniques |
| 5     | `natural_key` référence des colonnes déclarées |
| 6     | Compatibilité `type` ↔ `silver_type` |
| 7     | `source_name` existe dans le fichier (avec suggestion) |
| 8     | `source_name` est réellement fourni par les données (`INSERT`) |
| 9     | La table SQL contient des lignes |
| 10    | Deux contrats n'écrivent pas la même table |
| 11    | RGPD : aucune donnée personnelle directe hors des colonnes `sensitive` |
"""

import difflib
from dataclasses import dataclass, field
from pathlib import Path

from indusense.column_types import silverTypeIsCompatible
from indusense.contract import Contract, ContractIssue, ContractRepository
from indusense.personal_data import PersonalDataScanner, ScanReport
from indusense.settings import PROJECT_ROOT
from indusense.source import SourceInspectionError
from indusense.source_probe import SourceInspector

TECHNICAL_COLUMNS = frozenset({
    "_batch_id", "_source_file", "_source_hash", "_row_number",
    "_ingested_at", "_cast_errors", "_row_checksum",
})


@dataclass
class ValidationResult:
    issues: list[ContractIssue] = field(default_factory=list)
    contracts: list[Contract] = field(default_factory=list)
    """Contrats sans aucun problème : les seuls utilisables."""
    scans: dict[str, ScanReport] = field(default_factory=dict)
    """Rapport du contrôle RGPD, par fichier de contrat."""

    @property
    def ok(self) -> bool:
        return not self.issues


class ContractValidator:
    def __init__(self, repository: ContractRepository | None = None, inspector: SourceInspector | None = None,
                 scanner: PersonalDataScanner | None = None, root: str | Path = PROJECT_ROOT):
        self.repository = repository or ContractRepository()
        self.inspector = inspector or SourceInspector()
        self.scanner = scanner or PersonalDataScanner()
        self.root = Path(root)

    def validate(self, check_sources: bool = True) -> ValidationResult:
        """Règles 1 à 6 et 10 sur les contrats ; puis 7 à 9 et 11 sur les sources si `check_sources`."""
        contracts, issues = self.repository.loadAll()
        result = ValidationResult(list(issues))
        for contract in contracts:
            result.issues.extend(self.checkStructure(contract))
        result.issues.extend(self.checkTargets(contracts))

        blocked = {issue.file for issue in result.issues}
        candidates = [c for c in contracts if c.file not in blocked]
        if check_sources:
            for contract in candidates:
                found = self.checkSource(contract)
                if not found:
                    report = self.scanner.scan(contract, self.inspector.readRows(contract.sourceSpec(self.root)))
                    result.scans[contract.file] = report
                    found = self.checkPersonalData(contract, report)
                result.issues.extend(found)
            blocked = {issue.file for issue in result.issues}
        result.contracts = [c for c in candidates if c.file not in blocked]
        return result

    # -- règles sur un contrat seul -------------------------------------------

    def checkStructure(self, contract: Contract) -> list[ContractIssue]:
        name = contract.file
        columns = contract.columns
        derived = contract.document.get("derived_columns", [])
        issues: list[ContractIssue] = []

        # règle 2 : unicité des target_name
        seen: dict[str, str] = {}
        for kind, entries in (("columns", columns), ("derived_columns", derived)):
            for index, entry in enumerate(entries):
                where = f"{kind}[{index}].target_name"
                target = entry["target_name"]
                if target in seen:
                    issues.append(ContractIssue(name, where, f"target_name '{target}' en double (déjà utilisé en {seen[target]})", 2))
                else:
                    seen[target] = where
        declared = {c["target_name"] for c in columns}

        # règle 3 : les dérivées opèrent sur des colonnes déclarées
        for index, entry in enumerate(derived):
            for position, operand in enumerate(entry["operate_on_columns"]):
                if operand not in declared:
                    issues.append(ContractIssue(
                        name, f"derived_columns[{index}].operate_on_columns[{position}]",
                        f"'{operand}' n'est pas un target_name déclaré dans columns", 3))

        # règle 4 : collisions de noms physiques
        for index, column in enumerate(columns):
            mirror = f"{column['target_name']}_raw"
            if mirror in seen:
                issues.append(ContractIssue(
                    name, f"columns[{index}].target_name", f"la colonne physique '{mirror}' entre en collision avec {seen[mirror]}", 4))
        for target, where in seen.items():
            if target in TECHNICAL_COLUMNS or f"{target}_raw" in TECHNICAL_COLUMNS:
                issues.append(ContractIssue(name, where, f"'{target}' entre en collision avec une colonne technique", 4))

        # règle 5 : la clé métier référence des colonnes déclarées
        for index, key in enumerate(contract.naturalKey):
            if key not in declared:
                issues.append(ContractIssue(name, f"target.natural_key[{index}]", f"'{key}' n'est pas un target_name déclaré", 5))

        # règle 6 : compatibilité type <-> silver_type
        for index, column in enumerate(columns):
            if not silverTypeIsCompatible(column["type"], column["silver_type"]):
                issues.append(ContractIssue(
                    name, f"columns[{index}].silver_type",
                    f"'{column['silver_type']}' n'est pas compatible avec le type '{column['type']}'", 6))
        return issues

    # -- règle entre contrats --------------------------------------------------

    @staticmethod
    def checkTargets(contracts: list[Contract]) -> list[ContractIssue]:
        """Règle 10 : une table cible n'est produite que par un contrat."""
        owners: dict[str, Contract] = {}
        issues = []
        for contract in contracts:
            owner = owners.setdefault(contract.table, contract)
            if owner is not contract:
                issues.append(ContractIssue(contract.file, "target.table", f"{contract.table} est déjà produite par {owner.file}", 10))
        return issues

    # -- règles confrontant le contrat au fichier réel -------------------------

    def checkSource(self, contract: Contract) -> list[ContractIssue]:
        name = contract.file
        spec = contract.sourceSpec(self.root)
        try:
            schema = self.inspector.inspect(spec)
        except SourceInspectionError as error:
            return [ContractIssue(name, "source", error.message, 7)]
        issues = []
        provided = set(schema.provided_columns)
        known = provided | set(schema.declared_columns)
        for index, column in enumerate(contract.columns):
            where = f"columns[{index}].source_name"
            source = column["source_name"]
            if source not in known:
                suggestion = difflib.get_close_matches(source, sorted(known), n=1)
                hint = f". Vouliez-vous dire '{suggestion[0]}' ?" if suggestion else ""
                issues.append(ContractIssue(name, where, f"colonne '{source}' absente de {schema.location}{hint}", 7))
            elif source not in provided:
                issues.append(ContractIssue(
                    name, where, f"'{source}' existe au CREATE TABLE de {schema.location} mais aucune ligne ne la fournit", 8))
        if spec.format == "SQL" and not schema.row_count:
            issues.append(ContractIssue(name, "source.table", f"{schema.location} ne contient aucune ligne à ingérer", 9))
        return issues

    @staticmethod
    def checkPersonalData(contract: Contract, report: ScanReport) -> list[ContractIssue]:
        """Règle 11 : une donnée personnelle directe doit être dans une colonne `sensitive`."""
        index = {c["source_name"]: i for i, c in enumerate(contract.columns)}
        return [
            ContractIssue(
                contract.file, f"columns[{index[f.source_column]}]",
                f"donnée personnelle ({f.label}, détectée sur la {f.on}) dans une colonne non marquée sensitive", 11)
            for f in report.blocking
        ]
