"""Contrôle des données personnelles d'une source, avant son chargement (consigne 13).

Deux familles de règles : sur le **nom des colonnes** et sur **toutes les valeurs**.

- `DIRECTE` : la donnée désigne une personne (nom, badge, e-mail…) ;
- `INDIRECTE` : identification possible par recoupement seulement (texte libre,
  référence vers une source nominative).

Politique : une donnée personnelle DIRECTE trouvée dans une colonne **non marquée**
`sensitive: true` bloque la validation. Une colonne marquée est attendue : elle
sera hachée avant toute écriture en base.

Les exemples du rapport sont **masqués** : le rapport ne doit pas devenir une copie
des données personnelles.
"""

import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from enum import Enum

from indusense.contract import Contract
from indusense.source import RawRow


class Severity(str, Enum):
    DIRECTE = "DIRECTE"
    INDIRECTE = "INDIRECTE"


@dataclass(frozen=True)
class Rule:
    code: str
    label: str
    pattern: re.Pattern[str]
    severity: Severity


def _rule(code: str, label: str, regex: str, severity: Severity, flags: int = 0) -> Rule:
    return Rule(code, label, re.compile(regex, flags), severity)


_I = re.IGNORECASE
_TOKEN = r"(?:^|_)(?:{})(?:$|_)"  # un segment d'un nom snake_case

COLUMN_RULES: tuple[Rule, ...] = (
    _rule("COL_NOM", "nom de personne",
          _TOKEN.format("nom|name|prenom|firstname|lastname|surname"), Severity.DIRECTE, _I),
    _rule("COL_SALARIE", "identifiant de salarié",
          _TOKEN.format("operator|operateur|technicien|technician|employee|salarie"
                        "|user|utilisateur|author|auteur|matricule|badge"), Severity.DIRECTE, _I),
    _rule("COL_CONTACT", "coordonnées",
          _TOKEN.format("e?mail|phone|tel|telephone|mobile|adresse|address"), Severity.DIRECTE, _I),
    _rule("COL_ETAT_CIVIL", "donnée d'état civil ou bancaire",
          _TOKEN.format("birth|naissance|nir|ssn|secu|iban"), Severity.DIRECTE, _I),
    _rule("COL_TEXTE_LIBRE", "texte libre (peut citer des personnes)",
          _TOKEN.format("comment|commentaire|note|notes|remarque|observation"), Severity.INDIRECTE, _I),
)

VALUE_RULES: tuple[Rule, ...] = (
    _rule("VAL_EMAIL", "adresse e-mail", r"[\w.+-]+@[\w-]+\.[\w.-]+", Severity.DIRECTE),
    _rule("VAL_TEL", "numéro de téléphone", r"(?:\+33\s?|\b0)[1-9](?:[\s.-]?\d{2}){4}\b", Severity.DIRECTE),
    _rule("VAL_NIR", "numéro de sécurité sociale", r"\b[12]\d{2}(?:0[1-9]|1[0-2])\d{8}\b", Severity.DIRECTE),
    _rule("VAL_IBAN", "IBAN", r"\bFR\d{2}\s?(?:\d{4}\s?){5}\d{3}\b", Severity.DIRECTE),
    _rule("VAL_BADGE", "badge opérateur", r"\bOP\d{3,}\b", Severity.DIRECTE),
    _rule("VAL_NOM", "forme 'Prénom Nom'",
          r"\b[A-ZÀ-Ý][a-zà-ÿ]+(?:-[A-ZÀ-Ý][a-zà-ÿ]+)? [A-ZÀ-Ý][a-zà-ÿ]{2,}\b", Severity.DIRECTE),
    _rule("VAL_REF_INCIDENT", "référence vers un incident (source nominative)", r"\bINC-\d+\b", Severity.INDIRECTE),
)


def mask(value: str) -> str:
    """'Lucas Bernard' -> 'L*** B***' : montre la forme sans divulguer la valeur."""
    return " ".join(f"{word[0]}***" if word else "" for word in value.split(" "))


@dataclass
class Finding:
    source_column: str
    target_column: str
    rule: str
    label: str
    severity: Severity
    on: str  # "colonne" ou "valeur"
    sensitive: bool
    count: int = 0
    examples: list[str] = field(default_factory=list)


@dataclass
class ScanReport:
    location: str
    rows_scanned: int
    findings: list[Finding]

    @property
    def blocking(self) -> list[Finding]:
        """Données personnelles directes dans une colonne non marquée `sensitive`."""
        return [f for f in self.findings if f.severity is Severity.DIRECTE and not f.sensitive]

    def asRows(self) -> list[dict]:
        return [
            {"colonne": f.source_column, "sur": f.on, "règle": f.rule, "constat": f.label,
             "gravité": f.severity.value, "sensitive": f.sensitive, "occurrences": f.count,
             "exemples (masqués)": ", ".join(f.examples)}
            for f in self.findings
        ]


class PersonalDataScanner:
    def __init__(self, column_rules: Iterable[Rule] = COLUMN_RULES,
                 value_rules: Iterable[Rule] = VALUE_RULES, max_examples: int = 3):
        self.column_rules = tuple(column_rules)
        self.value_rules = tuple(value_rules)
        self.max_examples = max_examples

    def scan(self, contract: Contract, rows: Iterable[RawRow]) -> ScanReport:
        """Inspecte le nom et toutes les valeurs des colonnes déclarées au contrat."""
        columns = {c["source_name"]: c for c in contract.columns}
        findings: dict[tuple[str, str], Finding] = {}

        def finding(source: str, rule: Rule, on: str) -> Finding:
            column = columns[source]
            return findings.setdefault((source, rule.code), Finding(
                source, column["target_name"], rule.code, rule.label, rule.severity, on,
                bool(column.get("sensitive", False))))

        for source in columns:
            for rule in self.column_rules:
                if rule.pattern.search(source):
                    finding(source, rule, "colonne")

        scanned = 0
        for row in rows:
            scanned += 1
            for source in columns:
                value = row.values.get(source)
                if not value:
                    continue
                for rule in self.value_rules:
                    match = rule.pattern.search(value)
                    if match is None:
                        continue
                    found = finding(source, rule, "valeur")
                    found.count += 1
                    example = mask(match.group(0))
                    if len(found.examples) < self.max_examples and example not in found.examples:
                        found.examples.append(example)
        for found in findings.values():
            if found.on == "colonne":
                found.count = scanned
        return ScanReport(contract.sourceSpec().location, scanned, list(findings.values()))
