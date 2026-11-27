# Portrait du bronze — `bronze.machine`

- Lot : `c07bf22c-998f-4030-85da-42b0c43c2cab` — fichier `Datas/machine.sql` (SHA-256 `c2f4bddf7b7e…`)
- Lignes : **15**

## Colonnes : textes bruts, types et manquants

| Colonne | Type | Exemples bruts | Manquants | Taux | Échecs de conversion | Min | Max |
| --- | --- | --- | --- | --- | --- | --- | --- |
| machine_code | IDENTIFIER | `MACH-01`, `MACH-02`, `MACH-03` | 0 | 0.00% | 0 | — | — |
| commissioning_date | DATE | `2019-07-23`, `2019-12-30`, `2021-04-16` | 0 | 0.00% | 0 | 2019-07-23 | 2025-05-25 |
| max_daily_capacity | INTEGER | `1027`, `1056`, `1158` | 0 | 0.00% | 0 | 750 | 1428 |
| max_hourly_capacity_pieces | INTEGER | `47`, `48`, `49` | 0 | 0.00% | 0 | 47 | 89 |
| model | CATEGORY | `InduPress-X1`, `InduPress-X2`, `InduPress-X3` | 0 | 0.00% | 0 | — | — |
| production_line | CATEGORY | `Ligne-A`, `Ligne-B`, `Ligne-C` | 0 | 0.00% | 0 | — | — |
| location | CATEGORY | `Atelier-1`, `Atelier-2`, `Atelier-3` | 0 | 0.00% | 0 | — | — |
| criticality | CATEGORY | `HIGH`, `LOW`, `MEDIUM` | 0 | 0.00% | 0 | — | — |

## Indice de confiance (complétude de la ligne)

Part des colonnes renseignées sur chaque ligne. Il mesure la **complétude**, pas la qualité.

| Indice | Lignes |
| --- | --- |
| 100 % | 15 |

## Copies et conflits

- Empreintes `_row_checksum` répétées dans le fichier : **0** (0 lignes en trop) — copies strictes.
- Empreintes partagées avec d'autres fichiers chargés dans la table : **0**.
- Clé métier `(machine_code)` répétée : **0** clés (0 lignes en trop), dont **0** avec des contenus différents (conflits).

Rien n'est dédoublonné en bronze : c'est une décision silver, après validation de la clé.
