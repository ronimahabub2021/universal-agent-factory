# Universal Agent Factory

**Describe → Design → Generate → Test → Run → Deploy**

An open-source platform to create AI agents from natural language: describe the
agent, the factory analyzes requirements, picks an architecture, generates
instructions + executable Python code + configuration, validates it, and lets
you chat with it, run it (single or multi-agent team), give it tools and
knowledge, and export it as a standalone project.

## Honest architecture (read this first)

This v1 is deliberately **lightweight** so it runs on a low-end PC
(i5-6200U / 8 GB, no GPU) with **zero installs**:

| Layer | v1 implementation | Planned adapter |
|---|---|---|
| Backend | Python 3 standard library only (`http.server`) | FastAPI |
| Frontend | Vanilla HTML/CSS/JS, original Claude-inspired UX | Next.js + Tailwind |
| Database | SQLite with versioned migrations | PostgreSQL |
| Retrieval | Local **TF-IDF** keyword search (not embeddings) | ChromaDB / vector DB |
| Orchestration | Built-in supervisor delegation | LangGraph |
| Generation engine | Deterministic rule-based analyzer/architect/builder/validator | LLM-assisted design |

No fake claims: without a configured model, agents reply in a clearly labelled
**local fallback** mode (planning + local tools). Web search, n8n and MCP report
themselves unavailable until configured — they never invent results.
PDF/DOCX upload is not implemented in v1 (TXT/MD/CSV work).

## Quick start

Requirements: Python 3.10+ only. No pip installs.

```bash
python3 app/server.py          # Linux/macOS
# Windows: double-click START.bat
```

Open http://127.0.0.1:8090 — frontend and backend are the same server/port.

### Connect a real model (pick one)

```bash
# Local Ollama
ollama pull qwen2.5:0.5b        # then choose provider "ollama" on the agent

# Local OpenAI-compatible server (e.g. llama.cpp llama-server, LM Studio)
OPENAI_BASE_URL=http://127.0.0.1:8081/v1 python3 app/server.py

# Cloud (keys only via environment, never stored)
OPENAI_API_KEY=... python3 app/server.py
GEMINI_API_KEY=... python3 app/server.py
ANTHROPIC_API_KEY=... python3 app/server.py
```

Other env vars: `OLLAMA_HOST`, `OLLAMA_MODEL`, `OPENAI_MODEL`,
`WEB_SEARCH_API_KEY`, `N8N_WEBHOOK_URL`, `UAF_PORT`, `UAF_HOST`, `UAF_DB`.

## What works

- Natural-language agent creation with structured spec (objective, inputs/outputs,
  tools, risks, single vs multi), generated Python code, validation, versioning.
- 24 categories + custom; templates; duplicate/delete (with confirmation in UI).
- Playground chat with memory toggle; multi-agent teams (supervisor → research →
  analysis → QA → aggregation) with optional approval checkpoint and step logs.
- Tools with schemas/permissions: CSV analyzer, sandboxed Python subprocess,
  approval-gated HTTP (SSRF guard), workspace-scoped file read/write (traversal
  blocked), TF-IDF document search with source attribution, web-search/n8n/MCP
  adapters that report unavailable until configured.
- Knowledge collections (TXT/MD/CSV), execution history, audit log, rate limiting,
  secret redaction in logs.
- Export any agent as a standalone ZIP (agent.py, config.json, README,
  requirements.txt, .env.example, Dockerfile, docker-compose.yml, tests).
- Docker: `docker compose up` (add `--profile ollama` for local Ollama).

## Tests

```bash
python3 -m unittest discover -s tests -v
```

Covers the 8 acceptance scenarios: coding agent creation+chat, research agent
unavailable-tool reporting, CSV data analysis, multi-agent team + approval,
Ollama adapter (stub server), export ZIP that actually runs, restart
persistence, and security/RAG checks.

## Security notes

- API keys only from environment variables; never in DB, frontend, logs or exports.
- Side-effect tools (HTTP, file write, n8n, MCP) require explicit approval.
- Generated/tool Python runs in a subprocess with timeout and output cap.
  That is isolation, **not** a hardened sandbox — don't run untrusted code
  without OS-level isolation.
- Server binds 127.0.0.1 by default. Do not expose it to the internet as-is
  (no auth in this single-user local MVP).

## Docs

- [Architecture](docs/ARCHITECTURE.md) · [Installation](docs/INSTALLATION.md) ·
  [Troubleshooting](docs/TROUBLESHOOTING.md) · [Development log](docs/DEVELOPMENT_LOG.md)

## License

MIT. Built by Md. Roni Mahabub.
