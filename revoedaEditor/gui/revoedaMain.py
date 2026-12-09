# SPDX-License-Identifier: MPL-2.0
#
# RevoEDA — Independent fork of Revolution EDA
# Copyright (c) 2024-2026 Revolution Semiconductor
# Copyright (c) 2026 carrierprincess

import json
import logging
import os
import re

import gdstk
import shutil
from datetime import date, timedelta
from functools import partial
from pathlib import Path
from typing import Any, Dict, List

from dotenv import load_dotenv
from PySide6.QtCore import (
    QObject,
    QRectF,
    QSize,
    Qt,
    QThread,
    QThreadPool,
    QTimer,
    QUrl,
    Signal,
    Slot,
)
from PySide6.QtGui import (
    QAction,
    QDesktopServices,
    QIcon,
    QImage,
    QActionGroup,
    QKeySequence,
    QPalette,
    QPixmap,
)
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QDockWidget,
    QFileDialog,
    QFrame,
    QGraphicsScene,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMdiArea,
    QMdiSubWindow,
    QMenu,
    QMessageBox,
    QPushButton,
    QSplitter,
    QTabBar,
    QToolBar,
    QToolButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

import revoedaEditor.backend.bindkeys as bkeys
import revoedaEditor.backend.kits as kits
import revoedaEditor.backend.tinyTapeoutFetch as ttf
import revoedaEditor.gui.tinyTapeoutImport as tti
import revoedaEditor.gui.standardCellsDialog as scd
import revoedaEditor.backend.dataDefinitions as ddef
import revoedaEditor.backend.editFunctions as edf
import revoedaEditor.backend.libraryMethods as libm
import revoedaEditor.backend.updateCheck as updateCheck
from revoedaEditor.backend import pluginApi
import revoedaEditor.fileio.importEDIF as impedif
import revoedaEditor.fileio.importGDS as igds
import revoedaEditor.fileio.importLayp as imlyp
import revoedaEditor.fileio.importMag as impmag
import revoedaEditor.fileio.importLefDef as implef
import revoedaEditor.fileio.cif as cif
import revoedaEditor.fileio.lefDef as lefdef
import revoedaEditor.gui.layoutMagExport as lmag
import revoedaEditor.fileio.magicTech as mtech
import revoedaEditor.fileio.importSpectre as impspectre
import revoedaEditor.fileio.importSpice as impspice
import revoedaEditor.fileio.importVacask as impvacask
import revoedaEditor.fileio.importVeriloga as impvlga
import revoedaEditor.fileio.importXschem as impx
import revoedaEditor.gui.progress as prog
from revoedaEditor.gui.newProject import newProjectDialog
import revoedaEditor.gui.fileDialogues as fd
import revoedaEditor.backend.itemIcons as itemIcons
import revoedaEditor.gui.flatFrameStyle as ffs
import revoedaEditor.gui.helpBrowser as hlp
import revoedaEditor.gui.iconTheme as icth
import revoedaEditor.gui.layoutWorkbench as lwb
import revoedaEditor.gui.libraryBrowser as libw
import revoedaEditor.gui.pythonConsole as pcon
import revoedaEditor.gui.revinit as revinit
import revoedaEditor.gui.stippleEditor as stip
from revoedaEditor.backend.projectManager import ProjectManager
from revoedaEditor.resources import resources  # noqa: F401


class _resilientStreamHandler(logging.StreamHandler):
    """StreamHandler that drops records when the console widget is torn down."""

    def emit(self, record):
        try:
            super().emit(record)
        except (OSError, RuntimeError, ValueError):
            pass

    def handleError(self, record):
        # emit() routes stream write failures through handleError; suppress the
        # "Logging error" traceback when the console stream can no longer write.
        pass


class EventLoopMonitor(QObject):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.check_event_loop)
        self.timer.start(1000)  # Check every second

    def check_event_loop(self):
        print("Event loop is responsive")


class pluginDiscoveryBanner(QFrame):
    browseRequested = Signal()
    dismissed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("pluginDiscoveryBanner")
        self.setFrameShape(QFrame.Shape.StyledPanel)
        layout = QHBoxLayout(self)
        text = QLabel(
            "Extend RevoEDA with custom simulation, "
            "verification, and productivity plugins."
        )
        text.setWordWrap(True)
        self.browseButton = QPushButton("Browse Plugins")
        self.dismissButton = QPushButton("Not now")
        layout.addWidget(text, 1)
        layout.addWidget(self.browseButton)
        layout.addWidget(self.dismissButton)
        self.browseButton.clicked.connect(self.browseRequested)
        self.dismissButton.clicked.connect(self.dismissed)


class appUpdateBanner(QFrame):
    downloadRequested = Signal()
    dismissed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("appUpdateBanner")
        self.setFrameShape(QFrame.Shape.StyledPanel)
        layout = QHBoxLayout(self)
        self.text = QLabel()
        self.text.setWordWrap(True)
        self.downloadButton = QPushButton("Download")
        self.dismissButton = QPushButton("Not now")
        layout.addWidget(self.text, 1)
        layout.addWidget(self.downloadButton)
        layout.addWidget(self.dismissButton)
        self.downloadButton.clicked.connect(self.downloadRequested)
        self.dismissButton.clicked.connect(self.dismissed)

    def setRelease(self, release: dict):
        version = release.get("version", "")
        notes = release.get("notes", "")
        label = f"RevoEDA {version} is available."
        if notes and notes != version:
            label += f" {notes}"
        self.text.setText(label)


class layoutNoticeBanner(QFrame):
    """A strip across the top of the window for something the user must know,
    such as layout shapes an import could not keep. It stays until dismissed."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("layoutNoticeBanner")
        self.setFrameShape(QFrame.Shape.StyledPanel)
        self.setStyleSheet("#layoutNoticeBanner { background: #5c1d1d; border: 1px solid #e5534b; }"
                           " #layoutNoticeBanner QLabel { color: #ffd8d3; font-weight: bold; }")
        layout = QHBoxLayout(self)
        self.text = QLabel()
        self.text.setWordWrap(True)
        self.text.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.dismissButton = QPushButton("Dismiss")
        layout.addWidget(self.text, 1)
        layout.addWidget(self.dismissButton)
        self.dismissButton.clicked.connect(lambda: self.setVisible(False))

    def show_(self, message: str) -> None:
        self.text.setText(message)
        self.setVisible(True)


class mainwContainer(QWidget):
    """Unified single-window IC Design Cockpit container (MDI workspace + bottom CIW console)."""

    def __init__(self, parent: "MainWindow"):
        super().__init__(parent=parent)
        self.mainWindow = parent
        self.mdiArea = QMdiArea(self)
        self.mdiArea.setViewMode(QMdiArea.ViewMode.SubWindowView)
        self.mdiArea.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.mdiArea.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.mdiArea.setTabsClosable(True)
        self.mdiArea.setTabsMovable(True)
        self.console = pcon.pythonConsole(globals())
        self.init_UI()

    def init_UI(self):
        self.console.writeoutput(
            f"Welcome to RevoEDA version {revinit.__version__}"
        )
        gLayout = QVBoxLayout()
        gLayout.setContentsMargins(4, 4, 4, 4)
        gLayout.setSpacing(4)
        self.appUpdateBanner = appUpdateBanner(self)
        self.appUpdateBanner.setVisible(False)
        self.appUpdateBanner.downloadRequested.connect(
            self.mainWindow.downloadAppUpdate)
        self.appUpdateBanner.dismissed.connect(
            self.mainWindow.dismissAppUpdate)
        gLayout.addWidget(self.appUpdateBanner)
        self.noticeBanner = layoutNoticeBanner(self)
        self.noticeBanner.setVisible(False)
        gLayout.addWidget(self.noticeBanner)
        self.pluginBanner = pluginDiscoveryBanner(self)
        self.pluginBanner.setVisible(False)
        self.pluginBanner.browseRequested.connect(
            self.mainWindow.browsePluginsFromBanner)
        self.pluginBanner.dismissed.connect(
            self.mainWindow.dismissPluginDiscovery)
        gLayout.addWidget(self.pluginBanner)

        self.workspaceSplitter = QSplitter(Qt.Orientation.Vertical, self)
        self.workspaceSplitter.addWidget(self.mdiArea)
        # the message pane starts as a thin strip: the last couple of lines
        # and the prompt. It can be dragged taller, or turned off.
        self.console.setMinimumHeight(44)
        self.workspaceSplitter.addWidget(self.console)
        self.workspaceSplitter.setStretchFactor(0, 1)
        self.workspaceSplitter.setStretchFactor(1, 0)
        self.workspaceSplitter.setSizes([2000, 56])
        gLayout.addWidget(self.workspaceSplitter, 1)
        self.setLayout(gLayout)


class MainWindow(QMainWindow):
    # Class-level constants
    WINDOW_SIZE = QSize(1680, 980)
    VIEW_TYPES = {
        "switch": ["schematic", "veriloga", "spice", "spectre", "vacask", "symbol"],
        "stop": ["symbol"],
    }
    PATHS = {
        "defaultPDK": "defaultPDK",
        "testbenches": "testbenches",
        "library": "library.json",
        "config": "revoeda.conf",
    }
    STATUS_READY = "Ready"

    # Signal definitions
    sceneSelectionChanged = Signal(QGraphicsScene)
    keyPressedView = Signal(int)
    symbolChanged = Signal(str, str, str)  # lib, cell, view

    def __init__(self) -> None:
        """Initialize the main application window."""
        super().__init__()

        # Initialize core components
        self._init_window()
        self._initDataStructures()
        self._initPaths()
        self._initAppComponents()
        self._loggerDef()

    def _init_window(self) -> None:
        """Initialize window properties and UI components."""
        try:
            # Set window size
            self.resize(self.WINDOW_SIZE)

            # Create UI elements
            self._createActions()
            self._createMenuBar()
            self._createWorkspaceToolBar()
            self._createTriggers()

            # Setup central widget
            self.centralW = mainwContainer(self)
            self.setCentralWidget(self.centralW)
            self.centralW.console.setVisible(self.toggleConsoleAction.isChecked())

            # Setup status bar
            self.mainW_statusbar = self.statusBar()
            self.mainW_statusbar.showMessage(self.STATUS_READY)
        except Exception as e:
            self._handleInitError("Window initialization failed", e)

    def _initDataStructures(self) -> None:
        """Initialize data structures and views."""

        self.switchViewList: List[str] = self.VIEW_TYPES["switch"]
        self.stopViewList: List[str] = self.VIEW_TYPES["stop"]
        self.openViews: Dict = {}
        self._mdiSubWindows: Dict = {}
        self.unifiedWorkspace: bool = True
        self.libraryDock: QDockWidget | None = None
        self._injectedMenuActions: list = []
        self._layersDock: QDockWidget | None = None
        self._dockedLsw: tuple | None = None
        self._libraryMenuActions: list = []
        self._lightIconCache: dict = {}
        self._flatFrameStyle = None
        self._restartingForProjectSwitch: bool = False
        self.autosaveEnabled: bool = True
        self.autosaveIntervalSec: int = 300
        self._savedSessionItems: list = []
        self.bindkeyMap: dict = {}
        self._pluginRegistryWindow = None
        self._pluginDiscoverySettings = None
        self._appUpdateChecker = None
        self._latestAppRelease: dict = {}
        self._manualUpdateCheck: bool = False
        self._manualUpdateFound: bool = False

    def _initPaths(self) -> None:
        """Initialize application paths."""

        try:
            self._app = QApplication.instance()
            projectDir = getattr(self._app, "_projectDir", None)
            if projectDir is not None:
                self.runPath = projectDir
            else:
                revoedaPathObj = getattr(self._app, "revoedaPathObj", None)
                if revoedaPathObj is not None:
                    self.runPath = revoedaPathObj.parent
                else:
                    self.runPath = Path.cwd()
            revoedaPdkPathObj = getattr(self._app, "revoedaPdkPathObj", None)
            if revoedaPdkPathObj is not None:
                self.pdkPath = revoedaPdkPathObj
            self.outputPrefixPath = self.runPath / self.PATHS["testbenches"]
            self.libraryPathObj = self.runPath / self.PATHS["library"]
            self.confFilePath = self.runPath / self.PATHS["config"]
            revoedaPluginPathObj = getattr(self._app, "revoedaPluginPathObj", None)
            self.pluginsPath: str = (
                str(revoedaPluginPathObj) if revoedaPluginPathObj is not None else ""
            )
            # self.pluginsPath: str = str(self._app.revoedaPluginPathObj) if hasattr(self._app,
            #     "revoedaPluginPathObj") else ""
        except Exception as e:
            self._handleInitError("Path initialization failed", e)

    def _initAppComponents(self) -> None:
        """Initialize application components and resources."""
        try:
            # Core application components
            # The instance is a revoedaApp (entrypoint subclass); duck-typed here
            # since importing it would run entrypoint side effects.
            self.app: Any = QApplication.instance()
            self.logger = logging.getLogger("revoeda")
            self._setupThreadPool()
            # Project manager (handles per-project config loading)
            self.projectManager = ProjectManager(self)
            # Library components — docked on the left inside the unified cockpit
            self.libraryDict = self.readLibDefFile(self.libraryPathObj)
            self.libraryBrowser = libw.libraryBrowser(self)
            self.libraryModel = self.libraryBrowser.designView.libraryModel
            self._setupLibraryDock()
            self._applyInterfaceOptions()

            # Quiet background check for plugin updates: results go to the
            # log; the registry window highlights outdated installs.
            pluginsObj = getattr(self.app, "pluginsObj", None)
            if pluginsObj is not None:
                pluginsObj.updatesChanged.connect(
                    self._updatePluginUpdatesAction)
                self._updatePluginUpdatesAction(pluginsObj.availableUpdates)
                if os.environ.get("REVOEDA_AUTO_UPDATE_CHECK") == "1":
                    pluginsObj.checkForUpdates()
                # Let plugins contribute menu items to the main window too —
                # the same hook the library browser and editors call.
                if hasattr(pluginsObj, 'applyPluginMenus'):
                    try:
                        pluginsObj.applyPluginMenus(self)
                    except Exception:
                        self.logger.exception('applyPluginMenus failed')

            # Quiet background check for application updates: a banner links
            # to the release page when GitHub has a newer tag than this build.
            self._appUpdateChecker = updateCheck.appUpdateChecker(parent=self)
            self._appUpdateChecker.updateFound.connect(self._onAppUpdateFound)
            self._appUpdateChecker.checkFinished.connect(
                self._onAppUpdateFinished)
            self._appUpdateChecker.checkFailed.connect(self._onAppUpdateFailed)
            if updateCheck.automaticChecks():
                self._appUpdateChecker.checkForUpdates()

            # Final initialization
            self.loadAppState()
            self._configurePluginDiscovery()
            self.bindkeyMap = bkeys.loadBindkeyMap(
                userPath=self.runPath / "bindkeys.json")

            # Populate the Recent Projects menu from persistent store
            self._updateRecentProjectsMenu()
        except Exception as e:
            self._handleInitError("Application component initialization failed", e)

    def _setupThreadPool(self) -> None:
        """Configure and initialize thread pool."""
        self.threadPool = QThreadPool.globalInstance()
        cpuCount = QThread.idealThreadCount()
        self.threadPool.setMaxThreadCount(max(2, cpuCount))
        self.threadPool.setExpiryTimeout(30000)

    def _handleInitError(self, message: str, error: Exception) -> None:
        """Handle initialization errors."""
        self.logger.error(f"{message}: {str(error)}")

    def _loggerDef(self):

        c_handler = _resilientStreamHandler(stream=self.centralW.console)
        c_handler.setLevel(self._consoleLogLevel())
        c_format = logging.Formatter("%(levelname)s - %(message)s")
        c_handler.setFormatter(c_format)
        self.logger.addHandler(c_handler)
        self._consoleLogHandler = c_handler
        self.logger.info(
            "Independent fork with modifications by carrierprincess "
            "(based on Revolution EDA, MPL-2.0)."
        )
        self.logger.info(
            "Home: https://revoeda.com"
        )

    def _setLayoutWorkbench(self, enabled: bool) -> None:
        """Switch the workbench layout controls for every open layout editor."""
        self._setInterfaceOption("layoutWorkbench", enabled)
        lwb.setEnabled(enabled and not self._classicInterfaceForced())
        for widget in list(self.openViews.values()):
            if hasattr(widget, "_workbenchSavedKeys") or type(widget).__name__ == "layoutEditor":
                lwb.applyKeymap(widget, lwb.enabled())
                try:
                    if not lwb.enabled():
                        widget.centralW.view.workbench.release()
                    widget.centralW.view.viewport().update()
                except (AttributeError, RuntimeError):
                    pass

    def _consoleInfoEnabled(self) -> bool:
        """Whether info-level messages are shown in the console (off by default)."""
        value = edf.appSettings().value("console/showInfo", False)
        if isinstance(value, str):
            return value.strip().lower() in ("1", "true", "yes", "on")
        return bool(value)

    def _consoleLogLevel(self) -> int:
        return logging.INFO if self._consoleInfoEnabled() else logging.WARNING

    def _setConsoleInfo(self, enabled: bool) -> None:
        settings = edf.appSettings()
        settings.setValue("console/showInfo", bool(enabled))
        settings.sync()
        handler = getattr(self, "_consoleLogHandler", None)
        if handler is not None:
            handler.setLevel(self._consoleLogLevel())

    def _createMenuBar(self):
        self.mainW_menubar = self.menuBar()
        self.mainW_menubar.setNativeMenuBar(False)
        # Returns QMenu object.
        self.menuFile = self.mainW_menubar.addMenu("&File")
        self.menuTools = self.mainW_menubar.addMenu("&Tools")
        self.pluginsMenu = self.mainW_menubar.addMenu("&Plugins")
        self.menuOptions = self.mainW_menubar.addMenu("&Options")
        self.menuWindow = self.mainW_menubar.addMenu("&Window")
        self.menuHelp = self.mainW_menubar.addMenu("&Help")
        self.menuFile.addAction(self.newProjectAction)
        self.menuFile.addAction(self.openProjectAction)
        self.recentProjectsMenu = self.menuFile.addMenu("Recent Projects")
        self.examplesMenu = self.menuFile.addMenu("Open Example")
        self.examplesMenu.setToolTipsVisible(True)
        for kit in kits.availableKits():
            if kit.hasExample:
                action = self.examplesMenu.addAction(f"Inverter on {kit.title}")
                action.setToolTip(kit.technology or kit.title)
                action.triggered.connect(partial(self.openExampleClick, kit))
        self._tinyTapeoutKit = ttf.tileKit()
        if self._tinyTapeoutKit is not None:
            action = self.menuFile.addAction("Import Tiny Tapeout Project...")
            action.setToolTip("Fetch a published Tiny Tapeout project from GitHub into a new project")
            action.triggered.connect(self.importTinyTapeoutClick)
        if scd.currentKit(self) is not None:
            action = self.menuFile.addAction("Add Standard Cells...")
            action.setToolTip("Fetch foundry standard cells into a library of this project")
            action.triggered.connect(self.addStandardCellsClick)
        self.menuFile.addSeparator()
        self.menuFile.addAction(self.exitAction)
        self.menuTools.addAction(self.libraryBrowserAction)
        self.importTools = self.menuTools.addMenu("&Import")
        self.librariesMenu = self.menuTools.addMenu("Libraries")
        self.pdksMenu = self.menuTools.addMenu("PDKs")
        self.menuTools.addAction(self.createStippleAction)
        self.importTools.addAction(self.importVerilogaAction)
        self.importTools.addAction(self.importSpiceAction)
        self.importTools.addAction(self.importSpectreAction)
        self.importTools.addAction(self.importVacaskAction)
        self.importTools.addAction(self.importLaypFileAction)
        self.importTools.addAction((self.importXschSymAction))
        self.importTools.addAction(self.importMagAction)
        self.importTools.addAction(self.importLefDefAction)
        self.importTools.addAction(self.importCifAction)
        self.importTools.addAction(self.importGDSAction)
        self.importTools.addAction(self.importEDIFAction)
        self.pluginsMenu.addAction(self.setupPluginsAction)
        self.pluginsMenu.addAction(self.pluginUpdatesAction)
        self.pdksMenu.addAction(self.setupPDKsAction)
        self.librariesMenu.addAction(self.setupLibrariesAction)
        self.menuOptions.addAction(self.optionsAction)
        self.consoleInfoAction = QAction("Show Info Messages In Console", self)
        self.consoleInfoAction.setCheckable(True)
        self.consoleInfoAction.setChecked(self._consoleInfoEnabled())
        self.consoleInfoAction.setToolTip(
            "Show routine progress messages in the console, not only "
            "warnings and errors")
        self.consoleInfoAction.toggled.connect(self._setConsoleInfo)
        self.menuOptions.addAction(self.consoleInfoAction)
        self.menuOptions.addAction(self.toggleConsoleAction)
        self.menuWindow.addAction(self.tileWindowsAction)
        self.menuWindow.addAction(self.cascadeWindowsAction)
        self.menuWindow.addAction(self.tabbedModeAction)
        self.menuWindow.addSeparator()
        self.menuWindow.addAction(self.popOutActiveAction)
        self.menuWindow.addAction(self.dockInAllAction)
        self.menuWindow.addSeparator()
        self.menuWindow.addAction(self.toggleLibraryDockAction)
        self.menuWindow.addAction(self.toggleConsoleAction)
        self.menuWindow.addSeparator()
        self.menuInterface = self.menuWindow.addMenu("Interface")
        self.menuInterface.addAction(self.mergeMenusAction)
        self.menuInterface.addAction(self.compactLibraryAction)
        self.menuInterface.addAction(self.layersDockAction)
        self.menuInterface.addAction(self.flatFramesAction)
        self.menuInterface.addAction(self.smoothCanvasAction)
        self.menuInterface.addAction(self.layoutWorkbenchAction)
        self.menuInterface.addAction(self.vectorIconsAction)
        self.menuInterface.addAction(self.adaptIconsAction)
        self.menuTheme = self.menuOptions.addMenu("Theme")
        for action in self.themeActions.actions():
            self.menuTheme.addAction(action)
        self.menuHelp.addAction(self.helpAction)
        self.menuHelp.addAction(self.licenseAction)
        self.menuHelp.addAction(self.checkUpdatesAction)
        self.menuHelp.addAction(self.autoUpdateCheckAction)
        self.menuHelp.addAction(self.aboutAction)
        self.menuOptions.addAction(self.optionsAction)

    def _createActions(self):
        self.newProjectAction = QAction("New Project...", self)
        self.newProjectAction.setShortcut("Ctrl+Shift+N")
        self.newProjectAction.setToolTip("Start an empty project on one of the process kits")
        self.openProjectAction = QAction("Open Project...", self)
        self.openProjectAction.setShortcut("Ctrl+Shift+O")
        exitIcon = QIcon(":/icons/external.png")
        self.exitAction = QAction(exitIcon, "Exit", self)
        self.exitAction.setShortcut("Ctrl+Q")
        importVerilogaIcon = QIcon(":/icons/document-import.png")
        self.importVerilogaAction = QAction(
            importVerilogaIcon, "Import Verilog-a file..."
        )
        self.importSpiceAction = QAction(
            importVerilogaIcon, "Import Spice file...", self
        )
        self.importSpectreAction = QAction(
            importVerilogaIcon, "Import Spectre file...", self
        )
        self.importVacaskAction = QAction(
            importVerilogaIcon, "Import VACASK file...", self
        )
        self.importLaypFileAction = QAction(
            importVerilogaIcon, "Import Layer Properties File (.lyp)...", self
        )
        self.importXschSymAction = QAction(
            importVerilogaIcon, "Import Xschem Schematics and Symbols...", self
        )
        self.importMagAction = QAction(importVerilogaIcon, "Import Magic Layouts (.mag)...", self)
        self.importMagAction.setToolTip(
            "Read .mag layouts as mask layers, by the rules of the kit's technology file")
        self.importLefDefAction = QAction(importVerilogaIcon, "Import LEF/DEF...", self)
        self.importLefDefAction.setToolTip(
            "Read LEF cell abstracts, and DEF designs placed and wired with them, as layouts")
        self.importCifAction = QAction(importVerilogaIcon, "Import CIF...", self)
        self.importCifAction.setToolTip("Read CIF layouts, with the kit's own layer names")
        self.importGDSAction = QAction(importVerilogaIcon, "Import GDS or OASIS...", self)
        self.importGDSAction.setToolTip("Import a GDS or OASIS file as layouts")
        self.importEDIFAction = QAction(
            importVerilogaIcon, "Import EDIF Schematic...", self
        )
        self.importEDIFAction.setToolTip("Import EDIF to Schematic")
        openLibIcon = QIcon(":/icons/database--pencil.png")
        self.libraryBrowserAction = QAction(openLibIcon, "Library Browser", self)
        optionsIcon = QIcon(":/icons/resource-monitor.png")
        self.optionsAction = QAction(optionsIcon, "Options...", self)
        self.createStippleAction = QAction("Create Stipple...", self)
        self.setupPluginsAction = QAction("Browse Plugins...", self)
        self.pluginUpdatesAction = QAction("Updates", self)
        self.setupPDKsAction = QAction("Setup PDK...", self)
        self.setupLibrariesAction = QAction("Setup Libraries", self)
        helpIcon = QIcon(":/icons/document-arrow.png")
        self.helpAction = QAction(helpIcon, "Help...", self)
        self.aboutIcon = QIcon(":/icons/information.png")
        self.aboutAction = QAction(self.aboutIcon, "About", self)
        licenseIcon = QIcon(":/icons/document-text.png")
        self.licenseAction = QAction(licenseIcon, "License...", self)
        self.checkUpdatesAction = QAction("Check for Updates...", self)
        self.autoUpdateCheckAction = QAction("Check for Updates Automatically", self)
        self.autoUpdateCheckAction.setCheckable(True)
        self.autoUpdateCheckAction.setChecked(updateCheck.automaticChecks())
        self.autoUpdateCheckAction.setToolTip(
            "Once a day at start-up, read the release file on revoeda.com. "
            "Nothing about you or this machine is sent.")
        self.tileWindowsAction = QAction("Tile Windows", self)
        self.cascadeWindowsAction = QAction("Cascade Windows", self)
        self.tabbedModeAction = QAction("Tabbed Workspace View", self)
        self.tabbedModeAction.setCheckable(True)
        self.popOutActiveAction = QAction("Pop Out Active Window", self)
        self.dockInAllAction = QAction("Dock All Windows In", self)
        self.toggleLibraryDockAction = QAction("Library Manager Dock", self)
        self.toggleLibraryDockAction.setCheckable(True)
        self.toggleLibraryDockAction.setChecked(True)
        self.toggleConsoleAction = QAction("Message Pane", self)
        self.toggleConsoleAction.setToolTip(
            "The strip of messages and the command prompt along the bottom")
        self.toggleConsoleAction.setCheckable(True)
        self.toggleConsoleAction.setChecked(
            str(edf.appSettings().value("interface/messagePane", "true")).lower() != "false")
        self.mergeMenusAction = QAction("Editor Menus In Main Menu Bar", self)
        self.mergeMenusAction.setCheckable(True)
        self.compactLibraryAction = QAction("Compact Library Panel", self)
        self.compactLibraryAction.setCheckable(True)
        self.layersDockAction = QAction("Layers Panel As Side Dock", self)
        self.layersDockAction.setCheckable(True)
        import revoedaEditor.gui.theme as theme
        self.themeActions = QActionGroup(self)
        using = getattr(QApplication.instance(), "themeName", None) or theme.chosen()
        for name, text in (("dark", "Dark"), ("light", "Light"),
                           ("system", "Follow The Desktop")):
            action = QAction(text, self)
            action.setCheckable(True)
            action.setData(name)
            action.setChecked(name == using)
            self.themeActions.addAction(action)
        self.themeActions.triggered.connect(lambda action: self.setTheme(action.data()))
        self.adaptIconsAction = QAction("Lighten Icons On Dark Theme", self)
        self.adaptIconsAction.setCheckable(True)
        self.vectorIconsAction = QAction("Sharp Vector Icons", self)
        self.vectorIconsAction.setCheckable(True)
        self.flatFramesAction = QAction("Flat Square Window Frames", self)
        self.flatFramesAction.setCheckable(True)
        self.smoothCanvasAction = QAction("Smooth Canvas Drawing", self)
        self.smoothCanvasAction.setCheckable(True)
        self.smoothCanvasAction.setToolTip(
            "Anti-alias schematic and layout drawing. Applies to editors "
            "opened after the change.")
        self.layoutWorkbenchAction = QAction("Workbench Layout Controls", self)
        self.layoutWorkbenchAction.setCheckable(True)
        self.layoutWorkbenchAction.setToolTip(
            "Zoom about the cursor, middle-drag panning, world view, "
            "magnifier, layer hopping and the workbench layout keys")
        self.quickRunSimAction = QAction(QIcon(":/icons/application-run.png"), "Testbench (F7)", self)
        self.quickRunSimAction.setShortcut(QKeySequence(Qt.Key.Key_F7))
        self.quickRunSimAction.setToolTip(
            "Testbench: run the cell in front and show its results (F7)")
        self.quickPlotAction = QAction(QIcon(":/icons/application-wave.png"), "Plot", self)
        self.quickPlotAction.setShortcut(QKeySequence(Qt.Key.Key_F8))
        self.quickPlotAction.setToolTip(
            "Plot the results of the last simulation without running again (F8)")

    def _createWorkspaceToolBar(self):
        self.workspaceToolbar = QToolBar("Workspace Cockpit", self)
        self.workspaceToolbar.setMovable(False)
        self.workspaceToolbar.setIconSize(QSize(16, 16))
        # icons only: what each does is in its tooltip
        self.workspaceToolbar.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
        self.workspaceToolbar.setIconSize(QSize(20, 20))
        if self.openProjectAction.icon().isNull():
            self.openProjectAction.setIcon(QIcon(":/icons/home.png"))
        self.openProjectAction.setIconText("Open Project")
        self.libraryBrowserAction.setIconText("Library")
        self.quickRunSimAction.setIconText("Testbench")
        self.quickPlotAction.setIconText("Plot")
        self.openProjectAction.setToolTip("Open a project")
        self.libraryBrowserAction.setToolTip("Show the library of cells")
        self.addToolBar(Qt.ToolBarArea.TopToolBarArea, self.workspaceToolbar)
        self.workspaceToolbar.addAction(self.openProjectAction)
        self.workspaceToolbar.addAction(self.libraryBrowserAction)
        self.workspaceToolbar.addSeparator()
        # one button for the testbench: it runs it and shows the results.
        # Showing the last results again without a run stays on F8.
        self.workspaceToolbar.addAction(self.quickRunSimAction)
        self.addAction(self.quickPlotAction)
        self.workspaceToolbar.addSeparator()
        self.workspaceToolbar.addAction(self.tabbedModeAction)
        self.workspaceToolbar.addAction(self.tileWindowsAction)
        self.tabbedModeAction.setToolTip("Show cellviews as tabs")
        self.tileWindowsAction.setToolTip("Tile cellviews side by side")

    def _createTriggers(self):
        self.exitAction.triggered.connect(self.exitApp)
        self.libraryBrowserAction.triggered.connect(self.libraryBrowserClick)
        self.importVerilogaAction.triggered.connect(self.importVerilogaClick)
        self.importSpiceAction.triggered.connect(self.importSpiceClick)
        self.importSpectreAction.triggered.connect(self.importSpectreClick)
        self.importVacaskAction.triggered.connect(self.importVacaskClick)
        self.importLaypFileAction.triggered.connect(self.importLaypClick)
        self.importXschSymAction.triggered.connect(self.importXschSymClick)
        self.importMagAction.triggered.connect(self.importMagClick)
        self.importLefDefAction.triggered.connect(self.importLefDefClick)
        self.importCifAction.triggered.connect(self.importCifClick)
        self.optionsAction.triggered.connect(self.optionsClick)
        self.importGDSAction.triggered.connect(self.importGDSClick)
        self.importEDIFAction.triggered.connect(self.importEDIFClick)
        self.createStippleAction.triggered.connect(self.createStippleClick)
        self.setupPluginsAction.triggered.connect(self.setupPluginsClick)
        self.pluginUpdatesAction.triggered.connect(self.setupPluginsClick)
        self.setupPDKsAction.triggered.connect(self.setupPDKsClick)
        self.setupLibrariesAction.triggered.connect(self.setupLibrariesClick)
        self.openProjectAction.triggered.connect(self.openProjectClick)
        self.newProjectAction.triggered.connect(self.newProjectClick)
        self.helpAction.triggered.connect(self.helpClick)
        self.aboutAction.triggered.connect(self.aboutClick)
        self.licenseAction.triggered.connect(self.licenseClick)
        self.checkUpdatesAction.triggered.connect(self.checkUpdatesClick)
        self.autoUpdateCheckAction.toggled.connect(updateCheck.setAutomaticChecks)
        self.tileWindowsAction.triggered.connect(self._tileFromMenu)
        self.cascadeWindowsAction.triggered.connect(self._cascadeFromMenu)
        self.tabbedModeAction.toggled.connect(self.setTabbedWorkspaceMode)
        self.popOutActiveAction.triggered.connect(self.popOutActiveWorkspaceWindow)
        self.dockInAllAction.triggered.connect(self.dockInAllWorkspaceWindows)
        self.toggleLibraryDockAction.toggled.connect(self._toggleLibraryDock)
        self.toggleConsoleAction.toggled.connect(self._toggleConsolePane)
        self.mergeMenusAction.toggled.connect(self._setMergeEditorMenus)
        self.compactLibraryAction.toggled.connect(self._setCompactLibraryPanel)
        self.layersDockAction.toggled.connect(self._setLayersDock)
        self.adaptIconsAction.toggled.connect(self._setAdaptIcons)
        self.vectorIconsAction.toggled.connect(self._setVectorIcons)
        self.flatFramesAction.toggled.connect(self._setFlatFrames)
        self.smoothCanvasAction.toggled.connect(
            lambda checked: self._setInterfaceOption("smoothCanvas", checked))
        self.layoutWorkbenchAction.toggled.connect(self._setLayoutWorkbench)
        self.quickRunSimAction.triggered.connect(self._launchQuickSim)
        self.quickPlotAction.triggered.connect(self._launchQuickPlot)

    def readLibDefFile(self, libPath: Path):
        libraryDict = dict()
        data = dict()
        if libPath.exists():
            with libPath.open(mode="r") as f:
                data = json.load(f)
            if data.get("libdefs") is not None:
                for key, value in data["libdefs"].items():
                    libraryDict[key] = Path(value)
            elif data.get("include") is not None:
                for item in data.get("include"):
                    libraryDict.update(self.readLibDefFile(Path(item)))
        return libraryDict

    def openProjectClick(self):
        """Handle File → Open Project action. Restarts the app with the new project."""
        selected_dir = QFileDialog.getExistingDirectory(
            self,
            "Open Project Directory",
            str(Path.cwd()),
        )
        if selected_dir:
            self.projectManager.switch_project(Path(selected_dir))

    def newProjectClick(self):
        """File → New Project: pick a name, a folder and a kit; restarts into it."""
        dialog = newProjectDialog(self, kits.availableKits(), Path.home() / "revoeda_projects")
        if dialog.exec() == QDialog.DialogCode.Accepted and dialog.project is not None:
            self.projectManager.switch_project(dialog.project)

    def addStandardCellsClick(self):
        """File → Add Standard Cells: foundry cells into this project's cell library."""
        kit = scd.currentKit(self)
        if kit is not None:
            scd.addCellsDialog(self, kit.standardCells).exec()

    def importTinyTapeoutClick(self):
        """File → Import Tiny Tapeout Project: fetch it, then restart into the new project,
        which imports the layout as it opens."""
        dialog = tti.importProjectDialog(self, self._tinyTapeoutKit,
                                         Path.home() / "revoeda_projects")
        if dialog.exec() == QDialog.DialogCode.Accepted and dialog.project is not None:
            self.projectManager.switch_project(dialog.project)

    def openExampleClick(self, kit):
        """File → Open Example: write the kit's example once, then restart into it."""
        try:
            project = kits.exampleProject(Path.home() / "revoeda_projects", kit)
        except (OSError, ValueError) as error:
            self.logger.error(f"Could not open the {kit.title} example: {error}")
            return
        self.projectManager.switch_project(project)

    def _updateRecentProjectsMenu(self):
        """Rebuild the Recent Projects submenu from the store."""
        self.recentProjectsMenu.clear()
        projects = self.projectManager._recent_store.projects

        if not projects:
            no_recent = self.recentProjectsMenu.addAction("No recent projects")
            no_recent.setEnabled(False)
            return

        for path in projects:
            action = self.recentProjectsMenu.addAction(path.name)
            action.setToolTip(str(path))
            if path.exists():
                action.triggered.connect(partial(self._openRecentProject, path))
            else:
                action.setEnabled(False)

    def _openRecentProject(self, path: Path):
        """Handle click on a recent project entry. Restarts the app."""
        if not path.exists():
            QMessageBox.warning(
                self,
                "Recent Project",
                f"Project directory not found:\n{path}",
            )
            self.projectManager._recent_store.remove(path)
            self._updateRecentProjectsMenu()
            return

        self.projectManager.switch_project(path)

    # open or focus docked library browser
    def libraryBrowserClick(self):
        if self.libraryDock is not None:
            self.libraryDock.show()
            self.libraryDock.raise_()
            self.toggleLibraryDockAction.setChecked(True)
        else:
            self.libraryBrowser.show()
            self.libraryBrowser.raise_()

    def _setupLibraryDock(self) -> None:
        """Dock the Library Browser cleanly on the left side of the cockpit."""
        self.libraryBrowser.setWindowFlags(Qt.WindowType.Widget)
        self.libraryBrowser.setMinimumWidth(270)
        dock = QDockWidget("Library Manager", self)
        dock.setObjectName("LibraryManagerDock")
        dock.setAllowedAreas(
            Qt.DockWidgetArea.LeftDockWidgetArea | Qt.DockWidgetArea.RightDockWidgetArea
        )
        dock.setWidget(self.libraryBrowser)
        dock.visibilityChanged.connect(
            lambda vis: self.toggleLibraryDockAction.blockSignals(True)
            or self.toggleLibraryDockAction.setChecked(vis)
            or self.toggleLibraryDockAction.blockSignals(False)
        )
        self.addDockWidget(Qt.DockWidgetArea.LeftDockWidgetArea, dock)
        self.resizeDocks([dock], [310], Qt.Orientation.Horizontal)
        # Switch the docked browser to compact hierarchical Tree View by default
        try:
            self.libraryBrowser.selectTreeViewAction.setChecked(True)
            self.libraryBrowser.selectTreeViewClick()
            tv = getattr(self.libraryBrowser.designView, "treeView", None)
            if tv is not None:
                tv.collapseAll()  # libraries open on demand
        except Exception:
            pass
        self.libraryDock = dock

    def _toggleLibraryDock(self, visible: bool) -> None:
        if self.libraryDock is not None:
            self.libraryDock.setVisible(visible)

    def _toggleConsolePane(self, visible: bool) -> None:
        self.centralW.console.setVisible(visible)
        edf.appSettings().setValue("interface/messagePane", "true" if visible else "false")

    def _launchQuickSim(self) -> None:
        from revoedaEditor.features import sim as revsim
        def isSchematic(w) -> bool:
            return getattr(getattr(w, "viewItem", None), "viewType", "") == "schematic"

        activeSub = self.centralW.mdiArea.activeSubWindow()
        target = activeSub.widget() if activeSub is not None else None
        if isinstance(target, revsim.SimMainWindow):
            target.netlistAndRun()  # Run Sim on a bench runs that bench
            return
        if not isSchematic(target):
            # from a layout (or any other window) simulate that cell's
            # schematic when it is open, otherwise the first open schematic
            schematics = [w for w in self.openViews.values() if isSchematic(w)]
            sameCell = [
                w for w in schematics
                if (getattr(w, "libName", None), getattr(w, "cellName", None))
                == (getattr(target, "libName", ""), getattr(target, "cellName", ""))
            ]
            target = (sameCell or schematics or [None])[0]
        if target is None:
            win = revsim.SimMainWindow()
            self.registerWorkspaceWindow(win)
            return
        def openBench(libName: str, cellName: str):
            # one bench per cell: a second press reruns it, not a new window
            for candidate in list(getattr(self, "_simWindows", [])):
                try:
                    design = candidate.benchState.get("design", {})
                    shown = candidate.isVisible() or getattr(candidate, "_dock", None) is not None
                    if (shown and design.get("lib") == libName
                            and design.get("cell") == cellName):
                        return candidate
                except RuntimeError:  # the window was closed and deleted
                    self._simWindows.remove(candidate)
            return None

        libName, cellName = target.libName, target.cellName
        win = openBench(libName, cellName)
        if win is None:
            # A cell with no source of its own cannot show anything: run the
            # testbench that instantiates it when the library has one.
            probe = revsim.SimMainWindow(schematicWindow=target)
            try:
                hasSources = revsim.deckHasSources(probe.buildCompleteNetlistText())
            except Exception:
                hasSources = True  # cannot tell; run the cell as asked
            probe.deleteLater()
            if not hasSources:
                benches = revsim.testbenchCellsFor(self.libraryDict, libName, cellName)
                if benches:
                    tbLib, tbCell = benches[0]
                    win = openBench(tbLib, tbCell) or revsim.startRevoedasimForCell(
                        self.libraryDict, tbLib, tbCell)
                    if win is not None:
                        self.logger.info(
                            f"{libName}/{cellName} has no sources; running its "
                            f"testbench {tbLib}/{tbCell}")
        if win is None:
            win = revsim.startRevoedasim(target)
        else:
            win.bringForward()
        wanted = self.__dict__.pop("_nextRunPostLayout", None)
        if wanted is not None:  # asked for by the parasitics panel
            win.postLayoutCheck.setChecked(bool(wanted))
        QTimer.singleShot(0, win.netlistAndRun)

    def simulateWithParasitics(self) -> None:
        """Run the simulation of the cell in front with its extracted wiring."""
        self._nextRunPostLayout = True
        self._launchQuickSim()

    def _launchQuickPlot(self) -> None:
        """Plot: the results of the last simulation, without running again.

        The bench in front is asked first, then the bench of the cell in
        front, then whichever bench ran last. With no results anywhere, the
        waveform window opens empty, for a results file to be loaded into.
        """
        from revoedaEditor.features import plot as revplot
        from revoedaEditor.features import sim as revsim

        benches = []
        for bench in list(getattr(self, "_simWindows", [])):
            try:
                if bench.hasResults():
                    benches.append(bench)
            except RuntimeError:  # the bench was closed and deleted
                continue
        activeSub = self.centralW.mdiArea.activeSubWindow()
        front = activeSub.widget() if activeSub is not None else None
        chosen = front if isinstance(front, revsim.SimMainWindow) and front in benches else None
        if chosen is None and front is not None:
            cell = (getattr(front, "libName", None), getattr(front, "cellName", None))
            chosen = next((b for b in reversed(benches)
                           if (b.benchState.get("design", {}).get("lib"),
                               b.benchState.get("design", {}).get("cell")) == cell), None)
        if chosen is None and benches:
            chosen = benches[-1]
        if chosen is not None:
            chosen.plotLastResults()
            return
        revplot.openStandalonePlotter(self)
        self.statusBar().showMessage(
            "No results yet. Run the testbench (F7), or open a results file in this window.", 8000)

    def registerWorkspaceWindow(self, widget: QWidget, autoTile: bool = False) -> QMdiSubWindow | None:
        """Embed an editor, simulator, or waveform window inside the central QMdiArea."""
        if not getattr(self, "unifiedWorkspace", True):
            widget.show()
            widget.raise_()
            return None

        mdi = self.centralW.mdiArea
        existing = self._mdiSubWindows.get(id(widget))
        if existing is not None:
            try:
                if existing in mdi.subWindowList():
                    existing.showNormal()
                    existing.show()
                    mdi.setActiveSubWindow(existing)
                    widget.show()
                    return existing
            except RuntimeError:
                self._mdiSubWindows.pop(id(widget), None)

        widget.setWindowFlags(Qt.WindowType.Widget)
        sub = QMdiSubWindow()
        sub.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        sub.setWidget(widget)
        sub.setWindowTitle(self._workspaceTitle(widget))
        if not widget.windowIcon().isNull():
            sub.setWindowIcon(widget.windowIcon())
        widget.windowTitleChanged.connect(
            lambda _t, w=widget, s=sub: self._refreshWorkspaceTitle(w, s))
        wid = id(widget)
        sub.destroyed.connect(lambda *_: self._mdiSubWindows.pop(wid, None))
        sub.destroyed.connect(
            lambda *_: QTimer.singleShot(0, self._syncWorkspaceChrome))
        mdi.addSubWindow(sub)
        self._mdiSubWindows[wid] = sub
        if self.mergeMenusAction.isChecked():
            self._setEmbeddedMenuBarVisible(widget, False)
        self._adaptIcons(widget)
        self._applyFrameStyle(sub)

        vp = mdi.viewport().size()
        w = max(560, int(vp.width() * 0.48)) if vp.width() > 400 else 720
        h = max(420, int(vp.height() * 0.85)) if vp.height() > 300 else 560
        sub.resize(w, h)
        sub.show()
        widget.show()
        mdi.setActiveSubWindow(sub)
        if self._tabbedWorkspace():
            sub.showMaximized()
        if autoTile or not self._tabbedWorkspace():
            self.tileWorkspaceWindows()
        return sub

    def tileWorkspaceWindows(self) -> None:
        if self.centralW.mdiArea.viewMode() == QMdiArea.ViewMode.TabbedView:
            return
        self.centralW.mdiArea.tileSubWindows()
        for w in list(self.openViews.values()):
            sc = getattr(getattr(w, "centralW", None), "scene", None)
            if sc is not None and hasattr(sc, "fitItemsInView"):
                QTimer.singleShot(10, sc.fitItemsInView)

    def _tileFromMenu(self) -> None:
        """Tile on request: leaves tabbed view first, since tabs cannot tile."""
        self.tabbedModeAction.setChecked(False)
        for sub in self.centralW.mdiArea.subWindowList():
            sub.showNormal()
        self.tileWorkspaceWindows()

    def _cascadeFromMenu(self) -> None:
        self.tabbedModeAction.setChecked(False)
        for sub in self.centralW.mdiArea.subWindowList():
            sub.showNormal()
        self.cascadeWorkspaceWindows()

    def cascadeWorkspaceWindows(self) -> None:
        self.centralW.mdiArea.cascadeSubWindows()

    def setTabbedWorkspaceMode(self, tabbed: bool) -> None:
        mdi = self.centralW.mdiArea
        mdi.setViewMode(
            QMdiArea.ViewMode.TabbedView if tabbed else QMdiArea.ViewMode.SubWindowView
        )
        if tabbed:
            mdi.setDocumentMode(True)
            tabBar = mdi.findChild(QTabBar)
            if tabBar is not None:
                tabBar.setExpanding(False)
                tabBar.setUsesScrollButtons(True)
        self._setInterfaceOption("tabbedWorkspace", tabbed)
        self._syncWorkspaceChrome()

    def popOutActiveWorkspaceWindow(self) -> None:
        mdi = self.centralW.mdiArea
        sub = mdi.activeSubWindow()
        if sub is None:
            return
        widget = sub.widget()
        if widget is None:
            return
        self._returnDockedLsw()
        self._clearInjectedMenus()
        self._setEmbeddedMenuBarVisible(widget, True)
        sub.setWidget(None)
        mdi.removeSubWindow(sub)
        sub.deleteLater()
        self._mdiSubWindows.pop(id(widget), None)
        widget.setParent(None)
        widget.setWindowFlags(Qt.WindowType.Window)
        widget.resize(1100, 720)
        widget.show()
        widget.raise_()
        self._syncWorkspaceChrome()

    def dockInAllWorkspaceWindows(self) -> None:
        candidates = list(self.openViews.values()) + list(getattr(self, "_simWindows", [])) + list(getattr(self, "_plotWindows", []))
        for w in candidates:
            if w is not None and id(w) not in self._mdiSubWindows:
                try:
                    if w.isVisible():
                        self.registerWorkspaceWindow(w)
                except RuntimeError:
                    pass
        if len(self.centralW.mdiArea.subWindowList()) > 1:
            self.tileWorkspaceWindows()

    # ------------------------------------------------------------------
    # Interface options. Each one is a checkable item under
    # Window > Interface (tabs: Window > Tabbed Workspace View), stored in
    # ~/.revoeda/revoeda_settings.ini under [interface]. Starting with
    # REVOEDA_CLASSIC_UI=1 turns all of them off for that run without
    # changing the stored choices.
    # ------------------------------------------------------------------

    INTERFACE_DEFAULTS = {
        "tabbedWorkspace": False,
        "mergeEditorMenus": True,
        "compactLibraryPanel": True,
        "layersDock": True,
        "adaptIcons": True,
        "vectorIcons": True,
        "flatWindowFrames": True,
        "smoothCanvas": True,
        "layoutWorkbench": True,
    }

    @staticmethod
    def _classicInterfaceForced() -> bool:
        return os.environ.get("REVOEDA_CLASSIC_UI") == "1"

    def _interfaceOption(self, key: str) -> bool:
        if self._classicInterfaceForced():
            return False
        value = edf.appSettings().value(
            f"interface/{key}", self.INTERFACE_DEFAULTS[key])
        if isinstance(value, str):
            return value.strip().lower() in ("1", "true", "yes", "on")
        return bool(value)

    def _setInterfaceOption(self, key: str, value: bool) -> None:
        if self._classicInterfaceForced() or getattr(
                self, "_applyingInterfaceOptions", False):
            return
        settings = edf.appSettings()
        settings.setValue(f"interface/{key}", bool(value))
        settings.sync()

    def _applyInterfaceOptions(self) -> None:
        """Apply the stored interface options once the workspace exists."""
        self.centralW.mdiArea.subWindowActivated.connect(
            self._syncWorkspaceChrome)
        self._applyingInterfaceOptions = True
        try:
            self.tabbedModeAction.setChecked(
                self._interfaceOption("tabbedWorkspace"))
            self.mergeMenusAction.setChecked(
                self._interfaceOption("mergeEditorMenus"))
            self.compactLibraryAction.setChecked(
                self._interfaceOption("compactLibraryPanel"))
            self.layersDockAction.setChecked(
                self._interfaceOption("layersDock"))
            self.adaptIconsAction.setChecked(
                self._interfaceOption("adaptIcons"))
            self.vectorIconsAction.setChecked(
                self._interfaceOption("vectorIcons"))
            self.smoothCanvasAction.setChecked(
                self._interfaceOption("smoothCanvas"))
            self.layoutWorkbenchAction.setChecked(
                self._interfaceOption("layoutWorkbench"))
            self.flatFramesAction.setChecked(
                self._interfaceOption("flatWindowFrames"))
        finally:
            self._applyingInterfaceOptions = False

    @staticmethod
    def _menuKey(text: str) -> str:
        return text.replace("&", "").strip().lower()

    def _workspaceTitle(self, widget: QWidget) -> str:
        cellName = getattr(widget, "cellName", None)
        viewName = getattr(widget, "viewName", None)
        if cellName and viewName:
            return f"{cellName} \u00b7 {viewName}"
        return widget.windowTitle() or "CellView"

    def _refreshWorkspaceTitle(self, widget: QWidget, sub: QMdiSubWindow) -> None:
        try:
            sub.setWindowTitle(self._workspaceTitle(widget))
        except RuntimeError:
            pass

    def _tabbedWorkspace(self) -> bool:
        return (self.centralW.mdiArea.viewMode()
                == QMdiArea.ViewMode.TabbedView)

    def _activeWorkspaceWidget(self) -> QWidget | None:
        sub = self.centralW.mdiArea.currentSubWindow()
        try:
            return sub.widget() if sub is not None else None
        except RuntimeError:
            return None

    def _syncWorkspaceChrome(self, *_args) -> None:
        """Point the main menu bar and the Layers dock at the active cellview."""
        widget = self._activeWorkspaceWidget()
        if self._tabbedWorkspace():
            sub = self.centralW.mdiArea.currentSubWindow()
            if sub is not None and not sub.isMaximized():
                sub.showMaximized()
        self._clearInjectedMenus()
        if self.mergeMenusAction.isChecked() and isinstance(widget, QMainWindow):
            self._injectEditorMenus(widget)
        self._syncLayersDock(widget)

    @staticmethod
    def _setEmbeddedMenuBarVisible(widget: QWidget | None, visible: bool) -> None:
        if isinstance(widget, QMainWindow):
            try:
                widget.menuBar().setVisible(visible)
            except RuntimeError:
                pass

    def _setMergeEditorMenus(self, merge: bool) -> None:
        self._setInterfaceOption("mergeEditorMenus", merge)
        for sub in self.centralW.mdiArea.subWindowList():
            self._setEmbeddedMenuBarVisible(sub.widget(), not merge)
        self._syncWorkspaceChrome()

    def _clearInjectedMenus(self) -> None:
        injected, self._injectedMenuActions = self._injectedMenuActions, []
        for container, action, owned in reversed(injected):
            try:
                container.removeAction(action)
                if owned:
                    action.deleteLater()
            except RuntimeError:
                # the editor that owned the action is already gone
                pass

    def _injectEditorMenus(self, editor: QMainWindow) -> None:
        """Show the active editor's menus in the main menu bar.

        Menus the shell also has (File, Tools, Options, Help) get the editor's
        entries on top, above a separator; the rest sit between File and Tools.
        """
        bar = self.mainW_menubar
        shellMenus = {
            self._menuKey(menu.title()): menu
            for menu in (self.menuFile, self.menuTools, self.menuOptions,
                         self.menuHelp)
        }
        anchor = self.menuTools.menuAction()
        for menuAction in editor.menuBar().actions():
            menu = menuAction.menu()
            if menu is None:
                continue
            target = shellMenus.get(self._menuKey(menuAction.text()))
            if target is None:
                bar.insertAction(anchor, menuAction)
                self._injectedMenuActions.append((bar, menuAction, False))
                continue
            present = {self._menuKey(a.text()) for a in target.actions()
                       if not a.isSeparator()}
            entries = [a for a in menu.actions()
                       if a.isSeparator()
                       or self._menuKey(a.text()) not in present]
            if not any(not a.isSeparator() for a in entries):
                continue
            existing = target.actions()
            first = existing[0] if existing else None
            target.insertActions(first, entries)
            for entry in entries:
                self._injectedMenuActions.append((target, entry, False))
            if first is not None:
                separator = target.insertSeparator(first)
                self._injectedMenuActions.append((target, separator, True))

    def _setCompactLibraryPanel(self, compact: bool) -> None:
        """Hide the docked library browser's own menu bar; its menus move to
        a single button at the end of the panel's toolbar."""
        self._setInterfaceOption("compactLibraryPanel", compact)
        browser = getattr(self, "libraryBrowser", None)
        if browser is None or self.libraryDock is None:
            return
        browser.menuBar().setVisible(not compact)
        margin = 0 if compact else 9
        for holder in (browser.libBrowserCont, browser.designView):
            inner = holder.layout()
            if inner is not None:
                inner.setContentsMargins(margin, margin, margin, margin)
        treeView = getattr(browser.designView, "treeView", None)
        if treeView is not None:
            treeView.setHeaderHidden(compact)
        if compact and not self._libraryMenuActions:
            toolbar = browser.findChild(QToolBar)
            if toolbar is not None:
                spacer = QWidget(toolbar)
                spacer.setSizePolicy(QSizePolicy.Policy.Expanding,
                                     QSizePolicy.Policy.Preferred)
                button = QToolButton(toolbar)
                button.setText("\u2261")
                button.setToolTip("Library, cell and cellview commands")
                button.setPopupMode(
                    QToolButton.ToolButtonPopupMode.InstantPopup)
                menu = QMenu(button)
                for sub in (browser.libraryMenu, browser.cellMenu,
                            browser.cellViewMenu):
                    menu.addMenu(sub)
                menu.addSeparator()
                menu.addAction(browser.selectColumnViewAction)
                menu.addAction(browser.selectTreeViewAction)
                button.setMenu(menu)
                self._libraryMenuActions = [
                    toolbar.addWidget(spacer), toolbar.addWidget(button)]
        for action in self._libraryMenuActions:
            action.setVisible(compact)

    def _darkPalette(self) -> bool:
        return self.palette().color(QPalette.ColorRole.Window).lightness() < 128

    @staticmethod
    def _lightenedIcon(icon: QIcon) -> QIcon:
        """Copy of ``icon`` with its dark, colorless strokes turned light so
        it stays visible on a dark background. Colored parts are kept."""
        result = QIcon()
        sizes = icon.availableSizes() or [QSize(16, 16)]
        for size in sizes:
            image = icon.pixmap(size).toImage().convertToFormat(
                QImage.Format.Format_ARGB32)
            for y in range(image.height()):
                for x in range(image.width()):
                    color = image.pixelColor(x, y)
                    alpha = color.alpha()
                    if alpha == 0:
                        continue
                    hue, sat, light, _a = color.getHslF()
                    if sat < 0.35 and light < 0.55:
                        light = 0.95 - light * 0.5
                    elif light < 0.35:
                        light += 0.25
                    else:
                        continue
                    color.setHslF(max(hue, 0.0), sat, light, alpha / 255)
                    image.setPixelColor(x, y, color)
            result.addPixmap(QPixmap.fromImage(image))
        return result

    def _adaptIcons(self, root: QWidget | None = None) -> None:
        """Give the actions under ``root`` the icons the interface options ask
        for: sharp vector icons, else lightened bitmaps on a dark palette,
        else the icons they were created with."""
        vector = self.vectorIconsAction.isChecked()
        lighten = self.adaptIconsAction.isChecked() and self._darkPalette()
        color = self.palette().color(QPalette.ColorRole.WindowText)
        whole = root is None
        root = root or self
        actions = root.findChildren(QAction)
        toolbars = root.findChildren(QToolBar)
        browser = getattr(self, "libraryBrowser", None)
        if whole and browser is not None:
            actions += browser.findChildren(QAction)
            toolbars += browser.findChildren(QToolBar)
        for action in actions:
            try:
                if action.menu() is not None:
                    # a menu's own entry: an icon would replace its title
                    # in the menu bar
                    continue
                original = action.property("revoedaOriginalIcon")
                base = original if original is not None else action.icon()
                wanted = None
                if vector:
                    wanted = icth.vectorIconForAction(action, base, color)
                if wanted is None and lighten and not base.isNull():
                    key = base.cacheKey()
                    wanted = self._lightIconCache.get(key)
                    if wanted is None:
                        wanted = self._lightenedIcon(base)
                        self._lightIconCache[key] = wanted
                if wanted is not None:
                    if original is None:
                        action.setProperty("revoedaOriginalIcon", base)
                    action.setIcon(wanted)
                elif original is not None:
                    action.setIcon(original)
                    action.setProperty("revoedaOriginalIcon", None)
            except RuntimeError:
                continue
        if whole:
            self._applyItemIcons(vector, color)
        else:
            self._applyTabIcon(self._mdiSubWindows.get(id(root)), root,
                               vector, color)
        # vector icons fill their box, so toolbars use a smaller one
        for toolbar in toolbars:
            try:
                originalSize = toolbar.property("revoedaOriginalIconSize")
                if vector:
                    if originalSize is None:
                        toolbar.setProperty(
                            "revoedaOriginalIconSize", toolbar.iconSize())
                    toolbar.setIconSize(QSize(20, 20))
                elif originalSize is not None:
                    toolbar.setIconSize(originalSize)
                    toolbar.setProperty("revoedaOriginalIconSize", None)
            except RuntimeError:
                continue
        # the tab/tile buttons are icon-only when they have an icon to show
        for action in (self.tabbedModeAction, self.tileWindowsAction):
            button = self.workspaceToolbar.widgetForAction(action)
            if isinstance(button, QToolButton):
                button.setToolButtonStyle(
                    Qt.ToolButtonStyle.ToolButtonTextOnly
                    if action.icon().isNull()
                    else Qt.ToolButtonStyle.ToolButtonIconOnly)

    def _applyTabIcon(self, sub, widget, vector: bool, color) -> None:
        """Tab icon by view type, in the same color as its tree entry."""
        try:
            if sub is None or widget is None:
                return
            icon = None
            viewType = getattr(getattr(widget, "viewItem", None),
                               "viewType", None)
            if vector and viewType:
                icon = icth.itemIcon("view", viewType, color)
            sub.setWindowIcon(icon if icon is not None
                              else widget.windowIcon())
        except RuntimeError:
            pass

    def _applyItemIcons(self, vector: bool, color) -> None:
        """Library tree and tab icons: themed vector icons, or the originals."""
        if vector:
            itemIcons.setBaseIconProvider(
                lambda kind, viewType: icth.itemIcon(kind, viewType, color))
        else:
            itemIcons.setBaseIconProvider(None)
        browser = getattr(self, "libraryBrowser", None)
        model = getattr(getattr(browser, "designView", None),
                        "libraryModel", None)
        if model is not None:
            try:
                itemIcons.refreshDecorations(model)
            except RuntimeError:
                pass
        for sub in self.centralW.mdiArea.subWindowList():
            self._applyTabIcon(sub, sub.widget(), vector, color)

    def _applyFrameStyle(self, sub) -> None:
        """Flat square frame and title bar for a sub-window, or the stock one."""
        try:
            if self.flatFramesAction.isChecked():
                if self._flatFrameStyle is None:
                    self._flatFrameStyle = ffs.flatFrameStyle()
                sub.setStyle(self._flatFrameStyle)
            else:
                sub.setStyle(None)
            sub.update()
        except RuntimeError:
            pass

    def _setFlatFrames(self, flat: bool) -> None:
        self._setInterfaceOption("flatWindowFrames", flat)
        for sub in self.centralW.mdiArea.subWindowList():
            self._applyFrameStyle(sub)
        if not self._tabbedWorkspace():
            self.tileWorkspaceWindows()

    def _setVectorIcons(self, vector: bool) -> None:
        self._setInterfaceOption("vectorIcons", vector)
        self._adaptIcons()

    def setTheme(self, name: str) -> None:
        """Change the colors of the whole application now and remember the
        choice for the next start."""
        import revoedaEditor.gui.theme as theme

        app = QApplication.instance()
        theme.remember(name)
        app.themeName = theme.apply(app, name)
        for action in self.themeActions.actions():
            action.setChecked(action.data() == name)
        self._adaptIcons()  # icons are lightened on a dark palette only
        self.statusBar().showMessage(
            f"Theme: {self.themeActions.checkedAction().text()}", 5000)

    def _setAdaptIcons(self, adapt: bool) -> None:
        self._setInterfaceOption("adaptIcons", adapt)
        self._adaptIcons()

    def _setLayersDock(self, docked: bool) -> None:
        self._setInterfaceOption("layersDock", docked)
        self._syncLayersDock(self._activeWorkspaceWidget())

    def _returnDockedLsw(self) -> None:
        """Put the borrowed layer panel back into its own layout editor."""
        if self._dockedLsw is None:
            return
        lswWidget, splitter, _editor = self._dockedLsw
        self._dockedLsw = None
        try:
            splitter.insertWidget(0, lswWidget)
            lswWidget.show()
        except RuntimeError:
            # its layout editor was closed while the panel sat in the dock
            try:
                lswWidget.setParent(None)
                lswWidget.deleteLater()
            except RuntimeError:
                pass

    def _syncLayersDock(self, widget: QWidget | None) -> None:
        """Show the active layout editor's layer panel in a dock on the right;
        hide the dock when the active cellview is not a layout."""
        lswWidget = None
        if self.layersDockAction.isChecked() and widget is not None:
            container = getattr(widget, "centralW", None)
            candidate = getattr(container, "lswWidget", None)
            if candidate is not None:
                lswWidget = candidate
        if self._dockedLsw is not None and self._dockedLsw[0] is lswWidget:
            return
        # layers mean nothing to a simulation or its waves, and those windows
        # want the width
        wantsRoom = type(widget).__name__ in ("SimMainWindow", "WaveformPlotWindow")
        if (lswWidget is None and self._dockedLsw is not None
                and not wantsRoom
                and self.layersDockAction.isChecked()
                and not self._tabbedWorkspace()
                and id(self._dockedLsw[2]) in self._mdiSubWindows):
            # tiled: keep showing the last layout's layers while another
            # pane is active, so the dock does not come and go on every click
            return
        self._returnDockedLsw()
        if lswWidget is None:
            if self._layersDock is not None:
                self._layersDock.hide()
            return
        splitter = lswWidget.parentWidget()
        if not isinstance(splitter, QSplitter):
            return
        if self._layersDock is None:
            dock = QDockWidget("Layers", self)
            dock.setObjectName("LayersDock")
            dock.setAllowedAreas(
                Qt.DockWidgetArea.LeftDockWidgetArea
                | Qt.DockWidgetArea.RightDockWidgetArea)
            dock.setFeatures(
                QDockWidget.DockWidgetFeature.DockWidgetMovable
                | QDockWidget.DockWidgetFeature.DockWidgetFloatable)
            self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, dock)
            self.resizeDocks([dock], [280], Qt.Orientation.Horizontal)
            self._layersDock = dock
        self._dockedLsw = (lswWidget, splitter, widget)
        self._layersDock.setWidget(lswWidget)
        lswWidget.show()
        self._layersDock.show()

    def optionsClick(self):
        dlg = fd.appProperties(self)
        load_dotenv()
        import os

        # Set initial values more efficiently using a dictionary
        initial_values = {
            "rootPathEdit": str(self.runPath),
            "simInpPathEdit": str(self.pdkPath),
            "simOutPathEdit": str(self.outputPrefixPath),
            "pluginsPathEdit": self.pluginsPath,
            "switchViewsEdit": ", ".join(self.switchViewList),
            "stopViewsEdit": ", ".join(self.stopViewList),
            "threadPoolEdit": str(self.threadPool.maxThreadCount()),
        }

        # Set text values in one loop
        for field, value in initial_values.items():
            getattr(dlg, field).setText(value)

        if dlg.exec() == QDialog.DialogCode.Accepted:
            # Get and process all text values at once
            text_values = {
                "rootPathEdit": dlg.rootPathEdit.text(),
                "simInpPathEdit": dlg.simInpPathEdit.text(),
                "simOutPathEdit": dlg.simOutPathEdit.text(),
                "pluginsPathEdit": dlg.pluginsPathEdit.text(),
                "switchViewsEdit": dlg.switchViewsEdit.text(),
                "stopViewsEdit": dlg.stopViewsEdit.text(),
                "threadPoolEdit": dlg.threadPoolEdit.text(),
            }

            # Update paths
            self.runPath = Path(text_values["rootPathEdit"])
            self.pdkPath = (
                Path(text_values["simInpPathEdit"])
                if Path(text_values["simInpPathEdit"]).joinpath("config.json").exists()
                else self.pdkPath
            )
            self.outputPrefixPath = Path(text_values["simOutPathEdit"])

            self.app.updatePDKPath(self.pdkPath)
            self.app.updatePluginsPath(text_values["pluginsPathEdit"])

            # Process lists in a more compact way
            self.switchViewList = [
                x.strip() for x in text_values["switchViewsEdit"].split(",")
            ]
            self.stopViewList = [
                x.strip() for x in text_values["stopViewsEdit"].split(",")
            ]

            # Update thread pool setting
            try:
                threadCount = int(text_values["threadPoolEdit"])
                self.threadPool.setMaxThreadCount(max(1, threadCount))
            except ValueError:
                pass

            # Save state if needed
            if dlg.optionSaveBox.isChecked():
                self.saveAppState()

    def importVerilogaClick(self):
        """
        Import a Verilog-A view and add it to a design library.
        """
        impvlga.importVerilogaModule(ddef.viewNameTuple("", "", ""), "")

    def importSpiceClick(self):
        """
        Import a Spice view and add it to a design library.

        Args:
            self: The instance of the class.

        Returns:
            None
        """
        impspice.importSpiceSubckt(ddef.viewNameTuple("", "", ""), "")

    def importSpectreClick(self):
        """
        Import a Spectre view and add it to a design library.
        """
        impspectre.importSpectreSubckt(ddef.viewNameTuple("", "", ""), "")

    def importVacaskClick(self):
        """
        Import a VACASK view and add it to a design library.
        """
        impvacask.importVacaskSubckt(ddef.viewNameTuple("", "", ""), "")

    def importLaypClick(self):
        importDlg = fd.layerPropertiesImportDialogue(self)
        if importDlg.exec() == QDialog.DialogCode.Accepted:
            lypFile = importDlg.laypFileEdit.text()
            outputFile = importDlg.outputFileEdit.text()
            imlyp.parseLyp(lypFile, outputFile)

    def importXschSymClick(self):
        files, _ = QFileDialog.getOpenFileNames(
            self, "Import Xschem Schematics and Symbols", str(self.runPath),
            "Xschem files (*.sch *.sym)")
        if files:
            self.importXschemFiles([Path(name) for name in files])

    def importXschemFiles(self, files, destination=None):
        """Read xschem schematic and symbol files into libraries of this
        project, and list the new libraries. Returns the import's report."""
        destination = Path(destination) if destination else self.runPath / "libraries"
        taken = {name for name, path in self.libraryDict.items()
                 if Path(path).parent != destination}
        report = impx.importFiles(files, destination, impx.stockFolders(), taken)
        for library in sorted({name for name, _cell in report.schematics + report.symbols}):
            self.libraryDict[library] = destination / library
        self.libraryBrowser.writeLibDefFile(
            self.libraryDict, self.libraryBrowser.libFilePath)
        self.libraryBrowser.designView.reworkDesignLibrariesView(self.libraryDict)
        for line in report.lines():
            self.logger.info(f"Xschem import: {line}")
        return report

    def importMagClick(self):
        files, _ = QFileDialog.getOpenFileNames(
            self, "Import Magic Layouts", str(self.runPath), "Magic layout (*.mag)")
        if files:
            self.importMagFiles(files)

    def importMagFiles(self, files, libraryName=None, techFile=None):
        """Read Magic layout files, and the cells they place, into a layout
        library of this project. Mask layers are worked out by the rules of
        the kit's technology file. Returns the import's report, or None when
        there is no technology file to go by."""
        files = [Path(file) for file in files]
        if techFile is None:
            wanted = impmag.readMag(files[0]).tech
            techFile = mtech.findTech(wanted, [file.parent for file in files])
            if techFile is None:
                techFile, _ = QFileDialog.getOpenFileName(
                    self, f"Technology File {wanted}.tech (in the kit's libs.tech folder)",
                    str(files[0].parent), "Technology file (*.tech)")
                if not techFile:
                    return None
        try:
            made, report = impmag.library(files, techFile)
        except Exception as e:
            self.logger.error(f"Magic layout import failed: {e}")
            return None
        libraryName = libraryName or re.sub(r"[^A-Za-z0-9_.\-]", "_", files[0].parent.name) \
            or "magImport"
        libraryPath = Path(self.libraryDict.get(libraryName)
                           or self.runPath / "libraries" / libraryName)
        libraryPath.mkdir(parents=True, exist_ok=True)
        libraryPath.joinpath("revoeda.lib").touch(exist_ok=True)
        self.libraryDict[libraryName] = libraryPath
        self.libraryBrowser.writeLibDefFile(
            self.libraryDict, self.libraryBrowser.libFilePath)
        model = self.libraryBrowser.designView.libraryModel
        libItem = libm.getLibItem(model, libraryName) or model.addLibraryToModel(libraryPath)
        for cell in made.cells:  # a cell read again replaces its earlier layout
            libraryPath.joinpath(cell.name, "layout.json").unlink(missing_ok=True)
        importer = igds.gdsImporter(self, files[0], libItem, library=made)
        importer.mergeMode = True
        importer.importGDS()
        for line in report.lines():
            self.logger.info(f"Magic layout import: {line}")
        return report

    def importLefDefClick(self):
        files, _ = QFileDialog.getOpenFileNames(
            self, "Import LEF/DEF (pick the LEF files a DEF needs along with it)",
            str(self.runPath), "LEF and DEF (*.lef *.tlef *.def)")
        if files:
            self.importLefDefFiles(files)

    def importLefDefFiles(self, files, libraryName=None, techFile=None):
        """Read LEF cell abstracts and DEF designs into a layout library of
        this project. With only LEF files, every cell abstract becomes a
        layout; with a DEF, the design does, placing the abstracts it uses.
        A cell that already has a layout in the library keeps it. Returns
        the import's report, or None when there is no technology file."""
        files = [Path(file) for file in files]
        designs = [file for file in files if file.suffix.lower() == ".def"]
        abstracts = [file for file in files if file not in designs]
        techFile = techFile or lmag.techFile(self)
        if not techFile:
            return None
        progress = prog.Progress(self, "Reading LEF")
        try:
            progress()
            lef = implef.readLefFiles(abstracts)
            report = implef.Report()
            made = gdstk.Library(unit=1e-6, precision=1e-9)
            tops = []
            if designs:
                for file in designs:
                    design = lefdef.readDef(
                        file.read_text(encoding="utf-8", errors="replace"),
                        lambda done, total: progress(done, total, f"Reading {file.name}"))
                    one, top, oneReport = implef.defLibrary(
                        design, lef, techFile, progress=progress)
                    tops.append(top)
                    report.cells += oneReport.cells
                    report.notes.update(oneReport.notes)
                    have = {cell.name for cell in made.cells}
                    made.add(*[cell for cell in one.cells if cell.name not in have])
            else:
                made, report = implef.lefLibrary(lef, techFile)
        except Exception as e:
            self.logger.error(f"LEF/DEF import failed: {e}")
            return None
        finally:
            progress.close()
        libraryName = libraryName or re.sub(r"[^A-Za-z0-9_.\-]", "_", files[0].parent.name) \
            or "lefImport"
        libraryPath = Path(self.libraryDict.get(libraryName)
                           or self.runPath / "libraries" / libraryName)
        libraryPath.mkdir(parents=True, exist_ok=True)
        libraryPath.joinpath("revoeda.lib").touch(exist_ok=True)
        self.libraryDict[libraryName] = libraryPath
        self.libraryBrowser.writeLibDefFile(
            self.libraryDict, self.libraryBrowser.libFilePath)
        model = self.libraryBrowser.designView.libraryModel
        libItem = libm.getLibItem(model, libraryName) or model.addLibraryToModel(libraryPath)
        kept = 0
        for cell in made.cells:
            layout = libraryPath.joinpath(cell.name, "layout.json")
            if cell.name in tops:  # a design read again replaces its earlier layout
                layout.unlink(missing_ok=True)
            elif layout.exists():  # a cell's own layout is worth more than its abstract
                cell.remove(*cell.polygons, *cell.paths, *cell.labels, *cell.references)
                kept += 1
        if kept:
            report.notes["cells that already had a layout: kept as they were"] = kept
        importer = igds.gdsImporter(self, files[0], libItem, library=made)
        importer.mergeMode = True
        importer.importGDS()
        for line in report.lines():
            self.logger.info(f"LEF/DEF import: {line}")
        return report

    def importCifClick(self):
        files, _ = QFileDialog.getOpenFileNames(
            self, "Import CIF", str(self.runPath), "CIF (*.cif)")
        if files:
            self.importCifFiles(files)

    def importCifFiles(self, files, libraryName=None, techFile=None):
        """Read CIF files into a layout library of this project. The layer
        names are tied to mask layers by the kit's technology file. Returns
        the import's report, or None when there is no technology file."""
        files = [Path(file) for file in files]
        techFile = techFile or lmag.techFile(self)
        if not techFile:
            return None
        report = cif.Report()
        made = gdstk.Library(unit=1e-6, precision=1e-9)
        try:
            for file in files:
                one, oneReport = cif.read(
                    file.read_text(encoding="utf-8", errors="replace"), techFile, file.stem)
                have = {cell.name for cell in made.cells}
                made.add(*[cell for cell in one.cells if cell.name not in have])
                report.cells += oneReport.cells
                report.notes.update(oneReport.notes)
        except Exception as e:
            self.logger.error(f"CIF import failed: {e}")
            return None
        libraryName = libraryName or re.sub(r"[^A-Za-z0-9_.\-]", "_", files[0].parent.name) \
            or "cifImport"
        libraryPath = Path(self.libraryDict.get(libraryName)
                           or self.runPath / "libraries" / libraryName)
        libraryPath.mkdir(parents=True, exist_ok=True)
        libraryPath.joinpath("revoeda.lib").touch(exist_ok=True)
        self.libraryDict[libraryName] = libraryPath
        self.libraryBrowser.writeLibDefFile(
            self.libraryDict, self.libraryBrowser.libFilePath)
        model = self.libraryBrowser.designView.libraryModel
        libItem = libm.getLibItem(model, libraryName) or model.addLibraryToModel(libraryPath)
        for cell in made.cells:  # a cell read again replaces its earlier layout
            libraryPath.joinpath(cell.name, "layout.json").unlink(missing_ok=True)
        importer = igds.gdsImporter(self, files[0], libItem, library=made)
        importer.mergeMode = True
        importer.importGDS()
        for line in report.lines():
            self.logger.info(f"CIF import: {line}")
        return report

    def importGDSClick(self):
        dlg = fd.gdsImportDialogue(self)
        dlg.libNameEdit.setText("importLib")
        if dlg.exec() == QDialog.DialogCode.Accepted:
            gdsImportLibName = dlg.libNameEdit.text().strip()
            gdsImportFileObj = Path(dlg.inputFileEdit.text().strip())
            mergeMode = dlg.mergeCheckBox.isChecked()
            gdsImportLibDirObj = self.libraryDict.get(gdsImportLibName)
            if gdsImportLibDirObj and not mergeMode:
                if gdsImportLibDirObj.exists():
                    shutil.rmtree(gdsImportLibDirObj, ignore_errors=True)

                libItem = libm.getLibItem(
                    self.libraryBrowser.designView.libraryModel, gdsImportLibName
                )
                if libItem:
                    self.libraryBrowser.designView.libraryModel.removeLibraryFromModel(
                        libItem
                    )
                gdsImportLibItem = (
                    self.libraryBrowser.designView.libraryModel.addLibraryToModel(
                        gdsImportLibDirObj
                    )
                )
                gdsImportLibDirObj.mkdir(parents=True, exist_ok=True)
                gdsImportLibDirObj.joinpath("revoeda.lib").touch(exist_ok=True)
            elif gdsImportLibDirObj:
                # Merge mode: keep the library and its model entry; the
                # importer appends to existing cells.
                gdsImportLibItem = libm.getLibItem(
                    self.libraryBrowser.designView.libraryModel, gdsImportLibName
                )
                if gdsImportLibItem is None:
                    gdsImportLibItem = (
                        self.libraryBrowser.designView.libraryModel
                        .addLibraryToModel(gdsImportLibDirObj)
                    )
            else:
                gdsImportLibDirObj, gdsImportLibItem = self.createNewLibrary(
                    gdsImportLibName
                )
            if gdsImportLibItem is None:
                return
            try:
                gdsImportObj = igds.gdsImporter(
                    self, gdsImportFileObj, gdsImportLibItem
                )
                gdsImportObj.mergeMode = mergeMode
                if gdsImportObj:
                    gdsImportObj.importGDS()
                    self.logger.info("Layout import completed.")
            except Exception as e:
                self.logger.error(f"Layout import failed: {e}")

    def importEDIFClick(self):
        dlg = fd.edifImportDialogue(
            self, self.libraryBrowser.designView.libraryModel
        )
        if dlg.exec() == QDialog.DialogCode.Accepted:
            edifImportLibName = dlg.libNamesCB.currentText().strip()
            edifImportFileObj = Path(dlg.inputFileEdit.text().strip())
            if not edifImportLibName or not edifImportFileObj.exists():
                self.logger.warning(
                    "EDIF Import cancelled: missing library name or file."
                )
                return
            edifImportLibDirObj = self.libraryDict.get(edifImportLibName)
            if edifImportLibDirObj:
                edifImportLibItem = libm.getLibItem(
                    self.libraryBrowser.designView.libraryModel,
                    edifImportLibName,
                )
                if edifImportLibItem is None:
                    edifImportLibItem = (
                        self.libraryBrowser.designView.libraryModel
                        .addLibraryToModel(edifImportLibDirObj)
                    )
            else:
                edifImportLibDirObj, edifImportLibItem = self.createNewLibrary(
                    edifImportLibName
                )
            if edifImportLibItem is None:
                return
            try:
                edifImportObj = impedif.edifImporter(
                    self, edifImportFileObj, edifImportLibItem
                )
                edifImportObj.importEDIF()
                self.logger.info("EDIF Import completed.")
            except Exception as e:
                self.logger.error(f"EDIF Import failed: {e}")

    def createNewLibrary(self, libraryName):
        warning = QMessageBox()
        warning.setIcon(QMessageBox.Icon.Warning)
        warning.setWindowTitle("Warning")
        warning.setText("The library does not exist.")
        warning.setInformativeText(
            f"Do you want to create a new library: {libraryName}?\n"
            "Select the parentW directory of the library."
        )
        warning.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        warning.setDefaultButton(QMessageBox.StandardButton.Yes)
        ret = warning.exec()
        if ret == QMessageBox.StandardButton.Yes:

            libDialog = QFileDialog(self, "Select Parent Directory", str(self.runPath))
            libDialog.setFileMode(QFileDialog.FileMode.Directory)
            if libDialog.exec() == QDialog.DialogCode.Accepted:
                selectedDir = libDialog.selectedFiles()[0]
                libraryPath = Path(selectedDir).joinpath(libraryName)
                libraryPath.mkdir(parents=True, exist_ok=True)
                libraryPath.joinpath("revoeda.lib").touch(exist_ok=True)
                self.libraryDict[libraryName] = libraryPath
                self.libraryBrowser.writeLibDefFile(
                    self.libraryDict, self.libraryBrowser.libFilePath
                )
                libraryItem = (
                    self.libraryBrowser.designView.libraryModel.addLibraryToModel(
                        libraryPath
                    )
                )
                return libraryPath, libraryItem
        return None, None

    def createStippleClick(self):
        stippleWindow = stip.stippleEditor(self)
        stippleWindow.show()

    def _updatePluginUpdatesAction(self, updates: dict) -> None:
        count = len(updates or {})
        self.pluginUpdatesAction.setText(
            f"Updates ({count})" if count else "Updates"
        )

    def _pluginDiscoveryRelease(self) -> str:
        parts = revinit.__version__.split(".")
        return ".".join(parts[:2])

    def _configurePluginDiscovery(self) -> None:
        self._pluginDiscoverySettings = edf.appSettings()
        if os.environ.get("REVOEDA_SHOW_PLUGIN_BANNER") != "1":
            self.centralW.pluginBanner.setVisible(False)
            return
        dismissedRelease = self._pluginDiscoverySettings.value(
            "pluginDiscovery/release", ""
        )
        nextShowRaw = self._pluginDiscoverySettings.value(
            "pluginDiscovery/nextShow", ""
        )
        try:
            nextShow = date.fromisoformat(nextShowRaw)
        except (TypeError, ValueError):
            nextShow = date.min
        show = (
            dismissedRelease != self._pluginDiscoveryRelease()
            or nextShow <= date.today()
        )
        self.centralW.pluginBanner.setVisible(show)

    def dismissPluginDiscovery(self) -> None:
        if self._pluginDiscoverySettings is None:
            self._configurePluginDiscovery()
        self._pluginDiscoverySettings.setValue(
            "pluginDiscovery/release", self._pluginDiscoveryRelease()
        )
        self._pluginDiscoverySettings.setValue(
            "pluginDiscovery/nextShow",
            (date.today() + timedelta(days=90)).isoformat(),
        )
        self._pluginDiscoverySettings.sync()
        self.centralW.pluginBanner.hide()

    def browsePluginsFromBanner(self) -> None:
        self.dismissPluginDiscovery()
        self.setupPluginsClick()

    # ------------------------------------------------------------------
    # Application update check (backend/updateCheck.py)
    # ------------------------------------------------------------------

    def checkUpdatesClick(self):
        """Help -> Check for Updates: force a check and report the outcome."""
        if self._appUpdateChecker is None:
            self._appUpdateChecker = updateCheck.appUpdateChecker(parent=self)
            self._appUpdateChecker.updateFound.connect(self._onAppUpdateFound)
            self._appUpdateChecker.checkFinished.connect(
                self._onAppUpdateFinished)
            self._appUpdateChecker.checkFailed.connect(self._onAppUpdateFailed)
        self._manualUpdateCheck = True
        self._manualUpdateFound = False
        if not self._appUpdateChecker.checkForUpdates(force=True):
            self._manualUpdateCheck = False
            QMessageBox.information(
                self,
                "Check for Updates",
                "Update checks are disabled "
                "(REVOEDA_DISABLE_UPDATE_CHECK is set).",
            )

    def _onAppUpdateFound(self, release: dict) -> None:
        self._latestAppRelease = release
        if self._manualUpdateCheck:
            self._manualUpdateFound = True
            return
        dismissed = edf.appSettings().value("appUpdateCheck/dismissed", "")
        if dismissed and not updateCheck.releaseNewer(
            release.get("version", ""), dismissed
        ):
            return
        self.centralW.appUpdateBanner.setRelease(release)
        self.centralW.appUpdateBanner.setVisible(True)

    def _onAppUpdateFinished(self, release: dict) -> None:
        if not self._manualUpdateCheck:
            return
        self._manualUpdateCheck = False
        if self._manualUpdateFound:
            self._manualUpdateFound = False
            version = self._latestAppRelease.get("version", "")
            box = QMessageBox(self)
            box.setWindowTitle("Update Available")
            box.setIcon(QMessageBox.Information)
            box.setText(
                f"RevoEDA {version} is available "
                f"(running {revinit.__version__})."
            )
            download = box.addButton("Download", QMessageBox.AcceptRole)
            box.addButton(QMessageBox.Close)
            box.exec()
            if box.clickedButton() is download:
                self.downloadAppUpdate()
        elif release:
            QMessageBox.information(
                self,
                "Check for Updates",
                f"RevoEDA {revinit.__version__} is up to date.",
            )

    def _onAppUpdateFailed(self, message: str) -> None:
        if self._manualUpdateCheck:
            self._manualUpdateCheck = False
            self._manualUpdateFound = False
            QMessageBox.warning(
                self,
                "Check for Updates",
                f"Could not check for updates:\n{message}",
            )

    def downloadAppUpdate(self) -> None:
        url = self._latestAppRelease.get("url") or updateCheck.RELEASES_PAGE_URL
        QDesktopServices.openUrl(QUrl(url))
        self.dismissAppUpdate()

    def dismissAppUpdate(self) -> None:
        self.centralW.appUpdateBanner.hide()
        version = self._latestAppRelease.get("version", "")
        if version:
            settings = edf.appSettings()
            settings.setValue("appUpdateCheck/dismissed", version)
            settings.sync()

    def setupPluginsClick(self):
        from revoedaEditor.gui.pluginsRegistry import PluginRegistryWindow

        if self._pluginRegistryWindow is not None:
            self._pluginRegistryWindow.show()
            self._pluginRegistryWindow.raise_()
            self._pluginRegistryWindow.activateWindow()
            return
        self._pluginRegistryWindow = PluginRegistryWindow(self)
        self._pluginRegistryWindow.setAttribute(
            Qt.WidgetAttribute.WA_DeleteOnClose)
        self._pluginRegistryWindow.destroyed.connect(
            lambda: setattr(self, "_pluginRegistryWindow", None))
        self._pluginRegistryWindow.show()

    def restartApplication(self) -> None:
        self.projectManager.restart_application()

    def setupPDKsClick(self):
        from revoedaEditor.gui.pdkRegistry import PDKRegistryWindow

        pdkRegistry = PDKRegistryWindow(self)
        pdkRegistry.show()

    def setupLibrariesClick(self):
        from revoedaEditor.gui.libraryRegistry import LibraryRegistryWindow

        # Open the library registry window
        libRegistry = LibraryRegistryWindow(
            parent=self, libraries_dir=Path.cwd().parent  # or any default path
        )
        libRegistry.show()

    def helpClick(self):
        helpBrowser = hlp.helpBrowser(self)
        helpBrowser.show()

    def aboutClick(self):
        abtDlg = hlp.aboutDialog(self)
        abtDlg.show()

    def licenseClick(self):
        licDlg = hlp.licenseDialog(self)
        licDlg.exec()

    def loadAppState(self):
        if not self.confFilePath.exists():
            return

        self.logger.info(f"Configuration file: {self.confFilePath} exists")

        try:
            with self.confFilePath.open(mode="r") as f:
                items = json.load(f)

            if not items:
                return

            # Define default values and paths in a dictionary
            path_settings = {
                "runPath": ("runPath", self.runPath),
                "pdkPath": ("pdkPath", self.pdkPath),
                "outputPrefixPath": ("outputPrefixPath", self.outputPrefixPath),
            }

            # Update paths
            for attr, (key, default) in path_settings.items():
                setattr(self, attr, Path(items.get(key, default)))

            # Handle lists with single operation
            for attr in ["switchViewList", "stopViewList"]:
                value = items.get(attr, [""])
                if value and value[0] != "":
                    setattr(self, attr, value)

            # Restore window geometry
            if "windowGeometry" in items:
                geom = items["windowGeometry"]
                if len(geom) == 4:
                    self.setGeometry(geom[0], geom[1], geom[2], geom[3])

            # Restore thread pool settings
            if "threadPoolMaxCount" in items:
                self.threadPool.setMaxThreadCount(items["threadPoolMaxCount"])

            # Autosave preferences
            self.autosaveEnabled = bool(items.get("autosaveEnabled", True))
            self.autosaveIntervalSec = int(items.get("autosaveIntervalSec", 300))

            # Stash the saved session; restore once the event loop runs so
            # appMainW is fully wired when editors are constructed.
            self._savedSessionItems = items.get("openCellviews", [])
            if self._savedSessionItems:
                QTimer.singleShot(0, self._restorePendingSession)
            if ttf.pending(self.runPath) is not None:
                QTimer.singleShot(0, lambda: tti.finishImport(self))

        except (json.JSONDecodeError, IOError) as e:
            self.logger.error(f"Error loading configuration: {e}")

    def saveAppState(self):
        items = {
            "runPath": str(self.runPath),
            "pdkPath": str(self.pdkPath),
            "outputPrefixPath": str(self.outputPrefixPath),
            "switchViewList": self.switchViewList,
            "stopViewList": self.stopViewList,
            "windowGeometry": [self.x(), self.y(), self.width(), self.height()],
            "threadPoolMaxCount": self.threadPool.maxThreadCount(),
            "autosaveEnabled": self.autosaveEnabled,
            "autosaveIntervalSec": self.autosaveIntervalSec,
            "openCellviews": self._sessionSnapshot(),
        }
        with self.confFilePath.open(mode="w", encoding="utf-8") as f:
            json.dump(items, f, indent=4)

    def _sessionSnapshot(self) -> list:
        """Serialize open editor windows for session restore in revoeda.conf.

        Each entry records the cellview identity plus window geometry and the
        view's zoomed scene rect. Windows without a graphics view (text
        editors, plugin windows) are not persisted.
        """
        entries = []
        for viewNameT, window in list(self.openViews.items()):
            view = getattr(getattr(window, "centralW", None), "view", None)
            if view is None:
                continue
            if not all(hasattr(viewNameT, attr) for attr in
                       ("libraryName", "cellName", "viewName")):
                continue
            try:
                subMap = getattr(self, "_mdiSubWindows", {})
                geomTarget = subMap.get(id(window), window)
                geom = geomTarget.geometry()
                rect = view.viewRect
                if rect is None or rect.isNull():
                    rect = view.mapToScene(view.rect()).boundingRect()
            except (RuntimeError, AttributeError) as e:
                self.logger.warning(f"Skipping session entry for {viewNameT}: {e}")
                continue
            entries.append({
                "library": viewNameT.libraryName,
                "cell": viewNameT.cellName,
                "view": viewNameT.viewName,
                "geometry": [geom.x(), geom.y(), geom.width(), geom.height()],
                "viewRect": [rect.x(), rect.y(), rect.width(), rect.height()],
            })
        return entries

    def _restoreSessionViews(self, entries) -> None:
        """Reopen cellviews persisted in revoeda.conf; missing ones are skipped."""
        if not entries:
            return
        for entry in entries:
            try:
                libItem = libm.getLibItem(self.libraryModel,
                                          entry.get("library"))
                cellItem = (libm.getCellItem(libItem, entry.get("cell"))
                            if libItem is not None else None)
                viewItem = (libm.getViewItem(cellItem, entry.get("view"))
                            if cellItem is not None else None)
                if viewItem is None:
                    self.logger.info(
                        f"Session cellview {entry} no longer exists; skipped")
                    continue
                viewItemT = ddef.viewItemTuple(libItem, cellItem, viewItem)
                viewNameT = viewItemT.convertToViewNameTuple()
                if viewNameT in self.openViews:
                    continue
                self.libraryBrowser.designView.openCellView(viewItemT)
                editor = self.openViews.get(viewNameT)
                if editor is None:
                    continue
                geom = entry.get("geometry")
                subMap = getattr(self, "_mdiSubWindows", {})
                geomTarget = subMap.get(id(editor), editor)
                tabbedFn = getattr(self, "_tabbedWorkspace", None)
                isTabbed = tabbedFn() if callable(tabbedFn) else False
                if (isinstance(geom, list) and len(geom) == 4
                        and not isTabbed):
                    geomTarget.setGeometry(*geom)
                viewRect = entry.get("viewRect")
                view = getattr(getattr(editor, "centralW", None), "view", None)
                if view is not None and isinstance(viewRect, list) and len(
                        viewRect) == 4:
                    view.fitInView(QRectF(*viewRect),
                                   Qt.AspectRatioMode.KeepAspectRatio)
                    view.determineViewRect()
            except Exception as e:  # noqa: BLE001 - per-entry isolation: one
                # bad record must not block restoring the rest of the session.
                self.logger.warning(
                    f"Cannot restore session cellview {entry}: {e}")
        mdi = getattr(getattr(self, "centralW", None), "mdiArea", None)
        if mdi is not None and len(mdi.subWindowList()) >= 2:
            QTimer.singleShot(50, self.tileWorkspaceWindows)

    def _restorePendingSession(self) -> None:
        """Atomically drain and restore the deferred bootstrap session."""
        entries = getattr(self, "_savedSessionItems", [])
        self._savedSessionItems = []
        self._restoreSessionViews(entries)

    def closeEvent(self, event):
        # Skip confirmation dialog when restarting for a project switch
        if self._restartingForProjectSwitch:
            if not self.threadPool.waitForDone(5000):
                self.threadPool.clear()
            for window in list(self.openViews.values()):
                window.close()
            self.openViews.clear()
            event.accept()
            return

        reply = QMessageBox.question(
            self,
            "Confirm Exit",
            "Are you sure you want to exit?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply == QMessageBox.StandardButton.Yes:
            self.projectManager.save_current_state()
            if not self.threadPool.waitForDone(5000):
                self.threadPool.clear()
            # Explicitly close all tracked editor/plugin windows
            for window in list(self.openViews.values()):
                window.close()
            self.openViews.clear()
            self.app.closeAllWindows()
            event.accept()
        else:
            event.ignore()

    def exitApp(self):
        self.close()

    # def exitApp(self):
    #     reply = QMessageBox.question(self, "Confirm Exit", "Are you sure you want to exit?",
    #         QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No, )
    #     if reply == QMessageBox.StandardButton.Yes:
    #         if not self.threadPool.waitForDone(5000):
    #             self.threadPool.clear()
    #         for item in self.app.topLevelWidgets():
    #             item.close()  # self.app.closeAllWindows()

    @Slot()
    def selectionChangedScene(self):
        self.sceneSelectionChanged.emit(self.sender())

    @Slot()
    def viewKeyPressed(self, key: int):
        self.keyPressedView.emit(key)
