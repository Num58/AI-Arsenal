import json
from pathlib import Path
from tempfile import TemporaryDirectory
import time
import tkinter as tk
from tkinter import ttk
import unittest
from unittest.mock import patch

import desktop_core as core
from desktop_ui import App


def children(widget):
    for child in widget.winfo_children():
        yield child
        yield from children(child)


class BundleOrganizationTests(unittest.TestCase):
    def test_enrichment_only_fills_missing_fields(self):
        record=core.validated({"type":"skill","name":"Review","summary":"Review changes","category":["我的分类"],
                               "source":r"C:\private\SKILL.md","content":"Do not send this"})
        reply={"entries":[{"id":0,"summary_zh":"检查本次代码改动","category":["开发与测试","代码审查"]},
                           {"id":False,"summary_zh":"忽略"},{"id":99,"summary_zh":"忽略"}]}
        with patch("desktop_core._request",return_value=json.dumps(reply)) as request:
            result=core.organize_skill_batch({},"",[record])
        payload=json.loads(request.call_args.args[2][-1]["content"])
        self.assertEqual(payload,[{"id":0,"name":"Review","description":"Review changes"}])
        rows,report=core.apply_skill_organization([record],result)
        self.assertEqual(rows[0]["category"],["我的分类"])
        self.assertEqual(rows[0]["summary_zh"],"检查本次代码改动")
        self.assertEqual(rows[0]["summary"],"Review changes")
        self.assertIn("中文用途",report[0]["reason"])

    def test_skill_analysis_failure_and_review_before_commit(self):
        root=tk.Tk()
        root.withdraw()
        self.addCleanup(root.destroy)
        with TemporaryDirectory() as tmp:
            folder=Path(tmp,"bundle")
            folder.mkdir()
            records=[core.validated({"type":"skill","name":f"tool-{i}","summary":"Read files"}) for i in range(21)]
            app=App(root,Path(tmp,"app"),[])
            app.settings={"ai":{"base":"http://localhost:9999/v1","model":"mock"}}
            calls=[]
            def ask(_config,_key,messages):
                payload=json.loads(messages[-1]["content"]);calls.append(payload)
                if len(calls)==2:
                    raise ValueError("连接超时")
                return json.dumps({"entries":[{"id":r["id"],"summary_zh":"读取文件","category":["文档与办公"]} for r in payload]})
            def button(win,title):
                return next(w for w in children(win) if isinstance(w,ttk.Button) and w.cget("text")==title)
            def wait(stop):
                deadline=time.monotonic()+4
                while not stop() and time.monotonic()<deadline:
                    root.update()
                    time.sleep(.02)
                self.assertTrue(stop())
            app.finish_scan(([(records,str(folder),"bundle")],[]),"导入 Skill 文件夹",True)
            review=next(w for w in root.winfo_children() if isinstance(w,tk.Toplevel))
            self.assertEqual(review.title(),"分析 Skill")
            with patch("desktop_core._request",side_effect=ask):
                button(review,"开始 AI 分析").invoke()
                wait(lambda:not app.running and len(calls)==2)
                self.assertFalse(app.catalog.exists())
                self.assertFalse(app.history_path.exists())
                button(review,"重试分析").invoke()
                wait(lambda:not app.running and len(calls)==4)
            self.assertEqual([len(items) for items in calls],[20,1,20,1])
            self.assertFalse(app.catalog.exists())
            review=next(w for w in root.winfo_children() if isinstance(w,tk.Toplevel))
            button(review,"导入所选").invoke()
            wait(lambda:not app.running)
            bundle=core.find_bundle_by_source(app.state["records"],folder)
            self.assertEqual(len(bundle["refs"]),21)
            self.assertEqual(len(app.bundle_members(bundle["id"])[1]),0)
