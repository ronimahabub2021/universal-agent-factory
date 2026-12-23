"""Model provider adapters. Keys come ONLY from environment variables and are
never stored in the DB, sent to the frontend, or logged."""
import json, os, urllib.error, urllib.request

def _post(url, body, headers=None, timeout=60):
    req = urllib.request.Request(url, data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json", **(headers or {})})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode())

def _get(url, headers=None, timeout=10):
    req = urllib.request.Request(url, headers=headers or {})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode())

PROVIDERS = [
 {"id":"local-fallback","name":"Local fallback (no model)","env":None,"local":True},
 {"id":"ollama","name":"Ollama (local)","env":"OLLAMA_HOST","local":True},
 {"id":"openai-compatible","name":"OpenAI-compatible API","env":"OPENAI_API_KEY","local":False},
 {"id":"gemini","name":"Google Gemini","env":"GEMINI_API_KEY","local":False},
 {"id":"anthropic","name":"Anthropic-compatible","env":"ANTHROPIC_API_KEY","local":False},
]

def provider_status():
    out = []
    for p in PROVIDERS:
        pid = p["id"]
        if pid == "local-fallback":
            configured, detail = True, "Rule-based replies, clearly labelled. Configure a model for real AI replies."
        elif pid == "ollama":
            configured = True
            detail = f"Host {os.environ.get('OLLAMA_HOST','http://127.0.0.1:11434')} (test connection to verify)"
        elif pid == "openai-compatible" and os.environ.get("OPENAI_BASE_URL"):
            configured = True
            detail = f"Custom base URL configured via OPENAI_BASE_URL (key {'set' if os.environ.get('OPENAI_API_KEY') else 'not set - ok for local servers'})"
        else:
            configured = bool(os.environ.get(p["env"] or ""))
            detail = f"{p['env']} is {'set' if configured else 'not set'} in the server environment"
        out.append({**p, "configured": configured, "available": configured, "detail": detail})
    return out

def test_provider(pid):
    try:
        if pid == "local-fallback":
            return {"ok": True, "detail": "Local fallback responder is always available (not a real LLM)."}
        if pid == "ollama":
            host = os.environ.get("OLLAMA_HOST", "http://127.0.0.1:11434").rstrip("/")
            data = _get(host + "/api/tags", timeout=5)
            models = [m.get("name") for m in data.get("models", [])]
            return {"ok": True, "detail": f"Ollama reachable. Models: {models or 'none pulled yet'}"}
        if pid == "openai-compatible":
            base = os.environ.get("OPENAI_BASE_URL", "https://api.openai.com/v1").rstrip("/")
            key = os.environ.get("OPENAI_API_KEY", "")
            data = _get(base + "/models", {"Authorization": f"Bearer {key}"} if key else {}, timeout=10)
            ids = [m.get("id") for m in data.get("data", [])][:10]
            return {"ok": True, "detail": f"Endpoint reachable. Models: {ids}"}
        if pid == "gemini":
            if not os.environ.get("GEMINI_API_KEY"): return {"ok": False, "detail": "GEMINI_API_KEY not set"}
            return {"ok": True, "detail": "GEMINI_API_KEY is set (not called to avoid quota use on test)"}
        if pid == "anthropic":
            if not os.environ.get("ANTHROPIC_API_KEY"): return {"ok": False, "detail": "ANTHROPIC_API_KEY not set"}
            return {"ok": True, "detail": "ANTHROPIC_API_KEY is set (not called to avoid quota use on test)"}
        return {"ok": False, "detail": f"Unknown provider {pid}"}
    except Exception as e:
        return {"ok": False, "detail": f"{type(e).__name__}: {e}"}

def fallback_reply(agent, message):
    tools = ", ".join(agent.get("tools") or []) or "no tools"
    return (f"[local fallback — no model configured] I am {agent['name']} "
            f"({agent['category']}). Tools configured: {tools}. "
            f"On your request \"{message[:300]}\": I can plan the steps and use my local tools "
            "(CSV analysis, document search, sandboxed Python), but real language-model reasoning "
            "needs Ollama running locally or an API key in the server environment "
            "(OPENAI_API_KEY / GEMINI_API_KEY / ANTHROPIC_API_KEY).")

def chat(agent, message, history=None):
    """Returns dict(reply, mode, provider, model, usage). Falls back honestly."""
    provider = agent.get("provider") or "local-fallback"
    model = agent.get("model") or ""
    msgs = [{"role": "system", "content": agent.get("instructions","")}]
    for m in (history or [])[-10:]:
        msgs.append({"role": m["role"], "content": m["content"]})
    msgs.append({"role": "user", "content": message})
    try:
        if provider == "ollama":
            host = os.environ.get("OLLAMA_HOST", "http://127.0.0.1:11434").rstrip("/")
            mdl = model or os.environ.get("OLLAMA_MODEL", "qwen2.5:0.5b")
            data = _post(host + "/api/chat", {"model": mdl, "messages": msgs, "stream": False})
            return {"reply": data["message"]["content"], "mode": "ollama", "provider": provider,
                    "model": mdl, "usage": {"prompt_tokens": data.get("prompt_eval_count",0),
                                            "completion_tokens": data.get("eval_count",0)}}
        if provider == "openai-compatible":
            base = os.environ.get("OPENAI_BASE_URL", "https://api.openai.com/v1").rstrip("/")
            key = os.environ.get("OPENAI_API_KEY", "")
            mdl = model or os.environ.get("OPENAI_MODEL", "gpt-4o-mini")
            data = _post(base + "/chat/completions", {"model": mdl, "messages": msgs},
                         {"Authorization": f"Bearer {key}"} if key else {})
            return {"reply": data["choices"][0]["message"]["content"], "mode": "openai-compatible",
                    "provider": provider, "model": mdl, "usage": data.get("usage") or {}}
        if provider == "gemini":
            key = os.environ.get("GEMINI_API_KEY", "")
            if not key: raise RuntimeError("GEMINI_API_KEY not set")
            mdl = model or "gemini-2.0-flash"
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{mdl}:generateContent?key={key}"
            data = _post(url, {"systemInstruction": {"parts": [{"text": agent.get("instructions","")}]},
                               "contents": [{"role": "user", "parts": [{"text": message}]}]})
            text = data["candidates"][0]["content"]["parts"][0]["text"]
            return {"reply": text, "mode": "gemini", "provider": provider, "model": mdl,
                    "usage": {"prompt_tokens": (data.get("usageMetadata") or {}).get("promptTokenCount",0),
                              "completion_tokens": (data.get("usageMetadata") or {}).get("candidatesTokenCount",0)}}
        if provider == "anthropic":
            key = os.environ.get("ANTHROPIC_API_KEY", "")
            if not key: raise RuntimeError("ANTHROPIC_API_KEY not set")
            base = os.environ.get("ANTHROPIC_BASE_URL", "https://api.anthropic.com").rstrip("/")
            mdl = model or "claude-3-5-haiku-latest"
            data = _post(base + "/v1/messages",
                         {"model": mdl, "max_tokens": 1024, "system": agent.get("instructions",""),
                          "messages": [{"role": "user", "content": message}]},
                         {"x-api-key": key, "anthropic-version": "2023-06-01"})
            text = "".join(b.get("text","") for b in data.get("content", []))
            return {"reply": text, "mode": "anthropic", "provider": provider, "model": mdl,
                    "usage": {"prompt_tokens": (data.get("usage") or {}).get("input_tokens",0),
                              "completion_tokens": (data.get("usage") or {}).get("output_tokens",0)}}
    except Exception as e:
        return {"reply": fallback_reply(agent, message) +
                f"\n\n[provider '{provider}' failed: {type(e).__name__}: {e}]",
                "mode": "local-fallback", "provider": provider, "model": model, "usage": {}}
    return {"reply": fallback_reply(agent, message), "mode": "local-fallback",
            "provider": "local-fallback", "model": "", "usage": {}}
