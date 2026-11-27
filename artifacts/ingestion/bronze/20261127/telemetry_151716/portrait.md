# Portrait du bronze — `bronze.telemetry`

- Lot : `0971db17-f753-404c-8ca2-fe943350729c` — fichier `Datas/telemetry.csv` (SHA-256 `8049c9a77271…`)
- Lignes : **135626**

## Colonnes : textes bruts, types et manquants

| Colonne | Type | Exemples bruts | Manquants | Taux | Échecs de conversion | Min | Max |
| --- | --- | --- | --- | --- | --- | --- | --- |
| machine_id | IDENTIFIER | `MACH-01`, `MACH-02`, `MACH-03` | 0 | 0.00% | 0 | — | — |
| timestamp | TIMESTAMPTZ | `2025-06-01 00:00:00`, `2025-06-01 01:00:00`, `2025-06-01 02:00:00` | 0 | 0.00% | 0 | 2025-06-01T00:00:00+00:00 | 2026-06-08T23:00:00+00:00 |
| temperature_c | NUMBER | `32.0`, `32.543`, `32.613` | 894 | 0.66% | 0 | 32.000 | 80.000 |
| pressure_bar | NUMBER | `159.982`, `160.0`, `160.265` | 995 | 0.73% | 0 | 159.982 | 215.814 |
| voltage_mean_v | NUMBER | `220.9`, `220.92`, `220.97` | 0 | 0.00% | 0 | 220.900 | 242.000 |
| rotation_mean_rpm | NUMBER | `1100.0`, `1100.035`, `1112.199` | 958 | 0.71% | 0 | 1100.000 | 1900.000 |
| pieces_produced | INTEGER | `0`, `1`, `10` | 0 | 0.00% | 0 | 0 | 114 |

## Indice de confiance (complétude de la ligne)

Part des colonnes renseignées sur chaque ligne. Il mesure la **complétude**, pas la qualité.

| Indice | Lignes |
| --- | --- |
| 100 % | 132798 |
| 86 % | 2809 |
| 71 % | 19 |

## Copies et conflits

- Empreintes `_row_checksum` répétées dans le fichier : **0** (0 lignes en trop) — copies strictes.
- Empreintes partagées avec d'autres fichiers chargés dans la table : **0**.
- Clé métier `(machine_id, timestamp)` répétée : **1340** clés (1346 lignes en trop), dont **1340** avec des contenus différents (conflits).

Rien n'est dédoublonné en bronze : c'est une décision silver, après validation de la clé.

| Clé | Lignes | Versions différentes |
| --- | --- | --- |
| MACH-02 / 2025-09-22 18:00:00 | 3 | 3 |
| MACH-02 / 2026-01-04 16:00:00 | 3 | 3 |
| MACH-10 / 2025-07-07 21:00:00 | 3 | 3 |
