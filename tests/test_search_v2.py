import unittest

from desktop_compare import comparison_data
from desktop_search import SearchIndex


ROWS = [
    {"id": "quick", "type": "skill", "name": "快速改动检查", "summary": "检查本次代码变更", "category": ["代码质量"]},
    {"id": "deep", "type": "skill", "name": "跨模块分析", "summary": "适用于全仓依赖诊断"},
    {"id": "notes", "type": "project", "name": "运维知识库", "summary": "以前的上线记录", "url": "https://docs.example.test:8443/ops/runbook"},
    {"id": "status", "type": "project", "name": "部署状态", "summary": "查看当前部署状态", "url": "https://status.example.test"},
    {"id": "source", "type": "skill", "name": "整理编号", "source": "C:\\toolbox\\name-index\\SKILL.md"},
    {"id": "pr", "type": "task", "name": "检查这次 PR", "keywords": "看看改动，代码评审", "refs": [
        {"id": "quick", "note": "适合检查本次提交"}, {"id": "deep", "note": "怀疑影响到多个模块时使用"},
    ]},
    {"id": "deploy", "type": "task", "name": "查部署笔记", "keywords": "以前怎么部署", "refs": [{"id": "notes", "note": "这里保存了部署记录"}]},
]


class SearchTests(unittest.TestCase):
    def setUp(self):
        self.index = SearchIndex(ROWS)

    def test_aliases_and_pr_writing_variants_keep_task_order(self):
        for query in ("看看改动", "我想审查这个 PR", "这次 pull request 有没有可以评审的？"):
            with self.subTest(query=query):
                hits = self.index.search(query)
                self.assertEqual([(h.record["id"], h.badge) for h in hits[:2]], [("quick", "首选"), ("deep", "备选")])
                self.assertEqual(hits[0].reason, "适合检查本次提交")
                self.assertEqual(hits[0].task_name, "检查这次 PR")

    def test_deployment_history_is_distinct_from_current_status(self):
        logs = self.index.search("查看以前的部署记录")
        self.assertEqual((logs[0].record["id"], logs[0].badge), ("notes", "首选"))
        status = self.index.search("部署状态")
        self.assertEqual((status[0].record["id"], status[0].badge), ("status", ""))

    def test_source_url_path_and_kind_filters_are_indexed(self):
        for query, kind, want in (
            ("docs.example.test", "project", "notes"),
            ("ops/runbook", "", "notes"),
            ("8443", "", "notes"),
            ("toolbox/name-index", "skill", "source"),
            ("代码质量", "", "quick"),
        ):
            with self.subTest(query=query):
                self.assertEqual(self.index.search(query, kind)[0].record["id"], want)
        self.assertEqual(self.index.search("docs.example.test", "role"), [])
        self.assertEqual(self.index.search("无关字串"), [])

    def test_guessing_does_not_invent_task_recommendation(self):
        no_task = SearchIndex(ROWS[:5])
        self.assertNotEqual(no_task.search("部署记录"), [])
        self.assertTrue(all(not hit.badge and not hit.reason for hit in no_task.search("部署记录")))
        competing = SearchIndex([*ROWS, {"id": "another", "type": "task", "name": "PR 审阅", "refs": [{"id": "deep"}]}])
        self.assertTrue(all(not hit.badge for hit in competing.search("查查这个 pull request 并做审查")))
        self.assertEqual(competing.search("PR 审阅")[0].record["id"], "deep")

    def test_comparison_exposes_both_explicit_reasons_and_missing_verification(self):
        hits = self.index.search("检查这次 PR", "skill")
        data = comparison_data([hit.record for hit in hits], {hit.record["id"]: hit for hit in hits})
        self.assertEqual(data[0]["recommendation"], "检查这次 PR · 首选\n适合检查本次提交")
        self.assertEqual(data[1]["verification"], "未验证")
        self.assertEqual(comparison_data([ROWS[2]])[0]["source"], ROWS[2]["url"])


if __name__ == "__main__":
    unittest.main()
