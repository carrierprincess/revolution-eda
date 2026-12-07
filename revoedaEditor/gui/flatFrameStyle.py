# SPDX-License-Identifier: MPL-2.0
#
# RevoEDA — Independent fork of Revolution EDA
# Copyright (c) 2026 carrierprincess

"""Flat, square frames and title bars for workspace sub-windows.

Set on a ``QMdiSubWindow`` only (a widget style does not reach its children),
so nothing else in the application is drawn through this class.
"""

from PySide6.QtCore import QPointF, QRect, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QProxyStyle, QStyle

_BUTTONS = (
    QStyle.SubControl.SC_TitleBarMinButton,
    QStyle.SubControl.SC_TitleBarMaxButton,
    QStyle.SubControl.SC_TitleBarNormalButton,
    QStyle.SubControl.SC_TitleBarCloseButton,
)
_CLOSE_HOVER = QColor("#e5484d")


def _blend(a: QColor, b: QColor, t: float) -> QColor:
    return QColor(
        round(a.red() + (b.red() - a.red()) * t),
        round(a.green() + (b.green() - a.green()) * t),
        round(a.blue() + (b.blue() - a.blue()) * t),
    )


class flatFrameStyle(QProxyStyle):
    FRAME_WIDTH = 3
    TITLE_HEIGHT = 26

    def __init__(self):
        super().__init__("Fusion")

    def styleHint(self, hint, option=None, widget=None, returnData=None):
        if hint == QStyle.StyleHint.SH_WindowFrame_Mask:
            return 0  # no rounded-corner mask: square windows
        return super().styleHint(hint, option, widget, returnData)

    def pixelMetric(self, metric, option=None, widget=None):
        if metric == QStyle.PixelMetric.PM_MdiSubWindowFrameWidth:
            return self.FRAME_WIDTH
        if metric == QStyle.PixelMetric.PM_TitleBarHeight:
            return self.TITLE_HEIGHT
        return super().pixelMetric(metric, option, widget)

    def drawPrimitive(self, element, option, painter, widget=None):
        if element == QStyle.PrimitiveElement.PE_FrameWindow:
            palette = option.palette
            window = palette.window().color()
            border = _blend(window, palette.windowText().color(), 0.22)
            painter.save()
            painter.fillRect(option.rect, window)
            painter.setPen(QPen(border, 1))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRect(option.rect.adjusted(0, 0, -1, -1))
            painter.restore()
            return
        super().drawPrimitive(element, option, painter, widget)

    def drawComplexControl(self, control, option, painter, widget=None):
        if control != QStyle.ComplexControl.CC_TitleBar:
            super().drawComplexControl(control, option, painter, widget)
            return
        palette = option.palette
        window = palette.window().color()
        text = palette.windowText().color()
        state = option.titleBarState
        active = bool(int(getattr(state, "value", state))
                      & Qt.WindowState.WindowActive.value)
        rect = option.rect
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        painter.fillRect(rect, _blend(window, text, 0.10 if active else 0.04))
        if active:
            painter.fillRect(QRect(rect.left(), rect.top(), rect.width(), 2),
                             palette.highlight().color())

        # buttons
        left = rect.right()
        hovering = bool(option.state & QStyle.StateFlag.State_MouseOver)
        for button in _BUTTONS:
            if not (option.subControls & button):
                continue
            box = self.proxy().subControlRect(control, option, button, widget)
            if not box.isValid():
                continue
            left = min(left, box.left())
            hot = hovering and bool(option.activeSubControls & button)
            isClose = button == QStyle.SubControl.SC_TitleBarCloseButton
            glyphColor = text if active else _blend(window, text, 0.55)
            if hot:
                painter.fillRect(
                    box, _CLOSE_HOVER if isClose else _blend(window, text, 0.22))
                if isClose:
                    glyphColor = QColor("#ffffff")
            self._drawGlyph(painter, button, box, glyphColor)

        # icon and title
        x = rect.left() + 8
        if not option.icon.isNull():
            size = 16
            option.icon.paint(
                painter, QRect(x, rect.center().y() - size // 2 + 1, size, size))
            x += size + 6
        titleRect = QRect(x, rect.top(), max(0, left - x - 6), rect.height())
        painter.setPen(text if active else _blend(window, text, 0.6))
        title = painter.fontMetrics().elidedText(
            option.text, Qt.TextElideMode.ElideRight, titleRect.width())
        painter.drawText(
            titleRect,
            int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft),
            title)
        painter.restore()

    @staticmethod
    def _drawGlyph(painter, button, box, color) -> None:
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        pen = QPen(color, 1.4)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        c = QPointF(box.center().x() + 0.5, box.center().y() + 0.5)
        h = 4.5
        if button == QStyle.SubControl.SC_TitleBarMinButton:
            painter.drawLine(QPointF(c.x() - h, c.y() + h - 1),
                             QPointF(c.x() + h, c.y() + h - 1))
        elif button == QStyle.SubControl.SC_TitleBarMaxButton:
            painter.drawRect(QRectF(c.x() - h, c.y() - h, 2 * h, 2 * h))
        elif button == QStyle.SubControl.SC_TitleBarNormalButton:
            painter.drawRect(QRectF(c.x() - h, c.y() - h + 2.5, 2 * h - 2.5, 2 * h - 2.5))
            painter.drawLine(QPointF(c.x() - h + 2.5, c.y() - h),
                             QPointF(c.x() + h, c.y() - h))
            painter.drawLine(QPointF(c.x() + h, c.y() - h),
                             QPointF(c.x() + h, c.y() + h - 2.5))
        elif button == QStyle.SubControl.SC_TitleBarCloseButton:
            painter.drawLine(QPointF(c.x() - h, c.y() - h),
                             QPointF(c.x() + h, c.y() + h))
            painter.drawLine(QPointF(c.x() + h, c.y() - h),
                             QPointF(c.x() - h, c.y() + h))
        painter.restore()
