"""Scripted MCP session test for server.py (no network, no API keys)."""
import json
import subprocess
import sys

SESSION = [
    {"jsonrpc": "2.0", "id": 1, "method": "initialize",
     "params": {"protocolVersion": "2025-06-18", "capabilities": {},
                "clientInfo": {"name": "test", "version": "0.1"}}},
    {"jsonrpc": "2.0", "method": "notifications/initialized"},
    {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
    {"jsonrpc": "2.0", "id": 3, "method": "tools/call",
     "params": {"name": "estimate_cost",
                "arguments": {"model": "claude-sonnet-5",
                              "input_tokens": 1000000, "output_tokens": 100000}}},
    {"jsonrpc": "2.0", "id": 4, "method": "tools/call",
     "params": {"name": "check_budget",
                "arguments": {"model": "claude-sonnet-5",
                              "input_tokens": 1000000, "output_tokens": 100000,
                              "budget_usd": 2.0}}},
    {"jsonrpc": "2.0", "id": 5, "method": "tools/call",
     "params": {"name": "list_models", "arguments": {}}},
    {"jsonrpc": "2.0", "id": 6, "method": "ping"},
]

proc = subprocess.Popen([sys.executable, "server.py"],
                        stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                        text=True, cwd=".")
out, _ = proc.communicate("\n".join(json.dumps(m) for m in SESSION) + "\n",
                          timeout=30)
lines = [json.loads(l) for l in out.strip().splitlines()]
by_id = {r["id"]: r for r in lines if "id" in r and r["id"] is not None}

assert by_id[1]["result"]["serverInfo"]["name"] == "fireborn-bill-check", by_id[1]
assert by_id[1]["result"]["protocolVersion"] == "2025-06-18", by_id[1]
tools = [t["name"] for t in by_id[2]["result"]["tools"]]
assert tools == ["estimate_cost", "check_budget", "list_models"], tools
est = json.loads(by_id[3]["result"]["content"][0]["text"])
assert est["cost_usd"] == 3.0, est  # 1M in x $2 + 100k out x $10
chk = json.loads(by_id[4]["result"]["content"][0]["text"])
assert chk["over_budget"] is True and chk["remaining_usd"] == -1.0, chk
lst = json.loads(by_id[5]["result"]["content"][0]["text"])
assert any(m["id"] == "claude-sonnet-5" for m in lst["models"]), lst
assert lst["count"] >= 10, lst["count"]
assert by_id[6]["result"] == {}, by_id[6]
print("ALL PASS: init + tools/list + estimate $3.00 + over-budget -1.00"
      " + list_models(%d models) + ping" % lst["count"])
