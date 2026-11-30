"""Graphiques de la télémétrie, pour regarder les données avant de les préparer (consigne 14, §4)."""

import matplotlib.pyplot as plt
import pandas as pd
import seaborn as sns
from matplotlib.figure import Figure

SENSOR_LABELS = {
    "temperature_c": "Température (°C)",
    "pressure_bar": "Pression (bar)",
    "voltage_mean_v": "Tension moyenne (V)",
    "rotation_mean_rpm": "Rotation moyenne (tr/min)",
    "pieces_produced": "Pièces produites (par heure)",
}


def boxplotsByMachine(data: pd.DataFrame, sensors: list[str] | None = None, whisker: float = 1.5) -> Figure:
    """Une boîte à moustaches par machine, un graphique par capteur.

    Les moustaches s'arrêtent à `whisker` × IQR (1,5 par défaut) ; les points au-delà
    sont des **candidats** à examiner, pas des erreurs. Les valeurs absentes sont
    ignorées, et leur nombre est indiqué dans le titre.
    """
    sensors = sensors or list(SENSOR_LABELS)
    machines = sorted(data["machine_id"].unique())
    figure, axes = plt.subplots(len(sensors), 1, figsize=(14, 3.6 * len(sensors)), sharex=True)
    for axis, sensor in zip(list(axes) if len(sensors) > 1 else [axes], sensors):
        values = data[["machine_id", sensor]].dropna()
        sns.boxplot(data=values, x="machine_id", y=sensor, order=machines, whis=whisker, ax=axis,
                    color="#9ecae1", fliersize=2, linewidth=0.8)
        missing = int(data[sensor].isna().sum())
        axis.set_title(f"{SENSOR_LABELS.get(sensor, sensor)} — {len(values)} mesures, {missing} absentes", loc="left")
        axis.set_ylabel(SENSOR_LABELS.get(sensor, sensor))
        axis.set_xlabel("")
        axis.grid(axis="y", alpha=0.3)
    axes_list = list(axes) if len(sensors) > 1 else [axes]
    axes_list[-1].set_xlabel("Machine")
    figure.tight_layout()
    return figure


def outlierCounts(data: pd.DataFrame, sensors: list[str] | None = None, whisker: float = 1.5) -> pd.DataFrame:
    """Nombre de points hors moustaches (règle IQR) par machine et par capteur : ce que montrent les boîtes."""
    sensors = sensors or list(SENSOR_LABELS)
    rows = {}
    for machine, group in data.groupby("machine_id"):
        counts = {}
        for sensor in sensors:
            values = group[sensor].dropna()
            q1, q3 = values.quantile([0.25, 0.75])
            spread = q3 - q1
            counts[sensor] = int(((values < q1 - whisker * spread) | (values > q3 + whisker * spread)).sum())
        rows[machine] = counts
    return pd.DataFrame.from_dict(rows, orient="index")


def valuesAtBounds(data: pd.DataFrame, sensors: list[str] | None = None) -> pd.DataFrame:
    """Minimum et maximum de chaque capteur, et nombre de mesures exactement sur ces bornes.

    Beaucoup de valeurs pile sur une borne ronde évoquent une saturation du capteur
    ou un écrêtage en amont, plutôt qu'une mesure réelle.
    """
    sensors = sensors or list(SENSOR_LABELS)
    rows = []
    for sensor in sensors:
        values = data[sensor].dropna()
        low, high = values.min(), values.max()
        rows.append({"capteur": sensor, "min": low, "mesures au min": int((values == low).sum()),
                     "max": high, "mesures au max": int((values == high).sum())})
    return pd.DataFrame(rows).set_index("capteur")
