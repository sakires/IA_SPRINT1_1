"""Conversion *au mieux* d'une valeur brute vers le type déclaré (bronze hybride).

Trois issues, à ne jamais confondre (guide 02, §5) :

- valeur présente et convertible -> `(valeur, None)` ;
- valeur **absente** (vide ou NULL) -> `(None, None)` : une absence n'est pas une erreur ;
- valeur **illisible** -> `(None, motif)` : le motif est consigné dans `_cast_errors`.

Les horodatages sont **étiquetés** UTC, jamais convertis : une valeur sans fuseau
reçoit l'étiquette UTC déclarée ; une valeur portant un autre décalage est une
erreur, car elle contredit l'horloge du contrat.
"""

import math
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any

from indusense.source import RawValue

CastResult = tuple[Any, str | None]

_TRUE = {"1", "true", "t", "yes", "y"}
_FALSE = {"0", "false", "f", "no", "n"}
_TEXTUAL = frozenset({"IDENTIFIER", "TEXT", "CATEGORY"})


def castValue(type_: str, raw: RawValue) -> CastResult:
    if raw is None or raw.strip() == "":
        return None, None
    if type_ in _TEXTUAL:
        return raw, None  # aucune normalisation en bronze (casse, espaces : silver)
    text = raw.strip()
    try:
        return _CASTERS[type_](text), None
    except (ValueError, InvalidOperation, OverflowError) as error:
        return None, f"{type_.lower()} illisible : {raw!r} ({error})"


def _number(text: str) -> float:
    value = float(Decimal(text))  # Decimal refuse '1,5', 'n/a'…
    if not math.isfinite(value):
        raise ValueError("valeur non finie")
    return value


def _integer(text: str) -> int:
    if not text.lstrip("+-").isdigit():
        raise ValueError("entier attendu")
    return int(text)


def _binary(text: str) -> bool:
    lowered = text.lower()
    if lowered in _TRUE:
        return True
    if lowered in _FALSE:
        return False
    raise ValueError("booléen attendu (0/1, true/false)")


def _timestamptz(text: str) -> datetime:
    value = datetime.fromisoformat(text)
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)  # étiquette, pas conversion
    if value.utcoffset() != timedelta(0):
        raise ValueError(f"décalage {value.utcoffset()} incompatible avec l'horloge UTC déclarée")
    return value


_CASTERS = {
    "NUMBER": _number,
    "INTEGER": _integer,
    "BINARY": _binary,
    "DATE": date.fromisoformat,
    "TIME": time.fromisoformat,
    "TIMESTAMPTZ": _timestamptz,
}
