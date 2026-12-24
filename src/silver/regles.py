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
    """RQ-L07 : RO + RC dépasse les frais réels de plus que la tolérance d'arrondi."""
    ecart = F.col("montant_ro") + F.col("montant_rc") - F.col("frais_reels")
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