"""Description d'une source : ce qu'on attend d'elle (`SourceSpec`) et ce qu'elle contient (`SourceSchema`)."""

from dataclasses import dataclass
from pathlib import Path

RawValue = str | None
"""Valeur telle que lue dans la source : texte, ou None pour un NULL SQL."""


@dataclass(frozen=True)
class SourceSpec:
    """Ce que le contrat déclare de la source."""

    path: Path
    format: str  # "CSV" | "SQL"
    encoding: str
    field_delimiter: str | None = None
    row_delimiter: str | None = None
    table: str | None = None

    @property
    def location(self) -> str:
        """Nom lisible dans les messages : `machine.sql:maintenance` ou `telemetry.csv`."""
        return f"{self.path.name}:{self.table}" if self.table else self.path.name


@dataclass(frozen=True)
class SourceSchema:
    """Ce que la source contient réellement."""

    location: str
    declared_columns: tuple[str, ...]
    """Colonnes connues de la source : en-tête CSV, ou `CREATE TABLE` du dump."""
    provided_columns: tuple[str, ...]
    """Colonnes réellement alimentées : en-tête CSV, ou colonnes de l'`INSERT` du dump."""
    row_count: int | None
    """Nombre de lignes s'il est connu sans lecture complète (dump SQL), sinon None."""


@dataclass(frozen=True)
class RawRow:
    """Un enregistrement de la source, valeurs brutes indexées par nom de colonne source."""

    row_number: int
    """Rang dans la source, à partir de 1 (en-tête exclu)."""
    values: dict[str, RawValue]


class SourceInspectionError(Exception):
    """La source ne peut pas être lue comme le contrat le déclare."""

    def __init__(self, location: str, message: str):
        super().__init__(f"{location}: {message}")
        self.location = location
        self.message = message
