from pathlib import Path
from tempfile import TemporaryDirectory
import time
import tkinter as tk
from tkinter import ttk
import unittest
from unittest.mock import patch

import desktop_core as core
from desktop_ui import App


def children(parent):
    for widget in parent.winfo_children():
        yield widget
        yield from children(widget)


class ImportReviewRecoveryTests(unittest.TestCase):
    def setUp(self):
        self.folder = TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.root = tk.Tk()
        self.addCleanup(self.root.destroy)
        self.app = App(self.root, Path(self.folder.name), [])

    def window(self, title):
        return next(w for w in self.root.winfo_children() if isinstance(w, tk.Toplevel) and w.title() == title)

    def button(self, win, text):
        return next(w for w in children(win) if isinstance(w, ttk.Button) and w.cget("text") == text)

    def table(self, win):
        return next(w for w in children(win) if isinstance(w, ttk.Treeview))

    def wait(self, predicate):
        end = time.monotonic() + 5
        while not predicate() and time.monotonic() < end:
            self.root.update()
            time.sleep(.015)
        self.assertTrue(predicate())

    def test_large_review_preserves_view_and_commits_preview_after_retry(self):
        drafts = [(0, core.validated({"type":"skill", "name":f"草稿 {i}"})) for i in range(900)]
        self.app.display.dpi = 144
        self.root.tk.call("tk", "scaling", 2)
        self.app.review_import("批次", drafts, [("验收套装","","")])
        win = self.window("待确认导入")
        win.geometry("1005x630")
        self.root.update()
        table = self.table(win)
        self.button(win, "取消全选").invoke()
        filter_box = next(w for w in children(win) if isinstance(w, ttk.Combobox) and w.get() == "全部状态")
        filter_box.set("新增")
        filter_box.event_generate("<<ComboboxSelected>>")
        self.root.update()
        table.focus("450")
        table.selection_set("450")
        table.focus_force()
        table.see("450")
        self.root.update()
        table.event_generate("<space>")
        self.button(win, "查看或编辑草稿").invoke()
        editor = self.window("编辑草稿")
        name = next(w for w in children(editor) if isinstance(w, ttk.Entry))
        name.delete(0, "end")
        name.insert(0, "已编辑 450")
        self.button(editor, "保存草稿").invoke()
        self.root.update()
        for label in ("预览变更","保留草稿","导入所选"):
            control = self.button(win,label)
            self.assertGreaterEqual(control.winfo_width(),control.winfo_reqwidth())
            self.assertLessEqual(control.winfo_rootx()+control.winfo_width(),win.winfo_rootx()+win.winfo_width())
        self.button(win, "预览变更").invoke()
        preview = self.window("提交变更预览")
        contents = next(w.get("1.0","end") for w in children(preview) if isinstance(w, tk.Text))
        self.assertIn("验收套装（提交后 1 个成员）", contents)
        self.assertIn("已编辑 450", contents)
        self.assertNotIn("草稿 451", contents)
        self.button(preview, "返回审核").invoke()
        self.root.update()
        view_before = table.yview()
        with patch("desktop_core.save_catalog", side_effect=PermissionError("模拟磁盘拒绝写入")):
            self.button(win, "导入所选").invoke()
            self.wait(lambda: any("模拟磁盘拒绝写入" in w.cget("text") for w in children(win)
                                  if isinstance(w, ttk.Label)))
        self.assertEqual(table.focus(), "450")
        self.assertEqual(table.yview()[0], view_before[0])
        self.assertEqual(table.item("450","values")[0], "☑")
        self.assertEqual(filter_box.get(), "新增")
        self.assertFalse(self.app.catalog.exists())
        self.assertFalse(self.app.history_path.exists())
        self.button(win, "导入所选").invoke()
        self.wait(lambda: not win.winfo_exists())
        actual = core.load_catalog(self.app.catalog)["records"]
        self.assertEqual({row["name"] for row in actual}, {"已编辑 450", "验收套装"})
        self.assertEqual(len(self.app.history), 1)

    def test_saved_draft_reopens_and_concurrent_directory_change_requires_review(self):
        drafts = [(0, core.validated({"id": name, "type":"skill", "name": name})) for name in ("alpha","beta")]
        self.app.review_import("可继续批次", drafts)
        win = self.window("待确认导入")
        self.button(win, "保留草稿").invoke()
        self.assertFalse(win.winfo_exists())
        self.assertTrue(self.app.import_draft_path.is_file())
        self.assertFalse(self.app.catalog.exists())
        self.assertFalse(self.app.history_path.exists())
        self.app.resume_import_review()
        win = self.window("待确认导入")
        existing = core.validated({"id":"other","type":"skill","name":"alpha","summary_zh":"另一窗口登记"})
        core.save_catalog(core.load_catalog(self.app.catalog), [existing], self.app.catalog)
        self.button(win, "导入所选").invoke()
        self.root.update()
        self.assertTrue(win.winfo_exists())
        self.assertTrue(any("已重新计算本批变更" in w.cget("text") for w in children(win) if isinstance(w, ttk.Label)))
        self.assertEqual(self.table(win).item("0","values")[1], "已存在")
        self.assertEqual(self.table(win).item("1","values")[0], "☑")
        self.button(win, "导入所选").invoke()
        self.wait(lambda: not win.winfo_exists())
        self.assertFalse(self.app.import_draft_path.exists())
        rows = core.load_catalog(self.app.catalog)["records"]
        self.assertEqual({row["id"] for row in rows}, {"other", "beta"})
        self.assertEqual(rows[0]["summary_zh"], "另一窗口登记")
