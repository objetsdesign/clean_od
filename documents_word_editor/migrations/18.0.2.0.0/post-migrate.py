# -*- coding: utf-8 -*-
"""Passage à l'éditeur Word dans Odoo (SuperDoc) lors de la mise à jour vers 18.0.2.0.0."""


def migrate(cr, version):
    cr.execute("""
        UPDATE ir_config_parameter SET value = 'superdoc'
         WHERE key = 'documents_word_editor.mode'
    """)
