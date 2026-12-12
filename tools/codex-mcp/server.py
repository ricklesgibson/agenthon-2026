#!/usr/bin/env python3
"""Minimal stdio MCP server exposing Codex as a read-only reasoning tool for Grok Build.

Grok Build stays the primary writer/runner. Codex runs in a read-only sandbox via
'codex exec' using the existing 'codex login' (no secrets handled here).
"""
import json, os, subprocess, sys, tempfile

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TOOL = {
    "name": "codex_reason",
    "description": (
        "Ask Codex for a heavy reasoning pass (architecture/plan review, tricky debugging, "
        "code review, design tradeoffs). Codex runs READ-ONLY in the repo and returns text; "
        "it never edits files. Uses the owner's Codex subscription, so use sparingly."
    ),
    "inputSchema": {
        "type": "object",
        "properties": {
            "prompt": {"type": "string", "description": "Self-contained question or task for Codex."},
            "effort": {"type": "string", "enum": ["low", "medium", "high", "xhigh"], "description": "Reasoning effort (default medium)."},
            "model": {"type": "string", "description": "Optional model override; default is ~/.codex/config.toml."},
            "timeout_sec": {"type": "integer", "description": "Default 900."},
        },
        "required": ["prompt"],
    },
}

def reply(i, result=None, error=None):
    m = {"jsonrpc": "2.0", "id": i}
    if error: m["error"] = error
    else: m["result"] = result
    sys.stdout.write(json.dumps(m) + "\n"); sys.stdout.flush()

def run_codex(a):
    out = tempfile.NamedTemporaryFile(suffix=".txt", delete=False); out.close()
    cmd = ["codex", "exec", "--sandbox", "read-only", "--ephemeral", "--color", "never",
           "-C", REPO, "-c", 'model_reasoning_effort="%s"' % a.get("effort", "medium"),
           "-o", out.name]
    if a.get("model"): cmd += ["-m", a["model"]]
    cmd.append(a["prompt"])
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=int(a.get("timeout_sec", 900)), stdin=subprocess.DEVNULL)
        text = open(out.name).read().strip()
        if p.returncode != 0 and not text:
            return "codex exec failed (exit %d): %s" % (p.returncode, p.stderr[-1500:]), True
        return text or "(empty response)", False
    except subprocess.TimeoutExpired:
        return "codex exec timed out", True
    finally:
        try: os.unlink(out.name)
        except OSError: pass

for line in sys.stdin:
    line = line.strip()
    if not line: continue
    try: req = json.loads(line)
    except ValueError: continue
    m, i = req.get("method"), req.get("id")
    if m == "initialize":
        reply(i, {"protocolVersion": req.get("params", {}).get("protocolVersion", "2025-03-26"),
                  "capabilities": {"tools": {}}, "serverInfo": {"name": "codex", "version": "1.0.0"}})
    elif m == "tools/list":
        reply(i, {"tools": [TOOL]})
    elif m == "tools/call":
        p = req.get("params", {})
        if p.get("name") != "codex_reason":
            reply(i, error={"code": -32602, "message": "unknown tool"})
        else:
            text, err = run_codex(p.get("arguments", {}))
            reply(i, {"content": [{"type": "text", "text": text}], "isError": err})
    elif m == "ping":
        reply(i, {})
    elif i is not None:
        reply(i, error={"code": -32601, "message": "method not found"})
