import shutil
from pathlib import Path

import pytest
import yaml

from indusense.settings import CONFIG_DIR, PROJECT_ROOT

DATAS = PROJECT_ROOT / "Datas"
REAL_DUMP = DATAS / "machine.sql"
requires_real_data = pytest.mark.skipif(
    not (DATAS / "telemetry.csv").is_file(), reason="données réelles absentes de Datas/")


@pytest.fixture
def contract_dir(tmp_path) -> Path:
    """Copie des contrats réels, modifiable par le test."""
    target = tmp_path / "bronze"
    shutil.copytree(CONFIG_DIR, target)
    return target


def edit_contract(directory: Path, name: str, change) -> None:
    """Applique `change(document)` au contrat `name` du dossier."""
    path = directory / name
    document = yaml.safe_load(path.read_text(encoding="utf-8"))
    change(document)
    path.write_text(yaml.safe_dump(document, allow_unicode=True, sort_keys=False), encoding="utf-8")


@pytest.fixture
def mini_dump(tmp_path) -> Path:
    path = tmp_path / "mini.sql"
    path.write_text(
        "BEGIN;\n"
        "CREATE TABLE t (id INTEGER PRIMARY KEY, label TEXT, at TIMESTAMPTZ, val NUMERIC, created_at TIMESTAMPTZ DEFAULT NOW());\n"
        "INSERT INTO t (id, label, at, val) VALUES\n"
        "  (1, 'virgule, et (parenthese)', '2025-01-01 00:00:00+00', 1.5),\n"
        "  (2, NULL, '2025-01-02 00:00:00+00', -2),\n"
        "  (3, 'c''est', '2025-01-03 00:00:00+00', 3)\n"
        "ON CONFLICT (id) DO UPDATE SET label = EXCLUDED.label;\n"
        "CREATE TABLE empty_t (id INTEGER);\n"
        "COMMIT;\n",
        encoding="utf-8",
    )
    return path


# -- base PostgreSQL jetable ---------------------------------------------------------

def throwawayDatabase():
    """Crée une base vide, y applique les migrations Alembic, la supprime à la fin.

    La base de travail `indusense_db` n'est jamais touchée.
    """
    import dataclasses
    import os
    import uuid

    import psycopg
    from alembic import command
    from alembic.config import Config
    from sqlalchemy import create_engine

    from indusense.settings import Settings

    admin = Settings.fromEnv()
    name = f"indusense_test_{os.getpid()}_{uuid.uuid4().hex[:6]}"

    def connect():
        return psycopg.connect(host=admin.host, port=admin.port, dbname=admin.name, user=admin.user,
                               password=admin.password, autocommit=True, connect_timeout=3)

    try:
        conn = connect()
    except psycopg.OperationalError as error:
        pytest.skip(f"PostgreSQL injoignable ({admin}) : {error}")
    with conn:
        conn.execute(f'CREATE DATABASE "{name}"')
    engine = create_engine(dataclasses.replace(admin, name=name).url)
    try:
        config = Config(str(PROJECT_ROOT / "alembic.ini"))
        with engine.begin() as connection:
            config.attributes["connection"] = connection
            command.upgrade(config, "head")
        yield engine
    finally:
        engine.dispose()
        with connect() as conn:
            conn.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')


@pytest.fixture(scope="session")
def test_database():
    """Base jetable des tests bronze."""
    yield from throwawayDatabase()


@pytest.fixture(scope="module")
def silver_database():
    """Base jetable propre aux tests silver : les tests bronze y ajoutent des fichiers de test."""
    yield from throwawayDatabase()
