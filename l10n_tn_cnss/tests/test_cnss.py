import base64
from datetime import date

from odoo.exceptions import UserError, ValidationError
from odoo.tests import Form, TransactionCase, new_test_user, tagged

from odoo.addons.l10n_tn_cnss.models.cnss_declaration import ascii_upper, late_months


@tagged("post_install", "-at_install")
class TestCnss(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env.ref("base.TND").active = True
        cls.company = cls.env["res.company"].create({
            "name": "Test TN", "country_id": cls.env.ref("base.tn").id, "currency_id": cls.env.ref("base.TND").id,
            "l10n_tn_cnss_number": "0011223344",
        })
        cls.env.user.company_ids |= cls.company
        cls.env = cls.env(context=dict(cls.env.context, allowed_company_ids=cls.company.ids))
        cls.env["account.chart.template"].try_loading("tn", cls.company, install_demo=False)
        cls.regime = cls.env.ref("l10n_tn_cnss.regime_rsna")
        cls.expl = cls.env["l10n.tn.cnss.exploitation"].create({
            "name": "Siège", "code": "0000", "company_id": cls.company.id, "regime_id": cls.regime.id, "accident_rate": 0.4})
        cls.emp = cls._employee("Élodie Ben Amor", "0000000101", 1000)

    @classmethod
    def _employee(cls, name, number, wage, start="2024-01-01", end=False, **vals):
        emp = cls.env["hr.employee"].create({
            "name": name, "company_id": cls.company.id, "identification_id": "01234567",
            "l10n_tn_cnss_number": number, "l10n_tn_cnss_exploitation_id": cls.expl.id, **vals})
        cls.env["hr.contract"].create({
            "name": name, "employee_id": emp.id, "company_id": cls.company.id, "wage": wage,
            "date_start": start, "date_end": end, "state": "close" if end else "open"})
        return emp

    def _import(self, start="2026-07-01", end="2026-09-01", **vals):
        return self.env["l10n.tn.cnss.wage.import"].create({
            "company_id": self.company.id, "date_from": start, "date_to": end, "source": "contract", **vals}).action_import()

    def _declaration(self, year=2026, quarter="3", **vals):
        return self.env["l10n.tn.cnss.declaration"].create({
            "company_id": self.company.id, "exploitation_id": self.expl.id, "year": year, "quarter": quarter, **vals})

    def test_rates(self):
        self.assertEqual(self.emp.l10n_tn_cnss_get_amounts(1500, "2026-07-31"), {"employee": 145.2, "employer": 262.05})
        # Avant 2025 : pas de fonds perte d'emploi
        self.assertEqual(self.emp.l10n_tn_cnss_get_amounts(1000, "2024-12-31"), {"employee": 91.8, "employer": 169.7})

    def test_complementary_threshold(self):
        self.emp.l10n_tn_cnss_complementary = True
        lines = self.emp._l10n_tn_cnss_contributions(5200, date(2026, 7, 31))
        cavis = [l for l in lines if l["category"] == "complementary"][0]
        self.assertAlmostEqual(cavis["base"], 5200 - 6 * 554.736, 3)
        # Un complément du même mois est entièrement au-dessus du seuil
        lines = self.emp._l10n_tn_cnss_contributions(100, date(2026, 7, 31), previous_base=5200)
        self.assertEqual([l["base"] for l in lines if l["category"] == "complementary"], [100])
        lines = self.emp._l10n_tn_cnss_contributions(3000, date(2026, 7, 31))
        self.assertFalse([l for l in lines if l["category"] == "complementary"])

    def test_relief(self):
        self.emp.write({"l10n_tn_cnss_relief_pct": 100, "l10n_tn_cnss_relief_from": "2026-01-01", "l10n_tn_cnss_relief_to": "2026-07-31"})
        self.assertEqual(self.emp.l10n_tn_cnss_get_amounts(1000, "2026-07-31"), {"employee": 96.8, "employer": 9.0})
        self.assertEqual(self.emp.l10n_tn_cnss_get_amounts(1000, "2026-08-31")["employer"], 174.7)

    def test_prorata_and_reimport(self):
        emp = self._employee("Zied", "0000000202", 3100, start="2026-07-17", end="2026-08-10")
        self._import()
        wages = self.env["l10n.tn.cnss.wage"].search([("employee_id", "=", emp.id)], order="period")
        self.assertEqual(wages.mapped("base"), [1500, 1000])
        self._import()
        self.assertEqual(self.env["l10n.tn.cnss.wage"].search_count([("company_id", "=", self.company.id)]), 5)

    def test_full_flow(self):
        self._employee("Zied", "0000000202", 1234.567)
        dec = self._declaration()
        self.assertEqual(dec.date_due, date(2026, 10, 15))
        self._import(declaration_id=dec.id)
        self.assertEqual(dec.base_total, 6703.701)
        # 6703,701 x 9,18 % = 615,400 ; x 0,5 % = 33,519 ; x 16,57 % = 1110,803 ; x 0,4 % = 26,815
        self.assertAlmostEqual(dec.employee_total, 648.919, 3)
        self.assertAlmostEqual(dec.employer_total, 1171.137, 3)
        dec.action_confirm()
        self.assertEqual(dec.ds_filename, "DS00112233440000.32026")
        rows = base64.b64decode(dec.ds_file).decode("ascii").split("\r\n")
        self.assertEqual(len(rows), 3)
        self.assertEqual(rows[0], "0011223344" "0000" "3" "2026" "001" "01" "0000000101"
                         + "ELODIE BEN AMOR".ljust(60) + "01234567" "0003000000" "0000000000")
        self.assertEqual({len(r) for r in rows[:-1]}, {122})
        balances = {l.account_id.code[:3]: round(l.balance, 3) for l in dec.move_id.line_ids}
        self.assertEqual(balances, {"647": 1171.137, "425": 648.919, "453": -1820.056})
        with self.assertRaises(UserError):
            dec.wage_ids[0].gross = 5
        dec.date_filed = "2026-10-10"
        dec.action_file()
        wiz = Form(self.env["l10n.tn.cnss.payment"].with_context(default_declaration_id=dec.id))
        wiz.date = "2026-10-15"
        self.assertEqual(wiz.penalty_amount, 0)
        wiz.date = "2026-11-16"  # 2e mois entamé
        self.assertAlmostEqual(wiz.penalty_amount, 36.401, 3)
        wiz.save().action_pay()
        self.assertEqual(dec.state, "paid")
        cnss = (dec.move_id | dec.payment_move_id).line_ids.filtered(lambda l: l.account_id.code.startswith("453"))
        self.assertAlmostEqual(sum(cnss.mapped("balance")), 0)
        dec.action_undo_payment()
        dec.action_draft()
        self.assertFalse(dec.move_id)
        dec.action_cancel()
        self.assertFalse(dec.wage_ids)

    def test_complementary_declaration(self):
        self._import()
        dec = self._declaration()
        dec.action_compute()
        dec.action_confirm()
        with self.assertRaises(ValidationError):
            self._declaration()
        self.env["l10n.tn.cnss.wage"].create({
            "employee_id": self.emp.id, "company_id": self.company.id, "period": "2026-08-20", "gross": 250})
        self._import()  # ne doit pas recréer les salaires déclarés
        comp = self._declaration(kind="complementary")
        comp.action_compute()
        self.assertEqual((comp.base_total, comp.line_ids.month_2), (250, 250))

    def test_pages(self):
        for i in range(24):
            self._employee(f"Salarié {i:02d}", f"{5000 + i:010d}", 1000)
        dec = self._declaration()
        self._import(declaration_id=dec.id)
        self.assertEqual(dec.page_count, 3)
        self.assertEqual(sorted(dec.line_ids.mapped(lambda l: (l.page, l.line)))[-1], (3, 1))
        html = self.env["ir.actions.report"]._render_qweb_html("l10n_tn_cnss.report_cnss_declaration", dec.ids)[0]
        self.assertIn(b"PROJET", html)

    def test_blocking_controls(self):
        self.emp.l10n_tn_cnss_number = False
        dec = self._declaration()
        self._import(declaration_id=dec.id)
        self.assertIn("assuré social manquant", dec.warnings)
        with self.assertRaises(UserError):
            dec.action_confirm()
        self.emp.l10n_tn_cnss_number = "0000000101"
        dec.wage_ids[0].gross += 1
        with self.assertRaises(UserError):  # salaire modifié depuis le calcul
            dec.action_confirm()
        dec.action_compute()
        dec.action_confirm()
        for bad in ("123", "12345678AB"):
            with self.assertRaises(ValidationError):
                self.emp.l10n_tn_cnss_number = bad

    def test_contribution_order(self):
        self._employee("Aide", "0000000303", 1000, l10n_tn_cnss_relief_pct=50)
        dec = self._declaration()
        self._import(declaration_id=dec.id)
        self.assertEqual(dec.contribution_ids.mapped("category"), ["general", "general", "fund", "accident"])
        self.assertEqual(dec.relief_total, 248.55)

    def test_helpers(self):
        due = date(2026, 1, 15)
        cases = {date(2026, 1, 15): 0, date(2026, 1, 16): 1, date(2026, 2, 15): 1, date(2026, 2, 16): 2, date(2027, 1, 15): 12}
        for day, expected in cases.items():
            self.assertEqual(late_months(due, day), expected)
        self.assertEqual(ascii_upper("Hédia  Ben-Salah / محمد"), "HEDIA BEN-SALAH")

    def test_crons(self):
        self.emp.l10n_tn_cnss_number = False
        self.assertEqual(self.emp.l10n_tn_cnss_state, "todo")
        self.assertEqual(self.emp.l10n_tn_cnss_deadline, date(2024, 2, 1))
        self.company.l10n_tn_cnss_user_id = self.env.user
        for _i in range(2):
            self.env["hr.employee"]._cron_l10n_tn_cnss_registration()
            self.env["l10n.tn.cnss.declaration"]._cron_prepare_declarations()
        self.assertEqual(len(self.emp.activity_ids), 1)
        dec = self.env["l10n.tn.cnss.declaration"].search([("company_id", "=", self.company.id)])
        self.assertEqual((len(dec), len(dec.activity_ids)), (1, 1))

    def test_simple_cnss_user(self):
        """Un gestionnaire CNSS sans droit comptable ni accès aux contrats mène tout le processus."""
        user = new_test_user(self.env, "gest_cnss", "l10n_tn_cnss.group_cnss_user",
                             company_id=self.company.id, company_ids=[(6, 0, self.company.ids)])
        env = self.env(user=user)
        dec = env["l10n.tn.cnss.declaration"].create({"exploitation_id": self.expl.id, "year": 2026, "quarter": "3"})
        env["l10n.tn.cnss.wage.import"].create({
            "date_from": "2026-07-01", "date_to": "2026-09-01", "source": "contract", "declaration_id": dec.id}).action_import()
        dec.action_confirm()
        dec.action_file()
        self.assertTrue(dec.sudo().move_id)
        Form(env["l10n.tn.cnss.declaration"].browse(dec.id))
        journal = self.env["account.journal"].search([("type", "=", "bank"), ("company_id", "=", self.company.id)], limit=1)
        env["l10n.tn.cnss.payment"].create({"declaration_id": dec.id, "journal_id": journal.id}).action_pay()
        self.assertEqual(dec.state, "paid")
