"""Paquet de sortie silver (consigne 14, « Le paquet de sortie silver » ; guide 02 §7).

Calculé **depuis la base** après une exécution `SUCCESS`, dans
`artifacts/ingestion/silver/<YYYYMMDD>/<HHMMSS>/` :

| Fichier | Contenu |
| ------- | ------- |
| `transformations.json` | journal des transformations, table par table, avec les comptages |
| `dictionary.json` | dictionnaire silver : type, colonne bronze d'origine, unité, manquants, marqueurs |
| `reconciliation.md` | rapprochement bronze -> silver par lot : lues = gardées + copies + quarantaine |
| `quality.md` | rapport de qualité : manquants et marqueurs par colonne, copies, quarantaine |
| `questions.md` | décisions prises et questions ouvertes pour le métier |
| `missing_map.png` | carte des manquants par machine et par mois |
| `series_<machine>.png` | courbes par machine, avec incidents et maintenances |
| `before_after.png` | effet du dédoublonnage par machine |

Aucune donnée personnelle n'y figure : le nom et le badge des opérateurs n'existent pas en silver,
et le texte libre n'est pas recopié.
"""

import json
from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd
import seaborn as sns
from sqlalchemy import Engine, text

from indusense.contract import Contract
from indusense.settings import PROJECT_ROOT
from indusense.silver_config import SilverConfig
from indusense.silver_tables import MATERIALIZED_OPERATIONS
from indusense.telemetry_plots import SENSOR_LABELS

SILVER_ARTIFACTS_DIR = PROJECT_ROOT / "artifacts" / "ingestion" / "silver"
TECHNICAL = {"_quality", "_bronze_source_hash", "_bronze_row_number", "_bronze_batch_id", "_silver_run_id"}


class SilverArtifacts:
    def __init__(self, engine: Engine, contracts: list[Contract], config: SilverConfig,
                 output_dir: str | Path = SILVER_ARTIFACTS_DIR):
        self.engine = engine
        self.contracts = {c.table: c for c in contracts}
        self.config = config
        self.output_dir = Path(output_dir)

    # -- point d'entrée -------------------------------------------------------------------------------

    def latestRun(self) -> dict | None:
        with self.engine.connect() as conn:
            row = conn.execute(text("""
                SELECT run_id, min(started_at) AS started_at, max(completed_at) AS completed_at, max(config_hash) AS config_hash
                FROM silver.run_log GROUP BY run_id HAVING bool_and(status = 'SUCCESS')
                ORDER BY max(completed_at) DESC LIMIT 1""")).mappings().first()
        return dict(row) if row else None

    def write(self, run: dict | None = None, with_series: bool = True) -> dict[str, Path]:
        run = run or self.latestRun()
        if run is None:
            raise RuntimeError("aucune exécution silver SUCCESS : rien à documenter")
        stamp = run["completed_at"]
        folder = self.output_dir / stamp.strftime("%Y%m%d") / stamp.strftime("%H%M%S")
        folder.mkdir(parents=True, exist_ok=True)
        facts = self.collect(run["run_id"])
        files = {
            "transformations.json": _json(self.transformations(run, facts)),
            "dictionary.json": _json(self.dictionary(facts)),
            "reconciliation.md": self.reconciliation(run, facts),
            "quality.md": self.quality(run, facts),
            "questions.md": self.questions(facts),
        }
        paths = {}
        for name, content in files.items():
            paths[name] = folder / name
            paths[name].write_text(content, encoding="utf-8")
        paths.update(self.figures(folder, with_series))
        return paths

    # -- faits calculés en base -----------------------------------------------------------------------------

    def collect(self, run_id) -> dict[str, Any]:
        facts: dict[str, Any] = {}
        with self.engine.connect() as conn:
            for name, spec in self.config.document["tables"].items():
                target = spec["target"]
                columns = [c for c in conn.execute(text(
                    "SELECT column_name FROM information_schema.columns WHERE table_schema = 'silver' AND table_name = :t "
                    "ORDER BY ordinal_position"), {"t": target.split(".")[1]}).scalars() if c not in TECHNICAL]
                total = conn.execute(text(f"SELECT count(*) FROM {target}")).scalar_one()
                nulls = conn.execute(text("SELECT " + ", ".join(f"count(*) FILTER (WHERE {c} IS NULL)" for c in columns)
                                          + f" FROM {target}")).one()
                markers = pd.read_sql(text(f"""
                    SELECT q.key AS colonne, m.value AS marqueur, count(*) AS lignes
                    FROM {target}, jsonb_each(_quality) AS q, jsonb_array_elements_text(q.value) AS m
                    GROUP BY 1, 2 ORDER BY 1, 2"""), conn)
                log = conn.execute(text("SELECT rows_read, rows_written, rows_discarded, rows_quarantined, rows_filled, "
                                        "values_imputed FROM silver.run_log "
                                        "WHERE run_id = :r AND target_table = :t"), {"r": run_id, "t": target}).mappings().one()
                by_batch = pd.read_sql(text(f"""
                    WITH b AS (SELECT _batch_id::text AS lot, count(*) AS lues FROM {spec['source']} GROUP BY 1),
                         s AS (SELECT _bronze_batch_id::text AS lot, count(*) AS gardees FROM {target} GROUP BY 1),
                         c AS (SELECT b2._batch_id::text AS lot, count(*) AS copies FROM silver.copies c
                               JOIN {spec['source']} b2 ON b2._source_hash = c.discarded_source_hash AND b2._row_number = c.discarded_row_number
                               WHERE c.target_table = :t GROUP BY 1),
                         q AS (SELECT _bronze_batch_id::text AS lot, count(*) AS quarantaine FROM silver.quarantine WHERE target_table = :t GROUP BY 1)
                    SELECT b.lot, b.lues, coalesce(s.gardees, 0) AS gardees, coalesce(c.copies, 0) AS copies,
                           coalesce(q.quarantaine, 0) AS quarantaine
                    FROM b LEFT JOIN s USING (lot) LEFT JOIN c USING (lot) LEFT JOIN q USING (lot) ORDER BY b.lot"""),
                    conn, params={"t": target})
                normalized = {}
                contract = self.contracts[spec["source"]]
                for derived in contract.document.get("derived_columns", []):
                    if derived["operation"] == "NORM":
                        source = derived["operate_on_columns"][0]
                        normalized[derived["target_name"]] = conn.execute(text(
                            f"SELECT count(*) FROM {target} WHERE {derived['target_name']} IS DISTINCT FROM {source}")).scalar_one()
                facts[name] = {"target": target, "rows": total, "columns": columns,
                               "nulls": dict(zip(columns, nulls)), "markers": markers, "log": dict(log),
                               "reconciliation": by_batch, "normalized": normalized}
        return facts

    # -- artefacts texte ------------------------------------------------------------------------------------------

    def transformations(self, run: dict, facts: dict) -> dict:
        tables = {}
        for name, spec in self.config.document["tables"].items():
            contract = self.contracts[spec["source"]]
            f = facts[name]
            steps = [{"code": "TYPE", "detail": "valeur brute convertie vers le silver_type du contrat, sans arrondi ni troncature ; "
                                                "valeur qui ne tient pas -> quarantaine",
                      "columns": {c["target_name"]: c["silver_type"] for c in contract.columns
                                  if c["target_name"] not in spec.get("drop_columns", [])},
                      "rows_quarantined": f["log"]["rows_quarantined"]}]
            if spec.get("drop_columns"):
                steps.append({"code": "DEL", "columns": spec["drop_columns"],
                              "detail": "colonnes non reprises en silver (minimisation, consigne 13)"})
            if "deduplication" in spec:
                d = spec["deduplication"]
                steps.append({"code": "DEDUP", "rule": f"{d['strategy']} par {d['order_by']} (lot le plus ancien d'abord)",
                              "key": spec["natural_key"], "rows_discarded": f["log"]["rows_discarded"],
                              "count_column": d.get("keep_count_as", "n_measures"),
                              "detail": "copies écartées inscrites dans silver.copies avec la ligne gardée"})
            for derived in contract.document.get("derived_columns", []):
                if derived["operation"] in MATERIALIZED_OPERATIONS:
                    step = {"code": derived["operation"], "target": derived["target_name"],
                            "source": derived["operate_on_columns"], "detail": derived.get("description", "")}
                    if derived["operation"] == "NORM":
                        step["values_modified"] = f["normalized"].get(derived["target_name"], 0)
                    steps.append(step)
            steps.append({"code": "MARK", "detail": "marqueurs dans _quality ; aucune valeur corrigée ni supprimée",
                          "counts": {f"{r.colonne}:{r.marqueur}": int(r.lignes) for r in f["markers"].itertuples()}})
            imputation = spec.get("imputation")
            if imputation:
                step = {"code": "IMPUTE", "rows_filled": f["log"]["rows_filled"], "values_imputed": f["log"]["values_imputed"],
                        "detail": "après les marqueurs ; chaque valeur estimée est marquée IMPUTED_MEDIAN, "
                                  "chaque heure créée MISSING_HOUR_FILLED, et la ligne porte is_imputed"}
                if "missing_values" in imputation:
                    rule = imputation["missing_values"]
                    step["missing_values"] = f"{rule['method']} par {rule['by']} (médiane basse : une valeur observée) "\
                                             f"sur {', '.join(rule['columns'])}"
                if "missing_hours" in imputation:
                    rule = imputation["missing_hours"]
                    step["missing_hours"] = {"cadence_heures": rule["frequency_hours"], "par": rule["by"], "valeurs": rule["fill"]}
                steps.append(step)
            else:
                steps.append({"code": "IMPUTE", "detail": "aucune imputation : une valeur absente reste NULL"})
            tables[spec["target"]] = {"source": spec["source"], "rows": f["log"], "steps": steps}
        return {"run_id": str(run["run_id"]), "config": {"file": f"config/silver/{self.config.file}",
                                                          "version": self.config.document["version"],
                                                          "sha256": run["config_hash"]},
                "completed_at": run["completed_at"].isoformat(), "tables": tables}

    def dictionary(self, facts: dict) -> dict:
        tables = {}
        for name, spec in self.config.document["tables"].items():
            contract = self.contracts[spec["source"]]
            by_name = {c["target_name"]: c for c in contract.columns}
            derived = {d["target_name"]: d for d in contract.document.get("derived_columns", [])}
            f = facts[name]
            entries = []
            for column in f["columns"]:
                source = by_name.get(column)
                origin = derived.get(column)
                marks = f["markers"][f["markers"]["colonne"] == column]
                entries.append({
                    "name": column,
                    "silver_type": source["silver_type"] if source else origin["silver_type"] if origin
                    else "BOOLEAN" if column == "is_imputed" else "SMALLINT",
                    "from_bronze": f"{spec['source']}.{column}_raw" if source else None,
                    "derived": f"{origin['operation']}({', '.join(origin['operate_on_columns'])})" if origin else None,
                    "unit": source.get("unit") if source else None,
                    "description": (source or origin or {}).get("description", None) if (source or origin)
                    else "au moins une valeur estimée sur la ligne" if column == "is_imputed"
                    else "nombre de lignes bronze reçues pour la clé (0 = heure créée)",
                    "nulls": int(f["nulls"][column]),
                    "null_rate": round(f["nulls"][column] / f["rows"], 6) if f["rows"] else None,
                    "markers": {r.marqueur: int(r.lignes) for r in marks.itertuples()},
                })
            tables[spec["target"]] = {"rows": f["rows"], "natural_key": spec["natural_key"], "columns": entries}
        return tables

    def reconciliation(self, run: dict, facts: dict) -> str:
        lines = ["# Rapprochement bronze → silver", "",
                 f"Exécution `{run['run_id']}`. Catégories exclusives : chaque ligne bronze est **gardée**, "
                 "**copie écartée** (registre `silver.copies`) ou **en quarantaine** (`silver.quarantine`).", ""]
        for name, f in facts.items():
            r = f["reconciliation"]
            ok = (r["lues"] == r["gardees"] + r["copies"] + r["quarantaine"]).all()
            lines += [f"## `{f['target']}` — {'équilibré' if ok else 'ÉCART'}", "",
                      "| Lot bronze | Lues | Gardées | Copies | Quarantaine |", "| --- | --- | --- | --- | --- |"]
            lines += [f"| `{x.lot}` | {x.lues} | {x.gardees} | {x.copies} | {x.quarantaine} |" for x in r.itertuples()]
            lines.append("")
        return "\n".join(lines)

    def quality(self, run: dict, facts: dict) -> str:
        lines = ["# Rapport de qualité silver", "", f"Exécution `{run['run_id']}`.", ""]
        for name, f in facts.items():
            log = f["log"]
            lines += [f"## `{f['target']}`", "",
                      f"- {f['rows']} lignes ; {log['rows_discarded']} copies écartées ; {log['rows_quarantined']} lignes en quarantaine ; "
                      f"{log['rows_filled']} heures créées ; {log['values_imputed']} valeurs estimées.",
                      ""]
            if f["normalized"]:
                lines.append("- Normalisation : " + ", ".join(f"{k} : {v} valeurs modifiées" for k, v in f["normalized"].items()))
                lines.append("")
            lines += ["| Colonne | Manquants | Taux | Marqueurs |", "| --- | --- | --- | --- |"]
            for column in f["columns"]:
                marks = f["markers"][f["markers"]["colonne"] == column]
                labels = ", ".join(f"{r.marqueur} : {r.lignes}" for r in marks.itertuples()) or "—"
                rate = f["nulls"][column] / f["rows"] if f["rows"] else 0
                lines.append(f"| {column} | {f['nulls'][column]} | {rate:.2%} | {labels} |")
            row_marks = f["markers"][f["markers"]["colonne"] == "_row"]
            for r in row_marks.itertuples():
                lines.append(f"| (ligne entière) | — | — | {r.marqueur} : {r.lignes} |")
            lines.append("")
        return "\n".join(lines)

    def questions(self, facts: dict) -> str:
        decisions = [
            ("Doublons de télémétrie", "garder la première ligne reçue de chaque heure (`FIRST`), compteur `n_measures`",
             "les copies sont la même moyenne horaire, au bruit près"),
            ("Identité des opérateurs", "nom et badge non repris en silver", "minimisation : inutiles pour prédire une panne"),
            ("Imputation de la télémétrie", "valeur absente -> médiane de la machine ; heure absente -> ligne créée, "
             "température à la médiane, autres mesures à 0", "règle de l'auteur ; chaque valeur estimée est marquée"),
            ("Imputation des autres tables", "aucune : une valeur absente reste NULL", "pas de règle déclarée"),
            ("Aberrants", "marqués dans `_quality`, jamais corrigés ni supprimés", "un pic peut être le signal recherché"),
        ]
        lines = ["# Décisions et questions au métier", "", "## Décisions prises", "",
                 "| Sujet | Décision | Raison |", "| --- | --- | --- |"]
        lines += [f"| {s} | {d} | {r} |" for s, d, r in decisions]
        lines += ["", "## Questions ouvertes", "", "| # | Sujet | Constat | Question | Statut |", "| --- | --- | --- | --- | --- |"]
        questions = []
        telemetry = self.config.document["tables"].get("telemetry", {})
        for sensor, bounds in telemetry.get("sensors", {}).items():
            if bounds["saturation_values"]:
                count = _count(facts, "telemetry", sensor, "SATURATED")
                questions.append((sensor, f"{count} mesures pile sur {bounds['saturation_values']}",
                                  "Ces valeurs sont-elles les limites de l'appareil de mesure ? Quelle est sa plage réelle ?"))
        over = _count(facts, "telemetry", "pieces_produced", "OUT_OF_RANGE")
        if over:
            questions.append(("pieces_produced", f"{over} heures au-dessus de la capacité horaire déclarée",
                              "La capacité du référentiel est-elle à jour ? Le compteur compte-t-il les mêmes pièces ?"))
        for rule in telemetry.get("rules", []):
            count = _count(facts, "telemetry", rule["column"], rule["name"])
            if count:
                questions.append((rule["column"], f"{count} heures marquées {rule['name']}",
                                  f"Que signifie `{rule['when']}` côté production : réglage, rebut, compteur muet ?"))
        duplicates = _count(facts, "releves_incidents", "_row", "SUSPECTED_DUPLICATE")
        if duplicates:
            questions.append(("releves_incidents", f"{duplicates} relevés identiques deux à deux",
                              "Double saisie d'un même incident, ou deux incidents réels ?"))
        imputed = sum(_count(facts, "telemetry", c, "IMPUTED_MEDIAN") for c in SENSOR_LABELS)
        if imputed:
            questions.append(("télémétrie", f"{imputed} mesures absentes remplacées par la médiane de la machine",
                              "Le métier valide-t-il cette estimation ? Une mesure absente signale-t-elle un capteur muet ou une machine arrêtée ?"))
        lines += [f"| {i} | {s} | {c} | {q} | ouverte |" for i, (s, c, q) in enumerate(questions, start=1)]
        return "\n".join(lines) + "\n"

    # -- graphiques ---------------------------------------------------------------------------------------------------

    def figures(self, folder: Path, with_series: bool = True) -> dict[str, Path]:
        paths = {}
        sensors = [s for s in SENSOR_LABELS if s != "pieces_produced"]
        with self.engine.connect() as conn:
            telemetry = pd.read_sql(text(f"SELECT machine_id, timestamp, {', '.join(SENSOR_LABELS)}, n_measures, _quality "
                                         "FROM silver.telemetry ORDER BY machine_id, timestamp"), conn)
            bronze_counts = pd.read_sql(text("SELECT machine_id, count(*) AS bronze FROM bronze.telemetry GROUP BY 1"), conn)
            incidents = pd.read_sql(text("SELECT machine_id, date_time FROM silver.releves_incidents"), conn)
            maintenance = pd.read_sql(text("SELECT machine_code AS machine_id, maintenance_at, maintenance_type FROM silver.maintenance"), conn)
        for sensor in SENSOR_LABELS:
            telemetry[sensor] = pd.to_numeric(telemetry[sensor])

        # carte des manquants : part de mesures absentes À L'ORIGINE (encore NULL, ou estimées), par machine et par mois
        month = telemetry["timestamp"].dt.strftime("%Y-%m")
        absent = {s: telemetry[s].isna() | telemetry["_quality"].map(
                      lambda q, s=s: "IMPUTED_MEDIAN" in q.get(s, []) or "MISSING_HOUR_FILLED" in q.get("_row", []))
                  for s in sensors}
        grids = {s: absent[s].groupby([telemetry["machine_id"], month]).mean().unstack() * 100 for s in sensors}
        scale = max(1.0, max(float(g.max().max()) for g in grids.values()))  # même échelle pour tous les capteurs
        figure, axes = plt.subplots(len(sensors), 1, figsize=(14, 3.6 * len(sensors)))
        for axis, sensor in zip(axes, sensors):
            sns.heatmap(grids[sensor], ax=axis, cmap="Reds", vmin=0, vmax=scale, yticklabels=True,
                        cbar_kws={"label": "% absentes"})
            axis.set_title(f"{SENSOR_LABELS[sensor]} — part de mesures absentes à l'origine (estimées en silver)", loc="left")
            axis.set_xlabel("")
            axis.set_ylabel("")
        figure.tight_layout()
        paths["missing_map.png"] = _save(figure, folder / "missing_map.png")

        # effet du dédoublonnage
        silver_counts = telemetry.groupby("machine_id").size().rename("silver")
        counts = bronze_counts.set_index("machine_id").join(silver_counts)
        figure, axis = plt.subplots(figsize=(14, 4))
        (counts["bronze"] - counts["silver"]).plot.bar(ax=axis, color="#9ecae1")
        axis.set_title("Copies écartées par machine (lignes bronze − lignes silver)", loc="left")
        axis.set_xlabel("")
        axis.grid(axis="y", alpha=0.3)
        figure.tight_layout()
        paths["before_after.png"] = _save(figure, folder / "before_after.png")

        # courbes par machine, avec incidents et maintenances
        if with_series:
            for machine, group in telemetry.groupby("machine_id"):
                figure, axes = plt.subplots(len(sensors), 1, figsize=(16, 2.6 * len(sensors)), sharex=True)
                daily = group.set_index("timestamp")[sensors].resample("D").mean()
                for axis, sensor in zip(axes, sensors):
                    axis.plot(group["timestamp"], group[sensor], color="#c6dbef", linewidth=0.4)
                    axis.plot(daily.index, daily[sensor], color="#08519c", linewidth=0.9)
                    axis.set_ylabel(SENSOR_LABELS[sensor], fontsize=8)
                    for at in incidents.loc[incidents["machine_id"] == machine, "date_time"]:
                        axis.axvline(at, color="#e6550d", alpha=0.25, linewidth=0.6)
                    for at, kind in maintenance.loc[maintenance["machine_id"] == machine, ["maintenance_at", "maintenance_type"]].itertuples(index=False):
                        axis.axvline(at, color="#31a354" if kind == "proactive" else "#756bb1", alpha=0.7, linewidth=1, linestyle="--")
                axes[0].set_title(f"{machine} — mesures horaires (clair) et moyenne journalière (foncé) ; incidents en orange, "
                                  "maintenances en pointillés (vert : proactive, violet : réactive)", loc="left", fontsize=9)
                figure.tight_layout()
                paths[f"series_{machine}.png"] = _save(figure, folder / f"series_{machine}.png")
        return paths


def _count(facts: dict, table: str, column: str, marker: str) -> int:
    markers = facts.get(table, {}).get("markers")
    if markers is None or markers.empty:
        return 0
    hit = markers[(markers["colonne"] == column) & (markers["marqueur"] == marker)]
    return int(hit["lignes"].sum())


def _save(figure, path: Path) -> Path:
    figure.savefig(path, dpi=80, bbox_inches="tight")
    plt.close(figure)
    return path


def _json(document: Any) -> str:
    return json.dumps(document, ensure_ascii=False, indent=2, default=str) + "\n"
