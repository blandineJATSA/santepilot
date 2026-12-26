"""Enrichissement des prestations avec les référentiels Orsalis.

Les règles RQ-L09 à RQ-L15 ont besoin d'informations absentes des fichiers des délégataires
(contrat du bénéficiaire, dates de couverture, délégataire du contrat…). On les ajoute ici,
une seule fois, par des jointures à gauche : une prestation sans correspondance garde
des colonnes vides, que les règles détectent ensuite.

Les colonnes techniques ajoutées commencent par `_ref_` ; elles ne sont pas publiées en silver.
"""
from pyspark.sql import DataFrame
from pyspark.sql import functions as F


def enrichir_avec_referentiels(prestations: DataFrame, beneficiaires: DataFrame, contrats: DataFrame,
                               actes: DataFrame, professionnels: DataFrame) -> DataFrame:
    """Ajoute aux prestations les colonnes de référence utilisées par les règles.

    Les référentiels sont petits : ils sont diffusés à chaque machine (broadcast),
    ce qui évite de redistribuer les prestations.
    """
    ref_benef = beneficiaires.select(
        "beneficiaire_id",
        F.lit(True).alias("_ref_benef_connu"),
        F.col("contrat_id").alias("_ref_contrat_du_beneficiaire"),
        F.col("date_affiliation").alias("_ref_date_affiliation"),
        F.col("date_radiation").alias("_ref_date_radiation"),
        F.col("annee_naissance").alias("_ref_annee_naissance"),
    )
    ref_contrats = contrats.select(
        "contrat_id",
        F.lit(True).alias("_ref_contrat_connu"),
        F.col("delegataire_gestion").alias("_ref_delegataire_du_contrat"),
    )
    ref_actes = actes.select(
        "code_acte",
        F.lit(True).alias("_ref_acte_connu"),
        F.col("poste").alias("_ref_poste"),
    )
    ref_ps = professionnels.select("ps_id", F.lit(True).alias("_ref_ps_connu"))

    return (prestations
            .join(F.broadcast(ref_benef), "beneficiaire_id", "left")
            .join(F.broadcast(ref_contrats), "contrat_id", "left")
            .join(F.broadcast(ref_actes), "code_acte", "left")
            .join(F.broadcast(ref_ps), "ps_id", "left"))