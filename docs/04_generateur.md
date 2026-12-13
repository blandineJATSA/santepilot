# Générateur de données

## Objectif

Produire toutes les sources décrites dans le dictionnaire de données (`docs/01_data_dictionary.md`,
section 1) pour l'assureur fictif Orsalis et ses trois délégataires, avec :
- des montants réalistes, **calibrés sur Open DAMIR** ;
- des **anomalies de qualité et de fraude connues**, listées dans une vérité terrain, pour mesurer
  le taux de détection des contrôles du pipeline.

## Reproduire

```
python -m src.generateur.calibration   # nécessite les agrégats Open DAMIR (data/open_damir/)
python -m src.generateur               # nécessite seulement les tables de referentiels/
pytest                                 # tests des règles métier
```

La graine aléatoire (`GRAINE = 42`) garantit des données identiques à chaque exécution.

## Chaîne de génération

```
Open DAMIR → calibration → portefeuille → soins + fraude → part complémentaire → tarification
          → routage vers les délégataires → fichiers + anomalies de qualité → vérité terrain
```

| Étape | Module | Ce qui est produit |
|---|---|---|
| Calibration | `calibration.py` | Coût d'une unité par code, taux RO, profil âge × sexe, volume par personne |
| Référentiels | `referentiels.py` | Actes Orsalis (codes `PHA_3313`…), garanties, correspondance Mutualys |
| Portefeuille | `portefeuille.py` | Entreprises, contrats, bénéficiaires (familles), professionnels |
| Soins | `consommation.py` | Lignes de soins pendant la couverture, montants, part RC selon les garanties |
| Fraude | `fraude.py` | 4 comportements frauduleux injectés dans les soins payés |
| Tarification | `tarification.py` | Cotisations par contrat et encaissements mensuels |
| Exports | `exports.py` | Fichiers GestiSanté, OptiTiers, Mutualys, journal des livraisons, anomalies de qualité |

## Règles de calcul principales

- **Volume** : nombre d'unités par personne et par an calibré sur Open DAMIR (volume national ÷ population),
  modulé par un indice d'âge et par la durée de couverture. Une ligne regroupe plusieurs unités
  (par exemple, plusieurs boîtes de médicaments) : colonne `QTE`.
- **Frais réels** : coût moyen d'une unité du code × quantité × aléa log-normal × dérive annuelle
  (2023 : 0,94 ; 2024 : 0,97 ; 2025 : 1).
- **Part RO** : frais réels × taux de remboursement du code dans Open DAMIR.
- **Part RC** selon la garantie du contrat :
  - `pct_brss` : RO + RC plafonnés à X % de la BRSS, par acte ;
  - `forfait_eur` : forfait consommé acte après acte, par bénéficiaire, sur des fenêtres fixes de 2 ans
    (2023-2024, 2025-2026) ;
  - panier 100 % Santé : la complémentaire prend en charge tout le reste à charge.
- **Tarification** : prime pure 2023 par niveau de garantie ÷ S/P visé (78 %), avec un écart aléatoire
  par contrat. Les cotisations ne sont pas indexées : le S/P se dégrade avec la dérive des coûts.
- **Routage** : contrats Mutualys → Mutualys (agrégé) ; contrats GestiSanté → GestiSanté, sauf l'optique,
  le dentaire et l'audio en tiers payant (60 %), facturés par OptiTiers. 25 % de ces actes sont aussi
  renvoyés par GestiSanté (recouvrement à dédoublonner).
- **Fichiers** découpés par période de paiement (GestiSanté, Mutualys) ou de facturation (OptiTiers).

## Anomalies injectées et vérité terrain

`data/verite_terrain/anomalies_injectees.csv` : `categorie`, `type_anomalie`, `delegataire`, `fichier`,
`cle`, `detail`.

| Catégorie | Type | Clé | Contrôle attendu |
|---|---|---|---|
| qualite | DOUBLON | `NUM_DECOMPTE\|CODE_ACTE` | Dédoublonnage |
| qualite | DATE_SOINS_APRES_PAIEMENT | `NUM_DECOMPTE\|CODE_ACTE` | Quarantaine |
| qualite | COLONNE_RENOMMEE | Fichier de juin 2024 | Contrôle de schéma bloquant |
| qualite | FICHIER_EN_RETARD | Fichier Mutualys T3 2024 | Alerte de complétude (journal des livraisons) |
| qualite | BENEFICIAIRE_OPT_ORPHELIN | `beneficiary_key` | Signalement des orphelins |
| fraude | OPTICIEN_AU_PLAFOND | `ps_id` | Comparaison aux pairs |
| fraude | RENOUVELLEMENT_OPTIQUE_2_ANS | `beneficiaire_id` | Règle métier |
| fraude | SOINS_APRES_RADIATION | `beneficiaire_id` | Règle métier |
| fraude | PIC_OPTIQUE_DECEMBRE | `contrat_id` | Analyse de saisonnalité |
| information | REGULARISATION | `NUM_DECOMPTE\|CODE_ACTE` | Compensation P / R (pas une anomalie) |
| information | RECOUVREMENT_GSA_OPT | `claim_id\|NUM_DECOMPTE` | Dédoublonnage GestiSanté / OptiTiers |

## Hypothèses

Toutes dans `src/generateur/config.py`, marquées « Hypothèse » : population couverte (68 millions),
indice de consommation par âge, unités par ligne, composition des familles, délais de paiement et de
livraison, part du tiers payant, niveaux de garantie, S/P visé.

## Résultats de la génération (graine 42)

| Indicateur | Valeur | Référence |
|---|---|---|
| Entreprises / contrats / bénéficiaires | 400 / 900 / 28 125 | Dictionnaire : 400 / 900 / ~30 000 |
| Personnes-années couvertes | 59 971 | |
| Lignes de soins / fichiers | 2 154 709 / 90 | Dictionnaire : ~1,5 million |
| Frais réels par bénéficiaire et par an | 1 731 € | Open DAMIR : environ 2 000 à 2 300 € |
| Part Assurance Maladie | 66,1 % | Open DAMIR : 79,7 % (voir limites) |
| Part complémentaire | 25,1 % | |
| S/P 2023 / 2024 / 2025 | 77,8 % / 74,3 % / 81,6 % | Cible 2023 : 78 % |
| Lignes par canal | GSA 1 345 505, MUT 732 454, OPT 76 750 | |
| Durée de génération | 11 minutes | |

## Limites

- Codes Open DAMIR « À classer » et rémunérations forfaitaires exclus de la génération.
- Forfaits sur fenêtres fixes de 2 ans au lieu d'une période glissante.
- Un bénéficiaire garde la même tranche d'âge sur toute sa période de couverture.
- **Part Assurance Maladie plus faible qu'Open DAMIR (66,1 % contre 79,7 %)** : les dotations
  hospitalières, remboursées à 100 %, sont exclues de la génération, et le portefeuille est plus
  jeune que la population française, donc moins concerné par les affections de longue durée
  remboursées à 100 %. Conséquence : la part complémentaire est un peu surestimée.
- **Baisse du S/P en 2024** : effet des forfaits calculés sur des fenêtres fixes de 2 ans
  (consommés en 2023, il en reste moins à rembourser en 2024). Ce n'est pas un phénomène réel.
- **Durée de génération (11 minutes)** : due surtout à l'écriture des fichiers CSV et Excel.
  À optimiser en V2.
