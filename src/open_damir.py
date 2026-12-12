"""Fonctions de lecture de la documentation Open DAMIR."""
from pathlib import Path

import pandas as pd


def lire_modalites(chemin: Path) -> pd.DataFrame:
    """Transforme l'onglet MOD OPEN DAMIR en table variable | code | libelle."""
    brut = pd.read_excel(chemin, sheet_name="MOD OPEN DAMIR", header=None, usecols=[0, 1])
    brut.columns = ["code", "libelle"]

    texte = brut["code"].astype(str)
    est_entete = texte.str.fullmatch(r"[A-Z0-9_]+") & texte.str.contains("_")
    brut["variable"] = brut["code"].where(est_entete).ffill()

    modalites = brut[~est_entete & brut["libelle"].notna() & brut["variable"].notna()]
    modalites = modalites[["variable", "code", "libelle"]].reset_index(drop=True)
    modalites["code"] = pd.to_numeric(modalites["code"], errors="coerce")
    return modalites