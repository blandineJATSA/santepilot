"""Tests des règles de qualité de la couche silver (docs/05_specification_silver.md)."""
from datetime import date

from pyspark.sql import functions as F

from src.silver.regles import premiere_regle_enfreinte, rq_l05_soins_apres_paiement


def test_rq_l05_detecte_un_soin_date_apres_le_paiement(spark):
    lignes = spark.createDataFrame(
        [("avant", date(2024, 1, 10), date(2024, 1, 20)),
         ("apres", date(2024, 1, 25), date(2024, 1, 20)),
         ("meme_jour", date(2024, 1, 20), date(2024, 1, 20))],
        ["id", "date_soins", "date_paiement"],
    )
    resultat = {r["id"]: r["enfreinte"]
                for r in lignes.select("id", rq_l05_soins_apres_paiement().alias("enfreinte")).collect()}
    assert resultat == {"avant": False, "apres": True, "meme_jour": False}


def test_premiere_regle_enfreinte_garde_la_premiere_dans_l_ordre(spark):
    lignes = spark.createDataFrame(
        [("ok", 1, 1), ("deux_regles", -1, -1), ("seconde", 1, -1)],
        ["id", "a", "b"],
    )
    regles = {"REGLE_A": F.col("a") < 0, "REGLE_B": F.col("b") < 0}

    resultat = {r["id"]: r["regle"] for r in premiere_regle_enfreinte(lignes, regles).collect()}
    assert resultat == {"ok": None, "deux_regles": "REGLE_A", "seconde": "REGLE_B"}