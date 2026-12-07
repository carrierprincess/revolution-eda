"""The layer look, label export size, and overlays that draw the scene a second time."""

from pathlib import Path

from PySide6.QtCore import QPoint, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtWidgets import QApplication, QGraphicsView, QStyleOptionGraphicsItem

from defaultPDK.layoutLayers import m1layer_txt, odLayer_drw
from revoedaEditor.common import layoutShapes as lshp
from revoedaEditor.fileio.exportGDS import gdsExporter
from revoedaEditor.gui.layoutWorkbench import layoutWorkbench
from revoedaEditor.tests.sceneTestUtils import makeLayoutScene

_app = QApplication.instance() or QApplication([])
_alive = []  # scenes, their items and their views live for the whole run
FAR = lshp.layoutInstance._lodThreshold / 4  # zoomed out past where placed cells collapse to a box


def _image():
    image = QImage(8, 8, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(QColor(0, 0, 0))
    return image


def _viewPaint(instance, pixelsPerUnit):
    """What the editor's view does: paint the placed cell at the view's zoom."""
    image = _image()
    painter = QPainter(image)
    painter.scale(pixelsPerUnit, pixelsPerUnit)
    try:
        lshp.layoutInstance.paint(instance, painter, QStyleOptionGraphicsItem(), None)
    finally:
        painter.end()


def _overlayPaint(scene, pixelsPerUnit):
    """What the overview and magnifier do: draw the whole scene at their own zoom."""
    image = _image()
    painter = QPainter(image)
    side = image.width() / pixelsPerUnit
    try:
        layoutWorkbench._renderPassive(scene, painter, QRectF(0, 0, 8, 8), QRectF(0, 0, side, side))
    finally:
        painter.end()


def _placedCell(scene):
    rect = lshp.layoutRect(QPointF(0, 0), QPointF(1000, 1000), odLayer_drw)
    instance = lshp.layoutInstance([rect])
    instance.libraryName, instance.cellName, instance.viewName = "library", "child", "layout"
    instance.instanceName = "I1"
    scene.addItem(instance)
    _alive.extend((scene, instance, rect, QGraphicsView(scene)))  # shapes ask their view for its zoom
    return instance, rect


def test_overlay_drawn_far_out_does_not_hide_cell_contents():
    scene = makeLayoutScene()
    instance, rect = _placedCell(scene)
    _viewPaint(instance, 1.0)
    assert rect.isVisible() and not instance._childrenHidden

    _overlayPaint(scene, FAR)

    assert rect.isVisible() and not instance._childrenHidden


def test_view_drawn_far_out_still_collapses_the_cell():
    scene = makeLayoutScene()
    instance, rect = _placedCell(scene)
    _viewPaint(instance, 1.0)

    _viewPaint(instance, FAR)

    assert instance._childrenHidden and not rect.isVisible()


def test_overlay_drawn_close_does_not_open_a_collapsed_cell():
    scene = makeLayoutScene()
    instance, rect = _placedCell(scene)
    _viewPaint(instance, FAR)
    assert instance._childrenHidden

    _overlayPaint(scene, 1.0)

    assert instance._childrenHidden and not rect.isVisible()
    assert scene.passiveRender is False


def test_exported_label_has_a_text_height(tmp_path):
    label = lshp.layoutLabel(QPoint(50, 50), "vss", "Arial", "Regular",
                             "12", "Left", "R0", m1layer_txt)

    library = gdsExporter("labelled", [label], Path(tmp_path / "labelled.gds"))._buildLibrary()

    (text,) = library["labelled"].labels
    assert text.magnification == 120.0


def test_exported_label_without_a_usable_height_still_gets_one(tmp_path):
    label = lshp.layoutLabel(QPoint(50, 50), "vss", "Arial", "Regular",
                             "12", "Left", "R0", m1layer_txt)
    label._fontHeight = ""

    library = gdsExporter("labelled", [label], Path(tmp_path / "labelled.gds"))._buildLibrary()

    (text,) = library["labelled"].labels
    assert text.magnification > 0


def test_fill_pattern_comes_from_the_texture_name():
    cache = lshp.textureCache
    color = QColor(59, 130, 246)

    for pattern in cache.MASK_PATTERNS:
        assert cache.patternOf(f"stipples/{pattern}.txt", color) == pattern
    assert cache.patternOf("stipples/stipple3.txt", color) in ("rising", "falling", "cross", "dots")
    assert cache.patternOf("stipples/stipple3.txt", color) == cache.patternOf("stipples/stipple3.txt", color)


def test_outline_layers_are_fainter_than_filled_ones():
    cache = lshp.textureCache
    color = QColor(234, 179, 8)

    def tint(pattern):
        image = cache.createImage(f"stipples/{pattern}.txt", color)
        image = image.toImage() if hasattr(image, "toImage") else image
        return min(image.pixelColor(x, y).alpha() for x in range(image.width()) for y in range(image.height()))

    assert 0 < tint("outline") < tint("rising") < tint("cut")


def test_shapes_follow_the_mouse_only_in_a_move_mode():
    scene = makeLayoutScene()
    instance, rect = _placedCell(scene)
    loose = lshp.layoutRect(QPointF(0, 0), QPointF(100, 100), odLayer_drw)
    scene.addItem(loose)
    _alive.append(loose)

    scene.editModes.setMode("selectItem")
    assert not loose._moveArmed()
    scene.editModes.setMode("zoomView")
    assert not loose._moveArmed()
    scene.editModes.setMode("moveItem")
    assert loose._moveArmed()
    scene.editModes.setMode("selectItem")


def test_canvas_tile_is_the_palette_tile_turned_over():
    cache = lshp.textureCache
    color = QColor(59, 130, 246)

    palette = cache.getCachedPixmap("stipples/rising.txt", color, forCanvas=False).toImage()
    canvas = cache.getCachedPixmap("stipples/rising.txt", color).toImage()

    assert canvas == palette.flipped(Qt.Orientation.Vertical)
    assert canvas != palette
