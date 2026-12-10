# -*- coding: utf-8 -*-
import logging
import re

import requests
from lxml import etree

from odoo import _, api, fields, models
from odoo.exceptions import UserError

from ..utils import docx_converter
from ..utils import engine as superdoc_engine

_logger = logging.getLogger(__name__)


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    word_editor_mode = fields.Selection([
        ('auto', 'Automatique : OnlyOffice s\'il est installé sur le serveur, sinon éditeur Word dans Odoo'),
        ('superdoc', 'Éditeur Word dans Odoo (recommandé, aucune installation)'),
        ('internal', 'Éditeur simplifié (conversion HTML sur le serveur)'),
        ('wopi', 'OnlyOffice / Collabora : interface Word complète (serveur à installer)'),
    ], string="Moteur d'édition Word", default='auto',
        config_parameter='documents_word_editor.mode')
    word_editor_wopi_url = fields.Char(
        string='URL du serveur Collabora / OnlyOffice',
        config_parameter='documents_word_editor.wopi_url',
        help='Exemple : https://collabora.mondomaine.com',
    )
    word_editor_wopi_host_url = fields.Char(
        string="URL d'Odoo vue par le serveur WOPI",
        config_parameter='documents_word_editor.wopi_host_url',
        help="Laisser vide pour utiliser web.base.url. Exemple en Docker : http://odoo:8069",
    )
    word_editor_dav_base_url = fields.Char(
        string="URL d'Odoo pour Microsoft Word",
        config_parameter='documents_word_editor.dav_base_url',
        help="Adresse HTTPS d'Odoo vue depuis les postes. Laisser vide pour utiliser web.base.url.",
    )
    word_editor_engine_url = fields.Char(
        string='URL du moteur DOCX (optionnel)',
        config_parameter='documents_word_editor.engine_url',
        help="Vide : les navigateurs chargent le moteur DOCX de SuperDoc depuis cdn.jsdelivr.net. "
             "Pour l'héberger vous-même, indiquez l'URL du dossier contenant dist-cdn/ "
             "du paquet @superdoc/docx-engine.",
    )
    word_editor_soffice_path = fields.Char(
        string='Chemin de LibreOffice (soffice)',
        config_parameter='documents_word_editor.soffice_path',
        help='Laisser vide pour une détection automatique.',
    )
    word_editor_max_versions = fields.Integer(
        string='Nombre de versions conservées', default=20,
        config_parameter='documents_word_editor.max_versions',
        help='0 = illimité',
    )
    word_editor_engine_status = fields.Char(string='Moteur DOCX', compute='_compute_word_editor_engine_status')
    word_editor_status = fields.Char(string='Convertisseurs détectés', compute='_compute_word_editor_status')

    @api.depends('word_editor_engine_url')
    def _compute_word_editor_engine_status(self):
        for rec in self:
            if superdoc_engine.engine_installed():
                rec.word_editor_engine_status = 'Installé sur ce serveur (version %s)' % superdoc_engine.ENGINE_VERSION
            else:
                rec.word_editor_engine_status = 'Non installé : les navigateurs le téléchargent depuis cdn.jsdelivr.net'

    def action_word_install_engine(self):
        self.ensure_one()
        if not self.env.user._is_system():
            raise UserError(_("Seul un administrateur peut installer le moteur."))
        try:
            superdoc_engine.install_engine()
        except Exception as exc:
            raise UserError(_("Téléchargement du moteur impossible : %s", exc)) from exc
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': _('Moteur installé'),
                'message': _("Le moteur DOCX est maintenant servi par ce serveur Odoo."),
                'type': 'success',
                'next': {'type': 'ir.actions.client', 'tag': 'reload'},
            },
        }

    @api.depends('word_editor_soffice_path')
    def _compute_word_editor_status(self):
        for rec in self:
            status = docx_converter.backends_status(rec.word_editor_soffice_path or None)
            parts = [
                'mammoth : %s' % ('oui' if status['mammoth'] else 'non'),
                'htmldocx : %s' % ('oui' if status['htmldocx'] else 'non'),
                'LibreOffice : %s' % (status['libreoffice'] or 'non trouvé'),
            ]
            rec.word_editor_status = ' | '.join(parts)

    # ------------------------------------------------------------------
    # WOPI discovery
    # ------------------------------------------------------------------
    @api.model
    def _word_wopi_action_url(self, ext='docx', action='edit', base_url=None, timeout=10):
        """Lit /hosting/discovery et retourne l'urlsrc de l'action demandée."""
        param = self.env['ir.config_parameter'].sudo()
        base_url = (base_url or param.get_param('documents_word_editor.wopi_url') or '').rstrip('/')
        if not base_url:
            # Par défaut : OnlyOffice installé sur le même serveur, port 8080 (script fourni)
            from urllib.parse import urlparse
            host = urlparse(param.get_param('web.base.url') or '').hostname
            if host:
                base_url = 'http://%s:8080' % host
        if not base_url:
            raise UserError(_("L'URL du serveur Collabora / OnlyOffice n'est pas configurée."))
        try:
            response = requests.get('%s/hosting/discovery' % base_url, timeout=timeout)
            response.raise_for_status()
            root = etree.fromstring(response.content)
        except Exception as exc:
            raise UserError(_("Impossible de joindre le serveur WOPI (%s) : %s", base_url, exc)) from exc

        found = {}
        for element in root.iter('action'):
            if element.get('ext') == ext and element.get('urlsrc'):
                found.setdefault(element.get('name'), element.get('urlsrc'))
        urlsrc = found.get(action) or found.get('edit') or found.get('view')
        if not urlsrc:
            raise UserError(_("Le serveur WOPI ne déclare aucune action pour l'extension .%s.", ext))
        # Supprime les paramètres optionnels <xxx=YYY&>
        urlsrc = re.sub(r'<[^>]*>', '', urlsrc)
        if not urlsrc.endswith(('?', '&')):
            urlsrc += '&' if '?' in urlsrc else '?'
        return urlsrc

    def action_word_test_wopi(self):
        self.ensure_one()
        url = self._word_wopi_action_url(base_url=self.word_editor_wopi_url)
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': _('Connexion réussie'),
                'message': _('Éditeur trouvé : %s', url),
                'type': 'success',
                'sticky': False,
            },
        }
