# Métriques d'évaluation : résumé

Ce que mesure chaque métrique, ses pièges, quand l'utiliser et **quelles valeurs viser** : classification binaire, multi-classes et régression, avec scikit-learn.

Notation : **p** = taux de positifs (part de la classe rare). Dans les colonnes « valeurs cibles », le **hasard** est le score d'un modèle sans intelligence : prédire toujours la classe majoritaire, alerter au hasard ou prédire la moyenne. Un modèle utile doit faire **nettement mieux que le hasard**. Les repères « bon » sont des ordres de grandeur courants, pas des seuils universels : la vraie cible dépend du métier et se compare toujours à une baseline.

## 1. Matrice de confusion (binaire)

| | prédit négatif | prédit positif |
|---|---|---|
| **réel négatif** | VN : vrai négatif | FP : fausse alerte |
| **réel positif** | FN : cas raté | VP : vrai positif |

Le **positif** est la classe qu'on cherche à détecter (panne, fraude, maladie…), en général la classe **rare**.
Avant de choisir une métrique, se demander : **qu'est-ce qui coûte le plus cher, un FN ou un FP ?**

Pour InduSense, chaque ligne est une machine à une heure donnée, et le positif est « panne dans les 24 h » :
- **VP** : l'alerte est partie et la machine serait tombée en panne. L'équipe maintenance a pu intervenir à temps ;
- **FN** : aucune alerte, et la machine tombe en panne. Arrêt de ligne, production perdue, réparation en urgence : c'est l'erreur la plus chère ;
- **FP** : alerte, mais la machine allait bien. Un technicien s'est déplacé pour rien, et à force les équipes ne croient plus aux alertes ;
- **VN** : pas d'alerte et pas de panne. C'est le cas normal.

Valeurs cibles : le moins possible de FN et de FP. Il faut compter les deux, parce qu'en baisser un fait monter l'autre quand on bouge le seuil.

## 2. Classification : métriques à seuil

Elles jugent la décision oui/non, prise avec un seuil sur la probabilité (0,5 par défaut). Entrée : `y_true`, `y_pred`.

| métrique | formule | mesure | piège | quand l'utiliser | valeurs cibles | vulgarisation (InduSense) |
|---|---|---|---|---|---|---|
| accuracy | (VP+VN) / total | part de prédictions justes | trompeuse si déséquilibre : « toujours négatif » a un bon score | classes équilibrées, erreurs de même coût | 0 à 1, parfait = 1. Hasard = **1 − p** (part de la classe majoritaire) : il faut la dépasser nettement, sinon le modèle ne sert à rien | Sur 100 heures-machine, combien le modèle a bien classées. Comme 83 heures sur 100 n'ont pas de panne à venir, un modèle qui dit toujours « tout va bien » a 83 % sans jamais prévenir l'atelier d'une seule panne. |
| balanced accuracy | (rappel + spécificité) / 2 | accuracy moyenne par classe | peu parlante métier, ignore la précision | déséquilibre modéré | 0 à 1, hasard = **0,5**, parfait = 1. Repères : > 0,7 correct, > 0,8 bon | La moyenne de deux notes : « détecte-t-il les machines qui vont tomber en panne ? » et « laisse-t-il tranquilles celles qui vont bien ? ». Le « tout va bien » permanent n'a plus que 50 %. |
| précision | VP / (VP+FP) | part des alertes qui sont justes | ignore les cas ratés ; se gonfle en alertant peu | les FP coûtent cher | 0 à 1, hasard = **p** (alertes au hasard), parfait = 1. Repère : au moins 2 à 3 × p ; la cible exacte dépend du nombre de fausses alertes que les équipes acceptent | Quand le modèle envoie un technicien sur une machine, combien de fois la panne arrive vraiment dans les 24 h. 0,6 = sur 10 interventions déclenchées, 6 sont justifiées et 4 sont des déplacements pour rien. |
| rappel (sensibilité) | VP / (VP+FN) | part des positifs détectés | ignore les fausses alertes ; 100 % en alertant tout | les FN coûtent cher (panne, maladie, fraude) | 0 à 1, parfait = 1. « Tout alerter » donne 1 et « jamais » donne 0 : à lire **avec la précision**. Cible fixée par le métier (ex. ≥ 0,8 des pannes détectées) | Sur toutes les pannes survenues, combien l'atelier en a été prévenu 24 h avant. 0,5 = une panne sur deux arrive sans alerte, avec arrêt de ligne et production perdue. |
| spécificité | VN / (VN+FP) | part des négatifs laissés tranquilles | peu informative si les négatifs sont très nombreux | médical, avec la sensibilité | 0 à 1, parfait = 1. Repère : souvent > 0,9 quand les négatifs sont nombreux, sinon les fausses alertes s'accumulent | Sur les heures où la machine va bien, combien le modèle la laisse tranquille sans alerte. 0,9 = 1 heure saine sur 10 déclenche quand même une alerte inutile. |
| F1 | 2·P·R / (P+R) | compromis précision / rappel | suppose FP et FN de même coût ; dépend du seuil | classe rare, pas de préférence FP / FN | 0 à 1, parfait = 1. Hasard (tout alerter) = **2p / (1+p)** : à dépasser nettement | Une seule note qui combine « pannes prévenues » et « interventions justifiées ». Elle traite une panne ratée et un déplacement inutile comme aussi graves l'un que l'autre, ce qui est rarement vrai à l'atelier. |
| Fβ | (1+β²)·P·R / (β²·P+R) | compromis pondéré | choix de β arbitraire | β > 1 (F2) : FN plus graves ; β < 1 (F0,5) : FP plus graves | 0 à 1, parfait = 1. Hasard (tout alerter) = **(1+β²)·p / (β²·p + 1)**. Attention : avec F2, ce plancher est **élevé** (≈ 0,51 pour p = 0,17) | Comme F1, mais on dit lequel compte le plus. F2 : une panne non prévenue (arrêt de ligne, pièces rebutées, réparation en urgence) coûte plus cher qu'un technicien déplacé pour rien. C'est notre cas. |
| MCC | corrélation | qualité globale (utilise les 4 cases) | peu intuitif | score unique fiable à seuil fixé | −1 à +1 : −1 = toujours faux, **0 = hasard**, +1 = parfait. Repères : > 0,3 utile, > 0,5 bon | Une note globale de −1 à 1 qui tient compte des quatre cases à la fois. 0 = le modèle ne fait pas mieux que tirer au sort les machines à inspecter. |
| kappa de Cohen | accord corrigé du hasard | accord au-delà du hasard | sensible à la prévalence | comparer à un annotateur humain | −1 à +1, **0 = hasard**, 1 = parfait. Repères : 0,41–0,60 modéré, 0,61–0,80 fort, > 0,80 quasi parfait | Le modèle est-il d'accord avec le diagnostic d'un responsable maintenance expérimenté, au-delà de ce que le hasard expliquerait ? |

## 3. Classification : métriques sans seuil

Elles jugent les probabilités sur tous les seuils : on les utilise pour comparer des modèles avant de choisir un seuil. Entrée : `y_true`, `proba`.

| métrique | mesure | piège | quand l'utiliser | valeurs cibles | vulgarisation (InduSense) |
|---|---|---|---|---|---|
| ROC-AUC | aire sous rappel vs taux de faux positifs | flatteuse si classe rare (FP dilués dans les négatifs) | classes à peu près équilibrées | 0 à 1, hasard = **0,5**, parfait = 1. Repères : 0,7 acceptable, 0,8 bon, 0,9 excellent. Méfiance si la classe est rare : un 0,9 peut cacher beaucoup de fausses alertes | Si je prends une heure qui précède une panne et une heure normale, la probabilité que le modèle juge la première plus risquée. Comme les heures normales sont très nombreuses, un bon score peut encore cacher beaucoup d'alertes inutiles. |
| **PR-AUC** (*average precision*) | aire sous précision vs rappel | référence qui change avec la prévalence (toujours la rappeler) ; plus instable | classe rare : pannes, fraude, anomalies | 0 à 1, hasard = **p**, parfait = 1. À lire **par rapport à p** : 2 × p montre que le modèle apporte quelque chose, 3 × p et plus est bon | La capacité du modèle à placer en tête de liste les machines qui vont vraiment tomber en panne. Le hasard vaut 0,17 (la part des heures avant panne). À 0,59, le haut de la liste de priorités contient environ 3,5 fois plus de vraies pannes qu'une liste tirée au sort. |
| log-loss | pénalise les probabilités fausses et sûres d'elles | peu lisible, très sévère sur les erreurs confiantes | probabilités utilisées telles quelles | 0 = parfait, **plus bas = mieux**, pas de maximum. Hasard (prédire p partout) = **−[p·ln p + (1−p)·ln(1−p)]** | Punit un modèle qui annonce « 2 % de risque » sur une machine qui tombe en panne le lendemain. Utile si le responsable maintenance lit le pourcentage de risque pour décider. |
| Brier | erreur quadratique moyenne des probabilités | peu discriminant si classe très rare | vérifier la calibration (0,3 = 30 % de cas réels) | 0 = parfait, 1 = pire, **plus bas = mieux**. Hasard (prédire p partout) = **p·(1−p)** | Vérifie que les pourcentages veulent dire quelque chose : parmi les machines annoncées « 30 % de risque », environ 30 sur 100 doivent tomber en panne dans les 24 h. |

## 4. Multi-classes : comment moyenner

| variante | calcul | quand l'utiliser | valeurs cibles | vulgarisation (InduSense) |
|---|---|---|---|---|
| macro | moyenne simple des scores par classe | toutes les classes comptent autant, même les rares | 0 à 1, parfait = 1. Une classe rare mal prédite fait baisser le score : c'est voulu | Si on prédisait le **type** d'incident (surchauffe, baisse de pression, vibration, arrêt d'urgence…) : chaque type compte autant, même l'arrêt d'urgence qui est rare mais grave. |
| weighted | moyenne pondérée par l'effectif | refléter la répartition réelle (masque les classes rares) | 0 à 1, parfait = 1. Un score élevé peut cacher une classe rare ratée : regarder aussi le macro | Même cas, mais les types fréquents (par exemple la surchauffe) pèsent plus. Un bon score peut cacher des arrêts d'urgence jamais reconnus. |
| micro | calcul sur tous les VP / FP / FN cumulés | performance globale (= accuracy en mono-label) | 0 à 1, parfait = 1. Hasard = part de la classe majoritaire | Même cas : sur tous les incidents, la part dont le type a été bien reconnu, sans distinguer les types. |
| top-k accuracy | la vraie classe est dans les k plus probables | beaucoup de classes | 0 à 1, parfait = 1. Hasard = **k / K** (K = nombre de classes) | Même cas : le vrai type d'incident figure-t-il dans les 3 hypothèses que le modèle propose au technicien ? Utile s'il vérifie plusieurs pistes sur place. |

Paramètres scikit-learn : `average="macro"`, `multi_class="ovr"`.

## 5. Régression

| métrique | formule | avantage | piège | quand l'utiliser | valeurs cibles | vulgarisation (InduSense) |
|---|---|---|---|---|---|---|
| MAE | moy \|y − ŷ\| | dans l'unité de la cible, robuste aux extrêmes | ne punit pas plus les grosses erreurs | erreur « typique » à communiquer | 0 = parfait, plus bas = mieux. Baseline = MAE obtenue en prédisant la **médiane** partout : à battre nettement | Si on prédisait le **nombre d'heures avant la prochaine panne** : MAE = 6 veut dire « en moyenne, on se trompe de 6 heures ». C'est la phrase à donner au planning maintenance. |
| RMSE | √ moy (y − ŷ)² | punit les grosses erreurs | sensible aux valeurs aberrantes | les grosses erreurs sont graves | 0 = parfait, plus bas = mieux. Baseline = **écart-type de y** (prédire la moyenne). RMSE ≥ MAE toujours : un grand écart signale quelques grosses erreurs | Même cas, mais une erreur de 48 h pèse beaucoup plus que huit erreurs de 6 h. À utiliser si une seule grosse erreur fait planifier l'intervention bien trop tard. |
| MAPE | moy \|y − ŷ\| / \|y\| | en %, comparable entre séries | explose si y proche de 0 | ventes, demande | 0 % = parfait. Repères courants : < 10 % très bon, 10–20 % bon, 20–50 % correct, > 50 % faible | Même cas, en pourcentage : se tromper de 2 h sur une panne à 4 h, c'est 50 % d'erreur. Inutilisable quand la panne est imminente (y proche de 0) : le pourcentage explose. |
| R² | 1 − SSE / SST | 0 = prédire la moyenne, 1 = parfait | peut être négatif ; monte avec le nombre de features | part de variance expliquée | ≤ 1, parfait = 1, **0 = baseline « moyenne »**, < 0 = pire que la moyenne. La cible dépend du domaine (0,5 peut être bon sur des données bruitées) | Même cas : la part des écarts d'une machine à l'autre que le modèle explique. 0 = pas mieux que d'annoncer à chaque machine le délai moyen avant panne de tout le parc. |

## 6. Quelle métrique choisir ?

```
Cible numérique ?
├── Oui → régression : MAE (erreur typique) ou RMSE (grosses erreurs graves) + R² vs baseline « moyenne »
└── Non → classification
    ├── Plus de 2 classes → F1 macro (classes rares importantes) ou weighted
    └── Binaire
        ├── Classes équilibrées, erreurs de même coût → accuracy, ROC-AUC
        └── Classe positive rare
            ├── Comparer des modèles (sans seuil)    → PR-AUC
            ├── Choisir le seuil / décider           → Fβ + matrice de confusion
            ├── Utiliser les probabilités telles quelles → log-loss, Brier
            └── Coûts FN et FP connus en €           → minimiser coût_FN × FN + coût_FP × FP
```

## 7. Règles d'or

1. **Toujours comparer à une baseline** : hasard, classe majoritaire (`DummyClassifier`), moyenne. Un score seul n'a pas de sens.
2. **Rappeler la valeur du hasard pour la PR-AUC** : c'est le taux de positifs, pas 0,5.
3. **Accuracy + classe rare = piège** : regarder rappel, précision et PR-AUC.
4. **Le seuil 0,5 n'est pas sacré**, surtout avec `class_weight="balanced"` : le choisir selon le coût métier.
5. **Régler sur la validation, juger une seule fois sur le test.**
6. **Finir par la matrice de confusion** : elle traduit le score en conséquences concrètes.
