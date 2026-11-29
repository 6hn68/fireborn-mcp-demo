#!/usr/bin/env python3
"""Fireborn Bill Check - demo MCP server (stdio, NDJSON JSON-RPC 2.0).

Lets an AI assistant price one request and check it against a budget,
using Fireborn's own verified model price table (prices.json, same file
the Fireborn Guard plugin ships). No network, no API keys, no uploads.

Tools:
  - estimate_cost: price one request from token counts.
  - check_budget:  compare that estimate with a USD cap.
  - list_models:   list priced models.

This is a portfolio demo for the MCP build + hosting service, not a
paid product. Prices are list prices per million tokens.
"""

import json
import os
import sys

PROTOCOL_VERSION = "2025-06-18"
SERVER_INFO = {"name": "fireborn-bill-check", "version": "1.0.0"}


def load_prices():
    here = os.path.dirname(os.path.abspath(__file__))
    with open(os.path.join(here, "prices.json"), encoding="utf-8") as f:
        data = json.load(f)
    models = {}
    for m in data.get("models", []):
        if m.get("input") is None or m.get("output") is None:
            continue
        entry = {
            "name": m.get("name", ""),
            "input": float(m["input"]),
            "output": float(m["output"]),
            "cache_read": m.get("cache_read"),
            "cache_write_5m": m.get("cache_write_5m"),
        }
        for key in list(m.get("match") or []) + [m.get("name", "")]:
            if key:
                models[str(key).lower()] = entry
    return models


MODELS = load_prices()


def find_model(model):
    if not isinstance(model, str):
        return None, None
    key = model.strip().lower()
    if key in MODELS:
        return key, MODELS[key]
    for k, v in MODELS.items():
        if key in k or k in key:
            return k, v
    return None, None


def estimate_cost(args):
    model = args.get("model", "")
    mid, entry = find_model(model)
    if entry is None:
        raise ValueError("unknown model: %s (try list_models)" % model)
    inp = int(args.get("input_tokens", 0))
    out = int(args.get("output_tokens", 0))
    cr = int(args.get("cache_read_tokens", 0))
    cw = int(args.get("cache_write_tokens", 0))
    if min(inp, out, cr, cw) < 0:
        raise ValueError("token counts must be >= 0")
    input_cost = inp / 1e6 * entry["input"]
    output_cost = out / 1e6 * entry["output"]
    cache_read_cost = cr / 1e6 * entry["cache_read"] if entry["cache_read"] is not None else 0.0
    cache_write_cost = cw / 1e6 * entry["cache_write_5m"] if entry["cache_write_5m"] is not None else 0.0
    total = input_cost + output_cost + cache_read_cost + cache_write_cost
    return {
        "model": mid,
        "model_name": entry["name"],
        "input_tokens": inp,
        "output_tokens": out,
        "cache_read_tokens": cr,
        "cache_write_tokens": cw,
        "cost_usd": round(total, 6),
        "breakdown_usd": {
            "input": round(input_cost, 6),
            "output": round(output_cost, 6),
            "cache_read": round(cache_read_cost, 6),
            "cache_write": round(cache_write_cost, 6),
        },
        "unit": "USD per request, list prices",
    }


def check_budget(args):
    budget = float(args.get("budget_usd", 0))
    if budget <= 0:
        raise ValueError("budget_usd must be > 0")
    est = estimate_cost(args)
    remaining = round(budget - est["cost_usd"], 6)
    est["budget_usd"] = budget
    est["remaining_usd"] = remaining
    est["over_budget"] = remaining < 0
    est["verdict"] = (
        "OVER budget by $%.4f - lower the model, shrink the input, or raise the cap."
        % abs(remaining) if remaining < 0
        else "Within budget - $%.4f headroom left." % remaining
    )
    return est


def list_models(args):
    seen = {}
    for key, entry in MODELS.items():
        seen.setdefault(entry["name"], key)
    out = []
    for name in sorted(seen):
        key = seen[name]
        entry = MODELS[key]
        out.append({
            "id": key,
            "name": name,
            "input_per_million_usd": entry["input"],
            "output_per_million_usd": entry["output"],
        })
    return {"models": out, "count": len(out)}


TOOLS = {
    "estimate_cost": {
        "fn": estimate_cost,
        "desc": "Price one AI request from token counts, in USD, at list prices.",
        "schema": {
            "type": "object",
            "properties": {
                "model": {"type": "string", "description": "Model id, e.g. claude-sonnet-5"},
                "input_tokens": {"type": "integer", "description": "Input tokens"},
                "output_tokens": {"type": "integer", "description": "Output tokens"},
                "cache_read_tokens": {"type": "integer", "description": "Cache-read tokens, default 0"},
                "cache_write_tokens": {"type": "integer", "description": "Cache-write tokens, default 0"},
            },
            "required": ["model", "input_tokens", "output_tokens"],
        },
    },
    "check_budget": {
        "fn": check_budget,
        "desc": "Compare one request's estimated cost with a USD budget cap.",
        "schema": {
            "type": "object",
            "properties": {
                "model": {"type": "string", "description": "Model id, e.g. claude-sonnet-5"},
                "input_tokens": {"type": "integer", "description": "Input tokens"},
                "output_tokens": {"type": "integer", "description": "Output tokens"},
                "cache_read_tokens": {"type": "integer", "description": "Cache-read tokens, default 0"},
                "cache_write_tokens": {"type": "integer", "description": "Cache-write tokens, default 0"},
                "budget_usd": {"type": "number", "description": "Budget cap in USD, must be > 0"},
            },
            "required": ["model", "input_tokens", "output_tokens", "budget_usd"],
        },
    },
    "list_models": {
        "fn": list_models,
        "desc": "List models with known list prices (USD per million tokens).",
        "schema": {"type": "object", "properties": {}},
    },
}


def send(obj):
    sys.stdout.write(json.dumps(obj, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def handle(req):
    if not isinstance(req, dict) or req.get("jsonrpc") != "2.0":
        return {"jsonrpc": "2.0", "id": None,
                "error": {"code": -32600, "message": "Invalid Request"}}
    method = req.get("method", "")
    req_id = req.get("id")
    if method.startswith("notifications/"):
        return None
    if method == "initialize":
        params = req.get("params", {}) or {}
        version = params.get("protocolVersion") or PROTOCOL_VERSION
        return {"jsonrpc": "2.0", "id": req_id, "result": {
            "protocolVersion": version,
            "capabilities": {"tools": {}},
            "serverInfo": SERVER_INFO,
        }}
    if method == "ping":
        return {"jsonrpc": "2.0", "id": req_id, "result": {}}
    if method == "tools/list":
        tools = [
            {"name": name, "description": spec["desc"], "inputSchema": spec["schema"]}
            for name, spec in TOOLS.items()
        ]
        return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": tools}}
    if method == "tools/call":
        params = req.get("params", {}) or {}
        name = params.get("name", "")
        spec = TOOLS.get(name)
        if spec is None:
            return {"jsonrpc": "2.0", "id": req_id,
                    "error": {"code": -32602, "message": "Unknown tool: %s" % name}}
        try:
            result = spec["fn"](params.get("arguments", {}) or {})
        except (ValueError, TypeError, KeyError) as exc:
            return {"jsonrpc": "2.0", "id": req_id,
                    "error": {"code": -32602, "message": str(exc)}}
        return {"jsonrpc": "2.0", "id": req_id, "result": {
            "content": [{"type": "text", "text": json.dumps(result, ensure_ascii=False)}],
        }}
    return {"jsonrpc": "2.0", "id": req_id,
            "error": {"code": -32601, "message": "Method not found: %s" % method}}


def main():
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
        except ValueError:
            send({"jsonrpc": "2.0", "id": None,
                  "error": {"code": -32700, "message": "Parse error"}})
            continue
        resp = handle(req)
        if resp is not None:
            send(resp)


if __name__ == "__main__":
    main()
