# Installation

## Windows (Roni's PC)
1. Put the folder at `E:\AI-Development\universal-agent-factory` (avoid C:).
2. Double-click `START.bat` (needs Python 3 only).
3. Open http://127.0.0.1:8090

## Linux/macOS
```bash
python3 app/server.py
```

## Docker
```bash
docker compose up            # app only
docker compose --profile ollama up   # + local Ollama
```

## Models
- Ollama: install Ollama, `ollama pull qwen2.5:0.5b`, choose provider "ollama".
- llama.cpp/LM Studio: set `OPENAI_BASE_URL=http://127.0.0.1:<port>/v1`.
- Cloud: set `OPENAI_API_KEY` / `GEMINI_API_KEY` / `ANTHROPIC_API_KEY` in the
  environment before starting. Keys are never stored by the app.
