# Portrait du bronze — `bronze.releves_incidents`

- Lot : `91ff7390-48c2-4620-9b3f-96035a1a5322` — fichier `Datas/releves_incidents.csv` (SHA-256 `6c259e47b2e8…`)
- Lignes : **1245**

## Colonnes : textes bruts, types et manquants

| Colonne | Type | Exemples bruts | Manquants | Taux | Échecs de conversion | Min | Max |
| --- | --- | --- | --- | --- | --- | --- | --- |
| incident_id | IDENTIFIER | `INC-000001`, `INC-000002`, `INC-000003` | 0 | 0.00% | 0 | — | — |
| date | DATE | `2025-06-01`, `2025-06-02`, `2025-06-03` | 0 | 0.00% | 0 | 2025-06-01 | 2026-06-08 |
| time | TIME | `00:06`, `00:07`, `00:09` | 0 | 0.00% | 0 | 00:06:00 | 23:55:00 |
| operator_name (sensitive) | TEXT | (texte libre, non reproduit) | 0 | 0.00% | 0 | — | — |
| machine_id | IDENTIFIER | `MACH-01`, `MACH-02`, `MACH-03` | 0 | 0.00% | 0 | — | — |
| severity | INTEGER | `2`, `3`, `4` | 0 | 0.00% | 0 | 2 | 5 |
| operator_badge (sensitive) | IDENTIFIER | `2143e4cd727e…`, `2f8048d95ca9…`, `384f93f7dab4…` | 0 | 0.00% | 0 | — | — |
| comment | TEXT | (texte libre, non reproduit) | 0 | 0.00% | 0 | — | — |
| shift | CATEGORY | `apres-midi`, `matin`, `nuit` | 0 | 0.00% | 0 | — | — |
| type_surchauffe | BINARY | `0`, `1` | 0 | 0.00% | 0 | — | — |
| type_baisse_pression | BINARY | `0`, `1` | 0 | 0.00% | 0 | — | — |
| type_vibration | BINARY | `0`, `1` | 0 | 0.00% | 0 | — | — |
| type_bruit_mecanique | BINARY | `0`, `1` | 0 | 0.00% | 0 | — | — |
| type_surconsommation | BINARY | `0`, `1` | 0 | 0.00% | 0 | — | — |
| type_blocage_mecanique | BINARY | `0`, `1` | 0 | 0.00% | 0 | — | — |
| type_alarme_capteur | BINARY | `0`, `1` | 0 | 0.00% | 0 | — | — |
| type_arret_urgence | BINARY | `0`, `1` | 0 | 0.00% | 0 | — | — |
| type_defaut_qualite | BINARY | `0`, `1` | 0 | 0.00% | 0 | — | — |

## Indice de confiance (complétude de la ligne)

Part des colonnes renseignées sur chaque ligne. Il mesure la **complétude**, pas la qualité.

| Indice | Lignes |
| --- | --- |
| 100 % | 1245 |

## Copies et conflits

- Empreintes `_row_checksum` répétées dans le fichier : **0** (0 lignes en trop) — copies strictes.
- Empreintes partagées avec d'autres fichiers chargés dans la table : **0**.
- Clé métier `(incident_id)` répétée : **0** clés (0 lignes en trop), dont **0** avec des contenus différents (conflits).

Rien n'est dédoublonné en bronze : c'est une décision silver, après validation de la clé.
