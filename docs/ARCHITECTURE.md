# Architecture

```mermaid
flowchart TD
  UI[Vanilla JS UI] --> API[Python stdlib HTTP API]
  API --> ENG[Generation Engine: Analyzer/Architect/Builder/Validator]
  API --> RT[Runtime: single + supervisor multi-agent]
  API --> TOOLS[Tool Registry: permissions + approval]
  API --> KB[Knowledge: TF-IDF retrieval]
  API --> DB[(SQLite + migrations)]
  RT --> PROV[Provider adapters: Ollama / OpenAI-compatible / Gemini / Anthropic / local fallback]
  TOOLS --> SUB[Subprocess isolation + timeout]
```

```
Browser UI ──HTTP/JSON──> app/server.py ──> engine.py (design/generate/validate)
                              │           providers.py (model adapters, env keys)
                              │           tools.py (registry, SSRF guard, sandbox)
                              │           rag.py (TF-IDF, not embeddings)
                              │           exporter.py (standalone ZIP)
                              └──────────> db.py (SQLite, schema_version migrations)
```

## Decisions
- **Stdlib-only backend**: zero pip installs; runs on i5-6200U/8GB with just Python 3.
  FastAPI/Next.js/LangGraph/ChromaDB are documented adapter targets, not v1 dependencies.
- **Rule-based generation**: deterministic, offline, testable. LLM used at chat/run time.
- **Honest fallback**: no model => labelled local fallback, never fake AI replies.
- **Security**: env-only secrets, approval-gated side effects, SSRF guard, workspace
  path scoping, subprocess timeouts, rate limiting, audit log, secret redaction.
