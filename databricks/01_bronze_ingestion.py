# Databricks notebook source
# MAGIC %md
# MAGIC # 01 — Ingestion bronze
# MAGIC
# MAGIC | | |
# MAGIC |---|---|
# MAGIC | **Entrée** | Fichiers déposés dans le volume `santepilot.bronze.landing` |
# MAGIC | **Sortie** | Tables Delta `santepilot.bronze.*` |
# MAGIC | **Principe** | Copie fidèle des fichiers reçus : tout est lu en texte, rien n'est corrigé. Le typage et les contrôles qualité se font en silver. |
# MAGIC | **Traçabilité** | Chaque ligne garde son fichier d'origine (`_fichier_source`) et sa date d'ingestion (`_date_ingestion`). |

# COMMAND ----------

# MAGIC %pip install openpyxl==3.1.5

# COMMAND ----------

import glob
from functools import reduce

import pandas as pd
from pyspark.sql import DataFrame
from pyspark.sql import functions as F

CATALOGUE, SCHEMA = "santepilot", "bronze"
LANDING = "/Volumes/santepilot/bronze/landing"


def lire_csv(chemin: str, encodage: str = "UTF-8") -> DataFrame:
    """Lit un ou plusieurs CSV « ; » en texte, avec la traçabilité."""
    df = (spark.read.option("header", True).option("sep", ";").option("encoding", encodage).csv(chemin)
          .withColumn("_fichier_source", F.col("_metadata.file_path"))
          .withColumn("_date_ingestion", F.current_timestamp()))
    # Retire l'éventuel BOM (﻿) ajouté par Excel au début du premier nom de colonne
    return df.toDF(*[c.replace("﻿", "").strip() for c in df.columns])


def ecrire(df: DataFrame, table: str) -> None:
    """Remplace la table bronze (ingestion complète et rejouable à l'identique)."""
    nom = f"{CATALOGUE}.{SCHEMA}.{table}"
    df.write.mode("overwrite").option("overwriteSchema", "true").saveAsTable(nom)
    print(f"{nom:50s} {spark.table(nom).count():>12,} lignes")

# COMMAND ----------

# MAGIC %md
# MAGIC ## 1. GestiSanté — CSV mensuels
# MAGIC
# MAGIC **Pourquoi lire les fichiers un par un ?** Lus tous ensemble, Spark appliquerait l'en-tête du premier
# MAGIC fichier à tous les autres, **par position** : la colonne renommée `MONTANT_RC` (juin 2024) serait
# MAGIC silencieusement rangée sous `MT_RC`, et l'anomalie disparaîtrait. Lus un par un puis réunis **par nom**
# MAGIC (`unionByName`), chaque fichier garde ses vrais noms de colonnes : le contrôle de schéma pourra
# MAGIC le détecter en silver.

# COMMAND ----------

fichiers_gsa = sorted(glob.glob(f"{LANDING}/delegataires/GSA/*.csv"))
print(f"{len(fichiers_gsa)} fichiers GestiSanté")
gsa = reduce(lambda a, b: a.unionByName(b, allowMissingColumns=True),
             [lire_csv(f, encodage="ISO-8859-1") for f in fichiers_gsa])
ecrire(gsa, "gsa_prestations")

# COMMAND ----------

# MAGIC %md
# MAGIC ## 2. OptiTiers — JSON Lines mensuels et correspondance des bénéficiaires

# COMMAND ----------

opt = (spark.read.option("primitivesAsString", "true").json(f"{LANDING}/delegataires/OPT/*.jsonl")
       .withColumn("_fichier_source", F.col("_metadata.file_path"))
       .withColumn("_date_ingestion", F.current_timestamp()))
ecrire(opt, "opt_factures")
ecrire(lire_csv(f"{LANDING}/delegataires/OPT/optitiers_mapping_beneficiaires.csv"), "opt_mapping_beneficiaires")

# COMMAND ----------

# MAGIC %md
# MAGIC ## 3. Mutualys — Excel trimestriels
# MAGIC
# MAGIC Spark ne lit pas l'Excel nativement : on lit chaque fichier avec pandas (en texte), puis on le
# MAGIC convertit en DataFrame Spark. Les volumes sont petits (fichiers agrégés).

# COMMAND ----------

morceaux = []
for chemin in sorted(glob.glob(f"{LANDING}/delegataires/MUT/*.xlsx")):
    df = pd.read_excel(chemin, sheet_name="data", dtype=str)
    df["_fichier_source"] = chemin
    morceaux.append(df)
print(f"{len(morceaux)} fichiers Mutualys")
mut = spark.createDataFrame(pd.concat(morceaux, ignore_index=True)) \
    .withColumn("_date_ingestion", F.current_timestamp())
ecrire(mut, "mut_prestations")

# COMMAND ----------

# MAGIC %md
# MAGIC ## 4. Journal des livraisons, données Orsalis, référentiels, vérité terrain

# COMMAND ----------

ecrire(lire_csv(f"{LANDING}/delegataires/journal_livraisons.csv"), "journal_livraisons")

for table in ["entreprises", "contrats", "garanties", "beneficiaires", "cotisations",
              "referentiel_actes", "professionnels"]:
    ecrire(lire_csv(f"{LANDING}/orsalis/{table}.csv"), f"orsalis_{table}")

ecrire(lire_csv(f"{LANDING}/referentiels/correspondance_mutualys.csv"), "ref_correspondance_mutualys")
ecrire(lire_csv(f"{LANDING}/verite_terrain/anomalies_injectees.csv"), "verite_anomalies")

# COMMAND ----------

# MAGIC %md
# MAGIC ## 5. Contrôles de l'ingestion
# MAGIC
# MAGIC **Question** : tous les fichiers sont-ils chargés, et le changement de schéma de juin 2024 est-il visible ?

# COMMAND ----------

display(spark.sql(f"SHOW TABLES IN {CATALOGUE}.{SCHEMA}"))

# COMMAND ----------

# Fichiers chargés par source (doit correspondre au nombre de fichiers déposés)
for table in ["gsa_prestations", "opt_factures", "mut_prestations"]:
    nb = spark.table(f"{CATALOGUE}.{SCHEMA}.{table}").select("_fichier_source").distinct().count()
    print(f"{table:20s} {nb} fichiers")

# Fichiers GestiSanté dont l'en-tête diffère : la colonne MONTANT_RC n'existe que dans un fichier
display(spark.table(f"{CATALOGUE}.{SCHEMA}.gsa_prestations")
        .groupBy(F.element_at(F.split("_fichier_source", "/"), -1).alias("fichier"))
        .agg(F.count("*").alias("lignes"),
             F.sum(F.col("MT_RC").isNull().cast("int")).alias("mt_rc_vide"),
             F.sum(F.col("MONTANT_RC").isNotNull().cast("int")).alias("montant_rc_rempli"))
        .where("montant_rc_rempli > 0 OR mt_rc_vide > 0"))

# COMMAND ----------

# MAGIC %md
# MAGIC **Constat** : _à compléter (nombre de tables, de fichiers par source, fichier au schéma différent)._
# MAGIC
# MAGIC **Décision** : _à compléter._
