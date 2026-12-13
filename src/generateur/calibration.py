"""Construit les tables de calibration à partir des agrégats Open DAMIR.

Les tables produites sont petites, ne contiennent que des statistiques publiques agrégées
et sont versionnées dans `referentiels/` : le générateur peut tourner sans les 5,8 Go d'Open DAMIR.

Exécution, depuis la racine du dépôt :
    python -m src.generateur.calibration
"""
import pandas as pd

from . import config


def _codes_de_soins(referentiel: pd.DataFrame) -> pd.DataFrame:
    """Garde les codes classés dans un poste et qui correspondent à des soins à un patient."""
    libelle = referentiel["libelle"].fillna("").str.upper()
    exclu = libelle.apply(lambda texte: any(mot in texte for mot in config.MOTS_EXCLUS))
    a_garder = (referentiel["poste"] != "À classer") & ~exclu
    return referentiel.loc[a_garder, ["PRS_NAT", "libelle", "poste", "sous_poste"]]


def calibrer_actes(agregat: pd.DataFrame, referentiel: pd.DataFrame) -> pd.DataFrame:
    """Coût moyen d'une unité, taux de remboursement RO et poids de chaque code."""
    par_code = agregat.groupby("PRS_NAT", as_index=False)[
        ["FLT_PAI_MNT", "FLT_REM_MNT", "PRS_REM_BSE", "FLT_ACT_QTE"]
    ].sum()
    par_code = par_code[(par_code["FLT_ACT_QTE"] > 0) & (par_code["FLT_PAI_MNT"] > 0)]
    par_code = par_code.merge(_codes_de_soins(referentiel), on="PRS_NAT", how="inner")

    par_code["cout_moyen_acte"] = par_code["FLT_PAI_MNT"] / par_code["FLT_ACT_QTE"]
    par_code["taux_ro"] = (par_code["FLT_REM_MNT"] / par_code["FLT_PAI_MNT"]).clip(0, 1)
    par_code["ratio_base"] = (par_code["PRS_REM_BSE"] / par_code["FLT_PAI_MNT"]).clip(0, 1)
    par_code = par_code.rename(columns={"FLT_ACT_QTE": "quantite"})

    colonnes = ["PRS_NAT", "libelle", "poste", "sous_poste", "quantite",
                "cout_moyen_acte", "taux_ro", "ratio_base"]
    return par_code[colonnes].round(4).sort_values("PRS_NAT").reset_index(drop=True)


def calibrer_profil(profil: pd.DataFrame, referentiel: pd.DataFrame) -> pd.DataFrame:
    """Nombre d'unités par tranche d'âge, sexe et sous-poste (âges et sexes connus)."""
    connus = profil[(profil["AGE_BEN_SNDS"] != 99) & (profil["BEN_SEX_COD"].isin([1, 2]))]
    connus = connus.merge(_codes_de_soins(referentiel), on="PRS_NAT", how="inner")
    resultat = (
        connus.groupby(["AGE_BEN_SNDS", "BEN_SEX_COD", "poste", "sous_poste"], as_index=False)
        ["FLT_ACT_QTE"].sum()
        .rename(columns={"AGE_BEN_SNDS": "tranche_age", "BEN_SEX_COD": "sexe",
                         "FLT_ACT_QTE": "quantite"})
    )
    return resultat[resultat["quantite"] > 0].reset_index(drop=True)


def calibrer_volume(actes: pd.DataFrame, nb_mois: int = 1) -> pd.DataFrame:
    """Nombre moyen d'unités par personne et par an, à partir du volume national."""
    unites_par_an = actes["quantite"].sum() * 12 / nb_mois
    return pd.DataFrame({"actes_par_personne_an": [round(unites_par_an / config.POPULATION_COUVERTE, 2)]})


def main() -> None:
    referentiel = pd.read_csv(config.DOSSIER_REFERENTIELS / "prs_nat_postes.csv",
                              sep=";", encoding="utf-8-sig")
    agregat = pd.read_parquet(config.DOSSIER_OPEN_DAMIR / "agregat_prs_nat_202503.parquet")
    profil = pd.read_parquet(config.DOSSIER_OPEN_DAMIR / "agregat_age_sexe_202503.parquet")

    actes = calibrer_actes(agregat, referentiel)
    profil_cal = calibrer_profil(profil, referentiel)
    volume = calibrer_volume(actes)

    actes.to_csv(config.FICHIER_CALIBRATION_ACTES, index=False, sep=";", encoding="utf-8-sig")
    profil_cal.to_csv(config.FICHIER_CALIBRATION_PROFIL, index=False, sep=";", encoding="utf-8-sig")
    volume.to_csv(config.FICHIER_CALIBRATION_VOLUME, index=False, sep=";")

    print(f"Codes retenus pour la génération : {len(actes)}")
    print(f"Unités par personne et par an : {volume.iloc[0, 0]}")
    print(f"Lignes du profil âge × sexe × sous-poste : {len(profil_cal)}")


if __name__ == "__main__":
    main()
