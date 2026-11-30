"""Imputation de la télémétrie (sans base de données)."""

import uuid
from datetime import UTC, datetime
from decimal import Decimal

import pandas as pd

from indusense.silver_config import SilverConfig
from indusense.silver_generator import imputeRows, lowMedian

RUN = uuid.uuid4()
TYPES = {"temperature_c": "NUMERIC(6,3)", "pressure_bar": "NUMERIC(7,3)", "voltage_mean_v": "NUMERIC(7,3)",
         "rotation_mean_rpm": "NUMERIC(8,3)", "pieces_produced": "INTEGER"}


def _rule():
    config, issues = SilverConfig.load()
    assert issues == []
    return config.table("telemetry")["imputation"]


def _hour(h):
    return datetime(2025, 6, 1, h, tzinfo=UTC)


def _rows():
    """M1 : 4 heures reçues sur 5 (02 h manque), une température absente ; M2 : 5 heures."""
    rows = []
    for machine, hours, base in (("M1", [0, 1, 3, 4], 40), ("M2", [0, 1, 2, 3, 4], 60)):
        for h in hours:
            rows.append({"machine_id": machine, "timestamp": _hour(h),
                         "temperature_c": Decimal(f"{base + h}.5"), "pressure_bar": Decimal("200.000"),
                         "voltage_mean_v": Decimal("230.000"), "rotation_mean_rpm": Decimal("1500.000"),
                         "pieces_produced": 10, "n_measures": 1, "_bronze_source_hash": "x" * 64,
                         "_bronze_row_number": h, "_bronze_batch_id": RUN, "_silver_run_id": RUN, "_quality": {}})
    rows[1]["temperature_c"] = None          # M1, 01 h : température absente
    rows[2]["_quality"] = {"pressure_bar": ["OUTLIER_CANDIDATE"]}  # marqueur existant, conservé
    return pd.DataFrame(rows)


def test_low_median_is_an_observed_value():
    assert lowMedian([Decimal("46.348"), Decimal("46.349")]) == Decimal("46.348")
    assert lowMedian([3, None, 1, 2]) == 2
    assert lowMedian([None]) is None


def test_missing_value_gets_the_machine_median_and_is_marked():
    rows, imputed, _ = imputeRows(_rows(), _rule(), TYPES, RUN)
    target = rows[(rows.machine_id == "M1") & (rows.timestamp == _hour(1))].iloc[0]
    assert target["temperature_c"] == Decimal("43.5")     # médiane des températures observées de M1 : 40.5, 43.5, 44.5
    assert target["_quality"]["temperature_c"] == ["IMPUTED_MEDIAN"]
    assert bool(target["is_imputed"]) and imputed == 1


def test_missing_hour_is_created_with_median_temperature_and_zeros():
    rows, _, filled = imputeRows(_rows(), _rule(), TYPES, RUN)
    created = rows[(rows.machine_id == "M1") & (rows.timestamp == _hour(2))]
    assert filled == 1 and len(created) == 1
    row = created.iloc[0]
    assert row["temperature_c"] == Decimal("43.5")
    assert (row["pressure_bar"], row["voltage_mean_v"], row["rotation_mean_rpm"], row["pieces_produced"]) == (0, 0, 0, 0)
    assert row["_quality"] == {"_row": ["MISSING_HOUR_FILLED"], "temperature_c": ["IMPUTED_MEDIAN"]}
    assert row["n_measures"] == 0 and row["_bronze_source_hash"] is None and bool(row["is_imputed"])


def test_observed_values_and_existing_markers_are_untouched():
    before = _rows()
    rows, _, _ = imputeRows(before, _rule(), TYPES, RUN)
    observed = rows.iloc[: len(before)]
    assert observed.drop(index=1)["temperature_c"].tolist() == before.drop(index=1)["temperature_c"].tolist()
    assert observed.loc[2, "_quality"] == {"pressure_bar": ["OUTLIER_CANDIDATE"]}
    assert not observed.drop(index=1)["is_imputed"].any()
    assert before.loc[1, "_quality"] == {}  # l'entrée n'est pas modifiée


def test_complete_machine_gets_no_created_hour():
    rows, _, _ = imputeRows(_rows(), _rule(), TYPES, RUN)
    assert len(rows[rows.machine_id == "M2"]) == 5
