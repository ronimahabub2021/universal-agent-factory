"""Agent Generation Engine: Analyzer -> Architect -> Builder -> Validator.
Rule/keyword based and deterministic in v1 (no LLM required to design an agent).
An LLM provider, when configured, is used at chat/run time, not required here."""
import json, re

CATEGORIES = ["AI Research Agents","AI Coding Agents","Software Engineering Agents",
 "Data Analyst Agents","Machine Learning Agents","Business Intelligence Agents",
 "Customer Support Agents","Sales Agents","Marketing Agents","SEO Agents",
 "Social Media Agents","Email Automation Agents","Browser Agents","Web Scraping Agents",
 "Voice Agents","Personal Assistant Agents","Education Agents","Finance Analysis Agents",
 "Trading Research Agents","HR & Recruitment Agents","Document Processing Agents",
 "RAG Knowledge Agents","Workflow Automation Agents","Multi-Agent Systems","Custom"]

TEMPLATES = [
 {"id":"research","name":"Research Agent","category":"AI Research Agents",
  "prompt":"Build an autonomous research agent that searches the web, analyzes information, verifies sources, and creates professional reports.",
  "description":"Web research, source checking and report writing."},
 {"id":"coding","name":"Python Coding Assistant","category":"AI Coding Agents",
  "prompt":"Build a Python Coding Assistant Agent.","description":"Writes, explains and debugs Python code."},
 {"id":"data","name":"Data Analyst","category":"Data Analyst Agents",
  "prompt":"Build a Data Analyst Agent that analyzes CSV files and returns insights.",
  "description":"CSV statistics and insights."},
 {"id":"support","name":"Customer Support Agent","category":"Customer Support Agents",
  "prompt":"Build a customer support agent that answers questions from a knowledge base politely.",
  "description":"Knowledge-base grounded support replies."},
 {"id":"rag","name":"RAG Knowledge Agent","category":"RAG Knowledge Agents",
  "prompt":"Build a RAG knowledge agent that answers from uploaded documents with sources.",
  "description":"Document Q&A with source attribution."},
 {"id":"team","name":"Multi-Agent Research Team","category":"Multi-Agent Systems",
  "prompt":"Build a multi-agent research team with supervisor, research, analysis and QA agents.",
  "description":"Supervisor delegates to research, analysis and QA agents."},
 {"id":"email","name":"Email Automation Agent","category":"Email Automation Agents",
  "prompt":"Build an email automation agent that drafts and organizes emails with human approval.",
  "description":"Drafts emails; sending needs approval."},
 {"id":"seo","name":"SEO Content Agent","category":"SEO Agents",
  "prompt":"Build an SEO agent that plans keywords and drafts optimized articles.",
  "description":"Keyword plans and article drafts."},
]

_RULES = [
 (r"research|report|sources|web search", "AI Research Agents", ["web_search","http_request","document_search"]),
 (r"python|coding|code|debug|programming|software", "AI Coding Agents", ["python_sandbox","file_read","file_write"]),
 (r"csv|data analyst|dataset|spreadsheet|statistics", "Data Analyst Agents", ["csv_analyzer","python_sandbox"]),
 (r"customer support|helpdesk|support ticket", "Customer Support Agents", ["document_search"]),
 (r"sales|lead|outreach", "Sales Agents", ["http_request","document_search"]),
 (r"marketing|seo|social media|content", "Marketing Agents", ["web_search","document_search"]),
 (r"email|inbox", "Email Automation Agents", ["document_search","n8n_webhook"]),
 (r"browser|scrap", "Browser Agents", ["http_request","web_search"]),
 (r"voice|speech", "Voice Agents", []),
 (r"finance|trading|stock", "Finance Analysis Agents", ["csv_analyzer","http_request"]),
 (r"hr|recruit|resume|cv screen", "HR & Recruitment Agents", ["document_search"]),
 (r"document|pdf|rag|knowledge", "RAG Knowledge Agents", ["document_search","file_read"]),
 (r"workflow|automation|n8n", "Workflow Automation Agents", ["n8n_webhook","http_request"]),
 (r"machine learning|ml model|train", "Machine Learning Agents", ["python_sandbox","csv_analyzer"]),
 (r"teach|education|tutor|student", "Education Agents", ["document_search"]),
]

def analyze(prompt):
    p = (prompt or "").strip()
    low = p.lower()
    category, tools = "Custom", []
    for pat, cat, tls in _RULES:
        if re.search(pat, low):
            category, tools = cat, list(tls); break
    multi = bool(re.search(r"multi[- ]agent|team|supervisor|orchestrat", low))
    if multi:
        category = "Multi-Agent Systems"
        for t in ["web_search","document_search"]:
            if t not in tools: tools.append(t)
    risks = []
    if re.search(r"email|send|publish|post|delete|purchase|pay", low):
        risks.append("External side effects: human approval required before sending/publishing/deleting.")
    if "web" in low or "search" in low:
        risks.append("Web access needs a configured search provider; unavailable integrations are reported, not faked.")
    if re.search(r"file|csv|document|upload", low):
        risks.append("File access is scoped to the agent workspace; path traversal is blocked.")
    name = _derive_name(p, category)
    return {
        "objective": p or "General assistant",
        "category": category,
        "inputs": ["natural-language task"] + (["uploaded CSV"] if "csv" in low else []) +
                  (["uploaded documents"] if re.search(r"document|pdf|knowledge", low) else []),
        "outputs": ["text response"] + (["structured report"] if "report" in low else []) +
                   (["analysis summary"] if "csv" in low or "data" in low else []),
        "tools": tools,
        "architecture": "multi" if multi else "single",
        "memory": True,
        "risks": risks or ["No high-risk actions detected; side-effect tools still require approval."],
        "suggested_name": name,
        "analyzer": "rule-based v1 (deterministic, offline)",
    }

def _derive_name(prompt, category):
    m = re.search(r"(?:build|create|make)(?: me| an| a)?\s+(.+?)(?: agent| assistant)?(?:\.|$| that | which )",
                  prompt, re.I)
    if m:
        words = re.sub(r"[^A-Za-z0-9 ]", "", m.group(1)).strip().split()
        words = [w for w in words if w.lower() not in ("an","a","the","autonomous","ai")]
        if words:
            return " ".join(w.capitalize() for w in words[:5]) + " Agent"
    return category.replace(" Agents","").replace(" Systems"," Team") + " Agent"

def architect(spec, provider=None, model=None):
    return {
        "architecture": spec["architecture"],
        "provider": provider or "local-fallback",
        "model": model or "",
        "tools": spec["tools"],
        "memory": spec["memory"],
        "execution_plan": (["Supervisor assigns task","Research agent gathers evidence",
                            "Analysis agent synthesizes","QA agent checks","Supervisor aggregates"]
                           if spec["architecture"] == "multi"
                           else ["Receive task","Plan","Use permitted tools","Respond with sources where applicable"]),
        "permissions": {t: ("approval" if t in ("file_write","http_request","n8n_webhook") else "allowed")
                        for t in spec["tools"]},
    }

def build_code(name, instructions, spec):
    return f'''#!/usr/bin/env python3
"""Generated agent: {name}
Generated by Universal Agent Factory. Configure a provider via environment
variables (OPENAI_API_KEY / GEMINI_API_KEY / ANTHROPIC_API_KEY) or run a local
Ollama / OpenAI-compatible server. Without a provider it replies in clearly
labelled local fallback mode."""
import argparse, json, os, urllib.request

INSTRUCTIONS = {instructions!r}
SPEC = {json.dumps(spec, indent=2)!r}

def fallback_reply(message):
    return ("[local fallback - no model configured] I am {name}. "
            "You asked: " + message + "\\nConfigure OPENAI_API_KEY, GEMINI_API_KEY, "
            "ANTHROPIC_API_KEY, OLLAMA_HOST or OPENAI_BASE_URL for real model replies.")

def chat(message):
    base = os.environ.get("OPENAI_BASE_URL")
    key = os.environ.get("OPENAI_API_KEY", "")
    if base or key:
        url = (base or "https://api.openai.com/v1").rstrip("/") + "/chat/completions"
        body = json.dumps({{"model": os.environ.get("AGENT_MODEL", "gpt-4o-mini"),
            "messages": [{{"role": "system", "content": INSTRUCTIONS}},
                         {{"role": "user", "content": message}}]}}).encode()
        req = urllib.request.Request(url, data=body, headers={{
            "Content-Type": "application/json", "Authorization": "Bearer " + key}})
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.loads(r.read())["choices"][0]["message"]["content"]
    return fallback_reply(message)

if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="{name}")
    ap.add_argument("message", nargs="*", help="message for the agent")
    args = ap.parse_args()
    print(chat(" ".join(args.message) or "Hello"))
'''

def validate(agent):
    problems = []
    try:
        compile(agent.get("code",""), "agent.py", "exec")
    except SyntaxError as e:
        problems.append(f"Generated code syntax error: {e}")
    if not agent.get("instructions"): problems.append("Missing instructions")
    if agent.get("architecture") not in ("single","multi"): problems.append("Invalid architecture")
    known = {"csv_analyzer","python_sandbox","http_request","file_read","file_write",
             "document_search","web_search","n8n_webhook","mcp_tool"}
    for t in agent.get("tools", []):
        if t not in known: problems.append(f"Unknown tool: {t}")
    return {"ok": not problems, "problems": problems}

def generate(prompt, name=None, category=None, provider=None, model=None, architecture=None):
    spec = analyze(prompt)
    if category: spec["category"] = category
    if architecture in ("single","multi"): spec["architecture"] = architecture
    plan = architect(spec, provider, model)
    spec["plan"] = plan
    agent_name = name or spec["suggested_name"]
    instructions = (
        f"You are {agent_name}, a {spec['category']} agent. Objective: {spec['objective']} "
        "Be accurate, cite sources when you use retrieved documents, say clearly when a tool or "
        "integration is unavailable, and never claim to have sent, published or deleted anything "
        "without explicit human approval.")
    code = build_code(agent_name, instructions, spec)
    agent = {"name": agent_name, "description": spec["objective"][:200], "category": spec["category"],
             "prompt": prompt, "instructions": instructions, "architecture": spec["architecture"],
             "provider": plan["provider"], "model": plan["model"], "tools": spec["tools"],
             "memory_enabled": True, "spec": spec, "code": code}
    agent["spec"]["validation"] = validate(agent)
    return agent
