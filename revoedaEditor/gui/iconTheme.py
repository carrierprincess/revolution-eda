# SPDX-License-Identifier: MPL-2.0
#
# RevoEDA — Independent fork of Revolution EDA
# Copyright (c) 2026 carrierprincess

"""Vector icons for actions.

Maps an action (by its text, else by the bitmap icon it was created with) to a
Lucide SVG in ``revoedaEditor/resources/lucide`` and renders it in a given
color at several sizes, so icons stay sharp at any display scale and follow
the light or dark palette.
"""

from pathlib import Path

from PySide6.QtCore import QByteArray, QDir, QRectF, QSize, Qt
from PySide6.QtGui import QAction, QColor, QIcon, QImage, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

ICON_DIR = Path(__file__).resolve().parent.parent / "resources" / "lucide"
RENDER_SIZES = (16, 20, 24, 32, 40, 48, 64)

# action text (lower case, without '&' and trailing dots) -> Lucide icon
BY_TEXT = {
    "open project": "folder-open",
    "library": "library",
    "library browser": "library",
    "library editor": "library-big",
    "run sim": "play",
    "testbench": "play",
    "waveforms": "activity",
    "tile windows": "columns-2",
    "cascade windows": "layers",
    "tabbed workspace view": "panel-top",
    "create symbol": "component",
    "forward": "arrow-right",
    "back": "arrow-left",
    "home": "house",
    "reload": "refresh-cw",
    "redraw": "refresh-cw",
    "update": "refresh-cw",
    "update library": "refresh-cw",
    "update design": "refresh-ccw",
    "update library refs": "link",
    "rotate": "rotate-cw",
    "redo": "redo-2",
    "undo": "undo-2",
    "move": "move",
    "constrained move": "move",
    "move origin": "locate-fixed",
    "move by": "move-diagonal",
    "go down": "arrow-down-to-line",
    "go up": "arrow-up-from-line",
    "create instance": "package-plus",
    "find": "search",
    "replace": "replace",
    "paste": "clipboard-paste",
    "cut": "scissors",
    "cut item": "scissors",
    "copy": "copy",
    "yank": "clipboard-copy",
    "create/open lib": "folder-plus",
    "close lib": "folder-minus",
    "save": "save",
    "save as": "save-all",
    "save pattern": "save",
    "new cell": "file-plus",
    "create new cellview": "file-plus-2",
    "open cellview": "folder-open",
    "open": "folder-open",
    "load": "folder-open",
    "help": "circle-help",
    "license": "scale",
    "about": "info",
    "check-save": "file-check",
    "check cellview": "circle-check",
    "quit": "log-out",
    "exit": "log-out",
    "close window": "x",
    "set layers visible": "eye",
    "set layers invisible": "eye-off",
    "set layers selectable": "mouse-pointer-click",
    "set layers unselectable": "mouse-pointer-ban",
    "show used layers only": "list-filter",
    "remove select filters": "filter-x",
    "stretch": "scaling",
    "scale": "scaling",
    "display config": "grid-3x3",
    "pan/zoom config": "scan",
    "selection config": "square-mouse-pointer",
    "export": "image-down",
    "export as image": "image-down",
    "horizontal flip": "flip-horizontal",
    "vertical flip": "flip-vertical",
    "create via": "circle-dot",
    "create rectangle": "square",
    "create circle": "circle",
    "create line": "slash",
    "create net": "waypoints",
    "create path": "route",
    "create polygon": "pentagon",
    "create arc": "spline",
    "create bus": "cable",
    "create pin": "pin",
    "create text": "type",
    "create label": "tag",
    "net name": "text-cursor-input",
    "align items": "align-center-horizontal",
    "ignore": "circle-minus",
    "select all": "box-select",
    "unselect all": "square-dashed",
    "select nets": "waypoints",
    "select wires": "waypoints",
    "select pins": "pin",
    "select devices": "cpu",
    "select text": "text-select",
    "clear": "eraser",
    "delete": "trash-2",
    "delete cell": "trash-2",
    "delete cellview": "trash-2",
    "print": "printer",
    "print preview": "file-search",
    "cellview properties": "settings-2",
    "object properties": "sliders-horizontal",
    "view errors": "triangle-alert",
    "delete errors": "list-x",
    "options": "settings",
    "add ruler": "ruler",
    "delete rulers": "pencil-ruler",
    "create netlist": "file-code",
    "fit to window": "maximize",
    "pan view": "hand",
    "zoom in": "zoom-in",
    "zoom out": "zoom-out",
}

# original bitmap icon name -> Lucide icon, for actions whose text is not listed
BY_BITMAP = {
    "application-block": "component", "application-dialog": "library-big",
    "application-run": "play", "application-wave": "activity",
    "arrow": "arrow-right", "arrow-180": "arrow-left",
    "arrow-circle": "refresh-cw", "arrow-circle-225": "redo-2",
    "arrow-circle-315-left": "undo-2", "arrow-continue": "link",
    "arrow-move": "move", "arrow-skip": "locate-fixed",
    "arrow-step": "arrow-down-to-line", "arrow-step-out": "arrow-up-from-line",
    "arrow-transition": "move-diagonal", "block--plus": "package-plus",
    "blue-document-attribute-s": "file-text", "blue-document-node": "file-code",
    "books-stack": "library", "cheque--plus": "text-select",
    "clipboard--pencil": "search", "clipboard-paste": "clipboard-paste",
    "clipboard-search-result": "replace", "cutter": "scissors",
    "database--pencil": "library", "database--plus": "folder-plus",
    "database-delete": "folder-minus", "document": "save",
    "document--pencil": "file-plus-2", "document--plus": "file-plus",
    "document-arrow": "circle-help", "document-copy": "copy",
    "document-import": "file-down", "document-task": "file-check",
    "document-text": "file-text", "document-xaml": "refresh-ccw",
    "external": "log-out", "eye": "eye", "eye-close": "eye-off",
    "fill": "scaling", "grid-snap-dot": "grid-3x3", "home": "house",
    "image-export": "image-down", "information": "info",
    "layer-flip": "flip-horizontal", "layer-flip-vertical": "flip-vertical",
    "layer-mask": "circle-dot", "layer-shape": "square",
    "layer-shape-ellipse": "circle", "layer-shape-line": "slash",
    "layer-shape-polygon": "pentagon", "layer-shape-polyline": "spline",
    "layers-alignment-middle": "align-center-horizontal", "lock": "lock",
    "minus-circle": "circle-minus", "node": "square-dashed",
    "node-delete": "trash-2", "node-design": "text-cursor-input",
    "node-insert": "clipboard-copy", "node-select-all": "box-select",
    "pencil": "mouse-pointer-click", "pencil--plus": "waypoints",
    "pencil-prohibition": "mouse-pointer-ban", "pin": "pin",
    "pin--plus": "pin", "printer--arrow": "printer",
    "property": "settings-2", "property-blue": "sliders-horizontal",
    "report--exclamation": "triangle-alert", "report--minus": "list-x",
    "resource-monitor": "settings", "ruler": "ruler",
    "ruler--minus": "pencil-ruler", "script-text": "file-code",
    "selection-resize": "scan", "sticky-note-text": "type",
    "table": "table", "tag-label-yellow": "tag", "target": "cpu",
    "ui-check-box": "circle-check", "zone": "maximize", "zone--arrow": "hand",
    "zone-resize": "zoom-in", "zone-resize-actual": "zoom-out",
    "zone-select": "square-mouse-pointer",
}

# Color families, shared by toolbars, the library tree and the tabs:
#   blue   files and schematics        green  creating things, symbols
#   orange selecting, layouts          purple simulation, netlists
#   cyan   viewing and navigating      amber  checks, measuring, libraries
#   red    deleting                    (anything else uses the text color)
COLORS = {  # family -> (on a dark background, on a light background)
    "blue": ("#6cb6ff", "#0969da"),
    "green": ("#56d364", "#1a7f37"),
    "orange": ("#ffa657", "#bc4c00"),
    "purple": ("#d2a8ff", "#8250df"),
    "cyan": ("#39c5cf", "#1b7c83"),
    "amber": ("#e3b341", "#9a6700"),
    "red": ("#ff7b72", "#cf222e"),
}

FAMILY_BY_TEXT_PREFIX = (
    ("create ", "green"),
    ("select", "orange"), ("unselect", "orange"), ("remove select", "orange"),
    ("delete", "red"), ("clear", "red"), ("close lib", "red"),
)

FAMILY_BY_ICON = {
    "blue": ("save", "save-all", "folder-open", "folder-plus", "file-plus",
             "file-plus-2", "file-down", "printer", "file-search",
             "image-down", "file-text"),
    "green": ("component", "package-plus", "tag", "type", "pin"),
    "orange": ("mouse-pointer-click", "mouse-pointer-ban", "box-select",
               "square-dashed", "square-mouse-pointer", "text-select", "cpu",
               "filter-x"),
    "purple": ("play", "activity", "file-code"),
    "cyan": ("zoom-in", "zoom-out", "maximize", "hand", "scan", "grid-3x3",
             "eye", "eye-off", "refresh-cw", "refresh-ccw", "arrow-left",
             "arrow-right", "house", "arrow-down-to-line",
             "arrow-up-from-line", "columns-2", "panel-top", "layers",
             "list-filter"),
    "amber": ("circle-check", "file-check", "triangle-alert", "library",
              "library-big", "ruler", "pencil-ruler"),
    "red": ("trash-2", "eraser", "folder-minus", "list-x", "x",
            "circle-minus"),
}
_FAMILY_OF_ICON = {icon: family for family, icons in FAMILY_BY_ICON.items()
                   for icon in icons}

# library tree / tab icons: kind or view type -> (Lucide icon, color family)
ITEM_ICONS = {
    "library": ("library", "amber"),
    "cell": ("box", None),
}
VIEW_ICONS = {
    "schematic": ("circuit-board", "blue"),
    "symbol": ("component", "green"),
    "layout": ("layout-grid", "orange"),
    "pcell": ("puzzle", "orange"),
    "config": ("file-cog", None),
    "veriloga": ("file-code", "purple"),
    "spice": ("file-code", "purple"),
    "spectre": ("file-code", "purple"),
    "vacask": ("file-code", "purple"),
    "spef": ("file-code", "purple"),
    "revbench": ("activity", "purple"),
    "dcspec": ("table", "amber"),
}
DEFAULT_VIEW_ICON = ("file", None)

_iconCache: dict = {}
_bitmapNames: dict | None = None


def _textKey(text: str) -> str:
    text = text.replace("&", "").split("(")[0]
    return text.strip().rstrip(".").strip().lower()


def _imageKey(icon: QIcon) -> bytes:
    image = icon.pixmap(QSize(16, 16)).toImage().convertToFormat(
        QImage.Format.Format_ARGB32)
    return bytes(image.constBits())


def _bitmapNameFor(icon: QIcon) -> str | None:
    """Name of the bundled bitmap icon that ``icon`` was created from."""
    global _bitmapNames
    if _bitmapNames is None:
        _bitmapNames = {}
        for fileName in QDir(":/icons").entryList():
            if fileName.endswith(".png"):
                _bitmapNames[_imageKey(QIcon(f":/icons/{fileName}"))] = fileName[:-4]
    return _bitmapNames.get(_imageKey(icon))


def vectorIcon(name: str, color: QColor) -> QIcon | None:
    """Lucide icon ``name`` drawn in ``color``; None if it is not bundled."""
    key = (name, color.rgba())
    if key in _iconCache:
        return _iconCache[key]
    path = ICON_DIR / f"{name}.svg"
    icon = None
    if path.is_file():
        svg = path.read_text(encoding="utf-8").replace(
            "currentColor", color.name())
        renderer = QSvgRenderer(QByteArray(svg.encode("utf-8")))
        if renderer.isValid():
            icon = QIcon()
            for size in RENDER_SIZES:
                pixmap = QPixmap(size, size)
                pixmap.fill(Qt.GlobalColor.transparent)
                painter = QPainter(pixmap)
                painter.setRenderHint(QPainter.RenderHint.Antialiasing)
                renderer.render(painter, QRectF(0, 0, size, size))
                painter.end()
                icon.addPixmap(pixmap)
    _iconCache[key] = icon
    return icon


def familyColor(family: str | None, textColor: QColor) -> QColor:
    """Color of a family for the palette that ``textColor`` belongs to."""
    if family not in COLORS:
        return textColor
    onDark, onLight = COLORS[family]
    return QColor(onDark if textColor.lightness() > 127 else onLight)


def itemIcon(kind: str | None, viewType: str | None,
             textColor: QColor) -> QIcon | None:
    """Icon for a library, cell or cellview in the tree and on tabs."""
    if kind == "view":
        name, family = VIEW_ICONS.get(viewType, DEFAULT_VIEW_ICON)
    elif kind in ITEM_ICONS:
        name, family = ITEM_ICONS[kind]
    else:
        return None
    return vectorIcon(name, familyColor(family, textColor))


def vectorIconForAction(action: QAction, baseIcon: QIcon,
                        color: QColor) -> QIcon | None:
    """Vector replacement for an action's icon, or None to leave it alone.

    ``baseIcon`` is the icon the action was created with; ``color`` is the
    palette's text color, used for icons outside the color families."""
    key = _textKey(action.iconText() or "")
    name = BY_TEXT.get(key)
    if name is None:
        key = _textKey(action.text())
        name = BY_TEXT.get(key)
    if name is None:
        if baseIcon.isNull():
            return None
        name = BY_BITMAP.get(_bitmapNameFor(baseIcon) or "")
    if not name:
        return None
    family = next((fam for prefix, fam in FAMILY_BY_TEXT_PREFIX
                   if key.startswith(prefix)), None)
    if family is None:
        family = _FAMILY_OF_ICON.get(name)
    return vectorIcon(name, familyColor(family, color))
