# -*- coding: utf-8 -*-
import secrets
from datetime import timedelta

from odoo import api, fields, models

TOKEN_TTL_HOURS = 10


class DocumentsWordWopiToken(models.Model):
    """Jeton d'accès temporaire transmis au serveur WOPI (Collabora/OnlyOffice)."""
    _name = 'documents.word.wopi.token'
    _description = "Jeton d'accès WOPI"
    _order = 'id desc'

    token = fields.Char(required=True, index=True, readonly=True)
    document_id = fields.Many2one('documents.document', required=True, ondelete='cascade', index=True)
    user_id = fields.Many2one('res.users', required=True, ondelete='cascade')
    can_write = fields.Boolean()
    expiry = fields.Datetime(required=True, index=True)

    @api.model
    def _generate(self, document, user, can_write):
        record = self.sudo().create({
            'token': secrets.token_urlsafe(48),
            'document_id': document.id,
            'user_id': user.id,
            'can_write': can_write,
            'expiry': fields.Datetime.now() + timedelta(hours=TOKEN_TTL_HOURS),
        })
        return record

    @api.model
    def _find_valid(self, token, document_id):
        if not token:
            return self.browse()
        return self.sudo().search([
            ('token', '=', token),
            ('document_id', '=', document_id),
            ('expiry', '>', fields.Datetime.now()),
        ], limit=1)

    @api.model
    def _gc_expired_tokens(self):
        self.sudo().search([('expiry', '<', fields.Datetime.now())]).unlink()
