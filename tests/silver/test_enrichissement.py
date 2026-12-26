"""Tests de l'enrichissement des prestations par les référentiels Orsalis."""
from datetime import date

from src.silver.enrichissement import enrichir_avec_referentiels
from tests.silver.outils import creer_df


def test_enrichissement_garde_chaque_prestation_une_fois(spark):
    prestations = creer_df(spark, [
        ("P1", "BEN_1", "CTR_1", "PHA_3313", "PS_1"),
        ("P2", "BEN_X", "CTR_9", "XXX_0000", None),     # rien de connu
    ], "prestation_id string, beneficiaire_id string, contrat_id string, code_acte string, ps_id string")
    beneficiaires = creer_df(spark, [("BEN_1", "CTR_1", date(2023, 1, 1), None, 1980)],
        "beneficiaire_id string, contrat_id string, date_affiliation date, date_radiation date, annee_naissance int")
    contrats = creer_df(spark, [("CTR_1", "GSA")], "contrat_id string, delegataire_gestion string")
    actes = creer_df(spark, [("PHA_3313", "pharmacie")], "code_acte string, poste string")
    professionnels = creer_df(spark, [("PS_1",)], "ps_id string")

    resultat = {r["prestation_id"]: r for r in
                enrichir_avec_referentiels(prestations, beneficiaires, contrats, actes, professionnels).collect()}

    assert set(resultat) == {"P1", "P2"}                     # aucune ligne perdue ni dupliquée
    assert resultat["P1"]["_ref_benef_connu"] is True
    assert resultat["P1"]["_ref_delegataire_du_contrat"] == "GSA"
    assert resultat["P1"]["_ref_annee_naissance"] == 1980
    assert resultat["P2"]["_ref_benef_connu"] is None        # inconnu : colonne vide, pas d'erreur
    assert resultat["P2"]["_ref_acte_connu"] is None