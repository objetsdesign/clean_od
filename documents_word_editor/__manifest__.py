# -*- coding: utf-8 -*-
{
    'name': 'Documents - Éditeur Word',
    'version': '18.0.6.0.0',
    'summary': "Créer, éditer et versionner les fichiers Word (.docx) du module Documents directement sur le serveur",
    'description': """
Éditeur Word pour Odoo Documents
================================
* Édition des fichiers .docx directement depuis Odoo, sans téléchargement.
* Éditeur Word dans le navigateur (SuperDoc, AGPL-3.0) : le .docx est ouvert
  tel quel dans Odoo, avec une barre d'outils type Word, sans serveur externe.
  Le moteur DOCX de SuperDoc (propriétaire, gratuit pour un usage conforme à
  l'AGPL) n'est pas inclus : il est chargé depuis cdn.jsdelivr.net ou depuis
  l'URL configurée.
* Bouton « Ouvrir dans Word » : ouvre le fichier dans Microsoft Word installé
  sur le poste ; Ctrl+S enregistre directement dans Odoo (WebDAV).
* Éditeur intégré (HTML) : conversion DOCX <-> HTML sur le serveur
  (mammoth / LibreOffice headless / htmldocx).
* Ou serveur WOPI (Collabora Online ou OnlyOffice Docs) : édition Word
  complète, fidèle à la mise en forme, dans le navigateur.
* Création de nouveaux documents Word vierges dans un dossier.
* Historique des versions avec téléchargement et restauration.
* Paramétrage dans Configuration > Paramètres > Éditeur Word.
""",
    'author': 'Custom',
    'category': 'Productivity/Documents',
    'license': 'LGPL-3',
    'depends': ['documents'],
    'data': [
        'security/ir.model.access.csv',
        'data/ir_cron.xml',
        'data/server_actions.xml',
        'views/collabora_templates.xml',
        'views/superdoc_templates.xml',
        'wizard/word_editor_wizard_views.xml',
        'wizard/word_new_wizard_views.xml',
        'wizard/word_history_wizard_views.xml',
        'views/documents_document_views.xml',
        'views/res_config_settings_views.xml',
    ],
    'assets': {
        'web.assets_backend': [
            'documents_word_editor/static/src/scss/word_editor.scss',
            'documents_word_editor/static/src/word_action/word_editor_action.js',
            'documents_word_editor/static/src/word_action/word_editor_action.xml',
            'documents_word_editor/static/src/word_action/word_editor_action.scss',
            'documents_word_editor/static/src/word_action/documents_word_click.js',
        ],
    },
    'installable': True,
    'application': False,
    'auto_install': False,
}
