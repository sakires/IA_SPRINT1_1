"""Ingestion bronze d'un contrat **déjà validé** (consigne 01 §4, guide 02 §3).

1. empreinte des octets du fichier source ;
2. **sceau** : si le couple (empreinte du fichier, empreinte du contrat) a déjà
   réussi pour cette table, le lot est `SKIPPED` et tracé : rien n'est relu ni écrit ;
3. ouverture du lot `RUNNING` dans le registre (transaction séparée : un échec reste tracé) ;
4. chargement en **une transaction** : colonnes sensibles hachées, valeur brute +
   conversion au mieux, `_row_checksum`, `ON CONFLICT DO NOTHING` ;
5. avant validation : part de lignes en erreur de conversion <= `max_cast_error_ratio`
   et fichier inchangé depuis son empreinte, sinon annulation complète ;
6. clôture du lot (`SUCCESS` ou `FAILED`).
"""

import uuid
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from indusense.bronze_writer import BatchRecord, BronzeWriter
from indusense.casting import castValue
from indusense.contract import Contract
from indusense.hashing import CHECKSUM_RULE, MissingSaltError, hashSensitive, rowChecksum, sha256File
from indusense.settings import PROJECT_ROOT
from indusense.source import RawRow
from indusense.source_probe import SourceInspector


class CastThresholdExceeded(RuntimeError):
    """Trop de lignes en erreur de conversion : le lot est annulé."""


class SourceChangedError(RuntimeError):
    """Le fichier a été modifié pendant l'ingestion : le lot est annulé."""


@dataclass
class IngestOutcome:
    contract: Contract
    batch: BatchRecord

    @property
    def status(self) -> str:
        return self.batch.status


def checkSalt(contract: Contract, salt: str | None) -> None:
    """Colonnes `sensitive` mais sel vide : refus de démarrer, rien n'est lu ni écrit."""
    if contract.sensitiveColumns and (not salt or not salt.strip()):
        raise MissingSaltError(
            f"{contract.file} : colonnes sensitive {contract.sensitiveColumns} mais INDUSENSE_HASH_SALT est vide "
            f"dans .env ; chargement refusé")


class BronzeIngestor:
    def __init__(self, writer: BronzeWriter, salt: str | None, inspector: SourceInspector | None = None,
                 root: str | Path = PROJECT_ROOT, clock: Callable[[], datetime] = lambda: datetime.now(UTC)):
        self.writer = writer
        self.salt = salt
        self.inspector = inspector or SourceInspector()
        self.root = Path(root)
        self.clock = clock

    def run(self, contract: Contract, force: bool = False) -> IngestOutcome:
        checkSalt(contract, self.salt)
        spec = contract.sourceSpec(self.root)
        record = BatchRecord(
            batch_id=uuid.uuid4(), source_name=contract.file, source_format=spec.format,
            target_table=contract.table, source_file=self._display(spec.path),
            source_hash=None, config_hash=contract.sha256, checksum_rule=CHECKSUM_RULE,
            status="RUNNING", started_at=self.clock(),
        )
        outcome = IngestOutcome(contract, record)
        try:
            source_hash = sha256File(spec.path)
        except OSError as error:
            self._finish(outcome, "FAILED", message=str(error))
            raise
        outcome.batch = record = replace(record, source_hash=source_hash)

        if not force:
            previous = self.writer.findSuccess(contract.table, source_hash, contract.sha256)
            if previous is not None:
                self._finish(outcome, "SKIPPED",
                             message=f"déjà chargé par le lot {previous} (même fichier, même contrat)")
                return outcome

        self.writer.recordBatch(record)  # RUNNING, visible même si la suite échoue
        counters = {"read": 0, "cast_errors": 0}
        try:
            rows = self.prepare(contract, self.inspector.readRows(spec), record, self.clock(), counters)

            def beforeCommit() -> None:
                ratio = counters["cast_errors"] / counters["read"] if counters["read"] else 0.0
                if ratio > contract.maxCastErrorRatio:
                    raise CastThresholdExceeded(
                        f"{counters['cast_errors']}/{counters['read']} lignes en erreur de conversion ({ratio:.2%}) "
                        f"> max_cast_error_ratio {contract.maxCastErrorRatio:.2%} : lot annulé")
                if sha256File(spec.path) != source_hash:
                    raise SourceChangedError(f"{spec.path.name} a changé pendant l'ingestion : lot annulé")

            inserted = self.writer.load(contract, rows, source_hash, beforeCommit)
        except Exception as error:
            self._finish(outcome, "FAILED", counters, message=f"{type(error).__name__}: {error}")
            raise
        self._finish(outcome, "SUCCESS", counters, inserted=inserted)
        return outcome

    def prepare(self, contract: Contract, rows: Iterable[RawRow], record: BatchRecord,
                ingested_at: datetime, counters: dict[str, int]) -> Iterator[dict[str, Any]]:
        """Transforme chaque ligne source en ligne bronze."""
        for row in rows:
            out: dict[str, Any] = {}
            errors: dict[str, str] = {}
            hashed_values = []
            for column in contract.columns:
                raw = row.values.get(column["source_name"])
                if column.get("sensitive", False):  # rien n'arrive en clair en base
                    raw = hashSensitive(raw, self.salt)
                value, error = castValue(column["type"], raw)
                out[f"{column['target_name']}_raw"] = raw
                out[column["target_name"]] = value
                hashed_values.append(raw)
                if error:
                    errors[column["target_name"]] = error
            out.update(
                _batch_id=record.batch_id, _source_file=record.source_file, _source_hash=record.source_hash,
                _row_number=row.row_number, _ingested_at=ingested_at, _cast_errors=errors,
                _row_checksum=rowChecksum(hashed_values),
            )
            counters["read"] += 1
            counters["cast_errors"] += bool(errors)
            yield out

    def _display(self, path: Path) -> str:
        """Chemin relatif au projet si possible : il reste valable sur un autre poste."""
        return path.relative_to(self.root).as_posix() if path.is_relative_to(self.root) else path.as_posix()

    def _finish(self, outcome: IngestOutcome, status: str, counters: dict[str, int] | None = None,
                inserted: int = 0, message: str | None = None) -> None:
        counters = counters or {"read": 0, "cast_errors": 0}
        outcome.batch = replace(
            outcome.batch, status=status, records_read=counters["read"], records_inserted=inserted,
            records_with_cast_errors=counters["cast_errors"], message=message, completed_at=self.clock(),
        )
        self.writer.recordBatch(outcome.batch)
