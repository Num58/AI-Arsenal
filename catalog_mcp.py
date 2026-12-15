# Copyright (c) 2026 Num58
# SPDX-License-Identifier: MIT
"""Local stdio MCP adapter for the personal tool catalog."""
import argparse
import json
from pathlib import Path
import re
import shutil
import sys

import desktop_core as core


KINDS=("skill","role","workflow")
CLIENTS=("codex","copilot")
TOOLS=[
    {"name":"catalog_search","description":"Search saved skills, agent roles and workflows by name, purpose or category.",
     "inputSchema":{"type":"object","properties":{"query":{"type":"string"},"kind":{"enum":list(KINDS)}},"additionalProperties":False},
     "annotations":{"readOnlyHint":True}},
    {"name":"catalog_get","description":"Read a saved entry, including role text or ordered workflow steps and their references.",
     "inputSchema":{"type":"object","properties":{"id":{"type":"string"}},"required":["id"],"additionalProperties":False},
     "annotations":{"readOnlyHint":True}},
    {"name":"catalog_install","description":"Install one selected entry in the server's configured workspace. Does not overwrite files or run the entry. Requires user intent to install.",
     "inputSchema":{"type":"object","properties":{"id":{"type":"string"},"client":{"enum":list(CLIENTS)}},
                    "required":["id","client"],"additionalProperties":False},
     "annotations":{"readOnlyHint":False,"destructiveHint":False,"openWorldHint":False}}
]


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


def _install(workspace, client, record, records, data):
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
    target=_parent(workspace,parts)/stem
    target.mkdir()
    try:
        if kind=="skill":
            for path,relative in files:
                output=target/relative
                output.parent.mkdir(parents=True,exist_ok=True)
                shutil.copyfile(path,output)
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

    def call(self,name,args):
        if not isinstance(args,dict):
            raise ValueError("工具参数无效。")
        records={r["id"]:r for r in core.load_catalog(self.path)["records"]}
        if name=="catalog_search":
            query=args.get("query","")
            kind=args.get("kind")
            if not isinstance(query,str) or kind not in (*KINDS,None):
                raise ValueError("查询条件无效。")
            matches=[{"id":r["id"],"name":r["name"],"kind":r["type"],"purpose":_description(r)}
                     for r in records.values() if r["type"] in KINDS and (not kind or r["type"]==kind)
                     and core.norm(query) in core.norm(" ".join((r["name"],r["summary"],r["summary_zh"],
                         r.get("keywords","")," ".join(r.get("category",[])))))]
            return {"total":len(matches),"entries":matches[:50]}
        if name not in ("catalog_get","catalog_install"):
            raise ValueError("未知工具。")
        iid=args.get("id")
        row=records.get(iid) if isinstance(iid,str) else None
        if not row or row["type"] not in KINDS:
            raise ValueError("找不到可用的目录条目。")
        if name=="catalog_get":
            return {"entry":{**row,**({"refs":_relations(row,records)} if row["type"]=="workflow" else {})}}
        try:
            path=_install(self.workspace,args.get("client"),row,records,self.path.parent)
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
