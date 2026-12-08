"""The application is dark unless told otherwise."""

import pytest
from PySide6.QtGui import QPalette
from PySide6.QtWidgets import QApplication

import revoedaEditor.gui.theme as theme


def lightness(palette, role):
    return palette.color(getattr(QPalette.ColorRole, role)).lightness()


@pytest.fixture(autouse=True)
def nothingRemembered(monkeypatch):
    kept = {}
    monkeypatch.setattr(theme, "remembered", lambda: kept.get("theme"))
    monkeypatch.setattr(theme, "remember", lambda name: kept.update(theme=name))
    return kept


def test_dark_is_the_default(monkeypatch):
    monkeypatch.delenv("REVOEDA_THEME", raising=False)
    assert theme.chosen() == "dark"
    monkeypatch.setenv("REVOEDA_THEME", "")
    assert theme.chosen() == "dark"
    monkeypatch.setenv("REVOEDA_THEME", "something else")
    assert theme.chosen() == "dark"


def test_light_and_system_can_be_asked_for(monkeypatch):
    monkeypatch.setenv("REVOEDA_THEME", " Light ")
    assert theme.chosen() == "light"
    monkeypatch.setenv("REVOEDA_THEME", "system")
    assert theme.chosen() == "system"


def test_the_dark_palette_is_dark_with_light_text_that_can_be_read():
    dark = theme.palette("dark")
    assert lightness(dark, "Window") < 60 and lightness(dark, "Base") < 60
    for back, text in (("Window", "WindowText"), ("Base", "Text"), ("Button", "ButtonText"),
                       ("ToolTipBase", "ToolTipText")):
        assert lightness(dark, text) - lightness(dark, back) > 150
    # what is switched off is dimmer than what is on, and still not the background
    off = dark.color(QPalette.ColorGroup.Disabled, QPalette.ColorRole.Text).lightness()
    assert lightness(dark, "Base") + 60 < off < lightness(dark, "Text") - 60


def test_the_light_palette_is_light_with_dark_text():
    light = theme.palette("light")
    assert lightness(light, "Window") > 200
    assert lightness(light, "Window") - lightness(light, "WindowText") > 150


def test_applying_a_theme_colors_the_application_and_system_leaves_it_alone(qtbot):
    app = QApplication.instance()
    before, style = QPalette(app.palette()), app.style().objectName()
    try:
        assert theme.apply(app, "system") == "system"
        assert app.palette() == before
        assert theme.apply(app, "dark") == "dark"
        assert app.palette().color(QPalette.ColorRole.Window).lightness() < 60
        assert app.style().objectName().lower() == "fusion"
    finally:
        app.setStyle(style)
        app.setPalette(before)


def test_a_remembered_choice_is_used_and_the_environment_overrides_it(monkeypatch):
    monkeypatch.delenv("REVOEDA_THEME", raising=False)
    theme.remember("light")
    assert theme.chosen() == "light"
    monkeypatch.setenv("REVOEDA_THEME", "dark")
    assert theme.chosen() == "dark"


def test_the_options_menu_switches_the_theme_at_once_and_remembers_it(qtbot, monkeypatch):
    import revoedaEditor.gui.revoedaMain as revoedaMain
    from PySide6.QtGui import QActionGroup
    from PySide6.QtWidgets import QMainWindow

    monkeypatch.delenv("REVOEDA_THEME", raising=False)
    app = QApplication.instance()
    before, style = QPalette(app.palette()), app.style().objectName()
    host = QMainWindow()
    qtbot.addWidget(host)
    host.themeActions = QActionGroup(host)
    for name in theme.CHOICES:
        action = host.themeActions.addAction(name)
        action.setCheckable(True)
        action.setData(name)
    host._adaptIcons = lambda: None
    try:
        revoedaMain.MainWindow.setTheme(host, "light")
        assert app.palette().color(QPalette.ColorRole.Window).lightness() > 200
        assert theme.chosen() == "light" and host.themeActions.checkedAction().data() == "light"
        revoedaMain.MainWindow.setTheme(host, "dark")
        assert app.palette().color(QPalette.ColorRole.Window).lightness() < 60
        revoedaMain.MainWindow.setTheme(host, "system")
        assert app.palette() == before  # the desktop's own colors, as they were
    finally:
        app.setStyle(style)
        app.setPalette(before)
        if hasattr(app, "_desktopLook"):
            del app._desktopLook
