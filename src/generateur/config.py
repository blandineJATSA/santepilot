"""Paramètres du générateur de données SantéPilot.

Les valeurs marquées « Hypothèse » sont des choix de modélisation : chacune est vérifiée
par le contrôle de vraisemblance affiché à la fin de la génération.
"""
from datetime import date
from pathlib import Path

# --- Chemins -----------------------------------------------------------------
RACINE = Path(__file__).resolve().parents[2]
DOSSIER_REFERENTIELS = RACINE / "referentiels"
DOSSIER_OPEN_DAMIR = RACINE / "data" / "open_damir"
DOSSIER_ORSALIS = RACINE / "data" / "orsalis"
DOSSIER_DELEGATAIRES = RACINE / "data" / "delegataires"
DOSSIER_VERITE = RACINE / "data" / "verite_terrain"

FICHIER_CALIBRATION_ACTES = DOSSIER_REFERENTIELS / "calibration_actes.csv"
FICHIER_CALIBRATION_PROFIL = DOSSIER_REFERENTIELS / "calibration_profil.csv"
FICHIER_CALIBRATION_VOLUME = DOSSIER_REFERENTIELS / "calibration_volume.csv"

# --- Reproductibilité et période ---------------------------------------------
GRAINE = 42
DEBUT = date(2023, 1, 1)
FIN = date(2025, 12, 31)

# Hypothèse : dérive des coûts unitaires (inflation médicale), base 1 = 2025, année calibrée.
COEF_DERIVE = {2023: 0.94, 2024: 0.97, 2025: 1.00}

# --- Portefeuille ------------------------------------------------------------
NB_ENTREPRISES = 400
NB_CONTRATS = 900
NB_BENEFICIAIRES = 30_000  # cible approximative (la taille des familles est aléatoire)

DEPARTEMENTS = ["75", "92", "93", "94", "69", "13", "31", "33", "44", "59", "67", "06", "34", "35", "38"]

# Sections NAF (code, libellé, poids)
SECTEURS = [
    ("C", "Industrie manufacturière", 0.14), ("F", "Construction", 0.10),
    ("G", "Commerce", 0.18), ("H", "Transports et entreposage", 0.06),
    ("I", "Hébergement et restauration", 0.07), ("J", "Information et communication", 0.08),
    ("K", "Activités financières et d'assurance", 0.05), ("M", "Activités spécialisées, scientifiques et techniques", 0.12),
    ("N", "Activités de services administratifs", 0.08), ("Q", "Santé humaine et action sociale", 0.08),
    ("A", "Agriculture", 0.02), ("S", "Autres activités de services", 0.02),
]

# Tranche d'effectif : (poids parmi les entreprises, nombre moyen de salariés assurés)
TRANCHES_EFFECTIF = {"1-9": (0.40, 4), "10-49": (0.35, 20), "50-249": (0.18, 90), "250+": (0.07, 350)}

DELEGATAIRES_GESTION = {"GSA": 0.60, "MUT": 0.40}
NIVEAUX = {"base": 0.35, "confort": 0.45, "premium": 0.20}

# Hypothèse : composition des familles
PROBA_CONJOINT = 0.45
NB_ENFANTS_MOYEN = 0.9
PROBA_RADIATION = 0.25  # part des assurés qui quittent leur contrat pendant la période
PROBA_RESILIATION_CONTRAT = 0.08

# --- Consommation ------------------------------------------------------------
# Hypothèse : consommation relative selon l'âge (indice), niveau moyen calibré sur Open DAMIR.
INDICE_CONSOMMATION_AGE = {0: 0.6, 20: 0.6, 30: 0.7, 40: 0.8, 50: 1.0, 60: 1.3, 70: 1.7, 80: 2.1}

# Hypothèse : population couverte par Open DAMIR, pour passer du volume national au volume par personne
POPULATION_COUVERTE = 68_000_000

# Hypothèse : nombre moyen d'unités Open DAMIR par ligne de remboursement
# (une ordonnance de pharmacie compte plusieurs boîtes, un bilan plusieurs analyses).
UNITES_PAR_LIGNE = {"Pharmacie": 4.0, "Analyses": 5.0, "Auxiliaires médicaux": 3.0,
                    "Matériel médical": 3.0, "Transport": 2.0}

DISPERSION_MONTANT = 0.40

# Hypothèse : délai moyen entre soins et paiement (jours)
DELAI_PAIEMENT_JOURS = {"GSA": 12, "MUT": 25, "OPT": 3}

# Hypothèse : part des actes d'optique, dentaire et audio des contrats GestiSanté passés en tiers payant
# OptiTiers, et part de ceux-ci que GestiSanté renvoie aussi dans son propre fichier (recouvrement).
PROBA_TIERS_PAYANT_OPT = 0.60
PROBA_RECOUVREMENT = 0.25
PROBA_FACTURE_REJETEE = 0.03

# Codes Open DAMIR qui ne sont pas des soins à un patient
MOTS_EXCLUS = ["DOTATION", "FORFAIT PATIENTELE", "REMU", "CONTRAT", "ROSP", "AIDE"]

# --- Garanties : (type_plafond, valeur, périodicité) par niveau et par poste ----
GARANTIES = {
    "base": {"soins_courants": ("pct_brss", 100, "acte"), "pharmacie": ("pct_brss", 100, "acte"),
             "hospitalisation": ("pct_brss", 100, "acte"), "optique": ("forfait_eur", 100, "2_ans"),
             "dentaire": ("pct_brss", 125, "acte"), "audio": ("forfait_eur", 300, "2_ans")},
    "confort": {"soins_courants": ("pct_brss", 150, "acte"), "pharmacie": ("pct_brss", 100, "acte"),
                "hospitalisation": ("pct_brss", 200, "acte"), "optique": ("forfait_eur", 250, "2_ans"),
                "dentaire": ("pct_brss", 200, "acte"), "audio": ("forfait_eur", 600, "2_ans")},
    "premium": {"soins_courants": ("pct_brss", 250, "acte"), "pharmacie": ("pct_brss", 100, "acte"),
                "hospitalisation": ("pct_brss", 300, "acte"), "optique": ("forfait_eur", 450, "2_ans"),
                "dentaire": ("pct_brss", 350, "acte"), "audio": ("forfait_eur", 1200, "2_ans")},
}

# --- Tarification --------------------------------------------------------------
# Hypothèse : cotisations fixées pour viser ce S/P moyen sur 2023 (non indexées ensuite :
# la dérive des coûts fait monter le S/P, comme dans un portefeuille mal indexé).
SP_CIBLE_2023 = 0.78
DISPERSION_TARIF_CONTRAT = 0.15  # écart de tarif entre contrats (contrats rentables ou déficitaires)

# --- Livraisons des fichiers : délai contractuel de réception (jours après la période)
DELAI_LIVRAISON = {"GSA": (3, 10), "OPT": (1, 5), "MUT": (20, 35)}
SLA_LIVRAISON_JOURS = {"GSA": 10, "OPT": 7, "MUT": 45}

# --- Anomalies ---------------------------------------------------------------
TAUX_DOUBLONS_GSA = 0.003
TAUX_DATES_INVERSEES = 0.002
TAUX_REGULARISATION_GSA = 0.003
MOIS_COLONNE_RENOMMEE = "202406"     # fichier GestiSanté où MT_RC devient MONTANT_RC
TRIMESTRE_MUT_EN_RETARD = (2024, 3)
RETARD_MUT_JOURS = 95
TAUX_ORPHELINS_OPT = 0.01

NB_OPTICIENS_FRAUDEURS = 4
NB_RENOUVELLEMENTS_FRAUDULEUX = 150
NB_SOINS_APRES_RADIATION = 300
NB_CONTRATS_PIC_DECEMBRE = 5
FACTEUR_PIC_DECEMBRE = 4
