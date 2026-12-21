from dateutil.relativedelta import relativedelta

from odoo import _, api, fields, models
from odoo.exceptions import UserError

from ..models.cnss_regime import round_tnd


def split_codes(text):
    return [code.strip() for code in (text or "").split(",") if code.strip()]


class CnssWageImport(models.TransientModel):
    _name = "l10n.tn.cnss.wage.import"
    _description = "Import des salaires CNSS"

    company_id = fields.Many2one("res.company", "Société", required=True, default=lambda s: s.env.company)
    declaration_id = fields.Many2one("l10n.tn.cnss.declaration", "Déclaration")
    date_from = fields.Date("Du mois de", required=True, default=lambda s: s._default_from())
    date_to = fields.Date("Au mois de", required=True, default=lambda s: s._default_from() + relativedelta(months=2))
    has_payroll = fields.Boolean(default=lambda s: s._has_payroll())
    source = fields.Selection(
        [("payslip", "Bulletins de paie validés"), ("contract", "Salaire des contrats")], "Source", required=True,
        default=lambda s: "payslip" if s._has_payroll() else "contract")

    @api.model
    def _has_payroll(self):
        return "hr.payslip" in self.env

    @api.model
    def _default_from(self):
        year, quarter = self.env["l10n.tn.cnss.declaration"]._default_period()
        return fields.Date.to_date(f"{year}-{int(quarter) * 3 - 2:02d}-01")

    def action_import(self):
        self.ensure_one()
        start = self.date_from.replace(day=1)
        end = self.date_to.replace(day=1) + relativedelta(months=1, days=-1)
        if end < start:
            raise UserError(_("La période est inversée."))
        if self.source == "payslip":
            if not self._has_payroll():
                raise UserError(_("Aucun module de paie n'est installé : importez depuis les contrats."))
            values = self._payslip_values(start, end)
        else:
            values = self._contract_values(start, end)
        if not values:
            raise UserError(_("Aucun salaire trouvé sur cette période pour des salariés soumis à la CNSS."))
        employees = self.env["hr.employee"].browse({v["employee_id"] for v in values})
        missing = employees.filtered(lambda e: not e.l10n_tn_cnss_exploitation_id)
        if missing:
            raise UserError(_("Renseignez le code d'exploitation CNSS sur la fiche de :\n%s",
                              "\n".join(missing.mapped("name"))))
        self._save(values, start, end)
        if self.declaration_id:
            self.declaration_id.action_compute()
            return {"type": "ir.actions.act_window_close"}
        return {
            "type": "ir.actions.act_window", "name": _("Salaires importés"), "res_model": "l10n.tn.cnss.wage",
            "view_mode": "list,form",
            "domain": [("company_id", "=", self.company_id.id), ("period", ">=", start), ("period", "<=", end)],
        }

    def _save(self, values, start, end):
        """Met à jour les salaires encore libres ; ne touche jamais à un salaire déclaré."""
        Wage = self.env["l10n.tn.cnss.wage"]
        existing = Wage.search([
            ("company_id", "=", self.company_id.id), ("period", ">=", start), ("period", "<=", end)])
        by_key = {}
        for wage in existing:
            if wage.source == "manual":
                continue
            by_key[(wage.source, wage.payslip_ref or wage.contract_id.id, wage.period)] = wage
        # Changer de source remplace l'autre source, sinon le mois serait compté deux fois.
        months = {(v["employee_id"], v["period"]) for v in values}
        other = existing.filtered(
            lambda w: w.source not in ("manual", self.source) and (w.employee_id.id, w.period) in months)
        locked = other.filtered(lambda w: w.declaration_id.state in ("confirmed", "filed", "paid"))
        locked_months = {(w.employee_id.id, w.period) for w in locked}
        (other - locked).unlink()
        # Bulletins annulés ou contrats supprimés depuis le dernier import.
        keys = {(v["source"], v.get("payslip_ref") or v.get("contract_id"), v["period"]) for v in values}
        self.env["l10n.tn.cnss.wage"].union(*[
            wage for key, wage in by_key.items() if key[0] == self.source and key not in keys
        ]).filtered(lambda w: w.declaration_id.state not in ("confirmed", "filed", "paid")).unlink()
        create = []
        for vals in values:
            if (vals["employee_id"], vals["period"]) in locked_months:
                continue
            key = (vals["source"], vals.get("payslip_ref") or vals.get("contract_id"), vals["period"])
            wage = by_key.get(key)
            if not wage:
                create.append(dict(vals, company_id=self.company_id.id))
            elif wage.declaration_id.state not in ("confirmed", "filed", "paid"):
                exploitation = self.env["hr.employee"].browse(vals["employee_id"]).l10n_tn_cnss_exploitation_id
                changes = {"gross": vals["gross"], "excluded": vals["excluded"], "note": vals["note"]}
                if wage.exploitation_id != exploitation:
                    changes["exploitation_id"] = exploitation.id
                wage.write(changes)
        Wage.create(create)

    def _contract_values(self, start, end):
        contracts = self.env["hr.contract"].sudo().search([
            ("company_id", "=", self.company_id.id), ("state", "in", ("open", "close")),
            ("employee_id", "!=", False), ("employee_id.l10n_tn_cnss_excluded", "=", False),
            ("date_start", "<=", end), "|", ("date_end", "=", False), ("date_end", ">=", start),
        ])
        values = []
        month = start
        while month <= end:
            month_end = month + relativedelta(months=1, days=-1)
            for contract in contracts:
                first = max(contract.date_start, month)
                last = min(d for d in (contract.date_end, contract.employee_id.departure_date, month_end) if d)
                days = (last - first).days + 1
                if days <= 0:
                    continue
                ratio = days / month_end.day
                values.append({
                    "source": "contract", "contract_id": contract.id, "employee_id": contract.employee_id.id,
                    "period": month, "gross": round_tnd(contract.wage * ratio),
                    "excluded": round_tnd(contract.l10n_tn_cnss_excluded_amount * ratio),
                    "note": _("Prorata %(days)s/%(total)s jours", days=days, total=month_end.day) if ratio < 1 else False,
                })
            month += relativedelta(months=1)
        return values

    def _payslip_values(self, start, end):
        base_codes = split_codes(self.company_id.l10n_tn_cnss_payslip_base_codes)
        excluded_codes = split_codes(self.company_id.l10n_tn_cnss_payslip_excluded_codes)
        slips = self.env["hr.payslip"].sudo().search([
            ("company_id", "=", self.company_id.id), ("state", "in", ("done", "paid")),
            ("employee_id.l10n_tn_cnss_excluded", "=", False),
            ("date_to", ">=", start), ("date_to", "<=", end),
        ])
        values = []
        for slip in slips:
            gross = sum(slip.line_ids.filtered(lambda l: l.code in base_codes).mapped("total"))
            excluded = sum(slip.line_ids.filtered(lambda l: l.code in excluded_codes).mapped("total"))
            if slip.credit_note:  # avoir : signe variable selon l'édition d'Odoo
                gross, excluded = -abs(gross), -abs(excluded)
            if gross:
                values.append({
                    "source": "payslip", "payslip_ref": slip.id, "employee_id": slip.employee_id.id,
                    "period": slip.date_to.replace(day=1), "gross": round_tnd(gross),
                    "excluded": round_tnd(excluded), "note": slip.number or slip.name,
                })
        return values
