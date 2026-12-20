from pathlib import Path
import gc
from tempfile import TemporaryDirectory
from threading import Event
import tkinter as tk
from tkinter import ttk
import unittest
from unittest.mock import patch
import time

import desktop_core as core
from desktop_ui import App


def widgets(parent):
    for child in parent.winfo_children():
        yield child
        yield from widgets(child)


class DesktopV2Tests(unittest.TestCase):
    def test_large_review_filter_and_duplicate_comparison_preserve_hidden_selection(self):
        prior=core.validated({"type":"skill","name":"已有工具","summary":"相同原始描述","summary_zh":"目录现有用途"})
        app=self.app_with([prior])
        self.root.deiconify()
        duplicate=core.validated({**prior,"id":"duplicate","summary_zh":"本次建议用途"})
        drafts=[(0,duplicate)]+[(0,core.validated({"type":"skill","name":f"草稿 {i}"})) for i in range(899)]
        app.review_import("900 条测试草稿",drafts)
        self.root.update()
        win=next(w for w in self.root.winfo_children() if isinstance(w,tk.Toplevel))
        win.geometry("670x440")
        self.root.update()
        table=next(w for w in widgets(win) if isinstance(w,ttk.Treeview))
        status=next(w for w in widgets(win) if isinstance(w,ttk.Combobox) and w.get()=="全部状态")
        buttons={w.cget("text"):w for w in widgets(win) if isinstance(w,ttk.Button)}
        def select_state(value):
            status.set(value)
            status.event_generate("<<ComboboxSelected>>")
            self.root.update()
        self.assertEqual(len(table.get_children()),900)
        for name in ("导入所选","查看或编辑草稿"):
            button=buttons[name]
            self.assertGreaterEqual(button.winfo_width(),button.winfo_reqwidth())
            self.assertLessEqual(button.winfo_rootx()+button.winfo_width(),win.winfo_rootx()+win.winfo_width())
        select_state("已存在")
        self.assertEqual(table.get_children(),("0",))
        buttons["查看或编辑草稿"].invoke()
        self.root.update()
        pair=next(w for w in self.root.winfo_children() if isinstance(w,tk.Toplevel) and w.title()=="比较重复项")
        readers=[w.get("1.0","end") for w in widgets(pair) if isinstance(w,tk.Text)]
        self.assertIn("目录现有用途",readers[0])
        self.assertIn("本次建议用途",readers[1])
        next(w for w in widgets(pair) if isinstance(w,ttk.Button)).invoke()
        select_state("新增")
        self.assertEqual(len(table.get_children()),899)
        self.assertEqual(table.item("899","values")[0],"☑")
        select_state("待补全")
        self.assertFalse(table.get_children())
        self.assertTrue(buttons["导入所选"].instate(["!disabled"]))
        buttons["导入所选"].invoke()
        self.wait(lambda: not win.winfo_exists())
        self.assertEqual(len(core.load_catalog(app.catalog)["records"]),900)

    def setUp(self):
        gc.collect()
        self.tmp=TemporaryDirectory()
        self.root=tk.Tk()
        self.root.withdraw()
        self.addCleanup(self.tmp.cleanup)
        self.addCleanup(self.root.destroy)
        self.addCleanup(self.root.tk.call,"tk","scaling",self.root.tk.call("tk","scaling"))

    def app_with(self, rows=()):
        path=Path(self.tmp.name,"catalog.json")
        if rows:
            core.save_catalog(core.load_catalog(path),list(rows),path)
        return App(self.root,self.tmp.name,[])

    def wait(self, condition):
        end=time.monotonic()+3
        while not condition() and time.monotonic()<end:
            self.root.update()
            time.sleep(.02)
        self.assertTrue(condition())

    def test_category_rename_delete_and_review(self):
        first=core.validated({"type":"skill","name":"一","category":["开发","接口"]})
        second=core.validated({"type":"skill","name":"二","category":["测试"]})
        app=self.app_with([first,second])
        with patch("desktop_ui.simpledialog.askstring",return_value="测试"), patch("desktop_ui.messagebox.showerror") as error:
            app.change_category("skill",("开发",),True)
            error.assert_called_once()
        self.assertEqual(app.by_id[first["id"]]["category"],["开发","接口"])
        with patch("desktop_ui.simpledialog.askstring",return_value="工具"):
            app.change_category("skill",("开发",),True)
        self.assertEqual(app.by_id[first["id"]]["category"],["工具","接口"])
        with patch("desktop_ui.messagebox.askyesno",return_value=True):
            app.change_category("skill",("工具",),False)
        row=app.by_id[first["id"]]
        self.assertEqual(row["category"],[])
        suggestion={row["id"]:{"summary_zh":"检查接口","category":["质量"],"type":"role"}}
        previous=app.catalog.read_bytes()
        app.review_classification([row],suggestion)
        win=next(x for x in self.root.winfo_children() if isinstance(x,tk.Toplevel))
        next(x for x in widgets(win) if isinstance(x,ttk.Button) and x.cget("text")=="取消").invoke()
        self.assertEqual(app.catalog.read_bytes(),previous)
        self.root.deiconify()
        app.review_classification([row],suggestion)
        win=next(x for x in self.root.winfo_children() if isinstance(x,tk.Toplevel))
        table=next(x for x in widgets(win) if isinstance(x,ttk.Treeview))
        apply=next(x for x in widgets(win) if isinstance(x,ttk.Button) and x.cget("text")=="应用所选建议")
        self.assertTrue(apply.instate(["disabled"]))
        self.root.update()
        x,y,width,height=table.bbox(row["id"],"#1")
        table.event_generate("<Button-1>",x=x+width//2,y=y+height//2)
        self.assertTrue(apply.instate(["!disabled"]))
        apply.invoke()
        self.assertEqual(app.by_id[row["id"]]["category"],["质量"])
        self.assertEqual(app.by_id[row["id"]]["type"],"skill")

    def test_empty_view_uses_own_bordered_panel(self):
        app=self.app_with()
        self.assertEqual(app.empty_panel.winfo_manager(),"pack")
        self.assertEqual(app.empty_panel.cget("highlightthickness"),1)
        self.assertEqual(app.table_frame.winfo_manager(),"")
        app.try_save([core.validated({"type":"skill","name":"样例"})],"已保存")
        self.assertEqual(app.empty_panel.winfo_manager(),"")
        self.assertEqual(app.table_frame.winfo_manager(),"pack")

    def test_thousand_entries_search_context_and_comparison(self):
        spam=[core.validated({"type":"skill","name":f"日志整理 {i}"}) for i in range(1000)]
        review=core.validated({"type":"skill","name":"PR Review","summary":"审查 Pull Request", "verification":"在样例改动验证"})
        alternative=core.validated({"type":"skill","name":"仓库审计","summary":"跨模块审查"})
        project=core.validated({"type":"project","name":"运维资料库","summary":"排障与部署记录","url":"https://atlas.example.test/docs"})
        task=core.validated({"type":"task","name":"检查本次改动","refs":[{"id":review["id"],"note":"只看本次变更"},{"id":alternative["id"],"note":"跨模块时用"}]})
        app=self.app_with([*spam,review,alternative,project,task])
        app.query.set("检查这次改动")
        app.render()
        self.assertIn(review["id"],app.list.get_children()[:5])
        self.assertEqual(app.list.item(review["id"],"values")[1],"只看本次变更")
        for record in (review,alternative):
            app.focus_record(record["id"])
            app.compare_button.invoke()
        app.compare_open.invoke()
        self.root.update()
        comparison=next(x for x in self.root.winfo_children() if isinstance(x,tk.Toplevel))
        labels=[x.cget("text") for x in widgets(comparison) if isinstance(x,ttk.Label)]
        self.assertIn("未验证",labels)
        self.assertIn("在样例改动验证",labels)
        comparison.destroy()
        app.query.set("atlas.example.test")
        app.render()
        self.assertEqual(app.list.get_children(),(project["id"],))
        self.assertIsNone(app.selected)
        self.assertTrue(app.delete_button.instate(["disabled"]))
        app.focus_record(project["id"])
        app.query.set("不存在的问题")
        app.render()
        self.assertFalse(app.list.get_children())
        self.assertEqual(app.detail_name.cget("text"),"条目详情")
        self.assertTrue(app.edit_button.instate(["disabled"]))
        self.assertTrue(app.delete_button.instate(["disabled"]))

    def test_import_log_and_undo_keeps_unrelated_data(self):
        existing=core.validated({"type":"role","name":"既有角色","content":"保持原文"})
        app=self.app_with([existing])
        imported=core.validated({"type":"skill","name":"批次条目","summary":"用于测试"})
        app.review_import("测试批次",[(0,imported)])
        next(x for x in widgets(self.root) if isinstance(x,ttk.Button) and x.cget("text")=="导入所选").invoke()
        self.wait(lambda:not app.running)
        self.assertTrue(app.history_path.is_file())
        app.history_button.invoke()
        win=next(x for x in self.root.winfo_children() if isinstance(x,tk.Toplevel))
        undo=next(x for x in widgets(win) if isinstance(x,ttk.Button) and x.cget("text")=="撤销所选批次")
        with patch("desktop_ui.messagebox.askyesno",return_value=True):
            undo.invoke()
        self.assertEqual(app.state["records"],[existing])
        self.assertTrue(app.history[0]["undone"])

    def test_cancel_ai_leaves_catalog_and_history_unchanged(self):
        app=self.app_with()
        self.assertTrue(app.save_settings({"ai":{"base":"http://127.0.0.1:9123","model":"dummy","key":core.seal_key("test-key")}}))
        app.ai_dialog()
        win=next(x for x in self.root.winfo_children() if isinstance(x,tk.Toplevel))
        next(x for x in widgets(win) if isinstance(x,tk.Text)).insert("1.0","某个 Skill")
        send=next(x for x in widgets(win) if isinstance(x,ttk.Button) and x.cget("text")=="开始 AI 分析")
        def result(*_args,**_kwargs):
            time.sleep(.15)
            return [core.validated({"type":"skill","name":"不入库"})],0
        with patch("desktop_ui.core.extract_entries",side_effect=result):
            send.invoke()
            cancel=next(x for x in widgets(win) if isinstance(x,ttk.Button) and x.cget("text")=="取消本次导入")
            cancel.invoke()
            self.wait(lambda:not app.running)
        self.assertFalse(app.state["records"])
        self.assertFalse(app.history)
        self.assertFalse(app.catalog.exists())
        self.assertFalse(app.history_path.exists())

    def test_minimum_window_and_modal_keep_actions_visible(self):
        record=core.validated({"type":"skill","name":"PR Review"})
        app=self.app_with([record])
        self.root.geometry("850x530")
        self.root.deiconify()
        self.root.update()
        app.focus_record(record["id"])
        self.root.update()
        self.assertGreaterEqual(app.delete_button.winfo_width(),44)
        self.assertTrue(app.folder_button.winfo_viewable())
        app.editor("skill",record)
        win=next(x for x in self.root.winfo_children() if isinstance(x,tk.Toplevel))
        win.geometry("520x450")
        self.root.update()
        save=next(x for x in widgets(win) if isinstance(x,ttk.Button) and x.cget("text")=="保存")
        self.assertTrue(save.winfo_viewable())
        self.assertGreaterEqual(save.winfo_height(),30)
        self.assertLessEqual(save.winfo_rooty()+save.winfo_height(),win.winfo_rooty()+win.winfo_height())

    @patch("desktop_display.work_area", return_value=(1920, 1080))
    def test_home_actions_fit_at_large_text_and_minimum_window(self, _work_area):
        self.root.tk.call("tk","scaling",2.67)
        app=self.app_with()
        self.root.geometry("850x530")
        self.root.deiconify()
        self.root.update()
        def fully_visible(button):
            self.assertTrue(button.winfo_viewable(),button.cget("text"))
            self.assertGreaterEqual(button.winfo_width(),button.winfo_reqwidth(),button.cget("text"))
            self.assertGreaterEqual(button.winfo_height(),button.winfo_reqheight(),button.cget("text"))
            x,y=button.winfo_rootx(),button.winfo_rooty()
            limit_x,limit_y=x+button.winfo_width(),y+button.winfo_height()
            parent=button.master
            while parent is not None:
                left,top=parent.winfo_rootx(),parent.winfo_rooty()
                self.assertTrue(left<=x and top<=y and limit_x<=left+parent.winfo_width() and
                                limit_y<=top+parent.winfo_height(),button.cget("text"))
                parent=parent.master
        for button in (app.add_button,app.more_button,app.scan_button,app.folder_button,app.ai_button,
                       app.history_button,app.folder_empty):
            fully_visible(button)
        skill=core.validated({"type":"skill","name":"待整理"})
        bundle=core.validated({"type":"bundle","name":"需要在详情保留完整名称的套装"*9,"refs":[{"id":skill["id"]}]})
        self.assertTrue(app.try_save([skill,bundle],"测试"))
        app.focus_record(bundle["id"])
        self.root.update()
        for button in (app.bundle_ai,app.bundle_members_button,app.open_button,app.copy_button,
                       app.edit_button,app.delete_button,app.links_button,app.back_button,
                       app.compare_button,app.compare_open,app.compare_clear):
            fully_visible(button)
        self.assertTrue(app.detail.winfo_viewable())
        self.assertIn(bundle["name"],app.detail.get("1.0","end"))

    def test_monitor_dpi_change_updates_icon_font_and_window_limits(self):
        with patch("desktop_display._native",True), patch("desktop_display.window_dpi",return_value=144) as dpi, \
                patch("desktop_display.work_area",return_value=(3840,2160)):
            app=self.app_with()
            self.root.deiconify()
            self.root.update()
            self.assertEqual(app.icons["folder"].width(),24)
            self.assertEqual(self.root.minsize()[0],1275)
            before=app.fonts["body"].metrics("linespace")
            icon=app.icons["folder"]
            dpi.return_value=192
            app.refresh_display()
            self.root.update()
            self.assertIs(app.icons["folder"],icon)
            self.assertEqual(icon.width(),32)
            self.assertEqual(self.root.minsize()[0],1700)
            self.assertGreater(app.fonts["body"].metrics("linespace"),before)
            for button in (app.folder_button,app.scan_button,app.ai_button,app.history_button,app.folder_empty):
                self.assertTrue(button.winfo_viewable(),button.cget("text"))
                self.assertGreaterEqual(button.winfo_width(),button.winfo_reqwidth())
            width,height=self.root.minsize()
            self.root.geometry(f"{width}x{height}")
            app.recommend_button.invoke()
            self.root.update()
            for button in (app.catalog_button,app.recommend_button,app.recommendation.primary,app.recommendation.example):
                self.assertTrue(button.winfo_viewable(),button.cget("text"))
                self.assertGreaterEqual(button.winfo_width(),button.winfo_reqwidth())
                self.assertLessEqual(button.winfo_rooty()+button.winfo_height(),
                                     self.root.winfo_rooty()+self.root.winfo_height())

    def test_slow_import_save_keeps_review_responsive_and_failure_retains_draft(self):
        app=self.app_with()
        self.root.deiconify()
        app.review_import("测试保存",[(0,core.validated({"type":"skill","name":"要保留的草稿"}))])
        win=next(w for w in self.root.winfo_children() if isinstance(w,tk.Toplevel))
        submit=next(w for w in widgets(win) if isinstance(w,ttk.Button) and w.cget("text")=="导入所选")
        table=next(w for w in widgets(win) if isinstance(w,ttk.Treeview))
        release=Event()
        def slow_save(*_):
            release.wait(4)
            raise OSError("测试写入失败")
        seen=[]
        try:
            with patch("desktop_core.save_catalog",side_effect=slow_save):
                submit.invoke()
                self.root.after_idle(lambda:seen.append(True))
                self.wait(lambda:seen)
                self.assertTrue(app.running)
                self.assertTrue(submit.instate(["disabled"]))
                release.set()
                self.wait(lambda:not app.running)
            self.assertTrue(win.winfo_exists())
            self.assertEqual(table.set("0","check"),"☑")
            self.assertFalse(app.catalog.exists())
            self.assertFalse(app.history_path.exists())
            self.assertTrue(any(isinstance(w,ttk.Label) and w.cget("textvariable") and
                             "测试写入失败" in str(w.getvar(w.cget("textvariable"))) for w in widgets(win)))
            submit.invoke()
            self.wait(lambda:not app.running)
            self.assertEqual(core.load_catalog(app.catalog)["records"][0]["name"],"要保留的草稿")
            self.root.update()
            self.assertTrue(app.receipt_button.winfo_viewable())
        finally:
            release.set()

    def test_import_review_scrolls_columns_and_shows_full_text_at_minimum_size(self):
        app=self.app_with()
        self.root.deiconify()
        chinese="审核时需要保留换行，并显示长描述的结尾。\n"*24+"中文结尾"
        original="Original description. "*28+"Original ending"
        source=str(Path(r"C:\skills", "long-directory-"*40, "SKILL.md"))
        row=core.validated({"type":"skill","name":"长描述工具","summary":original,"summary_zh":chinese,
                            "source":source,"category":["团队工具","文档审查"]})
        app.review_import("测试审核",[(0,row)])
        win=next(w for w in self.root.winfo_children() if isinstance(w,tk.Toplevel))
        win.geometry("670x420")
        self.root.update()
        table=next(w for w in widgets(win) if isinstance(w,ttk.Treeview))
        horizontal=next(w for w in widgets(win) if isinstance(w,ttk.Scrollbar) and str(w.cget("orient"))=="horizontal")
        preview=next(w for w in widgets(win) if isinstance(w,tk.Text))
        submit=next(w for w in widgets(win) if isinstance(w,ttk.Button) and w.cget("text")=="导入所选")
        self.assertTrue(horizontal.winfo_viewable())
        self.assertLess(table.xview()[1],1)
        table.event_generate("<Shift-MouseWheel>",delta=-120,x=10,y=15)
        self.assertGreater(table.xview()[0],0)
        win.tk.call(*win.tk.splitlist(horizontal.cget("command")),"moveto",1)
        self.root.update()
        self.assertEqual(table.xview()[1],1)
        self.assertEqual(preview.cget("state"),"disabled")
        for value in (chinese,original,source):
            self.assertIn(value,preview.get("1.0","end-1c"))
        self.assertLess(preview.yview()[1],1)
        preview.yview_moveto(1)
        self.root.update()
        self.assertEqual(preview.yview()[1],1)
        self.assertIsNotNone(preview.bbox("end-2c"))
        self.assertGreater(table.winfo_height(),table.bbox("0")[3])
        self.assertTrue(submit.winfo_viewable())
        self.assertLessEqual(submit.winfo_rooty()+submit.winfo_height(),win.winfo_rooty()+win.winfo_height())
        self.assertEqual(table.set("0","check"),"☑")
        self.assertFalse(app.catalog.exists())

    def test_large_bundle_review_edits_and_excludes_unchecked_members(self):
        folder=Path(self.tmp.name,"bundle").resolve()
        folder.mkdir()
        for i in range(880):
            item=folder/f"skill-{i:03}"
            item.mkdir()
            (item/"SKILL.md").write_text(f"---\nname: skill-{i:03}\ndescription: Local fixture\n---\n",encoding="utf-8")
        duplicate=core.skill_metadata(folder/"skill-000"/"SKILL.md","bundle")
        duplicate["summary"]="手动维护的用途"
        app=self.app_with([duplicate])
        self.root.deiconify()
        def button(parent,title):
            return next(w for w in widgets(parent) if isinstance(w,ttk.Button) and w.cget("text")==title)
        def review():
            return next((w for w in self.root.winfo_children() if isinstance(w,tk.Toplevel) and w.title()=="待确认导入"),None)
        def begin():
            with patch("desktop_ui.filedialog.askdirectory",return_value=str(folder)), patch("desktop_ui.messagebox.askyesnocancel",return_value=True):
                app.folder_button.invoke()
                button(self.root,"安装套装").invoke()
            self.wait(review)
            return review()
        win=begin()
        button(win,"取消").invoke()
        self.assertEqual(core.load_catalog(app.catalog)["records"],[duplicate])
        self.assertFalse(app.settings_path.exists())
        self.assertFalse(app.history_path.exists())
        win=begin()
        table=next(w for w in widgets(win) if isinstance(w,ttk.Treeview))
        keys=table.get_children()
        self.assertEqual(len(keys),880)
        self.assertEqual(table.item(keys[0],"values")[1],"已存在")
        button(win,"取消全选").invoke()
        self.assertTrue(button(win,"导入所选").instate(["disabled"]))
        table.see(keys[-1])
        table.focus(keys[-1])
        table.selection_set(keys[-1])
        self.root.update()
        x,y,_,_=table.bbox(keys[-1],"check")
        table.event_generate("<Button-1>",x=x+5,y=y+5)
        table.focus_force()
        self.root.update()
        table.event_generate("<Return>")
        sub=next(w for w in self.root.winfo_children() if isinstance(w,tk.Toplevel) and w.title()=="编辑草稿")
        entry=next(w for w in widgets(sub) if isinstance(w,ttk.Entry))
        entry.delete(0,"end")
        entry.insert(0,"已审核的成员")
        button(sub,"保存草稿").invoke()
        self.assertEqual(core.load_catalog(app.catalog)["records"],[duplicate])
        button(win,"导入所选").invoke()
        self.wait(lambda:not app.running)
        rows=core.load_catalog(app.catalog)["records"]
        self.assertEqual(len(rows),3)
        self.assertEqual(rows[0],duplicate)
        member=next(row for row in rows if row["name"]=="已审核的成员")
        bundle=core.find_bundle_by_source(rows,folder)
        self.assertEqual([ref["id"] for ref in bundle["refs"]],[member["id"]])
        self.assertEqual({line["id"] for line in app.history[0]["details"]},{member["id"],bundle["id"]})
        self.assertFalse(app.settings_path.exists())

    def test_manual_add_search_edit_delete_without_ai(self):
        app=self.app_with()
        def save_name(name):
            win=next(w for w in self.root.winfo_children() if isinstance(w,tk.Toplevel))
            entry=next(w for w in widgets(win) if isinstance(w,ttk.Entry))
            entry.delete(0,"end")
            entry.insert(0,name)
            next(w for w in widgets(win) if isinstance(w,ttk.Button) and w.cget("text")=="保存").invoke()
        app.add_menu.invoke(0)
        save_name("手工条目")
        iid=app.state["records"][0]["id"]
        app.query.set("手工条目")
        app.render()
        self.assertIn(iid,app.list.get_children())
        app.focus_record(iid)
        app.edit_button.invoke()
        save_name("更新条目")
        self.assertEqual(core.load_catalog(app.catalog)["records"][0]["name"],"更新条目")
        app.query.set("")
        app.render()
        app.focus_record(iid)
        with patch("desktop_ui.messagebox.askyesno",return_value=True):
            app.delete_button.invoke()
        self.assertFalse(core.load_catalog(app.catalog)["records"])
        self.assertFalse(app.history_path.exists())

    def test_manual_workflow_uses_ordered_steps_without_tools(self):
        self.root.tk.call("tk","scaling",2.67)
        app=self.app_with()
        self.root.deiconify()
        labels=[app.add_menu.entrycget(i,"label") for i in range(app.add_menu.index("end")+1)]
        self.assertNotIn("安装套装",labels)
        app.add_menu.invoke(labels.index("工作流程"))
        editor=next(w for w in self.root.winfo_children() if isinstance(w,tk.Toplevel))
        next(w for w in widgets(editor) if isinstance(w,ttk.Entry)).insert(0,"汇总流程")
        def button(window,label):
            return next(w for w in widgets(window) if isinstance(w,ttk.Button) and w.cget("text")==label)
        for title,note in (("撰写汇总","汇总今天完成的工作"),("收集材料","整理进度和问题"),("复核发送","核对内容后人工发送")):
            button(editor,"添加步骤…").invoke()
            win=next(w for w in self.root.winfo_children() if isinstance(w,tk.Toplevel) and w.title()=="添加步骤")
            next(w for w in widgets(win) if isinstance(w,ttk.Entry)).insert(0,title)
            next(w for w in widgets(win) if isinstance(w,tk.Text)).insert("1.0",note)
            self.root.update()
            save=button(win,"保存步骤")
            self.assertTrue(save.winfo_viewable())
            self.assertGreaterEqual(save.winfo_width(),save.winfo_reqwidth())
            save.invoke()
        box=next(w for w in widgets(editor) if isinstance(w,tk.Listbox))
        box.selection_clear(0,"end")
        box.selection_set(1)
        box.event_generate("<<ListboxSelect>>")
        self.root.update()
        up=button(editor,"上移")
        self.assertGreaterEqual(up.winfo_width(),up.winfo_reqwidth())
        up.invoke()
        button(editor,"保存").invoke()
        flow,=core.load_catalog(app.catalog)["records"]
        self.assertEqual(flow["type"],"workflow")
        self.assertEqual(flow["name"],"汇总流程")
        self.assertEqual([(s["id"],s["title"]) for s in flow["refs"]],[("","收集材料"),("","撰写汇总"),("","复核发送")])
        app.focus_record(flow["id"])
        self.assertIn("1. 收集材料",app.detail.get("1.0","end"))
        self.assertIn("核对内容后人工发送",app.detail.get("1.0","end"))
        app.edit_button.invoke()
        editor=next(w for w in self.root.winfo_children() if isinstance(w,tk.Toplevel))
        self.assertEqual(next(w for w in widgets(editor) if isinstance(w,tk.Listbox)).get(1),"2. 撰写汇总")
        self.assertFalse(app.history_path.exists())

    def test_skill_dedupe_hides_copies_without_changing_the_catalog(self):
        a=core.validated({"type":"skill","name":"Review","summary":"Review a diff","source":r"C:\tools\one\SKILL.md"})
        b=core.validated({"type":"skill","name":"Review","summary":"Review a diff","source":r"C:\tools\two\SKILL.md"})
        c=core.validated({"type":"skill","name":"Review","summary":"Review a contract","source":r"C:\tools\three\SKILL.md"})
        app=self.app_with([a,b,c])
        self.assertEqual(app.list.get_children(),(a["id"],c["id"]))
        self.assertEqual(app.heading.cget("text"),"全部条目")
        self.assertEqual(app.result_count.cget("text"),"2 项")
        self.assertFalse(any(isinstance(w,ttk.Checkbutton) and "去重" in w.cget("text") for w in widgets(self.root)))
        app.focus_record(b["id"])
        self.assertEqual(set(app.list.get_children()),{b["id"],c["id"]})
        self.assertEqual(core.load_catalog(app.catalog)["records"],[a,b,c])
