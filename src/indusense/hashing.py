"""Empreintes SHA-256."""

import hashlib
from pathlib import Path


def sha256File(path: str | Path) -> str:
    """SHA-256 des **octets** du fichier, et non du texte décodé."""
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()
