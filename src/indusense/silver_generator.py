"""Générateur silver : reconstruit le schéma `silver` depuis le bronze, selon `config/silver/silver.yml`.

Le bronze n'est **jamais modifié** : il est seulement lu, en SQL, avec `pandas.read_sql`.
Le silver est **reconstruit** à chaque exécution, jamais rafistolé (guide 02 §2) :
tout est vidé puis réécrit dans **une seule transaction**, annulée au moindre écart.

Pour chaque table, dans l'ordre de la configuration (une table après celles qu'elle référence) :

1. **lecture SQL** du bronze, avec le rang de chaque ligne dans sa clé métier
   (`ROW_NUMBER() OVER (PARTITION BY clé ORDER BY lot, fichier, rang)`) et le nombre de lignes reçues pour la clé ;
2. **conversion** de chaque valeur brute vers son type silver (`VARCHAR(16)`, `NUMERIC(6,3)`…).
   Une valeur qui ne tient pas (trop longue, trop de décimales) n'est **jamais tronquée** :
   la ligne part en **quarantaine** avec son motif, comme une ligne en erreur de conversion bronze ;
3. **dédoublonnage** : règle `FIRST` (la première ligne reçue est gardée, les autres vont au
   registre des copies), compteur `n_measures`. Sans règle, une clé en double part en quarantaine ;
4. **colonnes dérivées** : `MERGE` (date + heure -> horodatage UTC étiqueté) et `NORM` (casse, espaces) ;
5. **marqueurs** `_quality` : bornes des capteurs, domaines, plages, références, doublons suspects, règles ;
   ils sont calculés sur les seules valeurs **observées** ;
6. **imputation**, seulement si la table en déclare une : valeur absente -> médiane de la machine,
   heure absente -> ligne créée. Chaque valeur estimée est marquée (`IMPUTED_MEDIAN`, `MISSING_HOUR_FILLED`)
   et la ligne porte `is_imputed` ;
7. **écriture**, puis **rapprochement** bronze -> silver par lot : lignes lues = gardées + copies + quarantaine.

Sans règle d'imputation, une valeur absente reste NULL.
"""

import re
import uuid
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from itertools import islice
from typing import Any

import numpy as np
import pandas as pd
from sqlalchemy import Engine, delete, func, select, text, update
from sqlalchemy.dialects.postgresql import insert

from indusense.contract import Contract
from indusense.silver_config import SilverConfig
from indusense.silver_tables import (
    COPIES_TABLE, MATERIALIZED_OPERATIONS, QUARANTINE_TABLE, RUN_LOG_TABLE, SILVER_SCHEMA, buildSilverMetadata,
)

CHUNK_SIZE = 5_000
LINEAGE = {"_source_hash": "_bronze_source_hash", "_row_number": "_bronze_row_number", "_batch_id": "_bronze_batch_id"}
_INTEGER_LIMITS = {"SMALLINT": 2 ** 15, "INTEGER": 2 ** 31, "BIGINT": 2 ** 63}


class ReconciliationError(RuntimeError):
    """Le rapprochement bronze -> silver ne tombe pas juste : rien n'est publié."""


@dataclass
class TableOutcome:
    table: str
    rows_read: int = 0
    rows_written: int = 0
    rows_discarded: int = 0
    rows_quarantined: int = 0
    rows_filled: int = 0
    values_imputed: int = 0
    normalized: dict[str, int] = field(default_factory=dict)
    """Nombre de valeurs modifiées par chaque NORM."""
    markers: dict[str, int] = field(default_factory=dict)
    """Nombre de lignes portant chaque marqueur, clé `colonne:MARQUEUR`."""
    reconciliation: pd.DataFrame | None = None


@dataclass
class SilverOutcome:
    run_id: uuid.UUID
    status: str
    tables: dict[str, TableOutcome]
    started_at: datetime
    completed_at: datetime | None = None
    message: str | None = None

    def summary(self) -> pd.DataFrame:
        return pd.DataFrame([{
            "table": o.table, "lues (bronze)": o.rows_read, "écrites (silver)": o.rows_written,
            "copies écartées": o.rows_discarded, "quarantaine": o.rows_quarantined,
            "heures créées": o.rows_filled, "valeurs estimées": o.values_imputed,
        } for o in self.tables.values()]).set_index("table")


# -- conversion vers le type silver ----------------------------------------------------------

def toSilver(silver_type: str, raw: Any, typed: Any) -> tuple[Any, str | None]:
    """Valeur silver d'une cellule. `raw` : texte bronze ; `typed` : conversion bronze.

    Retourne `(valeur, None)`, ou `(None, motif)` si la valeur ne tient pas dans le type
    silver. Rien n'est arrondi ni tronqué.
    """
    if _missing(raw) or (isinstance(raw, str) and raw.strip() == ""):
        return None, None  # pandas 3 lit une valeur texte absente comme NaN : c'est une absence
    kind = re.sub(r"\s+", " ", silver_type.strip().upper())
    text_value = str(raw).strip()
    if match := re.fullmatch(r"VARCHAR\((\d+)\)", kind):
        limit = int(match.group(1))
        return (raw, None) if len(raw) <= limit else (None, f"{len(raw)} caractères pour VARCHAR({limit})")
    if kind == "TEXT":
        return raw, None
    if match := re.fullmatch(r"NUMERIC(?:\((\d+)(?:,\s*(\d+))?\))?", kind):
        try:
            value = Decimal(text_value)
        except InvalidOperation:
            return None, f"nombre illisible : {raw!r}"
        if not value.is_finite():
            return None, f"nombre non fini : {raw!r}"
        precision, scale = match.groups()
        if precision:
            scale = int(scale or 0)
            places = max(0, -value.as_tuple().exponent)
            if places > scale:
                return None, f"{places} décimales pour NUMERIC({precision},{scale}) : {raw!r}"
            digits = len(value.quantize(Decimal(1)).copy_abs().as_tuple().digits) if value.copy_abs() >= 1 else 0
            if digits > int(precision) - scale:
                return None, f"dépasse NUMERIC({precision},{scale}) : {raw!r}"
        return value, None
    if kind in _INTEGER_LIMITS:
        if not re.fullmatch(r"[+-]?\d+", text_value):
            return None, f"entier attendu : {raw!r}"
        value = int(text_value)
        limit = _INTEGER_LIMITS[kind]
        return (value, None) if -limit <= value < limit else (None, f"dépasse {kind} : {raw!r}")
    if kind in ("DOUBLE PRECISION", "REAL"):
        return (float(typed), None) if typed is not None and not pd.isna(typed) else (None, f"nombre illisible : {raw!r}")
    # BOOLEAN, DATE, TIME, TIMESTAMPTZ : la conversion bronze fait foi (déjà contrôlée en bronze)
    if typed is None or (not isinstance(typed, (bool, np.bool_)) and pd.isna(typed)):
        return None, f"{kind.lower()} illisible : {raw!r}"
    return (typed.to_pydatetime() if isinstance(typed, pd.Timestamp) else typed), None


def normalizeText(value: Any) -> Any:
    """NORM : minuscules, espaces de bord retirés, espaces internes réduits à un seul."""
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return None
    return re.sub(r"\s+", " ", str(value)).strip().lower()


def lowMedian(values: Iterable[Any]) -> Any:
    """Médiane basse : la valeur observée du milieu (la plus petite des deux si leur nombre est pair).

    Contrairement à la médiane classique, elle ne fabrique jamais une valeur qui n'existe pas
    (46.3485 entre 46.348 et 46.349) : elle tient donc toujours dans le type de la colonne.
    """
    observed = sorted(v for v in values if not _missing(v))
    return observed[(len(observed) - 1) // 2] if observed else None


def imputeRows(rows: pd.DataFrame, rule: dict, types: dict[str, str], run_id: uuid.UUID) -> tuple[pd.DataFrame, int, int]:
    """Applique la règle d'imputation. Retourne (lignes, valeurs estimées, heures créées).

    Les médianes sont calculées par groupe (`by`) sur les seules valeurs observées. Chaque valeur
    estimée reçoit le marqueur `IMPUTED_MEDIAN` dans `_quality`, chaque heure créée `MISSING_HOUR_FILLED`,
    et la ligne porte `is_imputed`.
    """
    rows = rows.copy()
    rows["_quality"] = [dict(q) for q in rows["_quality"]]
    by_column: dict[str, int] = {}
    medians: dict[str, dict] = {}
    columns = set(rule.get("missing_values", {}).get("columns", []))
    columns |= {c for c, v in rule.get("missing_hours", {}).get("fill", {}).items() if v == "MEDIAN"}
    group = rule.get("missing_values", rule.get("missing_hours", {})).get("by")
    for column in columns:
        medians[column] = rows.groupby(group)[column].agg(lowMedian).to_dict()

    imputed = 0
    if "missing_values" in rule:
        for column in rule["missing_values"]["columns"]:
            missing = rows[column].map(_missing)
            estimate = rows[group].map(medians[column])
            target = missing & ~estimate.map(_missing)  # une machine sans aucune mesure reste NULL
            rows.loc[target, column] = estimate[target]
            for index in target[target].index:
                rows.at[index, "_quality"].setdefault(column, []).append("IMPUTED_MEDIAN")
            by_column[column] = int(target.sum())
            imputed += int(target.sum())

    filled = 0
    if "missing_hours" in rule:
        hours = rule["missing_hours"]
        stamps = pd.to_datetime(rows[hours["time"]], utc=True)
        grid = pd.date_range(stamps.min(), stamps.max(), freq=f"{hours['frequency_hours']}h")
        created = []
        for machine, present in stamps.groupby(rows[hours["by"]]):
            for stamp in grid.difference(pd.DatetimeIndex(present)):
                row = {column: None for column in rows.columns}
                row.update({hours["by"]: machine, hours["time"]: stamp.to_pydatetime(), "n_measures": 0,
                            "_silver_run_id": run_id, "_quality": {"_row": ["MISSING_HOUR_FILLED"]}})
                for column, value in hours["fill"].items():
                    if value == "MEDIAN":
                        row[column] = medians[column].get(machine)
                        row["_quality"].setdefault(column, []).append("IMPUTED_MEDIAN")
                    else:
                        row[column] = toSilver(types[column], str(value), value)[0]
                created.append(row)
        filled = len(created)
        if created:
            rows = pd.concat([rows, pd.DataFrame(created, columns=rows.columns)], ignore_index=True)

    rows["is_imputed"] = [any("IMPUTED_MEDIAN" in m or "MISSING_HOUR_FILLED" in m for m in q.values())
                          for q in rows["_quality"]]
    rows.attrs["imputed_by_column"] = by_column
    return rows, imputed, filled


# -- le générateur ----------------------------------------------------------------------------------

class SilverGenerator:
    def __init__(self, engine: Engine, contracts: Iterable[Contract], config: SilverConfig,
                 clock: Callable[[], datetime] = lambda: datetime.now(UTC)):
        self.engine = engine
        self.config = config
        self.contracts = {c.table: c for c in contracts}
        self.metadata = buildSilverMetadata(self.contracts.values(), config)
        self.clock = clock

    def _table(self, name: str):
        return self.metadata.tables[f"{SILVER_SCHEMA}.{name}"]

    # -- point d'entrée ---------------------------------------------------------------------------------

    def build(self) -> SilverOutcome:
        run_id = uuid.uuid4()
        names = list(self.config.document["tables"])
        outcome = SilverOutcome(run_id, "RUNNING", {n: TableOutcome(n) for n in names}, self.clock())
        self._log(outcome, insert_rows=True)  # visible même si la suite échoue
        try:
            with self.engine.begin() as conn:  # tout ou rien
                for name in [*reversed(names), COPIES_TABLE, QUARANTINE_TABLE]:
                    conn.execute(delete(self._table(name)))
                built: dict[str, pd.DataFrame] = {}
                for name in names:
                    built[name] = self._buildTable(conn, name, run_id, outcome.tables[name], built)
        except Exception as error:
            outcome.status, outcome.message = "FAILED", f"{type(error).__name__}: {error}"
            outcome.completed_at = self.clock()
            self._log(outcome)
            raise
        outcome.status, outcome.completed_at = "SUCCESS", self.clock()
        self._log(outcome)
        return outcome

    # -- une table ----------------------------------------------------------------------------------------

    def _read(self, conn, spec: dict, contract: Contract) -> pd.DataFrame:
        bronze = spec["source"]
        key = ", ".join(spec["natural_key"])
        order = spec.get("deduplication", {}).get("order_by", "_row_number")
        columns = ", ".join(f"{c['target_name']}_raw, {c['target_name']}" for c in contract.columns)
        query = f"""
            SELECT {columns}, _source_hash, _row_number, _batch_id, _ingested_at, _cast_errors,
                   ROW_NUMBER() OVER (PARTITION BY {key} ORDER BY _ingested_at, _source_hash, {order}) AS _rank,
                   COUNT(*) OVER (PARTITION BY {key}) AS _received
            FROM {bronze}
            ORDER BY _source_hash, _row_number"""
        return pd.read_sql(text(query), conn)

    def _buildTable(self, conn, name: str, run_id: uuid.UUID, outcome: TableOutcome,
                    built: dict[str, pd.DataFrame]) -> pd.DataFrame:
        spec = self.config.table(name)
        contract = self.contracts[spec["source"]]
        dropped = set(spec.get("drop_columns", []))
        columns = [c for c in contract.columns if c["target_name"] not in dropped]
        frame = self._read(conn, spec, contract)
        outcome.rows_read = len(frame)

        # 2. conversion vers le type silver ; échec -> quarantaine
        reasons: list[dict[str, str]] = [dict(r) if isinstance(r, dict) else {} for r in frame["_cast_errors"]]
        silver = pd.DataFrame(index=frame.index)
        for column in columns:
            target = column["target_name"]
            values = []
            for i, (raw, typed) in enumerate(zip(frame[f"{target}_raw"], frame[target])):
                value, error = toSilver(column["silver_type"], raw, typed)
                values.append(value)
                if error:
                    reasons[i].setdefault(target, error)
            silver[target] = pd.Series(values, index=frame.index, dtype=object)
        quarantined = pd.Series([bool(r) for r in reasons], index=frame.index)

        # 3. dédoublonnage sur la clé métier
        key = spec["natural_key"]
        candidates = frame[~quarantined]
        first = candidates.sort_values("_rank").groupby(key, sort=False).head(1).index
        kept = pd.Series(False, index=frame.index)
        kept[first] = True
        if "deduplication" not in spec:  # pas de règle : une clé en double ne se résout pas seule
            repeated = candidates.duplicated(key, keep=False)
            for i in repeated[repeated].index:
                reasons[i]["_key"] = f"clé métier ({', '.join(key)}) en double, sans règle de dédoublonnage"
            quarantined = pd.Series([bool(r) for r in reasons], index=frame.index)
            kept &= ~quarantined
        discarded = ~kept & ~quarantined

        rows = silver[kept].copy()
        if "deduplication" in spec:
            rows[spec["deduplication"].get("keep_count_as", "n_measures")] = frame.loc[kept, "_received"].astype(int)
        for source, target in LINEAGE.items():
            rows[target] = frame.loc[kept, source]
        rows["_silver_run_id"] = run_id

        # 4. colonnes dérivées
        for derived in contract.document.get("derived_columns", []):
            if derived["operation"] not in MATERIALIZED_OPERATIONS:
                continue
            operands = derived["operate_on_columns"]
            if derived["operation"] == "MERGE":
                rows[derived["target_name"]] = [
                    None if d is None or t is None else datetime.combine(d, t, tzinfo=UTC)
                    for d, t in zip(rows[operands[0]], rows[operands[1]])]
            else:  # NORM
                normalized = rows[operands[0]].map(normalizeText)
                outcome.normalized[derived["target_name"]] = int(
                    (normalized.fillna("") != rows[operands[0]].fillna("")).sum())
                rows[derived["target_name"]] = normalized

        # 5. marqueurs
        rows["_quality"] = self._markers(conn, name, spec, rows, built, outcome)

        # 6. imputation (après les marqueurs : une valeur estimée n'est jamais déclarée aberrante)
        if "imputation" in spec:
            types = {c["target_name"]: c["silver_type"] for c in columns}
            rows, imputed, filled = imputeRows(rows, spec["imputation"], types, run_id)
            outcome.values_imputed, outcome.rows_filled = imputed, filled
            for column, count in rows.attrs.get("imputed_by_column", {}).items():
                outcome.markers[f"{column}:IMPUTED_MEDIAN"] = count
            outcome.markers["_row:MISSING_HOUR_FILLED"] = filled

        # 7. écriture et registres
        self._insert(conn, self._table(spec["target"].split(".", 1)[1]), rows)
        kept_by_key = frame.loc[kept].set_index(key)[["_source_hash", "_row_number"]]
        copies = frame[discarded]
        if len(copies):
            kept_rows = kept_by_key.loc[pd.MultiIndex.from_frame(copies[key]) if len(key) > 1 else copies[key[0]]]
            self._insert(conn, self._table(COPIES_TABLE), pd.DataFrame({
                "target_table": spec["target"],
                "natural_key": copies[key].astype(str).agg(" / ".join, axis=1).to_numpy(),
                "kept_source_hash": kept_rows["_source_hash"].to_numpy(),
                "kept_row_number": kept_rows["_row_number"].to_numpy(),
                "discarded_source_hash": copies["_source_hash"].to_numpy(),
                "discarded_row_number": copies["_row_number"].to_numpy(),
                "rule": f"{spec['deduplication']['strategy']} par {spec['deduplication']['order_by']}",
                "_silver_run_id": run_id,
            }))
        if quarantined.any():
            q = frame[quarantined]
            self._insert(conn, self._table(QUARANTINE_TABLE), pd.DataFrame({
                "target_table": spec["target"],
                "_bronze_source_hash": q["_source_hash"].to_numpy(),
                "_bronze_row_number": q["_row_number"].to_numpy(),
                "_bronze_batch_id": q["_batch_id"].to_numpy(),
                "reasons": [reasons[i] for i in q.index],
                "_silver_run_id": run_id,
            }))
        outcome.rows_written = int(kept.sum()) + outcome.rows_filled
        outcome.rows_discarded, outcome.rows_quarantined = int(discarded.sum()), int(quarantined.sum())
        outcome.reconciliation = self._reconcile(conn, spec, frame, kept, discarded, quarantined, run_id, outcome.rows_filled)
        return rows

    # -- marqueurs ----------------------------------------------------------------------------------------

    def _markers(self, conn, name: str, spec: dict, rows: pd.DataFrame, built: dict[str, pd.DataFrame],
                 outcome: TableOutcome) -> list[dict]:
        quality: list[dict[str, list[str]]] = [{} for _ in range(len(rows))]
        positions = {index: i for i, index in enumerate(rows.index)}

        def mark(mask: pd.Series, column: str, marker: str) -> None:
            mask = mask.fillna(False).astype(bool)
            outcome.markers[f"{column}:{marker}"] = int(mask.sum())
            for index in mask[mask].index:
                quality[positions[index]].setdefault(column, []).append(marker)

        numeric = _numericView(rows)
        if spec.get("sensors"):
            references = {}
            for sensor, bounds in spec["sensors"].items():
                if "max_from" in bounds:
                    source = bounds["max_from"]
                    lookup = pd.read_sql(text(f"SELECT {source['join'][1]} AS k, {source['column']} AS v FROM {source['table']}"), conn)
                    references[sensor] = lookup.set_index("k")["v"]
            flags = self.config.flags(numeric, references, name)
            for (column, marker), mask in flags.items():
                mark(mask, column, marker)
        for column, allowed in spec.get("domains", {}).items():
            mark(rows[column].notna() & ~rows[column].isin(allowed), column, "OUT_OF_DOMAIN")
        for column, bounds in spec.get("ranges", {}).items():
            values = numeric[column]
            outside = pd.Series(False, index=rows.index)
            if bounds["min"] is not None:
                outside |= (values <= bounds["min"]) if bounds.get("min_exclusive") else (values < bounds["min"])
            if bounds["max"] is not None:
                outside |= values > bounds["max"]
            mark(outside, column, "OUT_OF_RANGE")
        for reference in spec.get("references", []):
            known = set(built[reference["table"]][reference["to"]].dropna())
            values = rows[reference["column"]]
            mark(values.notna() & ~values.isin(known), reference["column"], "UNKNOWN_REFERENCE")
        if "suspected_duplicates" in spec:
            mark(rows.duplicated(spec["suspected_duplicates"]["columns"], keep=False), "_row", "SUSPECTED_DUPLICATE")
        for rule in spec.get("rules", []):
            mark(numeric.eval(rule["when"]), rule["column"], rule["name"])
        return quality

    # -- rapprochement ------------------------------------------------------------------------------------

    def _reconcile(self, conn, spec: dict, frame: pd.DataFrame, kept, discarded, quarantined,
                   run_id: uuid.UUID, filled: int = 0) -> pd.DataFrame:
        """Par lot bronze : lues = gardées + copies + quarantaine, et ce qui est écrit en base le confirme.

        Les heures créées par imputation n'ont pas de lot bronze : elles sont comptées à part."""
        status = np.select([kept, discarded, quarantined], ["gardées", "copies", "quarantaine"], default="perdues")
        table = pd.crosstab(frame["_batch_id"].astype(str), status).reindex(
            columns=["gardées", "copies", "quarantaine", "perdues"], fill_value=0)
        table.insert(0, "lues", frame.groupby(frame["_batch_id"].astype(str)).size())
        silver = self._table(spec["target"].split(".", 1)[1])
        written = dict(conn.execute(select(silver.c._bronze_batch_id, func.count())
                                    .where(silver.c._silver_run_id == run_id).group_by(silver.c._bronze_batch_id)).all())
        table["écrites en base"] = [written.get(uuid.UUID(b), 0) for b in table.index]
        table.index.name = "lot bronze"
        table.columns.name = None
        balanced = (table["lues"] == table["gardées"] + table["copies"] + table["quarantaine"]).all()
        created = written.get(None, 0)
        if (table["perdues"].any() or not balanced or not (table["écrites en base"] == table["gardées"]).all()
                or created != filled):
            raise ReconciliationError(f"{spec['target']} : rapprochement faux, rien n'est publié\n{table}")
        return table

    # -- écriture -------------------------------------------------------------------------------------------

    @staticmethod
    def _insert(conn, table, frame: pd.DataFrame) -> None:
        if frame.empty:
            return
        records = [{k: _plain(v) for k, v in row.items()} for row in frame.to_dict("records")]
        iterator = iter(records)
        while chunk := list(islice(iterator, CHUNK_SIZE)):
            conn.execute(insert(table), chunk)

    def _log(self, outcome: SilverOutcome, insert_rows: bool = False) -> None:
        log = self._table(RUN_LOG_TABLE)
        with self.engine.begin() as conn:
            for name, table in outcome.tables.items():
                values = dict(status=outcome.status, message=outcome.message, completed_at=outcome.completed_at,
                              rows_read=table.rows_read, rows_written=table.rows_written,
                              rows_discarded=table.rows_discarded, rows_quarantined=table.rows_quarantined,
                              rows_filled=table.rows_filled, values_imputed=table.values_imputed)
                if insert_rows:
                    conn.execute(insert(log).values(run_id=outcome.run_id, target_table=self.config.table(name)["target"],
                                                    config_hash=self.config.sha256, started_at=outcome.started_at, **values))
                else:
                    conn.execute(update(log).where(log.c.run_id == outcome.run_id,
                                                   log.c.target_table == self.config.table(name)["target"]).values(**values))


def _missing(value: Any) -> bool:
    return value is None or value is pd.NaT or (isinstance(value, float) and np.isnan(value))


def _isNumber(value: Any) -> bool:
    return isinstance(value, (Decimal, int, float, np.number)) and not isinstance(value, (bool, np.bool_))


def _numericView(rows: pd.DataFrame) -> pd.DataFrame:
    """Copie où les colonnes de nombres (Decimal, entiers) deviennent des flottants, pour les calculs de marqueurs."""
    view = rows.copy()
    for column in view.columns:
        series = view[column]
        if series.dtype == object and series.map(_isNumber).any() and series.map(lambda v: v is None or _isNumber(v)).all():
            view[column] = series.map(lambda v: np.nan if v is None else float(v)).astype(float)
    return view


def _plain(value: Any) -> Any:
    if value is None:
        return None
    if isinstance(value, np.generic):
        return value.item()
    if isinstance(value, pd.Timestamp):
        return None if pd.isna(value) else value.to_pydatetime()
    if isinstance(value, float) and np.isnan(value):
        return None
    if value is pd.NaT:
        return None
    return value
