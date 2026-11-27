"""Écriture bronze dans PostgreSQL : registre des lots et chargement."""

import uuid
from collections.abc import Callable, Iterable, Iterator
from dataclasses import asdict, dataclass
from datetime import datetime
from itertools import islice
from typing import Any

from sqlalchemy import Engine, Table, func, select
from sqlalchemy.dialects.postgresql import insert

from indusense.bronze_tables import BRONZE_SCHEMA, REGISTRY_TABLE, buildMetadata
from indusense.contract import Contract

CHUNK_SIZE = 5_000


@dataclass(frozen=True)
class BatchRecord:
    """Une ligne du registre des lots."""

    batch_id: uuid.UUID
    source_name: str
    source_format: str
    target_table: str
    source_file: str
    source_hash: str | None
    config_hash: str
    checksum_rule: str
    status: str
    started_at: datetime
    records_read: int = 0
    records_inserted: int = 0
    records_with_cast_errors: int = 0
    message: str | None = None
    completed_at: datetime | None = None


class BronzeWriter:
    def __init__(self, engine: Engine, contracts: Iterable[Contract]):
        self.engine = engine
        self.metadata = buildMetadata(contracts)
        self.registry: Table = self.metadata.tables[f"{BRONZE_SCHEMA}.{REGISTRY_TABLE}"]

    def table(self, contract: Contract) -> Table:
        return self.metadata.tables[contract.table]

    # -- registre : transactions séparées du chargement, pour qu'un échec reste tracé

    def findSuccess(self, target_table: str, source_hash: str, config_hash: str) -> uuid.UUID | None:
        r = self.registry.c
        query = (select(r.batch_id)
                 .where(r.target_table == target_table, r.source_hash == source_hash,
                        r.config_hash == config_hash, r.status == "SUCCESS")
                 .order_by(r.completed_at.desc()).limit(1))
        with self.engine.connect() as conn:
            return conn.execute(query).scalar()

    def recordBatch(self, record: BatchRecord) -> None:
        values = asdict(record)
        statement = insert(self.registry).values(**values)
        statement = statement.on_conflict_do_update(
            index_elements=[self.registry.c.batch_id],
            set_={k: statement.excluded[k] for k in values if k != "batch_id"},
        )
        with self.engine.begin() as conn:
            conn.execute(statement)

    # -- chargement --------------------------------------------------------------

    def load(self, contract: Contract, rows: Iterable[dict[str, Any]], source_hash: str,
             before_commit: Callable[[], None]) -> int:
        """Charge tout ou rien, par lots de 5 000 lignes ; renvoie le nombre de lignes réellement insérées."""
        table = self.table(contract)
        statement = insert(table).on_conflict_do_nothing(index_elements=["_source_hash", "_row_number"])
        count = select(func.count()).select_from(table).where(table.c._source_hash == source_hash)
        with self.engine.begin() as conn:  # annulation automatique sur exception
            before = conn.execute(count).scalar_one()
            for chunk in _chunks(rows, CHUNK_SIZE):
                conn.execute(statement, chunk)
            before_commit()
            return conn.execute(count).scalar_one() - before


def _chunks(rows: Iterable[dict[str, Any]], size: int) -> Iterator[list[dict[str, Any]]]:
    iterator = iter(rows)
    while chunk := list(islice(iterator, size)):
        yield chunk
