# -*- coding: utf-8 -*-
import base64
import logging
import time
from datetime import timedelta

from odoo import _, api, fields, models
from odoo.exceptions import UserError

from ..utils import docx_converter
from ..utils.docx_converter import DOCX_MIMETYPE

_logger = logging.getLogger(__name__)

AUTOSAVE_SNAPSHOT_MINUTES = 15
_WOPI_CACHE = {'ts': 0, 'ok': False, 'key': None}


class DocumentsDocument(models.Model):
    _inherit = 'documents.document'

    is_word_document = fields.Boolean(
        string='Document Word', compute='_compute_is_word_document',
    )
    word_last_modified = fields.Datetime(string='Dernière édition Word', readonly=True, copy=False)
    word_last_editor_id = fields.Many2one('res.users', string='Édité par', readonly=True, copy=False)
    word_version_count = fields.Integer(string='Versions', compute='_compute_word_version_count')

    # ------------------------------------------------------------------
    # Compute
    # ------------------------------------------------------------------
    @api.depends('mimetype', 'name', 'type', 'attachment_id')
    def _compute_is_word_document(self):
        for doc in self:
            doc.is_word_document = bool(
                doc.type == 'binary'
                and doc.attachment_id
                and (doc.mimetype == DOCX_MIMETYPE or (doc.name or '').lower().endswith('.docx'))
            )

    def _compute_word_version_count(self):
        data = self.env['documents.word.version'].sudo()._read_group(
            [('document_id', 'in', self.ids)], ['document_id'], ['__count'],
        )
        counts = {document.id: count for document, count in data}
        for doc in self:
            doc.word_version_count = counts.get(doc.id, 0)

    # ------------------------------------------------------------------
    # Paramètres
    # ------------------------------------------------------------------
    @api.model
    def _word_param(self, key, default=False):
        return self.env['ir.config_parameter'].sudo().get_param('documents_word_editor.%s' % key, default)

    @api.model
    def _word_soffice_path(self):
        return self._word_param('soffice_path') or None

    def _word_check_editable(self):
        self.ensure_one()
        if not self.is_word_document:
            raise UserError(_("« %s » n'est pas un fichier Word (.docx).", self.name))
        self.check_access('read')

    def _word_get_raw(self):
        self.ensure_one()
        self.check_access('read')
        return self.attachment_id.sudo().raw or b''

    # ------------------------------------------------------------------
    # Écriture du contenu + versions
    # ------------------------------------------------------------------
    def _word_write_content(self, data, note=False, origin='internal', autosave=False):
        """Remplace le contenu du fichier Word en gardant une copie de l'ancien."""
        self.ensure_one()
        self._word_check_editable()
        self.check_access('write')
        if not data:
            raise UserError(_("Le contenu du document est vide."))

        Version = self.env['documents.word.version'].sudo()
        attachment = self.attachment_id.sudo()
        old_raw = attachment.raw

        make_snapshot = bool(old_raw)
        if make_snapshot and autosave:
            last = Version.search([('document_id', '=', self.id)], limit=1)
            limit = fields.Datetime.now() - timedelta(minutes=AUTOSAVE_SNAPSHOT_MINUTES)
            make_snapshot = not last or last.create_date < limit
        if make_snapshot:
            Version.create({
                'document_id': self.id,
                'name': self.name,
                'datas': base64.b64encode(old_raw),
                'file_size': len(old_raw),
                'user_id': (self.word_last_editor_id or self.env.user).id,
                'note': note or False,
                'origin': origin,
            })

        attachment.write({'raw': data, 'mimetype': DOCX_MIMETYPE})
        self.sudo().write({
            'word_last_modified': fields.Datetime.now(),
            'word_last_editor_id': self.env.uid,
        })
        keep = int(self._word_param('max_versions', 20) or 0)
        Version._prune(self, keep)
        return True

    def _word_restore_version(self, version_id):
        self.ensure_one()
        version = self.env['documents.word.version'].sudo().browse(version_id).exists()
        if not version or version.document_id.id != self.id:
            raise UserError(_("Cette version n'existe plus."))
        data = base64.b64decode(version.datas)
        date = fields.Datetime.context_timestamp(self, version.create_date).strftime('%d/%m/%Y %H:%M')
        self._word_write_content(data, note=_('Restauration de la version du %s', date), origin='restore')
        return True

    # ------------------------------------------------------------------
    # Actions
    # ------------------------------------------------------------------
    def action_edit_word(self):
        """Ouvre le document dans l'éditeur configuré."""
        self.ensure_one()
        self._word_check_editable()
        mode = self._word_param('mode', 'auto')
        if mode == 'auto':
            mode = 'wopi' if self._word_wopi_available() else 'superdoc'
        if mode == 'superdoc':
            return {
                'type': 'ir.actions.client',
                'tag': 'documents_word_editor.word_editor',
                'name': self.name,
                'params': {'document_id': self.id},
                'context': {'active_id': self.id},
            }
        if mode == 'wopi':
            return {
                'type': 'ir.actions.client',
                'tag': 'documents_word_editor.word_editor',
                'name': self.name,
                'params': {
                    'document_id': self.id,
                    'url': '/documents_word_editor/wopi_editor/%s?embedded=1' % self.id,
                },
                'context': {'active_id': self.id},
            }
        return self._word_open_internal_editor()

    @api.model
    def _word_wopi_available(self):
        """OnlyOffice / Collabora joignable ? (résultat gardé 5 minutes)"""
        key = self._word_param('wopi_url') or ''
        now = time.time()
        if _WOPI_CACHE['key'] == key and now - _WOPI_CACHE['ts'] < 300:
            return _WOPI_CACHE['ok']
        try:
            self.env['res.config.settings']._word_wopi_action_url(timeout=3)
            ok = True
        except Exception:
            ok = False
        _WOPI_CACHE.update(ts=now, ok=ok, key=key)
        return ok

    def _word_open_internal_editor(self):
        self.ensure_one()
        try:
            html = docx_converter.docx_to_html(self._word_get_raw(), self._word_soffice_path())
        except docx_converter.ConversionError as exc:
            raise UserError(str(exc)) from exc
        wizard = self.env['documents.word.editor'].create({
            'document_id': self.id,
            'content': html,
        })
        return {
            'type': 'ir.actions.act_window',
            'name': _('Édition : %s', self.name),
            'res_model': 'documents.word.editor',
            'res_id': wizard.id,
            'view_mode': 'form',
            'target': 'current',
        }

    def action_open_in_word(self):
        """Ouvre le fichier dans Microsoft Word installé sur le poste."""
        self.ensure_one()
        self._word_check_editable()
        return {
            'type': 'ir.actions.act_url',
            'url': '/documents_word_editor/open_in_word/%s' % self.id,
            'target': 'self',
        }

    def action_word_history(self):
        self.ensure_one()
        self._word_check_editable()
        versions = self.env['documents.word.version'].sudo().search([('document_id', '=', self.id)])
        wizard = self.env['documents.word.history'].create({
            'document_id': self.id,
            'line_ids': [(0, 0, {
                'version_ref': v.id,
                'version_date': v.create_date,
                'user_name': v.user_id.name,
                'note': v.note,
                'origin': v.origin,
                'file_size': v.file_size,
            }) for v in versions],
        })
        return {
            'type': 'ir.actions.act_window',
            'name': _('Versions : %s', self.name),
            'res_model': 'documents.word.history',
            'res_id': wizard.id,
            'view_mode': 'form',
            'target': 'new',
            'context': {'dialog_size': 'large'},
        }

    def action_word_download(self):
        self.ensure_one()
        self.check_access('read')
        return {
            'type': 'ir.actions.act_url',
            'url': '/web/content/%s?download=true' % self.attachment_id.id,
            'target': 'download',
        }
