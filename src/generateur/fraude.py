"""Injection des comportements frauduleux (dictionnaire de données, section 2).

La fraude fait partie des soins « réellement » payés : elle est injectée avant le calcul de la
part complémentaire et avant les exports. Chaque cas est tracé dans la vérité terrain.
"""
import numpy as np
import pandas as pd

from . import config
from .consommation import ajouter_montants


def _verite(categorie, type_anomalie, cle, detail="", delegataire="", fichier=""):
    return pd.DataFrame({"categorie": categorie, "type_anomalie": type_anomalie, "delegataire": delegataire,
                         "fichier": fichier, "cle": list(cle), "detail": detail})


def soins_apres_radiation(rng, lignes, beneficiaires, ref_actes):
    """Ajoute des soins datés après la radiation de bénéficiaires (encore payés par erreur)."""
    radies = beneficiaires[beneficiaires["date_radiation"].notna()
                           & (beneficiaires["date_radiation"] < pd.Timestamp(config.FIN) - pd.Timedelta(days=30))]
    choisis = radies.sample(min(config.NB_SOINS_APRES_RADIATION, len(radies)), random_state=int(rng.integers(1e9)))
    codes = ref_actes[ref_actes["poste"].isin(["soins_courants", "pharmacie"])]
    p = (codes["quantite"] / codes["quantite"].sum()).to_numpy()
    nouvelles = pd.DataFrame({
        "beneficiaire_id": choisis["beneficiaire_id"].to_numpy(),
        "contrat_id": choisis["contrat_id"].to_numpy(),
        "code_acte": rng.choice(codes["code_acte"].to_numpy(), size=len(choisis), p=p),
        "qte": 1,
    })
    retard = pd.to_timedelta(rng.integers(5, 120, len(choisis)), unit="D")
    nouvelles["date_soins"] = pd.Series(choisis["date_radiation"].to_numpy() + retard).clip(upper=pd.Timestamp(config.FIN))
    nouvelles = ajouter_montants(rng, nouvelles, ref_actes)
    nouvelles["fraude"] = "SOINS_APRES_RADIATION"
    verite = _verite("fraude", "SOINS_APRES_RADIATION", choisis["beneficiaire_id"], "soins après la date de radiation")
    return pd.concat([lignes, nouvelles], ignore_index=True), verite


def renouvellements_optique(rng, lignes, beneficiaires, ref_actes):
    """Ajoute un second équipement de verres moins de 2 ans après le premier, chez des adultes."""
    adultes = beneficiaires.loc[(config.FIN.year - beneficiaires["annee_naissance"]) >= 18, "beneficiaire_id"]
    verres = lignes[(lignes["sous_poste"] == "verres") & lignes["beneficiaire_id"].isin(adultes)
                    & (lignes["date_soins"] < pd.Timestamp(config.FIN) - pd.Timedelta(days=400))]
    premiers = verres.drop_duplicates("beneficiaire_id")
    choisis = premiers.sample(min(config.NB_RENOUVELLEMENTS_FRAUDULEUX, len(premiers)),
                              random_state=int(rng.integers(1e9)))
    nouvelles = choisis[["beneficiaire_id", "contrat_id", "code_acte", "qte", "ps_id"]].copy()
    nouvelles["date_soins"] = choisis["date_soins"] + pd.to_timedelta(rng.integers(90, 400, len(choisis)), unit="D")
    nouvelles = ajouter_montants(rng, nouvelles, ref_actes)
    nouvelles["forfait_neuf"] = True
    nouvelles["fraude"] = "RENOUVELLEMENT_OPTIQUE_2_ANS"
    verite = _verite("fraude", "RENOUVELLEMENT_OPTIQUE_2_ANS", choisis["beneficiaire_id"],
                     "second équipement de verres moins de 2 ans après le premier")
    return pd.concat([lignes, nouvelles], ignore_index=True), verite


def pic_optique_decembre(rng, lignes, contrats, ref_actes):
    """Multiplie la consommation optique de décembre sur quelques contrats (utilisation du forfait avant échéance)."""
    contrats_cibles = rng.choice(contrats["contrat_id"].to_numpy(), size=config.NB_CONTRATS_PIC_DECEMBRE, replace=False)
    base = lignes[(lignes["poste"] == "optique") & lignes["contrat_id"].isin(contrats_cibles)]
    if base.empty:
        return lignes, _verite("fraude", "PIC_OPTIQUE_DECEMBRE", [])
    nb = len(base) // 3 * config.FACTEUR_PIC_DECEMBRE
    tirage = base.sample(nb, replace=True, random_state=int(rng.integers(1e9)))
    nouvelles = tirage[["beneficiaire_id", "contrat_id", "code_acte", "qte", "ps_id"]].copy()
    annee = rng.choice([2023, 2024, 2025], size=nb)
    nouvelles["date_soins"] = pd.to_datetime([f"{a}-12-{j:02d}" for a, j in zip(annee, rng.integers(1, 24, nb))])
    nouvelles = ajouter_montants(rng, nouvelles, ref_actes)
    nouvelles["fraude"] = "PIC_OPTIQUE_DECEMBRE"
    verite = _verite("fraude", "PIC_OPTIQUE_DECEMBRE", contrats_cibles, "consommation optique de décembre multipliée")
    return pd.concat([lignes, nouvelles], ignore_index=True), verite


def opticiens_au_plafond(rng, lignes, professionnels):
    """Des opticiens facturent systématiquement au plafond : frais réels = RO + forfait de la garantie.

    Appliqué après le calcul de la part complémentaire : la RC devient égale au plafond du forfait.
    """
    opticiens = professionnels.loc[professionnels["type_ps"] == "opticien", "ps_id"].to_numpy()
    fraudeurs = rng.choice(opticiens, size=config.NB_OPTICIENS_FRAUDEURS, replace=False)
    cible = lignes["ps_id"].isin(fraudeurs) & (lignes["poste"] == "optique") & lignes["valeur_plafond_optique"].notna()
    lignes.loc[cible, "montant_rc"] = lignes.loc[cible, "valeur_plafond_optique"]
    lignes.loc[cible, "frais_reels"] = (lignes.loc[cible, "montant_ro"] + lignes.loc[cible, "montant_rc"]).round(2)
    lignes.loc[cible, "fraude"] = "OPTICIEN_AU_PLAFOND"
    verite = _verite("fraude", "OPTICIEN_AU_PLAFOND", fraudeurs, "facturation systématique au plafond de garantie")
    return lignes, verite
