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

"""Checks and fill from the command line, with no window: design rules, a
layout against a netlist, and density fill.

    revoeda drc LAYOUT [--top CELL] [--pdk DIR] [--rule NAME ...] [--report FILE]
    revoeda lvs LAYOUT NETLIST [--top CELL] [--pdk DIR] [--report FILE]
    revoeda fill LAYOUT --output FILE [--top CELL] [--pdk DIR] [--layer NAME ...]

The layout is a GDS or OASIS file. The rules and the device extraction
table are the kit's own, the same ones the layout editor runs. The exit
status is 0 when the layout is clean, matches, or was filled to within its
density rules, 1 when not, and 2 when the command could not be run.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

COMMANDS = ("drc", "lvs", "fill")
DRC_TABLE = Path("rules") / "drc_checks.json"
LVS_TABLE = Path("rules") / "lvs_extract.json"


class CheckError(Exception):
    """The check could not be run; the text says why."""


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="revoeda", description="Run a check on a layout file without opening a window.")
    commands = parser.add_subparsers(dest="command", required=True)

    def common(sub):
        sub.add_argument("layout", type=Path, help="GDS or OASIS file")
        sub.add_argument("--top", help="cell to check (default: the file's top cell)")
        sub.add_argument("--pdk", type=Path,
                         help="kit folder (default: REVOEDA_PDK_PATH)")
        sub.add_argument("--report", type=Path, help="also write the result as JSON here")
        sub.add_argument("--quiet", action="store_true", help="print the verdict line only")

    drc = commands.add_parser("drc", help="check a layout against the kit's design rules")
    common(drc)
    drc.add_argument("--rule", action="append", default=[],
                     help="run only this rule (may be given more than once)")
    drc.add_argument("--limit", type=int, default=10,
                     help="places to list for each rule (default 10; 0 for all)")
    lvs = commands.add_parser("lvs", help="compare a layout with a netlist")
    common(lvs)
    lvs.add_argument("netlist", type=Path, help="SPICE netlist to compare with")
    lvs.add_argument("--subckt", help="sub-circuit to compare (default: the cell's name)")
    fill = commands.add_parser(
        "fill", help="add fill squares so every layer meets the kit's density rules")
    common(fill)
    fill.add_argument("--output", "-o", type=Path, required=True,
                      help="GDS file to write: the layout with its fill in a cell of its own")
    fill.add_argument("--layer", action="append", default=[],
                      help="fill only this density layer (may be given more than once)")
    fill.add_argument("--tile", type=float, help="side of a fill square in micrometers")
    fill.add_argument("--gap", type=float, help="space between fill squares in micrometers")
    fill.add_argument("--keep-away", type=float, dest="keepAway",
                      help="distance from fill to anything drawn, in micrometers")
    return parser


def _kit(folder: Path | None) -> Path:
    """Point the session at a kit and return its folder."""
    if folder is not None:
        if not folder.is_dir():
            raise CheckError(f"There is no kit folder at {folder}.")
        os.environ["REVOEDA_PDK_PATH"] = str(folder.resolve())
    elif not os.environ.get("REVOEDA_PDK_PATH"):
        raise CheckError("Name the kit with --pdk, or set REVOEDA_PDK_PATH.")
    from revoedaEditor.backend.pdkLoader import _get_pdk_path
    return _get_pdk_path()


def _layerNames() -> dict:
    from revoedaEditor.backend.pdkLoader import importPDKModule
    layers = importPDKModule("layoutLayers")
    names: dict = {}
    for layer in getattr(layers, "pdkAllLayers", []):
        names.setdefault((layer.gdsLayer, layer.datatype), f"{layer.name}.{layer.purpose}")
    if not names:
        raise CheckError("The kit lists no layout layers.")
    return names


def _library(path: Path, top: str | None):
    """The file as a library, and the name of the cell to check."""
    import revoedaEditor.fileio.layoutFile as layoutFile
    if not path.is_file():
        raise CheckError(f"There is no layout file at {path}.")
    try:
        lib = layoutFile.readLayout(path)
    except Exception as error:  # noqa: BLE001 - whatever the reader could not take
        raise CheckError(f"{path} could not be read as a layout: {error}") from error
    tops = lib.top_level()
    if not tops:
        raise CheckError(f"{path} holds no cells.")
    if top is None:
        if len(tops) > 1:
            names = ", ".join(sorted(cell.name for cell in tops)[:8])
            raise CheckError(f"{path} has {len(tops)} top cells ({names}). Choose one with --top.")
        return lib, tops[0].name
    if not any(cell.name == top for cell in lib.cells):
        raise CheckError(f"{path} has no cell named {top}.")
    return lib, top


def _shapes(lib, top: str, names: dict, unknown: dict | None = None) -> dict:
    """Flattened polygons of a cell in nanometers by layer name.

    Shapes on layers the kit does not name are counted into ``unknown`` by
    ``(layer, datatype)``, so the caller can say what went unchecked."""
    import gdstk
    import numpy as np
    cell = next(c for c in lib.cells if c.name == top)
    scale = lib.unit / 1e-9
    shapes: dict = {}
    for poly in cell.get_polygons(apply_repetitions=True, include_paths=True, depth=None):
        key = names.get((poly.layer, poly.datatype))
        if key is not None:
            shapes.setdefault(key, []).append(
                gdstk.Polygon(np.asarray(poly.points, dtype=float) * scale))
        elif unknown is not None:
            pair = (poly.layer, poly.datatype)
            unknown[pair] = unknown.get(pair, 0) + 1
    return shapes


def unknownText(unknown: dict) -> str:
    """One line naming the shapes a check could not look at, or empty."""
    if not unknown:
        return ""
    total = sum(unknown.values())
    listed = ", ".join(f"{layer}/{datatype} ({count})" for (layer, datatype), count
                       in sorted(unknown.items(), key=lambda item: -item[1]))
    return (f"NOT CHECKED: {total} shape{'s' if total != 1 else ''} on "
            f"{len(unknown)} layer{'s' if len(unknown) != 1 else ''} this kit does not know: {listed}")


def _labels(lib, top: str, names: dict) -> list:
    """The cell's own text labels as ``(name, layer, x, y)`` in nanometers."""
    cell = next(c for c in lib.cells if c.name == top)
    scale = lib.unit / 1e-9
    found = []
    for label in cell.labels:
        key = names.get((label.layer, label.texttype))
        if key is not None and label.text:
            found.append((label.text, key, label.origin[0] * scale, label.origin[1] * scale))
    return found


def _write(report: Path | None, result: dict) -> None:
    if report is not None:
        report.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")


def runDrc(args, out) -> int:
    import revoedaEditor.common.drcEngine as drc
    kit = _kit(args.pdk)
    table = kit / DRC_TABLE
    if not table.is_file():
        raise CheckError(f"The kit at {kit} has no design rule table.")
    rules = drc.loadRuleTable(table)
    known = {check["rule"] for check in rules.get("checks", [])}
    unknown = [name for name in args.rule if name not in known]
    if unknown:
        raise CheckError(f"The kit has no rule named {', '.join(unknown)}.")
    lib, top = _library(args.layout, args.top)
    started = time.perf_counter()
    unknown: dict = {}
    shapes = _shapes(lib, top, _layerNames(), unknown)
    if unknown:
        print(unknownText(unknown), file=out)
    violations, checked = drc.runTable(rules, shapes, only=set(args.rule) or None)
    seconds = time.perf_counter() - started

    byRule: dict = {}
    for violation in violations:
        byRule.setdefault(violation.rule, []).append(violation)
    if not args.quiet:
        for rule in sorted(byRule, key=lambda name: (-len(byRule[name]), name)):
            found = byRule[rule]
            print(f"{rule}: {len(found)}  {found[0].text}", file=out)
            for violation in (found if args.limit <= 0 else found[:args.limit]):
                x0, y0, x1, y1 = (value / 1000.0 for value in violation.box)
                measured = ""
                if violation.value is not None and violation.limit is not None:
                    measured = f"  found {violation.value:.3f}, needs {violation.limit:g}"
                print(f"    ({x0:.3f}, {y0:.3f}) to ({x1:.3f}, {y1:.3f}) um{measured}", file=out)
            if 0 < args.limit < len(found):
                print(f"    and {len(found) - args.limit} more", file=out)
    verdict = "clean" if not violations else \
        f"{len(violations)} violation{'s' if len(violations) != 1 else ''} of " \
        f"{len(byRule)} rule{'s' if len(byRule) != 1 else ''}"
    if unknown:
        verdict += f", and {sum(unknown.values())} shapes on unknown layers not checked"
    print(f"DRC {top}: {verdict} ({len(checked)} rules checked, {seconds:.1f} s)", file=out)
    if unknown:
        print(unknownText(unknown), file=out)
    _write(args.report, {
        "check": "drc", "cell": top, "layout": str(args.layout), "clean": not violations,
        "unknownLayers": [{"layer": a, "datatype": b, "shapes": n}
                          for (a, b), n in sorted(unknown.items())],
        "rulesChecked": checked, "seconds": round(seconds, 3),
        "violations": [{"rule": v.rule, "text": v.text, "box_nm": list(v.box),
                        "value": v.value, "limit": v.limit} for v in violations]})
    return 1 if violations else 0


def runLvs(args, out) -> int:
    import revoedaEditor.common.lvsEngine as lvs
    kit = _kit(args.pdk)
    tablePath = kit / LVS_TABLE
    if not tablePath.is_file():
        raise CheckError(f"The kit at {kit} has no device extraction table.")
    if not args.netlist.is_file():
        raise CheckError(f"There is no netlist at {args.netlist}.")
    table = lvs.loadExtractTable(tablePath)
    lib, top = _library(args.layout, args.top)
    started = time.perf_counter()
    names = _layerNames()
    unknown: dict = {}
    layout = lvs.extract(table, _shapes(lib, top, names, unknown), _labels(lib, top, names))
    if unknown:
        print(unknownText(unknown), file=out)
    text = _withIncludes(args.netlist)
    subckt = args.subckt or top
    hasSubckt = any(line.split()[:2] == [".subckt", subckt.lower()]
                    for line in text.lower().splitlines())
    if args.subckt and not hasSubckt:
        raise CheckError(f"{args.netlist} has no sub-circuit named {args.subckt}.")
    netlist = lvs.parseNetlist(text, lvs.tableModels(table),
                               float(table.get("netlist_scale", 1.0)),
                               top=subckt if hasSubckt else None)
    result = lvs.compare(layout, netlist)
    seconds = time.perf_counter() - started
    if not args.quiet:
        for problem in result.problems:
            print(f"    {problem}", file=out)
    verdict = "match" if result.matched else "do not match"
    print(f"LVS {top}: layout and netlist {verdict}. {result.summary} ({seconds:.1f} s)", file=out)
    _write(args.report, {
        "check": "lvs", "cell": top, "layout": str(args.layout), "netlist": str(args.netlist),
        "matched": bool(result.matched), "summary": result.summary,
        "problems": [str(problem) for problem in result.problems],
        "seconds": round(seconds, 3)})
    return 0 if result.matched else 1


def runFill(args, out) -> int:
    import gdstk
    import revoedaEditor.fileio.layoutFile as layoutFile

    import revoedaEditor.common.drcEngine as drc
    import revoedaEditor.common.fillEngine as fillEngine
    kit = _kit(args.pdk)
    tablePath = kit / DRC_TABLE
    if not tablePath.is_file():
        raise CheckError(f"The kit at {kit} has no design rule table.")
    table = drc.loadRuleTable(tablePath)
    layers = fillEngine.fillLayers(table)
    if not layers:
        raise CheckError(f"The kit at {kit} has no density rules with a fill layer.")
    unknown = [name for name in args.layer if name not in {layer.name for layer in layers}]
    if unknown:
        raise CheckError(f"The kit has no fill for {', '.join(unknown)}. It has: "
                         + ", ".join(layer.name for layer in layers) + ".")
    lib, top = _library(args.layout, args.top)
    if any(cell.name == f"{top}_fill" for cell in lib.cells):
        raise CheckError(f"{args.layout} already has a cell named {top}_fill.")
    names = _layerNames()
    numbers = {key: pair for pair, key in names.items()}
    started = time.perf_counter()

    def nm(value):
        return None if value is None else value * 1000.0

    unknown: dict = {}
    results = fillEngine.fill(table, _shapes(lib, top, names, unknown), only=set(args.layer) or None,
                              tile=nm(args.tile), gap=nm(args.gap), keepAway=nm(args.keepAway))
    scale = 1e-9 / lib.unit
    fillCell = gdstk.Cell(f"{top}_fill")
    failing = 0
    summary = []
    for result in results:
        layer = result.layer
        number = numbers.get(layer.fillKey)
        if number is None:
            raise CheckError(f"The kit's layers do not list {layer.fillKey}.")
        for x0, y0, x1, y1 in result.squares:
            fillCell.add(gdstk.rectangle((x0 * scale, y0 * scale), (x1 * scale, y1 * scale),
                                         layer=number[0], datatype=number[1]))
        failing += result.short + result.over
        note = ""
        if result.short:
            note += f"  {result.short} window(s) still under {layer.low:g}"
        if result.over:
            note += f"  {result.over} window(s) over {layer.high:g}"
        if not args.quiet:
            print(f"{layer.name}: {len(result.squares)} squares of {result.tile / 1000:g} um "
                  f"on {layer.fillKey}, cover {result.before[0]:.2f} to {result.before[1]:.2f} "
                  f"before and {result.after[0]:.2f} to {result.after[1]:.2f} after{note}",
                  file=out)
        summary.append({"layer": layer.name, "fillLayer": layer.fillKey,
                        "squares": len(result.squares), "tile_um": result.tile / 1000.0,
                        "pitch_um": result.pitch / 1000.0, "keepAway_um": result.keepAway / 1000.0,
                        "coverBefore": list(result.before), "coverAfter": list(result.after),
                        "windowsUnder": result.short, "windowsOver": result.over})
    lib.add(fillCell)
    next(cell for cell in lib.cells if cell.name == top).add(gdstk.Reference(fillCell))
    layoutFile.writeLayout(lib, args.output)
    seconds = time.perf_counter() - started
    total = sum(len(result.squares) for result in results)
    verdict = "every window within its density rules" if not failing \
        else f"{failing} window(s) outside the density rules"
    print(f"Fill {top}: {total} squares on {len(results)} layers in cell {top}_fill, {verdict}. "
          f"Wrote {args.output} ({seconds:.1f} s)", file=out)
    _write(args.report, {"command": "fill", "cell": top, "layout": str(args.layout),
                         "output": str(args.output), "withinRules": not failing,
                         "layers": summary, "seconds": round(seconds, 3)})
    return 1 if failing else 0


def _withIncludes(path: Path, depth: int = 0) -> str:
    """A netlist with the files it includes written out in place."""
    lines = []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        words = line.split()
        if len(words) == 2 and words[0].lower() in (".inc", ".include") and depth < 8:
            target = Path(words[1].strip("\"'"))
            if not target.is_absolute():
                target = path.parent / target
            if target.is_file():
                lines.append(_withIncludes(target, depth + 1))
                continue
        lines.append(line)
    return "\n".join(lines)


def main(argv: list[str] | None = None, out=None) -> int:
    out = out or sys.stdout
    args = _parser().parse_args(argv)
    try:
        return {"drc": runDrc, "lvs": runLvs, "fill": runFill}[args.command](args, out)
    except CheckError as error:
        print(f"revoeda {args.command}: {error}", file=sys.stderr)
        return 2
