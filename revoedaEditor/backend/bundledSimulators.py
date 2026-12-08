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

"""Simulators shipped inside a build.

A build may carry simulators of its own in a ``simulators`` folder beside
the application. Each is described by a small JSON file there, so the
application needs to know nothing about a simulator in advance::

    {
      "name": "Example",                      shown in the simulator list
      "executable": "example/bin/example",    relative to the JSON file
      "arguments": ["{deck}", "-o", "{raw}"], how it is run
      "libraries": ["example/lib"],           shared libraries it needs
      "deck": "Ngspice",                      the netlist dialect it reads
      "analyses": ["tran", "dc", "ac", "op"], what it can run
      "statistics": true,                     draws ".OPTION SEED" variation
      "preferred": true                       used when the choice is Auto
    }

``REVOEDA_SIMULATOR_PATH`` names further folders to look in, separated as
``PATH`` is; ``REVOEDA_SIMULATOR_PATH=none`` turns shipped simulators off.
A description whose executable is missing is ignored.
"""

from __future__ import annotations

import json
import os
import sys
from dataclasses import dataclass, field
from pathlib import Path

DECKS = ("Ngspice", "Xyce", "VACASK")
# where the application itself is: the unpacked bundle in a packaged build
APP_FOLDER = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[2]))


@dataclass
class BundledSimulator:
    name: str
    executable: Path
    arguments: list = field(default_factory=lambda: ["{deck}", "{raw}"])
    libraries: list = field(default_factory=list)
    deck: str = "Ngspice"
    analyses: tuple = ()
    preferred: bool = False
    statistics: bool = False

    def command(self, deck: Path, raw: Path) -> list[str]:
        """The arguments of one run."""
        return [str(part).replace("{deck}", str(deck)).replace("{raw}", str(raw))
                for part in self.arguments]

    def environment(self) -> dict[str, str]:
        """The variables its shared libraries are found through."""
        if not self.libraries:
            return {}
        name = {"win32": "PATH", "darwin": "DYLD_LIBRARY_PATH"}.get(sys.platform, "LD_LIBRARY_PATH")
        joined = os.pathsep.join(str(folder) for folder in self.libraries)
        old = os.environ.get(name, "")
        return {name: joined + (os.pathsep + old if old else "")}

    def runs(self, kinds) -> bool:
        """Whether it can run every analysis asked for."""
        return not self.analyses or all(str(kind).lower() in self.analyses for kind in kinds)


def folders(base: Path | None = None) -> list[Path]:
    found = []
    if os.environ.get("REVOEDA_SIMULATOR_PATH", "").strip().lower() == "none":
        return found
    if base is None:
        base = APP_FOLDER
    found.append(Path(base) / "simulators")
    for extra in os.environ.get("REVOEDA_SIMULATOR_PATH", "").split(os.pathsep):
        if extra.strip():
            found.append(Path(extra.strip()))
    return found


def available(base: Path | None = None) -> list[BundledSimulator]:
    """The simulators this build carries, in the order they were found."""
    found: list[BundledSimulator] = []
    for folder in folders(base):
        if not folder.is_dir():
            continue
        for path in sorted(folder.glob("*.json")):
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
                name = str(data["name"]).strip()
                executable = (path.parent / str(data["executable"])).resolve()
            except (OSError, ValueError, KeyError, TypeError):
                continue
            if sys.platform == "win32" and not executable.suffix:
                executable = executable.with_suffix(".exe")
            if not name or not executable.is_file() or any(s.name == name for s in found):
                continue
            deck = str(data.get("deck", "Ngspice"))
            found.append(BundledSimulator(
                name=name, executable=executable,
                arguments=list(data.get("arguments") or ["{deck}", "{raw}"]),
                libraries=[(path.parent / str(entry)).resolve()
                           for entry in data.get("libraries") or []],
                deck=deck if deck in DECKS else "Ngspice",
                analyses=tuple(str(kind).lower() for kind in data.get("analyses") or ()),
                preferred=bool(data.get("preferred", False)),
                statistics=bool(data.get("statistics", False))))
    return found


def named(name: str, base: Path | None = None) -> BundledSimulator | None:
    return next((s for s in available(base) if s.name == name), None)
