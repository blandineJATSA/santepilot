# Databricks notebook source
# /// script
# [tool.databricks.environment]
# environment_version = "6"
# ///
# MAGIC %md
# MAGIC # 02 — Silver : format commun et contrôles qualité
# MAGIC
# MAGIC | | |
# MAGIC |---|---|
# MAGIC | **Entrée** | Tables `santepilot.bronze.*` |
# MAGIC | **Sortie** | `santepilot.silver.prestations`, `quarantaine`, `alertes`, `dq_resultats` + référentiels typés |
# MAGIC | **Logique** | `src/silver/` (testée en local avec pytest) — ce notebook ne fait que lire, appeler et écrire |
# MAGIC | **Spécification** | `docs/05_specification_silver.md` |
# MAGIC
# MAGIC Ce notebook doit être exécuté depuis le **dossier Git** du dépôt, pour que `src` soit importable.

# COMMAND ----------

# MAGIC %load_ext autoreload
# MAGIC %autoreload 2

# COMMAND ----------

import os
import sys

# La racine du dépôt est le dossier parent de databricks/
RACINE = os.path.dirname(os.getcwd())
if RACINE not in sys.path:
    sys.path.insert(0, RACINE)

from pyspark.sql import functions as F

from src.silver.pipeline import EntreesSilver, transformer_silver

BRONZE, SILVER = "santepilot.bronze", "santepilot.silver"
spark.sql("CREATE SCHEMA IF NOT EXISTS santepilot.silver")


def lire(table: str):
    return spark.table(f"{BRONZE}.{table}")


def ecrire(df, table: str) -> None:
    nom = f"{SILVER}.{table}"
    df.write.mode("overwrite").option("overwriteSchema", "true").saveAsTable(nom)
    print(f"{nom:40s} {spark.table(nom).count():>12,} lignes")

# COMMAND ----------

# MAGIC %md
# MAGIC ## 1. Lire le bronze et exécuter le pipeline

# COMMAND ----------

entrees = EntreesSilver(
    gsa=lire("gsa_prestations"),
    opt=lire("opt_factures"),
    mut=lire("mut_prestations"),
    correspondance_opt=lire("opt_mapping_beneficiaires"),
    correspondance_mut=lire("ref_correspondance_mutualys"),
    beneficiaires=lire("orsalis_beneficiaires"),
    contrats=lire("orsalis_contrats"),
    actes=lire("orsalis_referentiel_actes"),
    professionnels=lire("orsalis_professionnels"),
    journal_livraisons=lire("journal_livraisons"),
)
silver = transformer_silver(entrees)

# COMMAND ----------

# MAGIC %md
# MAGIC ## 2. Écrire les tables silver

# COMMAND ----------

for table in ["prestations", "quarantaine", "alertes", "dq_resultats"]:
    ecrire(silver[table], table)

# COMMAND ----------

# MAGIC %md
# MAGIC ## 3. Contrôle de conservation
# MAGIC
# MAGIC Chaque ligne reçue est soit publiée, soit en quarantaine (même contrôle que le test local).

# COMMAND ----------

recues = entrees.gsa.count() + entrees.opt.count() + entrees.mut.count()
publiees = spark.table(f"{SILVER}.prestations").count()
ecartees = spark.table(f"{SILVER}.quarantaine").count()
print(f"Reçues : {recues:,} | publiées : {publiees:,} | en quarantaine : {ecartees:,}")
assert publiees + ecartees == recues, "Des lignes ont été perdues ou dupliquées"

# COMMAND ----------

# MAGIC %md
# MAGIC ## 4. Comparaison aux valeurs de contrôle de l'exploration (spécification, section 7)

# COMMAND ----------

display(spark.sql(f"""
    SELECT regle, categorie, source, COUNT(*) AS lignes, COUNT(DISTINCT fichier) AS fichiers
    FROM {SILVER}.quarantaine
    GROUP BY regle, categorie, source
    ORDER BY regle, source
"""))

# COMMAND ----------

display(spark.sql(f"""
    SELECT regle, source, COUNT(*) AS lignes
    FROM {SILVER}.alertes
    GROUP BY regle, source
    ORDER BY regle, source
"""))

# COMMAND ----------

display(spark.sql(f"""
    SELECT source, fichier, valeur AS delai_jours, detail
    FROM {SILVER}.dq_resultats
    WHERE regle = 'RQ-F02' AND statut = 'ALERTE'
"""))

# COMMAND ----------

# MAGIC %md
# MAGIC ## 5. Taux de détection des anomalies de qualité (vérité terrain)
# MAGIC
# MAGIC La vérité terrain n'a pas servi à écrire les règles (exploration à l'aveugle) : elle sert
# MAGIC seulement ici, à mesurer ce que les contrôles retrouvent.

# COMMAND ----------

display(spark.sql(f"""
    WITH verite AS (
        SELECT DISTINCT type_anomalie, cle
        FROM {BRONZE}.verite_anomalies
        WHERE categorie = 'qualite'
    ),
    detecte AS (
        SELECT DISTINCT 'DOUBLON' AS type_anomalie, cle FROM {SILVER}.quarantaine WHERE regle = 'RQ-L03'
        UNION SELECT DISTINCT 'DATE_SOINS_APRES_PAIEMENT', cle FROM {SILVER}.quarantaine WHERE regle = 'RQ-L05'
        UNION SELECT DISTINCT 'COLONNE_RENOMMEE', cle FROM {SILVER}.quarantaine WHERE regle = 'RQ-F01'
        UNION SELECT DISTINCT 'BENEFICIAIRE_OPT_ORPHELIN', get_json_object(contenu, '$.beneficiary_key')
              FROM {SILVER}.quarantaine WHERE regle = 'RQ-L09' AND source = 'OPT'
        UNION SELECT DISTINCT 'FICHIER_EN_RETARD', fichier FROM {SILVER}.dq_resultats
              WHERE regle = 'RQ-F02' AND statut = 'ALERTE'
    )
    SELECT v.type_anomalie,
           COUNT(*) AS injectees,
           COUNT(d.cle) AS detectees,
           ROUND(COUNT(d.cle) * 100.0 / COUNT(*), 1) AS taux_detection_pct
    FROM verite v
    LEFT JOIN detecte d ON v.type_anomalie = d.type_anomalie AND v.cle = d.cle
    GROUP BY v.type_anomalie
    ORDER BY v.type_anomalie
"""))

# COMMAND ----------

display(spark.sql(f"""
    WITH bloquees AS (
        SELECT DISTINCT concat(get_json_object(contenu, '$.NUM_DECOMPTE'), '|',
                               get_json_object(contenu, '$.CODE_ACTE')) AS cle
        FROM {SILVER}.quarantaine WHERE regle = 'RQ-F01'
    ),
    non_detectees AS (
        SELECT v.type_anomalie, v.cle
        FROM {BRONZE}.verite_anomalies v
        WHERE v.type_anomalie IN ('DOUBLON', 'DATE_SOINS_APRES_PAIEMENT')
          AND NOT EXISTS (SELECT 1 FROM {SILVER}.quarantaine q
                          WHERE q.cle = v.cle AND q.regle IN ('RQ-L03', 'RQ-L05'))
    )
    SELECT n.type_anomalie, COUNT(*) AS non_detectees,
           COUNT(b.cle) AS dans_le_fichier_bloque
    FROM non_detectees n LEFT JOIN bloquees b ON n.cle = b.cle
    GROUP BY n.type_anomalie
"""))

# COMMAND ----------

# MAGIC %md
# MAGIC ## Constat
# MAGIC
# MAGIC - **Conservation vérifiée** : 1 751 657 lignes reçues = 1 686 052 publiées + 65 605 en quarantaine.
# MAGIC   Aucune ligne n'est perdue ni dupliquée.
# MAGIC - **Valeurs de contrôle conformes à l'exploration** (notebook 02) : colonne renommée (1 fichier,
# MAGIC   37 190 lignes), doublons (3 996), soins après paiement (2 658), orphelins OPT (779 lignes,
# MAGIC   169 bénéficiaires), hors couverture (238 GSA + 50 OPT), recouvrement GSA/OPT (18 392),
# MAGIC   factures rejetées (2 302), livraison MUT T3 2024 à 118 jours.
# MAGIC - **Détection apparente de 97 %, réelle de 100 %** : les 122 doublons et 71 dates non détectés
# MAGIC   sont tous dans le fichier bloqué par RQ-F01. Ils sont en quarantaine avec leur fichier,
# MAGIC   ce qui est le comportement attendu.
# MAGIC - **Bug trouvé grâce au déploiement** : la première exécution rejetait 558 régularisations
# MAGIC   par RQ-L07. Les montants d'une régularisation sont négatifs, ce qui inversait l'inégalité.
# MAGIC   Correction : comparaison en valeur absolue (commit 65a45e3), avec deux cas de test ajoutés.
# MAGIC - **Piège rencontré** : après le Pull, le notebook exécutait encore l'ancienne version du
# MAGIC   module gardée en mémoire. Solution : `%autoreload 2` en tête de notebook.
# MAGIC
# MAGIC ## Décision
# MAGIC
# MAGIC Les tables silver sont validées. Étape suivante : la couche gold.
