# Plan de projet

Le projet est mené comme en entreprise : sprints, backlog, revue à chaque fin d'étape, journal de bord.

## Phases

| Phase | Contenu | Livrable | Statut |
|---|---|---|---|
| 1 | Cadrage métier, concepts, objectifs, choix techniques, dictionnaire de données | `docs/00` à `docs/03`, README | En cours |
| 2 | Générateur de données synthétiques (référentiels + 3 délégataires + anomalies injectées), calibré sur Open DAMIR | `data_generation/`, tests `pytest` | À faire |
| 3 | Mise en place Databricks : catalogue, schémas, volume, dépôt des fichiers | `docs/04_setup_databricks.md` | À faire |
| 4 | Ingestion bronze (PySpark) | `pipelines/bronze/` | À faire |
| 5 | Harmonisation silver : correspondances, contrôles qualité, dédoublonnage | `pipelines/silver/`, `dq_resultats` | À faire |
| 6 | **MVP** : GestiSanté seul, de bronze à 3 indicateurs gold + une page Power BI | Démonstration | À faire |
| 7 | Modèle gold complet avec dbt (dimensions, faits, agrégats, tests) | `dbt_santepilot/` | À faire |
| 8 | **V1** : 3 délégataires, cotisations, S/P, dérive, suivi qualité | Tableaux souscription et DT&T | À faire |
| 9 | **V2** : dérive décomposée, S/P projeté, comparaison Open DAMIR, alertes de fraude | Tableau inspection | À faire |
| 10 | Orchestration Lakeflow Jobs + CI GitHub Actions | Pipeline planifié, tests automatiques | À faire |
| 11 | Application Streamlit publique | Lien public | À faire |
| 12 | Documentation finale, vidéo, feuille de route « si ce projet m'était confié » | README final, vidéo | À faire |

## Backlog de la phase 2 (prochaine étape)

- [ ] Télécharger un extrait Open DAMIR (une année) et calculer les coûts moyens par prestation, âge, sexe
- [ ] Générer les référentiels : entreprises, contrats, garanties, actes, professionnels
- [ ] Générer les bénéficiaires et leurs affiliations dans le temps
- [ ] Générer la consommation de soins par bénéficiaire et par mois
- [ ] Écrire les 3 exports délégataires dans leurs formats respectifs
- [ ] Générer les cotisations mensuelles
- [ ] Injecter les anomalies de qualité et de fraude documentées
- [ ] Tests `pytest` : volumes, cohérence RO + RC ≤ frais réels, présence des anomalies
