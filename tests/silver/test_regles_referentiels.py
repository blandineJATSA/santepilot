"""Tests des règles qui s'appuient sur les référentiels (RQ-L09 à RQ-L15).

Pour aller vite avec Spark, chaque règle est testée sur UN seul DataFrame qui contient
tous les cas ; la colonne `attendu` porte le résultat attendu de chaque ligne.
"""
from datetime import date

from pyspark.sql import functions as F

from src.silver.regles import (rq_l09_beneficiaire_inconnu, rq_l10_contrat_inconnu_ou_mal_gere,
                               rq_l11_beneficiaire_d_un_autre_contrat, rq_l12_acte_inconnu,
                               rq_l13_professionnel_manquant, rq_l14_hors_couverture,
                               rq_l15_soins_avant_naissance)


def ecarts(lignes, regle):
    """Renvoie les cas dont le résultat diffère de l'attendu (liste vide = test réussi)."""
    resultat = lignes.select("cas", "attendu", F.coalesce(regle, F.lit(False)).alias("obtenu"))
    return [(r["cas"], r["attendu"], r["obtenu"]) for r in resultat.collect() if r["attendu"] != r["obtenu"]]


def test_rq_l09_beneficiaire_inconnu(spark):
    lignes = spark.createDataFrame([
        ("connu", "acte", True, False),
        ("inconnu", "acte", None, True),
        ("agregat_mutualys", "agrege", None, False),
    ], "cas string, niveau_detail string, _ref_benef_connu boolean, attendu boolean")
    assert ecarts(lignes, rq_l09_beneficiaire_inconnu()) == []


def test_rq_l10_contrat_inconnu_ou_mal_gere(spark):
    lignes = spark.createDataFrame([
        ("gsa_bien_gere", "GSA", True, "GSA", False),
        ("opt_sur_contrat_gsa", "OPT", True, "GSA", False),
        ("mut_bien_gere", "MUT", True, "MUT", False),
        ("gsa_sur_contrat_mut", "GSA", True, "MUT", True),
        ("contrat_inconnu", "MUT", None, None, True),
    ], "cas string, source string, _ref_contrat_connu boolean, _ref_delegataire_du_contrat string, attendu boolean")
    assert ecarts(lignes, rq_l10_contrat_inconnu_ou_mal_gere()) == []


def test_rq_l11_beneficiaire_d_un_autre_contrat(spark):
    lignes = spark.createDataFrame([
        ("meme_contrat", "acte", "CTR_1", "CTR_1", False),
        ("autre_contrat", "acte", "CTR_1", "CTR_2", True),
        ("beneficiaire_inconnu", "acte", "CTR_1", None, False),   # relève de RQ-L09
    ], "cas string, niveau_detail string, contrat_id string, _ref_contrat_du_beneficiaire string, attendu boolean")
    assert ecarts(lignes, rq_l11_beneficiaire_d_un_autre_contrat()) == []


def test_rq_l12_acte_inconnu(spark):
    lignes = spark.createDataFrame([
        ("acte_connu", "acte", True, "pharmacie", False),
        ("acte_inconnu", "acte", None, None, True),
        ("famille_mutualys_connue", "agrege", None, "optique", False),
        ("famille_mutualys_sans_poste", "agrege", None, None, True),
    ], "cas string, niveau_detail string, _ref_acte_connu boolean, poste string, attendu boolean")
    assert ecarts(lignes, rq_l12_acte_inconnu()) == []


def test_rq_l13_professionnel_manquant(spark):
    lignes = spark.createDataFrame([
        ("pharmacie_avec_ps", "acte", "PHA_3313", "PS_1", True, False),
        ("pharmacie_sans_ps", "acte", "PHA_3313", None, None, True),
        ("pharmacie_ps_inconnu", "acte", "PHA_3313", "PS_X", None, True),
        ("transport_sans_ps", "acte", "TRA_4214", None, None, False),   # vide structurel
    ], "cas string, niveau_detail string, code_acte string, ps_id string, _ref_ps_connu boolean, attendu boolean")
    assert ecarts(lignes, rq_l13_professionnel_manquant()) == []


def test_rq_l14_hors_couverture(spark):
    lignes = spark.createDataFrame([
        ("pendant", "acte", "P", date(2024, 5, 1), date(2024, 1, 1), None, False),
        ("avant_affiliation", "acte", "P", date(2023, 12, 31), date(2024, 1, 1), None, True),
        ("jour_affiliation", "acte", "P", date(2024, 1, 1), date(2024, 1, 1), None, False),
        ("veille_radiation", "acte", "P", date(2024, 6, 29), date(2024, 1, 1), date(2024, 6, 30), False),
        ("jour_radiation", "acte", "P", date(2024, 6, 30), date(2024, 1, 1), date(2024, 6, 30), True),
        ("regularisation_apres", "acte", "R", date(2024, 8, 1), date(2024, 1, 1), date(2024, 6, 30), False),
    ], "cas string, niveau_detail string, type_mvt string, date_soins date, "
       "_ref_date_affiliation date, _ref_date_radiation date, attendu boolean")
    assert ecarts(lignes, rq_l14_hors_couverture()) == []


def test_rq_l15_soins_avant_naissance(spark):
    lignes = spark.createDataFrame([
        ("apres_naissance", "acte", date(2024, 3, 1), 2020, False),
        ("annee_de_naissance", "acte", date(2024, 3, 1), 2024, False),
        ("avant_naissance", "acte", date(2023, 3, 1), 2024, True),
    ], "cas string, niveau_detail string, date_soins date, _ref_annee_naissance int, attendu boolean")
    assert ecarts(lignes, rq_l15_soins_avant_naissance()) == []