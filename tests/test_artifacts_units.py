"""Section `transformations` des artefacts (sans base de données)."""

from indusense.artifacts import transformations
from indusense.contract import ContractRepository


def _contract(name):
    return next(c for c in ContractRepository().loadAll()[0] if c.file == name)


def test_every_contract_states_what_was_done_in_bronze():
    for contract in ContractRepository().loadAll()[0]:
        codes = [t["code"] for t in transformations(contract) if t["layer"] == "bronze"]
        assert codes[:4] == ["COPY", "CAST", "LABEL", "HASH"]


def test_sensitive_hashing_is_declared_only_where_it_happens():
    assert any(t["code"] == "SENSITIVE" and t["target"] == ["operator_name", "operator_badge"]
               for t in transformations(_contract("releves_incidents.yml")))
    assert not any(t["code"] == "SENSITIVE" for t in transformations(_contract("telemetry.yml")))


def test_silver_operations_are_declared_not_done():
    silver = [t for t in transformations(_contract("releves_incidents.yml")) if t["layer"] == "silver"]
    assert {t["code"] for t in silver} == {"MERGE", "DEL", "NORM"}
    assert all("exécutée en silver" in t["detail"] for t in silver)


def test_timestamps_are_labelled_not_converted():
    label = next(t for t in transformations(_contract("telemetry.yml")) if t["code"] == "LABEL")
    assert label["target"] == ["timestamp"] and "jamais convertie" in label["detail"]
