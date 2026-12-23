# Development Log

## 2026-12-23 — v1.0.0
- Phase 1: VM inspected (Python 3.12.3, Node 24, 138G free). Target hardware
  i5-6200U/8GB => lightweight stdlib architecture chosen, documented honestly.
- Backend: SQLite+migrations, generation engine, provider adapters
  (Ollama/OpenAI-compatible/Gemini/Anthropic/fallback), tool registry with
  permissions/SSRF guard/subprocess sandbox, TF-IDF knowledge, multi-agent
  supervisor runtime with approval checkpoint, ZIP export, audit/rate-limit.
- Frontend: original Claude-inspired vanilla UI, 13 functional sidebar views,
  dark/light, responsive.
- Tests: 9 unittest cases covering the 8 acceptance scenarios (Ollama via stub).
- Real model check: OpenAI-compatible adapter verified against local
  llama.cpp + Qwen2.5-0.5B Q4_K_M (reply + usage returned).
- Known limits: no auth (local single-user), TF-IDF not embeddings, PDF/DOCX
  unsupported, web-search/n8n/MCP adapters report unavailable until configured,
  subprocess isolation is not a hardened sandbox.
