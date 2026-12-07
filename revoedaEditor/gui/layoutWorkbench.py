# SPDX-License-Identifier: MPL-2.0
#
# RevoEDA
# Copyright (c) 2026 carrierprincess

"""Workbench controls for the layout canvas.

An optional layer on top of ``layoutView``: zoom about the cursor, drag
panning, a world minimap, a cursor magnifier, layer hopping and a second set
of layout keys. Everything here is switched by one interface option
(``interface/layoutWorkbench``); with it off the layout editor behaves as
before.
"""

from __future__ import annotations

import os
import re
import time

from PySide6.QtCore import QObject, QPoint, QPointF, QRect, QRectF, Qt, QTimer
from PySide6.QtGui import (
    QAction,
    QColor,
    QImage,
    QKeySequence,
    QPainter,
    QPainterPath,
    QPen,
)
from PySide6.QtWidgets import QGraphicsView

import revoedaEditor.backend.editFunctions as edf
import revoedaEditor.gui.layoutRuleCheck as lrc
import revoedaEditor.gui.layoutTools as ltools

OPTION_KEY = "layoutWorkbench"

# keys the canvas handles itself; no menu command may hold them meanwhile
CANVAS_KEYS = ["Shift+C", "Shift+G", "Ctrl+E", "Ctrl+X"]

# (menu text, key shown beside it, workbench method)
TOOL_MENU = [
    ("Chop Box", "Shift+C", "armChop"),
    ("Guard Ring Around Selection", "Shift+G", "guardRing"),
    ("Cross Section At Cursor", "Ctrl+X", "crossSection"),
    ("Set Reference Point", "+", "setReference"),
    ("Clear Reference Point", "_", "clearReference"),
    ("Cycle Rule Feedback (Off / Notify / Enforce)", "Ctrl+E", "cycleRuleMode"),
    ("World View", "Shift+V", "toggleMinimap"),
    ("Magnifier", ".", "toggleMagnifier"),
]

# action attribute -> shortcuts while the workbench keys are on
KEYMAP: dict[str, list[str]] = {
    "createPathAction": ["P", "W"],
    "createPinAction": ["Ctrl+P"],
    "createPolygonAction": ["Shift+P"],
    "mergeAction": ["G", "Shift+M", "Ctrl+M"],
    "constrainedMoveAction": ["Ctrl+Shift+M"],
    "createViaAction": ["O", "V"],
    "horizontalFlipAction": ["Ctrl+J"],
    "yankAction": ["Y"],
    "pasteAction": ["Shift+Y", "Ctrl+V"],
    "highlightNetAction": ["T", "F9"],
    "clearNetHighlightsAction": ["Shift+T"],
    "goDownAction": ["X"],
    "goUpAction": ["B"],
    "cutAction": ["Ctrl+Shift+C"],
}

_enabled: bool | None = None


def yUp(scene) -> bool:
    """True when the scene's view draws y upward, the way a mask is read."""
    views = scene.views() if scene is not None else []
    return bool(views) and views[0].transform().m22() < 0


def enabled() -> bool:
    """Whether the workbench controls are on (cached; see setEnabled)."""
    global _enabled
    if _enabled is None:
        if os.environ.get("REVOEDA_CLASSIC_UI", "").strip().lower() in (
                "1", "true", "yes", "on"):
            _enabled = False
        else:
            value = edf.appSettings().value(f"interface/{OPTION_KEY}", True)
            if isinstance(value, str):
                value = value.strip().lower() in ("1", "true", "yes", "on")
            _enabled = bool(value)
    return _enabled


def setEnabled(value: bool) -> None:
    global _enabled
    _enabled = bool(value)


def _sequences(action) -> list[str]:
    return [seq.toString() for seq in action.shortcuts()]


def applyKeymap(editor, on: bool) -> None:
    """Switch a layout editor between its own keys and the workbench keys."""
    _toolMenu(editor, on)
    saved = getattr(editor, "_workbenchSavedKeys", None)
    if saved is not None:
        for action, sequences in saved.items():
            action.setShortcuts([QKeySequence(s) for s in sequences])
        editor._workbenchSavedKeys = None
    if not on:
        return
    saved = {}
    mapped = {}
    for name, sequences in KEYMAP.items():
        action = getattr(editor, name, None)
        if action is not None:
            mapped[action] = sequences
    wanted = {QKeySequence(s).toString() for seqs in mapped.values() for s in seqs}
    wanted |= {QKeySequence(s).toString() for s in CANVAS_KEYS}
    # an action outside the keymap gives up any key the keymap now uses
    for action in editor.findChildren(QAction):
        if action in mapped:
            continue
        current = _sequences(action)
        kept = [s for s in current if s not in wanted]
        if kept != current:
            saved[action] = current
            action.setShortcuts([QKeySequence(s) for s in kept])
    for action, sequences in mapped.items():
        saved[action] = _sequences(action)
        action.setShortcuts([QKeySequence(s) for s in sequences])
    editor._workbenchSavedKeys = saved


def _toolMenu(editor, on: bool) -> None:
    """Show or hide the Workbench entries in the editor's Tools menu."""
    menu = getattr(editor, "_workbenchMenu", None)
    if menu is None:
        if not on or getattr(editor, "menuTools", None) is None:
            return
        menu = editor.menuTools.addMenu("Workbench")
        for text, key, method in TOOL_MENU:
            action = menu.addAction(f"{text}\t{key}")
            action.triggered.connect(
                lambda _checked=False, name=method: getattr(
                    editor.centralW.view.workbench, name)())
        editor._workbenchMenu = menu
    menu.menuAction().setVisible(on)


_METAL_NAME = re.compile(r"^(?:m|metal|me|met)(\d+)$", re.IGNORECASE)


def routingLayers(allLayers) -> list:
    """Drawing-purpose metal layers, lowest first."""
    found = []
    for layer in allLayers:
        match = _METAL_NAME.match(str(getattr(layer, "name", "")))
        if match and str(getattr(layer, "purpose", "")).lower() in ("drw", "drawing"):
            found.append((int(match.group(1)), layer))
    return [layer for _order, layer in sorted(found, key=lambda pair: pair[0])]


class layoutWorkbench(QObject):
    """Per-view state for the workbench controls."""

    MINIMAP_SIZE = (210, 150)
    MINIMAP_MARGIN = 12
    LENS_RADIUS = 86
    LENS_ZOOM = 3.0
    ZOOM_STEP = 1.18

    def __init__(self, view: QGraphicsView):
        super().__init__(view)
        self.view = view
        self.showMinimap = True
        self.showMagnifier = False
        self._panFrom: QPoint | None = None
        self._savedCursor = None
        self._cursorPos: QPoint | None = None
        self._minimap: QImage | None = None
        self._minimapSource = QRectF()
        self._minimapStale = True
        self._lastMinimapRender = 0.0
        self._lens: QImage | None = None
        self._lensAt: QPoint | None = None
        self._rendering = False
        self._reference: QPoint | None = None  # scene coordinates
        self._chop: object = None  # None, "armed" or the QPointF it starts at
        self._chopEnd: QPointF | None = None
        self._halos: list = []
        self._violations: list = []
        self._undoIndexAtPress = 0
        self._windows: list = []
        self._refresh = QTimer(self)
        self._refresh.setSingleShot(True)
        self._refresh.setInterval(120)
        self._refresh.timeout.connect(self._renderOverlays)
        scene = view.scene()
        if scene is not None:
            scene.changed.connect(self._sceneChanged)
            scene.sceneRectChanged.connect(self._sceneRectChanged)

    # ---- room to move --------------------------------------------------
    # The scene rect hugs the design, which stops the view scrolling past
    # it. While the workbench is on the view keeps its own, larger rect.
    def _sceneRectChanged(self, rect: QRectF) -> None:
        if enabled():
            self.makeRoom(rect)

    def makeRoom(self, extra: QRectF | None = None) -> None:
        view = self.view
        scene = view.scene()
        if scene is None:
            return
        visible = view.mapToScene(self._viewportRect()).boundingRect()
        room = visible.united(scene.sceneRect())
        if extra is not None:
            room = room.united(extra)
        margin = max(visible.width(), visible.height(), 1.0) * 2.0
        room = room.adjusted(-margin, -margin, margin, margin)
        current = view.sceneRect()
        inner = room.adjusted(margin / 2, margin / 2, -margin / 2, -margin / 2)
        if not current.contains(inner) or current.width() > room.width() * 6:
            view.setSceneRect(room)

    def release(self) -> None:
        """Give scrolling back to the scene's own rect."""
        self.view.setSceneRect(QRectF())

    # ---- helpers -------------------------------------------------------
    def _message(self, text: str) -> None:
        line = getattr(getattr(self.view, "editorWindow", None), "messageLine", None)
        if line is not None:
            line.setText(text)

    def _sceneChanged(self, *_args) -> None:
        if self._rendering:
            return
        self._minimapStale = True
        if self.showMinimap and not self._refresh.isActive():
            self._refresh.start()

    def _viewportRect(self) -> QRect:
        return self.view.viewport().rect()

    def _minimapRect(self) -> QRect:
        area = self._viewportRect()
        width, height = self.MINIMAP_SIZE
        # smaller in a narrow pane, so it never covers much of the canvas
        shrink = min(1.0, area.width() * 0.36 / width, area.height() * 0.3 / height)
        width, height = round(width * shrink), round(height * shrink)
        return QRect(area.right() - width - self.MINIMAP_MARGIN,
                     area.bottom() - height - self.MINIMAP_MARGIN, width, height)

    def _minimapUsable(self) -> bool:
        area = self._viewportRect()
        return (self.showMinimap and area.width() >= 300 and area.height() >= 240)

    # ---- zoom / pan ----------------------------------------------------
    def zoomAt(self, viewPos: QPoint, factor: float) -> None:
        view = self.view
        current = view.transform().m11()
        if not (1e-4 < current * factor < 1e4):
            return
        self.makeRoom()
        before = view.mapToScene(viewPos)
        anchor = view.transformationAnchor()
        view.setTransformationAnchor(QGraphicsView.ViewportAnchor.NoAnchor)
        view.scale(factor, factor)
        after = view.mapToScene(viewPos)
        view.translate(after.x() - before.x(), after.y() - before.y())
        view.setTransformationAnchor(anchor)
        self.makeRoom()
        view.zoomFactor = factor
        view.determineViewRect()
        view.scene().update()

    def wheel(self, event) -> bool:
        delta = event.angleDelta().y()
        if delta == 0:
            return False
        factor = self.ZOOM_STEP if delta > 0 else 1.0 / self.ZOOM_STEP
        self.zoomAt(event.position().toPoint(), factor)
        return True

    def _zoomAtCursor(self, factor: float) -> None:
        pos = self._cursorPos or self._viewportRect().center()
        self.zoomAt(pos, factor)

    def mousePress(self, event) -> bool:
        pos = event.position().toPoint()
        if event.button() == Qt.MouseButton.LeftButton:
            scene = self.view.scene()
            self._undoIndexAtPress = scene.undoStack.index()
            if self._chop is not None:
                self._chop = QPointF(scene.snapToGrid(self.view.mapToScene(pos).toPoint()))
                self._chopEnd = QPointF(self._chop)
                return True
        if (event.button() == Qt.MouseButton.LeftButton and self._minimapUsable()
                and self._minimapRect().contains(pos)):
            self._centerFromMinimap(pos)
            return True
        if event.button() == Qt.MouseButton.MiddleButton:
            self.makeRoom()
            self._panFrom = pos
            self._savedCursor = self.view.viewport().cursor()
            self.view.viewport().setCursor(Qt.CursorShape.ClosedHandCursor)
            return True
        return False

    def mouseMove(self, event) -> bool:
        pos = event.position().toPoint()
        self._cursorPos = pos
        if isinstance(self._chop, QPointF):
            self._chopEnd = QPointF(self.view.scene().snapToGrid(
                self.view.mapToScene(pos).toPoint()))
            self.view.viewport().update()
            return True
        if self._panFrom is not None:
            delta = pos - self._panFrom
            self._panFrom = pos
            view = self.view
            view.horizontalScrollBar().setValue(
                view.horizontalScrollBar().value() - delta.x())
            view.verticalScrollBar().setValue(
                view.verticalScrollBar().value() - delta.y())
            self.makeRoom()
            view.determineViewRect()
            return True
        if (event.buttons() & Qt.MouseButton.LeftButton and self._minimapUsable()
                and self._minimapRect().contains(pos)):
            self._centerFromMinimap(pos)
            return True
        if self.showMagnifier:
            if not self._refresh.isActive():
                self._refresh.start(30)
            self.view.viewport().update()
        return False

    def mouseRelease(self, event) -> bool:
        if event.button() == Qt.MouseButton.LeftButton:
            if isinstance(self._chop, QPointF):
                self._finishChop()
                return True
            if self._blockedByRules():
                return True
        if event.button() == Qt.MouseButton.MiddleButton and self._panFrom is not None:
            self._panFrom = None
            if self._savedCursor is not None:
                self.view.viewport().setCursor(self._savedCursor)
            return True
        if (event.button() == Qt.MouseButton.LeftButton and self._minimapUsable()
                and self._minimapRect().contains(event.position().toPoint())):
            return True
        return False

    def _centerFromMinimap(self, pos: QPoint) -> None:
        if self._minimap is None or self._minimapSource.isEmpty():
            return
        target = self._imageRectIn(self._minimapRect())
        if target.width() <= 0 or target.height() <= 0:
            return
        fx = (pos.x() - target.x()) / target.width()
        fy = (pos.y() - target.y()) / target.height()
        source = self._minimapSource
        if yUp(self.view.scene()):
            fy = 1.0 - fy
        self.makeRoom(source)
        self.view.centerOn(QPointF(source.x() + fx * source.width(),
                                   source.y() + fy * source.height()))
        self.view.determineViewRect()
        self.view.viewport().update()

    # ---- keys ----------------------------------------------------------
    def keyPress(self, event) -> bool:
        key = event.key()
        mods = event.modifiers()
        shift = bool(mods & Qt.KeyboardModifier.ShiftModifier)
        ctrl = bool(mods & Qt.KeyboardModifier.ControlModifier)
        keypad = bool(mods & Qt.KeyboardModifier.KeypadModifier)
        if key == Qt.Key.Key_Escape:
            self._halos, self._violations = [], []
            if self._chop is not None:
                self._chop = self._chopEnd = None
                self._message("Chop cancelled")
                self.view.viewport().update()
                return True
            self._dropIllegalDrafts()
            return False  # the editor's own Escape handling still runs
        if ctrl and not shift:
            if key == Qt.Key.Key_E:
                self.cycleRuleMode()
                return True
            if key == Qt.Key.Key_X:
                self.crossSection()
                return True
        if ctrl:
            return False
        if shift and key == Qt.Key.Key_G:
            self.guardRing()
            return True
        if shift and key == Qt.Key.Key_C:
            self.armChop()
            return True
        if key == Qt.Key.Key_Plus and shift and not keypad:
            self.setReference()
            return True
        if key == Qt.Key.Key_Underscore:
            self.clearReference()
            return True
        if key in (Qt.Key.Key_Plus, Qt.Key.Key_Equal):
            self._zoomAtCursor(1.25)
            return True
        if key == Qt.Key.Key_Minus:
            self._zoomAtCursor(1 / 1.25)
            return True
        if key == Qt.Key.Key_V and shift:
            self.toggleMinimap()
            return True
        if key == Qt.Key.Key_Period:
            self.toggleMagnifier()
            return True
        if key in (Qt.Key.Key_BracketRight, Qt.Key.Key_BracketLeft):
            self.hopLayer(1 if key == Qt.Key.Key_BracketRight else -1)
            return True
        if key == Qt.Key.Key_A and not shift:
            scene = self.view.scene()
            if getattr(scene.editModes, "drawPath", False) and hasattr(scene, "cyclePathMode"):
                scene.cyclePathMode()
                return True
        return False

    def toggleMinimap(self) -> None:
        self.showMinimap = not self.showMinimap
        self._minimapStale = True
        self._message("World view on" if self.showMinimap else "World view off")
        self._refresh.start()
        self.view.viewport().update()

    def toggleMagnifier(self) -> None:
        self.showMagnifier = not self.showMagnifier
        self._message("Magnifier on" if self.showMagnifier else "Magnifier off")
        self._refresh.start(30)
        self.view.viewport().update()

    # ---- tools ---------------------------------------------------------
    def _sceneCursor(self) -> QPoint:
        """The cursor in scene coordinates, on the snap grid."""
        scene = self.view.scene()
        pos = self._cursorPos or self._viewportRect().center()
        return scene.snapToGrid(self.view.mapToScene(pos).toPoint())

    def _units(self, value: float) -> float:
        return float(self.view.scene().toLayoutDistance(value))

    def setReference(self) -> None:
        self._reference = self._sceneCursor()
        self._message("Reference point set; distances are shown from it")
        self.view.viewport().update()

    def clearReference(self) -> None:
        self._reference = None
        self._message("Reference point cleared")
        self.view.viewport().update()

    def cycleRuleMode(self) -> None:
        name = lrc.MODES[lrc.cycleMode()]
        self._halos, self._violations = [], []
        self._message(f"Rule feedback: {name}")
        self.view.viewport().update()

    def crossSection(self) -> None:
        scene = self.view.scene()
        editor = getattr(self.view, "editorWindow", None)
        self._windows = [w for w in self._windows if w.isVisible()]
        self._windows.append(
            ltools.showCrossSection(scene, float(self._sceneCursor().y()), editor))

    def guardRing(self) -> None:
        count = ltools.guardRing(self.view.scene())
        self._message(f"Guard ring: {count} shapes added" if count
                      else "Guard ring: select what it should go around first")

    def armChop(self) -> None:
        self._chop = "armed"
        self._chopEnd = None
        self._message("Chop: drag a box over what to cut away. Esc cancels.")

    def _finishChop(self) -> None:
        box = QRectF(self._chop, self._chopEnd).normalized()
        self._chop = self._chopEnd = None
        cut, made = ltools.chopBox(self.view.scene(), box)
        self._message(f"Chop: cut {cut} shape(s) into {made}" if cut else
                      "Chop: nothing on the active layer under that box")
        self.view.viewport().update()

    # ---- live rule feedback --------------------------------------------
    def _shapesInHand(self, buttons) -> list:
        scene = self.view.scene()
        drafts = [item for item in (getattr(scene, "newRect", None),
                                    getattr(scene, "newPath", None))
                  if item is not None and item.scene() is scene]
        if drafts:
            return drafts
        modes = scene.editModes
        dragging = bool(buttons & Qt.MouseButton.LeftButton) and (
            getattr(modes, "selectItem", False) or getattr(modes, "moveItem", False)
            or getattr(modes, "stretchItem", False))
        if not dragging:
            return []
        held = []
        for item in scene.selectedItems()[:40]:
            held.extend([item] if getattr(item, "layer", None) is not None
                        else item.childItems())
        return held[:80]

    def afterMove(self, event) -> None:
        """Runs once the scene has seen the move: measure what is in hand."""
        if self._reference is not None:
            self.view.viewport().update()
        if lrc.mode() == lrc.OFF:
            if self._halos or self._violations:
                self._halos, self._violations = [], []
            return
        held = self._shapesInHand(event.buttons())
        had = bool(self._halos or self._violations)
        if held:
            self._halos, self._violations = lrc.check(self.view.scene(), held)
        else:
            self._halos, self._violations = [], []
        if self._violations:
            self._message("Rule: " + self._violations[0].text()
                          + (f"  (+{len(self._violations) - 1} more)"
                             if len(self._violations) > 1 else ""))
        if had or self._halos or self._violations:
            self.view.viewport().update()

    def _blockedByRules(self) -> bool:
        """Enforce mode: a click that would finish a shape breaking a rule is
        swallowed, so the shape stays in hand."""
        if lrc.mode() != lrc.ENFORCE:
            return False
        scene = self.view.scene()
        drafts = [item for item in (getattr(scene, "newRect", None),
                                    getattr(scene, "newPath", None))
                  if item is not None and item.scene() is scene]
        if not drafts:
            return False
        _halos, violations = lrc.check(scene, drafts)
        if not violations:
            return False
        self._violations = violations
        self._message("Blocked: " + violations[0].text())
        self.view.viewport().update()
        return True

    def _dropIllegalDrafts(self) -> None:
        """Enforce mode: leaving a tool must not leave a rule-breaking
        shape behind, so an unfinished one that breaks a rule is removed."""
        if lrc.mode() != lrc.ENFORCE:
            return
        scene = self.view.scene()
        for name in ("newRect", "newPath"):
            item = getattr(scene, name, None)
            if item is None or item.scene() is not scene:
                continue
            if lrc.check(scene, [item])[1]:
                scene.removeItem(item)
                scene.undoStack.removeLastCommand()
                setattr(scene, name, None)

    def afterRelease(self, event) -> None:
        """Enforce mode: a drag that ends in a violation is put back."""
        scene = self.view.scene()
        held = []
        if (lrc.mode() == lrc.ENFORCE
                and event.button() == Qt.MouseButton.LeftButton
                and scene.undoStack.index() > self._undoIndexAtPress
                and getattr(scene, "newRect", None) is None
                and getattr(scene, "newPath", None) is None
                and (getattr(scene.editModes, "selectItem", False)
                     or getattr(scene.editModes, "moveItem", False)
                     or getattr(scene.editModes, "stretchItem", False))):
            for item in scene.selectedItems()[:40]:
                held.extend([item] if getattr(item, "layer", None) is not None
                            else item.childItems())
        if held:
            _halos, violations = lrc.check(scene, held[:80])
            if violations:
                scene.undoStack.undo()
                self._message("Move undone: " + violations[0].text())
        if self._halos or self._violations:
            self._halos, self._violations = [], []
            self.view.viewport().update()

    def hopLayer(self, step: int) -> None:
        """Make the next routing metal up or down the active layer."""
        scene = self.view.scene()
        try:
            from revoedaEditor.backend.pdkLoader import lazyPDKModule
            allLayers = lazyPDKModule("layoutLayers").pdkAllLayers
        except Exception:
            allLayers = []
        metals = routingLayers(allLayers)
        if not metals:
            self._message("This PDK has no numbered metal layers to hop between")
            return
        current = getattr(scene, "selectEdLayer", None)
        if current in metals:
            index = metals.index(current) + step
        else:
            index = 0 if step > 0 else len(metals) - 1
        if not 0 <= index < len(metals):
            self._message("No metal layer further in that direction")
            return
        target = metals[index]
        via = None
        if getattr(scene.editModes, "drawPath", False) and current in metals:
            via = ltools.hopWithVia(scene, target)
        scene.selectEdLayer = target
        self._selectInPalette(target)
        self._message(f"Via {via} placed; routing on {target.name}" if via
                      else f"Active layer: {target.name} {target.purpose}")

    def _selectInPalette(self, layer) -> None:
        editor = getattr(self.view, "editorWindow", None)
        table = getattr(getattr(editor, "lswWidget", None), "lswTable", None)
        if table is None:
            table = getattr(getattr(getattr(editor, "centralW", None), "lswWidget", None),
                            "lswTable", None)
        if table is None:
            return
        try:
            model = table.model()
            for row in range(model.rowCount()):
                name, purpose = table.getLayerInfo(row)
                if name == layer.name and purpose == layer.purpose:
                    blocked = table.blockSignals(True)
                    table.selectRow(row)
                    table.blockSignals(blocked)
                    break
        except Exception:
            pass  # the palette is a convenience; the scene layer is already set

    # ---- overlays ------------------------------------------------------
    def _renderOverlays(self) -> None:
        scene = self.view.scene()
        if scene is None or self._rendering:
            return
        self._rendering = True
        try:
            if self.showMinimap and self._minimapStale:
                self._renderMinimap(scene)
            if self.showMagnifier and self._cursorPos is not None:
                self._renderLens(scene)
        finally:
            self._rendering = False
        self.view.viewport().update()

    def _renderMinimap(self, scene) -> None:
        bounds = scene.itemsBoundingRect()
        self._minimapStale = False
        self._lastMinimapRender = time.monotonic()
        if bounds.isEmpty():
            self._minimap = None
            return
        pad = max(bounds.width(), bounds.height()) * 0.04
        bounds = bounds.adjusted(-pad, -pad, pad, pad)
        width, height = self.MINIMAP_SIZE
        ratio = self.view.devicePixelRatioF()
        image = QImage(round(width * ratio), round(height * ratio),
                       QImage.Format.Format_ARGB32_Premultiplied)
        image.fill(QColor(8, 8, 10, 235))
        painter = QPainter(image)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        scale = min(image.width() / bounds.width(), image.height() / bounds.height())
        drawn = QRectF(0, 0, bounds.width() * scale, bounds.height() * scale)
        drawn.moveCenter(QPointF(image.width() / 2, image.height() / 2))
        self._renderPassive(scene, painter, drawn, bounds)
        painter.end()
        self._minimap = image
        self._minimapSource = bounds

    @staticmethod
    def _renderPassive(scene, painter, target: QRectF, source: QRectF) -> None:
        """Draw the scene for an overlay without letting the overlay's zoom
        decide which placed cells show their contents in the editor."""
        scene.passiveRender = True
        painter.save()
        try:
            if yUp(scene):
                painter.translate(0, target.top() + target.bottom())
                painter.scale(1, -1)
            scene.render(painter, target, source)
        finally:
            painter.restore()
            scene.passiveRender = False

    def _imageRectIn(self, box: QRect) -> QRectF:
        """Where the drawn part of the minimap sits inside its box."""
        source = self._minimapSource
        scale = min(box.width() / source.width(), box.height() / source.height())
        drawn = QRectF(0, 0, source.width() * scale, source.height() * scale)
        drawn.moveCenter(QPointF(box.center()))
        return drawn

    def _renderLens(self, scene) -> None:
        pos = self._cursorPos
        radius = self.LENS_RADIUS
        ratio = self.view.devicePixelRatioF()
        span = radius * 2 / self.LENS_ZOOM
        source = self.view.mapToScene(
            QRect(round(pos.x() - span / 2), round(pos.y() - span / 2),
                  round(span), round(span))).boundingRect()
        if source.isEmpty():
            return
        size = round(radius * 2 * ratio)
        image = QImage(size, size, QImage.Format.Format_ARGB32_Premultiplied)
        image.fill(QColor(0, 0, 0))
        painter = QPainter(image)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        self._renderPassive(scene, painter, QRectF(0, 0, size, size), source)
        painter.end()
        self._lens = image
        self._lensAt = QPoint(pos)

    def _drawSceneMarks(self, painter: QPainter) -> None:
        """Marks that live in scene coordinates: halos, violations, chop box."""
        if not (self._halos or self._violations or isinstance(self._chop, QPointF)):
            return
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        for halo in self._halos:
            pen = QPen(halo.color, 1, Qt.PenStyle.DashLine)
            pen.setCosmetic(True)
            painter.setPen(pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRect(halo.rect)
        for violation in self._violations:
            pen = QPen(QColor(255, 60, 60), 2)
            pen.setCosmetic(True)
            painter.setPen(pen)
            painter.setBrush(QColor(255, 40, 40, 110))
            painter.drawRect(violation.region)
        if isinstance(self._chop, QPointF) and self._chopEnd is not None:
            pen = QPen(QColor(255, 255, 255), 1, Qt.PenStyle.DashLine)
            pen.setCosmetic(True)
            painter.setPen(pen)
            painter.setBrush(QColor(255, 255, 255, 36))
            painter.drawRect(QRectF(self._chop, self._chopEnd).normalized())
        painter.restore()

    def _drawReadouts(self, painter: QPainter) -> None:
        """Text and markers in viewport pixels (the painter is already reset)."""
        view = self.view
        metrics = painter.fontMetrics()
        for violation in self._violations[:12]:
            anchor = view.mapFromScene(violation.region.center())
            text = violation.text()
            box = QRectF(anchor.x() + 10, anchor.y() - metrics.height() - 6,
                         metrics.horizontalAdvance(text) + 12, metrics.height() + 6)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(120, 12, 12, 230))
            painter.drawRoundedRect(box, 3, 3)
            painter.setPen(QColor(255, 235, 235))
            painter.drawText(box, Qt.AlignmentFlag.AlignCenter, text)
        lines = []
        if lrc.mode() != lrc.OFF:
            lines.append(f"Rules: {lrc.MODES[lrc.mode()]}")
        if self._reference is not None:
            spot = view.mapFromScene(QPointF(self._reference))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(QColor(255, 210, 60), 1.4))
            painter.drawEllipse(QPointF(spot), 6, 6)
            painter.drawLine(spot.x() - 11, spot.y(), spot.x() + 11, spot.y())
            painter.drawLine(spot.x(), spot.y() - 11, spot.x(), spot.y() + 11)
            here = self._sceneCursor()
            dx = self._units(here.x() - self._reference.x())
            dy = self._units(here.y() - self._reference.y())
            lines.append(f"From reference: dX {dx:.3f}  dY {dy:.3f}  "
                         f"D {(dx * dx + dy * dy) ** 0.5:.3f} µm")
        y = 10
        for text in lines:
            box = QRectF(10, y, metrics.horizontalAdvance(text) + 14, metrics.height() + 6)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(10, 10, 12, 200))
            painter.drawRoundedRect(box, 3, 3)
            painter.setPen(QColor(215, 215, 222))
            painter.drawText(box, Qt.AlignmentFlag.AlignCenter, text)
            y += box.height() + 4

    def drawForeground(self, painter: QPainter) -> None:
        if self._rendering:
            return  # the overlays are not part of their own source image
        area = self._viewportRect()
        self._drawSceneMarks(painter)
        painter.save()
        painter.resetTransform()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        self._drawReadouts(painter)
        if self._minimapUsable():
            if self._minimap is None or self._minimapStale:
                if not self._refresh.isActive():
                    self._refresh.start()
            if self._minimap is not None:
                box = self._minimapRect()
                painter.drawImage(QRectF(box), self._minimap)
                painter.setPen(QPen(QColor(150, 150, 160), 1))
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawRect(box)
                drawn = self._imageRectIn(box)
                source = self._minimapSource
                visible = self.view.mapToScene(area).boundingRect()
                scale = drawn.width() / source.width()
                above = (source.bottom() - visible.bottom()
                         if yUp(self.view.scene()) else visible.y() - source.y())
                marker = QRectF(drawn.x() + (visible.x() - source.x()) * scale,
                                drawn.y() + above * scale,
                                visible.width() * scale, visible.height() * scale)
                marker = marker.intersected(QRectF(box))
                if not marker.isEmpty():
                    painter.setPen(QPen(QColor(255, 255, 255), 1.4))
                    painter.setBrush(QColor(255, 255, 255, 28))
                    painter.drawRect(marker)
        if self.showMagnifier and self._lens is not None and self._lensAt is not None:
            radius = self.LENS_RADIUS
            center = QPoint(self._cursorPos or self._lensAt)
            # keep the lens beside the cursor and inside the canvas
            offset = QPoint(radius + 24, -(radius + 24))
            if center.x() + offset.x() + radius > area.right():
                offset.setX(-(radius + 24))
            if center.y() + offset.y() - radius < area.top():
                offset.setY(radius + 24)
            lensCenter = center + offset
            lensRect = QRectF(lensCenter.x() - radius, lensCenter.y() - radius,
                              radius * 2, radius * 2)
            clip = QPainterPath()
            clip.addEllipse(lensRect)
            painter.save()
            painter.setClipPath(clip)
            painter.drawImage(lensRect, self._lens)
            painter.restore()
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(QColor(230, 230, 235), 1.6))
            painter.drawEllipse(lensRect)
            painter.setPen(QPen(QColor(255, 255, 255, 150), 1))
            painter.drawLine(QPointF(lensCenter.x() - 9, lensCenter.y()),
                             QPointF(lensCenter.x() + 9, lensCenter.y()))
            painter.drawLine(QPointF(lensCenter.x(), lensCenter.y() - 9),
                             QPointF(lensCenter.x(), lensCenter.y() + 9))
        painter.restore()
