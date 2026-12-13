"""Portefeuille de l'assureur fictif Orsalis : entreprises, contrats, bénéficiaires, professionnels."""
import numpy as np
import pandas as pd

from . import config

PREFIXES = ["Atelier", "Groupe", "Société", "Compagnie", "Maison", "Bureau", "Cabinet",
            "Industries", "Établissements", "Laboratoires", "Transports", "Conseil"]
RACINES = ["Valmont", "Kerlan", "Brenet", "Sarrazac", "Ortelle", "Lumbard", "Vercors", "Aubrac",
           "Ternay", "Mirevalle", "Castagne", "Pellerin", "Roubaud", "Faverge", "Lozay", "Morvan",
           "Sauveterre", "Quillan", "Belcastel", "Durance", "Ardelle", "Chantelle", "Varenne", "Ossau"]

DEBUT = pd.Timestamp(config.DEBUT)
FIN = pd.Timestamp(config.FIN)


def _dates_aleatoires(rng, debut, fin, n) -> pd.DatetimeIndex:
    jours = (pd.Timestamp(fin) - pd.Timestamp(debut)).days
    return pd.Timestamp(debut) + pd.to_timedelta(rng.integers(0, jours + 1, n), unit="D")


def generer_entreprises(rng: np.random.Generator) -> pd.DataFrame:
    n = config.NB_ENTREPRISES
    suffixes = ["", " Services", " Ouest", " Sud", " Nord", " Est"]
    noms = sorted({f"{p} {r}{x}" for p in PREFIXES for r in RACINES for x in suffixes})
    secteurs = config.SECTEURS
    poids = np.array([s[2] for s in secteurs]) / sum(s[2] for s in secteurs)
    choix_secteur = rng.choice(len(secteurs), size=n, p=poids)
    tranches = list(config.TRANCHES_EFFECTIF)
    poids_tranches = [config.TRANCHES_EFFECTIF[t][0] for t in tranches]
    return pd.DataFrame({
        "entreprise_id": [f"ENT_{i:04d}" for i in range(1, n + 1)],
        "raison_sociale": rng.choice(noms, size=n, replace=False),
        "code_naf_section": [secteurs[i][0] for i in choix_secteur],
        "libelle_secteur": [secteurs[i][1] for i in choix_secteur],
        "tranche_effectif": rng.choice(tranches, size=n, p=poids_tranches),
        "departement": rng.choice(config.DEPARTEMENTS, size=n),
    })


def generer_contrats(rng: np.random.Generator, entreprises: pd.DataFrame) -> pd.DataFrame:
    """Chaque entreprise a au moins un contrat ; les plus grandes en ont plusieurs (cadres, non-cadres…)."""
    n = config.NB_CONTRATS
    poids = entreprises["tranche_effectif"].map({"1-9": 1, "10-49": 2, "50-249": 4, "250+": 6}).to_numpy(float)
    supplementaires = rng.choice(len(entreprises), size=n - len(entreprises), p=poids / poids.sum())
    rattachement = np.concatenate([np.arange(len(entreprises)), supplementaires])
    rng.shuffle(rattachement)

    date_effet = _dates_aleatoires(rng, "2015-01-01", "2025-06-30", n)
    # Un contrat démarre le 1er du mois
    date_effet = date_effet.to_period("M").to_timestamp()
    resilie = (rng.random(n) < config.PROBA_RESILIATION_CONTRAT) & (date_effet < pd.Timestamp("2024-01-01"))
    date_fin = pd.Series(pd.NaT, index=range(n))
    date_fin[resilie] = pd.to_datetime(rng.choice(["2023-12-31", "2024-12-31"], size=resilie.sum()))

    return pd.DataFrame({
        "contrat_id": [f"CTR_{i:05d}" for i in range(1, n + 1)],
        "entreprise_id": entreprises["entreprise_id"].to_numpy()[rattachement],
        "delegataire_gestion": rng.choice(list(config.DELEGATAIRES_GESTION), size=n,
                                          p=list(config.DELEGATAIRES_GESTION.values())),
        "niveau_garantie": rng.choice(list(config.NIVEAUX), size=n, p=list(config.NIVEAUX.values())),
        "date_effet": date_effet,
        "date_fin": date_fin.to_numpy(),
        "part_employeur_pct": rng.choice([50, 50, 50, 60, 70, 100], size=n),
    })


def generer_beneficiaires(rng: np.random.Generator, entreprises: pd.DataFrame,
                          contrats: pd.DataFrame) -> pd.DataFrame:
    """Assurés salariés et leurs ayants droit (conjoint, enfants), avec dates d'affiliation et de radiation."""
    taille_famille = 1 + config.PROBA_CONJOINT + config.NB_ENFANTS_MOYEN
    nb_assures = int(config.NB_BENEFICIAIRES / taille_famille)

    # Répartition des assurés selon l'effectif de l'entreprise du contrat
    effectif = contrats.merge(entreprises, on="entreprise_id")["tranche_effectif"]
    poids = effectif.map({t: v[1] for t, v in config.TRANCHES_EFFECTIF.items()}).to_numpy(float)
    poids = poids * rng.uniform(0.5, 1.5, len(poids))
    contrat_idx = rng.choice(len(contrats), size=nb_assures, p=poids / poids.sum())
    ctr = contrats.iloc[contrat_idx].reset_index(drop=True)

    annee_ref = config.FIN.year
    assures = pd.DataFrame({
        "contrat_id": ctr["contrat_id"],
        "lien": "assure",
        "sexe": rng.choice(["F", "M"], size=nb_assures),
        "annee_naissance": annee_ref - rng.integers(22, 66, nb_assures),
    })
    # Affiliation : au plus tôt à la date d'effet du contrat ; une partie des salariés arrive pendant la période
    embauche = _dates_aleatoires(rng, "2012-01-01", "2025-10-31", nb_assures)
    assures["date_affiliation"] = np.maximum(embauche.to_numpy(), ctr["date_effet"].to_numpy())
    depart = _dates_aleatoires(rng, config.DEBUT, config.FIN, nb_assures)
    radie = rng.random(nb_assures) < config.PROBA_RADIATION
    radiation = pd.Series(np.where(radie, depart, np.datetime64("NaT", "ns")), dtype="datetime64[ns]")
    fin_contrat = ctr["date_fin"]
    radiation = radiation.where(radiation.notna() & (radiation < fin_contrat.fillna(FIN + pd.Timedelta(days=1))),
                                fin_contrat)
    # Un salarié ne peut pas être affilié après la fin de son contrat
    trop_tard = fin_contrat.notna() & (assures["date_affiliation"] >= fin_contrat)
    assures.loc[trop_tard, "date_affiliation"] = ctr.loc[trop_tard, "date_effet"]
    radiation = radiation.where(radiation > assures["date_affiliation"], fin_contrat)
    radiation = radiation.where(radiation > assures["date_affiliation"], pd.NaT)
    assures["date_radiation"] = radiation
    assures["famille"] = np.arange(nb_assures)

    # Ayants droit : conjoint et enfants, mêmes dates que l'assuré
    a_conjoint = rng.random(nb_assures) < config.PROBA_CONJOINT
    conjoints = assures[a_conjoint].copy()
    conjoints["lien"] = "conjoint"
    conjoints["sexe"] = np.where(conjoints["sexe"] == "F", "M", "F")
    conjoints["annee_naissance"] += rng.integers(-5, 6, len(conjoints))

    nb_enfants = rng.poisson(config.NB_ENFANTS_MOYEN, nb_assures)
    nb_enfants[(annee_ref - assures["annee_naissance"]) > 58] = 0
    enfants = assures.loc[assures.index.repeat(nb_enfants)].copy()
    enfants["lien"] = "enfant"
    enfants["sexe"] = rng.choice(["F", "M"], size=len(enfants))
    age_parent = annee_ref - enfants["annee_naissance"]
    age_enfant = (rng.random(len(enfants)) * np.minimum(age_parent - 20, 25)).astype(int).clip(0)
    enfants["annee_naissance"] = annee_ref - age_enfant

    beneficiaires = pd.concat([assures, conjoints, enfants]).sort_values(["famille", "lien"], kind="stable")
    beneficiaires = beneficiaires.reset_index(drop=True)
    beneficiaires["beneficiaire_id"] = [f"BEN_{i:06d}" for i in range(1, len(beneficiaires) + 1)]
    principal = beneficiaires[beneficiaires["lien"] == "assure"].set_index("famille")["beneficiaire_id"]
    beneficiaires["assure_principal_id"] = beneficiaires["famille"].map(principal)
    colonnes = ["beneficiaire_id", "contrat_id", "assure_principal_id", "lien", "sexe",
                "annee_naissance", "date_affiliation", "date_radiation"]
    return beneficiaires[colonnes]


def generer_professionnels(rng: np.random.Generator) -> pd.DataFrame:
    """Professionnels de santé par département (nombre par type et par département)."""
    par_departement = {"generaliste": 20, "specialiste": 20, "pharmacie": 10, "opticien": 6,
                       "dentiste": 8, "audioprothesiste": 2, "etablissement": 2}
    lignes = [(type_ps, dep) for dep in config.DEPARTEMENTS
              for type_ps, nb in par_departement.items() for _ in range(nb)]
    professionnels = pd.DataFrame(lignes, columns=["type_ps", "departement"])
    professionnels = professionnels.sample(frac=1, random_state=int(rng.integers(1e9))).reset_index(drop=True)
    professionnels.insert(0, "ps_id", [f"PS_{i:05d}" for i in range(1, len(professionnels) + 1)])
    return professionnels
