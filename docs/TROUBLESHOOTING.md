# Troubleshooting

- **Replies say "[local fallback]"** — no model configured/reachable. Start Ollama
  or a local OpenAI-compatible server, or set an API key env var, then set the
  agent's provider in Model & Tools. Use Model Settings → Test connection.
- **Web search unavailable** — set `WEB_SEARCH_API_KEY`; v1 reports this honestly
  instead of inventing results.
- **Port in use** — start with `UAF_PORT=8091 python3 app/server.py`.
- **PDF upload rejected** — v1 supports TXT/MD/CSV only; paste PDF text instead.
- **Tool needs approval** — side-effect tools require the approval checkbox.
- **Reset data** — stop server, delete `data/factory.db`, restart.
