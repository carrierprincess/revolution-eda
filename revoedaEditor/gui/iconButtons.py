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

"""Small buttons that carry an icon and say what they do in a tooltip."""

from __future__ import annotations

from PySide6.QtCore import QSize
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QApplication, QMenu, QToolButton

from revoedaEditor.gui import iconTheme


def icon(name: str, color: QColor | str | None = None):
    """The bundled line icon ``name``, in the text colour of the application
    unless a colour is given."""
    if color is None:
        color = QApplication.palette().text().color()
    return iconTheme.vectorIcon(name, QColor(color))


def iconButton(name: str, tip: str, slot=None, checkable: bool = False,
               menu: QMenu | None = None, size: int = 30) -> QToolButton:
    """A flat button showing an icon. ``tip`` is what it does: it is the
    tooltip and what a screen reader says. With ``menu`` a press opens it."""
    button = QToolButton()
    button.setAutoRaise(True)
    drawn = icon(name)
    if drawn is not None:
        button.setIcon(drawn)
    else:
        button.setText(tip)
    button.setIconSize(QSize(size - 12, size - 12))
    button.setFixedSize(size + (10 if menu is not None else 0), size)
    button.setToolTip(tip)
    button.setAccessibleName(tip)
    button.setCheckable(checkable)
    if menu is not None:
        button.setMenu(menu)
        button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
    if slot is not None:
        (button.toggled if checkable else button.clicked).connect(slot)
    return button
