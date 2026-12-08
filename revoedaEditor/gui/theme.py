#    “Commons Clause” License Condition v1.0
#   #
#    The Software is provided to you by the Licensor under the License, as defined
#    below, subject to the following condition.
#
#    Without limiting other conditions in the License, the grant of rights under the
#    License will not include, and the License does not grant to you, the right to
#    Sell the Software.
#
#    For purposes of the foregoing, “Sell” means practicing any or all of the rights
#    granted to you under the License to provide to third parties, for a fee or other
#    consideration (including without limitation fees for hosting) a product or service whose value
#    derives, entirely or substantially, from the functionality of the Software. Any
#    license notice or attribution required by the License must also include this
#    Commons Clause License Condition notice.
#
#   Add-ons and extensions developed for this software may be distributed
#   under their own separate licenses.
#
#    Software: Revolution EDA
#    License: Mozilla Public License 2.0
#    Licensor: Revolution Semiconductor (Registered in the Netherlands)
#

"""The application's colors.

RevoEDA is dark unless told otherwise, the same on every desktop, so a
layout and its layer colors look the same to everyone. ``REVOEDA_THEME``
in the environment or a project's ``.env`` chooses another: ``light``, or
``system`` to follow the desktop's own colors.
"""

from __future__ import annotations

import os

from PySide6.QtGui import QColor, QPalette

CHOICES = ("dark", "light", "system")

_DARK = {
    "Window": (32, 35, 38), "WindowText": (252, 252, 252),
    "Base": (20, 22, 24), "AlternateBase": (29, 31, 34), "Text": (252, 252, 252),
    "Button": (41, 44, 48), "ButtonText": (252, 252, 252),
    "ToolTipBase": (41, 44, 48), "ToolTipText": (252, 252, 252),
    "BrightText": (255, 255, 255), "PlaceholderText": (161, 169, 177),
    "Highlight": (61, 174, 233), "HighlightedText": (252, 252, 252),
    "Link": (29, 153, 243), "LinkVisited": (155, 89, 182),
    "Light": (64, 69, 74), "Midlight": (52, 56, 61), "Mid": (44, 48, 52),
    "Dark": (20, 22, 24), "Shadow": (10, 11, 12),
}
_LIGHT = {
    "Window": (239, 240, 241), "WindowText": (35, 38, 41),
    "Base": (252, 252, 252), "AlternateBase": (244, 245, 246), "Text": (35, 38, 41),
    "Button": (246, 247, 248), "ButtonText": (35, 38, 41),
    "ToolTipBase": (247, 247, 247), "ToolTipText": (35, 38, 41),
    "BrightText": (255, 255, 255), "PlaceholderText": (112, 125, 138),
    "Highlight": (61, 174, 233), "HighlightedText": (255, 255, 255),
    "Link": (41, 128, 185), "LinkVisited": (155, 89, 182),
    "Light": (255, 255, 255), "Midlight": (247, 248, 249), "Mid": (200, 203, 206),
    "Dark": (160, 164, 168), "Shadow": (90, 94, 98),
}
# what cannot be used is drawn in this instead of the normal text color
_DISABLED = {"dark": (116, 122, 128), "light": (160, 164, 168)}


def chosen() -> str:
    """The theme asked for: ``dark`` unless the environment names another."""
    name = os.environ.get("REVOEDA_THEME", "").strip().lower()
    return name if name in CHOICES else "dark"


def palette(name: str) -> QPalette:
    """The palette of the dark or the light theme."""
    colors = _LIGHT if name == "light" else _DARK
    made = QPalette()
    for role, rgb in colors.items():
        made.setColor(getattr(QPalette.ColorRole, role), QColor(*rgb))
    off = QColor(*_DISABLED["light" if name == "light" else "dark"])
    for role in ("WindowText", "Text", "ButtonText"):
        made.setColor(QPalette.ColorGroup.Disabled, getattr(QPalette.ColorRole, role), off)
    return made


def apply(app, name: str | None = None) -> str:
    """Give the application its theme and return the one used."""
    name = name or chosen()
    if name != "system":
        app.setStyle("Fusion")  # the style that takes its colors from the palette alone
        app.setPalette(palette(name))
    return name
