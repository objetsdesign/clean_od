# Tunisie - CNSS pour Odoo 18

Immatriculation, cotisations, déclaration trimestrielle, fichier DS, paiement, pénalités et écritures.
Dépend de `hr_contract` et `l10n_tn` (Community). La paie est facultative.

## Installer

1. Décompressez le dossier `l10n_tn_cnss` dans votre répertoire d'addons et redémarrez Odoo.
2. Mode développeur > Applications > Mettre à jour la liste des applications.
3. Cherchez « CNSS », retirez le filtre « Applications » si besoin, installez.

En ligne de commande : `odoo-bin -d test_cnss -i l10n_tn_cnss --addons-path=...`

Odoo Online (SaaS) n'accepte pas les modules Python : il faut Odoo.sh ou un serveur.

## Tester en 5 minutes

Créez une base neuve **avec les données de démonstration**, installez le module, puis choisissez
la société « TN Company » en haut à droite.

1. CNSS Tunisie > Déclarations > Nouveau : choisissez T3 2026, enregistrez.
2. Importer les salaires > Importer. Résultat attendu pour le T3 2026 : 6 salariés, 33 962,896 DT de
   salaires, 9 179,444 DT de cotisations.
3. Confirmer : refusé, car Mansour Walid n'a pas de n° d'assuré.
4. Immatriculations : saisissez `1234568205` pour lui, revenez et confirmez.
5. Télécharger le fichier DS, imprimer (roue dentée > Imprimer), Marquer comme déposée, Payer.

Lancer les tests automatiques : `odoo-bin -d test_cnss -u l10n_tn_cnss --test-tags /l10n_tn_cnss --stop-after-init`

## Mise en service

1. Société en Tunisie, devise TND, plan comptable tunisien.
2. CNSS Tunisie > Configuration > Paramètres : n° employeur (10 chiffres, clé comprise), responsable, comptes.
3. Codes d'exploitation : code CNSS et **votre** taux d'accidents du travail.
4. Immatriculations : n° d'assuré, CIN et code d'exploitation de chaque salarié.
5. Droits : Paramètres > Utilisateurs > CNSS Tunisie (Gestionnaire ou Administrateur).

## Avec un module de paie

L'import lit les bulletins validés selon les codes de règles des paramètres (`GROSS` par défaut).
Pour la retenue dans le bulletin, créez une règle salariale en code Python :

    # Odoo Enterprise
    result = -employee.l10n_tn_cnss_get_amounts(categories['GROSS'], payslip.date_to)['employee']
    # OCA payroll
    result = -employee.l10n_tn_cnss_get_amounts(categories.GROSS, payslip.date_to)['employee']

Remplacez `['employee']` par `['employer']` et retirez le signe moins pour la part patronale.
Réglez ensuite « Écriture des cotisations » pour ne pas comptabiliser deux fois ce que la paie passe déjà.

## Règles appliquées

| Élément | Valeur | Modifiable dans |
|---|---|---|
| Régime général RSNA | 16,57 % + 9,18 % | Régimes et taux |
| Fonds perte d'emploi (2025) | 0,5 % + 0,5 % | Régimes et taux |
| Complémentaire au-delà de 6 SMIG | 6 % + 3 % | Régimes et taux |
| Accidents du travail | 0,4 % par défaut | Codes d'exploitation |
| SMIG 48 h 2025 à 2028 | 528,320 / 554,736 / 582,400 / 611,520 | SMIG |
| Échéance | 15 du mois suivant le trimestre | Chaque déclaration |
| Pénalités | 1 % par mois, + 0,5 % si non déclaré | Paramètres |

Les cotisations dues sont calculées sur le total des salaires ; l'écart de quelques millimes avec la somme
des retenues individuelles est affiché.

## À valider avant le premier dépôt réel

- Passez le premier fichier DS au contrôle du portail CNSS.
- Régime agricole amélioré : livré archivé, à confirmer avec votre bureau.
- Aides à l'emploi : le pourcentage se saisit par salarié, selon votre décision d'octroi. Elles ne réduisent
  que la part patronale du régime général.
- Le prorata d'un mois incomplet est calculé en jours calendaires (import depuis les contrats).

## Non couvert

Régimes à assiette forfaitaire (agricole de base, gens de maison, pêche, chantiers), indépendants, fichiers
propres au régime complémentaire, IRPP, CSS, TFP et FOPROLOS. Le dépôt et le paiement sur le portail CNSS restent manuels.
