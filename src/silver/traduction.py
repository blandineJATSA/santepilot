"""Traduction des fichiers des délégataires vers le format commun de la couche silver.

Spécification : docs/05_specification_silver.md, section 1. Chaque fonction ne connaît que sa
source et produit exactement les colonnes de COLONNES_PRESTATIONS + COLONNES_TECHNIQUES.

Les conversions utilisent try_cast / try_to_timestamp : en mode ANSI (activé par défaut sur
Databricks serverless), un cast classique qui échoue arrêterait tout le traitement. Ici, une
valeur non convertible devient null et la ligne est signalée par `conversion_ko` (RQ-L01).
"""
from functools import reduce

from pyspark.sql import Column, DataFrame
from pyspark.sql import functions as F

# Format commun publié dans silver.prestations (date_chargement est ajoutée à l'écriture)
COLONNES_PRESTATIONS = [
    ("prestation_id", "string"), ("source", "string"), ("niveau_detail", "string"),
    ("contrat_id", "string"), ("beneficiaire_id", "string"), ("ps_id", "string"),
    ("type_mvt", "string"), ("date_soins", "date"), ("date_paiement", "date"),
    ("code_acte", "string"), ("poste", "string"), ("nb_actes", "int"), ("nb_consommants", "int"),
    ("frais_reels", "decimal(12,2)"), ("montant_ro", "decimal(12,2)"), ("montant_rc", "decimal(12,2)"),
    ("tranche_age", "string"), ("sexe", "string"), ("fichier_source", "string"),
]
# Colonnes utilisées par le pipeline, non publiées
COLONNES_TECHNIQUES = [
    ("cle", "string"), ("top_tp", "string"), ("statut_facture", "string"),
    ("conversion_ko", "boolean"), ("contenu", "string"),
]

COLONNES_GSA = ["NUM_CONTRAT", "ID_BENEF", "NUM_DECOMPTE", "TYPE_MVT", "DT_SOINS", "DT_PAIEMENT",
                "CODE_ACTE", "QTE", "FRAIS_REELS", "BASE_SS", "MT_RO", "MT_RC", "ID_PS", "TOP_TP"]
COLONNES_FACULTATIVES_GSA = ["ID_PS"]   # vide pour les familles AUX, BIO, TRA, MAT (exploration Q4)


# --- Outils communs --------------------------------------------------------------------------

def au_format_commun(df: DataFrame) -> DataFrame:
    """Garde les colonnes du format commun, dans l'ordre ; une colonne absente est ajoutée vide."""
    return df.select([
        (F.col(nom) if nom in df.columns else F.lit(None)).cast(type_).alias(nom)
        for nom, type_ in COLONNES_PRESTATIONS + COLONNES_TECHNIQUES
    ])


def _nom_fichier() -> Column:
    """Nom du fichier d'origine, extrait du chemin complet conservé en bronze."""
    return F.element_at(F.split(F.col("_fichier_source"), "/"), -1)


def _contenu_brut(colonnes: list[str]) -> Column:
    """La ligne telle que reçue, en JSON, pour la quarantaine."""
    return F.to_json(F.struct(*[F.col(c) for c in colonnes]))


def _date(colonne: str, format_: str) -> Column:
    return F.to_date(F.try_to_timestamp(F.col(colonne), F.lit(format_)))


def _decimal(colonne: str, virgule: bool = False) -> Column:
    texte = f"regexp_replace(`{colonne}`, ',', '.')" if virgule else f"`{colonne}`"
    return F.expr(f"try_cast({texte} AS DECIMAL(12,2))")


def _entier(colonne: str) -> Column:
    # Via double : une quantité lue depuis Excel peut s'écrire « 6.0 »
    return F.expr(f"try_cast(try_cast(`{colonne}` AS DOUBLE) AS INT)")


def _conversion_ko(paires: list[tuple[str, Column]]) -> Column:
    """Vrai si au moins une valeur brute renseignée n'a pas pu être convertie."""
    return reduce(lambda a, b: a | b, [F.col(brut).isNotNull() & converti.isNull() for brut, converti in paires])


# --- RQ-F01 : structure des fichiers ---------------------------------------------------------

def fichiers_non_conformes(bronze: DataFrame, obligatoires: list[str]) -> list[str]:
    """RQ-F01 : fichiers dont une colonne obligatoire est entièrement vide (absente du fichier).

    Le résultat est agrégé par fichier (quelques dizaines de lignes) : collect() est sans risque.
    """
    absentes = [c for c in obligatoires if c not in bronze.columns]
    if absentes:   # colonne absente de TOUS les fichiers : tous non conformes
        return [r["fichier"] for r in bronze.select(_nom_fichier().alias("fichier")).distinct().collect()]
    comptes = bronze.groupBy(_nom_fichier().alias("fichier")).agg(*[F.count(c).alias(c) for c in obligatoires])
    return sorted(r["fichier"] for r in comptes.collect() if any(r[c] == 0 for c in obligatoires))


# --- GestiSanté --------------------------------------------------------------------------------

def traduire_gsa(bronze: DataFrame) -> DataFrame:
    """CSV GestiSanté → format commun (dates JJ/MM/AAAA, décimales à virgule, PHA3313 → PHA_3313)."""
    brutes = [c for c in bronze.columns if not c.startswith("_")]
    date_soins, date_paiement = _date("DT_SOINS", "dd/MM/yyyy"), _date("DT_PAIEMENT", "dd/MM/yyyy")
    nb_actes = _entier("QTE")
    frais, ro, rc = _decimal("FRAIS_REELS", True), _decimal("MT_RO", True), _decimal("MT_RC", True)
    return au_format_commun(bronze.select(
        F.concat_ws("|", F.lit("GSA"), "NUM_DECOMPTE", "CODE_ACTE", "TYPE_MVT").alias("prestation_id"),
        F.lit("GSA").alias("source"),
        F.lit("acte").alias("niveau_detail"),
        F.col("NUM_CONTRAT").alias("contrat_id"),
        F.col("ID_BENEF").alias("beneficiaire_id"),
        F.when(F.trim("ID_PS") != "", F.col("ID_PS")).alias("ps_id"),
        F.col("TYPE_MVT").alias("type_mvt"),
        date_soins.alias("date_soins"),
        date_paiement.alias("date_paiement"),
        F.regexp_replace("CODE_ACTE", r"^([A-Z]+)(\d+)$", "$1_$2").alias("code_acte"),
        nb_actes.alias("nb_actes"),
        frais.alias("frais_reels"), ro.alias("montant_ro"), rc.alias("montant_rc"),
        _nom_fichier().alias("fichier_source"),
        F.concat_ws("|", "NUM_DECOMPTE", "CODE_ACTE").alias("cle"),
        F.col("TOP_TP").alias("top_tp"),
        _conversion_ko([("DT_SOINS", date_soins), ("DT_PAIEMENT", date_paiement), ("QTE", nb_actes),
                        ("FRAIS_REELS", frais), ("MT_RO", ro), ("MT_RC", rc)]).alias("conversion_ko"),
        _contenu_brut(brutes).alias("contenu"),
    ))


# --- OptiTiers ---------------------------------------------------------------------------------

def traduire_opt(bronze: DataFrame, correspondance: DataFrame) -> DataFrame:
    """JSON OptiTiers → format commun. La clé OptiTiers est traduite en identifiant Orsalis ;
    sans correspondance, beneficiaire_id reste vide (orphelin, RQ-L09)."""
    brutes = [c for c in bronze.columns if not c.startswith("_")]
    df = bronze.join(F.broadcast(correspondance.select("beneficiary_key", "beneficiaire_id")),
                     "beneficiary_key", "left")
    date_soins, date_paiement = _date("care_date", "yyyy-MM-dd"), _date("invoice_date", "yyyy-MM-dd")
    frais, ro, rc = _decimal("amount_billed"), _decimal("amount_ss"), _decimal("amount_complementary")
    return au_format_commun(df.select(
        F.concat_ws("|", F.lit("OPT"), "claim_id").alias("prestation_id"),
        F.lit("OPT").alias("source"),
        F.lit("acte").alias("niveau_detail"),
        F.col("contract_number").alias("contrat_id"),
        "beneficiaire_id",
        F.col("provider_id").alias("ps_id"),
        F.lit("P").alias("type_mvt"),
        date_soins.alias("date_soins"),
        date_paiement.alias("date_paiement"),
        F.regexp_replace("act_code", "-", "_").alias("code_acte"),
        F.lit(1).alias("nb_actes"),
        frais.alias("frais_reels"), ro.alias("montant_ro"), rc.alias("montant_rc"),
        _nom_fichier().alias("fichier_source"),
        F.col("claim_id").alias("cle"),
        F.col("status").alias("statut_facture"),
        _conversion_ko([("care_date", date_soins), ("invoice_date", date_paiement), ("amount_billed", frais),
                        ("amount_ss", ro), ("amount_complementary", rc)]).alias("conversion_ko"),
        _contenu_brut(brutes).alias("contenu"),
    ))


# --- Mutualys ----------------------------------------------------------------------------------

def traduire_mut(bronze: DataFrame, correspondance: DataFrame) -> DataFrame:
    """Excel Mutualys (agrégé) → format commun. La famille d'actes est traduite en poste ;
    une tranche d'âge vide devient « inconnu » (RQ-L16)."""
    brutes = [c for c in bronze.columns if not c.startswith("_")]
    df = bronze.join(F.broadcast(correspondance.select("care_family", "poste")), "care_family", "left")
    mois = _entier("care_month").cast("string")
    date_soins = F.to_date(F.try_to_timestamp(mois, F.lit("yyyyMM")))
    nb_actes, nb_consommants = _entier("n_acts"), _entier("n_consumers")
    frais, ro, rc = _decimal("total_expense"), _decimal("ss_reimb"), _decimal("compl_reimb")
    age_vide = F.col("age_band").isNull() | F.trim("age_band").isin("", "nan", "NaN")
    return au_format_commun(df.select(
        F.concat_ws("|", F.lit("MUT"), _nom_fichier(), "contract_ref", mois, "care_family",
                    "age_band", "gender").alias("prestation_id"),
        F.lit("MUT").alias("source"),
        F.lit("agrege").alias("niveau_detail"),
        F.col("contract_ref").alias("contrat_id"),
        F.lit("P").alias("type_mvt"),
        date_soins.alias("date_soins"),
        "poste",
        nb_actes.alias("nb_actes"), nb_consommants.alias("nb_consommants"),
        frais.alias("frais_reels"), ro.alias("montant_ro"), rc.alias("montant_rc"),
        F.when(age_vide, F.lit("inconnu")).otherwise(F.col("age_band")).alias("tranche_age"),
        F.col("gender").alias("sexe"),
        _nom_fichier().alias("fichier_source"),
        F.concat_ws("|", "contract_ref", mois, "care_family").alias("cle"),
        _conversion_ko([("care_month", date_soins), ("n_acts", nb_actes), ("total_expense", frais),
                        ("ss_reimb", ro), ("compl_reimb", rc)]).alias("conversion_ko"),
        _contenu_brut(brutes).alias("contenu"),
    ))