# Copyright (c) 2026 Num58
# SPDX-License-Identifier: MIT
import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

project = Path(__file__).resolve().parents[1]

with TemporaryDirectory() as tmp:
    root = Path(tmp)
    workspace = root / "workspace"
    workspace.mkdir()
    catalog = root / "catalog.json"
    catalog.write_text(json.dumps({"version":1,"revision":1,"records":[
        {"id":"sample","type":"workflow","name":"Daily report","summary":"Compile updates",
         "refs":[{"id":"","title":"Gather updates","note":"Review the latest activity"}]}]}),encoding="utf-8")
    config = [
        "mcp_servers.personal-tools.command='py'",
        "mcp_servers.personal-tools.args="+json.dumps(["-3",str(project/"catalog_mcp.py"),
                                                        "--workspace",str(workspace),"--catalog",str(catalog)]),
    ]
    (root/"codex-state").mkdir()
    proc = subprocess.Popen(["codex.exe","app-server",*[s for c in config for s in ("-c",c)]],
                            cwd=workspace,env={**os.environ,"CODEX_HOME":str(root/"codex-state")},
                            stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True,encoding="utf-8")
    def send(method,params,i=None):
        message={"jsonrpc":"2.0","method":method,"params":params}
        if i is not None:
            message["id"]=i
        proc.stdin.write(json.dumps(message)+"\n")
        proc.stdin.flush()
        if i is not None:
            for line in proc.stdout:
                row=json.loads(line)
                if row.get("id")==i:
                    if "error" in row:
                        raise RuntimeError(row["error"])
                    return row["result"]
            raise RuntimeError("App server exited")
    try:
        send("initialize",{"clientInfo":{"name":"local-verification","version":"1.0"},
                           "capabilities":{"experimentalApi":True}},1)
        send("initialized",{})
        status=send("mcpServerStatus/list",{"serverName":"personal-tools","detail":"toolsAndAuthOnly"},2)
        assert set(status["data"][0]["tools"])=={"catalog_search","catalog_get","catalog_install"},status
        print("Codex discovered all three tools",flush=True)
        thread=send("thread/start",{"cwd":str(workspace),"ephemeral":True},3)["thread"]["id"]
        for i,tool,args in [(4,"catalog_search",{"query":"daily"}),
                            (5,"catalog_install",{"id":"sample","client":"codex"})]:
            result=send("mcpServer/tool/call",{"threadId":thread,"server":"personal-tools","tool":tool,"arguments":args},i)
            assert not result.get("isError"),result
        installed=workspace/".agents"/"skills"/"workflow-daily-report"/"SKILL.md"
        assert "Gather updates" in installed.read_text(encoding="utf-8")
        print("Codex queried and installed the workflow in the temporary workspace",flush=True)
    finally:
        proc.kill()
        proc.wait()
