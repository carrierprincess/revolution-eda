# SPDX-License-Identifier: MPL-2.0
#
# RevoEDA
# Copyright (c) 2026 carrierprincess

"""Fetch a published Tiny Tapeout project and start a RevoEDA project from it.

A Tiny Tapeout project is a GitHub repository with a fixed shape: ``info.yaml``
names the top module, and the layout is ``gds/<top module>.gds`` or ``.oas``. ``fetch``
downloads those files (and the LEF, Verilog stub and write-up when present);
``startProject`` puts them in a new project on a kit and leaves a note for the
application to import the layout the first time the project opens.
"""

from __future__ import annotations

import json
import re
import urllib.error
import urllib.request
from pathlib import Path

import revoedaEditor.backend.kits as kits

SOURCE_FOLDER = "tinytapeout"  # where the fetched files live inside the project
PENDING_FILE = "tinytapeout_import.json"  # present until the layout has been imported
MAX_BYTES = 256 * 1024 * 1024
_NAME = r"[A-Za-z0-9_.-]+"


class FetchError(Exception):
    """Something about the repository or the download; the message is for the user."""


def parseSource(text: str) -> tuple[str, str, str]:
    """Owner, repository and branch from ``owner/repo`` or a GitHub address.

    The branch is ``HEAD`` (the repository's default) unless the address names one."""
    text = text.strip()
    match = re.fullmatch(
        rf"(?:(?:https?://)?(?:www\.)?github\.com/)?({_NAME})/({_NAME}?)(?:\.git)?"
        rf"(?:/(?:tree|blob)/([^/\s]+).*)?/?", text)
    if not match:
        raise FetchError("Give a GitHub project as owner/repository or as its address.")
    owner, repo, ref = match.groups()
    return owner, repo, ref or "HEAD"


def parseInfo(text: str) -> dict:
    """The settings RevoEDA uses from a Tiny Tapeout ``info.yaml``.

    The file is flat enough to read line by line: ``key: value`` pairs under
    ``project:`` and ``pinout:``."""

    def value(raw: str) -> str:
        raw = raw.strip()
        if raw and raw[0] in "\"'":
            end = raw.find(raw[0], 1)
            return raw[1:end] if end > 0 else raw[1:]
        return raw.split("#", 1)[0].strip()

    fields: dict[str, str] = {}
    pinout: dict[str, str] = {}
    section = ""
    for line in text.splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if not line[0].isspace():
            section = line.split(":", 1)[0].strip()
            continue
        key, found, raw = line.strip().partition(":")
        if not found:
            continue
        if section == "project":
            fields[key.strip()] = value(raw)
        elif section == "pinout":
            pinout[key.strip()] = value(raw)
    top = fields.get("top_module", "")
    if not re.fullmatch(r"tt_um_[A-Za-z0-9_]+", top):
        raise FetchError("info.yaml does not name a top module that starts with tt_um_.")
    analog = fields.get("analog_pins", "")
    analogPins = int(analog) if analog.isdigit() else sum(
        1 for name, use in pinout.items() if name.startswith("ua[") and use)
    return {"top": top, "title": fields.get("title", ""), "author": fields.get("author", ""),
            "description": fields.get("description", ""),
            "tiles": fields.get("tiles", "1x2") or "1x2", "analogPins": analogPins,
            "usesVapwr": fields.get("uses_3v3", fields.get("uses_vapwr", "")).lower() == "true",
            "pinout": {name: use for name, use in pinout.items() if use}}


def _download(url: str) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": "RevoEDA"})
    with urllib.request.urlopen(request, timeout=60) as response:  # noqa: S310 - https only
        data = response.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise FetchError("The file is larger than RevoEDA will download.")
    return data


def fetch(source: str, folder: Path, download=_download) -> dict:
    """Download the project's files into ``folder``; returns its settings with
    ``gds`` (the layout's path) and ``source`` (``owner/repository``)."""
    owner, repo, ref = parseSource(source)
    base = f"https://raw.githubusercontent.com/{owner}/{repo}/{ref}/"

    def get(path: str, required: bool) -> bytes | None:
        try:
            return download(base + path)
        except urllib.error.HTTPError as error:
            if error.code == 404 and not required:
                return None
            if error.code == 404:
                raise FetchError(f"{owner}/{repo} has no {path}. Is it a Tiny Tapeout "
                                 f"project with its layout (GDS or OASIS) committed?") from error
            raise FetchError(f"GitHub answered {error.code} for {path}.") from error
        except (urllib.error.URLError, TimeoutError, OSError) as error:
            raise FetchError(f"Could not reach GitHub: {error}") from error

    info = parseInfo(get("info.yaml", True).decode("utf-8", "replace"))
    top = info["top"]
    folder = Path(folder)
    # the layout is committed as GDS or as OASIS; the first one there is taken
    layouts = [f"gds/{top}.gds", f"gds/{top}.oas", f"{top}.gds", f"{top}.oas"]
    layout = None
    for path in layouts:
        data = get(path, path == layouts[-1] and layout is None)
        if data is not None:
            layout = path
            target = folder / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
            break
    wanted = [("info.yaml", True), (f"lef/{top}.lef", False), (f"{top}.lef", False),
              ("src/project.v", False), ("docs/info.md", False)]
    for path, required in wanted:
        data = get(path, required)
        if data is None:
            continue
        target = folder / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    info["layout"] = layout
    info["gds"] = str(folder / layout)
    info["source"] = f"{owner}/{repo}"
    return info


def tileKit(available: list | None = None):
    """The kit Tiny Tapeout tiles are made on, or None when none is installed."""
    for kit in available if available is not None else kits.availableKits():
        if (kit.path / "tinytapeout" / "tile.json").is_file():
            return kit
    return None


def startProject(source: str, project: Path, kit, download=_download) -> Path:
    """A new project on ``kit`` holding the fetched files and a note to import them."""
    project = Path(project).expanduser().resolve()
    if kits.isProject(project) or (project.exists() and any(project.iterdir())):
        raise FetchError(f"{project} already has something in it.")
    scratch = project.parent / f".{project.name}.fetching"
    try:
        info = fetch(source, scratch / SOURCE_FOLDER, download)
        kits.newProject(project, kit)
        (scratch / SOURCE_FOLDER).rename(project / SOURCE_FOLDER)
    finally:
        if scratch.exists():
            for path in sorted(scratch.rglob("*"), reverse=True):
                path.unlink() if path.is_file() else path.rmdir()
            scratch.rmdir()
    info["gds"] = str(Path(SOURCE_FOLDER) / info.pop("layout"))
    (project / PENDING_FILE).write_text(json.dumps(info, indent=1), encoding="utf-8")
    return project


def pending(project: Path) -> dict | None:
    """The import note of a project that has not imported its layout yet."""
    path = Path(project) / PENDING_FILE
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except ValueError:
        return None


def done(project: Path) -> None:
    (Path(project) / PENDING_FILE).unlink(missing_ok=True)
