# Dictionnaire de données

Toutes les données sont **synthétiques** et générées par `data_generation/`. Les coûts moyens par acte,
âge et sexe sont calibrés sur **Open DAMIR** (dépenses de l'Assurance Maladie, data.gouv.fr).
Période couverte : **janvier 2023 à décembre 2025** (36 mois). Volume cible : environ 400 entreprises,
900 contrats, 30 000 bénéficiaires, 1,5 million d'actes.

Le dictionnaire suit les trois couches du lakehouse : **sources brutes** (telles que reçues, couche
bronze), **silver** (format commun), **gold** (modèle en étoile pour les tableaux de bord).

---

## 1. Sources brutes

### 1.1 Référentiels de l'assureur (SI Orsalis)

#### `entreprises.csv`

| Colonne | Type | Description |
|---|---|---|
| entreprise_id | string | Identifiant (`ENT_0001`) |
| raison_sociale | string | Nom fictif |
| code_naf_section | string | Section NAF (A à U) |
| libelle_secteur | string | Libellé du secteur |
| tranche_effectif | string | `1-9`, `10-49`, `50-249`, `250+` |
| departement | string | Département du siège |

#### `contrats.csv`

| Colonne | Type | Description |
|---|---|---|
| contrat_id | string | Identifiant (`CTR_00001`) |
| entreprise_id | string | Référence entreprise |
| delegataire_gestion | string | `GSA` (GestiSanté) ou `MUT` (Mutualys) |
| niveau_garantie | string | `base`, `confort`, `premium` |
| date_effet | date | Début du contrat |
| date_fin | date | Fin du contrat, vide si en cours |
| cotisation_mensuelle_isole | decimal | Cotisation mensuelle par salarié seul (€) |
| cotisation_mensuelle_famille | decimal | Cotisation mensuelle par salarié avec famille (€) |
| part_employeur_pct | decimal | Part payée par l'employeur (≥ 50 %) |

#### `garanties.csv`

| Colonne | Type | Description |
|---|---|---|
| niveau_garantie | string | `base`, `confort`, `premium` |
| poste | string | Poste de soins |
| type_plafond | string | `pct_brss` ou `forfait_eur` |
| valeur_plafond | decimal | Ex. 200 (% BRSS) ou 300 (€) |
| periodicite | string | `acte`, `annuelle`, `2_ans` (optique adulte) |

#### `beneficiaires.csv`

| Colonne | Type | Description |
|---|---|---|
| beneficiaire_id | string | Identifiant **pseudonymisé** (`BEN_000001`) |
| contrat_id | string | Contrat de rattachement |
| assure_principal_id | string | Bénéficiaire salarié dont dépend l'ayant droit |
| lien | string | `assure`, `conjoint`, `enfant` |
| sexe | string | `F`, `M` |
| annee_naissance | int | Année seule (minimisation des données) |
| date_affiliation | date | Entrée dans le contrat |
| date_radiation | date | Sortie, vide si toujours couvert |

#### `cotisations.csv`

| Colonne | Type | Description |
|---|---|---|
| contrat_id | string | Contrat |
| mois | string | `AAAA-MM` |
| nb_beneficiaires_couverts | int | Bénéficiaires couverts dans le mois |
| montant_cotisation | decimal | Cotisations encaissées dans le mois (€) |

#### `referentiel_actes.csv`

| Colonne | Type | Description |
|---|---|---|
| code_acte | string | Code interne Orsalis (`CONS_GEN`, `OPT_VERRE_SIMPLE`…) |
| libelle | string | Libellé |
| poste | string | `soins_courants`, `pharmacie`, `hospitalisation`, `optique`, `dentaire`, `audio` |
| sous_poste | string | Ex. `consultation_generaliste`, `prothese_dentaire` |
| panier_100_sante | boolean | Acte d'un panier 100 % Santé |
| brss_reference | decimal | BRSS moyenne (€), calibrée sur Open DAMIR |

#### `professionnels.csv`

| Colonne | Type | Description |
|---|---|---|
| ps_id | string | Identifiant pseudonymisé (`PS_00001`) |
| type_ps | string | `generaliste`, `specialiste`, `pharmacie`, `opticien`, `dentiste`, `audioprothesiste`, `etablissement` |
| departement | string | Département d'exercice |

### 1.2 Délégataire GestiSanté (`GSA`) — mensuel, une ligne par acte

Fichier `gestisante_prestations_AAAAMM.csv` — séparateur `;`, décimales `,`, dates `JJ/MM/AAAA`, encodage `latin-1`.

| Colonne | Type | Description |
|---|---|---|
| NUM_CONTRAT | string | Contrat (`CTR_00001`) |
| ID_BENEF | string | Bénéficiaire (`BEN_000001`) |
| NUM_DECOMPTE | string | Numéro du décompte de remboursement |
| TYPE_MVT | string | `P` paiement, `R` régularisation (annulation ou correction d'un mois précédent) |
| DT_SOINS | date | Date des soins |
| DT_PAIEMENT | date | Date du remboursement |
| CODE_ACTE | string | Code de l'acte (référentiel GestiSanté, proche du référentiel Orsalis) |
| QTE | int | Quantité |
| FRAIS_REELS | decimal | Montant facturé (€) |
| BASE_SS | decimal | BRSS (€) |
| MT_RO | decimal | Part Sécurité sociale (€) |
| MT_RC | decimal | Part complémentaire (€) |
| ID_PS | string | Professionnel de santé |
| TOP_TP | string | `O` si tiers payant, `N` sinon |

### 1.3 Délégataire Mutualys Services (`MUT`) — trimestriel, agrégé

Fichier `mutualys_T{trimestre}_{année}.xlsx`, une feuille `data`, colonnes en anglais, décimales `.`.

| Colonne | Type | Description |
|---|---|---|
| contract_ref | string | Contrat (`CTR_00001`) |
| care_month | int | Mois de soins `AAAAMM` |
| care_family | string | Famille d'actes Mutualys (`OPTICAL`, `DENTAL_PROSTHESIS`, `GP_VISIT`…) |
| age_band | string | `0-19`, `20-39`, `40-59`, `60+` |
| gender | string | `F`, `M` |
| n_acts | int | Nombre d'actes |
| n_consumers | int | Bénéficiaires distincts ayant consommé |
| total_expense | decimal | Frais réels (€) |
| ss_reimb | decimal | Part Sécurité sociale (€) |
| compl_reimb | decimal | Part complémentaire (€) |

Pas d'identifiant de bénéficiaire ni de professionnel : les analyses fines (fraude, coût par
bénéficiaire individuel) ne sont pas possibles sur ce périmètre.

### 1.4 Délégataire OptiTiers (`OPT`) — mensuel, une ligne par facture de tiers payant

Fichier `optitiers_AAAA-MM.jsonl` (un objet JSON par ligne), dates ISO.

| Champ | Type | Description |
|---|---|---|
| claim_id | string | Identifiant de la facture |
| contract_number | string | Contrat (`CTR_00001`) |
| beneficiary_key | string | Identifiant propre à OptiTiers (`OT-8F3A21`) |
| provider_id | string | Professionnel (`PS_00001`) |
| care_date | date | Date des soins |
| invoice_date | date | Date de facturation |
| act_code | string | Code OptiTiers (`OPT-VERRE-SIMPLE`, `DEN-COURONNE`…) |
| amount_billed | decimal | Frais réels (€) |
| amount_ss | decimal | Part Sécurité sociale (€) |
| amount_complementary | decimal | Part complémentaire (€) |
| basket_100 | boolean | Panier 100 % Santé |
| status | string | `ACCEPTED` ou `REJECTED` |

Fichier complémentaire `optitiers_mapping_beneficiaires.csv` : correspondance `beneficiary_key` ↔
`beneficiaire_id`.

**Recouvrement volontaire** : une partie des actes d'optique, de dentaire et d'audio des contrats gérés
par GestiSanté apparaît aussi chez OptiTiers. Le pipeline doit les dédoublonner.

### 1.5 Open DAMIR (données publiques)

Extraction mensuelle des remboursements de l'Assurance Maladie, tous régimes. Utilisée pour :

- calibrer les coûts moyens du générateur (par prestation, âge, sexe) ;
- construire un indicateur de **comparaison au marché** (`gold.bench_marche_poste_mois`).

---

## 2. Anomalies injectées volontairement

Comme dans un vrai flux, les fichiers contiennent des défauts que le pipeline doit détecter.
Leur liste sert à **valider** les contrôles qualité et les alertes.

| Type | Anomalie injectée | Contrôle attendu |
|---|---|---|
| Qualité | Doublons de lignes dans un fichier GestiSanté | Dédoublonnage sur `NUM_DECOMPTE` + `CODE_ACTE` |
| Qualité | Dates de soins postérieures à la date de paiement | Rejet en quarantaine |
| Qualité | Une colonne renommée un mois donné (`MT_RC` → `MONTANT_RC`) | Contrôle de schéma bloquant |
| Qualité | Fichier Mutualys d'un trimestre livré en retard | Alerte de complétude |
| Qualité | Bénéficiaires OptiTiers absents de la table de correspondance | Signalement des orphelins |
| Fraude | Opticiens facturant systématiquement au plafond de garantie | Comparaison aux pairs |
| Fraude | Renouvellement d'équipement optique adulte en moins de 2 ans | Règle métier |
| Fraude | Soins après la date de radiation du bénéficiaire | Règle métier |
| Fraude | Pic de consommation optique en décembre sur certains contrats | Analyse de saisonnalité |

---

## 3. Couche silver (format commun)

### `silver.prestations` — une ligne par acte (ou par agrégat pour Mutualys)

| Colonne | Type | Description |
|---|---|---|
| prestation_id | string | Clé technique unique |
| source | string | `GSA`, `MUT`, `OPT` |
| niveau_detail | string | `acte` ou `agrege` |
| contrat_id | string | Contrat |
| beneficiaire_id | string | Bénéficiaire, vide si agrégé |
| ps_id | string | Professionnel, vide si absent |
| date_soins | date | Date des soins (1er du mois si agrégé) |
| date_paiement | date | Date de paiement, vide si absente |
| code_acte | string | Code du référentiel Orsalis après correspondance |
| poste | string | Poste de soins |
| nb_actes | int | Quantité ou nombre d'actes |
| nb_consommants | int | Agrégé uniquement |
| frais_reels | decimal | € |
| montant_ro | decimal | € |
| montant_rc | decimal | € |
| tranche_age, sexe | string | Agrégé uniquement |
| fichier_source | string | Nom du fichier d'origine (traçabilité) |
| date_chargement | timestamp | Date de chargement |

Autres tables silver : `contrats`, `entreprises`, `beneficiaires`, `cotisations`, `referentiel_actes`,
`professionnels`, `dq_resultats` (résultat de chaque contrôle qualité par fichier).

---

## 4. Couche gold (modèle en étoile)

| Table | Grain | Contenu principal |
|---|---|---|
| `dim_entreprise` | Une entreprise | Secteur, taille, département |
| `dim_contrat` | Un contrat | Niveau de garantie, délégataire, dates |
| `dim_beneficiaire` | Un bénéficiaire | Lien, sexe, tranche d'âge |
| `dim_acte` | Un code acte | Poste, sous-poste, 100 % Santé |
| `dim_professionnel` | Un professionnel | Type, département |
| `dim_delegataire` | Un délégataire | Fréquence, format, niveau de détail |
| `dim_temps` | Un jour | Mois, trimestre, année |
| `fct_prestations` | Un acte ou un agrégat | Montants, quantités, clés des dimensions |
| `fct_cotisations` | Un contrat × un mois | Cotisations, bénéficiaires couverts |
| `agg_sp_contrat_mois` | Un contrat × un mois | Prestations RC, cotisations, S/P, S/P projeté |
| `agg_derive_poste` | Un poste × une année | Coût par bénéficiaire, fréquence, coût par acte, dérive |
| `bench_marche_poste_mois` | Un poste × un mois | Dépense nationale Open DAMIR, base 100 |
| `alertes_fraude` | Une alerte | Type, niveau (professionnel, bénéficiaire, contrat), montant à risque |
| `dq_suivi_delegataires` | Un fichier reçu | Délai, complétude, contrôles passés ou échoués |




## Source réelle : Open DAMIR (Assurance Maladie)

- **Contenu** : remboursements de soins tous régimes, agrégés, un fichier par mois.
- **Mois utilisé** : mars 2025 (`A202503.csv`, 5,8 Go, non versionné).
- **Format** : CSV, séparateur `;`, encodage latin-1.
- **Documentation** : descriptif officiel des variables (fichier Excel fourni avec les données).

| Colonne | Signification | Usage dans SantéPilot |
|---|---|---|
| `FLT_PAI_MNT` | Dépense (honoraires payés) | Coût total des soins |
| `FLT_REM_MNT` | Remboursement Assurance Maladie (part légale) | Part RO |
| `FLT_DEP_MNT` | Dépassement d'honoraires (médecins uniquement) | Dépassements |
| `PRS_REM_BSE` | Base de remboursement | BRSS |
| `FLT_ACT_QTE` | Nombre d'actes | Volumes |
| `PRS_NAT` | Nature de prestation (1 570 codes) | Regroupement en postes de soins |
| `AGE_BEN_SNDS` | Tranche d'âge (99 = inconnu) | Analyse par âge |
| `BEN_SEX_COD` | Sexe (1 = homme, 2 = femme) | Analyse par sexe |

**Filtres appliqués** : `TOP_PS5_TRG = 1`, `ASU_NAT = 10`.
**Détail des choix** : `notebooks/00_exploration_open_damir.ipynb`.