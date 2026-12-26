# Copyright (c) 2026 Num58
# SPDX-License-Identifier: MIT
"""The request and recommendation views share a workspace in the main window."""

from collections import Counter
from pathlib import Path
from queue import SimpleQueue
from threading import Event
import tkinter as tk
from tkinter import filedialog, ttk

import desktop_core as core
import desktop_recommend as engine
from catalog_mcp import Catalog


class Recommendation:
    def __init__(self, app, parent):
        self.app = app
        px = app.display.px
        self.frame = ttk.Frame(parent, style="Panel.TFrame")
        self.body = body = ttk.Frame(self.frame, style="Panel.TFrame")
        for column, weight in enumerate((1, 6, 1)):
            self.frame.columnconfigure(column, weight=weight)
        self.frame.rowconfigure(0, weight=1)
        body.grid(row=0, column=1, sticky="nsew")
        self.resize()
        self.job = self.stop = self.timer = None
        self.result = None
        self.prepared = None
        self.pending = False
        self.expanded = False
        self.items = []
        self.alt_return = None
        self.material = ""
        body.columnconfigure(0, weight=1)
        body.rowconfigure(1, weight=1)
        header = ttk.Frame(body, style="Panel.TFrame")
        header.grid(row=0, column=0, sticky="ew", pady=(0, px(22)))
        ttk.Label(header, text="需求助手", style="Section.TLabel").pack(anchor="w", pady=(0, px(5)))
        self.title = ttk.Label(header, text="描述你的需求", style="PanelTitle.TLabel")
        self.title.pack(anchor="w")

        self.form = ttk.Frame(body, style="Panel.TFrame")
        self.form.columnconfigure(0, weight=1)
        self.form.rowconfigure(2, weight=1)
        self.destination = ttk.Label(self.form, style="PanelMuted.TLabel")
        self.destination.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, px(9)))
        field = ttk.Frame(self.form, style="Panel.TFrame")
        field.grid(row=2, column=0, columnspan=2, sticky="nsew")
        self.input = app.text_widget(field, 5)
        app.scrolled(field, self.input)
        self.input.bind("<Control-Return>", self.submit)
        self.example = app.decorate(ttk.Button(self.form, text="填入示例", style="Quiet.TButton", width=0,
                                               command=self.fill_example), "document")
        self.example.grid(row=3, column=0, sticky="w", pady=(px(6), 0))
        attachment = ttk.Frame(self.form, style="Panel.TFrame")
        attachment.grid(row=3, column=1, sticky="e", pady=(px(6), 0))
        self.attach_button = app.decorate(ttk.Button(attachment,text="附加文本…",style="Quiet.TButton",width=0,
                                                     command=self.attach), "links")
        self.attach_button.pack(side="left")
        self.remove_button = ttk.Button(attachment,text="移除资料",style="Quiet.TButton",width=0,command=self.remove_material)
        self.material_label = ttk.Label(self.form,style="PanelMuted.TLabel")
        self.material_label.grid(row=4,column=0,columnspan=2,sticky="w")
        self.material_label.grid_remove()
        self.input.bind("<<Modified>>", self.input_changed)

        self.output = ttk.Frame(body, style="Panel.TFrame")
        self.output.columnconfigure(0, weight=1)
        self.output.rowconfigure(0, weight=1)
        reader = ttk.Frame(self.output)
        reader.grid(row=0, column=0, sticky="nsew")
        self.answer = app.text_widget(reader, 6)
        self.answer.configure(state="disabled", undo=False, cursor="arrow", spacing1=px(2), spacing3=px(3))
        self.answer.tag_configure("heading", font=app.fonts["section"])
        self.answer.tag_configure("item", font=app.fonts["table"])
        self.answer.tag_configure("tool_link", underline=True,
                                  foreground=ttk.Style(self.frame).lookup("Section.TLabel", "foreground"))
        self.answer.tag_bind("tool_link", "<Enter>", lambda _: self.answer.configure(cursor="hand2"))
        self.answer.tag_bind("tool_link", "<Leave>", lambda _: self.answer.configure(cursor="arrow"))
        self.answer.tag_bind("tool_link", "<ButtonRelease-1>", self.open_link)
        app.scrolled(reader, self.answer)
        files = ttk.Frame(self.output, style="Panel.TFrame")
        files.grid(row=1, column=0, sticky="ew", pady=(px(10), 0))
        files.columnconfigure(0, weight=1)
        self.alternatives = ttk.Button(files, command=self.toggle, text="查看备选")
        self.alternatives.grid(row=0, column=0, sticky="w", pady=(0, px(8)))
        self.adjust_button = ttk.Menubutton(files, text="校正步骤")
        self.adjust_menu = tk.Menu(self.adjust_button, tearoff=False)
        self.adjust_button.configure(menu=self.adjust_menu)
        self.adjust_button.grid(row=0, column=1, sticky="e", pady=(0, px(8)))
        self.item_picker = ttk.Combobox(files, state="readonly", width=20)
        self.item_picker.grid(row=1, column=0, sticky="ew")
        self.item_picker.bind("<Return>", lambda _: self.open_item())
        self.open_button = app.decorate(ttk.Button(files, text="查看目录条目", command=self.open_item), "open")
        self.open_button.grid(row=1, column=1, padx=(px(8), 0))

        self.feedback = tk.StringVar(master=self.frame)
        self.message = ttk.Label(body, textvariable=self.feedback, wraplength=px(480), style="PanelMuted.TLabel")
        self.message.grid(row=2, column=0, sticky="ew", pady=(px(8), 0))
        body.bind("<Configure>", self.wrap_labels)
        self.progress = ttk.Progressbar(body, mode="indeterminate", length=px(140))
        self.progress.grid(row=3, column=0, sticky="ew", pady=(px(6), 0))
        self.progress.grid_remove()
        footer = ttk.Frame(body, style="Panel.TFrame")
        footer.grid(row=4, column=0, sticky="ew", pady=(px(12), 0))
        ttk.Separator(footer).pack(fill="x", pady=(0, px(11)))
        self.cancel_button = ttk.Button(footer, text="取消分析", command=self.cancel)
        self.back = app.decorate(ttk.Button(footer, text="修改需求", command=self.edit), "back")
        self.primary = ttk.Button(footer, text="获取推荐", style="Primary.TButton", padding=(px(16), px(12)), command=self.submit)
        self.primary.pack(side="right")
        self.edit()

    def resize(self):
        px = self.app.display.px
        self.body.configure(padding=(px(25), px(23), px(25), px(18)))

    def wrap_labels(self, event):
        width = max(1, event.width - self.app.display.px(50))
        self.message.configure(wraplength=width)
        self.destination.configure(wraplength=width)
        self.material_label.configure(wraplength=width)

    def activate(self):
        self.destination.configure(text=self.destination_text())
        if self.job:
            self.cancel_button.focus_set()
        elif self.output.winfo_manager():
            self.answer.focus_set()
        else:
            self.input.focus_set()

    def input_changed(self, _event=None):
        if self.input.edit_modified():
            self.input.edit_modified(False)
            if not self.job:
                self.example.state(["disabled" if self.input.get("1.0", "end-1c").strip() else "!disabled"])

    def config(self):
        return self.app.settings.get("ai", {})

    def destination_text(self):
        config = self.config()
        try:
            address = core.endpoint(config.get("base", ""))
        except ValueError:
            return "尚未配置 AI 服务"
        if not config.get("model"):
            return "尚未配置 AI 服务"
        level = core.REASONING_LEVELS.get(config.get("reasoning_effort", ""), "服务默认")
        return f"AI 服务：{address}  ·  思考强度：{level}"

    def edit(self):
        self.prepared = None
        self.pending = False
        self.output.grid_remove()
        self.form.grid(row=1, column=0, sticky="nsew")
        self.title.configure(text="描述你的需求")
        self.destination.configure(text=self.destination_text())
        self.back.pack_forget()
        self.primary.configure(text="获取推荐", command=self.submit)
        self.primary.state(["!disabled"])
        question = (self.result or {}).get("question")
        self.feedback.set(question or "")
        if self.app.page == "assistant":
            self.input.focus_set()

    def fill_example(self):
        if self.input.get("1.0", "end-1c").strip():
            return
        self.input.insert("1.0", "帮我把最近几份工作记录整理成一份要点清单，只生成草稿，不发送。")
        self.input.focus_set()

    def attach(self):
        path = filedialog.askopenfilename(parent=self.app.root, title="选择参考文本",
                                          filetypes=[("参考文本", "*.md *.txt *.csv *.log *.json *.yaml *.yml")])
        if not path:
            return
        try:
            with Path(path).open(encoding="utf-8-sig") as source:
                material = source.read(engine.MATERIAL_LIMIT + 1)
            if len(material) > engine.MATERIAL_LIMIT:
                raise ValueError(f"参考资料最多 {engine.MATERIAL_LIMIT:,} 字，请选取相关片段。")
            if not material.strip() or "\0" in material:
                raise ValueError("没有可读取的文本。请选择 UTF-8 文本文件。")
        except (UnicodeError, OSError):
            self.feedback.set("无法读取资料，请确认文件可访问且为 UTF-8 文本。")
            return
        except ValueError as error:
            self.feedback.set(str(error))
            return
        self.material = material
        self.attach_button.configure(text="更换资料…")
        self.remove_button.pack(side="right")
        self.material_label.configure(text=f"{Path(path).name[:80]} · 随需求发送给当前 AI 服务")
        self.material_label.grid()
        self.feedback.set("")

    def remove_material(self):
        self.material = ""
        self.attach_button.configure(text="附加文本…")
        self.remove_button.pack_forget()
        self.material_label.grid_remove()
        self.feedback.set("")

    def submit(self, _event=None, *, retry=False):
        if self.job:
            return "break"
        if self.app.running:
            self.feedback.set("另一项任务正在处理，完成后可获取推荐。")
            return "break"
        demand = self.input.get("1.0", "end-1c").strip()
        if not demand or len(demand) > engine.LIMIT:
            self.feedback.set(f"请输入 1 至 {engine.LIMIT} 字的需求。")
            self.input.focus_set()
            return "break"
        config = self.config()
        if not all(config.get(k) for k in ("base", "model")):
            self.feedback.set("先设置 AI 服务；你的需求会保留。")
            settings = self.app.ai_settings()
            settings.bind("<Destroy>", lambda event: self.frame.after_idle(self.restore_focus) if event.widget is settings else None, add="+")
            return "break"
        try:
            key = core.unseal_key(config.get("key", ""))
        except (ValueError, OSError) as error:
            self.feedback.set(f"无法读取 AI 设置：{error}")
            return "break"
        self.demand = demand
        self.stop = Event()
        self.stages = SimpleQueue()
        stop, stages = self.stop, self.stages
        rows = tuple(self.app.state["records"])
        material = self.material
        prepared = self.prepared if retry and rows == self.prepared_rows else None
        self.prepared = prepared
        self.prepared_rows = rows
        self.back.pack_forget()
        self.input.configure(state="disabled")
        self.example.state(["disabled"])
        for button in (self.attach_button,self.remove_button):
            button.state(["disabled"])
        self.primary.configure(text="正在推荐…")
        self.cancel_button.pack(side="left")
        self.feedback.set("3/3 正在重新匹配工具…" if prepared else "1/3 正在理解你的需求…")
        self.progress.grid()
        self.progress.start(15)
        def run():
            if prepared:
                return engine.match(config, key, prepared, stop.is_set, stages.put)
            return engine.recommend(config, key, demand, rows, stop.is_set, stages.put,
                                    material=material, ready=stages.put)

        self.job = self.app.background("正在按需求推荐…", run,
            self.finish, self.fail, exclusive=self.primary, show_progress=False)
        self.timer = self.frame.after(80, self.update_stage)
        self.cancel_button.focus_set()
        return "break"

    def restore_focus(self):
        if not self.frame.winfo_viewable():
            return
        self.destination.configure(text=self.destination_text())
        self.input.focus_set()

    def update_stage(self):
        self.drain_stages()
        self.timer = self.frame.after(80, self.update_stage)

    def drain_stages(self):
        while not self.stages.empty():
            update = self.stages.get_nowait()
            if isinstance(update, engine.PreparedRecommendation):
                if update.candidates:
                    self.prepared = update
                    self.show_result(update.preview, pending=True)
                    self.primary.pack_forget()
            else:
                self.feedback.set(update)

    def idle(self):
        if self.timer is not None:
            self.frame.after_cancel(self.timer)
            self.timer = None
        self.job = None
        self.progress.stop()
        self.progress.grid_remove()
        self.cancel_button.pack_forget()
        if not self.primary.winfo_manager():
            self.primary.pack(side="right")
        self.input.configure(state="normal")
        self.example.state(["disabled" if self.input.get("1.0", "end-1c").strip() else "!disabled"])
        for button in (self.attach_button,self.remove_button):
            button.state(["!disabled"])

    def cancel(self):
        if self.job:
            self.stop.set()
            self.app.end_background(self.job)
            self.drain_stages()
            self.idle()
            if self.prepared:
                self.match_incomplete("已取消工具匹配。")
            else:
                self.edit()
                self.feedback.set("已取消。你的需求仍在这里。")
            self.app.status.set("已取消推荐")

    def fail(self, error):
        self.drain_stages()
        self.idle()
        if self.prepared:
            self.match_incomplete(str(error))
            return
        self.edit()
        self.primary.configure(text="重试")
        self.feedback.set(str(error))

    def finish(self, result):
        self.idle()
        self.prepared = None
        self.handoff_versions = {}
        source_rows = {row["id"]:row for row in getattr(self,"prepared_rows",self.app.state["records"])}
        for row in result["choices"] + result["alternatives"]:
            if row["id"] in source_rows:
                self.handoff_versions[row["id"]] = core.entry_version(source_rows[row["id"]],self.app.data)
        self.show_result(result)
        self.app.status.set("推荐已完成")
        self.feedback.set("待确认交付范围" if result.get("review_before_delivery") else
                          "等待你补充信息" if result["question"] else "")

    def match_incomplete(self, message):
        self.show_result(self.prepared.preview, pending=True)
        self.primary.configure(text="重试匹配", command=lambda: self.submit(retry=True))
        self.primary.focus_set()
        self.feedback.set(f"{message} 已保留需求分析，可重试匹配。")
        self.app.status.set("需求分析已保留")

    def show_result(self, result, *, pending=False):
        self.pending = pending
        self.result = result
        self.expanded = not result["choices"]
        self.alt_return = None
        self.form.grid_remove()
        self.output.grid(row=1, column=0, sticky="nsew")
        self.title.configure(text="需求分析" if pending else "推荐方案")
        if not (pending and self.job):
            self.back.pack(side="right", padx=(0, self.app.display.px(8)))
        if not pending:
            if result["choices"] or result["alternatives"] or result.get("steps"):
                self.primary.configure(text="交给客户端…" if result["choices"] or result["alternatives"] else "复制执行步骤",
                                       command=self.handoff if result["choices"] or result["alternatives"] else self.copy)
            else:
                self.primary.configure(text="补充需求", command=self.edit)
                self.back.pack_forget()
        self.draw()
        if self.app.page == "assistant" and not self.job:
            self.answer.focus_set()

    def toggle(self):
        anchor = self.answer.index("@0,0")
        if self.expanded and self.answer.compare(anchor, ">=", "alternatives_start"):
            anchor = self.alt_return or "1.0"
        elif not self.expanded:
            self.alt_return = anchor
        self.expanded = not self.expanded
        self.answer.configure(state="normal")
        self.answer.delete("alternatives_start", "end-1c")
        self.draw_alternatives()
        self.answer.configure(state="disabled", cursor="arrow")
        self.update_item_picker()
        self.answer.yview("alternatives_start" if self.expanded else anchor)

    def draw(self):
        result = self.result
        steps, choices = result.get("steps", ()), result["choices"]
        by_id = {row["id"]: row for row in choices}
        linked = set()
        choice_steps = self.choice_steps = {}
        self.answer.configure(state="normal")
        for tag in self.answer.tag_names():
            if tag.startswith("tool:"):
                self.answer.tag_delete(tag)
        self.answer.delete("1.0", "end")
        self.adjust_menu.delete(0, "end")
        if self.pending or not steps:
            self.adjust_button.grid_remove()
        else:
            self.adjust_button.grid()
            self.adjust_menu.add_command(label="修订需求…",command=self.edit_intent)
            self.adjust_menu.add_separator()
            for step in steps:
                number = step["number"]
                self.adjust_menu.add_command(label=f"{number}. {step['title']}",
                                             command=lambda number=number: self.edit_step(number))

        def section(label, text):
            self.answer.insert("end", label + "\n", "heading")
            self.answer.insert("end", text + "\n\n")

        section("我的理解", result["understanding"])
        details = [(label, value) for label, value in (
            ("目标",result.get("goal")), ("指定平台","、".join(result.get("platforms",()))),
            ("约束","、".join(result.get("constraints",())))) if value]
        if details:
            self.answer.insert("end","".join(f"{label}：{value}\n" for label,value in details)+"\n")
        review_first = result.get("review_before_delivery")
        if review_first:
            section("待确认", "请先核对需求理解和工具建议。确认后再撰写或交付最终产物。")
        if result["question"]:
            section("需要确认", result["question"])
        elif not self.pending and not choices and not steps:
            section("暂无合适的首选", "目录里没有找到足够匹配的工具。")
        if steps:
            self.answer.insert("end", ("拟议步骤与工具" if review_first else "按意图执行") + "\n", "heading")
            for step in steps:
                number = step["number"]
                self.answer.mark_set(f"plan_step_{number}", "end-1c")
                self.answer.mark_gravity(f"plan_step_{number}", "left")
                self.answer.insert("end", f"{number}. {step['title']}\n", "item")
                self.answer.insert("end", step["action"] + "\n")
                if step.get("deliverable"):
                    self.answer.insert("end", f"产出：{step['deliverable']}\n")
                if step.get("inputs"):
                    self.answer.insert("end","需准备："+"、".join(step["inputs"])+"\n")
                tools = tuple(dict.fromkeys(iid for iid in step.get("tool_ids", ()) if iid in by_id))
                if tools:
                    gap = step.get("gap")
                    coverage = ("需求已修订，需核对本步骤。" if step.get("constraint_pending") else
                                "工具已调整，覆盖需复核。" if step.get("coverage_pending") else
                                "部分覆盖："+gap if gap else "有匹配工具")
                    self.answer.insert("end", coverage+"\n")
                    for iid in tools:
                        choice_steps.setdefault(iid, []).append(str(number))
                        self.draw_tool(by_id[iid], include_reason=iid not in linked)
                        linked.add(iid)
                elif step.get("constraint_pending"):
                    self.answer.insert("end","需求已修订，需核对本步骤。\n")
                elif step.get("manual"):
                    self.answer.insert("end","手动执行：你选择不使用目录工具。\n")
                elif not self.pending:
                    self.answer.insert("end", "需要手动完成：目录暂无匹配工具。\n")
                self.answer.insert("end", "\n")
        for row in result["alternatives"]:
            if row.get("steps"):
                choice_steps[row["id"]] = list(map(str,row["steps"]))
        extra = [row for row in choices if row["id"] not in linked]
        if extra:
            self.answer.insert("end", ("其他推荐" if steps else "首选组合") + "\n", "heading")
            for row in extra:
                self.draw_tool(row)
            self.answer.insert("end", "\n")
        if result["next_step"]:
            section("建议下一步", result["next_step"])
        self.answer.mark_set("alternatives_start", "end-1c")
        self.answer.mark_gravity("alternatives_start", "left")
        self.draw_alternatives()
        self.answer.configure(state="disabled", cursor="arrow")
        self.answer.yview_moveto(0)
        self.update_item_picker(reset=True)

    def draw_tool(self, row, *, include_reason=True):
        self.answer.insert("end", f"{row['name']}  ·  {core.LABELS[row['type']]}",
                           ("item", "tool_link", f"tool:{row['id']}"))
        self.answer.insert("end", "\n")
        if include_reason:
            source = "你的选择" if row.get("user_selected") else "推荐判断"
            self.answer.insert("end",f"{source}：{row['reason']}\n")
            if row.get("evidence"):
                self.answer.insert("end",f"目录说明：{row['evidence']}\n")
            elif "evidence" in row:
                self.answer.insert("end","目录暂无能力说明。\n")

    def draw_alternatives(self):
        if self.expanded and self.result["alternatives"]:
            self.answer.insert("end", "备选方案\n", "heading")
            for row in self.result["alternatives"]:
                if row.get("steps"):
                    self.answer.insert("end","适用步骤："+"、".join(map(str,row["steps"]))+"\n")
                self.draw_tool(row)

    def update_item_picker(self, *, reset=False):
        result = self.result
        previous = self.item_picker.current()
        selected = self.items[previous]["id"] if not reset and 0 <= previous < len(self.items) else None
        self.items = result["choices"] + (result["alternatives"] if self.expanded else [])
        if result["alternatives"]:
            self.alternatives.configure(text="收起备选" if self.expanded else f"查看 {len(result['alternatives'])} 个备选")
            self.alternatives.grid()
        else:
            self.alternatives.grid_remove()
        if self.items:
            labels = []
            for row in self.items:
                steps = self.choice_steps.get(row["id"])
                context = "步骤 " + "、".join(steps) if steps else ("首选" if row in result["choices"] else "备选")
                labels.append(f"{row['name']} · {core.LABELS[row['type']]} · {context}")
            counts = Counter(labels)
            self.item_picker.configure(values=[
                f"{label} · {row['id']}" if counts[label] > 1 else label for label, row in zip(labels, self.items)
            ])
            self.item_picker.current(next((i for i, row in enumerate(self.items) if row["id"] == selected), 0))
            self.item_picker.grid()
            self.open_button.grid()
        else:
            self.item_picker.grid_remove()
            self.open_button.grid_remove()

    def open_item(self):
        i = self.item_picker.current()
        if 0 <= i < len(self.items):
            self.open_record(self.items[i]["id"])

    def open_link(self, event):
        if not self.answer.tag_ranges("sel"):
            tag = next((tag for tag in self.answer.tag_names(f"@{event.x},{event.y}") if tag.startswith("tool:")), "")
            if tag:
                self.open_record(tag.removeprefix("tool:"))

    def open_record(self, iid):
        if iid not in self.app.by_id:
            self.feedback.set("这个条目已从目录移除，可以修改需求后重新获取推荐。")
            return
        self.app.show_catalog()
        self.app.focus_record(iid)
        self.app.list.focus_set()

    def edit_intent(self):
        win, body = self.app.dialog("修订需求")
        self.app.display.size(win,610,540,(500,460))
        ttk.Label(body,text="目标").pack(anchor="w")
        goal=ttk.Entry(body)
        goal.insert(0,self.result.get("goal",""))
        goal.pack(fill="x",pady=(4,8))
        ttk.Label(body,text="指定平台（用分号分隔）").pack(anchor="w")
        platforms=ttk.Entry(body)
        platforms.insert(0,"；".join(self.result.get("platforms",())))
        platforms.pack(fill="x",pady=(4,8))
        ttk.Label(body,text="约束（每行一项）").pack(anchor="w")
        field=self.app.text_widget(body,4)
        field.insert("1.0","\n".join(self.result.get("constraints",())))
        field.pack(fill="x",pady=(4,10))
        ttk.Label(body,text="受影响的步骤").pack(anchor="w")
        scope=ttk.Treeview(body,show="tree",selectmode="extended",height=5)
        scope.pack(fill="both",expand=True,pady=(4,8))
        for step in self.result["steps"]:
            scope.insert("","end",str(step["number"]),text=f"{step['number']}. {step['title']}")
        scope.selection_set(*scope.get_children())
        feedback=tk.StringVar(master=win)
        ttk.Label(body,textvariable=feedback,style="Muted.TLabel").pack(anchor="w")
        footer=ttk.Frame(body)
        footer.pack(fill="x",pady=(6,0))

        def apply():
            target=goal.get().strip()
            names=list(dict.fromkeys(item.strip() for item in platforms.get().replace("；",";").split(";") if item.strip()))
            items=list(dict.fromkeys(line.strip() for line in field.get("1.0","end-1c").splitlines() if line.strip()))
            if len(target)>240:
                feedback.set("目标最多 240 字。")
                return
            if len(names)>5 or any(len(name)>90 for name in names):
                feedback.set("最多 5 个指定平台，每个不超过 90 字。")
                return
            if len(items)>6 or any(len(line)>90 for line in items):
                feedback.set("最多 6 项约束，每项不超过 90 字。")
                return
            affected={int(iid) for iid in scope.selection()}
            if not affected:
                feedback.set("请选择至少一个受影响的步骤。")
                return
            steps=[{**step,"constraint_pending":True} if step["number"] in affected else step
                   for step in self.result["steps"]]
            self.show_result({**self.result,"goal":target,"platforms":names,"constraints":items,
                              "intent_confirmed":True,"steps":steps})
            win.destroy()
            self.feedback.set(f"需求已修订。{len(affected)} 步待重新匹配或确认。")

        ttk.Button(footer,text="应用修订",style="Primary.TButton",command=apply).pack(side="right")
        ttk.Button(footer,text="取消",command=win.destroy).pack(side="right",padx=(0,6))
        goal.focus_set()
        return win

    def edit_step(self, number):
        if self.pending or self.job or self.app.running:
            return
        original = next(step for step in self.result["steps"] if step["number"] == number)
        win, body = self.app.dialog(f"校正步骤 {number}")
        self.app.display.size(win, 700, 620, (570, 520))
        px = self.app.display.px
        body.columnconfigure(1, weight=1)
        body.rowconfigure(4, weight=1)
        fields = {}
        for index,(key,label) in enumerate((("title","步骤名称"),("action","做法"),("inputs","所需资料"),("deliverable","产出"))):
            ttk.Label(body,text=label).grid(row=index,column=0,sticky="nw",padx=(0,px(8)),pady=(0,px(5)))
            if key == "action":
                control = fields[key] = self.app.text_widget(body, 3)
                control.insert("1.0",original[key])
            else:
                control = fields[key] = ttk.Entry(body)
                value = original.get(key,"")
                control.insert(0,"；".join(value) if key=="inputs" else value)
            control.grid(row=index,column=1,sticky="ew",pady=(0,px(5)))

        tools = ttk.Frame(body)
        tools.grid(row=4,column=0,columnspan=2,sticky="nsew",pady=(px(8),0))
        tools.columnconfigure(1,weight=1)
        tools.rowconfigure(1,weight=1)
        ttk.Label(tools,text="目录工具").grid(row=0,column=0,sticky="w",padx=(0,px(8)))
        query = tk.StringVar(master=win)
        search = ttk.Entry(tools,textvariable=query)
        search.grid(row=0,column=1,sticky="ew")
        list_area = ttk.Frame(tools)
        list_area.grid(row=1,column=0,columnspan=2,sticky="nsew",pady=(px(5),0))
        table = ttk.Treeview(list_area,show="headings",columns=("use","tool","kind"),selectmode="browse",height=4)
        for key,label,width,stretch in (("use","采用",55,False),("tool","工具",225,True),("kind","类型",115,False)):
            table.heading(key,text=label)
            table.column(key,width=px(width),stretch=stretch)
        self.app.scrolled(list_area,table)
        selected = dict.fromkeys(iid for iid in original["tool_ids"] if iid in self.app.by_id)
        initial_selected = tuple(selected)
        rejected = set()
        choices = {row["id"]:row for row in self.result["choices"] + self.result["alternatives"]}
        candidate_ids = [row["id"] for row in self.result["alternatives"] if number in row.get("steps",())]
        status = tk.StringVar(master=win)
        notice = ttk.Label(body,textvariable=status,style="Muted.TLabel")
        notice.grid(row=5,column=0,columnspan=2,sticky="ew",pady=(px(6),0))
        body.bind("<Configure>",lambda event:notice.configure(wraplength=max(px(200),event.width-px(24))))
        buttons = ttk.Frame(body)
        buttons.grid(row=6,column=0,columnspan=2,sticky="ew",pady=(px(8),0))
        match_info = None
        active = None

        def paint(*_):
            focus = table.focus()
            term = query.get().strip()
            ids = [hit.record["id"] for hit in self.app.search_index.search(term)
                   if hit.record["type"] in engine.KINDS][:100] if term else candidate_ids
            table.delete(*table.get_children())
            for iid in dict.fromkeys([*selected,*ids]):
                row = self.app.by_id.get(iid)
                if row is not None:
                    table.insert("","end",iid,values=("已选" if iid in selected else "未选",row["name"],core.LABELS[row["type"]]))
            if table.exists(focus):
                table.focus(focus)
                table.selection_set(focus)
            elif table.get_children():
                first=table.get_children()[0]
                table.focus(first)
                table.selection_set(first)
            status.set(f"已选 {len(selected)} 项" if selected else "未选择工具，将手动执行。")

        def toggle(iid):
            nonlocal match_info
            if not active and table.exists(iid):
                if iid in selected:
                    selected.pop(iid)
                    rejected.add(iid)
                elif len(selected) < 9:
                    selected[iid] = None
                    rejected.discard(iid)
                else:
                    status.set("单个步骤最多采用 9 项。")
                    return "break"
                match_info = None
                paint()
            return "break"

        def click(event):
            if table.identify_column(event.x) == "#1":
                iid = table.identify_row(event.y)
                if table.exists(iid):
                    table.focus(iid)
                    table.focus_set()
                return toggle(iid)

        def manual():
            nonlocal match_info
            if not active:
                rejected.update(selected)
                selected.clear()
                match_info = None
                paint()

        def revision():
            patch = {key: control.get("1.0","end-1c").strip() if key=="action" else control.get().strip()
                     for key,control in fields.items()}
            if not patch["title"] or len(patch["title"])>60 or not patch["action"] or len(patch["action"])>450:
                status.set("请填写步骤名称和做法；名称最多 60 字，做法最多 450 字。")
                return None
            if len(patch["deliverable"])>160 or len(patch["inputs"])>270:
                status.set("产出最多 160 字，资料最多 270 字。")
                return None
            patch["inputs"] = [item.strip() for item in patch["inputs"].replace("；",";").split(";") if item.strip()]
            if len(patch["inputs"])>3 or any(len(item)>90 for item in patch["inputs"]):
                status.set("可用分号分隔最多 3 项资料，每项最多 90 字。")
                return None
            return patch

        def close(_=None):
            if active:
                self.app.end_background(active)
            win.destroy()
            self.adjust_button.focus_set()

        def apply():
            patch = revision()
            if active or patch is None:
                return
            if not original.get("constraint_pending") and not match_info and tuple(selected)==initial_selected and all(patch[key]==original.get(key,[] if key=="inputs" else "")
                                                                            for key in patch):
                close()
                return
            tool_rows = []
            for iid in selected:
                if iid not in self.app.by_id:
                    status.set("有工具已从目录移除，请重新选择。")
                    return
                row = choices.get(iid)
                if row is None or (iid not in original["tool_ids"] and not match_info):
                    row = engine.tool_choice(self.app.by_id[iid],"由你指定，用于这一步。",user=True)
                tool_rows.append(row)
                if iid not in self.handoff_versions:
                    self.handoff_versions[iid] = core.entry_version(self.app.by_id[iid],self.app.data)
            alternatives = match_info[1]["alternatives"] if match_info and match_info[0]==patch else ()
            reevaluated = bool(match_info and match_info[0]==patch)
            if reevaluated:
                patch["gap"] = match_info[1]["steps"][0].get("gap","")
                for row in alternatives:
                    iid = row["id"]
                    if iid not in self.handoff_versions and iid in self.app.by_id:
                        self.handoff_versions[iid] = core.entry_version(self.app.by_id[iid],self.app.data)
            updated=engine.apply_step_revision(self.result,number,patch,tool_rows,alternatives,reevaluated=reevaluated)
            next(step for step in updated["steps"] if step["number"]==number).pop("constraint_pending",None)
            self.show_result(updated)
            close()
            self.answer.yview(f"plan_step_{number}")
            self.feedback.set(f"已更新步骤 {number}。")

        def rematch():
            nonlocal active
            patch = revision()
            config = self.config()
            if active or patch is None:
                return
            if not config.get("base") or not config.get("model"):
                status.set("AI 未配置，仍可从目录选择工具。")
                return
            try:
                key = core.unseal_key(config.get("key",""))
            except (ValueError,OSError) as error:
                status.set(str(error))
                return
            demand = getattr(self,"demand",self.result["understanding"])
            rows = tuple(row for row in self.app.state["records"] if row["id"] not in rejected)
            term = query.get().strip()
            status.set("正在重新匹配这一步…")

            def run():
                prepared = engine.prepare(config,key,demand,rows,lambda:False,
                                          revised_step={**patch,"terms":[patch["title"],term]},
                                          confirmed_intent=self.result if self.result.get("intent_confirmed") else None)
                return engine.match(config,key,prepared,lambda:False)

            def done(result):
                nonlocal active, match_info, candidate_ids
                active = None
                if patch != revision():
                    status.set("步骤在匹配期间已修改，请重新匹配。")
                    return
                match_info = (patch,result)
                selected.clear()
                selected.update(dict.fromkeys(result["steps"][0]["tool_ids"]))
                choices.update((row["id"],row) for row in result["choices"]+result["alternatives"])
                candidate_ids = [row["id"] for row in result["alternatives"]]
                paint()
                status.set("本步骤的匹配已更新；应用后才会改动原方案。")

            def failed(error):
                nonlocal active
                active = None
                status.set(f"重新匹配失败：{error}")

            active = self.app.background("正在校正步骤…",run,done,failed,exclusive=rematch_button)

        ttk.Button(buttons,text="手动执行",command=manual).pack(side="left")
        rematch_button = ttk.Button(buttons,text="重匹配此步",command=rematch)
        rematch_button.pack(side="left",padx=px(5))
        ttk.Button(buttons,text="应用到方案",style="Primary.TButton",command=apply).pack(side="right")
        ttk.Button(buttons,text="取消",command=close).pack(side="right",padx=px(5))
        query.trace_add("write",paint)
        table.bind("<Button-1>",click)
        table.bind("<space>",lambda _: toggle(table.focus()))
        table.bind("<Double-1>",lambda event: toggle(table.identify_row(event.y))
                   if table.identify_column(event.x)!="#1" else "break")
        win.bind("<Escape>",close)
        win.protocol("WM_DELETE_WINDOW",close)
        paint()
        fields["title"].focus_set()
        return win

    def handoff(self):
        if any(step.get("constraint_pending") for step in self.result.get("steps",())):
            self.feedback.set("请先确认受需求修订影响的步骤，再交给客户端。")
            return
        rows = self.result["choices"] + self.result["alternatives"]
        by_id = {row["id"]: row for row in rows}
        selected = {row["id"] for row in self.result["choices"] if row["id"] in self.app.by_id}
        win, body = self.app.dialog("确认交给客户端的工具")
        self.app.display.size(win, 770, 540, (570, 420))
        body.columnconfigure(0, weight=1)
        body.rowconfigure(0, weight=1)
        box = ttk.Frame(body)
        box.grid(row=0, column=0, sticky="nsew")
        table = ttk.Treeview(box, show="headings", columns=("checked","name","step","status"), selectmode="browse")
        for key, title, width in (("checked","勾选",52),("name","工具",190),("step","步骤",95),("status","核对",100)):
            table.heading(key,text=title)
            table.column(key,width=self.app.display.px(width),stretch=key=="name")
        self.app.scrolled(box,table)
        detail_box=ttk.Frame(body)
        detail_box.grid(row=1,column=0,sticky="ew",pady=(6,8))
        why=self.app.text_widget(detail_box,5,border=0)
        self.app.scrolled(detail_box,why)

        def describe(text):
            why.configure(state="normal")
            why.delete("1.0","end")
            why.insert("1.0",text)
            why.configure(state="disabled")
        footer = ttk.Frame(body)
        footer.grid(row=2,column=0,sticky="ew")
        count = ttk.Label(footer)
        count.pack(side="left")
        ttk.Button(footer,text="取消",command=win.destroy).pack(side="right")
        recovery = ttk.Frame(body)
        recovery.grid(row=3,column=0,sticky="ew",pady=(8,0))

        versions = getattr(self,"handoff_versions",{})
        expected = {iid:{"id":iid,"version":versions.get(iid,"")} for iid in by_id}
        catalog = Catalog(self.app.catalog,None)
        states = {"ready":"可交接","changed":"版本变化","incomplete":"缺少依赖","missing":"已移除"}

        def check():
            saved = {row["id"]:row for row in core.load_catalog(self.app.catalog)["records"]}
            return saved,{item["id"]:item for item in catalog.check_plan(list(expected.values()),saved)["entries"]}

        try:
            current_rows, checks = check()
        except (ValueError,OSError) as error:
            win.destroy()
            self.feedback.set(f"无法核对目录：{error}")
            return

        def recheck():
            try:
                saved, latest = check()
            except (ValueError,OSError) as error:
                describe(f"无法核对目录：{error}")
                return False
            nonlocal current_rows
            current_rows = saved
            checks.update(latest)
            for iid in by_id:
                refresh(iid)
            detail()
            return True

        def copy_selected():
            wanted = [row for row in rows if row["id"] in selected]
            wanted.sort(key=lambda row: min(map(int,self.choice_steps.get(row["id"], (999,)))))
            before = {row["id"]:checks[row["id"]] for row in wanted}
            if not recheck() or any(checks[iid]!=item for iid,item in before.items()):
                return
            if any(checks[row["id"]]["status"]=="missing" for row in wanted):
                describe("有选中条目已从目录移除，请取消勾选后继续。")
                return
            self.copy(wanted,manifest=[expected[row["id"]] for row in wanted])
            win.destroy()

        button = self.app.decorate(ttk.Button(footer,text="复制调用指令",style="Primary.TButton",
                                              command=copy_selected),"copy")
        button.pack(side="right",padx=(0,8))

        def preview_selected():
            wanted = sorted((row for row in rows if row["id"] in selected),
                            key=lambda row: min(map(int,self.choice_steps.get(row["id"], (999,)))))
            if not recheck() or any(checks[row["id"]]["status"]=="missing" for row in wanted):
                return
            prompt = self.handoff_prompt(wanted, manifest=[expected[row["id"]] for row in wanted])
            preview, area = self.app.dialog("交接提示词")
            self.app.display.size(preview, 730, 530, (530, 380))
            area.columnconfigure(0, weight=1)
            area.rowconfigure(0, weight=1)
            frame = ttk.Frame(area)
            frame.grid(row=0,column=0,sticky="nsew")
            content = self.app.text_widget(frame, 16, border=0)
            self.app.scrolled(frame,content)
            content.insert("1.0",prompt)
            content.configure(state="disabled")
            def close_preview(_event=None):
                preview.destroy()
                win.grab_set()
                preview_button.focus_set()

            preview.bind("<Escape>", close_preview)
            preview.protocol("WM_DELETE_WINDOW", close_preview)
            ttk.Button(area,text="返回",command=close_preview).grid(row=1,column=0,sticky="e",pady=(8,0))
            content.focus_set()

        preview_button = ttk.Button(footer,text="预览提示词…",command=preview_selected)
        preview_button.pack(side="right",padx=(0,8))

        def accept_version():
            iid = table.focus()
            if iid not in checks or checks[iid]["status"]!="changed":
                return
            prior = checks[iid]["version"]
            if recheck() and checks[iid].get("version")==prior:
                expected[iid]["version"]=prior
                versions[iid]=prior
                recheck()

        accept=ttk.Button(recovery,text="采用当前版本",command=accept_version)
        accept.pack(side="left")
        ttk.Button(recovery,text="返回调整方案",command=win.destroy).pack(side="left",padx=6)
        if self.result.get("steps"):
            def preserve_plan():
                if not recheck():
                    return
                self.save_workflow([by_id[iid] for iid in by_id if iid in selected and iid in current_rows],
                                   close=win.destroy)
            ttk.Button(recovery,text="另存为工作流程…",command=preserve_plan).pack(side="right")

        def refresh(iid):
            row = by_id[iid]
            steps = self.choice_steps.get(iid, ())
            context = "步骤 " + "、".join(steps) if steps else "额外候选"
            mark = "☑" if iid in selected else "☐" if iid in current_rows else "－"
            table.item(iid,values=(mark,row["name"],context,states[checks[iid]["status"]]))
            blocked=sum(checks[key]["status"]!="ready" for key in selected)
            count.configure(text=f"已选 {len(selected)} 项"+(f" · 待处理 {blocked}" if blocked else ""))
            button.state(["!disabled" if selected else "disabled"])

        def toggle(iid):
            if iid in by_id and (iid in current_rows or iid in selected):
                selected.symmetric_difference_update({iid})
                refresh(iid)
            return "break"

        def click(event):
            iid = table.identify_row(event.y)
            if iid and table.identify_column(event.x) == "#1":
                table.selection_set(iid)
                table.focus(iid)
                table.focus_set()
                return toggle(iid)

        def detail(_event=None):
            iid = next(iter(table.selection()), "")
            accept.state(["!disabled" if iid and checks[iid]["status"]=="changed" else "disabled"])
            if iid:
                item = checks[iid]
                related = [step for step in self.result.get("steps",()) if str(step["number"]) in self.choice_steps.get(iid,())]
                inputs = list(dict.fromkeys(text for step in related for text in step.get("inputs",())))
                lines = [by_id[iid]["reason"]]
                for step in related:
                    lines.append(f"{step['number']}. {step['title']}" +
                                 (f" · 产出：{step['deliverable']}" if step.get("deliverable") else ""))
                if item["status"]=="changed":
                    row=current_rows[iid]
                    lines.append("版本："+expected[iid]["version"][:10]+" → "+item["version"][:10])
                    lines.append("当前用途："+(row.get("summary_zh") or row.get("summary") or row["name"]))
                if inputs:
                    lines.append("执行前需确认的资料："+"、".join(inputs[:3]))
                if item.get("missing"):
                    lines.append("缺少："+"；".join(f"{entry['name']}（{entry['reason']}）" for entry in item["missing"][:3]))
                describe("\n".join(lines) if iid in current_rows else "此条目已不在目录中。")

        for row in rows:
            iid = row["id"]
            table.insert("","end",iid)
            refresh(iid)
        if rows:
            table.selection_set(rows[0]["id"])
            table.focus(rows[0]["id"])
            detail()
        table.bind("<Button-1>",click)
        table.bind("<space>",lambda _event:toggle(table.focus()))
        table.bind("<<TreeviewSelect>>",detail)
        table.focus_set()
        return win

    def selected_steps(self, selected):
        chosen = {row["id"] for row in selected}
        return [{**step,"tool_ids":[iid for iid in step["tool_ids"] if iid in chosen] +
                 [row["id"] for row in selected if step["number"] in row.get("steps",()) and row["id"] not in step["tool_ids"]]}
                for step in self.result.get("steps", ())]

    def save_workflow(self, selected, *, close):
        chosen = {row["id"]: row for row in selected}
        refs = []
        for step in self.selected_steps(selected):
            note = "。".join(filter(None, (step["action"], "需准备："+"、".join(step["inputs"]) if step.get("inputs") else "",
                                          "产出："+step["deliverable"] if step.get("deliverable") else "")))
            refs.append({"id":"","title":step["title"],"note":core.redact(note)[:1200]})
            refs.extend({"id":iid,"title":chosen[iid]["name"][:140],"note":core.redact(chosen[iid]["reason"])[:1200]}
                        for iid in step["tool_ids"] if iid in self.app.by_id
                        and self.app.by_id[iid]["type"] in core.KINDS)
        close()
        self.app.editor("workflow",prefill={"name":"方案草稿","refs":refs})

    def copy(self, selected=(), *, manifest=None):
        if any(step.get("constraint_pending") for step in self.result.get("steps",())):
            self.feedback.set("请先确认受需求修订影响的步骤，再复制方案。")
            return
        self.frame.clipboard_clear()
        self.frame.clipboard_append(self.handoff_prompt(selected, manifest=manifest))
        self.feedback.set("已复制调用指令，可粘贴到 Codex 或 Copilot。")

    def handoff_prompt(self, selected, *, manifest=None):
        demand=self.demand
        intent=engine.redacted_intent(self.result)
        understood=core.redact(self.result.get("understanding",""))
        if self.result.get("intent_confirmed"):
            demand+=("\n\n最后确认的需求（以此为准）："
                     f"\n目标：{intent['goal'] or '未单独指定'}"
                     f"\n平台：{'；'.join(intent['platforms']) or '未指定'}"
                     f"\n约束：{'；'.join(intent['constraints']) or '无额外约束'}")
        elif understood:
            review = [understood]
            review.extend(f"{label}：{value}" for label, value in (
                ("目标",intent["goal"]), ("指定平台","、".join(intent["platforms"])),
                ("约束","、".join(intent["constraints"]))) if value)
            demand+="\n\n待核对的需求理解（以原始需求为准）：\n"+"\n".join(review)
        return engine.invocation(demand, selected, self.selected_steps(selected),manifest=manifest)
