"""Schéma physique du bronze, dérivé des contrats (sans base de données)."""

from indusense.bronze_tables import REGISTRY_TABLE, buildMetadata
from indusense.validation import ContractValidator

TECHNICAL = ["_batch_id", "_source_file", "_source_hash", "_row_number", "_ingested_at", "_cast_errors", "_row_checksum"]


def _metadata():
    result = ContractValidator().validate(check_sources=False)
    assert result.ok
    return result.contracts, buildMetadata(result.contracts)


def test_one_table_per_contract_plus_the_registry():
    contracts, metadata = _metadata()
    expected = {c.table for c in contracts} | {f"bronze.{REGISTRY_TABLE}"}
    assert set(metadata.tables) == expected


def test_each_source_column_has_a_raw_mirror_and_a_typed_column():
    contracts, metadata = _metadata()
    for contract in contracts:
        table = metadata.tables[contract.table]
        expected = [name for c in contract.columns for name in (f"{c['target_name']}_raw", c["target_name"])]
        assert [c.name for c in table.columns] == expected + TECHNICAL


def test_raw_columns_are_text_and_nullable():
    contracts, metadata = _metadata()
    for contract in contracts:
        table = metadata.tables[contract.table]
        for column in contract.columns:
            raw = table.c[f"{column['target_name']}_raw"]
            assert str(raw.type) == "TEXT" and raw.nullable


def test_primary_key_is_source_hash_and_row_number():
    contracts, metadata = _metadata()
    for contract in contracts:
        assert [c.name for c in metadata.tables[contract.table].primary_key] == ["_source_hash", "_row_number"]


def test_row_checksum_is_indexed_but_not_unique():
    """Les doublons sont repérés, pas interdits : le bronze garde toutes les lignes."""
    contracts, metadata = _metadata()
    for contract in contracts:
        indexes = [i for i in metadata.tables[contract.table].indexes if [c.name for c in i.columns] == ["_row_checksum"]]
        assert len(indexes) == 1 and not indexes[0].unique


def test_sensitive_columns_are_documented_as_hashed():
    _, metadata = _metadata()
    table = metadata.tables["bronze.releves_incidents"]
    assert "HMAC-SHA-256" in table.c["operator_name_raw"].comment
    assert "HMAC-SHA-256" in table.c["operator_badge"].comment
    assert "HMAC" not in table.c["comment_raw"].comment
