"""Test de bout en bout du pipeline silver.

Un petit jeu de données contient UN exemple de chaque situation de la spécification ;
le test vérifie que chaque ligne arrive au bon endroit, avec la bonne règle.
"""
from src.silver.pipeline import EntreesSilver, transformer_silver
from tests.silver.outils import creer_df

SCHEMA_GSA = ("NUM_CONTRAT string, ID_BENEF string, NUM_DECOMPTE string, TYPE_MVT string, DT_SOINS string, "
              "DT_PAIEMENT string, CODE_ACTE string, QTE string, FRAIS_REELS string, BASE_SS string, "
              "MT_RO string, MT_RC string, ID_PS string, TOP_TP string, MONTANT_RC string, _fichier_source string")
SCHEMA_OPT = ("claim_id string, contract_number string, beneficiary_key string, provider_id string, "
              "care_date string, invoice_date string, act_code string, amount_billed string, amount_ss string, "
              "amount_complementary string, basket_100 string, status string, _fichier_source string")
SCHEMA_MUT = ("contract_ref string, care_month string, care_family string, age_band string, gender string, "
              "n_acts string, n_consumers string, total_expense string, ss_reimb string, compl_reimb string, "
              "_fichier_source string")
BON, MAUVAIS = "/v/GSA/gsa_bon.csv", "/v/GSA/gsa_mauvais.csv"


def gsa(decompte, benef="BEN_1", soins="15/03/2024", paiement="20/03/2024", code="HON1111", ps="PS_1",
        frais="52,38", ro="20,02", rc="21,17", tp="N", mt_rc_renomme=None, fichier=BON):
    mt_rc = None if mt_rc_renomme else rc
    return ("CTR_1", benef, decompte, "P", soins, paiement, code, "1", frais, frais, ro, mt_rc, ps, tp,
            mt_rc_renomme, fichier)


def construire_entrees(spark) -> EntreesSilver:
    lignes_gsa = [
        gsa("DEC1"),                                                    # valide
        gsa("DEC1"),                                                    # doublon identique  → RQ-L03
        gsa("DEC2", soins="25/03/2024"),                                # soin après paiement → RQ-L05
        gsa("DEC3", soins="02/05/2024", paiement="10/05/2024", code="OPT3504", ps="PS_2",
            frais="120,50", ro="6,00", rc="100,00", tp="O"),            # aussi chez OPT      → RQ-S01
        gsa("DEC5", benef="BEN_2", soins="15/06/2023", paiement="20/06/2023"),  # avant naissance → alerte RQ-L15
        gsa("DEC9", mt_rc_renomme="10,00", fichier=MAUVAIS),            # structure invalide  → RQ-F01
    ]
    lignes_opt = [
        ("CLM1", "CTR_1", "OT-A", "PS_2", "2024-05-02", "2024-05-04", "OPT-3504", "120.50", "6.00", "100.00",
         "false", "ACCEPTED", "/v/OPT/opt.jsonl"),                      # valide (jumelle de DEC3)
        ("CLM2", "CTR_1", "OT-A", "PS_2", "2024-05-02", "2024-05-09", "OPT-3504", "120.50", "6.00", "100.00",
         "false", "REJECTED", "/v/OPT/opt.jsonl"),                      # rejetée par OPT     → RQ-S02
        ("CLM3", "CTR_1", "OT-Z", "PS_2", "2024-05-02", "2024-05-04", "OPT-3504", "90.00", "5.00", "60.00",
         "false", "ACCEPTED", "/v/OPT/opt.jsonl"),                      # clé orpheline       → RQ-L09
    ]
    lignes_mut = [
        ("CTR_2", "202401", "OPTICAL", None, "F", "6", "2", "480.10", "20.00", "300.00",
         "/v/MUT/mut_T1.xlsx"),                                         # valide, âge inconnu → alerte RQ-L16
    ]
    return EntreesSilver(
        gsa=creer_df(spark, lignes_gsa, SCHEMA_GSA),
        opt=creer_df(spark, lignes_opt, SCHEMA_OPT),
        mut=creer_df(spark, lignes_mut, SCHEMA_MUT),
        correspondance_opt=creer_df(spark, [("OT-A", "BEN_1")], "beneficiary_key string, beneficiaire_id string"),
        correspondance_mut=creer_df(spark, [("OPTICAL", "optique")], "care_family string, poste string"),
        beneficiaires=creer_df(spark, [("BEN_1", "CTR_1", "2023-01-01", None, "1980"),
                                       ("BEN_2", "CTR_1", "2023-01-01", None, "2024")],
                               "beneficiaire_id string, contrat_id string, date_affiliation string, "
                               "date_radiation string, annee_naissance string"),
        contrats=creer_df(spark, [("CTR_1", "GSA"), ("CTR_2", "MUT")], "contrat_id string, delegataire_gestion string"),
        actes=creer_df(spark, [("HON_1111", "soins_courants"), ("OPT_3504", "optique")], "code_acte string, poste string"),
        professionnels=creer_df(spark, [("PS_1",), ("PS_2",)], "ps_id string"),
        journal_livraisons=creer_df(spark, [("GSA", "gsa_bon.csv", "2024-03-31", "2024-04-05"),
                                            ("MUT", "mut_T1.xlsx", "2024-03-31", "2024-07-31")],
                                    "delegataire string, fichier string, fin_periode string, date_reception string"),
    )


def test_pipeline_range_chaque_ligne_au_bon_endroit(spark):
    silver = transformer_silver(construire_entrees(spark))

    prestations = {r["prestation_id"] for r in silver["prestations"].collect()}
    assert prestations == {"GSA|DEC1|HON1111|P", "GSA|DEC5|HON1111|P", "OPT|CLM1",
                           "MUT|mut_T1.xlsx|CTR_2|202401|OPTICAL|F"}

    quarantaine = sorted((r["source"], r["regle"], r["categorie"], r["cle"]) for r in silver["quarantaine"].collect())
    assert quarantaine == sorted([
        ("GSA", "RQ-F01", "BLOQUANT", "gsa_mauvais.csv"),
        ("GSA", "RQ-L03", "DOUBLON", "DEC1|HON1111"),
        ("GSA", "RQ-L05", "REJET", "DEC2|HON1111"),
        ("GSA", "RQ-S01", "RECOUVREMENT", "DEC3|OPT3504"),
        ("OPT", "RQ-S02", "FACTURE_REJETEE", "CLM2"),
        ("OPT", "RQ-L09", "REJET", "CLM3"),
    ])

    alertes = sorted((r["prestation_id"], r["regle"]) for r in silver["alertes"].collect())
    assert alertes == [("GSA|DEC5|HON1111|P", "RQ-L15"), ("MUT|mut_T1.xlsx|CTR_2|202401|OPTICAL|F", "RQ-L16")]

    livraisons = {r["fichier"]: r["statut"] for r in silver["dq_resultats"].where("regle = 'RQ-F02'").collect()}
    assert livraisons == {"gsa_bon.csv": "OK", "mut_T1.xlsx": "ALERTE"}


def test_pipeline_ne_perd_aucune_ligne(spark):
    """Chaque ligne reçue est soit publiée, soit en quarantaine (contrôle de conservation)."""
    entrees = construire_entrees(spark)
    silver = transformer_silver(entrees)
    recues = entrees.gsa.count() + entrees.opt.count() + entrees.mut.count()
    assert silver["prestations"].count() + silver["quarantaine"].count() == recues