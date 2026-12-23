"use strict";
/* Universal Agent Factory frontend — vanilla JS, same-origin API. No external assets.
   All user/backend content is inserted via textContent (el helper) or escapeHtml. */

const $ = (sel, root) => (root || document).querySelector(sel);
const $$ = (sel, root) => Array.from((root || document).querySelectorAll(sel));

function escapeHtml(value) {
  return String(value == null ? "" : value)
    .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;").replace(/'/g, "&#39;");
}
/* el("div", "card", "text") — text always via textContent, never parsed as HTML. */
function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text != null) node.textContent = String(text);
  return node;
}
function btn(label, className, onClick) {
  const b = el("button", className || "btn btn-ghost btn-sm", label);
  b.type = "button";
  if (onClick) b.addEventListener("click", onClick);
  return b;
}
function pill(text, kind) { return el("span", "pill" + (kind ? " pill-" + kind : ""), text); }
function fmtDate(v) {
  if (!v) return "—";
  const d = new Date(v);
  return isNaN(d.getTime()) ? String(v) : d.toLocaleString();
}
function pretty(value) {
  if (value == null) return "";
  if (typeof value === "string") return value;
  try { return JSON.stringify(value, null, 2); } catch (e) { return String(value); }
}

async function api(path, options) {
  const opts = Object.assign({ headers: { "Content-Type": "application/json" } }, options || {});
  if (opts.body && typeof opts.body !== "string") opts.body = JSON.stringify(opts.body);
  let res;
  try { res = await fetch(path, opts); }
  catch (e) { throw new Error("Cannot reach the backend. Is the server running?"); }
  const text = await res.text();
  let data = {};
  if (text) { try { data = JSON.parse(text); } catch (e) { data = { error: text }; } }
  if (res.status === 401 && data.auth_required && !opts._authRetried) {
    const pw = window.prompt("This deployment needs an access password:");
    if (pw) {
      const login = await fetch("/api/auth/login", { method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ password: pw }) });
      if (login.ok) return api(path, Object.assign({}, options, { _authRetried: true }));
    }
    throw new Error("Access password required.");
  }
  if (!res.ok) throw new Error(data.error || data.detail || ("Request failed (" + res.status + ")"));
  if (data && data.error && res.status >= 400) throw new Error(data.error);
  return data;
}

let toastTimer = null;
function toast(message) {
  const t = $("#toast");
  t.textContent = message;
  t.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { t.hidden = true; }, 3400);
}
function setStatus(node, message, kind) {
  if (!node) return;
  node.textContent = message || "";
  node.className = "status-line" + (kind ? " " + kind : "");
}
function emptyBox(title, body) {
  const box = el("div", "empty");
  box.append(el("strong", null, title), el("span", null, body));
  return box;
}

/* ---------------- State ---------------- */
const state = {
  view: "new",
  agents: [],
  templates: [],
  categories: [],
  providers: [],
  tools: [],
  collections: [],
  currentAgent: null,
  mode: localStorage.getItem("uaf-mode") || "local",
  loaded: {}
};

const NAV = [
  ["new", "✦", "New Agent", "Describe it. Generate it. Test it. Export it."],
  ["agents", "▦", "My Agents", "Everything you have built, in one place."],
  ["templates", "❏", "Templates", "Start from a proven prompt."],
  ["teams", "⚑", "Teams", "Several agents, one shared task."],
  ["playground", "▶", "Playground", "Chat with an agent before you ship it."],
  null,
  ["knowledge", "▤", "Knowledge Base", "Your documents, TF-IDF search, cited sources."],
  ["tools", "⚒", "Tools", "What your agents are allowed to call."],
  ["workflows", "⇶", "Workflows", "Reusable ordered step lists."],
  ["models", "◈", "Model Settings", "Providers, status and environment variables."],
  ["deployment", "⇪", "Deployment", "Export a zip, or run it with Docker."],
  null,
  ["history", "↺", "History", "Recorded runs and their steps."],
  ["docs", "§", "Docs", "How it works — and its honest limits."],
  ["settings", "⚙", "Settings", "Theme, mode and default provider."]
];
const VIEW_META = {};
NAV.forEach((item) => { if (item) VIEW_META[item[0]] = { title: item[2], sub: item[3] }; });
VIEW_META["agent-detail"] = { title: "Agent Workspace", sub: "Instructions, tools, memory, versions and chat." };

function buildNav() {
  const nav = $("#mainNav");
  nav.textContent = "";
  NAV.forEach((item) => {
    if (!item) { nav.append(el("div", "nav-sep")); return; }
    const b = el("button", "nav-item");
    b.type = "button";
    b.dataset.view = item[0];
    b.append(el("span", "nav-icon", item[1]), el("span", null, item[2]));
    b.addEventListener("click", () => showView(item[0]));
    nav.append(b);
  });
}

function showView(view) {
  state.view = view;
  $$("[data-view-panel]").forEach((p) => { p.hidden = p.dataset.viewPanel !== view; });
  $$(".nav-item").forEach((n) => n.classList.toggle("active", n.dataset.view === view));
  const meta = VIEW_META[view] || { title: view, sub: "" };
  $("#viewTitle").textContent = meta.title;
  $("#viewSubtitle").textContent = meta.sub;
  document.body.classList.remove("sidebar-open");
  $("#scrim").hidden = true;
  $("#main").scrollTop = 0;
  window.scrollTo(0, 0);
  const loaders = {
    new: loadDashboard, agents: loadAgents, templates: loadTemplates, teams: loadTeams,
    playground: loadPlayground, knowledge: loadKnowledge, tools: loadTools,
    workflows: loadWorkflows, models: loadProviders, deployment: loadDeployment,
    history: loadHistory, settings: loadSettings
  };
  if (loaders[view]) loaders[view]().catch((e) => toast(e.message));
}

/* ---------------- Theme & mode ---------------- */
function applyTheme(theme) {
  const t = theme === "dark" ? "dark" : "light";
  document.documentElement.dataset.theme = t;
  localStorage.setItem("uaf-theme", t);
  $("#themeLabel").textContent = t === "dark" ? "Light" : "Dark";
  const sel = $("#settingsTheme");
  if (sel) sel.value = t;
}
function toggleTheme() {
  applyTheme(document.documentElement.dataset.theme === "dark" ? "light" : "dark");
}
function applyMode(mode) {
  state.mode = mode === "cloud" ? "cloud" : "local";
  localStorage.setItem("uaf-mode", state.mode);
  $("#modeSelect").value = state.mode;
  $("#modePill").textContent = state.mode;
  const sel = $("#settingsMode");
  if (sel) sel.value = state.mode;
}

/* ---------------- Shared loaders ---------------- */
async function fetchAgents() {
  const data = await api("/api/agents");
  state.agents = data.agents || [];
  return state.agents;
}
async function fetchTemplates() {
  const data = await api("/api/templates");
  state.templates = data.templates || [];
  return state.templates;
}
async function fetchStatus() {
  const data = await api("/api/status");
  state.providers = data.providers || [];
  return data;
}
function providerOptions(select, keepValue) {
  const current = keepValue ? select.value : "";
  select.textContent = "";
  const def = el("option", null, select.id === "settingsProvider" ? "Backend default" : "Provider (default)");
  def.value = "";
  select.append(def);
  state.providers.forEach((p) => {
    const o = el("option", null, p.name || p.id);
    o.value = p.id;
    select.append(o);
  });
  if (current) select.value = current;
}
function agentNameById(id) {
  const a = state.agents.find((x) => String(x.id) === String(id));
  return a ? a.name : ("Agent " + id);
}
function exportLink(agent) {
  const a = el("a", "btn btn-ghost btn-sm", "Export zip");
  a.href = "/api/agents/" + encodeURIComponent(agent.id) + "/export";
  a.setAttribute("download", "");
  return a;
}
async function duplicateAgent(agent) {
  const data = await api("/api/agents/" + encodeURIComponent(agent.id) + "/duplicate", { method: "POST", body: {} });
  toast("Duplicated as “" + ((data.agent && data.agent.name) || "copy") + "”.");
  await fetchAgents();
  if (state.view === "agents") renderAgents();
  if (state.view === "new") renderRecent();
  if (state.view === "deployment") renderDeployment();
}
async function deleteAgent(agent) {
  if (!window.confirm("Delete “" + agent.name + "”? This cannot be undone.")) return;
  await api("/api/agents/" + encodeURIComponent(agent.id), { method: "DELETE" });
  toast("Deleted “" + agent.name + "”.");
  await fetchAgents();
  if (state.view === "agents") renderAgents();
  else showView("agents");
}

/* ---------------- Dashboard / New Agent ---------------- */
const EXAMPLES = [
  "A support agent that answers product questions from our help docs, politely and in Bangla or English",
  "A sales research agent that profiles a company and drafts a personalised outreach email",
  "A data analyst agent that reads a CSV and explains the trends in plain language",
  "A study coach that turns my notes into a quiz and tracks weak topics",
  "A meeting agent that turns transcripts into decisions, owners and deadlines"
];
function renderExamples() {
  const wrap = $("#exampleChips");
  wrap.textContent = "";
  EXAMPLES.forEach((text) => {
    const chip = btn(text.length > 72 ? text.slice(0, 72) + "…" : text, "chip", () => {
      $("#promptInput").value = text;
      $("#promptInput").focus();
    });
    chip.title = text;
    wrap.append(chip);
  });
}
function templateRow(t) {
  const row = el("button", "row-item");
  row.type = "button";
  const grow = el("span", "grow");
  grow.append(el("span", "title", t.name), el("br"), el("span", "sub", t.description || t.prompt || ""));
  row.append(grow, pill(t.category || "template", "accent"));
  row.addEventListener("click", () => createFromTemplate(t, row));
  return row;
}
async function createFromTemplate(t, control) {
  if (control) control.disabled = true;
  try {
    const data = await api("/api/agents", {
      method: "POST",
      body: { prompt: t.prompt || t.description || t.name, name: t.name, category: t.category || undefined }
    });
    toast("Created “" + ((data.agent && data.agent.name) || t.name) + "” from template.");
    await fetchAgents();
    if (data.agent) openAgent(data.agent.id); else showView("agents");
  } catch (e) { toast(e.message); }
  finally { if (control) control.disabled = false; }
}
function renderRecent() {
  const wrap = $("#dashRecent");
  wrap.textContent = "";
  if (!state.agents.length) {
    wrap.append(emptyBox("No agents yet", "Describe your first agent above, or start from a template."));
    return;
  }
  state.agents.slice(0, 5).forEach((a) => {
    const row = el("button", "row-item");
    row.type = "button";
    const grow = el("span", "grow");
    grow.append(el("span", "title", a.name), el("br"),
      el("span", "sub", (a.category || "agent") + " · " + (a.provider || "local") + (a.model ? " / " + a.model : "") + " · v" + (a.version || 1)));
    row.append(grow, el("span", "muted", "→"));
    row.addEventListener("click", () => openAgent(a.id));
    wrap.append(row);
  });
}
function providerRow(p) {
  const row = el("div", "row-item");
  const grow = el("span", "grow");
  grow.append(el("span", "title", p.name || p.id), el("br"),
    el("span", "sub", p.detail || (p.env ? "env: " + p.env : "")));
  const status = p.available ? pill("available", "ok") : (p.configured ? pill("configured", "warn") : pill("not configured", "bad"));
  row.append(grow, status);
  return row;
}
async function loadDashboard() {
  renderExamples();
  const [status] = await Promise.all([
    fetchStatus().catch(() => ({ providers: [], tools_available: 0, agents_count: 0 })),
    fetchAgents().catch(() => []),
    fetchTemplates().catch(() => [])
  ]);
  providerOptions($("#providerSelect"), true);
  try {
    const cats = await api("/api/categories");
    state.categories = cats.categories || [];
    const sel = $("#categorySelect");
    const current = sel.value;
    sel.textContent = "";
    const auto = el("option", null, "Category (auto)"); auto.value = ""; sel.append(auto);
    state.categories.forEach((c) => {
      const name = typeof c === "string" ? c : (c.name || c.id);
      const o = el("option", null, name); o.value = name; sel.append(o);
    });
    sel.value = current;
  } catch (e) { /* categories are optional decoration on this form */ }

  const dashT = $("#dashTemplates");
  dashT.textContent = "";
  if (state.templates.length) state.templates.slice(0, 5).forEach((t) => dashT.append(templateRow(t)));
  else dashT.append(emptyBox("No templates returned", "The backend returned no templates — describe an agent above instead."));

  const dashP = $("#dashProviders");
  dashP.textContent = "";
  if (state.providers.length) state.providers.forEach((p) => dashP.append(providerRow(p)));
  else dashP.append(el("p", "muted", "No provider status returned. Local/demo mode may still work."));
  $("#dashCounts").textContent =
    (status.agents_count != null ? status.agents_count : state.agents.length) + " agent(s) · " +
    (status.tools_available != null ? status.tools_available : "—") + " tool(s) available · mode: " + state.mode;
  renderRecent();
}
async function submitCreate(event) {
  event.preventDefault();
  const prompt = $("#promptInput").value.trim();
  const status = $("#createStatus");
  if (!prompt) { setStatus(status, "Describe the agent first.", "error"); return; }
  const body = { prompt: prompt };
  const name = $("#agentNameInput").value.trim();
  const category = $("#categorySelect").value;
  const provider = $("#providerSelect").value;
  const model = $("#modelInput").value.trim();
  const architecture = $("#architectureSelect").value;
  if (name) body.name = name;
  if (category) body.category = category;
  if (provider) body.provider = provider;
  if (model) body.model = model;
  if (architecture) body.architecture = architecture;
  const createBtn = $("#createBtn");
  createBtn.disabled = true;
  setStatus(status, "Building your agent…");
  try {
    const data = await api("/api/agents", { method: "POST", body: body });
    setStatus(status, "Agent created.", "ok");
    $("#promptInput").value = "";
    $("#agentNameInput").value = "";
    await fetchAgents();
    if (data.agent && data.agent.id != null) openAgent(data.agent.id);
    else showView("agents");
  } catch (e) { setStatus(status, e.message, "error"); }
  finally { createBtn.disabled = false; }
}

/* ---------------- My Agents ---------------- */
function agentCard(a) {
  const card = el("article", "card agent-card");
  card.append(el("h3", null, a.name || "Untitled agent"));
  card.append(el("p", null, a.description || a.prompt || "No description."));
  const meta = el("div", "meta-row");
  meta.append(pill(a.category || "general", "accent"), pill(a.provider || "local"),
    pill("v" + (a.version || 1)), pill(a.memory_enabled ? "memory on" : "memory off"));
  if (a.model) meta.append(pill(a.model));
  card.append(meta);
  card.append(el("p", "muted small", "Updated " + fmtDate(a.updated_at || a.created_at) +
    " · " + ((a.tools || []).length) + " tool(s)"));
  const actions = el("div", "card-actions");
  actions.append(
    btn("Open", "btn btn-primary btn-sm", () => openAgent(a.id)),
    btn("Playground", "btn btn-ghost btn-sm", () => { showView("playground"); setTimeout(() => { $("#playgroundAgent").value = String(a.id); }, 60); }),
    btn("Duplicate", "btn btn-ghost btn-sm", (e) => duplicateAgent(a).catch((err) => toast(err.message))),
    exportLink(a),
    btn("Delete", "btn btn-danger btn-sm", () => deleteAgent(a).catch((err) => toast(err.message)))
  );
  card.append(actions);
  return card;
}
function renderAgents() {
  const grid = $("#agentsGrid");
  const q = ($("#agentSearch").value || "").toLowerCase();
  grid.textContent = "";
  const list = state.agents.filter((a) =>
    !q || [a.name, a.description, a.category, a.provider].join(" ").toLowerCase().includes(q));
  if (!list.length) {
    grid.append(emptyBox(state.agents.length ? "Nothing matches that search" : "No agents yet",
      state.agents.length ? "Try a different search term." : "Build your first agent from the New Agent page."));
    return;
  }
  list.forEach((a) => grid.append(agentCard(a)));
}
async function loadAgents() { await fetchAgents(); renderAgents(); }

/* ---------------- Agent detail / workspace ---------------- */
async function openAgent(id) {
  showView("agent-detail");
  const wrap = $("#agentDetail");
  wrap.textContent = "";
  wrap.append(el("p", "muted", "Loading agent…"));
  try {
    const [data] = await Promise.all([
      api("/api/agents/" + encodeURIComponent(id)),
      state.tools.length ? Promise.resolve() : api("/api/tools").then((d) => { state.tools = d.tools || []; }).catch(() => {}),
      state.providers.length ? Promise.resolve() : fetchStatus().catch(() => {})
    ]);
    state.currentAgent = data.agent;
    renderAgentDetail(data.agent, data.versions || []);
  } catch (e) {
    wrap.textContent = "";
    wrap.append(emptyBox("Could not load this agent", e.message));
  }
}
function labelled(labelText, control) {
  const l = el("label", null, labelText);
  l.append(control);
  return l;
}
function textInput(value, placeholder) {
  const i = el("input"); i.type = "text"; i.value = value || ""; if (placeholder) i.placeholder = placeholder; return i;
}
function renderAgentDetail(a, versions) {
  const wrap = $("#agentDetail");
  wrap.textContent = "";

  const head = el("div", "detail-head");
  const headText = el("div");
  headText.append(el("h2", null, a.name || "Untitled agent"),
    el("p", "muted", a.description || a.prompt || ""));
  const headMeta = el("div", "meta-row");
  headMeta.append(pill(a.category || "general", "accent"), pill(a.architecture || "single"),
    pill((a.provider || "local") + (a.model ? " / " + a.model : "")), pill("version " + (a.version || 1)));
  headText.append(headMeta);
  const headActions = el("div", "card-actions");
  headActions.append(exportLink(a),
    btn("Duplicate", "btn btn-ghost btn-sm", () => duplicateAgent(a).catch((e) => toast(e.message))),
    btn("Delete", "btn btn-danger btn-sm", () => deleteAgent(a).catch((e) => toast(e.message))));
  head.append(headText, headActions);
  wrap.append(head);

  const tabs = el("div", "tabs");
  const panels = {};
  ["Overview", "Instructions", "Model & Tools", "Versions", "Playground", "Run"].forEach((name, i) => {
    const key = name.toLowerCase().replace(/[^a-z]+/g, "-");
    const tab = btn(name, "tab" + (i === 0 ? " active" : ""), () => {
      $$(".tab", tabs).forEach((t) => t.classList.toggle("active", t === tab));
      Object.keys(panels).forEach((k) => { panels[k].hidden = k !== key; });
    });
    tabs.append(tab);
    const panel = el("div", "stack");
    panel.hidden = i !== 0;
    panels[key] = panel;
  });
  wrap.append(tabs);
  Object.keys(panels).forEach((k) => wrap.append(panels[k]));

  /* Overview */
  const overview = el("div", "card stack");
  const dl = el("dl", "kv");
  [["Prompt", a.prompt], ["Category", a.category], ["Architecture", a.architecture],
   ["Provider", a.provider], ["Model", a.model], ["Tools", (a.tools || []).join(", ") || "none"],
   ["Memory", a.memory_enabled ? "enabled" : "disabled"],
   ["Created", fmtDate(a.created_at)], ["Updated", fmtDate(a.updated_at)]].forEach((pair) => {
    dl.append(el("dt", null, pair[0]), el("dd", null, pair[1] == null || pair[1] === "" ? "—" : pair[1]));
  });
  overview.append(el("h3", null, "Overview"), dl);
  if (a.spec && Object.keys(a.spec).length) {
    overview.append(el("h3", null, "Specification"), el("pre", "schema", pretty(a.spec)));
  }
  if (a.code) overview.append(el("h3", null, "Generated code"), el("pre", "result", a.code));
  panels.overview.append(overview);

  /* Shared editable fields (Instructions + Model & Tools save together) */
  const nameInput = textInput(a.name, "Agent name");
  const categoryInput = textInput(a.category, "Category");
  const instructionsInput = el("textarea"); instructionsInput.rows = 12; instructionsInput.value = a.instructions || "";
  const providerSelect = el("select");
  providerOptions(providerSelect, false);
  if (a.provider && !state.providers.some((p) => p.id === a.provider)) {
    const o = el("option", null, a.provider); o.value = a.provider; providerSelect.append(o);
  }
  providerSelect.value = a.provider || "";
  const modelInput = textInput(a.model, "Model name (optional)");
  const memoryToggle = el("input"); memoryToggle.type = "checkbox"; memoryToggle.checked = !!a.memory_enabled;
  const toolBoxes = [];
  const toolsWrap = el("div", "tool-checks");
  const knownTools = state.tools.length ? state.tools.map((t) => t.name) : (a.tools || []);
  if (!knownTools.length) toolsWrap.append(el("p", "muted", "No tools returned by the backend."));
  knownTools.forEach((name) => {
    const box = el("input"); box.type = "checkbox"; box.value = name;
    box.checked = (a.tools || []).includes(name);
    toolBoxes.push(box);
    const l = el("label", "check"); l.append(box, el("span", null, name));
    toolsWrap.append(l);
  });
  const saveStatus = el("p", "status-line");
  async function saveAgent() {
    const body = {
      name: nameInput.value.trim() || a.name,
      instructions: instructionsInput.value,
      provider: providerSelect.value || a.provider || "",
      model: modelInput.value.trim(),
      tools: toolBoxes.filter((b) => b.checked).map((b) => b.value),
      memory_enabled: memoryToggle.checked,
      category: categoryInput.value.trim() || a.category || ""
    };
    setStatus(saveStatus, "Saving…");
    try {
      const data = await api("/api/agents/" + encodeURIComponent(a.id), { method: "PUT", body: body });
      toast("Saved. This is now version " + ((data.agent && data.agent.version) || "?") + ".");
      await fetchAgents();
      openAgent(a.id);
    } catch (e) { setStatus(saveStatus, e.message, "error"); }
  }

  const instrCard = el("div", "card stack");
  instrCard.append(el("h3", null, "Instructions"),
    el("p", "muted small", "These instructions define how the agent behaves. Saving creates a new version."),
    labelled("Name", nameInput), labelled("Category", categoryInput),
    labelled("Instructions", instructionsInput),
    btn("Save changes", "btn btn-primary", saveAgent), saveStatus);
  panels.instructions.append(instrCard);

  const modelCard = el("div", "card stack");
  const memRow = el("div", "switch-row");
  const memText = el("span");
  memText.append(el("strong", null, "Memory"), el("br"),
    el("span", "muted small", "Let this agent remember context between runs, where the backend supports it."));
  memRow.append(memText, memoryToggle);
  modelCard.append(el("h3", null, "Model configuration"),
    labelled("Provider", providerSelect), labelled("Model", modelInput),
    el("h3", null, "Tools"), toolsWrap, memRow,
    btn("Save model, tools & memory", "btn btn-primary", saveAgent));
  panels["model-tools"].append(modelCard);

  /* Versions */
  const verCard = el("div", "card stack");
  verCard.append(el("h3", null, "Versions"));
  if (!versions.length) verCard.append(el("p", "muted", "No version history returned for this agent yet. Save a change to create one."));
  versions.forEach((v) => {
    const row = el("div", "row-item");
    const grow = el("span", "grow");
    const label = typeof v === "object"
      ? ("v" + (v.version != null ? v.version : "?") + (v.name ? " · " + v.name : ""))
      : String(v);
    const sub = typeof v === "object"
      ? [fmtDate(v.created_at || v.updated_at), v.provider, v.model].filter(Boolean).join(" · ")
      : "";
    grow.append(el("span", "title", label), el("br"), el("span", "sub", sub));
    row.append(grow);
    if (typeof v === "object" && v.instructions) {
      row.append(btn("View instructions", "btn btn-ghost btn-sm", () => {
        instructionsInput.value = v.instructions;
        toast("Loaded into the Instructions tab — save to make it current.");
      }));
    }
    verCard.append(row);
  });
  panels.versions.append(verCard);

  /* Playground chat (embedded) */
  panels.playground.append(buildChat(a));

  /* Run task */
  const runCard = el("form", "card stack");
  const taskInput = el("textarea"); taskInput.rows = 4; taskInput.required = true;
  taskInput.placeholder = "Give this agent a task to execute…";
  const approved = el("input"); approved.type = "checkbox";
  const approvedLabel = el("label", "check");
  approvedLabel.append(approved, el("span", null, "I approve side effects for this run"));
  const runStatus = el("p", "status-line");
  const runResult = el("div", "stack");
  const runBtn = el("button", "btn btn-primary", "Run agent"); runBtn.type = "submit";
  runCard.append(el("h3", null, "Run a task"), labelled("Task", taskInput), approvedLabel, runBtn, runStatus, runResult);
  runCard.addEventListener("submit", async (event) => {
    event.preventDefault();
    runBtn.disabled = true;
    setStatus(runStatus, "Running…");
    runResult.textContent = "";
    try {
      const data = await api("/api/agents/" + encodeURIComponent(a.id) + "/run",
        { method: "POST", body: { task: taskInput.value.trim(), approved: approved.checked } });
      renderExecution(runResult, data.execution || data);
      setStatus(runStatus, "Run finished.", "ok");
    } catch (e) { setStatus(runStatus, e.message, "error"); }
    finally { runBtn.disabled = false; }
  });
  panels.run.append(runCard);
}
function renderExecution(container, execution) {
  container.textContent = "";
  if (!execution) { container.append(el("p", "muted", "No execution returned.")); return; }
  const meta = el("div", "meta-row");
  meta.append(pill("status: " + (execution.status || "done"), execution.status === "error" ? "bad" : "ok"));
  if (execution.id != null) meta.append(pill("execution " + execution.id));
  container.append(meta);
  if (execution.result) container.append(el("pre", "result", pretty(execution.result)));
  (execution.steps || []).forEach((step, i) => {
    const s = el("div", "step");
    s.append(el("strong", null, (i + 1) + ". " + (step.agent || step.role || "Step") +
      (step.role && step.agent ? " · " + step.role : "")));
    s.append(el("p", null, pretty(step.output != null ? step.output : step)));
    container.append(s);
  });
}
function buildChat(agent) {
  const card = el("div", "card chat-card");
  const meta = el("div", "chat-meta");
  const modePill = pill("mode: —", "accent");
  const modelText = el("span", "muted small", "");
  meta.append(modePill, modelText);
  const messages = el("div", "messages");
  messages.append(el("div", "msg msg-agent", "Hi, I'm " + (agent.name || "your agent") + ". Ask me something to test how I respond."));
  const form = el("form", "chat-form");
  const input = el("input"); input.type = "text"; input.placeholder = "Message " + (agent.name || "agent") + "…";
  input.autocomplete = "off"; input.required = true;
  const send = el("button", "btn btn-primary", "Send"); send.type = "submit";
  form.append(input, send);
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const text = input.value.trim();
    if (!text) return;
    input.value = "";
    messages.append(el("div", "msg msg-user", text));
    const pending = el("div", "msg msg-agent", "Thinking…");
    messages.append(pending);
    messages.scrollTop = messages.scrollHeight;
    send.disabled = true;
    try {
      const data = await api("/api/agents/" + encodeURIComponent(agent.id) + "/chat",
        { method: "POST", body: { message: text } });
      pending.textContent = data.reply || "(empty reply)";
      const bits = [data.mode, data.provider, data.model].filter(Boolean).join(" · ");
      if (bits) pending.append(el("span", "msg-meta", bits +
        (data.usage ? " · usage: " + pretty(data.usage) : "")));
      modePill.textContent = "mode: " + (data.mode || "unknown");
      modelText.textContent = [data.provider, data.model].filter(Boolean).join(" / ");
    } catch (e) { pending.textContent = "Error: " + e.message; }
    finally { send.disabled = false; messages.scrollTop = messages.scrollHeight; input.focus(); }
  });
  card.append(meta, messages, form);
  return card;
}

/* ---------------- Templates ---------------- */
function renderTemplates() {
  const grid = $("#templatesGrid");
  const q = ($("#templateSearch").value || "").toLowerCase();
  grid.textContent = "";
  const list = state.templates.filter((t) =>
    !q || [t.name, t.category, t.description, t.prompt].join(" ").toLowerCase().includes(q));
  if (!list.length) {
    grid.append(emptyBox("No templates found", "The backend returned none matching that search."));
    return;
  }
  list.forEach((t) => {
    const card = el("article", "card agent-card");
    card.append(el("h3", null, t.name || "Template"));
    const meta = el("div", "meta-row"); meta.append(pill(t.category || "general", "accent"));
    card.append(meta, el("p", null, t.description || ""));
    if (t.prompt) card.append(el("p", "muted small", "“" + t.prompt + "”"));
    const actions = el("div", "card-actions");
    const useBtn = btn("Use this template", "btn btn-primary btn-sm", () => createFromTemplate(t, useBtn));
    actions.append(useBtn);
    card.append(actions);
    grid.append(card);
  });
}
async function loadTemplates() { await fetchTemplates(); renderTemplates(); }

/* ---------------- Teams ---------------- */
async function loadTeams() {
  await fetchAgents();
  const wrap = $("#teamAgents");
  wrap.textContent = "";
  if (!state.agents.length) {
    wrap.append(emptyBox("No agents to team up yet", "Build at least two agents first, then come back."));
    return;
  }
  state.agents.forEach((a) => {
    const box = el("input"); box.type = "checkbox"; box.value = String(a.id);
    box.className = "team-member";
    const l = el("label", "check row-item");
    const grow = el("span", "grow");
    grow.append(el("span", "title", a.name), el("br"),
      el("span", "sub", (a.category || "general") + " · " + (a.provider || "local")));
    l.append(box, grow);
    wrap.append(l);
  });
}
async function submitTeam(event) {
  event.preventDefault();
  const selected = $$(".team-member").filter((b) => b.checked).map((b) => b.value);
  const status = $("#teamStatus");
  const result = $("#teamResult");
  if (selected.length < 2) { setStatus(status, "Pick at least two agents for a team.", "error"); return; }
  const task = $("#teamTask").value.trim();
  if (!task) { setStatus(status, "Give the team a task.", "error"); return; }
  const runBtn = $("#teamRunBtn");
  runBtn.disabled = true;
  result.textContent = "";
  setStatus(status, "Team is working… lead: " + agentNameById(selected[0]));
  try {
    const data = await api("/api/agents/" + encodeURIComponent(selected[0]) + "/run", {
      method: "POST",
      body: { task: task, approved: $("#teamApproved").checked, team_agent_ids: selected }
    });
    renderExecution(result, data.execution || data);
    setStatus(status, "Team run finished.", "ok");
  } catch (e) { setStatus(status, e.message, "error"); }
  finally { runBtn.disabled = false; }
}

/* ---------------- Playground (standalone) ---------------- */
async function loadPlayground() {
  await fetchAgents();
  const sel = $("#playgroundAgent");
  const current = sel.value;
  sel.textContent = "";
  if (!state.agents.length) {
    const o = el("option", null, "No agents yet — build one first"); o.value = ""; sel.append(o);
  }
  state.agents.forEach((a) => {
    const o = el("option", null, a.name); o.value = String(a.id); sel.append(o);
  });
  if (current && state.agents.some((a) => String(a.id) === current)) sel.value = current;
  const agent = state.agents.find((a) => String(a.id) === sel.value);
  $("#playgroundMode").textContent = "mode: " + state.mode + " (preference)";
  $("#playgroundModel").textContent = agent
    ? [agent.provider, agent.model].filter(Boolean).join(" / ") : "";
}
async function submitPlayground(event) {
  event.preventDefault();
  const id = $("#playgroundAgent").value;
  const input = $("#playgroundInput");
  const text = input.value.trim();
  if (!id) { toast("Build an agent first, then test it here."); return; }
  if (!text) return;
  input.value = "";
  const messages = $("#playgroundMessages");
  messages.append(el("div", "msg msg-user", text));
  const pending = el("div", "msg msg-agent", "Thinking…");
  messages.append(pending);
  messages.scrollTop = messages.scrollHeight;
  try {
    const data = await api("/api/agents/" + encodeURIComponent(id) + "/chat",
      { method: "POST", body: { message: text } });
    pending.textContent = data.reply || "(empty reply)";
    const bits = [data.mode, data.provider, data.model].filter(Boolean).join(" · ");
    if (bits) pending.append(el("span", "msg-meta", bits +
      (data.usage ? " · usage: " + pretty(data.usage) : "")));
    $("#playgroundMode").textContent = "mode: " + (data.mode || "unknown");
    $("#playgroundModel").textContent = [data.provider, data.model].filter(Boolean).join(" / ");
  } catch (e) { pending.textContent = "Error: " + e.message; }
  finally { messages.scrollTop = messages.scrollHeight; input.focus(); }
}

/* ---------------- Knowledge Base ---------------- */
async function loadKnowledge() {
  const data = await api("/api/knowledge");
  state.collections = data.collections || [];
  renderCollections();
}
function renderCollections() {
  const list = $("#collectionsList");
  list.textContent = "";
  const uploadSel = $("#uploadCollection");
  const searchSel = $("#kbCollection");
  const uploadCurrent = uploadSel.value;
  uploadSel.textContent = "";
  searchSel.textContent = "";
  const all = el("option", null, "All collections"); all.value = ""; searchSel.append(all);
  if (!state.collections.length) {
    list.append(emptyBox("No collections yet", "Create one, then add .txt, .md or .csv documents."));
    const none = el("option", null, "Create a collection first"); none.value = ""; uploadSel.append(none);
    return;
  }
  state.collections.forEach((c) => {
    const row = el("div", "row-item");
    const grow = el("span", "grow");
    grow.append(el("span", "title", c.name), el("br"),
      el("span", "sub", (c.documents_count != null ? c.documents_count : 0) + " document(s)"));
    row.append(grow, pill("collection " + c.id));
    list.append(row);
    [uploadSel, searchSel].forEach((sel) => {
      const o = el("option", null, c.name); o.value = String(c.id); sel.append(o);
    });
  });
  if (uploadCurrent) uploadSel.value = uploadCurrent;
}
async function submitCollection(event) {
  event.preventDefault();
  const name = $("#collectionName").value.trim();
  if (!name) return;
  try {
    await api("/api/knowledge", { method: "POST", body: { name: name } });
    $("#collectionName").value = "";
    setStatus($("#collectionStatus"), "Collection created.", "ok");
    await loadKnowledge();
  } catch (e) { setStatus($("#collectionStatus"), e.message, "error"); }
}
function submitUpload(event) {
  event.preventDefault();
  const status = $("#uploadStatus");
  const collectionId = $("#uploadCollection").value;
  const file = $("#uploadFile").files[0];
  if (!collectionId) { setStatus(status, "Create and select a collection first.", "error"); return; }
  if (!file) { setStatus(status, "Choose a .txt, .md or .csv file.", "error"); return; }
  if (!/\.(txt|md|csv)$/i.test(file.name)) {
    setStatus(status, "Only .txt, .md and .csv files are supported.", "error"); return;
  }
  const reader = new FileReader();
  reader.onerror = () => setStatus(status, "Could not read that file in the browser.", "error");
  reader.onload = async () => {
    setStatus(status, "Uploading " + file.name + "…");
    try {
      await api("/api/knowledge/" + encodeURIComponent(collectionId) + "/documents", {
        method: "POST",
        body: { filename: file.name, content: String(reader.result || "") }
      });
      setStatus(status, "Added " + file.name + " to the collection.", "ok");
      $("#uploadFile").value = "";
      await loadKnowledge();
    } catch (e) { setStatus(status, e.message, "error"); }
  };
  reader.readAsText(file);
}
async function submitKbSearch(event) {
  event.preventDefault();
  const results = $("#kbResults");
  results.textContent = "";
  results.append(el("p", "muted", "Searching (TF-IDF)…"));
  const body = { query: $("#kbQuery").value.trim() };
  const collectionId = $("#kbCollection").value;
  if (collectionId) body.collection_id = isNaN(Number(collectionId)) ? collectionId : Number(collectionId);
  try {
    const data = await api("/api/knowledge/search", { method: "POST", body: body });
    results.textContent = "";
    const hits = data.results || [];
    if (!hits.length) {
      results.append(emptyBox("No matches", "TF-IDF needs shared keywords — try words that appear in your documents."));
      return;
    }
    hits.forEach((hit) => {
      const card = el("div", "step");
      const meta = el("div", "meta-row");
      meta.append(pill("source: " + (hit.source || "unknown"), "accent"));
      if (hit.score != null) meta.append(pill("score " + Number(hit.score).toFixed(3)));
      card.append(meta, el("p", null, hit.text || ""));
      results.append(card);
    });
  } catch (e) {
    results.textContent = "";
    results.append(el("p", "status-line error", e.message));
  }
}

/* ---------------- Tools ---------------- */
async function loadTools() {
  const data = await api("/api/tools");
  state.tools = data.tools || [];
  const grid = $("#toolsGrid");
  grid.textContent = "";
  if (!state.tools.length) {
    grid.append(emptyBox("No tools returned", "The backend tool registry is empty or unreachable."));
    return;
  }
  state.tools.forEach((t) => {
    const card = el("article", "card agent-card");
    card.append(el("h3", null, t.name));
    card.append(el("p", null, t.description || ""));
    const meta = el("div", "meta-row");
    meta.append(pill("status: " + (t.status || "unknown"),
      t.status === "available" || t.status === "ready" || t.status === "ok" ? "ok" : "warn"));
    if (t.permission) meta.append(pill("permission: " + t.permission));
    meta.append(pill(t.side_effect ? "side effects: yes" : "side effects: no", t.side_effect ? "warn" : "ok"));
    card.append(meta);
    if (t.input_schema) card.append(el("strong", "small", "Input schema"), el("pre", "schema", pretty(t.input_schema)));
    if (t.output_schema) card.append(el("strong", "small", "Output schema"), el("pre", "schema", pretty(t.output_schema)));
    grid.append(card);
  });
}
async function runToolTest(name, input, approved, resultNode) {
  resultNode.hidden = false;
  resultNode.textContent = "Running " + name + "…";
  try {
    const data = await api("/api/tools/" + encodeURIComponent(name) + "/run",
      { method: "POST", body: { input: input, approved: approved } });
    resultNode.textContent = pretty(data.result != null ? data.result : data);
  } catch (e) { resultNode.textContent = "Error: " + e.message; }
}

/* ---------------- Workflows ---------------- */
async function loadWorkflows() {
  const data = await api("/api/workflows");
  const list = $("#workflowsList");
  list.textContent = "";
  const workflows = data.workflows || [];
  if (!workflows.length) {
    list.append(emptyBox("No workflows yet", "Create one from the form — one step per line."));
    return;
  }
  workflows.forEach((w) => {
    const card = el("div", "step");
    card.append(el("strong", null, w.name || ("Workflow " + w.id)));
    const steps = Array.isArray(w.steps) ? w.steps : [];
    if (steps.length) {
      const ol = el("ol");
      steps.forEach((s) => ol.append(el("li", null, typeof s === "string" ? s : pretty(s))));
      card.append(ol);
    } else if (w.steps) card.append(el("p", null, pretty(w.steps)));
    list.append(card);
  });
}
async function submitWorkflow(event) {
  event.preventDefault();
  const name = $("#workflowName").value.trim();
  const steps = $("#workflowSteps").value.split("\n").map((s) => s.trim()).filter(Boolean);
  if (!name || !steps.length) {
    setStatus($("#workflowStatus"), "A name and at least one step are required.", "error"); return;
  }
  try {
    await api("/api/workflows", { method: "POST", body: { name: name, steps: steps } });
    $("#workflowName").value = "";
    $("#workflowSteps").value = "";
    setStatus($("#workflowStatus"), "Workflow created.", "ok");
    await loadWorkflows();
  } catch (e) { setStatus($("#workflowStatus"), e.message, "error"); }
}

/* ---------------- Model Settings ---------------- */
async function loadProviders() {
  await fetchStatus();
  providerOptions($("#providerSelect"), true);
  providerOptions($("#settingsProvider"), true);
  const grid = $("#providersGrid");
  grid.textContent = "";
  if (!state.providers.length) {
    grid.append(emptyBox("No providers reported", "The backend returned no provider status. Local/demo mode may still work."));
    return;
  }
  state.providers.forEach((p) => {
    const card = el("article", "card agent-card");
    card.append(el("h3", null, p.name || p.id));
    const meta = el("div", "meta-row");
    meta.append(pill(p.configured ? "configured" : "not configured", p.configured ? "ok" : "bad"));
    meta.append(pill(p.available ? "available" : "unavailable", p.available ? "ok" : "warn"));
    card.append(meta);
    if (p.detail) card.append(el("p", null, p.detail));
    if (p.env) {
      const envLine = el("p", "muted small");
      envLine.append(document.createTextNode("Set this environment variable on the server: "));
      envLine.append(el("code", null, p.env));
      card.append(envLine);
    }
    card.append(el("p", "muted small", "Keys are read from the server environment only. Never paste a key into this page."));
    const result = el("p", "status-line");
    const testBtn = btn("Test connection", "btn btn-primary btn-sm", async () => {
      testBtn.disabled = true;
      setStatus(result, "Testing…");
      try {
        const data = await api("/api/providers/" + encodeURIComponent(p.id) + "/test", { method: "POST", body: {} });
        setStatus(result, (data.ok ? "✓ " : "✗ ") + (data.detail || (data.ok ? "Connection OK." : "Connection failed.")),
          data.ok ? "ok" : "error");
      } catch (e) { setStatus(result, e.message, "error"); }
      finally { testBtn.disabled = false; }
    });
    const actions = el("div", "card-actions");
    actions.append(testBtn);
    card.append(actions, result);
    grid.append(card);
  });
}

/* ---------------- Deployment ---------------- */
function renderDeployment() {
  const wrap = $("#deployAgents");
  wrap.textContent = "";
  if (!state.agents.length) {
    wrap.append(emptyBox("No agents to export", "Build an agent first, then export it as a zip here."));
    return;
  }
  state.agents.forEach((a) => {
    const row = el("div", "row-item");
    const grow = el("span", "grow");
    grow.append(el("span", "title", a.name), el("br"),
      el("span", "sub", (a.category || "general") + " · v" + (a.version || 1) + " · " + (a.provider || "local")));
    row.append(grow, exportLink(a));
    wrap.append(row);
  });
}
async function loadDeployment() { await fetchAgents(); renderDeployment(); }

/* ---------------- History ---------------- */
async function loadHistory() {
  const [data] = await Promise.all([
    api("/api/executions"),
    state.agents.length ? Promise.resolve() : fetchAgents().catch(() => [])
  ]);
  const body = $("#historyBody");
  body.textContent = "";
  const executions = data.executions || [];
  if (!executions.length) {
    const tr = el("tr");
    const td = el("td", "muted", "No runs recorded yet. Run an agent or a team and it will appear here.");
    td.colSpan = 6;
    tr.append(td);
    body.append(tr);
    return;
  }
  executions.forEach((ex) => {
    const tr = el("tr");
    const steps = Array.isArray(ex.steps) ? ex.steps : [];
    const stepsText = steps.length
      ? steps.map((s) => (s.agent || s.role || "step") + ": " + pretty(s.output != null ? s.output : s)).join("\n")
      : "—";
    [fmtDate(ex.created_at), agentNameById(ex.agent_id), ex.status || "—",
     ex.task || "—", ex.result ? pretty(ex.result) : "—", stepsText].forEach((value) => {
      tr.append(el("td", null, value));
    });
    body.append(tr);
  });
}

/* ---------------- Settings ---------------- */
async function loadSettings() {
  applyTheme(document.documentElement.dataset.theme);
  applyMode(state.mode);
  if (!state.providers.length) await fetchStatus().catch(() => {});
  providerOptions($("#settingsProvider"), true);
  try {
    const data = await api("/api/settings");
    const settings = data.settings || {};
    if (settings.mode) applyMode(settings.mode);
    if (settings.default_provider) $("#settingsProvider").value = settings.default_provider;
    setStatus($("#settingsStatus"), "");
  } catch (e) {
    setStatus($("#settingsStatus"), "Could not load saved settings: " + e.message, "error");
  }
}
async function submitSettings(event) {
  event.preventDefault();
  applyTheme($("#settingsTheme").value);
  const mode = $("#settingsMode").value;
  applyMode(mode);
  try {
    await api("/api/settings", {
      method: "PUT",
      body: { default_provider: $("#settingsProvider").value || null, mode: mode }
    });
    setStatus($("#settingsStatus"), "Settings saved.", "ok");
    toast("Settings saved.");
  } catch (e) { setStatus($("#settingsStatus"), e.message, "error"); }
}
async function saveMode(mode) {
  applyMode(mode);
  try {
    await api("/api/settings", { method: "PUT", body: { mode: state.mode } });
    toast("Mode set to " + state.mode + ".");
  } catch (e) {
    toast("Mode kept locally; backend save failed: " + e.message);
  }
}

/* ---------------- Health & init ---------------- */
async function checkHealth() {
  try {
    const data = await api("/api/health");
    $("#healthDot").className = "dot dot-ok";
    $("#healthText").textContent = "Backend " + (data.status || "ok") + (data.mode ? " · " + data.mode : "");
    $("#versionText").textContent = data.version ? "v" + data.version : "";
    if (data.public_demo) {
      const banner = $("#demoBanner");
      banner.textContent = data.banner || "Public demo \u2014 data resets, dangerous tools disabled";
      banner.hidden = false;
    }
    if (data.mode && data.mode !== "public-demo" && !localStorage.getItem("uaf-mode")) applyMode(data.mode);
  } catch (e) {
    $("#healthDot").className = "dot dot-bad";
    $("#healthText").textContent = "Backend unreachable";
  }
}
function init() {
  applyTheme(localStorage.getItem("uaf-theme") ||
    (window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light"));
  applyMode(state.mode);
  buildNav();

  $("#themeBtn").addEventListener("click", toggleTheme);
  $("#themeBtnSide").addEventListener("click", toggleTheme);
  $("#collapseBtn").addEventListener("click", () => document.body.classList.toggle("sidebar-collapsed"));
  $("#menuBtn").addEventListener("click", () => {
    const open = document.body.classList.toggle("sidebar-open");
    $("#scrim").hidden = !open;
  });
  $("#scrim").addEventListener("click", () => {
    document.body.classList.remove("sidebar-open");
    $("#scrim").hidden = true;
  });
  $("#modeSelect").addEventListener("change", (e) => saveMode(e.target.value));
  $$("[data-goto]").forEach((b) => b.addEventListener("click", () => showView(b.dataset.goto)));

  $("#createForm").addEventListener("submit", submitCreate);
  $("#agentSearch").addEventListener("input", renderAgents);
  $("#templateSearch").addEventListener("input", renderTemplates);
  $("#teamForm").addEventListener("submit", submitTeam);
  $("#playgroundForm").addEventListener("submit", submitPlayground);
  $("#playgroundAgent").addEventListener("change", loadPlayground);
  $("#collectionForm").addEventListener("submit", submitCollection);
  $("#uploadForm").addEventListener("submit", submitUpload);
  $("#kbSearchForm").addEventListener("submit", submitKbSearch);
  $("#csvForm").addEventListener("submit", (e) => {
    e.preventDefault();
    runToolTest("csv_analyzer", { csv: $("#csvInput").value, data: $("#csvInput").value },
      $("#csvApproved").checked, $("#csvResult"));
  });
  $("#pythonForm").addEventListener("submit", (e) => {
    e.preventDefault();
    runToolTest("python_sandbox", { code: $("#pythonInput").value },
      $("#pythonApproved").checked, $("#pythonResult"));
  });
  $("#workflowForm").addEventListener("submit", submitWorkflow);
  $("#refreshProviders").addEventListener("click", () => loadProviders().catch((e) => toast(e.message)));
  $("#refreshHistory").addEventListener("click", () => loadHistory().catch((e) => toast(e.message)));
  $("#settingsForm").addEventListener("submit", submitSettings);
  $("#settingsTheme").addEventListener("change", (e) => applyTheme(e.target.value));
  $("#copyDockerBtn").addEventListener("click", async () => {
    const text = "docker build -t universal-agent-factory .\n" +
      "docker run --rm -p 8000:8000 -e OPENAI_API_KEY=... -e ANTHROPIC_API_KEY=... -e GEMINI_API_KEY=... universal-agent-factory";
    try {
      await navigator.clipboard.writeText(text);
      setStatus($("#dockerStatus"), "Copied to clipboard.", "ok");
    } catch (e) {
      setStatus($("#dockerStatus"), "Clipboard unavailable — select the commands above and copy manually.", "error");
    }
  });

  checkHealth();
  showView("new");
}
document.addEventListener("DOMContentLoaded", init);
