"""Pipeline de la couche silver.

Enchaîne les étapes dans l'ordre de docs/05_specification_silver.md (section 4) et produit
les quatre tables silver. Aucune ligne ne disparaît sans trace : toute ligne retirée des
prestations figure dans la quarantaine, avec sa règle et sa catégorie.

Ce module ne lit ni n'écrit aucune table : il reçoit des DataFrames et en renvoie.
C'est le notebook Databricks qui s'occupe de la lecture et de l'écriture. On peut ainsi
tester tout le pipeline en local, sur de petits jeux de données.
"""
from dataclasses import dataclass

from pyspark.sql import Column, DataFrame, Window
from pyspark.sql import functions as F

from .enrichissement import enrichir_avec_referentiels
from .regles import premiere_regle_enfreinte, regles_d_alerte, regles_de_rejet
from .traduction import (COLONNES_FACULTATIVES_GSA, COLONNES_GSA, COLONNES_PRESTATIONS,
                         fichiers_non_conformes, traduire_gsa, traduire_mut, traduire_opt)

COLONNES_OPT = ["claim_id", "contract_number", "beneficiary_key", "provider_id", "care_date", "invoice_date",
                "act_code", "amount_billed", "amount_ss", "amount_complementary", "basket_100", "status"]
COLONNES_MUT = ["contract_ref", "care_month", "care_family", "age_band", "gender", "n_acts", "n_consumers",
                "total_expense", "ss_reimb", "compl_reimb"]
COLONNES_OBLIGATOIRES_MUT = [c for c in COLONNES_MUT if c != "age_band"]   # tranche d'âge : RQ-L16
DELAIS_LIVRAISON_JOURS = {"GSA": 10, "OPT": 7, "MUT": 45}                  # RQ-F02
CLE_RECOUVREMENT = ["beneficiaire_id", "date_soins", "code_acte", "frais_reels"]


@dataclass
class EntreesSilver:
    """Les tables bronze nécessaires au pipeline (toutes en texte, comme en bronze)."""
    gsa: DataFrame
    opt: DataFrame
    mut: DataFrame
    correspondance_opt: DataFrame
    correspondance_mut: DataFrame
    beneficiaires: DataFrame
    contrats: DataFrame
    actes: DataFrame
    professionnels: DataFrame
    journal_livraisons: DataFrame


# --- Outils --------------------------------------------------------------------------------------

def _nom_fichier() -> Column:
    return F.element_at(F.split(F.col("_fichier_source"), "/"), -1)


def _date_iso(colonne: str) -> Column:
    return F.to_date(F.try_to_timestamp(F.col(colonne), F.lit("yyyy-MM-dd")))


def _en_quarantaine(df: DataFrame, categorie: str, regle: Column) -> DataFrame:
    """Format commun de la quarantaine, à partir de lignes déjà traduites."""
    return df.select("source", F.col("fichier_source").alias("fichier"), "cle",
                     regle.alias("regle"), F.lit(categorie).alias("categorie"), "contenu")


# --- Étapes ---------------------------------------------------------------------------------------

def bloquer_fichiers_non_conformes(bronze: DataFrame, source: str,
                                   obligatoires: list[str]) -> tuple[DataFrame, DataFrame]:
    """RQ-F01 : écarte les lignes des fichiers à la structure invalide. Renvoie (conservées, quarantaine)."""
    non_conformes = fichiers_non_conformes(bronze, obligatoires)
    marque = bronze.withColumn("_fichier", _nom_fichier())
    brutes = [c for c in bronze.columns if not c.startswith("_")]
    quarantaine = marque.where(F.col("_fichier").isin(non_conformes)).select(
        F.lit(source).alias("source"), F.col("_fichier").alias("fichier"), F.col("_fichier").alias("cle"),
        F.lit("RQ-F01").alias("regle"), F.lit("BLOQUANT").alias("categorie"),
        F.to_json(F.struct(*brutes)).alias("contenu"))
    conservees = marque.where(~F.col("_fichier").isin(non_conformes)).drop("_fichier")
    return conservees, quarantaine


def dedoublonner(lignes: DataFrame) -> tuple[DataFrame, DataFrame]:
    """RQ-L03 / RQ-L04 sur prestation_id. Copies identiques : une seule gardée (DOUBLON) ;
    contenus différents pour une même clé : toutes écartées (CONFLIT)."""
    meme_cle = Window.partitionBy("prestation_id")
    ordre = Window.partitionBy("prestation_id").orderBy("fichier_source", "contenu")
    marque = (lignes
              .withColumn("_contenus", F.size(F.collect_set("contenu").over(meme_cle)))
              .withColumn("_rang", F.row_number().over(ordre)))
    quarantaine = (_en_quarantaine(marque.where("_contenus = 1 AND _rang > 1"), "DOUBLON", F.lit("RQ-L03"))
                   .unionByName(_en_quarantaine(marque.where("_contenus > 1"), "CONFLIT", F.lit("RQ-L04"))))
    gardees = marque.where("_contenus = 1 AND _rang = 1").drop("_contenus", "_rang")
    return gardees, quarantaine


def typer_referentiels(entrees: EntreesSilver) -> dict[str, DataFrame]:
    """Les référentiels Orsalis arrivent en texte depuis le bronze : on type les colonnes utiles."""
    return {
        "beneficiaires": entrees.beneficiaires.select(
            "beneficiaire_id", "contrat_id",
            _date_iso("date_affiliation").alias("date_affiliation"),
            _date_iso("date_radiation").alias("date_radiation"),
            F.expr("try_cast(annee_naissance AS INT)").alias("annee_naissance")),
        "contrats": entrees.contrats.select("contrat_id", "delegataire_gestion"),
        "actes": entrees.actes.select("code_acte", "poste"),
        "professionnels": entrees.professionnels.select("ps_id"),
    }


def retirer_recouvrement(valides: DataFrame) -> tuple[DataFrame, DataFrame]:
    """RQ-S01 : une ligne GSA en tiers payant identique à une facture OPT valide est retirée."""
    factures_opt = valides.where(F.col("source") == "OPT").select(*CLE_RECOUVREMENT).distinct()
    candidates = valides.where((F.col("source") == "GSA") & (F.col("top_tp") == "O") & (F.col("type_mvt") == "P"))
    recouvrement = candidates.join(factures_opt, CLE_RECOUVREMENT, "left_semi")
    restantes = valides.join(recouvrement.select("prestation_id"), "prestation_id", "left_anti")
    return restantes, _en_quarantaine(recouvrement, "RECOUVREMENT", F.lit("RQ-S01"))


def detecter_alertes(valides: DataFrame) -> DataFrame:
    """RQ-L15, RQ-L16 : une ligne par prestation et par alerte ; les prestations restent publiées."""
    morceaux = [valides.where(F.coalesce(condition, F.lit(False)))
                       .select("prestation_id", "source", F.col("fichier_source").alias("fichier"),
                               F.lit(identifiant).alias("regle"))
                for identifiant, condition in regles_d_alerte().items()]
    alertes = morceaux[0]
    for morceau in morceaux[1:]:
        alertes = alertes.unionByName(morceau)
    return alertes


def controler_livraisons(journal: DataFrame) -> DataFrame:
    """RQ-F02 : délai de réception de chaque fichier, comparé au délai contractuel du délégataire."""
    delai_max = F.coalesce(*[F.when(F.col("delegataire") == d, F.lit(j)) for d, j in DELAIS_LIVRAISON_JOURS.items()])
    delai = F.datediff(_date_iso("date_reception"), _date_iso("fin_periode"))
    return journal.select(
        F.col("delegataire").alias("source"), "fichier", F.lit("RQ-F02").alias("regle"),
        F.when(delai > delai_max, "ALERTE").otherwise("OK").alias("statut"),
        delai.cast("long").alias("valeur"),
        F.concat(F.lit("délai de livraison en jours (contrat : "), delai_max.cast("string"), F.lit(")")).alias("detail"))


def bilan_qualite(entrees: EntreesSilver, quarantaine: DataFrame, alertes: DataFrame) -> DataFrame:
    """silver.dq_resultats : un résultat par fichier et par règle."""
    recues = None
    for source, bronze in [("GSA", entrees.gsa), ("OPT", entrees.opt), ("MUT", entrees.mut)]:
        comptes = bronze.groupBy(_nom_fichier().alias("fichier")).count().select(
            F.lit(source).alias("source"), "fichier", F.lit("LIGNES_RECUES").alias("regle"),
            F.lit("INFO").alias("statut"), F.col("count").alias("valeur"), F.lit("lignes reçues").alias("detail"))
        recues = comptes if recues is None else recues.unionByName(comptes)
    statut = (F.when(F.col("categorie") == "BLOQUANT", "KO_BLOQUANT")
               .when(F.col("categorie").isin("REJET", "CONFLIT"), "REJET").otherwise("INFO"))
    ecartees = quarantaine.groupBy("source", "fichier", "regle", "categorie").count().select(
        "source", "fichier", "regle", statut.alias("statut"), F.col("count").alias("valeur"),
        F.concat(F.lit("lignes écartées : "), F.lower("categorie")).alias("detail"))
    signalees = alertes.groupBy("source", "fichier", "regle").count().select(
        "source", "fichier", "regle", F.lit("ALERTE").alias("statut"), F.col("count").alias("valeur"),
        F.lit("lignes signalées").alias("detail"))
    return (recues.unionByName(ecartees).unionByName(signalees)
            .unionByName(controler_livraisons(entrees.journal_livraisons)))


# --- Le pipeline complet ----------------------------------------------------------------------

def transformer_silver(entrees: EntreesSilver) -> dict[str, DataFrame]:
    """Renvoie les tables silver : prestations, quarantaine, alertes, dq_resultats."""
    # 1. Structure des fichiers (RQ-F01)
    gsa, q_gsa = bloquer_fichiers_non_conformes(
        entrees.gsa, "GSA", [c for c in COLONNES_GSA if c not in COLONNES_FACULTATIVES_GSA])
    opt, q_opt = bloquer_fichiers_non_conformes(entrees.opt, "OPT", COLONNES_OPT)
    mut, q_mut = bloquer_fichiers_non_conformes(entrees.mut, "MUT", COLONNES_OBLIGATOIRES_MUT)

    # 2. Traduction vers le format commun
    lignes = (traduire_gsa(gsa)
              .unionByName(traduire_opt(opt, entrees.correspondance_opt))
              .unionByName(traduire_mut(mut, entrees.correspondance_mut)))

    # 3. Factures rejetées par OptiTiers (RQ-S02), puis doublons (RQ-L03, RQ-L04)
    rejetee = (F.col("source") == "OPT") & (F.col("statut_facture") != "ACCEPTED")
    q_factures = _en_quarantaine(lignes.where(rejetee), "FACTURE_REJETEE", F.lit("RQ-S02"))
    lignes, q_doublons = dedoublonner(lignes.where(~rejetee | F.col("statut_facture").isNull()))

    # 4. Enrichissement ; le poste des actes vient du référentiel
    ref = typer_referentiels(entrees)
    enrichies = enrichir_avec_referentiels(lignes, ref["beneficiaires"], ref["contrats"], ref["actes"],
                                           ref["professionnels"])
    enrichies = enrichies.withColumn("poste", F.coalesce("poste", "_ref_poste"))

    # 5. Règles de rejet : premier motif enfreint, dans l'ordre du catalogue
    jugees = premiere_regle_enfreinte(enrichies, regles_de_rejet())
    q_rejets = _en_quarantaine(jugees.where(F.col("regle").isNotNull()), "REJET", F.col("regle"))
    valides = jugees.where(F.col("regle").isNull()).drop("regle")

    # 6. Recouvrement GestiSanté / OptiTiers (RQ-S01)
    valides, q_recouvrement = retirer_recouvrement(valides)

    # 7. Alertes, puis tables finales
    alertes = detecter_alertes(valides)
    quarantaine = q_gsa
    for morceau in [q_opt, q_mut, q_factures, q_doublons, q_rejets, q_recouvrement]:
        quarantaine = quarantaine.unionByName(morceau)

    maintenant = F.current_timestamp()
    prestations = valides.select(*[nom for nom, _ in COLONNES_PRESTATIONS]).withColumn("date_chargement", maintenant)
    return {
        "prestations": prestations,
        "quarantaine": quarantaine.withColumn("date_chargement", maintenant),
        "alertes": alertes.withColumn("date_chargement", maintenant),
        "dq_resultats": bilan_qualite(entrees, quarantaine, alertes).withColumn("date_controle", maintenant),
    }