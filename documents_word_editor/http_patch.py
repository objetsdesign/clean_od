# -*- coding: utf-8 -*-
"""Sélection de la base pour les requêtes de Word / Collabora / OnlyOffice.

Ces clients n'envoient pas le cookie de session Odoo. Sur un serveur avec
plusieurs bases (sans --db-filter), Odoo ne sait donc pas quelle base
utiliser et répond 404. Les URL du module contiennent le nom de la base :
    /word_dav/<base>/<jeton>/<id>/<fichier>.docx
    /wopi/<base>/files/<id>
et ce correctif lit ce segment quand Odoo n'a pas trouvé de base.
"""
import logging
from urllib.parse import unquote

from odoo import http

_logger = logging.getLogger(__name__)

_PREFIXES = ('/word_dav/', '/wopi/')

_original = http.Request._get_session_and_dbname


def _get_session_and_dbname(self):
    path = self.httprequest.path or ''
    if path.startswith(_PREFIXES) and self.httprequest.method in ('PUT', 'POST', 'LOCK', 'PROPFIND'):
        # Mise en cache du corps brut AVANT qu'Odoo ne le lise comme un
        # formulaire : sinon le fichier envoyé par Word arrive vide.
        try:
            self.httprequest.get_data(cache=True)
        except Exception:  # pragma: no cover
            _logger.exception('documents_word_editor: lecture du corps impossible')
    session, dbname = _original(self)
    if dbname or not path.startswith(_PREFIXES):
        return session, dbname
    parts = path.split('/')
    candidate = unquote(parts[2]) if len(parts) > 2 else ''
    if not candidate or candidate == 'files':
        return session, dbname
    try:
        host = self.httprequest.environ.get('HTTP_HOST')
        if candidate in http.db_list(force=True, host=host):
            session.db = candidate
            session.is_dirty = False
            return session, candidate
    except Exception:  # pragma: no cover
        _logger.exception('documents_word_editor: sélection de la base impossible')
    return session, dbname


if not getattr(http.Request._get_session_and_dbname, '_word_editor_patched', False):
    _get_session_and_dbname._word_editor_patched = True
    http.Request._get_session_and_dbname = _get_session_and_dbname
