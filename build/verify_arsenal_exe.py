# Copyright (c) 2026 Num58
# SPDX-License-Identifier: MIT
import ctypes as c
from ctypes import wintypes as w
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time

root = Path(__file__).resolve().parents[1]
exe = root / "AI兵器谱.exe"
user = c.windll.user32
kernel = c.windll.kernel32
callback = c.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
user.PostMessageW.argtypes = [w.HWND, w.UINT, w.WPARAM, w.LPARAM]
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
                user.PostMessageW(found.pop(), 0x10, 0, 0)
                assert app.wait(timeout=15) == 0
                print("Real desktop window opened and closed normally:", executable.parent)
                return
            assert app.poll() is None, app.returncode
            time.sleep(0.1)
        raise AssertionError("Application window did not open")
    finally:
        if app.poll() is None:
            app.kill()
            app.wait()


with tempfile.TemporaryDirectory() as tmp:
    env = {**os.environ, "LOCALAPPDATA": tmp, "PATH": os.path.join(os.environ["WINDIR"], "System32")}
    fresh=Path(tmp)/exe.name
    shutil.copyfile(exe,fresh)
    run(fresh, [], env)
    data = root / "data"
    catalog = data / "catalog.json"
    digest = hashlib.sha256(catalog.read_bytes()).digest()
    run(exe, [], env)
    assert hashlib.sha256(catalog.read_bytes()).digest() == digest
    print("Existing catalog checksum unchanged")
