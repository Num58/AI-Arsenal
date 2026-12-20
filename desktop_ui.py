# Copyright (c) 2026 Num58
# SPDX-License-Identifier: MIT
from copy import deepcopy
from dataclasses import replace
from datetime import datetime
import json
import os
from pathlib import Path
import queue
import re
import subprocess
import sys
import threading
import tkinter as tk
from tkinter import ttk, filedialog, messagebox, simpledialog, font
import webbrowser

import desktop_core as core
import desktop_backup as backup_tools
from desktop_search import SearchIndex
from desktop_compare import show_comparison
from desktop_display import Display, enable_dpi_awareness
from desktop_recommend_ui import Recommendation

BG, PANEL, LINE, TEXT, MUTED, ACCENT = "#f5f7fa", "#ffffff", "#e0e7ed", "#182430", "#536475", "#087565"
RAIL, SOFT, SELECT, INK = "#f1f4f8", "#edf4f5", "#dff2eb", "#075548"
TYPE_ICONS = {"skill":"skill","role":"role","project":"project","bundle":"bundle","workflow":"workflow","task":"task"}
SINGULAR = {**core.LABELS, "skill": "Skill"}
FIELD_NAMES = {"name":"名称", "summary":"用途（原文）", "summary_zh":"用途（简体中文）", "category":"分类（用 / 分隔）", "keywords":"搜索词或任务别名", "verification":"实测记录（可选）",
               "location":"位置", "source":"来源文件", "content":"提示词或调用说明", "url":"访问地址", "author":"作者", "release":"版本",
               "startup":"启动方式"}


class App:
    def __init__(self, root, data=core.DATA, default_roots=None):
        self.root, self.data = root, Path(data)
        self.catalog = self.data / "catalog.json"
        self.settings_path = self.data / "desktop-settings.json"
        self.history_path = self.data / "import-history.json"
        self.import_draft_path = self.data / "import-draft.json"
        self.defaults = core.standard_roots() if default_roots is None else default_roots
        self.state = core.load_catalog(self.catalog)
        self.settings = json.loads(self.settings_path.read_text(encoding="utf-8")) if self.settings_path.exists() else {}
        try:
            self.history = json.loads(self.history_path.read_text(encoding="utf-8")) if self.history_path.exists() else []
            if not isinstance(self.history, list):
                self.history = []
        except (OSError, ValueError):
            self.history = []
        self.results = queue.Queue()
        self.running = False
        self._completion = None
        self.selected = None
        self.compared = []
        self.comparison_context = {}
        self.navigation = []
        root.title("AI兵器谱")
        self.display=Display(root)
        self.size_main()
        root.configure(bg=BG)
        self.assets=Path(__file__).with_name("desktop_assets")
        self.icons={}
        self.load_icons()
        if (self.assets/"arsenal.ico").is_file() and sys.platform=="win32":
            root.iconbitmap(default=str(self.assets/"arsenal.ico"))
        self.style()
        self.build()
        self.index()
        self.refresh_tree()
        self.render()
        self._poll_job=root.after(60, self.poll)
        root.bind("<Destroy>",self.on_destroy,add="+")
        root.bind("<Configure>",self.display_changed,add="+")
        self.search.focus_set()

    def on_destroy(self,event):
        if event.widget != self.root:
            return
        assistant=getattr(self,"recommendation",None)
        if assistant and assistant.stop:
            assistant.stop.set()
        for job in (getattr(self,"_poll_job",None),getattr(self,"_search_job",None),
                    getattr(self,"_display_job",None),getattr(assistant,"timer",None)):
            if job:
                self.root.after_cancel(job)

    def load_icons(self):
        edge=min((16,20,24,28,32,36,40,48),key=lambda size:abs(size-self.display.px(16)))
        variants=self.assets/f"dpi-{edge}"
        paths={file.stem:file for file in self.assets.glob("*.png")}
        paths.update({file.stem:file for file in variants.glob("*.png")})
        for name,path in paths.items():
            if name in self.icons:
                self.icons[name].configure(file=path)
            else:
                self.icons[name]=tk.PhotoImage(master=self.root,file=path)
        if "arsenal" in self.icons:
            size=next(n for n in (8,6,5,4,3,2,1) if 256/n>=self.display.px(30))
            mark=self.icons["arsenal"].subsample(size)
            if "mark" not in self.icons:
                self.icons["mark"]=mark
            else:
                target=self.icons["mark"]
                target.configure(width=mark.width(),height=mark.height())
                target.blank()
                self.root.tk.call(str(target),"copy",str(mark))

    def display_changed(self,event):
        if event.widget is self.root and not getattr(self,"_display_job",None):
            self._display_job=self.root.after_idle(self.refresh_display)

    def refresh_display(self):
        self._display_job=None
        if self.display.refresh():
            self.size_main(resize=False)
            self.load_icons()
            self.style()
            self.size_columns()
            self.arrange_toolbar()
            self.arrange_compare()
            self.arrange_detail()
            self.fit_detail_title()
            if self.recommendation:
                self.recommendation.resize()

    def size_main(self, *, resize=True):
        text_scale=float(self.root.tk.call("tk","scaling"))*72/self.display.dpi
        min_height=530+round(320*max(0,text_scale-1))
        self.display.size(self.root,1220,760,(850,min_height),resize=resize)

    def size_columns(self):
        px=self.display.px
        for i,(minimum,weight) in enumerate(((184,0),(320,3),(275,2))):
            self.panes.columnconfigure(i,minsize=px(minimum),weight=weight)
        self.tree.column("#0",width=px(160),minwidth=px(112))
        for col,width,minimum in (("#0",190,95),("purpose",180,85),("kind",91,91)):
            self.list.column(col,width=px(width),minwidth=px(minimum),stretch=col!="kind")

    def style(self):
        px=self.display.px
        density=float(self.root.tk.call("tk","scaling"))
        roles={"body":(10,False),"small":(9,False),"caption":(9,True),"section":(12,True),
               "title":(16,True),"brand":(17,True),"table":(10,True)}
        if not hasattr(self,"fonts"):
            self.fonts={key:font.Font(root=self.root,family="Microsoft YaHei UI") for key in roles}
        for key,(size,bold) in roles.items():
            self.fonts[key].configure(size=-round(size*density),weight="bold" if bold else "normal")
        f=self.fonts
        s = ttk.Style(self.root)
        s.theme_use("clam")
        s.configure(".", background=BG, foreground=TEXT, font=f["body"])
        s.configure("TButton", background=PANEL, foreground=TEXT, bordercolor=LINE, padding=(px(12), px(9)),
                    focuscolor=ACCENT, lightcolor=PANEL, darkcolor=PANEL, relief="flat", borderwidth=1)
        s.map("TButton", background=[("pressed",SELECT),("active", SOFT), ("disabled", BG)],
              foreground=[("disabled", "#768494")],bordercolor=[("focus",ACCENT)])
        s.configure("Primary.TButton", background=ACCENT, foreground="#ffffff", bordercolor=ACCENT,
                    lightcolor=ACCENT,darkcolor=ACCENT)
        s.map("Primary.TButton", background=[("pressed",INK),("active", "#066656"), ("disabled", RAIL)],
              foreground=[("disabled",MUTED),("!disabled","#ffffff")],bordercolor=[("focus",TEXT)])
        s.configure("Quiet.TButton",background=PANEL,bordercolor=PANEL,padding=(px(8),px(7)))
        s.configure("Danger.TButton",foreground="#a43742")
        for item in ("TEntry", "TCombobox"):
            s.configure(item, fieldbackground=PANEL, foreground=TEXT, insertcolor=TEXT, bordercolor=LINE,
                        padding=(px(10),px(7)))
            s.map(item, fieldbackground=[("readonly", PANEL)], foreground=[("readonly", TEXT)],
                  bordercolor=[("focus", ACCENT)])
        s.configure("Search.TEntry",fieldbackground=BG,padding=(px(12),px(8)),bordercolor=LINE)
        s.configure("Treeview", background=PANEL, fieldbackground=PANEL, foreground=TEXT,
                    rowheight=max(px(40),f["body"].metrics("linespace")+px(12)),
                    borderwidth=0, relief="flat", bordercolor=PANEL)
        s.configure("Treeview.Heading", background=BG, foreground=MUTED, padding=(px(8),px(9)),
                    borderwidth=0, relief="flat", font=f["caption"])
        s.map("Treeview.Heading",background=[("active",RAIL)])
        s.map("Treeview", background=[("selected", SELECT)], foreground=[("selected", INK)])
        s.configure("Rail.Treeview",background=RAIL,fieldbackground=RAIL,
                    rowheight=max(px(36),f["body"].metrics("linespace")+px(10)),bordercolor=RAIL,indent=px(18))
        s.configure("Rail.TFrame",background=RAIL)
        s.configure("RailNav.TButton",background=RAIL,bordercolor=RAIL,lightcolor=RAIL,
                    darkcolor=RAIL,anchor="w",padding=(px(10),px(9)),font=f["caption"])
        s.map("RailNav.TButton",
              background=[("pressed",SELECT),("selected",SELECT),("active",LINE)],
              foreground=[("selected",INK)],
              bordercolor=[("focus",ACCENT),("selected",SELECT)])
        s.configure("Panel.TFrame",background=PANEL)
        s.configure("Panel.TLabel",background=PANEL)
        s.configure("PanelMuted.TLabel",background=PANEL,foreground=MUTED,font=f["small"])
        s.configure("RailHeading.TLabel",background=RAIL,foreground=MUTED,font=f["caption"])
        s.configure("Section.TLabel",background=PANEL,foreground=ACCENT,font=f["caption"])
        s.configure("PanelTitle.TLabel",background=PANEL,foreground=TEXT,font=f["title"])
        s.configure("Brand.TLabel",background=PANEL,foreground=TEXT,font=f["brand"])
        s.configure("Count.TLabel",background=BG,foreground=MUTED,font=f["caption"],padding=(px(8),px(4)))
        s.configure("Vertical.TScrollbar",background=LINE,troughcolor=PANEL,bordercolor=PANEL,arrowsize=px(11),gripcount=0)
        s.configure("Horizontal.TProgressbar", background=ACCENT, troughcolor=PANEL)
        s.configure("Muted.TLabel", foreground=MUTED)
        s.configure("Title.TLabel", font=f["title"])
        s.configure("Detail.TLabel", font=f["section"])

    def decorate(self, widget, icon):
        if icon in self.icons:
            widget.configure(image=self.icons[icon],compound="left")
        return widget

    def glyph(self, parent, icon, bg=PANEL):
        return tk.Label(parent,image=self.icons.get(icon),background=bg,borderwidth=0,highlightthickness=0)

    def wrap_buttons(self, frame, buttons):
        for button in buttons:
            button.configure(width=0)
        layout=()
        def arrange(_event=None):
            nonlocal layout
            if not frame.winfo_exists():
                return
            width=max(frame.winfo_width(),max(b.winfo_reqwidth() for b in buttons))
            x=y=row_height=0
            slots=[]
            for button in buttons:
                w,h=button.winfo_reqwidth(),button.winfo_reqheight()
                if x and x+w>width:
                    x=0
                    y+=row_height+5
                    row_height=0
                slots.append((x,y,w,h))
                x+=w+6
                row_height=max(row_height,h)
            if tuple(slots)!=layout:
                layout=tuple(slots)
                for button,(x,y,_,_) in zip(buttons,layout):
                    button.place(x=x,y=y)
                frame.configure(height=y+row_height)
        frame.bind("<Configure>",arrange)
        arrange()
        return arrange

    def build(self):
        px=self.display.px
        top = ttk.Frame(self.root, style="Panel.TFrame",padding=tuple(map(px,(22,12,22,12))))
        top.pack(fill="x")
        self.glyph(top,"mark").pack(side="left",padx=(0,px(9)))
        ttk.Label(top, text="AI兵器谱", style="Brand.TLabel").pack(side="left", padx=(0,px(24)))
        self.more_button = ttk.Button(top, text="设置…",width=0,command=lambda:self.popup(self.more_button,self.more_menu))
        self.more_button.pack(side="right")
        self.catalog_header = ttk.Frame(top,style="Panel.TFrame")
        self.catalog_header.pack(side="left",fill="x",expand=True,padx=(0,px(8)))
        self.query = tk.StringVar()
        self.search = ttk.Entry(self.catalog_header, textvariable=self.query, width=8,style="Search.TEntry")
        self.query.trace_add("write", self.search_changed)
        self.add_button = ttk.Button(self.catalog_header, text="添加…",width=0,command=lambda:self.popup(self.add_button,self.add_menu))
        self.add_button.pack(side="right")
        self.clear_search=ttk.Button(self.catalog_header,text="清除",width=0,style="Quiet.TButton",command=self.clear_query)
        self.clear_search.pack(side="right",padx=(5,12))
        self.clear_search.state(["disabled"])
        self.glyph(self.catalog_header,"search").pack(side="left",padx=(0,6))
        ttk.Label(self.catalog_header,text="搜索目录",style="PanelMuted.TLabel").pack(side="left",padx=(0,7))
        self.search.pack(side="left",fill="x",expand=True)
        self.decorate(self.add_button,"add")
        self.decorate(self.more_button,"settings")
        self.add_menu = tk.Menu(self.root, tearoff=False)
        for kind, name in SINGULAR.items():
            if kind!="bundle":
                self.add_menu.add_command(label=name, command=lambda k=kind:self.editor(k))
        self.more_menu = tk.Menu(self.root, tearoff=False)
        self.more_menu.add_command(label="AI 设置", command=self.ai_settings)
        self.more_menu.add_command(label="补齐中文…", command=self.translate_catalog)
        self.more_menu.add_command(label="管理导入目录…", command=self.manage_roots)
        self.more_menu.add_command(label="继续审核草稿…", command=self.resume_import_review)
        self.more_menu.add_separator()
        self.more_menu.add_command(label="导出备份…", command=self.export)
        self.more_menu.add_command(label="关于 AI兵器谱", command=self.about)
        self.more_menu.add_command(label="恢复备份…", command=self.restore)
        panes = self.panes = tk.Frame(self.root,background=LINE)
        panes.pack(fill="both", expand=True, padx=px(22),pady=(px(10),0))
        panes.grid_propagate(False)
        panes.rowconfigure(1,weight=1)
        toolbar_band = ttk.Frame(panes,padding=tuple(map(px,(15,9,14,9))))
        toolbar_band.grid(row=0,column=1,columnspan=2,sticky="ew",pady=(0,1))
        toolbar = ttk.Frame(toolbar_band)
        toolbar.pack(fill="x")
        self.folder_button = ttk.Button(toolbar,text="导入目录…",style="Primary.TButton",command=self.folder_import_dialog)
        self.scan_button = ttk.Button(toolbar,text="扫描本机 Skills",command=self.scan)
        self.ai_button = ttk.Button(toolbar, text="文件或文字识别…", command=lambda:self.folder_import_dialog(files=True))
        self.history_button = ttk.Button(toolbar, text="导入记录", command=self.show_history)
        self.translation_button=ttk.Button(toolbar,text="补齐中文…",command=self.translate_catalog)
        controls=((self.folder_button,"folder"),(self.scan_button,"scan"),(self.ai_button,"ai"),
                  (self.history_button,"history"))
        self.arrange_toolbar=self.wrap_buttons(toolbar,tuple(self.decorate(button,icon) for button,icon in controls))

        left=ttk.Frame(panes,style="Rail.TFrame",padding=tuple(map(px,(10,18,7,9))))
        middle=ttk.Frame(panes,style="Panel.TFrame",padding=tuple(map(px,(15,16,15,10))))
        right=ttk.Frame(panes,style="Panel.TFrame",padding=tuple(map(px,(16,16,14,10))))
        left.grid(row=0,column=0,rowspan=2,sticky="nsew",padx=(0,1))
        middle.grid(row=1,column=1,sticky="nsew",padx=(0,1))
        right.grid(row=1,column=2,sticky="nsew")
        self.catalog_panes=(toolbar_band,middle,right)
        self.page="catalog"
        self.recommendation=None
        self.catalog_button=self.decorate(ttk.Button(left,text="工具目录",style="RailNav.TButton",
                                                     command=self.show_catalog),"all")
        self.catalog_button.state(["selected"])
        self.recommend_button=self.decorate(ttk.Button(left,text="需求助手",style="RailNav.TButton",
                                                       command=self.recommend),"ai")
        for button in (self.catalog_button,self.recommend_button):
            button.pack(fill="x",pady=(0,px(4)))
        self.categories=ttk.Frame(left,style="Rail.TFrame")
        self.categories.pack(fill="both",expand=True,pady=(px(15),0))
        ttk.Separator(self.categories).pack(fill="x",pady=(0,px(14)))
        ttk.Label(self.categories, text="分类目录", style="RailHeading.TLabel").pack(anchor="w", padx=px(7),pady=(0,px(8)))
        self.tree = ttk.Treeview(self.categories, show="tree", selectmode="browse",style="Rail.Treeview")
        self.tree.column("#0", width=156, minwidth=115)
        self.scrolled(self.categories, self.tree)
        self.tree.bind("<<TreeviewSelect>>", self.tree_changed)
        self.tree.bind("<Button-3>", self.category_menu)
        self.tree.bind("<Shift-F10>", self.category_menu)
        heading = ttk.Frame(middle,style="Panel.TFrame")
        heading.pack(fill="x", pady=(0, 8))
        self.heading = ttk.Label(heading, text="全部条目", style="PanelTitle.TLabel")
        self.heading.pack(side="left", fill="x", expand=True)
        self.result_count=ttk.Label(heading,text="",style="Count.TLabel")
        self.result_count.pack(side="right",padx=(8,0))
        self.filter = tk.StringVar(value="全部")
        self.facet = ttk.Combobox(middle, values=["全部", *core.LABELS.values()], textvariable=self.filter, state="readonly", width=10)
        self.facet.bind("<<ComboboxSelected>>", lambda _e:self.render())
        list_frame = ttk.Frame(middle,style="Panel.TFrame")
        list_frame.pack(fill="both",expand=True)
        self.table_frame = ttk.Frame(list_frame)
        self.list = ttk.Treeview(self.table_frame, columns=("name","purpose","kind"), displaycolumns=("purpose","kind"),show="tree headings", selectmode="browse")
        self.list.heading("#0", text="名称")
        self.list.heading("purpose", text="用途或选择理由")
        self.list.heading("kind", text="类型")
        self.list.column("#0", width=156, minwidth=85)
        self.list.column("purpose", width=168, minwidth=75)
        self.list.column("kind", width=89, minwidth=89, stretch=False)
        self.list.configure(takefocus=True)
        list_x = ttk.Scrollbar(self.table_frame, orient="horizontal", command=self.list.xview)
        list_x.pack(side="bottom", fill="x")
        self.list.configure(xscrollcommand=list_x.set)
        self.list.bind("<Shift-MouseWheel>", self.scroll_catalog_sideways)
        self.scrolled(self.table_frame, self.list)
        self.table_frame.pack(fill="both",expand=True)
        self.empty_panel=tk.Frame(list_frame,background=PANEL,highlightbackground=LINE,highlightcolor=LINE,highlightthickness=1)
        self.empty = ttk.Frame(self.empty_panel,style="Panel.TFrame",padding=(12, 9))
        self.empty.pack(fill="both",expand=True)
        self.empty_label = ttk.Label(self.empty, style="PanelTitle.TLabel",font=self.fonts["section"])
        self.empty_label.pack(anchor="w", pady=(0,6))
        self.empty_actions = ttk.Frame(self.empty,style="Panel.TFrame")
        self.empty_actions.pack(fill="x")
        self.clear_empty=ttk.Button(self.empty_actions,text="清除搜索和筛选",width=0,command=self.clear_query)
        self.scan_empty=ttk.Button(self.empty_actions,text="扫描本机 Skills",width=0,style="Primary.TButton",command=self.scan)
        self.folder_empty=ttk.Button(self.empty_actions,text="导入目录…",width=0,style="Primary.TButton",command=self.folder_import_dialog)
        self.compare_bar=ttk.Frame(middle,style="Panel.TFrame")
        self.list_frame=list_frame
        self.compare_button=ttk.Button(self.compare_bar,text="加入对比",padding=(6,5),command=self.toggle_compare)
        self.decorate(self.compare_button,"compare")
        self.compare_open=ttk.Button(self.compare_bar,text="对比 (0/2)",padding=(6,5),command=self.compare)
        self.compare_clear=ttk.Button(self.compare_bar,text="清空",padding=(6,5),command=self.clear_comparison)
        self.arrange_compare=self.wrap_buttons(self.compare_bar,(self.compare_button,self.compare_open,self.compare_clear))
        self.list.bind("<<TreeviewSelect>>", self.item_changed)
        self.list.bind("<Double-1>", lambda e:self.detail.focus_set())
        self.detail_kind=ttk.Label(right,text="详情",style="Section.TLabel")
        self.detail_kind.pack(anchor="w",pady=(0,6))
        self.detail_name = ttk.Label(right,text="条目详情",style="PanelTitle.TLabel")
        self.detail_name.pack(anchor="w", fill="x", pady=(0, 8))
        self.detail_title_font=self.fonts["title"]
        self.detail_title="条目详情"
        self.detail_name.bind("<Configure>",lambda _event:self.fit_detail_title())
        self.bundle_actions=ttk.Frame(right,style="Panel.TFrame")
        self.bundle_status=ttk.Label(self.bundle_actions,style="PanelMuted.TLabel")
        self.bundle_status.pack(anchor="w",pady=(0,6))
        bundle_buttons=ttk.Frame(self.bundle_actions,style="Panel.TFrame")
        bundle_buttons.pack(fill="x")
        self.bundle_ai=self.decorate(ttk.Button(bundle_buttons,text="AI 整理",style="Primary.TButton",
                                                command=lambda:self.review_bundle(self.selected)),"scan")
        self.bundle_members_button=ttk.Button(bundle_buttons,text="查看成员",command=self.show_links)
        self.wrap_buttons(bundle_buttons,(self.bundle_ai,self.bundle_members_button))
        actions = ttk.Frame(right,style="Panel.TFrame")
        actions.pack(side="bottom", fill="x", pady=(8, 0))
        self.open_button = ttk.Button(actions, text="打开", command=self.open_item, padding=(7,7))
        self.copy_button = ttk.Button(actions, text="复制", command=self.copy_item, padding=(7,7))
        self.edit_button = ttk.Button(actions, text="编辑", command=self.edit_item, padding=(7,7))
        self.delete_button = ttk.Button(actions, text="删除", style="Danger.TButton",command=self.delete_item, padding=(7,7))
        self.links_button = ttk.Button(actions,text="关联…",command=self.show_links,padding=(7,7))
        self.back_button = ttk.Button(actions, text="返回", command=self.back, padding=(7,7))
        detail_controls=(self.open_button,self.copy_button,self.edit_button,self.delete_button,self.links_button,self.back_button)
        for button,icon in zip(detail_controls,("open","copy","edit","delete","links","back")):
            self.decorate(button,icon)
        self.arrange_detail=self.wrap_buttons(actions,detail_controls)
        self.detail_box=ttk.Frame(right,style="Panel.TFrame")
        self.project_ai=ttk.Button(right,text="AI 补全项目…",width=0,command=self.enrich_project)
        self.project_test=ttk.Button(right,text="记录启动实测…",width=0,command=self.record_launch_test)
        self.detail_box.pack(fill="both",expand=True)
        self.detail=self.text_widget(self.detail_box,15,border=0)
        self.detail.configure(padx=0,pady=px(7))
        self.detail.tag_configure("field",font=self.fonts["caption"],foreground=MUTED)
        self.detail.tag_configure("breadcrumb",font=self.fonts["small"],foreground=MUTED)
        self.scrolled(self.detail_box,self.detail)
        self.status = tk.StringVar(value="就绪")
        bottom = ttk.Frame(self.root, padding=(16, 5, 16, 10))
        bottom.pack(side="bottom",fill="x",before=panes)
        self.receipt_button=ttk.Button(bottom,text="查看本批记录",width=0,command=self.show_history)
        self.progress = ttk.Progressbar(bottom, mode="indeterminate", length=105)
        status_label=ttk.Label(bottom,textvariable=self.status,style="Muted.TLabel")
        status_label.pack(side="left",fill="x",expand=True)
        self.status_label=status_label
        self.size_columns()
        self.root.bind("<Control-f>", self.focus_search)
        self.root.bind("<Escape>", self.escape_main)

    def recommend(self):
        if self.page == "assistant":
            return
        if self.recommendation is None:
            self.recommendation = Recommendation(self, self.panes)
        self.page = "assistant"
        self.catalog_button.state(["!selected"])
        self.recommend_button.state(["selected"])
        self.catalog_header.pack_forget()
        self.categories.pack_forget()
        for pane in self.catalog_panes:
            pane.grid_remove()
        self.recommendation.frame.grid(row=0,column=1,rowspan=2,columnspan=2,sticky="nsew")
        self.recommendation.activate()

    def show_catalog(self):
        if self.page == "catalog":
            return
        self.page = "catalog"
        self.recommendation.frame.grid_remove()
        self.catalog_button.state(["selected"])
        self.recommend_button.state(["!selected"])
        self.catalog_header.pack(side="left",fill="x",expand=True,padx=(0,self.display.px(8)))
        self.categories.pack(fill="both",expand=True,pady=(self.display.px(15),0))
        for pane in self.catalog_panes:
            pane.grid()
        self.catalog_button.focus_set()

    def focus_search(self,event):
        if event.widget.winfo_toplevel() == self.root:
            self.show_catalog()
            self.search.focus_set()
            return "break"

    def escape_main(self,event):
        if event.widget.winfo_toplevel() == self.root and self.page == "catalog":
            self.clear_query()

    def clear_query(self):
        self.filter.set("全部")
        self.query.set("")
        self.render()
        self.search.focus_set()

    def popup(self, control, menu):
        menu.tk_popup(control.winfo_rootx(), control.winfo_rooty()+control.winfo_height())

    def scrolled(self, frame, widget):
        scroll = ttk.Scrollbar(frame, orient="vertical", command=widget.yview)
        widget.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        widget.pack(side="left", fill="both", expand=True)

    def text_widget(self, frame, height=6, *, border=1):
        return tk.Text(frame, height=height, wrap="word", background=PANEL, foreground=TEXT, insertbackground=TEXT,
                       selectbackground=SELECT, selectforeground=TEXT,relief="flat", highlightthickness=border,
                       highlightbackground=LINE, highlightcolor=ACCENT, padx=self.display.px(9), pady=self.display.px(7),
                       font=self.fonts["body"], spacing2=self.display.px(2), undo=True, width=24)

    def index(self):
        self.by_id = {r["id"]:r for r in self.state["records"]}
        self.sorted = sorted(self.by_id.values(), key=lambda r:r["name"].casefold())
        self.search_index = SearchIndex(self.sorted)
        self.related={}
        for r in self.sorted:
            for ref in r.get("refs",[]):
                if ref["id"]:
                    self.related.setdefault(ref["id"],[]).append(r)

    def refresh_tree(self):
        prior = self.tree.selection()
        opened = [key for key in getattr(self,"nodes",{}) if self.tree.exists(key) and self.tree.item(key,"open")]
        self.tree.delete(*self.tree.get_children())
        self.nodes, counts = {"all":("",())}, {}
        self.tree.insert("", "end", "all", text="全部条目",image=self.icons.get("all",""))
        for kind, name in core.LABELS.items():
            self.nodes[kind]=(kind,())
            count = sum(r["type"]==kind for r in self.sorted)
            self.tree.insert("", "end", kind, text=f"{name}  ·  {count}",image=self.icons.get(TYPE_ICONS[kind],""))
        for r in self.sorted:
            k = r["type"]
            if k not in core.KINDS:
                continue
            path = r["category"] or ["待分类"]
            for i, part in enumerate(path):
                kid = "cat:"+json.dumps([k,*path[:i+1]],ensure_ascii=False)
                counts[kid] = counts.get(kid,0)+1
                if kid not in self.nodes:
                    self.tree.insert(k,"end",kid,text=part,image=self.icons.get("folder",""))
                    self.nodes[kid]=(r["type"],tuple(path[:i+1]))
                k = kid
        for key, count in counts.items():
            self.tree.item(key,text=f"{self.nodes[key][1][-1]}  ·  {count}")
        for key in opened:
            if key in self.nodes:
                self.tree.item(key,open=True)
        self.tree.selection_set(prior[0] if prior and prior[0] in self.nodes else "all")

    def search_changed(self, *_):
        if hasattr(self, "_search_job"):
            self.root.after_cancel(self._search_job)
        self._search_job = self.root.after(90, self.render)

    def tree_changed(self, _event=None):
        self.render()

    def category_menu(self,event):
        if self.running:
            return "break"
        keyboard=event.keysym=="F10"
        node=self.tree.focus() if keyboard else self.tree.identify_row(event.y)
        kind,path=self.nodes.get(node,("",()))
        if not path:
            return "break"
        self.tree.focus(node)
        self.tree.selection_set(node)
        menu=tk.Menu(self.tree,tearoff=False)
        if path==("待分类",):
            menu.add_command(label="AI 分析…",command=lambda:self.analyze_category(kind))
        else:
            menu.add_command(label="重命名…",command=lambda:self.change_category(kind,path,True))
            menu.add_command(label="删除分类…",command=lambda:self.change_category(kind,path,False))
        bounds=self.tree.bbox(node)
        x,y=(self.tree.winfo_rootx()+bounds[0]+12,self.tree.winfo_rooty()+bounds[1]+bounds[3]) if keyboard and bounds else (event.x_root,event.y_root)
        try:
            menu.tk_popup(x,y)
        finally:
            menu.grab_release()
        return "break"

    def change_category(self,kind,path,rename):
        if self.running:
            return
        matches=[row for row in self.state["records"] if row["type"]==kind and tuple(row["category"][:len(path)])==path]
        replacement=[]
        if rename:
            name=simpledialog.askstring("重命名分类","输入新的分类名称：",initialvalue=path[-1],parent=self.root)
            if name is None or name.strip()==path[-1]:
                return
            name=name.strip()
            siblings={core.norm(p[-1]) for k,p in self.nodes.values() if k==kind and p and p!=path and p[:-1]==path[:-1]}
            if not name or len(name)>60 or re.search(r"[/＞>]",name) or core.norm(name) in siblings|{core.norm("待分类")}:
                messagebox.showerror("无法重命名","名称不可为空、超过 60 字或包含分类分隔符，也不能与同级分类或「待分类」重名。",parent=self.root)
                return
            replacement=[*path[:-1],name]
        elif not messagebox.askyesno("删除分类",f"删除「{' / '.join(path)}」及其子分类？{len(matches)} 条记录将移至「待分类」。",parent=self.root):
            return
        ids={r["id"] for r in matches}
        rows=[{**r,"category":replacement+r["category"][len(path):] if rename else []}
              if r["id"] in ids else r for r in self.state["records"]]
        if self.try_save(rows,"已重命名分类" if rename else "分类已删除，条目已移至待分类"):
            target=replacement if rename else ["待分类"]
            node="cat:"+json.dumps([kind,*target],ensure_ascii=False)
            if self.tree.exists(node):
                self.tree.selection_set(node)
                self.tree.focus(node)
                self.tree.see(node)

    def analyze_category(self,kind):
        if self.running:
            return
        batch=[r for r in self.sorted if r["type"]==kind and r["category"] in ([],["待分类"])]
        if not batch:
            return
        config=self.settings.get("ai",{})
        if not all(config.get(k) for k in ("base","model")):
            self.ai_settings(lambda:self.analyze_category(kind))
            return
        if not messagebox.askyesno("AI 分析",f"向已配置的 AI 服务发送 {len(batch)} 条记录的名称、描述和用途？",parent=self.root):
            return
        try:
            key=core.unseal_key(config.get("key",""))
        except (ValueError,OSError) as exc:
            messagebox.showerror("无法读取 API Key",str(exc),parent=self.root)
            return
        def run():
            result={}
            for offset in range(0,len(batch),20):
                result.update(core.suggest_classification(config,key,batch[offset:offset+20]))
            return result
        self.background("正在分析待分类条目…",run,lambda result:self.review_classification(batch,result))

    def review_classification(self,batch,suggestions):
        if not suggestions:
            messagebox.showinfo("AI 分析","没有得到可用的分类建议。",parent=self.root)
            return
        win,body=self.dialog("审核 AI 分类建议")
        self.display.size(win,820,500,(640,390))
        ttk.Label(body,text="勾选要应用的用途和分类。推荐类型供参考，原条目类型保留。",wraplength=600).pack(anchor="w",pady=(0,8))
        footer=ttk.Frame(body)
        footer.pack(side="bottom",fill="x",pady=(8,0))
        preview=self.text_widget(body,5)
        preview.pack(side="bottom",fill="x",pady=(8,0))
        frame=ttk.Frame(body)
        frame.pack(fill="both",expand=True)
        table=ttk.Treeview(frame,columns=("use","name","type","category"),show="headings",selectmode="browse")
        for col,title,width in (("use","应用",65),("name","名称",200),("type","推荐类型",105),("category","推荐分类",220)):
            table.heading(col,text=title)
            table.column(col,width=width,stretch=col in ("name","category"))
        self.scrolled(frame,table)
        checked=set()
        items={r["id"]:r for r in batch if r["id"] in suggestions}
        for iid,row in items.items():
            s=suggestions[iid]
            table.insert("","end",iid,values=("☐",row["name"],core.LABELS.get(s.get("type"),"—")," / ".join(s.get("category",[])) or "—"))
        def show(_event=None):
            s=suggestions.get(table.focus(),{})
            preview.configure(state="normal")
            preview.delete("1.0","end")
            preview.insert("1.0",s.get("summary_zh","未提供用途建议"))
            preview.configure(state="disabled")
        def toggle(iid):
            if iid and bool({"category","summary_zh"} & suggestions[iid].keys()):
                checked.symmetric_difference_update({iid})
                table.set(iid,"use","☑" if iid in checked else "☐")
                apply_button.state(["!disabled" if checked else "disabled"])
        def click(event):
            if table.identify_column(event.x)=="#1":
                toggle(table.identify_row(event.y))
        def save():
            rows=[]
            for row in self.state["records"]:
                iid=row["id"]
                if iid in checked and row==items[iid]:
                    row={**row,**{k:v for k,v in suggestions[iid].items() if k=="category" or k=="summary_zh"}}
                rows.append(row)
            if self.try_save(rows,"已应用所选分类建议"):
                win.destroy()
        ttk.Button(footer,text="取消",command=win.destroy).pack(side="right")
        apply_button=ttk.Button(footer,text="应用所选建议",command=save,style="Primary.TButton")
        apply_button.state(["disabled"])
        apply_button.pack(side="right",padx=8)
        table.bind("<<TreeviewSelect>>",show)
        table.bind("<Button-1>",click)
        table.bind("<space>",lambda _e:toggle(table.focus()))
        first=next(iter(items))
        table.focus(first)
        table.selection_set(first)
        table.focus_set()
        show()

    def render(self):
        self.list.delete(*self.list.get_children())
        active = self.tree.selection()
        k, path = self.nodes.get(active[0] if active else "all",("",()))
        filter_kind = next((kind for kind,name in core.LABELS.items() if name==self.filter.get()),"")
        query = self.query.get().strip()
        ranked = {}
        if query:
            hits=self.search_index.search(query,filter_kind)
            chosen=[hit.record for hit in hits]
            ranked={hit.record["id"]:hit for hit in hits}
            if not self.facet.winfo_manager():
                self.facet.pack(fill="x",after=self.heading.master,pady=(0,7))
            name = "搜索结果"
        else:
            self.facet.pack_forget()
            self.filter.set("全部")
            chosen = [r for r in self.sorted if (not k or r["type"]==k) and
                      (not path or tuple(r.get("category") or ["待分类"])[:len(path)]==path)]
            name = path[-1] if path else core.LABELS.get(k,"全部条目")
        if chosen:
            def keys(row):
                source,description=row.get("source",""),row.get("summary","")
                if source:
                    yield ("source",os.path.normcase(os.path.normpath(source)))
                if description.strip():
                    yield ("description",core.norm(row["name"])," ".join(description.split()).casefold())
            visible=[]
            preferred=next((r for r in chosen if r["id"]==self.selected and r["type"]=="skill"),None)
            preferred_keys=set(keys(preferred)) if preferred else set()
            seen=set()
            for row in chosen:
                if row["type"]=="skill":
                    fingerprint=set(keys(row))
                    if row is not preferred and fingerprint & (seen | preferred_keys):
                        continue
                    seen.update(fingerprint)
                visible.append(row)
            chosen=visible
        self.heading.configure(text=name)
        self.result_count.configure(text=f"{len(chosen)} 项")
        self.clear_search.state(["!disabled" if query else "disabled"])
        self.hits=ranked
        for i,r in enumerate(chosen):
            hit=ranked.get(r["id"])
            role=hit.badge if hit else ""
            purpose=(hit.reason if hit else "") or self.purpose(r)
            label=r["name"]+(f"  ·  {role}" if role else "")
            self.list.insert("","end",r["id"],text=label,image=self.icons.get(TYPE_ICONS[r["type"]],""),
                             values=(label,purpose.replace("\n"," "),core.LABELS[r["type"]]),tags=("alt",) if i%2 else ())
        self.list.tag_configure("alt",background="#f7f9fa")
        if self.selected and self.list.exists(self.selected):
            self.list.selection_set(self.selected)
            self.list.see(self.selected)
        else:
            self.selected=None
        if chosen:
            self.empty_panel.pack_forget()
            if not self.compare_bar.winfo_manager():
                self.compare_bar.pack(side="bottom",fill="x",before=self.list_frame,pady=(8,0))
            if not self.table_frame.winfo_manager():
                self.table_frame.pack(fill="both",expand=True)
        else:
            self.compare_bar.pack_forget()
            self.empty_label.configure(text="没有匹配的条目" if query else "目录还是空的" if not self.sorted else "此分类暂无条目")
            for control in (self.clear_empty,self.scan_empty,self.folder_empty):
                control.pack_forget()
            for control in ([self.clear_empty] if query else [self.folder_empty] if not self.sorted else []):
                control.pack(anchor="w",pady=(0,5))
            self.table_frame.pack_forget()
            if not self.empty_panel.winfo_manager():
                self.empty_panel.pack(fill="both",expand=True)
        self.show_detail()

    def item_changed(self, _event=None):
        iid = self.list.selection()
        if iid:
            self.selected = iid[0]
            self.show_detail()

    def scroll_catalog_sideways(self,event):
        if event.delta:
            self.list.xview_scroll(-3 if event.delta>0 else 3,"units")
        return "break"

    def fit_detail_title(self):
        width=self.detail_name.winfo_width()
        title=self.detail_title
        measure=self.detail_title_font.measure
        if width>1 and measure(title)>width:
            low,high=0,len(title)
            while low<high:
                middle=(low+high+1)//2
                if measure(title[:middle]+"…")<=width:
                    low=middle
                else:
                    high=middle-1
            title=title[:low]+"…"
        self.detail_name.configure(text=title)

    def show_detail(self):
        r = self.by_id.get(self.selected)
        self.detail_title=r["name"] if r else "条目详情"
        self.detail_kind.configure(text=core.LABELS[r["type"]] if r else "详情")
        self.fit_detail_title()
        if r and r["type"]=="bundle":
            members,pending=self.bundle_members(r["id"])
            self.bundle_status.configure(text=f"{len(members)} 个 Skills · {len(pending)} 个待整理")
            self.bundle_actions.pack(side="top",fill="x",before=self.detail_box,pady=(0,8))
            self.bundle_ai.state(["!disabled" if pending and not self.running else "disabled"])
        else:
            self.bundle_actions.pack_forget()
        if r and r["type"]=="project":
            self.project_ai.pack(anchor="w",before=self.detail_box,pady=(0,8))
            if r.get("launch_options"):
                self.project_test.pack(anchor="w",before=self.detail_box,pady=(0,8))
            else:
                self.project_test.pack_forget()
        else:
            self.project_ai.pack_forget()
            self.project_test.pack_forget()
        self.detail.configure(state="normal")
        self.detail.delete("1.0","end")
        workflow=bool(r and r["type"]=="workflow")
        copy_label="复制调用指令" if workflow else "复制"
        if self.copy_button.cget("text")!=copy_label:
            self.copy_button.configure(text=copy_label)
            self.arrange_detail()
        for b, ok in [(self.open_button,bool(r and (r.get("url") or r.get("source")))),
                      (self.copy_button,bool(r and (workflow or r.get("content") or r.get("url")))),(self.edit_button,bool(r)),(self.delete_button,bool(r))]:
            b.state(["!disabled" if ok else "disabled"])
        self.back_button.state(["!disabled" if self.navigation else "disabled"])
        self.links_button.state(["!disabled" if r and (any(ref["id"] for ref in r.get("refs",[])) or self.related.get(r["id"])) else "disabled"])
        if r:
            path = [core.LABELS[r["type"]],*(r.get("category") or (["待分类"] if r["type"] in core.KINDS else []))]
            if self.detail_title!=self.detail_name.cget("text"):
                self.detail.insert("end",r["name"]+"\n","breadcrumb")
            self.detail.insert("end"," › ".join(path)+"\n\n","breadcrumb")
            lines = ["用途\n"+self.purpose(r)]
            if r.get("type")=="project" and not r.get("url"):
                lines.append("访问地址\n待补充")
            if r.get("summary") and (r["type"]=="project" or not core.has_chinese(r["summary"])):
                lines.append(("项目描述" if r["type"]=="project" else "用途原文")+"\n"+r["summary"])
            hit=self.hits.get(r["id"])
            if hit and hit.badge:
                lines.append(f"选择理由 · {hit.badge}\n"+(hit.reason or "尚未填写选择理由"))
            for f in ("location","source","url","startup","author","release","keywords","content","verification"):
                if f=="startup" and r.get("launch_options"):
                    continue
                if r.get(f):
                    label=("文档默认访问地址" if f=="url" and any(o["url"]==r[f] for o in r.get("launch_options",[]))
                           else "启动说明（未验证）" if f=="startup" else FIELD_NAMES[f])
                    lines.append(label+"\n"+r[f])
            if r.get("launch_options"):
                for i,option in enumerate(r["launch_options"],1):
                    status={"untested":"待实测","passed":"实测通过","failed":"实测失败"}[option["status"]]
                    lines.append(f"启动方案 {i} · {option['name']} · {status}\n"+option["command"]
                                 +(("\n依据："+option["evidence"]) if option["evidence"] else "")
                                 +(("\n实测："+option["tested_at"]+" · "+option["result"]) if option["tested_at"] else ""))
            for section in lines:
                label,_,value=section.partition("\n")
                self.detail.insert("end",label+"\n","field")
                self.detail.insert("end",value+"\n\n")
            if "refs" in r:
                self.detail.insert("end",{"bundle":"套装成员","workflow":"流程步骤","task":"任务推荐"}[r["type"]]+"\n")
                preview=8 if r["type"]=="bundle" else 300
                for i, ref in enumerate(r["refs"][:preview]):
                    heading = str(i+1)+". " if r["type"]=="workflow" else ("首选 · " if i==0 else "备选 · ") if r["type"]=="task" else ""
                    if ref["id"]:
                        if ref.get("title"):
                            heading += ref["title"]+" · "
                        self.detail_link(ref["id"],heading)
                    else:
                        self.detail.insert("end",heading+ref["title"]+"\n")
                    if ref.get("note") or ref.get("note_zh"):
                        text=(ref.get("note_zh") or ref.get("note","")) if r["type"]=="workflow" else core.localized_text(ref.get("note",""),ref.get("note_zh",""),reason=True)
                        self.detail.insert("end","    "+text+"\n")
                if len(r["refs"])>preview:
                    self.detail.insert("end",f"… 共 {len(r['refs'])} 条\n")
            related = self.related.get(r["id"],[])
            if related:
                self.detail.insert("end","\n收录于\n")
                for x in related:
                    self.detail_link(x["id"],"")
        else:
            self.detail.insert("end","尚未选择条目","breadcrumb")
        self.detail.configure(state="disabled")
        self.update_compare()

    def purpose(self,row):
        if row["type"]=="bundle" and not (row.get("summary") or row.get("summary_zh")):
            return f"收录 {len(row['refs'])} 个 Skills"
        return core.localized_text(row.get("summary",""),row.get("summary_zh",""))

    def detail_link(self, iid, prefix):
        key = "link_"+iid
        self.detail.insert("end",prefix+self.by_id[iid]["name"]+"\n",key)
        self.detail.tag_configure(key,foreground=ACCENT,underline=True)
        self.detail.tag_bind(key,"<Button-1>",lambda _e: self.follow(iid))

    def focus_record(self, iid):
        if iid not in self.by_id:
            return
        if not self.list.exists(iid):
            self.filter.set("全部")
            self.query.set("")
            self.tree.selection_set(self.by_id[iid]["type"])
            self.selected=iid
            self.render()
        self.selected = iid
        if self.list.exists(iid):
            self.list.selection_set(iid)
            self.list.see(iid)
            self.list.focus(iid)
        self.show_detail()

    def follow(self,iid):
        self.navigation.append((self.query.get(),self.filter.get(),self.tree.selection(),self.selected))
        self.focus_record(iid)

    def back(self):
        if self.navigation:
            query, facet, tree, selected=self.navigation.pop()
            self.query.set(query)
            self.filter.set(facet)
            if tree and self.tree.exists(tree[0]):
                self.tree.selection_set(tree[0])
            self.selected=selected
            self.render()

    def show_links(self):
        r=self.by_id.get(self.selected)
        if not r:
            return
        ids=list(dict.fromkeys([ref["id"] for ref in r.get("refs",[]) if ref["id"]]+[item["id"] for item in self.related.get(r["id"],[])]))
        bundle=r["type"]=="bundle"
        win,body=self.dialog("套装成员" if bundle else "关联条目")
        self.display.size(win,740,510,(525,350))
        query=tk.StringVar(master=win)
        ttk.Label(body,text="搜索成员" if bundle else "搜索关联条目").pack(anchor="w")
        entry=ttk.Entry(body,textvariable=query)
        entry.pack(fill="x",pady=(3,8))
        table=ttk.Frame(body)
        table.pack(fill="both",expand=True)
        tree=ttk.Treeview(table,show="tree headings",columns=("category","purpose"),selectmode="browse",height=8)
        tree.heading("#0",text="名称");tree.column("#0",width=205)
        tree.heading("category",text="分类");tree.column("category",width=145)
        tree.heading("purpose",text="用途");tree.column("purpose",width=320)
        self.scrolled(table,tree)
        def render_members(*_):
            text=core.norm(query.get())
            tree.delete(*tree.get_children())
            for iid in ids:
                linked=self.by_id[iid]
                category=" / ".join(linked.get("category",[])) or "待分类"
                purpose=self.purpose(linked)
                if text and text not in core.norm(" ".join((linked["name"],category,purpose,linked.get("keywords","")))):
                    continue
                tree.insert("","end",iid,text=linked["name"],values=(category,purpose))
            children=tree.get_children()
            if children:
                tree.selection_set(children[0]);tree.focus(children[0])
        def jump(_event=None):
            if tree.selection():
                iid=tree.selection()[0]
                win.destroy()
                self.follow(iid)
        tree.bind("<Return>",jump)
        tree.bind("<Double-1>",jump)
        entry.bind("<Return>",jump)
        ttk.Button(body,text="打开",command=jump,style="Primary.TButton").pack(side="right",pady=(8,0))
        query.trace_add("write",render_members)
        render_members()
        entry.focus_set()

    def update_compare(self):
        self.compared=[iid for iid in self.compared if iid in self.by_id]
        selected=self.by_id.get(self.selected)
        eligible=bool(selected and selected["type"] in core.KINDS)
        same=not self.compared or eligible and selected["type"]==self.by_id[self.compared[0]]["type"]
        self.compare_button.configure(text="移出对比" if self.selected in self.compared else "加入对比")
        self.compare_button.state(["!disabled" if eligible and same and (len(self.compared)<2 or self.selected in self.compared) else "disabled"])
        self.compare_open.configure(text=f"对比 ({len(self.compared)}/2)")
        self.compare_open.state(["!disabled" if len(self.compared)==2 else "disabled"])
        self.compare_clear.state(["!disabled" if self.compared else "disabled"])
        self.arrange_compare()

    def toggle_compare(self):
        if self.selected in self.compared:
            self.compared.remove(self.selected)
            self.comparison_context.pop(self.selected,None)
        elif self.selected and len(self.compared)<2:
            self.compared.append(self.selected)
            if self.selected in self.hits:
                self.comparison_context[self.selected]=self.hits[self.selected]
        self.update_compare()

    def clear_comparison(self):
        self.compared=[]
        self.comparison_context={}
        self.update_compare()

    def compare(self):
        if len(self.compared)==2:
            show_comparison(self,[self.by_id[iid] for iid in self.compared],self.comparison_context)

    def open_item(self):
        row = self.by_id[self.selected]
        if row.get("url"):
            webbrowser.open(row["url"])
        elif row.get("type")=="project" and Path(row["source"]).is_dir():
            os.startfile(row["source"],"explore")
        elif row["type"]=="skill" and (source:=core.skill_source(row,self.data)):
            try:
                subprocess.Popen([str(Path(os.environ["SystemRoot"]) / "System32" / "notepad.exe"), str(source)])
            except (KeyError, OSError):
                messagebox.showerror("无法打开","无法用记事本打开来源文件。",parent=self.root)
        else:
            messagebox.showinfo("来源文件","来源路径不可打开。",parent=self.root)

    def copy_item(self):
        r=self.by_id[self.selected]
        workflow=r["type"]=="workflow"
        if workflow:
            content=(f"请用 AI兵器谱 MCP（personal-tools）的 catalog_get 读取「{r['name']}」"
                     f"（ID：{r['id']}），按其中的步骤执行。"
                     "有关联 Skill 时，优先使用已安装的 Skill；未安装时，用关联 ID 查询并读取 skill_file。"
                     "若无法访问所需工具或资料，请告诉我缺什么。")
        else:
            content=r.get("content") or r["url"]
        self.root.clipboard_clear()
        self.root.clipboard_append(content)
        self.status.set("已复制工作流程调用指令" if workflow else "已复制")

    def edit_item(self):
        record=self.by_id[self.selected]
        self.editor(record["type"],record)

    def delete_item(self):
        iid=self.selected
        if iid and messagebox.askyesno("删除条目",f"删除「{self.by_id[iid]['name']}」并解除关联？工作流程中的步骤会保留。",parent=self.root):
            records=deepcopy([r for r in self.sorted if r["id"]!=iid])
            for row in records:
                if row["type"]=="workflow":
                    for step in row["refs"]:
                        if step["id"]==iid:
                            step.update(id="",title=step["title"].strip() or self.by_id[iid]["name"])
                elif "refs" in row:
                    row["refs"]=[x for x in row["refs"] if x["id"]!=iid]
            self.try_save(records,"已删除")

    def dialog(self, title):
        win=tk.Toplevel(self.root)
        win.withdraw()
        win.title(title)
        grabbed=self.root.grab_current()
        owner=grabbed.winfo_toplevel() if grabbed else self.root
        win.transient(owner)
        win.configure(bg=BG)
        win.columnconfigure(0,weight=1)
        win.bind("<Escape>",lambda _e:win.destroy())
        frame=ttk.Frame(win,padding=self.display.px(16))
        frame.grid(row=0,column=0,sticky="nsew")
        win.rowconfigure(0,weight=1)
        win.deiconify()
        win.lift()
        win.grab_set()
        win.focus_set()
        return win,frame

    def editor(self, kind, old=None, *, prefill=None):
        original=old or prefill or {}
        current=self.tree.selection()
        current_kind, current_path=self.nodes.get(current[0],("",())) if current else ("",())
        win, body=self.dialog(("编辑" if old else "添加")+" "+SINGULAR[kind])
        self.display.size(win,620,660 if kind not in core.KINDS else 600,(520,450))
        actions=ttk.Frame(body)
        actions.pack(side="bottom",fill="x",pady=(8,0))
        scroll=ttk.Scrollbar(body,orient="vertical")
        scroll.pack(side="right",fill="y")
        canvas=tk.Canvas(body,bg=BG,highlightthickness=0,borderwidth=0,yscrollcommand=scroll.set)
        canvas.pack(side="left",fill="both",expand=True)
        scroll.configure(command=canvas.yview)
        body=ttk.Frame(canvas,padding=(0,0,8,0))
        inner=canvas.create_window(0,0,anchor="nw",window=body)
        body.bind("<Configure>",lambda _e:canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.bind("<Configure>",lambda e:canvas.itemconfigure(inner,width=e.width))
        def vertical(event):
            if not isinstance(event.widget,tk.Text):
                canvas.yview_scroll(int(-event.delta/120),"units")
                return "break"
        win.bind("<MouseWheel>",vertical)
        def reveal(widget):
            region=canvas.bbox(inner)
            if not region:
                return
            offset=max(0,widget.winfo_rooty()-body.winfo_rooty())
            top=canvas.canvasy(0)
            height=canvas.winfo_height()
            if offset<top or offset+widget.winfo_height()>top+height:
                canvas.yview_moveto(max(0,offset-12)/max(1,region[3]))
        def reveal_focused(event):
            if body in ancestors(event.widget):
                reveal(event.widget)
        def ancestors(widget):
            while widget is not None:
                yield widget
                widget=getattr(widget,"master",None)
        win.bind("<FocusIn>",reveal_focused)
        inputs={}
        names=["name","summary_zh",*(["summary"] if kind=="project" or original.get("summary") else []),*(["category","keywords"] if kind in core.KINDS else []),*core.FIELDS[kind]]
        if kind=="project":
            names.remove("url")
            names.insert(1,"url")
        for key in names:
            ttk.Label(body,text="项目描述" if kind=="project" and key=="summary" else FIELD_NAMES[key]).pack(anchor="w")
            value=original.get(key,"")
            if key=="category":
                value=" / ".join(original.get(key,[]) if old else (current_path if current_kind==kind and current_path!=("待分类",) else []))
            if key in ("content","verification","startup"):
                widget=self.text_widget(body,5 if key=="content" else 3);widget.insert("1.0",value)
            else:
                widget=ttk.Entry(body);widget.insert(0,value)
            widget.pack(fill="x",pady=(2,7))
            inputs[key]=widget
        refs=deepcopy(original.get("refs",[]))
        imported_summary=[original.get("summary","")]
        if kind=="workflow":
            self.workflow_steps(body,refs)
        elif kind not in core.KINDS:
            self.reference_editor(body,kind,refs)
        def submit():
            raw={"type":kind,**{key:(widget.get("1.0","end-1c") if isinstance(widget,tk.Text) else widget.get()) for key,widget in inputs.items()}}
            raw.setdefault("summary",imported_summary[0])
            if old:
                raw["id"]=old["id"]
                if kind=="project":
                    raw["launch_options"]=old.get("launch_options",[])
            if kind not in core.KINDS:
                raw["refs"]=refs
            try:
                if raw["summary_zh"] and not core.has_chinese(raw["summary_zh"]):
                    raise ValueError("「用途（简体中文）」请用中文填写，产品名和技术名可以保留原文。")
                row=core.validated(raw)
                records=[r for r in self.sorted if r["id"]!=row["id"]]+[row]
                if self.try_save(records,"已保存"):
                    win.destroy()
                    self.focus_record(row["id"])
            except (ValueError,OSError) as err:
                messagebox.showerror("无法保存",str(err),parent=win)
        ttk.Button(actions,text="保存",style="Primary.TButton",command=submit).pack(side="right")
        ttk.Button(actions,text="取消",command=win.destroy).pack(side="right",padx=(0,6))
        if kind=="skill" and not old:
            def pick():
                path=filedialog.askopenfilename(parent=win,filetypes=[("SKILL.md","SKILL.md"),("Markdown","*.md")])
                if path:
                    try:
                        if Path(path).name.casefold()!="skill.md":
                            raise ValueError("请选择 SKILL.md。")
                        record=core.skill_metadata(Path(path),"")
                        for key in ("name","source"):
                            inputs[key].delete(0,"end")
                            inputs[key].insert(0,record[key])
                        imported_summary[0]=record["summary"]
                        if core.has_chinese(record["summary"]):
                            inputs["summary_zh"].delete(0,"end")
                            inputs["summary_zh"].insert(0,record["summary"])
                    except (ValueError,OSError) as err:
                        messagebox.showerror("无法打开",str(err),parent=win)
            ttk.Button(actions,text="从 SKILL.md 填充",command=pick).pack(side="left")
        inputs["name"].focus_set()

    def workflow_steps(self, content, steps):
        ttk.Label(content,text="流程步骤",style="Detail.TLabel").pack(anchor="w",pady=(6,4))
        listing=ttk.Frame(content)
        listing.pack(fill="x",pady=(0,6))
        box=tk.Listbox(listing,height=5,exportselection=False,bg=PANEL,fg=TEXT)
        self.scrolled(listing,box)
        line=ttk.Frame(content)
        line.pack(fill="x")
        tools=[r for r in self.sorted if r["type"] in core.KINDS]
        def selection():
            return box.curselection()[0] if box.curselection() else None
        def refresh(_event=None):
            i=selection()
            for button,allowed in ((modify,i is not None),(remove,i is not None),
                                   (up,i is not None and i>0),(down,i is not None and i<len(steps)-1)):
                button.state(["!disabled" if allowed else "disabled"])
            add.state(["!disabled" if len(steps)<100 else "disabled"])
        def draw(index=None):
            box.delete(0,"end")
            for i,step in enumerate(steps):
                linked=self.by_id.get(step["id"])
                title=step["title"] or (linked["name"] if linked else "")
                box.insert("end",f"{i+1}. {title}"+(f"  ·  {linked['name']}" if linked and title!=linked["name"] else ""))
            if index is not None and 0<=index<len(steps):
                box.selection_set(index)
                box.see(index)
            refresh()
        def form(index=None):
            old=steps[index] if index is not None else {"id":"","title":"","note":""}
            owner=content.winfo_toplevel()
            win,body=self.dialog("编辑步骤" if index is not None else "添加步骤")
            self.display.size(win,570,465,(520,400))
            footer=ttk.Frame(body)
            footer.pack(side="bottom",fill="x",pady=(5,0))
            title=tk.StringVar(master=win,value=old["title"] or self.by_id.get(old["id"],{}).get("name",""))
            ttk.Label(body,text="步骤名称").pack(anchor="w")
            field=ttk.Entry(body,textvariable=title)
            field.pack(fill="x",pady=(3,10))
            ttk.Label(body,text="步骤说明").pack(anchor="w")
            notes_box=ttk.Frame(body)
            notes_box.pack(fill="both",expand=True,pady=(3,10))
            note=self.text_widget(notes_box,5)
            self.scrolled(notes_box,note)
            old_text=old.get("note_zh") or old["note"]
            note.insert("1.0",old_text)
            ttk.Label(body,text="关联工具（可选）").pack(anchor="w")
            chooser=ttk.Combobox(body,state="readonly",values=("不关联工具",*(f"{r['name']} · {core.LABELS[r['type']]}" for r in tools)))
            chooser.current(next((i for i,r in enumerate(tools,1) if r["id"]==old["id"]),0))
            chooser.pack(fill="x",pady=(3,8))
            error=tk.StringVar(master=win)
            ttk.Label(body,textvariable=error,style="Muted.TLabel").pack(anchor="w")
            def close(_event=None):
                win.destroy()
                owner.grab_set()
                box.focus_set()
            def save():
                name=title.get().strip()
                instructions=note.get("1.0","end-1c").strip()
                if not name or len(name)>140 or len(instructions)>1200:
                    error.set("请填写步骤名称（最多 140 字），说明最多 1200 字。")
                    return
                picked=chooser.current()
                new={**old,"id":tools[picked-1]["id"] if picked>0 else "","title":name}
                if instructions!=old_text:
                    new["note"]=instructions
                    new.pop("note_zh",None)
                if index is None:
                    steps.append(new)
                    draw(len(steps)-1)
                else:
                    steps[index]=new
                    draw(index)
                close()
            win.protocol("WM_DELETE_WINDOW",close)
            win.bind("<Escape>",close)
            ttk.Button(footer,text="保存步骤",command=save,style="Primary.TButton").pack(side="right")
            ttk.Button(footer,text="取消",command=close).pack(side="right",padx=6)
            field.focus_set()
        def move(offset):
            i=selection()
            if i is not None and 0<=i+offset<len(steps):
                steps[i+offset],steps[i]=steps[i],steps[i+offset]
                draw(i+offset)
        def delete():
            i=selection()
            if i is not None:
                steps.pop(i)
                draw(min(i,len(steps)-1))
        def edit(_event=None):
            if selection() is not None:
                form(selection())
        add=ttk.Button(line,text="添加步骤…",command=form,style="Primary.TButton")
        modify=ttk.Button(line,text="编辑步骤…",command=edit)
        up=ttk.Button(line,text="上移",command=lambda:move(-1))
        down=ttk.Button(line,text="下移",command=lambda:move(1))
        remove=ttk.Button(line,text="移除",command=delete)
        self.wrap_buttons(line,(add,modify,up,down,remove))
        box.bind("<<ListboxSelect>>",refresh)
        box.bind("<Double-Button-1>",edit)
        box.bind("<Return>",edit)
        draw()

    def reference_editor(self, content, kind, refs):
        allowed=[r for r in self.sorted if r["type"] in (("skill",) if kind=="bundle" else core.KINDS)]
        ttk.Label(content,text="成员 / 步骤 / 推荐项").pack(anchor="w")
        box=tk.Listbox(content,height=5,bg=PANEL,fg=TEXT,selectbackground="#2e5544",relief="flat",exportselection=False)
        box.pack(fill="both",expand=True,pady=(3,6))
        line=ttk.Frame(content);line.pack(fill="x")
        chooser=ttk.Combobox(line,state="readonly",values=[f"{r['name']} · {core.LABELS[r['type']]} [{i+1}]" for i,r in enumerate(allowed)])
        chooser.pack(side="left",fill="x",expand=True)
        def draw(index=None):
            box.delete(0,"end")
            for i,r in enumerate(refs):
                box.insert("end",f"{i+1}. {self.by_id[r['id']]['name']}"+(" · "+r["title"] if r["title"] else "")+(" · "+r["note"] if r["note"] else ""))
            if index is not None and index>=0:
                box.selection_set(index);box.see(index)
        def add():
            if chooser.current()<0:
                return
            r=allowed[chooser.current()]
            if kind=="workflow" or not any(x["id"]==r["id"] for x in refs):
                refs.append({"id":r["id"],"title":"","note":""})
                draw(len(refs)-1)
        def move(delta):
            if box.curselection():
                i=box.curselection()[0]
                if 0<=i+delta<len(refs):
                    refs[i],refs[i+delta]=refs[i+delta],refs[i]
                    draw(i+delta)
        def remove():
            if box.curselection():
                i=box.curselection()[0];refs.pop(i);draw(min(i,len(refs)-1))
        def note():
            if box.curselection():
                i=box.curselection()[0]
                if kind=="workflow":
                    title=simpledialog.askstring("步骤名称","名称",initialvalue=refs[i]["title"],parent=content.winfo_toplevel())
                    if title is None:
                        return
                    refs[i]["title"]=title
                current=refs[i].get("note_zh") or refs[i]["note"]
                value=simpledialog.askstring("中文说明","用中文填写选择理由或步骤说明",initialvalue=current,parent=content.winfo_toplevel())
                if value is not None:
                    if value.strip() and not core.has_chinese(value):
                        messagebox.showinfo("请输入中文","技术名可以保留原文。",parent=content.winfo_toplevel())
                        return
                    if core.has_chinese(refs[i]["note"]) or not refs[i]["note"]:
                        refs[i]["note"]=value
                        refs[i].pop("note_zh",None)
                    else:
                        refs[i]["note_zh"]=value
                draw(i)
        for label, func in [("加入",add),("上移",lambda:move(-1)),("下移",lambda:move(1)),("备注",note),("移除",remove)]:
            ttk.Button(line,text=label,command=func,padding=(5,6)).pack(side="left",padx=(3,0))
        draw()

    def try_save(self, records, message):
        try:
            self.state=core.save_catalog(self.state,records,self.catalog)
        except (ValueError,OSError) as err:
            messagebox.showerror("无法保存",str(err),parent=self.root)
            return False
        self.index();self.refresh_tree();self.render();self.status.set(message)
        return True

    def background(self, label, action, success, failure=None, exclusive=None, *, show_progress=True):
        if self.running:
            self.status.set("正在处理上一项任务")
            return
        self.running=True
        self.receipt_button.pack_forget()
        if exclusive:
            exclusive.state(["disabled"])
        for control in (self.scan_button,self.scan_empty,self.folder_empty,self.folder_button,self.ai_button):
            control.state(["disabled"])
        if show_progress:
            self.progress.pack(side="right",before=self.status_label,padx=(8,8))
            self.progress.start(13)
        self.status.set(label)
        job=object()
        self._completion=(job,success,failure,exclusive)
        results=self.results
        def run():
            try:
                results.put((job,action(),None))
            except Exception as err:
                results.put((job,None,err.with_traceback(None)))
        threading.Thread(target=run,daemon=True).start()
        return job

    def end_background(self, job):
        if not self._completion or self._completion[0] is not job:
            return
        _,success,failure,exclusive=self._completion
        self._completion=None
        self.running=False
        self.progress.stop();self.progress.pack_forget()
        for control in (self.scan_button,self.scan_empty,self.folder_empty,self.folder_button,self.ai_button):
            control.state(["!disabled"])
        if exclusive and exclusive.winfo_exists():
            exclusive.state(["!disabled"])
        return success,failure

    def poll(self):
        self._poll_job=self.root.after(60,self.poll)
        while not self.results.empty():
            job,result,error=self.results.get_nowait()
            handlers=self.end_background(job)
            if handlers is None:
                continue
            success,failure=handlers
            callback=failure if error else success
            if error:
                self.status.set("处理失败")
                if callback:
                    callback(error)
                else:
                    messagebox.showerror("处理失败",str(error),parent=self.root)
            elif callback:
                callback(result)

    def import_delta(self, label, records, details, success, failure):
        state=self.state
        before=state["records"]
        totals={key:sum(row["status"]==key for row in details) for key in ("added","updated","reused")}
        pieces=[f"新增 {totals['added']} 条",f"更新 {totals['updated']} 条",f"沿用 {totals['reused']} 条"]
        summary=" · ".join(pieces)
        if records==before:
            self.status.set("没有可提交的目录变更")
            success()
            return
        previous_history=self.history
        catalog,history_path=self.catalog,self.history_path
        def save():
            batch={"at":datetime.now().strftime("%m-%d %H:%M:%S"),"label":label,"summary":summary,
                   "details":details,"delta":core.make_import_batch(before,records)}
            entries=[batch,*previous_history][:20]
            saved=core.save_catalog(state,records,catalog)
            warning=""
            try:
                core.atomic_json(history_path,entries)
            except OSError:
                warning="；导入记录暂只保留在此窗口"
            return saved,entries,warning
        def finished(result):
            self.state,self.history,warning=result
            self.index();self.refresh_tree();self.render()
            self.status.set("导入完成："+summary+warning)
            self.receipt_button.pack(side="right",before=self.status_label,padx=(8,0))
            success()
        self.background("正在保存所选条目…",save,finished,failure)

    def write_history(self, entries):
        self.history=entries
        try:
            core.atomic_json(self.history_path,entries)
        except OSError:
            messagebox.showwarning("导入记录","无法保存导入记录。当前窗口仍可查看记录和撤销。",parent=self.root)

    def show_history(self):
        win,body=self.dialog("导入记录")
        self.display.size(win,850,550,(660,450))
        header=ttk.Frame(body)
        header.pack(fill="x",pady=(0,9))
        ttk.Label(header,text="最近 20 次导入",style="Detail.TLabel").pack(side="left")
        batches=ttk.Combobox(header,state="readonly",width=56)
        batches.pack(side="right",fill="x")
        tabs=ttk.Frame(body)
        tabs.pack(fill="x",pady=(0,8))
        filter_var=tk.StringVar(value="全部")
        filters={"全部":"","新增":"added","补全":"updated","沿用":"reused","跳过":"skipped"}
        table_box=ttk.Frame(body)
        details=ttk.Treeview(table_box,columns=("status","name","reason"),show="headings",selectmode="browse")
        for key,title,width in [("status","结果",72),("name","条目",202),("reason","说明",402)]:
            details.heading(key,text=title)
            details.column(key,width=width,minwidth=65,stretch=key!="status")
        footer=ttk.Frame(body)
        footer.pack(side="bottom",fill="x",pady=(8,0))
        source=tk.StringVar()
        ttk.Label(footer,textvariable=source,style="Muted.TLabel",wraplength=720).pack(fill="x",pady=(0,5))
        undo=ttk.Button(footer,text="撤销所选批次",command=lambda:undo_selected())
        undo.pack(side="left")
        ttk.Button(footer,text="关闭",command=win.destroy).pack(side="right")
        table_box.pack(fill="both",expand=True)
        self.scrolled(table_box,details)
        details.configure(height=10)
        current=[]
        def refresh(select=0):
            if not self.history:
                batches.configure(values=["暂无导入记录"])
                batches.current(0)
            else:
                batches.configure(values=[f"{b['at']}  ·  {b['label']}"+("（已撤销）" if b.get("undone") else "")+"  "+b["summary"] for b in self.history])
                batches.current(max(0,min(select,len(self.history)-1)))
            paint()
        def paint(_event=None):
            details.delete(*details.get_children())
            source.set("")
            i=batches.current()
            batch=self.history[i] if 0<=i<len(self.history) else {}
            undo.state(["!disabled" if batch.get("delta") and not batch.get("undone") else "disabled"])
            wanted=filters[filter_var.get()]
            current[:]=[row for row in batch.get("details",[]) if not wanted or row["status"]==wanted]
            for j,row in enumerate(current):
                details.insert("","end",str(j),values=(next((k for k,v in filters.items() if v==row["status"]),row["status"]),row.get("name") or "—",row.get("reason") or ""))
        def row_selected(_event=None):
            if details.selection():
                row=current[int(details.selection()[0])]
                source.set("\n".join(value for value in [row.get("source"),row.get("reason")] if value))
        def open_record(_event=None):
            if details.selection():
                row=current[int(details.selection()[0])]
                if row.get("id") in self.by_id:
                    win.destroy()
                    self.focus_record(row["id"])
        def undo_selected():
            i=batches.current()
            if not 0<=i<len(self.history):
                return
            batch=self.history[i]
            if batch.get("undone") or not batch.get("delta"):
                return
            if not messagebox.askyesno("撤销导入","撤销该批次仍可安全还原的变更？之后编辑或被引用的条目会保留。",parent=win):
                return
            try:
                records,counts=core.undo_import_batch(self.state["records"],batch["delta"])
                message=f"已撤销：移除 {counts['removed']} 条，恢复 {counts['restored']} 条变更，保留 {counts['retained']} 条"
                if records==self.state["records"] or self.try_save(records,message):
                    updated=list(self.history)
                    updated[i]={**batch,"undone":True,"delta":None,"summary":message}
                    self.write_history(updated)
                    self.status.set(message)
                    refresh(i)
            except (KeyError,ValueError) as err:
                messagebox.showerror("无法撤销",str(err),parent=win)
        for name in filters:
            ttk.Radiobutton(tabs,text=name,variable=filter_var,value=name,command=paint).pack(side="left",padx=(0,12))
        batches.bind("<<ComboboxSelected>>",paint)
        details.bind("<<TreeviewSelect>>",row_selected)
        details.bind("<Double-1>",open_record)
        details.bind("<Return>",open_record)
        refresh()
        batches.focus_set()

    def scan(self):
        configured=self.settings.get("roots",[])
        custom=[(Path(x),Path(x).name) for x in configured]
        def worker():
            details=[]
            groups=[]
            def discover(roots):
                found,_,limited=core.scan_skills(roots,report=details)
                if limited:
                    core.report_entry(details,"skipped",reason="已达到本次扫描上限")
                return found
            normal=discover(self.defaults)
            groups.append((normal,"",""))
            for path,location in custom:
                entries=discover([(path,location)])
                groups.append((entries,str(path.resolve()),location))
            return groups,details
        self.background("正在扫描本机 Skills…",worker,lambda result:self.finish_scan(result,"扫描本机 Skills"))

    def finish_scan(self,result,label,new_bundle=False):
        groups,details=result
        specs=[]
        for entries,source,location in groups:
            existing=core.find_bundle_by_source(self.state["records"],source) if source else None
            bundle=existing["name"] if existing else location if new_bundle else ""
            specs.append((bundle,location,source))
        drafts=[(i,row) for i,(entries,_,_) in enumerate(groups) for row in entries]
        if not drafts:
            self.status.set(details[0]["reason"] if details else "未找到 SKILL.md")
            return
        pending=[row for _,row in drafts if core.skill_needs_organization(row)]
        def show(rows):
            by_id={row["id"]:row for row in rows}
            self.review_import(label,[(i,by_id.get(row["id"],row)) for i,row in drafts],specs,skipped=details)
        if pending:
            source=next((path for _,path,_ in groups if path),"")
            self.analyze_skills(pending,show,local=lambda:show([]),source=source)
        else:
            show([])

    def bundle_members(self,bundle_id):
        bundle=self.by_id.get(bundle_id,{})
        members=[self.by_id[ref["id"]] for ref in bundle.get("refs",[]) if ref["id"] in self.by_id]
        return members,[row for row in members if core.skill_needs_organization(row)]

    def review_bundle(self,bundle_id):
        bundle=self.by_id.get(bundle_id)
        if not bundle or bundle["type"]!="bundle" or self.running:
            return
        _,pending=self.bundle_members(bundle_id)
        if not pending:
            return
        def show(rows):
            originals={row["id"]:row for row in pending}
            changed=[(0,row) for row in rows if row!=originals[row["id"]]]
            self.review_import("AI 整理套装："+bundle["name"],changed,originals=originals)
        self.analyze_skills(pending,show)

    def analyze_skills(self, rows, show, *, local=None, source=""):
        config=self.settings.get("ai",{})
        categories={}
        for row in self.state["records"]:
            if row["type"]=="skill" and row.get("category") and row["category"]!=["待分类"]:
                key=tuple(row["category"])
                categories[key]=categories.get(key,0)+1
        preferred=sorted(categories,key=lambda key:(-categories[key],key))[:24]
        configured=all(config.get(k) for k in ("base","model"))
        if local and not configured:
            local()
            return
        win,body=self.dialog("分析 Skill")
        self.display.size(win,640,330)
        footer=ttk.Frame(body)
        footer.pack(side="bottom",fill="x")
        ttk.Label(body,text=f"{len(rows)} 条 Skill",style="Detail.TLabel").pack(anchor="w")
        if source:
            ttk.Label(body,text=Path(source).name,style="Muted.TLabel").pack(anchor="w")
        info=tk.StringVar(master=win,value=("等待开始 · 尚未发送\nAI 服务："+config["base"] if configured else "尚未配置 AI 服务"))
        ttk.Label(body,textvariable=info,wraplength=520,style="Muted.TLabel").pack(anchor="w",pady=12)
        progress=ttk.Progressbar(body,mode="determinate",maximum=len(rows))
        progress.pack(fill="x")
        canceled=threading.Event()
        active=False
        job=None
        def close(_event=None):
            canceled.set()
            if job is not None:
                self.end_background(job)
            win.destroy()
            self.status.set("已取消分析")
        win.protocol("WM_DELETE_WINDOW",close)
        win.bind("<Escape>",close)
        ttk.Button(footer,text="取消",width=0,command=close).pack(side="right")
        offline=None
        if local:
            def skip():
                win.destroy()
                local()
            offline=ttk.Button(footer,text="仅本地分析",width=0,command=skip)
            offline.pack(side="left")
        def begin():
            nonlocal active
            if not configured:
                win.destroy()
                self.ai_settings(lambda:self.analyze_skills(rows,show,local=local,source=source))
                return
            if active or self.running:
                return
            try:
                core.endpoint(config["base"])
                key=core.unseal_key(config.get("key",""))
            except (OSError,ValueError) as err:
                info.set(str(err))
                return
            active=True
            action.configure(text="正在分析…")
            action.state(["disabled"])
            if offline:
                offline.state(["disabled"])
            progress.configure(value=0)
            suggestions={}
            def next_batch(done):
                nonlocal job
                if canceled.is_set():
                    return
                if done==len(rows):
                    prepared,_=core.apply_skill_organization(rows,suggestions)
                    win.destroy()
                    show(prepared)
                    return
                batch=rows[done:done+core.SKILL_BATCH_SIZE]
                label=f"正在分析第 {done+1}–{done+len(batch)} 条，共 {len(rows)} 条"
                info.set(label)
                def completed(result):
                    if not canceled.is_set():
                        suggestions.update(result)
                        progress.configure(value=done+len(batch))
                        next_batch(done+len(batch))
                def failed(err):
                    nonlocal active
                    if not canceled.is_set():
                        active=False
                        info.set(f"分析失败：{err}")
                        action.configure(text="重试分析")
                        action.state(["!disabled"])
                        if offline:
                            offline.state(["!disabled"])
                job=self.background(label,lambda:core.organize_skill_batch(config,key,batch,categories=preferred),completed,failed)
            next_batch(0)
        action=self.decorate(ttk.Button(footer,text="开始 AI 分析" if configured else "设置 AI",width=0,
                                        style="Primary.TButton",command=begin),"ai")
        action.pack(side="right",padx=8)
        action.focus_set()

    def record_launch_test(self):
        row=self.by_id.get(self.selected)
        if not row or self.running or not row.get("launch_options"):
            return
        options=row["launch_options"]
        win,body=self.dialog("记录启动实测")
        self.display.size(win,580,375)
        footer=ttk.Frame(body)
        footer.pack(side="bottom",fill="x")
        ttk.Label(body,text="启动方案").pack(anchor="w")
        mode=ttk.Combobox(body,state="readonly",values=[f"{i}. {o['name']} · {o['command'].splitlines()[0]}"
                            for i,o in enumerate(options,1)])
        mode.current(0)
        mode.pack(fill="x",pady=(0,8))
        ttk.Label(body,text="实测结果").pack(anchor="w")
        result=ttk.Combobox(body,state="readonly",values=("通过：已按此方案启动并确认可用","失败：实际尝试后未能使用"))
        result.pack(fill="x",pady=(0,8))
        ttk.Label(body,text="实际地址、验证操作或失败原因").pack(anchor="w")
        notes=self.text_widget(body,4)
        notes.pack(fill="both",expand=True,pady=(0,8))
        message=tk.StringVar(master=win)
        ttk.Label(footer,textvariable=message).pack(anchor="w")
        def save():
            note=notes.get("1.0","end-1c").strip()
            if result.current()<0 or not note or len(note)>1800:
                message.set("请选择结果并填写实测说明。")
                return
            updated=deepcopy(options)
            updated[mode.current()].update(status=("passed","failed")[result.current()],
                                           tested_at=datetime.now().strftime("%Y-%m-%d %H:%M"),result=note)
            rows=[{**item,"launch_options":updated} if item["id"]==row["id"] else item for item in self.state["records"]]
            if self.try_save(rows,"已记录启动实测"):
                win.destroy()
        ttk.Button(footer,text="保存实测",command=save,style="Primary.TButton").pack(side="right")
        ttk.Button(footer,text="取消",command=win.destroy).pack(side="right",padx=6)

    def enrich_project(self):
        row=self.by_id.get(self.selected)
        if self.running or not row or row["type"]!="project":
            return
        path=Path(row["source"]) if row["source"] else None
        if path and path.is_dir():
            self.discover_import_folder(str(path),"project",False,project_target=row["id"])
        elif path and path.is_file():
            try:
                self.ai_dialog([replace(core.source_file(path),kind="project")],kind="project",project_target=row["id"])
            except (OSError,ValueError) as err:
                messagebox.showerror("无法读取项目资料",str(err),parent=self.root)
        else:
            self.pick_import_folder("project",project_target=row["id"])

    def pick_import_folder(self, kind, *, create_bundle=False, project_target=None):
        title={"skill":"选择包含 SKILL.md 的目录","project":"选择项目根目录","role":"选择角色提示词目录"}
        folder=filedialog.askdirectory(parent=self.root,title=title[kind],mustexist=True)
        if not folder:
            return
        self.discover_import_folder(folder,kind,create_bundle,project_target=project_target)

    def discover_import_folder(self, folder, kind, create_bundle, *, project_target=None):
        win,body=self.dialog("查找目录资料")
        self.display.size(win,575,240,(520,215))
        ttk.Label(body,text=Path(folder).name or folder,style="Detail.TLabel",wraplength=470).pack(anchor="w")
        status=tk.StringVar(master=win,value="正在查找目录资料…")
        ttk.Label(body,textvariable=status,wraplength=470).pack(anchor="w",pady=10)
        progress=ttk.Progressbar(body,mode="indeterminate")
        progress.pack(fill="x")
        progress.start(15)
        canceled=threading.Event()
        job=None
        def close(_event=None):
            canceled.set()
            if job is not None:
                if self.end_background(job) is not None:
                    self.status.set("已取消查找资料")
            progress.stop()
            win.destroy()
        win.protocol("WM_DELETE_WINDOW",close)
        win.bind("<Escape>",close)
        buttons=ttk.Frame(body)
        buttons.pack(side="bottom",fill="x")
        dismiss=ttk.Button(buttons,text="取消",command=close)
        dismiss.pack(side="right")
        def worker():
            details=[]
            if kind=="skill":
                path=Path(folder).resolve(strict=True)
                entries,_,limited=core.scan_skills([(path,path.name)],report=details,cancelled=canceled.is_set)
                if limited:
                    core.report_entry(details,"skipped",source=str(path),reason="已达到本次扫描上限")
                if not entries and not canceled.is_set():
                    raise ValueError("没有找到可读取的 SKILL.md。请选择含 SKILL.md 的目录或它的上级目录。"
                                     if not details else details[0]["reason"]+"："+details[0]["source"])
                return [(entries,str(path),path.name)],details
            return core.folder_sources(folder,kind,report=details,cancelled=canceled.is_set),details
        def completed(result):
            progress.stop()
            win.destroy()
            if kind=="skill":
                self.finish_scan(result,"导入 Skill 文件夹",create_bundle)
            else:
                sources,details=result
                self.ai_dialog(sources,kind=kind,discovery_notes=details,project_target=project_target)
        def failed(error):
            progress.stop()
            progress.pack_forget()
            status.set(str(error))
            dismiss.configure(text="关闭")
            def reselect():
                close()
                self.pick_import_folder(kind,create_bundle=create_bundle,project_target=project_target)
            ttk.Button(buttons,text="重新选择目录…",command=reselect,style="Primary.TButton").pack(side="right",padx=6)
        job=self.background("正在查找目录资料…",worker,completed,failed)
        if job is None:
            close()

    def folder_import_dialog(self, files=False):
        win,body=self.dialog("识别文件和文字" if files else "导入目录")
        self.display.size(win,450,300,(450,275))
        ttk.Label(body,text="选择导入类型",style="Detail.TLabel").pack(anchor="w",pady=(2,12))
        config=self.settings.get("ai",{})
        if all(config.get(k) for k in ("base","model")):
            ttk.Label(body,text="分析服务："+config["base"],style="Muted.TLabel",wraplength=410).pack(anchor="w",pady=(0,8))
        def pick(kind,create_bundle=False):
            win.destroy()
            if files:
                self.ai_dialog(kind=kind)
            else:
                self.pick_import_folder(kind,create_bundle=create_bundle)
        options=[("独立 Skill","skill",False)]
        if not files:
            options.append(("安装套装","skill",True))
        options.extend((core.LABELS[kind],kind,False) for kind in ("role","project"))
        for label,kind,bundle in options:
            button=ttk.Button(body,text=label,command=lambda k=kind,b=bundle:pick(k,b))
            self.decorate(button,"bundle" if bundle else kind).pack(fill="x",pady=(0,8))

    def resume_import_review(self):
        if self.running:
            return
        try:
            saved=json.loads(self.import_draft_path.read_text(encoding="utf-8"))
            if not isinstance(saved,dict) or saved.get("version")!=1:
                raise ValueError("草稿版本无效。")
            specs=saved["specs"]
            if any(len(group)!=3 or not all(isinstance(value,str) for value in group) for group in specs):
                raise ValueError("套装资料格式无效。")
            drafts=[]
            for group,row in saved["drafts"]:
                if type(group) is not int or not 0<=group<max(1,len(specs)):
                    raise ValueError("草稿分组无效。")
                drafts.append((group,{**row,**core.validated(row)}))
            originals=saved.get("originals")
            if originals is not None:
                originals={row["id"]:core.validated(originals[row["id"]]) for _,row in drafts}
            skipped=saved["skipped"]
            if not drafts or not isinstance(skipped,list) or not isinstance(saved["label"],str):
                raise ValueError("草稿资料不完整。")
            self.review_import(saved["label"],drafts,specs,originals=originals,skipped=skipped,resumed=saved)
        except FileNotFoundError:
            messagebox.showinfo("继续审核草稿","没有已保留的草稿。",parent=self.root)
        except (OSError,ValueError,TypeError,KeyError) as error:
            messagebox.showerror("无法打开草稿",str(error),parent=self.root)

    def review_import(self, label, drafts, specs=(), *, originals=None, skipped=(), resumed=None):
        if not drafts:
            messagebox.showinfo("没有可审核的条目",skipped[0]["reason"] if skipped else "本次分析没有生成可用草稿。",parent=self.root)
            return
        win,body=self.dialog("待确认导入")
        self.display.size(win,900,580,(670,420))
        body.columnconfigure(0,weight=1)
        body.rowconfigure(2,weight=3,minsize=self.display.px(65))
        body.rowconfigure(3,weight=2,minsize=self.display.px(65))
        bar=ttk.Frame(body)
        bar.grid(row=0,column=0,sticky="ew",pady=(0,8))
        bar.columnconfigure(0,weight=1)
        heading=ttk.Label(bar,text=label,style="Detail.TLabel")
        heading.grid(row=0,column=0,sticky="w")
        count=tk.StringVar(master=win)
        ttk.Label(bar,textvariable=count,style="Muted.TLabel").grid(row=1,column=0,columnspan=2,sticky="w")
        filter_name=tk.StringVar(master=win,value="全部状态")
        category_bar=ttk.Frame(body)
        category_bar.grid(row=1,column=0,sticky="ew",pady=(0,8))
        footer=ttk.Frame(body)
        footer.grid(row=5,column=0,sticky="ew",pady=(8,0))
        feedback=tk.StringVar(master=win)
        ttk.Label(body,textvariable=feedback,style="Muted.TLabel",wraplength=self.display.px(620)).grid(row=4,column=0,sticky="ew")
        details=ttk.Frame(body)
        details.grid(row=3,column=0,sticky="nsew",pady=(8,0))
        detail_header=ttk.Frame(details)
        detail_header.pack(fill="x",pady=(0,3))
        ttk.Label(detail_header,text="选中条目详情").pack(side="left")
        detail_box=ttk.Frame(details)
        detail_box.pack(fill="both",expand=True)
        preview=self.text_widget(detail_box,2)
        preview.configure(undo=False,state="disabled")
        self.scrolled(detail_box,preview)
        box=ttk.Frame(body)
        box.grid(row=2,column=0,sticky="nsew")
        columns=("check","status","name","kind","category","summary")
        table=ttk.Treeview(box,columns=columns,show="headings",selectmode="extended",takefocus=True)
        for col,title,width in zip(columns,("勾选","状态","名称","类型","分类","用途"),(50,76,205,110,205,355)):
            table.heading(col,text=title)
            table.column(col,width=self.display.px(width),minwidth=self.display.px(50 if col=="check" else 65),stretch=False)
        vertical=ttk.Scrollbar(box,orient="vertical",command=table.yview)
        horizontal=ttk.Scrollbar(box,orient="horizontal",command=table.xview)
        table.configure(yscrollcommand=vertical.set,xscrollcommand=horizontal.set)
        box.columnconfigure(0,weight=1)
        box.rowconfigure(0,weight=1)
        table.grid(row=0,column=0,sticky="nsew")
        vertical.grid(row=0,column=1,sticky="ns")
        horizontal.grid(row=1,column=0,sticky="ew")
        def scroll_sideways(steps):
            table.xview_scroll(steps,"units")
            return "break"
        table.bind("<Shift-MouseWheel>",lambda event:scroll_sideways(-3 if event.delta>0 else 3) if event.delta else "break")
        table.bind("<Shift-Left>",lambda _e:scroll_sideways(-3))
        table.bind("<Shift-Right>",lambda _e:scroll_sideways(3))
        edits=[row for _,row in drafts]
        recommended=(list(map(tuple,resumed["recommended"])) if resumed and
                     len(resumed.get("recommended",()))==len(edits) else [tuple(row["category"]) for row in edits])
        kinds={row["type"] for row in edits}
        available=set(recommended)
        available.update(tuple(row["category"]) for row in self.state["records"] if row["type"] in kinds)
        category_choices=tuple(" / ".join(path) for path in sorted(available-{(),("待分类",)}))
        indices=[str(i) for i in range(len(drafts))]
        duplicates=set()
        project_updates=set()
        project_current={}
        duplicate_current={}
        checked=set()
        eligible=set()
        linked=set()
        preview_value=""
        saving=False
        stale_originals=set()
        def recalculate(initial=False):
            persisted=set(self.by_id)
            report=[]
            stale_originals.clear()
            if originals is not None:
                stale_originals.update(key for key,row in zip(indices,edits)
                                       if self.by_id.get(row["id"])!=originals[row["id"]])
                reviewed=()
            else:
                stale_originals.update(key for key,row in zip(indices,edits) if row.get("_project_target")
                                       and self.by_id.get(row["_project_target"],{}).get("type")!="project")
                active=[(key,row) for key,row in zip(indices,edits) if key not in stale_originals]
                core.merge_entries(self.state["records"],[row for _,row in active],fill_blanks="project",report=report)
                reviewed=list(zip((key for key,_ in active),report))
            duplicates.clear()
            duplicates.update(key for key,line in reviewed if line["status"]=="reused")
            project_updates.clear()
            project_updates.update(key for key,line in reviewed if line["status"]=="updated")
            project_current.clear()
            project_current.update((key,self.by_id[line["id"]]) for key,line in reviewed
                                   if key in project_updates and line["id"] in persisted)
            duplicate_current.clear()
            local={row["id"]:row for row in edits}
            duplicate_current.update((key,self.by_id.get(line["id"]) or local.get(line["id"]))
                                     for key,line in reviewed if key in duplicates)
            linked.clear()
            for key,line in reviewed:
                if key not in duplicates or not specs or line["id"] not in persisted:
                    continue
                name,_,source=specs[drafts[int(key)][0]]
                old=core.find_bundle_by_source(self.state["records"],source) if name else None
                if name and (not old or all(ref["id"]!=line["id"] for ref in old["refs"])):
                    linked.add(key)
            eligible.clear()
            eligible.update((set(indices)-duplicates-stale_originals) | linked)
            if initial:
                checked.update(resumed.get("checked",()) if resumed else eligible-duplicates)
            checked.intersection_update(eligible)
            for key in indices:
                paint(key)
            apply_filter()
            refresh()
        def apply_filter(_event=None):
            mode=filter_name.get()
            target=[key for key in indices if mode=="全部状态"
                    or (mode=="已存在" and key in duplicates)
                    or (mode=="待补全" and key not in duplicates and key not in stale_originals and (originals is not None or key in project_updates))
                    or (mode=="新增" and originals is None and key not in duplicates and key not in project_updates and key not in stale_originals)
                    or (mode=="未勾选" and key not in checked)]
            if tuple(target)!=table.get_children():
                focus=table.focus()
                old_selection=table.selection()
                table.detach(*table.get_children())
                for key in target:
                    table.move(key,"","end")
                visible=set(target)
                table.selection_set(*(key for key in old_selection if key in visible))
                if focus in visible:
                    table.focus(focus)
                elif target:
                    table.focus(target[0])
                    table.selection_set(target[0])
                    table.yview_moveto(0)
                else:
                    table.focus("")
            refresh()
        def paint(key):
            row=visible_row(key)
            status="目录已变更" if key in stale_originals else "已存在" if key in duplicates else "待补齐" if originals is not None or key in project_updates else "新增"
            values=("☑" if key in checked else "☐" if key in eligible else "－",status,row["name"],
                    core.LABELS[row["type"]]," / ".join(row["category"]),row["summary_zh"] or row["summary"])
            if table.exists(key):
                table.item(key,values=values)
            else:
                table.insert("","end",key,values=values)
        def visible_row(key):
            row=edits[int(key)]
            current=project_current.get(key)
            if not current:
                return row
            stored=current.get("launch_options",[])
            commands={option["command"] for option in stored}
            options=(stored+[option for option in row.get("launch_options",[]) if option["command"] not in commands])[:100]
            return {**row,"launch_options":options,**{k:current[k] for k in ("name","category","summary","summary_zh","url","startup")
                             if current.get(k) and (k!="category" or current[k]!=["待分类"])}}
        def refresh():
            nonlocal preview_value
            fill=len(project_updates) if originals is None else len(indices)-len(duplicates)-len(stale_originals)
            new=len(indices)-len(duplicates)-len(stale_originals)-fill
            count.set(f"已选 {len(checked)} · 新增 {new} · 已存在 {len(duplicates)} · 待补全 {fill} · 未勾选 {len(indices)-len(checked)}"
                      +(f" · 冲突 {len(stale_originals)}" if stale_originals else "")
                      +(f" · 未识别 {len(skipped)}" if skipped else ""))
            submit.state(["!disabled" if checked and not saving else "disabled"])
            inspect.state(["!disabled" if checked and not saving else "disabled"])
            apply_checked.state(["!disabled" if any(can_classify(k) for k in checked) else "disabled"])
            key=table.focus()
            if not key or not table.exists(key):
                edit.state(["disabled"])
                apply_selected.state(["disabled"])
                preview_value=""
                preview.configure(state="normal")
                preview.delete("1.0","end")
                preview.configure(state="disabled")
                return
            i=int(key)
            row=visible_row(key)
            source=row.get("source") or row.get("_import_source","")
            context=["名称："+row["name"],"分类："+(" / ".join(row["category"]) or "待分类")]
            if row["summary_zh"]:
                context.append("中文用途："+row["summary_zh"])
            if row["summary"] and row["summary"]!=row["summary_zh"]:
                context.append("描述（原文）："+row["summary"])
            if specs and specs[drafts[i][0]][0]:
                context.append("套装："+specs[drafts[i][0]][0])
            if source:
                context.append("来源："+source)
            if row["type"]=="project":
                context.append("访问地址："+(row.get("url") or "待补"))
                if not row.get("summary_zh") or not row.get("category") or row["category"]==["待分类"]:
                    context.append("待补字段："+"、".join(label for label,missing in (
                        ("中文用途",not row.get("summary_zh")),
                        ("分类",not row.get("category") or row["category"]==["待分类"])) if missing))
                if row.get("launch_options"):
                    for option in row["launch_options"]:
                        status={"untested":"待实测","passed":"实测通过","failed":"实测失败"}.get(option.get("status"),"待实测")
                        context.append(f"启动方案（{status}） · "+option["name"]+"\n"+option["command"])
                else:
                    context.append("启动方式："+(row.get("startup") or "待补"))
                if key in project_updates:
                    context.append("已有项目：提交仅补空白字段，保留现有信息")
            if key in duplicates:
                context.append("沿用已有条目，只添加成员引用" if key in linked else "已有条目保持原样")
            if key in stale_originals:
                context.append("正式条目已变更或不存在，本次不会应用旧建议。")
            if recommended[i] and tuple(row["category"])!=recommended[i]:
                context.append("建议分类："+" / ".join(recommended[i]))
            content="\n".join(context)
            if content!=preview_value:
                preview_value=content
                preview.configure(state="normal")
                preview.delete("1.0","end")
                preview.insert("1.0",content)
                preview.configure(state="disabled")
                preview.yview_moveto(0)
            edit.state(["disabled" if saving or key in stale_originals else "!disabled"])
            apply_selected.state(["!disabled" if any(can_classify(k) for k in table.selection()) else "disabled"])
        def can_classify(key):
            if saving or key in duplicates or key in stale_originals:
                return False
            if project_current.get(key,{}).get("category") not in (None,[],["待分类"]):
                return False
            return originals is None or originals[edits[int(key)]["id"]]["category"] in ([],["待分类"])
        def set_category(keys):
            use_recommendation=category_box.current()==0
            chosen=core.category(category_box.get()) if not use_recommendation else None
            for key in keys:
                if can_classify(key):
                    i=int(key)
                    edits[i]={**edits[i],"category":list(recommended[i]) if use_recommendation else chosen}
                    paint(key)
            refresh()
        def set_checked(keys, value):
            if saving:
                return
            for key in set(keys)&eligible:
                if value:
                    checked.add(key)
                else:
                    checked.discard(key)
                paint(key)
            apply_filter()
        def toggle(_event=None):
            keys=table.selection() or (table.focus(),)
            set_checked(keys,any(k in eligible and k not in checked for k in keys))
            return "break"
        def click(event):
            key=table.identify_row(event.y)
            if key and table.identify_column(event.x)=="#1":
                table.focus(key)
                table.selection_set(key)
                table.focus_set()
                set_checked([key],key not in checked)
                return "break"
        def edit_draft(_event=None):
            key=table.focus()
            if saving or not key or not table.exists(key) or key in stale_originals:
                return
            i=int(key)
            row=edits[i]
            if key in duplicates and duplicate_current.get(key):
                sub,panel=self.dialog("比较重复项")
                self.display.size(sub,780,440,(570,340))
                panel.rowconfigure(0,weight=1)
                for column,(heading,record) in enumerate((("目录中的条目",duplicate_current[key]),("本次草稿",row))):
                    panel.columnconfigure(column,weight=1,uniform="compare")
                    section=ttk.Frame(panel)
                    section.grid(row=0,column=column,sticky="nsew",padx=(0,6) if column==0 else (6,0))
                    ttk.Label(section,text=heading,style="Detail.TLabel").pack(anchor="w",pady=(0,6))
                    area=ttk.Frame(section)
                    area.pack(fill="both",expand=True)
                    reader=self.text_widget(area)
                    self.scrolled(area,reader)
                    for field in ("name","category","summary_zh","summary","source"):
                        value=record.get(field)
                        if value:
                            reader.insert("end",FIELD_NAMES[field]+"："+
                                          (" / ".join(value) if isinstance(value,list) else value)+"\n\n")
                    reader.configure(state="disabled")
                def restore(_event=None):
                    sub.destroy()
                    win.grab_set()
                    table.focus_set()
                sub.protocol("WM_DELETE_WINDOW",restore)
                sub.bind("<Escape>",restore)
                ttk.Button(panel,text="关闭",command=restore).grid(row=1,column=1,sticky="e",pady=(8,0))
                return
            shown=visible_row(key)
            original=originals[row["id"]] if originals is not None else None
            fields=("summary_zh","category") if original is not None else ("name","summary","summary_zh","category")
            if row["type"]=="project":
                fields+=("url","startup")
            sub,panel=self.dialog("查看草稿" if key in duplicates else "编辑草稿")
            self.display.size(sub,*( (580,570) if row["type"]=="project" else (540,500) if row["type"]=="role" else (540,415) ))
            variables={}
            for field in fields:
                ttk.Label(panel,text="项目描述" if row["type"]=="project" and field=="summary" else FIELD_NAMES[field]).pack(anchor="w",pady=(2,2))
                value=shown[field] if field!="category" else " / ".join(shown[field])
                var=variables[field]=tk.StringVar(master=sub,value=value)
                existing=project_current.get(key,{})
                locked=key in duplicates or (original and original[field] not in ("",[],["待分类"])) or (
                    existing and (field=="name" or existing.get(field) not in (None,"",[],["待分类"])))
                if field=="startup":
                    area=ttk.Frame(panel)
                    area.pack(fill="both",expand=True)
                    editor=self.text_widget(area,3)
                    self.scrolled(area,editor)
                    editor.insert("1.0",value)
                    if locked:
                        editor.configure(state="disabled")
                    variables[field]=editor
                elif field=="category" and not locked:
                    ttk.Combobox(panel,textvariable=var,values=category_choices).pack(fill="x",pady=(0,6))
                else:
                    ttk.Entry(panel,textvariable=var,state="readonly" if locked else "normal").pack(fill="x",pady=(0,6))
            if row["type"]=="role":
                ttk.Label(panel,text="原提示词").pack(anchor="w")
                prompt=self.text_widget(panel,5)
                prompt.pack(fill="both",expand=True)
                prompt.insert("1.0",row["content"])
                prompt.configure(state="disabled")
            error=tk.StringVar(master=sub)
            ttk.Label(panel,textvariable=error,style="Muted.TLabel",wraplength=490).pack(anchor="w",pady=5)
            def close(_event=None):
                sub.destroy()
                win.grab_set()
                table.focus_set()
            sub.protocol("WM_DELETE_WINDOW",close)
            sub.bind("<Escape>",close)
            ttk.Button(panel,text="关闭" if key in duplicates else "取消",command=close).pack(side="right")
            def save():
                try:
                    patch={field:var.get("1.0","end-1c") if isinstance(var,tk.Text) else var.get() for field,var in variables.items()}
                    edits[i]={**row,**core.validated({**row,**patch})}
                except ValueError as err:
                    error.set(str(err))
                    return
                recalculate()
                close()
            if key not in duplicates:
                ttk.Button(panel,text="保存草稿",command=save,style="Primary.TButton").pack(side="right",padx=7)
        def plan(records):
            current=records
            report=[]
            added=[]
            if originals is not None:
                by_id={row["id"]:row for row in current}
                suggestions={}
                for key in checked:
                    row=edits[int(key)]
                    original=originals[row["id"]]
                    if by_id.get(row["id"])==original:
                        suggestions[row["id"]]={f:row[f] for f in ("summary_zh","category","keywords") if original[f]!=row[f]}
                current,report=core.apply_skill_organization(current,suggestions)
            else:
                groups=[[] for _ in (specs or [None])]
                for i,(group,_) in enumerate(drafts):
                    if str(i) in checked:
                        groups[group].append(edits[i])
                for i,rows in enumerate(groups):
                    if not rows:
                        continue
                    name,location,source=specs[i] if specs else ("","","")
                    current,new,_=core.merge_entries(current,rows,name,location,bundle_source=source if name else "",
                                                      fill_blanks="project",report=report)
                    added.extend(new)
            return current,report,added
        def refresh_changed_catalog():
            latest=core.load_catalog(self.catalog)
            if latest["revision"]==self.state["revision"]:
                return False
            previous_report=plan(self.state["records"])[1]
            old_checked=set(checked)
            self.state=latest
            self.index();self.refresh_tree();self.render()
            try:
                history=json.loads(self.history_path.read_text(encoding="utf-8")) if self.history_path.exists() else []
                if isinstance(history,list):
                    self.history=history
            except (OSError,ValueError):
                pass
            recalculate()
            current_report=plan(latest["records"])[1]
            before={(row["id"],row["status"],row["reason"]):row["name"] for row in previous_report}
            after={(row["id"],row["status"],row["reason"]):row["name"] for row in current_report}
            changed=list(dict.fromkeys(
                [edits[int(key)]["name"] for key in sorted(old_checked-checked,key=int)] +
                [before[key] for key in before.keys()-after.keys()] + [after[key] for key in after.keys()-before.keys()]))
            message="目录已被其他窗口更新，已重新计算本批变更。"
            if changed:
                message+="请复核："+ "、".join(changed[:4]) + ("等" if len(changed)>4 else "") + "。"
            feedback.set(message+"确认后可重新提交。")
            return True
        def inspect_plan():
            if saving or not checked:
                return
            try:
                if refresh_changed_catalog() and not checked:
                    return
                current,report,_=plan(self.state["records"])
            except (OSError,ValueError) as error:
                feedback.set("无法预览："+str(error))
                return
            sub,panel=self.dialog("提交变更预览")
            self.display.size(sub,770,500,(570,340))
            frame=ttk.Frame(panel)
            frame.pack(fill="both",expand=True)
            reader=self.text_widget(frame)
            self.scrolled(frame,reader)
            labels={"added":"新增","updated":"补齐或更新","reused":"沿用"}
            old={row["id"]:row for row in self.state["records"]}
            names={row["id"]:row["name"] for row in current}
            reader.insert("end"," · ".join(f"{title} {sum(row['status']==status for row in report)}"
                          for status,title in labels.items())+f" · 未勾选 {len(indices)-len(checked)}\n\n")
            for status,title in labels.items():
                rows=[row for row in report if row["status"]==status]
                if rows:
                    reader.insert("end",title+"\n"+"\n".join(row["name"]+"  "+row["reason"] for row in rows)+"\n\n")
            for bundle in current:
                if bundle["type"]=="bundle" and bundle!=old.get(bundle["id"]):
                    reader.insert("end",f"套装：{bundle['name']}（提交后 {len(bundle['refs'])} 个成员）\n"+
                                  "\n".join(names.get(ref["id"],ref["id"]) for ref in bundle["refs"])+"\n\n")
            reader.configure(state="disabled")
            def restore(_event=None):
                sub.destroy()
                win.grab_set()
                inspect.focus_set()
            sub.protocol("WM_DELETE_WINDOW",restore)
            sub.bind("<Escape>",restore)
            ttk.Button(panel,text="返回审核",command=restore).pack(side="right",pady=(8,0))
            reader.focus_set()
        def commit():
            nonlocal saving
            if self.running or not checked:
                return
            try:
                if refresh_changed_catalog():
                    inspect.focus_set()
                    return
                current,report,added=plan(self.state["records"])
            except (OSError,ValueError) as error:
                feedback.set("无法保存："+str(error))
                return
            saving=True
            cancel.state(["disabled"])
            feedback.set("正在保存所选条目…")
            refresh()
            def completed():
                win.destroy()
                if resumed:
                    try:
                        self.import_draft_path.unlink(missing_ok=True)
                    except OSError:
                        self.status.set(self.status.get()+"；已导入，未能清理本机草稿")
                if added:
                    target=next((row for row in added if row["type"]=="bundle"),added[0])
                    self.query.set("")
                    self.tree.selection_set("all")
                    self.render()
                    self.focus_record(target["id"])
            def failed(error):
                nonlocal saving
                saving=False
                cancel.state(["!disabled"])
                feedback.set("保存失败："+str(error)+"。已保留当前勾选和修改。")
                try:
                    refresh_changed_catalog()
                except (OSError,ValueError) as reload_error:
                    feedback.set(f"保存失败：{error}。无法重新读取目录：{reload_error}")
                refresh()
                submit.focus_set()
            self.import_delta(label,current,report,completed,failed)
        def keep_draft():
            if saving:
                return
            if not resumed and self.import_draft_path.exists() and not messagebox.askyesno(
                    "替换已保留的草稿","已有一份本机导入草稿。要用这批草稿替换它吗？",parent=win):
                return
            payload={"version":1,"label":label,"drafts":[(group,edits[int(key)]) for key,(group,_) in zip(indices,drafts)],
                     "specs":specs,"originals":originals,"skipped":skipped,"recommended":recommended,
                     "checked":sorted(checked,key=int),"filter":filter_name.get(),"focus":table.focus(),
                     "yview":table.yview()[0],"xview":table.xview()[0]}
            try:
                core.atomic_json(self.import_draft_path,payload)
            except (OSError,ValueError) as error:
                feedback.set("无法保留草稿："+str(error))
                return
            win.destroy()
            self.status.set("草稿已保留，可从「设置 → 继续审核草稿」打开。")
        def close(_event=None):
            if not saving:
                if resumed:
                    choice=messagebox.askyesnocancel("保留导入草稿？",
                            "选择「是」保留本次修改；选择「否」放弃本批草稿。",parent=win)
                    if choice is None:
                        return
                    if choice:
                        keep_draft()
                        return
                    try:
                        self.import_draft_path.unlink(missing_ok=True)
                    except OSError as error:
                        feedback.set("无法放弃草稿："+str(error))
                        return
                win.destroy()
        status_filter=ttk.Combobox(category_bar,textvariable=filter_name,state="readonly",width=10,
                                   values=("全部状态","新增","已存在","待补全","未勾选"))
        status_filter.pack(side="left",padx=(0,8))
        status_filter.bind("<<ComboboxSelected>>",apply_filter)
        ttk.Label(category_bar,text="分类").pack(side="left",padx=(0,7))
        category_box=ttk.Combobox(category_bar,state="readonly",width=24,values=("各自的建议分类",*category_choices))
        category_box.current(0)
        category_box.pack(side="left",fill="x",expand=True)
        apply_selected=ttk.Button(category_bar,text="应用到高亮项",command=lambda:set_category(table.selection()))
        apply_selected.pack(side="left",padx=6)
        apply_checked=ttk.Button(category_bar,text="应用到勾选项",command=lambda:set_category(checked))
        apply_checked.pack(side="right")
        ttk.Button(footer,text="全选可导入项",command=lambda:set_checked(table.get_children(),True)).pack(side="left")
        ttk.Button(footer,text="取消全选",command=lambda:set_checked(indices,False)).pack(side="left",padx=6)
        edit=self.decorate(ttk.Button(footer,text="查看或编辑草稿",command=edit_draft,state="disabled"),"edit")
        edit.pack(side="left")
        cancel=ttk.Button(footer,text="取消",width=0,command=close)
        cancel.pack(side="right")
        win.protocol("WM_DELETE_WINDOW",close)
        win.bind("<Escape>",close)
        submit=self.decorate(ttk.Button(footer,text="导入所选",command=commit,style="Primary.TButton"),"add")
        submit.pack(side="right",padx=7)
        inspect=ttk.Button(bar,text="预览变更",command=inspect_plan)
        inspect.grid(row=0,column=1,sticky="e",padx=(6,0))
        keep=ttk.Button(detail_header,text="保留草稿",command=keep_draft)
        keep.pack(side="right")
        table.bind("<Button-1>",click)
        table.bind("<space>",toggle)
        table.bind("<Control-a>",lambda _e:(set_checked(table.get_children(),True),"break")[1])
        table.bind("<Return>",edit_draft)
        def double_click(event):
            if table.identify_row(event.y) and table.identify_column(event.x)!="#1":
                edit_draft()
        table.bind("<Double-Button-1>",double_click)
        table.bind("<<TreeviewSelect>>",lambda _e:refresh())
        recalculate(initial=True)
        if resumed:
            filter_name.set(resumed.get("filter","全部状态"))
            apply_filter()
        visible=table.get_children()
        focus=resumed.get("focus") if resumed else None
        if visible:
            key=focus if focus in visible else visible[0]
            table.focus(key)
            table.selection_set(key)
        table.focus_set()
        if resumed:
            win.update_idletasks()
            table.yview_moveto(resumed.get("yview",0))
            table.xview_moveto(resumed.get("xview",0))
        refresh()

    def translate_catalog(self):
        if self.running:
            return
        entries=core.translation_inputs(self.state["records"])
        if not entries:
            messagebox.showinfo("补齐中文","没有需要翻译的用途或选择理由。",parent=self.root)
            return
        config=self.settings.get("ai",{})
        if not all(config.get(k) for k in ("base","model")):
            self.ai_settings(self.translate_catalog)
            return
        batch=entries[:64]
        if not messagebox.askyesno("补齐中文",f"将本批 {len(batch)} 段用途或选择理由发送至 {core.endpoint(config['base'])}，补齐中文版。继续？",parent=self.root):
            return
        try:
            key=core.unseal_key(config.get("key",""))
        except (ValueError,OSError) as exc:
            messagebox.showerror("无法读取 API Key",str(exc),parent=self.root)
            return
        def finish(translations):
            rows=deepcopy(self.state["records"])
            by_id={row["id"]:row for row in rows}
            n=0
            for i,value in translations.items():
                iid,step,source=batch[i]
                row=by_id.get(iid)
                if not row:
                    continue
                if step is None and row.get("summary")==source and not row.get("summary_zh"):
                    row["summary_zh"]=value
                    n+=1
                elif step is not None and step<len(row.get("refs",[])):
                    ref=row["refs"][step]
                    if ref.get("note")==source and not ref.get("note_zh"):
                        ref["note_zh"]=value
                        n+=1
            if n:
                self.try_save(rows,f"已补齐 {n} 段中文 · 剩余 {len(core.translation_inputs(rows))} 段")
            else:
                self.status.set("这次没有可写入的中文结果")
        self.background("正在补齐中文用途和选择理由…",lambda:core.translate_descriptions(config,key,batch),finish,exclusive=self.translation_button)

    def manage_roots(self):
        win, body=self.dialog("管理导入目录")
        listing=tk.Listbox(body,width=58,height=8,bg=PANEL,fg=TEXT,selectbackground="#2e5544")
        listing.pack(fill="both",expand=True,pady=(0,8))
        for path in self.settings.get("roots",[]):
            listing.insert("end",path)
        def remove():
            if listing.curselection():
                i=listing.curselection()[0]; roots=self.settings.get("roots",[])[:];roots.pop(i)
                if self.save_settings({**self.settings,"roots":roots}):
                    listing.delete(i)
        ttk.Button(body,text="移除所选目录",command=remove).pack(side="left")
        ttk.Button(body,text="关闭",command=win.destroy).pack(side="right")

    def save_settings(self, settings):
        try:
            core.atomic_json(self.settings_path,settings)
        except OSError as err:
            messagebox.showerror("无法保存设置",str(err),parent=self.root)
            return False
        self.settings=settings
        return True

    def ai_settings(self, next_step=None):
        win,body=self.dialog("AI 设置")
        config=self.settings.get("ai",{})
        base=tk.StringVar(master=win,value=config.get("base","https://api.openai.com/v1"))
        model=tk.StringVar(master=win,value=config.get("model",""))
        key=tk.StringVar(master=win)
        allow_lan_http=tk.BooleanVar(master=win,value=config.get("allow_lan_http") is True)
        feedback=tk.StringVar(master=win,value="尚未测试连接。")
        tested=None
        testing=False
        fields=ttk.Frame(body)
        fields.grid(row=0,column=0,sticky="ew")
        body.columnconfigure(0,weight=1)
        widgets=[]
        key_label=ttk.Label(fields,text="API Key"+("（已保存，留空保留）" if config.get("key") else "（可选）"))
        for label,var,mask in [("API 地址",base,""),("模型名称",model,""),("",key,"●")]:
            (ttk.Label(fields,text=label) if label else key_label).pack(anchor="w")
            entry=ttk.Entry(fields,textvariable=var,show=mask,width=43)
            entry.pack(fill="x",pady=(2,9))
            widgets.append(entry)
        ttk.Label(fields,text="思考强度").pack(anchor="w")
        level_codes={label:code for code,label in core.REASONING_LEVELS.items()}
        effort=tk.StringVar(master=win,value=core.REASONING_LEVELS.get(config.get("reasoning_effort",""),"服务默认"))
        effort_field=ttk.Combobox(fields,textvariable=effort,values=tuple(level_codes),state="readonly")
        effort_field.pack(fill="x",pady=(2,9))
        consent=ttk.Checkbutton(fields,text="允许通过局域网 HTTP 发送 Key（未加密）",variable=allow_lan_http)
        consent.pack(anchor="w",pady=(0,8))
        message=ttk.Label(body,textvariable=feedback,wraplength=505,style="Muted.TLabel",justify="left")
        message.grid(row=1,column=0,sticky="nw",pady=(3,12))
        body.rowconfigure(1,weight=1)
        row=ttk.Frame(body)
        row.grid(row=2,column=0,sticky="ew")
        body.bind("<Configure>",lambda event:message.configure(wraplength=max(180,event.width-32)))

        def values():
            now={"base":base.get().strip(),"model":model.get().strip()}
            if level := level_codes[effort.get()]:
                now["reasoning_effort"]=level
            url=core.endpoint(now["base"])
            if not now["model"]:
                raise ValueError("请填写模型名称。")
            entered=key.get().strip()
            if not entered and config.get("key") and core.endpoint(now["base"])!=core.endpoint(config["base"]):
                raise ValueError("API 地址已更改，请重新填写这个地址使用的 Key。")
            token=entered or core.unseal_key(config.get("key",""))
            if url.lower().startswith("http://") and allow_lan_http.get():
                now["allow_lan_http"]=True
            core.validate_api_key(url,token,allow_lan_http=now.get("allow_lan_http", False))
            return now,token

        def save():
            nonlocal config,tested
            if testing:
                return
            try:
                now,token=values()
                verified=tested==(now,token)
                saved={**now,**({"key":core.seal_key(token)} if token else {})}
                if not self.save_settings({**self.settings,"ai":saved}):
                    feedback.set("未保存：无法写入本机设置。")
                    return
                config=saved
                key.set("")
                if verified:
                    tested=(now,token)
                key_label.configure(text="API Key（已保存，留空保留）" if token else "API Key（可选）")
                status="已保存，连接测试通过。" if verified else "已保存到本机；当前配置尚未通过连接测试。"
                feedback.set(status)
                self.status.set("AI 设置已保存")
                if next_step:
                    win.destroy()
                    next_step()
            except (ValueError,OSError) as err:
                feedback.set(str(err))

        def verify():
            nonlocal testing,tested
            if self.running:
                feedback.set("有其他任务正在处理，请稍后再测试。")
                return
            try:
                now,token=values()
            except (ValueError,OSError) as err:
                feedback.set(str(err));return
            tested=None
            testing=True
            feedback.set("正在测试："+core.endpoint(now["base"]))
            for widget in (*widgets,effort_field,consent,save_button,test):
                widget.state(["disabled"])
            def done(error=None):
                nonlocal testing,tested
                testing=False
                if win.winfo_exists():
                    for widget in (*widgets,effort_field,consent,save_button,test):
                        widget.state(["!disabled"])
                    if error:
                        feedback.set(str(error))
                    else:
                        tested=(now,token)
                        feedback.set("连接成功，模型已响应。保存后生效。")
                        self.status.set("AI 连接成功")
            self.background("正在测试 AI 连接…",lambda:core.test_connection(now,token),lambda _:done(),done)

        def edited(*_):
            nonlocal tested
            tested=None
            if not testing:
                feedback.set("配置已更改，尚未测试。")

        for var in (base,model,key,effort,allow_lan_http):
            var.trace_add("write",edited)
        def address_edited(*_):
            if allow_lan_http.get():
                allow_lan_http.set(False)
        base.trace_add("write",address_edited)
        test=ttk.Button(row,text="测试连接",command=verify)
        test.pack(side="left")
        save_button=ttk.Button(row,text="保存",style="Primary.TButton",command=save)
        save_button.pack(side="right")
        ttk.Button(row,text="关闭",command=win.destroy).pack(side="right",padx=7)
        if config.get("key"):
            def forget():
                settings={**self.settings,"ai":{k:v for k,v in config.items() if k!="key"}}
                if self.save_settings(settings):
                    win.destroy();self.status.set("已清除 API Key")
            ttk.Button(row,text="清除已保存 Key",command=forget).pack(side="left",padx=8)
        win.update_idletasks()
        min_width=max(545,win.winfo_reqwidth())
        min_height=win.winfo_reqheight()+message.winfo_reqheight()*3
        win.minsize(min_width,min_height)
        win.geometry(f"{min_width}x{min_height}")
        widgets[1].focus_set()
        return win

    def ai_dialog(self, prefills=None, *, kind="", discovery_notes=(), project_target=None):
        config=self.settings.get("ai",{})
        if not all(config.get(k) for k in ("base","model")):
            self.ai_settings(lambda:self.ai_dialog(prefills,kind=kind,discovery_notes=discovery_notes,project_target=project_target))
            return
        mode=prefills[0].kind if prefills and prefills[0].root else ""
        win,body=self.dialog("识别项目目录" if mode=="project" else "识别角色目录" if mode=="role" else "识别文件和文字")
        self.display.size(win,690,510 if mode else 610,(520,380 if mode else 485))
        footer=ttk.Frame(body)
        footer.pack(side="bottom",fill="x")
        sources=list(prefills or [])
        picked_errors=[]
        canceled=threading.Event()
        pending=False
        job=None
        selection=ttk.Frame(body);selection.pack(fill="x")
        info=tk.StringVar(value="未选择文件")
        try:
            endpoint=core.endpoint(config["base"])
        except ValueError as err:
            messagebox.showerror("AI 设置",str(err),parent=win)
            win.destroy()
            return
        feedback=tk.StringVar(master=win,value="等待开始 · 尚未发送" if mode else "")
        if mode:
            ttk.Label(selection,text=str(prefills[0].root),style="Detail.TLabel",wraplength=585).pack(anchor="w")
        elif kind:
            ttk.Label(body,text=core.LABELS[kind],style="Detail.TLabel").pack(anchor="w")
        ttk.Label(body,text="发送至 "+endpoint,style="Muted.TLabel",wraplength=620).pack(anchor="w",pady=(5,4))
        attached=ttk.Treeview(body,show="tree",selectmode="extended",height=4)
        attached.pack(fill="x")
        def paint_files():
            attached.delete(*attached.get_children())
            for i,source in enumerate(sources):
                attached.insert("","end",str(i),text=(core.LABELS[source.kind]+" · " if source.kind else "")+source.name)
            info.set(f"{len(sources)} 份待发送"+(f" · {len(picked_errors)} 份未读取" if picked_errors else ""))
        def choose():
            picks=filedialog.askopenfilenames(parent=win,filetypes=[("文本资料","*.md *.txt *.yaml *.yml *.json *.toml *.prompt"),("所有文件","*.*")])
            if not picks:
                return
            picked_errors.clear()
            known={source.path for source in sources}
            for path in picks:
                try:
                    item=core.role_source(path) if kind=="role" else replace(core.source_file(path),kind=kind)
                    if item.path not in known:
                        sources.append(item)
                        known.add(item.path)
                except (OSError,ValueError) as err:
                    picked_errors.append({"status":"skipped","id":"","name":Path(path).name,"source":str(path),"reason":str(err)})
            paint_files()
            feedback.set(picked_errors[0]["reason"] if picked_errors else "")
        def remove():
            for i in sorted((int(iid) for iid in attached.selection()),reverse=True):
                sources.pop(i)
            paint_files()
        choose_button=ttk.Button(selection,text="选择资料文件…",command=choose)
        remove_button=ttk.Button(selection,text="移除所选",command=remove)
        if not mode:
            choose_button.pack(side="left")
        if mode!="project":
            remove_button.pack(side="left",padx=5)
        ttk.Label(selection,textvariable=info,style="Muted.TLabel").pack(side="left",padx=8)
        if not mode:
            ttk.Label(body,text="或粘贴资料").pack(anchor="w",pady=(9,3))
        self_text=self.text_widget(body,9);self_text.pack(fill="both",expand=True)
        if mode:
            self_text.pack_forget()
        ttk.Label(footer,textvariable=feedback,wraplength=self.display.px(450),style="Muted.TLabel").pack(fill="x",pady=(8,4))
        progress=ttk.Progressbar(footer,mode="indeterminate")
        def close(_event=None):
            if pending:
                canceled.set()
                progress.stop()
                self.end_background(job)
                self.status.set("已取消入库；已发出的请求可能仍在处理")
            win.destroy()
        btn=ttk.Button(footer,text="开始 AI 分析",width=0,style="Primary.TButton")
        btn.pack(side="right")
        cancel=ttk.Button(footer,text="取消",width=0,command=close)
        cancel.pack(side="right",padx=(0,6))
        win.protocol("WM_DELETE_WINDOW",close)
        win.bind("<Escape>",close)
        def run():
            nonlocal pending,job
            if pending or self.running:
                return
            text=self_text.get("1.0","end-1c").strip()
            supplied=[*sources,*([core.Source("粘贴的资料",text,kind=kind)] if text else [])]
            try:
                clean=core.prepare_sources(supplied)
                token=core.unseal_key(config.get("key",""))
            except (ValueError,OSError) as err:
                feedback.set(str(err));return
            pending=True
            btn.configure(text="正在分析…")
            for control in (choose_button,remove_button):
                control.state(["disabled"])
            self_text.configure(state="disabled")
            cancel.configure(text="取消本次导入")
            feedback.set("正在识别资料，等待 AI 响应…")
            progress.pack(fill="x",before=btn,pady=(0,8))
            progress.start(15)
            def reset():
                nonlocal pending
                pending=False
                if win.winfo_exists():
                    progress.stop()
                    progress.pack_forget()
                    btn.configure(text="开始 AI 分析")
                    for control in (choose_button,remove_button):
                        control.state(["!disabled"])
                    self_text.configure(state="normal")
                    cancel.configure(text="取消")
            def worker():
                reports=[*discovery_notes,*picked_errors]
                entries,_=core.extract_entries(config,token,supplied,clean,report=reports,cancelled=canceled.is_set)
                return entries,reports
            def success(result):
                reset()
                if canceled.is_set():
                    return
                entries,reports=result
                if project_target:
                    entries=[{**row,"_project_target":project_target} for row in entries if row["type"]=="project"]
                if win.winfo_exists():
                    win.destroy()
                self.review_import("AI 导入",[(0,row) for row in entries],skipped=reports)
            def failure(err):
                reset()
                if canceled.is_set():
                    self.status.set("已取消本次导入")
                    return
                if win.winfo_exists():
                    feedback.set(str(err))
                else:
                    self.status.set("AI 导入失败："+str(err))
            job=self.background("正在识别所选资料…",worker,success,failure,exclusive=btn)
        btn.configure(command=run)
        paint_files()
        (btn if mode else self_text).focus_set()

    def export(self):
        if self.running:
            return
        file=filedialog.asksaveasfilename(parent=self.root,defaultextension=".zip",initialfile="AI兵器谱-便携备份.zip",
                                          filetypes=[("便携备份","*.zip")])
        if file:
            state=self.state
            self.background("正在打包目录和 Skill 资源…",lambda:backup_tools.export_bundle(Path(file),state,self.data),
                            lambda _:self.status.set("已导出便携备份"),
                            lambda err:messagebox.showerror("无法导出",str(err),parent=self.root))

    def restore(self):
        if self.running:
            return
        file=filedialog.askopenfilename(parent=self.root,filetypes=[("便携备份","*.zip"),("旧版目录备份","*.json")])
        if file:
            path=Path(file)
            if path.suffix.lower()==".zip":
                revision=self.state["revision"]
                def failure(error):
                    messagebox.showerror("无法恢复",str(error),parent=self.root)
                def restored(state):
                    self.state=state
                    self.index();self.refresh_tree();self.render()
                    self.status.set("已恢复便携备份")
                def viewed(info):
                    count, skills, missing, projects, token=info
                    detail=f"将用备份中的 {count} 条记录替换当前目录，包含 {skills} 个 Skill 资源包。"
                    for label,names in (("未打包的 Skill",missing),("找不到本地路径的项目",projects)):
                        if names:
                            detail+=f"\n{label} {len(names)} 项："+"、".join(names[:4])
                            if len(names)>4:
                                detail+="等"
                    if messagebox.askyesno("预览恢复",detail,parent=self.root):
                        self.background("正在恢复便携备份…",lambda:backup_tools.restore_bundle(path,self.catalog,revision,token),
                                        restored,failure)
                self.background("正在检查备份…",lambda:backup_tools.preview(path),viewed,failure)
                return
            try:
                backup=core.load_catalog(path)
                if messagebox.askyesno("恢复备份",f"用备份中的 {len(backup['records'])} 条记录替换当前目录？",parent=self.root):
                    self.try_save(backup["records"],"已恢复备份")
            except (ValueError,OSError) as err:
                messagebox.showerror("无法恢复",str(err),parent=self.root)


    def about(self):
        messagebox.showinfo("关于 AI兵器谱",f"AI兵器谱 1.0.0\n个人 AI 工具库\n\n数据目录：{self.catalog.parent}",parent=self.root)


def main(data=core.DATA):
    enable_dpi_awareness()
    root=tk.Tk()
    try:
        App(root,data=data)
    except (ValueError,OSError) as err:
        messagebox.showerror("无法启动 AI兵器谱",str(err),parent=root)
        root.destroy()
        return
    root.mainloop()
