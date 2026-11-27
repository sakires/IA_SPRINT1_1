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
