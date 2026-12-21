from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError


class CnssWage(models.Model):
    _name = "l10n.tn.cnss.wage"
    _description = "Salaire mensuel soumis à la CNSS"
    _order = "period desc, employee_id, id"
    _check_company_auto = True

    employee_id = fields.Many2one("hr.employee", "Salarié", required=True, check_company=True, index=True)
    company_id = fields.Many2one("res.company", "Société", required=True, default=lambda s: s.env.company)
    currency_id = fields.Many2one(related="company_id.currency_id")
    period = fields.Date("Mois", required=True, default=lambda s: fields.Date.context_today(s).replace(day=1),
                         help="Ramené automatiquement au premier jour du mois.")
    exploitation_id = fields.Many2one(
        "l10n.tn.cnss.exploitation", "Code d'exploitation", required=True, check_company=True,
        compute="_compute_exploitation_id", store=True, readonly=False, precompute=True)
    gross = fields.Monetary("Salaire brut")
    excluded = fields.Monetary("Éléments exclus")
    base = fields.Monetary("Assiette CNSS", compute="_compute_base", store=True)
    source = fields.Selection(
        [("manual", "Saisie"), ("contract", "Contrat"), ("payslip", "Bulletin de paie")],
        "Origine", default="manual", required=True, readonly=True)
    contract_id = fields.Many2one("hr.contract", "Contrat", readonly=True, ondelete="set null")
    payslip_ref = fields.Integer("ID du bulletin", readonly=True, index=True)
    note = fields.Char("Remarque")
    declaration_id = fields.Many2one(
        "l10n.tn.cnss.declaration", "Déclaration", readonly=True, copy=False, index=True, ondelete="set null")
    declaration_state = fields.Selection(related="declaration_id.state", string="Statut")

    @api.depends("employee_id")
    def _compute_exploitation_id(self):
        for wage in self:
            wage.exploitation_id = wage.employee_id.l10n_tn_cnss_exploitation_id or wage.exploitation_id

    @api.depends("gross", "excluded")
    def _compute_base(self):
        for wage in self:
            wage.base = wage.gross - wage.excluded

    @api.depends("employee_id", "period")
    def _compute_display_name(self):
        for wage in self:
            month = wage.period.strftime("%m/%Y") if wage.period else ""
            wage.display_name = f"{wage.employee_id.name or ''} - {month}"

    @api.constrains("gross", "excluded")
    def _check_excluded(self):
        for wage in self:
            if wage.gross >= 0 and not 0 <= wage.excluded <= wage.gross:
                raise ValidationError(_("%s : les éléments exclus doivent être compris entre 0 et le salaire brut.",
                                        wage.display_name))

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get("period"):
                vals["period"] = fields.Date.to_date(vals["period"]).replace(day=1)
        return super().create(vals_list)

    def write(self, vals):
        if set(vals) - {"note", "declaration_id"}:
            self._check_not_declared()
        if vals.get("period"):
            vals = dict(vals, period=fields.Date.to_date(vals["period"]).replace(day=1))
        if {"period", "employee_id", "exploitation_id", "company_id"} & set(vals):
            vals = dict(vals, declaration_id=False)  # le salaire peut relever d'une autre déclaration
        return super().write(vals)

    @api.ondelete(at_uninstall=False)
    def _check_not_declared(self):
        locked = self.filtered(lambda w: w.declaration_id.state in ("confirmed", "filed", "paid"))
        if locked:
            raise UserError(_(
                "%(wage)s figure dans la déclaration %(decl)s, déjà confirmée. Saisissez un nouveau salaire "
                "(positif ou négatif) pour ce mois et établissez une déclaration complémentaire.",
                wage=locked[0].display_name, decl=locked[0].declaration_id.name))
