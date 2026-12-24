"""Règles de qualité de la couche silver.

Chaque règle renvoie une expression qui vaut True quand une ligne ENFREINT la règle.
Les identifiants RQ-… renvoient au catalogue de docs/05_specification_silver.md.
"""
from pyspark.sql import Column, DataFrame
from pyspark.sql import functions as F


def rq_l05_soins_apres_paiement() -> Column:
    """RQ-L05 : la date de soins est postérieure à la date de paiement."""
    return F.col("date_soins") > F.col("date_paiement")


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