"""Lignes de soins (une ligne = un remboursement, avec une quantité), calibrées sur Open DAMIR."""
import numpy as np
import pandas as pd

from . import config

DEBUT = pd.Timestamp(config.DEBUT)
FIN = pd.Timestamp(config.FIN)


def periodes_de_couverture(beneficiaires: pd.DataFrame) -> pd.DataFrame:
    """Début et fin de couverture de chaque bénéficiaire, bornés à la période étudiée."""
    couv = beneficiaires[["beneficiaire_id", "contrat_id", "sexe", "annee_naissance"]].copy()
    couv["debut"] = beneficiaires["date_affiliation"].clip(lower=DEBUT)
    fin = beneficiaires["date_radiation"] - pd.Timedelta(days=1)
    couv["fin"] = fin.fillna(FIN).clip(upper=FIN)
    couv = couv[couv["fin"] >= couv["debut"]].copy()
    couv["exposition_ans"] = ((couv["fin"] - couv["debut"]).dt.days + 1) / 365.25
    milieu = couv["debut"] + (couv["fin"] - couv["debut"]) / 2
    age = milieu.dt.year - couv["annee_naissance"]
    couv["tranche_age"] = np.where(age < 20, 0, (age // 10 * 10).clip(upper=80))
    couv["sexe_code"] = couv["sexe"].map({"M": 1, "F": 2})
    return couv.reset_index(drop=True)


def generer_lignes(rng: np.random.Generator, couverture: pd.DataFrame, ref_actes: pd.DataFrame,
                   cal_profil: pd.DataFrame, unites_par_personne_an: float) -> pd.DataFrame:
    """Tire les lignes de soins de chaque bénéficiaire.

    1. Nombre de lignes : loi de Poisson ; moyenne = unités Open DAMIR × indice d'âge × durée de couverture,
       divisée par le nombre moyen d'unités par ligne.
    2. Sous-poste : selon le profil Open DAMIR de l'âge et du sexe.
    3. Code et quantité : code tiré selon son poids dans le sous-poste.
    4. Montants : coût d'une unité × quantité × aléa log-normal × dérive annuelle.
    """
    unites_ligne = lambda sp: config.UNITES_PAR_LIGNE.get(sp, 1.0)  # noqa: E731
    morceaux = []
    for (tranche, sexe), groupe in couverture.groupby(["tranche_age", "sexe_code"]):
        profil = cal_profil[(cal_profil["tranche_age"] == tranche) & (cal_profil["sexe"] == sexe)]
        if profil.empty:
            profil = cal_profil.groupby("sous_poste", as_index=False)["quantite"].sum()
        p_unites = (profil["quantite"] / profil["quantite"].sum()).to_numpy()
        m = profil["sous_poste"].map(unites_ligne).to_numpy()
        lignes_par_unite = (p_unites / m).sum()
        p_lignes = (p_unites / m) / lignes_par_unite

        lam = (unites_par_personne_an * config.INDICE_CONSOMMATION_AGE[tranche]
               * lignes_par_unite * groupe["exposition_ans"].to_numpy())
        nb = rng.poisson(lam)
        rep = groupe.loc[groupe.index.repeat(nb)]
        rep = rep[["beneficiaire_id", "contrat_id", "debut", "fin"]].copy()
        rep["sous_poste_calibration"] = rng.choice(profil["sous_poste"].to_numpy(), size=len(rep), p=p_lignes)
        morceaux.append(rep)
    lignes = pd.concat(morceaux, ignore_index=True)

    # Code de l'acte dans son sous-poste de calibration
    lignes["code_acte"] = ""
    for sous_poste, index in lignes.groupby("sous_poste_calibration").groups.items():
        codes = ref_actes[ref_actes["sous_poste_calibration"] == sous_poste]
        p = (codes["quantite"] / codes["quantite"].sum()).to_numpy()
        lignes.loc[index, "code_acte"] = rng.choice(codes["code_acte"].to_numpy(), size=len(index), p=p)

    m = lignes["sous_poste_calibration"].map(unites_ligne).to_numpy()
    lignes["qte"] = 1 + rng.poisson(m - 1)

    jours = ((lignes["fin"] - lignes["debut"]).dt.days + 1).to_numpy()
    lignes["date_soins"] = lignes["debut"] + pd.to_timedelta((rng.random(len(lignes)) * jours).astype(int), unit="D")
    return ajouter_montants(rng, lignes.drop(columns=["debut", "fin", "sous_poste_calibration"]), ref_actes)


def ajouter_montants(rng: np.random.Generator, lignes: pd.DataFrame, ref_actes: pd.DataFrame) -> pd.DataFrame:
    """Frais réels, base de remboursement et part RO d'une ligne (avant la part complémentaire)."""
    colonnes_ref = ["code_acte", "poste", "sous_poste", "cout_moyen_acte", "taux_ro", "ratio_base",
                    "panier_100_sante", "type_ps"]
    lignes = lignes.drop(columns=[c for c in colonnes_ref[1:] if c in lignes], errors="ignore")
    lignes = lignes.merge(ref_actes[colonnes_ref], on="code_acte", how="left")
    sigma = config.DISPERSION_MONTANT
    alea = rng.lognormal(mean=-sigma ** 2 / 2, sigma=sigma, size=len(lignes))
    derive = lignes["date_soins"].dt.year.map(config.COEF_DERIVE).to_numpy()
    lignes["frais_reels"] = (lignes["cout_moyen_acte"] * lignes["qte"] * alea * derive).round(2).clip(lower=0.5)
    lignes["base_ss"] = (lignes["frais_reels"] * lignes["ratio_base"]).round(2)
    lignes["montant_ro"] = (lignes["frais_reels"] * lignes["taux_ro"]).round(2)
    return lignes.drop(columns=["cout_moyen_acte", "taux_ro", "ratio_base"])


def attribuer_professionnels(rng: np.random.Generator, lignes: pd.DataFrame, professionnels: pd.DataFrame,
                             departement_contrat: pd.Series) -> pd.DataFrame:
    """Rattache chaque ligne à un professionnel du bon type, du département du bénéficiaire dans 85 % des cas."""
    lignes = lignes.copy()
    lignes["ps_id"] = None
    dep = lignes["contrat_id"].map(departement_contrat)
    ailleurs = rng.random(len(lignes)) < 0.15
    dep = dep.where(~ailleurs, rng.choice(config.DEPARTEMENTS, size=len(lignes)))
    lignes["_dep"] = dep.to_numpy()
    for (type_ps, departement), index in lignes.dropna(subset=["type_ps"]).groupby(["type_ps", "_dep"]).groups.items():
        candidats = professionnels.loc[(professionnels["type_ps"] == type_ps)
                                       & (professionnels["departement"] == departement), "ps_id"].to_numpy()
        lignes.loc[index, "ps_id"] = rng.choice(candidats, size=len(index))
    return lignes.drop(columns="_dep")


def calculer_part_complementaire(lignes: pd.DataFrame, contrats: pd.DataFrame,
                                 garanties: pd.DataFrame) -> pd.DataFrame:
    """Part RC selon les garanties du contrat.

    - `pct_brss` : RO + RC plafonnés à X % de la BRSS, par acte.
    - `forfait_eur` : forfait consommé au fil des actes, par bénéficiaire et par fenêtre de 2 ans
      (simplification : fenêtres fixes 2023-2024 et 2025-2026).
    - Panier 100 % Santé : la complémentaire prend en charge tout le reste à charge.
    """
    lignes = lignes.merge(contrats[["contrat_id", "niveau_garantie"]], on="contrat_id", how="left")
    lignes = lignes.merge(garanties, on=["niveau_garantie", "poste"], how="left")
    reste = (lignes["frais_reels"] - lignes["montant_ro"]).clip(lower=0)

    rc = pd.Series(0.0, index=lignes.index)
    pct = lignes["type_plafond"] == "pct_brss"
    rc[pct] = (lignes.loc[pct, "valeur_plafond"] / 100 * lignes.loc[pct, "base_ss"]
               - lignes.loc[pct, "montant_ro"]).clip(lower=0).clip(upper=reste[pct])

    forfait = lignes["type_plafond"] == "forfait_eur"
    if forfait.any():
        f = lignes.loc[forfait].copy()
        f["reste"] = reste[forfait]
        f["fenetre"] = (f["date_soins"].dt.year - 2023) // 2
        if "forfait_neuf" in f:  # un renouvellement frauduleux est payé comme s'il ouvrait un nouveau forfait
            f["fenetre"] = f["fenetre"].astype(str) + np.where(f["forfait_neuf"].eq(True), "_n" + f.index.astype(str), "")
        f = f.sort_values(["beneficiaire_id", "poste", "fenetre", "date_soins"])
        cle = [f["beneficiaire_id"], f["poste"], f["fenetre"]]
        cumul = f.groupby(cle)["reste"].cumsum()
        rembourse_cumule = np.minimum(cumul, f["valeur_plafond"])
        rc_forfait = rembourse_cumule - rembourse_cumule.groupby(cle).shift(fill_value=0)
        rc[rc_forfait.index] = rc_forfait

    cent_pour_cent = lignes["panier_100_sante"].fillna(False).astype(bool)
    rc[cent_pour_cent] = reste[cent_pour_cent]
    lignes["montant_rc"] = rc.round(2)
    return lignes.drop(columns=["type_plafond", "valeur_plafond", "periodicite"])
