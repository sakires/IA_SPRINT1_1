"""Analyse des heures en double de la télémétrie, sur un jeu synthétique."""

import pandas as pd

from indusense.telemetry_duplicates import TelemetryDuplicateAnalysis


def _analysis():
    stamps = pd.to_datetime(["2025-06-01 00:00", "2025-06-01 00:00", "2025-06-01 01:00",
                             "2025-06-01 02:00", "2025-06-01 02:00", "2025-06-01 02:00"], utc=True)
    return TelemetryDuplicateAnalysis(pd.DataFrame({
        "machine_id": ["M1"] * 6,
        "timestamp": stamps,
        "_row_number": [1, 2, 3, 4, 5, 6],
        "temperature_c": [40.00, 40.02, 45.0, 50.0, 50.01, None],
        "pressure_bar": [None, 200.0, 201.0, 202.0, 202.0, 202.0],
        "voltage_mean_v": [230.0, 230.0, 231.0, 232.0, 232.0, 232.0],
        "rotation_mean_rpm": [None, None, 1500.0, 1510.0, 1510.0, 1510.0],
        "pieces_produced": [4, 4, 10, 12, 12, 12],
    }))


def test_groups_and_extra_rows_are_counted():
    summary = _analysis().summary()
    assert summary["groupes en double"] == 2
    assert summary["lignes concernées"] == 5
    assert summary["lignes en trop"] == 3
    assert summary["groupes de 3 lignes et plus"] == 1


def test_dispersion_separates_noise_from_hourly_variation():
    table = _analysis().sensorDispersion()
    temperature = table.loc["temperature_c"]
    assert temperature["groupes à valeurs différentes"] == 2
    assert round(temperature["écart intra-groupe max"], 3) == 0.02
    assert temperature["variation horaire médiane"] == 5.0
    assert table.loc["pieces_produced", "groupes à valeurs différentes"] == 0


def test_partial_and_complete_absences_are_distinguished():
    analysis = _analysis()
    table = analysis.sensorDispersion()
    assert table.loc["pressure_bar", "groupes avec une valeur absente"] == 1
    assert table.loc["rotation_mean_rpm", "groupes entièrement absents"] == 1
    partial = analysis.partialNulls()
    assert set(partial["capteurs"]) == {"pressure_bar", "temperature_c"}


def test_outliers_and_bounds_are_counted():
    from indusense.telemetry_plots import outlierCounts, valuesAtBounds

    data = _analysis().data
    bounds = valuesAtBounds(data, ["pieces_produced"])
    assert bounds.loc["pieces_produced", "max"] == 12 and bounds.loc["pieces_produced", "mesures au max"] == 3
    assert set(outlierCounts(data, ["voltage_mean_v"]).index) == {"M1"}
