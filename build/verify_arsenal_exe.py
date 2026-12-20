# Copyright (c) 2026 Num58
# SPDX-License-Identifier: MIT
import ctypes as c
from ctypes import wintypes as w
import argparse
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time

root = Path(__file__).resolve().parents[1]
exe = root / "AI兵器谱.exe"
user = c.windll.user32
kernel = c.windll.kernel32
callback = c.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
user.PostMessageW.argtypes = [w.HWND, w.UINT, w.WPARAM, w.LPARAM]
user.GetWindowDpiAwarenessContext.argtypes = [w.HWND]
user.GetWindowDpiAwarenessContext.restype = c.c_void_p
user.AreDpiAwarenessContextsEqual.argtypes = [c.c_void_p,c.c_void_p]
user.AreDpiAwarenessContextsEqual.restype = w.BOOL
user.GetDpiForWindow.argtypes = [w.HWND]
user.GetDpiForWindow.restype = w.UINT
kernel.OpenProcess.restype = w.HANDLE
kernel.QueryFullProcessImageNameW.argtypes = [w.HANDLE,w.DWORD,w.LPWSTR,c.POINTER(w.DWORD)]
kernel.CloseHandle.argtypes = [w.HANDLE]


def window(launcher_pid):
    matches = []

    @callback
    def capture(handle, _):
        buf = c.create_unicode_buffer(128)
        user.GetWindowTextW(handle, buf, len(buf))
        if user.IsWindowVisible(handle) and buf.value == "AI兵器谱":
            owner = w.DWORD()
            user.GetWindowThreadProcessId(handle,c.byref(owner))
            process = kernel.OpenProcess(0x1000, False, owner)
            if process:
                try:
                    name = c.create_unicode_buffer(32768)
                    length=w.DWORD(len(name))
                    if kernel.QueryFullProcessImageNameW(process,0,name,c.byref(length)):
                        if Path(name.value).parent.name.startswith(f"AIArsenal-{launcher_pid}-"):
                            matches.append(handle)
                finally:
                    kernel.CloseHandle(process)
        return True

    user.EnumWindows(capture, 0)
    return set(matches)


def run(executable, args, env):
    app = subprocess.Popen([str(executable), *args], env=env)
    started = time.monotonic()
    try:
        while time.monotonic() - started < 20:
            found = window(app.pid)
            if found:
                handle=found.pop()
                context=user.GetWindowDpiAwarenessContext(handle)
                dpi=user.GetDpiForWindow(handle)
                user.PostMessageW(handle, 0x10, 0, 0)
                assert app.wait(timeout=15) == 0
                assert user.AreDpiAwarenessContextsEqual(context,c.c_void_p(-4)), "Window must be per-monitor DPI aware v2"
                print(f"Desktop window opened using Per Monitor V2 ({dpi} DPI):", executable.parent)
                return
            assert app.poll() is None, app.returncode
            time.sleep(0.1)
        raise AssertionError("Application window did not open")
    finally:
        if app.poll() is None:
            app.kill()
            app.wait()


def verify_migration(executable, env):
    sys.path.insert(0, str(root))
    from catalog_mcp import Catalog
    import desktop_backup as backup
    import desktop_core as core

    target = executable.parent / "data" / "catalog.json"
    archive = executable.parent / "portable.zip"
    with tempfile.TemporaryDirectory(prefix="arsenal-old-") as disposable:
        old = Path(disposable)
        source = old / "source"
        source.mkdir()
        (source / "SKILL.md").write_text("---\nname: portable-demo\ndescription: Mark a verified result.\n---\n",
                                         encoding="utf-8")
        (source / "guide.md").write_text("Portable companion file.", encoding="utf-8")
        first = old / "data" / "catalog.json"
        rows = [core.validated({"id": "skill", "name": "portable-demo", "type": "skill",
                                "source": str(source / "SKILL.md")}),
                core.validated({"id": "flow", "name": "portable-workflow", "type": "workflow",
                                "refs": [{"id": "skill", "title": "Use portable demo"}]})]
        state = core.save_catalog(core.load_catalog(first), rows, first)
        backup.export_bundle(archive, state, first.parent)
    assert not source.exists(), "Migration must not rely on the original source"
    count, resources, missing, _, token = backup.preview(archive)
    assert (count, resources, missing) == (2, 1, [])
    backup.restore_bundle(archive, target, 0, token)
    digest = hashlib.sha256(target.read_bytes()).digest()
    run(executable, [], env)
    assert hashlib.sha256(target.read_bytes()).digest() == digest
    destination = executable.parent / "workspace"
    destination.mkdir()
    catalog = Catalog(target, destination)
    assert catalog.call("catalog_search", {"query": "portable-demo", "kind": "skill"})["total"] == 1
    skill = catalog.call("catalog_get", {"id": "skill"})
    workflow = catalog.call("catalog_get", {"id": "flow"})
    assert workflow["entry"]["refs"][0]["id"] == "skill"
    check = catalog.call("catalog_check_plan", {"entries": [{"id": "skill", "version": skill["version"]}]})
    assert check["entries"][0]["status"] == "ready"
    catalog.call("catalog_install", {"id": "skill", "client": "codex", "expected_version": skill["version"]})
    installed = destination / ".agents" / "skills" / "portable-demo"
    assert (installed / "SKILL.md").is_file()
    assert (installed / "guide.md").read_text(encoding="utf-8") == "Portable companion file."
    print("Restored catalog launched; search, workflow references and versioned Skill installation passed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--clean", action="store_true", help="Verify the packaged executable beside a clean source tree")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        env = {**os.environ, "LOCALAPPDATA": tmp, "PATH": os.path.join(os.environ["WINDIR"], "System32")}
        data = root / "data"
        if args.clean:
            assert not data.exists(), "The release must start without a data directory"
            run(exe, [], env)
            assert not data.exists(), "Launching alone must not write to the catalog"
        else:
            fresh = Path(tmp) / exe.name
            shutil.copyfile(exe, fresh)
            run(fresh, [], env)
            assert not (fresh.parent / "data").exists(), "Launching alone must not write to the catalog"
            verify_migration(fresh, env)
            catalog = data / "catalog.json"
            digest = hashlib.sha256(catalog.read_bytes()).digest()
            run(exe, [], env)
            assert hashlib.sha256(catalog.read_bytes()).digest() == digest
            print("Existing catalog checksum unchanged")
