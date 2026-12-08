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

"""Fill: squares added to the empty parts of a layer so that it covers
enough of every density window.

Everything it needs comes from the kit's rule table: which layers have a
density rule and on which layer their fill is drawn, and the layer's own
smallest width, space and area, which size the squares and their distance
from one another and from what is drawn. It is a plain pattern made to
pass the kit's rules, not a foundry's own fill recipe.

Lengths are in nanometers, as in the rule checker.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import gdstk
import numpy as np

FILL_PURPOSES = ("fill", "filler")


@dataclass
class FillLayer:
    """A layer that takes fill, and the rules that shape it."""

    name: str  # the density layer in the table
    drawn: list  # layer keys that count toward the density and are not fill
    fillKey: str  # the layer key fill is drawn on
    width: float
    space: float
    area: float  # square nanometers
    window: float
    step: float
    low: float | None = None
    high: float | None = None

    @property
    def target(self) -> float:
        """The coverage to aim for: comfortably above the least allowed."""
        if self.low is None:
            return 0.0
        if self.high is None:
            return min(1.0, self.low + 0.05)
        return self.low + 0.4 * (self.high - self.low)


@dataclass
class FillResult:
    layer: FillLayer
    tile: float
    pitch: float
    keepAway: float
    squares: list = field(default_factory=list)  # (x0, y0, x1, y1)
    before: tuple = (0.0, 0.0)  # least and greatest coverage of a cell of the grid
    after: tuple = (0.0, 0.0)
    short: int = 0  # windows still under the least allowed
    over: int = 0  # windows over the most allowed


def fillLayers(table: dict) -> list[FillLayer]:
    """The layers of a rule table that have a density rule and a fill layer."""
    rules: dict = {}
    for check in table.get("checks", []):
        rules.setdefault((check.get("kind"), check.get("layer")), []).append(check)

    def least(kind: str, names: list) -> float:
        values = [float(c["value"]) for name in names for c in rules.get((kind, name), [])
                  if "value" in c]
        return max(values) if values else 0.0

    found = []
    for name, source in table.get("layers", {}).items():
        density = rules.get(("density", name))
        sources = source if isinstance(source, list) else [source]
        fillKeys = [key for key in sources if key.rsplit(".", 1)[-1] in FILL_PURPOSES]
        if not density or not fillKeys:
            continue
        fillKey = fillKeys[0]
        drawn = [key for key in sources if key not in fillKeys]
        # the rules of the drawn layer the fill belongs to shape the fill
        stem = fillKey.rsplit(".", 1)[0]
        base = [n for n, src in table.get("layers", {}).items()
                if isinstance(src, str) and src.rsplit(".", 1)[0] == stem and src != fillKey]
        width, space = least("width", base), least("space", base)
        if width <= 0 or space <= 0:
            continue  # nothing to size the squares from
        lows = [float(c["min"]) for c in density if c.get("min") is not None]
        highs = [float(c["max"]) for c in density if c.get("max") is not None]
        found.append(FillLayer(
            name=name, drawn=drawn, fillKey=fillKey, width=width * 1000.0, space=space * 1000.0,
            area=least("area", base) * 1e6, window=float(density[0]["window"]) * 1000.0,
            step=float(density[0]["step"]) * 1000.0,
            low=max(lows) if lows else None, high=min(highs) if highs else None))
    return found


def _grid(table: dict) -> float:
    values = [float(c["value"]) for c in table.get("checks", [])
              if c.get("kind") == "grid" and "value" in c]
    return (max(values) if values else 0.005) * 1000.0


def _up(value: float, grid: float) -> float:
    return math.ceil(value / grid - 1e-9) * grid


def _cells(low: float, high: float, step: float) -> list:
    count = max(1, int(math.ceil((high - low) / step - 1e-9)))
    return [(low + k * step, min(high, low + (k + 1) * step)) for k in range(count)]


def _coverage(polys: list, columns: list, rows: list) -> np.ndarray:
    """The area of the polygons in each cell of a grid, ``[column][row]``."""
    area = np.zeros((len(columns), len(rows)))
    if not polys:
        return area
    xcuts = [c[0] for c in columns[1:]]
    ycuts = [r[0] for r in rows[1:]]
    strips = gdstk.slice(polys, xcuts, "x", precision=1e-3) if xcuts else [polys]
    for i, strip in enumerate(strips):
        if not strip:
            continue
        pieces = gdstk.slice(strip, ycuts, "y", precision=1e-3) if ycuts else [strip]
        for j, piece in enumerate(pieces):
            area[i, j] = sum(abs(p.area()) for p in piece)
    return area


def _windows(values: np.ndarray, span: int) -> np.ndarray:
    """The mean of every ``span`` by ``span`` block of cells."""
    nx, ny = max(1, values.shape[0] - span + 1), max(1, values.shape[1] - span + 1)
    sx, sy = min(span, values.shape[0]), min(span, values.shape[1])
    total = np.zeros((values.shape[0] + 1, values.shape[1] + 1))
    total[1:, 1:] = values.cumsum(0).cumsum(1)
    return (total[sx:sx + nx, sy:sy + ny] - total[:nx, sy:sy + ny]
            - total[sx:sx + nx, :ny] + total[:nx, :ny]) / (sx * sy)


def _cellSlack(slack: np.ndarray, shape: tuple, sx: int, sy: int) -> np.ndarray:
    """For each cell, the least slack of the windows it lies in."""
    least = np.full(shape, np.inf)
    nx, ny = slack.shape
    for dx in range(sx):
        for dy in range(sy):
            part = least[dx:dx + nx, dy:dy + ny]
            np.minimum(part, slack, out=part)
    return least


def planned(drawn: np.ndarray, layer: FillLayer, span: int, most: float = 1.0) -> np.ndarray:
    """How much of each cell to cover with fill.

    Every cell is first brought up to the target. The rule is on windows
    of several cells, so beside a large solid area that can be too much:
    fill is taken back out of the cells of a window that would come out
    over the most allowed, and put into cells further off, where there is
    room, when that leaves a window under the least allowed. ``most`` is
    the densest the squares can be packed.
    """
    extra = np.maximum(layer.target - drawn, 0.0)
    if layer.high is None:
        return extra
    low = (layer.low or 0.0) + 0.02
    limit = layer.high - 0.02
    room = np.maximum(np.minimum(limit, most * (1.0 - drawn) + drawn) - drawn, 0.0)
    sx, sy = min(span, drawn.shape[0]), min(span, drawn.shape[1])
    hopeless = np.zeros(_windows(drawn, span).shape, dtype=bool)
    for _ in range(400):
        seen = _windows(drawn + extra, span)
        over = np.where(hopeless, 0.0, seen - limit)
        if over.max() > 1e-9:
            i, j = np.unravel_index(int(np.argmax(over)), over.shape)
            block = extra[i:i + sx, j:j + sy]
            if block.sum() <= 1e-12:
                # what is drawn is too dense by itself: fill cannot help this window
                hopeless[i, j] = True
                continue
            extra[i:i + sx, j:j + sy] = block * max(0.0, 1.0 - over[i, j] * sx * sy / block.sum())
            continue
        under = low - seen
        if under.max() <= 1e-9:
            break
        i, j = np.unravel_index(int(np.argmax(under)), under.shape)
        # a cell may take more only as far as every window it lies in allows
        slack = _cellSlack(np.where(hopeless, np.inf, limit - seen), drawn.shape,
                           sx, sy)[i:i + sx, j:j + sy]
        spare = np.minimum(room[i:i + sx, j:j + sy] - extra[i:i + sx, j:j + sy], slack)
        spare = np.maximum(spare, 0.0)
        if spare.sum() <= 1e-9:
            break
        extra[i:i + sx, j:j + sy] += spare * min(1.0, under[i, j] * sx * sy / spare.sum())
    return extra


def fill(table: dict, shapes: dict, extent: tuple | None = None, only: set | None = None,
         tile: float | None = None, gap: float | None = None,
         keepAway: float | None = None, progress=None) -> list[FillResult]:
    """Squares of fill for every layer of the table that needs them.

    ``shapes`` are the layout's polygons by layer key, as the rule checker
    takes them. ``extent`` is the box to fill, by default the box around
    everything drawn. ``tile``, ``gap`` and ``keepAway`` override the sizes
    worked out from the rules, for every layer.
    """
    if extent is None:
        boxes = [p.bounding_box() for polys in shapes.values() for p in polys]
        if not boxes:
            return []
        extent = (min(b[0][0] for b in boxes), min(b[0][1] for b in boxes),
                  max(b[1][0] for b in boxes), max(b[1][1] for b in boxes))
    x0, y0, x1, y1 = extent
    grid = _grid(table)
    results = []
    layers = [layer for layer in fillLayers(table) if only is None or layer.name in only]
    for index, layer in enumerate(layers):
        if progress is not None:
            progress(index, len(layers), f"Filling {layer.name}")
        side = _up(tile if tile is not None
                   else max(10.0 * layer.width, 2.0 * math.sqrt(layer.area)), grid)
        between = _up(gap if gap is not None else max(layer.space, side / 4.0), grid)
        away = _up(keepAway if keepAway is not None else 3.0 * layer.space, grid)
        pitch = side + between
        result = FillResult(layer=layer, tile=side, pitch=pitch, keepAway=away)
        results.append(result)

        drawn = [p for key in layer.drawn for p in shapes.get(key, [])]
        existing = list(shapes.get(layer.fillKey, []))
        columns, rows = _cells(x0, x1, layer.step), _cells(y0, y1, layer.step)
        cellArea = np.array([[(c[1] - c[0]) * (r[1] - r[0]) for r in rows] for c in columns])
        merged = gdstk.boolean(drawn + existing, [], "or", precision=1e-3) if drawn or existing else []
        covered = _coverage(merged, columns, rows)
        density = covered / cellArea
        result.before = (float(density.min()), float(density.max()))

        # a square whose center keeps this far from anything is clear of it
        # by the keep-away distance, whatever the angle of its edges
        reach = away + side * math.sqrt(0.5)
        blocked = gdstk.offset(merged, reach, join="miter", precision=1e-3) if merged else []
        half = side / 2.0
        added = np.zeros_like(covered)
        span = max(1, int(round(layer.window / layer.step)))
        extra = planned(density, layer, span, most=(side / pitch) ** 2)
        for i, (cx0, cx1) in enumerate(columns):
            for j, (cy0, cy1) in enumerate(rows):
                wanted = extra[i, j] * cellArea[i, j]
                if wanted <= 0:
                    continue
                # centers on one lattice for the whole layout, so squares of
                # neighboring cells keep their distance from each other
                first = math.ceil((max(cx0, x0 + away + half) - x0) / pitch - 1e-9)
                last = math.floor((min(cx1, x1 - away - half) - x0) / pitch - 1e-9)
                bottom = math.ceil((max(cy0, y0 + away + half) - y0) / pitch - 1e-9)
                top = math.floor((min(cy1, y1 - away - half) - y0) / pitch - 1e-9)
                # a center on a cell's far edge belongs to the next cell
                xs = [x0 + k * pitch for k in range(first, last + 1)
                      if x0 + k * pitch < cx1 or cx1 >= x1]
                ys = [y0 + k * pitch for k in range(bottom, top + 1)
                      if y0 + k * pitch < cy1 or cy1 >= y1]
                if not xs or not ys:
                    continue
                centers = [(x, y) for y in ys for x in xs]
                if blocked:
                    hit = gdstk.inside(centers, blocked)
                    centers = [c for c, inside in zip(centers, hit) if not inside]
                need = int(math.ceil(wanted / (side * side)))
                if need < len(centers):
                    # thin evenly instead of leaving one corner bare
                    total = len(centers)
                    centers = [c for k, c in enumerate(centers)
                               if (k + 1) * need // total > k * need // total]
                for x, y in centers:
                    result.squares.append((x - half, y - half, x + half, y + half))
                added[i, j] = len(centers) * side * side
        after = (covered + added) / cellArea
        result.after = (float(after.min()), float(after.max()))
        if x1 - x0 < layer.window or y1 - y0 < layer.window:
            continue  # smaller than one window: filled toward the target, but the rule does not apply
        # the rule is on windows, so that is what is counted
        seen = _windows(after, span)
        result.short = int(np.sum(seen < layer.low - 1e-9)) if layer.low is not None else 0
        result.over = int(np.sum(seen > layer.high + 1e-9)) if layer.high is not None else 0
    if progress is not None:
        progress(len(layers), len(layers), "Fill done")
    return results
