# Registre des questions au métier — `bronze.telemetry`

Lot `0971db17-f753-404c-8ca2-fe943350729c`. Questions générées depuis les anomalies du portrait ; la personne à solliciter et la réponse sont à compléter.

| # | Colonne(s) | Constat | Question | Impact possible | Personne à solliciter | Statut |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | timestamp | 2025-06-01T00:00:00+00:00 → 2026-06-08T23:00:00+00:00 | L'horloge de la source est-elle bien UTC ? Quelle est la cadence attendue ? | alignement temporel en silver et gold | à désigner | ouverte |
| 2 | temperature_c | 894 valeurs vides | Que signifie une valeur absente : capteur muet, machine arrêtée, saisie oubliée ? | imputation ou exclusion en silver | à désigner | ouverte |
| 3 | temperature_c | min 32.000, max 80.000 | L'unité CELSIUS est-elle confirmée ? Quelles valeurs sont physiquement impossibles ? | détection des aberrants en silver | à désigner | ouverte |
| 4 | pressure_bar | 995 valeurs vides | Que signifie une valeur absente : capteur muet, machine arrêtée, saisie oubliée ? | imputation ou exclusion en silver | à désigner | ouverte |
| 5 | pressure_bar | min 159.982, max 215.814 | L'unité BAR est-elle confirmée ? Quelles valeurs sont physiquement impossibles ? | détection des aberrants en silver | à désigner | ouverte |
| 6 | voltage_mean_v | min 220.900, max 242.000 | L'unité VOLT est-elle confirmée ? Quelles valeurs sont physiquement impossibles ? | détection des aberrants en silver | à désigner | ouverte |
| 7 | rotation_mean_rpm | 958 valeurs vides | Que signifie une valeur absente : capteur muet, machine arrêtée, saisie oubliée ? | imputation ou exclusion en silver | à désigner | ouverte |
| 8 | rotation_mean_rpm | min 1100.000, max 1900.000 | L'unité RPM est-elle confirmée ? Quelles valeurs sont physiquement impossibles ? | détection des aberrants en silver | à désigner | ouverte |
| 9 | pieces_produced | min 0, max 114 | L'unité PIECE est-elle confirmée ? Quelles valeurs sont physiquement impossibles ? | détection des aberrants en silver | à désigner | ouverte |
| 10 | machine_id, timestamp | 1340 clés répétées, ex. MACH-02 / 2025-09-22 18:00:00 | La clé métier (machine_id, timestamp) doit-elle être unique ? Pour les 1340 conflits, quelle ligne fait foi ? | stratégie de dédoublonnage en silver | à désigner | ouverte |
