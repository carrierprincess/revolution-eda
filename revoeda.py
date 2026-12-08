# SPDX-License-Identifier: MPL-2.0
#
# RevoEDA — Independent fork of Revolution EDA
# Copyright (c) 2024-2026 Revolution Semiconductor
# Copyright (c) 2026 carrierprincess

# nuitka-project-if: {OS} == "Darwin":
#    nuitka-project: --standalone
#    nuitka-project: --macos-create-app-bundle
# nuitka-project: --standalone
# nuitka-project: --deployment
# Nuitka 4.3 can corrupt its compiled-frame freelist under PySide6 callback and
# worker workloads on Python 3.13/3.14, causing delayed SIGSEGVs.
# nuitka-project: --experimental=disable-freelist-all
# nuitka-project: --windows-console-mode=disable
# nuitka-project: --enable-plugin=pyside6
# nuitka-project: --noinclude-qt-translations
# nuitka-project: --enable-plugin=data-files
# nuitka-project: --include-data-dir=docs=docs
# nuitka-project: --include-data-dir=revoedaEditor/fileio/schemas=revoedaEditor/fileio/schemas
# nuitka-project: --include-data-file=revoedaEditor/resources/bindkeys.json=revoedaEditor/resources/bindkeys.json
# nuitka-project: --include-data-file=revoedaEditor/LICENSE.txt=revoedaEditor/LICENSE.txt
# nuitka-project: --include-data-file=revoedaEditor/resources/revoedaLogo.png=revoedaEditor/resources/revoedaLogo.png
# nuitka-project: --include-data-file=LICENSE.txt=LICENSE.txt
# nuitka-project: --include-package=revoedaEditor
# nuitka-project: --include-package=revoedaEditor.features
# nuitka-project: --include-package=cryptography
# nuitka-project: --include-package=markdown
# nuitka-project: --include-package=pygments
# nuitka-project: --include-package=polars
# nuitka-project: --include-package=pyqtgraph
# nuitka-project: --include-module=pydoc
# nuitka-project: --include-package=cProfile
# nuitka-project: --include-package=profile
# nuitka-project: --include-package=xml
# nuitka-project: --include-package=certifi
# nuitka-project: --include-module=PySide6.QtWebEngineWidgets
# nuitka-project: --include-module=PySide6.QtOpenGL
# nuitka-project: --nofollow-import-to=unittest
# nuitka-project: --nofollow-import-to=pytest
# nuitka-project: --nofollow-import-to=revoedasim
# nuitka-project: --nofollow-import-to=revoedaPlot
# nuitka-project: --nofollow-import-to=plugins
# nuitka-project: --nofollow-import-to=revoedaLicense
# nuitka-project: --nofollow-import-to=revoedaLicense.*
# nuitka-project: --include-package=defaultPDK
# nuitka-project: --include-package-data=defaultPDK
# nuitka-project: --include-windows-runtime-dlls=yes
# nuitka-project: --output-dir=dist
# nuitka-project: --product-name="RevoEDA"
# nuitka-project: --product-version="2.0.0"
# nuitka-project: --company-name="carrierprincess"
# nuitka-project: --file-description="RevoEDA — Custom IC Design Environment"
# nuitka-project: --windows-icon-from-ico=revoedaEditor/resources/revoedaCoreLogo.ico
# nuitka-project: --copyright="Copyright (c) 2026 carrierprincess; 2024-2026 Revolution Semiconductor"

import argparse
import logging
import os
import platform
import subprocess
import sys
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path


class resilientFileHandler(logging.FileHandler):
    """FileHandler that silently retries on transient I/O errors (e.g. OneDrive sync)."""

    def emit(self, record):
        try:
            super().emit(record)
        except (OSError, ValueError):
            # OSError: transient I/O errors (e.g. OneDrive sync).
            # ValueError: "I/O operation on closed file" during interpreter
            # shutdown, when the stream is torn down before the final log
            # records (e.g. closeEvent save timings) are emitted.
            pass

    def handleError(self, record):
        # StreamHandler.emit routes write failures through handleError, which
        # would print a "Logging error" traceback for every record while the
        # log file is unreachable.
        pass


class resilientStreamHandler(logging.StreamHandler):
    """StreamHandler that silently drops records when the stream is gone.

    Covers dead stderr/stdout (closed terminal, stale redirected file) and
    torn-down widget streams during shutdown.
    """

    def emit(self, record):
        try:
            super().emit(record)
        except (OSError, RuntimeError, ValueError):
            pass

    def handleError(self, record):
        # See resilientFileHandler.handleError.
        pass

def _adopt_legacy_user_dir():
    """Copy a pre-rename ~/.reveda folder to ~/.revoeda once; the old one is kept."""
    new_dir = Path.home() / ".revoeda"
    old_dir = Path.home() / ".reveda"
    if new_dir.exists() or not old_dir.is_dir():
        return
    try:
        import shutil
        shutil.copytree(old_dir, new_dir)
        old_settings = new_dir / "reveda_settings.ini"
        if old_settings.exists():
            old_settings.rename(new_dir / "revoeda_settings.ini")
    except OSError:
        pass


def _adopt_legacy_env(env_file=None):
    """Accept pre-rename REVEDA_* settings as REVOEDA_*.

    Names from ``env_file`` win over the current environment unless the same
    file also gives the new name; names from the shell only fill gaps.
    """
    if env_file is not None:
        try:
            from dotenv import dotenv_values
            values = dotenv_values(env_file)
        except Exception:
            values = {}
        for key, value in values.items():
            if key.startswith("REVEDA_") and value is not None:
                new_key = "REVOEDA_" + key[len("REVEDA_"):]
                if new_key not in values:
                    os.environ[new_key] = value
    for key, value in list(os.environ.items()):
        if key.startswith("REVEDA_"):
            os.environ.setdefault("REVOEDA_" + key[len("REVEDA_"):], value)


_adopt_legacy_user_dir()

# Add ~/.revoeda/ to sys.path early so that the compiled revoedaLicense module
# (installed there by the plugin registry) is discoverable before any module
# triggers `from revoedaLicense.licenseManager import ...`.
_central_dir = str(Path.home() / ".revoeda")
if _central_dir not in sys.path:
    sys.path.append(_central_dir)

_dotenv_import_failed = False
try:
    from dotenv import load_dotenv
except ImportError:
    _dotenv_import_failed = True
    # If python-dotenv is not installed, we can't load .env files.
    # The app will rely on environment variables being set manually.
    # We define a dummy function to avoid NameError exceptions later.
    def load_dotenv(*args, **kwargs):
        # A warning will be logged inside revoedaApp where the logger is available.
        pass

_raw_load_dotenv = load_dotenv


def load_dotenv(dotenv_path=None, *args, **kwargs):
    result = _raw_load_dotenv(dotenv_path, *args, **kwargs)
    _adopt_legacy_env(dotenv_path)
    return result


# ─── CRITICAL: Load .env BEFORE any revoedaEditor imports ───────────────────────
# revoedaEditor/__init__.py eagerly imports all subpackages, which triggers
# module-level importPDKModule() calls. REVOEDA_PDK_PATH must be set correctly
# in os.environ BEFORE those imports execute.
def _early_load_env():
    """Parse --project arg and load the correct .env before revoedaEditor imports."""
    if len(sys.argv) > 1 and sys.argv[1] in ("drc", "lvs", "fill"):
        # a check from the command line names its own kit and needs no project
        for index, arg in enumerate(sys.argv):
            if arg == "--pdk" and index + 1 < len(sys.argv):
                os.environ["REVOEDA_PDK_PATH"] = str(Path(sys.argv[index + 1]).expanduser().resolve())
            elif arg.startswith("--pdk="):
                os.environ["REVOEDA_PDK_PATH"] = str(Path(arg[6:]).expanduser().resolve())
        return
    if any(arg in ("-h", "--help", "--version") for arg in sys.argv[1:]):
        parser = argparse.ArgumentParser(description="RevoEDA")
        parser.add_argument("--version", action="version", version="RevoEDA 2.0.0-alpha.1")
        parser.add_argument("--project", type=str, default=None, help="Path to project directory to open on launch")
        parser.add_argument("--switching", action="store_true", help="Internal flag: show splash screen during project switch")
        parser.parse_args()
        return

    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--project", type=str, default=None)
    args, _ = parser.parse_known_args()

    base_path = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent)).resolve()
    central_dir_name = ".revoeda"

    if args.project:
        project_dir = Path(args.project).expanduser().resolve()
    else:
        cwd = Path.cwd().resolve()
        if (cwd / "library.json").exists() or (cwd / "revoeda.conf").exists() or (cwd / "reveda.conf").exists():
            project_dir = cwd
        else:
            from revoedaEditor.backend.starterProject import starterProjectName
            project_dir = (Path.home() / "revoeda_projects"
                           / starterProjectName(base_path)).resolve()

    # Load .env with same priority chain as revoedaApp.__init__
    project_env = project_dir / ".env"
    central_env = Path.home() / central_dir_name / ".env"

    if project_env.exists():
        load_dotenv(project_env, override=True)
    elif central_env.exists():
        load_dotenv(central_env, override=True)
    else:
        base_env = base_path / ".env"
        if base_env.exists():
            load_dotenv(base_env, override=True)
        else:
            example_env = base_path / ".env.example"
            if example_env.exists():
                load_dotenv(example_env, override=True)

    # Also set up PDK parent on sys.path so the PDK package is importable
    pdk_path_str = os.environ.get("REVOEDA_PDK_PATH")
    if pdk_path_str:
        pdk_path = Path(pdk_path_str).expanduser()
        if not pdk_path.is_absolute():
            # Try relative to project dir first, then base path
            candidate = (project_dir / pdk_path_str).resolve()
            if candidate.exists():
                pdk_path = candidate
            else:
                candidate = (base_path / pdk_path_str).resolve()
                pdk_path = candidate
        else:
            pdk_path = pdk_path.resolve()

        if pdk_path.exists():
            pdk_parent = str(pdk_path.parent)
            if pdk_parent not in sys.path:
                sys.path.append(pdk_parent)
            pdk_str = str(pdk_path)
            if pdk_str not in sys.path:
                sys.path.append(pdk_str)

_early_load_env()
# ─── END early .env loading ────────────────────────────────────────────────────

from PySide6.QtCore import QRect, Qt, QStandardPaths
from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import QApplication, QSplashScreen

import revoedaEditor.gui.pythonConsole as pcon
import revoedaEditor.gui.revoedaMain as rvm
from revoedaEditor.backend.pdkLoader import pdkConfig
from revoedaEditor.backend.pluginsLoader import (
    pluginsLoader,
    unimportPluginPath,
)
from revoedaEditor.backend.starterProject import (
    starterProjectName,
    addNewStarterCells,
    ensureStarterProject,
)

# Preload modules that are only imported lazily at runtime. Under the
# Nuitka standalone build on Python 3.14, first-time execution of a
# compiled module after startup can segfault in Nuitka's compiled-object
# freelist; importing them during startup turns the lazy sites into
# harmless sys.modules cache hits. Interpreted runs are unaffected.
import revoedaEditor.gui.libraryRegistry  # noqa: F401  (used lazily in revoedaMain)
import revoedaEditor.gui.lvsResults  # noqa: F401
import revoedaEditor.gui.pdkRegistry  # noqa: F401  (used lazily in revoedaMain)
import revoedaEditor.gui.pluginsRegistry  # noqa: F401  (used lazily in revoedaMain)
import revoedaEditor.gui.utilDialogues  # noqa: F401
import revoedaEditor.fileio.extractedSchematic  # noqa: F401
import revoedaEditor.fileio.importlyrdb  # noqa: F401  (used lazily in layoutDialogues)
import revoedaEditor.features.sdl  # noqa: F401
import revoedaEditor.features.plot  # noqa: F401
import revoedaEditor.features.sim  # noqa: F401
import revoedaEditor.features.ai_terminal  # noqa: F401


def _create_splash(project_name: str = "", base_path: Path | None = None) -> QSplashScreen:
    """Create a dark-slate branded splash screen shown on startup / project switch."""
    logo_pixmap = None
    if base_path is not None:
        logo_path = base_path / "revoedaEditor" / "resources" / "revoedaLogo.png"
        if not logo_path.exists():
            logo_path = base_path / "revoedaLogo.png"
        if logo_path.exists():
            logo_pixmap = QPixmap(str(logo_path))

    width, height = 460, 230
    pixmap = QPixmap(width, height)
    pixmap.fill(QColor("#0f172a"))
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.Antialiasing, True)
    painter.setRenderHint(QPainter.SmoothPixmapTransform, True)

    painter.setPen(QColor("#38bdf8"))
    painter.drawRect(1, 1, width - 3, height - 3)

    y_offset = 18
    if logo_pixmap and not logo_pixmap.isNull():
        scaled_logo = logo_pixmap.scaledToHeight(96, Qt.SmoothTransformation)
        logo_x = (width - scaled_logo.width()) // 2
        painter.drawPixmap(logo_x, y_offset, scaled_logo)
        y_offset += scaled_logo.height() + 14
    else:
        y_offset = 65

    font_name = (
        "Segoe UI"
        if platform.system() == "Windows"
        else ("Helvetica Neue" if platform.system() == "Darwin" else "DejaVu Sans")
    )
    title_font = QFont(font_name, 14, QFont.Bold)
    painter.setFont(title_font)
    painter.setPen(QColor("#f8fafc"))
    painter.drawText(QRect(0, y_offset, width, 28), Qt.AlignHCenter | Qt.AlignTop, "RevoEDA v2.0.0-alpha.1")
    y_offset += 28

    sub_font = QFont(font_name, 10)
    painter.setFont(sub_font)
    painter.setPen(QColor("#94a3b8"))
    msg = f"Opening project: {project_name}..." if project_name else "Loading workspace..."
    painter.drawText(QRect(0, y_offset, width, height - y_offset), Qt.AlignHCenter | Qt.AlignTop, msg)
    painter.end()

    splash = QSplashScreen(pixmap)
    splash.setWindowFlags(Qt.WindowStaysOnTopHint | Qt.FramelessWindowHint | Qt.SplashScreen)
    return splash


class revoedaApp(QApplication):
    """RevoEDA application with plugin support and path management."""

    # Exit code used to signal that the app should restart with a new project
    RESTART_EXIT_CODE = 99
    # Name of the central user-level directory for shared resources
    CENTRAL_DIR_NAME = ".revoeda"

    def __init__(self, *args, projectDir: Path | None = None, showSplash: bool = False,
                 **kwargs):
        super().__init__(*args, **kwargs)
        # before any window exists, so everything is built in the right colors
        import revoedaEditor.gui.theme as theme
        self.themeName = theme.apply(self)
        self.basePath = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent)).resolve()
        app_icon_path = self.basePath / "revoedaEditor" / "resources" / "revoedaLogo.png"
        if app_icon_path.is_file():
            self.setWindowIcon(QIcon(str(app_icon_path)))
        # For installed deployments, default to a writable user directory rather
        # than CWD (which may be System32, an AppImage mount point, etc.).
        if projectDir:
            self._projectDir = projectDir.resolve()
            if not self._projectDir.exists():
                self._projectDir = self._confirmOrPickProjectDir(self._projectDir)
            addNewStarterCells(self._projectDir)
        else:
            self._projectDir = self._resolveDefaultProjectDir()
            ensureStarterProject(self._projectDir, self.basePath)

        self._splash = None

        # Show splash screen during initialization
        if showSplash:
            project_name = self._projectDir.name
            self._splash = _create_splash(project_name, self.basePath)
        else:
            self._splash = _create_splash("", self.basePath)
        self._splash.show()
        self.processEvents()

        # Load environment variables with a clear priority chain:
        # 1. Project-specific .env (in the project directory)
        # 2. User-level .env (in ~/.revoeda/)
        # 3. Bundled .env.example (in the install/base directory)
        project_env = self._projectDir / ".env"
        central_env = Path.home() / self.CENTRAL_DIR_NAME / ".env"
        if project_env.exists():
            load_dotenv(project_env, override=True)
        elif central_env.exists():
            load_dotenv(central_env, override=True)
        else:
            # Fall back to base app .env or .env.example
            self._ensureEnvFile()
            base_env = self.basePath / ".env"
            if base_env.exists():
                load_dotenv(base_env, override=True)
            else:
                example_env = self.basePath / ".env.example"
                if example_env.exists():
                    load_dotenv(example_env, override=True)

        self._setupLogger()
        self._setupPaths()  # Keep for initial defaults before project loads
        self.appMainW = rvm.MainWindow()
        # Load project from specified directory (handles .env, PDK, plugins, library, config)
        self.appMainW.projectManager.open_project(self._projectDir)
        # Refresh recent projects menu after initial project load
        self.appMainW._updateRecentProjectsMenu()

    def _resolveDefaultProjectDir(self) -> Path:
        """Determine the default project directory on launch.

        Priority:
        1. If CWD is already an initialized RevoEDA project (``library.json`` or
           ``revoeda.conf`` exists) and is writable, open CWD directly.
        2. If the user has a valid most-recent project in ``RecentProjectsStore``,
           reopen that project.
        3. Otherwise (first launch), create and open the starter project under
           ``~/revoeda_projects``: the IHP SG13G2 inverter when the kit is
           bundled, the generic CMOS inverter otherwise.
        """
        cwd = Path.cwd().resolve()
        if (cwd / "library.json").exists() or (cwd / "revoeda.conf").exists() or (cwd / "reveda.conf").exists():
            try:
                test = cwd / ".revoeda_write_test"
                test.touch()
                test.unlink()
                return cwd
            except OSError:
                pass

        try:
            from revoedaEditor.backend.projectManager import RecentProjectsStore
            for recent in RecentProjectsStore().projects:
                if recent.is_dir() and ((recent / "library.json").exists() or (recent / "revoeda.conf").exists() or (recent / "reveda.conf").exists()):
                    return recent.resolve()
        except Exception:
            pass

        return (self._userProjectsDir() / starterProjectName(self.basePath)).resolve()

    def _userProjectsDir(self) -> Path:
        """Return the default user projects directory path (without creating it).

        Creation is deferred to _confirmOrPickProjectDir so the user is asked first.
        """
        return Path.home() / "revoeda_projects"

    def _confirmOrPickProjectDir(self, proposed: Path) -> Path:
        """Ask the user whether to create a non-existent project directory.

        Shows a dialog with three choices:
        - Create the proposed directory
        - Browse for an existing directory
        - Cancel (exits the application)

        Returns the confirmed/selected project directory (guaranteed to exist).
        """
        from PySide6.QtWidgets import QMessageBox, QFileDialog

        msg = QMessageBox()
        msg.setIcon(QMessageBox.Question)
        msg.setWindowTitle("Project Directory")
        msg.setText(
            f"The project directory does not exist:\n\n{proposed}\n\n"
            f"Would you like to create it?"
        )
        create_btn = msg.addButton("Create", QMessageBox.AcceptRole)
        browse_btn = msg.addButton("Browse...", QMessageBox.ActionRole)
        cancel_btn = msg.addButton(QMessageBox.Cancel)
        msg.setDefaultButton(create_btn)
        msg.exec()

        clicked = msg.clickedButton()
        if clicked == create_btn:
            proposed.mkdir(parents=True, exist_ok=True)
            return proposed
        elif clicked == browse_btn:
            chosen = QFileDialog.getExistingDirectory(
                None, "Select Project Directory", str(Path.home())
            )
            if chosen:
                return Path(chosen).resolve()
            else:
                # User cancelled the browse dialog — exit gracefully
                sys.exit(0)
        else:
            # Cancel — exit gracefully
            sys.exit(0)

    def _ensureEnvFile(self):
        """Copy .env.example to .env on first run if .env doesn't exist."""
        if getattr(sys, "frozen", False) or hasattr(sys, "_MEIPASS"):
            return
        env_file = self.basePath / ".env"
        if not env_file.exists():
            example_file = self.basePath / ".env.example"
            if example_file.exists():
                import shutil
                try:
                    shutil.copy2(example_file, env_file)
                except OSError as e:
                    # In read-only package layouts (like AppImage mount point), copying will fail.
                    # We log the warning and fallback gracefully to loading .env.example.
                    logger = logging.getLogger("revoeda")
                    logger.warning(
                        f"Could not copy .env.example to .env at {env_file} (read-only filesystem?): {e}"
                    )

    def _getCentralDirectory(self) -> Path:
        """Return the platform-appropriate central directory path.

        Returns the path to the user-level central directory (~/.revoeda/)
        used as the default shared location for the license module and plugins.
        """
        return Path.home() / self.CENTRAL_DIR_NAME

    def _ensureCentralDirectory(self) -> Path:
        """Create central directory and subdirectories if they don't exist.

        Creates the ~/.revoeda/ directory structure including plugins/ subdirectory.
        The compiled license module (revoedaLicense.pyd/.so) is installed directly
        in ~/.revoeda/, not in a subdirectory.

        Returns:
            Path to the central directory.

        Raises:
            OSError: If directory creation fails (logged before raising).
        """
        logger = logging.getLogger("revoeda")
        central_dir = self._getCentralDirectory()
        try:
            central_dir.mkdir(parents=True, exist_ok=True)
            (central_dir / "plugins").mkdir(parents=True, exist_ok=True)
        except OSError as e:
            logger.error(
                f"Failed to create central directory structure at "
                f"{central_dir}: {e}"
            )
            raise
        return central_dir

    def _setupLicensePath(self, central_dir: Path) -> None:
        """Insert the appropriate path for revoedaLicense into sys.path.

        ~/.revoeda/ is always added to sys.path so that the revoedaLicense module
        can be found there on every startup (including after it's downloaded
        at runtime via the plugin registry).

        If a source-relative revoedaLicense/ directory exists (development mode),
        basePath is inserted with higher priority so the local copy wins.
        """
        logger = logging.getLogger("revoeda")

        # Always add central directory to sys.path so revoedaLicense
        # is discoverable there — even if downloaded later at runtime.
        # Append (not insert at 0) to avoid shadowing virtualenv packages
        # like cryptography whose Rust bindings won't resolve from ~/.revoeda/.
        path_str = str(central_dir)
        if path_str not in sys.path:
            sys.path.append(path_str)

        # In development mode, source-relative takes higher priority
        source_relative = self.basePath / "revoedaLicense"
        if source_relative.is_dir():
            base_str = str(self.basePath)
            if base_str not in sys.path:
                sys.path.insert(0, base_str)
            logger.debug(
                f"License path resolved from source-relative: {source_relative}"
            )
        else:
            logger.debug(
                f"License will be resolved from central directory: "
                f"{central_dir / 'revoedaLicense'}"
            )

    def reloadLicenseModule(self) -> None:
        """Reload the revoedaLicense module after installation.

        This should be called after the plugin registry installs the compiled
        revoedaLicense module to ensure it's properly loaded and available.
        """
        import importlib
        
        logger = logging.getLogger("revoeda")
        central_dir = self._getCentralDirectory()
        
        # Re-setup the license path
        self._setupLicensePath(central_dir)
        
        # Invalidate import caches
        importlib.invalidate_caches()
        
        # Reload the license manager module if it was already imported
        if "revoedaEditor.backend.licenseManager" in sys.modules:
            importlib.reload(sys.modules["revoedaEditor.backend.licenseManager"])
        
        logger.info("License module reloaded after installation")

    def _setupPluginPath(self, central_dir: Path) -> None:
        """Resolve and configure the plugin loading path.

        Priority:
        1. REVOEDA_PLUGIN_PATH from .env or environment (non-empty)
        2. ~/.revoeda/plugins/ (central directory default)

        If the resolved path exists, it is appended to sys.path and a
        pluginsLoader instance is created. Otherwise pluginsObj is set to None
        and a warning is logged.
        """
        logger = logging.getLogger("revoeda")
        plugin_env = os.environ.get("REVOEDA_PLUGIN_PATH")

        if plugin_env:
            # Environment variable is set and non-empty
            path_obj = Path(plugin_env).expanduser()
            self.revoedaPluginPathObj = (
                path_obj if path_obj.is_absolute() else self._projectDir / plugin_env
            ).resolve()
        else:
            # Not set or empty string — fall back to central directory plugins
            self.revoedaPluginPathObj = (central_dir / "plugins").resolve()

        if self.revoedaPluginPathObj.exists():
            path_str = str(self.revoedaPluginPathObj)
            if path_str not in sys.path:
                sys.path.append(path_str)
            logger.debug(f"Plugin path resolved: {self.revoedaPluginPathObj}")
        self.pluginsObj = pluginsLoader(
            self.revoedaPluginPathObj, includeBuiltins=True
        )

    def _setupLogger(self):
        """Initialize application logger.

        Writes to the project directory if writable, otherwise to the central
        user directory (~/.revoeda/). Never attempts to write to CWD directly,
        as it may be System32, an AppImage mount, or another read-only location.
        """
        self.logger = logging.getLogger("revoeda")
        self.logger.setLevel(logging.INFO)
        # Never propagate to the root logger: stray handlers attached there
        # (e.g. a basicConfig() call in an imported module) would write every
        # record to stderr, which can be a dead fd when the app is detached
        # from its launching terminal (OSError EIO on emit).
        self.logger.propagate = False

        # Use the project directory for logs, falling back to a central
        # user directory if the project directory is not writable.
        log_file_path = self._projectDir / "revoeda.log"
        try:
            handler = resilientFileHandler(
                log_file_path, encoding="utf-8", errors="backslashreplace"
            )
            handler.setLevel(logging.INFO)
            handler.setFormatter(
                logging.Formatter("%(asctime)s - %(name)s - %(levelname)s - %(message)s")
            )
            self.logger.addHandler(handler)
        except OSError as e:
            # Fallback stream handler so the app never crashes due to logging permission errors
            print(f"Critical: Could not create log file at {log_file_path}: {e}", file=sys.stderr)
            handler = resilientStreamHandler(sys.stderr)
            handler.setLevel(logging.WARNING)
            self.logger.addHandler(handler)
            self.logger.warning("Logging to stderr due to file system error.")

        if _dotenv_import_failed:
            self.logger.warning(
                "Package 'python-dotenv' is not installed. .env files will not be loaded. "
                "Please install it (`pip install python-dotenv`) or set environment variables manually."
            )

    def _setupPaths(self):
        """Orchestrates path resolution for PDK, license, and plugins."""
        # Ensure central directory exists and get its path
        central_dir = self._ensureCentralDirectory()

        # PDK path resolution:
        # - Absolute paths are used as-is.
        # - Relative paths are tried against project dir first, then basePath
        #   (the install directory where defaultPDK is bundled).
        pdkPath = os.environ.get("REVOEDA_PDK_PATH")
        if pdkPath:
            path_obj = Path(pdkPath).expanduser()
            if path_obj.is_absolute():
                self.revoedaPdkPathObj = path_obj.resolve()
            else:
                # Try relative to project directory first
                candidate = (self._projectDir / pdkPath).resolve()
                if candidate.exists():
                    self.revoedaPdkPathObj = candidate
                else:
                    # Fall back to relative to basePath (install dir)
                    candidate = (self.basePath / pdkPath).resolve()
                    self.revoedaPdkPathObj = candidate  # Assign even if non-existent for error below

            if self.revoedaPdkPathObj.is_dir():
                pdk_parent = str(self.revoedaPdkPathObj.parent)
                if pdk_parent not in sys.path:
                    sys.path.append(pdk_parent)
                if str(self.revoedaPdkPathObj) not in sys.path:
                    sys.path.append(str(self.revoedaPdkPathObj))
            else:
                self.logger.error(f"PDK path is not a valid directory: {self.revoedaPdkPathObj}")
                # Ultimate fallback: basePath/defaultPDK
                fallback = self.basePath / "defaultPDK"
                if fallback.is_dir():
                    self.revoedaPdkPathObj = fallback
                    pdk_parent = str(fallback.parent)
                    if pdk_parent not in sys.path:
                        sys.path.append(pdk_parent)
                    if str(fallback) not in sys.path:
                        sys.path.append(str(fallback))
                else:
                    self.logger.error(
                        f"PDK path not found: {self.revoedaPdkPathObj}. "
                        f"Default PDK also not found at {fallback}."
                    )
        else:
            self.revoedaPdkPathObj = self.basePath / "defaultPDK"
            if self.revoedaPdkPathObj.is_dir():
                pdk_parent = str(self.revoedaPdkPathObj.parent)
                if pdk_parent not in sys.path:
                    sys.path.append(pdk_parent)
                if str(self.revoedaPdkPathObj) not in sys.path:
                    sys.path.append(str(self.revoedaPdkPathObj))
            else:
                self.logger.error("Default PDK path cannot be found.")

        if self.revoedaPdkPathObj.exists():
            self.pdkConfigObj = pdkConfig(self.revoedaPdkPathObj)
        else:
            self.pdkConfigObj = None

        # License path resolution — delegate to helper
        self._setupLicensePath(central_dir)

        # Plugin path resolution — delegate to helper
        self._setupPluginPath(central_dir)

    def updatePDKPath(self, newPath: Path):
        """Update PDK path, reinitialize PDK config, and persist to .env file."""
        from revoedaEditor.backend.pdkLoader import clearPDKModuleCache

        self.revoedaPdkPathObj = newPath.resolve()

        # Update environment variable
        os.environ["REVOEDA_PDK_PATH"] = str(self.revoedaPdkPathObj)

        # Add the PDK's parent directory to sys.path so that Python can import
        # the PDK as a package (e.g. "import pdkname.module").
        pdk_parent = str(self.revoedaPdkPathObj.parent)
        if pdk_parent not in sys.path:
            sys.path.append(pdk_parent)

        # Also add the PDK path itself for direct module imports within the PDK
        if str(self.revoedaPdkPathObj) not in sys.path:
            sys.path.append(str(self.revoedaPdkPathObj))

        # Clear cached PDK modules so the new PDK's modules are imported fresh
        clearPDKModuleCache()

        # Reinitialize the PDK configuration object so menus and callbacks
        # reflect the new PDK's config.json
        if self.revoedaPdkPathObj.exists():
            self.pdkConfigObj = pdkConfig(self.revoedaPdkPathObj)
        else:
            self.pdkConfigObj = None

        # Persist to .env file
        self.update_env_file("REVOEDA_PDK_PATH", str(self.revoedaPdkPathObj))

        self.logger.info(f"PDK path updated to: {self.revoedaPdkPathObj}")

    def updatePluginsPath(self, newPath: str):
        """Update plugin path and persist to .env file"""
        if newPath:
            newPathObj = Path(newPath).resolve()
            # Update environment variable
            os.environ["REVOEDA_PLUGIN_PATH"] = str(newPathObj)
            # Detach the previous plugin directory from sys.path/sys.modules
            # first — packages left behind can shadow the new location's
            # imports or execute an incompatible binary shim and crash.
            oldPathObj = getattr(self, "revoedaPluginPathObj", None)
            if oldPathObj is not None and oldPathObj != newPathObj:
                unimportPluginPath(oldPathObj)
            self.revoedaPluginPathObj = newPathObj
            self.pluginsObj = pluginsLoader(
                self.revoedaPluginPathObj, includeBuiltins=True
            )
            if os.environ.get("REVOEDA_AUTO_UPDATE_CHECK") == "1":
                self.pluginsObj.checkForUpdates(force=True)

            # Persist to .env file
            self.update_env_file("REVOEDA_PLUGIN_PATH", str(self.revoedaPluginPathObj))
            self.logger.info(f"Plugin path updated to: {self.revoedaPluginPathObj}")

    def update_env_file(self, key, value):
        """Update or add environment variable in .env file"""
        env_file = self._projectDir / ".env"
        
        # If writing to the base installation path (which is read-only in AppImage,
        # or shouldn't be polluted), fall back to writing to the user central .env.
        if (self._projectDir == self.basePath) or (env_file.parent == self.basePath):
            central_dir = Path.home() / self.CENTRAL_DIR_NAME
            try:
                central_dir.mkdir(parents=True, exist_ok=True)
                env_file = central_dir / ".env"
            except OSError:
                pass

        lines = []

        try:
            # Read existing .env file if it exists
            if env_file.exists():
                with env_file.open("r", encoding="utf-8") as f:
                    lines = f.readlines()

            # Update or add the key-value pair
            keyFound = False
            for i, line in enumerate(lines):
                if line.strip().startswith(f"{key}="):
                    lines[i] = f"{key}={value}\n"
                    keyFound = True
                    break

            if not keyFound:
                lines.append(f"{key}={value}\n")

            # Write back to .env file
            with env_file.open("w", encoding="utf-8") as f:
                f.writelines(lines)
        except OSError as e:
            self.logger.warning(
                f"Could not persist setting '{key}={value}' to environment file at {env_file}: {e}"
            )


def main():
    if len(sys.argv) > 1 and sys.argv[1] in ("drc", "lvs", "fill"):
        # a check on a file: no window, and the exit status is the verdict
        import revoedaEditor.checks.commandLine as commandLine
        sys.exit(commandLine.main(sys.argv[1:]))
    parser = argparse.ArgumentParser(
        description="RevoEDA",
        epilog="Checks without a window: 'revoeda drc LAYOUT' and "
               "'revoeda lvs LAYOUT NETLIST'; density fill: 'revoeda fill LAYOUT -o FILE' "
               "(each takes --help).")
    parser.add_argument(
        "--version",
        action="version",
        version="RevoEDA 2.0.0-alpha.1",
    )
    parser.add_argument(
        "--smoke-test",
        action="store_true",
        help="Initialize GUI, PDK, and built-in features headlessly, print status, and exit",
    )
    parser.add_argument(
        "--project",
        type=str,
        default=None,
        help="Path to project directory to open on launch",
    )
    parser.add_argument(
        "--example",
        type=str,
        default=None,
        metavar="KIT",
        help="Open the example project of a kit this build carries, such as sky130_pdk",
    )
    parser.add_argument(
        "--run-testbench",
        type=str,
        default=None,
        metavar="LIBRARY/CELL",
        help="Run that cell's testbench, print what it found, and exit",
    )
    parser.add_argument(
        "--switching",
        action="store_true",
        help="Internal flag: show splash screen during project switch",
    )
    args, qt_args = parser.parse_known_args()
    if args.smoke_test or args.run_testbench:
        # a scripted run asks the network for nothing
        os.environ.setdefault("REVOEDA_DISABLE_UPDATE_CHECK", "1")

    # Determine project directory
    project_dir = Path(args.project).expanduser().resolve() if args.project else None
    if args.example:
        import revoedaEditor.backend.kits as kits
        root = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent)).resolve()
        kit = next((k for k in kits.availableKits(root) if k.path.name == args.example), None)
        if kit is None:
            parser.error(f"no kit named {args.example}; this build has "
                         + ", ".join(k.path.name for k in kits.availableKits(root)))
        project_dir = kits.exampleProject(Path.home() / "revoeda_projects", kit, root)
        os.chdir(project_dir)

    app = revoedaApp([sys.argv[0]] + qt_args, projectDir=project_dir,
                    showSplash=args.switching)
    style_map = {"Windows": "Fusion", "Linux": "Fusion", "Darwin": "macOS"}
    style = style_map.get(platform.system())
    if style and app.themeName == "system":
        app.setStyle(style)  # the dark and light themes have set their own

    # Window title is now set by ProjectManager.open_project()
    if args.smoke_test:
        loaded = list(app.pluginsObj.plugins.keys()) if getattr(app, "pluginsObj", None) else []
        open_views = [f"{v.libraryName}/{v.cellName}/{v.viewName}" for v in app.appMainW.openViews]
        print(f"SMOKE_OK version=2.0.0-alpha.1 plugins={loaded} openViews={open_views} base={app.basePath}")
        if app._splash is not None:
            app._splash.close()
        app.appMainW._restartingForProjectSwitch = True
        app.appMainW.close()
        sys.exit(0)

    if args.run_testbench:
        import revoedaEditor.checks.runBench as runBench
        app.appMainW.show()
        verdict = runBench.run(app.appMainW, args.run_testbench)
        sys.stdout.flush()
        # leave the way the window does when it is closed: ending the process
        # under the libraries still at work is a crash on Windows
        app.appMainW._restartingForProjectSwitch = True
        app.appMainW.close()
        sys.exit(verdict)

    console = app.appMainW.centralW.console
    with redirect_stdout(console), redirect_stderr(pcon.Redirect(console.errorwrite)):
        app.appMainW.show()
        if len(app.appMainW.centralW.mdiArea.subWindowList()) >= 2:
            from PySide6.QtCore import QTimer
            QTimer.singleShot(40, app.appMainW.tileWorkspaceWindows)
        # Dismiss splash once main window is visible
        if app._splash is not None:
            app._splash.finish(app.appMainW)
        exit_code = app.exec()

    # If exit code signals a restart, re-launch with the new project path
    if exit_code == revoedaApp.RESTART_EXIT_CODE:
        new_project = os.environ.get("REVOEDA_RESTART_PROJECT", "")
        # Determine how to restart the application.
        # Support AppImage, compiled standalone binaries, and source runs.
        appimage_path = os.environ.get("APPIMAGE")
        
        # Check if the application is compiled (Nuitka standalone defines sys.frozen or registers __compiled__)
        is_compiled = hasattr(sys, "frozen") or "__compiled__" in sys.modules
        
        executable = Path(sys.executable).absolute()
        
        # Nuitka standalone builds set sys.executable to a phantom path (e.g. .../revoeda/python)
        # which does not actually exist. In standalone builds, sys.argv[0] contains the path of the
        # actual executable binary (such as revoeda.bin).
        if is_compiled or not executable.exists() or not executable.is_absolute():
            # Try resolving from sys.argv[0] (which is the executed binary path in standalone mode)
            executable = Path(sys.argv[0]).absolute()
            
            # If sys.argv[0] is still not found/valid, try resolving sys.executable via PATH as fallback
            if not executable.exists():
                import shutil
                resolved = shutil.which(sys.executable)
                if resolved:
                    executable = Path(resolved).absolute()

        is_python_interpreter = executable.stem.lower().startswith("python")

        if appimage_path:
            # Running as AppImage: re-launch the .AppImage file itself (mount point is ephemeral)
            cmd = [appimage_path]
        elif is_python_interpreter:
            # Running from source: need to pass the script path
            cmd = [str(executable), str(Path(__file__).resolve())]
        else:
            # Running as compiled binary (Nuitka): executable is the app itself
            cmd = [str(executable)]
        if new_project:
            cmd.extend(["--project", new_project])
        cmd.append("--switching")
        # Log the restart command for debugging
        logging.getLogger("revoeda").info(f"Restarting with command: {cmd}")
        subprocess.Popen(cmd)
        os._exit(0)  # Hard exit to ensure process terminates immediately

    sys.exit(exit_code)


if __name__ == "__main__":
    main()
