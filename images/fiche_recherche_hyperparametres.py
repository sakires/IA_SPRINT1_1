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
pts_grid = np.array([(x, y) for x in np.log10([5, 20, 50, 100, 300]) for y in [0.1, 0.2, 0.3, 0.4, 0.5]])  # = la grille déclarée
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
     "625 essais ≈ 13 h"),
    ("Randomized Search", "RandomizedSearchCV", ORANGE, pts_rand, None,
     "Tire N combinaisons AU HASARD\ndans des distributions.",
     ["+ budget fixe (n_iter)", "+ valeurs continues, parallèle facile"],
     ["− n'apprend rien des essais passés", "− peut rater la bonne zone"],
     "30 essais ≈ 38 min"),
    ("Optuna", "TPE + élagage", AQUA, pts_opt, pruned,
     "Choisit chaque essai d'après les\nPRÉCÉDENTS ; arrête les mauvais tôt.",
     ["+ se concentre sur les bonnes zones", "+ élagage = calcul économisé"],
     ["− dépendance en plus, plus de code", "− séquentiel ; risque de surapprendre la CV"],
     "30 essais : 30 min (mesuré)"),
]

H = 10.6  # hauteur en pouces ; les positions verticales se donnent en pouces depuis le haut


def Y(inches):
    return 1 - inches / H


SNIPPETS = [
    'grid = {"modele__min_samples_leaf":\n'
    '            [5, 20, 50, 100, 300],\n'
    '        "modele__max_features":\n'
    '            [0.1, 0.2, 0.3, 0.4, 0.5]}\n'
    'search = GridSearchCV(pipe, grid,\n'
    '    cv=TimeSeriesSplit(4),\n'
    '    scoring="average_precision")\n'
    '# 5 × 5 = 25 essais, tous lancés',

    'dists = {"modele__min_samples_leaf":\n'
    '             randint(5, 301),\n'
    '         "modele__max_features":\n'
    '             uniform(0.05, 0.45)}  # 0,05→0,5\n'
    'search = RandomizedSearchCV(pipe, dists,\n'
    '    n_iter=25, cv=TimeSeriesSplit(4),\n'
    '    scoring="average_precision",\n'
    '    random_state=0)',

    'def objective(trial):\n'
    '    leaf = trial.suggest_int(\n'
    '        "min_samples_leaf", 5, 300, log=True)\n'
    '    feat = trial.suggest_float(\n'
    '        "max_features", 0.05, 0.5)\n'
    '    ...  # CV + trial.report / should_prune\n'
    '    return pr_auc_moyenne\n'
    'study = optuna.create_study(direction="maximize")\n'
    'study.optimize(objective, n_trials=25)',
]

fig = plt.figure(figsize=(13, H), dpi=150, facecolor="white")
fig.text(0.04, Y(0.39), "Régler des hyperparamètres : 3 façons de choisir les essais", fontsize=18, weight="bold")
fig.text(0.04, Y(0.67), "Même budget de 25 essais sur 2 hyperparamètres. Fond : paysage de score illustratif "
         "(plus foncé = meilleure PR-AUC), ★ = meilleur réglage.", fontsize=10.5, color=INK2)

for i, (name, sub, color, pts, prn, definition, pros, cons, cost) in enumerate(panels):
    left = 0.04 + i * 0.32
    # En-tête : pastille de couleur + nom en encre de texte
    fig.patches.append(FancyBboxPatch((left, Y(1.29)), 0.012, 0.26 / H, boxstyle="round,pad=0,rounding_size=0.003",
                                      transform=fig.transFigure, color=color))
    fig.text(left + 0.02, Y(1.26), name, fontsize=14.5, weight="bold")
    fig.text(left + 0.02, Y(1.47), sub, fontsize=9.5, color=INK2, family="DejaVu Sans Mono")

    ax = fig.add_axes([left + 0.02, Y(4.3), 0.25, 2.58 / H])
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

    y = 4.95
    fig.text(left + 0.02, Y(y), definition, fontsize=10.5, weight="bold", va="top", linespacing=1.35)
    y += 0.62
    for line in pros + cons:
        fig.text(left + 0.02, Y(y), line, fontsize=9.5, va="top", color=INK)
        y += 0.26

    # Exemple de déclaration
    y += 0.08
    fig.text(left + 0.02, Y(y), "Exemple de déclaration", fontsize=9, va="top", color=INK2, weight="bold")
    y += 0.24
    box_h = 1.45
    fig.patches.append(FancyBboxPatch((left + 0.015, Y(y + box_h)), 0.272, box_h / H,
                                      boxstyle="round,pad=0,rounding_size=0.006", transform=fig.transFigure,
                                      facecolor="#f6f6f6", edgecolor=GRID))
    fig.text(left + 0.024, Y(y + 0.1), SNIPPETS[i], fontsize=7.2, va="top", family="DejaVu Sans Mono",
             color=INK, linespacing=1.38)
    y += box_h + 0.16
    fig.text(left + 0.02, Y(y), "Coût chez nous :", fontsize=9.5, va="top", color=INK2)
    fig.text(left + 0.115, Y(y), cost, fontsize=9.5, va="top", weight="bold")

# Bandeau : mon choix
top, h = 9.25, 1.18
fig.patches.append(FancyBboxPatch((0.04, Y(top + h)), 0.92, h / H, boxstyle="round,pad=0,rounding_size=0.008",
                                  transform=fig.transFigure, facecolor="#f4f4f4", edgecolor=GRID))
fig.patches.append(FancyBboxPatch((0.04, Y(top + h)), 0.006, h / H, boxstyle="square,pad=0",
                                  transform=fig.transFigure, color=AQUA))
fig.text(0.06, Y(top + 0.3), "Mon choix pour la Random Forest : Optuna", fontsize=12.5, weight="bold")
fig.text(0.06, Y(top + 0.56), "Un essai coûte ≈ 1 min 15 (forêt de 100 arbres, 4 découpages TimeSeriesSplit) et le TP dure 1 h  →  "
         "chaque essai doit profiter des précédents.", fontsize=9.8)
fig.text(0.06, Y(top + 0.79), "Les 1ers découpages sont les moins chers  →  l'élagage coupe tôt.     La forêt occupe déjà "
         "les 8 cœurs  →  le séquentiel ne coûte rien.", fontsize=9.8)
fig.text(0.06, Y(top + 1.02), "Seuil de décision (un seul paramètre, sans réentraînement)  →  une simple grille suffit.",
         fontsize=9.8)

OUT.parent.mkdir(parents=True, exist_ok=True)
fig.savefig(OUT, facecolor="white")
print(OUT, "pruned:", int(pruned.sum()))
