# Copyright (c) 2026 Num58
# SPDX-License-Identifier: MIT
"""Build a Windows x64 single-file launcher with the local CPython and Tk runtime."""
import os
from pathlib import Path
import platform
import subprocess
import sys
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
SKIP = {"__pycache__", "site-packages", "ensurepip", "idlelib", "turtledemo", "test", "tests"}


def build():
    if sys.platform != "win32" or platform.machine().lower() not in {"amd64", "x86_64"} or sys.version_info[:2] != (3, 12):
        raise SystemExit("Use the full Windows x64 Python 3.12 distribution with Tk.")
    python = Path(sys.base_prefix)
    compiler = Path(os.environ["WINDIR"]) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"
    output = ROOT / "AI兵器谱.exe"
    with tempfile.TemporaryDirectory(prefix=".windows-release-", dir=ROOT / "build") as temp:
        payload = Path(temp) / "runtime.zip"
        executable = Path(temp) / output.name
        with zipfile.ZipFile(payload, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
            for name in ["pythonw.exe", "LICENSE.txt", *[p.name for p in python.glob("*.dll")]]:
                archive.write(python / name, name)
            for folder in ("Lib", "DLLs", "tcl"):
                for path in sorted((python / folder).rglob("*")):
                    relative = path.relative_to(python)
                    if path.is_file() and path.suffix != ".pyc" and not SKIP.intersection(relative.parts):
                        archive.write(path, relative.as_posix())
            for name in ("Desktop.pyw", "desktop_ui.py", "desktop_core.py", "desktop_search.py", "desktop_compare.py",
                         "desktop_display.py", "desktop_recommend.py", "desktop_recommend_ui.py", "catalog_mcp.py",
                         "desktop_backup.py"):
                archive.write(ROOT / name, name)
            for path in sorted((ROOT / "desktop_assets").rglob("*")):
                if path.suffix in {".png", ".ico"}:
                    archive.write(path, path.relative_to(ROOT).as_posix())
        subprocess.run([
            str(compiler), "/nologo", "/target:winexe", "/platform:x64", "/optimize+", "/codepage:65001",
            "/reference:System.Windows.Forms.dll", "/reference:System.IO.Compression.dll",
            "/reference:System.IO.Compression.FileSystem.dll", "/out:" + str(executable),
            "/win32icon:" + str(ROOT / "desktop_assets/arsenal.ico"),
            "/resource:" + str(payload) + ",AIArsenal.Runtime", str(ROOT / "build/Launcher.cs"),
        ], check=True)
        executable.replace(output)


if __name__ == "__main__":
    if len(sys.argv) != 1:
        raise SystemExit("Run without arguments. The executable is written to the project root.")
    build()
