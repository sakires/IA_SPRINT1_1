# Registre des questions au métier — `bronze.maintenance`

Lot `e7be8b8e-1c2c-48ab-9d94-e53c71a80f44`. Questions générées depuis les anomalies du portrait ; la personne à solliciter et la réponse sont à compléter.

| # | Colonne(s) | Constat | Question | Impact possible | Personne à solliciter | Statut |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | maintenance_at | 2025-06-15T06:00:00+00:00 → 2026-05-30T22:00:00+00:00 | L'horloge de la source est-elle bien UTC ? Quelle est la cadence attendue ? | alignement temporel en silver et gold | à désigner | ouverte |
| 2 | related_incident_id | 90 valeurs vides | Que signifie une valeur absente : capteur muet, machine arrêtée, saisie oubliée ? | imputation ou exclusion en silver | à désigner | ouverte |
| 3 | duration_hours | min 1.000, max 8.000 | L'unité HOUR est-elle confirmée ? Quelles valeurs sont physiquement impossibles ? | détection des aberrants en silver | à désigner | ouverte |
