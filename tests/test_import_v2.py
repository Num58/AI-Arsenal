from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import desktop_core as core


def skill(iid, **values):
    return core.validated({"id": iid, "type": "skill", "name": iid, **values})


def group(iid, kind, members):
    return core.validated({"id": iid, "type": kind, "name": iid, "refs": [
        {"id": member, "title": "", "note": ""} for member in members
    ]})


class ImportTests(unittest.TestCase):
    def test_import_reports_reuse_and_fills_only_empty_fields_when_opted_in(self):
        existing = skill("old", name="Audit", summary="手写说明", category=["现有分类"])
        candidate = skill("fresh", name="Audit", summary="AI 用途", category=["AI 分类"], keywords="代码审计")
        untouched, _, count = core.merge_entries([existing], [candidate])
        self.assertEqual((untouched, count), ([existing], 1))

        report = []
        filled, added, count = core.merge_entries([existing], [{**candidate, "_import_source": "inventory.md"}],
                                                  fill_blanks=True, report=report)
        self.assertEqual((added, count), ([], 1))
        self.assertEqual(filled, [{**existing, "keywords": "代码审计"}])
        self.assertEqual(report, [{"status": "updated", "id": "old", "name": "Audit",
                                   "source": "inventory.md", "reason": "补齐：搜索词"}])
        self.assertEqual(core.undo_import_batch(filled, core.make_import_batch([existing], filled)),
                         ([existing], {"removed": 0, "restored": 1, "retained": 0}))

    def test_sources_distinguish_bundles_with_the_same_name_and_persist_after_rename(self):
        with tempfile.TemporaryDirectory() as temp:
            left, right = [Path(temp, env, "tools") for env in ["left", "right"]]
            left.mkdir(parents=True)
            right.mkdir(parents=True)
            base = [skill("first", source=str(left / "first" / "SKILL.md"))]
            records, _, _ = core.merge_entries([], base, "tools", "tools", bundle_source=str(left))
            first = core.find_bundle_by_source(records, left)
            first["name"] = "改过的名称"
            first["refs"][0]["note"] = "保留已有说明"
            records = core.verify_state({"version": 1, "revision": 1, "records": records})["records"]
            second = skill("second", source=str(right / "second" / "SKILL.md"))
            records, _, _ = core.merge_entries(records, [second], "tools", "tools", bundle_source=str(right))
            next_skill = skill("new", source=str(left / "new" / "SKILL.md"))
            records, _, _ = core.merge_entries(records, [*base, next_skill], "tools", "tools", bundle_source=str(left))
            bundle = core.find_bundle_by_source(records, left)
            self.assertEqual(bundle["id"], first["id"])
            self.assertEqual(bundle["name"], "改过的名称")
            self.assertEqual(bundle["refs"][0]["note"], "保留已有说明")
            self.assertEqual([r["id"] for r in bundle["refs"]], ["first", "new"])
            self.assertEqual([r["id"] for r in core.find_bundle_by_source(records, right)["refs"]], ["second"])

    def test_undo_keeps_later_edits_and_references_while_removing_imported_refs(self):
        old = skill("old")
        bundle = group("tools", "bundle", ["old"])
        before = [old, bundle]
        with tempfile.TemporaryDirectory() as temp:
            batch_src = [skill(x, source=str(Path(temp, x, "SKILL.md"))) for x in ("gone", "edited", "used", "changed-ref")]
            after, _, _ = core.merge_entries(before, batch_src, "tools")
        self.assertEqual(set(after[1]["refs"][-1]), {"id", "title", "note"})
        batch = json.loads(json.dumps(core.make_import_batch(before, after)))
        later = deepcopy(after)
        later[1]["refs"][-1]["note"] = "后来写的说明"
        next(row for row in later if row["id"] == "edited")["summary"] = "later"
        later.append(group("flow", "workflow", ["used"]))
        reverted, counts = core.undo_import_batch(later, batch)
        self.assertEqual(counts, {"removed": 1, "restored": 1, "retained": 4})
        rows = {r["id"]: r for r in reverted}
        self.assertEqual(set(rows), {"old", "tools", "edited", "used", "changed-ref", "flow"})
        self.assertEqual([r["id"] for r in rows["tools"]["refs"]], ["old", "changed-ref"])
        self.assertEqual(rows["edited"]["summary"], "later")
        self.assertEqual(rows["flow"]["refs"][0]["id"], "used")
        self.assertEqual(rows["tools"]["refs"][-1]["note"], "后来写的说明")
        core.verify_state({"version": 1, "revision": 1, "records": reverted})

    def test_undo_partial_blank_fill_and_new_bundle_without_storing_a_prompt_copy(self):
        original = skill("old", summary="", keywords="")
        patch_row = skill("fake", name="old", summary="自动说明", keywords="自动关键词")
        prompt_record = core.validated({"id": "role", "type": "role", "name": "Role", "content": "test prompt should not be copied"})
        after, _, _ = core.merge_entries([original], [patch_row, prompt_record], "set")
        batch = core.make_import_batch([original], after)
        later = deepcopy(after)
        later[0]["summary"] = "自己写的说明"
        reverted, counts = core.undo_import_batch(later, batch)
        self.assertNotIn(prompt_record["content"], json.dumps(batch))
        self.assertEqual(counts, {"removed": 2, "restored": 0, "retained": 0})
        self.assertEqual(reverted[0]["summary"], "自己写的说明")

        after, _, _ = core.merge_entries([original], [patch_row], fill_blanks=True)
        batch = core.make_import_batch([original], after)
        after[0]["summary"] = "自己写的说明"
        reverted, counts = core.undo_import_batch(after, batch)
        self.assertEqual(reverted[0]["summary"], "自己写的说明")
        self.assertEqual(reverted[0]["keywords"], "")
        self.assertEqual(counts, {"removed": 0, "restored": 1, "retained": 1})

    def test_reports_why_source_or_ai_item_was_skipped(self):
        with tempfile.TemporaryDirectory() as temp:
            target = Path(temp).resolve() / "bad" / "SKILL.md"
            target.parent.mkdir()
            target.write_bytes(b"\xf0\x80-invalid")
            report = []
            self.assertEqual(core.scan_skills([(target.parent, "test")], report=report), ([], 1, False))
            self.assertIn("技能文件", report[0]["reason"])
            self.assertEqual(report[0]["source"], str(target))
        sources = [core.Source("inventory.md", "known skill https://known.example/")]
        fake = {"entries": [
            {"type": "skill", "name": "known skill", "source": 0},
            {"type": "project", "name": "Fake", "url": "https://invented.example/", "source": 0},
        ]}
        report = []
        with patch("desktop_core._request", return_value=json.dumps(fake)):
            found, skipped = core.extract_entries({}, "", sources, sources, report=report)
        self.assertEqual((len(found), skipped), (1, 1))
        self.assertEqual(report[0]["source"], "inventory.md")
        self.assertIn("完整项目地址", report[0]["reason"])
        self.assertEqual(found[0]["_import_source"], "inventory.md")
        self.assertNotIn("_import_source", core.validated(found[0]))


if __name__ == "__main__":
    unittest.main()
