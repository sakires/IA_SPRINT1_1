# Décisions et questions au métier

## Décisions prises

| Sujet | Décision | Raison |
| --- | --- | --- |
| Doublons de télémétrie | garder la première ligne reçue de chaque heure (`FIRST`), compteur `n_measures` | les copies sont la même moyenne horaire, au bruit près |
| Identité des opérateurs | nom et badge non repris en silver | minimisation : inutiles pour prédire une panne |
| Imputation de la télémétrie | valeur absente -> médiane de la machine ; heure absente -> ligne créée, température à la médiane, autres mesures à 0 | règle de l'auteur ; chaque valeur estimée est marquée |
| Imputation des autres tables | aucune : une valeur absente reste NULL | pas de règle déclarée |
| Aberrants | marqués dans `_quality`, jamais corrigés ni supprimés | un pic peut être le signal recherché |

## Questions ouvertes

| # | Sujet | Constat | Question | Statut |
| --- | --- | --- | --- | --- |
| 1 | temperature_c | 24 mesures pile sur [80.0] | Ces valeurs sont-elles les limites de l'appareil de mesure ? Quelle est sa plage réelle ? | ouverte |
| 2 | pressure_bar | 31 mesures pile sur [160.0] | Ces valeurs sont-elles les limites de l'appareil de mesure ? Quelle est sa plage réelle ? | ouverte |
| 3 | voltage_mean_v | 12 mesures pile sur [242.0] | Ces valeurs sont-elles les limites de l'appareil de mesure ? Quelle est sa plage réelle ? | ouverte |
| 4 | rotation_mean_rpm | 118 mesures pile sur [1100.0, 1900.0] | Ces valeurs sont-elles les limites de l'appareil de mesure ? Quelle est sa plage réelle ? | ouverte |
| 5 | pieces_produced | 36784 heures au-dessus de la capacité horaire déclarée | La capacité du référentiel est-elle à jour ? Le compteur compte-t-il les mêmes pièces ? | ouverte |
| 6 | pieces_produced | 181 heures marquées ZERO_OUTPUT_WHILE_RUNNING | Que signifie `pieces_produced == 0 and rotation_mean_rpm >= 1500` côté production : réglage, rebut, compteur muet ? | ouverte |
| 7 | releves_incidents | 2 relevés identiques deux à deux | Double saisie d'un même incident, ou deux incidents réels ? | ouverte |
| 8 | télémétrie | 2812 mesures absentes remplacées par la médiane de la machine | Le métier valide-t-il cette estimation ? Une mesure absente signale-t-elle un capteur muet ou une machine arrêtée ? | ouverte |
