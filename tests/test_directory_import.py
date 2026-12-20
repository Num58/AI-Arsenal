import json
import gc
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
import time
import tkinter as tk
from tkinter import ttk
from threading import Event

import desktop_core as core
from desktop_search import SearchIndex
from desktop_ui import App


def children(parent):
    for child in parent.winfo_children():
        yield child
        yield from children(child)


class DirectoryImportTests(unittest.TestCase):
    def extract(self,sources,rows):
        with patch("desktop_core._request", return_value=json.dumps({"entries":rows})):
            return core.extract_entries({}, "fixture", sources, core.prepare_sources(sources))[0]

    def test_open_file_waits_for_explicit_analysis_and_allows_cancel(self):
        entered,release=Event(),Event()
        with TemporaryDirectory() as tmp:
            path=Path(tmp,"qa.prompt")
            prompt="You are a testing expert."
            path.write_text(prompt,encoding="utf-8")
            root=tk.Tk()
            root.tk.call("tk","scaling",2.67)
            try:
                app=App(root,Path(tmp,"data"),[])
                app.save_settings({"ai":{"base":"http://localhost:9999","model":"mock"}})
                def button(label):
                    return next(w for w in children(root) if isinstance(w,ttk.Button) and w.cget("text")==label)
                result=json.dumps({"entries":[{"type":"role","source":0,"name":"测试专家","content":prompt}]})
                def slow_response(*args,**kwargs):
                    entered.set()
                    if not release.wait(4):
                        raise TimeoutError("Test did not release the AI response")
                    return result
                with patch("desktop_ui.filedialog.askopenfilenames",return_value=(str(path),)), patch("desktop_core._request",side_effect=slow_response) as request:
                    for proceed in (False,True):
                        app.ai_button.invoke()
                        button("Agent 角色").invoke()
                        button("选择资料文件…").invoke()
                        root.update()
                        start=button("开始 AI 分析")
                        self.assertTrue(start.winfo_viewable())
                        self.assertGreaterEqual(start.winfo_width(),start.winfo_reqwidth())
                        request.assert_not_called()
                        self.assertFalse(app.catalog.exists())
                        if not proceed:
                            button("取消").invoke()
                            request.assert_not_called()
                            continue
                        start.invoke()
                        self.assertTrue(entered.wait(1))
                        root.update()
                        window=start.winfo_toplevel()
                        progress=next(w for w in children(window) if isinstance(w,ttk.Progressbar))
                        self.assertTrue(progress.winfo_viewable())
                        self.assertEqual(str(progress.cget("mode")),"indeterminate")
                        self.assertTrue(button("取消本次导入").winfo_viewable())
                        release.set()
                        deadline=time.monotonic()+4
                        while app.running and time.monotonic()<deadline:
                            root.update()
                            time.sleep(.02)
                        request.assert_called_once()
                        self.assertFalse(app.running)
                        self.assertTrue(button("导入所选").winfo_exists())
                        self.assertFalse(app.catalog.exists())
            finally:
                release.set()
                root.destroy()

    def test_project_directory_draft_can_be_filled_by_rescan(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp)
            (root/"README.md").write_text("仓库 https://github.com/team/product",encoding="utf-8")
            (root/".env").write_text("API_KEY=very-secret",encoding="utf-8")
            (root/"compose.yaml").write_text("services:\n  app:\n    ports:\n      - 8080:80\n    environment:\n      - PRIVATE_PAYLOAD=never-read",encoding="utf-8")
            sources=core.folder_sources(root,"project")
            self.assertNotIn("never-read",sources[0].text)
            self.assertNotIn("very-secret",sources[0].text)
            guessed={"type":"project","name":"个人资料库","summary":"浏览个人文档","url":"https://github.com/team/product","source":0}
            records=self.extract(sources,[guessed])
            self.assertEqual((records[0]["source"],records[0]["url"]),(str(root.resolve()),""))
            self.assertEqual(records[0]["summary"],"浏览个人文档")
            (root/"README.md").write_text("部署入口：https://index.internal/\n",encoding="utf-8")
            scanned=self.extract(core.folder_sources(root,"project"),[{**guessed,"url":"https://index.internal/"}])
            merged,added,_=core.merge_entries(records,scanned,fill_blanks=True)
            self.assertFalse(added)
            self.assertEqual(merged[0]["url"],"https://index.internal/")
            self.assertEqual(merged[0]["id"],records[0]["id"])
            self.assertEqual(self.extract(core.folder_sources(root,"project"),[])[0]["source"],str(root.resolve()))

    def test_role_dir_import_preserves_original_prompt(self):
        with TemporaryDirectory() as tmp:
            folder=Path(tmp)
            text="You are a testing expert.\nWrite edge cases."
            (folder/"qa.prompt").write_text(text,encoding="utf-8")
            (folder/"bad.prompt").write_bytes(b"\xff")
            (folder/"README.md").write_text("Not a role",encoding="utf-8")
            src=core.folder_sources(folder,"role")
            self.assertEqual(len(src),1)
            roles=self.extract(src,[{"type":"role","name":"测试专家","summary":"补充边界用例","content":text,"source":0}])
            self.assertEqual(roles[0]["content"],text)

    def test_project_archive_wrapper_and_long_readme_keep_documented_default(self):
        with TemporaryDirectory() as tmp:
            folder=Path(tmp,"example-main")
            folder.mkdir()
            (folder/"pyproject.toml").write_text('[project]\nname="example"\ndescription="A study workspace."\n',encoding="utf-8")
            address="http://127.0.0.1:3782"
            (folder/"README.md").write_text(
                "# Example\n"+"> **[Release]** Update history for the development team.\n"*180+
                "Example is a learning workspace for reading and tutoring.\n\n"
                f"Open [{address}]({address}) to use the Web app.\n",encoding="utf-8")
            sources=core.folder_sources(tmp,"project")
            self.assertEqual(sources[0].root,folder.resolve())
            self.assertIn("reading and tutoring",sources[0].text)
            with patch("desktop_core._request",side_effect=[json.dumps({"entries":[]}),
                        json.dumps({"summary_zh":"阅读资料和辅导学习","category":["教育学习","智能辅导"]})]) as request:
                rows,_=core.extract_entries({},"",sources,core.prepare_sources(sources))
            self.assertEqual(request.call_count,2)
            row,=rows
            self.assertEqual((row["summary_zh"],row["category"],row["url"]),
                             ("阅读资料和辅导学习",["教育学习","智能辅导"],address))

    def test_nested_project_keeps_default_host_and_separate_unverified_launch_options(self):
        with TemporaryDirectory() as tmp:
            outer=Path(tmp).resolve()
            root=outer/"download"/"demo-main"
            root.mkdir(parents=True)
            (outer/"download.zip").touch()
            (root/"go.mod").write_text("module example",encoding="utf-8")
            (root/"README.md").write_text(
                "# Demo\n```sh\ndocker compose up -d # start service\n```\n"
                "Then open **http://localhost**.\n| Web UI | `http://localhost` |\n"
                "| Backend API | `http://localhost:8080` |\n"
                "```sh\ndocker compose --profile example up -d\n```\n"
                "```sh\nmake dev-start # start dependencies\nmake dev-app\nmake dev-frontend\n```\n",encoding="utf-8")
            source,=core.folder_sources(outer,"project")
            self.assertEqual(source.root,root)
            row,=self.extract([source],[])
            self.assertEqual(row["url"],"http://localhost")
            self.assertEqual([o["command"] for o in row["launch_options"]],
                             ["docker compose up -d","docker compose --profile example up -d",
                              "make dev-start\nmake dev-app\nmake dev-frontend"])
            self.assertTrue(all(o["status"]=="untested" for o in row["launch_options"]))
            old=core.validated({"type":"project","name":"我的项目","source":str(outer)})
            rows,added,_=core.merge_entries([old],[row],fill_blanks="project")
            self.assertFalse(added)
            self.assertEqual(rows[0]["id"],old["id"])
            self.assertEqual(rows[0]["launch_options"],row["launch_options"])

    def test_codex_toml_roles_batch_and_preserve_instructions(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp)
            content="'''"+"\nFirst line\nSecond line\n  \n"+"'''"
            for i in range(24):
                name={0:"readme-generator",1:"license-engineer"}.get(i,f"role-{i}")
                (root/f"{name}.toml").write_text(f'name="{name}"\ndescription="Planning tasks"\ndeveloper_instructions={content}',encoding="utf-8")
            (root/"CONTRIBUTING.md").write_text("Documentation",encoding="utf-8")
            sources=core.folder_sources(root,"role")
            self.assertEqual(len(sources),24)
            def answer(_config,_key,messages):
                items=json.loads(messages[-1]["content"])
                self.assertTrue(all(r["structured_role"] and r["text"]=="Planning tasks" for r in items))
                return json.dumps({"entries":[{"type":"role","source":r["source"],"summary_zh":"安排工作","category":["规划"]}
                                              for r in items]})
            with patch("desktop_core._request",side_effect=answer) as request:
                rows,_=core.extract_entries({},"",sources,core.prepare_sources(sources))
            self.assertEqual(request.call_count,2)
            self.assertEqual(len(rows),24)
            self.assertTrue(all(r["content"]=="First line\nSecond line\n  \n" and r["summary_zh"]=="安排工作" for r in rows))

    def test_localized_summary_and_reason_keep_originals(self):
        item=core.validated({"id":"qa","type":"skill","name":"pr-review","summary":"Review code","summary_zh":"检查这次改动"})
        task=core.validated({"id":"task","type":"task","name":"审查 PR","refs":[{"id":"qa","note":"Check only the diff","note_zh":"只审查本次差异"}]})
        verified=core.verify_state({"version":1,"revision":0,"records":[item,task]})["records"]
        self.assertEqual(SearchIndex(verified).search("审查 PR")[0].reason,"只审查本次差异")
        self.assertEqual(verified[0]["summary"],"Review code")
        self.assertEqual(verified[1]["refs"][0]["note"],"Check only the diff")
        self.assertEqual(core.localized_text("Review code"),"用途待补中文")

    def test_choose_project_folder_and_import_in_desktop(self):
        gc.collect()
        with TemporaryDirectory() as tmp:
            path=Path(tmp,"project").resolve()
            path.mkdir()
            (path/"guide"/"setup").mkdir(parents=True)
            (path/"guide"/"setup"/"deployment.md").write_text(
                "文档管理服务\n启动：\n```sh\ndocker compose up -d\n```\n浏览器访问：https://docs.internal/\n",encoding="utf-8")
            root=tk.Tk()
            root.withdraw()
            try:
                app=App(root,Path(tmp,"app"),[])
                app.save_settings({"ai":{"base":"http://localhost:9999","model":"mock","key":core.seal_key("fixture-key")}})
                def wait(until):
                    stop=time.monotonic()+3
                    while not until() and time.monotonic()<stop:
                        root.update()
                        time.sleep(.02)
                    self.assertTrue(until())
                app.folder_button.invoke()
                def find(label):
                    return next((x for x in children(root) if isinstance(x,ttk.Button) and x.cget("text")==label),None)
                project={"type":"project","name":"文档管理","description":"团队的内部文档服务","summary_zh":"管理内部文档",
                         "category":["办公","文档"],"url":"https://docs.internal/","startup":"docker compose up -d","source":0}
                result=json.dumps({"entries":[project]})
                with patch("desktop_ui.filedialog.askdirectory",return_value=str(path)), patch("desktop_core._request",return_value=result) as request:
                    find("自部署项目").invoke()
                    wait(lambda:find("开始 AI 分析") is not None)
                    request.assert_not_called()
                    find("开始 AI 分析").invoke()
                    wait(lambda:find("导入所选") is not None)
                    request.assert_called_once()
                    self.assertIn("文档管理服务",request.call_args.args[2][-1]["content"])
                self.assertFalse(app.catalog.exists())
                review=next(x for x in children(root) if isinstance(x,tk.Toplevel) and x.title()=="待确认导入")
                preview=next(x for x in children(review) if isinstance(x,tk.Text)).get("1.0","end")
                for value in (project["description"],project["summary_zh"],project["startup"],project["url"]):
                    self.assertIn(value,preview)
                find("导入所选").invoke()
                wait(lambda:not app.running)
                record=app.state["records"][0]
                self.assertEqual((record["name"],record["source"],record["url"],record["startup"]),
                                 ("文档管理",str(path),project["url"],project["startup"]))
                before={**record,"startup":"","category":["手工分类"]}
                self.assertTrue(app.try_save([before],"测试"))
                app.focus_record(before["id"])
                with patch("desktop_core._request",return_value=json.dumps({"entries":[{**project,"name":"不可覆盖","description":"不可覆盖"}]})):
                    app.project_ai.invoke()
                    wait(lambda:find("开始 AI 分析") is not None)
                    find("开始 AI 分析").invoke()
                    wait(lambda:find("导入所选") is not None)
                    find("导入所选").invoke()
                    wait(lambda:not app.running)
                self.assertEqual(app.state["records"],[{**before,"startup":project["startup"]}])
            finally:
                root.destroy()

    def test_folder_import_cancel_while_discovery_is_blocked(self):
        entered, release, finished=Event(), Event(), Event()
        def slow(*args, **kwargs):
            entered.set()
            release.wait(4)
            finished.set()
            return []
        with TemporaryDirectory() as tmp:
            root=tk.Tk()
            root.withdraw()
            try:
                app=App(root,tmp,[])
                def button(label):
                    return next(w for w in children(root) if isinstance(w,ttk.Button) and w.cget("text")==label)
                with patch("desktop_ui.filedialog.askdirectory",return_value=tmp), patch("desktop_core.scan_skills",side_effect=slow):
                    app.folder_button.invoke()
                    button("安装套装").invoke()
                    self.assertTrue(entered.wait(2))
                    self.assertTrue(app.folder_button.instate(["disabled"]))
                    root.update()
                    button("取消").invoke()
                    self.assertFalse(app.running)
                    self.assertFalse(finished.is_set())
                    app.folder_button.invoke()
                    self.assertTrue(any(w.winfo_exists() for w in children(root) if isinstance(w,tk.Toplevel) and w.title()=="导入目录"))
                    release.set()
                    self.assertTrue(finished.wait(2))
                    self.assertFalse(app.catalog.exists())
            finally:
                release.set()
                root.destroy()

    def test_skill_folder_recommends_categories_and_applies_user_choice(self):
        with TemporaryDirectory() as tmp:
            folder=Path(tmp,"skills")
            for name in ("review","notes"):
                path=folder/name
                path.mkdir(parents=True)
                (path/"SKILL.md").write_text(f"---\nname: {name}\ndescription: Help with {name}\n---\n",encoding="utf-8")
            root=tk.Tk()
            root.withdraw()
            try:
                data=Path(tmp,"app")
                catalog=data/"catalog.json"
                existing=core.validated({"type":"skill","name":"existing","category":["团队工具"]})
                original=core.save_catalog(core.load_catalog(catalog),[existing],catalog)
                app=App(root,data,[])
                app.save_settings({"ai":{"base":"http://localhost:9999","model":"mock"}})
                def button(label):
                    return next(w for w in children(root) if isinstance(w,ttk.Button) and w.cget("text")==label)
                def review():
                    return next((w for w in root.winfo_children() if isinstance(w,tk.Toplevel) and w.title()=="待确认导入"),None)
                def answer(_config,_key,messages):
                    self.assertIn("团队工具",messages[0]["content"])
                    items=json.loads(messages[-1]["content"])
                    return json.dumps({"entries":[{"id":item["id"],"summary_zh":"辅助工作",
                        "category":["代码审查" if item["name"]=="review" else "笔记整理"]} for item in items]})
                with patch("desktop_ui.filedialog.askdirectory",return_value=str(folder)), patch("desktop_core._request",side_effect=answer) as request:
                    app.folder_button.invoke()
                    button("安装套装").invoke()
                    until=time.monotonic()+4
                    while not any(isinstance(w,ttk.Button) and w.cget("text")=="开始 AI 分析" for w in children(root)) and time.monotonic()<until:
                        root.update()
                        time.sleep(.02)
                    request.assert_not_called()
                    button("开始 AI 分析").invoke()
                    until=time.monotonic()+4
                    while not review() and time.monotonic()<until:
                        root.update()
                        time.sleep(.02)
                win=review()
                self.assertIsNotNone(win)
                table=next(w for w in children(win) if isinstance(w,ttk.Treeview))
                choices=next(w for w in children(win) if isinstance(w,ttk.Combobox) and
                             w.cget("values")[0]=="各自的建议分类")
                ids={table.set(key,"name"):key for key in table.get_children()}
                self.assertEqual(table.set(ids["review"],"category"),"代码审查")
                self.assertEqual(table.set(ids["notes"],"category"),"笔记整理")
                table.selection_set(ids["review"])
                table.focus(ids["review"])
                root.update()
                choices.set("团队工具")
                button("应用到高亮项").invoke()
                self.assertEqual(table.set(ids["review"],"category"),"团队工具")
                choices.current(0)
                button("应用到勾选项").invoke()
                self.assertEqual(table.set(ids["review"],"category"),"代码审查")
                choices.set("团队工具")
                button("应用到高亮项").invoke()
                self.assertEqual(core.load_catalog(catalog),original)
                self.assertFalse(app.history_path.exists())
                button("导入所选").invoke()
                until=time.monotonic()+4
                while app.running and time.monotonic()<until:
                    root.update()
                    time.sleep(.02)
                self.assertFalse(app.running)
                skills={r["name"]:r["category"] for r in core.load_catalog(catalog)["records"] if r["type"]=="skill"}
                self.assertEqual(skills,{"existing":["团队工具"],"review":["团队工具"],"notes":["笔记整理"]})
            finally:
                root.destroy()
