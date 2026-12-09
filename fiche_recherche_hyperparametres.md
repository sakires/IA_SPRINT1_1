# Fiche : Grid Search, Randomized Search ou Optuna ?

*Comment régler les hyperparamètres de la Random Forest d'InduSense (prédiction de panne à 24 h, sprint 2).*

![Fiche de révision : Grid Search, Randomized Search et Optuna](images/fiche_recherche_hyperparametres.png)

*Fiche de révision. Les points montrent quelles combinaisons chaque méthode essaie, avec le même budget de 25 essais, et l'encadré dessous donne l'exemple de déclaration correspondant (les noms `modele__…` désignent l'étape `modele` du `Pipeline`). La grille dessinée est exactement celle de la déclaration. Le paysage de score en fond est illustratif, pas mesuré. L'image se régénère avec `images/fiche_recherche_hyperparametres.py`.*

## 1. Le problème à résoudre

Un **hyperparamètre** est un réglage que je choisis avant l'entraînement, et que le modèle n'apprend pas seul. Pour la Random Forest, ce sont par exemple `min_samples_leaf` (taille minimale d'une feuille), `max_depth` (profondeur des arbres) ou `max_features` (nombre de features tirées à chaque coupure). Les régler, c'est essayer des combinaisons et garder celle qui obtient le meilleur score en validation croisée.

Dans [Sprint2.ipynb](Sprint2.ipynb), la forêt est réglée à la main (`min_samples_leaf=20`) et elle surapprend : F1 de 0,95 en train contre 0,55 en validation. Il faut donc chercher de meilleurs réglages, et les trois méthodes ci-dessous diffèrent par **la façon de choisir les combinaisons à essayer**.

**Ce qu'une combinaison coûte dans mon cas.** Un entraînement de la forêt de la section 9 (300 arbres, 9 features par coupure) sur le train complet (93 990 heures × 88 features) prend 70 à 80 secondes sur 8 cœurs. Avec une validation croisée temporelle en 4 découpages (`TimeSeriesSplit`), chaque combinaison demande l'équivalent de 2 entraînements complets (sur 1/5, 2/5, 3/5 puis 4/5 du train). Pendant la recherche réelle (forêts de 100 arbres, jusqu'à 44 features par coupure), j'ai mesuré **75 s en moyenne par essai complet, de 30 s à 2 min 20** selon le réglage. Chaque essai est donc cher, et c'est ce qui décide du choix.

## 2. Les trois méthodes

### Grid Search (recherche sur grille) : `GridSearchCV`

**Principe.** Je donne une liste de valeurs pour chaque hyperparamètre, et la méthode essaie **toutes les combinaisons**, c'est-à-dire le produit cartésien des listes. Par exemple, 5 valeurs pour 4 hyperparamètres donnent 5⁴ = 625 combinaisons.

- **Avantages** : exhaustive sur la grille, simple à comprendre et à expliquer, résultat parfaitement reproductible, intégrée à scikit-learn.
- **Limites** : le nombre d'essais **explose** avec le nombre d'hyperparamètres. Elle ne teste que les valeurs que j'ai écrites : si le bon réglage est `min_samples_leaf=35` et que ma grille contient 20 et 50, elle ne le trouvera jamais. Elle gaspille aussi beaucoup d'essais sur des hyperparamètres qui comptent peu : avec 5 valeurs de `max_depth` qui donnent toutes le même score, chaque valeur utile des autres réglages est payée 5 fois.

### Randomized Search (recherche aléatoire) : `RandomizedSearchCV`

**Principe.** Je donne une **distribution** pour chaque hyperparamètre (par exemple « entier entre 5 et 300, sur une échelle logarithmique »), et la méthode tire au hasard un nombre fixé de combinaisons (`n_iter`).

- **Avantages** : je choisis le budget (`n_iter=30`) quel que soit le nombre d'hyperparamètres. Chaque essai teste une valeur **différente** de chaque hyperparamètre, donc elle explore beaucoup mieux ceux qui comptent vraiment (c'est le résultat classique de Bergstra et Bengio, 2012). Elle accepte des valeurs continues, elle est intégrée à scikit-learn, et ses essais sont **indépendants**, donc faciles à lancer en parallèle.
- **Limites** : elle **n'apprend rien** des essais précédents. Le 30ᵉ tirage peut retomber dans une zone dont on sait déjà qu'elle est mauvaise. Avec un petit budget, elle peut manquer de peu la bonne zone, et il n'y a aucune garantie de couverture.

### Optuna (optimisation bayésienne)

**Principe.** Optuna est une bibliothèque qui choisit **chaque nouvel essai en fonction des résultats des précédents**. Après quelques essais au hasard, son algorithme par défaut, le **TPE** (*Tree-structured Parzen Estimator*), sépare les essais déjà faits en deux groupes : les meilleurs et les autres. Il propose ensuite des valeurs qui ressemblent aux meilleurs et peu aux autres. La recherche se concentre donc peu à peu sur les zones prometteuses. Optuna peut aussi **élaguer** (*pruning*) : il arrête en cours de route un essai dont les premiers résultats sont nettement moins bons que ceux des essais précédents.

On écrit une fonction `objective(trial)` qui tire les hyperparamètres (`trial.suggest_int`, `trial.suggest_float`…), entraîne le modèle et renvoie un score. Optuna l'appelle autant de fois que le budget le permet.

- **Avantages** : à budget égal, il trouve en général de meilleurs réglages que la recherche aléatoire, parce qu'il **ne gaspille pas d'essais** dans les zones déjà jugées mauvaises. L'élagage économise du temps de calcul. Il gère les espaces conditionnels (un hyperparamètre qui n'existe que si un autre a une certaine valeur) et fournit des graphiques d'analyse : importance de chaque hyperparamètre, historique des essais.
- **Limites** : c'est une **dépendance de plus** (`uv add optuna`), et le code est un peu plus long qu'un `RandomizedSearchCV`. Ses essais sont **séquentiels** par nature : en parallèle, chaque essai profite moins des précédents. Le chemin suivi est plus difficile à expliquer qu'une grille. Avec beaucoup d'essais, il peut **surapprendre la validation croisée**, c'est-à-dire trouver un réglage qui colle aux découpages plutôt qu'aux données. L'élagage peut enfin arrêter un essai qui se serait rattrapé sur les découpages suivants.

## 3. Comparaison

| | Grid Search | Randomized Search | Optuna |
|---|---|---|---|
| Choix des essais | toutes les combinaisons d'une grille | tirages au hasard | guidé par les essais précédents (TPE) |
| Budget | imposé par la grille (5⁴ = 625 essais) | fixé par moi (`n_iter`) | fixé par moi (`n_trials`) |
| Valeurs continues | non, seulement les valeurs listées | oui | oui |
| Apprend des essais passés | non | non | **oui** |
| Arrêt des mauvais essais | non | non | **oui** (élagage) |
| Parallélisme | facile | facile | possible, mais moins efficace |
| Dépendance | scikit-learn | scikit-learn | `optuna` en plus |
| Reproductibilité | totale | avec `random_state` | avec une graine du *sampler* (en séquentiel) |
| Adaptée à | 1 ou 2 hyperparamètres, peu de valeurs | budget moyen, essais peu chers | **essais chers**, plusieurs hyperparamètres |
| Coût dans mon cas | 625 × 75 s ≈ **13 h** (estimé) | 30 × 75 s ≈ **38 min** (estimé) | 30 essais, dont 9 élagués : **30 min** (mesuré) |

*Pour Grid Search et Randomized Search, les durées sont des estimations tirées de la durée moyenne mesurée d'un essai complet (75 s). Pour Optuna, c'est la durée réelle de la recherche. L'élagage a économisé environ 7 min : les 9 essais arrêtés ont duré 27 s en moyenne au lieu de 75 s.*

## 4. Mon choix : Optuna

J'ai choisi **Optuna** pour régler la Random Forest, pour quatre raisons liées à mon cas.

**1. Chaque essai coûte environ 1 min 15, et le TP dure 1 h.** C'est la situation pour laquelle l'optimisation bayésienne est faite : quand un essai est cher et le budget serré, il vaut mieux réfléchir avant de le lancer. Une grille raisonnable (4 hyperparamètres × 5 valeurs) demanderait environ 13 h de calcul. Avec un budget de 30 essais, Optuna concentre ses tirages sur les bonnes zones au lieu de les répartir au hasard.

**2. L'élagage tombe bien avec la validation croisée temporelle.** Avec `TimeSeriesSplit`, le premier découpage entraîne sur 1/5 du train, le dernier sur 4/5 : les premiers découpages sont **les moins chers**. Je fais remonter à Optuna le score obtenu après chaque découpage (`trial.report`). Un réglage visiblement mauvais est alors arrêté après les découpages bon marché, avant de payer les plus chers.

**3. Les essais séquentiels ne sont pas un handicap ici.** La forêt utilise déjà les 8 cœurs pendant son entraînement (`n_jobs=-1`). Lancer plusieurs essais en parallèle ne ferait que se partager les mêmes cœurs. Le principal défaut d'Optuna par rapport à la recherche aléatoire, c'est-à-dire un parallélisme moins efficace, ne me coûte donc rien.

**4. Les hyperparamètres à régler sont continus et interagissent.** `min_samples_leaf`, `max_depth`, `max_features` et `max_samples` agissent tous sur le surapprentissage, et leurs effets se compensent : une feuille plus grosse joue le même rôle qu'un arbre moins profond. Une grille ne voit que les valeurs listées. Optuna explore des valeurs continues et apprend quelles combinaisons vont ensemble.

**Ce que j'accepte en échange :** ajouter une dépendance, écrire une fonction `objective`, et limiter le nombre d'essais (30, imposé par l'heure de TP), ce qui limite aussi le risque de surapprendre la validation croisée. La validation et le test restent en dehors de la recherche : ils servent à vérifier le réglage trouvé, pas à le choisir.

**Où je garderais une grille.** Pour le **seuil de décision**, un seul paramètre entre 0 et 1, une grille fine (de 0,05 à 0,60 par pas de 0,01) suffit et ne coûte rien. Il n'y a pas de modèle à réentraîner, juste un seuil à appliquer à des probabilités déjà calculées. Optuna ne servirait à rien là.

## 5. Mise en œuvre (section 10 du notebook)

- **Données** : le train seulement, **trié par `window_start`** avant `TimeSeriesSplit`. Le gold est trié par machine puis par heure : sans ce tri, les découpages couperaient par machine et non dans le temps.
- **Pipeline** : imputation puis forêt dans le même `Pipeline`, pour que la médiane soit recalculée sur chaque découpage, sans fuite d'information.
- **Objectif** : la **PR-AUC moyenne** sur les découpages. Elle juge le classement des heures à risque sans dépendre du seuil. Le seuil est choisi ensuite, séparément, pour atteindre le rappel visé (section 11 du notebook).
- **Espace de recherche** : `min_samples_leaf` de 5 à 300 (échelle log), `max_depth` de 6 à 30 ou sans limite, `max_features` de 0,05 à 0,5, `max_samples` de 0,3 à 1,0. `n_estimators` n'est pas recherché, car ajouter des arbres ne fait pas surapprendre une forêt : 100 arbres pendant la recherche pour tenir dans l'heure (assez pour classer les réglages entre eux), puis 300 pour le réentraînement final.
- **Optuna** : `TPESampler(seed=0)` pour la reproductibilité, `MedianPruner(n_startup_trials=5, n_warmup_steps=1)` pour ne rien élaguer avant 5 essais complets ni avant le 2ᵉ découpage. Budget de 30 essais, avec un garde-fou `timeout` de 45 min. Les essais sont enregistrés dans une base SQLite (`artifacts/optuna/rf_sprint2.db`), pour reprendre après un plantage et relire les résultats sans relancer.
- **Vérification** : réentraîner sur tout le train avec les meilleurs réglages, mesurer sur la validation, puis sur le test **une seule fois**, à la fin.

```python
import optuna
from sklearn.model_selection import TimeSeriesSplit

order = df.loc[X_train.index, "window_start"].sort_values().index
X_cv, y_cv = X_train.loc[order], y_train.loc[order]


def objective(trial):
    params = dict(
        min_samples_leaf=trial.suggest_int("min_samples_leaf", 5, 300, log=True),
        max_depth=trial.suggest_categorical("max_depth", [6, 10, 15, 20, 30, None]),
        max_features=trial.suggest_float("max_features", 0.05, 0.5),
        max_samples=trial.suggest_float("max_samples", 0.3, 1.0),
    )
    model = Pipeline([
        ("imputation", make_imputer()),
        ("modele", RandomForestClassifier(n_estimators=100, class_weight="balanced_subsample",
                                          n_jobs=-1, random_state=0, **params)),
    ])
    fold_scores = []
    for step, (tr, te) in enumerate(TimeSeriesSplit(n_splits=4).split(X_cv)):
        model.fit(X_cv.iloc[tr], y_cv.iloc[tr])
        fold_scores.append(average_precision_score(y_cv.iloc[te], model.predict_proba(X_cv.iloc[te])[:, 1]))
        trial.report(np.mean(fold_scores), step)
        if trial.should_prune():
            raise optuna.TrialPruned()
    return np.mean(fold_scores)


study = optuna.create_study(direction="maximize",
                            sampler=optuna.samplers.TPESampler(seed=0),
                            pruner=optuna.pruners.MedianPruner(n_startup_trials=5, n_warmup_steps=1))
study.optimize(objective, n_trials=30, timeout=45 * 60)
study.best_params
```

## 6. À retenir

- **Grid Search** : tout essayer sur une grille. Idéale pour 1 ou 2 paramètres, intenable au-delà.
- **Randomized Search** : tirer au hasard avec un budget fixe. Simple et efficace, mais elle n'apprend rien de ses essais.
- **Optuna** : chaque essai profite des précédents, et les mauvais sont arrêtés tôt. C'est le bon choix quand chaque essai est cher, ce qui est mon cas : environ 1 min 15 par combinaison pour la Random Forest, avec 1 h de TP.

Les résultats de la recherche (meilleur réglage, avant/après sur le test, surapprentissage, seuil de décision) sont dans [synthese_optimisation.md](synthese_optimisation.md).
