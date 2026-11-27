"""Validation des contrats : règles 2 à 11, avant toute écriture."""

from conftest import edit_contract, requires_real_data
from indusense.contract import ContractRepository
from indusense.personal_data import mask
from indusense.validation import ContractValidator


def _validate(directory, check_sources=True):
    return ContractValidator(ContractRepository(directory)).validate(check_sources)


def _rules(result):
    return sorted({(i.file, i.rule) for i in result.issues})


@requires_real_data
def test_repository_contracts_are_valid_against_real_sources():
    result = ContractValidator().validate()
    assert result.ok, [str(i) for i in result.issues]
    assert len(result.contracts) == 4


def test_duplicate_target_name_is_rejected(contract_dir):
    edit_contract(contract_dir, "machine.yml", lambda d: d["columns"][1].update(target_name="machine_code"))
    assert ("machine.yml", 2) in _rules(_validate(contract_dir, check_sources=False))


def test_derived_column_on_unknown_column_is_rejected(contract_dir):
    edit_contract(contract_dir, "releves_incidents.yml",
                  lambda d: d["derived_columns"][0].update(operate_on_columns=["date", "nowhere"]))
    assert ("releves_incidents.yml", 3) in _rules(_validate(contract_dir, check_sources=False))


def test_mirror_collision_is_rejected(contract_dir):
    edit_contract(contract_dir, "machine.yml", lambda d: d["columns"][1].update(target_name="machine_code_raw"))
    assert ("machine.yml", 4) in _rules(_validate(contract_dir, check_sources=False))


def test_unknown_natural_key_is_rejected(contract_dir):
    edit_contract(contract_dir, "machine.yml", lambda d: d["target"].update(natural_key=["ghost"]))
    assert ("machine.yml", 5) in _rules(_validate(contract_dir, check_sources=False))


def test_incompatible_silver_type_is_rejected(contract_dir):
    edit_contract(contract_dir, "machine.yml", lambda d: d["columns"][1].update(silver_type="TIMESTAMPTZ"))
    assert ("machine.yml", 6) in _rules(_validate(contract_dir, check_sources=False))


def test_two_contracts_cannot_write_the_same_table(contract_dir):
    edit_contract(contract_dir, "maintenance.yml", lambda d: d["target"].update(table="machine"))
    assert ("maintenance.yml", 10) in _rules(_validate(contract_dir, check_sources=False))


@requires_real_data
def test_unknown_column_names_column_and_file_with_suggestion(contract_dir):
    edit_contract(contract_dir, "maintenance.yml", lambda d: d["columns"][8].update(source_name="duration_hour"))
    issues = [i for i in _validate(contract_dir).issues if i.rule == 7]
    assert len(issues) == 1
    assert "'duration_hour' absente de machine.sql:maintenance" in issues[0].message
    assert "Vouliez-vous dire 'duration_hours'" in issues[0].message


@requires_real_data
def test_ddl_only_column_is_rejected(contract_dir):
    def change(document):
        document["columns"].append({"source_name": "is_active", "target_name": "is_active",
                                    "type": "BINARY", "silver_type": "BOOLEAN"})
    edit_contract(contract_dir, "machine.yml", change)
    issues = [i for i in _validate(contract_dir).issues if i.rule == 8]
    assert [i.location for i in issues] == ["columns[8].source_name"]


@requires_real_data
def test_wrong_row_delimiter_is_rejected(contract_dir):
    edit_contract(contract_dir, "telemetry.yml", lambda d: d["source"].update(row_delimiter="\n"))
    assert ("telemetry.yml", 7) in _rules(_validate(contract_dir))


@requires_real_data
def test_personal_data_outside_sensitive_columns_blocks(contract_dir):
    edit_contract(contract_dir, "releves_incidents.yml", lambda d: d["columns"][3].pop("sensitive"))
    result = _validate(contract_dir)
    issues = [i for i in result.issues if i.rule == 11]
    assert issues and {i.location for i in issues} == {"columns[3]"}
    assert "releves_incidents.yml" not in [c.file for c in result.contracts]


@requires_real_data
def test_scan_report_never_shows_a_name_in_clear():
    result = ContractValidator().validate()
    examples = " ".join(f.examples[0] for f in result.scans["releves_incidents.yml"].findings if f.examples)
    assert "***" in examples and "Bernard" not in examples


def test_mask_keeps_the_shape_only():
    assert mask("Lucas Bernard") == "L*** B***"
