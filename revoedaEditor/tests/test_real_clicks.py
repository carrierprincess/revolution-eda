# SPDX-License-Identifier: MPL-2.0
#
# RevoEDA
# Copyright (c) 2026 carrierprincess

"""The layout flow used with a real pointer: menus, canvas clicks and a dialog.

Needs ``xvfb-run`` and ``xdotool``; skipped where either is missing.
"""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

RUNNER = Path(__file__).resolve().parent / "clickAppRun.py"
pytestmark = pytest.mark.skipif(
    not (shutil.which("xvfb-run") and shutil.which("xdotool")),
    reason="needs xvfb-run and xdotool")


@pytest.fixture(scope="module")
def run(tmp_path_factory):
    home = tmp_path_factory.mktemp("clicks_home")
    shots = tmp_path_factory.mktemp("clicks_shots")
    env = dict(os.environ, HOME=str(home), QT_QPA_PLATFORM="xcb")
    for name in ("REVOEDA_PDK_PATH", "WAYLAND_DISPLAY", "DISPLAY"):
        env.pop(name, None)
    done = subprocess.run(
        ["xvfb-run", "-a", "-s", "-screen 0 1920x1200x24", sys.executable, str(RUNNER),
         str(shots), "nand2"], env=env, cwd=str(home), capture_output=True, text=True,
        timeout=300)
    lines = [line for line in done.stdout.splitlines() if line.startswith("RESULT ")]
    assert lines, f"{done.stdout[-2000:]}\n{done.stderr[-4000:]}"
    return json.loads(lines[-1][len("RESULT "):])


def test_a_double_click_in_the_library_tree_opens_the_layout(run):
    assert run["openedByDoubleClick"]


def test_every_menu_opens_and_its_entry_is_the_layouts_own(run):
    assert set(run["menus"]) == {"place", "routeall", "undo", "routewire", "lvs"}
    assert all(opened and own for opened, own in run["menus"].values()), run["menus"]


def test_place_and_route_all_from_the_menu_leave_their_message_on_the_line(run):
    assert run["placed"] == 4 and run["placeMessage"].startswith("Place: ")
    assert "4 transistor(s)" in run["placeMessage"]
    assert run["routeAllMessage"].startswith("Route All: 4 connection(s) routed")
    assert run["hits"] == []


def test_two_clicks_on_the_canvas_route_a_wire_and_say_so(run):
    assert run["undoRemoved"] >= 1 and run["openNet"]
    first, second = run["wireMessages"]
    assert first == "Route Wire: click the net to reach"
    assert second.startswith("Route: ") and "next one" in second
    assert run["hitsAfterWire"] == []
    assert run["lvsAfterWire"].startswith("Layout matches schematic: 4 device(s), 6 net(s)")


def test_the_path_tool_starts_on_the_metal_under_the_pointer(run):
    assert run["pathDialog"] == "createPathDialogue" and run["pathMode"]
    assert "pathDialogStuck" not in run
    assert run["pathsDrawn"] == 1
    layer, width, net = run["handPath"][0]
    assert layer == "li1" and width == 170.0 and net in ("VDD", "VSS")


def test_resting_the_pointer_on_the_net_shows_the_route_without_drawing_it(run):
    assert run["previewBoxes"] >= 1
    assert run["previewMessage"].startswith("Route: ") and "Click to draw it" in run["previewMessage"]
    # nothing was drawn by looking
    assert run["previewDrew"] == run["pathsAfterWire"] - run["wirePaths"]


def test_a_click_on_nothing_is_a_bend_point_the_wire_then_passes(run):
    assert run["bendOnMetal"] is False
    assert run["bendMessage"] == "Route Wire: 1 bend point(s); click the net to reach"
    assert run["bendMarks"] == 1 and run["bendPreviewBoxes"] >= 1
    assert run["bendRouteMessage"].startswith("Route: ") and "next one" in run["bendRouteMessage"]
    assert run["bendReached"] and run["bendLeft"] == [0, 0]
    assert run["hitsAfterBend"] == []
    assert run["lvsAfterBend"].startswith("Layout matches schematic: 4 device(s), 6 net(s)")
