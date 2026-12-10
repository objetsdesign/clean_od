# -*- coding: utf-8 -*-
from odoo import _, fields, models


class DocumentsWordHistory(models.TransientModel):
    _name = 'documents.word.history'
    _description = 'Historique des versions Word'

    document_id = fields.Many2one('documents.document', required=True, ondelete='cascade')
    name = fields.Char(related='document_id.name', string='Nom du document')
    line_ids = fields.One2many('documents.word.history.line', 'wizard_id', string='Versions')


class DocumentsWordHistoryLine(models.TransientModel):
    _name = 'documents.word.history.line'
    _description = 'Ligne de version Word'
    _order = 'version_date desc'

    wizard_id = fields.Many2one('documents.word.history', required=True, ondelete='cascade')
    version_ref = fields.Integer(required=True)
    version_date = fields.Datetime(string='Date')
    user_name = fields.Char(string='Modifié par')
    note = fields.Char(string='Note')
    origin = fields.Selection([
        ('internal', 'Éditeur intégré'),
        ('wopi', 'Collabora / OnlyOffice'),
        ('word', 'Microsoft Word'),
        ('restore', 'Restauration'),
    ], string='Origine')
    file_size = fields.Integer(string='Taille (octets)')

    def action_download(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_url',
            'url': '/documents_word_editor/version/%s/download' % self.version_ref,
            'target': 'download',
        }

    def action_restore(self):
        self.ensure_one()
        document = self.wizard_id.document_id
        document._word_restore_version(self.version_ref)
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': _('Version restaurée'),
                'message': _('La version a été restaurée. La version courante a été conservée dans l\'historique.'),
                'type': 'success',
                'next': {'type': 'ir.actions.act_window_close'},
            },
        }
