"""Règles de qualité de la couche silver.

Chaque règle renvoie une expression qui vaut True quand une ligne ENFREINT la règle.
Les identifiants RQ-… renvoient au catalogue de docs/05_specification_silver.md.
Les règles s'appliquent aux lignes déjà traduites dans le format commun.
"""
from decimal import Decimal

from pyspark.sql import Column, DataFrame
from pyspark.sql import functions as F

DEBUT_PERIODE = "2023-01-01"
FIN_PERIODE = "2025-12-31"
TOLERANCE_ARRONDI = Decimal("0.01")  # décimal exact : jamais de comparaison en flottant


def rq_l05_soins_apres_paiement() -> Column:
    """RQ-L05 : la date de soins est postérieure à la date de paiement."""
    return F.col("date_soins") > F.col("date_paiement")


def rq_l06_soins_hors_periode(debut: str = DEBUT_PERIODE, fin: str = FIN_PERIODE) -> Column:
    """RQ-L06 : la date de soins sort de la période couverte (bornes incluses)."""
    return ~F.col("date_soins").between(F.lit(debut).cast("date"), F.lit(fin).cast("date"))


def rq_l07_remboursement_superieur_aux_frais(tolerance: Decimal = TOLERANCE_ARRONDI) -> Column:
    """RQ-L07 : RO + RC dépasse les frais réels de plus que la tolérance d'arrondi.

    Comparaison en valeur absolue : une régularisation R a des montants négatifs.
    """
    ecart = F.abs(F.col("montant_ro") + F.col("montant_rc")) - F.abs(F.col("frais_reels"))
    return ecart > F.lit(tolerance)


def rq_l08_signe_incoherent() -> Column:
    """RQ-L08 : un paiement P doit avoir des frais positifs, une régularisation R des frais négatifs."""
    paiement = F.col("type_mvt") == "P"
    return (paiement & (F.col("frais_reels") <= 0)) | (~paiement & (F.col("frais_reels") >= 0))


def premiere_regle_enfreinte(df: DataFrame, regles: dict[str, Column]) -> DataFrame:
    """Ajoute la colonne `regle` : l'identifiant de la première règle enfreinte, dans l'ordre
    du dictionnaire, ou null si la ligne les respecte toutes.

    Une condition qui vaut null (valeur manquante) n'est pas considérée comme enfreinte :
    les valeurs manquantes relèvent de RQ-L01.
    """
    regle = F.lit(None).cast("string")
    for identifiant, condition in reversed(list(regles.items())):
        regle = F.when(F.coalesce(condition, F.lit(False)), F.lit(identifiant)).otherwise(regle)
    return df.withColumn("regle", regle)


# --- Règles qui s'appuient sur les référentiels (colonnes `_ref_` de enrichissement.py) ---

# Familles d'actes pour lesquelles le professionnel est obligatoire (exploration Q4)
FAMILLES_AVEC_PROFESSIONNEL = ["HON", "IMG", "PHA", "DEN", "OPT", "AUD", "HOS"]


def _au_niveau_acte() -> Column:
    """Les règles sur le bénéficiaire et l'acte ne concernent pas les agrégats Mutualys."""
    return F.col("niveau_detail") == "acte"


def rq_l09_beneficiaire_inconnu() -> Column:
    """RQ-L09 : le bénéficiaire est absent du référentiel (ou la clé OptiTiers sans correspondance)."""
    return _au_niveau_acte() & F.col("_ref_benef_connu").isNull()


def rq_l10_contrat_inconnu_ou_mal_gere() -> Column:
    """RQ-L10 : le contrat est inconnu, ou n'est pas géré par le délégataire attendu.

    OptiTiers facture le tiers payant de contrats gérés par GestiSanté.
    """
    attendu = F.when(F.col("source") == "MUT", "MUT").otherwise("GSA")
    return F.col("_ref_contrat_connu").isNull() | (F.col("_ref_delegataire_du_contrat") != attendu)


def rq_l11_beneficiaire_d_un_autre_contrat() -> Column:
    """RQ-L11 : le bénéficiaire est rattaché à un autre contrat que celui de la ligne."""
    return _au_niveau_acte() & (F.col("_ref_contrat_du_beneficiaire") != F.col("contrat_id"))


def rq_l12_acte_inconnu() -> Column:
    """RQ-L12 : l'acte est absent du référentiel ; pour Mutualys, la famille n'a pas de poste."""
    return F.when(_au_niveau_acte(), F.col("_ref_acte_connu").isNull()).otherwise(F.col("poste").isNull())


def rq_l13_professionnel_manquant() -> Column:
    """RQ-L13 : le professionnel est absent ou inconnu pour une famille qui l'exige."""
    famille = F.split(F.col("code_acte"), "_").getItem(0)
    return (_au_niveau_acte() & famille.isin(FAMILLES_AVEC_PROFESSIONNEL)
            & (F.col("ps_id").isNull() | F.col("_ref_ps_connu").isNull()))


def rq_l14_hors_couverture() -> Column:
    """RQ-L14 : un paiement P a lieu avant l'affiliation ou à partir de la radiation."""
    avant = F.col("date_soins") < F.col("_ref_date_affiliation")
    apres = F.col("_ref_date_radiation").isNotNull() & (F.col("date_soins") >= F.col("_ref_date_radiation"))
    return _au_niveau_acte() & (F.col("type_mvt") == "P") & (avant | apres)


def rq_l15_soins_avant_naissance() -> Column:
    """RQ-L15 (alerte) : la date de soins est antérieure à l'année de naissance du bénéficiaire."""
    return _au_niveau_acte() & (F.year("date_soins") < F.col("_ref_annee_naissance"))


# --- Règles de traduction et catalogues -------------------------------------------------------

def rq_l01_conversion_impossible() -> Column:
    """RQ-L01 : une date, une quantité ou un montant n'a pas pu être converti (voir traduction.py)."""
    return F.col("conversion_ko")


def rq_l02_valeur_non_permise() -> Column:
    """RQ-L02 : une valeur codée n'est pas dans la liste permise (type de mouvement, sexe)."""
    type_invalide = ~F.col("type_mvt").isin("P", "R")
    sexe_invalide = F.col("sexe").isNotNull() & ~F.col("sexe").isin("F", "M")
    return type_invalide | sexe_invalide


def rq_l16_tranche_age_inconnue() -> Column:
    """RQ-L16 (alerte) : la tranche d'âge transmise par Mutualys est vide."""
    return F.col("tranche_age") == "inconnu"


def regles_de_rejet() -> dict[str, Column]:
    """Règles de rejet, dans l'ordre du catalogue : la première enfreinte donne le motif."""
    return {
        "RQ-L01": rq_l01_conversion_impossible(),
        "RQ-L02": rq_l02_valeur_non_permise(),
        "RQ-L05": rq_l05_soins_apres_paiement(),
        "RQ-L06": rq_l06_soins_hors_periode(),
        "RQ-L07": rq_l07_remboursement_superieur_aux_frais(),
        "RQ-L08": rq_l08_signe_incoherent(),
        "RQ-L09": rq_l09_beneficiaire_inconnu(),
        "RQ-L10": rq_l10_contrat_inconnu_ou_mal_gere(),
        "RQ-L11": rq_l11_beneficiaire_d_un_autre_contrat(),
        "RQ-L12": rq_l12_acte_inconnu(),
        "RQ-L13": rq_l13_professionnel_manquant(),
        "RQ-L14": rq_l14_hors_couverture(),
    }


def regles_d_alerte() -> dict[str, Column]:
    """Règles d'alerte : la ligne est conservée, mais signalée (une ligne peut avoir plusieurs alertes)."""
    return {
        "RQ-L15": rq_l15_soins_avant_naissance(),
        "RQ-L16": rq_l16_tranche_age_inconnue(),
    }