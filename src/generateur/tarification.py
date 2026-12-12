"""Tarification des contrats et cotisations mensuelles.

Méthode simplifiée d'actuaire : prime pure = prestations complémentaires attendues par personne et
par mois (observées en 2023, par niveau de garantie), divisée par le S/P visé. Chaque contrat reçoit
ensuite un écart de tarif aléatoire : certains sont rentables, d'autres déficitaires.
Les cotisations ne sont pas indexées : la dérive des coûts fait monter le S/P en 2024 et 2025.
"""
import numpy as np
import pandas as pd

from . import config


def mois_couverts(beneficiaires: pd.DataFrame) -> pd.DataFrame:
    """Une ligne par bénéficiaire et par mois couvert (au moins un jour) sur la période."""
    debut = beneficiaires["date_affiliation"].clip(lower=pd.Timestamp(config.DEBUT)).dt.to_period("M")
    fin = (beneficiaires["date_radiation"] - pd.Timedelta(days=1)).fillna(pd.Timestamp(config.FIN))
    fin = fin.clip(upper=pd.Timestamp(config.FIN)).dt.to_period("M")
    couverts = beneficiaires[["beneficiaire_id", "contrat_id", "assure_principal_id", "lien"]].copy()
    couverts["debut"], couverts["fin"] = debut, fin
    couverts = couverts[couverts["fin"] >= couverts["debut"]]
    nb_mois = (couverts["fin"] - couverts["debut"]).apply(lambda d: d.n) + 1
    couverts = couverts.loc[couverts.index.repeat(nb_mois)].copy()
    couverts["mois"] = couverts["debut"] + couverts.groupby(level=0).cumcount()
    return couverts.drop(columns=["debut", "fin"]).reset_index(drop=True)


def tarifer_contrats(rng: np.random.Generator, contrats: pd.DataFrame, beneficiaires: pd.DataFrame,
                     couverts: pd.DataFrame, lignes: pd.DataFrame) -> pd.DataFrame:
    """Ajoute aux contrats les cotisations mensuelles isolé et famille."""
    taille_famille = beneficiaires.groupby("assure_principal_id").size()
    taille_moyenne_famille = taille_famille[taille_famille > 1].mean()

    annee_ref = lignes["date_soins"].dt.year == 2023
    rc_2023 = lignes[annee_ref].groupby("niveau_garantie")["montant_rc"].sum()
    personnes_mois_2023 = couverts[couverts["mois"].dt.year == 2023] \
        .merge(contrats[["contrat_id", "niveau_garantie"]], on="contrat_id") \
        .groupby("niveau_garantie").size()
    prime_par_personne = rc_2023 / personnes_mois_2023 / config.SP_CIBLE_2023

    contrats = contrats.copy()
    ecart = rng.lognormal(0, config.DISPERSION_TARIF_CONTRAT, len(contrats))
    prime = contrats["niveau_garantie"].map(prime_par_personne).to_numpy() * ecart
    contrats["cotisation_mensuelle_isole"] = prime.round(2)
    contrats["cotisation_mensuelle_famille"] = (prime * taille_moyenne_famille).round(2)
    return contrats


def calculer_cotisations(contrats: pd.DataFrame, beneficiaires: pd.DataFrame,
                         couverts: pd.DataFrame) -> pd.DataFrame:
    """Cotisations encaissées par contrat et par mois : un tarif isolé ou famille par assuré principal."""
    taille_famille = beneficiaires.groupby("assure_principal_id").size()
    assures = couverts[couverts["lien"] == "assure"].copy()
    assures["famille"] = assures["beneficiaire_id"].map(taille_famille) > 1
    assures = assures.merge(contrats[["contrat_id", "cotisation_mensuelle_isole",
                                      "cotisation_mensuelle_famille"]], on="contrat_id")
    assures["montant"] = np.where(assures["famille"], assures["cotisation_mensuelle_famille"],
                                  assures["cotisation_mensuelle_isole"])
    montants = assures.groupby(["contrat_id", "mois"])["montant"].sum()
    effectifs = couverts.groupby(["contrat_id", "mois"]).size()
    cotisations = pd.DataFrame({"nb_beneficiaires_couverts": effectifs,
                                "montant_cotisation": montants}).fillna(0).reset_index()
    cotisations["mois"] = cotisations["mois"].astype(str)
    cotisations["montant_cotisation"] = cotisations["montant_cotisation"].round(2)
    return cotisations[["contrat_id", "mois", "nb_beneficiaires_couverts", "montant_cotisation"]]
