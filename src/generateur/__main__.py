"""Point d'entrée : génère toutes les données SantéPilot (dictionnaire de données, section 1).

Exécution, depuis la racine du dépôt :
    python -m src.generateur
"""
import time

import numpy as np
import pandas as pd

from . import config
from .consommation import (attribuer_professionnels, calculer_part_complementaire, generer_lignes,
                           periodes_de_couverture)
from .exports import exporter_gsa, exporter_mut, exporter_opt
from .fraude import opticiens_au_plafond, pic_optique_decembre, renouvellements_optique, soins_apres_radiation
from .portefeuille import generer_beneficiaires, generer_contrats, generer_entreprises, generer_professionnels
from .referentiels import (construire_referentiel_actes, table_correspondance_mutualys, table_garanties,
                           table_referentiel_actes)
from .tarification import calculer_cotisations, mois_couverts, tarifer_contrats


def _etape(message: str, debut: float) -> None:
    print(f"[{time.time() - debut:5.0f} s] {message}")


def router_vers_delegataires(rng: np.random.Generator, lignes: pd.DataFrame, contrats: pd.DataFrame) -> pd.DataFrame:
    """Décide quel délégataire transmet chaque ligne, et calcule les dates de paiement.

    - Contrats Mutualys : tout passe par Mutualys.
    - Contrats GestiSanté : optique, dentaire et audio en tiers payant passent par OptiTiers ;
      une partie de ces actes est aussi renvoyée par GestiSanté (recouvrement à dédoublonner).
    """
    lignes = lignes.merge(contrats[["contrat_id", "delegataire_gestion"]], on="contrat_id", how="left")
    tiers_payant = (lignes["delegataire_gestion"].eq("GSA") & lignes["poste"].isin(["optique", "dentaire", "audio"])
                    & (rng.random(len(lignes)) < config.PROBA_TIERS_PAYANT_OPT))
    lignes["canal"] = np.where(lignes["delegataire_gestion"].eq("MUT"), "MUT", np.where(tiers_payant, "OPT", "GSA"))
    recouvrement = tiers_payant & (rng.random(len(lignes)) < config.PROBA_RECOUVREMENT)
    lignes["dans_gsa"] = lignes["canal"].eq("GSA") | recouvrement

    delai_moyen = lignes["canal"].map(config.DELAI_PAIEMENT_JOURS).to_numpy(float)
    delai_moyen[recouvrement.to_numpy()] = config.DELAI_PAIEMENT_JOURS["GSA"]
    delais = rng.gamma(2.0, delai_moyen / 2.0).round().astype(int)
    lignes["date_paiement"] = lignes["date_soins"] + pd.to_timedelta(delais, unit="D")
    lignes["date_facture"] = lignes["date_soins"] + pd.to_timedelta(rng.integers(0, 6, len(lignes)), unit="D")
    return lignes


def main() -> None:
    debut = time.time()
    rng = np.random.default_rng(config.GRAINE)

    cal_actes = pd.read_csv(config.FICHIER_CALIBRATION_ACTES, sep=";", encoding="utf-8-sig")
    cal_profil = pd.read_csv(config.FICHIER_CALIBRATION_PROFIL, sep=";", encoding="utf-8-sig")
    volume = pd.read_csv(config.FICHIER_CALIBRATION_VOLUME, sep=";").iloc[0]["actes_par_personne_an"]
    ref_actes = construire_referentiel_actes(cal_actes)
    garanties = table_garanties()

    # 1. Portefeuille
    entreprises = generer_entreprises(rng)
    contrats = generer_contrats(rng, entreprises)
    beneficiaires = generer_beneficiaires(rng, entreprises, contrats)
    professionnels = generer_professionnels(rng)
    _etape(f"Portefeuille : {len(entreprises)} entreprises, {len(contrats)} contrats, "
           f"{len(beneficiaires):,} bénéficiaires", debut)

    # 2. Soins (avec la fraude, qui fait partie des soins payés)
    couverture = periodes_de_couverture(beneficiaires)
    lignes = generer_lignes(rng, couverture, ref_actes, cal_profil, volume)
    lignes, v_radiation = soins_apres_radiation(rng, lignes, beneficiaires, ref_actes)
    departement = contrats.merge(entreprises, on="entreprise_id").set_index("contrat_id")["departement"]
    lignes = attribuer_professionnels(rng, lignes, professionnels, departement)
    lignes, v_renouvellement = renouvellements_optique(rng, lignes, beneficiaires, ref_actes)
    lignes, v_decembre = pic_optique_decembre(rng, lignes, contrats, ref_actes)
    lignes = calculer_part_complementaire(lignes, contrats, garanties)
    plafond_optique = garanties[garanties["poste"] == "optique"].set_index("niveau_garantie")["valeur_plafond"]
    lignes["valeur_plafond_optique"] = lignes["niveau_garantie"].map(plafond_optique).where(lignes["poste"] == "optique")
    lignes, v_opticiens = opticiens_au_plafond(rng, lignes, professionnels)
    _etape(f"Soins : {len(lignes):,} lignes", debut)

    # 3. Tarification et cotisations
    couverts = mois_couverts(beneficiaires)
    contrats = tarifer_contrats(rng, contrats, beneficiaires, couverts, lignes)
    cotisations = calculer_cotisations(contrats, beneficiaires, couverts)
    _etape("Cotisations calculées", debut)

    # 4. Fichiers des délégataires
    lignes = router_vers_delegataires(rng, lignes, contrats)
    livraisons, v_gsa, decomptes = exporter_gsa(rng, lignes, ref_actes.set_index("code_acte")["code_gsa"])
    lignes["num_decompte_gsa"] = decomptes.where(lignes.loc[decomptes.index, "canal"].eq("OPT"))
    _etape("Fichiers GestiSanté écrits", debut)
    liv_opt, v_opt = exporter_opt(rng, lignes, ref_actes.set_index("code_acte")["code_opt"])
    _etape("Fichiers OptiTiers écrits", debut)
    liv_mut, v_mut = exporter_mut(rng, lignes, beneficiaires, ref_actes.set_index("code_acte")["care_family"])
    _etape("Fichiers Mutualys écrits", debut)
    journal = pd.DataFrame(livraisons + liv_opt + liv_mut)
    journal.to_csv(config.DOSSIER_DELEGATAIRES / "journal_livraisons.csv", sep=";", index=False)

    # 5. Données internes Orsalis et référentiels
    config.DOSSIER_ORSALIS.mkdir(parents=True, exist_ok=True)
    colonnes_contrats = ["contrat_id", "entreprise_id", "delegataire_gestion", "niveau_garantie", "date_effet",
                         "date_fin", "cotisation_mensuelle_isole", "cotisation_mensuelle_famille",
                         "part_employeur_pct"]
    tables = {"entreprises": entreprises, "contrats": contrats[colonnes_contrats], "garanties": garanties,
              "beneficiaires": beneficiaires, "cotisations": cotisations,
              "referentiel_actes": table_referentiel_actes(ref_actes), "professionnels": professionnels}
    for nom, table in tables.items():
        table.to_csv(config.DOSSIER_ORSALIS / f"{nom}.csv", sep=";", index=False, date_format="%Y-%m-%d")
    table_correspondance_mutualys().to_csv(config.DOSSIER_REFERENTIELS / "correspondance_mutualys.csv",
                                           sep=";", index=False)

    config.DOSSIER_VERITE.mkdir(parents=True, exist_ok=True)
    verite = pd.concat([v_radiation, v_renouvellement, v_decembre, v_opticiens, v_gsa, v_opt, v_mut],
                       ignore_index=True)
    verite.to_csv(config.DOSSIER_VERITE / "anomalies_injectees.csv", sep=";", index=False)
    _etape("Données Orsalis et vérité terrain écrites", debut)

    # 6. Contrôle de vraisemblance
    personnes_an = len(couverts) / 12
    print("\n--- Contrôle de vraisemblance ---")
    print(f"Personnes-années couvertes : {personnes_an:,.0f}")
    print(f"Lignes de soins : {len(lignes):,} | Fichiers : {len(journal)}")
    print(f"Frais réels par bénéficiaire et par an : {lignes['frais_reels'].sum() / personnes_an:,.0f} €")
    print(f"Part Assurance Maladie : {lignes['montant_ro'].sum() / lignes['frais_reels'].sum():.1%}")
    print(f"Part complémentaire : {lignes['montant_rc'].sum() / lignes['frais_reels'].sum():.1%}")
    rc_an = lignes.groupby(lignes["date_soins"].dt.year)["montant_rc"].sum()
    cot_an = cotisations.groupby(cotisations["mois"].str[:4].astype(int))["montant_cotisation"].sum()
    print("S/P par année :", " | ".join(f"{a} : {rc_an[a] / cot_an[a]:.1%}" for a in rc_an.index))
    print("Répartition des frais réels par poste :")
    print((lignes.groupby("poste")["frais_reels"].sum() / lignes["frais_reels"].sum() * 100).round(1).to_string())
    print("Lignes par canal :", lignes["canal"].value_counts().to_dict())
    print("Anomalies et cas tracés :")
    print(verite.groupby(["categorie", "type_anomalie"]).size().to_string())


if __name__ == "__main__":
    main()
