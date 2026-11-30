"""Configuration du générateur silver : forme, cohérence avec le bronze, marqueurs."""

import pandas as pd
import yaml

from indusense.silver_config import SILVER_CONFIG, SilverConfig


def _write(tmp_path, change):
    document = yaml.safe_load(SILVER_CONFIG.read_text(encoding="utf-8"))
    change(document)
    path = tmp_path / "silver.yml"
    path.write_text(yaml.safe_dump(document, allow_unicode=True, sort_keys=False), encoding="utf-8")
    return path


def test_repository_config_is_valid():
    config, issues = SilverConfig.load()
    assert issues == []
    assert config.table("telemetry")["deduplication"]["strategy"] == "FIRST"
    assert config.table("releves_incidents")["drop_columns"] == ["operator_name", "operator_badge"]


def test_unknown_sensor_is_rejected(tmp_path):
    def change(document):
        document["tables"]["telemetry"]["sensors"]["vibration"] = {"unit": "MM_S", "range": {"min": None, "max": None},
                                                                   "saturation_values": []}
    config, issues = SilverConfig.load(_write(tmp_path, change))
    assert config is None
    assert [i.location for i in issues] == ["tables.telemetry.sensors.vibration"]


def test_unit_must_match_the_bronze_contract(tmp_path):
    config, issues = SilverConfig.load(_write(tmp_path, lambda d: d["tables"]["telemetry"]["sensors"]["pressure_bar"]
                                              .update(unit="PSI")))
    assert [i.location for i in issues] == ["tables.telemetry.sensors.pressure_bar.unit"]


def test_unknown_dedup_strategy_is_rejected(tmp_path):
    config, issues = SilverConfig.load(_write(tmp_path, lambda d: d["tables"]["telemetry"]["deduplication"]
                                              .update(strategy="LAST")))
    assert config is None and issues[0].location == "tables.telemetry.deduplication.strategy"


def test_flags_mark_without_changing_values():
    config, _ = SilverConfig.load()
    data = pd.DataFrame({
        "machine_id": ["M1"] * 5,
        "temperature_c": [40.0, 41.0, 80.0, 81.0, None],
        "pressure_bar": [200.0, 160.0, 159.0, 200.0, 200.0],
        "voltage_mean_v": [230.0] * 5,
        "rotation_mean_rpm": [1500.0, 1900.0, 1500.0, 1500.0, 1500.0],
        "pieces_produced": [10, 50, 60, 0, 5],
    })
    before = data.copy()
    flags = config.flags(data, {"pieces_produced": pd.Series({"M1": 50})})
    assert flags[("temperature_c", "SATURATED")].tolist() == [False, False, True, False, False]
    assert flags[("temperature_c", "OUT_OF_RANGE")].tolist() == [False, False, False, True, False]
    assert flags[("pressure_bar", "OUT_OF_RANGE")].tolist() == [False, False, True, False, False]
    assert flags[("rotation_mean_rpm", "SATURATED")].tolist() == [False, True, False, False, False]
    assert flags[("pieces_produced", "OUT_OF_RANGE")].tolist() == [False, False, True, False, False]
    pd.testing.assert_frame_equal(data, before)


def test_tables_are_built_after_the_tables_they_reference(tmp_path):
    def change(document):
        tables = document["tables"]
        document["tables"] = {"telemetry": tables["telemetry"], **{k: v for k, v in tables.items() if k != "telemetry"}}
    config, issues = SilverConfig.load(_write(tmp_path, change))
    assert [i.location for i in issues] == ["tables.telemetry.references[0].table"]


def test_unknown_domain_column_is_rejected(tmp_path):
    config, issues = SilverConfig.load(_write(tmp_path, lambda d: d["tables"]["machine"]["domains"].update(colour=["red"])))
    assert [i.location for i in issues] == ["tables.machine.domains.colour"]
