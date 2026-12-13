# Databricks notebook source
# MAGIC %md
# MAGIC # 02 — Silver : format commun et contrôles qualité
# MAGIC
# MAGIC | | |
# MAGIC |---|---|
# MAGIC | **Entrée** | Tables `santepilot.bronze.*` (tout en texte) |
# MAGIC | **Sortie** | `silver.prestations` (format commun aux 3 délégataires), référentiels typés, `silver.quarantaine`, `silver.dq_resultats` |
# MAGIC | **Principe** | Typer, harmoniser, contrôler. Une ligne qui échoue à un contrôle n'est jamais supprimée en silence : elle part en **quarantaine** avec son motif et son contenu brut. |
# MAGIC
# MAGIC **Contrôles appliqués**
# MAGIC
# MAGIC | Contrôle | Source | Effet |
# MAGIC |---|---|---|
# MAGIC | Schéma du fichier | GSA | Fichier entier en quarantaine (bloquant) |
# MAGIC | Doublons (`NUM_DECOMPTE` + `CODE_ACTE` + `TYPE_MVT`) | GSA | Copie en quarantaine, une seule ligne gardée |
# MAGIC | Date de soins après la date de paiement | GSA, OPT | Quarantaine |
# MAGIC | Bénéficiaire, contrat ou acte absent des référentiels | GSA, OPT, MUT | Quarantaine |
# MAGIC | Bénéficiaire OptiTiers sans correspondance | OPT | Quarantaine |
# MAGIC | Facture rejetée par OptiTiers | OPT | Exclue (non payée), comptée |
# MAGIC | Recouvrement GestiSanté / OptiTiers | GSA | Ligne GestiSanté retirée, la facture OptiTiers est gardée |
# MAGIC | Délai de livraison du fichier | Tous | Alerte si le délai contractuel est dépassé |

# COMMAND ----------

from pyspark.sql import DataFrame, Window
from pyspark.sql import functions as F

B, S = "santepilot.bronze", "santepilot.silver"
spark.sql("CREATE SCHEMA IF NOT EXISTS santepilot.silver")

SLA_LIVRAISON_JOURS = {"GSA": 10, "OPT": 7, "MUT": 45}

COLONNES_GSA = ["NUM_CONTRAT", "ID_BENEF", "NUM_DECOMPTE", "TYPE_MVT", "DT_SOINS", "DT_PAIEMENT", "CODE_ACTE",
                "QTE", "FRAIS_REELS", "BASE_SS", "MT_RO", "MT_RC", "ID_PS", "TOP_TP"]
COLONNES_FACULTATIVES_GSA = ["ID_PS"]  # peut être vide (pas de professionnel identifié)

COLONNES_PRESTATIONS = [
    ("prestation_id", "string"), ("source", "string"), ("niveau_detail", "string"), ("contrat_id", "string"),
    ("beneficiaire_id", "string"), ("ps_id", "string"), ("type_mvt", "string"), ("date_soins", "date"),
    ("date_paiement", "date"), ("code_acte", "string"), ("poste", "string"), ("nb_actes", "int"),
    ("nb_consommants", "int"), ("frais_reels", "decimal(12,2)"), ("montant_ro", "decimal(12,2)"),
    ("montant_rc", "decimal(12,2)"), ("tranche_age", "string"), ("sexe", "string"),
    ("fichier_source", "string"), ("date_chargement", "timestamp"),
]


def nom_fichier() -> F.Column:
    return F.element_at(F.split(F.col("_fichier_source"), "/"), -1)


def montant(colonne: str) -> F.Column:
    """Montant texte (« 12,34 » ou « 12.34 ») → décimal."""
    return F.regexp_replace(F.col(colonne), ",", ".").cast("decimal(12,2)")


def ecrire(df: DataFrame, table: str) -> None:
    nom = f"{S}.{table}"
    df.write.mode("overwrite").option("overwriteSchema", "true").saveAsTable(nom)
    print(f"{nom:40s} {spark.table(nom).count():>12,} lignes")


def au_format_prestations(df: DataFrame) -> DataFrame:
    """Aligne un DataFrame sur le format commun : colonnes manquantes ajoutées vides, types imposés."""
    return df.select([
        (F.col(nom) if nom in df.columns else F.lit(None)).cast(type_).alias(nom)
        for nom, type_ in COLONNES_PRESTATIONS
    ])


def en_quarantaine(df: DataFrame, source: str) -> DataFrame:
    """Format commun de la quarantaine. `df` doit contenir : fichier, cle, motif, contenu."""
    return df.select(F.lit(source).alias("source"), "fichier", "cle", "motif", "contenu",
                     F.current_timestamp().alias("date_chargement"))

# COMMAND ----------

# MAGIC %md
# MAGIC ## 1. Référentiels Orsalis typés

# COMMAND ----------

def lire(table: str) -> DataFrame:
    return spark.table(f"{B}.{table}").drop("_fichier_source", "_date_ingestion")


ecrire(lire("orsalis_entreprises"), "entreprises")
ecrire(lire("orsalis_contrats")
       .withColumn("date_effet", F.to_date("date_effet"))
       .withColumn("date_fin", F.to_date("date_fin"))
       .withColumn("cotisation_mensuelle_isole", F.col("cotisation_mensuelle_isole").cast("decimal(10,2)"))
       .withColumn("cotisation_mensuelle_famille", F.col("cotisation_mensuelle_famille").cast("decimal(10,2)"))
       .withColumn("part_employeur_pct", F.col("part_employeur_pct").cast("int")), "contrats")
ecrire(lire("orsalis_garanties").withColumn("valeur_plafond", F.col("valeur_plafond").cast("decimal(10,2)")),
       "garanties")
ecrire(lire("orsalis_beneficiaires")
       .withColumn("annee_naissance", F.col("annee_naissance").cast("int"))
       .withColumn("date_affiliation", F.to_date("date_affiliation"))
       .withColumn("date_radiation", F.to_date("date_radiation")), "beneficiaires")
ecrire(lire("orsalis_cotisations")
       .withColumn("nb_beneficiaires_couverts", F.col("nb_beneficiaires_couverts").cast("int"))
       .withColumn("montant_cotisation", F.col("montant_cotisation").cast("decimal(12,2)")), "cotisations")
ecrire(lire("orsalis_referentiel_actes")
       .withColumn("panier_100_sante", F.col("panier_100_sante").cast("boolean"))
       .withColumn("brss_reference", F.col("brss_reference").cast("decimal(10,2)")), "referentiel_actes")
ecrire(lire("orsalis_professionnels"), "professionnels")

actes = spark.table(f"{S}.referentiel_actes").select("code_acte", "poste", F.lit(True).alias("_acte_ok"))
benefs = spark.table(f"{S}.beneficiaires").select("beneficiaire_id", F.lit(True).alias("_benef_ok"))
contrats = spark.table(f"{S}.contrats").select("contrat_id", F.lit(True).alias("_contrat_ok"))


def appliquer_regles(df: DataFrame) -> tuple[DataFrame, DataFrame]:
    """Contrôles ligne à ligne (GSA, OPT). Renvoie (lignes valides, lignes en quarantaine)."""
    df = (df.join(benefs, "beneficiaire_id", "left").join(contrats, "contrat_id", "left")
            .join(actes, "code_acte", "left"))
    motif = (F.when(F.col("beneficiaire_id").isNull(), "BENEFICIAIRE_ORPHELIN")
              .when(F.col("_benef_ok").isNull(), "BENEFICIAIRE_INCONNU")
              .when(F.col("_contrat_ok").isNull(), "CONTRAT_INCONNU")
              .when(F.col("_acte_ok").isNull(), "ACTE_INCONNU")
              .when(F.col("date_soins") > F.col("date_paiement"), "DATE_SOINS_APRES_PAIEMENT"))
    df = df.withColumn("motif", motif).drop("_benef_ok", "_contrat_ok", "_acte_ok")
    return df.where("motif IS NULL").drop("motif"), df.where("motif IS NOT NULL")

# COMMAND ----------

# MAGIC %md
# MAGIC ## 2. GestiSanté
# MAGIC
# MAGIC **Étape 1 — Contrôle de schéma (bloquant).** Un fichier dont une colonne obligatoire est entièrement
# MAGIC vide n'a pas le schéma attendu : on ne peut pas faire confiance à ses montants. Tout le fichier part
# MAGIC en quarantaine et doit être redemandé au délégataire.

# COMMAND ----------

gsa_brut = spark.table(f"{B}.gsa_prestations").withColumn("fichier", nom_fichier())

comptes = gsa_brut.groupBy("fichier").agg(F.count("*").alias("_lignes"),
                                          *[F.count(c).alias(c) for c in COLONNES_GSA]).collect()
fichiers_ko = []
for ligne in comptes:
    absentes = [c for c in COLONNES_GSA if c not in COLONNES_FACULTATIVES_GSA and ligne[c] == 0]
    if absentes:
        fichiers_ko.append(ligne["fichier"])
        print(f"Schéma invalide : {ligne['fichier']} ({ligne['_lignes']:,} lignes), colonnes absentes : {absentes}")

contenu_gsa = F.to_json(F.struct(*[c for c in gsa_brut.columns if not c.startswith("_") and c != "fichier"]))
q_schema = gsa_brut.where(F.col("fichier").isin(fichiers_ko)).select(
    "fichier", F.col("fichier").alias("cle"), F.lit("SCHEMA_INVALIDE").alias("motif"), contenu_gsa.alias("contenu"))

# COMMAND ----------

# MAGIC %md
# MAGIC **Étape 2 — Typage et harmonisation.** Dates `JJ/MM/AAAA` → date ; décimales à virgule → décimal ;
# MAGIC code GestiSanté `PHA3313` → code Orsalis `PHA_3313`.
# MAGIC
# MAGIC **Étape 3 — Doublons.** La clé d'une ligne de paiement est `NUM_DECOMPTE` + `CODE_ACTE` + `TYPE_MVT`
# MAGIC (sans `TYPE_MVT`, l'annulation R d'un paiement serait prise pour un doublon de ce paiement).

# COMMAND ----------

gsa = gsa_brut.where(~F.col("fichier").isin(fichiers_ko)).select(
    F.concat_ws("|", F.lit("GSA"), "NUM_DECOMPTE", "CODE_ACTE", "TYPE_MVT").alias("prestation_id"),
    F.concat_ws("|", "NUM_DECOMPTE", "CODE_ACTE").alias("cle"),
    F.col("NUM_CONTRAT").alias("contrat_id"),
    F.col("ID_BENEF").alias("beneficiaire_id"),
    F.col("ID_PS").alias("ps_id"),
    F.col("TYPE_MVT").alias("type_mvt"),
    F.to_date("DT_SOINS", "dd/MM/yyyy").alias("date_soins"),
    F.to_date("DT_PAIEMENT", "dd/MM/yyyy").alias("date_paiement"),
    F.regexp_replace("CODE_ACTE", r"^([A-Z]+)(\d+)$", "$1_$2").alias("code_acte"),
    F.col("QTE").cast("int").alias("nb_actes"),
    montant("FRAIS_REELS").alias("frais_reels"),
    montant("MT_RO").alias("montant_ro"),
    montant("MT_RC").alias("montant_rc"),
    F.col("TOP_TP").alias("top_tp"),
    "fichier", F.col("_fichier_source").alias("fichier_source"),
    contenu_gsa.alias("contenu"),
)

rang = F.row_number().over(Window.partitionBy("prestation_id").orderBy("fichier"))
gsa = gsa.withColumn("_rang", rang)
q_doublons = gsa.where("_rang > 1").select("fichier", "cle", F.lit("DOUBLON").alias("motif"), "contenu")
gsa = gsa.where("_rang = 1").drop("_rang")

gsa_ok, gsa_ko = appliquer_regles(gsa)
q_gsa = q_schema.unionByName(q_doublons).unionByName(gsa_ko.select("fichier", "cle", "motif", "contenu"))

# COMMAND ----------

# MAGIC %md
# MAGIC ## 3. OptiTiers
# MAGIC
# MAGIC Les factures rejetées par OptiTiers n'ont pas été payées : elles sont exclues (et comptées).
# MAGIC Les identifiants OptiTiers sont traduits en identifiants Orsalis grâce à la table de correspondance.
# MAGIC Une clé sans correspondance est un **orphelin** : la facture part en quarantaine.

# COMMAND ----------

opt_brut = spark.table(f"{B}.opt_factures").withColumn("fichier", nom_fichier())
correspondance = spark.table(f"{B}.opt_mapping_beneficiaires").select("beneficiary_key", "beneficiaire_id")
contenu_opt = F.to_json(F.struct(*[c for c in opt_brut.columns if not c.startswith("_") and c != "fichier"]))

rejets_opt = opt_brut.where("status = 'REJECTED'").groupBy("fichier").count()

opt = opt_brut.where("status = 'ACCEPTED'").join(correspondance, "beneficiary_key", "left").select(
    F.concat_ws("|", F.lit("OPT"), "claim_id").alias("prestation_id"),
    F.col("beneficiary_key").alias("cle"),
    F.col("contract_number").alias("contrat_id"),
    "beneficiaire_id",
    F.col("provider_id").alias("ps_id"),
    F.lit("P").alias("type_mvt"),
    F.to_date("care_date").alias("date_soins"),
    F.to_date("invoice_date").alias("date_paiement"),
    F.regexp_replace("act_code", "-", "_").alias("code_acte"),
    F.lit(1).alias("nb_actes"),
    F.col("amount_billed").cast("decimal(12,2)").alias("frais_reels"),
    F.col("amount_ss").cast("decimal(12,2)").alias("montant_ro"),
    F.col("amount_complementary").cast("decimal(12,2)").alias("montant_rc"),
    "fichier", F.col("_fichier_source").alias("fichier_source"),
    contenu_opt.alias("contenu"),
)
opt_ok, opt_ko = appliquer_regles(opt)
q_opt = opt_ko.select("fichier", "cle", "motif", "contenu")

# COMMAND ----------

# MAGIC %md
# MAGIC ## 4. Recouvrement GestiSanté / OptiTiers
# MAGIC
# MAGIC Une partie des actes en tiers payant facturés par OptiTiers est aussi envoyée par GestiSanté
# MAGIC (`TOP_TP = 'O'`). Les compter deux fois gonflerait les dépenses. On garde la facture OptiTiers
# MAGIC (la source d'origine) et on retire la ligne GestiSanté correspondante : même bénéficiaire, même date
# MAGIC de soins, même acte, même montant.

# COMMAND ----------

cles_opt = opt_ok.select("beneficiaire_id", "date_soins", "code_acte", "frais_reels").distinct()
recouvrement = gsa_ok.where("top_tp = 'O' AND type_mvt = 'P'") \
    .join(cles_opt, ["beneficiaire_id", "date_soins", "code_acte", "frais_reels"], "left_semi")
nb_recouvrement = recouvrement.count()
gsa_ok = gsa_ok.join(recouvrement.select("prestation_id"), "prestation_id", "left_anti")
print(f"Lignes GestiSanté retirées car déjà facturées par OptiTiers : {nb_recouvrement:,}")

# COMMAND ----------

# MAGIC %md
# MAGIC ## 5. Mutualys (agrégé)
# MAGIC
# MAGIC Pas de bénéficiaire ni d'acte : une ligne = un agrégat contrat × mois de soins × famille × âge × sexe.
# MAGIC La famille Mutualys est traduite en poste Orsalis avec `ref_correspondance_mutualys`.

# COMMAND ----------

mut_brut = spark.table(f"{B}.mut_prestations").withColumn("fichier", nom_fichier())
correspondance_mut = spark.table(f"{B}.ref_correspondance_mutualys").select("care_family", "poste")
contenu_mut = F.to_json(F.struct(*[c for c in mut_brut.columns if not c.startswith("_") and c != "fichier"]))

mut = mut_brut.join(correspondance_mut, "care_family", "left").join(contrats, F.col("contract_ref") == F.col("contrat_id"), "left")
mut = mut.select(
    F.concat_ws("|", F.lit("MUT"), "fichier", "contract_ref", "care_month", "care_family", "age_band", "gender")
     .alias("prestation_id"),
    F.concat_ws("|", "contract_ref", "care_month", "care_family").alias("cle"),
    F.col("contract_ref").alias("contrat_id"),
    F.lit("P").alias("type_mvt"),
    F.to_date(F.concat(F.col("care_month"), F.lit("01")), "yyyyMMdd").alias("date_soins"),
    "poste",
    F.col("n_acts").cast("double").cast("int").alias("nb_actes"),
    F.col("n_consumers").cast("double").cast("int").alias("nb_consommants"),
    F.col("total_expense").cast("decimal(12,2)").alias("frais_reels"),
    F.col("ss_reimb").cast("decimal(12,2)").alias("montant_ro"),
    F.col("compl_reimb").cast("decimal(12,2)").alias("montant_rc"),
    F.col("age_band").alias("tranche_age"),
    F.col("gender").alias("sexe"),
    "fichier", F.col("_fichier_source").alias("fichier_source"),
    contenu_mut.alias("contenu"),
    F.when(F.col("poste").isNull(), "FAMILLE_INCONNUE")
     .when(F.col("_contrat_ok").isNull(), "CONTRAT_INCONNU").alias("motif"),
)
mut_ok, mut_ko = mut.where("motif IS NULL").drop("motif"), mut.where("motif IS NOT NULL")
q_mut = mut_ko.select("fichier", "cle", "motif", "contenu")

# COMMAND ----------

# MAGIC %md
# MAGIC ## 6. Écriture de `silver.prestations` et de la quarantaine

# COMMAND ----------

prestations = (
    au_format_prestations(gsa_ok.withColumn("source", F.lit("GSA")).withColumn("niveau_detail", F.lit("acte")))
    .unionByName(au_format_prestations(opt_ok.withColumn("source", F.lit("OPT")).withColumn("niveau_detail", F.lit("acte"))))
    .unionByName(au_format_prestations(mut_ok.withColumn("source", F.lit("MUT")).withColumn("niveau_detail", F.lit("agrege"))))
    .withColumn("date_chargement", F.current_timestamp())
)
ecrire(prestations, "prestations")

quarantaine = en_quarantaine(q_gsa, "GSA").unionByName(en_quarantaine(q_opt, "OPT")).unionByName(en_quarantaine(q_mut, "MUT"))
ecrire(quarantaine, "quarantaine")

# COMMAND ----------

# MAGIC %md
# MAGIC ## 7. Résultats des contrôles qualité (`silver.dq_resultats`)
# MAGIC
# MAGIC Une ligne par fichier et par contrôle : c'est la base du suivi des délégataires en gold.

# COMMAND ----------

q = spark.table(f"{S}.quarantaine")
dq_rejets = q.groupBy("source", "fichier", "motif").count().select(
    "source", "fichier", F.col("motif").alias("controle"),
    F.when(F.col("motif") == "SCHEMA_INVALIDE", "KO_BLOQUANT").otherwise("REJET").alias("statut"),
    F.col("count").cast("long").alias("valeur"), F.lit("lignes en quarantaine").alias("detail"))

lignes_recues = (
    spark.table(f"{B}.gsa_prestations").select(F.lit("GSA").alias("source"), nom_fichier().alias("fichier"))
    .unionByName(spark.table(f"{B}.opt_factures").select(F.lit("OPT").alias("source"), nom_fichier().alias("fichier")))
    .unionByName(spark.table(f"{B}.mut_prestations").select(F.lit("MUT").alias("source"), nom_fichier().alias("fichier")))
    .groupBy("source", "fichier").count()
    .select("source", "fichier", F.lit("LIGNES_RECUES").alias("controle"), F.lit("INFO").alias("statut"),
            F.col("count").cast("long").alias("valeur"), F.lit("lignes dans le fichier").alias("detail"))
)

dq_rejets_opt = rejets_opt.select(F.lit("OPT").alias("source"), "fichier", F.lit("FACTURE_REJETEE").alias("controle"),
                                  F.lit("INFO").alias("statut"), F.col("count").cast("long").alias("valeur"),
                                  F.lit("factures rejetées par OptiTiers, exclues").alias("detail"))

sla = spark.createDataFrame(list(SLA_LIVRAISON_JOURS.items()), ["delegataire", "sla_jours"])
livraisons = (spark.table(f"{B}.journal_livraisons").join(sla, "delegataire")
              .withColumn("delai_jours", F.datediff(F.to_date("date_reception"), F.to_date("fin_periode"))))
dq_livraison = livraisons.select(
    F.col("delegataire").alias("source"), "fichier", F.lit("DELAI_LIVRAISON").alias("controle"),
    F.when(F.col("delai_jours") > F.col("sla_jours"), "ALERTE").otherwise("OK").alias("statut"),
    F.col("delai_jours").cast("long").alias("valeur"),
    F.concat(F.lit("délai en jours (contrat : "), F.col("sla_jours"), F.lit(" jours)")).alias("detail"))

dq_resultats = (dq_rejets.unionByName(lignes_recues).unionByName(dq_rejets_opt).unionByName(dq_livraison)
                .withColumn("date_controle", F.current_timestamp()))
ecrire(dq_resultats, "dq_resultats")
print(f"Recouvrement GestiSanté / OptiTiers retiré : {nb_recouvrement:,} lignes")

# COMMAND ----------

# MAGIC %md
# MAGIC ## 8. Les contrôles détectent-ils les anomalies injectées ?
# MAGIC
# MAGIC On compare la quarantaine et les alertes à la **vérité terrain** produite par le générateur.

# COMMAND ----------

motif_attendu = spark.createDataFrame([
    ("DOUBLON", "DOUBLON"), ("DATE_SOINS_APRES_PAIEMENT", "DATE_SOINS_APRES_PAIEMENT"),
    ("BENEFICIAIRE_OPT_ORPHELIN", "BENEFICIAIRE_ORPHELIN"), ("COLONNE_RENOMMEE", "SCHEMA_INVALIDE"),
    ("FICHIER_EN_RETARD", "DELAI_LIVRAISON"),
], ["type_anomalie", "motif"])

detectes = (q.select("cle", "motif")
            .unionByName(spark.table(f"{S}.dq_resultats").where("statut = 'ALERTE'")
                         .select(F.col("fichier").alias("cle"), F.col("controle").alias("motif")))
            .distinct().withColumn("detecte", F.lit(1)))

verite = spark.table(f"{B}.verite_anomalies").where("categorie = 'qualite'") \
    .select("type_anomalie", "cle").distinct().join(motif_attendu, "type_anomalie")

display(verite.join(detectes, ["cle", "motif"], "left")
        .groupBy("type_anomalie").agg(F.count("*").alias("injectees"),
                                      F.sum(F.coalesce("detecte", F.lit(0))).alias("detectees"))
        .withColumn("taux_detection", F.round(F.col("detectees") / F.col("injectees") * 100, 1))
        .orderBy("type_anomalie"))

# COMMAND ----------

# MAGIC %md
# MAGIC **Constat** : _à compléter (lignes en silver par source, motifs de quarantaine, taux de détection,
# MAGIC explication des anomalies non détectées)._
# MAGIC
# MAGIC **Décision** : _à compléter._
