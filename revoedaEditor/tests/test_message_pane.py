"""The message pane along the bottom is a thin strip that can be turned off."""

import pytest

import revoedaEditor.backend.editFunctions as edf


@pytest.fixture
def mainWindow(qtbot, tmp_path, monkeypatch):
    monkeypatch.setattr(edf, "APP_SETTINGS_FILE", tmp_path / "settings.ini")
    import revoedaEditor.gui.revoedaMain as rmain

    def make():
        window = rmain.MainWindow()
        qtbot.addWidget(window)
        return window
    return make


def test_the_message_pane_starts_thin_and_leaves_the_room_to_the_work(mainWindow):
    window = mainWindow()
    window.resize(1600, 1000)
    window.show()
    work, pane = window.centralW.workspaceSplitter.sizes()
    assert 0 < pane <= 80 and work > 8 * pane


def test_it_can_be_turned_off_from_options_and_stays_off(mainWindow):
    window = mainWindow()
    action = window.toggleConsoleAction
    assert action in window.menuOptions.actions() and action.isChecked()
    action.setChecked(False)
    assert window.centralW.console.isHidden()
    again = mainWindow()  # the next start remembers
    assert not again.toggleConsoleAction.isChecked() and again.centralW.console.isHidden()
    again.toggleConsoleAction.setChecked(True)
    assert not again.centralW.console.isHidden()
