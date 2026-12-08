"""The status-bar progress bar for long work."""

from PySide6.QtWidgets import QMainWindow, QProgressBar

import revoedaEditor.fileio.importLefDef as implef
import revoedaEditor.fileio.lefDef as lefdef
import revoedaEditor.gui.progress as prog
from revoedaEditor.tests.test_lef_def import DEF, LEF


def bars(window):
    return window.statusBar().findChildren(QProgressBar)


def test_quick_work_never_shows_a_bar(qtbot):
    window = QMainWindow()
    qtbot.addWidget(window)
    with prog.Progress(window, "Loading", 10) as progress:
        for done in range(10):
            progress(done)
        assert not bars(window)


def test_long_work_shows_how_far_it_is_and_cleans_up(qtbot, monkeypatch):
    monkeypatch.setattr(prog, "DELAY", 0)
    monkeypatch.setattr(prog, "INTERVAL", 0)
    window = QMainWindow()
    qtbot.addWidget(window)
    window.statusBar().showMessage("Ready")
    window.show()
    with prog.Progress(window, "Loading", 200) as progress:
        progress(50)
        (bar,) = bars(window)
        assert bar.isVisible() and progress._label.isVisible()
        assert (bar.minimum(), bar.maximum(), bar.value()) == (0, 1000, 250)
        progress(0, 0, "Working out mask layers")  # a step of unknown length
        assert (bar.minimum(), bar.maximum()) == (0, 0)
        assert progress._label.text() == "Working out mask layers"
    assert progress._bar is None


def test_no_window_or_no_status_bar_is_fine():
    for window in (None, object()):
        with prog.Progress(window, "Loading", 5) as progress:
            progress(3)
            progress(text="Next")
        assert progress.done == 3 and progress.text == "Next"


def test_reading_a_def_reports_progress_that_only_goes_forward():
    seen = []
    big = DEF.replace("END COMPONENTS", "".join(
        f" - filler{n} buf + PLACED ( 0 0 ) N ;\n" for n in range(12000)) + "END COMPONENTS")
    lefdef.readDef(big, lambda done, total: seen.append(done / total))
    assert len(seen) >= 3
    assert seen == sorted(seen) and 0 <= seen[0] and seen[-1] <= 1


def test_building_a_design_names_its_stages(tmp_path):
    from revoedaEditor.tests.test_lef_def import TECH
    techFile = tmp_path / "small.tech"
    techFile.write_text(TECH)
    stages = []
    implef.defLibrary(lefdef.readDef(DEF), lefdef.readLef(LEF), techFile,
                      progress=lambda done, total, text: stages.append(text))
    assert list(dict.fromkeys(stages)) == [
        "Reading the cells the design places", "Drawing wires and vias",
        "Working out mask layers", "Placing cells"]
