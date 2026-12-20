import gc
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import time
import tkinter as tk
from tkinter import ttk
import unittest
from unittest.mock import patch

from desktop_core import endpoint, validate_api_key
from desktop_ui import App
from test_desktop import FakeAI


def descendants(widget):
    for child in widget.winfo_children():
        yield child
        yield from descendants(child)


class AISettingsUITests(unittest.TestCase):
    def setUp(self):
        gc.collect()
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.root = tk.Tk()
        self.addCleanup(self.root.destroy)

    def open_settings(self, app):
        app.more_menu.invoke(0)
        self.root.update()
        dialog = next(w for w in self.root.winfo_children() if isinstance(w, tk.Toplevel))
        fields = [w for w in descendants(dialog) if w.winfo_class() == "TEntry"]
        buttons = {w.cget("text"): w for w in descendants(dialog) if isinstance(w, ttk.Button)}
        return dialog, fields, buttons

    def click(self, button):
        self.root.update()
        self.assertTrue(button.winfo_viewable())
        x, y = button.winfo_width() // 2, button.winfo_height() // 2
        button.event_generate("<Enter>", x=x, y=y)
        button.event_generate("<ButtonPress-1>", x=x, y=y)
        button.event_generate("<ButtonRelease-1>", x=x, y=y)
        self.root.update()

    def fill(self, fields, *values):
        for field, value in zip(fields, values):
            field.delete(0, "end")
            field.insert(0, value)

    def wait_for(self, window, text):
        deadline = time.monotonic() + 4
        while time.monotonic() < deadline:
            self.root.update()
            for label in descendants(window):
                if isinstance(label, ttk.Label) and text in label.cget("text"):
                    return
            time.sleep(.02)
        self.fail("Dialog did not display: " + text)

    def test_oversized_font_buttons_stay_visible_and_validation_is_inline(self):
        app = App(self.root, self.folder, [])
        ttk.Style(self.root).configure(".", font=("Microsoft YaHei UI", 20))
        dialog, _, buttons = self.open_settings(app)
        for name in ("测试连接", "保存"):
            button = buttons[name]
            self.assertGreaterEqual(button.winfo_height(), 40)
            self.assertLessEqual(button.winfo_rooty() + button.winfo_height(),
                                 dialog.winfo_rooty() + dialog.winfo_height())
            self.click(button)
            self.wait_for(dialog, "请填写模型名称")
        self.assertFalse(app.settings_path.exists())

    def test_click_test_save_and_reopen_with_encrypted_key(self):
        fake = FakeAI()
        self.addCleanup(fake.close)
        app = App(self.root, self.folder, [])
        dialog, fields, buttons = self.open_settings(app)
        self.fill(fields, fake.config["base"], fake.config["model"], "denied-key")
        self.click(buttons["测试连接"])
        self.wait_for(dialog, "HTTP 401")
        self.assertFalse(app.settings_path.exists())
        self.fill(fields, fake.config["base"], fake.config["model"], "accepted-key")
        effort = next(w for w in descendants(dialog) if isinstance(w, ttk.Combobox))
        effort.current(3)
        self.click(buttons["测试连接"])
        self.wait_for(dialog, "连接成功")
        self.assertEqual(fake.last[0:2], ("/v1/chat/completions", "Bearer accepted-key"))
        self.assertEqual(fake.last[2]["model"], fake.config["model"])
        self.assertEqual(fake.last[2]["reasoning_effort"], "high")
        self.click(buttons["保存"])
        self.wait_for(dialog, "已保存，连接测试通过")
        stored = app.settings_path.read_text(encoding="utf-8")
        self.assertNotIn("accepted-key", stored)
        self.assertEqual(json.loads(stored)["ai"]["base"], fake.config["base"])
        self.assertEqual(fields[-1].get(), "")
        self.click(buttons["关闭"])

        new_root = tk.Tk()
        self.addCleanup(new_root.destroy)
        self.root = new_root
        reopened = App(new_root, self.folder, [])
        dialog, fields, buttons = self.open_settings(reopened)
        self.assertEqual(next(w for w in descendants(dialog) if isinstance(w, ttk.Combobox)).get(), "高")
        self.assertEqual([field.get() for field in fields], [fake.config["base"], fake.config["model"], ""])
        fake.last = None
        self.click(buttons["测试连接"])
        self.wait_for(dialog, "连接成功")
        self.assertEqual(fake.last[1], "Bearer accepted-key")

    def test_address_forms(self):
        self.assertEqual(endpoint("https://api.openai.com"), "https://api.openai.com/v1/chat/completions")
        self.assertEqual(endpoint("https://custom.example/api/v1/chat/completions/"),
                         "https://custom.example/api/v1/chat/completions")
        with self.assertRaisesRegex(ValueError, "Responses API"):
            endpoint("https://api.openai.com/v1/responses")
        url = endpoint("http://192.168.1.23:11434/v1")
        self.assertEqual(url, "http://192.168.1.23:11434/v1/chat/completions")
        validate_api_key(url, "")
        with self.assertRaisesRegex(ValueError, "允许通过局域网 HTTP 发送 Key"):
            validate_api_key(url, "secret")
        validate_api_key(url, "fixture-key", allow_lan_http=True)
        with self.assertRaisesRegex(ValueError, "远程 API 地址须使用 HTTPS"):
            endpoint("http://custom.example/v1")
        with self.assertRaisesRegex(ValueError, "参数"):
            endpoint("https://custom.example/v1?foo=bar")

    def test_no_key_can_connect_save_and_open_import(self):
        fake = FakeAI()
        self.addCleanup(fake.close)
        app = App(self.root, self.folder, [])
        dialog, fields, buttons = self.open_settings(app)
        self.fill(fields, fake.config["base"], fake.config["model"], "")
        self.click(buttons["测试连接"])
        self.wait_for(dialog, "连接成功")
        self.assertIsNone(fake.last[1])
        self.assertNotIn("reasoning_effort", fake.last[2])
        self.click(buttons["保存"])
        self.wait_for(dialog, "已保存，连接测试通过")
        self.assertEqual(json.loads(app.settings_path.read_text(encoding="utf-8"))["ai"], fake.config)
        self.click(buttons["关闭"])
        app.ai_button.invoke()
        self.root.update()
        opened = next(w for w in self.root.winfo_children() if isinstance(w, tk.Toplevel))
        self.assertEqual(opened.title(), "识别文件和文字")

    def test_private_http_with_key_requires_consent_then_connects_and_saves(self):
        app = App(self.root, self.folder, [])
        dialog, fields, buttons = self.open_settings(app)
        address = "http://10.0.0.8:8080/v1"
        self.fill(fields, address, "test-model", "fixture-key")
        checkbox = next(w for w in descendants(dialog) if isinstance(w, ttk.Checkbutton))
        self.click(buttons["测试连接"])
        self.wait_for(dialog, "请勾选")
        self.click(buttons["保存"])
        self.assertFalse(app.settings_path.exists())
        self.click(checkbox)
        with patch("desktop_core.urllib.request.build_opener") as build:
            build.return_value.open.return_value = BytesIO(b'{"choices":[{"message":{"content":"OK"}}]}')
            self.click(buttons["测试连接"])
            self.wait_for(dialog, "连接成功")
            request = build.return_value.open.call_args.args[0]
            self.assertEqual(request.full_url, address + "/chat/completions")
            self.assertEqual(request.get_header("Authorization"), "Bearer fixture-key")
            self.assertEqual(json.loads(request.data)["model"], "test-model")
        self.click(buttons["保存"])
        self.wait_for(dialog, "已保存，连接测试通过")
        saved = json.loads(app.settings_path.read_text(encoding="utf-8"))["ai"]
        self.assertIs(saved["allow_lan_http"], True)
        self.assertEqual(saved["base"], address)
        self.assertNotEqual(saved["key"], "fixture-key")
        self.click(buttons["关闭"])
        dialog, fields, _ = self.open_settings(app)
        checkbox = next(w for w in descendants(dialog) if isinstance(w, ttk.Checkbutton))
        self.assertTrue(checkbox.instate(["selected"]))
        fields[0].insert("end", "/")
        self.assertFalse(checkbox.instate(["selected"]))
