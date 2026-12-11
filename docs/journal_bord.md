# Journal de bord — Projet SantéPilot

## 2026-12-11 — Cadrage

- Contexte posé : assureur fictif Orsalis, santé collective, trois délégataires aux formats différents.
- Problématique formulée : unifier les données de consommation santé pour la souscription, la DT&T et l'inspection.
- Objectifs SMART définis (O1 à O5), voir `docs/00_business_context.md`.
- Décision : données synthétiques calibrées sur Open DAMIR. Open DAMIR seul ne suffit pas (données agrégées, sans bénéficiaires ni cotisations).
- Décision : Databricks Free Edition + PySpark + dbt-databricks + Lakeflow Jobs + Power BI + Streamlit. GCP et Airflow écartés (déjà montrés dans FinPrev et Lumièvre, et hors de la stack de l'offre). Voir `docs/02_architecture.md`.
- Dictionnaire de données cible rédigé, avec la liste des anomalies à injecter.
- Prochaine étape : phase 2, générateur de données.
