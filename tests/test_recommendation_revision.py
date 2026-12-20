import json
from pathlib import Path
from tempfile import TemporaryDirectory
import time
import tkinter as tk
from tkinter import ttk
import unittest
from unittest.mock import patch

import desktop_core as core
import desktop_recommend as engine
from desktop_ui import App


def children(widget):
    for child in widget.winfo_children():
        yield child
        yield from children(child)


class RecommendationRevisionTests(unittest.TestCase):
    def test_step_replacement_preserves_shared_tools_and_discounts_old_coverage(self):
        old = engine.tool_choice({"id":"old","name":"旧工具","type":"skill","summary":"旧说明"},"旧理由",[1,2])
        alternate = engine.tool_choice({"id":"new","name":"新工具","type":"skill","summary":"新说明"},"由用户选择",user=True)
        plan = {
            "choices":[old], "alternatives":[{**alternate,"steps":[1]}],
            "steps":[{"number":1,"title":"步骤一","action":"原操作","tool_ids":["old"],"gap":"旧缺口"},
                     {"number":2,"title":"步骤二","action":"保留操作","tool_ids":["old"]}],
        }
        result = engine.apply_step_revision(plan,1,{"action":"新操作"},[alternate])
        self.assertEqual(result["steps"][1],plan["steps"][1])
        self.assertEqual(result["steps"][0]["tool_ids"],["new"])
        self.assertTrue(result["steps"][0]["coverage_pending"])
        self.assertNotIn("gap",result["steps"][0])
        self.assertEqual([(row["id"],row["steps"]) for row in result["choices"]],[("old",[2]),("new",[1])])
        self.assertEqual(result["alternatives"],[])
        self.assertEqual(plan["steps"][0]["tool_ids"],["old"])

    def test_local_dialog_manual_mode_and_single_step_matching(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "catalog.json"
            rows = [core.validated({"id":iid,"name":name,"type":"skill","summary":summary})
                    for iid,name,summary in (("report","审阅器","目录：核对报告原文"),("replacement","草稿助手","目录：生成草稿"))]
            core.save_catalog(core.load_catalog(path),rows,path)
            root = tk.Tk()
            try:
                app = App(root,folder,[])
                app.settings["ai"]={"base":"http://127.0.0.1:8541","model":"fixture"}
                app.recommend_button.invoke()
                panel = app.recommendation
                panel.demand = "整理工作记录"
                panel.finish({"understanding":"整理工作记录","question":"","next_step":"",
                              "choices":[engine.tool_choice(rows[0],"与报告有关",[1,2])],"alternatives":[],
                              "steps":[{"number":1,"title":"草稿助手","action":"起草报告","tool_ids":["report"],"deliverable":""},
                                       {"number":2,"title":"复核","action":"检查事实","tool_ids":["report"],"deliverable":""}]})
                root.update()
                self.assertIn("目录说明：目录：核对报告原文",panel.answer.get("1.0","end"))
                modal = panel.edit_step(1)
                btn = lambda name: next(widget for widget in children(modal)
                                        if isinstance(widget,ttk.Button) and widget.cget("text")==name)
                root.update()
                btn("手动执行").invoke()
                btn("取消").invoke()
                self.assertEqual(panel.result["steps"][0]["tool_ids"],["report"])
                modal = panel.edit_step(1)
                btn("手动执行").invoke()
                btn("应用到方案").invoke()
                self.assertIn("手动执行：你选择不使用目录工具。",panel.answer.get("1.0","end"))
                self.assertEqual(panel.result["steps"][1]["tool_ids"],["report"])
                modal = panel.edit_step(1)
                completion = json.dumps({"choices":[{"id":"replacement","reason":"负责起草","steps":[1]}]})
                with patch("desktop_recommend._ask",return_value=json.loads(completion)) as ask:
                    btn("重匹配此步").invoke()
                    end = time.monotonic()+3
                    while app.running and time.monotonic()<end:
                        root.update()
                        time.sleep(.015)
                    self.assertFalse(app.running)
                    ask.assert_called_once()
                    self.assertEqual([step["title"] for step in ask.call_args.args[-1]["steps"]],["草稿助手"])
                    self.assertEqual(panel.result["steps"][0]["tool_ids"],[])
                    btn("应用到方案").invoke()
                self.assertEqual(panel.result["steps"][0]["tool_ids"],["replacement"])
                self.assertEqual(panel.result["steps"][1]["tool_ids"],["report"])
                self.assertIn("replacement",panel.handoff_versions)
            finally:
                root.destroy()
