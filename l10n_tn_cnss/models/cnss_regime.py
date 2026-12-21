from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError
from odoo.tools import float_round

CATEGORIES = [
    ("general", "Régime général"),
    ("fund", "Fonds perte d'emploi"),
    ("complementary", "Régime complémentaire (CAVIS)"),
    ("accident", "Accidents du travail"),
]


def round_tnd(amount):
    """Arrondi au millime."""
    return float_round(amount, precision_digits=3)


class CnssRegime(models.Model):
    _name = "l10n.tn.cnss.regime"
    _description = "Régime CNSS"
    _order = "sequence, id"

    name = fields.Char("Régime", required=True)
    code = fields.Char(required=True)
    sequence = fields.Integer(default=10)
    active = fields.Boolean(default=True)
    note = fields.Text("Références")
    rate_ids = fields.One2many("l10n.tn.cnss.rate", "regime_id", "Taux")
    current_employer_rate = fields.Float(
        "Employeur (%)", compute="_compute_current_rates", digits=(16, 3),
        help="Taux en vigueur aujourd'hui, hors accidents du travail et régime complémentaire.")
    current_employee_rate = fields.Float("Salarié (%)", compute="_compute_current_rates", digits=(16, 3))

    _sql_constraints = [("code_uniq", "unique(code)", "Ce code de régime existe déjà.")]

    @api.depends("rate_ids.date_from", "rate_ids.date_to", "rate_ids.category",
                 "rate_ids.employer_rate", "rate_ids.employee_rate")
    def _compute_current_rates(self):
        today = fields.Date.context_today(self)
        for regime in self:
            rates = regime._get_rates(today).filtered(lambda r: r.category != "complementary")
            regime.current_employer_rate = sum(rates.mapped("employer_rate"))
            regime.current_employee_rate = sum(rates.mapped("employee_rate"))

    def _get_rates(self, date):
        self.ensure_one()
        return self.rate_ids.filtered(
            lambda r: r.date_from and r.date_from <= date and (not r.date_to or r.date_to >= date))


class CnssRate(models.Model):
    _name = "l10n.tn.cnss.rate"
    _description = "Taux de cotisation CNSS"
    _order = "date_from desc, id"

    regime_id = fields.Many2one("l10n.tn.cnss.regime", required=True, ondelete="cascade")
    name = fields.Char("Cotisation", required=True)
    category = fields.Selection(
        [c for c in CATEGORIES if c[0] != "accident"], "Nature", required=True, default="general")
    employer_rate = fields.Float("Employeur (%)", digits=(16, 3))
    employee_rate = fields.Float("Salarié (%)", digits=(16, 3))
    smig_multiple = fields.Float(
        "Au-delà de n × SMIG", digits=(16, 2),
        help="0 : cotisation due dès le premier dinar. 6 : due sur la part du salaire dépassant 6 fois le SMIG.")
    date_from = fields.Date("Du", required=True)
    date_to = fields.Date("Au")

    @api.constrains("employer_rate", "employee_rate", "smig_multiple", "date_from", "date_to")
    def _check_values(self):
        for rate in self:
            if not (0 <= rate.employer_rate <= 100 and 0 <= rate.employee_rate <= 100) or rate.smig_multiple < 0:
                raise ValidationError(_("Taux invalide sur « %s ».", rate.name))
            if rate.date_to and rate.date_to < rate.date_from:
                raise ValidationError(_("Dates incohérentes sur « %s ».", rate.name))


class CnssSmig(models.Model):
    _name = "l10n.tn.cnss.smig"
    _description = "SMIG mensuel"
    _order = "date_from desc"
    _rec_name = "date_from"

    date_from = fields.Date("À partir du", required=True)
    amount_48 = fields.Float("SMIG 48 h (DT/mois)", digits=(16, 3), required=True)
    amount_40 = fields.Float("SMIG 40 h (DT/mois)", digits=(16, 3))

    _sql_constraints = [("date_uniq", "unique(date_from)", "Un SMIG existe déjà à cette date.")]

    @api.model
    def _get_amount(self, date):
        smig = self.search([("date_from", "<=", date)], limit=1)
        if not smig:
            raise UserError(_("Aucun SMIG n'est paramétré au %s : il est nécessaire au calcul du régime complémentaire.", date))
        return smig.amount_48


class CnssExploitation(models.Model):
    _name = "l10n.tn.cnss.exploitation"
    _description = "Code d'exploitation CNSS"
    _order = "company_id, code"
    _check_company_auto = True

    name = fields.Char("Libellé", required=True)
    code = fields.Char("Code d'exploitation", required=True, size=4, default="0000",
                       help="4 chiffres attribués par la CNSS ; 0000 correspond au taux plein.")
    company_id = fields.Many2one("res.company", "Société", required=True, default=lambda s: s.env.company)
    regime_id = fields.Many2one("l10n.tn.cnss.regime", "Régime", required=True)
    accident_rate = fields.Float(
        "Accidents du travail (%)", digits=(16, 3), default=0.4,
        help="Taux à la charge de l'employeur, de 0,4 % à 4 % selon l'activité. Reprenez celui notifié par la CNSS.")
    active = fields.Boolean(default=True)

    _sql_constraints = [("code_uniq", "unique(company_id, code)", "Ce code d'exploitation existe déjà pour la société.")]

    @api.constrains("code", "accident_rate")
    def _check_code(self):
        for rec in self:
            if not (rec.code.isascii() and rec.code.isdigit() and len(rec.code) == 4):
                raise ValidationError(_("Le code d'exploitation doit comporter exactement 4 chiffres."))
            if not 0 <= rec.accident_rate <= 100:
                raise ValidationError(_("Taux d'accidents du travail invalide."))

    @api.depends("code", "name")
    def _compute_display_name(self):
        for rec in self:
            rec.display_name = f"[{rec.code}] {rec.name}"

    def _get_contribution_bases(self, base, date, complementary=False, previous_base=0.0):
        """Assiette et taux de chaque cotisation pour UN salarié et UN mois.

        ``previous_base`` est l'assiette du même mois déjà déclarée ailleurs : elle compte
        dans le franchissement du seuil de 6 SMIG sans être cotisée deux fois.
        """
        self.ensure_one()
        result = []
        for rate in self.regime_id._get_rates(date):
            if rate.category == "complementary" and not complementary:
                continue
            rate_base = base
            if rate.smig_multiple:
                threshold = rate.smig_multiple * self.env["l10n.tn.cnss.smig"]._get_amount(date)
                rate_base = max(previous_base + base - threshold, 0.0) - max(previous_base - threshold, 0.0)
            if rate_base:
                result.append({
                    "category": rate.category, "name": rate.name, "base": round_tnd(rate_base),
                    "employer_rate": rate.employer_rate, "employee_rate": rate.employee_rate,
                })
        if self.accident_rate and base:
            result.append({
                "category": "accident", "name": _("Accidents du travail"), "base": round_tnd(base),
                "employer_rate": self.accident_rate, "employee_rate": 0.0,
            })
        return result
