# Changelog

## v1.1.0 — 2026-12-23

- Render-ready: server honours `PORT` (overrides `UAF_PORT`) and `HOST`
  (overrides `UAF_HOST`); local default stays `127.0.0.1:8090`.
- Public demo mode (`UAF_PUBLIC_DEMO=1`) for internet exposure: the
  `python_sandbox`, `http_request`, `file_write`, `n8n_webhook` and
  `mcp_tool` tools are blocked at the API with HTTP 403, while agent
  creation, chat, CSV analysis, TF-IDF search, export and multi-agent
  runs keep working. The UI shows a "Public demo — data resets,
  dangerous tools disabled" banner.
- Optional access password (`UAF_ACCESS_PASSWORD`): when set, the API
  requires login (HttpOnly cookie) or an `X-UAF-Password` header.
  `/api/health` stays open for platform health checks.
- `render.yaml` Blueprint for a free Render web service, plus live-demo
  deployment docs and honest free-tier limits in the README.

## v1.0.0 — 2026-12-23

- First release: lightweight Python-stdlib agent builder platform —
  describe → generate → playground, templates, multi-agent teams, tool
  registry, TF-IDF knowledge search, SQLite persistence, export ZIP,
  Docker support, provider adapters (Ollama / OpenAI-compatible /
  Gemini / Anthropic), 9 acceptance tests.
