# -*- coding: utf-8 -*-
from odoo import _, fields, models
from odoo.exceptions import UserError

from ..utils import docx_converter
from ..utils.docx_converter import DOCX_MIMETYPE


class DocumentsWordNew(models.TransientModel):
    _name = 'documents.word.new'
    _description = 'Nouveau document Word'

    name = fields.Char(string='Nom du document', required=True, default=lambda self: _('Nouveau document'))
    folder_id = fields.Many2one(
        'documents.document', string='Dossier',
        domain="[('type', '=', 'folder')]",
    )
    open_editor = fields.Boolean(string="Ouvrir dans l'éditeur", default=True)

    def action_create(self):
        self.ensure_one()
        name = (self.name or '').strip()
        if not name:
            raise UserError(_('Veuillez saisir un nom.'))
        if not name.lower().endswith('.docx'):
            name += '.docx'
        attachment = self.env['ir.attachment'].create({
            'name': name,
            'raw': docx_converter.blank_docx(),
            'mimetype': DOCX_MIMETYPE,
        })
        vals = {'name': name, 'attachment_id': attachment.id}
        if self.folder_id:
            vals['folder_id'] = self.folder_id.id
        document = self.env['documents.document'].create(vals)
        if self.open_editor:
            return document.action_edit_word()
        return self.env['ir.actions.act_window']._for_xml_id(
            'documents_word_editor.action_word_documents')
