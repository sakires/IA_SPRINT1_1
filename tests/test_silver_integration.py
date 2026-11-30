"""Invariants du silver, de bout en bout, dans une base PostgreSQL jetable qui lui est propre.

Chaque test vérifie une propriété de la donnée : rapprochement exact, dédoublonnage
conforme à la règle, valeurs reprises sans modification, bronze intact, minimisation,
reconstruction identique, quarantaine et annulation en cas d'échec.
"""

import copy

import pytest
from sqlalchemy import text

from conftest import requires_real_data
from indusense.bronze_writer import BronzeWriter
from indusense.contract import Contract
from indusense.ingest import BronzeIngestor
from indusense.silver_config import SilverConfig
from indusense.silver_generator import SilverGenerator
from indusense.validation import ContractValidator

pytestmark = [pytest.mark.integration, requires_real_data]

TABLES = ["machine", "releves_incidents", "maintenance", "telemetry"]
SENSORS = {"temperature_c": "numeric", "pressure_bar": "numeric", "voltage_mean_v": "numeric",
           "rotation_mean_rpm": "numeric", "pieces_produced": "integer"}
FINGERPRINT = {
    "machine": "machine_code", "releves_incidents": "incident_id", "maintenance": "maintenance_id",
    "telemetry": "machine_id, timestamp",
}


def _scalar(engine, sql, **params):
    with engine.connect() as conn:
        return conn.execute(text(sql), params).scalar_one()


def _fingerprint(engine, schema: str, columns: dict[str, str] | None = None) -> dict[str, str]:
    """Empreinte du contenu de chaque table, hors identifiant d'exécution."""
    out = {}
    with engine.connect() as conn:
        for table in TABLES:
            excluded = "'_silver_run_id'" if schema == "silver" else "''"
            cols = conn.execute(text(
                "SELECT string_agg(column_name, ', ' ORDER BY ordinal_position) FROM information_schema.columns "
                f"WHERE table_schema = :s AND table_name = :t AND column_name NOT IN ({excluded})"),
                {"s": schema, "t": table}).scalar_one()
            out[table] = conn.execute(text(
                f"SELECT md5(string_agg(row({cols})::text, ',' ORDER BY {(columns or FINGERPRINT)[table] if schema == 'silver' else '_source_hash, _row_number'})) "
                f"FROM {schema}.{table}")).scalar_one()
    return out


@pytest.fixture(scope="module")
def built(silver_database):
    result = ContractValidator().validate()
    assert result.ok
    ingestor = BronzeIngestor(BronzeWriter(silver_database, result.contracts), "sel-de-test")
    for contract in result.contracts:
        ingestor.run(contract)
    config, issues = SilverConfig.load()
    assert not issues
    bronze_before = _fingerprint(silver_database, "bronze")
    generator = SilverGenerator(silver_database, result.contracts, config)
    outcome = generator.build()
    return silver_database, generator, outcome, bronze_before, result.contracts, config


# -- rapprochement ------------------------------------------------------------------------------------

def test_every_bronze_row_is_kept_discarded_or_quarantined(built):
    engine, _, outcome, _, _, _ = built
    assert outcome.status == "SUCCESS"
    for table in TABLES:
        bronze = _scalar(engine, f"SELECT count(*) FROM bronze.{table}")
        silver = _scalar(engine, f"SELECT count(*) FROM silver.{table}")
        copies = _scalar(engine, "SELECT count(*) FROM silver.copies WHERE target_table = :t", t=f"silver.{table}")
        quarantine = _scalar(engine, "SELECT count(*) FROM silver.quarantine WHERE target_table = :t", t=f"silver.{table}")
        assert bronze == silver + copies + quarantine, table
        reconciliation = outcome.tables[table].reconciliation
        assert (reconciliation["lues"] == reconciliation["gardées"] + reconciliation["copies"] + reconciliation["quarantaine"]).all()


def test_run_log_records_every_table(built):
    engine, _, outcome, _, _, _ = built
    with engine.connect() as conn:
        rows = conn.execute(text("SELECT target_table, status, rows_read, rows_written FROM silver.run_log WHERE run_id = :r"),
                            {"r": outcome.run_id}).all()
    assert {r.target_table for r in rows} == {f"silver.{t}" for t in TABLES}
    assert {r.status for r in rows} == {"SUCCESS"}


# -- dédoublonnage ----------------------------------------------------------------------------------------

def test_one_row_per_hour_and_the_first_copy_is_kept(built):
    engine, _, _, _, _, _ = built
    assert _scalar(engine, "SELECT count(*) FROM silver.telemetry") == 134280
    assert _scalar(engine, "SELECT count(*) FROM silver.copies WHERE target_table = 'silver.telemetry'") == 1346
    assert _scalar(engine, "SELECT count(*) FROM silver.copies WHERE kept_row_number >= discarded_row_number") == 0
    assert _scalar(engine, "SELECT sum(n_measures) FROM silver.telemetry") == _scalar(engine, "SELECT count(*) FROM bronze.telemetry")


def test_kept_values_are_the_bronze_values_unchanged(built):
    engine, _, _, _, _, _ = built
    mismatches = _scalar(engine, """
        SELECT count(*) FROM silver.telemetry s
        JOIN bronze.telemetry b ON b._source_hash = s._bronze_source_hash AND b._row_number = s._bronze_row_number
        WHERE """ + " OR ".join(
            f"(s.{c} IS DISTINCT FROM nullif(b.{c}_raw, '')::{kind} AND NOT coalesce(s._quality -> '{c}' ? 'IMPUTED_MEDIAN', false))"
            for c, kind in SENSORS.items()))
    assert mismatches == 0


# -- imputation ---------------------------------------------------------------------------------------------

def test_no_sensor_value_is_missing_after_imputation(built):
    engine, _, outcome, _, _, _ = built
    for sensor in SENSORS:
        assert _scalar(engine, f"SELECT count(*) FROM silver.telemetry WHERE {sensor} IS NULL") == 0
    imputed = _scalar(engine, "SELECT count(*) FROM silver.telemetry, jsonb_each(_quality) q "
                              "WHERE q.value ? 'IMPUTED_MEDIAN'")
    assert imputed == outcome.tables["telemetry"].values_imputed > 0


def test_imputed_value_is_the_median_of_the_machine_observed_values(built):
    engine, _, _, _, _, _ = built
    for sensor in SENSORS:
        wrong = _scalar(engine, f"""
            WITH observed AS (
                SELECT machine_id, percentile_disc(0.5) WITHIN GROUP (ORDER BY {sensor}) AS median
                FROM silver.telemetry WHERE NOT coalesce(_quality -> '{sensor}' ? 'IMPUTED_MEDIAN', false)
                GROUP BY machine_id)
            SELECT count(*) FROM silver.telemetry s JOIN observed o USING (machine_id)
            WHERE s._quality -> '{sensor}' ? 'IMPUTED_MEDIAN' AND s.{sensor} <> o.median""")
        assert wrong == 0, sensor


def test_imputed_values_carry_only_the_imputation_marker(built):
    engine, _, _, _, _, _ = built
    assert _scalar(engine, """SELECT count(*) FROM silver.telemetry, jsonb_each(_quality) q
                              WHERE q.value ? 'IMPUTED_MEDIAN' AND jsonb_array_length(q.value) > 1""") == 0
    assert _scalar(engine, """SELECT count(*) FROM silver.telemetry
                              WHERE is_imputed <> EXISTS (SELECT 1 FROM jsonb_each(_quality) q
                                                         WHERE q.value ?| array['IMPUTED_MEDIAN', 'MISSING_HOUR_FILLED'])""") == 0


def test_no_hour_is_missing_in_the_reference_dataset(built):
    engine, _, outcome, _, _, _ = built
    assert outcome.tables["telemetry"].rows_filled == 0
    assert _scalar(engine, "SELECT count(*) FROM silver.telemetry WHERE _bronze_source_hash IS NULL") == 0


# -- marqueurs, minimisation, dérivées --------------------------------------------------------------------

def test_markers_qualify_without_changing_values(built):
    engine, _, _, _, _, _ = built
    assert _scalar(engine, "SELECT count(*) FROM silver.telemetry WHERE _quality -> 'rotation_mean_rpm' ? 'SATURATED'") > 0
    assert _scalar(engine, """SELECT count(*) FROM silver.telemetry
                              WHERE _quality -> 'rotation_mean_rpm' ? 'SATURATED' AND rotation_mean_rpm NOT IN (1100, 1900)""") == 0
    assert _scalar(engine, """SELECT count(*) FROM silver.releves_incidents
                              WHERE _quality -> '_row' ? 'SUSPECTED_DUPLICATE'""") == 2


def test_operator_identity_is_absent_from_silver(built):
    engine, _, _, _, _, _ = built
    columns = set(_scalar(engine, "SELECT array_agg(column_name::text) FROM information_schema.columns WHERE table_schema = 'silver'"))
    assert not {"operator_name", "operator_badge"} & columns


def test_date_and_time_are_merged_without_conversion(built):
    engine, _, _, _, _, _ = built
    assert _scalar(engine, """SELECT count(*) FROM silver.releves_incidents
                              WHERE date_time IS DISTINCT FROM (date + time) AT TIME ZONE 'UTC'""") == 0


# -- bronze intact, reconstruction identique ----------------------------------------------------------------

def test_bronze_is_never_modified(built):
    engine, _, _, bronze_before, _, _ = built
    assert _fingerprint(engine, "bronze") == bronze_before


def test_rebuilding_gives_the_same_silver(built):
    engine, generator, _, _, _, _ = built
    first = _fingerprint(engine, "silver")
    second_outcome = generator.build()
    assert second_outcome.status == "SUCCESS"
    assert _fingerprint(engine, "silver") == first
    assert _scalar(engine, "SELECT count(*) FROM silver.copies") == 1346  # vidé puis réécrit, pas cumulé


# -- échec et quarantaine (en dernier : ils modifient le silver) ---------------------------------------------

def test_failure_rolls_back_and_keeps_the_previous_silver(built, monkeypatch):
    engine, generator, _, _, _, _ = built
    before = _fingerprint(engine, "silver")

    def boom(*args, **kwargs):
        raise RuntimeError("panne simulée")
    monkeypatch.setattr(generator, "_buildTable", boom)
    with pytest.raises(RuntimeError, match="panne simulée"):
        generator.build()
    assert _fingerprint(engine, "silver") == before
    assert _scalar(engine, "SELECT count(*) FROM silver.run_log WHERE status = 'FAILED'") == len(TABLES)


def test_value_that_does_not_fit_goes_to_quarantine_with_its_reason(built):
    engine, _, _, _, contracts, config = built
    narrowed = []
    for contract in contracts:
        document = copy.deepcopy(contract.document)
        if contract.table == "bronze.machine":
            next(c for c in document["columns"] if c["target_name"] == "model")["silver_type"] = "VARCHAR(5)"
        narrowed.append(Contract(contract.file, document, contract.sha256))
    outcome = SilverGenerator(engine, narrowed, config).build()
    assert outcome.tables["machine"].rows_quarantined == 15
    assert _scalar(engine, "SELECT count(*) FROM silver.machine") == 0
    reason = _scalar(engine, "SELECT reasons ->> 'model' FROM silver.quarantine WHERE target_table = 'silver.machine' LIMIT 1")
    assert "VARCHAR(5)" in reason
    # les références vers les machines en quarantaine sont marquées, pas perdues
    assert _scalar(engine, "SELECT count(*) FROM silver.telemetry WHERE _quality -> 'machine_id' ? 'UNKNOWN_REFERENCE'") == 134280
