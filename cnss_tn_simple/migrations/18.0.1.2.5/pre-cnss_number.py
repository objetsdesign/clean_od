from odoo.tools.sql import column_exists, rename_column


def migrate(cr, version):
    """Le champ « matricule » des lignes devient « cnss_number », comme sur l'employé."""
    table = "cnss_simple_declaration_line"
    if column_exists(cr, table, "matricule") and not column_exists(cr, table, "cnss_number"):
        rename_column(cr, table, "matricule", "cnss_number")
