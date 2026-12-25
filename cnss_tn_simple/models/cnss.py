from collections import defaultdict
from datetime import date

from dateutil.relativedelta import relativedelta

from odoo import _, api, fields, models
from odoo.exceptions import UserError
from odoo.tools import float_round

LINES_PER_PAGE = 12


def r3(amount):
    """Arrondi au millime."""
    return float_round(amount, precision_digits=3)


class HrEmployee(models.Model):
    _inherit = "hr.employee"

    cnss_matricule = fields.Char("Matricule CNSS", groups="hr.group_hr_user")
    cnss_internal_number = fields.Char("N° interne", groups="hr.group_hr_user")
    cnss_worker_type = fields.Selection(
        [("permanent", "Permanent"), ("occasional", "Occasionnel")], "Type (CNSS)",
        default="permanent", groups="hr.group_hr_user")
    cnss_excluded = fields.Boolean("Non déclaré à la CNSS", groups="hr.group_hr_user")
    cnss_hourly_rate = fields.Float(
        "Taux horaire (DT/h)", digits=(16, 3), groups="hr.group_hr_user",
        help="Pour un salarié payé à l'heure, ex. 4,000. Laissez 0 pour un salarié au mois.")

    cnss_has_number = fields.Boolean(compute="_compute_cnss_has_number", groups="hr.group_hr_user")

    def _compute_cnss_has_number(self):
        """Vrai si la paie tunisienne fournit déjà « N° CNSS (matricule assuré) »."""
        self.cnss_has_number = "cnss_number" in self._fields

    def _cnss_get_matricule(self):
        """Matricule de la fiche employé (onglet Paie Tunisie), sinon celui de ce module."""
        self.ensure_one()
        emp = self.sudo()
        number = emp.cnss_number if "cnss_number" in emp._fields else False
        return number or emp.cnss_matricule

    def _cnss_get_hourly_rate(self):
        """Taux horaire du salarié ; à défaut, celui du contrat horaire de la paie Enterprise."""
        self.ensure_one()
        emp = self.sudo()
        if emp.cnss_hourly_rate:
            return emp.cnss_hourly_rate
        contract = emp.contract_id if "contract_id" in emp._fields else False
        if contract and "wage_type" in contract._fields and contract.wage_type == "hourly":
            return contract.hourly_wage
        return 0.0


class ResCompany(models.Model):
    _inherit = "res.company"

    cnss_employer_number = fields.Char("N° employeur CNSS", help="Ex. : 627981-03")
    cnss_office = fields.Char("Bureau régional (BR)")
    cnss_at_rate = fields.Float("Taux accident de travail (%)", digits=(16, 3), default=0.5)


class CnssDeclaration(models.Model):
    _name = "cnss.simple.declaration"
    _description = "Déclaration trimestrielle CNSS"
    _order = "year desc, quarter desc"

    name = fields.Char("Référence", compute="_compute_name", store=True)
    company_id = fields.Many2one("res.company", "Société", required=True, default=lambda s: s.env.company)
    currency_id = fields.Many2one(related="company_id.currency_id")
    year = fields.Integer("Année", required=True, default=lambda s: fields.Date.today().year)
    quarter = fields.Selection([("1", "1"), ("2", "2"), ("3", "3"), ("4", "4")], "Trimestre", required=True,
                               default=lambda s: str((fields.Date.today().month - 1) // 3 + 1))
    employer_number = fields.Char("N° employeur", compute="_compute_company_info", store=True, readonly=False)
    office = fields.Char("BR", compute="_compute_company_info", store=True, readonly=False)
    social_rate = fields.Float(
        "Taux sécurité sociale (%)", digits=(16, 3), compute="_compute_social_rate", store=True, readonly=False,
        help="25,75 % jusqu'en 2024 ; 26,75 % depuis 2025 (fonds perte d'emploi 0,5 % + 0,5 % compris).")
    at_rate = fields.Float("Taux accident de travail (%)", digits=(16, 3),
                           compute="_compute_company_info", store=True, readonly=False)
    line_ids = fields.One2many("cnss.simple.declaration.line", "declaration_id", "Salariés")
    date_done = fields.Date("Fait le", default=fields.Date.context_today)
    state = fields.Selection([("draft", "Brouillon"), ("done", "Validée")], default="draft", required=True)
    payslip_basis = fields.Selection(
        [("gross", "Salaire brut (base CNSS)"), ("basic", "Salaire de base")], "Montant repris de la paie",
        default="gross", required=True,
        help="Colonne des bulletins reprise comme salaire soumis à la CNSS. Normalement le salaire brut avant CNSS, "
             "et non le salaire imposable.")
    has_payroll = fields.Boolean(compute="_compute_has_payroll")

    count_permanent = fields.Integer("Permanents", compute="_compute_totals")
    count_occasional = fields.Integer("Occasionnels", compute="_compute_totals")
    count_total = fields.Integer("Total salariés", compute="_compute_totals")
    total_month_1 = fields.Float("Total 1er mois", digits=(16, 3), compute="_compute_totals")
    total_month_2 = fields.Float("Total 2e mois", digits=(16, 3), compute="_compute_totals")
    total_month_3 = fields.Float("Total 3e mois", digits=(16, 3), compute="_compute_totals")
    base = fields.Float("Salaires déclarés", digits=(16, 3), compute="_compute_totals")
    social_amount = fields.Float("Sécurité sociale", digits=(16, 3), compute="_compute_totals")
    at_amount = fields.Float("Accident de travail", digits=(16, 3), compute="_compute_totals")
    contribution = fields.Float("Cotisations", digits=(16, 3), compute="_compute_totals")
    penalty = fields.Float("Pénalités", digits=(16, 3))
    amount_total = fields.Float("Total à payer", digits=(16, 3), compute="_compute_totals")

    @api.depends("year", "quarter")
    def _compute_name(self):
        for rec in self:
            rec.name = f"CNSS T{rec.quarter}/{rec.year}"

    @api.depends("company_id")
    def _compute_company_info(self):
        for rec in self:
            rec.employer_number = rec.company_id.cnss_employer_number
            rec.office = rec.company_id.cnss_office
            rec.at_rate = rec.company_id.cnss_at_rate

    @api.depends("year")
    def _compute_social_rate(self):
        for rec in self:
            rec.social_rate = 26.75 if rec.year >= 2025 else 25.75

    @api.depends("line_ids.month_1", "line_ids.month_2", "line_ids.month_3", "line_ids.worker_type",
                 "social_rate", "at_rate", "penalty")
    def _compute_totals(self):
        for rec in self:
            lines = rec.line_ids
            rec.count_permanent = len(lines.filtered(lambda l: l.worker_type != "occasional"))
            rec.count_occasional = len(lines) - rec.count_permanent
            rec.count_total = len(lines)
            rec.total_month_1 = r3(sum(lines.mapped("month_1")))
            rec.total_month_2 = r3(sum(lines.mapped("month_2")))
            rec.total_month_3 = r3(sum(lines.mapped("month_3")))
            rec.base = r3(sum(lines.mapped("total")))
            rec.social_amount = r3(rec.base * rec.social_rate / 100)
            rec.at_amount = r3(rec.base * rec.at_rate / 100)
            # Comme l'état CNSS : cotisations = salaires x (taux SS + taux AT)
            rec.contribution = r3(rec.base * (rec.social_rate + rec.at_rate) / 100)
            rec.amount_total = r3(rec.contribution + rec.penalty)

    def _compute_has_payroll(self):
        self.has_payroll = "hr.payslip" in self.env

    def _payslip_cnss_gross(self, slip):
        """Brut servant de base à la CNSS, avant déduction de la CNSS.

        Le champ gross_wage d'Odoo lit la règle GROSS, qui est ici le salaire imposable
        (brut - CNSS). On lit donc d'abord la règle BRUT, puis la catégorie BRUT, et enfin
        une règle nommée « Salaire brut ». Sans brut distinct, on garde le brut standard d'Odoo.
        """
        lines = slip.line_ids
        found = (lines.filtered(lambda l: l.code == "BRUT")
                 or lines.filtered(lambda l: l.category_id.code == "BRUT")
                 or lines.filtered(lambda l: (l.name or "").strip().lower() == "salaire brut")[:1])
        if found:
            return sum(found.mapped("total"))
        if "gross_wage" in slip._fields:
            return slip.gross_wage
        return sum(lines.filtered(lambda l: l.code == "GROSS").mapped("total"))

    def _payslip_amount(self, slip):
        """Brut CNSS (ou salaire de base) d'un bulletin."""
        if self.payslip_basis == "gross":
            amount = self._payslip_cnss_gross(slip)
        elif "basic_wage" in slip._fields:
            amount = slip.basic_wage
        else:
            amount = sum(slip.line_ids.filtered(lambda l: l.code == "BASIC").mapped("total"))
        if "credit_note" in slip._fields and slip.credit_note:
            amount = -abs(amount)
        return amount

    def action_import_payslips(self):
        """Remplit les 3 mois de chaque salarié avec ses bulletins validés du trimestre."""
        self.ensure_one()
        if self.state != "draft":
            raise UserError(_("Remettez la déclaration en brouillon."))
        if "hr.payslip" not in self.env:
            raise UserError(_("Aucun module de paie n'est installé."))
        start = date(self.year, int(self.quarter) * 3 - 2, 1)
        end = start + relativedelta(months=3, days=-1)
        Payslip = self.env["hr.payslip"].sudo()
        states = [s for s in ("done", "paid") if s in dict(Payslip._fields["state"].selection)]
        slips = Payslip.search([
            ("company_id", "=", self.company_id.id), ("state", "in", states),
            ("date_to", ">=", start), ("date_to", "<=", end),
            ("employee_id.cnss_excluded", "=", False),
        ])
        if not slips:
            raise UserError(_("Aucun bulletin validé ou payé entre le %(start)s et le %(end)s.",
                              start=start.strftime("%d/%m/%Y"), end=end.strftime("%d/%m/%Y")))
        amounts = defaultdict(lambda: [0.0, 0.0, 0.0])
        counts = defaultdict(list)
        for slip in slips:
            index = (slip.date_to.month - 1) % 3
            amounts[slip.employee_id][index] += self._payslip_amount(slip)
            counts[slip.employee_id, index].append(slip.number or slip.name or str(slip.id))
        Line = self.env["cnss.simple.declaration.line"]
        for emp, months in amounts.items():
            vals = {"hourly_rate": 0.0, "hours_1": 0.0, "hours_2": 0.0, "hours_3": 0.0,
                    "month_1": r3(months[0]), "month_2": r3(months[1]), "month_3": r3(months[2])}
            line = self.line_ids.filtered(lambda l: l.employee_id == emp)[:1]
            if line:
                line.write(vals)
            else:
                Line.create(dict(vals, declaration_id=self.id, employee_id=emp.id))
        self._refresh_matricules()
        missing = self._explain_missing_payslips(
            self.line_ids.filtered(lambda l: l.employee_id not in amounts and not l.total), start, end, states)
        doubles = [f"{emp.name} ({', '.join(refs)})" for (emp, _i), refs in counts.items() if len(refs) > 1]
        message = _("%(slips)s bulletins repris pour %(emps)s salariés.", slips=len(slips), emps=len(amounts))
        if doubles:
            message += "\n" + _("Plusieurs bulletins le même mois, additionnés : %s. Vérifiez qu'il ne s'agit pas d'un doublon.",
                                 "; ".join(doubles))
        if missing:
            message += "\n\n" + _("Restés à 0 :") + "\n" + "\n".join(missing)
        return {
            "type": "ir.actions.client", "tag": "display_notification",
            "params": {"title": _("Import de la paie"), "message": message, "sticky": bool(doubles or missing),
                       "type": "warning" if doubles or missing else "success",
                       "next": {"type": "ir.actions.client", "tag": "soft_reload"}},
        }

    def _explain_missing_payslips(self, lines, start, end, states):
        """Pour chaque salarié sans bulletin importé, dit ce que la paie contient."""
        Payslip = self.env["hr.payslip"].sudo()
        state_labels = dict(Payslip._fields["state"]._description_selection(self.env))
        reasons = []
        for line in lines:
            emp = line.employee_id
            slips = Payslip.search([("employee_id", "=", emp.id)], order="date_to desc", limit=5)
            in_quarter = slips.filtered(lambda s: s.date_to and start <= s.date_to <= end)
            if emp.sudo().cnss_excluded:
                reason = _("coché « Non déclaré à la CNSS »")
            elif in_quarter.filtered(lambda s: s.company_id != self.company_id):
                reason = _("bulletin d'une autre société (%s)", in_quarter[0].company_id.name)
            elif in_quarter:
                reason = _("bulletin(s) %s non validé(s) ni payé(s)", ", ".join(
                    f"{s.number or s.name} : {state_labels.get(s.state, s.state)}" for s in in_quarter))
            elif slips:
                reason = _("dernier bulletin daté du %s, hors trimestre", slips[0].date_to.strftime("%d/%m/%Y"))
            else:
                namesakes = Payslip.search([
                    ("employee_id.name", "=ilike", emp.name), ("employee_id", "!=", emp.id),
                    ("date_to", ">=", start), ("date_to", "<=", end)], limit=1)
                reason = _("les bulletins sont sur une autre fiche salarié du même nom (doublon de fiche)") \
                    if namesakes else _("aucun bulletin sur cette fiche salarié")
            reasons.append(f"• {emp.name} : {reason}")
        return reasons

    def _refresh_matricules(self):
        """Reprend les matricules saisis sur les fiches employé depuis la création des lignes."""
        for line in self.line_ids:
            matricule = line.employee_id._cnss_get_matricule()
            if matricule and matricule != line.cnss_number:
                line.cnss_number = matricule

    def action_load_employees(self):
        """Ajoute les salariés actifs absents de la déclaration, avec leur salaire de contrat s'il existe."""
        for rec in self:
            if rec.state != "draft":
                raise UserError(_("Remettez la déclaration en brouillon."))
            employees = self.env["hr.employee"].search([
                ("company_id", "=", rec.company_id.id), ("cnss_excluded", "=", False),
            ]) - rec.line_ids.employee_id
            # Lignes déjà présentes : appliquer le taux horaire s'il a été ajouté depuis.
            for line in rec.line_ids.filtered(lambda l: not l.hourly_rate):
                rate = line.employee_id._cnss_get_hourly_rate()
                if rate:
                    line.hourly_rate = rate
            vals = []
            for emp in employees.sorted("name"):
                rate = emp._cnss_get_hourly_rate()
                if rate:
                    vals.append({"declaration_id": rec.id, "employee_id": emp.id, "hourly_rate": rate})
                    continue
                wage = emp.sudo().contract_id.wage if "contract_id" in emp._fields else 0.0
                vals.append({"declaration_id": rec.id, "employee_id": emp.id,
                             "month_1": wage, "month_2": wage, "month_3": wage})
            self.env["cnss.simple.declaration.line"].create(vals)
            rec._refresh_matricules()
        return True

    def action_done(self):
        for rec in self:
            no_hours = rec.line_ids.filtered(lambda l: l.hourly_rate and not (l.hours_1 or l.hours_2 or l.hours_3))
            if no_hours:
                raise UserError(_("Payés à l'heure, heures non saisies pour : %s.",
                                  ", ".join(no_hours.mapped("employee_id.name"))))
            empty = rec.line_ids.filtered(lambda l: l.total <= 0)
            if empty:
                raise UserError(_("Salaire du trimestre à 0 pour : %s. Saisissez-le ou supprimez la ligne.",
                                  ", ".join(empty.mapped("employee_id.name"))))
        self.state = "done"

    def action_draft(self):
        self.state = "draft"
        self._refresh_matricules()

    def _pages(self):
        lines = self.line_ids.sorted("sequence")
        return [lines[i:i + LINES_PER_PAGE] for i in range(0, max(len(lines), 1), LINES_PER_PAGE)]


class CnssDeclarationLine(models.Model):
    _name = "cnss.simple.declaration.line"
    _description = "Salarié déclaré"
    _order = "sequence, id"

    declaration_id = fields.Many2one("cnss.simple.declaration", required=True, ondelete="cascade")
    currency_id = fields.Many2one(related="declaration_id.currency_id")
    sequence = fields.Integer("N° ordre", default=10)
    employee_id = fields.Many2one("hr.employee", "Salarié", required=True)
    cnss_number = fields.Char("N° CNSS (matricule assuré)", compute="_compute_matricule", store=True, readonly=False)
    internal_number = fields.Char("N° interne", compute="_compute_identity", store=True, readonly=False)
    cin = fields.Char("N° CIN", compute="_compute_identity", store=True, readonly=False)
    worker_type = fields.Selection([("permanent", "Permanent"), ("occasional", "Occasionnel")], "Type",
                                   compute="_compute_identity", store=True, readonly=False)
    hourly_rate = fields.Float("Taux horaire", digits=(16, 3),
                               help="Rempli pour un salarié payé à l'heure : salaire du mois = heures x taux.")
    hours_1 = fields.Float("Heures 1er mois", digits=(16, 2))
    hours_2 = fields.Float("Heures 2e mois", digits=(16, 2))
    hours_3 = fields.Float("Heures 3e mois", digits=(16, 2))
    month_1 = fields.Float("1er mois", digits=(16, 3), compute="_compute_months", store=True, readonly=False)
    month_2 = fields.Float("2e mois", digits=(16, 3), compute="_compute_months", store=True, readonly=False)
    month_3 = fields.Float("3e mois", digits=(16, 3), compute="_compute_months", store=True, readonly=False)
    total = fields.Float("Total", digits=(16, 3), compute="_compute_total", store=True)

    @api.depends(lambda self: ["employee_id", "employee_id.cnss_matricule"] + (
        ["employee_id.cnss_number"] if "cnss_number" in self.env["hr.employee"]._fields else []))
    def _compute_matricule(self):
        """Toujours le matricule de la fiche employé ; une déclaration validée reste figée."""
        for line in self:
            if line.declaration_id.state != "done":
                line.cnss_number = line.employee_id._cnss_get_matricule() if line.employee_id else False

    @api.depends("employee_id")
    def _compute_identity(self):
        for line in self:
            emp = line.employee_id.sudo()
            line.internal_number = emp.cnss_internal_number
            line.cin = emp.identification_id
            line.worker_type = emp.cnss_worker_type or "permanent"

    @api.depends("hourly_rate", "hours_1", "hours_2", "hours_3")
    def _compute_months(self):
        for line in self:
            if line.hourly_rate:
                line.month_1 = r3(line.hours_1 * line.hourly_rate)
                line.month_2 = r3(line.hours_2 * line.hourly_rate)
                line.month_3 = r3(line.hours_3 * line.hourly_rate)

    @api.depends("month_1", "month_2", "month_3")
    def _compute_total(self):
        for line in self:
            line.total = r3(line.month_1 + line.month_2 + line.month_3)

    @api.model_create_multi
    def create(self, vals_list):
        lines = super().create(vals_list)
        for decl in lines.declaration_id:
            for i, line in enumerate(decl.line_ids.sorted(lambda l: (l.sequence, l.id)), 1):
                line.sequence = i
        return lines
