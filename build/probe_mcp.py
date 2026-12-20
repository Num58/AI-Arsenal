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
        {"id":"sample","type":"workflow","name":"Sample workflow","summary":"Compile updates",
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
        assert set(status["data"][0]["tools"])=={"catalog_search","catalog_get","catalog_install","catalog_check_plan"},status
        print("Codex discovered all four tools",flush=True)
        thread=send("thread/start",{"cwd":str(workspace),"ephemeral":True},3)["thread"]["id"]
        def call(tool,args,i,*,expect_error=False):
            result=send("mcpServer/tool/call",{"threadId":thread,"server":"personal-tools","tool":tool,"arguments":args},i)
            assert bool(result.get("isError"))==expect_error,result
            if expect_error:
                return result
            return json.loads(result["content"][0]["text"])
        call("catalog_search",{"query":"sample"},4)
        version=call("catalog_get",{"id":"sample"},5)["version"]
        checked=call("catalog_check_plan",{"entries":[{"id":"sample","version":version}]},6)
        assert checked["entries"][0]["status"]=="ready",checked
        read=call("catalog_get",{"id":"sample","expected_version":version},7)
        assert read["version"]==version,read
        updated=json.loads(catalog.read_text(encoding="utf-8"))
        updated["revision"]+=1
        updated["records"][0]["refs"][0]["note"]="Review the latest activity and flag open items"
        catalog.write_text(json.dumps(updated),encoding="utf-8")
        rejected_read=call("catalog_get",{"id":"sample","expected_version":version},8,expect_error=True)
        rejected_install=call("catalog_install",{"id":"sample","client":"codex","expected_version":version},9,expect_error=True)
        for rejection in (rejected_read,rejected_install):
            assert rejection["structuredContent"]["code"]=="version_changed",rejection
        installed=workspace/".agents"/"skills"/"workflow-sample-workflow"/"SKILL.md"
        assert not (workspace/".agents").exists()
        latest=call("catalog_check_plan",{"entries":[{"id":"sample","version":version}]},10)["entries"][0]
        assert latest["version_status"]=="changed" and latest["dependency_status"]=="ready",latest
        recovered=call("catalog_get",{"id":"sample","expected_version":latest["version"]},11)
        assert recovered["version"]==latest["version"],recovered
        call("catalog_install",{"id":"sample","client":"codex","expected_version":latest["version"]},12)
        assert "flag open items" in installed.read_text(encoding="utf-8")
        print("Codex rejected the stale plan without writing, then read and installed the confirmed workflow",flush=True)
    finally:
        try:
            proc.communicate(timeout=8)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.communicate(timeout=5)
