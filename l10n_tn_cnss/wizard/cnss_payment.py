from odoo import _, api, fields, models
from odoo.exceptions import UserError


class CnssPayment(models.TransientModel):
    _name = "l10n.tn.cnss.payment"
    _description = "Paiement CNSS"

    declaration_id = fields.Many2one("l10n.tn.cnss.declaration", "Déclaration", required=True, readonly=True)
    company_id = fields.Many2one(related="declaration_id.company_id")
    currency_id = fields.Many2one(related="declaration_id.currency_id")
    date_due = fields.Date(related="declaration_id.date_due")
    date = fields.Date("Date de paiement", required=True, default=fields.Date.context_today)
    amount = fields.Monetary("Cotisations", related="declaration_id.amount_total")
    penalty_amount = fields.Monetary(
        "Pénalités", compute="_compute_penalty", store=True, readonly=False,
        help="Calcul indicatif : reprenez le montant notifié par la CNSS s'il diffère.")
    total = fields.Monetary("Total à payer", compute="_compute_total")
    create_move = fields.Boolean("Comptabiliser le paiement", default=True)
    journal_id = fields.Many2one(
        "account.journal", "Banque", domain="[('type', 'in', ('bank', 'cash')), ('company_id', '=', company_id)]",
        default=lambda s: s.env["account.journal"].search(
            [("type", "=", "bank"), ("company_id", "=", s.env.company.id)], limit=1))
    reference = fields.Char("Référence")

    @api.depends("date", "declaration_id")
    def _compute_penalty(self):
        for wizard in self:
            wizard.penalty_amount = wizard.declaration_id._penalty(wizard.date) if wizard.date else 0.0

    @api.depends("amount", "penalty_amount")
    def _compute_total(self):
        for wizard in self:
            wizard.total = wizard.amount + wizard.penalty_amount

    def action_pay(self):
        self.ensure_one()
        declaration = self.declaration_id
        declaration._check_state("filed")
        if self.penalty_amount < 0:
            raise UserError(_("Les pénalités ne peuvent pas être négatives."))
        move = self.env["account.move"]
        if self.create_move and self.total:
            move = self._create_payment_move()
        declaration.write({
            "state": "paid", "date_paid": self.date, "payment_ref": self.reference,
            "penalty_amount": self.penalty_amount, "payment_move_id": move.id,
        })
        return {"type": "ir.actions.act_window_close"}

    def _create_payment_move(self):
        declaration, company = self.declaration_id, self.company_id.sudo()
        journal = self.journal_id.sudo()
        if not journal:
            raise UserError(_("Choisissez la banque."))
        # Compte d'attente du journal s'il existe : le relevé bancaire viendra le solder.
        bank = journal.outbound_payment_method_line_ids.payment_account_id[:1] or journal.default_account_id
        if not bank:
            raise UserError(_("Le journal %s n'a pas de compte.", journal.name))
        cnss = company._l10n_tn_cnss_get_account("l10n_tn_cnss_account_id")
        lines = [(cnss.id, self.amount, declaration.name)] if self.amount else []
        if self.penalty_amount:
            penalty = company._l10n_tn_cnss_get_account("l10n_tn_cnss_penalty_account_id")
            lines.append((penalty.id, self.penalty_amount, _("Pénalités de retard %s", declaration.name)))
        lines.append((bank.id, -self.total, _("Paiement %s", declaration.name)))
        move = declaration._create_move(journal, self.date, lines, ref=self.reference or declaration.name)
        if cnss.reconcile and declaration.sudo().move_id:
            (move | declaration.sudo().move_id).line_ids.filtered(
                lambda l: l.account_id == cnss and not l.reconciled).reconcile()
        return move
