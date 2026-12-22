{
    "name": "Déclaration CNSS Tunisie (simple)",
    "version": "18.0.1.2.1",
    "category": "Human Resources",
    "summary": "État nominatif trimestriel et état récapitulatif CNSS : salaires x taux",
    "license": "LGPL-3",
    "depends": ["hr"],
    "data": [
        "security/ir.model.access.csv",
        "report/cnss_report.xml",
        "views/cnss_views.xml",
    ],
    "application": True,
    "installable": True,
}
