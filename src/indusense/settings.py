"""Paramètres du projet, lus depuis l'environnement (fichier `.env`)."""

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[2]
CONFIG_DIR = PROJECT_ROOT / "config" / "bronze"
SCHEMA_PATH = PROJECT_ROOT / "config" / "schema" / "bronze.schema.json"


@dataclass(frozen=True)
class Settings:
    """Connexion à PostgreSQL. Le mot de passe n'apparaît jamais à l'affichage."""

    host: str
    port: int
    name: str
    user: str
    password: str = field(repr=False)

    @classmethod
    def fromEnv(cls, env_file: str | Path = PROJECT_ROOT / ".env") -> "Settings":
        load_dotenv(env_file)
        missing = [k for k in ("DB_NAME", "DB_USER", "DB_PASSWORD") if not os.getenv(k)]
        if missing:
            raise ValueError(f"variables manquantes dans {env_file}: {', '.join(missing)}")
        return cls(
            host=os.getenv("DB_HOST", "127.0.0.1"),
            port=int(os.getenv("DB_PORT", "5432")),
            name=os.environ["DB_NAME"],
            user=os.environ["DB_USER"],
            password=os.environ["DB_PASSWORD"],
        )

    @property
    def url(self) -> str:
        return f"postgresql+psycopg://{self.user}:{self.password}@{self.host}:{self.port}/{self.name}"


def hashSaltFromEnv(env_file: str | Path = PROJECT_ROOT / ".env") -> str | None:
    """Sel des colonnes `sensitive` (`INDUSENSE_HASH_SALT`), lu dans `.env`, jamais versionné."""
    load_dotenv(env_file)
    return os.getenv("INDUSENSE_HASH_SALT")
