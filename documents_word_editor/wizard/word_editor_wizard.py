# -*- coding: utf-8 -*-
import base64
import re

from odoo import _, fields, models
from odoo.exceptions import AccessError, UserError

from ..utils import docx_converter

# /web/image/123, /web/image/123-abcd/nom.png, /web/image/ir.attachment/123/datas
_ODOO_IMG_RE = re.compile(r'''src=(["'])(/web/image/(?:ir\.attachment/)?(\d+)[^"']*)\1''')


class DocumentsWordEditor(models.TransientModel):
    _name = 'documents.word.editor'
    _description = 'Éditeur de document Word'

    document_id = fields.Many2one('documents.document', required=True, ondelete='cascade')
    name = fields.Char(related='document_id.name', string='Nom du document')
    folder_id = fields.Many2one(related='document_id.folder_id', string='Dossier')
    content = fields.Html(string='Contenu', sanitize_style=False, strip_style=False)
    version_note = fields.Char(string='Note de version')

    def _inline_odoo_images(self, html):
        """Remplace les images Odoo (/web/image/ID) par des data URI pour LibreOffice."""
        Attachment = self.env['ir.attachment']

        def _replace(match):
            quote, url, att_id = match.group(1), match.group(2), int(match.group(3))
            try:
                attachment = Attachment.browse(att_id).exists()
                if attachment:
                    attachment.check_access('read')
                    raw = attachment.raw
                    if raw:
                        mimetype = attachment.mimetype or 'image/png'
                        return 'src=%s%s%s' % (quote, 'data:%s;base64,%s' % (
                            mimetype, base64.b64encode(raw).decode()), quote)
            except AccessError:
                pass
            return 'src=%s%s%s' % (quote, url, quote)

        return _ODOO_IMG_RE.sub(_replace, html or '')

    def _save(self):
        self.ensure_one()
        document = self.document_id
        html = self._inline_odoo_images(str(self.content or ''))
        try:
            data = docx_converter.html_to_docx(
                html, document._word_soffice_path(), title=document.name,
            )
        except docx_converter.ConversionError as exc:
            raise UserError(str(exc)) from exc
        document._word_write_content(data, note=self.version_note or _('Éditeur intégré'), origin='internal')
        self.version_note = False

    def action_save(self):
        self._save()
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': _('Enregistré'),
                'message': _('« %s » a été enregistré.', self.document_id.name),
                'type': 'success',
                'sticky': False,
            },
        }

    def action_save_close(self):
        self._save()
        return self._back_action()

    def action_discard(self):
        return self._back_action()

    def action_download(self):
        return self.document_id.action_word_download()

    def action_open_in_word(self):
        return self.document_id.action_open_in_word()

    def action_history(self):
        return self.document_id.action_word_history()

    def _back_action(self):
        return self.env['ir.actions.act_window']._for_xml_id(
            'documents_word_editor.action_word_documents')
