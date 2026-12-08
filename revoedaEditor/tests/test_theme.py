"""The application is dark unless told otherwise."""

from PySide6.QtGui import QPalette
from PySide6.QtWidgets import QApplication

import revoedaEditor.gui.theme as theme


def lightness(palette, role):
    return palette.color(getattr(QPalette.ColorRole, role)).lightness()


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
