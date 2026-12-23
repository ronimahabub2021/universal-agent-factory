"""SQLite storage with versioned migrations (stdlib only)."""
import json, os, sqlite3, threading, time, uuid

def _id(): return uuid.uuid4().hex[:16]
def _now(): return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())

MIGRATIONS = [
    # v1
    """
    CREATE TABLE IF NOT EXISTS agents(
      id TEXT PRIMARY KEY, name TEXT NOT NULL, description TEXT DEFAULT '',
      category TEXT DEFAULT 'Custom', prompt TEXT DEFAULT '', instructions TEXT DEFAULT '',
      architecture TEXT DEFAULT 'single', provider TEXT DEFAULT 'local-fallback',
      model TEXT DEFAULT '', tools TEXT DEFAULT '[]', memory_enabled INTEGER DEFAULT 1,
      spec TEXT DEFAULT '{}', code TEXT DEFAULT '', version INTEGER DEFAULT 1,
      created_at TEXT, updated_at TEXT);
    CREATE TABLE IF NOT EXISTS agent_versions(
      id TEXT PRIMARY KEY, agent_id TEXT, version INTEGER, snapshot TEXT, created_at TEXT);
    CREATE TABLE IF NOT EXISTS executions(
      id TEXT PRIMARY KEY, agent_id TEXT, status TEXT, task TEXT, result TEXT DEFAULT '',
      steps TEXT DEFAULT '[]', created_at TEXT);
    CREATE TABLE IF NOT EXISTS conversations(
      id TEXT PRIMARY KEY, agent_id TEXT, created_at TEXT);
    CREATE TABLE IF NOT EXISTS messages(
      id TEXT PRIMARY KEY, conversation_id TEXT, agent_id TEXT, role TEXT, content TEXT, created_at TEXT);
    CREATE TABLE IF NOT EXISTS knowledge_collections(
      id TEXT PRIMARY KEY, name TEXT NOT NULL, created_at TEXT);
    CREATE TABLE IF NOT EXISTS documents(
      id TEXT PRIMARY KEY, collection_id TEXT, filename TEXT, content TEXT, created_at TEXT);
    CREATE TABLE IF NOT EXISTS workflows(
      id TEXT PRIMARY KEY, name TEXT NOT NULL, steps TEXT DEFAULT '[]', created_at TEXT);
    CREATE TABLE IF NOT EXISTS audit_logs(
      id TEXT PRIMARY KEY, action TEXT, detail TEXT, created_at TEXT);
    CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT);
    """,
    # v2: usage tracking
    """
    CREATE TABLE IF NOT EXISTS usage_logs(
      id TEXT PRIMARY KEY, provider TEXT, model TEXT, prompt_tokens INTEGER DEFAULT 0,
      completion_tokens INTEGER DEFAULT 0, created_at TEXT);
    """,
]

class DB:
    def __init__(self, path):
        self.path = path
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        self.lock = threading.Lock()
        self.conn = sqlite3.connect(path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self._migrate()

    def _migrate(self):
        with self.lock:
            self.conn.execute("CREATE TABLE IF NOT EXISTS schema_version(version INTEGER)")
            row = self.conn.execute("SELECT version FROM schema_version").fetchone()
            cur = row[0] if row else 0
            for i, sql in enumerate(MIGRATIONS, start=1):
                if i > cur:
                    self.conn.executescript(sql)
                    cur = i
            self.conn.execute("DELETE FROM schema_version")
            self.conn.execute("INSERT INTO schema_version VALUES(?)", (cur,))
            self.conn.commit()

    def execute(self, sql, params=()):
        with self.lock:
            c = self.conn.execute(sql, params); self.conn.commit(); return c

    def query(self, sql, params=()):
        with self.lock:
            return [dict(r) for r in self.conn.execute(sql, params).fetchall()]

    def audit(self, action, detail=""):
        self.execute("INSERT INTO audit_logs VALUES(?,?,?,?)", (_id(), action, str(detail)[:500], _now()))

    # agents
    def create_agent(self, a):
        a = dict(a); a["id"] = _id(); a["created_at"] = a["updated_at"] = _now(); a.setdefault("version", 1)
        self.execute("""INSERT INTO agents(id,name,description,category,prompt,instructions,architecture,
          provider,model,tools,memory_enabled,spec,code,version,created_at,updated_at)
          VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
          (a["id"], a["name"], a.get("description",""), a.get("category","Custom"), a.get("prompt",""),
           a.get("instructions",""), a.get("architecture","single"), a.get("provider","local-fallback"),
           a.get("model",""), json.dumps(a.get("tools",[])), 1 if a.get("memory_enabled",True) else 0,
           json.dumps(a.get("spec",{})), a.get("code",""), a["version"], a["created_at"], a["updated_at"]))
        self._snapshot(a); self.audit("agent.create", a["name"])
        return self.get_agent(a["id"])

    def _snapshot(self, a):
        self.execute("INSERT INTO agent_versions VALUES(?,?,?,?,?)",
                     (_id(), a["id"], a.get("version",1), json.dumps(a, default=str), _now()))

    @staticmethod
    def _agent_out(r):
        if not r: return None
        r = dict(r); r["tools"] = json.loads(r.get("tools") or "[]")
        r["spec"] = json.loads(r.get("spec") or "{}"); r["memory_enabled"] = bool(r["memory_enabled"])
        return r

    def get_agent(self, aid):
        rows = self.query("SELECT * FROM agents WHERE id=?", (aid,))
        return self._agent_out(rows[0]) if rows else None

    def list_agents(self):
        return [self._agent_out(r) for r in self.query("SELECT * FROM agents ORDER BY updated_at DESC")]

    def update_agent(self, aid, fields):
        cur = self.get_agent(aid)
        if not cur: return None
        allowed = ["name","description","category","instructions","architecture","provider","model","tools","memory_enabled"]
        for k in allowed:
            if k in fields: cur[k] = fields[k]
        cur["version"] = int(cur.get("version",1)) + 1; cur["updated_at"] = _now()
        self.execute("""UPDATE agents SET name=?,description=?,category=?,instructions=?,architecture=?,
          provider=?,model=?,tools=?,memory_enabled=?,version=?,updated_at=? WHERE id=?""",
          (cur["name"],cur["description"],cur["category"],cur["instructions"],cur["architecture"],
           cur["provider"],cur["model"],json.dumps(cur["tools"]),1 if cur["memory_enabled"] else 0,
           cur["version"],cur["updated_at"],aid))
        self._snapshot(cur); self.audit("agent.update", cur["name"])
        return self.get_agent(aid)

    def delete_agent(self, aid):
        a = self.get_agent(aid)
        if not a: return False
        for t in ("agents","agent_versions","messages","conversations","executions"):
            col = "id" if t == "agents" else "agent_id"
            self.execute(f"DELETE FROM {t} WHERE {col}=?", (aid,))
        self.audit("agent.delete", a["name"]); return True

    def versions(self, aid):
        return self.query("SELECT id,agent_id,version,created_at FROM agent_versions WHERE agent_id=? ORDER BY version", (aid,))

    def add_message(self, aid, role, content):
        self.execute("INSERT INTO messages VALUES(?,?,?,?,?,?)", (_id(), aid, aid, role, content, _now()))

    def messages(self, aid, limit=50):
        return self.query("SELECT role,content,created_at FROM messages WHERE agent_id=? ORDER BY created_at DESC LIMIT ?", (aid, limit))[::-1]

    def create_execution(self, aid, task, status="running"):
        eid = _id()
        self.execute("INSERT INTO executions VALUES(?,?,?,?,?,?,?)", (eid, aid, status, task, "", "[]", _now()))
        return eid

    def finish_execution(self, eid, status, result, steps):
        self.execute("UPDATE executions SET status=?,result=?,steps=? WHERE id=?",
                     (status, result, json.dumps(steps), eid))
        rows = self.query("SELECT * FROM executions WHERE id=?", (eid,))
        if rows: rows[0]["steps"] = json.loads(rows[0]["steps"] or "[]")
        return rows[0] if rows else None

    def executions(self, limit=100):
        rows = self.query("SELECT * FROM executions ORDER BY created_at DESC LIMIT ?", (limit,))
        for r in rows: r["steps"] = json.loads(r.get("steps") or "[]")
        return rows

    def log_usage(self, provider, model, usage):
        if not usage: return
        self.execute("INSERT INTO usage_logs VALUES(?,?,?,?,?,?)",
                     (_id(), provider, model, int(usage.get("prompt_tokens",0) or 0),
                      int(usage.get("completion_tokens",0) or 0), _now()))

    def get_settings(self):
        return {r["key"]: r["value"] for r in self.query("SELECT * FROM settings")}

    def set_settings(self, d):
        for k, v in d.items():
            self.execute("INSERT OR REPLACE INTO settings VALUES(?,?)", (str(k), str(v)))
        return self.get_settings()
