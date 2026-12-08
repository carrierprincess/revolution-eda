# SPDX-License-Identifier: MPL-2.0
#
# RevoEDA — Independent fork of Revolution EDA
# Copyright (c) 2024-2026 Revolution Semiconductor

"""Schematic check rules.

Each entry in ``SCHEMATIC_RULES`` is a selectable check (id, display name,
severity, description) whose ``run`` function returns ``checkViolation``
objects carrying a log message and scene-coordinate marker rects. The scene
builds one shared ``schematicCheckContext`` per check run, so rules reuse a
single connectivity graph instead of rescanning the scene.
"""

import math
from collections import Counter, defaultdict
from dataclasses import dataclass
from enum import IntEnum
from itertools import combinations
from pathlib import Path
from typing import Callable, Dict, List, Optional, Set, Tuple

from PySide6.QtCore import QLineF, QPoint, QPointF, QRectF, Qt

import revoedaEditor.common.net as snet
from revoedaEditor.common.shapes import schematicSymbol


class checkSeverity(IntEnum):
    ERROR = 0
    WARNING = 1


@dataclass
class pinRecord:
    """One pin connection point on the schematic (instance or sheet pin)."""
    item: object  # shp.symbolPin or shp.schematicPin
    name: str
    direction: str  # "Input" | "Output" | "Inout"
    point: QPoint  # scene position of the pin connection point
    owner: str  # instance name for symbol pins, pin name for schematic pins


@dataclass
class checkViolation:
    ruleId: str
    severity: checkSeverity
    message: str
    markers: List[QRectF]


@dataclass
class schematicCheckContext:
    """Scene data collected once and shared by all rules."""
    scene: object  # schematicScene; untyped to keep checks importable standalone
    symbolSet: Set[schematicSymbol]
    netSet: Set[snet.schematicNet]
    pins: List[pinRecord]
    snapDist: int
    snapTuple: Tuple[int, int]
    netGroups: List[Set[snet.schematicNet]]
    netGroupOf: Dict[snet.schematicNet, int]
    pinGroupOf: Dict[object, Optional[int]]  # pin item -> group index or None

    def leftOpen(self, pin: "pinRecord") -> bool:
        """True for an instance pin marked as left open on purpose."""
        owner = pin.item.parentItem() if hasattr(pin.item, "parentItem") else None
        return pin.name in getattr(owner, "noConnect", ())

    @staticmethod
    def byName(pin: "pinRecord") -> bool:
        """True for a pin that follows a net by name (a net expression): it
        is connected without a wire, and where it sits is not a wiring point."""
        return bool(getattr(pin.item, "netExpr", ""))


@dataclass
class schematicCheckRule:
    ruleId: str
    name: str
    description: str
    severity: checkSeverity
    run: Callable[[schematicCheckContext], List[checkViolation]]


def checkSymbolOverlaps(symbolSet: Set[schematicSymbol]):
    """
    Checks if any symbol overlaps with other symbols.
    """
    collisionRectSet = set()
    if symbolSet is None:
        return False, collisionRectSet
    symbolSetCombos = combinations(symbolSet, 2)
    if symbolSetCombos is None:
        return False, collisionRectSet
    for symbol1, symbol2 in symbolSetCombos:
        if symbol1.collidesWithItem(symbol2):
            path1 = symbol1.mapToScene(symbol1.shape())
            path2 = symbol2.mapToScene(symbol2.shape())
            collisionPath = path1.intersected(path2)
            if not collisionPath.isEmpty():
                collisionRectSet.add(collisionPath.boundingRect(
                ).toRect())
    return True, collisionRectSet


def checkUnconnectedNets(netSet: Set[snet.schematicNet],
                         pinPoints: Set[QPoint],
                         snapDist: int) -> Set[QPoint]:
    """
    Return dangling net endpoints: ends where no other net terminates, no
    pin sits within snap distance, and no other net passes through.
    """
    endCount = Counter()
    spans = []
    for netItem in netSet:
        ends = netItem.sceneEndPoints
        endCount.update(ends)
        if len(ends) == 2:
            spans.append((ends[0], ends[1]))

    def onAnotherWire(point: QPoint) -> bool:
        # an end resting on the middle of an axis-parallel wire is a T joint
        for first, second in spans:
            if point == first or point == second:
                continue
            if (first.x() == second.x() == point.x()
                    and min(first.y(), second.y()) < point.y() < max(first.y(), second.y())):
                return True
            if (first.y() == second.y() == point.y()
                    and min(first.x(), second.x()) < point.x() < max(first.x(), second.x())):
                return True
        return False

    dangling = set()
    for point, count in endCount.items():
        if count > 1:
            continue
        if any((point - pinPoint).manhattanLength() <= snapDist
               for pinPoint in pinPoints):
            continue
        if onAnotherWire(point):
            continue
        dangling.add(point)
    return dangling


def checkFloatingPins(pinPoints: Set[QPoint], netEndPoints: Set[QPoint],
                      snapDist: int) -> Set[QPoint]:
    """
    Return pin positions that are not within snap distance of any net
    endpoint.
    """
    return {pinPoint for pinPoint in pinPoints
            if all((pinPoint - endPoint).manhattanLength() > snapDist
                   for endPoint in netEndPoints)}


def _pointMarker(point: QPoint, halfSize: int = 4) -> QRectF:
    return QRectF(point.x() - halfSize, point.y() - halfSize,
                  2 * halfSize, 2 * halfSize)


def _pinOwnerName(pinItem) -> str:
    parentItem = pinItem.parentItem()
    if parentItem is not None:
        instanceName = getattr(parentItem, "instanceName", "")
        if instanceName:
            return f"{instanceName}/{pinItem.pinName}"
    return pinItem.pinName


def _netSceneRect(netItem: snet.schematicNet) -> QRectF:
    return netItem.mapToScene(netItem.boundingRect()).boundingRect()


def buildCheckContext(scene) -> schematicCheckContext:
    """Collect scene data shared by all check rules and build the net
    connectivity graph: nets joined by coincident endpoints or by an endpoint
    landing on another net's body (unsplit T contacts in legacy schematics)."""
    symbolSet = scene.findSceneSymbolSet()
    netSet = scene.findSceneNetsSet()
    snapDist = min(scene.snapTuple)

    pins = []
    pinSources = [pinItem for symbolItem in symbolSet
                  for pinItem in symbolItem.pins.values()]
    pinSources.extend(scene.findSceneSchemPinsSet())
    for pinItem in pinSources:
        pins.append(pinRecord(
            pinItem, pinItem.pinName, pinItem.pinDir,
            pinItem.mapToScene(pinItem.start).toPoint(),
            _pinOwnerName(pinItem)))

    # Union nets that electrically touch — delegated to the unified
    # connectivity engine (same endpoint + endpoint-on-body semantics this
    # union-find used to implement). Rebuilt fresh: checks are a batch
    # entry point and must reflect the current scene.
    result = scene.rebuildConnectivity()
    segIdByItem = getattr(scene, "_connectivitySegIdByItem", {})
    portIdByItem = getattr(scene, "_connectivityPortIdByItem", {})

    netGroups = []
    for group in result.groups:
        netGroups.append({segItem for segId in group.members
                          if (segItem := scene._connectivitySegById[segId])
                          in netSet})
    netGroupOf = {netItem: index for index, group in enumerate(netGroups)
                  for netItem in group}

    pinGroupOf = {
        pin.item: result.portGroup.get(portIdByItem.get(pin.item))
        for pin in pins}

    return schematicCheckContext(scene, symbolSet, netSet, pins, snapDist,
                                 scene.snapTuple, netGroups, netGroupOf,
                                 pinGroupOf)


# --- Rule implementations ------------------------------------------------

def _ruleSymbolOverlap(context: schematicCheckContext) -> List[checkViolation]:
    _, collisionRects = checkSymbolOverlaps(context.symbolSet)
    return [checkViolation(
        "symbolOverlap", checkSeverity.ERROR,
        f"Overlapping symbols at {rect.center().toTuple()}.",
        [QRectF(rect)]) for rect in collisionRects]


def _ruleDanglingWireEnd(context: schematicCheckContext) -> List[
    checkViolation]:
    pinPoints = {pin.point for pin in context.pins}
    dangling = checkUnconnectedNets(context.netSet, pinPoints,
                                    context.snapDist)
    # a wire given a name joins its net by that name: when one end is
    # connected, the free end is a label, not a loose end
    labels = set()
    for netItem in context.netSet:
        if netItem.name and netItem.nameStrength == snet.netNameStrengthEnum.SET:
            free = [point for point in netItem.sceneEndPoints if point in dangling]
            if len(free) == 1:
                labels.add(free[0])
    dangling = [point for point in dangling if point not in labels]
    return [checkViolation(
        "danglingWireEnd", checkSeverity.WARNING,
        f"Dangling wire end at {point.toTuple()}.",
        [_pointMarker(point)]) for point in dangling]


def _ruleFloatingPin(context: schematicCheckContext) -> List[checkViolation]:
    return [checkViolation(
        "floatingPin", checkSeverity.WARNING,
        f"Unconnected pin {pin.owner} at {pin.point.toTuple()}.",
        [_pointMarker(pin.point)])
        for pin in context.pins
        if pin.direction != "Input"
        and context.pinGroupOf.get(pin.item) is None
        and not context.leftOpen(pin)
        and not context.byName(pin)]


def _ruleFloatingInputPin(context: schematicCheckContext) -> List[
    checkViolation]:
    return [checkViolation(
        "floatingInputPin", checkSeverity.WARNING,
        f"Unconnected input pin {pin.owner} at {pin.point.toTuple()}.",
        [_pointMarker(pin.point)])
        for pin in context.pins
        if pin.direction == "Input"
        and context.pinGroupOf.get(pin.item) is None
        and not context.leftOpen(pin)]


def _ruleNoConnectWired(context: schematicCheckContext) -> List[checkViolation]:
    return [checkViolation(
        "noConnectWired", checkSeverity.WARNING,
        f"Pin {pin.owner} is marked as left open but is wired.",
        [_pointMarker(pin.point)])
        for pin in context.pins
        if context.leftOpen(pin)
        and context.pinGroupOf.get(pin.item) is not None]


def symbolPinMismatches(sheetPins: Dict[str, str],
                        symbolPins: Dict[str, str]) -> List[Tuple[str, str]]:
    """Differences between a schematic's pins and its symbol's pins, each
    given as {name: direction}. Returns (pin name, message) pairs."""
    found = []
    for name in sorted(set(sheetPins) - set(symbolPins)):
        found.append((name, f"Pin {name} is on the schematic but not on the symbol."))
    for name in sorted(set(symbolPins) - set(sheetPins)):
        found.append((name, f"Pin {name} is on the symbol but not on the schematic."))
    for name in sorted(set(sheetPins) & set(symbolPins)):
        if sheetPins[name] != symbolPins[name]:
            found.append((name, f"Pin {name} is {sheetPins[name]} on the schematic "
                                f"but {symbolPins[name]} on the symbol."))
    return found


def cellSymbolPins(scene) -> Optional[Dict[str, str]]:
    """{name: direction} of the pins on the symbol view beside the scene's
    schematic, or None when the cell has no readable symbol."""
    import json
    editor = getattr(scene, "editorWindow", None)
    file = getattr(editor, "file", None)
    if file is None:
        return None
    path = Path(file).parent / "symbol.json"
    try:
        records = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return {item["nam"]: item.get("pd", "") for item in records
            if isinstance(item, dict) and item.get("type") == "pin" and "nam" in item}


def _ruleSymbolPinMismatch(context: schematicCheckContext) -> List[checkViolation]:
    symbolPins = cellSymbolPins(context.scene)
    if symbolPins is None:
        return []
    sheet = [pin for pin in context.pins if not hasattr(pin.item, "parentItem")
             or not isinstance(pin.item.parentItem(), schematicSymbol)]
    at = {pin.name: pin.point for pin in sheet}
    return [checkViolation(
        "symbolPinMismatch", checkSeverity.ERROR, message,
        [_pointMarker(at[name])] if name in at else [])
        for name, message in symbolPinMismatches(
            {pin.name: pin.direction for pin in sheet}, symbolPins)]


def _ruleShortedOutputs(context: schematicCheckContext) -> List[checkViolation]:
    outputsByGroup = defaultdict(list)
    for pin in context.pins:
        group = context.pinGroupOf.get(pin.item)
        if group is None:
            continue
        onInstance = isinstance(pin.item.parentItem(), schematicSymbol)
        # drivers of a net: an instance's output, or the cell's own input pin
        if pin.direction == ("Output" if onInstance else "Input"):
            outputsByGroup[group].append(pin)
    violations = []
    for pins in outputsByGroup.values():
        if len(pins) < 2:
            continue
        names = ", ".join(pin.owner for pin in pins)
        violations.append(checkViolation(
            "shortedOutputs", checkSeverity.ERROR,
            f"More than one driver on a net: {names}.",
            [_pointMarker(pin.point) for pin in pins]))
    return violations


def _ruleNetNameConflict(context: schematicCheckContext) -> List[
    checkViolation]:
    violations = []
    flaggedNets = set()
    for group in context.netGroups:
        strongNames = {netItem.name for netItem in group
                       if netItem.name
                       and netItem.nameStrength ==
                       snet.netNameStrengthEnum.SET}
        if len(strongNames) > 1 and any(
                not snet.schematicNet._namesMatch(nameA, nameB)
                for nameA, nameB in combinations(strongNames, 2)):
            groupNets = [netItem for netItem in group
                         if netItem.nameStrength ==
                         snet.netNameStrengthEnum.SET]
            flaggedNets.update(groupNets)
            violations.append(checkViolation(
                "netNameConflict", checkSeverity.ERROR,
                f"Shorted net names on one node: "
                f"{', '.join(sorted(strongNames))}.",
                [_netSceneRect(netItem) for netItem in groupNets]))
    for netItem in context.netSet:
        if netItem.nameConflict and netItem not in flaggedNets:
            violations.append(checkViolation(
                "netNameConflict", checkSeverity.ERROR,
                f"Net name conflict on '{netItem.name}'.",
                [_netSceneRect(netItem)]))
    return violations


def _overlappingNetPairs(context: schematicCheckContext):
    """Yield (netA, netB) pairs whose bodies geometrically overlap."""
    seen = set()
    for netItem in context.netSet:
        for otherNet in netItem.findOverlapNets():
            if otherNet not in context.netSet:
                continue
            key = frozenset((id(netItem), id(otherNet)))
            if key in seen:
                continue
            seen.add(key)
            yield netItem, otherNet


def _collinearOverlapLength(netA: snet.schematicNet,
                            netB: snet.schematicNet,
                            snapDist: int) -> float:
    """Length of the interval two parallel nets share when they lie on the
    same line (perpendicular offset within snap distance); 0 otherwise."""
    p1, p2 = (QPointF(point) for point in netA.sceneEndPoints)
    q1, q2 = (QPointF(point) for point in netB.sceneEndPoints)
    direction = p2 - p1
    lengthSq = QPointF.dotProduct(direction, direction)
    if lengthSq < 1.0:
        return 0.0
    lengthA = math.sqrt(lengthSq)
    unit = direction / lengthA
    relQ1 = q1 - p1
    # Perpendicular distance from q1 to netA's line.
    perpDist = abs(relQ1.x() * unit.y() - relQ1.y() * unit.x())
    if perpDist > snapDist:
        return 0.0
    t1 = QPointF.dotProduct(relQ1, unit)
    t2 = QPointF.dotProduct(q2 - p1, unit)
    lo, hi = min(t1, t2), max(t1, t2)
    return max(0.0, min(lengthA, hi) - max(0.0, lo))


def _ruleOverlappingNets(context: schematicCheckContext) -> List[
    checkViolation]:
    """Collinear wire bodies sharing more than an endpoint's worth of
    overlap — duplicated wires and silent shorts."""
    violations = []
    for netA, netB in _overlappingNetPairs(context):
        if not netA.isParallel(netB):
            continue
        if _collinearOverlapLength(netA, netB,
                                   context.snapDist) <= context.snapDist:
            continue
        overlapRect = netA.sceneShapeRect.intersected(netB.sceneShapeRect)
        if not overlapRect.isEmpty():
            violations.append(checkViolation(
                "overlappingNets", checkSeverity.ERROR,
                f"Overlapping wires at "
                f"{overlapRect.center().toTuple()}.",
                [overlapRect]))
    return violations


def _ruleCrossoverNoJunction(context: schematicCheckContext) -> List[
    checkViolation]:
    """Perpendicular wire bodies crossing interior-to-interior with no
    vertex at the crossing — visually connected but electrically open."""
    violations = []
    for netA, netB in _overlappingNetPairs(context):
        if netA.isParallel(netB):
            continue
        if context.netGroupOf.get(netA) == context.netGroupOf.get(netB):
            continue
        lineA = QLineF(QPointF(netA.sceneEndPoints[0]),
                       QPointF(netA.sceneEndPoints[1]))
        lineB = QLineF(QPointF(netB.sceneEndPoints[0]),
                       QPointF(netB.sceneEndPoints[1]))
        intersectType, crossing = lineA.intersects(lineB)
        if intersectType != QLineF.IntersectionType.BoundedIntersection:
            continue
        crossingPoint = crossing.toPoint()
        endPoints = (netA.sceneEndPoints + netB.sceneEndPoints)
        if any((crossingPoint - endPoint).manhattanLength()
               <= context.snapDist for endPoint in endPoints):
            continue
        violations.append(checkViolation(
            "crossoverNoJunction", checkSeverity.WARNING,
            f"Wires cross without a junction at "
            f"{crossingPoint.toTuple()}.",
            [_pointMarker(crossingPoint)]))
    return violations


def _ruleDuplicateInstName(context: schematicCheckContext) -> List[
    checkViolation]:
    nameCounts = Counter(
        symbolItem.instanceName for symbolItem in context.symbolSet)
    violations = []
    for symbolItem in context.symbolSet:
        if nameCounts[symbolItem.instanceName] > 1:
            violations.append(checkViolation(
                "duplicateInstName", checkSeverity.ERROR,
                f"Duplicate instance name '{symbolItem.instanceName}'.",
                [symbolItem.mapToScene(
                    symbolItem.boundingRect()).boundingRect()]))
    return violations


def _ruleOffGridItems(context: schematicCheckContext) -> List[checkViolation]:
    snap = context.scene.snapToGrid
    offGridPoints = set()
    for netItem in context.netSet:
        for endPoint in netItem.sceneEndPoints:
            if snap(endPoint) != endPoint:
                offGridPoints.add(endPoint)
    for pin in context.pins:
        if snap(pin.point) != pin.point and not context.byName(pin):
            offGridPoints.add(pin.point)
    for symbolItem in context.symbolSet:
        origin = symbolItem.scenePos().toPoint()
        if snap(origin) != origin:
            offGridPoints.add(origin)
    return [checkViolation(
        "offGridItems", checkSeverity.WARNING,
        f"Off-grid item at {point.toTuple()}.",
        [_pointMarker(point)]) for point in offGridPoints]


def _ruleBusWidthMismatch(context: schematicCheckContext) -> List[
    checkViolation]:
    violations = []
    for pin in context.pins:
        groupIndex = context.pinGroupOf.get(pin.item)
        if groupIndex is None:
            continue
        pinBase, pinIndices = snet.schematicNet.parseArrayNotation(pin.name)
        if pinIndices[0] == -1:
            continue  # pin is not bussed
        pinWidth = abs(pinIndices[0] - pinIndices[1])
        for netItem in context.netGroups[groupIndex]:
            if netItem.nameStrength != snet.netNameStrengthEnum.SET:
                continue
            netBase, netIndices = snet.schematicNet.parseArrayNotation(
                netItem.name)
            if netBase != pinBase or netIndices[0] == -1:
                continue  # different name is netNameConflict's job
            if abs(netIndices[0] - netIndices[1]) != pinWidth:
                violations.append(checkViolation(
                    "busWidthMismatch", checkSeverity.ERROR,
                    f"Bus width mismatch: pin {pin.owner} "
                    f"'{pin.name}' vs net '{netItem.name}'.",
                    [_pointMarker(pin.point), _netSceneRect(netItem)]))
    return violations


SCHEMATIC_RULES: List[schematicCheckRule] = [
    schematicCheckRule(
        "symbolOverlap", "Overlapping symbols",
        "Flags symbol instances whose drawn shapes overlap.",
        checkSeverity.ERROR, _ruleSymbolOverlap),
    schematicCheckRule(
        "danglingWireEnd", "Dangling wire ends",
        "Flags wire endpoints not connected to another wire or pin.",
        checkSeverity.WARNING, _ruleDanglingWireEnd),
    schematicCheckRule(
        "floatingPin", "Floating pins",
        "Flags pins that touch no wire (input pins are covered by a "
        "separate rule).",
        checkSeverity.WARNING, _ruleFloatingPin),
    schematicCheckRule(
        "floatingInputPin", "Floating input pins",
        "Flags Input-direction pins with no connected net.",
        checkSeverity.WARNING, _ruleFloatingInputPin),
    schematicCheckRule(
        "noConnectWired", "Wired no-connect pins",
        "Flags pins marked as left open that have a wire on them.",
        checkSeverity.WARNING, _ruleNoConnectWired),
    schematicCheckRule(
        "symbolPinMismatch", "Symbol and schematic pins differ",
        "Flags pins whose name or direction differs between the cell's "
        "schematic and its symbol.",
        checkSeverity.ERROR, _ruleSymbolPinMismatch),
    schematicCheckRule(
        "shortedOutputs", "Shorted output pins",
        "Flags a net driven by more than one instance output or cell "
        "input pin.",
        checkSeverity.ERROR, _ruleShortedOutputs),
    schematicCheckRule(
        "netNameConflict", "Net name conflicts",
        "Flags electrically joined nets carrying different strong (SET) "
        "names, and nets already marked with a name conflict.",
        checkSeverity.ERROR, _ruleNetNameConflict),
    schematicCheckRule(
        "overlappingNets", "Overlapping wires",
        "Flags parallel wire segments drawn on top of each other "
        "(silent shorts).",
        checkSeverity.ERROR, _ruleOverlappingNets),
    schematicCheckRule(
        "crossoverNoJunction", "Crossing wires without junction",
        "Flags wires crossing interior-to-interior with no vertex at the "
        "crossing — looks connected but is not.",
        checkSeverity.WARNING, _ruleCrossoverNoJunction),
    schematicCheckRule(
        "duplicateInstName", "Duplicate instance names",
        "Flags symbol instances sharing the same instance name.",
        checkSeverity.ERROR, _ruleDuplicateInstName),
    schematicCheckRule(
        "offGridItems", "Off-grid items",
        "Flags net endpoints, pin origins, and symbol origins not on the "
        "snap grid.",
        checkSeverity.WARNING, _ruleOffGridItems),
    schematicCheckRule(
        "busWidthMismatch", "Bus width mismatch",
        "Flags bussed pins connected to like-named nets of a different "
        "bus width.",
        checkSeverity.ERROR, _ruleBusWidthMismatch),
]

_RULES_BY_ID = {rule.ruleId: rule for rule in SCHEMATIC_RULES}

# Rules that are offered but not switched on until asked for. Wires that
# cross without a junction dot are ordinary drafting, not a fault.
OFF_BY_DEFAULT = frozenset({"crossoverNoJunction"})


def defaultRuleIds() -> Set[str]:
    return {rule.ruleId for rule in SCHEMATIC_RULES} - OFF_BY_DEFAULT


def runChecks(context: schematicCheckContext,
              enabledIds: Optional[Set[str]] = None) -> List[checkViolation]:
    """Run every registered rule (or only ``enabledIds``) over the shared
    context and return all violations."""
    violations = []
    for rule in SCHEMATIC_RULES:
        if enabledIds is not None and rule.ruleId not in enabledIds:
            continue
        violations.extend(rule.run(context))
    return violations
