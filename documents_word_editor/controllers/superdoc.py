# -*- coding: utf-8 -*-
"""Éditeur Word dans le navigateur (SuperDoc), servi directement par Odoo.

Le fichier .docx est ouvert tel quel dans la page (pas de conversion HTML)
et renvoyé au serveur au format .docx à l'enregistrement.
"""
import logging
import mimetypes
import os

import werkzeug.utils

from odoo import http
from odoo.exceptions import AccessError, UserError
from odoo.http import request

from ..utils import docx_converter
from ..utils import engine as superdoc_engine
from odoo.modules.module import get_manifest
from ..utils.docx_converter import DOCX_MIMETYPE

_logger = logging.getLogger(__name__)


class WordSuperDocController(http.Controller):

    @http.route('/documents_word_editor/word/<int:document_id>', type='http', auth='user')
    def word_page(self, document_id, **kw):
        document = request.env['documents.document'].browse(document_id).exists()
        if not document:
            raise request.not_found()
        document._word_check_editable()
        can_write = document.has_access('write')
        return request.render('documents_word_editor.superdoc_editor_page', {
            'document': document,
            'doc_name': document.name,
            'can_write': can_write,
            'file_url': '/documents_word_editor/word/%s/file' % document.id,
            'save_url': '/documents_word_editor/word/%s/save?csrf_token=%s' % (
                document.id, request.csrf_token()),
            'download_url': '/web/content/%s?download=true' % document.attachment_id.id,
            'back_url': '/odoo/documents',
            'embedded': kw.get('embedded') == '1',
            'user_name': request.env.user.name,
            'user_email': request.env.user.email or '',
            'engine_url': self._engine_url(),
            'asset_version': get_manifest('documents_word_editor').get('version', '1'),
        })

    @staticmethod
    def _engine_url():
        custom = request.env['ir.config_parameter'].sudo().get_param('documents_word_editor.engine_url')
        if custom:
            return custom
        if superdoc_engine.engine_installed():
            return '/documents_word_editor/engine'
        return ''

    @http.route('/documents_word_editor/engine/<path:subpath>', type='http', auth='user')
    def engine_file(self, subpath, **kw):
        base = os.path.realpath(superdoc_engine.engine_dir())
        full = os.path.realpath(os.path.join(base, subpath))
        if not full.startswith(base + os.sep) or not os.path.isfile(full):
            raise request.not_found()
        if full.endswith(('.js', '.mjs')):
            mimetype = 'text/javascript'
        else:
            mimetype = mimetypes.guess_type(full)[0] or 'application/octet-stream'
        return werkzeug.utils.send_file(
            full, request.httprequest.environ, mimetype=mimetype,
            max_age=31536000, conditional=True)

    @http.route('/documents_word_editor/open_action', type='json', auth='user')
    def open_action(self, document_id=None, attachment_id=None, **kw):
        """Action à exécuter quand on clique sur un fichier Word dans Documents.
        Retourne False si ce n'est pas un document Word (comportement normal d'Odoo)."""
        Documents = request.env['documents.document']
        if document_id:
            document = Documents.browse(int(document_id)).exists()
        elif attachment_id:
            document = Documents.search([('attachment_id', '=', int(attachment_id))], limit=1)
        else:
            return False
        if not document or not document.is_word_document or not document.has_access('read'):
            return False
        return document.action_edit_word()

    @http.route('/documents_word_editor/word/<int:document_id>/file', type='http', auth='user')
    def word_file(self, document_id, **kw):
        document = request.env['documents.document'].browse(document_id).exists()
        if not document:
            raise request.not_found()
        raw = document._word_get_raw()
        if kw.get('repair') == '1':
            fmt = docx_converter.detect_format(raw)
            _logger.info('Éditeur Word : réparation de %s (format détecté : %s, %s octets)',
                         document.name, fmt, len(raw))
            try:
                raw = docx_converter.repair_docx(raw, document._word_soffice_path())
            except Exception as exc:
                _logger.warning('Éditeur Word : réparation impossible pour %s : %s', document.name, exc)
                return request.make_json_response({'error': str(exc), 'format': fmt}, status=422)
        return request.make_response(raw, headers=[
            ('Content-Type', DOCX_MIMETYPE),
            ('Content-Length', str(len(raw))),
            ('Cache-Control', 'no-store'),
        ])

    @http.route('/documents_word_editor/word/<int:document_id>/save', type='http', auth='user',
                methods=['POST'], csrf=True)
    def word_save(self, document_id, **kw):
        document = request.env['documents.document'].browse(document_id).exists()
        if not document:
            return request.make_json_response({'ok': False, 'error': 'Document introuvable'}, status=404)
        data = request.httprequest.get_data()
        if not data or data[:2] != b'PK':
            return request.make_json_response({'ok': False, 'error': 'Fichier .docx invalide'}, status=400)
        try:
            document._word_write_content(
                data, note='Éditeur Word (navigateur)', origin='internal',
                autosave=kw.get('autosave') == '1',
            )
        except (AccessError, UserError) as exc:
            return request.make_json_response({'ok': False, 'error': str(exc)}, status=403)
        return request.make_json_response({'ok': True, 'size': len(data)})
