"""Tests de la traduction des trois formats de délégataires vers le format commun."""
from datetime import date
from decimal import Decimal

from src.silver.traduction import (COLONNES_PRESTATIONS, COLONNES_TECHNIQUES, fichiers_non_conformes,
                                   traduire_gsa, traduire_mut, traduire_opt)
from tests.silver.outils import creer_df

COLONNES_ATTENDUES = [nom for nom, _ in COLONNES_PRESTATIONS + COLONNES_TECHNIQUES]
SCHEMA_GSA = ("NUM_CONTRAT string, ID_BENEF string, NUM_DECOMPTE string, TYPE_MVT string, DT_SOINS string, "
              "DT_PAIEMENT string, CODE_ACTE string, QTE string, FRAIS_REELS string, BASE_SS string, "
              "MT_RO string, MT_RC string, ID_PS string, TOP_TP string, _fichier_source string")


def ligne_gsa(decompte="DEC1", dt_soins="15/03/2024", id_ps="PS_1", frais="52,38", mt_rc="21,17",
              fichier="/Volumes/x/GSA/gestisante_prestations_202403.csv"):
    return ("CTR_1", "BEN_1", decompte, "P", dt_soins, "20/03/2024", "HON1111", "1",
            frais, "27,46", "20,02", mt_rc, id_ps, "N", fichier)


def test_traduire_gsa_produit_le_format_commun(spark):
    bronze = creer_df(spark, [ligne_gsa(), ligne_gsa("DEC2", dt_soins="date inconnue", id_ps=None)], SCHEMA_GSA)
    resultat = {r["cle"]: r for r in traduire_gsa(bronze).collect()}

    assert traduire_gsa(bronze).columns == COLONNES_ATTENDUES
    ok = resultat["DEC1|HON1111"]
    assert ok["prestation_id"] == "GSA|DEC1|HON1111|P"
    assert ok["date_soins"] == date(2024, 3, 15)
    assert ok["code_acte"] == "HON_1111"
    assert ok["frais_reels"] == Decimal("52.38")
    assert ok["fichier_source"] == "gestisante_prestations_202403.csv"
    assert ok["conversion_ko"] is False
    ko = resultat["DEC2|HON1111"]                       # date illisible
    assert ko["date_soins"] is None and ko["conversion_ko"] is True
    assert ko["ps_id"] is None


def test_fichiers_non_conformes_repere_une_colonne_absente(spark):
    bronze = creer_df(spark, [
        ligne_gsa(fichier="/v/GSA/bon.csv"),
        ligne_gsa("DEC2", mt_rc=None, fichier="/v/GSA/mauvais.csv"),   # MT_RC vide sur tout le fichier
        ligne_gsa("DEC3", id_ps=None, fichier="/v/GSA/sans_ps.csv"),   # ID_PS est facultatif
    ], SCHEMA_GSA)
    obligatoires = ["NUM_DECOMPTE", "MT_RC"]
    assert fichiers_non_conformes(bronze, obligatoires) == ["mauvais.csv"]


def test_traduire_opt_traduit_la_cle_et_garde_les_orphelins(spark):
    bronze = creer_df(spark, [
        ("CLM1", "CTR_1", "OT-AAA", "PS_9", "2024-05-02", "2024-05-04", "OPT-3504", "120.50", "6.00",
         "100.00", "false", "ACCEPTED", "/v/OPT/optitiers_2024-05.jsonl"),
        ("CLM2", "CTR_1", "OT-ZZZ", "PS_9", "2024-05-02", "2024-05-04", "DEN-1401", "80.00", "50.00",
         "30.00", "true", "REJECTED", "/v/OPT/optitiers_2024-05.jsonl"),
    ], "claim_id string, contract_number string, beneficiary_key string, provider_id string, care_date string, "
       "invoice_date string, act_code string, amount_billed string, amount_ss string, "
       "amount_complementary string, basket_100 string, status string, _fichier_source string")
    correspondance = creer_df(spark, [("OT-AAA", "BEN_7")], "beneficiary_key string, beneficiaire_id string")

    resultat = {r["cle"]: r for r in traduire_opt(bronze, correspondance).collect()}
    assert resultat["CLM1"]["beneficiaire_id"] == "BEN_7"
    assert resultat["CLM1"]["code_acte"] == "OPT_3504"
    assert resultat["CLM1"]["date_paiement"] == date(2024, 5, 4)
    assert resultat["CLM1"]["montant_rc"] == Decimal("100.00")
    assert resultat["CLM2"]["beneficiaire_id"] is None          # orphelin : gardé, signalé plus loin
    assert resultat["CLM2"]["statut_facture"] == "REJECTED"


def test_traduire_mut_traduit_la_famille_et_la_tranche_d_age(spark):
    bronze = creer_df(spark, [
        ("CTR_5", "202401", "OPTICAL", "20-39", "F", "6", "2", "480.10", "20.00", "300.00", "/v/MUT/mutualys_T1_2024.xlsx"),
        ("CTR_5", "202402", "PHARMACY", None, "M", "4.0", "1", "44.83", "26.90", "17.93", "/v/MUT/mutualys_T1_2024.xlsx"),
    ], "contract_ref string, care_month string, care_family string, age_band string, gender string, "
       "n_acts string, n_consumers string, total_expense string, ss_reimb string, compl_reimb string, "
       "_fichier_source string")
    correspondance = creer_df(spark, [("OPTICAL", "optique"), ("PHARMACY", "pharmacie")],
                              "care_family string, poste string")

    resultat = {r["poste"]: r for r in traduire_mut(bronze, correspondance).collect()}
    optique, pharmacie = resultat["optique"], resultat["pharmacie"]
    assert optique["date_soins"] == date(2024, 1, 1)             # premier jour du mois de soins
    assert optique["niveau_detail"] == "agrege" and optique["beneficiaire_id"] is None
    assert optique["nb_actes"] == 6 and optique["nb_consommants"] == 2
    assert pharmacie["nb_actes"] == 4                            # « 4.0 » lu depuis Excel
    assert pharmacie["tranche_age"] == "inconnu"
    assert pharmacie["conversion_ko"] is False