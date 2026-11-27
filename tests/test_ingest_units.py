"""Conversion, hachage et préparation des lignes (sans base de données)."""

import uuid
from datetime import UTC, date, datetime, time

import pytest

from indusense.bronze_writer import BatchRecord
from indusense.casting import castValue
from indusense.contract import ContractRepository
from indusense.hashing import MissingSaltError, hashSensitive, rowChecksum
from indusense.ingest import BronzeIngestor, checkSalt
from indusense.source import RawRow

SALT = "sel-de-test"


# -- conversion ------------------------------------------------------------------

@pytest.mark.parametrize("type_, raw, expected", [
    ("NUMBER", "46.348", 46.348),
    ("INTEGER", "-4", -4),
    ("BINARY", "1", True),
    ("BINARY", "0", False),
    ("DATE", "2025-06-01", date(2025, 6, 1)),
    ("TIME", "05:42", time(5, 42)),
    ("TIMESTAMPTZ", "2025-06-01 00:00:00", datetime(2025, 6, 1, tzinfo=UTC)),
    ("TEXT", "  Garde Les Espaces ", "  Garde Les Espaces "),
])
def test_convertible_values(type_, raw, expected):
    assert castValue(type_, raw) == (expected, None)


@pytest.mark.parametrize("raw", ["", "   ", None])
def test_absent_value_is_not_an_error(raw):
    assert castValue("NUMBER", raw) == (None, None)


@pytest.mark.parametrize("type_, raw", [
    ("NUMBER", "1,5"), ("NUMBER", "n/a"), ("NUMBER", "inf"), ("INTEGER", "4.0"),
    ("BINARY", "peut-être"), ("DATE", "01/06/2025"), ("TIMESTAMPTZ", "2025-06-01 00:00:00+02:00"),
])
def test_unreadable_value_gives_null_and_a_reason(type_, raw):
    value, error = castValue(type_, raw)
    assert value is None and error and repr(raw) in error


# -- hachage des colonnes sensibles ---------------------------------------------------

def test_same_value_gives_same_hash_and_different_values_differ():
    assert hashSensitive("OP1002", SALT) == hashSensitive("OP1002", SALT)
    assert hashSensitive("OP1002", SALT) != hashSensitive("OP1003", SALT)
    assert len(hashSensitive("OP1002", SALT)) == 64


def test_hash_depends_on_the_salt():
    assert hashSensitive("OP1002", SALT) != hashSensitive("OP1002", "autre-sel")


@pytest.mark.parametrize("salt", ["", "   ", None])
def test_empty_salt_is_refused(salt):
    with pytest.raises(MissingSaltError):
        hashSensitive("OP1002", salt)


@pytest.mark.parametrize("raw", ["", None])
def test_absent_sensitive_value_stays_absent(raw):
    assert hashSensitive(raw, SALT) == raw


def test_load_is_refused_without_salt():
    incidents = next(c for c in ContractRepository().loadAll()[0] if c.file == "releves_incidents.yml")
    with pytest.raises(MissingSaltError, match="INDUSENSE_HASH_SALT"):
        checkSalt(incidents, "")


# -- empreinte de ligne ------------------------------------------------------------------

def test_identical_rows_have_the_same_checksum():
    assert rowChecksum(["a", "1"]) == rowChecksum(["a", "1"])


def test_one_character_changes_the_checksum():
    assert rowChecksum(["a", "1"]) != rowChecksum(["a", "2"])


def test_field_boundaries_are_not_ambiguous():
    assert rowChecksum(["a,b", "c"]) != rowChecksum(["a", "b,c"])


def test_null_and_empty_string_differ():
    assert rowChecksum([None]) != rowChecksum([""])


# -- préparation d'une ligne bronze -----------------------------------------------------

def _prepare(values: dict) -> dict:
    incidents = next(c for c in ContractRepository().loadAll()[0] if c.file == "releves_incidents.yml")
    record = BatchRecord(uuid.uuid4(), "releves_incidents.yml", "CSV", "bronze.releves_incidents",
                         "Datas/releves_incidents.csv", "0" * 64, "1" * 64, "v1", "RUNNING", datetime.now(UTC))
    full = {c["source_name"]: "0" for c in incidents.columns} | values
    counters = {"read": 0, "cast_errors": 0}
    rows = list(BronzeIngestor(writer=None, salt=SALT).prepare(
        incidents, [RawRow(1, full)], record, datetime.now(UTC), counters))
    return rows[0] | {"_counters": counters}


def test_sensitive_columns_never_reach_the_row_in_clear():
    row = _prepare({"operator_name": "Lucas Bernard", "operator_badge": "OP1002"})
    assert row["operator_name_raw"] == row["operator_name"] == hashSensitive("Lucas Bernard", SALT)
    assert row["operator_badge"] == hashSensitive("OP1002", SALT)
    assert "Lucas" not in str(row)


def test_checksum_is_computed_on_hashed_values():
    a = _prepare({"operator_name": "Lucas Bernard"})
    b = _prepare({"operator_name": "Hugo Thomas"})
    assert a["_row_checksum"] != b["_row_checksum"]
    assert a["_row_checksum"] == _prepare({"operator_name": "Lucas Bernard"})["_row_checksum"]


def test_cast_error_is_recorded_without_losing_the_raw_value():
    row = _prepare({"severity": "grave"})
    assert row["severity_raw"] == "grave" and row["severity"] is None
    assert "severity" in row["_cast_errors"]
    assert row["_counters"] == {"read": 1, "cast_errors": 1}
