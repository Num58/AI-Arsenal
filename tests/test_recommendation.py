import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
import time
import tkinter as tk
from tkinter import ttk
import unittest
from unittest.mock import patch

import desktop_core as core
from desktop_recommend import recommend
from desktop_ui import App


ROWS = [
    core.validated({"id": "summary", "name": "汇总流程", "type": "workflow", "summary_zh": "汇总工作流程"}),
    core.validated({"id": "draft", "name": "草稿整理", "type": "skill", "summary_zh": "汇总草稿"}),
]
INTENT = {"understanding": "生成汇总草稿，不发送。", "terms": ["汇总"]}
RANK = {"choices": [{"id": "made-up", "reason": "不存在"}, {"id": "summary", "reason": "整理与核对汇总"}],
        "alternatives": [{"id": "draft", "reason": "只需要生成草稿时使用", "steps":[1]}]}


def descendants(widget):
    for child in widget.winfo_children():
        yield child
        yield from descendants(child)


class RecommendationTests(unittest.TestCase):
    def test_review_before_delivery_keeps_plan_and_previews_handoff_prompt(self):
        demand = ("我在整理一套测试流程：支持用例增删改查，AI 只做识别分类，人工核对后再成为正式用例。"
                  "先说明你的理解，我确认没问题后再输出完整方案。")
        rows = [
            core.validated({"id": "qa-expert", "type": "role", "name": "qa-expert", "summary_zh": "制定测试策略",
                            "content": "核对范围。"}),
            core.validated({"id": "test-automator", "type": "role", "name": "test-automator",
                            "summary_zh": "搭建自动化测试框架", "content": "评审接口。"}),
            core.validated({"id": "guided-method", "type": "skill", "name": "guided-method",
                            "summary_zh": "逐项确认范围与判定规则"}),
            core.validated({"id": "unrelated", "type": "skill", "name": "unrelated", "summary_zh": "编写旅行计划"}),
        ]
        intent = {"understanding": "组合测试框架执行核对，AI 仅提出草稿，人工审核后生效。",
                  "question": "请确认需求理解，确认后再撰写方案。", "steps": [
                      {"title": "测试策略", "action": "核对覆盖范围和判定规则。", "terms": ["测试策略"]},
                      {"title": "测试框架", "action": "评审适配接口和模拟数据。", "terms": ["测试框架"],
                       "skill_terms": ["判定规则"]}]}
        rank = {"choices": [{"id": "qa-expert", "reason": "评审覆盖与判定规则。", "steps": [1]},
                            {"id": "test-automator", "reason": "评审适配和自动执行。", "steps": [2]}]}
        with TemporaryDirectory() as folder:
            root = tk.Tk()
            try:
                path = Path(folder) / "catalog.json"
                core.save_catalog(core.load_catalog(path), rows, path)
                app = App(root, folder, [])
                app.settings["ai"] = {"base": "http://localhost:9999", "model": "fixture"}
                app.recommend_button.invoke()
                panel = app.recommendation
                panel.input.insert("1.0", demand)
                with patch("desktop_core._request", side_effect=map(json.dumps, (intent, rank))) as request:
                    panel.primary.invoke()
                    end = time.monotonic() + 4
                    while (panel.job or request.call_count < 2) and time.monotonic() < end:
                        root.update()
                        time.sleep(.01)
                    self.assertEqual(request.call_count, 2)
                    sent = json.loads(request.call_args_list[1].args[2][1]["content"])
                    self.assertTrue(sent["review_before_delivery"])
                    self.assertIn("guided-method", [row["id"] for row in sent["candidates"]])
                    self.assertIn("guided-method", sent["steps"][1]["candidate_ids"])
                    self.assertNotIn("unrelated", [row["id"] for row in sent["candidates"]])
                contents = panel.answer.get("1.0", "end")
                for word in ("我的理解", "待确认", "需要确认", "拟议步骤与工具", "qa-expert", "test-automator"):
                    self.assertIn(word, contents)
                self.assertEqual(panel.primary.cget("text"), "交给客户端…")
                handoff = panel.handoff()
                button = lambda win, label: next(w for w in descendants(win)
                                                if isinstance(w, ttk.Button) and w.cget("text") == label)
                button(handoff, "预览提示词…").invoke()
                preview = next(w for w in descendants(root)
                               if isinstance(w, tk.Toplevel) and w.title() == "交接提示词")
                prompt = next(w for w in descendants(preview) if isinstance(w, tk.Text)).get("1.0", "end-1c")
                for word in ("待核对的需求理解", "等我明确确认后再撰写", "qa-expert", "test-automator",
                             "catalog_check_plan"):
                    self.assertIn(word, prompt)
                button(preview, "返回").invoke()
                button(handoff, "复制调用指令").invoke()
                self.assertEqual(root.clipboard_get(), prompt)
            finally:
                root.destroy()

    def test_agent_only_constraint_excludes_skill_candidates(self):
        intent = {"understanding": "核对测试结果。", "steps": [
            {"title": "测试执行", "action": "核对结果。", "terms": ["测试"], "skill_terms": ["核对方法"]}]}
        role = core.validated({"id": "qa", "type": "role", "name": "qa-expert", "content": "核对测试"})
        skill = core.validated({"id": "method", "type": "skill", "name": "guided-method", "summary_zh": "核对方法"})
        ranking = {"choices": [{"id": "qa", "reason": "核对结果", "steps": [1]},
                               {"id": "method", "reason": "补充方法", "steps": [1]}]}
        with patch("desktop_core._request", side_effect=map(json.dumps, (intent, ranking))) as request:
            result = recommend({}, "", "核对已有测试报告，不用重新执行。只推荐 Agent", [role, skill], lambda: False)
        self.assertEqual([row["id"] for row in result["choices"]], ["qa"])
        sent = json.loads(request.call_args_list[1].args[2][1]["content"])
        self.assertNotIn("method", [row["id"] for row in sent["candidates"]])

    def test_failed_matching_keeps_visible_plan_and_retries_only_ranking(self):
        with TemporaryDirectory() as folder:
            root = tk.Tk()
            release, started = Event(), Event()
            try:
                path = Path(folder) / "catalog.json"
                core.save_catalog(core.load_catalog(path), ROWS, path)
                app = App(root, folder, [])
                app.settings["ai"] = {"base": "http://localhost:9999", "model": "fixture"}
                app.recommend_button.invoke()
                view = app.recommendation
                view.input.insert("1.0", "整理汇总")
                intent = {**INTENT, "steps": [{"title": "核对当天记录", "action": "从对话中提取已完成事项。",
                                              "terms": ["汇总"]}]}

                def fail_once(*args, **kwargs):
                    started.set()
                    release.wait(4)
                    raise ValueError("匹配请求超时")

                def wait(check):
                    deadline = time.monotonic() + 4
                    while not check() and time.monotonic() < deadline:
                        root.update()
                        time.sleep(.01)
                    self.assertTrue(check())

                with patch("desktop_core._request") as request:
                    request.side_effect = lambda *args, **kwargs: (
                        json.dumps(intent) if request.call_count == 1 else fail_once(*args, **kwargs))
                    view.primary.invoke()
                    wait(lambda: started.is_set() and view.answer.winfo_viewable())
                    self.assertIn("核对当天记录", view.answer.get("1.0", "end"))
                    self.assertNotIn("目录暂无匹配工具", view.answer.get("1.0", "end"))
                    release.set()
                    wait(lambda: view.primary.cget("text") == "重试匹配")
                    self.assertIn("已保留需求分析", view.feedback.get())
                with patch("desktop_core._request", return_value=json.dumps(RANK)) as retry:
                    view.primary.invoke()
                    wait(lambda: not view.job)
                    retry.assert_called_once()
                    payload = json.loads(retry.call_args.args[2][1]["content"])
                    self.assertIn("candidates", payload)
                    self.assertIn("汇总流程", view.answer.get("1.0", "end"))
            finally:
                release.set()
                root.destroy()

    def test_broad_desktop_request_surfaces_specialists_and_deduplicates_skill_copies(self):
        roles = ("product-manager", "ui-ux-tester", "performance-engineer", "eval-engineer", "qa-expert")
        rows = [core.validated({"id": name, "name": name, "type": "role", "content": "Perform a grounded review."})
                for name in roles]
        rows += [core.validated({"id": f"audit-{i}", "name": "ponytail-audit", "type": "skill",
                                 "summary_zh": "代码审计", "source": f"copy-{i}/SKILL.md"}) for i in range(5)]
        intent = {"understanding": "并行检查桌面项目质量。", "steps": [
            {"title": "并行评审", "action": "发现并复现问题。", "terms": ["代码审计"],
             "focus": [{"label": "可用性", "terms": ["ui-ux-tester"]}]}]}
        rank = {"choices": [{"id": name, "steps": [1], "reason": "对应专业评审。"} for name in roles]}
        with patch("desktop_core._request", side_effect=map(json.dumps, (intent, rank))) as request:
            result = recommend({}, "", "优化产品优先级、用户体验、性能、推荐准确度和回归测试。", rows, lambda: False)
        payload = json.loads(request.call_args_list[1].args[2][1]["content"])
        self.assertEqual([row["name"] for row in payload["candidates"]].count("ponytail-audit"), 1)
        self.assertIn("ui-ux-tester", payload["steps"][0]["focus"][0]["candidate_ids"])
        self.assertEqual(result["steps"][0]["tool_ids"], list(roles))

    def test_multi_step_intents_search_each_stage_and_keep_uncovered_steps(self):
        rows = [
            core.validated({"id": "projecta", "name": "ProjectA", "type": "project", "summary_zh": "知识库和语义检索",
                            "url": "https://projecta.example"}),
            core.validated({"id": "guide", "name": "guided-inquiry", "type": "skill", "summary_zh": "逐步追问"}),
            core.validated({"id": "synthesis", "name": "notes-synthesis", "type": "role",
                            "summary_zh": "汇总多处记录", "content": "对照来源，汇总多处记录。"}),
        ]
        intent = {"understanding": "把零散经验整理成 ProjectA 可检索的知识。",
                  "terms": ["ProjectA"], "steps": [
                      {"title": "梳理原始判断", "action": "从一次决策中追问当时注意到的信号。", "terms": ["追问"]},
                      {"title": "提炼并存入 ProjectA", "action": "对照多份发现，记录适用条件和反例。", "terms": ["汇总"]},
                      {"title": "设置复用检查", "action": "为相似任务设置复用条件。", "terms": ["情境触发器"]},
                  ]}
        ranking = {"choices": [{"id": "synthesis", "reason": "合并多处记录", "steps": [2]},
                               {"id": "made-up", "reason": "不能绑定", "steps": [3]}]}
        with patch("desktop_core._request", side_effect=map(json.dumps, (intent, ranking))) as request:
            result = recommend({}, "", "我想在 ProjectA 中整理并复用本地经验。", rows, lambda: False,
                               material='案例：一次实际判断\napi_key: fake-private-key')
        first, second = [json.loads(call.args[2][1]["content"]) for call in request.call_args_list]
        self.assertIn("实际判断", first["material"])
        self.assertNotIn("fake-private-key", first["material"])
        self.assertNotIn("material", second)
        self.assertEqual(second["steps"][0]["candidate_ids"], ["guide"])
        self.assertEqual(second["steps"][1]["candidate_ids"], ["synthesis"])
        self.assertEqual([step["tool_ids"] for step in result["steps"]], [[], ["projecta", "synthesis"], []])

    def test_returns_only_grounded_results_and_stops_for_clarification(self):
        with patch("desktop_core._request", side_effect=map(json.dumps, (INTENT, RANK))) as request:
            result = recommend({}, "", "整理汇总", ROWS, lambda: False)
            self.assertEqual([r["id"] for r in result["choices"]], ["summary"])
            self.assertEqual([r["id"] for r in result["alternatives"]], ["draft"])
            candidates = json.loads(request.call_args.args[2][1]["content"])["candidates"]
            self.assertEqual({r["id"] for r in candidates}, {"summary", "draft"})
        with patch("desktop_core._request", return_value=json.dumps({**INTENT, "question": "汇总发给谁？"})) as request:
            result = recommend({}, "", "整理汇总", ROWS, lambda: False)
            self.assertEqual(result["question"], "汇总发给谁？")
            self.assertEqual(result["choices"], [])
            request.assert_called_once()

    def test_comparison_objects_are_not_selected_as_platforms(self):
        rows = [core.validated({"id": name.lower(), "name": name, "type": "project",
                                "url": f"https://{name.lower()}.example"})
                for name in ("ProjectA", "ProjectB")]
        intent = {"understanding": "比较本地项目。", "terms": ["ProjectA", "ProjectB"], "steps": [
            {"title": "比较 ProjectA 与 ProjectB", "action": "对照用途和输入输出。", "terms": ["ProjectA", "ProjectB"]}]}
        rank = {"choices": [{"id": "projecta", "reason": "直接采用。", "steps": [1]}],
                "alternatives": [{"id": "projectb", "reason": "作为备选。", "steps": [1]}]}
        with patch("desktop_core._request", side_effect=map(json.dumps, (intent, rank))) as request:
            result = recommend({}, "", "只比较 ProjectA 与 ProjectB，暂不采用、不要部署。", rows,
                               lambda: False)
        payload = json.loads(request.call_args.args[2][1]["content"])
        self.assertEqual(payload["explicit_projects"], [])
        self.assertEqual((result["choices"], result["alternatives"], result["steps"][0]["tool_ids"]),
                         ([], [], []))

    def test_workspace_wait_cancel_retry_copy_and_browse(self):
        with TemporaryDirectory() as folder:
            root = tk.Tk()
            release, started = Event(), Event()
            try:
                path = Path(folder) / "catalog.json"
                initial = core.save_catalog(core.load_catalog(path), ROWS, path)
                app = App(root, folder, [])
                app.settings["ai"] = {"base": "http://localhost:9999", "model": "fixture"}
                root.geometry("850x530")
                root.update()
                self.assertTrue(app.folder_button.winfo_viewable())
                self.assertIsNot(app.folder_button.master, app.recommend_button.master)
                app.recommend_button.invoke()
                root.update()
                win = app.recommendation.frame
                self.assertEqual(win.winfo_toplevel(), root)
                self.assertTrue(app.recommend_button.instate(["selected"]))
                self.assertFalse(app.folder_button.winfo_viewable())
                self.assertFalse(app.categories.winfo_viewable())

                def button(label):
                    return next((w for w in descendants(win) if isinstance(w, ttk.Button) and w.cget("text") == label), None)

                def wait(predicate):
                    until = time.monotonic() + 4
                    while not predicate() and time.monotonic() < until:
                        root.update()
                        time.sleep(.015)
                    self.assertTrue(predicate())

                entry, answer = [w for w in descendants(win) if isinstance(w, tk.Text)]
                button("填入示例").invoke()
                material = Path(folder) / "notes.txt"
                material.write_text("背景：以真实工作记录为准。", encoding="utf-8")
                with patch("desktop_recommend_ui.filedialog.askopenfilename", return_value=str(material)):
                    button("附加文本…").invoke()
                demand = entry.get("1.0", "end-1c")
                app.catalog_button.invoke()
                root.update()
                self.assertTrue(app.folder_button.winfo_viewable())
                app.recommend_button.invoke()
                root.update()
                self.assertEqual(entry.get("1.0", "end-1c"), demand)
                self.assertTrue(button("移除资料").winfo_viewable())
                for label in ("填入示例", "获取推荐"):
                    control = button(label)
                    self.assertGreaterEqual(control.winfo_width(), control.winfo_reqwidth())
                    self.assertLessEqual(control.winfo_rooty() + control.winfo_height(),
                                         win.winfo_rooty() + win.winfo_height())

                def slow(*args, **kwargs):
                    started.set()
                    release.wait(4)
                    return json.dumps(INTENT)

                with patch("desktop_core._request", side_effect=slow):
                    button("获取推荐").invoke()
                    wait(started.is_set)
                    root.update()
                    progress = next(w for w in descendants(win) if isinstance(w, ttk.Progressbar))
                    self.assertTrue(progress.winfo_viewable())
                    self.assertTrue(button("取消分析").winfo_viewable())
                    button("取消分析").invoke()
                    release.set()
                    self.assertFalse(app.running)
                    self.assertEqual(entry.get("1.0", "end-1c"), demand)
                with patch("desktop_core._request", side_effect=ValueError("网络暂不可用")):
                    button("获取推荐").invoke()
                    wait(lambda: button("重试") is not None)
                    self.assertEqual(entry.get("1.0", "end-1c"), demand)
                intent = {**INTENT, "steps": [{"title": "核对记录", "action": "梳理今日沟通。", "terms": ["汇总"]}]}
                with patch("desktop_core._request", side_effect=map(json.dumps, (intent, RANK))) as request:
                    button("重试").invoke()
                    wait(lambda: button("交给客户端…") is not None)
                    self.assertIn("以真实工作记录为准", request.call_args_list[0].args[2][1]["content"])
                self.assertIn("我的理解", answer.get("1.0", "end"))
                self.assertIn("按意图执行", answer.get("1.0", "end"))
                self.assertNotIn("草稿整理  ·", answer.get("1.0", "end"))
                button("查看 1 个备选").invoke()
                self.assertIn("草稿整理  ·", answer.get("1.0", "end"))
                button("交给客户端…").invoke()
                modal = next(w for w in root.winfo_children() if isinstance(w, tk.Toplevel))
                root.update()
                table = next(w for w in descendants(modal) if isinstance(w, ttk.Treeview))
                table.focus_force()
                for iid in ("summary","draft"):
                    table.focus(iid)
                    table.selection_set(iid)
                    table.event_generate("<space>")
                    root.update()
                confirm = next(w for w in descendants(modal) if isinstance(w, ttk.Button)
                               and w.cget("text") == "复制调用指令")
                confirm.invoke()
                self.assertNotIn("ID：summary", root.clipboard_get())
                self.assertIn("梳理今日沟通", root.clipboard_get())
                self.assertIn("ID：draft", root.clipboard_get())
                self.assertIn("建议使用：草稿整理", root.clipboard_get())
                self.assertIn("catalog_check_plan", root.clipboard_get())
                button("查看目录条目").invoke()
                self.assertEqual(app.selected, "summary")
                self.assertEqual(app.page, "catalog")
                app.recommend_button.invoke()
                root.update()
                self.assertTrue(answer.winfo_viewable())
                self.assertIn("草稿整理  ·", answer.get("1.0", "end"))
                self.assertEqual(core.load_catalog(path), initial)
            finally:
                release.set()
                root.destroy()
