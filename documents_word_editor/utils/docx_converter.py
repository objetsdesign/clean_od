# -*- coding: utf-8 -*-
"""Conversion DOCX <-> HTML exécutée sur le serveur Odoo.

Ordre de préférence :
  * DOCX -> HTML : mammoth (HTML propre, images intégrées en base64),
                   sinon LibreOffice headless.
  * HTML -> DOCX : LibreOffice headless (meilleure fidélité),
                   sinon htmldocx + python-docx.

Ce fichier n'importe rien d'Odoo : il peut être testé seul.
"""
import io
import logging
import os
import shutil
import subprocess
import tempfile
import zipfile
from pathlib import Path

_logger = logging.getLogger(__name__)

DOCX_MIMETYPE = 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'

try:
    import mammoth
except ImportError:  # pragma: no cover
    mammoth = None

try:
    import docx as python_docx
    from htmldocx import HtmlToDocx
except ImportError:  # pragma: no cover
    python_docx = None
    HtmlToDocx = None


class ConversionError(Exception):
    """Erreur de conversion (message destiné à l'utilisateur)."""


# ---------------------------------------------------------------------------
# LibreOffice
# ---------------------------------------------------------------------------
_SOFFICE_CANDIDATES = [
    'soffice',
    'libreoffice',
    '/usr/bin/soffice',
    '/usr/lib/libreoffice/program/soffice',
    '/opt/libreoffice/program/soffice',
    '/Applications/LibreOffice.app/Contents/MacOS/soffice',
    r'C:\Program Files\LibreOffice\program\soffice.exe',
]


def find_soffice(custom_path=None):
    """Retourne le chemin de l'exécutable LibreOffice ou None."""
    candidates = ([custom_path] if custom_path else []) + _SOFFICE_CANDIDATES
    for candidate in candidates:
        if not candidate:
            continue
        found = shutil.which(candidate)
        if found:
            return found
        if os.path.isfile(candidate) and os.access(candidate, os.X_OK):
            return candidate
    return None


def _soffice_convert(soffice, data, in_ext, convert_to, infilter=None, timeout=180):
    """Convertit `data` avec LibreOffice headless et retourne les octets produits."""
    out_ext = convert_to.split(':', 1)[0]
    with tempfile.TemporaryDirectory(prefix='odoo_word_') as tmp:
        src = os.path.join(tmp, 'source.%s' % in_ext)
        outdir = os.path.join(tmp, 'out')
        os.makedirs(outdir)
        with open(src, 'wb') as fh:
            fh.write(data)
        # Profil LibreOffice isolé : évite les verrous entre workers Odoo.
        profile_uri = Path(os.path.join(tmp, 'lo_profile')).as_uri()
        cmd = [
            soffice,
            '-env:UserInstallation=%s' % profile_uri,
            '--headless', '--norestore', '--nolockcheck',
            '--nodefault', '--nofirststartwizard',
        ]
        if infilter:
            cmd.append('--infilter=%s' % infilter)
        cmd += ['--convert-to', convert_to, '--outdir', outdir, src]
        env = dict(os.environ, HOME=tmp)
        try:
            proc = subprocess.run(cmd, capture_output=True, timeout=timeout, env=env, check=False)
        except subprocess.TimeoutExpired as exc:
            raise ConversionError("LibreOffice n'a pas répondu dans le délai imparti (%ss)." % timeout) from exc
        result = os.path.join(outdir, 'source.%s' % out_ext)
        if not os.path.exists(result):
            raise ConversionError(
                "La conversion LibreOffice a échoué : %s"
                % (proc.stderr or proc.stdout or b'').decode(errors='replace').strip()[:500]
            )
        with open(result, 'rb') as fh:
            return fh.read()


# ---------------------------------------------------------------------------
# HTML helpers
# ---------------------------------------------------------------------------
_HTML_STYLE = """
body { font-family: Calibri, Arial, sans-serif; font-size: 11pt; }
table { border-collapse: collapse; }
td, th { border: 1px solid #999999; padding: 4px; vertical-align: top; }
img { max-width: 100%; }
"""


def wrap_html(body_html, title='Document'):
    """Enveloppe un fragment HTML dans un document complet (UTF-8)."""
    from html import escape
    return (
        '<!DOCTYPE html><html><head><meta charset="utf-8"/>'
        '<title>%s</title><style>%s</style></head><body>%s</body></html>'
        % (escape(title or 'Document'), _HTML_STYLE, body_html or '<p></p>')
    )


def _extract_body(html_text):
    """Retourne le contenu de <body> d'un document HTML."""
    try:
        from lxml import html as lxml_html
        root = lxml_html.document_fromstring(html_text)
        body = root.find('body')
        if body is None:
            return html_text
        parts = [body.text or '']
        for child in body:
            parts.append(lxml_html.tostring(child, encoding='unicode'))
        return ''.join(parts)
    except Exception:  # pragma: no cover
        return html_text


# ---------------------------------------------------------------------------
# API publique
# ---------------------------------------------------------------------------
def backends_status(soffice_path=None):
    """Dictionnaire décrivant les moteurs de conversion disponibles."""
    return {
        'mammoth': bool(mammoth),
        'htmldocx': bool(HtmlToDocx and python_docx),
        'libreoffice': find_soffice(soffice_path),
    }


def docx_to_html(data, soffice_path=None):
    """Convertit des octets DOCX en fragment HTML éditable."""
    if not data:
        return '<p></p>'
    if mammoth:
        try:
            result = mammoth.convert_to_html(io.BytesIO(data))
            for message in result.messages:
                _logger.debug('mammoth: %s', message)
            return result.value or '<p></p>'
        except Exception as exc:  # fichier corrompu, etc.
            _logger.warning('Conversion mammoth échouée, essai LibreOffice : %s', exc)
    soffice = find_soffice(soffice_path)
    if soffice:
        html_bytes = _soffice_convert(soffice, data, 'docx', 'html:HTML (StarWriter):EmbedImages')
        return _extract_body(html_bytes.decode('utf-8', errors='replace'))
    raise ConversionError(
        "Aucun convertisseur DOCX -> HTML disponible. Installez 'mammoth' "
        "(pip install mammoth) ou LibreOffice sur le serveur."
    )


def html_to_docx(body_html, soffice_path=None, title='Document'):
    """Convertit un fragment HTML en octets DOCX."""
    full_html = wrap_html(body_html, title)
    soffice = find_soffice(soffice_path)
    errors = []
    if soffice:
        try:
            return _soffice_convert(
                soffice, full_html.encode('utf-8'), 'html',
                'docx:MS Word 2007 XML', infilter='HTML (StarWriter)',
            )
        except ConversionError as exc:
            errors.append(str(exc))
            _logger.warning('Conversion LibreOffice échouée, essai htmldocx : %s', exc)
    if HtmlToDocx and python_docx:
        try:
            document = python_docx.Document()
            HtmlToDocx().add_html_to_document(body_html or '<p></p>', document)
            buf = io.BytesIO()
            document.save(buf)
            return buf.getvalue()
        except Exception as exc:
            errors.append(str(exc))
    raise ConversionError(
        "Impossible de générer le fichier Word. Installez LibreOffice ou "
        "'htmldocx' + 'python-docx' sur le serveur. %s" % ' | '.join(errors)
    )


def detect_format(data):
    """Devine le vrai format d'un fichier « Word » d'après ses premiers octets."""
    head = (data or b'')[:8]
    if head.startswith(b'PK'):
        return 'docx'
    if head.startswith(b'\xd0\xcf\x11\xe0'):
        return 'doc'          # ancien Word 97-2003 (ou docx chiffré par mot de passe)
    if head.lstrip().startswith(b'{\\rtf'):
        return 'rtf'
    if head.lstrip()[:1] == b'<':
        return 'html'         # « .doc » exporté en HTML par certains logiciels
    return 'docx'


def repair_docx(data, soffice_path=None):
    """Réenregistre le fichier en .docx propre (LibreOffice, sinon python-docx)."""
    if not data:
        return blank_docx()
    fmt = detect_format(data)
    soffice = find_soffice(soffice_path)
    if soffice:
        return _soffice_convert(soffice, data, fmt, 'docx:MS Word 2007 XML')
    if fmt == 'docx' and python_docx:
        document = python_docx.Document(io.BytesIO(data))
        buf = io.BytesIO()
        document.save(buf)
        return buf.getvalue()
    raise ConversionError(
        "Ce fichier (%s) ne peut pas être réparé : installez LibreOffice sur le serveur." % fmt)


def blank_docx():
    """Fichier .docx vierge minimal (sans dépendance externe)."""
    content_types = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/word/document.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
        '</Types>'
    )
    rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
        'Target="word/document.xml"/>'
        '</Relationships>'
    )
    document = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        '<w:body><w:p/>'
        '<w:sectPr><w:pgSz w:w="11906" w:h="16838"/>'
        '<w:pgMar w:top="1417" w:right="1417" w:bottom="1417" w:left="1417" '
        'w:header="708" w:footer="708" w:gutter="0"/></w:sectPr>'
        '</w:body></w:document>'
    )
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as zf:
        zf.writestr('[Content_Types].xml', content_types)
        zf.writestr('_rels/.rels', rels)
        zf.writestr('word/document.xml', document)
    return buf.getvalue()
