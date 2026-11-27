"""Empreintes : fichier source, colonnes sensibles, ligne."""

import hashlib
import hmac
import json
from collections.abc import Sequence
from pathlib import Path

from indusense.source import RawValue

CHECKSUM_RULE = "v1"
"""Version de la règle de `_row_checksum`, notée dans le registre des lots."""


def sha256File(path: str | Path) -> str:
    """SHA-256 des **octets** du fichier, et non du texte décodé."""
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


class MissingSaltError(RuntimeError):
    """Sel absent ou vide : le hachage des colonnes sensibles est refusé."""


def hashSensitive(raw: RawValue, salt: str) -> RawValue:
    """Empreinte d'une valeur sensible : HMAC-SHA-256 à clé `salt`, en hexadécimal (64 caractères).

    - salée : sans le sel, impossible de retrouver la valeur en hachant toutes les valeurs candidates ;
    - stable : même valeur et même sel donnent la même empreinte (comptages et jointures restent possibles) ;
    - une valeur absente (NULL ou vide) reste telle quelle : une absence n'est pas une donnée.
    """
    if not salt or not salt.strip():
        raise MissingSaltError("sel vide : hachage refusé")
    if raw is None or raw.strip() == "":
        return raw
    return hmac.new(salt.encode("utf-8"), raw.encode("utf-8"), hashlib.sha256).hexdigest()


def rowChecksum(values: Sequence[RawValue]) -> str:
    """`_row_checksum`, règle v1 : SHA-256 des champs sources, dans l'ordre du contrat.

    Les valeurs sont sérialisées en **tableau JSON** : chaque champ est délimité et
    échappé, donc `["a,b", "c"]` et `["a", "b,c"]` ne se confondent pas, et un NULL
    SQL (`null`) reste distinct d'une chaîne vide (`""`). Les colonnes sensibles
    sont passées **déjà hachées** : aucune empreinte ne dérive d'un nom en clair.
    """
    canonical = json.dumps(list(values), ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()
