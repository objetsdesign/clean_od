from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    """Reprend le matricule des fiches employé dans les déclarations en brouillon."""
    env = api.Environment(cr, SUPERUSER_ID, {})
    env["cnss.simple.declaration"].search([("state", "=", "draft")])._refresh_matricules()
