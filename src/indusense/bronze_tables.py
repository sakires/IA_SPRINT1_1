"""Schéma physique du bronze, dérivé des contrats.

C'est la `target_metadata` d'Alembic : modifier un contrat puis lancer
`alembic revision --autogenerate` produit la migration à relire. Le chargement
n'exécute jamais de `CREATE TABLE` implicite.

Pour chaque colonne du contrat (bronze hybride, consigne 01 §4 étape 3) :

- `<col>_raw` TEXT : la valeur d'origine (son empreinte HMAC pour une colonne `sensitive`) ;
- `<col>` typée : la conversion au mieux, NULL si elle échoue.

Plus les colonnes techniques, et la clé primaire `(_source_hash, _row_number)`
qui rend l'idempotence vraie **au niveau de la base**.
"""

from collections.abc import Iterable

from sqlalchemy import (
    CHAR, BigInteger, Boolean, CheckConstraint, Column, Date, DateTime, Double, Index, Integer,
    MetaData, PrimaryKeyConstraint, String, Table, Text, Time, text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID

from indusense.column_types import BRONZE_TYPED_COLUMN
from indusense.contract import Contract

BRONZE_SCHEMA = "bronze"
REGISTRY_TABLE = "ingestion_batches_log"
BATCH_STATUSES = ("RUNNING", "SUCCESS", "FAILED", "SKIPPED")

_SQL_TYPES = {
    "TEXT": Text,
    "DOUBLE PRECISION": Double,
    "BIGINT": BigInteger,
    "BOOLEAN": Boolean,
    "DATE": Date,
    "TIME": Time,
    "TIMESTAMPTZ": lambda: DateTime(timezone=True),
}

NAMING_CONVENTION = {
    "ix": "ix_%(table_name)s_%(column_0_N_name)s",
    "pk": "pk_%(table_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
}


def buildMetadata(contracts: Iterable[Contract]) -> MetaData:
    metadata = MetaData(schema=BRONZE_SCHEMA, naming_convention=NAMING_CONVENTION)
    for contract in sorted(contracts, key=lambda c: c.table):
        document = contract.document
        columns: list[Column] = []
        for spec in contract.columns:
            sensitive = spec.get("sensitive", False)
            origin = "empreinte HMAC-SHA-256 de" if sensitive else "valeur d'origine de"
            columns.append(Column(f"{spec['target_name']}_raw", Text, comment=f"{origin} '{spec['source_name']}'"))
            columns.append(Column(spec["target_name"], _SQL_TYPES[BRONZE_TYPED_COLUMN[spec["type"]]](),
                                  comment=_columnComment(spec)))
        Table(
            document["target"]["table"], metadata,
            *columns,
            Column("_batch_id", UUID(as_uuid=True), nullable=False, comment="lot d'ingestion"),
            Column("_source_file", Text, nullable=False, comment="chemin du fichier source, relatif au projet"),
            Column("_source_hash", CHAR(64), nullable=False, comment="SHA-256 des octets du fichier source"),
            Column("_row_number", Integer, nullable=False, comment="rang de l'enregistrement dans la source (1 = premier)"),
            Column("_ingested_at", DateTime(timezone=True), nullable=False, comment="horodatage du chargement (UTC)"),
            Column("_cast_errors", JSONB, nullable=False, server_default=text("'{}'::jsonb"),
                   comment="motifs des conversions échouées, par colonne ; {} si tout est bon"),
            Column("_row_checksum", CHAR(64), nullable=False,
                   comment="SHA-256 des champs sources (ordre du contrat, colonnes sensitive déjà hachées) : repère les doublons"),
            PrimaryKeyConstraint("_source_hash", "_row_number"),
            Index(None, "_row_checksum"),
            Index(None, "_batch_id"),
            comment=f"bronze de {contract.sourceSpec().location} (contrat {contract.file}, horloge {document['timezone']})",
        )
    _registry(metadata)
    return metadata


def _registry(metadata: MetaData) -> Table:
    statuses = ", ".join(f"'{s}'" for s in BATCH_STATUSES)
    return Table(
        REGISTRY_TABLE, metadata,
        Column("batch_id", UUID(as_uuid=True), primary_key=True),
        Column("source_name", String(100), nullable=False, comment="fichier du contrat utilisé"),
        Column("source_format", String(20), nullable=False),
        Column("target_table", String(127), nullable=False),
        Column("source_file", Text, nullable=False),
        Column("source_hash", CHAR(64), comment="SHA-256 des octets du fichier source"),
        Column("config_hash", CHAR(64), nullable=False, comment="SHA-256 du contrat (la recette)"),
        Column("checksum_rule", String(20), nullable=False, comment="version de la règle de calcul de _row_checksum"),
        Column("records_read", Integer, nullable=False, server_default=text("0")),
        Column("records_inserted", Integer, nullable=False, server_default=text("0")),
        Column("records_rejected", Integer, nullable=False, server_default=text("0"),
               comment="toujours 0 en bronze hybride : aucune ligne n'est rejetée, les échecs de conversion sont tracés"),
        Column("records_with_cast_errors", Integer, nullable=False, server_default=text("0")),
        Column("status", String(20), nullable=False),
        Column("message", Text),
        Column("started_at", DateTime(timezone=True), nullable=False),
        Column("completed_at", DateTime(timezone=True)),
        CheckConstraint(f"status IN ({statuses})", name="status"),
        Index(None, "target_table", "source_hash", "config_hash"),
        comment="registre des lots d'ingestion bronze : une ligne par tentative",
    )


def _columnComment(spec: dict) -> str:
    parts = [spec["type"]]
    if spec.get("unit"):
        parts.append(f"unité {spec['unit']}")
    parts.append(f"silver {spec['silver_type']}")
    if spec.get("sensitive"):
        parts.append("SENSIBLE : empreinte HMAC-SHA-256")
    if spec.get("description"):
        parts.append(spec["description"])
    return " ; ".join(parts)
