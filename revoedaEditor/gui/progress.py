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
"""A progress bar in a window's status bar, for work that takes a while.

    with Progress(window, "Reading design", total) as progress:
        for index, record in enumerate(records):
            ...
            progress(index + 1)

The bar appears only once the work has run for a moment, so quick jobs do
not flash it. It is redrawn at most a few times a second, and it paints
only itself: the rest of the application waits for the work, as it would
without a bar. Without a window, or without a
status bar on it, every call does nothing: file readers can report
progress without knowing whether anyone is watching.
"""

from __future__ import annotations

import time

from PySide6.QtCore import QEvent
from PySide6.QtWidgets import QApplication, QLabel, QProgressBar

DELAY = 0.4  # seconds of work before the bar is shown
INTERVAL = 0.1  # seconds between redraws


class Progress:
    def __init__(self, window, text: str = "", total: int = 0):
        self.text = text
        self.total = total
        self.done = 0
        self._bar = self._label = self._status = None
        self._started = self._drawn = time.monotonic()
        status = getattr(window, "statusBar", None)
        if callable(status) and QApplication.instance() is not None:
            try:
                self._status = status()
            except (RuntimeError, TypeError):
                self._status = None

    def __enter__(self):
        return self

    def __exit__(self, *_error):
        self.close()
        return False

    def __call__(self, done: int | None = None, total: int | None = None,
                 text: str | None = None) -> None:
        """Report how far the work is. A new text starts a new stage."""
        if total is not None:
            self.total = total
        if done is not None:
            self.done = done
        stage = text is not None and text != self.text
        if stage:
            self.text = text
        if self._status is None:
            return
        now = time.monotonic()
        if now - self._started < DELAY or (not stage and now - self._drawn < INTERVAL):
            return
        self._drawn = now
        self._draw()

    def _draw(self) -> None:
        fresh = self._bar is None
        if fresh:
            self._label = QLabel()
            self._bar = QProgressBar()
            self._bar.setMaximumWidth(260)
            self._bar.setTextVisible(True)
            # permanent widgets stay in view while the bar shows a message
            self._status.addPermanentWidget(self._label)
            self._status.addPermanentWidget(self._bar)
            self._label.show()
            self._bar.show()
        self._label.setText(self.text)
        if self.total > 0:
            self._bar.setRange(0, 1000)
            self._bar.setValue(min(1000, int(1000 * self.done / self.total)))
        else:
            self._bar.setRange(0, 0)  # how much is left is not known
        # Paint the bar and nothing else. Letting the application work through
        # its waiting events here would also run whatever the job has queued
        # (a scene that is half filled, say), many times over.
        if fresh:
            QApplication.sendPostedEvents(self._status, QEvent.Type.LayoutRequest)
            self._status.repaint()
        self._label.repaint()
        self._bar.repaint()

    def close(self) -> None:
        if self._bar is not None:
            for widget in (self._bar, self._label):
                self._status.removeWidget(widget)
                widget.deleteLater()
            self._bar = self._label = None
