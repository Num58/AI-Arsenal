from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from catalog_mcp import Catalog, VersionChangedError, serve
import desktop_core as core


class CatalogHandoffTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name).resolve()
        self.path = root / "data" / "catalog.json"
        self.workspace = root / "workspace"
        self.workspace.mkdir()
        source = root / "source" / "SKILL.md"
        source.parent.mkdir()
        source.write_text("---\nname: sample\ndescription: Samples\n---\n", encoding="utf-8")
        (source.parent / "guide.txt").write_text("edition 1", encoding="utf-8")
        self.rows = [
            core.validated({"id":"skill", "type":"skill", "name":"Sample", "source":str(source)}),
            core.validated({"id":"role", "type":"role", "name":"Editor", "content":"Edit."}),
            core.validated({"id":"broken", "type":"skill", "name":"Missing"}),
            core.validated({"id":"plan", "type":"workflow", "name":"Sample workflow",
                            "refs":[{"id":"role","title":"Edit"},{"id":"broken","title":"Read"}]}),
        ]
        self.saved = core.save_catalog(core.load_catalog(self.path), self.rows, self.path)
        self.mcp = Catalog(self.path, self.workspace)

    def get(self, iid, **args):
        return self.mcp.call("catalog_get", {"id":iid, **args})

    def test_package_changes_block_pinned_read_and_install_before_any_write(self):
        previous = self.get("skill")["version"]
        skill_file = Path(self.get("skill")["entry"]["skill_file"])
        guide = skill_file.parent / "guide.txt"
        guide.write_text("edition 2", encoding="utf-8")

        with self.assertRaises(VersionChangedError):
            self.get("skill", expected_version=previous)
        with self.assertRaises(VersionChangedError):
            self.mcp.call("catalog_install", {"id":"skill", "client":"codex", "expected_version":previous})
        self.assertEqual(list(self.workspace.iterdir()), [])

        current = self.get("skill")["version"]
        self.assertNotEqual(previous, current)
        self.assertEqual(self.get("skill", expected_version=current)["version"], current)
        installed = self.mcp.call("catalog_install", {"id":"skill", "client":"codex", "expected_version":current})
        actual = Path(installed["installed"])
        self.assertEqual(actual.read_bytes(), skill_file.read_bytes())
        self.assertEqual((actual.parent / "guide.txt").read_text(encoding="utf-8"), "edition 2")
        self.assertEqual(core.load_catalog(self.path), self.saved)

    def test_guarded_install_writes_the_bytes_it_checked(self):
        current = self.get("skill")["version"]
        guide = Path(self.get("skill")["entry"]["skill_file"]).parent / "guide.txt"

        def source_changes_before_write(workspace, parts):
            guide.write_text("edition 2", encoding="utf-8")
            path = workspace.joinpath(*parts)
            path.mkdir(parents=True)
            return path

        with patch("catalog_mcp._parent", side_effect=source_changes_before_write):
            installed = self.mcp.call("catalog_install", {"id":"skill", "client":"codex", "expected_version":current})

        copied = Path(installed["installed"]).parent / "guide.txt"
        self.assertEqual(copied.read_text(encoding="utf-8"), "edition 1")
        self.assertNotEqual(self.get("skill")["version"], current)

    def test_check_plan_keeps_version_changes_separate_from_missing_dependencies(self):
        entries = [{"id":"plan","version":"previous-plan"}, {"id":"role","version":"previous-role"}]
        plan, role = self.mcp.call("catalog_check_plan", {"entries":entries})["entries"]
        self.assertEqual(plan["version_status"], "changed")
        self.assertEqual(plan["dependency_status"], "incomplete")
        self.assertEqual(role["dependency_status"], "ready")
        self.assertEqual([item["id"] for item in plan["missing"]], ["broken"])
        editor, missing_skill = plan["dependencies"]
        self.assertEqual((editor["id"], editor["selected"], editor["status"]), ("role", True, "changed"))
        self.assertEqual(editor["version"], role["version"])
        self.assertEqual((missing_skill["id"], missing_skill["selected"], missing_skill["status"]),
                         ("broken", False, "incomplete"))
        self.assertEqual(list(self.workspace.iterdir()), [])

    def test_stdio_conflict_returns_recoverable_error_without_entry_content(self):
        request = {"jsonrpc":"2.0", "id":7, "method":"tools/call", "params":{
            "name":"catalog_get", "arguments":{"id":"role", "expected_version":"previous"}}
        }
        sink = StringIO()
        serve(self.mcp, StringIO(json.dumps(request) + "\n"), sink)
        result = json.loads(sink.getvalue())["result"]
        self.assertTrue(result["isError"])
        self.assertEqual(result["structuredContent"], {"code":"version_changed","id":"role",
                         "expected_version":"previous","version":self.get("role")["version"]})
        self.assertNotIn("Edit.", result["content"][0]["text"])
