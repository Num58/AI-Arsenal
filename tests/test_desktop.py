from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import tempfile
import threading
import time
import tkinter as tk
import unittest
from unittest.mock import patch

import desktop_core as core
from desktop_ui import App


class FakeAI:
    def __init__(self):
        self.last = None
        fake = self
        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass
            def do_POST(self):
                payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                fake.last = self.path, self.headers.get("Authorization"), payload
                if fake.last[1] == "Bearer denied-key":
                    self.send_response(401)
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                if payload["messages"][-1]["content"] == "Reply only: OK":
                    answer = "OK"
                else:
                    entries = [
                        {"source": 0, "type": "skill", "name": "扫描工具", "summary": "辅助整理库存"},
                        {"source": 0, "type": "project", "name": "文档站", "url": "https://docs.example.org/"},
                        {"source": 0, "type": "role", "name": "测试专家", "content": "你是测试专家。\n列出边界情况。"},
                        {"source": 0, "type": "project", "name": "编造项目", "url": "https://fake.example.org/"},
                        {"source": 0, "type": "role", "name": "改写角色", "content": "你是一名测试专家。"},
                    ]
                    answer = json.dumps({"entries": entries}, ensure_ascii=False)
                body = json.dumps({"choices": [{"message": {"content": answer}}]}).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.config = {"base": f"http://127.0.0.1:{self.server.server_port}/v1", "model": "mock-model"}
        self.worker = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.worker.start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()
        self.worker.join()


EXAMPLE = '扫描工具\n文档站 https://docs.example.org/\n你是测试专家。\n列出边界情况。\napi_key: not-a-real-key\n{"token":"hidden-value"}'


def skill_fixture(base):
    selected = Path(base, "example", "inventory")
    selected.mkdir(parents=True)
    Path(selected,"SKILL.md").write_text("---\nname: inventory\ndescription: >-\n  list entries\n  and locations\n---\nbody",encoding="utf-8")
    return selected.parent


class DesktopTests(unittest.TestCase):
    def test_local_root_scan_bundle_dedup_and_existing_data(self):
        with tempfile.TemporaryDirectory() as folder:
            root = skill_fixture(folder)
            found, skipped, limited = core.scan_skills([(root,"One"), (root,"Two")])
            self.assertEqual((len(found),skipped,limited),(1,0,False))
            self.assertEqual(found[0]["summary"],"list entries and locations")
            path = Path(folder,"catalog.json")
            first = core.load_catalog(path)
            records, added, present = core.merge_entries(first["records"],found,"套装","One")
            self.assertEqual((len(added),present),(2,0))
            state = core.save_catalog(first,records,path)
            self.assertEqual(state,core.load_catalog(path))
            self.assertRaisesRegex(ValueError,"更新",core.save_catalog,first,records,path)
            self.assertEqual(core.merge_entries(records,found,"套装","One"),(records,[],1))

    def test_ai_http_authorization_redaction_and_evidence(self):
        fake=FakeAI()
        try:
            source=[core.Source("test.txt",EXAMPLE)]
            core.test_connection(fake.config,"test-key")
            entries,skipped=core.extract_entries(fake.config,"test-key",source,core.prepare_sources(source))
            self.assertEqual([r["type"] for r in entries],["skill","project","role"])
            self.assertEqual(skipped,2)
            path, token, payload = fake.last
            self.assertEqual((path,token,payload["model"]),("/v1/chat/completions","Bearer test-key","mock-model"))
            self.assertNotIn("not-a-real-key",str(payload["messages"]))
            self.assertNotIn("hidden-value",str(payload["messages"]))
            self.assertRaises(ValueError,core.endpoint,"http://nonlocal.example/v1")
            self.assertEqual(core.unseal_key(core.seal_key("key-for-test")),"key-for-test")
        finally:
            fake.close()

    def test_desktop_scan_and_ai_require_commit(self):
        fake=FakeAI()
        root=tk.Tk()
        root.withdraw()
        def pump(test):
            end=time.monotonic()+5
            while not test() and time.monotonic()<end:
                root.update()
                time.sleep(.03)
            self.assertTrue(test())
        def walk(widget):
            for child in widget.winfo_children():
                yield child
                yield from walk(child)
        try:
            with tempfile.TemporaryDirectory() as folder:
                legacy=Path(folder,"catalog.json")
                core.save_catalog(core.load_catalog(legacy),[core.validated({"type":"role","name":"原有角色","content":"保留我"})],legacy)
                app=App(root,folder,[(skill_fixture(folder),"Codex")])
                app.scan_button.invoke()
                pump(lambda:not app.running)
                def review():
                    return next(w for w in root.winfo_children() if isinstance(w,tk.Toplevel) and w.title()=="待确认导入")
                def press(win,title):
                    next(w for w in walk(win) if isinstance(w,tk.ttk.Button) and w.cget("text")==title).invoke()
                self.assertEqual(len(core.load_catalog(app.catalog)["records"]),1)
                self.assertFalse(app.history_path.exists())
                press(review(),"导入所选")
                pump(lambda:not app.running)
                self.assertEqual(len(core.load_catalog(app.catalog)["records"]),2)
                self.assertTrue(app.save_settings({"ai": {**fake.config,"key":core.seal_key("test-key")}}))
                app.ai_dialog()
                popup=next(w for w in root.winfo_children() if isinstance(w,tk.Toplevel))
                next(w for w in walk(popup) if isinstance(w,tk.Text)).insert("1.0",EXAMPLE)
                with patch("desktop_ui.messagebox.showerror",side_effect=AssertionError):
                    press(popup,"开始 AI 分析")
                    pump(lambda:not app.running)
                self.assertFalse(popup.winfo_exists())
                self.assertEqual(len(core.load_catalog(app.catalog)["records"]),2)
                self.assertEqual(len(app.history),1)
                press(review(),"导入所选")
                pump(lambda:not app.running)
                saved=core.load_catalog(app.catalog)["records"]
                self.assertEqual({r["name"] for r in saved},{"原有角色","inventory","测试专家","文档站","扫描工具"})
                self.assertNotIn("test-key",app.settings_path.read_text(encoding="utf-8"))
                app.query.set("测试专家")
                pump(lambda:app.heading.cget("text")=="搜索结果" and app.result_count.cget("text")=="1 项")
        finally:
            root.destroy()
            fake.close()


if __name__ == "__main__":
    unittest.main()
