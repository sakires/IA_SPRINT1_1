# Portrait du bronze — `bronze.maintenance`

- Lot : `e7be8b8e-1c2c-48ab-9d94-e53c71a80f44` — fichier `Datas/machine.sql` (SHA-256 `c2f4bddf7b7e…`)
- Lignes : **115**

## Colonnes : textes bruts, types et manquants

| Colonne | Type | Exemples bruts | Manquants | Taux | Échecs de conversion | Min | Max |
| --- | --- | --- | --- | --- | --- | --- | --- |
| maintenance_id | IDENTIFIER | `1`, `10`, `100` | 0 | 0.00% | 0 | — | — |
| machine_code | IDENTIFIER | `MACH-01`, `MACH-02`, `MACH-03` | 0 | 0.00% | 0 | — | — |
| maintenance_at | TIMESTAMPTZ | `2025-06-15 06:00:00+00`, `2025-06-15 08:00:00+00`, `2025-06-15 10:00:00+00` | 0 | 0.00% | 0 | 2025-06-15T06:00:00+00:00 | 2026-05-30T22:00:00+00:00 |
| maintenance_type | CATEGORY | `proactive`, `reactive` | 0 | 0.00% | 0 | — | — |
| action_type | CATEGORY | `changement_programme`, `changement_suite_panne` | 0 | 0.00% | 0 | — | — |
| component | CATEGORY | `capteur pression`, `capteur température`, `convoyeur sortie` | 0 | 0.00% | 0 | — | — |
| description | TEXT | (texte libre, non reproduit) | 0 | 0.00% | 0 | — | — |
| related_incident_id | IDENTIFIER | `INC-000037`, `INC-000042`, `INC-000068` | 90 | 78.26% | 0 | — | — |
| duration_hours | NUMBER | `1.0`, `1.05`, `1.07` | 0 | 0.00% | 0 | 1.000 | 8.000 |

## Indice de confiance (complétude de la ligne)

Part des colonnes renseignées sur chaque ligne. Il mesure la **complétude**, pas la qualité.

| Indice | Lignes |
| --- | --- |
| 100 % | 25 |
| 89 % | 90 |

## Copies et conflits

- Empreintes `_row_checksum` répétées dans le fichier : **0** (0 lignes en trop) — copies strictes.
- Empreintes partagées avec d'autres fichiers chargés dans la table : **0**.
- Clé métier `(maintenance_id)` répétée : **0** clés (0 lignes en trop), dont **0** avec des contenus différents (conflits).

Rien n'est dédoublonné en bronze : c'est une décision silver, après validation de la clé.
