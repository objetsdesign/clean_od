from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError

# Comptes par défaut du plan comptable tunisien livré avec Odoo (l10n_tn)
DEFAULT_ACCOUNTS = {
    "l10n_tn_cnss_account_id": ("45311", "Organismes sociaux - CNSS"),
    "l10n_tn_cnss_expense_account_id": ("6470", "Cotisations de sécurité sociale"),
    "l10n_tn_cnss_staff_account_id": ("425", "Personnel - Rémunérations dues"),
    "l10n_tn_cnss_penalty_account_id": ("6518", "Pénalités et intérêts de retard"),
}


class ResCompany(models.Model):
    _inherit = "res.company"

    l10n_tn_cnss_number = fields.Char(
        "N° employeur CNSS", size=10,
        help="10 chiffres : matricule (8) suivi de la clé (2).")
    l10n_tn_cnss_office = fields.Char("Bureau CNSS")
    l10n_tn_cnss_user_id = fields.Many2one(
        "res.users", "Responsable CNSS",
        help="Reçoit les rappels d'échéance et d'immatriculation. Sans responsable, aucun rappel n'est créé.")
    l10n_tn_cnss_late_payment_rate = fields.Float(
        "Pénalité de retard de paiement (% / mois)", default=1.0, digits=(16, 3))
    l10n_tn_cnss_late_filing_rate = fields.Float(
        "Pénalité de défaut de déclaration (% / mois)", default=0.5, digits=(16, 3))
    l10n_tn_cnss_payslip_base_codes = fields.Char(
        "Codes de paie : assiette", default="GROSS",
        help="Codes des règles salariales formant le salaire brut, séparés par des virgules.")
    l10n_tn_cnss_payslip_excluded_codes = fields.Char(
        "Codes de paie : éléments exclus",
        help="Codes des règles à déduire de l'assiette (indemnités exonérées), séparés par des virgules.")
    l10n_tn_cnss_entry_mode = fields.Selection([
        ("both", "Part patronale et part salariale"),
        ("employer", "Part patronale seule (la paie comptabilise déjà la retenue salariale)"),
        ("none", "Aucune écriture (tout est comptabilisé par la paie)"),
    ], "Écriture des cotisations", default="both", required=True)
    l10n_tn_cnss_journal_id = fields.Many2one(
        "account.journal", "Journal CNSS", domain="[('type', '=', 'general')]", check_company=True)
    l10n_tn_cnss_account_id = fields.Many2one("account.account", "Compte CNSS à payer", check_company=True)
    l10n_tn_cnss_expense_account_id = fields.Many2one(
        "account.account", "Compte de charge patronale", check_company=True)
    l10n_tn_cnss_staff_account_id = fields.Many2one(
        "account.account", "Compte personnel - rémunérations dues", check_company=True)
    l10n_tn_cnss_penalty_account_id = fields.Many2one(
        "account.account", "Compte de pénalités", check_company=True)

    @api.constrains("l10n_tn_cnss_number")
    def _check_l10n_tn_cnss_number(self):
        for company in self:
            number = company.l10n_tn_cnss_number
            if number and not (number.isascii() and number.isdigit() and len(number) == 10):
                raise ValidationError(_("Le n° employeur CNSS doit comporter exactement 10 chiffres (matricule + clé)."))

    def _l10n_tn_cnss_get_account(self, field_name):
        """Compte configuré, sinon compte du plan tunisien trouvé par son code."""
        self.ensure_one()
        account = self[field_name]
        if account:
            return account
        code, label = DEFAULT_ACCOUNTS[field_name]
        account = self.env["account.account"].with_company(self).search([
            *self.env["account.account"]._check_company_domain(self),
            ("code", "=like", code + "%"), ("deprecated", "=", False),
        ], order="code", limit=1)
        if not account:
            raise UserError(_(
                "Aucun compte %(code)s (%(label)s) dans le plan comptable de %(company)s. "
                "Choisissez-le dans CNSS Tunisie > Configuration > Paramètres.",
                code=code, label=label, company=self.name))
        return account

    def _l10n_tn_cnss_get_journal(self):
        self.ensure_one()
        journal = self.l10n_tn_cnss_journal_id or self.env["account.journal"].search([
            *self.env["account.journal"]._check_company_domain(self), ("type", "=", "general"),
        ], limit=1)
        if not journal:
            raise UserError(_("Créez un journal d'opérations diverses pour %s.", self.name))
        return journal
