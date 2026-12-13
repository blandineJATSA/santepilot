"""Tests du générateur : chaque test vérifie une règle métier sur un petit portefeuille."""
import numpy as np
import pandas as pd
import pytest

from src.generateur import config
from src.generateur.__main__ import router_vers_delegataires
from src.generateur.calibration import calibrer_actes, calibrer_volume
from src.generateur.consommation import (attribuer_professionnels, calculer_part_complementaire, generer_lignes,
                                         periodes_de_couverture)
from src.generateur.portefeuille import (generer_beneficiaires, generer_contrats, generer_entreprises,
                                         generer_professionnels)
from src.generateur.referentiels import construire_referentiel_actes, table_garanties
from src.generateur.tarification import calculer_cotisations, mois_couverts, tarifer_contrats

ACTES = [
    (1110, "CONSULTATION MEDECINE GENERALE", "Soins courants", "Honoraires médicaux", 500, 30, 0.7, 1),
    (1103, "AVIS PONCTUEL DE CONSULTANT", "Soins courants", "Honoraires médicaux", 100, 55, 0.7, 0.9),
    (3211, "ACTES DE BIOLOGIE", "Soins courants", "Analyses", 1000, 37, 0.7, 1),
    (3313, "PHARMACIE 65%", "Soins courants", "Pharmacie", 5000, 8, 0.6, 1),
    (2111, "FRAIS D HEBERGEMENT EN GHS", "Hospitalisation", "Séjours", 50, 262, 0.9, 1),
    (1401, "PROTHESE FIXE RAC 0", "Dentaire", "Dentaire", 30, 290, 0.6, 0.8),
    (1470, "ENDODONTIE", "Dentaire", "Dentaire", 100, 80, 0.7, 1),
    (3504, "VERRE DE CLASSE B", "Optique", "Optique", 60, 113, 0.02, 0.05),
    (3588, "PROTHESE AUDITIVE PANIER 2", "Aides auditives", "Aides auditives", 10, 947, 0.25, 0.4),
]


@pytest.fixture
def calibration():
    actes = pd.DataFrame(ACTES, columns=["PRS_NAT", "libelle", "poste", "sous_poste", "quantite",
                                         "cout_moyen_acte", "taux_ro", "ratio_base"])
    par_sous_poste = actes.groupby(["poste", "sous_poste"], as_index=False)["quantite"].sum()
    profil = pd.DataFrame([
        {"tranche_age": t, "sexe": s, "poste": r.poste, "sous_poste": r.sous_poste, "quantite": r.quantite}
        for t in config.INDICE_CONSOMMATION_AGE for s in (1, 2) for r in par_sous_poste.itertuples()
    ])
    return construire_referentiel_actes(actes), profil


@pytest.fixture
def portefeuille(monkeypatch, calibration):
    monkeypatch.setattr(config, "NB_ENTREPRISES", 30)
    monkeypatch.setattr(config, "NB_CONTRATS", 60)
    monkeypatch.setattr(config, "NB_BENEFICIAIRES", 1_500)
    ref_actes, profil = calibration
    rng = np.random.default_rng(1)
    entreprises = generer_entreprises(rng)
    contrats = generer_contrats(rng, entreprises)
    beneficiaires = generer_beneficiaires(rng, entreprises, contrats)
    professionnels = generer_professionnels(rng)
    couverture = periodes_de_couverture(beneficiaires)
    lignes = generer_lignes(rng, couverture, ref_actes, profil, 60.0)
    departement = contrats.merge(entreprises, on="entreprise_id").set_index("contrat_id")["departement"]
    lignes = attribuer_professionnels(rng, lignes, professionnels, departement)
    lignes = calculer_part_complementaire(lignes, contrats, table_garanties())
    return {"rng": rng, "entreprises": entreprises, "contrats": contrats, "beneficiaires": beneficiaires,
            "couverture": couverture, "lignes": lignes}


def test_identifiants_uniques(portefeuille):
    assert portefeuille["entreprises"]["entreprise_id"].is_unique
    assert portefeuille["contrats"]["contrat_id"].is_unique
    assert portefeuille["beneficiaires"]["beneficiaire_id"].is_unique


def test_chaque_entreprise_a_un_contrat(portefeuille):
    assert set(portefeuille["entreprises"]["entreprise_id"]) == set(portefeuille["contrats"]["entreprise_id"])


def test_ayants_droit_dans_le_contrat_de_l_assure(portefeuille):
    benef = portefeuille["beneficiaires"]
    contrat_assure = benef.set_index("beneficiaire_id")["contrat_id"]
    assert (benef["assure_principal_id"].map(contrat_assure) == benef["contrat_id"]).all()
    assert (benef.loc[benef["lien"] == "assure", "assure_principal_id"]
            == benef.loc[benef["lien"] == "assure", "beneficiaire_id"]).all()


def test_soins_pendant_la_couverture(portefeuille):
    lignes = portefeuille["lignes"].merge(portefeuille["couverture"][["beneficiaire_id", "debut", "fin"]],
                                          on="beneficiaire_id")
    assert lignes["date_soins"].between(lignes["debut"], lignes["fin"]).all()


def test_montants_coherents(portefeuille):
    lignes = portefeuille["lignes"]
    assert (lignes["montant_rc"] >= 0).all()
    assert (lignes["montant_ro"] + lignes["montant_rc"] <= lignes["frais_reels"] + 0.02).all()


def test_panier_100_sante_sans_reste_a_charge(portefeuille):
    lignes = portefeuille["lignes"]
    cent = lignes[lignes["panier_100_sante"]]
    assert len(cent) > 0
    reste = cent["frais_reels"] - cent["montant_ro"] - cent["montant_rc"]
    assert (reste.abs() <= 0.02).all()


def test_forfait_optique_respecte(portefeuille):
    lignes = portefeuille["lignes"]
    optique = lignes[lignes["poste"] == "optique"].copy()
    optique["fenetre"] = (optique["date_soins"].dt.year - 2023) // 2
    total = optique.groupby(["beneficiaire_id", "fenetre", "niveau_garantie"])["montant_rc"].sum().reset_index()
    plafond = total["niveau_garantie"].map({n: g["optique"][1] for n, g in config.GARANTIES.items()})
    assert (total["montant_rc"] <= plafond + 0.02).all()


def test_tarification_vise_le_sp(portefeuille):
    p = portefeuille
    couverts = mois_couverts(p["beneficiaires"])
    contrats = tarifer_contrats(p["rng"], p["contrats"], p["beneficiaires"], couverts, p["lignes"])
    cotisations = calculer_cotisations(contrats, p["beneficiaires"], couverts)
    rc_2023 = p["lignes"].loc[p["lignes"]["date_soins"].dt.year == 2023, "montant_rc"].sum()
    cot_2023 = cotisations.loc[cotisations["mois"].str.startswith("2023"), "montant_cotisation"].sum()
    assert 0.6 < rc_2023 / cot_2023 < 1.0


def test_contrats_mutualys_passent_par_mutualys(portefeuille):
    p = portefeuille
    lignes = router_vers_delegataires(p["rng"], p["lignes"], p["contrats"])
    mut = lignes["delegataire_gestion"] == "MUT"
    assert (lignes.loc[mut, "canal"] == "MUT").all()
    assert not lignes.loc[mut, "dans_gsa"].any()
    assert lignes.loc[lignes["canal"] == "OPT", "poste"].isin(["optique", "dentaire", "audio"]).all()
    assert (lignes["date_paiement"] >= lignes["date_soins"]).all()


def test_calibration_exclut_codes_non_soins():
    agregat = pd.DataFrame({"PRS_NAT": [1, 2, 3], "FLT_PAI_MNT": [100.0, 50.0, 80.0],
                            "FLT_REM_MNT": [70.0, 50.0, 60.0], "PRS_REM_BSE": [90.0, 50.0, 80.0],
                            "FLT_ACT_QTE": [10, 1, 4]})
    referentiel = pd.DataFrame({"PRS_NAT": [1, 2, 3], "libelle": ["CONSULTATION", "DOTATION SSR", "TRUC"],
                                "poste": ["Soins courants", "Hospitalisation", "À classer"],
                                "sous_poste": ["Honoraires médicaux", "Séjours", "À classer"]})
    resultat = calibrer_actes(agregat, referentiel)
    assert resultat["PRS_NAT"].tolist() == [1]
    assert resultat.loc[0, "cout_moyen_acte"] == 10.0


def test_volume_par_personne(monkeypatch):
    monkeypatch.setattr(config, "POPULATION_COUVERTE", 1_200)
    assert calibrer_volume(pd.DataFrame({"quantite": [1_000]})).iloc[0, 0] == 10.0


def test_meme_graine_memes_donnees(monkeypatch, calibration):
    monkeypatch.setattr(config, "NB_ENTREPRISES", 20)
    monkeypatch.setattr(config, "NB_CONTRATS", 30)
    monkeypatch.setattr(config, "NB_BENEFICIAIRES", 300)
    resultats = []
    for _ in range(2):
        rng = np.random.default_rng(7)
        entreprises = generer_entreprises(rng)
        contrats = generer_contrats(rng, entreprises)
        beneficiaires = generer_beneficiaires(rng, entreprises, contrats)
        resultats.append(generer_lignes(rng, periodes_de_couverture(beneficiaires), *calibration, 50.0))
    pd.testing.assert_frame_equal(*resultats)
