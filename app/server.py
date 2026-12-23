#!/usr/bin/env python3
"""Universal Agent Factory server — Python stdlib only, zero pip installs.
Serves the UI and JSON API on one port (default 127.0.0.1:8090)."""
import argparse, hashlib, hmac, json, os, re, sys, time
from collections import defaultdict, deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, unquote

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app.db import DB, _id, _now
from app import engine, providers, tools as toolmod, rag
from app.exporter import export_zip

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STATIC = os.path.join(ROOT, "app", "static")
VERSION = "1.1.0"
SECRET_RE = re.compile(r"(sk-[A-Za-z0-9_-]{8,}|api[_-]?key\s*[:=]\s*\S+)", re.I)

def redact(s):
    return SECRET_RE.sub("[REDACTED]", str(s))

PUBLIC_DEMO_BANNER = "Public demo \u2014 data resets, dangerous tools disabled"

def resolve_host_port(env=None):
    """Render sets PORT (and we set HOST); locally default 127.0.0.1:8090.
    PORT overrides UAF_PORT, HOST overrides UAF_HOST."""
    env = os.environ if env is None else env
    host = env.get("HOST") or env.get("UAF_HOST") or "127.0.0.1"
    port = int(env.get("PORT") or env.get("UAF_PORT") or "8090")
    return host, port

def _access_password():
    return os.environ.get("UAF_ACCESS_PASSWORD") or ""

def _auth_token(password):
    return hmac.new(password.encode(), b"uaf-session-v1", hashlib.sha256).hexdigest()

class App:
    def __init__(self, db_path=None):
        self.db = DB(db_path or os.environ.get("UAF_DB", os.path.join(ROOT, "data", "factory.db")))
        self.workspace = os.path.join(ROOT, "data", "workspaces")
        os.makedirs(self.workspace, exist_ok=True)

    def rag_search(self, query, collection_id=None):
        return rag.search(self.db, query, collection_id)

    def run_agent(self, agent, task, approved=False):
        eid = self.db.create_execution(agent["id"], task)
        steps = []
        if agent["architecture"] == "multi" and not approved and \
           (agent.get("spec", {}).get("require_approval")):
            return self.db.finish_execution(eid, "awaiting_approval",
                "Approval checkpoint: re-run with approved=true to let the team execute.", steps)
        if agent["architecture"] == "multi":
            roles = [("Supervisor", "Plan and delegate this task, then aggregate: "),
                     ("Research Agent", "Gather evidence and key facts for: "),
                     ("Analysis Agent", "Analyze findings and draft the answer for: "),
                     ("QA Agent", "Check the draft for errors, gaps and unsupported claims: ")]
            outputs = []
            for role, prefix in roles:
                sub = dict(agent); sub["name"] = f"{agent['name']} · {role}"
                res = providers.chat(sub, prefix + task)
                steps.append({"agent": sub["name"], "role": role, "output": res["reply"],
                              "mode": res["mode"]})
                outputs.append(res["reply"])
                self.db.log_usage(res["provider"], res["model"], res.get("usage"))
            result = ("Team result (supervisor aggregation of research, analysis and QA steps):\n\n" +
                      "\n\n".join(f"## {s['role']}\n{s['output']}" for s in steps))
            return self.db.finish_execution(eid, "completed", result, steps)
        res = providers.chat(agent, task, self.db.messages(agent["id"]) if agent["memory_enabled"] else [])
        steps.append({"agent": agent["name"], "role": "Agent", "output": res["reply"], "mode": res["mode"]})
        self.db.log_usage(res["provider"], res["model"], res.get("usage"))
        return self.db.finish_execution(eid, "completed", res["reply"], steps)

APP = None
RATE = defaultdict(deque)

def rate_limited(ip, limit=240, window=60):
    now = time.time(); q = RATE[ip]
    while q and q[0] < now - window: q.popleft()
    q.append(now)
    return len(q) > limit

class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    def log_message(self, fmt, *args):
        sys.stderr.write(redact(fmt % args) + "\n")

    def _send(self, code, body, ctype="application/json", extra_headers=None):
        if isinstance(body, (dict, list)): body = json.dumps(body).encode()
        elif isinstance(body, str): body = body.encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        for k, v in (extra_headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _json_body(self):
        n = int(self.headers.get("Content-Length") or 0)
        if n > 5_000_000: raise ValueError("Body too large (max 5 MB)")
        raw = self.rfile.read(n) if n else b"{}"
        return json.loads(raw.decode() or "{}")

    def do_GET(self): self._route("GET")
    def do_POST(self): self._route("POST")
    def do_PUT(self): self._route("PUT")
    def do_DELETE(self): self._route("DELETE")

    def _route(self, method):
        try:
            if rate_limited(self.client_address[0]):
                return self._send(429, {"error": "Rate limit exceeded, slow down."})
            path = unquote(urlparse(self.path).path)
            if not path.startswith("/api/"):
                return self._static(path)
            body = self._json_body() if method in ("POST", "PUT") else {}
            if not self._auth_ok(path):
                return self._send(401, {"error": "Access password required.",
                                        "auth_required": True})
            self._api(method, path, body)
        except Exception as e:
            self._send(500, {"error": redact(f"{type(e).__name__}: {e}")})

    def _auth_ok(self, path):
        password = _access_password()
        if not password:
            return True
        if path in ("/api/health", "/api/auth/login"):
            return True
        header_pw = self.headers.get("X-UAF-Password") or ""
        if header_pw and hmac.compare_digest(header_pw, password):
            return True
        cookie = self.headers.get("Cookie") or ""
        for part in cookie.split(";"):
            name, _, value = part.strip().partition("=")
            if name == "uaf_auth" and hmac.compare_digest(value, _auth_token(password)):
                return True
        return False

    def _static(self, path):
        name = "index.html" if path in ("/", "") else path.lstrip("/")
        target = os.path.abspath(os.path.join(STATIC, name))
        if not target.startswith(os.path.abspath(STATIC) + os.sep) and target != os.path.join(STATIC, "index.html"):
            return self._send(403, {"error": "Forbidden"})
        if not os.path.isfile(target):
            target = os.path.join(STATIC, "index.html")
        ctype = {".html":"text/html",".css":"text/css",".js":"application/javascript"}.get(
            os.path.splitext(target)[1], "text/plain")
        with open(target, "rb") as f:
            self._send(200, f.read(), ctype + "; charset=utf-8")

    def _api(self, method, path, body):
        db = APP.db
        seg = [s for s in path.split("/") if s][1:]  # drop 'api'
        demo = toolmod.public_demo_enabled()
        if seg == ["health"]:
            return self._send(200, {"status": "ok", "version": VERSION,
                "mode": "public-demo" if demo else "local",
                "public_demo": demo,
                "banner": PUBLIC_DEMO_BANNER if demo else None,
                "auth_required": bool(_access_password())})
        if seg == ["auth", "login"] and method == "POST":
            password = _access_password()
            if not password:
                return self._send(200, {"ok": True, "auth_required": False})
            supplied = str(body.get("password", ""))
            if not hmac.compare_digest(supplied, password):
                return self._send(401, {"error": "Wrong access password.",
                                        "auth_required": True})
            cookie = (f"uaf_auth={_auth_token(password)}; Path=/; HttpOnly; "
                      "SameSite=Lax; Max-Age=604800")
            return self._send(200, {"ok": True, "auth_required": True},
                              extra_headers={"Set-Cookie": cookie})
        if seg == ["status"]:
            return self._send(200, {"providers": providers.provider_status(),
                "tools": toolmod.list_tools(public_demo=demo),
                "agents_count": len(db.list_agents()),
                "public_demo": demo,
                "banner": PUBLIC_DEMO_BANNER if demo else None,
                "auth_required": bool(_access_password()),
                "version": VERSION})
        if seg == ["templates"]:
            return self._send(200, {"templates": engine.TEMPLATES})
        if seg == ["categories"]:
            return self._send(200, {"categories": engine.CATEGORIES})
        if seg == ["tools"] and method == "GET":
            return self._send(200, {"tools": toolmod.list_tools(public_demo=demo),
                                    "public_demo": demo})
        if len(seg) == 3 and seg[0] == "tools" and seg[2] == "run" and method == "POST":
            if demo and seg[1] in toolmod.DISABLED_IN_PUBLIC_DEMO:
                db.audit("tool.blocked_public_demo", seg[1])
                return self._send(403, {"error": f"Tool '{seg[1]}' is disabled in public demo mode. "
                                        "Run Universal Agent Factory locally to use it.",
                                        "disabled_in_public_demo": True})
            out = toolmod.run_tool(seg[1], body.get("input", {}), bool(body.get("approved")),
                                   workspace=APP.workspace,
                                   rag_search=lambda q: APP.rag_search(q),
                                   public_demo=demo)
            db.audit("tool.run", seg[1])
            return self._send(400 if "error" in out else 200, out)
        if len(seg) == 3 and seg[0] == "providers" and seg[2] == "test" and method == "POST":
            return self._send(200, providers.test_provider(seg[1]))
        if seg == ["settings"]:
            if method == "PUT":
                safe = {k: v for k, v in body.items()
                        if k in ("default_provider","mode","theme") and v is not None}
                return self._send(200, {"settings": db.set_settings(safe)})
            return self._send(200, {"settings": db.get_settings()})
        if seg == ["executions"]:
            return self._send(200, {"executions": db.executions()})
        if seg == ["workflows"]:
            if method == "POST":
                wid = _id()
                db.execute("INSERT INTO workflows VALUES(?,?,?,?)",
                           (wid, str(body.get("name","Workflow"))[:120],
                            json.dumps(body.get("steps", [])), _now()))
                return self._send(201, {"workflow": {"id": wid, "name": body.get("name"),
                                                     "steps": body.get("steps", [])}})
            rows = db.query("SELECT * FROM workflows ORDER BY created_at DESC")
            for r in rows: r["steps"] = json.loads(r["steps"] or "[]")
            return self._send(200, {"workflows": rows})
        if seg and seg[0] == "knowledge":
            return self._knowledge(method, seg, body)
        if seg and seg[0] == "agents":
            return self._agents(method, seg, body)
        return self._send(404, {"error": f"No route {method} {path}"})

    def _knowledge(self, method, seg, body):
        db = APP.db
        if len(seg) == 1:
            if method == "POST":
                cid = _id()
                db.execute("INSERT INTO knowledge_collections VALUES(?,?,?)",
                           (cid, str(body.get("name","Collection"))[:120], _now()))
                return self._send(201, {"collection": {"id": cid, "name": body.get("name")}})
            rows = db.query("""SELECT c.*, COUNT(d.id) AS documents_count FROM knowledge_collections c
                               LEFT JOIN documents d ON d.collection_id=c.id GROUP BY c.id""")
            return self._send(200, {"collections": rows})
        if seg == ["knowledge", "search"] and method == "POST":
            return self._send(200, {"results": APP.rag_search(body.get("query",""),
                                                               body.get("collection_id"))})
        if len(seg) == 3 and seg[2] == "documents" and method == "POST":
            filename = os.path.basename(str(body.get("filename","document.txt")))[:200]
            ext = os.path.splitext(filename)[1].lower()
            if ext not in (".txt", ".md", ".csv"):
                return self._send(400, {"error": f"'{ext}' not supported in v1. Supported: .txt .md .csv. "
                    "PDF/DOCX extraction is not implemented (stdlib-only build) — paste text instead."})
            content = str(body.get("content",""))[:2_000_000]
            did = _id()
            db.execute("INSERT INTO documents VALUES(?,?,?,?,?)", (did, seg[1], filename, content, _now()))
            db.audit("knowledge.upload", filename)
            return self._send(201, {"document": {"id": did, "filename": filename, "chars": len(content)}})
        return self._send(404, {"error": "No knowledge route"})

    def _agents(self, method, seg, body):
        db = APP.db
        if len(seg) == 1:
            if method == "POST":
                prompt = str(body.get("prompt","")).strip()
                if not prompt: return self._send(400, {"error": "prompt is required"})
                agent = engine.generate(prompt, name=body.get("name") or None,
                    category=body.get("category") or None, provider=body.get("provider") or None,
                    model=body.get("model") or None, architecture=body.get("architecture") or None)
                if body.get("require_approval"):
                    agent["spec"]["require_approval"] = True
                saved = db.create_agent(agent)
                return self._send(201, {"agent": saved})
            return self._send(200, {"agents": db.list_agents()})
        aid = seg[1]
        agent = db.get_agent(aid)
        if not agent: return self._send(404, {"error": "Agent not found"})
        if len(seg) == 2:
            if method == "GET":
                return self._send(200, {"agent": agent, "versions": db.versions(aid)})
            if method == "PUT":
                return self._send(200, {"agent": db.update_agent(aid, body)})
            if method == "DELETE":
                db.delete_agent(aid); return self._send(200, {"deleted": aid})
        if seg[2] == "duplicate" and method == "POST":
            copy = {k: agent[k] for k in ("description","category","prompt","instructions",
                    "architecture","provider","model","tools","memory_enabled","spec","code")}
            copy["name"] = agent["name"] + " (copy)"
            return self._send(201, {"agent": db.create_agent(copy)})
        if seg[2] == "chat" and method == "POST":
            msg = str(body.get("message","")).strip()
            if not msg: return self._send(400, {"error": "message is required"})
            history = db.messages(aid) if agent["memory_enabled"] else []
            # CSV pasted/uploaded to a data agent: analyze locally first
            extra = ""
            if body.get("csv_text"):
                analysis = toolmod.analyze_csv(str(body["csv_text"]))
                extra = "\n\nCSV analysis (local tool):\n" + json.dumps(analysis, indent=2)[:4000]
            res = providers.chat(agent, msg + extra, history)
            if agent["memory_enabled"]:
                db.add_message(aid, "user", msg); db.add_message(aid, "assistant", res["reply"])
            db.log_usage(res["provider"], res["model"], res.get("usage"))
            db.audit("agent.chat", agent["name"])
            return self._send(200, res)
        if seg[2] == "run" and method == "POST":
            task = str(body.get("task","")).strip()
            if not task: return self._send(400, {"error": "task is required"})
            execution = APP.run_agent(agent, task, bool(body.get("approved")))
            return self._send(200, {"execution": execution})
        if seg[2] == "export" and method == "GET":
            data, filename = export_zip(agent)
            self.send_response(200)
            self.send_header("Content-Type", "application/zip")
            self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
            self.send_header("Content-Length", str(len(data))); self.end_headers()
            self.wfile.write(data); return
        return self._send(404, {"error": "No agent route"})

def main():
    global APP
    ap = argparse.ArgumentParser(description="Universal Agent Factory")
    env_host, env_port = resolve_host_port()
    ap.add_argument("--host", default=env_host)
    ap.add_argument("--port", type=int, default=env_port)
    ap.add_argument("--db", default=None)
    args = ap.parse_args()
    APP = App(args.db)
    server = ThreadingHTTPServer((args.host, args.port), Handler)
    print(f"Universal Agent Factory http://{args.host}:{args.port}  (Ctrl+C to stop)", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass

if __name__ == "__main__":
    main()
