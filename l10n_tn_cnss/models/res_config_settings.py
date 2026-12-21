from odoo import fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = "res.config.settings"

    l10n_tn_cnss_number = fields.Char(related="company_id.l10n_tn_cnss_number", readonly=False)
    l10n_tn_cnss_office = fields.Char(related="company_id.l10n_tn_cnss_office", readonly=False)
    l10n_tn_cnss_user_id = fields.Many2one(related="company_id.l10n_tn_cnss_user_id", readonly=False)
    l10n_tn_cnss_late_payment_rate = fields.Float(
        related="company_id.l10n_tn_cnss_late_payment_rate", readonly=False)
    l10n_tn_cnss_late_filing_rate = fields.Float(
        related="company_id.l10n_tn_cnss_late_filing_rate", readonly=False)
    l10n_tn_cnss_payslip_base_codes = fields.Char(
        related="company_id.l10n_tn_cnss_payslip_base_codes", readonly=False)
    l10n_tn_cnss_payslip_excluded_codes = fields.Char(
        related="company_id.l10n_tn_cnss_payslip_excluded_codes", readonly=False)
    l10n_tn_cnss_entry_mode = fields.Selection(
        related="company_id.l10n_tn_cnss_entry_mode", readonly=False, required=True)
    l10n_tn_cnss_journal_id = fields.Many2one(related="company_id.l10n_tn_cnss_journal_id", readonly=False)
    l10n_tn_cnss_account_id = fields.Many2one(related="company_id.l10n_tn_cnss_account_id", readonly=False)
    l10n_tn_cnss_expense_account_id = fields.Many2one(
        related="company_id.l10n_tn_cnss_expense_account_id", readonly=False)
    l10n_tn_cnss_staff_account_id = fields.Many2one(
        related="company_id.l10n_tn_cnss_staff_account_id", readonly=False)
    l10n_tn_cnss_penalty_account_id = fields.Many2one(
        related="company_id.l10n_tn_cnss_penalty_account_id", readonly=False)
