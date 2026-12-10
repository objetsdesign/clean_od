# -*- coding: utf-8 -*-
"""Routes HTTP : page de l'éditeur WOPI, protocole WOPI, téléchargement de versions."""
import base64
import logging
import time
from urllib.parse import quote

from odoo import fields, http
from odoo.exceptions import AccessError, MissingError, UserError
from odoo.http import content_disposition, request

from ..utils.docx_converter import DOCX_MIMETYPE

_logger = logging.getLogger(__name__)


def _iso(dt):
    return dt.strftime('%Y-%m-%dT%H:%M:%S.0000000Z') if dt else ''


class WordEditorController(http.Controller):

    # ------------------------------------------------------------------
    # Page qui embarque Collabora / OnlyOffice
    # ------------------------------------------------------------------
    @http.route('/documents_word_editor/wopi_editor/<int:document_id>', type='http', auth='user')
    def wopi_editor(self, document_id, **kw):
        env = request.env
        document = env['documents.document'].browse(document_id).exists()
        if not document:
            raise request.not_found()
        document._word_check_editable()
        can_write = document.has_access('write')

        settings = env['res.config.settings']
        urlsrc = settings._word_wopi_action_url('docx', 'edit' if can_write else 'view')
        param = env['ir.config_parameter'].sudo()
        host_url = (param.get_param('documents_word_editor.wopi_host_url')
                    or param.get_param('web.base.url') or '').rstrip('/')
        wopi_src = '%s/wopi/%s/files/%s' % (host_url, quote(env.cr.dbname, safe=''), document.id)
        lang = (env.user.lang or 'fr_FR').replace('_', '-')
        # lang : Collabora ; ui : OnlyOffice
        action_url = '%sWOPISrc=%s&lang=%s&ui=%s&closebutton=1' % (
            urlsrc, quote(wopi_src, safe=''), lang, lang)

        token = env['documents.word.wopi.token']._generate(document, env.user, can_write)
        ttl_ms = int(token.expiry.timestamp() * 1000)
        return request.render('documents_word_editor.wopi_editor_page', {
            'doc_name': document.name,
            'action_url': action_url,
            'access_token': token.token,
            'access_token_ttl': ttl_ms,
            'back_url': '/odoo/documents',
            'embedded': kw.get('embedded') == '1',
        })

    # ------------------------------------------------------------------
    # Protocole WOPI
    # ------------------------------------------------------------------
    def _wopi_document(self, file_id, access_token):
        token = request.env['documents.word.wopi.token']._find_valid(access_token, file_id)
        if not token:
            return None, None
        request.update_env(user=token.user_id.id)
        document = request.env['documents.document'].browse(file_id).exists()
        if not document:
            return token, None
        try:
            document.check_access('read')
        except AccessError:
            return token, None
        return token, document

    @http.route(['/wopi/files/<int:file_id>', '/wopi/<string:db>/files/<int:file_id>'], type='http', auth='public',
                methods=['GET', 'POST'], csrf=False, save_session=False)
    def wopi_check_file_info(self, file_id, access_token=None, db=None, **kw):
        token, document = self._wopi_document(file_id, access_token)
        if not token:
            return request.make_response('Invalid token', status=401)
        if not document:
            return request.make_response('Not found', status=404)
        if request.httprequest.method == 'POST':
            headers = request.httprequest.headers
            override = (headers.get('X-WOPI-Override') or '').upper()
            lock = headers.get('X-WOPI-Lock') or headers.get('X-WOPI-OldLock') or ''
            if override in ('LOCK', 'UNLOCK', 'REFRESH_LOCK', 'GET_LOCK'):
                # Verrous acceptés sans contrôle : l'historique des versions protège les données.
                return request.make_response('', headers=[('X-WOPI-Lock', lock)], status=200)
            _logger.debug('WOPI override non supporté : %s', override)
            return request.make_response('Not implemented', status=501)

        user = request.env.user
        raw = document.attachment_id.sudo().raw or b''
        modified = document.word_last_modified or document.write_date
        base_url = request.env['ir.config_parameter'].sudo().get_param('web.base.url', '')
        info = {
            'BaseFileName': document.name,
            'Size': len(raw),
            'OwnerId': str(document.owner_id.id or document.create_uid.id),
            'UserId': str(user.id),
            'UserFriendlyName': user.name,
            'Version': str(int(modified.timestamp())) if modified else '1',
            'LastModifiedTime': _iso(modified),
            'UserCanWrite': bool(token.can_write),
            'ReadOnly': not token.can_write,
            'UserCanNotWriteRelative': True,
            'SupportsUpdate': True,
            'SupportsLocks': True,
            'SupportsGetLock': True,
            'PostMessageOrigin': base_url,
            'HideSaveOption': False,
            'EnableOwnerTermination': False,
        }
        return request.make_json_response(info)

    @http.route(['/wopi/files/<int:file_id>/contents', '/wopi/<string:db>/files/<int:file_id>/contents'], type='http', auth='public',
                methods=['GET', 'POST'], csrf=False, save_session=False)
    def wopi_contents(self, file_id, access_token=None, db=None, **kw):
        token, document = self._wopi_document(file_id, access_token)
        if not token:
            return request.make_response('Invalid token', status=401)
        if not document:
            return request.make_response('Not found', status=404)

        if request.httprequest.method == 'GET':
            raw = document.attachment_id.sudo().raw or b''
            return request.make_response(raw, headers=[
                ('Content-Type', 'application/octet-stream'),
                ('Content-Length', str(len(raw))),
            ])

        # PutFile
        if not token.can_write:
            return request.make_response('Read only', status=401)
        data = request.httprequest.get_data()
        headers = request.httprequest.headers
        autosave = (headers.get('X-COOL-WOPI-IsAutosave') or headers.get('X-LOOL-WOPI-IsAutosave') or '') == 'true'
        exit_save = (headers.get('X-COOL-WOPI-IsExitSave') or '') == 'true'
        try:
            document._word_write_content(
                data, note='Collabora / OnlyOffice', origin='wopi',
                autosave=autosave and not exit_save,
            )
        except (AccessError, UserError) as exc:
            _logger.warning('WOPI PutFile refusé pour %s : %s', file_id, exc)
            return request.make_response(str(exc), status=401)
        return request.make_json_response({'LastModifiedTime': _iso(document.word_last_modified)})

    # ------------------------------------------------------------------
    # Téléchargement d'une version
    # ------------------------------------------------------------------
    @http.route('/documents_word_editor/version/<int:version_id>/download', type='http', auth='user')
    def download_version(self, version_id, **kw):
        version = request.env['documents.word.version'].sudo().browse(version_id).exists()
        if not version:
            raise request.not_found()
        document = request.env['documents.document'].browse(version.document_id.id)
        try:
            document.check_access('read')
        except (AccessError, MissingError):
            raise request.not_found()
        data = base64.b64decode(version.datas or b'')
        stamp = fields.Datetime.context_timestamp(document, version.create_date).strftime('%Y%m%d-%H%M')
        base = version.name[:-5] if version.name.lower().endswith('.docx') else version.name
        filename = '%s (%s).docx' % (base, stamp)
        return request.make_response(data, headers=[
            ('Content-Type', DOCX_MIMETYPE),
            ('Content-Length', str(len(data))),
            ('Content-Disposition', content_disposition(filename)),
        ])
