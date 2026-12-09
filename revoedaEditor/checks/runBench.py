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

"""Run a testbench from the command line and print what it found.

``revoeda --run-testbench LIBRARY/CELL`` opens the project as the window
would, runs the cell's testbench with the simulator the window would pick,
prints the status and the figures of the Summary tab, and exits: 0 when the
simulation finished, 1 when it did not. It is the way to try a build on a
machine with no screen.
"""

import time

from PySide6.QtWidgets import QApplication

import revoedaEditor.backend.dataDefinitions as ddef

FINISHED = ("Simulation complete", "Complete")


def _pump(seconds: float) -> None:
    end = time.time() + seconds
    while time.time() < end:
        QApplication.processEvents()
        time.sleep(0.01)


def _open(window, library: str, cell: str, view: str):
    browser = window.libraryBrowser.designView
    root = browser.libraryModel.invisibleRootItem()
    for i in range(root.rowCount()):
        if root.child(i).text() != library:
            continue
        for j in range(root.child(i).rowCount()):
            cellItem = root.child(i).child(j)
            if cellItem.text() != cell:
                continue
            for k in range(cellItem.rowCount()):
                if cellItem.child(k).text() == view:
                    browser.openView(cellItem.child(k))
                    _pump(1.0)
                    return window.openViews.get(ddef.viewNameTuple(library, cell, view))
    return None


def run(window, target: str, wait: float = 600.0, out=print) -> int:
    """Run ``library/cell``; the lines go to ``out``. Returns the exit status."""
    library, _slash, cell = target.partition("/")
    _pump(2.0)
    editor = _open(window, library, cell, "schematic")
    if editor is None:
        out(f"No schematic {target} in this project.")
        return 1
    frame = next((s for s in window.centralW.mdiArea.subWindowList()
                  if s.widget() is editor), None)
    if frame is not None:
        window.centralW.mdiArea.setActiveSubWindow(frame)
    _pump(0.3)
    window.quickRunSimAction.trigger()
    bench, end = None, time.time() + wait
    while time.time() < end:
        _pump(0.25)
        benches = list(getattr(window, "_simWindows", []))
        bench = benches[-1] if benches else None
        if bench is None:
            continue
        status = bench.statusLine.text()
        busy = bench.activeProcess is not None or getattr(bench, "_cornerProcesses", [])
        if not busy and (status.startswith(FINISHED) or "fail" in status.lower()
                         or "error" in status.lower() or "exited with code" in status
                         or status.startswith("Not run")
                         or " is not in " in status):  # refused: nothing more will happen
            break
    if bench is None:
        out("The testbench did not open.")
        return 1
    _pump(1.0)
    status = bench.statusLine.text()
    simulator = getattr(bench._bundledSimulator(), "name", None) or bench.simCombo.currentText()
    out(f"Testbench: {target}")
    out(f"Simulator: {simulator}")
    out(f"Status: {status}")
    plots = bench.plotWindow
    for section, rows in (plots._summary.items() if plots is not None else []):
        for name, value in rows:
            out(f"  {section + ': ' if section else ''}{name} = {value}")
    return 0 if status.startswith(FINISHED) else 1
