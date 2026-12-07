# SPDX-License-Identifier: MPL-2.0
#
# RevoEDA
# Copyright (c) 2026 carrierprincess

"""Create > Route Wire in the application, on the SKY130 example's gated ring."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

RUNNER = Path(__file__).resolve().parent / "routeAppRun.py"


@pytest.fixture(scope="module")
def run(tmp_path_factory):
    home = tmp_path_factory.mktemp("route_wire_home")
    env = dict(os.environ, HOME=str(home), QT_QPA_PLATFORM="offscreen")
    env.pop("REVOEDA_PDK_PATH", None)
    done = subprocess.run([sys.executable, str(RUNNER)], env=env, cwd=str(home),
                          capture_output=True, text=True, timeout=400)
    lines = [line for line in done.stdout.splitlines() if line.startswith("RESULT ")]
    assert lines, f"{done.stdout[-2000:]}\n{done.stderr[-4000:]}"
    return json.loads(lines[-1][len("RESULT "):])


def test_the_example_starts_clean_and_the_cut_opens_the_loop(run):
    assert run["before"]["violations"] == [] and "matches" in run["before"]["lvs"]
    assert "does not match" in run["cut"]["lvs"]
    assert run["ends"]["left"] and run["ends"]["right"]


def test_the_route_joins_the_loop_again_within_the_rules(run):
    route = run["route"]
    assert route["firstClick"] and route["joined"] and route["ok"], route
    assert route["liveHits"] == []
    assert "layoutPath" in route["items"]
    assert run["after"]["violations"] == []
    assert run["after"]["lvs"].startswith("Layout matches schematic: 14 device(s), 10 net(s)")


def test_a_route_between_two_named_nets_is_refused(run):
    short = run["short"]
    assert not short["ok"] and short["drawn"] == 0
    assert short["message"] == "Route: that would short net VDD to net VSS"


def test_route_all_finds_the_open_net_from_the_schematic(run):
    assert run["cutAgain"]
    routed = run["all"]
    assert routed["routed"] == 1 and routed["failed"] == []
    assert routed["skipped"] == [] and "VDD" not in routed["message"]
    assert run["afterAll"]["violations"] == []
    assert run["afterAll"]["lvs"].startswith("Layout matches schematic: 14 device(s), 10 net(s)")
    assert run["flylines"] == 0
