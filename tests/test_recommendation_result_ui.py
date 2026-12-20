from pathlib import Path
from tempfile import TemporaryDirectory
import tkinter as tk
import unittest
from tkinter import ttk

import desktop_core as core
import desktop_recommend as engine
from desktop_ui import App


class RecommendationResultTests(unittest.TestCase):
    def test_scoped_rematch_excludes_replaced_platform_from_catalog_candidates(self):
        rows = [core.validated({"id":name.lower(),"name":name,"type":"project","url":f"https://{name.lower()}.example"})
                for name in ("ProjectA","ProjectB")]
        step = {"title":"配置 ProjectB", "action":"将项目从 ProjectA 改为 ProjectB。",
                "terms":["ProjectA","ProjectB"]}
        confirmed = {"goal":"整理资料","platforms":["ProjectB"],"constraints":["仅使用本机资料"]}
        plan = engine.prepare({}, "", "请用 ProjectA 整理资料", rows, lambda:False,
                              revised_step=step,confirmed_intent=confirmed)
        self.assertEqual(plan.payload["confirmed_intent"],confirmed)
        self.assertEqual(set(plan.candidates),{"projectb"})
        self.assertEqual(plan.payload["explicit_projects"],[{"id":"projectb","step":1}])

    def test_constraint_change_only_flags_selected_step(self):
        with TemporaryDirectory() as folder:
            root = tk.Tk()
            try:
                app = App(root,folder,[])
                app.recommend_button.invoke()
                panel = app.recommendation
                panel.demand = "整理记录"
                unchanged={"number":2,"title":"复核","action":"核对判断。","deliverable":"","tool_ids":[]}
                panel.finish({"understanding":"整理记录","question":"","next_step":"","choices":[],"alternatives":[],
                              "steps":[{"number":1,"title":"收集","action":"找原始资料。","deliverable":"","tool_ids":[]},
                                       unchanged]})
                win = panel.edit_intent()
                body = win.winfo_children()[0]
                goal,platforms = [w for w in body.winfo_children() if isinstance(w,ttk.Entry)]
                goal.insert(0,"形成线索清单")
                platforms.insert(0,"ProjectA")
                text = next(w for w in body.winfo_children() if isinstance(w,tk.Text))
                text.insert("1.0","只使用本地资料")
                scope = next(w for w in body.winfo_children() if isinstance(w,ttk.Treeview))
                scope.selection_set("1")
                next(w for frame in body.winfo_children() for w in frame.winfo_children()
                     if isinstance(w,ttk.Button) and w.cget("text")=="应用修订").invoke()
                self.assertEqual(panel.result["goal"],"形成线索清单")
                self.assertEqual(panel.result["platforms"],["ProjectA"])
                self.assertEqual(panel.result["constraints"],["只使用本地资料"])
                self.assertTrue(panel.result["steps"][0]["constraint_pending"])
                self.assertEqual(panel.result["steps"][1],unchanged)
                panel.copy()
                self.assertIn("请先确认",panel.feedback.get())
            finally:
                root.destroy()

    def test_handoff_adopts_reviewed_version_and_opens_unsaved_workflow(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "catalog.json"
            row = core.validated({"id":"role","type":"role","name":"复核员","content":"原版。"})
            saved = core.save_catalog(core.load_catalog(path),[row],path)
            root = tk.Tk()
            try:
                app = App(root,folder,[])
                app.recommend_button.invoke()
                panel = app.recommendation
                panel.demand = "核对工作记录"
                panel.finish({"understanding":"核对工作记录","question":"","next_step":"",
                              "choices":[{**row,"reason":"核对草稿"}],"alternatives":[],
                              "steps":[{"number":1,"title":"核对","action":"比较原文。","deliverable":"草稿",
                                        "inputs":["工作记录"],"tool_ids":["role"]}]})
                revised = {**row,"content":"新版。","summary_zh":"核对工作记录"}
                core.save_catalog(saved,[revised],path)
                current = core.load_catalog(path)

                def all_widgets(parent):
                    for child in parent.winfo_children():
                        yield child
                        yield from all_widgets(child)

                win = panel.handoff()
                root.update()
                table = next(w for w in all_widgets(win) if isinstance(w,ttk.Treeview))
                buttons = {w.cget("text"):w for w in all_widgets(win) if isinstance(w,ttk.Button)}
                self.assertIn("版本变化",table.item("role","values"))
                self.assertIn("核对工作记录",next(w for w in all_widgets(win) if isinstance(w,tk.Text)).get("1.0","end"))
                buttons["采用当前版本"].invoke()
                self.assertIn("可交接",table.item("role","values"))
                buttons["另存为工作流程…"].invoke()
                root.update()
                editor = next(w for w in root.winfo_children() if isinstance(w,tk.Toplevel))
                self.assertIn("工作流程",editor.title())
                self.assertTrue(any("核对" in str(w.get(0,"end")) for w in all_widgets(editor) if isinstance(w,tk.Listbox)))
                self.assertEqual(core.load_catalog(path),current)
            finally:
                root.destroy()

    def test_step_links_and_alternative_disclosure_keep_context(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "catalog.json"
            rows = [
                core.validated({"id": iid, "name": "报告工具", "type": "skill", "summary": iid})
                for iid in ("selected", "second", "spare")
            ]
            core.save_catalog(core.load_catalog(path), rows, path)
            root = tk.Tk()
            try:
                app = App(root, folder, [])
                root.geometry("850x530")
                app.recommend_button.invoke()
                panel = app.recommendation
                selected, second, spare = [
                    {**row, "reason": reason} for row, reason in
                    zip(rows, ("提取决定和证据。", "检查遗漏。", "适用于短记录。"))
                ]
                panel.finish({
                    "understanding": "整理工作记录。",
                    "question": "",
                    "steps": [
                        {"number": 1, "title": "提取决定", "action": "阅读记录。" * 120,
                         "deliverable": "决定清单", "tool_ids": ["selected", "second"]},
                        {"number": 2, "title": "验收", "action": "查看清单。" * 150,
                         "tool_ids": ["selected"]},
                        {"number": 3, "title": "复查", "action": "人工抽查。", "tool_ids": []},
                    ],
                    "choices": [selected, second],
                    "alternatives": [spare],
                    "next_step": "先读昨天的记录。",
                })
                root.update()
                reader = panel.answer
                copy = reader.get("1.0", "end")
                self.assertEqual(copy.count("提取决定和证据。"), 1)
                self.assertIn("目录暂无匹配工具", copy)
                self.assertNotIn("备选方案", copy)
                self.assertEqual(len(set(panel.item_picker.cget("values"))), 2)
                panel.item_picker.current(1)
                reader.yview("1.0")
                panel.alternatives.invoke()
                root.update()
                self.assertEqual(panel.item_picker.current(), 1)
                copy = reader.get("1.0", "end")
                self.assertLess(copy.index("建议下一步"), copy.index("备选方案"))
                self.assertGreater(reader.yview()[0], 0)
                panel.alternatives.invoke()
                root.update()
                self.assertEqual(panel.item_picker.current(), 1)
                self.assertNotIn("备选方案", reader.get("1.0", "end"))

                tool = reader.tag_ranges("tool:selected")[0]
                reader.yview(tool)
                root.update()
                x, y, width, height = reader.bbox(tool)
                reader.event_generate("<Motion>", x=x + width // 2, y=y + height // 2)
                reader.event_generate("<ButtonPress-1>", x=x + width // 2, y=y + height // 2)
                reader.event_generate("<ButtonRelease-1>", x=x + width // 2, y=y + height // 2)
                root.update()
                self.assertEqual(app.page, "catalog")
                self.assertEqual(app.selected, "selected")
            finally:
                root.destroy()
