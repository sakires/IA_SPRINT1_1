# Synthèse : optimisation des hyperparamètres de la Random Forest

*InduSense, sprint 2. Prédiction d'une panne dans les 24 h. Détails : [Sprint2.ipynb](Sprint2.ipynb), section 10, et [fiche_recherche_hyperparametres.md](fiche_recherche_hyperparametres.md).*

## Méthode : Optuna

Optuna choisit chaque nouvel essai d'après les résultats des précédents (algorithme TPE) et arrête en route les essais mal partis (élagage). Je l'ai préféré à Grid Search et à Randomized Search pour trois raisons :

- **Un essai coûte cher**, environ 1 min 15 (4 découpages de validation croisée), **et le TP dure 1 h.** Une grille de 4 hyperparamètres × 5 valeurs demanderait environ 13 h. Une recherche aléatoire n'apprendrait rien de ses essais.
- **L'élagage s'accorde avec la validation croisée temporelle** : les premiers découpages sont les moins chers, donc un mauvais réglage est arrêté avant les plus coûteux. Ici, il a économisé environ 7 min sur 30.
- **Les essais séquentiels ne coûtent rien** : la forêt occupe déjà les 8 cœurs.

## Protocole

| | |
|---|---|
| Modèle | Random Forest, le meilleur des trois modèles comparés (PR-AUC de validation 0,606) |
| Espace de recherche | `min_samples_leaf` 5–300 (échelle log), `max_depth` {6, 10, 15, 20, 30, sans limite}, `max_features` 0,05–0,5, `max_samples` 0,3–1,0 |
| Validation croisée | `TimeSeriesSplit` en 4 découpages, **sur le train uniquement**, trié par date. L'imputation est recalculée sur chaque découpage (`Pipeline`) |
| Métrique optimisée | **PR-AUC moyenne** : adaptée aux 17 % de pannes, et indépendante du seuil |
| Essais | **30** (21 complets, 9 élagués), en 30 min. Forêts de 100 arbres pendant la recherche, 300 pour le modèle final |

## Résultats

**Meilleur réglage** : `min_samples_leaf=35`, `max_depth=10`, `max_features≈0,17`, `max_samples≈0,48`, pour une PR-AUC de 0,589 en validation croisée. La recherche a convergé dès l'essai 11.

**Avant / après sur le jeu de test** (utilisé une seule fois, seuil 0,5) :

| | rappel | précision | F1 | PR-AUC | écart F1 train − test |
|---|---|---|---|---|---|
| Avant (réglage à la main) | 0,497 | 0,672 | 0,572 | 0,629 | 0,379 |
| Après (Optuna) | **0,534** | 0,597 | 0,564 | 0,621 | **0,081** |

- **Le surapprentissage a fortement baissé.** L'écart de F1 entre train et test passe de 0,38 à 0,08, et celui de PR-AUC de 0,36 à 0,12. La PR-AUC de test (0,621) dépasse celle de la validation croisée (0,589) : le réglage n'a pas surappris les découpages.
- **La performance globale ne change pas** : PR-AUC et F1 baissent de 0,008, un écart très faible. Le modèle réglé détecte plus de pannes (rappel +0,037), avec plus de fausses alertes.
- **Hyperparamètres les plus influents** (selon Optuna) : `max_samples` (72 %), puis `max_features` (22 %). `min_samples_leaf` et `max_depth` pèsent 3 % chacun, mais ce classement repose sur 21 essais seulement, et `max_depth` a vite été fixé à 10, ce qui laisse peu de variation à mesurer.

## Seuil de décision : rappel de 0,80

Une panne manquée coûte plus cher qu'une fausse alerte. J'ai donc baissé le seuil de décision pour **détecter au moins 80 % des pannes**. Choisi par validation croisée sur le train, le seuil (0,27) ne donnait que 0,73 de rappel en validation, car les probabilités dérivent dans le temps. Je l'ai recalibré sur la validation : **0,248**.

| Seuil de décision, mesuré sur le test (à titre d'information) | rappel | précision | pannes manquées | alertes |
|---|---|---|---|---|
| 0,5 : seuil par défaut, avant réglage | 0,534 | 0,597 | 1 622 | 3 109 |
| 0,248 : recalibré sur la validation pour un rappel ≥ 0,80 | **0,844** | 0,226 | **542** | 12 977 |

## Conclusion

Je retiens la forêt réglée, avec un seuil de 0,248. Elle est **plus fiable** que la forêt réglée à la main (elle n'apprend plus le train par cœur), et elle détecte **84 % des pannes**, au prix d'environ 3 fausses alertes sur 4 (environ 15 alertes par machine et par jour). Le réglage ne fait pas dépasser le plafond d'environ 0,62 de PR-AUC, commun aux trois modèles : seules de meilleures features feront monter la précision à rappel égal.

**Limites** : 30 essais seulement, 100 arbres pendant la recherche, `max_depth=None` jamais essayé. Le seuil doit être recalibré régulièrement, et le test, déjà utilisé pour la comparaison avant/après, n'a servi qu'à titre d'information pour le seuil.
