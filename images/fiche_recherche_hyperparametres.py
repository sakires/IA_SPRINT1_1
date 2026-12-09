"""Fiche graphique de révision : Grid Search, Randomized Search, Optuna.

Régénérer : .venv/Scripts/python images/fiche_recherche_hyperparametres.py images/fiche_recherche_hyperparametres.png
"""
import sys
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
from matplotlib.patches import FancyBboxPatch

OUT = Path(sys.argv[1])
INK, INK2, GRID = "#191919", "#666666", "#e6e6e6"
BLUE, ORANGE, AQUA = "#257de0", "#f47230", "#00b894"
RAMP = ["#ffffff", "#cce3fd", "#9dc8f7", "#6aabf1"]  # séquentiel bleu, clair -> foncé

plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 10, "text.color": INK,
                     "axes.labelcolor": INK2, "xtick.color": INK2, "ytick.color": INK2})

# Paysage de score illustratif : x = log10(min_samples_leaf) dans [0.7, 2.5], y = max_features dans [0.05, 0.5]
xs, ys = np.linspace(0.7, 2.5, 200), np.linspace(0.05, 0.5, 200)
XX, YY = np.meshgrid(xs, ys)
OPT = (1.62, 0.17)


def score(x, y):
    return 0.61 - 0.05 * ((x - OPT[0]) / 0.45) ** 2 - 0.05 * ((y - OPT[1]) / 0.12) ** 2 + 0.01 * np.sin(3 * x) * np.cos(9 * y)


rng = np.random.default_rng(3)
pts_grid = np.array([(x, y) for x in np.linspace(0.85, 2.35, 5) for y in np.linspace(0.1, 0.45, 5)])
pts_rand = np.column_stack([rng.uniform(0.75, 2.45, 25), rng.uniform(0.07, 0.48, 25)])
explore = np.column_stack([rng.uniform(0.7, 2.5, 7), rng.uniform(0.05, 0.5, 7)])
exploit = np.column_stack([rng.normal(OPT[0], 0.18, 18), rng.normal(OPT[1], 0.045, 18)])
pts_opt = np.vstack([explore, np.clip(exploit, [0.72, 0.06], [2.48, 0.49])])
pruned = np.array([score(x, y) < 0.555 for x, y in pts_opt]) & (np.arange(25) >= 5)

panels = [
    ("Grid Search", "GridSearchCV", BLUE, pts_grid, None,
     "Essaie TOUTES les combinaisons\nd'une grille de valeurs.",
     ["+ exhaustive sur la grille", "+ simple, 100 % reproductible"],
     ["− explose : 5 valeurs × 4 params = 625", "− ne voit que les valeurs listées"],
     "≈ 26 h"),
    ("Randomized Search", "RandomizedSearchCV", ORANGE, pts_rand, None,
     "Tire N combinaisons AU HASARD\ndans des distributions.",
     ["+ budget fixe (n_iter)", "+ valeurs continues, parallèle facile"],
     ["− n'apprend rien des essais passés", "− peut rater la bonne zone"],
     "≈ 1 h 40"),
    ("Optuna", "TPE + élagage", AQUA, pts_opt, pruned,
     "Choisit chaque essai d'après les\nPRÉCÉDENTS ; arrête les mauvais tôt.",
     ["+ se concentre sur les bonnes zones", "+ élagage = calcul économisé"],
     ["− dépendance en plus, plus de code", "− séquentiel ; risque de surapprendre la CV"],
     "≈ 1 h – 1 h 20"),
]

fig = plt.figure(figsize=(13, 8.6), dpi=150, facecolor="white")
fig.text(0.04, 0.955, "Régler des hyperparamètres : 3 façons de choisir les essais", fontsize=18, weight="bold")
fig.text(0.04, 0.922, "Même budget de 25 essais sur 2 hyperparamètres. Fond : paysage de score illustratif "
         "(plus foncé = meilleure PR-AUC), ★ = meilleur réglage.", fontsize=10.5, color=INK2)

for i, (name, sub, color, pts, prn, definition, pros, cons, cost) in enumerate(panels):
    left = 0.04 + i * 0.32
    # En-tête : pastille de couleur + nom en encre de texte
    fig.patches.append(FancyBboxPatch((left, 0.855), 0.012, 0.03, boxstyle="round,pad=0,rounding_size=0.003",
                                      transform=fig.transFigure, color=color))
    fig.text(left + 0.02, 0.858, name, fontsize=14.5, weight="bold")
    fig.text(left + 0.02, 0.835, sub, fontsize=9.5, color=INK2, family="DejaVu Sans Mono")

    ax = fig.add_axes([left + 0.02, 0.50, 0.25, 0.30])
    ax.contourf(XX, YY, score(XX, YY), levels=[-1, 0.53, 0.57, 0.595, 1], colors=RAMP)
    if prn is None:
        ax.scatter(pts[:, 0], pts[:, 1], s=46, color=color, edgecolor="white", linewidth=1.5, zorder=3, clip_on=False)
    else:
        order = np.arange(len(pts))
        keep = ~prn
        ax.scatter(pts[keep & (order < 7), 0], pts[keep & (order < 7), 1], s=46, facecolor="white",
                   edgecolor=color, linewidth=2, zorder=3, label="exploration (au hasard)")
        ax.scatter(pts[keep & (order >= 7), 0], pts[keep & (order >= 7), 1], s=46, color=color,
                   edgecolor="white", linewidth=1.5, zorder=3, label="guidés par le TPE")
        ax.scatter(pts[prn, 0], pts[prn, 1], s=46, marker="x", color=INK2, linewidth=1.8, zorder=3,
                   label="élagués (arrêtés tôt)")
        ax.legend(loc="upper right", fontsize=7.5, frameon=True, framealpha=0.92, edgecolor=GRID, borderpad=0.5)
    ax.scatter(*OPT, s=170, marker="*", color=INK, edgecolor="white", linewidth=1, zorder=4)
    ax.set_xlim(0.7, 2.5); ax.set_ylim(0.05, 0.5)
    ax.set_xticks(np.log10([5, 20, 50, 100, 300])); ax.set_xticklabels([5, 20, 50, 100, 300], fontsize=8)
    ax.set_yticks([0.1, 0.3, 0.5]); ax.tick_params(labelsize=8, length=0)
    ax.set_xlabel("min_samples_leaf (log)", fontsize=8.5); ax.set_ylabel("max_features", fontsize=8.5)
    for s in ax.spines.values():
        s.set_color(GRID)

    y = 0.42
    fig.text(left + 0.02, y, definition, fontsize=10.5, weight="bold", va="top", linespacing=1.35)
    y -= 0.075
    for line in pros + cons:
        fig.text(left + 0.02, y, line, fontsize=9.5, va="top", color=INK)
        y -= 0.03
    fig.text(left + 0.02, y - 0.012, "Coût estimé chez nous :", fontsize=9.5, va="top", color=INK2)
    fig.text(left + 0.165, y - 0.012, cost, fontsize=9.5, va="top", weight="bold")

# Bandeau : mon choix
fig.patches.append(FancyBboxPatch((0.04, 0.02), 0.92, 0.135, boxstyle="round,pad=0,rounding_size=0.008",
                                  transform=fig.transFigure, facecolor="#f4f4f4", edgecolor=GRID))
fig.patches.append(FancyBboxPatch((0.04, 0.02), 0.006, 0.135, boxstyle="square,pad=0",
                                  transform=fig.transFigure, color=AQUA))
fig.text(0.06, 0.127, "Mon choix pour la Random Forest : Optuna", fontsize=12.5, weight="bold")
fig.text(0.06, 0.099, "Un essai coûte ≈ 2 min 30 (forêt de 300 arbres, 4 découpages TimeSeriesSplit)  →  "
         "chaque essai doit profiter des précédents.", fontsize=9.8)
fig.text(0.06, 0.073, "Les 1ers découpages sont les moins chers  →  l'élagage coupe tôt.     La forêt occupe déjà "
         "les 8 cœurs  →  le séquentiel ne coûte rien.", fontsize=9.8)
fig.text(0.06, 0.047, "Seuil de décision (un seul paramètre, sans réentraînement)  →  une simple grille suffit.", fontsize=9.8)

OUT.parent.mkdir(parents=True, exist_ok=True)
fig.savefig(OUT, facecolor="white")
print(OUT, "pruned:", int(pruned.sum()))
