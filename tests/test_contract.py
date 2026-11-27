"""Forme des contrats : JSON Schema (règle 1)."""

from conftest import edit_contract
from indusense.contract import ContractRepository


def test_repository_contracts_are_well_formed():
    contracts, issues = ContractRepository().loadAll()
    assert issues == []
    assert sorted(c.table for c in contracts) == [
        "bronze.machine", "bronze.maintenance", "bronze.releves_incidents", "bronze.telemetry"]


def test_only_operator_identity_is_sensitive():
    contracts, _ = ContractRepository().loadAll()
    sensitive = {c.file: c.sensitiveColumns for c in contracts if c.sensitiveColumns}
    assert sensitive == {"releves_incidents.yml": ["operator_name", "operator_badge"]}


def test_non_utc_timezone_is_rejected(contract_dir):
    edit_contract(contract_dir, "telemetry.yml", lambda d: d.update(timezone="Europe/Paris"))
    _, issues = ContractRepository(contract_dir).loadAll()
    assert [(i.file, i.location) for i in issues] == [("telemetry.yml", "timezone")]


def test_sensitive_requires_a_textual_type(contract_dir):
    def change(document):
        document["columns"][5]["sensitive"] = True  # severity, INTEGER
    edit_contract(contract_dir, "releves_incidents.yml", change)
    _, issues = ContractRepository(contract_dir).loadAll()
    assert [i.location for i in issues] == ["columns[5].type"]


def test_all_errors_are_reported_not_only_the_first(contract_dir):
    def change(document):
        document["timezone"] = "Europe/Paris"
        document["kind"] = "SILVER"
    edit_contract(contract_dir, "machine.yml", change)
    _, issues = ContractRepository(contract_dir).loadAll()
    assert {i.location for i in issues} == {"timezone", "kind"}


def test_invalid_yaml_is_located(contract_dir):
    (contract_dir / "machine.yml").write_text("version: [1.0\n", encoding="utf-8")
    contracts, issues = ContractRepository(contract_dir).loadAll()
    assert "machine.yml" not in [c.file for c in contracts]
    assert issues[0].location.startswith("ligne ")
