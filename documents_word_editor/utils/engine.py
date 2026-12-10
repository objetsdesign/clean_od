# -*- coding: utf-8 -*-
"""Installation du moteur DOCX de SuperDoc sur le serveur Odoo du client.

Le moteur (@superdoc/docx-engine) est un logiciel propriétaire de SuperDoc :
il n'est pas inclus dans ce module. Sur demande explicite de l'administrateur
(bouton dans les paramètres), le serveur le télécharge depuis le registre npm
officiel et l'installe dans le dossier de données d'Odoo. Odoo le sert ensuite
lui-même aux navigateurs.
"""
import io
import logging
import os
import shutil
import tarfile
import tempfile

import requests

from odoo.tools import config

_logger = logging.getLogger(__name__)

# Doit correspondre à la version attendue par static/lib/superdoc/superdoc.min.js
ENGINE_VERSION = '0.38.0'
ENGINE_TARBALL = 'https://registry.npmjs.org/@superdoc/docx-engine/-/docx-engine-%s.tgz' % ENGINE_VERSION
ENGINE_LICENSE_URL = 'https://docs.superdoc.dev/resources/docx-engine-license'
_KEEP = ('package/dist-cdn/', 'package/DOCX-ENGINE-LICENSE.md', 'package/NOTICE.md')


def engine_dir():
    return os.path.join(config['data_dir'], 'documents_word_editor', 'docx-engine-%s' % ENGINE_VERSION)


def engine_installed():
    return os.path.isfile(os.path.join(engine_dir(), 'dist-cdn', 'docx-engine.es.js'))


def install_engine():
    """Télécharge et installe le moteur. Retourne le dossier d'installation."""
    response = requests.get(ENGINE_TARBALL, timeout=300)
    response.raise_for_status()
    target = engine_dir()
    os.makedirs(os.path.dirname(target), exist_ok=True)
    tmp = tempfile.mkdtemp(prefix='docx-engine-', dir=os.path.dirname(target))
    try:
        with tarfile.open(fileobj=io.BytesIO(response.content), mode='r:gz') as tar:
            for member in tar.getmembers():
                name = member.name
                if not member.isfile() or not name.startswith(_KEEP):
                    continue
                rel = os.path.normpath(name[len('package/'):])
                if rel.startswith('..') or os.path.isabs(rel):
                    continue
                dest = os.path.join(tmp, rel)
                os.makedirs(os.path.dirname(dest), exist_ok=True)
                with tar.extractfile(member) as src, open(dest, 'wb') as out:
                    shutil.copyfileobj(src, out)
        if not os.path.isfile(os.path.join(tmp, 'dist-cdn', 'docx-engine.es.js')):
            raise RuntimeError("Le paquet téléchargé ne contient pas le moteur attendu.")
        if os.path.isdir(target):
            shutil.rmtree(target)
        os.replace(tmp, target)
        _logger.info('Moteur DOCX SuperDoc %s installé dans %s', ENGINE_VERSION, target)
        return target
    finally:
        if os.path.isdir(tmp):
            shutil.rmtree(tmp, ignore_errors=True)
