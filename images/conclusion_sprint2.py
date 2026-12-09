"""Infographies de conclusion du sprint 2 : le parcours en 8 étapes et le résultat final.

Les chiffres viennent des sorties de Sprint2.ipynb (sections 1 à 12) : les mettre à jour ici si le notebook change.

Régénérer : .venv/Scripts/python images/conclusion_sprint2.py images
  -> images/conclusion_parcours.png et images/conclusion_resultat.png
"""
import sys
import textwrap
from pathlib import Path

import matplotlib.pyplot as plt
from matplotlib.patches import Circle, FancyBboxPatch

OUT_DIR = Path(sys.argv[1])
INK, INK2, LINE, CARD = "#191919", "#5c5c5c", "#d9dde3", "#f6f8fb"
BLUE, ORANGE, GRAY = "#257de0", "#f47230", "#c9ced6"

plt.rcParams.update({"font.family": "DejaVu Sans", "text.color": INK})


def wrap(text, width):
    # espaces insécables (typographie française) : jamais de « : » ou de « ? » en début de ligne
    for a, b in ((" :", " :"), (" ;", " ;"), (" ?", " ?"), ("« ", "« "), (" »", " »")):
        text = text.replace(a, b)
    return "\n".join(textwrap.fill(par, width) for par in text.split("\n"))


# ---------------------------------------------------------------------------
# 1. Le parcours en 8 étapes
# ---------------------------------------------------------------------------
STEPS = [
    ("Les données",
     "134 280 heures de mesures sur 15 machines, avec 88 informations par heure : capteurs, incidents, maintenance. "
     "La question posée au modèle : une panne va-t-elle arriver dans les 24 h ?",
     "88", "informations par heure"),
    ("Découper dans le temps",
     "J'apprends sur le passé (juin 2025 → février 2026), je règle sur la période suivante, et je vérifie sur la toute fin. "
     "Comme en vrai : le modèle ne voit jamais le futur.",
     "70 / 15 / 15 %", "apprentissage / réglage / contrôle"),
    ("Choisir la bonne mesure",
     "Seules 17 % des heures précèdent une panne. Un modèle qui répond toujours « tout va bien » a 83 % de bonnes réponses… "
     "et ne détecte aucune panne. Je mesure donc le rappel (pannes détectées) et la précision (alertes justes).",
     "83 %", "de bonnes réponses sans rien détecter"),
    ("Préparer les données",
     "Je comble les trous : 0 quand il n'y a pas eu d'incident, une valeur typique sinon. "
     "Et je compte les pannes plus fort à l'apprentissage, pour que le modèle ne les ignore pas.",
     "43", "colonnes avec des trous"),
    ("Comparer 3 modèles",
     "Régression logistique, XGBoost et forêt aléatoire obtiennent des scores proches. "
     "La forêt est un peu devant. Le hasard ferait 0,17 : les modèles font 3,5 fois mieux.",
     "0,61", "PR-AUC de la forêt (hasard : 0,17)"),
    ("Régler la forêt avec Optuna",
     "30 essais de réglage en 30 min, chacun guidé par les précédents. "
     "Le score ne monte pas, mais le modèle n'apprend plus « par cœur » : il est aussi bon sur des données nouvelles que sur celles qu'il connaît.",
     "0,38 → 0,08", "écart de F1 entre apprentissage et contrôle"),
    ("Choisir le seuil d'alerte",
     "Le modèle donne une probabilité de panne. Je déclenche l'alerte dès 25 % au lieu de 50 % : "
     "on rate 3 fois moins de pannes, au prix de beaucoup plus de fausses alertes.",
     "1 622 → 542", "pannes manquées sur le contrôle"),
    ("Comprendre le modèle",
     "Il s'appuie surtout sur les incidents récents ; les capteurs comptent peu un par un. "
     "Sans les compteurs d'incidents, les autres features d'incidents prennent le relais.",
     "n° 1", "nombre d'incidents des dernières 24 h"),
]

fig = plt.figure(figsize=(16, 16.2), dpi=150)
ax = fig.add_axes([0, 0, 1, 1])
ax.set_xlim(0, 16)
ax.set_ylim(0, 16.2)
ax.axis("off")

ax.text(0.6, 15.6, "Sprint 2 : prédire une panne dans les 24 h", fontsize=26, weight="bold", va="center")
ax.text(0.6, 15.0, "Le parcours en 8 étapes, de la donnée brute à l'alerte", fontsize=15, color=INK2, va="center")

COL_X, CARD_W, CARD_H, TOP, GAP = (0.6, 8.2), 7.2, 2.75, 14.4, 0.3
for i, (title, body, key, key_caption) in enumerate(STEPS):
    col, row = i % 2, i // 2
    x, y = COL_X[col], TOP - (row + 1) * CARD_H - row * GAP
    ax.add_patch(FancyBboxPatch((x, y), CARD_W, CARD_H, boxstyle="round,pad=0,rounding_size=0.18",
                                facecolor=CARD, edgecolor=LINE, linewidth=1.2))
    ax.add_patch(Circle((x + 0.55, y + CARD_H - 0.55), 0.32, color=BLUE))
    ax.text(x + 0.55, y + CARD_H - 0.55, str(i + 1), color="white", fontsize=15, weight="bold", ha="center", va="center")
    ax.text(x + 1.05, y + CARD_H - 0.55, title, fontsize=15, weight="bold", va="center")
    ax.text(x + 0.35, y + CARD_H - 1.0, wrap(body, 74), fontsize=11, color=INK, va="top", linespacing=1.45)
    ax.plot([x + 0.35, x + CARD_W - 0.35], [y + 0.8, y + 0.8], color=LINE, linewidth=1)
    ax.text(x + 0.35, y + 0.42, key, fontsize=17, weight="bold", color=BLUE, va="center")
    ax.text(x + CARD_W - 0.35, y + 0.42, key_caption, fontsize=10.5, color=INK2, va="center", ha="right")

# Bilan
by = 0.3
ax.add_patch(FancyBboxPatch((0.6, by), 14.8, 1.6, boxstyle="round,pad=0,rounding_size=0.18",
                            facecolor="#eaf3fd", edgecolor=BLUE, linewidth=1.5))
ax.text(0.95, by + 1.2, "En résumé", fontsize=14, weight="bold", color=BLUE, va="center")
ax.text(0.95, by + 0.55,
        "Le modèle détecte 84 % des pannes sur la période de contrôle, mais 3 alertes sur 4 sont fausses.\n"
        "Pour faire mieux, il faut surtout de meilleures informations venant des capteurs.",
        fontsize=11.5, va="center", linespacing=1.5)

fig.savefig(OUT_DIR / "conclusion_parcours.png", facecolor="white")
plt.close(fig)


# ---------------------------------------------------------------------------
# 2. Le résultat : avant / après le choix du seuil, sur la période de contrôle (test)
# ---------------------------------------------------------------------------
def dot_grid(ax, n_on, color_on, color_off, label_on, label_off):
    """Grille de 100 points : n_on points colorés, le reste en couleur secondaire, avec étiquettes texte."""
    for k in range(100):
        r, c = divmod(k, 10)
        ax.add_patch(Circle((c + 0.5, 9.5 - r), 0.38, color=color_on if k < n_on else color_off))
    ax.set_xlim(0, 10)
    ax.set_ylim(-2.1, 10)
    ax.set_aspect("equal")
    ax.axis("off")
    ax.add_patch(Circle((0.5, -0.75), 0.3, color=color_on))
    ax.text(1.0, -0.75, f"{n_on} {label_on}", fontsize=12, va="center", weight="bold")
    ax.add_patch(Circle((0.5, -1.65), 0.3, color=color_off))
    ax.text(1.0, -1.65, f"{100 - n_on} {label_off}", fontsize=12, va="center", color=INK2)


fig, axes = plt.subplots(2, 2, figsize=(13, 14.5), dpi=150)
fig.subplots_adjust(left=0.2, right=0.97, top=0.86, bottom=0.1, wspace=0.15, hspace=0.18)
fig.text(0.03, 0.955, "Le résultat sur la période de contrôle", fontsize=24, weight="bold")
fig.text(0.03, 0.925, "Avril à juin 2026 : des heures que le modèle n'a jamais vues", fontsize=14, color=INK2)
fig.text(0.2 + 0.385 * 0.5, 0.885, "Sur 100 pannes réelles…", fontsize=15, weight="bold", ha="center")
fig.text(0.2 + 0.385 * 1.5 + 0.02, 0.885, "Sur 100 alertes levées…", fontsize=15, weight="bold", ha="center")

rows = [
    ("Alerte si probabilité\n≥ 50 %\n(par défaut)", 53, 60),
    ("Alerte si probabilité\n≥ 25 %\n(seuil retenu)", 84, 23),
]
for r, (label, detected, true_alerts) in enumerate(rows):
    dot_grid(axes[r, 0], detected, BLUE, ORANGE, "détectées", "manquées")
    dot_grid(axes[r, 1], true_alerts, BLUE, GRAY, "vraies pannes", "fausses alertes")
    y_mid = axes[r, 0].get_position().y0 + axes[r, 0].get_position().height * 0.58
    fig.text(0.03, y_mid, label, fontsize=13, weight="bold", va="center", linespacing=1.5)

fig.text(0.03, 0.025,
         "Abaisser le seuil fait passer les pannes détectées de 53 à 84 sur 100 (3 fois moins de pannes manquées),\n"
         "mais seule 1 alerte sur 4 est une vraie panne : environ 15 alertes par machine et par jour.\n"
         "C'est un choix de compromis, à valider avec l'équipe de maintenance.",
         fontsize=11.5, color=INK, linespacing=1.5)
fig.savefig(OUT_DIR / "conclusion_resultat.png", facecolor="white")
plt.close(fig)
print("ok :", OUT_DIR / "conclusion_parcours.png", OUT_DIR / "conclusion_resultat.png")
