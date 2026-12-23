"""Tool registry with schemas, permissions and honest availability.
Generated/tool code runs in a subprocess with timeout + output cap, never in
the main process. NOTE: subprocess isolation is not a hardened sandbox; do not
run untrusted code on a machine you care about without OS-level isolation."""
import csv, io, ipaddress, json, os, re, socket, statistics, subprocess, sys, urllib.request
from collections import Counter

def _schema(props, required=()):
    return {"type": "object", "properties": props, "required": list(required)}

TOOLS = [
 {"name":"csv_analyzer","description":"Analyze CSV text: shape, numeric stats, top values.",
  "input_schema":_schema({"csv_text":{"type":"string"}},["csv_text"]),
  "output_schema":_schema({"rows":{"type":"integer"},"columns":{"type":"array"},"stats":{"type":"object"}}),
  "permission":"allowed","side_effect":False},
 {"name":"python_sandbox","description":"Run Python code in an isolated subprocess (5s timeout, output capped).",
  "input_schema":_schema({"code":{"type":"string"}},["code"]),
  "output_schema":_schema({"stdout":{"type":"string"},"stderr":{"type":"string"},"returncode":{"type":"integer"}}),
  "permission":"allowed","side_effect":False},
 {"name":"http_request","description":"HTTP GET a public URL. Private/loopback IPs blocked (SSRF guard). Approval required.",
  "input_schema":_schema({"url":{"type":"string"}},["url"]),
  "output_schema":_schema({"status":{"type":"integer"},"body_preview":{"type":"string"}}),
  "permission":"approval","side_effect":True},
 {"name":"file_read","description":"Read a file inside the agent workspace only.",
  "input_schema":_schema({"path":{"type":"string"}},["path"]),
  "output_schema":_schema({"content":{"type":"string"}}),"permission":"allowed","side_effect":False},
 {"name":"file_write","description":"Write a file inside the agent workspace only. Approval required.",
  "input_schema":_schema({"path":{"type":"string"},"content":{"type":"string"}},["path","content"]),
  "output_schema":_schema({"written":{"type":"string"}}),"permission":"approval","side_effect":True},
 {"name":"document_search","description":"TF-IDF search over knowledge collections (not embeddings).",
  "input_schema":_schema({"query":{"type":"string"}},["query"]),
  "output_schema":_schema({"results":{"type":"array"}}),"permission":"allowed","side_effect":False},
 {"name":"web_search","description":"Web search via configured provider (WEB_SEARCH_API_KEY). Unavailable without it.",
  "input_schema":_schema({"query":{"type":"string"}},["query"]),
  "output_schema":_schema({"results":{"type":"array"}}),"permission":"allowed","side_effect":False},
 {"name":"n8n_webhook","description":"POST to an n8n webhook URL from N8N_WEBHOOK_URL env. Approval required.",
  "input_schema":_schema({"payload":{"type":"object"}}),
  "output_schema":_schema({"status":{"type":"integer"}}),"permission":"approval","side_effect":True},
 {"name":"mcp_tool","description":"MCP-compatible tool adapter interface. No MCP server configured in v1.",
  "input_schema":_schema({"tool":{"type":"string"},"arguments":{"type":"object"}}),
  "output_schema":_schema({"result":{"type":"object"}}),"permission":"approval","side_effect":True},
]

# Tools that execute code or cause side effects. Disabled at the API level when
# UAF_PUBLIC_DEMO=1 (internet-facing demo has no per-user isolation).
DISABLED_IN_PUBLIC_DEMO = {"python_sandbox", "http_request", "file_write",
                           "n8n_webhook", "mcp_tool"}

def public_demo_enabled(env=None):
    env = os.environ if env is None else env
    return str(env.get("UAF_PUBLIC_DEMO", "")).strip().lower() in ("1", "true", "yes", "on")

def tool_status(name, public_demo=False):
    if public_demo and name in DISABLED_IN_PUBLIC_DEMO:
        return "disabled in public demo"
    if name == "web_search":
        return "available" if os.environ.get("WEB_SEARCH_API_KEY") else "unavailable: set WEB_SEARCH_API_KEY (search provider) in server environment"
    if name == "n8n_webhook":
        return "available" if os.environ.get("N8N_WEBHOOK_URL") else "unavailable: set N8N_WEBHOOK_URL in server environment"
    if name == "mcp_tool":
        return "unavailable: MCP adapter interface only in v1, no MCP server configured"
    return "available"

def list_tools(public_demo=False):
    return [{**t, "status": tool_status(t["name"], public_demo),
             "disabled_in_public_demo": bool(public_demo and t["name"] in DISABLED_IN_PUBLIC_DEMO)}
            for t in TOOLS]

def analyze_csv(text):
    rows = list(csv.DictReader(io.StringIO(text or "")))
    if not rows:
        return {"rows": 0, "columns": [], "stats": {}, "note": "No data rows parsed."}
    cols = list(rows[0].keys())
    stats = {}
    for c in cols:
        vals = [r.get(c, "") for r in rows]
        nums = []
        for v in vals:
            try: nums.append(float(str(v).replace(",", "")))
            except (ValueError, TypeError): pass
        if nums and len(nums) >= max(1, len(vals) // 2):
            stats[c] = {"type": "numeric", "count": len(nums), "min": min(nums), "max": max(nums),
                        "mean": round(statistics.fmean(nums), 4),
                        "median": round(statistics.median(nums), 4), "sum": round(sum(nums), 4)}
        else:
            stats[c] = {"type": "text", "unique": len(set(vals)),
                        "top_values": Counter(vals).most_common(5)}
    return {"rows": len(rows), "columns": cols, "stats": stats,
            "preview": rows[:5]}

def run_python(code, timeout=5):
    if len(code or "") > 20000:
        return {"error": "Code too large (max 20000 chars)"}
    try:
        p = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True,
                           text=True, timeout=timeout, cwd="/tmp" if os.path.isdir("/tmp") else None)
        return {"stdout": p.stdout[:8000], "stderr": p.stderr[:4000], "returncode": p.returncode,
                "note": "Subprocess isolation with timeout; not a hardened sandbox."}
    except subprocess.TimeoutExpired:
        return {"error": f"Timed out after {timeout}s", "returncode": -1}

def _ssrf_guard(url):
    m = re.match(r"https?://([^/:]+)", url or "")
    if not m: return "Only http(s) URLs are allowed"
    host = m.group(1)
    try:
        infos = socket.getaddrinfo(host, None)
    except Exception as e:
        return f"DNS failed: {e}"
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved:
            return f"Blocked: {host} resolves to non-public IP {ip} (SSRF guard)"
    return None

def _safe_join(base, path):
    base = os.path.abspath(base)
    target = os.path.abspath(os.path.join(base, path or ""))
    if target != base and not target.startswith(base + os.sep):
        return None
    return target

def run_tool(name, inp, approved=False, workspace="data/workspaces", rag_search=None,
             public_demo=False):
    tool = next((t for t in TOOLS if t["name"] == name), None)
    if not tool: return {"error": f"Unknown tool {name}"}
    if public_demo and name in DISABLED_IN_PUBLIC_DEMO:
        return {"error": f"Tool '{name}' is disabled in public demo mode. "
                         "Run Universal Agent Factory locally to use it.",
                "disabled_in_public_demo": True}
    if tool["permission"] == "approval" and not approved:
        return {"error": f"Tool '{name}' needs human approval (side effects). Re-run with approved=true.",
                "approval_required": True}
    inp = inp or {}
    try:
        if name == "csv_analyzer":
            return {"result": analyze_csv(inp.get("csv_text") or inp.get("csv") or inp.get("data") or "")}
        if name == "python_sandbox":
            return {"result": run_python(inp.get("code",""))}
        if name == "http_request":
            err = _ssrf_guard(inp.get("url",""))
            if err: return {"error": err}
            req = urllib.request.Request(inp["url"], headers={"User-Agent": "UniversalAgentFactory/1.0"})
            with urllib.request.urlopen(req, timeout=15) as r:
                body = r.read(20000).decode("utf-8", "replace")
                return {"result": {"status": r.status, "body_preview": body[:4000]}}
        if name == "file_read":
            target = _safe_join(workspace, inp.get("path",""))
            if not target: return {"error": "Path traversal blocked: outside agent workspace"}
            with open(target, encoding="utf-8", errors="replace") as f:
                return {"result": {"content": f.read(20000)}}
        if name == "file_write":
            target = _safe_join(workspace, inp.get("path",""))
            if not target: return {"error": "Path traversal blocked: outside agent workspace"}
            os.makedirs(os.path.dirname(target), exist_ok=True)
            with open(target, "w", encoding="utf-8") as f:
                f.write(str(inp.get("content",""))[:100000])
            return {"result": {"written": inp.get("path")}}
        if name == "document_search":
            if not rag_search: return {"error": "Knowledge base not wired"}
            return {"result": {"results": rag_search(inp.get("query",""))}}
        if name == "web_search":
            if not os.environ.get("WEB_SEARCH_API_KEY"):
                return {"error": "Web search unavailable: no search provider configured. "
                                 "Set WEB_SEARCH_API_KEY in the server environment. "
                                 "The agent will say so instead of inventing results.",
                        "unavailable": True}
            return {"error": "Search provider key set, but provider adapter not implemented in v1.",
                    "unavailable": True}
        if name == "n8n_webhook":
            url = os.environ.get("N8N_WEBHOOK_URL")
            if not url: return {"error": "n8n unavailable: N8N_WEBHOOK_URL not set", "unavailable": True}
            req = urllib.request.Request(url, data=json.dumps(inp.get("payload",{})).encode(),
                                         headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=15) as r:
                return {"result": {"status": r.status}}
        if name == "mcp_tool":
            return {"error": "MCP adapter interface only in v1; no MCP server configured.", "unavailable": True}
    except Exception as e:
        return {"error": f"{type(e).__name__}: {e}"}
    return {"error": "Not implemented"}
