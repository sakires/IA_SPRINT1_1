# Rapport de qualité silver

Exécution `f5d32c94-b2e0-44a6-8757-38ad0bc69a20`.

## `silver.machine`

- 15 lignes ; 0 copies écartées ; 0 lignes en quarantaine.

| Colonne | Manquants | Taux | Marqueurs |
| --- | --- | --- | --- |
| machine_code | 0 | 0.00% | — |
| commissioning_date | 0 | 0.00% | — |
| max_daily_capacity | 0 | 0.00% | — |
| max_hourly_capacity_pieces | 0 | 0.00% | — |
| model | 0 | 0.00% | — |
| production_line | 0 | 0.00% | — |
| location | 0 | 0.00% | — |
| criticality | 0 | 0.00% | — |

## `silver.releves_incidents`

- 1245 lignes ; 0 copies écartées ; 0 lignes en quarantaine.

- Normalisation : comment_norm : 0 valeurs modifiées

| Colonne | Manquants | Taux | Marqueurs |
| --- | --- | --- | --- |
| incident_id | 0 | 0.00% | — |
| date | 0 | 0.00% | — |
| time | 0 | 0.00% | — |
| machine_id | 0 | 0.00% | — |
| severity | 0 | 0.00% | — |
| comment | 0 | 0.00% | — |
| shift | 0 | 0.00% | — |
| type_surchauffe | 0 | 0.00% | — |
| type_baisse_pression | 0 | 0.00% | — |
| type_vibration | 0 | 0.00% | — |
| type_bruit_mecanique | 0 | 0.00% | — |
| type_surconsommation | 0 | 0.00% | — |
| type_blocage_mecanique | 0 | 0.00% | — |
| type_alarme_capteur | 0 | 0.00% | — |
| type_arret_urgence | 0 | 0.00% | — |
| type_defaut_qualite | 0 | 0.00% | — |
| date_time | 0 | 0.00% | — |
| comment_norm | 0 | 0.00% | — |
| (ligne entière) | — | — | SUSPECTED_DUPLICATE : 2 |

## `silver.maintenance`

- 115 lignes ; 0 copies écartées ; 0 lignes en quarantaine.

| Colonne | Manquants | Taux | Marqueurs |
| --- | --- | --- | --- |
| maintenance_id | 0 | 0.00% | — |
| machine_code | 0 | 0.00% | — |
| maintenance_at | 0 | 0.00% | — |
| maintenance_type | 0 | 0.00% | — |
| action_type | 0 | 0.00% | — |
| component | 0 | 0.00% | — |
| description | 0 | 0.00% | — |
| related_incident_id | 90 | 78.26% | — |
| duration_hours | 0 | 0.00% | — |

## `silver.telemetry`

- 134280 lignes ; 1346 copies écartées ; 0 lignes en quarantaine.

| Colonne | Manquants | Taux | Marqueurs |
| --- | --- | --- | --- |
| machine_id | 0 | 0.00% | — |
| timestamp | 0 | 0.00% | — |
| temperature_c | 882 | 0.66% | OUTLIER_CANDIDATE : 328, SATURATED : 24 |
| pressure_bar | 982 | 0.73% | OUTLIER_CANDIDATE : 1719, OUT_OF_RANGE : 1, SATURATED : 31 |
| voltage_mean_v | 0 | 0.00% | OUTLIER_CANDIDATE : 1320, SATURATED : 12 |
| rotation_mean_rpm | 948 | 0.71% | OUTLIER_CANDIDATE : 1784, SATURATED : 118 |
| pieces_produced | 0 | 0.00% | OUT_OF_RANGE : 36784, ZERO_OUTPUT_WHILE_RUNNING : 181 |
| n_measures | 0 | 0.00% | — |
