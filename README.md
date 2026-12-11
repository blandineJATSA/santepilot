# SantéPilot — Base unifiée de consommation santé en assurance collective

![Python](https://img.shields.io/badge/Python-3.11-3776AB?logo=python&logoColor=white)
![PySpark](https://img.shields.io/badge/PySpark-Traitement-E25A1C?logo=apachespark&logoColor=white)
![Databricks](https://img.shields.io/badge/Databricks-Lakehouse-FF3621?logo=databricks&logoColor=white)
![dbt](https://img.shields.io/badge/dbt-Transformation-FF694B?logo=dbt&logoColor=white)
![Power BI](https://img.shields.io/badge/Power%20BI-Dashboards-F2C811?logo=powerbi&logoColor=black)
![Streamlit](https://img.shields.io/badge/Streamlit-Démo-FF4B4B?logo=streamlit&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-Conteneurs-2496ED?logo=docker&logoColor=white)
![GitHub Actions](https://img.shields.io/badge/CI-GitHub%20Actions-2088FF?logo=githubactions&logoColor=white)

Trois délégataires, trois formats, trois rythmes : un assureur santé ne peut pas piloter la dérive de
ses contrats s'il ne sait même pas additionner leurs fichiers.

Ce projet construit la base qui unifie ces données de consommation santé et la met au service de trois
équipes métier : la souscription, la Direction Technique et l'inspection — du S/P par contrat jusqu'aux
alertes de fraude.

## Sommaire

- [Contexte](#contexte)
- [Le problème](#le-problème)
- [Les objectifs](#les-objectifs)
- [Les données](#les-données)
- [Architecture et phases du projet](#architecture-et-phases-du-projet)
- [Stack technique](#stack-technique)
- [Structure du repo](#structure-du-repo)
- [Documentation clé](#documentation-clé)
- [Limites connues](#limites-connues)

## Contexte

En santé collective, l'assureur confie une partie de la gestion des remboursements à des **délégataires
de gestion**, qui lui envoient chaque mois ou chaque trimestre un fichier de reporting. Chaque
délégataire a son format, sa fréquence et son niveau de détail. Sur un marché globalement déficitaire,
l'assureur a besoin d'une vision uniforme de la consommation de soins pour piloter la rentabilité de ses
contrats et détecter la fraude.

L'assureur (**Orsalis Assurances**), les délégataires et les entreprises sont fictifs. Le projet est
inspiré d'une offre réelle de Data Engineer en santé collective.

## Le problème

> Comment unifier les données de consommation santé de délégataires aux formats, fréquences et niveaux
> de détail différents, pour fournir à la souscription, à la Direction Technique et à l'inspection une
> vision fiable et uniforme du portefeuille, du pilotage de la dérive jusqu'à la détection de la fraude ?

**Énoncé SMART** : intégrer les fichiers de 3 délégataires sur 36 mois dans un modèle unique, avec un
écart de réconciliation des montants inférieur à 0,5 %, des contrôles qualité automatiques sur 100 % des
fichiers, et un tableau de bord par équipe métier.

## Les objectifs

| # | Objectif | Mesure de réussite |
|---|---|---|
| O1 | Unifier 3 délégataires sur 36 mois | Écart des montants RC source / gold < 0,5 % |
| O2 | Contrôler la qualité de chaque fichier | 100 % des fichiers contrôlés, fichiers non conformes bloqués |
| O3 | Servir trois équipes métier | 3 pages Power BI + application Streamlit |
| O4 | Produire des alertes de fraude utiles | ≥ 80 % des scénarios injectés dans le top des alertes |
| O5 | Faciliter l'ajout d'un délégataire | Ajout par configuration, sans réécrire le pipeline |

## Les données

Données **100 % synthétiques**, calibrées sur **Open DAMIR** (dépenses de l'Assurance Maladie) :
environ 30 000 bénéficiaires, 900 contrats, 36 mois, trois flux délégataires (CSV mensuel détaillé,
Excel trimestriel agrégé, JSON Lines de tiers payant), avec des **anomalies injectées volontairement**
(doublons, colonnes renommées, fichiers en retard, scénarios de fraude) pour valider les contrôles.

Détail complet : [docs/01_data_dictionary.md](docs/01_data_dictionary.md).

## Architecture et phases du projet

| Phase | Contenu | Statut |
|---|---|---|
| 1 | Cadrage métier, objectifs, choix techniques, dictionnaire de données | En cours |
| 2 | Générateur de données synthétiques calibré sur Open DAMIR | À faire |
| 3 | Mise en place Databricks (catalogue, schémas, volume) | À faire |
| 4 | Ingestion bronze (PySpark) | À faire |
| 5 | Harmonisation silver et contrôles qualité (PySpark) | À faire |
| 6 | MVP : un délégataire, 3 indicateurs, une page Power BI | À faire |
| 7 | Modèle gold complet (dbt) | À faire |
| 8 | V1 : 3 délégataires, S/P, dérive, suivi qualité | À faire |
| 9 | V2 : dérive décomposée, comparaison au marché, alertes fraude | À faire |
| 10 | Orchestration (Lakeflow Jobs) et CI (GitHub Actions) | À faire |
| 11 | Application Streamlit publique | À faire |
| 12 | Documentation finale et vidéo | À faire |

Flux de données :

```
Générateur Python (Docker)
        ↓
Volume Unity Catalog (fichiers délégataires bruts)
        ↓
Bronze (PySpark) → Silver (PySpark, contrôles qualité) → Gold (dbt)
        ↓
Power BI (souscription, DT&T, inspection)  ·  Streamlit (démo publique)
```

Choix techniques justifiés : [docs/02_architecture.md](docs/02_architecture.md).

## Stack technique

Python · PySpark · Databricks Free Edition (Unity Catalog, Lakeflow Jobs) · dbt-databricks · Power BI
Desktop · Streamlit · Docker · GitHub Actions

## Structure du repo

```
data_generation/   -> génération des données synthétiques
pipelines/         -> notebooks et scripts PySpark (bronze, silver)
dbt_santepilot/    -> modèles dbt (gold)
dashboards/        -> rapport Power BI + application Streamlit
infra/             -> Dockerfile, configuration
tests/             -> tests pytest
docs/              -> documentation du projet
```

## Documentation clé

| Document | Contenu |
|---|---|
| [00_business_context.md](docs/00_business_context.md) | Contexte, problème, concepts, utilisateurs, objectifs |
| [01_data_dictionary.md](docs/01_data_dictionary.md) | Sources, anomalies injectées, tables silver et gold |
| [02_architecture.md](docs/02_architecture.md) | Flux, décisions techniques, contraintes |
| [03_project_plan.md](docs/03_project_plan.md) | Phases, backlog |
| [journal_bord.md](docs/journal_bord.md) | Décisions au fil du projet |

## Limites connues

- Données synthétiques : l'architecture et la méthode sont démontrées, pas des résultats réels.
- Databricks Free Edition : calcul serverless avec quotas, sans garantie de service.
- Les alertes de fraude sont des signaux à investiguer, jamais une décision.
