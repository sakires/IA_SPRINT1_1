"""Types du contrat : compatibilité entre `type` et `silver_type`."""

import re

# Type PostgreSQL de la colonne typée `<col>` en bronze ; la valeur d'origine est dans `<col>_raw`.
BRONZE_TYPED_COLUMN: dict[str, str] = {
    "IDENTIFIER": "TEXT",
    "TEXT": "TEXT",
    "CATEGORY": "TEXT",
    "NUMBER": "DOUBLE PRECISION",
    "INTEGER": "BIGINT",
    "BINARY": "BOOLEAN",
    "DATE": "DATE",
    "TIME": "TIME",
    "TIMESTAMPTZ": "TIMESTAMPTZ",
}

_VARCHAR = r"VARCHAR\(\d+\)"
_NUMERIC = r"NUMERIC(\(\d+(,\s*\d+)?\))?"

SILVER_COMPATIBILITY: dict[str, tuple[str, ...]] = {
    "IDENTIFIER": (_VARCHAR, "TEXT", "INTEGER", "BIGINT"),
    "TEXT": ("TEXT", _VARCHAR),
    "CATEGORY": (_VARCHAR, "TEXT"),
    "NUMBER": (_NUMERIC, "DOUBLE PRECISION", "REAL"),
    "INTEGER": ("SMALLINT", "INTEGER", "BIGINT"),
    "BINARY": ("BOOLEAN", "SMALLINT"),
    "DATE": ("DATE",),
    "TIME": ("TIME",),
    "TIMESTAMPTZ": ("TIMESTAMPTZ",),
}


def silverTypeIsCompatible(type_: str, silver_type: str) -> bool:
    normalized = re.sub(r"\s+", " ", silver_type.strip().upper())
    return any(re.fullmatch(pattern, normalized) for pattern in SILVER_COMPATIBILITY.get(type_, ()))
