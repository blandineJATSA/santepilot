# Spécification de la couche silver

**Objet** : définir, avant tout développement, le format commun des prestations et
les règles de qualité de la couche silver. Chaque règle est justifiée par un constat
du notebook `02_exploration_delegataires.ipynb`.

## 1. Format commun : `silver.prestations`

Une ligne = un acte payé (GestiSanté, OptiTiers) ou un total (Mutualys).

| Colonne silver | Type | GestiSanté (CSV) | OptiTiers (JSON) | Mutualys (Excel) |
|---|---|---|---|---|
| `prestation_id` | string | `GSA` + `NUM_DECOMPTE` + `CODE_ACTE` + `TYPE_MVT` | `OPT` + `claim_id` | `MUT` + fichier + clé d'agrégat |
| `source` | string | `GSA` | `OPT` | `MUT` |
| `niveau_detail` | string | `acte` | `acte` | `agrege` |
| `contrat_id` | string | `NUM_CONTRAT` | `contract_number` | `contract_ref` |
| `beneficiaire_id` | string | `ID_BENEF` | `beneficiary_key` traduite par la table de correspondance | vide |
| `ps_id` | string | `ID_PS` (vide pour AUX, BIO, TRA, MAT) | `provider_id` | vide |
| `type_mvt` | string | `TYPE_MVT` (`P` ou `R`) | `P` (factures acceptées uniquement) | `P` |
| `date_soins` | date | `DT_SOINS` (JJ/MM/AAAA) | `care_date` (ISO) | 1er jour de `care_month` |
| `date_paiement` | date | `DT_PAIEMENT` (JJ/MM/AAAA) | `invoice_date` (ISO) | vide |
| `code_acte` | string | `CODE_ACTE` : `PHA3313` → `PHA_3313` | `act_code` : `PHA-3313` → `PHA_3313` | vide |
| `poste` | string | via `referentiel_actes` | via `referentiel_actes` | `care_family` via `correspondance_mutualys` |
| `nb_actes` | int | `QTE` | 1 | `n_acts` |
| `nb_consommants` | int | vide | vide | `n_consumers` |
| `frais_reels` | decimal(12,2) | `FRAIS_REELS` (virgule → point) | `amount_billed` | `total_expense` |
| `montant_ro` | decimal(12,2) | `MT_RO` | `amount_ss` | `ss_reimb` |
| `montant_rc` | decimal(12,2) | `MT_RC` | `amount_complementary` | `compl_reimb` |
| `tranche_age` | string | vide | vide | `age_band` (vide → `inconnu`) |
| `sexe` | string | vide | vide | `gender` |
| `fichier_source` | string | nom du fichier | nom du fichier | nom du fichier |
| `date_chargement` | timestamp | heure de traitement | heure de traitement | heure de traitement |

**Principes de traduction**
- Les noms de colonnes sont ceux d'Orsalis, en français et en minuscules.
- Les codes d'actes sont ramenés au référentiel Orsalis (`PHA_3313`).
- Les montants sont en `decimal(12,2)`, jamais en flottant (constat : arrondis d'un centime).
- Les dates sont de vraies dates ; le mois de paiement d'un fichier n'est jamais
  utilisé comme date de soins (constat : fichiers découpés par mois de paiement).
- Une information absente d'une source reste vide : on n'invente aucune valeur.
## 2. Niveaux de sévérité

| Sévérité | Effet | Exemple |
|---|---|---|
| **Bloquant** | Le fichier entier est écarté ; rien n'est chargé tant qu'il n'est pas corrigé | Colonne manquante |
| **Rejet** | La ligne est écartée en quarantaine, avec son motif ; le reste du fichier est chargé | Soin daté après le paiement |
| **Écart normal** | La ligne est retirée parce qu'elle est redondante ; elle est tracée, sans action du délégataire | Doublon, recouvrement |
| **Alerte** | La ligne est conservée, mais signalée | Soin avant l'année de naissance |

Aucune ligne ne disparaît sans trace : toute ligne retirée de `silver.prestations`
figure dans `silver.quarantaine`, avec sa catégorie et son motif.

## 3. Catalogue des règles

### 3.1 Règles sur les fichiers

| Id | Règle | Sources | Sévérité | Justification (exploration) |
|---|---|---|---|---|
| RQ-F01 | Le fichier contient exactement les colonnes attendues | Toutes | Bloquant | GSA juin 2024 : `MT_RC` renommée `MONTANT_RC` (37 190 lignes) |
| RQ-F02 | Le fichier est reçu dans le délai contractuel (GSA 10 j, OPT 7 j, MUT 45 j après la fin de période) | Toutes | Alerte | MUT T3 2024 reçu après 118 jours |
| RQ-F03 | Chaque période attendue (mois ou trimestre) a son fichier | Toutes | Alerte | Préventive (aucun cas) |

### 3.2 Règles sur les lignes

| Id | Règle | Sources | Sévérité | Justification (exploration) |
|---|---|---|---|---|
| RQ-L01 | Les dates, montants et quantités se convertissent dans leur type | Toutes | Rejet | Q6 : 0 cas, préventive |
| RQ-L02 | Les valeurs codées sont permises (`TYPE_MVT`, `TOP_TP`, `status`, `gender`, `care_family`) | Toutes | Rejet | Q6 : 0 cas, préventive |
| RQ-L03 | Une même clé n'apparaît qu'une fois ; si les lignes sont identiques, une seule est gardée | GSA | Écart normal (DOUBLON) | Q5 : 4 118 paires identiques dans un même fichier |
| RQ-L04 | Deux lignes de même clé avec des contenus différents sont toutes deux écartées | GSA | Rejet (CONFLIT) | Préventive (aucun cas) |
| RQ-L05 | Date de soins ≤ date de paiement | GSA, OPT | Rejet | Q7 : 2 741 lignes GSA |
| RQ-L06 | Date de soins comprise entre le 01/01/2023 et le 31/12/2025 | Toutes | Rejet | Q7 : 84 lignes GSA (incluses dans RQ-L05) |
| RQ-L07 | RO + RC ≤ frais réels + 0,01 € | Toutes | Rejet | Q7 : seulement des écarts d'arrondi d'un centime |
| RQ-L08 | Montants positifs pour un paiement P, négatifs pour une régularisation R | GSA | Rejet | Q7 : 0 cas, préventive |
| RQ-L09 | Le bénéficiaire est connu d'Orsalis (pour OPT : la clé a une correspondance) | GSA, OPT | Rejet | Q8 : 806 factures OPT orphelines (169 clés, 53 409 €) |
| RQ-L10 | Le contrat est connu et géré par le bon délégataire | Toutes | Rejet | Q8 : 0 cas, préventive |
| RQ-L11 | Le bénéficiaire est rattaché au contrat de la ligne | GSA, OPT | Rejet | Q8 : 0 cas, préventive |
| RQ-L12 | L'acte existe dans le référentiel (pour MUT : la famille a un poste) | Toutes | Rejet | Q8 : 0 cas, préventive |
| RQ-L13 | Le professionnel est renseigné et connu pour les familles HON, IMG, PHA, DEN, OPT, AUD, HOS | GSA, OPT | Rejet | Q4 : vides structurels pour AUX, BIO, TRA, MAT uniquement |
| RQ-L14 | Un paiement P a lieu pendant la couverture du bénéficiaire (affiliation ≤ soins < radiation) | GSA, OPT | Rejet (montant à réclamer) | Q8 : 268 lignes GSA, 50 factures OPT |
| RQ-L15 | La date de soins n'est pas antérieure à l'année de naissance | GSA, OPT | Alerte | 36 508 lignes ; cause probable : référentiel Orsalis |
| RQ-L16 | La tranche d'âge est renseignée (sinon : `inconnu`) | MUT | Alerte | 11 383 lignes sans tranche d'âge |

Une ligne qui enfreint plusieurs règles reçoit le motif de la **première** règle
enfreinte, dans l'ordre du catalogue.

### 3.3 Règles entre sources

| Id | Règle | Sévérité | Justification (exploration) |
|---|---|---|---|
| RQ-S01 | Une ligne GSA en tiers payant (`TOP_TP = O`) identique à une facture OPT acceptée (même bénéficiaire, date, acte et montant) est retirée ; OPT est la source de référence | Écart normal (RECOUVREMENT) | Q9 : 18 952 actes, 1 288 404,58 € comptés deux fois |
| RQ-S02 | Les factures OPT au statut `REJECTED` ne sont pas des paiements | Écart normal (FACTURE_REJETEE) | 2 302 doubles soumissions rejetées par OPT |

## 4. Ordre de traitement

1. **Fichiers** : RQ-F01 (un fichier non conforme n'est pas lu plus loin), puis RQ-F02 et RQ-F03.
2. **Traduction** vers le format commun (section 1) et RQ-L01, RQ-L02.
3. **Dédoublonnage** dans chaque source : RQ-L03, RQ-L04, RQ-S02.
4. **Règles de ligne** : RQ-L05 à RQ-L14 (premier motif enfreint).
5. **Entre sources** : RQ-S01.
6. **Alertes** : RQ-L15, RQ-L16 (les lignes restent dans `silver.prestations`).

## 5. Tables produites

| Table | Contenu |
|---|---|
| `silver.prestations` | Les lignes valides des trois sources, au format commun |
| `silver.quarantaine` | Chaque ligne retirée : `source`, `fichier`, `cle`, `regle` (RQ-…), `categorie` (BLOQUANT, REJET, DOUBLON, CONFLIT, RECOUVREMENT, FACTURE_REJETEE), `contenu` brut en JSON, `date_chargement` |
| `silver.alertes` | Les lignes conservées mais signalées : `prestation_id`, `regle`, `detail` |
| `silver.dq_resultats` | Un résultat par fichier et par règle : lignes reçues, lignes concernées, statut |

## 6. Hors du silver : relève du gold

La couche silver juge **une ligne**. Les comportements qui ne se voient que sur un
ensemble de lignes relèvent de la détection de fraude, en gold :
- pic de consommation d'optique en décembre par contrat (CTR_00221, CTR_00487 ; CTR_00072 à surveiller) ;
- parts complémentaires égales au plafond de garantie, par professionnel ;
- montant payé hors couverture (RQ-L14), par délégataire et par mois.

## 7. Valeurs de contrôle pour la phase D

Les chiffres de l'exploration serviront à vérifier le pipeline. Attention : les lignes
du fichier bloqué de juin 2024 ne passent pas par les règles suivantes ; les valeurs
attendues sont donc légèrement inférieures pour RQ-L03, RQ-L05 et RQ-L14.

| Règle | Valeur attendue (exploration) |
|---|---|
| RQ-F01 | 1 fichier, 37 190 lignes |
| RQ-L03 | ≤ 4 118 doublons |
| RQ-L05 | ≤ 2 741 lignes |
| RQ-L09 | 806 factures OPT |
| RQ-S01 | ≈ 18 952 lignes GSA |
| RQ-S02 | 2 302 factures |