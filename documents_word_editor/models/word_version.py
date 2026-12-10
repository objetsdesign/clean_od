# -*- coding: utf-8 -*-
from odoo import api, fields, models


class DocumentsWordVersion(models.Model):
    """Copie d'un fichier Word avant chaque enregistrement.

    Aucun droit d'accès n'est donné aux utilisateurs sur ce modèle : on y
    accède uniquement via les méthodes de documents.document, qui vérifient
    d'abord les droits sur le document lui-même (puis passent en sudo).
    """
    _name = 'documents.word.version'
    _description = 'Version de document Word'
    _order = 'create_date desc, id desc'

    document_id = fields.Many2one(
        'documents.document', string='Document', required=True,
        ondelete='cascade', index=True,
    )
    name = fields.Char(string='Nom du fichier', required=True)
    datas = fields.Binary(string='Fichier', attachment=True, required=True)
    file_size = fields.Integer(string='Taille (octets)')
    user_id = fields.Many2one('res.users', string='Modifié par', default=lambda self: self.env.uid)
    note = fields.Char(string='Note')
    origin = fields.Selection([
        ('internal', 'Éditeur intégré'),
        ('wopi', 'Collabora / OnlyOffice'),
        ('word', 'Microsoft Word'),
        ('restore', 'Restauration'),
    ], string='Origine', default='internal')

    @api.model
    def _prune(self, document, keep):
        """Ne garde que les `keep` versions les plus récentes du document."""
        if not keep or keep <= 0:
            return
        versions = self.sudo().search([('document_id', '=', document.id)])
        versions[keep:].unlink()
