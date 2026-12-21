import base64
import unicodedata
from collections import defaultdict
from datetime import date

from dateutil.relativedelta import relativedelta

from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError

from .cnss_regime import CATEGORIES, round_tnd

LINES_PER_PAGE = 12
RECORD_LENGTH = 122
LOCKED = ("confirmed", "filed", "paid")


def late_months(due, day):
    """Mois de retard, toute fraction de mois comptant pour un mois."""
    if not due or not day or day <= due:
        return 0
    months = (day.year - due.year) * 12 + day.month - due.month
    return months + 1 if due + relativedelta(months=months) < day else months


def ascii_upper(text):
    """Majuscules sans accent ; tout autre caractère devient un espace."""
    text = unicodedata.normalize("NFKD", text or "")
    text = "".join(c for c in text if not unicodedata.combining(c)).upper()
    return " ".join("".join(c if c.isascii() and (c.isalnum() or c in "-'.") else " " for c in text).split())


class CnssDeclaration(models.Model):
    _name = "l10n.tn.cnss.declaration"
    _description = "Déclaration trimestrielle CNSS"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _order = "year desc, quarter desc, id desc"
    _check_company_auto = True

    name = fields.Char("Référence", compute="_compute_name", store=True)
    company_id = fields.Many2one("res.company", "Société", required=True, default=lambda s: s.env.company)
    currency_id = fields.Many2one(related="company_id.currency_id")
    exploitation_id = fields.Many2one(
        "l10n.tn.cnss.exploitation", "Code d'exploitation", required=True, check_company=True, tracking=True,
        default=lambda s: s.env["l10n.tn.cnss.exploitation"].search([("company_id", "=", s.env.company.id)], limit=1))
    year = fields.Integer("Année", required=True, tracking=True, default=lambda s: s._default_period()[0])
    quarter = fields.Selection(
        [("1", "1er trimestre"), ("2", "2e trimestre"), ("3", "3e trimestre"), ("4", "4e trimestre")],
        "Trimestre", required=True, tracking=True, default=lambda s: s._default_period()[1])
    kind = fields.Selection(
        [("normal", "Principale"), ("complementary", "Complémentaire")], "Type", required=True, default="normal",
        tracking=True, help="Une déclaration complémentaire reprend les salaires ajoutés après la déclaration principale.")
    date_from = fields.Date("Début", compute="_compute_dates", store=True)
    date_to = fields.Date("Fin", compute="_compute_dates", store=True)
    date_due = fields.Date(
        "Échéance", compute="_compute_date_due", store=True, readonly=False, tracking=True,
        help="Le 15 du mois qui suit le trimestre. Modifiez-la si la CNSS annonce une prolongation.")
    state = fields.Selection([
        ("draft", "Brouillon"), ("confirmed", "Confirmée"), ("filed", "Déposée"),
        ("paid", "Payée"), ("cancel", "Annulée"),
    ], "État", default="draft", required=True, tracking=True, copy=False)

    wage_ids = fields.One2many("l10n.tn.cnss.wage", "declaration_id", "Salaires mensuels")
    line_ids = fields.One2many("l10n.tn.cnss.declaration.line", "declaration_id", "Salariés", copy=False)
    contribution_ids = fields.One2many("l10n.tn.cnss.contribution", "declaration_id", "Cotisations", copy=False)
    employee_count = fields.Integer("Nb salariés", compute="_compute_totals", store=True)
    page_count = fields.Integer("Nb pages", compute="_compute_totals", store=True)
    base_total = fields.Monetary("Total des salaires", compute="_compute_totals", store=True)
    employee_total = fields.Monetary("Part salariale", compute="_compute_totals", store=True)
    employer_total = fields.Monetary("Part patronale", compute="_compute_totals", store=True,
                                     help="Accidents du travail compris, prise en charge de l'État déduite.")
    relief_total = fields.Monetary("Prise en charge par l'État", compute="_compute_totals", store=True)
    amount_total = fields.Monetary("Cotisations à payer", compute="_compute_totals", store=True)
    rounding_gap = fields.Monetary(
        "Écart d'arrondi salarial", compute="_compute_totals", store=True,
        help="Part salariale calculée sur le total des salaires moins la somme des retenues individuelles.")
    warnings = fields.Text("Points à vérifier", compute="_compute_warnings")

    date_filed = fields.Date("Déposée le", tracking=True, copy=False)
    filing_ref = fields.Char("N° de dépôt", tracking=True, copy=False)
    date_paid = fields.Date("Payée le", tracking=True, copy=False, readonly=True)
    payment_ref = fields.Char("Référence de paiement", copy=False, readonly=True)
    penalty_amount = fields.Monetary("Pénalités de retard", copy=False, readonly=True, tracking=True)
    ds_file = fields.Binary("Fichier DS", copy=False, readonly=True, attachment=True)
    ds_filename = fields.Char(copy=False)
    move_id = fields.Many2one("account.move", "Écriture des cotisations", copy=False, readonly=True)
    payment_move_id = fields.Many2one("account.move", "Écriture de paiement", copy=False, readonly=True)

    # --- Champs calculés -------------------------------------------------
    @api.model
    def _default_period(self):
        previous = fields.Date.context_today(self) - relativedelta(months=3)
        return previous.year, str((previous.month - 1) // 3 + 1)

    @api.depends("year", "quarter", "kind", "exploitation_id.code")
    def _compute_name(self):
        for rec in self:
            suffix = " C" if rec.kind == "complementary" else ""
            rec.name = f"CNSS {rec.year}-T{rec.quarter or '?'} [{rec.exploitation_id.code or ''}]{suffix}"

    @api.depends("year", "quarter")
    def _compute_dates(self):
        for rec in self:
            if rec.quarter and 1900 < rec.year < 9999:
                rec.date_from = date(rec.year, int(rec.quarter) * 3 - 2, 1)
                rec.date_to = rec.date_from + relativedelta(months=3, days=-1)
            else:
                rec.date_from = rec.date_to = False

    @api.depends("date_to")
    def _compute_date_due(self):
        for rec in self:
            rec.date_due = rec.date_to and rec.date_to + relativedelta(days=15)

    @api.depends("line_ids.total", "line_ids.employee_amount", "contribution_ids.employee_amount",
                 "contribution_ids.employer_amount", "contribution_ids.relief_amount")
    def _compute_totals(self):
        for rec in self:
            lines, contributions = rec.line_ids, rec.contribution_ids
            rec.employee_count = len(lines)
            rec.page_count = -(-len(lines) // LINES_PER_PAGE)
            rec.base_total = sum(lines.mapped("total"))
            rec.employee_total = sum(contributions.mapped("employee_amount"))
            rec.employer_total = sum(contributions.mapped("employer_amount"))
            rec.relief_total = sum(contributions.mapped("relief_amount"))
            rec.amount_total = rec.employee_total + rec.employer_total
            rec.rounding_gap = rec.employee_total - sum(lines.mapped("employee_amount"))

    @api.depends("state", "date_from", "company_id", "line_ids.employee_id.identification_id",
                 "line_ids.employee_id.l10n_tn_cnss_number", "wage_ids.base")
    def _compute_warnings(self):
        for rec in self:
            rec.warnings = "\n".join(rec._get_blocking_issues() + rec._get_soft_issues()) \
                if rec.state == "draft" and rec.line_ids else False

    # --- Contraintes -----------------------------------------------------
    @api.constrains("year")
    def _check_year(self):
        for rec in self:
            if not 2000 <= rec.year <= 2100:
                raise ValidationError(_("Année invalide."))

    @api.constrains("year", "quarter", "kind", "exploitation_id", "state")
    def _check_unique(self):
        for rec in self.filtered(lambda r: r.kind == "normal" and r.state != "cancel"):
            if self.search_count([
                ("id", "!=", rec.id), ("kind", "=", "normal"), ("state", "!=", "cancel"),
                ("exploitation_id", "=", rec.exploitation_id.id),
                ("year", "=", rec.year), ("quarter", "=", rec.quarter),
            ], limit=1):
                raise ValidationError(_(
                    "Une déclaration principale existe déjà pour ce trimestre et ce code d'exploitation. "
                    "Créez une déclaration complémentaire."))

    def write(self, vals):
        if {"year", "quarter", "kind", "exploitation_id", "company_id"} & set(vals):
            if any(rec.state != "draft" for rec in self):
                raise UserError(_("Remettez la déclaration en brouillon avant de changer sa période ou son type."))
            res = super().write(vals)
            self._clear_computation()
            return res
        return super().write(vals)

    @api.ondelete(at_uninstall=False)
    def _unlink_only_draft(self):
        if any(rec.state not in ("draft", "cancel") for rec in self):
            raise UserError(_("Seule une déclaration en brouillon ou annulée peut être supprimée."))

    # --- Calcul ----------------------------------------------------------
    def _clear_computation(self):
        self.line_ids.unlink()
        self.contribution_ids.unlink()
        self.wage_ids.write({"declaration_id": False})
        self.write({"ds_file": False, "ds_filename": False})

    def _check_state(self, *states):
        for rec in self:
            if rec.state not in states:
                raise UserError(_("Action impossible : %s n'est pas dans le bon état.", rec.name))

    def action_compute(self):
        """Rattache les salaires du trimestre non encore déclarés, puis calcule lignes et cotisations."""
        self._check_state("draft")
        Wage = self.env["l10n.tn.cnss.wage"]
        for rec in self:
            rec._clear_computation()
            wages = Wage.search([
                ("company_id", "=", rec.company_id.id), ("exploitation_id", "=", rec.exploitation_id.id),
                ("period", ">=", rec.date_from), ("period", "<=", rec.date_to), ("declaration_id", "=", False),
            ])
            if not wages:
                raise UserError(_("Aucun salaire à déclarer pour ce trimestre. Importez d'abord les salaires."))
            wages.write({"declaration_id": rec.id})

            months = defaultdict(lambda: [0.0, 0.0, 0.0])
            for wage in wages:
                months[wage.employee_id][(wage.period.month - 1) % 3] += wage.base

            lines, groups = [], defaultdict(float)
            for index, emp in enumerate(sorted(months, key=lambda e: (ascii_upper(e.name), e.id))):
                employee_amount = employer_amount = 0.0
                for offset, base in enumerate(months[emp]):
                    if not base:
                        continue
                    month = rec.date_from + relativedelta(months=offset)
                    month_end = month + relativedelta(months=1, days=-1)
                    previous = sum(Wage.search([
                        ("employee_id", "=", emp.id), ("period", "=", month),
                        ("declaration_id", "!=", rec.id), ("declaration_id.state", "in", LOCKED),
                    ]).mapped("base"))
                    for c in emp._l10n_tn_cnss_contributions(base, month_end, rec.exploitation_id, previous):
                        employee_amount += c["employee_amount"]
                        employer_amount += c["employer_amount"]
                        groups[(c["category"], c["name"], c["employer_rate"], c["employee_rate"], c["relief_pct"])] += c["base"]
                lines.append({
                    "declaration_id": rec.id, "employee_id": emp.id,
                    "page": index // LINES_PER_PAGE + 1, "line": index % LINES_PER_PAGE + 1,
                    "month_1": months[emp][0], "month_2": months[emp][1], "month_3": months[emp][2],
                    "employee_amount": round_tnd(employee_amount), "employer_amount": round_tnd(employer_amount),
                })
            self.env["l10n.tn.cnss.declaration.line"].create(lines)
            self.env["l10n.tn.cnss.contribution"].create([{
                "declaration_id": rec.id, "category": category,
                "name": _("%s (aide à l'emploi)", name) if relief else name, "base": round_tnd(base),
                "employer_rate": employer_rate, "employee_rate": employee_rate, "relief_pct": relief,
            } for (category, name, employer_rate, employee_rate, relief), base in sorted(
                groups.items(), key=lambda g: ([c[0] for c in CATEGORIES].index(g[0][0]), g[0][1:]))])
        return True

    def _is_outdated(self):
        """Vrai si les salaires rattachés ne correspondent plus aux lignes calculées."""
        self.ensure_one()
        gaps = defaultdict(float)
        for wage in self.wage_ids:
            gaps[wage.employee_id.id, (wage.period.month - 1) % 3] += wage.base
        for line in self.line_ids:
            for offset, base in enumerate((line.month_1, line.month_2, line.month_3)):
                gaps[line.employee_id.id, offset] -= base
        return any(abs(gap) >= 0.0005 for gap in gaps.values())

    # --- Contrôles -------------------------------------------------------
    def _get_blocking_issues(self):
        self.ensure_one()
        issues = []
        if not self.company_id.l10n_tn_cnss_number:
            issues.append(_("• N° employeur CNSS absent des paramètres de la société."))
        if self.company_id.currency_id.name != "TND":
            issues.append(_("• La devise de la société doit être le dinar tunisien (TND)."))
        for line in self.line_ids:
            if not line.employee_id.l10n_tn_cnss_number:
                issues.append(_("• %s : n° d'assuré social manquant.", line.employee_id.name))
            if line.total <= 0:
                issues.append(_("• %s : le salaire du trimestre doit être positif.", line.employee_id.name))
            if line.total >= 10 ** 7:
                issues.append(_("• %s : salaire trop élevé pour le fichier DS.", line.employee_id.name))
        return issues

    def _get_soft_issues(self):
        self.ensure_one()
        issues = []
        for line in self.line_ids:
            cin = line.employee_id.identification_id or ""
            if not (cin.isascii() and cin.isdigit() and len(cin) == 8):
                issues.append(_("• %s : n° CIN absent ou différent de 8 chiffres ; des zéros figureront dans le fichier.",
                                line.employee_id.name))
        if self.kind == "normal" and self.date_from:
            contracts = self.env["hr.contract"].sudo().search([
                ("company_id", "=", self.company_id.id), ("state", "in", ("open", "close")),
                ("date_start", "<=", self.date_to), "|", ("date_end", "=", False), ("date_end", ">=", self.date_from),
                ("employee_id.l10n_tn_cnss_excluded", "=", False),
            ])
            missing = contracts.employee_id.filtered(
                lambda e: e.l10n_tn_cnss_exploitation_id in (self.exploitation_id, self.env["l10n.tn.cnss.exploitation"])
            ) - self.line_ids.employee_id
            issues += [_("• %s : contrat actif sur le trimestre mais aucun salaire déclaré.", e.name) for e in missing]
        return issues

    # --- Flux ------------------------------------------------------------
    def action_confirm(self):
        self._check_state("draft")
        for rec in self:
            if not rec.line_ids:
                raise UserError(_("Calculez la déclaration avant de la confirmer."))
            if rec._is_outdated():
                raise UserError(_("Des salaires ont changé depuis le calcul. Recalculez la déclaration."))
            issues = rec._get_blocking_issues()
            if issues:
                raise UserError(_("Corrigez ces points avant de confirmer :\n%s", "\n".join(issues)))
            rec._freeze_identity()
            rec.state = "confirmed"
            rec._generate_ds_file()
            rec._create_contribution_move()
        return True

    def _freeze_identity(self):
        """Fige l'identité déclarée : une correction ultérieure de la fiche ne change pas la déclaration."""
        for line in self.line_ids:
            emp = line.employee_id
            cin = emp.identification_id or ""
            line.write({
                "cnss_number": emp.l10n_tn_cnss_number, "identity": ascii_upper(emp.name)[:60],
                "cin": cin if cin.isascii() and cin.isdigit() and len(cin) == 8 else "",
            })

    def action_file(self):
        self._check_state("confirmed")
        for rec in self:
            rec.write({"state": "filed", "date_filed": rec.date_filed or fields.Date.context_today(rec)})
            rec.activity_ids.action_done()
        return True

    def action_open_payment(self):
        self.ensure_one()
        self._check_state("filed")
        return {
            "type": "ir.actions.act_window", "name": _("Payer la CNSS"), "res_model": "l10n.tn.cnss.payment",
            "view_mode": "form", "target": "new", "context": {"default_declaration_id": self.id},
        }

    def action_undo_payment(self):
        self._check_state("paid")
        for rec in self:
            rec._cancel_move("payment_move_id")
            rec.write({"state": "filed", "date_paid": False, "payment_ref": False, "penalty_amount": 0.0})
        return True

    def action_draft(self):
        self._check_state("confirmed", "filed", "cancel")
        for rec in self:
            rec._cancel_move("move_id")
            rec.write({"state": "draft", "date_filed": False, "filing_ref": False,
                       "ds_file": False, "ds_filename": False})
        return True

    def action_cancel(self):
        self._check_state("draft", "confirmed")
        for rec in self:
            rec._cancel_move("move_id")
            rec._clear_computation()
            rec.state = "cancel"
        return True

    def _penalty(self, payment_date):
        """Pénalités sur les cotisations dues : retard de paiement, plus défaut de déclaration."""
        self.ensure_one()
        company = self.company_id
        rate = late_months(self.date_due, payment_date) * company.l10n_tn_cnss_late_payment_rate
        rate += late_months(self.date_due, self.date_filed) * company.l10n_tn_cnss_late_filing_rate
        return round_tnd(self.amount_total * rate / 100)

    # --- Fichier DS ------------------------------------------------------
    def _ds_records(self):
        """Enregistrements de 122 caractères, tracé CNSS « nouvelle version 2012 »."""
        self.ensure_one()
        records = []
        for line in self.line_ids.sorted(lambda l: (l.page, l.line)):
            record = "".join([
                self.company_id.l10n_tn_cnss_number,          # 10  n° employeur + clé
                self.exploitation_id.code,                    #  4  code d'exploitation
                self.quarter, f"{self.year:04d}",             #  5  période
                f"{line.page:03d}", f"{line.line:02d}",       #  5  page, ligne
                line.cnss_number,                             # 10  n° assuré social + clé
                line.identity.ljust(60),                      # 60  identité
                (line.cin or "").zfill(8),                    #  8  CIN
                f"{round(line.total * 1000):010d}",           # 10  salaire en millimes
                "0" * 10,                                     # 10  zone vierge
            ])
            if len(record) != RECORD_LENGTH:
                raise UserError(_("Ligne de fichier invalide pour %s.", line.employee_id.name))
            records.append(record)
        return records

    def _generate_ds_file(self):
        self.ensure_one()
        content = "".join(record + "\r\n" for record in self._ds_records())
        self.write({
            "ds_filename": f"DS{self.company_id.l10n_tn_cnss_number}{self.exploitation_id.code}.{self.quarter}{self.year}",
            "ds_file": base64.b64encode(content.encode("ascii")),
        })

    def action_download_ds(self):
        self.ensure_one()
        if not self.ds_file:
            raise UserError(_("Confirmez d'abord la déclaration."))
        return {
            "type": "ir.actions.act_url", "target": "download",
            "url": f"/l10n_tn_cnss/ds/{self.id}",
        }

    # --- Comptabilité ----------------------------------------------------
    def _create_contribution_move(self):
        self.ensure_one()
        rec = self.sudo()
        company, mode = rec.company_id, rec.company_id.l10n_tn_cnss_entry_mode
        if mode == "none":
            return
        amounts = [("l10n_tn_cnss_expense_account_id", rec.employer_total, _("Part patronale"))]
        if mode == "both":
            amounts.append(("l10n_tn_cnss_staff_account_id", rec.employee_total, _("Part salariale")))
        amounts = [a for a in amounts if not rec.currency_id.is_zero(a[1])]
        if not amounts:
            return
        lines = [(company._l10n_tn_cnss_get_account(field).id, amount, f"{rec.name} - {label}")
                 for field, amount, label in amounts]
        lines.append((company._l10n_tn_cnss_get_account("l10n_tn_cnss_account_id").id,
                      -sum(a[1] for a in amounts), rec.name))
        rec.move_id = rec._create_move(company._l10n_tn_cnss_get_journal(), rec.date_to, lines)

    def _create_move(self, journal, move_date, lines, ref=None):
        self.ensure_one()
        move = self.env["account.move"].sudo().with_company(self.company_id).create({
            "move_type": "entry", "journal_id": journal.id, "date": move_date, "ref": ref or self.name,
            "line_ids": [fields.Command.create({
                "account_id": account_id, "name": label,
                "debit": max(amount, 0.0), "credit": max(-amount, 0.0),
            }) for account_id, amount, label in lines],
        })
        move.action_post()
        return move

    def _cancel_move(self, field_name):
        move = self.sudo()[field_name]
        if move:
            if move.state == "posted":
                move.line_ids.remove_move_reconcile()
                move.button_draft()
            if move.state == "draft":
                move.button_cancel()
            self.sudo()[field_name] = False

    def action_open_moves(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window", "name": _("Écritures CNSS"), "res_model": "account.move",
            "views": [(self.env.ref("account.view_move_tree").id, "list"), (False, "form")],
            "domain": [("id", "in", (self.move_id | self.payment_move_id).ids)],
        }

    # --- Rappels ---------------------------------------------------------
    @api.model
    def _cron_prepare_declarations(self):
        """Crée le brouillon du trimestre écoulé et l'activité correspondante."""
        year, quarter = self._default_period()
        for exploitation in self.env["l10n.tn.cnss.exploitation"].search(
                [("company_id.l10n_tn_cnss_user_id", "!=", False)]):
            if self.search_count([("exploitation_id", "=", exploitation.id), ("year", "=", year),
                                  ("quarter", "=", quarter), ("kind", "=", "normal")], limit=1):
                continue
            has_staff = self.env["hr.employee"].search_count(
                [("l10n_tn_cnss_exploitation_id", "=", exploitation.id)], limit=1)
            if not has_staff:
                continue
            declaration = self.create({
                "company_id": exploitation.company_id.id, "exploitation_id": exploitation.id,
                "year": year, "quarter": quarter,
            })
            declaration.activity_schedule(
                "mail.mail_activity_data_todo", date_deadline=declaration.date_due,
                summary=_("Déclarer et payer la CNSS"), user_id=exploitation.company_id.l10n_tn_cnss_user_id.id)

    # --- Impression ------------------------------------------------------
    def _report_pages(self):
        """Pages de 12 lignes avec les totaux de l'état nominatif."""
        self.ensure_one()
        lines = self.line_ids.sorted(lambda l: (l.page, l.line))
        return [lines[i:i + LINES_PER_PAGE] for i in range(0, len(lines), LINES_PER_PAGE)]


class CnssDeclarationLine(models.Model):
    _name = "l10n.tn.cnss.declaration.line"
    _description = "Salarié déclaré à la CNSS"
    _order = "declaration_id, page, line"
    _rec_name = "employee_id"

    declaration_id = fields.Many2one("l10n.tn.cnss.declaration", required=True, ondelete="cascade", index=True)
    company_id = fields.Many2one(related="declaration_id.company_id", store=True)
    currency_id = fields.Many2one(related="company_id.currency_id")
    state = fields.Selection(related="declaration_id.state", store=True, string="État")
    year = fields.Integer(related="declaration_id.year", store=True, string="Année", aggregator=None)
    quarter = fields.Selection(related="declaration_id.quarter", store=True, string="Trimestre")
    date_from = fields.Date(related="declaration_id.date_from", store=True, string="Début du trimestre")
    page = fields.Integer("Page", aggregator=None)
    line = fields.Integer("Ligne", aggregator=None)
    employee_id = fields.Many2one("hr.employee", "Salarié", required=True, index=True)
    department_id = fields.Many2one(related="employee_id.department_id", store=True)
    cnss_number = fields.Char("N° assuré déclaré", size=10)
    identity = fields.Char("Identité déclarée", size=60)
    cin = fields.Char("CIN déclarée", size=8)
    month_1 = fields.Monetary("Mois 1")
    month_2 = fields.Monetary("Mois 2")
    month_3 = fields.Monetary("Mois 3")
    total = fields.Monetary("Total trimestre", compute="_compute_total", store=True)
    employee_amount = fields.Monetary("Part salariale")
    employer_amount = fields.Monetary("Part patronale")

    @api.depends("month_1", "month_2", "month_3")
    def _compute_total(self):
        for line in self:
            line.total = round_tnd(line.month_1 + line.month_2 + line.month_3)


class CnssContribution(models.Model):
    _name = "l10n.tn.cnss.contribution"
    _description = "Cotisation CNSS du trimestre"
    _order = "declaration_id, id"

    declaration_id = fields.Many2one("l10n.tn.cnss.declaration", required=True, ondelete="cascade", index=True)
    currency_id = fields.Many2one(related="declaration_id.currency_id")
    category = fields.Selection(CATEGORIES, "Nature", required=True)
    name = fields.Char("Cotisation", required=True)
    base = fields.Monetary("Assiette")
    employer_rate = fields.Float("Employeur (%)", digits=(16, 3), aggregator=None)
    employee_rate = fields.Float("Salarié (%)", digits=(16, 3), aggregator=None)
    relief_pct = fields.Float("Prise en charge (%)", digits=(16, 2), aggregator=None)
    relief_amount = fields.Monetary("Pris en charge par l'État", compute="_compute_amounts", store=True)
    employer_amount = fields.Monetary("Part patronale", compute="_compute_amounts", store=True)
    employee_amount = fields.Monetary("Part salariale", compute="_compute_amounts", store=True)
    total = fields.Monetary("Total", compute="_compute_amounts", store=True)

    @api.depends("base", "employer_rate", "employee_rate", "relief_pct")
    def _compute_amounts(self):
        for rec in self:
            employer = round_tnd(rec.base * rec.employer_rate / 100)
            rec.relief_amount = round_tnd(employer * rec.relief_pct / 100)
            rec.employer_amount = round_tnd(employer - rec.relief_amount)
            rec.employee_amount = round_tnd(rec.base * rec.employee_rate / 100)
            rec.total = rec.employer_amount + rec.employee_amount
