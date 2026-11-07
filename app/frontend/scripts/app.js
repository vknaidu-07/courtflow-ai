const state = { conversationId: null, pendingFiles: [] };
const $ = (id) => document.getElementById(id);

async function api(path, options = {}) {
  const response = await fetch(path, { credentials: "same-origin", ...options });
  if (!response.ok) throw new Error((await response.json()).detail || "Request failed");
  return response;
}

function isNearBottom(threshold = 140) {
  const el = $("messages");
  if (!el) return true;
  return el.scrollHeight - el.scrollTop - el.clientHeight <= threshold;
}

function scrollToBottom(force = false) {
  const el = $("messages");
  if (!el) return;
  if (force || isNearBottom()) {
    el.scrollTop = el.scrollHeight;
  }
}

function renderMessage(role, content) {
  const wrapper = document.createElement("article");
  wrapper.className = `message ${role}`;
  const label = document.createElement("span");
  label.className = "message-label";
  label.textContent = role === "user" ? "YOU" : "COURTFLOW AI — DRAFT";
  const body = document.createElement("div");
  body.textContent = content;
  wrapper.append(label, body);
  $("messages").append(wrapper);
  scrollToBottom(true);
  return body;
}

function renderChips() {
  const container = $("attachment-chips");
  if (!container) return;
  container.replaceChildren(...state.pendingFiles.map((file, idx) => {
    const chip = document.createElement("div");
    chip.className = "chip";
    chip.textContent = `📎 ${file.filename}`;
    const removeBtn = document.createElement("button");
    removeBtn.className = "chip-remove";
    removeBtn.type = "button";
    removeBtn.textContent = "✕";
    removeBtn.onclick = () => {
      state.pendingFiles.splice(idx, 1);
      renderChips();
      if (state.pendingFiles.length === 0) $("file-status").textContent = "";
    };
    chip.appendChild(removeBtn);
    return chip;
  }));
}

function showEmptyState() {
  const container = $("messages");
  container.innerHTML = `
    <div class="empty-state" id="empty-state">
      <p class="eyebrow">BEGIN WITH AN INSTRUCTION</p>
      <h2>The conversation is your workspace.</h2>
      <div class="suggestions">
        <button type="button">Identify missing information</button>
        <button type="button">Prepare a draft office note</button>
        <button type="button">Summarise a set of records</button>
      </div>
    </div>
  `;
  attachSuggestionListeners();
}

function attachSuggestionListeners() {
  document.querySelectorAll(".suggestions button").forEach((button) => {
    button.onclick = () => {
      const input = $("message-input");
      input.value = button.textContent;
      autoResizeTextarea(input);
      input.focus();
    };
  });
}

function autoResizeTextarea(textarea) {
  textarea.style.height = "auto";
  textarea.style.height = Math.min(textarea.scrollHeight, 180) + "px";
}

async function loadProfile() {
  const profile = await (await api("/me")).json();
  $("active-context").textContent = `${profile.designation} · ${profile.permitted_sections.join(", ")}`;
  $("identity-summary").textContent = `${profile.display_name} · ${profile.employee_id}`;
}

async function loadConversations() {
  const items = await (await api("/conversations")).json();
  $("conversation-list").replaceChildren(...items.map((item) => {
    const button = document.createElement("button");
    button.className = "conversation-link" + (item.id === state.conversationId ? " active" : "");
    button.textContent = item.title;
    button.onclick = () => selectConversation(item.id);
    return button;
  }));
}

async function selectConversation(id) {
  state.conversationId = id;
  $("messages").replaceChildren();
  const messages = await (await api(`/conversations/${id}/messages`)).json();
  if (messages.length === 0) {
    showEmptyState();
  } else {
    messages.forEach((item) => renderMessage(item.role, item.content));
    scrollToBottom(true);
  }
  await loadConversations();
}

async function createConversation() {
  const item = await (await api("/conversations", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({}),
  })).json();
  state.conversationId = item.id;
  $("messages").replaceChildren();
  showEmptyState();
  await loadConversations();
}

$("login-form").onsubmit = async (event) => {
  event.preventDefault();
  $("login-error").textContent = "";
  try {
    await api("/auth/login", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ employee_id: $("employee-id").value, password: $("password").value }),
    });
    $("login-view").classList.add("hidden");
    $("workspace-view").classList.remove("hidden");
    await loadProfile();
    await loadConversations();
    await createConversation();
  } catch {
    $("login-error").textContent = "Unable to authenticate with those details.";
  }
};

$("new-conversation").onclick = createConversation;
$("logout").onclick = async () => {
  await api("/auth/logout", { method: "POST" });
  location.reload();
};

const messageInput = $("message-input");
messageInput.addEventListener("input", () => autoResizeTextarea(messageInput));
messageInput.addEventListener("keydown", (event) => {
  if (event.key === "Enter" && !event.shiftKey) {
    event.preventDefault();
    $("composer").requestSubmit();
  }
});

$("file-input").onchange = async () => {
  const file = $("file-input").files[0];
  if (!file) return;
  const form = new FormData();
  form.append("upload", file);
  $("file-status").textContent = "Uploading & extracting…";
  try {
    const res = await (await api("/files", { method: "POST", body: form })).json();
    state.pendingFiles.push({ id: res.id, filename: res.filename || file.name });
    renderChips();
    $("file-status").textContent = `${file.name} attached`;
    $("file-input").value = "";
  } catch (error) {
    $("file-status").textContent = error.message;
  }
};

$("composer").onsubmit = async (event) => {
  event.preventDefault();
  if (!state.conversationId) await createConversation();
  const content = $("message-input").value.trim();
  if (!content) return;

  $("message-input").value = "";
  autoResizeTextarea($("message-input"));

  const fileIds = state.pendingFiles.map((f) => f.id);
  const fileNames = state.pendingFiles.map((f) => f.filename);
  state.pendingFiles = [];
  renderChips();
  $("file-status").textContent = "";

  const emptyState = $("empty-state");
  if (emptyState) emptyState.remove();

  const userDisplay = fileNames.length > 0 ? `${content}\n\n[Attached: ${fileNames.join(", ")}]` : content;
  renderMessage("user", userDisplay);

  const assistant = renderMessage("assistant", "");
  scrollToBottom(true);

  const response = await api(`/conversations/${state.conversationId}/messages`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ content, file_ids: fileIds }),
  });

  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let followScroll = true;

  while (true) {
    const { value, done } = await reader.read();
    if (done) break;

    // Check if user is near bottom before applying chunk
    followScroll = isNearBottom();

    decoder.decode(value).split("\n").filter((line) => line.startsWith("data: ")).forEach((line) => {
      try {
        const event = JSON.parse(line.slice(6));
        if (event.content) {
          assistant.textContent += event.content;
          if (followScroll) {
            $("messages").scrollTop = $("messages").scrollHeight;
          }
        }
      } catch (err) {
        // ignore incomplete SSE fragments
      }
    });
  }
  await loadConversations();
};

attachSuggestionListeners();
