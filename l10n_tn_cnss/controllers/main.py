import base64

from odoo import http
from odoo.http import content_disposition, request


class CnssController(http.Controller):
    @http.route("/l10n_tn_cnss/ds/<model('l10n.tn.cnss.declaration'):declaration>", type="http", auth="user")
    def download_ds(self, declaration):
        """Téléchargement dédié : /web/content ajouterait « .txt » au nom imposé par la CNSS."""
        declaration.check_access("read")
        if not declaration.ds_file:
            raise request.not_found()
        return request.make_response(base64.b64decode(declaration.ds_file), headers=[
            ("Content-Type", "application/octet-stream"),
            ("Content-Disposition", content_disposition(declaration.ds_filename)),
        ])
