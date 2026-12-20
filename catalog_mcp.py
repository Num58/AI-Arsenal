# Copyright (c) 2026 Num58
# SPDX-License-Identifier: MIT
"""Local stdio MCP adapter for the personal tool catalog."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import sys

import desktop_core as core


KINDS=("skill","role","workflow")
READ_KINDS=(*KINDS,"project")
CLIENTS=("codex","copilot")
TOOLS=[
    {"name":"catalog_search","description":"Search saved skills, agent roles, workflows and projects.",
     "inputSchema":{"type":"object","properties":{"query":{"type":"string"},"kind":{"enum":list(READ_KINDS)}},"additionalProperties":False},
     "annotations":{"readOnlyHint":True}},
    {"name":"catalog_check_plan","description":"Resolve selected catalog IDs in order and check their expected versions and missing dependencies. Never installs or executes anything.",
     "inputSchema":{"type":"object","properties":{"entries":{"type":"array","minItems":1,"maxItems":20,"items":{
         "type":"object","properties":{"id":{"type":"string"},"version":{"type":"string"}},
         "required":["id","version"],"additionalProperties":False}}},"required":["entries"],"additionalProperties":False},
     "annotations":{"readOnlyHint":True}},
    {"name":"catalog_get","description":"Read a saved entry and its version. Pass expected_version from an accepted plan to reject version changes.",
     "inputSchema":{"type":"object","properties":{"id":{"type":"string"},"expected_version":{"type":"string","minLength":1}},
                    "required":["id"],"additionalProperties":False},
     "annotations":{"readOnlyHint":True}},
    {"name":"catalog_install","description":"Install one selected entry in the configured workspace after user approval. Pass expected_version from the accepted plan. Does not overwrite or run files.",
     "inputSchema":{"type":"object","properties":{"id":{"type":"string"},"client":{"enum":list(CLIENTS)},
                                                 "expected_version":{"type":"string","minLength":1}},
                    "required":["id","client"],"additionalProperties":False},
     "annotations":{"readOnlyHint":False,"destructiveHint":False,"openWorldHint":False}}
]


class VersionChangedError(ValueError):
    def __init__(self, iid, expected, current):
        super().__init__("条目版本已变化。请重新核对计划，并由用户确认新版本后再继续。")
        self.details = {"code":"version_changed","id":iid,"expected_version":expected,"version":current}


def _slug(record):
    name=re.sub(r"[^a-z0-9]+","-",record["name"].lower()).strip("-")[:54].rstrip("-")
    if not name or re.fullmatch(r"con|prn|aux|nul|(?:com|lpt)[1-9]",name):
        return "entry-"+record["id"][:12]
    return name


def _description(record):
    return " ".join((record.get("summary_zh") or record.get("summary") or record["name"]).split())[:600]


def _relations(record, records):
    return [{**step,**({"tool":records[step["id"]]["name"],"tool_type":records[step["id"]]["type"]}
                       if step["id"] in records else {})} for step in record.get("refs",[])]


def _workflow_text(record, records):
    lines=[f"# {record['name']}", "", _description(record), "", "按顺序执行。需要在外部系统提交或发送时，先取得用户确认。"]
    for i,step in enumerate(_relations(record,records),1):
        lines.extend(("",f"## {i}. {step['title'] or step.get('tool') or '步骤'}",step.get("note_zh") or step.get("note") or ""))
        if step.get("tool"):
            lines.append(f"关联条目：{step['tool']}（目录 ID：{step['id']}）。")
    return "\n".join(lines)


def _parent(workspace, parts):
    current=workspace
    for part in parts:
        current=current/part
        current.mkdir(exist_ok=True)
        if core.linklike(current) or not current.is_dir() or not current.resolve().is_relative_to(workspace):
            raise ValueError("安装目录包含重定向或不是普通目录。")
    return current


def _install(workspace, client, record, records, data, expected=None):
    if workspace is None:
        raise ValueError("MCP 尚未设置 --workspace，当前只允许读取目录。")
    if client not in CLIENTS:
        raise ValueError("请选择 codex 或 copilot。")
    stem=_slug(record)
    kind=record["type"]
    if kind=="workflow":
        stem="workflow-"+stem
    q=lambda value:json.dumps(value,ensure_ascii=False)
    if kind=="role":
        if client=="codex":
            target=_parent(workspace,(".codex","agents"))/(stem+".toml")
            content=f"name = {q(stem)}\ndescription = {q(_description(record))}\ndeveloper_instructions = {q(record['content'])}\n"
        else:
            target=_parent(workspace,(".github","agents"))/(stem+".agent.md")
            content=f"---\nname: {q(record['name'])}\ndescription: {q(_description(record))}\n---\n\n{record['content']}"
        with target.open("x",encoding="utf-8",newline="\n") as out:
            out.write(content)
        return target
    parts=(".agents","skills") if client=="codex" else (".github","skills")
    dest=workspace.joinpath(*parts,stem)
    source=core.skill_source(record,data) if kind=="skill" else None
    if kind=="skill" and source is None:
        raise ValueError("此 Skill 没有可用的 SKILL.md，请先在目录中关联原文件。")
    files=core.skill_files(source,dest) if source else []
    snapshot=None
    if kind=="skill" and expected:
        captured={}
        total=0
        for path,relative in files:
            if core.linklike(path) or not path.is_file():
                raise ValueError("Skill 文件在核对后发生变化，请重新核对。")
            with path.open("rb") as stream:
                payload=stream.read(64_000_001-total)
            total+=len(payload)
            if total>64_000_000:
                raise ValueError("Skill 包超过存档上限（1,000 个文件或 64 MB）。")
            captured[relative]=payload
        if Path("SKILL.md") not in captured:
            raise ValueError("Skill 文件在核对后发生变化，请重新核对。")
        current=core.entry_version(record,data,skill_snapshot={
            relative:hashlib.sha256(payload).digest() for relative,payload in captured.items()})
        if current!=expected:
            raise VersionChangedError(record["id"],expected,current)
        snapshot=captured
    target=_parent(workspace,parts)/stem
    target.mkdir()
    try:
        if kind=="skill":
            for path,relative in files:
                output=target/relative
                output.parent.mkdir(parents=True,exist_ok=True)
                if snapshot is None:
                    shutil.copyfile(path,output)
                else:
                    output.write_bytes(snapshot[relative])
        else:
            (target/"SKILL.md").write_text(f"---\nname: {stem}\ndescription: {q(_description(record))}\n---\n\n"
                                          +_workflow_text(record,records),encoding="utf-8")
    except BaseException:
        shutil.rmtree(target)
        raise
    return target/"SKILL.md"


class Catalog:
    def __init__(self,path,workspace):
        self.path=path
        self.workspace=workspace

    def check_plan(self, entries, records):
        if not isinstance(entries,list) or not 1 <= len(entries) <= 20:
            raise ValueError("请提供 1 至 20 个待核对条目。")
        requested={}
        for item in entries:
            if not isinstance(item,dict) or not isinstance(item.get("id"),str) or not isinstance(item.get("version"),str):
                raise ValueError("条目必须包含 ID 和版本。")
            requested.setdefault(item["id"],item["version"])
        checks=[]
        versions={}

        def version_for(row):
            iid=row["id"]
            if iid not in versions:
                versions[iid]=core.entry_version(row,self.path.parent)
            return versions[iid]

        def availability(row):
            if row["type"]=="skill":
                try:
                    source=core.skill_source(row,self.path.parent)
                    if not source or not any(relative==Path("SKILL.md") for _,relative in core.skill_files(source)):
                        return "找不到 SKILL.md"
                except (OSError,ValueError):
                    return "无法读取完整 Skill 文件包，或文件包超过安装上限"
            return ""

        for item in entries:
            iid=item["id"]
            row=records.get(iid)
            if not row or row["type"] not in READ_KINDS:
                checks.append({"id":iid,"status":"missing","version_status":"unknown","dependency_status":"unknown",
                               "missing":[],"dependencies":[]})
                continue
            version=version_for(row)
            reason=availability(row)
            missing=[{"id":iid,"name":row["name"],"reason":reason}] if reason else []
            dependencies=[]
            seen={iid}

            def inspect(ref):
                target_id=ref["id"]
                if not target_id or target_id in seen:
                    return
                seen.add(target_id)
                target=records.get(target_id)
                selection=target_id in requested
                if not target or target["type"] not in READ_KINDS:
                    problem={"id":target_id,"name":ref["title"] or target_id,"reason":"关联条目已不存在"}
                    dependencies.append({**problem,"status":"missing","selected":selection})
                    missing.append(problem)
                    return
                target_version=version_for(target)
                expected=requested.get(target_id)
                target_reason=availability(target)
                changed=bool(expected and expected!=target_version)
                if target_reason:
                    missing.append({"id":target_id,"name":target["name"],"reason":target_reason})
                dependencies.append({"id":target_id,"name":target["name"],"kind":target["type"],"version":target_version,
                                     "selected":selection,"version_status":("changed" if changed else "current" if expected else "unknown"),
                                     "status":("incomplete" if target_reason else "changed" if changed else "ready"),
                                     "reason":target_reason})
                for linked in target.get("refs",[]) if target["type"]=="workflow" else ():
                    inspect(linked)

            for ref in row.get("refs",[]) if row["type"]=="workflow" else ():
                inspect(ref)
            status="changed" if version!=item["version"] else "incomplete" if missing else "ready"
            checks.append({"id":iid,"name":row["name"],"kind":row["type"],"version":version,
                           "status":status,"missing":missing,"purpose":_description(row),
                           "version_status":("unknown" if not item["version"] else "current" if version==item["version"] else "changed"),
                           "dependency_status":("incomplete" if missing else "changed" if any(dep["status"]=="changed" for dep in dependencies)
                                                else "ready"),
                           "dependencies":dependencies})
        return {"entries":checks}

    def call(self,name,args):
        if not isinstance(args,dict):
            raise ValueError("工具参数无效。")
        records={r["id"]:r for r in core.load_catalog(self.path)["records"]}
        if name=="catalog_check_plan":
            return self.check_plan(args.get("entries"),records)
        if name=="catalog_search":
            query=args.get("query","")
            kind=args.get("kind")
            if not isinstance(query,str) or kind not in (*READ_KINDS,None):
                raise ValueError("查询条件无效。")
            matches=[{"id":r["id"],"name":r["name"],"kind":r["type"],"purpose":_description(r)}
                     for r in records.values() if r["type"] in READ_KINDS and (not kind or r["type"]==kind)
                     and core.norm(query) in core.norm(" ".join((r["name"],r["summary"],r["summary_zh"],
                         r.get("keywords","")," ".join(r.get("category",[])))))]
            return {"total":len(matches),"entries":matches[:50]}
        if name not in ("catalog_get","catalog_install"):
            raise ValueError("未知工具。")
        iid=args.get("id")
        row=records.get(iid) if isinstance(iid,str) else None
        if not row or row["type"] not in (READ_KINDS if name=="catalog_get" else KINDS):
            raise ValueError("找不到可用的目录条目。")
        expected=args.get("expected_version")
        if "expected_version" in args and (not isinstance(expected,str) or not expected.strip()):
            raise ValueError("预期版本必须是非空字符串。")
        verify_now=name=="catalog_get" or (expected and row["type"]!="skill")
        version=core.entry_version(row,self.path.parent) if verify_now else None
        if expected and verify_now and version!=expected:
            raise VersionChangedError(iid,expected,version)
        if name=="catalog_get":
            entry=dict(row)
            if row["type"]=="workflow":
                entry["refs"]=_relations(row,records)
            elif row["type"]=="skill":
                source=core.skill_source(row,self.path.parent)
                if source:
                    entry["skill_file"]=str(source)
            return {"entry":entry,"version":version}
        try:
            path=_install(self.workspace,args.get("client"),row,records,self.path.parent,expected)
        except FileExistsError:
            raise ValueError("安装目标已存在，未覆盖。") from None
        return {"installed":str(path),"entry":row["name"],"kind":row["type"],
                "references":_relations(row,records)}


def serve(catalog,source,sink):
    for line in source:
        request=None
        try:
            request=json.loads(line)
            if not isinstance(request,dict) or request.get("jsonrpc")!="2.0":
                raise ValueError("Invalid Request")
            method=request.get("method")
            if "id" not in request:
                continue
            params=request.get("params") or {}
            if method=="initialize":
                version=params.get("protocolVersion")
                output={"protocolVersion":version if version in ("2024-11-05","2025-03-26","2025-06-18","2025-11-25") else "2025-06-18",
                        "capabilities":{"tools":{}},"serverInfo":{"name":"personal-tool-catalog","version":"1.0.0"}}
            elif method=="ping":
                output={}
            elif method=="tools/list":
                output={"tools":TOOLS}
            elif method=="tools/call":
                try:
                    value=catalog.call(params.get("name"),params.get("arguments",{}))
                    output={"content":[{"type":"text","text":json.dumps(value,ensure_ascii=False)}]}
                except VersionChangedError as error:
                    output={"content":[{"type":"text","text":str(error)}],"structuredContent":error.details,"isError":True}
                except (ValueError,OSError) as error:
                    output={"content":[{"type":"text","text":str(error)}],"isError":True}
            else:
                sink.write(json.dumps({"jsonrpc":"2.0","id":request["id"],"error":{"code":-32601,"message":"Method not found"}})+"\n")
                sink.flush()
                continue
            response={"jsonrpc":"2.0","id":request["id"],"result":output}
        except (ValueError,TypeError,AttributeError):
            response={"jsonrpc":"2.0","id":request.get("id") if isinstance(request,dict) else None,
                      "error":{"code":-32600,"message":"Invalid Request"}}
        sink.write(json.dumps(response,ensure_ascii=True)+"\n")
        sink.flush()


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--catalog",type=Path,default=core.DATA/"catalog.json")
    parser.add_argument("--workspace",type=Path,help="Existing repository directory allowed for installation")
    args=parser.parse_args()
    workspace=args.workspace.resolve() if args.workspace else None
    if workspace and not workspace.is_dir():
        parser.error("--workspace must be an existing directory")
    sys.stdin.reconfigure(encoding="utf-8")
    sys.stdout.reconfigure(encoding="utf-8")
    serve(Catalog(args.catalog.resolve(),workspace),sys.stdin,sys.stdout)


if __name__=="__main__":
    main()
