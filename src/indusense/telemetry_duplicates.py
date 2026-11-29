"""Analyse des heures en double de la télémétrie : même machine, même heure, plusieurs lignes.

Objectif (guide 02 §6.1) : avant de choisir comment dédoublonner, **mesurer**.
Pour chaque capteur, on compare la dispersion à l'intérieur d'un groupe en double
à la variabilité normale du signal :

- très inférieure : les lignes mesurent la même chose, au bruit près
  (retransmission), et une moyenne n'est pas biaisée ;
- comparable : les lignes ne mesurent pas la même chose, il faut un arbitrage métier.

L'analyse lit le bronze et n'écrit rien.
"""

from dataclasses import dataclass

import pandas as pd
from sqlalchemy import Engine, text

KEY = ["machine_id", "timestamp"]
SENSORS = ["temperature_c", "pressure_bar", "voltage_mean_v", "rotation_mean_rpm", "pieces_produced"]


@dataclass
class TelemetryDuplicateAnalysis:
    data: pd.DataFrame
    """Télémétrie bronze typée : clé, `_row_number` et une colonne par capteur."""

    @classmethod
    def fromBronze(cls, engine: Engine) -> "TelemetryDuplicateAnalysis":
        query = f"SELECT {', '.join(KEY)}, _row_number, {', '.join(SENSORS)} FROM bronze.telemetry"
        return cls(pd.read_sql(text(query), engine))

    # -- les groupes en double -------------------------------------------------------

    @property
    def groupSizes(self) -> pd.Series:
        sizes = self.data.groupby(KEY).size()
        return sizes[sizes > 1]

    @property
    def duplicates(self) -> pd.DataFrame:
        """Toutes les lignes appartenant à un groupe en double, triées par clé puis rang source."""
        keys = self.groupSizes.index
        rows = self.data.set_index(KEY)
        return rows[rows.index.isin(keys)].reset_index().sort_values(KEY + ["_row_number"], ignore_index=True)

    def summary(self) -> dict:
        sizes = self.groupSizes
        gaps = self.duplicates.groupby(KEY)["_row_number"].agg(lambda s: s.max() - s.min())
        return {
            "lignes": len(self.data),
            "groupes en double": len(sizes),
            "lignes concernées": int(sizes.sum()),
            "lignes en trop": int((sizes - 1).sum()),
            "groupes de 2 lignes": int((sizes == 2).sum()),
            "groupes de 3 lignes et plus": int((sizes > 2).sum()),
            "écart max de rang dans le fichier": int(gaps.max()),
        }

    def byMachine(self) -> pd.DataFrame:
        sizes = self.groupSizes.reset_index(name="n")
        hours = self.data.groupby("machine_id").size().rename("heures")
        table = sizes.groupby("machine_id").agg(groupes=("n", "size"), lignes_en_trop=("n", lambda n: int((n - 1).sum())))
        table = table.join(hours)
        table["part des heures"] = (table["groupes"] / table["heures"]).round(4)
        return table

    def byMonth(self) -> pd.Series:
        stamps = self.groupSizes.reset_index()["timestamp"]
        return stamps.dt.strftime("%Y-%m").value_counts().sort_index().rename("groupes")

    # -- la dispersion, capteur par capteur ---------------------------------------------

    def sensorDispersion(self) -> pd.DataFrame:
        """Écart intra-groupe comparé à la variation d'une heure à l'autre, pour chaque capteur."""
        duplicates = self.duplicates.groupby(KEY)
        ordered = self.data.sort_values(KEY + ["_row_number"]).drop_duplicates(KEY)  # une ligne par heure
        rows = []
        for sensor in SENSORS:
            spread = duplicates[sensor].agg(lambda s: s.max() - s.min())
            distinct = duplicates[sensor].nunique(dropna=True)
            nulls = duplicates[sensor].apply(lambda s: s.isna().sum())
            sizes = duplicates[sensor].size()
            hourly = ordered.groupby("machine_id")[sensor].diff().abs()
            rows.append({
                "capteur": sensor,
                "groupes à valeurs identiques": int((distinct <= 1).sum()),
                "groupes à valeurs différentes": int((distinct > 1).sum()),
                "écart intra-groupe médian": spread.median(),
                "écart intra-groupe p95": spread.quantile(0.95),
                "écart intra-groupe max": spread.max(),
                "variation horaire médiane": hourly.median(),
                "écart-type du signal (par machine)": self.data.groupby("machine_id")[sensor].std().mean(),
                "rapport écart médian / variation horaire": spread.median() / hourly.median() if hourly.median() else None,
                "groupes avec une valeur absente": int(((nulls > 0) & (nulls < sizes)).sum()),
                "groupes entièrement absents": int((nulls == sizes).sum()),
            })
        return pd.DataFrame(rows).set_index("capteur")

    def partialNulls(self) -> pd.DataFrame:
        """Groupes où une copie a la mesure et une autre ne l'a pas : la copie complète la mesure."""
        duplicates = self.duplicates
        rows = []
        for key, group in duplicates.groupby(KEY):
            missing = [s for s in SENSORS if group[s].isna().any() and group[s].notna().any()]
            if missing:
                rows.append({"machine_id": key[0], "timestamp": key[1], "capteurs": ", ".join(missing),
                             "lignes": len(group)})
        return pd.DataFrame(rows)
