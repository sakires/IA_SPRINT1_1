"""Configuration du générateur silver (`config/silver/silver.yml`).

Elle fixe, pour chaque type de télémétrie, les bornes que le générateur prendra en
compte, ainsi que la règle de dédoublonnage et les colonnes écartées. La forme est
contrôlée par `config/schema/silver.schema.json`, puis la configuration est confrontée
aux contrats bronze : une colonne inconnue est une erreur localisée.

Les marqueurs ne corrigent ni ne suppriment rien : ils qualifient une valeur.

| Marqueur | Règle |
| -------- | ----- |
| `OUT_OF_RANGE` | valeur hors de `range` (ou au-dessus de `max_from`) |
| `SATURATED` | valeur exactement égale à une `saturation_values` |
| `OUTLIER_CANDIDATE` | hors de [Q1 − k·IQR, Q3 + k·IQR], calculé par machine |
"""

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path

import pandas as pd
import yaml
from jsonschema import Draft202012Validator

from indusense.contract import Contract, ContractIssue, ContractRepository
from indusense.settings import PROJECT_ROOT

SILVER_CONFIG = PROJECT_ROOT / "config" / "silver" / "silver.yml"
SILVER_SCHEMA = PROJECT_ROOT / "config" / "schema" / "silver.schema.json"


@dataclass(frozen=True)
class SilverConfig:
    file: str
    document: dict
    sha256: str = ""
    """SHA-256 des octets du fichier : identifie la recette d'une exécution silver."""

    @classmethod
    def load(cls, path: str | Path = SILVER_CONFIG, schema_path: str | Path = SILVER_SCHEMA,
             repository: ContractRepository | None = None) -> tuple["SilverConfig | None", list[ContractIssue]]:
        """Charge et valide la configuration. Retourne (configuration ou None, problèmes)."""
        path = Path(path)
        content = path.read_bytes()
        document = yaml.safe_load(content.decode("utf-8"))
        validator = Draft202012Validator(json.loads(Path(schema_path).read_text(encoding="utf-8")))
        issues = [ContractIssue(path.name, ContractRepository._location(e.absolute_path), e.message)
                  for e in validator.iter_errors(document)]
        if not issues:
            contracts, _ = (repository or ContractRepository()).loadAll()
            issues = cls._checkAgainstBronze(path.name, document, {c.table: c for c in contracts})
        return (None if issues else cls(path.name, document, hashlib.sha256(content).hexdigest())), issues

    @staticmethod
    def _checkAgainstBronze(name: str, document: dict, contracts: dict[str, Contract]) -> list[ContractIssue]:
        issues = []
        for table, spec in document["tables"].items():
            where = f"tables.{table}"
            contract = contracts.get(spec["source"])
            if contract is None:
                issues.append(ContractIssue(name, f"{where}.source", f"'{spec['source']}' n'est produite par aucun contrat bronze"))
                continue
            columns = {c["target_name"]: c for c in contract.columns}
            for key in ("natural_key", "drop_columns"):
                for index, column in enumerate(spec.get(key, [])):
                    if column not in columns:
                        issues.append(ContractIssue(name, f"{where}.{key}[{index}]", f"'{column}' absente de {contract.table}"))
            for sensor, bounds in spec.get("sensors", {}).items():
                if sensor not in columns:
                    issues.append(ContractIssue(name, f"{where}.sensors.{sensor}", f"'{sensor}' absente de {contract.table}"))
                elif columns[sensor].get("unit") != bounds["unit"]:
                    issues.append(ContractIssue(name, f"{where}.sensors.{sensor}.unit",
                                                f"unité {bounds['unit']} différente du contrat bronze ({columns[sensor].get('unit')})"))
                low, high = bounds["range"]["min"], bounds["range"]["max"]
                if low is not None and high is not None and low > high:
                    issues.append(ContractIssue(name, f"{where}.sensors.{sensor}.range", f"min {low} > max {high}"))

            def known(column: str, location: str) -> None:
                if column not in columns:
                    issues.append(ContractIssue(name, location, f"'{column}' absente de {contract.table}"))

            for key in ("domains", "ranges"):
                for column in spec.get(key, {}):
                    known(column, f"{where}.{key}.{column}")
            for index, column in enumerate(spec.get("suspected_duplicates", {}).get("columns", [])):
                known(column, f"{where}.suspected_duplicates.columns[{index}]")
            for index, rule in enumerate(spec.get("rules", [])):
                known(rule["column"], f"{where}.rules[{index}].column")
            imputation = spec.get("imputation", {})
            if "missing_values" in imputation:
                known(imputation["missing_values"]["by"], f"{where}.imputation.missing_values.by")
                for index, column in enumerate(imputation["missing_values"]["columns"]):
                    known(column, f"{where}.imputation.missing_values.columns[{index}]")
            if "missing_hours" in imputation:
                hours = imputation["missing_hours"]
                known(hours["time"], f"{where}.imputation.missing_hours.time")
                known(hours["by"], f"{where}.imputation.missing_hours.by")
                for column in hours["fill"]:
                    known(column, f"{where}.imputation.missing_hours.fill.{column}")
                if spec["natural_key"] != [hours["by"], hours["time"]]:
                    issues.append(ContractIssue(name, f"{where}.imputation.missing_hours",
                                                f"la clé métier doit être [{hours['by']}, {hours['time']}] pour créer des heures"))
            built = list(document["tables"])
            for index, reference in enumerate(spec.get("references", [])):
                location = f"{where}.references[{index}]"
                known(reference["column"], f"{location}.column")
                target = reference["table"]
                if target not in document["tables"]:
                    issues.append(ContractIssue(name, f"{location}.table", f"'{target}' n'est pas une table de la configuration"))
                    continue
                if built.index(target) >= built.index(table):
                    issues.append(ContractIssue(name, f"{location}.table",
                                                f"'{target}' doit être déclarée avant '{table}' (ordre de construction)"))
                target_contract = contracts.get(document["tables"][target]["source"])
                if target_contract and reference["to"] not in {c["target_name"] for c in target_contract.columns}:
                    issues.append(ContractIssue(name, f"{location}.to", f"'{reference['to']}' absente de {target_contract.table}"))
        return issues

    # -- lecture ------------------------------------------------------------------------

    def table(self, name: str) -> dict:
        return self.document["tables"][name]

    def sensorBounds(self, table: str = "telemetry") -> pd.DataFrame:
        rows = []
        for sensor, spec in self.table(table).get("sensors", {}).items():
            rows.append({
                "capteur": sensor, "unité": spec["unit"],
                "min": spec["range"]["min"], "max": spec["range"]["max"],
                "max par machine": f"{spec['max_from']['table']}.{spec['max_from']['column']}" if "max_from" in spec else None,
                "valeurs de saturation": spec["saturation_values"],
                "aberrants": f"{spec['outliers']['method']} k={spec['outliers']['k']} par {spec['outliers']['by']}"
                             if "outliers" in spec else None,
            })
        return pd.DataFrame(rows).set_index("capteur")

    # -- application des bornes -------------------------------------------------------------

    def flags(self, data: pd.DataFrame, references: dict[str, pd.Series] | None = None,
              table: str = "telemetry") -> pd.DataFrame:
        """Un booléen par (capteur, marqueur) et par ligne. `references` : borne haute par machine pour `max_from`."""
        references = references or {}
        out = {}
        for sensor, spec in self.table(table).get("sensors", {}).items():
            values = data[sensor]
            low, high = spec["range"]["min"], spec["range"]["max"]
            outside = pd.Series(False, index=data.index)
            if low is not None:
                outside |= values < low
            if high is not None:
                outside |= values > high
            if "max_from" in spec:
                limit = data[spec["max_from"]["join"][0]].map(references[sensor])
                outside |= values > limit
            out[(sensor, "OUT_OF_RANGE")] = outside.fillna(False)
            out[(sensor, "SATURATED")] = values.isin(spec["saturation_values"])
            if "outliers" in spec:
                rule = spec["outliers"]
                grouped = values.groupby(data[rule["by"]])
                q1, q3 = grouped.transform(lambda s: s.quantile(0.25)), grouped.transform(lambda s: s.quantile(0.75))
                spread = rule["k"] * (q3 - q1)
                out[(sensor, "OUTLIER_CANDIDATE")] = ((values < q1 - spread) | (values > q3 + spread)).fillna(False)
        return pd.DataFrame(out)

    def flagCounts(self, data: pd.DataFrame, references: dict[str, pd.Series] | None = None,
                   table: str = "telemetry") -> pd.DataFrame:
        """Nombre de mesures marquées, par capteur et par marqueur, et leur part."""
        flags = self.flags(data, references, table)
        counts = flags.sum().unstack(fill_value=0).astype(int)
        counts["mesures"] = [int(data[s].notna().sum()) for s in counts.index]
        counts["part marquée (au moins un marqueur)"] = [
            round(flags[s].any(axis=1).sum() / max(counts.loc[s, "mesures"], 1), 4) for s in counts.index]
        return counts
