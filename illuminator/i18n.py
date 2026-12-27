# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Sascha Pape
"""Zweisprachigkeit: T("deutsch", "english")."""
_lang = "de"


def set_lang(l):
    global _lang
    _lang = "en" if l == "en" else "de"


def lang():
    return _lang


def T(de, en=None):
    return de if _lang == "de" or en is None else en


def P(pair):
    return pair if isinstance(pair, str) else pair[0 if _lang == "de" else 1]
