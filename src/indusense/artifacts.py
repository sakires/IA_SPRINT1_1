"""Artefacts d'un lot bronze, calculés depuis la base (consigne 01 étape 6, consigne 14 §1).

Pour un lot `SUCCESS`, dans `artifacts/ingestion/bronze/<YYYYMMDD>/<table>_<HHMMSS>/` :

| Fichier | Contenu |
| ------- | ------- |
| `report.json` | rapport d'ingestion : volumes, erreurs de conversion, statut, **transformations** |
| `dictionary.json` | dictionnaire de données : une entrée par colonne, plus `derived_columns` et **transformations** |
| `manifest.json` | manifeste de lot : d'où viennent les lignes, peut-on refaire l'ingestion ? |
| `portrait.md` | portrait du bronze : où sont les zones d'incertitude ? |
| `questions.md` | registre des questions au métier : que ne pouvons-nous pas décider seuls ? |
| `reception.md` | bilan de réception : l'entrée est-elle assez documentée pour commencer le silver ? |

Les statistiques portent sur les lignes du **fichier** chargé (`_source_hash`) : un
rejeu avec un contrat modifié n'insère rien, mais décrit toujours les mêmes lignes.
Aucune valeur sensible ni aucun texte libre n'est recopié dans les artefacts.
"""

import json
from dataclasses import asdict
from datetime import date, datetime, time
from decimal import Decimal
from pathlib import Path
from typing import Any

from sqlalchemy import Engine, Integer, case, cast, func, literal, null, select

from indusense.bronze_writer import BatchRecord, BronzeWriter
from indusense.contract import Contract
from indusense.hashing import CHECKSUM_RULE
from indusense.settings import PROJECT_ROOT

ARTIFACTS_DIR = PROJECT_ROOT / "artifacts" / "ingestion" / "bronze"
ORDERED_TYPES = frozenset({"NUMBER", "INTEGER", "DATE", "TIME", "TIMESTAMPTZ"})
MAX_EXAMPLES = 3


def transformations(contract: Contract) -> list[dict[str, Any]]:
    """Ce qui a été fait à la donnée en bronze, et ce qui est déclaré pour le silver, en clair."""
    columns = contract.columns
    done = [
        {"code": "COPY", "layer": "bronze", "target": [f"{c['target_name']}_raw" for c in columns],
         "detail": "valeur d'origine recopiée telle quelle en TEXT (vide CSV -> '', NULL SQL -> NULL)"},
        {"code": "CAST", "layer": "bronze", "target": [c["target_name"] for c in columns],
         "detail": "conversion au mieux vers le type déclaré ; échec -> NULL typé + motif dans _cast_errors ; "
                   "aucune normalisation des textes"},
        {"code": "LABEL", "layer": "bronze",
         "target": [c["target_name"] for c in columns if c["type"] in ("TIMESTAMPTZ", "TIME")],
         "detail": f"horloge {contract.document['timezone']} déclarée : étiquetée, jamais convertie ; "
                   "un décalage différent est une erreur de conversion"},
        {"code": "HASH", "layer": "bronze", "target": ["_row_checksum"],
         "detail": f"règle {CHECKSUM_RULE} : SHA-256 du tableau JSON des champs sources, dans l'ordre du contrat, "
                   "colonnes sensitive déjà hachées"},
    ]
    if contract.sensitiveColumns:
        done.append({"code": "SENSITIVE", "layer": "bronze", "target": contract.sensitiveColumns,
                     "detail": "valeur remplacée par son HMAC-SHA-256 salé (sel hors dépôt, stable) avant écriture, "
                               "dans <col>_raw et <col> ; valeur absente conservée telle quelle"})
    declared = [
        {"code": d["operation"], "layer": "silver", "target": d["target_name"], "source": d["operate_on_columns"],
         "detail": (d.get("description") or "") + " - déclarée ici, exécutée en silver"}
        for d in contract.document.get("derived_columns", [])
    ]
    return done + declared


class BronzeArtifacts:
    def __init__(self, engine: Engine, writer: BronzeWriter, output_dir: str | Path = ARTIFACTS_DIR):
        self.engine = engine
        self.writer = writer
        self.output_dir = Path(output_dir)

    # -- points d'entrée -----------------------------------------------------------

    def latestSuccess(self, contract: Contract) -> BatchRecord | None:
        r = self.writer.registry.c
        query = (select(self.writer.registry).where(r.target_table == contract.table, r.status == "SUCCESS")
                 .order_by(r.completed_at.desc()).limit(1))
        with self.engine.connect() as conn:
            row = conn.execute(query).mappings().first()
        if row is None:
            return None
        fields = BatchRecord.__dataclass_fields__
        return BatchRecord(**{k: v for k, v in row.items() if k in fields})

    def write(self, contract: Contract, batch: BatchRecord) -> dict[str, Path]:
        facts = self.collect(contract, batch)
        stamp = batch.completed_at or batch.started_at
        folder = self.output_dir / stamp.strftime("%Y%m%d") / f"{contract.document['target']['table']}_{stamp.strftime('%H%M%S')}"
        folder.mkdir(parents=True, exist_ok=True)
        files = {
            "report.json": _json(self.report(contract, batch, facts)),
            "dictionary.json": _json(self.dictionary(contract, facts)),
            "manifest.json": _json(self.manifest(contract, batch, facts)),
            "portrait.md": self.portrait(contract, batch, facts),
            "questions.md": self.questions(contract, batch, facts),
            "reception.md": self.reception(contract, batch, facts),
        }
        paths = {}
        for name, content in files.items():
            path = folder / name
            path.write_text(content, encoding="utf-8")
            paths[name] = path
        return paths

    # -- faits calculés en base -----------------------------------------------------

    def collect(self, contract: Contract, batch: BatchRecord) -> dict[str, Any]:
        table = self.writer.table(contract)
        rows_of_file = table.c._source_hash == batch.source_hash
        columns = contract.columns
        facts: dict[str, Any] = {"columns": {}}
        with self.engine.connect() as conn:
            total = conn.execute(select(func.count()).select_from(table).where(rows_of_file)).scalar_one()
            facts["rows"] = total
            facts["batches_in_rows"] = [str(b) for b in conn.execute(
                select(table.c._batch_id).where(rows_of_file).distinct()).scalars()]

            for spec in columns:
                raw, typed = table.c[f"{spec['target_name']}_raw"], table.c[spec["target_name"]]
                ordered = spec["type"] in ORDERED_TYPES
                nulls, blanks, failures, distinct, minimum, maximum = conn.execute(select(
                    func.count().filter(typed.is_(None)),
                    func.count().filter(raw.is_(None) | (func.trim(raw) == "")),
                    func.count().filter(table.c._cast_errors.has_key(spec["target_name"])),
                    func.count(raw.distinct()),
                    func.min(typed) if ordered else null(),
                    func.max(typed) if ordered else null(),
                ).where(rows_of_file)).one()
                examples = [] if spec["type"] == "TEXT" else list(conn.execute(
                    select(raw).where(rows_of_file, raw.is_not(None), func.trim(raw) != "")
                    .distinct().order_by(raw).limit(MAX_EXAMPLES)).scalars())
                if spec.get("sensitive"):
                    examples = [f"{value[:12]}…" for value in examples]
                facts["columns"][spec["target_name"]] = {
                    "null_typed": nulls, "blank_source": blanks,
                    "null_rate": round(nulls / total, 6) if total else None,
                    "cast_failures": failures, "distinct_raw": distinct,
                    "min": _plain(minimum), "max": _plain(maximum), "examples": examples,
                }

            # indice de confiance : part des colonnes renseignées sur la ligne
            filled = sum((case((func.coalesce(func.trim(table.c[f"{c['target_name']}_raw"]), "") != "", 1), else_=0)
                          for c in columns), literal(0))
            confidence = func.round(cast(filled, Integer) * 100 / len(columns))
            facts["confidence"] = [
                {"indice_%": int(level), "lignes": count}
                for level, count in conn.execute(select(confidence, func.count()).where(rows_of_file)
                                                 .group_by(confidence).order_by(confidence.desc()))]

            # empreintes répétées dans le fichier, et partagées avec d'autres fichiers chargés
            groups = (select(table.c._row_checksum, func.count().label("n")).where(rows_of_file)
                      .group_by(table.c._row_checksum).having(func.count() > 1).subquery())
            repeated, extra = conn.execute(select(func.count(), func.coalesce(func.sum(groups.c.n - 1), 0))).one()
            other = select(table.c._row_checksum).where(table.c._source_hash != batch.source_hash)
            shared = conn.execute(select(func.count(table.c._row_checksum.distinct()))
                                  .where(rows_of_file, table.c._row_checksum.in_(other))).scalar_one()
            facts["checksums"] = {"repeated_in_file": repeated, "extra_rows_in_file": int(extra),
                                  "shared_with_other_files": shared}

            # clé métier : répétitions, copies strictes et conflits
            key = [table.c[f"{k}_raw"] for k in contract.naturalKey]
            per_key = (select(*key, func.count().label("n"), func.count(table.c._row_checksum.distinct()).label("versions"))
                       .where(rows_of_file).group_by(*key).having(func.count() > 1).subquery())
            keys, key_extra, conflicts = conn.execute(select(
                func.count(), func.coalesce(func.sum(per_key.c.n - 1), 0),
                func.count().filter(per_key.c.versions > 1))).one()
            examples = conn.execute(select(*[per_key.c[k.name] for k in key], per_key.c.n, per_key.c.versions)
                                    .order_by(per_key.c.versions.desc(), per_key.c.n.desc()).limit(MAX_EXAMPLES)).all()
            facts["natural_key"] = {
                "columns": contract.naturalKey, "repeated_keys": keys, "extra_rows": int(key_extra),
                "conflicting_keys": conflicts,
                "examples": [{"key": list(row[:-2]), "rows": row[-2], "versions": row[-1]} for row in examples],
            }
        return facts

    # -- artefacts ------------------------------------------------------------------------

    def report(self, contract: Contract, batch: BatchRecord, facts: dict) -> dict:
        return {
            "batch": _batch(batch),
            "contract": contract.file,
            "volumes": {"rows_in_bronze": facts["rows"], "expected_rows": contract.document.get("expected_rows"),
                        "records_read": batch.records_read, "records_inserted": batch.records_inserted,
                        "records_with_cast_errors": batch.records_with_cast_errors},
            "duplicates": {"checksums": facts["checksums"], "natural_key": facts["natural_key"]},
            "transformations": transformations(contract),
        }

    def dictionary(self, contract: Contract, facts: dict) -> dict:
        entries = []
        for spec in contract.columns:
            stats = facts["columns"][spec["target_name"]]
            entries.append({
                "source_name": spec["source_name"], "target_name": spec["target_name"],
                "raw_column": f"{spec['target_name']}_raw", "type": spec["type"], "unit": spec.get("unit"),
                "silver_type": spec["silver_type"], "nullable": spec.get("nullable"),
                "sensitive": bool(spec.get("sensitive", False)), "description": spec.get("description"),
                **{k: v for k, v in stats.items() if k != "examples"},
            })
        return {"table": contract.table, "rows": facts["rows"], "columns": entries,
                "derived_columns": contract.document.get("derived_columns", []),
                "transformations": transformations(contract)}

    def manifest(self, contract: Contract, batch: BatchRecord, facts: dict) -> dict:
        return {
            "batch_id": str(batch.batch_id),
            "batches_that_inserted_these_rows": facts["batches_in_rows"],
            "source": {"file": batch.source_file, "format": batch.source_format, "sha256": batch.source_hash,
                       "table": contract.document["source"].get("table")},
            "contract": {"file": f"config/bronze/{contract.file}", "sha256": batch.config_hash,
                         "version": contract.document["version"]},
            "ingested_at": _plain(batch.completed_at),
            "rows": {"read": batch.records_read, "inserted": batch.records_inserted, "in_bronze": facts["rows"]},
            "columns_received": [c["source_name"] for c in contract.columns],
            "row_checksum": {"rule": batch.checksum_rule,
                             "fields": [c["source_name"] for c in contract.columns],
                             "fields_hashed_before": contract.sensitiveColumns,
                             "technical_fields_included": False},
            "replay": "uv run indusense bronze load --only "
                      f"{contract.document['target']['table']} --force",
        }

    def portrait(self, contract: Contract, batch: BatchRecord, facts: dict) -> str:
        lines = [f"# Portrait du bronze — `{contract.table}`", "",
                 f"- Lot : `{batch.batch_id}` — fichier `{batch.source_file}` (SHA-256 `{batch.source_hash[:12]}…`)",
                 f"- Lignes : **{facts['rows']}**", "",
                 "## Colonnes : textes bruts, types et manquants", "",
                 "| Colonne | Type | Exemples bruts | Manquants | Taux | Échecs de conversion | Min | Max |",
                 "| --- | --- | --- | --- | --- | --- | --- | --- |"]
        for spec in contract.columns:
            s = facts["columns"][spec["target_name"]]
            examples = ("(texte libre, non reproduit)" if spec["type"] == "TEXT"
                        else ", ".join(f"`{e}`" for e in s["examples"]))
            sensitive = " (sensitive)" if spec.get("sensitive") else ""
            lines.append(f"| {spec['target_name']}{sensitive} | {spec['type']} | {examples} | {s['blank_source']} | "
                         f"{(s['null_rate'] or 0):.2%} | {s['cast_failures']} | {_cell(s['min'])} | {_cell(s['max'])} |")
        lines += ["", "## Indice de confiance (complétude de la ligne)", "",
                  "Part des colonnes renseignées sur chaque ligne. Il mesure la **complétude**, pas la qualité.", "",
                  "| Indice | Lignes |", "| --- | --- |"]
        lines += [f"| {c['indice_%']} % | {c['lignes']} |" for c in facts["confidence"]]
        ck, nk = facts["checksums"], facts["natural_key"]
        lines += ["", "## Copies et conflits", "",
                  f"- Empreintes `_row_checksum` répétées dans le fichier : **{ck['repeated_in_file']}** "
                  f"({ck['extra_rows_in_file']} lignes en trop) — copies strictes.",
                  f"- Empreintes partagées avec d'autres fichiers chargés dans la table : **{ck['shared_with_other_files']}**.",
                  f"- Clé métier `({', '.join(nk['columns'])})` répétée : **{nk['repeated_keys']}** clés "
                  f"({nk['extra_rows']} lignes en trop), dont **{nk['conflicting_keys']}** avec des contenus différents (conflits).",
                  "", "Rien n'est dédoublonné en bronze : c'est une décision silver, après validation de la clé."]
        if nk["examples"]:
            lines += ["", "| Clé | Lignes | Versions différentes |", "| --- | --- | --- |"]
            lines += [f"| {' / '.join(map(str, e['key']))} | {e['rows']} | {e['versions']} |" for e in nk["examples"]]
        return "\n".join(lines) + "\n"

    def questions(self, contract: Contract, batch: BatchRecord, facts: dict) -> str:
        rows = []
        table_name = contract.document["target"]["table"]
        for spec in contract.columns:
            s = facts["columns"][spec["target_name"]]
            if s["blank_source"]:
                rows.append((spec["target_name"], f"{s['blank_source']} valeurs vides",
                             "Que signifie une valeur absente : capteur muet, machine arrêtée, saisie oubliée ?",
                             "imputation ou exclusion en silver"))
            if spec.get("unit"):
                rows.append((spec["target_name"], f"min {_cell(s['min'])}, max {_cell(s['max'])}",
                             f"L'unité {spec['unit']} est-elle confirmée ? Quelles valeurs sont physiquement impossibles ?",
                             "détection des aberrants en silver"))
            if spec["type"] in ("TIMESTAMPTZ", "TIME"):
                rows.append((spec["target_name"], f"{_cell(s['min'])} → {_cell(s['max'])}",
                             "L'horloge de la source est-elle bien UTC ? Quelle est la cadence attendue ?",
                             "alignement temporel en silver et gold"))
        nk = facts["natural_key"]
        if nk["repeated_keys"]:
            example = " / ".join(map(str, nk["examples"][0]["key"])) if nk["examples"] else ""
            rows.append((", ".join(nk["columns"]), f"{nk['repeated_keys']} clés répétées, ex. {example}",
                         f"La clé métier ({', '.join(nk['columns'])}) doit-elle être unique ? "
                         f"Pour les {nk['conflicting_keys']} conflits, quelle ligne fait foi ?",
                         "stratégie de dédoublonnage en silver"))
        sensitive = contract.sensitiveColumns
        if len(sensitive) > 1:
            distinct = {c: facts["columns"][c]["distinct_raw"] for c in sensitive}
            if len(set(distinct.values())) > 1:
                detail = ", ".join(f"{v} valeurs distinctes pour {c}" for c, v in distinct.items())
                rows.append((", ".join(sensitive), detail,
                             "Ces colonnes devraient désigner les mêmes personnes : pourquoi ne correspondent-elles pas ?",
                             "fiabilité du rattachement des incidents aux opérateurs"))
        lines = [f"# Registre des questions au métier — `{contract.table}`", "",
                 f"Lot `{batch.batch_id}`. Questions générées depuis les anomalies du portrait ; "
                 "la personne à solliciter et la réponse sont à compléter.", "",
                 "| # | Colonne(s) | Constat | Question | Impact possible | Personne à solliciter | Statut |",
                 "| --- | --- | --- | --- | --- | --- | --- |"]
        lines += [f"| {i} | {c} | {f} | {q} | {imp} | à désigner | ouverte |"
                  for i, (c, f, q, imp) in enumerate(rows, start=1)]
        if not rows:
            lines.append(f"| — | — | aucune anomalie relevée sur {table_name} | — | — | — | — |")
        return "\n".join(lines) + "\n"

    def reception(self, contract: Contract, batch: BatchRecord, facts: dict) -> str:
        expected = contract.document.get("expected_rows")
        received = facts["rows"]
        gap = None if expected is None else received - expected
        failures = sum(s["cast_failures"] for s in facts["columns"].values())
        blocking = []
        if gap:
            blocking.append(f"écart de volume : {received} lignes reçues pour {expected} attendues")
        if failures:
            blocking.append(f"{failures} échecs de conversion")
        decision = ("**lot à étudier avant le silver** : " + " ; ".join(blocking)) if blocking else \
            "**entrée documentée : le silver peut commencer**, une fois les questions au métier traitées"
        lines = [f"# Bilan de réception — `{contract.table}`", "",
                 "| Élément | Valeur |", "| --- | --- |",
                 f"| Lot | `{batch.batch_id}` ({batch.status}) |",
                 f"| Fichier | `{batch.source_file}` |",
                 f"| Lignes attendues | {expected if expected is not None else 'inconnu'} |",
                 f"| Lignes reçues en bronze | {received} |",
                 f"| Écart | {gap if gap is not None else '—'} |",
                 f"| Colonnes chargées | {len(contract.columns)} |",
                 f"| Échecs de conversion | {failures} |",
                 f"| Copies strictes (lignes en trop) | {facts['checksums']['extra_rows_in_file']} |",
                 f"| Conflits sur la clé métier | {facts['natural_key']['conflicting_keys']} |",
                 "", f"Décision : {decision}."]
        return "\n".join(lines) + "\n"


def _batch(batch: BatchRecord) -> dict:
    return {k: _plain(v) for k, v in asdict(batch).items()}


def _plain(value: Any) -> Any:
    if isinstance(value, (datetime, date, time)):
        return value.isoformat()
    if isinstance(value, Decimal):
        return float(value)
    if value is not None and not isinstance(value, (str, int, float, bool, list, dict)):
        return str(value)
    return value


def _cell(value: Any) -> str:
    return "—" if value is None else (f"{value:.3f}" if isinstance(value, float) else str(value))


def _json(document: Any) -> str:
    return json.dumps(document, ensure_ascii=False, indent=2, default=_plain) + "\n"
