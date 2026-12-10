# -*- coding: utf-8 -*-
"""Ouverture dans Microsoft Word (bureau) via WebDAV.

Word ouvre l'URL  ms-word:ofe|u|https://odoo/word_dav/<jeton>/<id>/<nom>.docx
puis lit et enregistre le fichier directement sur le serveur Odoo
(OPTIONS, PROPFIND, LOCK, GET, PUT, UNLOCK). Le jeton dans l'URL remplace
la connexion : Word ne demande donc pas de mot de passe.
"""
import logging
import secrets
from email.utils import formatdate
import re
from urllib.parse import quote, urlparse
from xml.sax.saxutils import escape

from odoo import http
from odoo.exceptions import AccessError, UserError
from odoo.http import request

from ..utils.docx_converter import DOCX_MIMETYPE

_logger = logging.getLogger(__name__)

DAV_METHODS = ['OPTIONS', 'GET', 'HEAD', 'PUT', 'PROPFIND', 'PROPPATCH', 'LOCK', 'UNLOCK', 'DELETE', 'MOVE', 'COPY']
DAV_HEADERS = [
    ('DAV', '1,2'),
    ('MS-Author-Via', 'DAV'),
    ('Allow', ', '.join(DAV_METHODS)),
    ('Accept-Ranges', 'none'),
]


def _http_date(dt):
    return formatdate(dt.timestamp(), usegmt=True) if dt else formatdate(usegmt=True)


def dav_file_url(base_url, dbname, token, document):
    return '%s/word_dav/%s/%s/%s/%s' % (
        base_url.rstrip('/'), quote(dbname, safe=''), token, document.id,
        quote(document.name or 'document.docx'))


class WordWebDavController(http.Controller):

    # ------------------------------------------------------------------
    # Page de lancement (bouton « Ouvrir dans Word »)
    # ------------------------------------------------------------------
    @http.route('/documents_word_editor/open_in_word/<int:document_id>', type='http', auth='user')
    def open_in_word(self, document_id, **kw):
        document = request.env['documents.document'].browse(document_id).exists()
        if not document:
            raise request.not_found()
        document._word_check_editable()
        can_write = document.has_access('write')
        token = request.env['documents.word.wopi.token']._generate(document, request.env.user, can_write)
        param = request.env['ir.config_parameter'].sudo()
        base_url = param.get_param('documents_word_editor.dav_base_url') or param.get_param('web.base.url')
        file_url = dav_file_url(base_url, request.env.cr.dbname, token.token, document)
        word_url = 'ms-word:%s|u|%s' % ('ofe' if can_write else 'ofv', file_url)
        return request.render('documents_word_editor.open_in_word_page', {
            'doc_name': document.name,
            'word_url': word_url,
            'file_url': file_url,
            'back_url': '/odoo/word-documents',
            'can_write': can_write,
            'is_https': file_url.startswith('https://'),
        })

    @http.route('/documents_word_editor/trust_pc.reg', type='http', auth='user')
    def trust_pc_reg(self, **kw):
        """Fichier .reg : déclare Odoo comme site « Intranet local » pour l'utilisateur
        Windows courant (supprime l'avertissement d'Office et le mode protégé)."""
        param = request.env['ir.config_parameter'].sudo()
        base_url = param.get_param('documents_word_editor.dav_base_url') or param.get_param('web.base.url')
        parsed = urlparse(base_url)
        host = parsed.hostname or ''
        base_key = r'HKEY_CURRENT_USER\Software\Microsoft\Windows\CurrentVersion\Internet Settings\ZoneMap'
        lines = ['Windows Registry Editor Version 5.00', '']
        if re.match(r'^\d+\.\d+\.\d+\.\d+$', host):
            lines += [r'[%s\Ranges\OdooWordEditor]' % base_key,
                      '":Range"="%s"' % host,
                      '"http"=dword:00000001',
                      '"https"=dword:00000001', '']
        else:
            parts = host.split('.')
            domain, sub_name = '.'.join(parts[-2:]), '.'.join(parts[:-2])
            key = r'[%s\Domains\%s' % (base_key, domain) + (r'\%s]' % sub_name if sub_name else ']')
            lines += [key, '"http"=dword:00000001', '"https"=dword:00000001', '']
        content = '\r\n'.join(lines).encode('utf-16')
        return request.make_response(content, headers=[
            ('Content-Type', 'application/octet-stream'),
            ('Content-Disposition', 'attachment; filename="Odoo-Word-site-de-confiance.reg"'),
        ])

    # ------------------------------------------------------------------
    # WebDAV
    # ------------------------------------------------------------------
    def _resolve(self, token, document_id):
        token_rec = request.env['documents.word.wopi.token']._find_valid(token, document_id)
        if not token_rec:
            return None, None
        request.update_env(user=token_rec.user_id.id)
        document = request.env['documents.document'].browse(document_id).exists()
        try:
            if document:
                document.check_access('read')
        except AccessError:
            document = None
        return token_rec, document

    def _response(self, body=b'', status=200, headers=None):
        httpreq = request.httprequest
        _logger.info('Word WebDAV %s %s -> %s (%s)', httpreq.method, httpreq.path, status,
                     httpreq.headers.get('User-Agent', '')[:60])
        return request.make_response(body, headers=DAV_HEADERS + (headers or []), status=status)

    def _propfind_entry(self, href, document=None):
        if document is None:  # le « dossier » parent
            props = ('<D:resourcetype><D:collection/></D:resourcetype>'
                     '<D:displayname>Odoo</D:displayname>')
        else:
            raw_len = document.attachment_id.sudo().file_size or 0
            modified = document.word_last_modified or document.write_date
            props = (
                '<D:resourcetype/>'
                '<D:displayname>%s</D:displayname>'
                '<D:getcontentlength>%s</D:getcontentlength>'
                '<D:getcontenttype>%s</D:getcontenttype>'
                '<D:getlastmodified>%s</D:getlastmodified>'
                '<D:creationdate>%s</D:creationdate>'
                '<D:getetag>"%s-%s"</D:getetag>'
                '<D:supportedlock><D:lockentry><D:lockscope><D:exclusive/></D:lockscope>'
                '<D:locktype><D:write/></D:locktype></D:lockentry></D:supportedlock>'
                '<D:lockdiscovery/>'
            ) % (
                escape(document.name or ''), raw_len, DOCX_MIMETYPE,
                _http_date(modified),
                document.create_date.strftime('%Y-%m-%dT%H:%M:%SZ'),
                document.id, int(modified.timestamp()) if modified else 0,
            )
        return ('<D:response><D:href>%s</D:href><D:propstat><D:prop>%s</D:prop>'
                '<D:status>HTTP/1.1 200 OK</D:status></D:propstat></D:response>') % (escape(href), props)

    def _multistatus(self, entries):
        body = ('<?xml version="1.0" encoding="utf-8"?>'
                '<D:multistatus xmlns:D="DAV:">%s</D:multistatus>') % ''.join(entries)
        return self._response(body.encode('utf-8'), 207, [('Content-Type', 'application/xml; charset="utf-8"')])

    def _lock_response(self, lock_token, owner_xml=''):
        body = (
            '<?xml version="1.0" encoding="utf-8"?>'
            '<D:prop xmlns:D="DAV:"><D:lockdiscovery><D:activelock>'
            '<D:locktype><D:write/></D:locktype><D:lockscope><D:exclusive/></D:lockscope>'
            '<D:depth>0</D:depth>%s<D:timeout>Second-3600</D:timeout>'
            '<D:locktoken><D:href>%s</D:href></D:locktoken>'
            '</D:activelock></D:lockdiscovery></D:prop>'
        ) % (owner_xml, lock_token)
        return self._response(body.encode('utf-8'), 200, [
            ('Content-Type', 'application/xml; charset="utf-8"'),
            ('Lock-Token', '<%s>' % lock_token),
        ])

    @http.route(['/word_dav', '/word_dav/', '/word_dav/<string:db>', '/word_dav/<string:db>/',
                 '/word_dav/<string:db>/<string:token>', '/word_dav/<string:db>/<string:token>/'],
                type='http', auth='public', methods=DAV_METHODS, csrf=False, save_session=False)
    def dav_parents(self, db=None, token=None, **kw):
        """Dossiers parents : Word les interroge pour trouver la racine WebDAV."""
        method = request.httprequest.method
        if method in ('OPTIONS', 'HEAD', 'GET'):
            return self._response()
        if method == 'PROPFIND':
            href = request.httprequest.path.rstrip('/') + '/'
            return self._multistatus([self._propfind_entry(href)])
        return self._response(b'', 405)

    @http.route('/word_dav/<string:db>/<string:token>/<int:document_id>', type='http', auth='public',
                methods=DAV_METHODS, csrf=False, save_session=False)
    def dav_folder(self, db, token, document_id, **kw):
        """Le « dossier » qui contient le fichier : Word l'interroge avant d'ouvrir."""
        method = request.httprequest.method
        token_rec, document = self._resolve(token, document_id)
        if not token_rec:
            return self._response(b'', 401)
        if method == 'OPTIONS':
            return self._response()
        if method == 'PROPFIND':
            href = request.httprequest.path.rstrip('/') + '/'
            entries = [self._propfind_entry(href)]
            if document and request.httprequest.headers.get('Depth', '1') != '0':
                entries.append(self._propfind_entry(href + quote(document.name or ''), document))
            return self._multistatus(entries)
        return self._response(b'', 405)

    @http.route(['/word_dav/<string:db>/<string:token>/<int:document_id>/',
                 '/word_dav/<string:db>/<string:token>/<int:document_id>/<path:filename>'],
                type='http', auth='public', methods=DAV_METHODS, csrf=False, save_session=False)
    def dav_file(self, db, token, document_id, filename=None, **kw):
        httpreq = request.httprequest
        method = httpreq.method
        if not filename:
            return self.dav_folder(db, token, document_id)
        token_rec, document = self._resolve(token, document_id)
        if not token_rec:
            return self._response(b'', 401)
        if method == 'OPTIONS':
            return self._response()
        # Fichiers annexes (~$xxx.docx, .tmp...) que Word peut sonder : on les ignore.
        if not document or filename.split('/')[-1] != (document.name or ''):
            if method in ('PUT', 'LOCK', 'UNLOCK', 'DELETE', 'PROPPATCH'):
                return self._response(b'', 204 if method != 'LOCK' else 403)
            return self._response(b'', 404)

        if method in ('GET', 'HEAD'):
            raw = document.attachment_id.sudo().raw or b''
            modified = document.word_last_modified or document.write_date
            headers = [
                ('Content-Type', DOCX_MIMETYPE),
                ('Content-Length', str(len(raw))),
                ('Last-Modified', _http_date(modified)),
                ('ETag', '"%s-%s"' % (document.id, int(modified.timestamp()) if modified else 0)),
                ('Cache-Control', 'no-cache'),
            ]
            return self._response(b'' if method == 'HEAD' else raw, 200, headers)

        if method == 'PROPFIND':
            return self._multistatus([self._propfind_entry(quote(httpreq.path), document)])

        if method == 'PROPPATCH':
            body = ('<?xml version="1.0" encoding="utf-8"?><D:multistatus xmlns:D="DAV:">'
                    '<D:response><D:href>%s</D:href><D:propstat><D:prop/>'
                    '<D:status>HTTP/1.1 200 OK</D:status></D:propstat></D:response>'
                    '</D:multistatus>') % escape(httpreq.path)
            return self._response(body.encode('utf-8'), 207, [('Content-Type', 'application/xml; charset="utf-8"')])

        if method == 'LOCK':
            if not token_rec.can_write:
                return self._response(b'', 403)
            # Renouvellement d'un verrou existant : Word renvoie le jeton dans « If ».
            existing = (httpreq.headers.get('If') or '').strip('()<> ')
            lock_token = existing if existing.startswith('opaquelocktoken:') else \
                'opaquelocktoken:%s' % secrets.token_hex(16)
            owner = ''
            data = httpreq.get_data()
            if b'<' in data and b'owner' in data:
                owner = '<D:owner>%s</D:owner>' % escape(request.env.user.name or '')
            return self._lock_response(lock_token, owner)

        if method == 'UNLOCK':
            return self._response(b'', 204)

        if method == 'PUT':
            if not token_rec.can_write:
                return self._response(b'', 403)
            data = httpreq.get_data()
            if not data:
                # Word envoie parfois un PUT vide pour « réserver » le fichier.
                return self._response(b'', 204)
            try:
                document._word_write_content(data, note='Microsoft Word', origin='word', autosave=True)
            except (AccessError, UserError) as exc:
                _logger.warning('WebDAV PUT refusé pour %s : %s', document_id, exc)
                return self._response(str(exc).encode(), 403)
            return self._response(b'', 204)

        return self._response(b'', 405)
