# Copyright (c) 2026 Num58
# SPDX-License-Identifier: MIT
"""Side-by-side reader for catalog entries and task recommendations."""

from collections.abc import Mapping
import tkinter as tk
from tkinter import ttk

from desktop_core import LABELS, localized_text
from desktop_display import Display


def _get(recommendation, field):
    if isinstance(recommendation, Mapping):
        return recommendation.get(field) or ""
    return getattr(recommendation, field, "") or ""


def comparison_data(rows, recommendations=None):
    recommendations = recommendations or {}
    columns = []
    for row in rows:
        note = recommendations.get(row["id"])
        badge, reason, task = (_get(note, field) for field in ("badge", "reason", "task_name"))
        if reason:
            reason=localized_text(reason,reason=True)
        context = " · ".join(x for x in (task, badge) if x)
        why = "\n".join(x for x in (context, reason) if x)
        evidence = row.get("verification", "")
        columns.append({
            "name": row["name"],
            "type": LABELS.get(row["type"], row["type"]),
            "summary": localized_text(row.get("summary",""),row.get("summary_zh","")),
            "recommendation": why,
            "location": row.get("location") or "",
            "category": " / ".join(row.get("category", [])),
            "source": row.get("url") or row.get("source") or "",
            "verification": evidence.strip() if isinstance(evidence, str) and evidence.strip() else "未验证",
        })
    return columns


def show_comparison(app, rows, recommendations=None):
    rows = list(rows)
    if not 2 <= len(rows) <= 3:
        raise ValueError("请选择 2 至 3 个条目。")
    root = getattr(app, "root", app)
    opener = root.focus_get()
    restore_focus = lambda: opener.focus_set() if opener is not None and opener.winfo_exists() else None
    if hasattr(app, "dialog"):
        win, frame = app.dialog("条目对比")
    else:
        win = tk.Toplevel(root)
        win.title("条目对比")
        win.transient(root)
        win.grab_set()
        frame = ttk.Frame(win, padding=16)
        frame.pack(fill="both", expand=True)

    def close():
        win.destroy()
        restore_focus()

    win.protocol("WM_DELETE_WINDOW", close)
    win.bind("<Escape>", lambda _: close())
    display = app.display if hasattr(app, "display") else Display(root)
    display.size(win,950,600,(600,400))
    frame.columnconfigure(0, weight=1)
    frame.rowconfigure(1, weight=1)
    ttk.Label(frame, text="并排对比", style="Detail.TLabel").grid(row=0, column=0, sticky="w", pady=(0, 12))
    footer = ttk.Frame(frame)
    footer.grid(row=2, column=0, sticky="ew", pady=(12, 0))
    close_btn = ttk.Button(footer, text="关闭", command=close)
    close_btn.pack(side="right")

    comparison = ttk.Frame(frame)
    comparison.grid(row=1, column=0, sticky="nsew")
    comparison.columnconfigure(0, weight=1)
    comparison.rowconfigure(0, weight=1)
    style = ttk.Style(root)
    canvas = tk.Canvas(comparison, highlightthickness=0, borderwidth=0,
                       bg=style.lookup("TFrame", "background") or root.cget("background"))
    scrollbar = ttk.Scrollbar(comparison, orient="vertical", command=canvas.yview)
    canvas.configure(yscrollcommand=scrollbar.set)
    canvas.grid(row=0, column=0, sticky="nsew")
    scrollbar.grid(row=0, column=1, sticky="ns")
    content = ttk.Frame(canvas)
    window_id = canvas.create_window((0, 0), window=content, anchor="nw")
    content.bind("<Configure>", lambda _event: canvas.configure(scrollregion=canvas.bbox("all")))

    columns = comparison_data(rows, recommendations)
    headers = [("name", "条目"), ("type", "类型"), ("summary", "适合做什么"),
               ("recommendation", "任务推荐"), ("category", "分类"),
               ("location", "位置"), ("source", "来源或入口"), ("verification", "验证记录")]
    label_width, cells = display.px(102), []
    content.columnconfigure(0, minsize=label_width)
    for i in range(len(columns)):
        content.columnconfigure(i + 1, weight=1, uniform="item")
    for index, (key, title) in enumerate(headers):
        grid_row = index * 2
        ttk.Label(content, text=title, style="Muted.TLabel").grid(row=grid_row, column=0, sticky="nw", padx=(2, 8), pady=9)
        for j, column in enumerate(columns, 1):
            value = column[key] or "—"
            value_style = "Detail.TLabel" if key == "name" else (
                "Muted.TLabel" if not column[key] or (key == "verification" and value == "未验证") else "TLabel"
            )
            label = ttk.Label(content, text=value, style=value_style, justify="left")
            label.grid(row=grid_row, column=j, sticky="new", padx=(9, 9), pady=9)
            cells.append(label)
        ttk.Separator(content).grid(row=grid_row + 1, column=0, columnspan=len(columns) + 1, sticky="ew")

    def resize(event):
        canvas.itemconfigure(window_id, width=event.width)
        width = max(display.px(110), (event.width - label_width) // len(columns) - display.px(20))
        for label in cells:
            label.configure(wraplength=width)

    canvas.bind("<Configure>", resize)
    win.bind("<MouseWheel>", lambda event: canvas.yview_scroll(-1 if event.delta > 0 else 1, "units") if event.delta else None)
    win.bind("<Prior>", lambda _event: canvas.yview_scroll(-1, "pages"))
    win.bind("<Next>", lambda _event: canvas.yview_scroll(1, "pages"))
    close_btn.focus_set()
    return win
