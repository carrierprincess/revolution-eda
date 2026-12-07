"""Fetching a published Tiny Tapeout project into a new project."""

import urllib.error
from pathlib import Path

import gdstk
import pytest

import revoedaEditor.backend.kits as kits
import revoedaEditor.backend.tinyTapeoutFetch as ttf

INFO = """# Tiny Tapeout project information
project:
  title:        "Analog thing"      # Project title
  author:       "Somebody"
  discord:      ""
  description:  "Does a thing"
  language:     "Analog" # other examples include Verilog
  clock_hz:     0
  tiles: "1x2"          # Valid values: 1x2, 2x2
  top_module:  "tt_um_somebody_thing"
  source_files:
    - "project.v"

pinout:
  ui[0]: "bit 0"
  uo[0]: ""
  ua[0]: "out"
  ua[1]: ""

yaml_version: 6
"""


@pytest.mark.parametrize("text, expected", [
    ("somebody/tt-thing", ("somebody", "tt-thing", "HEAD")),
    ("https://github.com/somebody/tt-thing", ("somebody", "tt-thing", "HEAD")),
    ("https://github.com/somebody/tt-thing.git", ("somebody", "tt-thing", "HEAD")),
    ("github.com/somebody/tt-thing/", ("somebody", "tt-thing", "HEAD")),
    ("https://github.com/somebody/tt-thing/tree/tt08", ("somebody", "tt-thing", "tt08")),
    ("  somebody/tt.thing_2  ", ("somebody", "tt.thing_2", "HEAD")),
])
def test_source_is_read_from_a_short_name_or_an_address(text, expected):
    assert ttf.parseSource(text) == expected


@pytest.mark.parametrize("text", ["", "tt-thing", "https://example.com/a/b", "a/b/c", "a b/c"])
def test_source_that_is_not_a_github_project_is_refused(text):
    with pytest.raises(ttf.FetchError):
        ttf.parseSource(text)


def test_info_file_gives_the_project_settings():
    info = ttf.parseInfo(INFO)

    assert info["top"] == "tt_um_somebody_thing"
    assert info["title"] == "Analog thing" and info["author"] == "Somebody"
    assert info["tiles"] == "1x2" and info["usesVapwr"] is False
    assert info["analogPins"] == 1  # counted from the pinout when the file does not say
    assert info["pinout"] == {"ui[0]": "bit 0", "ua[0]": "out"}


def test_info_file_states_analog_pins_and_supply():
    info = ttf.parseInfo(INFO.replace("  clock_hz:     0", "  analog_pins: 3\n  uses_3v3: true"))

    assert info["analogPins"] == 3 and info["usesVapwr"] is True


def test_info_file_without_a_top_module_is_refused():
    with pytest.raises(ttf.FetchError):
        ttf.parseInfo(INFO.replace("tt_um_somebody_thing", "thing"))


def _repository(tmp_path):
    library = gdstk.Library()
    library.new_cell("tt_um_somebody_thing").add(gdstk.rectangle((0, 0), (1, 1), layer=71, datatype=20))
    gds = tmp_path / "source.gds"
    library.write_gds(gds)
    files = {"info.yaml": INFO.encode(), "gds/tt_um_somebody_thing.gds": gds.read_bytes(),
             "docs/info.md": b"## How it works"}
    asked = []

    def download(url):
        asked.append(url)
        path = url.split("/HEAD/", 1)[1]
        if path not in files:
            raise urllib.error.HTTPError(url, 404, "Not Found", None, None)
        return files[path]

    return download, asked


def test_project_is_started_with_the_fetched_files_and_a_note(tmp_path):
    download, asked = _repository(tmp_path)
    kit = ttf.tileKit(kits.availableKits())
    assert kit is not None

    project = ttf.startProject("somebody/tt-thing", tmp_path / "projects" / "thing", kit, download)

    assert asked[0] == "https://raw.githubusercontent.com/somebody/tt-thing/HEAD/info.yaml"
    assert kits.isProject(project)
    assert (project / "tinytapeout" / "gds" / "tt_um_somebody_thing.gds").is_file()
    assert (project / "tinytapeout" / "docs" / "info.md").is_file()
    assert not (project / "tinytapeout" / "lef").exists()  # the repository had none
    note = ttf.pending(project)
    assert note["top"] == "tt_um_somebody_thing" and note["source"] == "somebody/tt-thing"
    assert (project / note["gds"]).is_file()
    assert not list((tmp_path / "projects").glob(".*"))  # nothing left behind
    ttf.done(project)
    assert ttf.pending(project) is None


def test_repository_without_a_layout_starts_nothing(tmp_path):
    def download(url):
        if url.endswith("info.yaml"):
            return INFO.encode()
        raise urllib.error.HTTPError(url, 404, "Not Found", None, None)

    target = tmp_path / "projects" / "thing"
    with pytest.raises(ttf.FetchError, match="layout"):
        ttf.startProject("somebody/tt-thing", target, ttf.tileKit(kits.availableKits()), download)

    assert not target.exists() and not list((tmp_path / "projects").glob(".*"))


def test_existing_project_folder_is_left_alone(tmp_path):
    download, _asked = _repository(tmp_path)
    target = tmp_path / "taken"
    target.mkdir()
    (target / "mine.txt").write_text("keep")

    with pytest.raises(ttf.FetchError):
        ttf.startProject("somebody/tt-thing", target, ttf.tileKit(kits.availableKits()), download)

    assert (target / "mine.txt").read_text() == "keep"
