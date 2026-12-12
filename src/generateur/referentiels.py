"""Référentiels de l'assureur Orsalis : actes, garanties et correspondances des délégataires.

Chaque code Open DAMIR (`PRS_NAT`) retenu par la calibration devient un acte Orsalis :
- code interne Orsalis : préfixe du sous-poste + numéro, ex. `PHA_3313`, `OPT_3504` ;
- code GestiSanté (« proche ») : même code sans tiret bas, ex. `PHA3313` ;
- code OptiTiers : préfixe et numéro séparés par un tiret, ex. `OPT-3504`.
"""
import pandas as pd

from . import config

# Sous-poste de calibration → (poste Orsalis, préfixe de code)
POSTES_ORSALIS = {
    "Honoraires médicaux": ("soins_courants", "HON"),
    "Auxiliaires médicaux": ("soins_courants", "AUX"),
    "Analyses": ("soins_courants", "BIO"),
    "Imagerie": ("soins_courants", "IMG"),
    "Matériel médical": ("soins_courants", "MAT"),
    "Transport": ("soins_courants", "TRA"),
    "Pharmacie": ("pharmacie", "PHA"),
    "Séjours": ("hospitalisation", "HOS"),
    "Dentaire": ("dentaire", "DEN"),
    "Optique": ("optique", "OPT"),
    "Aides auditives": ("audio", "AUD"),
}

# Sous-poste Orsalis → famille d'actes Mutualys
FAMILLES_MUTUALYS = {
    "honoraires_generaliste": "GP_VISIT", "honoraires_specialiste": "SPECIALIST_VISIT",
    "auxiliaires_medicaux": "PARAMEDICAL", "analyses": "LAB", "imagerie": "IMAGING",
    "materiel_medical": "MEDICAL_DEVICE", "transport": "TRANSPORT", "pharmacie": "PHARMACY",
    "sejours": "HOSPITAL", "soins_dentaires": "DENTAL_CARE", "prothese_dentaire": "DENTAL_PROSTHESIS",
    "orthodontie": "ORTHODONTICS", "verres": "OPTICAL", "monture": "OPTICAL", "lentilles": "OPTICAL",
    "optique_autre": "OPTICAL", "aides_auditives": "HEARING",
}

# Sous-poste Orsalis → type de professionnel de santé (absent : pas de professionnel identifié)
TYPE_PROFESSIONNEL = {
    "honoraires_generaliste": "generaliste", "honoraires_specialiste": "specialiste",
    "imagerie": "specialiste", "pharmacie": "pharmacie", "sejours": "etablissement",
    "soins_dentaires": "dentiste", "prothese_dentaire": "dentiste", "orthodontie": "dentiste",
    "verres": "opticien", "monture": "opticien", "lentilles": "opticien", "optique_autre": "opticien",
    "aides_auditives": "audioprothesiste",
}


def _sous_poste_orsalis(sous_poste: str, libelle: str) -> str:
    """Affine le sous-poste de calibration à partir du libellé de l'acte."""
    texte = str(libelle).upper()
    if sous_poste == "Honoraires médicaux":
        return "honoraires_generaliste" if "GENERAL" in texte else "honoraires_specialiste"
    if sous_poste == "Dentaire":
        if "ORTHODONT" in texte:
            return "orthodontie"
        if any(mot in texte for mot in ["PROTHESE", "COURONNE", "INLAY", "BRIDGE"]):
            return "prothese_dentaire"
        return "soins_dentaires"
    if sous_poste == "Optique":
        if "VERRE" in texte:
            return "verres"
        if "MONTURE" in texte:
            return "monture"
        if "LENTILLE" in texte:
            return "lentilles"
        return "optique_autre"
    noms = {"Auxiliaires médicaux": "auxiliaires_medicaux", "Analyses": "analyses",
            "Imagerie": "imagerie", "Matériel médical": "materiel_medical", "Transport": "transport",
            "Pharmacie": "pharmacie", "Séjours": "sejours", "Aides auditives": "aides_auditives"}
    return noms[sous_poste]


def construire_referentiel_actes(cal_actes: pd.DataFrame) -> pd.DataFrame:
    """Référentiel d'actes Orsalis, avec les paramètres de coût issus de la calibration."""
    ref = cal_actes.copy()
    ref["poste"] = ref["sous_poste"].map(lambda sp: POSTES_ORSALIS[sp][0])
    prefixe = ref["sous_poste"].map(lambda sp: POSTES_ORSALIS[sp][1])
    ref["code_acte"] = prefixe + "_" + ref["PRS_NAT"].astype(str)
    ref["code_gsa"] = prefixe + ref["PRS_NAT"].astype(str)
    ref["code_opt"] = prefixe + "-" + ref["PRS_NAT"].astype(str)
    ref["sous_poste_calibration"] = ref["sous_poste"]
    ref["sous_poste"] = [_sous_poste_orsalis(sp, lib) for sp, lib in zip(ref["sous_poste"], ref["libelle"])]
    libelle = ref["libelle"].fillna("").str.upper()
    ref["panier_100_sante"] = libelle.str.contains("RAC 0|CLASSE A|PANIER 1", regex=True)
    ref["brss_reference"] = (ref["cout_moyen_acte"] * ref["ratio_base"]).round(2)
    ref["care_family"] = ref["sous_poste"].map(FAMILLES_MUTUALYS)
    ref["type_ps"] = ref["sous_poste"].map(TYPE_PROFESSIONNEL)
    return ref


def table_referentiel_actes(ref: pd.DataFrame) -> pd.DataFrame:
    """Colonnes publiées dans `referentiel_actes.csv` (dictionnaire de données, section 1.1)."""
    return ref[["code_acte", "libelle", "poste", "sous_poste", "panier_100_sante", "brss_reference"]]


def table_garanties() -> pd.DataFrame:
    """Garanties par niveau et par poste (dictionnaire de données, `garanties.csv`)."""
    lignes = [
        {"niveau_garantie": niveau, "poste": poste, "type_plafond": type_plafond,
         "valeur_plafond": valeur, "periodicite": periodicite}
        for niveau, postes in config.GARANTIES.items()
        for poste, (type_plafond, valeur, periodicite) in postes.items()
    ]
    return pd.DataFrame(lignes)


def table_correspondance_mutualys() -> pd.DataFrame:
    """Famille d'actes Mutualys → poste Orsalis (référentiel versionné utilisé en silver)."""
    poste_par_sous_poste = {
        "honoraires_generaliste": "soins_courants", "honoraires_specialiste": "soins_courants",
        "auxiliaires_medicaux": "soins_courants", "analyses": "soins_courants",
        "imagerie": "soins_courants", "materiel_medical": "soins_courants",
        "transport": "soins_courants", "pharmacie": "pharmacie", "sejours": "hospitalisation",
        "soins_dentaires": "dentaire", "prothese_dentaire": "dentaire", "orthodontie": "dentaire",
        "verres": "optique", "aides_auditives": "audio",
    }
    return (pd.DataFrame({"sous_poste": list(poste_par_sous_poste), "poste": list(poste_par_sous_poste.values())})
            .assign(care_family=lambda d: d["sous_poste"].map(FAMILLES_MUTUALYS))
            [["care_family", "poste"]].drop_duplicates().reset_index(drop=True))
