import io, json, os, subprocess, sys, tempfile, threading, unittest, urllib.request, zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from app import engine, providers, tools as toolmod
from app.db import DB
from app.exporter import export_zip
import app.server as servermod

def start_server(db_path):
    servermod.APP = servermod.App(db_path)
    srv = ThreadingHTTPServer(("127.0.0.1", 0), servermod.Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}"

def req(base, method, path, body=None, headers=None):
    code, out, _ = req_full(base, method, path, body, headers)
    return code, out

def req_full(base, method, path, body=None, headers=None):
    data = json.dumps(body).encode() if body is not None else None
    hdrs = {"Content-Type": "application/json"}
    hdrs.update(headers or {})
    r = urllib.request.Request(base + path, data=data, method=method, headers=hdrs)
    try:
        with urllib.request.urlopen(r, timeout=30) as resp:
            raw = resp.read()
            return resp.status, json.loads(raw) if raw[:1] in b"[{" else raw, resp.headers
    except urllib.error.HTTPError as e:
        raw = e.read()
        return e.code, json.loads(raw) if raw[:1] in b"[{" else raw, e.headers

class StubOllama(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self):
        body = json.dumps({"models": [{"name": "stub-model"}]}).encode()
        self.send_response(200); self.send_header("Content-Length", str(len(body))); self.end_headers()
        self.wfile.write(body)
    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0); self.rfile.read(n)
        body = json.dumps({"message": {"content": "stub ollama reply"},
                           "prompt_eval_count": 5, "eval_count": 3}).encode()
        self.send_response(200); self.send_header("Content-Length", str(len(body))); self.end_headers()
        self.wfile.write(body)

class FactoryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp()
        cls.db_path = os.path.join(cls.tmp, "factory.db")
        cls.srv, cls.base = start_server(cls.db_path)

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()

    def test_01_coding_agent_create_and_chat(self):
        code, out = req(self.base, "POST", "/api/agents",
                        {"prompt": "Build a Python Coding Assistant Agent."})
        self.assertEqual(code, 201)
        a = out["agent"]
        self.assertIn("Coding", a["name"]); self.assertTrue(a["instructions"])
        self.assertIn("python_sandbox", a["tools"])
        self.assertTrue(a["spec"]["validation"]["ok"])
        code, chat = req(self.base, "POST", f"/api/agents/{a['id']}/chat",
                         {"message": "Write a hello world"})
        self.assertEqual(code, 200)
        self.assertEqual(chat["mode"], "local-fallback")
        self.assertIn("local fallback", chat["reply"])

    def test_02_research_agent_unavailable_tools_reported(self):
        code, out = req(self.base, "POST", "/api/agents",
                        {"prompt": "Build a research agent that searches the web and creates reports."})
        a = out["agent"]; self.assertIn("web_search", a["tools"])
        code, tools = req(self.base, "GET", "/api/tools")
        ws = next(t for t in tools["tools"] if t["name"] == "web_search")
        if not os.environ.get("WEB_SEARCH_API_KEY"):
            self.assertIn("unavailable", ws["status"])
            code, res = req(self.base, "POST", "/api/tools/web_search/run",
                            {"input": {"query": "x"}})
            self.assertTrue(res.get("unavailable"))

    def test_03_data_analyst_csv(self):
        code, out = req(self.base, "POST", "/api/agents",
                        {"prompt": "Build a Data Analyst Agent that analyzes CSV files."})
        a = out["agent"]; self.assertIn("csv_analyzer", a["tools"])
        csv_text = "name,score\nA,10\nB,20\nC,30\n"
        code, res = req(self.base, "POST", "/api/tools/csv_analyzer/run",
                        {"input": {"csv_text": csv_text}})
        r = res["result"]
        self.assertEqual(r["rows"], 3); self.assertEqual(r["stats"]["score"]["mean"], 20)
        code, chat = req(self.base, "POST", f"/api/agents/{a['id']}/chat",
                         {"message": "Analyze this", "csv_text": csv_text})
        self.assertIn("CSV analysis", chat["reply"])

    def test_04_multi_agent_team_and_approval(self):
        code, out = req(self.base, "POST", "/api/agents",
                        {"prompt": "Build a multi-agent research team with supervisor, research, analysis and QA agents.",
                         "require_approval": True})
        a = out["agent"]; self.assertEqual(a["architecture"], "multi")
        code, res = req(self.base, "POST", f"/api/agents/{a['id']}/run",
                        {"task": "Research local LLMs", "approved": False})
        self.assertEqual(res["execution"]["status"], "awaiting_approval")
        code, res = req(self.base, "POST", f"/api/agents/{a['id']}/run",
                        {"task": "Research local LLMs", "approved": True})
        ex = res["execution"]
        self.assertEqual(ex["status"], "completed")
        self.assertEqual([s["role"] for s in ex["steps"]],
                         ["Supervisor", "Research Agent", "Analysis Agent", "QA Agent"])
        self.assertIn("Team result", ex["result"])

    def test_05_ollama_stub_provider(self):
        stub = ThreadingHTTPServer(("127.0.0.1", 0), StubOllama)
        threading.Thread(target=stub.serve_forever, daemon=True).start()
        old = os.environ.get("OLLAMA_HOST")
        os.environ["OLLAMA_HOST"] = f"http://127.0.0.1:{stub.server_address[1]}"
        try:
            self.assertTrue(providers.test_provider("ollama")["ok"])
            agent = engine.generate("Build a research agent", provider="ollama", model="stub-model")
            res = providers.chat(agent, "hi")
            self.assertEqual(res["reply"], "stub ollama reply")
            self.assertEqual(res["usage"]["completion_tokens"], 3)
        finally:
            stub.shutdown()
            if old is None: os.environ.pop("OLLAMA_HOST", None)
            else: os.environ["OLLAMA_HOST"] = old

    def test_06_export_zip_runs(self):
        code, out = req(self.base, "POST", "/api/agents",
                        {"prompt": "Build a Python Coding Assistant Agent."})
        aid = out["agent"]["id"]
        with urllib.request.urlopen(self.base + f"/api/agents/{aid}/export", timeout=30) as resp:
            data = resp.read()
        z = zipfile.ZipFile(io.BytesIO(data))
        names = z.namelist()
        for suffix in ("agent.py","config.json","README.md","requirements.txt",
                       ".env.example","Dockerfile","test_agent.py"):
            self.assertTrue(any(n.endswith(suffix) for n in names), suffix)
        self.assertNotIn(b"sk-", z.read([n for n in names if n.endswith(".env.example")][0]))
        dest = tempfile.mkdtemp(); z.extractall(dest)
        agent_py = [os.path.join(dest, n) for n in names if n.endswith("agent.py")][0]
        out = subprocess.run([sys.executable, agent_py, "--help"], capture_output=True, text=True)
        self.assertEqual(out.returncode, 0)
        out = subprocess.run([sys.executable, agent_py, "hello"], capture_output=True, text=True)
        self.assertEqual(out.returncode, 0); self.assertTrue(out.stdout.strip())

    def test_07_restart_persistence(self):
        code, out = req(self.base, "POST", "/api/agents",
                        {"prompt": "Build an education tutor agent."})
        aid = out["agent"]["id"]
        db2 = DB(self.db_path)  # simulate restart: new connection, same file
        self.assertIsNotNone(db2.get_agent(aid))

    def test_08_security_and_rag(self):
        # path traversal blocked
        res = toolmod.run_tool("file_read", {"path": "../../etc/passwd"}, workspace=self.tmp)
        self.assertIn("traversal", res["error"])
        # approval gate
        res = toolmod.run_tool("file_write", {"path": "x.txt", "content": "hi"},
                               approved=False, workspace=self.tmp)
        self.assertTrue(res.get("approval_required"))
        # SSRF guard
        res = toolmod.run_tool("http_request", {"url": "http://127.0.0.1:8090/"},
                               approved=True, workspace=self.tmp)
        self.assertIn("Blocked", res["error"])
        # python sandbox timeout/output
        res = toolmod.run_tool("python_sandbox", {"code": "print(2+2)"})
        self.assertEqual(res["result"]["stdout"].strip(), "4")
        # knowledge TF-IDF with attribution
        code, col = req(self.base, "POST", "/api/knowledge", {"name": "Docs"})
        cid = col["collection"]["id"]
        code, _ = req(self.base, "POST", f"/api/knowledge/{cid}/documents",
                      {"filename": "notes.txt", "content": "Portable AI runs Qwen locally offline on CPU."})
        self.assertEqual(code, 201)
        code, found = req(self.base, "POST", "/api/knowledge/search", {"query": "Qwen offline"})
        self.assertTrue(found["results"])
        self.assertEqual(found["results"][0]["source"], "notes.txt")
        # PDF honestly unsupported
        code, err = req(self.base, "POST", f"/api/knowledge/{cid}/documents",
                        {"filename": "x.pdf", "content": "..."})
        self.assertEqual(code, 400); self.assertIn("not supported", err["error"])

    def test_09_crud_versions_duplicate_delete(self):
        code, out = req(self.base, "POST", "/api/agents", {"prompt": "Build a sales agent."})
        aid = out["agent"]["id"]
        code, upd = req(self.base, "PUT", f"/api/agents/{aid}",
                        {"instructions": "New instructions", "memory_enabled": False})
        self.assertEqual(upd["agent"]["version"], 2)
        code, dup = req(self.base, "POST", f"/api/agents/{aid}/duplicate", {})
        self.assertIn("(copy)", dup["agent"]["name"])
        code, _ = req(self.base, "DELETE", f"/api/agents/{dup['agent']['id']}")
        self.assertEqual(code, 200)
        code, got = req(self.base, "GET", f"/api/agents/{aid}")
        self.assertGreaterEqual(len(got["versions"]), 2)

class PublicDemoTests(unittest.TestCase):
    """Render/public-internet safety: env port, demo tool blocking, password gate."""
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp()
        cls.srv, cls.base = start_server(os.path.join(cls.tmp, "factory.db"))

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        os.environ.pop("UAF_PUBLIC_DEMO", None)
        os.environ.pop("UAF_ACCESS_PASSWORD", None)

    def test_10_port_and_host_env(self):
        self.assertEqual(servermod.resolve_host_port({}), ("127.0.0.1", 8090))
        self.assertEqual(servermod.resolve_host_port(
            {"UAF_HOST": "0.0.0.0", "UAF_PORT": "9000"}), ("0.0.0.0", 9000))
        # Render PORT/HOST override the UAF_* vars
        self.assertEqual(servermod.resolve_host_port(
            {"HOST": "0.0.0.0", "PORT": "10000",
             "UAF_HOST": "127.0.0.1", "UAF_PORT": "8090"}), ("0.0.0.0", 10000))

    def test_11_public_demo_blocks_dangerous_tools(self):
        os.environ["UAF_PUBLIC_DEMO"] = "1"
        try:
            code, health = req(self.base, "GET", "/api/health")
            self.assertEqual(code, 200)
            self.assertTrue(health["public_demo"])
            self.assertIn("Public demo", health["banner"])
            for name in ("python_sandbox", "http_request", "file_write",
                         "n8n_webhook", "mcp_tool"):
                code, out = req(self.base, "POST", f"/api/tools/{name}/run",
                                {"input": {"code": "print(1)", "url": "https://example.com",
                                           "path": "x.txt", "content": "hi"},
                                 "approved": True})
                self.assertEqual(code, 403, name)
                self.assertIn("disabled in public demo", out["error"])
            # Safe features still work: agent creation, CSV tool, chat, status flags
            code, out = req(self.base, "POST", "/api/agents",
                            {"prompt": "Build a Data Analyst Agent that analyzes CSV files."})
            self.assertEqual(code, 201)
            code, res = req(self.base, "POST", "/api/tools/csv_analyzer/run",
                            {"input": {"csv_text": "a,b\n1,2\n3,4\n"}})
            self.assertEqual(code, 200); self.assertEqual(res["result"]["rows"], 2)
            code, status = req(self.base, "GET", "/api/status")
            self.assertTrue(status["public_demo"])
            sandbox = next(t for t in status["tools"] if t["name"] == "python_sandbox")
            self.assertEqual(sandbox["status"], "disabled in public demo")
        finally:
            os.environ.pop("UAF_PUBLIC_DEMO", None)
        # Local mode: sandbox works again
        code, res = req(self.base, "POST", "/api/tools/python_sandbox/run",
                        {"input": {"code": "print(2+2)"}})
        self.assertEqual(code, 200)
        self.assertEqual(res["result"]["stdout"].strip(), "4")

    def test_12_access_password_gate(self):
        os.environ["UAF_ACCESS_PASSWORD"] = "test-only-password"
        try:
            code, health = req(self.base, "GET", "/api/health")  # health stays open
            self.assertEqual(code, 200); self.assertTrue(health["auth_required"])
            code, out = req(self.base, "GET", "/api/agents")
            self.assertEqual(code, 401); self.assertTrue(out["auth_required"])
            code, out = req(self.base, "POST", "/api/auth/login", {"password": "wrong"})
            self.assertEqual(code, 401)
            code, out, headers = req_full(self.base, "POST", "/api/auth/login",
                                          {"password": "test-only-password"})
            self.assertEqual(code, 200)
            cookie = headers.get("Set-Cookie", "")
            self.assertIn("uaf_auth=", cookie); self.assertIn("HttpOnly", cookie)
            self.assertNotIn("test-only-password", cookie)
            code, out = req(self.base, "GET", "/api/agents",
                            headers={"Cookie": cookie.split(";")[0]})
            self.assertEqual(code, 200)
            code, out = req(self.base, "GET", "/api/agents",
                            headers={"X-UAF-Password": "test-only-password"})
            self.assertEqual(code, 200)
        finally:
            os.environ.pop("UAF_ACCESS_PASSWORD", None)

if __name__ == "__main__":
    unittest.main()
