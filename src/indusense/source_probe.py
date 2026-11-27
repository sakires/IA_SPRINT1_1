"""Sondes de source : décrivent un fichier réel, sans jamais l'exécuter ni le modifier.

- CSV : seul l'en-tête est lu pour l'inspection ; les lignes sont lues en flux.
- Dump SQL : analyse complète avec `sqlglot`, sans expression régulière. Le
  `CREATE TABLE` donne les colonnes déclarées, l'`INSERT` les colonnes
  réellement fournies et les valeurs. Le dump n'est jamais exécuté.
"""

import csv
from collections.abc import Iterator
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

import sqlglot
from sqlglot import exp
from sqlglot.errors import ParseError

from indusense.hashing import sha256File
from indusense.source import RawRow, RawValue, SourceInspectionError, SourceSchema, SourceSpec

_BOM = "﻿"


class CsvSourceProbe:
    def inspect(self, spec: SourceSpec) -> SourceSchema:
        header = self._header(spec)
        self._checkRowDelimiter(spec)
        return SourceSchema(spec.location, header, header, row_count=None)

    def readRows(self, spec: SourceSpec) -> Iterator[RawRow]:
        header = self._header(spec)
        try:
            with spec.path.open(encoding=spec.encoding, errors="strict", newline="") as handle:
                reader = csv.reader(handle, delimiter=spec.field_delimiter or ",")
                next(reader)  # en-tête
                for number, fields in enumerate(reader, start=1):
                    if len(fields) != len(header):
                        raise SourceInspectionError(
                            spec.location, f"enregistrement {number} : {len(fields)} champs pour {len(header)} colonnes")
                    yield RawRow(number, dict(zip(header, fields)))
        except UnicodeDecodeError as error:
            raise SourceInspectionError(spec.location, f"encodage déclaré {spec.encoding!r} invalide : {error}") from None

    def _header(self, spec: SourceSpec) -> tuple[str, ...]:
        if not spec.path.is_file():
            raise SourceInspectionError(spec.location, f"fichier introuvable : {spec.path}")
        try:
            with spec.path.open(encoding=spec.encoding, errors="strict", newline="") as handle:
                header = next(csv.reader(handle, delimiter=spec.field_delimiter or ","), None)
        except UnicodeDecodeError as error:
            raise SourceInspectionError(spec.location, f"encodage déclaré {spec.encoding!r} invalide : {error}") from None
        except LookupError:
            raise SourceInspectionError(spec.location, f"encodage inconnu : {spec.encoding!r}") from None
        if not header:
            raise SourceInspectionError(spec.location, "fichier vide : aucun en-tête")
        if header[0].startswith(_BOM):
            header[0] = header[0][len(_BOM):]
        empty = [i for i, name in enumerate(header, start=1) if not name.strip()]
        if empty:
            raise SourceInspectionError(spec.location, f"colonne(s) sans nom en position {empty}")
        duplicates = sorted({name for name in header if header.count(name) > 1})
        if duplicates:
            raise SourceInspectionError(spec.location, f"colonne(s) en double dans l'en-tête : {duplicates}")
        return tuple(header)

    @staticmethod
    def _checkRowDelimiter(spec: SourceSpec) -> None:
        with spec.path.open("rb") as handle:
            first_line = handle.readline(1 << 20)
        if not first_line.endswith(b"\n"):
            return  # une seule ligne : rien à confronter
        actual = "\r\n" if first_line.endswith(b"\r\n") else "\n"
        if spec.row_delimiter and actual != spec.row_delimiter:
            raise SourceInspectionError(
                spec.location, f"row_delimiter déclaré {spec.row_delimiter!r}, mais le fichier utilise {actual!r}")


@dataclass
class _DumpTable:
    declared: tuple[str, ...] = ()
    provided: tuple[str, ...] | None = None
    rows: list[tuple[RawValue, ...]] = field(default_factory=list)


class SqlDumpSourceProbe:
    def __init__(self, dialect: str = "postgres"):
        self.dialect = dialect

    def inspect(self, spec: SourceSpec) -> SourceSchema:
        table = self._table(spec)
        return SourceSchema(spec.location, table.declared, table.provided or (), row_count=len(table.rows))

    def readRows(self, spec: SourceSpec) -> Iterator[RawRow]:
        table = self._table(spec)
        columns = table.provided or ()
        for number, values in enumerate(table.rows, start=1):
            yield RawRow(number, dict(zip(columns, values)))

    def _table(self, spec: SourceSpec) -> _DumpTable:
        if not spec.path.is_file():
            raise SourceInspectionError(spec.location, f"fichier introuvable : {spec.path}")
        tables = _parseDump(spec.path, sha256File(spec.path), spec.encoding, self.dialect)
        if spec.table not in tables:
            known = ", ".join(sorted(tables)) or "aucune"
            raise SourceInspectionError(spec.location, f"table absente du dump (tables présentes : {known})")
        return tables[spec.table]


@lru_cache(maxsize=8)
def _parseDump(path: Path, sha256: str, encoding: str, dialect: str) -> dict[str, _DumpTable]:
    """Analyse mise en cache par empreinte : un fichier modifié est relu."""
    location = path.name
    try:
        text = path.read_text(encoding=encoding, errors="strict")
    except UnicodeDecodeError as error:
        raise SourceInspectionError(location, f"encodage déclaré {encoding!r} invalide : {error}") from None
    try:
        statements = sqlglot.parse(text, read=dialect)
    except ParseError as error:
        raise SourceInspectionError(location, f"dump SQL illisible : {error}") from None

    tables: dict[str, _DumpTable] = {}
    for statement in statements:
        if isinstance(statement, exp.Create) and statement.kind == "TABLE":
            schema = statement.this
            declared = tuple(col.name for col in schema.expressions if isinstance(col, exp.ColumnDef))
            tables.setdefault(schema.this.name, _DumpTable()).declared = declared
        elif isinstance(statement, exp.Insert):
            schema = statement.this
            if not isinstance(schema, exp.Schema) or not schema.expressions:
                raise SourceInspectionError(location, "INSERT sans liste de colonnes explicite")
            name = schema.this.name
            where = f"{location}:{name}"
            provided = tuple(col.name for col in schema.expressions)
            table = tables.setdefault(name, _DumpTable())
            if table.provided is not None and table.provided != provided:
                raise SourceInspectionError(where, "plusieurs INSERT avec des listes de colonnes différentes")
            table.provided = provided
            values = statement.expression
            if not isinstance(values, exp.Values):
                raise SourceInspectionError(where, "INSERT ... SELECT non pris en charge : aucune valeur littérale")
            for row in values.expressions:
                cells = tuple(_raw(cell) for cell in row.expressions)
                if len(cells) != len(provided):
                    raise SourceInspectionError(
                        where, f"ligne {len(table.rows) + 1} : {len(cells)} valeurs pour {len(provided)} colonnes")
                table.rows.append(cells)
    return tables


def _raw(node: exp.Expression) -> RawValue:
    """Texte du littéral, None pour NULL, sinon le SQL de l'expression (ex. `-1`, `TRUE`)."""
    if isinstance(node, exp.Null):
        return None
    if isinstance(node, exp.Literal):
        return node.this
    return node.sql(dialect="postgres")


class SourceInspector:
    """Choisit la sonde selon le format déclaré par le contrat."""

    def __init__(self):
        self._probes = {"CSV": CsvSourceProbe(), "SQL": SqlDumpSourceProbe()}

    def _probe(self, spec: SourceSpec):
        try:
            return self._probes[spec.format]
        except KeyError:
            raise SourceInspectionError(spec.location, f"format non pris en charge : {spec.format}") from None

    def inspect(self, spec: SourceSpec) -> SourceSchema:
        return self._probe(spec).inspect(spec)

    def readRows(self, spec: SourceSpec) -> Iterator[RawRow]:
        return self._probe(spec).readRows(spec)
