"""Schéma physique du silver, dérivé des contrats bronze et de `config/silver/silver.yml`.

Le silver est un **schéma séparé** : toute transformation y est écrite, et le
bronze n'est jamais modifié. Comme pour le bronze, ce schéma est la
`target_metadata` d'Alembic : aucun `CREATE TABLE` implicite.

Pour chaque table déclarée dans la configuration silver :

- les colonnes du contrat bronze, **typées selon leur `silver_type`**, sauf celles de `drop_columns` ;
- les colonnes dérivées déclarées en bronze et exécutées en silver (`MERGE`, `NORM`) ;
  une suppression (`DEL`) ne crée pas de colonne ;
- `n_measures` si la table est dédoublonnée, et `_quality` (marqueurs par colonne) ;
- `is_imputed` si la table a une règle d'imputation ;
- le **lien vers la ligne bronze** gardée et l'exécution silver qui l'a produite.

Plus trois tables de suivi : le journal des exécutions, le registre des copies écartées
et la quarantaine (lignes qui ne peuvent pas être converties vers leur type silver).
"""

import re
from collections.abc import Iterable

from sqlalchemy import (
    CHAR, BigInteger, Boolean, CheckConstraint, Column, Date, DateTime, Double, Index, Integer, MetaData,
    Numeric, PrimaryKeyConstraint, REAL, SmallInteger, String, Table, Text, Time, text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID

from indusense.contract import Contract
from indusense.silver_config import SilverConfig

SILVER_SCHEMA = "silver"
RUN_LOG_TABLE = "run_log"
COPIES_TABLE = "copies"
QUARANTINE_TABLE = "quarantine"
RUN_STATUSES = ("RUNNING", "SUCCESS", "FAILED")
MATERIALIZED_OPERATIONS = ("MERGE", "NORM")

NAMING_CONVENTION = {
    "ix": "ix_%(table_name)s_%(column_0_N_name)s",
    "pk": "pk_%(table_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
}

_FIXED_TYPES = {
    "TEXT": Text, "INTEGER": Integer, "SMALLINT": SmallInteger, "BIGINT": BigInteger, "BOOLEAN": Boolean,
    "DATE": Date, "TIME": Time, "TIMESTAMPTZ": lambda: DateTime(timezone=True),
    "DOUBLE PRECISION": Double, "REAL": REAL,
}


def sqlType(silver_type: str):
    """Type SQLAlchemy d'un `silver_type` du contrat (`VARCHAR(16)`, `NUMERIC(6,3)`, `TIMESTAMPTZ`…)."""
    normalized = re.sub(r"\s+", " ", silver_type.strip().upper())
    if normalized in _FIXED_TYPES:
        return _FIXED_TYPES[normalized]()
    if match := re.fullmatch(r"VARCHAR\((\d+)\)", normalized):
        return String(int(match.group(1)))
    if match := re.fullmatch(r"NUMERIC(?:\((\d+)(?:,\s*(\d+))?\))?", normalized):
        precision, scale = match.groups()
        return Numeric(int(precision) if precision else None, int(scale) if scale else None)
    raise ValueError(f"silver_type non pris en charge : {silver_type!r}")


def buildSilverMetadata(contracts: Iterable[Contract], config: SilverConfig) -> MetaData:
    by_table = {c.table: c for c in contracts}
    metadata = MetaData(schema=SILVER_SCHEMA, naming_convention=NAMING_CONVENTION)
    for name, spec in sorted(config.document["tables"].items()):
        contract = by_table[spec["source"]]
        dropped = set(spec.get("drop_columns", []))
        columns = [
            Column(c["target_name"], sqlType(c["silver_type"]), comment=_comment(c))
            for c in contract.columns if c["target_name"] not in dropped
        ]
        for derived in contract.document.get("derived_columns", []):
            if derived["operation"] in MATERIALIZED_OPERATIONS:
                columns.append(Column(derived["target_name"], sqlType(derived["silver_type"]),
                                      comment=f"{derived['operation']} de {', '.join(derived['operate_on_columns'])}"
                                              f" ; {derived.get('description', '')}".rstrip(" ;")))
        if "deduplication" in spec:
            count = spec["deduplication"].get("keep_count_as", "n_measures")
            columns.append(Column(count, SmallInteger, nullable=False,
                                  comment="nombre de lignes bronze reçues pour cette clé (1 = aucune copie ; 0 = heure créée par imputation)"))
        columns.append(Column("_quality", JSONB, nullable=False, server_default=text("'{}'::jsonb"),
                              comment="marqueurs par colonne ({colonne: [marqueurs]}) ; {} si aucun"))
        imputation = spec.get("imputation", {})
        if imputation:
            columns.append(Column("is_imputed", Boolean, nullable=False, server_default=text("false"),
                                  comment="au moins une valeur de la ligne est estimée (détail dans _quality) ; "
                                          "true aussi pour une heure créée"))
        created = "missing_hours" in imputation  # une heure créée n'a pas de ligne bronze d'origine
        target_table = spec["target"].split(".", 1)[1]
        Table(
            target_table, metadata,
            *columns,
            Column("_bronze_source_hash", CHAR(64), nullable=created, comment="ligne bronze d'origine : empreinte du fichier"
                   + (" ; NULL pour une heure créée" if created else "")),
            Column("_bronze_row_number", Integer, nullable=created, comment="ligne bronze d'origine : rang dans le fichier"),
            Column("_bronze_batch_id", UUID(as_uuid=True), nullable=created, comment="lot bronze de la ligne d'origine"),
            Column("_silver_run_id", UUID(as_uuid=True), nullable=False, comment="exécution silver qui a produit la ligne"),
            PrimaryKeyConstraint(*spec["natural_key"]),
            Index(None, "_silver_run_id"),
            comment=f"silver de {spec['source']} (configuration {config.file} v{config.document['version']})",
        )
    _runLog(metadata)
    _copies(metadata)
    _quarantine(metadata)
    return metadata


def _runLog(metadata: MetaData) -> Table:
    statuses = ", ".join(f"'{s}'" for s in RUN_STATUSES)
    return Table(
        RUN_LOG_TABLE, metadata,
        Column("run_id", UUID(as_uuid=True), nullable=False),
        Column("target_table", String(127), nullable=False),
        Column("config_hash", CHAR(64), nullable=False, comment="SHA-256 de la configuration silver"),
        Column("rows_read", Integer, nullable=False, server_default=text("0"), comment="lignes bronze lues"),
        Column("rows_written", Integer, nullable=False, server_default=text("0"), comment="lignes silver écrites"),
        Column("rows_discarded", Integer, nullable=False, server_default=text("0"), comment="copies écartées (registre des copies)"),
        Column("rows_quarantined", Integer, nullable=False, server_default=text("0"), comment="lignes mises en quarantaine"),
        Column("rows_filled", Integer, nullable=False, server_default=text("0"), comment="heures absentes créées par imputation"),
        Column("values_imputed", Integer, nullable=False, server_default=text("0"), comment="valeurs absentes estimées"),
        Column("status", String(20), nullable=False),
        Column("message", Text),
        Column("started_at", DateTime(timezone=True), nullable=False),
        Column("completed_at", DateTime(timezone=True)),
        PrimaryKeyConstraint("run_id", "target_table"),
        CheckConstraint(f"status IN ({statuses})", name="status"),
        comment="journal des exécutions silver : une ligne par table et par exécution",
    )


def _copies(metadata: MetaData) -> Table:
    return Table(
        COPIES_TABLE, metadata,
        Column("target_table", String(127), nullable=False),
        Column("natural_key", Text, nullable=False, comment="valeur de la clé métier, en texte"),
        Column("kept_source_hash", CHAR(64), nullable=False, comment="ligne bronze gardée"),
        Column("kept_row_number", Integer, nullable=False),
        Column("discarded_source_hash", CHAR(64), nullable=False, comment="ligne bronze écartée"),
        Column("discarded_row_number", Integer, nullable=False),
        Column("rule", String(40), nullable=False, comment="règle appliquée, ex. FIRST par _row_number"),
        Column("_silver_run_id", UUID(as_uuid=True), nullable=False),
        PrimaryKeyConstraint("target_table", "discarded_source_hash", "discarded_row_number"),
        comment="registre des copies : chaque ligne bronze écartée, avec la ligne gardée à sa place",
    )


def _quarantine(metadata: MetaData) -> Table:
    return Table(
        QUARANTINE_TABLE, metadata,
        Column("target_table", String(127), nullable=False),
        Column("_bronze_source_hash", CHAR(64), nullable=False),
        Column("_bronze_row_number", Integer, nullable=False),
        Column("_bronze_batch_id", UUID(as_uuid=True), nullable=False),
        Column("reasons", JSONB, nullable=False, comment="motif par colonne : pourquoi la ligne ne peut pas entrer en silver"),
        Column("_silver_run_id", UUID(as_uuid=True), nullable=False),
        PrimaryKeyConstraint("target_table", "_bronze_source_hash", "_bronze_row_number"),
        comment="quarantaine : lignes bronze écartées du silver faute de conversion possible, avec leur motif",
    )


def _comment(column: dict) -> str:
    parts = [column["type"]]
    if column.get("unit"):
        parts.append(f"unité {column['unit']}")
    if column.get("description"):
        parts.append(column["description"])
    return " ; ".join(parts)
