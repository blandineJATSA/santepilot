"""Tests des règles de qualité de la couche silver (docs/05_specification_silver.md)."""
from datetime import date
from decimal import Decimal

import pytest
from pyspark.sql import functions as F

from src.silver.regles import (premiere_regle_enfreinte, rq_l05_soins_apres_paiement,
                               rq_l06_soins_hors_periode, rq_l07_remboursement_superieur_aux_frais,
                               rq_l08_signe_incoherent)


def evaluer(spark, regle, colonnes, valeurs):
    """Applique une règle à une seule ligne et renvoie True si la ligne l'enfreint."""
    ligne = spark.createDataFrame([valeurs], colonnes)
    return ligne.select(regle.alias("enfreinte")).first()["enfreinte"]


# --- RQ-L05 -------------------------------------------------------------------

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


# --- RQ-L06 : valeurs limites de la période -----------------------------------

@pytest.mark.parametrize("date_soins, attendu", [
    (date(2022, 12, 31), True),    # la veille du début
    (date(2023, 1, 1), False),     # premier jour inclus
    (date(2025, 12, 31), False),   # dernier jour inclus
    (date(2026, 1, 1), True),      # le lendemain de la fin
])
def test_rq_l06_periode_bornes_incluses(spark, date_soins, attendu):
    assert evaluer(spark, rq_l06_soins_hors_periode(), ["date_soins"], (date_soins,)) is attendu


# --- RQ-L07 : tolérance d'un centime, en décimal exact -------------------------

@pytest.mark.parametrize("frais, ro, rc, attendu", [
    ("100.00", "70.00", "30.00", False),   # égalité exacte
    ("100.00", "70.00", "30.01", False),   # un centime d'arrondi : toléré
    ("100.00", "70.00", "30.02", True),    # deux centimes : sur-remboursement
    ("10.00", "7.00", "2.00", False),      # reste à charge pour le patient
])
def test_rq_l07_tolere_un_centime_seulement(spark, frais, ro, rc, attendu):
    valeurs = (Decimal(frais), Decimal(ro), Decimal(rc))
    regle = rq_l07_remboursement_superieur_aux_frais()
    assert evaluer(spark, regle, ["frais_reels", "montant_ro", "montant_rc"], valeurs) is attendu


# --- RQ-L08 : signe selon le type de mouvement ---------------------------------

@pytest.mark.parametrize("type_mvt, frais, attendu", [
    ("P", "50.00", False),
    ("P", "0.00", True),
    ("P", "-50.00", True),
    ("R", "-50.00", False),
    ("R", "50.00", True),
])
def test_rq_l08_signe_selon_le_type_de_mouvement(spark, type_mvt, frais, attendu):
    regle = rq_l08_signe_incoherent()
    assert evaluer(spark, regle, ["type_mvt", "frais_reels"], (type_mvt, Decimal(frais))) is attendu


# --- Application ordonnée -------------------------------------------------------

def test_premiere_regle_enfreinte_garde_la_premiere_dans_l_ordre(spark):
    lignes = spark.createDataFrame(
        [("ok", 1, 1), ("deux_regles", -1, -1), ("seconde", 1, -1)],
        ["id", "a", "b"],
    )
    regles = {"REGLE_A": F.col("a") < 0, "REGLE_B": F.col("b") < 0}

    resultat = {r["id"]: r["regle"] for r in premiere_regle_enfreinte(lignes, regles).collect()}
    assert resultat == {"ok": None, "deux_regles": "REGLE_A", "seconde": "REGLE_B"}


def test_premiere_regle_enfreinte_ignore_les_valeurs_manquantes(spark):
    lignes = spark.createDataFrame([("vide", None)], "id string, a int")
    regles = {"REGLE_A": F.col("a") < 0}
    assert premiere_regle_enfreinte(lignes, regles).first()["regle"] is None