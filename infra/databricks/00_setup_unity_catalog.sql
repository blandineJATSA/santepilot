-- =====================================================================
-- SantéPilot : mise en place Unity Catalog (Databricks Free Edition)
-- À exécuter une seule fois, dans le SQL Editor, sur le
-- Serverless Starter Warehouse. Script idempotent (IF NOT EXISTS).
-- =====================================================================

-- 1. Catalogue du projet
CREATE CATALOG IF NOT EXISTS santepilot
COMMENT 'Projet SantéPilot : base unifiée de consommation santé';

-- 2. Une couche de l'architecture médaillon = un schéma
CREATE SCHEMA IF NOT EXISTS santepilot.bronze COMMENT 'Données brutes, telles que reçues';
CREATE SCHEMA IF NOT EXISTS santepilot.silver COMMENT 'Format commun, contrôlé';
CREATE SCHEMA IF NOT EXISTS santepilot.gold   COMMENT 'Modèle en étoile et indicateurs';

-- 3. Volume de dépôt des fichiers délégataires (CSV, Excel, JSONL)
CREATE VOLUME IF NOT EXISTS santepilot.bronze.landing
COMMENT 'Dépôt des fichiers délégataires';

-- 4. Vérification
SHOW SCHEMAS IN santepilot;
SHOW VOLUMES IN santepilot.bronze;