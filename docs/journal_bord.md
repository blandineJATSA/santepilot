# Journal de bord — Projet SantéPilot

## 2026-12-11 — Cadrage

- Contexte posé : assureur fictif Orsalis, santé collective, trois délégataires aux formats différents.
- Problématique formulée : unifier les données de consommation santé pour la souscription, la DT&T et l'inspection.
- Objectifs SMART définis (O1 à O5), voir `docs/00_business_context.md`.
- Décision : données synthétiques calibrées sur Open DAMIR. Open DAMIR seul ne suffit pas (données agrégées, sans bénéficiaires ni cotisations).
- Décision : Databricks Free Edition + PySpark + dbt-databricks + Lakeflow Jobs + Power BI + Streamlit. GCP et Airflow écartés (déjà montrés dans FinPrev et Lumièvre, et hors de la stack de l'offre). Voir `docs/02_architecture.md`.
- Dictionnaire de données cible rédigé, avec la liste des anomalies à injecter.
- Prochaine étape : phase 2, générateur de données.

## 2026-12-11 — Mise en place Databricks

- Compte Databricks Free Edition créé (attention : ne pas confondre avec l'essai gratuit de 14 jours, payant ensuite).
- Le Serverless Starter Warehouse fonctionne (requête de test en 3 s).
- La Free Edition autorise la création d'un catalogue dédié : catalogue `santepilot` créé, avec les schémas `bronze`, `silver`, `gold` et le volume `landing`.
- Script versionné dans `infra/databricks/`.
- Prochaine étape : phase 2, générateur de données.

Décembre 2026 — Open DAMIR : colonnes FLT_ à privilégier, mais écart inexpliqué de 11 170 € sur l'échantillon (enquête en cours). FLT_DEP_MNT non alimenté pour la LPP, à recalculer.

## 2026-12-11/12 — Exploration d'Open DAMIR (notebook 00)

**Objectif** : comprendre la structure d'Open DAMIR (mars 2025) avant tout calcul.

**Réalisé**
- Lecture d'un échantillon de 1 000 lignes (fichier de 5,8 Go, 57 colonnes).
- Lecture du descriptif officiel : variables (onglet `OPEN DAMIR`) et codes (onglet `MOD OPEN DAMIR`).
- Fonction `lire_modalites` : transforme l'onglet des codes en table `variable | code | libelle`.

**Décisions**
- Montants : colonnes préfiltrées `FLT_` uniquement (les colonnes `PRS_` comptent
  certaines dépenses plusieurs fois).
- Périmètre : `TOP_PS5_TRG = 1` et `ASU_NAT = 10` (97,8 % de la dépense conservée).
- Dépassement LPP (optique, audio, dentaire) recalculé : payé − base de remboursement.

**Problèmes rencontrés**
- Écart de 11 170 € entre `FLT_PAI_MNT` et `PRS_PAI_MNT` filtré sur le type 0.
  Résolu par décomposition par `PRS_REM_TYP` : l'écart vient des lignes de type 99.
- `FileNotFoundError` : chemin relatif incorrect, corrigé avec la variable `RACINE`.

**Ce que j'ai appris**
- Lire la documentation avant de calculer.
- Réconcilier deux totaux en les découpant par une dimension.
- En données agrégées, mesurer les pertes en montant et non en lignes.

**Prochaine étape** : notebook 01, regroupement des 1 570 natures de prestation en postes de soins.

## 2026-12-12 — Générateur de données (phase 2)

**Réalisé** : générateur calibré sur Open DAMIR, 3 formats de délégataires, 9 types d'anomalies
avec vérité terrain, 8 tests pytest.

**Problème rencontré** : première génération à 177 € par bénéficiaire et par an
(attendu ~2 000 €). Cause : nombre d'actes par an deviné au lieu d'être calculé
(une unité Open DAMIR = une boîte de médicament, par exemple).
Correction : volume calibré sur Open DAMIR, l'âge ne donne plus qu'un indice relatif.

**Ce que j'ai appris** : une hypothèse qu'on peut calculer ne doit pas être devinée ;
le contrôle de vraisemblance détecte ce que les tests ne voient pas
(les tests passaient tous).

Exploration à l'aveugle terminée : 12 constats, dont un recouvrement GestiSanté / OptiTiers de 1,29 M€ et 53 k€ de factures non rattachables.
