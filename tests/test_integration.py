"""Invariants de données, de bout en bout, dans une base PostgreSQL jetable (guide 02, étape 6).

Chaque test vérifie une propriété de la donnée, pas un détail de code :
volume, fidélité, complétude, idempotence, seuil, pseudonymisation, doublons.
"""

import shutil

import pytest
from sqlalchemy import text

from conftest import REAL_DUMP, requires_real_data
from indusense.artifacts import BronzeArtifacts
from indusense.bronze_writer import BronzeWriter
from indusense.hashing import MissingSaltError, hashSensitive, sha256File
from indusense.ingest import BronzeIngestor, CastThresholdExceeded
from indusense.source_probe import SourceInspector
from indusense.validation import ContractValidator

pytestmark = [pytest.mark.integration, requires_real_data]

TEST_SALT = "sel-de-test-jamais-utilise-en-production"
EXPECTED = {"machine": 15, "maintenance": 115, "releves_incidents": 1245, "telemetry": 135626}


def _scalar(engine, sql, **params):
    with engine.connect() as conn:
        return conn.execute(text(sql), params).scalar_one()


@pytest.fixture(scope="module")
def loaded(test_database, tmp_path_factory):
    result = ContractValidator().validate()
    assert result.ok, [str(i) for i in result.issues]
    contracts = {c.document["target"]["table"]: c for c in result.contracts}
    writer = BronzeWriter(test_database, result.contracts)
    ingestor = BronzeIngestor(writer, TEST_SALT)
    outcomes = {name: ingestor.run(c) for name, c in contracts.items()}
    artifacts = BronzeArtifacts(test_database, writer, tmp_path_factory.mktemp("artifacts"))
    return test_database, ingestor, artifacts, contracts, outcomes


def _rows_of(engine, contract, columns):
    """Valeurs stockées pour les lignes du fichier source réel, dans l'ordre de la source."""
    source_hash = sha256File(contract.sourceSpec().path)
    with engine.connect() as conn:
        return [tuple(r) for r in conn.execute(text(
            f"SELECT {', '.join(columns)} FROM {contract.table} WHERE _source_hash = :h ORDER BY _row_number"),
            {"h": source_hash})]


# -- volume ----------------------------------------------------------------------------

def test_every_source_row_is_in_bronze(loaded):
    engine, _, _, contracts, outcomes = loaded
    for name, contract in contracts.items():
        assert outcomes[name].status == "SUCCESS"
        assert outcomes[name].batch.records_inserted == EXPECTED[name]
        assert len(_rows_of(engine, contract, ["_row_number"])) == EXPECTED[name]


# -- fidélité ----------------------------------------------------------------------------

def test_raw_column_is_identical_to_the_source(loaded):
    engine, _, _, contracts, _ = loaded
    inspector = SourceInspector()
    for contract in contracts.values():
        plain = [c for c in contract.columns if not c.get("sensitive")]
        source = [tuple(row.values[c["source_name"]] for c in plain)
                  for row in inspector.readRows(contract.sourceSpec())]
        assert _rows_of(engine, contract, [f"{c['target_name']}_raw" for c in plain]) == source, contract.file


# -- pseudonymisation -------------------------------------------------------------------

def test_sensitive_columns_hold_the_salted_hash_of_the_source(loaded):
    engine, _, _, contracts, _ = loaded
    incidents = contracts["releves_incidents"]
    source = [(hashSensitive(r.values["operator_name"], TEST_SALT), hashSensitive(r.values["operator_badge"], TEST_SALT))
              for r in SourceInspector().readRows(incidents.sourceSpec())]
    assert _rows_of(engine, incidents, ["operator_name_raw", "operator_badge"]) == source


def test_no_operator_identity_reaches_the_database_in_clear(loaded):
    engine, _, _, contracts, _ = loaded
    incidents = contracts["releves_incidents"]
    rows = list(SourceInspector().readRows(incidents.sourceSpec()))
    names = {r.values["operator_name"] for r in rows}
    badges = {r.values["operator_badge"] for r in rows}
    with engine.connect() as conn:
        stored = conn.execute(text(
            "SELECT operator_name_raw, operator_name, operator_badge_raw, operator_badge FROM bronze.releves_incidents")).all()
        checksums = set(conn.execute(text("SELECT _row_checksum FROM bronze.releves_incidents")).scalars())
    values = {v for row in stored for v in row}
    assert not values & (names | badges)
    assert all(len(v) == 64 for v in values if v)
    assert checksums  # l'empreinte de ligne ne dérive pas d'un nom en clair : voir test_ingest_units


def test_load_without_salt_is_refused_and_writes_nothing(loaded):
    engine, _, _, contracts, _ = loaded
    before = _scalar(engine, "SELECT count(*) FROM bronze.ingestion_batches_log")
    ingestor = BronzeIngestor(BronzeWriter(engine, contracts.values()), salt="")
    with pytest.raises(MissingSaltError):
        ingestor.run(contracts["releves_incidents"], force=True)
    assert _scalar(engine, "SELECT count(*) FROM bronze.ingestion_batches_log") == before


# -- complétude -----------------------------------------------------------------------------

def test_typed_null_means_blank_source(loaded):
    engine, _, _, contracts, _ = loaded
    for contract in contracts.values():
        for column in contract.columns:
            target = column["target_name"]
            mismatches = _scalar(engine, f"""
                SELECT count(*) FROM {contract.table}
                WHERE ({target} IS NULL) <> ({target}_raw IS NULL OR trim({target}_raw) = '')""")
            assert mismatches == 0, f"{contract.table}.{target}"


def test_no_cast_error_on_the_reference_dataset(loaded):
    engine, _, _, contracts, _ = loaded
    for contract in contracts.values():
        assert _scalar(engine, f"SELECT count(*) FROM {contract.table} WHERE _cast_errors <> '{{}}'::jsonb") == 0


# -- idempotence -------------------------------------------------------------------------------

def test_replaying_duplicates_nothing(loaded):
    engine, ingestor, _, contracts, _ = loaded
    counts = {n: _scalar(engine, f"SELECT count(*) FROM {c.table}") for n, c in contracts.items()}
    for name, contract in contracts.items():
        assert ingestor.run(contract).status == "SKIPPED"
        forced = ingestor.run(contract, force=True)
        assert forced.status == "SUCCESS" and forced.batch.records_inserted == 0
    assert counts == {n: _scalar(engine, f"SELECT count(*) FROM {c.table}") for n, c in contracts.items()}


# -- seuil ------------------------------------------------------------------------------------------

def test_cast_error_beyond_threshold_rolls_back(loaded, tmp_path):
    engine, ingestor, _, contracts, _ = loaded
    broken = tmp_path / "machine.sql"
    broken.write_text(REAL_DUMP.read_text(encoding="utf-8").replace("'MACH-01', '", "'MACH-01', 'pas une date", 1),
                      encoding="utf-8")
    machine = contracts["machine"]
    machine.document["source"]["path"] = str(broken)  # chemin absolu : il remplace la racine
    try:
        with pytest.raises(CastThresholdExceeded):
            ingestor.run(machine)
    finally:
        machine.document["source"]["path"] = "Datas/machine.sql"
    broken_hash = sha256File(broken)
    assert _scalar(engine, "SELECT count(*) FROM bronze.machine WHERE _source_hash = :h", h=broken_hash) == 0
    assert _scalar(engine, "SELECT status FROM bronze.ingestion_batches_log WHERE source_hash = :h", h=broken_hash) == "FAILED"


# -- doublons ------------------------------------------------------------------------------------------

def test_known_conflicts_of_telemetry_are_counted(loaded):
    engine, _, artifacts, contracts, outcomes = loaded
    facts = artifacts.collect(contracts["telemetry"], outcomes["telemetry"].batch)
    assert facts["natural_key"]["repeated_keys"] == 1340
    assert facts["natural_key"]["extra_rows"] == 1346
    assert facts["checksums"]["repeated_in_file"] == 0


def test_same_rows_in_another_file_are_detected_across_batches(loaded, tmp_path):
    """Un autre fichier aux mêmes lignes : nouveau lot, lignes en double repérées, rien n'est supprimé."""
    engine, ingestor, artifacts, contracts, _ = loaded
    copy = tmp_path / "machine.sql"
    shutil.copyfile(REAL_DUMP, copy)
    with copy.open("a", encoding="utf-8") as handle:
        handle.write("\n-- meme contenu, autre fichier\n")
    machine = contracts["machine"]
    machine.document["source"]["path"] = str(copy)
    try:
        outcome = ingestor.run(machine)
    finally:
        machine.document["source"]["path"] = "Datas/machine.sql"
    assert outcome.status == "SUCCESS" and outcome.batch.records_inserted == 15
    facts = artifacts.collect(machine, outcome.batch)
    assert facts["checksums"]["shared_with_other_files"] == 15


# -- artefacts ------------------------------------------------------------------------------------------

def test_artifacts_are_complete_and_never_show_an_identity(loaded):
    _, _, artifacts, contracts, outcomes = loaded
    incidents = contracts["releves_incidents"]
    paths = artifacts.write(incidents, outcomes["releves_incidents"].batch)
    assert set(paths) == {"report.json", "dictionary.json", "manifest.json", "portrait.md", "questions.md", "reception.md"}
    content = " ".join(p.read_text(encoding="utf-8") for p in paths.values())
    rows = list(SourceInspector().readRows(incidents.sourceSpec()))
    assert not any(r.values["operator_name"] in content for r in rows)
    assert not any(r.values["comment"] in content for r in rows if len(r.values["comment"]) > 8)
    assert '"transformations"' in paths["report.json"].read_text(encoding="utf-8")
