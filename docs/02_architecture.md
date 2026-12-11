# Architecture et choix techniques

## 1. Principe directeur

La stack reprend celle de l'offre ciblée (Python, PySpark, Databricks, Power BI, environnement Azure et
DevOps), avec des outils gratuits. Chaque outil a une raison d'être ; aucun n'est ajouté « pour la liste ».

## 2. Flux de données

```
Générateur Python (Docker)  ──►  fichiers délégataires (CSV / Excel / JSONL) + référentiels
                                         │  dépôt dans un volume Unity Catalog
                                         ▼
Databricks Free Edition — catalogue `santepilot`
  ├── bronze   : fichiers bruts chargés tels quels + métadonnées (PySpark)
  ├── silver   : format commun, contrôles qualité, dédoublonnage (PySpark)
  └── gold     : modèle en étoile + indicateurs (dbt-databricks)
                                         │
                       ┌─────────────────┴─────────────────┐
                       ▼                                   ▼
          Power BI Desktop (3 pages)          Streamlit Community Cloud
          via le connecteur Databricks        (extraits gold exportés en Parquet)

Orchestration : Lakeflow Jobs (Databricks)    ·    CI : GitHub Actions
```

## 3. Décisions

| # | Décision | Pourquoi | Alternative écartée |
|---|---|---|---|
| D1 | **Databricks Free Edition** comme plateforme | C'est la plateforme de l'offre ; gratuite, avec Unity Catalog et calcul serverless | GCP / BigQuery : déjà montré dans FinPrev, et l'offre est sur Azure / Databricks |
| D2 | **PySpark** pour bronze → silver | L'harmonisation de formats hétérogènes (CSV, Excel, JSON), le contrôle de schéma et le dédoublonnage sont du code, pas du SQL | dbt pour tout : moins adapté à la lecture de fichiers bruts variés |
| D3 | **dbt-databricks** pour silver → gold | Modèles SQL testés et documentés, lignage, tests de qualité déclaratifs | Notebooks SQL seuls : pas de tests ni de documentation générée |
| D4 | **Unity Catalog** : un catalogue, trois schémas | Recommandation Databricks pour l'architecture médaillon ; droits et lignage | Hive metastore : obsolète |
| D5 | **Lakeflow Jobs** pour orchestrer | Orchestrateur natif de Databricks, ce qu'on utiliserait en entreprise sur cette plateforme | Airflow : déjà montré dans FinPrev et Lumièvre ; deux orchestrateurs seraient redondants |
| D6 | **Docker** pour le générateur et Streamlit | Exécution reproductible en local, quel que soit le poste | Environnement Python local seul |
| D7 | **GitHub Actions** pour la CI | Équivalent gratuit d'Azure DevOps : tests du générateur et des transformations à chaque push | — |
| D8 | **Power BI Desktop** pour les tableaux de bord métier | Outil de l'offre ; connecteur Databricks natif | — |
| D9 | **Streamlit** pour une démo publique cliquable | Power BI Service demande une licence pour partager ; Streamlit Community Cloud est gratuit | Power BI « Publier sur le web » : réservé aux comptes professionnels |

## 4. Contraintes connues de Databricks Free Edition

- Calcul **serverless uniquement**, sans configuration de cluster ; quotas d'usage équitable.
- **Python et SQL** seulement (pas de Scala ni de R).
- Accès Internet sortant limité : les fichiers sont générés en local puis déposés dans un **volume Unity Catalog**.
- Un **SQL warehouse** préexistant (« Serverless Starter Warehouse ») ; pas de création d'autres warehouses. dbt et Power BI s'y connectent.
- Usage **non commercial** uniquement, ce qui convient à un projet portfolio.

## 5. Sécurité et données de santé

Même avec des données fictives, le projet applique les règles d'un vrai traitement de données de santé :

- identifiants **pseudonymisés** dès la génération ; année de naissance seule, pas de date complète ;
- **masquage** de la colonne `beneficiaire_id` dans gold pour les rôles hors inspection (masque de colonne Unity Catalog) ;
- aucun secret dans le dépôt : jeton Databricks dans un fichier `.env` ignoré par Git et dans les secrets GitHub.

## 6. Mise en place Databricks

| Élément | Valeur |
|---|---|
| Offre | Databricks Free Edition (serverless, sans carte bancaire) |
| SQL warehouse | Serverless Starter Warehouse (taille 2XS), préexistant |
| Catalogue | `santepilot` |
| Schémas | `bronze`, `silver`, `gold` |
| Volume de dépôt | `santepilot.bronze.landing` → `/Volumes/santepilot/bronze/landing/` |

Le script de création est versionné dans `infra/databricks/00_setup_unity_catalog.sql`.
Il est idempotent : on peut le relancer sans effet de bord.

Convention de nommage des tables : `santepilot.<couche>.<table>`, par exemple
`santepilot.silver.prestations`.

