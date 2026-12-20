import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile

import catalog_mcp
import desktop_backup as backup
import desktop_core as core


class BackupTests(unittest.TestCase):
    def test_migrate_catalog_and_resources_without_settings(self):
        with TemporaryDirectory() as folder:
            base=Path(folder)
            source=base/"source"
            source.mkdir()
            (source/"SKILL.md").write_text("# Example\n",encoding="utf-8")
            (source/"guide.md").write_text("companion file",encoding="utf-8")
            (source/".env").write_text("secret",encoding="utf-8")
            first=base/"old"/"catalog.json"
            rows=[core.validated({"id":"skill","name":"Example","type":"skill","source":str(source/"SKILL.md"),
                                  "category":["测试"],"keywords":"归档"}),
                  core.validated({"id":"flow","name":"流程","type":"workflow","refs":[
                      {"id":"skill","title":"调用"}]})]
            state=core.save_catalog(core.load_catalog(first),rows,first)
            (first.parent/"desktop-settings.json").write_text('{"key":"private"}',encoding="utf-8")
            packed=base/"portable.zip"
            backup.export_bundle(packed,state,first.parent)
            with ZipFile(packed) as archive:
                self.assertFalse(any(".env" in name or "settings" in name for name in archive.namelist()))
            (source/"SKILL.md").unlink()
            target=base/"new"/"catalog.json"
            count, assets, missing, _, token=backup.preview(packed)
            self.assertEqual((count,assets,missing),(2,1,[]))
            backup.restore_bundle(packed,target,0,token)
            bridge=catalog_mcp.Catalog(target,None)
            entry=bridge.call("catalog_get",{"id":"skill"})["entry"]
            resource=Path(entry["skill_file"])
            self.assertTrue(resource.is_relative_to(target.parent))
            self.assertEqual(resource.with_name("guide.md").read_text(encoding="utf-8"),"companion file")
            self.assertEqual(bridge.call("catalog_get",{"id":"flow"})["entry"]["refs"][0]["id"],"skill")
            self.assertFalse((target.parent/"desktop-settings.json").exists())
            with self.assertRaisesRegex(ValueError,"目录已更新"):
                backup.restore_bundle(packed,target,0,token)

    def test_preview_rejects_archive_paths_outside_resource_folder(self):
        with TemporaryDirectory() as folder:
            path=Path(folder)/"broken.zip"
            row=core.validated({"id":"sample","type":"skill","name":"Sample"})
            key=backup.skill_key(row)
            with ZipFile(path,"w") as archive:
                archive.writestr("catalog.json",json.dumps({"version":1,"revision":0,"records":[row]}))
                archive.writestr(f"skills/{key}/../../settings.json","invalid")
            with self.assertRaisesRegex(ValueError,"资源路径"):
                backup.preview(path)
