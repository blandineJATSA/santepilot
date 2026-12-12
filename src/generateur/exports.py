"""Fichiers des délégataires, au format décrit dans le dictionnaire de données (sections 1.2 à 1.4).

Chaque délégataire a ses habitudes, comme dans la réalité :
- GestiSanté : CSV mensuel, `;`, décimales `,`, dates JJ/MM/AAAA, latin-1, régularisations.
- OptiTiers  : JSON Lines mensuel, champs en anglais, identifiants de bénéficiaires propres.
- Mutualys   : Excel trimestriel agrégé, colonnes en anglais.
Les anomalies de qualité sont injectées ici, au moment de l'écriture des fichiers.
"""
import numpy as np
import pandas as pd

from . import config
from .fraude import _verite

COLONNES_GSA = ["NUM_CONTRAT", "ID_BENEF", "NUM_DECOMPTE", "TYPE_MVT", "DT_SOINS", "DT_PAIEMENT", "CODE_ACTE",
                "QTE", "FRAIS_REELS", "BASE_SS", "MT_RO", "MT_RC", "ID_PS", "TOP_TP"]


def _livraison(rng, delegataire, fichier, fin_periode, retard=0):
    bas, haut = config.DELAI_LIVRAISON[delegataire]
    reception = pd.Timestamp(fin_periode) + pd.Timedelta(days=int(rng.integers(bas, haut + 1)) + retard)
    return {"delegataire": delegataire, "fichier": fichier, "fin_periode": pd.Timestamp(fin_periode).date(),
            "date_reception": reception.date()}


def exporter_gsa(rng: np.random.Generator, lignes: pd.DataFrame, code_gsa: pd.Series):
    """Écrit les fichiers mensuels de GestiSanté et renvoie (journal des livraisons, vérité terrain)."""
    gsa = lignes[lignes["dans_gsa"]].copy()
    # Un décompte regroupe les actes d'un bénéficiaire, un jour, chez un professionnel.
    # Deux actes identiques dans un même décompte reçoivent des décomptes distincts,
    # pour que la clé NUM_DECOMPTE + CODE_ACTE identifie une ligne de paiement.
    cle = gsa["beneficiaire_id"] + gsa["date_soins"].astype(str) + gsa["ps_id"].fillna("")
    rang = gsa.groupby([cle, gsa["code_acte"]]).cumcount().astype(str)
    numeros = pd.factorize(cle + "#" + rang)[0] + 1
    gsa["NUM_DECOMPTE"] = "DEC" + pd.Series(numeros, index=gsa.index).astype(str).str.zfill(9)
    gsa["TYPE_MVT"] = "P"
    tiers_payant = gsa["canal"].eq("OPT") | (gsa["poste"].eq("pharmacie") & (rng.random(len(gsa)) < 0.9))
    gsa["TOP_TP"] = np.where(tiers_payant, "O", "N")
    gsa["CODE_ACTE"] = gsa["code_acte"].map(code_gsa)
    sortie = pd.DataFrame({
        "NUM_CONTRAT": gsa["contrat_id"], "ID_BENEF": gsa["beneficiaire_id"],
        "NUM_DECOMPTE": gsa["NUM_DECOMPTE"], "TYPE_MVT": gsa["TYPE_MVT"],
        "DT_SOINS": gsa["date_soins"], "DT_PAIEMENT": gsa["date_paiement"], "CODE_ACTE": gsa["CODE_ACTE"],
        "QTE": gsa["qte"], "FRAIS_REELS": gsa["frais_reels"], "BASE_SS": gsa["base_ss"],
        "MT_RO": gsa["montant_ro"], "MT_RC": gsa["montant_rc"], "ID_PS": gsa["ps_id"], "TOP_TP": gsa["TOP_TP"],
    }).reset_index(drop=True)
    verites = []

    # Régularisations (légitimes) : annulation (R, montants négatifs) puis paiement corrigé (P, nouveau décompte)
    n = int(len(sortie) * config.TAUX_REGULARISATION_GSA)
    origine = sortie.sample(n, random_state=int(rng.integers(1e9)))
    decalage = pd.to_timedelta(rng.integers(30, 61, n), unit="D")
    annulations = origine.copy()
    annulations["TYPE_MVT"] = "R"
    annulations["DT_PAIEMENT"] = origine["DT_PAIEMENT"] + decalage
    montants = ["FRAIS_REELS", "BASE_SS", "MT_RO", "MT_RC"]
    annulations[montants] = -origine[montants]
    corrections = origine.copy()
    corrections["DT_PAIEMENT"] = origine["DT_PAIEMENT"] + decalage
    corrections[montants] = (origine[montants] * 0.9).round(2)
    corrections["NUM_DECOMPTE"] = "DEC" + pd.Series(
        np.arange(n) + 900_000_000, index=corrections.index).astype(str)
    verites.append(_verite("information", "REGULARISATION", origine["NUM_DECOMPTE"] + "|" + origine["CODE_ACTE"],
                           "annulation R puis paiement corrigé", "GSA"))

    # Qualité : dates de soins postérieures à la date de paiement
    n = int(len(sortie) * config.TAUX_DATES_INVERSEES)
    inverses = sortie.sample(n, random_state=int(rng.integers(1e9))).index
    sortie.loc[inverses, "DT_SOINS"] = sortie.loc[inverses, "DT_PAIEMENT"] + pd.to_timedelta(
        rng.integers(1, 30, n), unit="D")
    verites.append(_verite("qualite", "DATE_SOINS_APRES_PAIEMENT",
                           sortie.loc[inverses, "NUM_DECOMPTE"] + "|" + sortie.loc[inverses, "CODE_ACTE"],
                           "date de soins postérieure à la date de paiement", "GSA"))

    sortie = pd.concat([sortie, annulations, corrections], ignore_index=True)

    # Qualité : doublons (la même ligne deux fois dans le même fichier)
    n = int(len(sortie) * config.TAUX_DOUBLONS_GSA)
    doublons = sortie[sortie["TYPE_MVT"] == "P"].sample(n, random_state=int(rng.integers(1e9)))
    verites.append(_verite("qualite", "DOUBLON", doublons["NUM_DECOMPTE"] + "|" + doublons["CODE_ACTE"],
                           "ligne présente deux fois dans le fichier", "GSA"))
    sortie = pd.concat([sortie, doublons], ignore_index=True)

    dossier = config.DOSSIER_DELEGATAIRES / "GSA"
    dossier.mkdir(parents=True, exist_ok=True)
    livraisons = []
    sortie["_mois"] = sortie["DT_PAIEMENT"].dt.strftime("%Y%m")
    for mois, groupe in sortie.sort_values(["DT_PAIEMENT", "NUM_DECOMPTE"]).groupby("_mois"):
        fichier = f"gestisante_prestations_{mois}.csv"
        groupe = groupe[COLONNES_GSA].copy()
        groupe["DT_SOINS"] = groupe["DT_SOINS"].dt.strftime("%d/%m/%Y")
        groupe["DT_PAIEMENT"] = groupe["DT_PAIEMENT"].dt.strftime("%d/%m/%Y")
        if mois == config.MOIS_COLONNE_RENOMMEE:  # Qualité : colonne renommée un mois donné
            groupe = groupe.rename(columns={"MT_RC": "MONTANT_RC"})
            verites.append(_verite("qualite", "COLONNE_RENOMMEE", [fichier], "MT_RC renommée en MONTANT_RC",
                                   "GSA", fichier))
        groupe.to_csv(dossier / fichier, sep=";", decimal=",", index=False, encoding="latin-1")
        fin_mois = pd.Period(mois, freq="M").end_time.normalize()
        livraisons.append(_livraison(rng, "GSA", fichier, fin_mois))
    return livraisons, pd.concat(verites, ignore_index=True), gsa["NUM_DECOMPTE"]


def exporter_opt(rng: np.random.Generator, lignes: pd.DataFrame, code_opt: pd.Series):
    """Écrit les factures mensuelles d'OptiTiers et la table de correspondance des bénéficiaires."""
    opt = lignes[lignes["canal"] == "OPT"].copy()
    benefs = opt["beneficiaire_id"].unique()
    cles = {b: f"OT-{k:06X}" for b, k in zip(benefs, rng.choice(16 ** 6, size=len(benefs), replace=False))}
    factures = pd.DataFrame({
        "claim_id": [f"CLM{i:08d}" for i in range(1, len(opt) + 1)],
        "contract_number": opt["contrat_id"].to_numpy(),
        "beneficiary_key": opt["beneficiaire_id"].map(cles).to_numpy(),
        "provider_id": opt["ps_id"].to_numpy(),
        "care_date": opt["date_soins"].to_numpy(),
        "invoice_date": opt["date_facture"].to_numpy(),
        "act_code": opt["code_acte"].map(code_opt).to_numpy(),
        "amount_billed": opt["frais_reels"].to_numpy(),
        "amount_ss": opt["montant_ro"].to_numpy(),
        "amount_complementary": opt["montant_rc"].to_numpy(),
        "basket_100": opt["panier_100_sante"].astype(bool).to_numpy(),
        "status": "ACCEPTED",
        "_num_decompte_gsa": opt["num_decompte_gsa"].to_numpy() if "num_decompte_gsa" in opt else None,
    })
    verites = []

    # Factures rejetées : une seconde soumission de la même facture, refusée par OptiTiers
    n = int(len(factures) * config.PROBA_FACTURE_REJETEE)
    rejets = factures.sample(n, random_state=int(rng.integers(1e9))).copy()
    rejets["claim_id"] = [f"CLM{i:08d}" for i in range(len(factures) + 1, len(factures) + n + 1)]
    rejets["invoice_date"] = rejets["invoice_date"] + pd.to_timedelta(rng.integers(1, 10, n), unit="D")
    rejets["status"] = "REJECTED"
    factures = pd.concat([factures, rejets], ignore_index=True)

    dossier = config.DOSSIER_DELEGATAIRES / "OPT"
    dossier.mkdir(parents=True, exist_ok=True)
    livraisons = []
    factures["_mois"] = factures["invoice_date"].dt.strftime("%Y-%m")
    for mois, groupe in factures.sort_values("invoice_date").groupby("_mois"):
        fichier = f"optitiers_{mois}.jsonl"
        sortie = groupe.drop(columns=["_mois", "_num_decompte_gsa"]).copy()
        sortie["care_date"] = sortie["care_date"].dt.strftime("%Y-%m-%d")
        sortie["invoice_date"] = sortie["invoice_date"].dt.strftime("%Y-%m-%d")
        sortie.to_json(dossier / fichier, orient="records", lines=True, force_ascii=False)
        fin_mois = pd.Period(mois, freq="M").end_time.normalize()
        livraisons.append(_livraison(rng, "OPT", fichier, fin_mois))

    # Correspondance des bénéficiaires, avec des orphelins (clés absentes)
    correspondance = pd.DataFrame({"beneficiary_key": list(cles.values()), "beneficiaire_id": list(cles.keys())})
    orphelins = correspondance.sample(int(len(correspondance) * config.TAUX_ORPHELINS_OPT),
                                      random_state=int(rng.integers(1e9)))
    correspondance = correspondance.drop(orphelins.index)
    correspondance.to_csv(dossier / "optitiers_mapping_beneficiaires.csv", sep=";", index=False)
    verites.append(_verite("qualite", "BENEFICIAIRE_OPT_ORPHELIN", orphelins["beneficiary_key"],
                           "clé OptiTiers absente de la table de correspondance", "OPT"))

    recouvrement = factures[(factures["status"] == "ACCEPTED") & factures["_num_decompte_gsa"].notna()]
    verites.append(_verite("information", "RECOUVREMENT_GSA_OPT",
                           recouvrement["claim_id"] + "|" + recouvrement["_num_decompte_gsa"],
                           "acte présent chez OptiTiers et chez GestiSanté", "OPT"))
    return livraisons, pd.concat(verites, ignore_index=True)


def exporter_mut(rng: np.random.Generator, lignes: pd.DataFrame, beneficiaires: pd.DataFrame,
                 care_family: pd.Series):
    """Écrit les fichiers trimestriels agrégés de Mutualys."""
    mut = lignes[lignes["canal"] == "MUT"].merge(
        beneficiaires[["beneficiaire_id", "sexe", "annee_naissance"]], on="beneficiaire_id", how="left")
    age = mut["date_soins"].dt.year - mut["annee_naissance"]
    mut["age_band"] = pd.cut(age, [-1, 19, 39, 59, 200], labels=["0-19", "20-39", "40-59", "60+"]).astype(str)
    mut["care_month"] = mut["date_soins"].dt.strftime("%Y%m").astype(int)
    mut["care_family"] = mut["code_acte"].map(care_family)
    mut["_trimestre"] = mut["date_paiement"].dt.to_period("Q")

    agregat = mut.groupby(["_trimestre", "contrat_id", "care_month", "care_family", "age_band", "sexe"],
                          observed=True).agg(
        n_acts=("qte", "sum"), n_consumers=("beneficiaire_id", "nunique"),
        total_expense=("frais_reels", "sum"), ss_reimb=("montant_ro", "sum"),
        compl_reimb=("montant_rc", "sum")).round(2).reset_index()
    agregat = agregat.rename(columns={"contrat_id": "contract_ref", "sexe": "gender"})

    dossier = config.DOSSIER_DELEGATAIRES / "MUT"
    dossier.mkdir(parents=True, exist_ok=True)
    livraisons, verites = [], []
    colonnes = ["contract_ref", "care_month", "care_family", "age_band", "gender", "n_acts", "n_consumers",
                "total_expense", "ss_reimb", "compl_reimb"]
    for trimestre, groupe in agregat.groupby("_trimestre"):
        fichier = f"mutualys_T{trimestre.quarter}_{trimestre.year}.xlsx"
        groupe[colonnes].to_excel(dossier / fichier, sheet_name="data", index=False)
        retard = 0
        if (trimestre.year, trimestre.quarter) == config.TRIMESTRE_MUT_EN_RETARD:
            retard = config.RETARD_MUT_JOURS
            verites.append(_verite("qualite", "FICHIER_EN_RETARD", [fichier],
                                   f"livré avec {retard} jours de retard", "MUT", fichier))
        livraisons.append(_livraison(rng, "MUT", fichier, trimestre.end_time.normalize(), retard))
    return livraisons, (pd.concat(verites, ignore_index=True) if verites else pd.DataFrame())
