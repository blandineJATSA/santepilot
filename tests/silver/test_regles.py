"""Tests des règles de qualité sur les valeurs d'une ligne (RQ-L05 à RQ-L08)
et de leur application ordonnée. Spécification : docs/05_specification_silver.md.
"""
from datetime import date
from decimal import Decimal

from pyspark.sql import functions as F

from src.silver.regles import (premiere_regle_enfreinte, rq_l01_conversion_impossible,
                               rq_l02_valeur_non_permise, rq_l05_soins_apres_paiement,
                               rq_l06_soins_hors_periode, rq_l07_remboursement_superieur_aux_frais,
                               rq_l08_signe_incoherent)
from tests.silver.outils import creer_df, ecarts

D = Decimal  # écriture plus courte des montants


def test_rq_l01_conversion_impossible(spark):
    lignes = creer_df(spark, [("convertie", False, False), ("echec", True, True)],
                      "cas string, conversion_ko boolean, attendu boolean")
    assert ecarts(lignes, rq_l01_conversion_impossible()) == []


def test_rq_l02_valeurs_permises(spark):
    lignes = creer_df(spark, [
        ("paiement", "P", None, False),
        ("regularisation", "R", "F", False),
        ("type_inconnu", "X", None, True),
        ("sexe_inconnu", "P", "Z", True),
    ], "cas string, type_mvt string, sexe string, attendu boolean")
    assert ecarts(lignes, rq_l02_valeur_non_permise()) == []


def test_rq_l05_soins_apres_paiement(spark):
    lignes = creer_df(spark, [
        ("avant", date(2024, 1, 10), date(2024, 1, 20), False),
        ("apres", date(2024, 1, 25), date(2024, 1, 20), True),
        ("meme_jour", date(2024, 1, 20), date(2024, 1, 20), False),   # cas limite
    ], "cas string, date_soins date, date_paiement date, attendu boolean")
    assert ecarts(lignes, rq_l05_soins_apres_paiement()) == []


def test_rq_l06_periode_bornes_incluses(spark):
    lignes = creer_df(spark, [
        ("veille_du_debut", date(2022, 12, 31), True),
        ("premier_jour", date(2023, 1, 1), False),
        ("dernier_jour", date(2025, 12, 31), False),
        ("lendemain_de_la_fin", date(2026, 1, 1), True),
    ], "cas string, date_soins date, attendu boolean")
    assert ecarts(lignes, rq_l06_soins_hors_periode()) == []


def test_rq_l07_tolere_un_centime_seulement(spark):
    lignes = creer_df(spark, [
        ("egalite_exacte", D("100.00"), D("70.00"), D("30.00"), False),
        ("un_centime_d_arrondi", D("100.00"), D("70.00"), D("30.01"), False),
        ("deux_centimes", D("100.00"), D("70.00"), D("30.02"), True),
        ("reste_a_charge_patient", D("10.00"), D("7.00"), D("2.00"), False),
        ("regularisation_normale", D("-100.00"), D("-70.00"), D("-20.00"), False),
        ("regularisation_sur_remboursee", D("-100.00"), D("-70.00"), D("-30.02"), True),
    ], "cas string, frais_reels decimal(12,2), montant_ro decimal(12,2), montant_rc decimal(12,2), attendu boolean")
    assert ecarts(lignes, rq_l07_remboursement_superieur_aux_frais()) == []


def test_rq_l08_signe_selon_le_type_de_mouvement(spark):
    lignes = creer_df(spark, [
        ("paiement_positif", "P", D("50.00"), False),
        ("paiement_nul", "P", D("0.00"), True),
        ("paiement_negatif", "P", D("-50.00"), True),
        ("regularisation_negative", "R", D("-50.00"), False),
        ("regularisation_positive", "R", D("50.00"), True),
    ], "cas string, type_mvt string, frais_reels decimal(12,2), attendu boolean")
    assert ecarts(lignes, rq_l08_signe_incoherent()) == []


def test_premiere_regle_enfreinte_garde_la_premiere_dans_l_ordre(spark):
    lignes = creer_df(spark, [("ok", 1, 1), ("deux_regles", -1, -1), ("seconde", 1, -1)],
                      "id string, a int, b int")
    regles = {"REGLE_A": F.col("a") < 0, "REGLE_B": F.col("b") < 0}

    resultat = {r["id"]: r["regle"] for r in premiere_regle_enfreinte(lignes, regles).collect()}
    assert resultat == {"ok": None, "deux_regles": "REGLE_A", "seconde": "REGLE_B"}


def test_premiere_regle_enfreinte_ignore_les_valeurs_manquantes(spark):
    lignes = creer_df(spark, [("vide", None)], "id string, a int")
    regles = {"REGLE_A": F.col("a") < 0}
    assert premiere_regle_enfreinte(lignes, regles).first()["regle"] is None