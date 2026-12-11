# Contexte métier

> Projet portfolio inspiré d'une offre réelle de Data Engineer en santé collective chez un grand assureur.
> L'assureur, les délégataires, les entreprises et les bénéficiaires sont **fictifs**. Les données sont
> **synthétiques**, calibrées sur des données publiques de l'Assurance Maladie (Open DAMIR).
> L'assureur fictif s'appelle **Orsalis Assurances**.

## 1. Le contexte

En France, depuis le 1er janvier 2016, toute entreprise du secteur privé doit proposer une complémentaire
santé collective à ses salariés. L'entreprise souscrit un contrat auprès d'un assureur, qui couvre les
salariés et souvent leur famille (conjoint, enfants) : ce sont les **bénéficiaires**.

Quand un bénéficiaire se soigne, la Sécurité sociale rembourse une première part (**RO**, régime
obligatoire), la complémentaire rembourse tout ou partie du reste (**RC**, régime complémentaire), et
le bénéficiaire paie éventuellement un **reste à charge**.

L'assureur ne traite pas lui-même tous ces remboursements. Il confie une partie de la gestion à des
**délégataires de gestion** : des sociétés spécialisées qui liquident les prestations, gèrent le tiers
payant et envoient chaque mois ou chaque trimestre un fichier de reporting à l'assureur.

Le marché de la santé collective est sous tension : l'ACPR le juge globalement déficitaire, et la DREES
constate que les prestations augmentent plus vite que les cotisations. Piloter finement la consommation
de soins est donc un enjeu de rentabilité.

## 2. Le problème métier

Orsalis reçoit les données de consommation santé de **trois délégataires**, chacun avec son propre
format, sa propre fréquence et son propre niveau de détail :

| Délégataire (fictif) | Périmètre | Fréquence | Format | Niveau de détail |
|---|---|---|---|---|
| GestiSanté | Gestion complète d'une partie des contrats | Mensuelle | CSV `;`, décimales `,`, dates `JJ/MM/AAAA` | Une ligne par acte |
| Mutualys Services | Gestion complète des autres contrats | Trimestrielle | Excel, colonnes en anglais | Agrégé par contrat, mois, famille d'actes, âge, sexe |
| OptiTiers | Tiers payant optique, dentaire, audio pour tous les contrats | Mensuelle | JSON Lines, identifiants propres | Une ligne par facture |

Aujourd'hui, chaque fichier est analysé séparément, souvent dans Excel. Conséquences :

- impossible d'avoir une **vision uniforme** du portefeuille (S/P global, dérive par poste de soins) ;
- les équipes ne calculent pas les indicateurs de la même façon ;
- les anomalies (fichier incomplet, colonnes renommées, doublons entre délégataires) passent inaperçues ;
- la détection de la fraude repose sur des contrôles manuels.

> **Problématique** : comment unifier les données de consommation santé de délégataires aux formats,
> fréquences et niveaux de détail différents, pour fournir à la souscription, à la Direction Technique et
> à l'inspection une vision fiable et uniforme du portefeuille, du pilotage de la dérive jusqu'à la
> détection de la fraude ?

## 3. Les concepts à maîtriser

| Concept | Définition | Pourquoi il compte ici |
|---|---|---|
| Bénéficiaire | Toute personne couverte : l'assuré (salarié) et ses ayants droit (conjoint, enfants) | Le coût par bénéficiaire est l'indicateur de base |
| Frais réels | Montant total facturé par le professionnel de santé | Point de départ de chaque prestation |
| BRSS | Base de remboursement de la Sécurité sociale, le tarif de référence | Les garanties s'expriment souvent en % de la BRSS |
| RO / RC | Part remboursée par la Sécurité sociale / par la complémentaire | La part RC est le coût réel pour l'assureur |
| Reste à charge | Frais réels − RO − RC | Mesure la qualité de la couverture |
| Poste de soins | Famille de dépenses : soins courants, pharmacie, hospitalisation, optique, dentaire, audio | Axe d'analyse principal |
| Cotisations | Ce que l'entreprise et les salariés paient à l'assureur | Dénominateur du S/P |
| S/P | Prestations RC ÷ cotisations | Indicateur central de rentabilité d'un contrat |
| Dérive | Hausse du coût des soins d'une année sur l'autre, à population comparable | Ce que les équipes doivent piloter |
| Date de soins / date de paiement | Le soin a lieu à une date, le remboursement arrive plus tard | Analyser en date de soins, sinon la dérive est faussée |
| Délégataire de gestion | Société qui gère les remboursements pour l'assureur | Source des fichiers hétérogènes |
| Tiers payant | Le bénéficiaire n'avance pas les frais, le professionnel est payé directement | Terrain principal de la fraude |
| 100 % Santé | Paniers optique, dentaire et audio sans reste à charge | Fait évoluer la consommation de ces postes |
| Données de santé | Catégorie de données sensibles au sens de l'article 9 du RGPD | Pseudonymisation et accès restreints obligatoires |

## 4. Les utilisateurs et leurs besoins

| Équipe | Décision à éclairer | Questions principales |
|---|---|---|
| Souscription | Accepter, tarifer, revaloriser un contrat | Quels contrats ont un S/P au-dessus du seuil ? D'où vient leur dérive ? Quelle hausse proposer ? |
| Direction Technique & Transformation | Piloter le résultat du portefeuille et les délégataires | Quel S/P global ? Quels postes dérivent ? Les délégataires envoient-ils des fichiers complets et à temps ? |
| Inspection | Cibler les contrôles et lutter contre la fraude | Quels professionnels ou bénéficiaires ont des comportements anormaux ? Où est le montant à risque ? |

## 5. Les objectifs (SMART)

| # | Objectif | Mesure de réussite |
|---|---|---|
| O1 | Intégrer les 3 délégataires sur 36 mois (janvier 2023 à décembre 2025) dans un modèle de données unique | Écart entre les montants RC des fichiers sources et la couche gold < 0,5 % |
| O2 | Contrôler automatiquement la qualité de chaque fichier reçu | 100 % des fichiers passent par les contrôles ; tout fichier non conforme est bloqué et signalé |
| O3 | Livrer un tableau de bord par équipe métier | 3 pages Power BI + une application Streamlit publique |
| O4 | Produire des alertes de fraude utiles | Au moins 80 % des scénarios de fraude injectés dans les données apparaissent dans le top des alertes |
| O5 | Rendre l'ajout d'un délégataire simple | Un nouveau délégataire s'ajoute par configuration (table de correspondance), sans réécrire le pipeline |

## 6. Le périmètre

**Dans le périmètre** : santé collective, prestations de soins, cotisations, trois délégataires,
indicateurs de pilotage, contrôles qualité, alertes de fraude par règles et comparaison aux pairs.

**Hors périmètre** : prévoyance (arrêts de travail, invalidité), provisionnement actuariel, tarification
d'un nouveau contrat, décision automatique de fraude.

## 7. Vocabulaire à tenir

- On parle d'**alerte** ou de **signal d'anomalie**, jamais de « fraudeur » : la décision revient à l'inspection.
- Les indicateurs des derniers mois sont **provisoires** (soins pas encore tous remboursés).
- Les délégataires, l'assureur et les données sont **fictifs** : à annoncer clairement.

## 8. Ce que le projet n'est pas

- Pas un vrai jeu de données d'assureur (données 100 % synthétiques)
- Pas un outil qui décide qu'il y a fraude
- Pas un modèle actuariel de provisionnement
