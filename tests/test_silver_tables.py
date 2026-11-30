"""Schéma silver, dérivé des contrats et de la configuration silver (sans base de données)."""

import pytest
from sqlalchemy import Numeric, String

from indusense.contract import ContractRepository
from indusense.silver_config import SilverConfig
from indusense.silver_tables import buildSilverMetadata, sqlType

LINEAGE = ["_bronze_source_hash", "_bronze_row_number", "_bronze_batch_id", "_silver_run_id"]


def _metadata():
    config, issues = SilverConfig.load()
    assert issues == []
    return buildSilverMetadata(ContractRepository().loadAll()[0], config)


def test_silver_is_a_separate_schema_with_its_own_tables():
    assert set(_metadata().tables) == {"silver.machine", "silver.maintenance", "silver.telemetry", "silver.releves_incidents",
                                       "silver.run_log", "silver.copies", "silver.quarantine"}


def test_operator_identity_never_reaches_silver():
    incidents = _metadata().tables["silver.releves_incidents"]
    assert "operator_name" not in incidents.c and "operator_badge" not in incidents.c


def test_derived_columns_are_added_without_removing_sources():
    incidents = _metadata().tables["silver.releves_incidents"]
    assert {"date", "time", "date_time", "comment", "comment_norm"} <= set(incidents.c.keys())
    assert "operator_name_deleted" not in incidents.c and "operator_badge_deleted" not in incidents.c  # DEL : pas de colonne


def test_telemetry_key_is_unique_and_keeps_the_copy_count():
    telemetry = _metadata().tables["silver.telemetry"]
    assert [c.name for c in telemetry.primary_key] == ["machine_id", "timestamp"]
    assert not telemetry.c["n_measures"].nullable
    assert "_quality" in telemetry.c


def test_every_silver_row_points_back_to_bronze():
    metadata = _metadata()
    for name in ("silver.machine", "silver.maintenance", "silver.telemetry", "silver.releves_incidents"):
        assert [c.name for c in metadata.tables[name].columns][-4:] == LINEAGE


def test_silver_types_come_from_the_contract():
    telemetry = _metadata().tables["silver.telemetry"]
    assert isinstance(telemetry.c["machine_id"].type, String) and telemetry.c["machine_id"].type.length == 16
    assert isinstance(telemetry.c["temperature_c"].type, Numeric) and telemetry.c["temperature_c"].type.scale == 3


def test_unknown_silver_type_is_refused():
    with pytest.raises(ValueError):
        sqlType("GEOMETRY")


def test_every_silver_table_carries_quality_markers():
    metadata = _metadata()
    for name in ("silver.machine", "silver.maintenance", "silver.telemetry", "silver.releves_incidents"):
        assert "_quality" in metadata.tables[name].c


def test_run_log_has_one_row_per_table_and_run():
    assert [c.name for c in _metadata().tables["silver.run_log"].primary_key] == ["run_id", "target_table"]
