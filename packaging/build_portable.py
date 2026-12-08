#!/usr/bin/env python3
# SPDX-License-Identifier: MPL-2.0
#
# RevoEDA
# Copyright (c) 2026 carrierprincess

"""Cross-platform portable standalone builder for RevoEDA (Linux & Windows).

Produces:
1. A portable folder archive (``.tar.gz`` on Linux, ``.zip`` on Windows) containing
   a self-contained ``revoeda`` / ``revoeda.exe`` with zero Python install required.
2. A single-file portable executable (``revoeda-<ver>-linux-x86_64`` or
   ``revoeda-<ver>-windows-x86_64.exe``) that users can download and run
   directly.
"""

from __future__ import annotations

import argparse
import os
import platform
import shutil
import subprocess
import sys
import tarfile
import zipfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
APP_VERSION = "2.0.0-alpha.1"


def _data_arg(src_rel: str, dst_rel: str) -> str:
    sep = ";" if platform.system() == "Windows" else ":"
    return f"--add-data={REPO_ROOT / src_rel}{sep}{dst_rel}"


def _common_pyinstaller_flags() -> list[str]:
    flags = [
        "--windowed",
        f"--paths={REPO_ROOT}",
        _data_arg("defaultPDK", "defaultPDK"),
        _data_arg("ihp_pdk", "ihp_pdk"),
        _data_arg("sky130_pdk", "sky130_pdk"),
        _data_arg("pdk_stubs", "pdk_stubs"),
        _data_arg("docs", "docs"),
        _data_arg("registry", "registry"),
        _data_arg(".env.example", "."),
        _data_arg("LICENSE.txt", "."),
        # simulators this build ships, when the folder has been filled in
        *([_data_arg("simulators", "simulators")] if (REPO_ROOT / "simulators").is_dir() else []),
        _data_arg("revoedaEditor/LICENSE.txt", "revoedaEditor"),
        _data_arg("revoedaEditor/resources", "revoedaEditor/resources"),
        _data_arg("revoedaEditor/fileio/schemas", "revoedaEditor/fileio/schemas"),
    ]

    ico = REPO_ROOT / "revoedaEditor" / "resources" / "revoedaCoreLogo.ico"
    if platform.system() == "Windows" and ico.is_file():
        flags.append(f"--icon={ico}")

    hidden_imports = [
        "defaultPDK",
        "defaultPDK.callbacks",
        "defaultPDK.process",
        "defaultPDK.schLayers",
        "defaultPDK.symLayers",
        "defaultPDK.layoutLayers",
        "defaultPDK.pcells",
        "revoedaEditor.features",
        "revoedaEditor.features.sdl",
        "revoedaEditor.features.plot",
        "revoedaEditor.features.sim",
        "revoedaEditor.features.ai_terminal",
        "PySide6.QtSvg",
        "PySide6.QtPrintSupport",
        "PySide6.QtOpenGL",
        "pyqtgraph.exporters",
    ]
    for mod in hidden_imports:
        flags.append(f"--hidden-import={mod}")

    excludes = [
        "pytest",
        "hypothesis",
        "black",
        "nuitka",
        "tkinter",
        "PySide6.QtWebEngineWidgets",
        "PySide6.QtWebEngineCore",
        "PySide6.QtWebChannel",
        "PySide6.QtPositioning",
        "PySide6.Qt3DCore",
        "PySide6.Qt3DRender",
        "PySide6.QtMultimedia",
        "PySide6.QtQuick",
        "PySide6.QtQml",
    ]
    for exc in excludes:
        flags.append(f"--exclude-module={exc}")

    return flags


# The machine's own copies of these must be the ones loaded. Its graphics
# drivers are built against them, and an older copy carried in the package
# stops the drivers from loading, so no window can open.
LEFT_TO_THE_MACHINE = ("libstdc++.so", "libgcc_s.so")


def _build(kind: str, name: str, dist: Path, work: Path, spec_dir: Path,
           flags: list[str], entry: str) -> None:
    """Write the build description, leave out what the machine supplies, build."""
    subprocess.run([sys.executable, "-m", "PyInstaller.utils.cliutils.makespec", kind,
                    f"--name={name}", f"--specpath={spec_dir}", *flags, entry],
                   cwd=REPO_ROOT, check=True)
    spec = spec_dir / f"{name}.spec"
    text = spec.read_text(encoding="utf-8")
    marker = "pyz = PYZ("
    if text.count(marker) != 1:
        raise SystemExit(f"{spec} is not laid out as expected; cannot filter its libraries")
    if platform.system() == "Linux":
        text = text.replace(marker, (
            f"a.binaries = [entry for entry in a.binaries\n"
            f"              if not entry[0].rpartition('/')[2].startswith({LEFT_TO_THE_MACHINE!r})]\n"
            + marker))
        spec.write_text(text, encoding="utf-8")
    subprocess.run([sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean",
                    f"--distpath={dist}", f"--workpath={work}", str(spec)],
                   cwd=REPO_ROOT, check=True)


def build_portable(mode: str = "both") -> list[Path]:
    dist_dir = REPO_ROOT / "dist"
    build_dir = REPO_ROOT / "build" / "pyinstaller"
    spec_dir = build_dir / "specs"
    dist_dir.mkdir(parents=True, exist_ok=True)
    build_dir.mkdir(parents=True, exist_ok=True)
    spec_dir.mkdir(parents=True, exist_ok=True)

    sys_tag = "windows" if platform.system() == "Windows" else platform.system().lower()
    arch_tag = platform.machine().lower()
    if arch_tag in ("amd64", "x86_64"):
        arch_tag = "x86_64"

    entry = str(REPO_ROOT / "revoeda.py")
    base_flags = _common_pyinstaller_flags()
    artifacts: list[Path] = []

    if mode in ("onedir", "both"):
        bundle_name = f"revoeda-{APP_VERSION}-{sys_tag}-{arch_tag}-portable"
        _build("--onedir", "revoeda", dist_dir / "onedir", build_dir / "onedir",
               spec_dir, base_flags, entry)
        folder = dist_dir / "onedir" / "revoeda"
        if platform.system() == "Windows":
            zip_out = dist_dir / f"{bundle_name}.zip"
            with zipfile.ZipFile(zip_out, "w", zipfile.ZIP_DEFLATED) as zf:
                for path in folder.rglob("*"):
                    if path.is_file():
                        zf.write(path, Path("revoeda") / path.relative_to(folder))
            artifacts.append(zip_out)
        else:
            tar_out = dist_dir / f"{bundle_name}.tar.gz"
            with tarfile.open(tar_out, "w:gz") as tf:
                tf.add(folder, arcname="revoeda")
            artifacts.append(tar_out)

    if mode in ("onefile", "both"):
        exe_stem = f"revoeda-{APP_VERSION}-{sys_tag}-{arch_tag}"
        _build("--onefile", exe_stem, dist_dir, build_dir / "onefile",
               spec_dir, base_flags, entry)
        suffix = ".exe" if platform.system() == "Windows" else ""
        exe_out = dist_dir / f"{exe_stem}{suffix}"
        if platform.system() != "Windows" and exe_out.is_file():
            exe_out.chmod(0o755)
        artifacts.append(exe_out)

    print("Built portable artifacts:")
    for art in artifacts:
        size_mb = art.stat().st_size / (1024 * 1024)
        print(f"  - {art} ({size_mb:.1f} MB)")
    return artifacts


def main() -> None:
    parser = argparse.ArgumentParser(description="Build portable RevoEDA executables")
    parser.add_argument(
        "--mode",
        choices=("onefile", "onedir", "both"),
        default="both",
        help="Build single-file executable, portable folder archive, or both",
    )
    args = parser.parse_args()
    build_portable(args.mode)


if __name__ == "__main__":
    main()
