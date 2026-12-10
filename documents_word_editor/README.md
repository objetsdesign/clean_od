# Documents - Éditeur Word (Odoo 18)

Module `documents_word_editor` : créer, éditer et versionner les fichiers Word (.docx)
du module **Documents** directement sur le serveur Odoo, sans téléchargement.

## Fonctionnalités

- **Menu Documents > Word > Documents Word** : liste de tous les .docx avec les boutons
  *Éditer*, *Versions* et *Télécharger*.
- **Nouveau document Word** : crée un .docx vierge dans le dossier choisi et l'ouvre dans l'éditeur.
- **Actions** « Éditer le document Word » et « Versions du document Word » dans le menu
  *Actions* des documents sélectionnés.
- **Deux moteurs d'édition** (Paramètres > Éditeur Word) :
  | Moteur | Avantages | Limites |
  |---|---|---|
  | Éditeur intégré (par défaut) | Aucun service externe, conversion DOCX <-> HTML sur le serveur | Mise en forme simplifiée (titres, gras, listes, tableaux, images). En-têtes, pieds de page et styles avancés ne sont pas conservés |
  | Collabora Online / OnlyOffice Docs (WOPI) | Édition Word complète et fidèle, dans le navigateur, enregistrement automatique | Nécessite un serveur Collabora ou OnlyOffice |
- **Historique des versions** : une copie est gardée avant chaque enregistrement
  (nombre réglable, 20 par défaut), avec téléchargement et restauration.
- **Sécurité** : les droits d'accès de Documents sont respectés (lecture pour ouvrir,
  écriture pour enregistrer). Les versions ne sont accessibles qu'à travers le document.
  Les jetons WOPI expirent après 10 h et sont purgés chaque jour.

## Installation

1. Copier le dossier `documents_word_editor` dans votre répertoire d'addons.
2. Installer les dépendances sur le serveur Odoo :
   ```bash
   pip install mammoth htmldocx python-docx
   # Recommandé pour une meilleure fidélité HTML -> DOCX :
   sudo apt install libreoffice-writer --no-install-recommends
   ```
   Il faut au minimum `mammoth` (lecture) et soit LibreOffice, soit `htmldocx` + `python-docx` (écriture).
   Ces dépendances ne servent qu'à l'éditeur intégré : en mode WOPI, aucune n'est nécessaire.
3. Redémarrer Odoo, mettre à jour la liste des applications et installer **Documents - Éditeur Word**.
   Le module dépend de `documents` (Odoo Enterprise).
4. Régler le module dans **Documents > Word > Paramètres**. La ligne
   « Convertisseurs détectés » indique ce qui est disponible sur le serveur.

## Mode Collabora Online (recommandé pour une fidélité totale)

Exemple `docker-compose` :

```yaml
services:
  collabora:
    image: collabora/code:latest
    ports: ["9980:9980"]
    environment:
      - aliasgroup1=https://odoo.mondomaine.com   # URL d'Odoo autorisée
      - extra_params=--o:ssl.enable=false --o:ssl.termination=true
    cap_add: [MKNOD]
```

Puis, dans Odoo :

- Moteur : **Collabora Online / OnlyOffice Docs (WOPI)**
- URL du serveur : `https://collabora.mondomaine.com`
- URL d'Odoo vue par le serveur WOPI : à remplir seulement si Collabora joint Odoo par
  une autre adresse que `web.base.url` (ex. `http://odoo:8069` en Docker)
- Cliquer sur **Tester la connexion**

Points importants :
- Collabora appelle `/wopi/files/<id>` sans session : la base Odoo doit donc être
  déterminable automatiquement (une seule base, ou `--db-filter`).
- Si Odoo est derrière un proxy, ne pas bloquer `/wopi/` et autoriser des corps de
  requête assez gros (`client_max_body_size 100m;` sous Nginx).
- OnlyOffice Docs fonctionne aussi s'il est démarré avec `WOPI_ENABLED=true`.

## Structure

```
documents_word_editor/
├── controllers/main.py           # page éditeur WOPI, protocole WOPI, téléchargement des versions
├── data/                         # cron de purge des jetons, actions serveur « Actions »
├── models/
│   ├── documents_document.py     # extension de documents.document (édition, écriture, versions)
│   ├── word_version.py           # versions sauvegardées
│   ├── wopi_token.py             # jetons d'accès WOPI
│   └── res_config_settings.py    # paramètres + lecture du discovery WOPI
├── utils/docx_converter.py       # conversion DOCX <-> HTML (mammoth / LibreOffice / htmldocx)
├── wizard/                       # éditeur intégré, nouveau document, historique
├── views/                        # vues, menus, paramètres, page Collabora
└── static/src/scss/              # rendu « page A4 » de l'éditeur intégré
```
