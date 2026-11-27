"""Chargement des contrats bronze (`config/bronze/*.yml`) et contrôle de leur forme.

Ce module ne vérifie que la conformité au JSON Schema. La confrontation du
contrat au fichier réel (colonnes présentes, réellement fournies…) est une
étape distincte, qui vient ensuite.
"""

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path

import yaml
from jsonschema import Draft202012Validator

from indusense.settings import CONFIG_DIR, PROJECT_ROOT, SCHEMA_PATH
from indusense.source import SourceSpec


@dataclass(frozen=True)
class ContractIssue:
    """Un problème localisé : fichier, chemin dans le document, message, règle enfreinte."""

    file: str
    location: str
    message: str
    rule: int = 1
    """Numéro de la règle (consigne 01, §3) ; 1 = conformité au JSON Schema."""

    def __str__(self) -> str:
        return f"[règle {self.rule}] {self.file}:{self.location}: {self.message}"


@dataclass(frozen=True)
class Contract:
    """Un contrat bronze valide."""

    file: str
    document: dict
    sha256: str = ""
    """SHA-256 des octets du fichier du contrat : identifie la recette d'un lot."""

    @property
    def table(self) -> str:
        return f"{self.document['target']['schema']}.{self.document['target']['table']}"

    @property
    def columns(self) -> list[dict]:
        return self.document["columns"]

    @property
    def sensitiveColumns(self) -> list[str]:
        """target_name des colonnes déclarées comme données personnelles."""
        return [c["target_name"] for c in self.columns if c.get("sensitive", False)]

    @property
    def maxCastErrorRatio(self) -> float:
        return float(self.document.get("max_cast_error_ratio", 0.0))

    @property
    def naturalKey(self) -> list[str]:
        return self.document["target"]["natural_key"]

    def sourceSpec(self, root: Path = PROJECT_ROOT) -> SourceSpec:
        """La source déclarée, chemin résolu depuis la racine du projet."""
        source = self.document["source"]
        return SourceSpec(
            path=Path(root) / source["path"],
            format=source["format"],
            encoding=source["encoding"],
            field_delimiter=source.get("field_delimiter"),
            row_delimiter=source.get("row_delimiter"),
            table=source.get("table"),
        )


class ContractRepository:
    """Lit les contrats d'un dossier et les confronte au JSON Schema.

    Toutes les erreurs sont rapportées, pas seulement la première.
    """

    def __init__(self, config_dir: str | Path = CONFIG_DIR, schema_path: str | Path = SCHEMA_PATH):
        self.config_dir = Path(config_dir)
        schema = json.loads(Path(schema_path).read_text(encoding="utf-8"))
        Draft202012Validator.check_schema(schema)
        self.validator = Draft202012Validator(schema)

    def loadAll(self) -> tuple[list[Contract], list[ContractIssue]]:
        """Charge tous les `*.yml` du dossier. Retourne (contrats valides, problèmes)."""
        contracts, issues = [], []
        for path in sorted(self.config_dir.glob("*.yml")):
            contract, found = self.load(path)
            issues.extend(found)
            if contract is not None:
                contracts.append(contract)
        return contracts, issues

    def load(self, path: str | Path) -> tuple[Contract | None, list[ContractIssue]]:
        """Charge un contrat. Retourne (contrat ou None, problèmes)."""
        path = Path(path)
        content = path.read_bytes()
        try:
            document = yaml.safe_load(content.decode("utf-8"))
        except yaml.YAMLError as error:
            mark = getattr(error, "problem_mark", None)
            where = f"ligne {mark.line + 1}, colonne {mark.column + 1}" if mark else "?"
            return None, [ContractIssue(path.name, where, f"YAML invalide: {error}")]

        issues = [
            ContractIssue(path.name, self._location(error.absolute_path), error.message)
            for error in sorted(self.validator.iter_errors(document), key=lambda e: list(map(str, e.absolute_path)))
        ]
        return (None if issues else Contract(path.name, document, hashlib.sha256(content).hexdigest())), issues

    @staticmethod
    def _location(parts) -> str:
        text = ""
        for part in parts:
            text += f"[{part}]" if isinstance(part, int) else (f".{part}" if text else str(part))
        return text or "(racine)"
