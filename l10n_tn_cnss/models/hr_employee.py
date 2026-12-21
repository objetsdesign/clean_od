from dateutil.relativedelta import relativedelta

from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError

from .cnss_regime import round_tnd

GROUP = "hr.group_hr_user"


class HrEmployee(models.Model):
    _inherit = "hr.employee"

    l10n_tn_cnss_number = fields.Char(
        "N° assuré social", size=10, groups=GROUP, tracking=True, copy=False,
        help="10 chiffres : matricule (8) suivi de la clé (2).")
    l10n_tn_cnss_exploitation_id = fields.Many2one(
        "l10n.tn.cnss.exploitation", "Code d'exploitation", groups=GROUP, tracking=True,
        domain="[('company_id', '=', company_id)]")
    l10n_tn_cnss_excluded = fields.Boolean(
        "Non soumis à la CNSS", groups=GROUP, tracking=True,
        help="Stagiaires et contrats hors champ : aucun salaire n'est importé ni déclaré.")
    l10n_tn_cnss_request_date = fields.Date("Demande déposée le", groups=GROUP, tracking=True, copy=False)
    l10n_tn_cnss_registration_date = fields.Date("Immatriculé le", groups=GROUP, tracking=True, copy=False)
    l10n_tn_cnss_state = fields.Selection([
        ("todo", "À immatriculer"),
        ("requested", "Demande déposée"),
        ("done", "Immatriculé"),
        ("excluded", "Non soumis"),
    ], "Statut CNSS", compute="_compute_l10n_tn_cnss_state", store=True, groups=GROUP)
    l10n_tn_cnss_deadline = fields.Date(
        "À immatriculer avant le", compute="_compute_l10n_tn_cnss_deadline", store=True, groups=GROUP,
        help="Un mois à compter de l'embauche (premier contrat).")
    l10n_tn_cnss_complementary = fields.Boolean(
        "Régime complémentaire (CAVIS)", groups=GROUP, tracking=True,
        help="Cotisation sur la part du salaire dépassant 6 fois le SMIG.")
    l10n_tn_cnss_relief_pct = fields.Float(
        "Part patronale prise en charge par l'État (%)", groups=GROUP, tracking=True, digits=(16, 2),
        help="Programmes d'encouragement à l'emploi. S'applique au régime général uniquement, "
             "ni au fonds perte d'emploi ni aux accidents du travail.")
    l10n_tn_cnss_relief_from = fields.Date("Prise en charge du", groups=GROUP)
    l10n_tn_cnss_relief_to = fields.Date("Prise en charge au", groups=GROUP)
    l10n_tn_cnss_relief_reason = fields.Char("Programme", groups=GROUP)

    _sql_constraints = [(
        "l10n_tn_cnss_number_uniq", "unique(company_id, l10n_tn_cnss_number)",
        "Ce n° d'assuré social est déjà attribué à un autre salarié de la société.")]

    @api.constrains("l10n_tn_cnss_number", "l10n_tn_cnss_relief_pct")
    def _check_l10n_tn_cnss(self):
        for emp in self:
            number = emp.l10n_tn_cnss_number
            if number and not (number.isascii() and number.isdigit() and len(number) == 10):
                raise ValidationError(_("%s : le n° d'assuré social doit comporter exactement 10 chiffres.", emp.name))
            if not 0 <= emp.l10n_tn_cnss_relief_pct <= 100:
                raise ValidationError(_("%s : la prise en charge doit être comprise entre 0 et 100 %%.", emp.name))

    @api.depends("l10n_tn_cnss_number", "l10n_tn_cnss_request_date", "l10n_tn_cnss_excluded")
    def _compute_l10n_tn_cnss_state(self):
        for emp in self:
            if emp.l10n_tn_cnss_excluded:
                emp.l10n_tn_cnss_state = "excluded"
            elif emp.l10n_tn_cnss_number:
                emp.l10n_tn_cnss_state = "done"
            else:
                emp.l10n_tn_cnss_state = "requested" if emp.l10n_tn_cnss_request_date else "todo"

    @api.depends("first_contract_date")
    def _compute_l10n_tn_cnss_deadline(self):
        for emp in self:
            start = emp.first_contract_date
            emp.l10n_tn_cnss_deadline = start + relativedelta(months=1) if start else False

    def _l10n_tn_cnss_relief(self, date):
        """Taux (%) de prise en charge de la part patronale à la date donnée."""
        self.ensure_one()
        start, end = self.l10n_tn_cnss_relief_from, self.l10n_tn_cnss_relief_to
        if (start and date < start) or (end and date > end):
            return 0.0
        return self.l10n_tn_cnss_relief_pct

    def _l10n_tn_cnss_contributions(self, base, date, exploitation=None, previous_base=0.0):
        """Cotisations détaillées du salarié pour un mois, arrondies au millime."""
        self.ensure_one()
        exploitation = exploitation or self.l10n_tn_cnss_exploitation_id
        if not exploitation:
            raise UserError(_("Aucun code d'exploitation CNSS sur la fiche de %s.", self.name))
        lines = exploitation._get_contribution_bases(
            base, date, complementary=self.l10n_tn_cnss_complementary, previous_base=previous_base)
        relief = self._l10n_tn_cnss_relief(date)
        for line in lines:
            line["relief_pct"] = relief if line["category"] == "general" else 0.0
            employer = round_tnd(line["base"] * line["employer_rate"] / 100)
            line["relief_amount"] = round_tnd(employer * line["relief_pct"] / 100)
            line["employer_amount"] = round_tnd(employer - line["relief_amount"])
            line["employee_amount"] = round_tnd(line["base"] * line["employee_rate"] / 100)
        return lines

    def l10n_tn_cnss_get_amounts(self, base, date):
        """À appeler depuis une règle de paie : {'employee': ..., 'employer': ...}."""
        self.ensure_one()
        self.check_access("read")
        employee = self.sudo()
        if employee.l10n_tn_cnss_excluded:
            return {"employee": 0.0, "employer": 0.0}
        lines = employee._l10n_tn_cnss_contributions(base, fields.Date.to_date(date))
        return {
            "employee": round_tnd(sum(l["employee_amount"] for l in lines)),
            "employer": round_tnd(sum(l["employer_amount"] for l in lines)),
        }

    @api.model
    def _cron_l10n_tn_cnss_registration(self):
        """Rappelle les immatriculations à faire, une seule fois par salarié."""
        summary = "Immatriculation CNSS"
        for company in self.env["res.company"].search([("l10n_tn_cnss_user_id", "!=", False)]):
            employees = self.search([
                ("company_id", "=", company.id), ("l10n_tn_cnss_state", "=", "todo"),
                ("l10n_tn_cnss_deadline", "!=", False),
            ])
            for emp in employees:
                if emp.activity_ids.filtered(lambda a: a.summary == summary):
                    continue
                emp.activity_schedule(
                    "mail.mail_activity_data_todo", date_deadline=emp.l10n_tn_cnss_deadline, summary=summary,
                    note=_("Ce salarié n'a pas de n° d'assuré social."), user_id=company.l10n_tn_cnss_user_id.id)

    def action_l10n_tn_cnss_wages(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window", "name": _("Salaires CNSS"), "res_model": "l10n.tn.cnss.wage",
            "view_mode": "list,form", "domain": [("employee_id", "=", self.id)],
            "context": {"default_employee_id": self.id},
        }


class HrContract(models.Model):
    _inherit = "hr.contract"

    l10n_tn_cnss_excluded_amount = fields.Monetary(
        "Indemnités exclues de l'assiette CNSS",
        help="Montant mensuel compris dans le salaire mais exonéré de cotisations "
             "(décret n° 2003-1098 : remboursements de frais, indemnités plafonnées...).")
