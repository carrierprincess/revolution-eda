# SPDX-License-Identifier: MPL-2.0
#
# RevoEDA — Independent fork of Revolution EDA
# Copyright (c) 2024-2026 Revolution Semiconductor
# Copyright (c) 2026 carrierprincess

"""Application update check against the release file on the project's site.

The site serves one small JSON file naming the newest release:
``{"version": "2.1.0", "url": "https://...", "notes": "..."}``. Reading it
sends nothing about the user or the machine. The address belongs to the
project and stays the same wherever the source is hosted, and the file can
name a pre-release.

``fetchLatestRelease`` is Qt-free and blocking — it runs on a worker thread
via :class:`startThread`. ``appUpdateChecker`` is throttled to once per
calendar day through QSettings. The check at start-up is on unless the
user turns it off in the Help menu (``automaticChecks``); every check is
off when ``REVOEDA_DISABLE_UPDATE_CHECK`` is set. ``REVOEDA_UPDATE_URL``
names another file of the same shape; the GitHub release shape
(``tag_name``/``html_url``) is read too.
"""

import json
import logging
import os
import re
import urllib.request
from datetime import date

from PySide6.QtCore import QObject, QThreadPool, Signal

import revoedaEditor
import revoedaEditor.backend.editFunctions as edf
from revoedaEditor.backend import pluginApi
from revoedaEditor.backend.startThread import startThread

DEFAULT_RELEASES_URL = "https://revoeda.com/dl/latest.json"
RELEASES_PAGE_URL = "https://revoeda.com/"
_KEY_AUTOMATIC = "appUpdateCheck/automatic"


_STAGES = {"dev": 0, "a": 1, "alpha": 1, "b": 2, "beta": 2, "rc": 3}
_STAGE_RE = re.compile(r"\d+(?:\.\d+)*[-.]?(dev|alpha|beta|rc|a|b)[-.]?(\d*)", re.IGNORECASE)


def _releaseKey(text: str) -> tuple:
    """A release's place in line: its numbers, then alpha < beta < rc < final."""
    numbers = pluginApi.parseVersion(text)
    stage = _STAGE_RE.search(text or "")
    if stage is None:
        return numbers, 9, 0  # a final release
    return numbers, _STAGES[stage.group(1).lower()], int(stage.group(2) or 0)


def releaseNewer(candidate: str, current: str) -> bool:
    """True when ``candidate`` is a later release than ``current``.

    2.0.0 is later than 2.0.0-beta.1, which is later than 2.0.0-alpha.2.
    """
    a, b = _releaseKey(candidate), _releaseKey(current)
    if not a[0]:
        return False
    width = max(len(a[0]), len(b[0]))
    pad = lambda numbers: tuple(numbers) + (0,) * (width - len(numbers))
    return (pad(a[0]), a[1], a[2]) > (pad(b[0]), b[1], b[2])


def automaticChecks() -> bool:
    """Whether the app looks for a newer release by itself at start-up."""
    if os.environ.get("REVOEDA_DISABLE_UPDATE_CHECK"):
        return False
    value = edf.appSettings().value(_KEY_AUTOMATIC, True)
    return str(value).lower() not in ("false", "0")


def setAutomaticChecks(on: bool) -> None:
    settings = edf.appSettings()
    settings.setValue(_KEY_AUTOMATIC, bool(on))
    settings.sync()


def fetchLatestRelease(url: str = DEFAULT_RELEASES_URL,
                       timeout: int = 5) -> dict:
    """Blocking latest-release fetch; returns a normalized manifest dict.

    ``{"version", "url", "notes"}``; ``version``/``url`` are empty strings
    when the response lacks them. Raises on network/HTTP errors so the
    worker's ``error`` signal fires.
    """
    req = urllib.request.Request(
        url,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": "revoeda-update-check",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    if not isinstance(data, dict):
        return {}
    # Accept both the GitHub shape and a minimal custom manifest.
    version = data.get("tag_name") or data.get("version") or ""
    urlOut = data.get("html_url") or data.get("url") or RELEASES_PAGE_URL
    notes = data.get("name") or data.get("notes") or ""
    return {
        "version": str(version),
        "url": str(urlOut),
        "notes": str(notes),
    }


class appUpdateChecker(QObject):
    """Background app update check; emits on the GUI thread via signals."""

    updateFound = Signal(dict)    # normalized manifest newer than this app
    checkFinished = Signal(dict)  # fetched manifest ({} when nothing parsed)
    checkFailed = Signal(str)     # fetch/parse error description

    _SETTINGS_FILE = edf.APP_SETTINGS_FILE
    _KEY_LAST = "appUpdateCheck/lastCheck"
    _KEY_LATEST = "appUpdateCheck/latest"

    def __init__(self, releasesUrl: str | None = None, parent=None):
        if releasesUrl is not None and not isinstance(releasesUrl, str):
            raise TypeError(
                f"releasesUrl must be a URL string, got {releasesUrl!r}; "
                "use parent= for the QObject parent"
            )
        super().__init__(parent)
        self.releasesUrl = (
            releasesUrl
            or os.environ.get("REVOEDA_UPDATE_URL")
            or DEFAULT_RELEASES_URL
        )
        self._appVersion = getattr(revoedaEditor, "__version__", "0.0.0")
        self.latestRelease: dict = {}
        self._worker = None
        self._threadPool = QThreadPool.globalInstance()
        self._settingsFile = self._SETTINGS_FILE

    def checkForUpdates(self, force: bool = False) -> bool:
        """Start a background fetch; returns True when started.

        Throttled to once per calendar day via QSettings unless ``force``;
        disabled entirely with ``REVOEDA_DISABLE_UPDATE_CHECK``.
        """
        if os.environ.get("REVOEDA_DISABLE_UPDATE_CHECK"):
            return False
        self._settingsFile.parent.mkdir(parents=True, exist_ok=True)
        from PySide6.QtCore import QSettings
        settings = QSettings(
            str(self._settingsFile), QSettings.IniFormat
        )
        today = date.today().isoformat()
        if not force and settings.value(self._KEY_LAST, "") == today:
            return False
        settings.setValue(self._KEY_LAST, today)
        worker = startThread(fetchLatestRelease, self.releasesUrl)
        worker.signals.result.connect(self._onReleaseFetched)
        worker.signals.error.connect(self._onFetchError)
        self._worker = worker  # keep alive until the pool finishes it
        self._threadPool.start(worker)
        return True

    def _onReleaseFetched(self, release: dict) -> None:
        """Normalize/cache the manifest; emit ``updateFound`` when newer."""
        self.latestRelease = release or {}
        from PySide6.QtCore import QSettings
        settings = QSettings(
            str(self._settingsFile), QSettings.IniFormat
        )
        settings.setValue(self._KEY_LATEST, json.dumps(self.latestRelease))
        settings.sync()
        version = self.latestRelease.get("version", "")
        if version and releaseNewer(version, self._appVersion):
            logging.getLogger("revoeda").info(
                f"Application update available: "
                f"{self._appVersion} -> {version} "
                f"({self.latestRelease.get('url', '')})"
            )
            self.updateFound.emit(self.latestRelease)
        self.checkFinished.emit(self.latestRelease)

    def _onFetchError(self, error) -> None:
        msg = str(error[-1]) if isinstance(error, tuple) else str(error)
        logging.getLogger("revoeda").info(
            f"Application update check failed: {msg}"
        )
        self.checkFailed.emit(msg)
        self.checkFinished.emit({})
