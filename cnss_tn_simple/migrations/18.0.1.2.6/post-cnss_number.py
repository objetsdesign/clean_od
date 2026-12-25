from odoo.tools.sql import column_exists


def migrate(cr, version):
    """Garde les anciens « Matricule CNSS » saisis sur les employés sans N° CNSS."""
    if column_exists(cr, "hr_employee", "cnss_matricule") and column_exists(cr, "hr_employee", "cnss_number"):
        cr.execute("""UPDATE hr_employee SET cnss_number = cnss_matricule
                       WHERE COALESCE(cnss_number, '') = '' AND COALESCE(cnss_matricule, '') != ''""")
