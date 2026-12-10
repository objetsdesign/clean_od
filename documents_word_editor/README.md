# Documents - Éditeur Word (Odoo 18)

Module `documents_word_editor` : créer, éditer et versionner les fichiers Word (.docx)
du module **Documents** directement sur le serveur Odoo, sans téléchargement.

## Fonctionnalités

- **Un clic dans Documents** : dans l'application Documents (vue kanban ou liste), un clic sur un
  fichier .docx l'ouvre directement dans l'éditeur Word, à l'intérieur d'Odoo. Aucun menu
  supplémentaire. Ctrl/Maj + clic et les cases à cocher servent toujours à sélectionner.
- **Actions** « Ouvrir avec Word » et « Versions du document Word » dans le menu
  *Actions* des documents sélectionnés.
- Paramètres : *Paramètres généraux > Éditeur Word*.
- **Ouvrir dans Word** : ouvre le fichier dans **Microsoft Word installé sur le poste**
  (interface Word habituelle). Ctrl+S dans Word enregistre directement dans Odoo, et
  l'ancienne version est gardée dans l'historique. Fonctionne avec Word 2016, 2019, 2021 et 365 sous Windows et Mac.
- **Ouvrir avec Word (par défaut)** : un clic ouvre le .docx tel quel, en édition, à l'intérieur
  d'Odoo (le menu Odoo reste visible), avec une barre d'outils type Word (polices, couleurs, listes, tableaux, images,
  en-têtes, zoom…). L'enregistrement est automatique (2 s après chaque modification) ; « Fermer » revient à la liste. Aucun
  logiciel à installer, ni sur le serveur ni sur les postes.
- **Autres moteurs d'édition en ligne** (Paramètres > Éditeur Word) :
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

## Éditeur Word dans Odoo (SuperDoc)

- Basé sur [SuperDoc](https://github.com/superdoc/docx-editor) (AGPL-3.0), inclus dans
  `static/lib/superdoc/` avec sa licence.
- SuperDoc utilise un **moteur DOCX propriétaire** (`@superdoc/docx-engine`). Il est gratuit
  pour un usage conforme à l'AGPL, mais sa licence interdit de le redistribuer : il n'est donc
  **pas inclus** dans ce module. Par défaut, chaque navigateur le télécharge depuis
  `cdn.jsdelivr.net` à la première ouverture (environ 23 Mo, puis gardé en cache). Les postes ont donc besoin d'un accès à Internet.
- Pour l'héberger vous-même : `npm pack @superdoc/docx-engine@0.38.0`, décompressez-le dans
  un dossier servi en HTTP (par exemple par Nginx), puis indiquez dans
  *Paramètres > Moteur DOCX* l'URL du dossier qui contient `dist-cdn/`.
- La télémétrie de SuperDoc est désactivée.
- Si un fichier ne s'ouvre pas tel quel (ancien .doc renommé en .docx, .docx non standard), il est
  automatiquement réparé sur le serveur par LibreOffice puis rouvert. **Installez LibreOffice sur le
  serveur** : `sudo apt install libreoffice-writer --no-install-recommends`.
- Pour un usage commercial hors AGPL, SuperDoc vend des licences : https://www.superdoc.dev

## Ouvrir dans Microsoft Word (poste de travail)

**Important – serveur avec plusieurs bases de données** : Word n'envoie pas le cookie
de session d'Odoo. Le nom de la base est donc inclus dans le lien. Pour que ce lien
marche aussi juste après un redémarrage d'Odoo, chargez le module au démarrage du serveur :
```ini
# odoo.conf
server_wide_modules = base,web,documents_word_editor
```
(ou l'option `--load=base,web,documents_word_editor`), puis redémarrez Odoo.
Avec une seule base, ou avec `--db-filter`, ce réglage n'est pas nécessaire.


- Microsoft Word doit être installé sur le poste de l'utilisateur.
- Odoo doit être accessible en **HTTPS** avec un certificat valide, sinon Word refuse
  souvent d'enregistrer. Renseigner l'adresse dans Paramètres > « URL d'Odoo pour Microsoft Word »
  si elle diffère de `web.base.url`.
- Le lien ouvert par Word contient un jeton personnel valable 10 h : Word ne demande pas de mot de passe.
- Derrière Nginx, laisser passer les méthodes WebDAV vers `/word_dav/`
  (OPTIONS, PROPFIND, LOCK, UNLOCK, PUT) et régler `client_max_body_size 100m;`.

## Interface Word complète : OnlyOffice (recommandé)

Pour avoir tous les onglets de Word (Accueil, Insertion, Mise en page, Références,
Révision, Affichage…), installez OnlyOffice Docs sur le serveur Odoo avec le script fourni :

```bash
sudo bash /chemin/vers/documents_word_editor/scripts/install_onlyoffice.sh
```

Puis, dans Documents > Word > Paramètres : moteur « OnlyOffice / Collabora », URL indiquée
par le script (si elle est laissée vide, le module essaie le port 8080 du serveur Odoo).
Le document s'ouvre dans Odoo, avec l'interface d'OnlyOffice. OnlyOffice Docs Community
est gratuit (AGPL) jusqu'à 20 connexions simultanées.

## Mode Collabora Online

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
- **OnlyOffice Docs** (interface très proche de Word, dans le navigateur) fonctionne aussi :
  ```yaml
  onlyoffice:
    image: onlyoffice/documentserver:latest
    ports: ["8080:80"]
    environment:
      - WOPI_ENABLED=true
      - JWT_ENABLED=false
  ```
  puis URL du serveur : `https://onlyoffice.mondomaine.com`.

## Structure

```
documents_word_editor/
├── controllers/main.py           # page éditeur WOPI, protocole WOPI, téléchargement des versions
├── controllers/webdav.py         # « Ouvrir dans Word » (WebDAV pour Microsoft Word)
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
