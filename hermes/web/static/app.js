const transcript = document.getElementById("transcript");
const chatForm = document.getElementById("chat-form");
const chatInput = document.getElementById("chat-input");
const newSessionBtn = document.getElementById("new-session-btn");
const sessionList = document.getElementById("session-list");
const skillsList = document.getElementById("skills-list");
const memoryForm = document.getElementById("memory-search-form");
const memoryQuery = document.getElementById("memory-query");
const memoryResults = document.getElementById("memory-results");

function escapeHtml(value) {
  const div = document.createElement("div");
  div.textContent = value == null ? "" : String(value);
  return div.innerHTML;
}

function addMessage(cls, text) {
  const el = document.createElement("div");
  el.className = `msg ${cls}`;
  el.textContent = text;
  transcript.appendChild(el);
  transcript.scrollTop = transcript.scrollHeight;
  return el;
}

async function sendMessage(message) {
  addMessage("msg-user", message);
  const assistantEl = addMessage("msg-assistant", "");
  let assistantText = "";

  const resp = await fetch("/api/chat", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ message }),
  });

  if (!resp.ok || !resp.body) {
    assistantEl.classList.add("msg-error");
    assistantEl.textContent = `[error ${resp.status}] ${await resp.text()}`;
    return;
  }

  const reader = resp.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";

  while (true) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    const lines = buffer.split("\n");
    buffer = lines.pop();

    for (const line of lines) {
      if (!line.trim()) continue;
      const event = JSON.parse(line);
      handleEvent(event, assistantEl, (t) => (assistantText += t));
    }
  }

  if (!assistantText.trim()) {
    assistantEl.remove();
  }
}

function handleEvent(event, assistantEl, appendText) {
  switch (event.kind) {
    case "text":
      appendText(event.text || "");
      assistantEl.textContent += event.text || "";
      transcript.scrollTop = transcript.scrollHeight;
      break;
    case "tool_call":
      addMessage("msg-tool-call", `-> ${event.tool_name}(${JSON.stringify(event.tool_args)})`);
      break;
    case "tool_result":
      addMessage("msg-tool-result", (event.text || "").slice(0, 2000));
      break;
    case "skill_created":
      addMessage("msg-skill", `learned a new skill: ${event.tool_name}`);
      loadSkills();
      break;
    case "error":
      addMessage("msg-error", event.text || "unknown error");
      break;
    default:
      break;
  }
}

chatForm.addEventListener("submit", (e) => {
  e.preventDefault();
  const message = chatInput.value.trim();
  if (!message) return;
  chatInput.value = "";
  sendMessage(message).catch((err) => addMessage("msg-error", String(err)));
});

chatInput.addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey) {
    e.preventDefault();
    chatForm.requestSubmit();
  }
});

newSessionBtn.addEventListener("click", async () => {
  await fetch("/api/sessions/new", { method: "POST" });
  transcript.innerHTML = "";
  loadSessions();
});

async function loadSessions() {
  const resp = await fetch("/api/sessions");
  const sessions = await resp.json();
  sessionList.innerHTML = "";
  for (const s of sessions) {
    const el = document.createElement("div");
    el.className = "session-item";
    el.innerHTML = `<div class="item-title">${escapeHtml(s.title || "session " + s.id)}</div>
      <div class="item-meta">${escapeHtml(new Date(s.started_at).toLocaleString())}</div>
      ${s.summary ? `<div class="item-body">${escapeHtml(s.summary)}</div>` : ""}`;
    el.addEventListener("click", () => loadSessionMessages(s.id));
    sessionList.appendChild(el);
  }
}

async function loadSessionMessages(sessionId) {
  const resp = await fetch(`/api/sessions/${sessionId}/messages`);
  const messages = await resp.json();
  transcript.innerHTML = "";
  for (const m of messages) {
    const cls = m.role === "user" ? "msg-user" : m.role === "tool" ? "msg-tool-result" : "msg-assistant";
    addMessage(cls, m.content);
  }
}

async function loadSkills() {
  const resp = await fetch("/api/skills");
  const skills = await resp.json();
  skillsList.innerHTML = "";
  if (!skills.length) {
    skillsList.innerHTML = '<div class="item-meta">no skills yet</div>';
    return;
  }
  for (const s of skills) {
    const el = document.createElement("div");
    el.className = "skill-item";
    el.innerHTML = `<div class="item-title">${escapeHtml(s.name)}</div>
      <div class="item-meta">used ${Number(s.use_count)}x -- v${Number(s.version)}</div>
      <div class="item-body">${escapeHtml(s.description)}</div>`;
    skillsList.appendChild(el);
  }
}

memoryForm.addEventListener("submit", async (e) => {
  e.preventDefault();
  const q = memoryQuery.value.trim();
  if (!q) return;
  const resp = await fetch(`/api/memory/search?q=${encodeURIComponent(q)}`);
  const hits = await resp.json();
  memoryResults.innerHTML = "";
  if (!hits.length) {
    memoryResults.innerHTML = '<div class="item-meta">no matches</div>';
    return;
  }
  for (const h of hits) {
    const el = document.createElement("div");
    el.className = "memory-item";
    el.innerHTML = `<div class="item-meta">session ${Number(h.session_id)} [${escapeHtml(h.role)}]</div>
      <div class="item-body">${escapeHtml(h.snippet)}</div>`;
    memoryResults.appendChild(el);
  }
});

document.querySelectorAll(".tab-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    document.querySelectorAll(".tab-btn").forEach((b) => b.classList.remove("active"));
    document.querySelectorAll(".tab-pane").forEach((p) => p.classList.remove("active"));
    btn.classList.add("active");
    document.getElementById(`tab-${btn.dataset.tab}`).classList.add("active");
  });
});

loadSessions();
loadSkills();
