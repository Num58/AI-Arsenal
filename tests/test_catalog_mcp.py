import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

import desktop_core as core
from catalog_mcp import Catalog


class CatalogMcpTests(unittest.TestCase):
    def test_handoff_checks_order_changes_project_and_missing_skill(self):
        with TemporaryDirectory() as tmp:
            path=Path(tmp)/"catalog.json"
            rows=[core.validated({"id":"project","name":"SampleProject","type":"project","url":"http://localhost:8080"}),
                  core.validated({"id":"draft","name":"写草稿","type":"skill"}),
                  core.validated({"id":"plan","name":"主流程","type":"workflow","refs":[
                      {"id":"draft","title":"写草稿"}]})]
            saved=core.save_catalog(core.load_catalog(path),rows,path)
            mcp=Catalog(path,None)
            exact=mcp.call("catalog_get",{"id":"project"})
            self.assertEqual(exact["entry"]["url"],"http://localhost:8080")
            self.assertEqual(mcp.call("catalog_search",{"query":"SampleProject","kind":"project"})["total"],1)
            entries=[{"id":iid,"version":version} for iid,version in (
                ("project",exact["version"]),("plan",mcp.call("catalog_get",{"id":"plan"})["version"]),
                ("draft","old"),("unlisted","old"))]
            checks=mcp.call("catalog_check_plan",{"entries":entries})["entries"]
            self.assertEqual([x["id"] for x in checks],["project","plan","draft","unlisted"])
            self.assertEqual([x["status"] for x in checks],["ready","incomplete","changed","missing"])
            self.assertEqual({x["id"] for x in checks[1]["missing"]},{"draft"})
            self.assertEqual(core.load_catalog(path),saved)

    def test_stdio_catalog_and_workspace_install(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp).resolve()
            workspace=root/"workspace"
            workspace.mkdir()
            skill_dir=root/"source"
            skill_dir.mkdir()
            doc=skill_dir/"SKILL.md"
            doc.write_text("---\nname: review\ndescription: Review drafts\n---\n",encoding="utf-8")
            (skill_dir/"guide.md").write_text("Extra guide",encoding="utf-8")
            (skill_dir/".env").write_text("not for copying",encoding="utf-8")
            rows=[core.validated({"id":"skill","type":"skill","name":"review","source":str(doc),"summary":"检查草稿"}),
                  core.validated({"id":"role","type":"role","name":"Editor","content":"Edit carefully.\n"}),
                  core.validated({"id":"workflow","type":"workflow","name":"汇总流程","refs":[
                      {"id":"","title":"收集信息","note":"整理进展"},{"id":"role","title":"复核","note":"检查完整性"}]})]
            path=root/"data"/"catalog.json"
            original=core.save_catalog(core.load_catalog(path),rows,path)
            expected=doc.read_bytes()
            skill_dir.rename(root/"original-no-longer-at-listed-path")
            moved=root/"moved-data"
            path.parent.rename(moved)
            path=moved/path.name
            script=Path(core.__file__).with_name("catalog_mcp.py")
            def call(name,arguments):
                return "tools/call",{"name":name,"arguments":arguments}
            requests=[
                ("initialize",{"protocolVersion":"2025-11-25"}),
                ("notifications/initialized",{}),("tools/list",{}),
                call("catalog_search",{"query":"汇总流程"}),
                call("catalog_get",{"id":"workflow"}),
                call("catalog_install",{"id":"skill","client":"codex"}),
                call("catalog_install",{"id":"role","client":"codex"}),
                call("catalog_install",{"id":"role","client":"copilot"}),
                call("catalog_install",{"id":"workflow","client":"copilot"}),
                call("catalog_install",{"id":"skill","client":"codex"}),
                call("catalog_get",{"id":"skill"})]
            def run(items,workspace_flag=True):
                messages=[]
                for i,(method,params) in enumerate(items):
                    entry={"jsonrpc":"2.0","method":method,"params":params}
                    if not method.startswith("notifications/"):
                        entry["id"]=i
                    messages.append(json.dumps(entry))
                command=[sys.executable,str(script),"--catalog",str(path)]
                if workspace_flag:
                    command+=["--workspace",str(workspace)]
                result=subprocess.run(command,input="\n".join(messages)+"\n",text=True,encoding="utf-8",
                                      capture_output=True,check=True,timeout=10)
                return {row["id"]:row["result"] for row in map(json.loads,result.stdout.splitlines())}
            results=run(requests)
            body=lambda i:json.loads(results[i]["content"][0]["text"])
            self.assertEqual(results[0]["protocolVersion"],"2025-11-25")
            self.assertEqual(len(results[2]["tools"]),4)
            self.assertEqual(body(3)["entries"][0]["id"],"workflow")
            self.assertEqual(body(4)["entry"]["refs"][1]["tool"],"Editor")
            installed=Path(body(5)["installed"])
            self.assertEqual(installed.resolve(),(workspace/".agents"/"skills"/"review"/"SKILL.md").resolve())
            self.assertTrue((installed.parent/"guide.md").is_file())
            self.assertFalse((installed.parent/".env").exists())
            self.assertIn('developer_instructions = "Edit carefully.',Path(body(6)["installed"]).read_text(encoding="utf-8"))
            self.assertIn("Edit carefully.",Path(body(7)["installed"]).read_text(encoding="utf-8"))
            self.assertIn("## 1. 收集信息",Path(body(8)["installed"]).read_text(encoding="utf-8"))
            self.assertTrue(results[9]["isError"])
            skill_file=Path(body(10)["entry"]["skill_file"])
            self.assertTrue(skill_file.is_relative_to(moved))
            self.assertEqual(skill_file.read_bytes(),expected)
            self.assertEqual(installed.read_bytes(),expected)
            self.assertEqual(core.load_catalog(path),original)
            self.assertTrue(run([requests[5]],workspace_flag=False)[0]["isError"])
