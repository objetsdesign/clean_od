# -*- coding: utf-8 -*-
"""Mode automatique : OnlyOffice dès qu'il est installé, sinon l'éditeur Word dans Odoo."""


def migrate(cr, version):
    cr.execute("""
        UPDATE ir_config_parameter SET value = 'auto'
         WHERE key = 'documents_word_editor.mode' AND value = 'superdoc'
    """)
