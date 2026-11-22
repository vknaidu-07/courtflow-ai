const state = {
  conversationId: null,
  conversationTitle: "New conversation",
  currentCaseId: null,
  activeCaseData: null,
  viewMode: "chat", // "chat" | "case_workspace"
  cases: [],
  conversations: [],
  expandedCaseIds: new Set(JSON.parse(localStorage.getItem("courtflow_expanded_cases") || "[]")),
  archivedExpanded: false,
  pendingFiles: [],
  profile: null,
  activeMenuTarget: null,
  pendingMoveConvId: null,
  pendingDeleteTarget: null,
};

let isSubmitting = false;

const $ = (id) => document.getElementById(id);

function escapeHtml(str) {
  if (!str) return "";
  return String(str)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#039;");
}

/* ------------------- LUCIDE ICONS REFRESH ------------------- */
function refreshIcons(container = document) {
  if (window.lucide && typeof window.lucide.createIcons === "function") {
    try {
      window.lucide.createIcons({
        root: container,
        attrs: {
          class: ["lucide"]
        }
      });
    } catch (e) {
      // ignore icon rendering edge-cases
    }
  }
}

/* ------------------- THEME SYSTEM ------------------- */
function getSavedTheme() {
  return localStorage.getItem("courtflow_theme") || "dark";
}

function applyTheme(themeChoice) {
  localStorage.setItem("courtflow_theme", themeChoice);
  let effectiveTheme = themeChoice;
  if (themeChoice === "system") {
    effectiveTheme = window.matchMedia && window.matchMedia("(prefers-color-scheme: light)").matches ? "light" : "dark";
  }
  document.documentElement.setAttribute("data-theme", effectiveTheme);
  document.documentElement.setAttribute("data-theme-setting", themeChoice);

  // Update active state on all theme buttons across headers, sidebar, login
  document.querySelectorAll(".theme-switch-btn").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.themeVal === themeChoice);
  });
}

function initThemeSwitcher() {
  const currentTheme = getSavedTheme();
  applyTheme(currentTheme);

  // React to OS dark/light mode changes when 'system' is selected
  if (window.matchMedia) {
    window.matchMedia("(prefers-color-scheme: light)").addEventListener("change", () => {
      if (localStorage.getItem("courtflow_theme") === "system") {
        applyTheme("system");
      }
    });
  }

  // Attach click handler via event delegation
  document.addEventListener("click", (e) => {
    const btn = e.target.closest(".theme-switch-btn");
    if (btn && btn.dataset.themeVal) {
      e.preventDefault();
      applyTheme(btn.dataset.themeVal);
    }
  });
}

/* ------------------- API CLIENT ------------------- */
async function api(path, options = {}) {
  const response = await fetch(path, { credentials: "same-origin", ...options });
  if (!response.ok) {
    let msg = `HTTP ${response.status}`;
    try {
      const err = await response.json();
      msg = (typeof err.detail === "string" ? err.detail : (err.message || JSON.stringify(err.detail))) || msg;
    } catch {
      try {
        const text = await response.text();
        if (text) msg = text.slice(0, 150);
      } catch {}
    }
    throw new Error(msg);
  }
  return response;
}

async function* readChatEvents(response) {
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  try {
    while (true) {
      const { value, done } = await reader.read();
      buffer += done ? decoder.decode() : decoder.decode(value, { stream: true });
      let boundary;
      while ((boundary = /\r?\n\r?\n/.exec(buffer))) {
        const frame = buffer.slice(0, boundary.index);
        buffer = buffer.slice(boundary.index + boundary[0].length);
        const data = frame.split(/\r?\n/)
          .filter((line) => line.startsWith("data:"))
          .map((line) => line.slice(5).replace(/^ /, ""))
          .join("\n");
        if (data) yield JSON.parse(data);
      }
      if (done) break;
    }
  } finally {
    reader.releaseLock();
  }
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

function updateHeaderTitle(title) {
  state.conversationTitle = title || "New conversation";
  const el = $("current-conversation-title");
  if (el) {
    el.textContent = state.conversationTitle;
    el.title = `${state.conversationTitle} (click to rename)`;
  }
}

function updateHeaderCase(caseId, caseName) {
  const container = $("header-case-badge-container");
  const nameEl = $("header-case-name");
  if (!container || !nameEl) return;
  if (caseId && caseName) {
    nameEl.textContent = caseName;
    container.classList.remove("hidden");
    $("header-case-badge").onclick = () => openCaseWorkspace(caseId);
  } else {
    container.classList.add("hidden");
  }
}

/* ------------------- INLINE RENAME ------------------- */
function startRename() {
  const titleEl = $("current-conversation-title");
  const renameBtn = $("rename-conversation-btn");
  const form = $("rename-form");
  const input = $("rename-input");
  if (!titleEl || !form || !input) return;

  titleEl.classList.add("hidden");
  if (renameBtn) renameBtn.classList.add("hidden");
  form.classList.remove("hidden");
  input.value = state.conversationTitle || "New conversation";
  input.focus();
  input.select();
}

function cancelRename() {
  const titleEl = $("current-conversation-title");
  const renameBtn = $("rename-conversation-btn");
  const form = $("rename-form");
  if (!titleEl || !form) return;

  form.classList.add("hidden");
  titleEl.classList.remove("hidden");
  if (renameBtn) renameBtn.classList.remove("hidden");
}

async function saveRename(newTitle) {
  const clean = newTitle.trim();
  if (!clean || !state.conversationId) {
    cancelRename();
    return;
  }
  try {
    await api(`/conversations/${state.conversationId}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ title: clean }),
    });
    updateHeaderTitle(clean);
    cancelRename();
    await loadAppData();
  } catch (err) {
    alert(`Could not rename conversation: ${err.message}`);
    cancelRename();
  }
}

/* ------------------- DATA LOADING & SIDEBAR ------------------- */
async function loadProfile() {
  const profile = await (await api("/me")).json();
  state.profile = profile;
  $("active-context").textContent = `${profile.designation} · ${profile.permitted_sections.join(", ")}`;
  $("identity-summary").textContent = `${profile.display_name} · ${profile.employee_id}`;

  const secSelect = $("case-form-section");
  if (secSelect) {
    secSelect.replaceChildren(
      ...profile.permitted_sections.map((sec) => {
        const opt = document.createElement("option");
        opt.value = sec;
        opt.textContent = sec;
        return opt;
      })
    );
  }
}

async function loadAppData() {
  const [casesRes, convsRes] = await Promise.all([
    api("/cases?include_archived=true"),
    api("/conversations?include_archived=true"),
  ]);
  state.cases = await casesRes.json();
  state.conversations = await convsRes.json();
  renderSidebarTree();
}

function saveExpandedCases() {
  localStorage.setItem("courtflow_expanded_cases", JSON.stringify(Array.from(state.expandedCaseIds)));
}

function renderSidebarTree() {
  const pinnedList = $("pinned-list");
  const recentsList = $("recents-list");
  const casesList = $("cases-list");
  const archivedList = $("archived-list");

  // Partition conversations according to Section A hierarchy
  const pinnedConvs = state.conversations.filter((c) => c.is_pinned && !c.is_archived);
  const unassignedConvs = state.conversations.filter((c) => !c.case_id && !c.is_archived);
  const activeCases = state.cases.filter((c) => !c.is_archived);
  const archivedCases = state.cases.filter((c) => c.is_archived);
  const archivedConvs = state.conversations.filter((c) => c.is_archived);

  // 1. PINNED SECTION
  if (pinnedConvs.length > 0) {
    $("pinned-section").classList.remove("hidden");
    pinnedList.replaceChildren(
      ...pinnedConvs.map((conv) => renderConversationItem(conv))
    );
  } else {
    $("pinned-section").classList.add("hidden");
  }

  // 2. RECENTS SECTION (Newest unassigned independent conversations first)
  if (unassignedConvs.length > 0) {
    recentsList.replaceChildren(
      ...unassignedConvs.map((conv) => renderConversationItem(conv))
    );
  } else {
    const empty = document.createElement("div");
    empty.className = "sidebar-empty-hint";
    empty.textContent = "No recent chats";
    recentsList.replaceChildren(empty);
  }

  // 3. CASES SECTION
  if (activeCases.length > 0) {
    casesList.replaceChildren(
      ...activeCases.map((cs) => {
        const isExpanded = state.expandedCaseIds.has(cs.id);
        const caseConvs = state.conversations.filter((c) => c.case_id === cs.id && !c.is_archived);

        const caseItem = document.createElement("div");
        caseItem.className = "case-item";

        const caseRow = document.createElement("div");
        caseRow.className = "case-row" + (state.viewMode === "case_workspace" && state.currentCaseId === cs.id ? " active" : "");

        const expanderBtn = document.createElement("button");
        expanderBtn.className = "case-expander";
        expanderBtn.type = "button";
        expanderBtn.innerHTML = isExpanded 
          ? '<i data-lucide="chevron-down" class="lucide-sm"></i>' 
          : '<i data-lucide="chevron-right" class="lucide-sm"></i>';
        expanderBtn.title = isExpanded ? "Collapse Case" : "Expand Case";
        expanderBtn.onclick = (e) => {
          e.stopPropagation();
          if (state.expandedCaseIds.has(cs.id)) {
            state.expandedCaseIds.delete(cs.id);
          } else {
            state.expandedCaseIds.add(cs.id);
          }
          saveExpandedCases();
          renderSidebarTree();
        };

        const icon = document.createElement("span");
        icon.className = "case-icon";
        icon.innerHTML = cs.is_pinned 
          ? '<i data-lucide="pin" class="lucide-sm"></i>' 
          : '<i data-lucide="folder" class="lucide-sm"></i>';

        const name = document.createElement("span");
        name.className = "case-name";
        name.textContent = cs.name;
        name.title = `${cs.name} (${cs.section})`;

        const count = document.createElement("span");
        count.className = "case-count";
        count.textContent = caseConvs.length;

        const menuBtn = document.createElement("button");
        menuBtn.className = "case-menu-trigger";
        menuBtn.type = "button";
        menuBtn.innerHTML = '<i data-lucide="more-vertical" class="lucide-sm"></i>';
        menuBtn.title = "Case options";
        menuBtn.onclick = (e) => {
          e.stopPropagation();
          showCaseMenu(e, cs);
        };

        caseRow.append(expanderBtn, icon, name, count, menuBtn);
        caseRow.onclick = () => openCaseWorkspace(cs.id);
        caseItem.appendChild(caseRow);

        if (isExpanded) {
          const subContainer = document.createElement("div");
          subContainer.className = "case-sub-conversations";

          const newInCase = document.createElement("button");
          newInCase.className = "new-in-case-btn";
          newInCase.type = "button";
          newInCase.innerHTML = '<i data-lucide="plus" class="lucide-sm"></i> New in Case';
          newInCase.onclick = (e) => {
            e.stopPropagation();
            createConversation(cs.id);
          };
          subContainer.appendChild(newInCase);

          if (caseConvs.length === 0) {
            const noSub = document.createElement("div");
            noSub.className = "sidebar-empty-hint";
            noSub.textContent = "No conversations yet";
            subContainer.appendChild(noSub);
          } else {
            caseConvs.forEach((conv) => {
              subContainer.appendChild(renderConversationItem(conv));
            });
          }

          caseItem.appendChild(subContainer);
        }

        return caseItem;
      })
    );
  } else {
    const empty = document.createElement("div");
    empty.className = "sidebar-empty-hint";
    empty.textContent = "No Cases yet";
    casesList.replaceChildren(empty);
  }

  // 4. ARCHIVED SECTION
  const hasArchived = archivedCases.length > 0 || archivedConvs.length > 0;
  if (hasArchived) {
    $("archived-section").classList.remove("hidden");
    const chevron = $("archived-chevron");
    if (state.archivedExpanded) {
      chevron.innerHTML = '<i data-lucide="chevron-down" class="lucide-sm"></i>';
      archivedList.classList.remove("hidden");
      archivedList.replaceChildren(
        ...archivedCases.map((cs) => {
          const row = document.createElement("div");
          row.className = "case-row";
          row.innerHTML = `<span class="case-icon"><i data-lucide="archive" class="lucide-sm"></i></span><span class="case-name">${escapeHtml(cs.name)} (Case)</span>`;
          const restoreBtn = document.createElement("button");
          restoreBtn.className = "sidebar-group-action";
          restoreBtn.textContent = "Restore";
          restoreBtn.onclick = async (e) => {
            e.stopPropagation();
            await api(`/cases/${cs.id}/restore`, { method: "POST" });
            await loadAppData();
          };
          row.appendChild(restoreBtn);
          return row;
        }),
        ...archivedConvs.map((conv) => {
          const item = document.createElement("div");
          item.className = "conversation-item";
          item.innerHTML = `<span class="conversation-link"><i data-lucide="archive" class="lucide-sm"></i> <span>${escapeHtml(conv.title)}</span></span>`;
          const restoreBtn = document.createElement("button");
          restoreBtn.className = "sidebar-group-action";
          restoreBtn.textContent = "Restore";
          restoreBtn.onclick = async (e) => {
            e.stopPropagation();
            await api(`/conversations/${conv.id}/restore`, { method: "POST" });
            await loadAppData();
          };
          item.appendChild(restoreBtn);
          return item;
        })
      );
    } else {
      chevron.innerHTML = '<i data-lucide="chevron-right" class="lucide-sm"></i>';
      archivedList.classList.add("hidden");
    }
  } else {
    $("archived-section").classList.add("hidden");
  }

  refreshIcons($("sidebar-tree"));
}

function renderConversationItem(conv) {
  const item = document.createElement("div");
  const isActive = state.viewMode === "chat" && state.conversationId === conv.id;
  item.className = "conversation-item" + (isActive ? " active" : "");

  const btn = document.createElement("button");
  btn.className = "conversation-link";
  btn.type = "button";
  const iconHtml = conv.is_pinned 
    ? '<i data-lucide="pin" class="lucide-sm"></i> ' 
    : '<i data-lucide="message-square" class="lucide-sm"></i> ';
  btn.innerHTML = `${iconHtml}<span>${escapeHtml(conv.title)}</span>`;
  btn.title = conv.title + (conv.case_name ? ` (Case: ${conv.case_name})` : "");
  btn.dataset.id = conv.id;
  btn.onclick = () => selectConversation(conv.id);

  const menuBtn = document.createElement("button");
  menuBtn.className = "conv-menu-trigger";
  menuBtn.type = "button";
  menuBtn.innerHTML = '<i data-lucide="more-vertical" class="lucide-sm"></i>';
  menuBtn.title = "Conversation options";
  menuBtn.onclick = (e) => {
    e.stopPropagation();
    showConversationMenu(e, conv);
  };

  item.append(btn, menuBtn);
  return item;
}

/* ------------------- CASE WORKSPACE ------------------- */
async function openCaseWorkspace(caseId) {
  state.currentCaseId = caseId;
  state.viewMode = "case_workspace";

  $("chat-view").classList.add("hidden");
  $("case-workspace-view").classList.remove("hidden");

  let caseData = null;
  let caseConvs = [];
  let caseDocs = [];

  try {
    const csRes = await api(`/cases/${caseId}`);
    caseData = await csRes.json();
  } catch (err) {
    console.error("Could not load Case details:", err);
    return;
  }

  try {
    const [convsRes, docsRes] = await Promise.all([
      api(`/cases/${caseId}/conversations`),
      api(`/cases/${caseId}/documents`),
    ]);
    caseConvs = await convsRes.json();
    caseDocs = await docsRes.json();
  } catch (err) {
    console.error("Could not load Case items:", err);
  }

  state.activeCaseData = caseData;

  $("case-workspace-title").textContent = caseData.name;
  $("case-section-pill").textContent = caseData.section;
  $("case-category-pill").textContent = caseData.category || "General";
  $("case-status-pill").textContent = caseData.status;
  $("case-priority-pill").textContent = `${caseData.priority} Priority`;

  if (caseData.reference_number) {
    $("case-ref-pill").textContent = `Ref: ${caseData.reference_number}`;
    $("case-ref-pill").classList.remove("hidden");
  } else {
    $("case-ref-pill").classList.add("hidden");
  }

  $("case-workspace-desc").textContent = caseData.description || "No specific scope recorded for this Case.";

  $("case-conv-count").textContent = caseConvs.length;
  $("case-doc-count").textContent = caseDocs.length;

  // Conversations Tab
  const convList = $("case-conversations-list");
  if (caseConvs.length === 0) {
    convList.innerHTML = `<p class="muted">No conversations yet in this Case. Start one below!</p>`;
  } else {
    convList.replaceChildren(
      ...caseConvs.map((cv) => {
        const card = document.createElement("div");
        card.className = "case-card";
        card.innerHTML = `
          <div class="case-card-title"><i data-lucide="message-square" class="lucide-sm"></i> ${escapeHtml(cv.title)}</div>
          <div class="case-card-meta">
            <span>${cv.is_pinned ? '<i data-lucide="pin" class="lucide-sm"></i> Pinned · ' : ''}${new Date(cv.updated_at).toLocaleDateString()}</span>
            <span>Open conversation →</span>
          </div>
        `;
        card.onclick = () => selectConversation(cv.id);
        return card;
      })
    );
  }

  // Documents Tab
  const docList = $("case-documents-list");
  if (caseDocs.length === 0) {
    docList.innerHTML = `<p class="muted">No documents uploaded to this Case yet.</p>`;
  } else {
    docList.replaceChildren(
      ...caseDocs.map((doc) => {
        const card = document.createElement("div");
        card.className = "case-card";
        card.innerHTML = `
          <div class="case-card-title"><i data-lucide="file-text" class="lucide-sm"></i> ${escapeHtml(doc.filename)}</div>
          <div class="case-card-meta">
            <span>${escapeHtml(doc.section)} · ${(doc.size / 1024).toFixed(1)} KB</span>
            <a href="/files/${doc.id}/download" target="_blank" download class="btn-secondary" style="font-size:0.76rem;padding:3px 8px;">
              <i data-lucide="download" class="lucide-sm"></i> Download
            </a>
          </div>
        `;
        return card;
      })
    );
  }

  // Overview Tab
  $("case-ov-owner").textContent = caseData.owner_id;
  $("case-ov-section").textContent = caseData.section;
  $("case-ov-category").textContent = caseData.category || "None";
  $("case-ov-ref").textContent = caseData.reference_number || "None";
  $("case-ov-created").textContent = new Date(caseData.created_at).toLocaleString();
  $("case-ov-activity").textContent = new Date(caseData.last_activity_at || caseData.updated_at).toLocaleString();
  $("case-ov-description").textContent = caseData.description || "None";

  setCaseTab("conversations");
  renderSidebarTree();
  refreshIcons($("case-workspace-view"));
}

function setCaseTab(tabName) {
  document.querySelectorAll(".case-tab").forEach((tab) => {
    tab.classList.toggle("active", tab.dataset.tab === tabName);
  });
  $("case-tab-conversations").classList.toggle("hidden", tabName !== "conversations");
  $("case-tab-documents").classList.toggle("hidden", tabName !== "documents");
  $("case-tab-overview").classList.toggle("hidden", tabName !== "overview");
}

/* ------------------- CONVERSATION CHAT VIEW ------------------- */
async function selectConversation(id) {
  state.conversationId = id;
  state.viewMode = "chat";
  localStorage.setItem("courtflow_active_conv_id", id);
  cancelRename();

  $("case-workspace-view").classList.add("hidden");
  $("chat-view").classList.remove("hidden");
  $("messages").replaceChildren();

  const conv = state.conversations.find((c) => c.id === id);
  if (conv) {
    updateHeaderTitle(conv.title);
    updateHeaderCase(conv.case_id, conv.case_name);
    state.currentCaseId = conv.case_id || null;
  } else {
    updateHeaderCase(null, null);
    state.currentCaseId = null;
  }

  const messages = await (await api(`/conversations/${id}/messages`)).json();
  if (messages.length === 0) {
    showEmptyState();
  } else {
    messages.forEach((item) => renderMessage(item.role, item.content));
    scrollToBottom(true);
  }

  renderSidebarTree();
  $("message-input").focus();
  refreshIcons();
}

async function createConversation(caseId = null) {
  cancelRename();
  // Ensure independent chat has case_id = null and clears state.currentCaseId
  state.currentCaseId = caseId;
  const res = await api("/conversations", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ case_id: caseId }),
  });
  const item = await res.json();
  state.conversationId = item.id;
  localStorage.setItem("courtflow_active_conv_id", item.id);
  state.viewMode = "chat";

  $("case-workspace-view").classList.add("hidden");
  $("chat-view").classList.remove("hidden");
  $("messages").replaceChildren();
  showEmptyState();
  updateHeaderTitle(item.title || "New conversation");

  if (caseId) {
    const cs = state.cases.find((c) => c.id === caseId);
    updateHeaderCase(caseId, cs ? cs.name : "Case");
    state.expandedCaseIds.add(caseId);
    saveExpandedCases();
  } else {
    updateHeaderCase(null, null);
  }

  await loadAppData();
  $("message-input").focus();
  refreshIcons();
}

function renderMarkdown(content) {
  if (!content) return "";
  if (window.marked && window.DOMPurify) {
    try {
      const rawHtml = window.marked.parse(content, { gfm: true, breaks: true });
      const cleanHtml = window.DOMPurify.sanitize(rawHtml, {
        USE_PROFILES: { html: true },
        ADD_ATTR: ["target", "rel"],
      });
      const tempDiv = document.createElement("div");
      tempDiv.innerHTML = cleanHtml;
      tempDiv.querySelectorAll("a").forEach((a) => {
        a.setAttribute("target", "_blank");
        a.setAttribute("rel", "noopener noreferrer");
      });
      return tempDiv.innerHTML;
    } catch (e) {
      console.warn("Markdown parsing fallback:", e);
    }
  }
  return escapeHtml(content)
    .split(/\n\n+/)
    .map((p) => `<p>${p.replace(/\n/g, "<br>")}</p>`)
    .join("");
}

function renderMessage(role, content) {
  const wrapper = document.createElement("article");
  wrapper.className = `message ${role}`;
  const label = document.createElement("span");
  label.className = "message-label";
  label.textContent = role === "user" ? "YOU" : "COURTFLOW AI — DRAFT";
  const body = document.createElement("div");
  body.className = "message-body";
  if (content) {
    body.innerHTML = renderMarkdown(content);
  }
  wrapper.append(label, body);
  $("messages").append(wrapper);
  scrollToBottom(true);
  return body;
}

function renderChips() {
  const container = $("attachment-chips");
  if (!container) return;
  container.replaceChildren(
    ...state.pendingFiles.map((file, idx) => {
      const chip = document.createElement("div");
      chip.className = "chip";
      chip.innerHTML = `<i data-lucide="paperclip" class="lucide-sm"></i> <span>${escapeHtml(file.filename)}</span>`;
      const removeBtn = document.createElement("button");
      removeBtn.className = "chip-remove";
      removeBtn.type = "button";
      removeBtn.innerHTML = '<i data-lucide="x" class="lucide-sm"></i>';
      removeBtn.onclick = () => {
        state.pendingFiles.splice(idx, 1);
        renderChips();
        if (state.pendingFiles.length === 0) $("file-status").textContent = "";
      };
      chip.appendChild(removeBtn);
      return chip;
    })
  );
  refreshIcons(container);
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

/* ------------------- CONTEXT MENUS ------------------- */
function hideContextMenus() {
  $("conversation-context-menu").classList.add("hidden");
  $("case-context-menu").classList.add("hidden");
  state.activeMenuTarget = null;
}

document.addEventListener("click", () => hideContextMenus());

function positionMenu(menu, event) {
  menu.classList.remove("hidden");
  const rect = event.target.getBoundingClientRect();
  menu.style.top = `${Math.min(rect.bottom + 4, window.innerHeight - 220)}px`;
  menu.style.left = `${Math.min(rect.left, window.innerWidth - 210)}px`;
}

function showConversationMenu(e, conv) {
  hideContextMenus();
  state.activeMenuTarget = { type: "conv", data: conv };
  const menu = $("conversation-context-menu");

  const pinBtn = menu.querySelector('[data-action="pin"]');
  if (pinBtn) {
    pinBtn.innerHTML = conv.is_pinned 
      ? '<i data-lucide="pin-off" class="lucide-sm"></i> Unpin conversation' 
      : '<i data-lucide="pin" class="lucide-sm"></i> Pin conversation';
  }

  const moveBtn = menu.querySelector('[data-action="move"]');
  if (moveBtn) {
    moveBtn.innerHTML = conv.case_id 
      ? '<i data-lucide="folder-input" class="lucide-sm"></i> Move to another Case…' 
      : '<i data-lucide="folder-input" class="lucide-sm"></i> Move to Case…';
  }

  const removeCaseBtn = $("menu-conv-remove-case");
  if (removeCaseBtn) {
    if (conv.case_id) {
      removeCaseBtn.classList.remove("hidden");
    } else {
      removeCaseBtn.classList.add("hidden");
    }
  }

  const archBtn = menu.querySelector('[data-action="archive"]');
  if (archBtn) {
    archBtn.innerHTML = conv.is_archived 
      ? '<i data-lucide="rotate-ccw" class="lucide-sm"></i> Restore' 
      : '<i data-lucide="archive" class="lucide-sm"></i> Archive';
  }

  positionMenu(menu, e);
  refreshIcons(menu);
}

function showCaseMenu(e, cs) {
  hideContextMenus();
  state.activeMenuTarget = { type: "case", data: cs };
  const menu = $("case-context-menu");

  const pinBtn = menu.querySelector('[data-action="pin"]');
  if (pinBtn) {
    pinBtn.innerHTML = cs.is_pinned 
      ? '<i data-lucide="pin-off" class="lucide-sm"></i> Unpin Case' 
      : '<i data-lucide="pin" class="lucide-sm"></i> Pin Case';
  }

  const archBtn = menu.querySelector('[data-action="archive"]');
  if (archBtn) {
    archBtn.innerHTML = cs.is_archived 
      ? '<i data-lucide="rotate-ccw" class="lucide-sm"></i> Restore Case' 
      : '<i data-lucide="archive" class="lucide-sm"></i> Archive Case';
  }

  positionMenu(menu, e);
  refreshIcons(menu);
}

// Conversation context menu actions
$("conversation-context-menu").addEventListener("click", async (e) => {
  const action = e.target.closest("[data-action]")?.dataset.action;
  if (!action || !state.activeMenuTarget || state.activeMenuTarget.type !== "conv") return;
  const conv = state.activeMenuTarget.data;
  hideContextMenus();

  if (action === "rename") {
    if (state.conversationId === conv.id) {
      startRename();
    } else {
      const newTitle = prompt("Enter new title for conversation:", conv.title);
      if (newTitle && newTitle.trim()) {
        await api(`/conversations/${conv.id}`, {
          method: "PATCH",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ title: newTitle.trim() }),
        });
        await loadAppData();
      }
    }
  } else if (action === "pin") {
    await api(`/conversations/${conv.id}/pin`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ is_pinned: !conv.is_pinned }),
    });
    await loadAppData();
  } else if (action === "move") {
    openMoveModal(conv.id);
  } else if (action === "remove-case") {
    await api(`/conversations/${conv.id}/remove-from-case`, { method: "POST" });
    if (state.conversationId === conv.id) {
      updateHeaderCase(null, null);
      state.currentCaseId = null;
    }
    await loadAppData();
  } else if (action === "archive") {
    const endpoint = conv.is_archived ? `/conversations/${conv.id}/restore` : `/conversations/${conv.id}/archive`;
    await api(endpoint, { method: "POST" });
    await loadAppData();
  } else if (action === "delete") {
    openDeleteModal("conversation", conv.id, conv.title);
  }
});

// Case context menu actions
$("case-context-menu").addEventListener("click", async (e) => {
  const action = e.target.closest("[data-action]")?.dataset.action;
  if (!action || !state.activeMenuTarget || state.activeMenuTarget.type !== "case") return;
  const cs = state.activeMenuTarget.data;
  hideContextMenus();

  if (action === "new-conv") {
    createConversation(cs.id);
  } else if (action === "open") {
    openCaseWorkspace(cs.id);
  } else if (action === "edit") {
    openEditCaseModal(cs);
  } else if (action === "pin") {
    await api(`/cases/${cs.id}/pin`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ is_pinned: !cs.is_pinned }),
    });
    await loadAppData();
  } else if (action === "archive") {
    const endpoint = cs.is_archived ? `/cases/${cs.id}/restore` : `/cases/${cs.id}/archive`;
    await api(endpoint, { method: "POST" });
    await loadAppData();
    if (state.currentCaseId === cs.id && state.viewMode === "case_workspace") {
      $("case-workspace-back-btn").click();
    }
  } else if (action === "delete") {
    openDeleteModal("case", cs.id, cs.name);
  }
});

/* ------------------- MODALS ------------------- */
// Case Create / Edit Modal
function ensureSectionOptions(selectedSection) {
  const secSelect = $("case-form-section");
  if (!secSelect) return;
  const sections = (state.profile?.permitted_sections && state.profile.permitted_sections.length)
    ? state.profile.permitted_sections
    : [state.profile?.primary_section || selectedSection || "Administration"];
  
  const optionsList = Array.from(new Set([...sections, ...(selectedSection ? [selectedSection] : [])])).filter(Boolean);
  secSelect.replaceChildren(
    ...optionsList.map((sec) => {
      const opt = document.createElement("option");
      opt.value = sec;
      opt.textContent = sec;
      return opt;
    })
  );
  if (selectedSection && optionsList.includes(selectedSection)) {
    secSelect.value = selectedSection;
  } else if (secSelect.options.length > 0) {
    secSelect.selectedIndex = 0;
  }
}

function openNewCaseModal() {
  $("case-modal-title").textContent = "Create New Case";
  $("case-modal-submit").innerHTML = '<i data-lucide="check" class="lucide-sm"></i> Create Case';
  $("case-form-name").value = "";
  $("case-form-category").value = "";
  $("case-form-ref").value = "";
  $("case-form-priority").value = "medium";
  $("case-form-desc").value = "";
  $("case-modal-form").dataset.mode = "create";
  $("case-modal-form").dataset.caseId = "";
  ensureSectionOptions(state.profile?.primary_section || state.profile?.permitted_sections?.[0]);
  $("case-modal").classList.remove("hidden");
  $("case-form-name").focus();
  refreshIcons($("case-modal"));
}

function openEditCaseModal(cs) {
  $("case-modal-title").textContent = "Edit Case";
  $("case-modal-submit").innerHTML = '<i data-lucide="check" class="lucide-sm"></i> Save Changes';
  $("case-form-name").value = cs.name;
  ensureSectionOptions(cs.section);
  $("case-form-category").value = cs.category || "";
  $("case-form-ref").value = cs.reference_number || "";
  $("case-form-priority").value = cs.priority || "medium";
  $("case-form-desc").value = cs.description || "";
  $("case-modal-form").dataset.mode = "edit";
  $("case-modal-form").dataset.caseId = cs.id;
  $("case-modal").classList.remove("hidden");
  $("case-form-name").focus();
  refreshIcons($("case-modal"));
}

$("case-modal-close").onclick = () => $("case-modal").classList.add("hidden");
$("case-modal-cancel").onclick = () => $("case-modal").classList.add("hidden");

$("case-modal-form").onsubmit = async (e) => {
  e.preventDefault();
  const mode = $("case-modal-form").dataset.mode;
  const caseId = $("case-modal-form").dataset.caseId;
  const rawSection = $("case-form-section").value;
  const resolvedSection = rawSection || state.profile?.primary_section || state.profile?.permitted_sections?.[0] || "Administration";
  const payload = {
    name: $("case-form-name").value.trim(),
    section: resolvedSection,
    category: $("case-form-category").value.trim(),
    reference_number: $("case-form-ref").value.trim() || null,
    priority: $("case-form-priority").value,
    description: $("case-form-desc").value.trim(),
  };

  try {
    let targetCaseId = caseId;
    if (mode === "edit" && caseId) {
      await api(`/cases/${caseId}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
    } else {
      const res = await (await api("/cases", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      })).json();
      targetCaseId = res.id;
      state.expandedCaseIds.add(res.id);
      saveExpandedCases();
    }
    $("case-modal").classList.add("hidden");
    await loadAppData();
    if (targetCaseId) {
      await openCaseWorkspace(targetCaseId);
    }
  } catch (err) {
    alert(`Could not save Case: ${err.message}`);
  }
};

// Move Conversation Modal
function openMoveModal(convId) {
  state.pendingMoveConvId = convId;
  renderMoveList();
  $("move-modal").classList.remove("hidden");
  $("move-case-search").value = "";
  $("move-case-search").focus();
  refreshIcons($("move-modal"));
}

function renderMoveList(query = "") {
  const container = $("move-case-list");
  const cleanQ = query.toLowerCase().trim();
  const unassignedItem = document.createElement("button");
  unassignedItem.className = "modal-select-item";
  unassignedItem.type = "button";
  unassignedItem.innerHTML = '<i data-lucide="folder-minus" class="lucide-sm"></i> Remove from Case (Move to Recents)';
  unassignedItem.onclick = () => executeMove(null);

  const activeCases = state.cases.filter((c) => !c.is_archived && (!cleanQ || c.name.toLowerCase().includes(cleanQ)));
  container.replaceChildren(
    unassignedItem,
    ...activeCases.map((cs) => {
      const btn = document.createElement("button");
      btn.className = "modal-select-item";
      btn.type = "button";
      btn.innerHTML = `<i data-lucide="folder" class="lucide-sm"></i> ${escapeHtml(cs.name)} <span class="muted">(${escapeHtml(cs.section)})</span>`;
      btn.onclick = () => executeMove(cs.id);
      return btn;
    })
  );
  refreshIcons(container);
}

async function executeMove(targetCaseId) {
  const convId = state.pendingMoveConvId;
  if (!convId) return;
  try {
    await api(`/conversations/${convId}/move`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ case_id: targetCaseId }),
    });
    $("move-modal").classList.add("hidden");
    state.pendingMoveConvId = null;
    await loadAppData();
    if (state.conversationId === convId) {
      await selectConversation(convId);
    }
  } catch (err) {
    alert(`Could not move conversation: ${err.message}`);
  }
}

$("move-case-search").oninput = (e) => {
  renderMoveList(e.target.value);
};
$("move-modal-close").onclick = () => $("move-modal").classList.add("hidden");
$("move-modal-cancel").onclick = () => $("move-modal").classList.add("hidden");

// Delete Safeguard Modal
function openDeleteModal(type, id, title) {
  state.pendingDeleteTarget = { type, id, title };
  $("delete-modal-title").textContent = type === "case" ? "Delete Case" : "Delete Conversation";
  $("delete-modal-message").innerHTML = `Are you sure you want to delete <strong>"${escapeHtml(title)}"</strong>?`;
  $("delete-safeguard-note").textContent = type === "case" 
    ? "Deleting this Case will not delete its conversations; they will safely return to Recents." 
    : "This conversation will be removed from navigation. Audit logs are preserved.";
  $("delete-modal").classList.remove("hidden");
  refreshIcons($("delete-modal"));
}

$("delete-modal-close").onclick = () => $("delete-modal").classList.add("hidden");
$("delete-modal-cancel").onclick = () => $("delete-modal").classList.add("hidden");

$("delete-modal-confirm").onclick = async () => {
  const target = state.pendingDeleteTarget;
  if (!target) return;
  try {
    if (target.type === "case") {
      await api(`/cases/${target.id}`, { method: "DELETE" });
      if (state.currentCaseId === target.id) {
        state.viewMode = "chat";
        $("case-workspace-view").classList.add("hidden");
        $("chat-view").classList.remove("hidden");
      }
    } else {
      await api(`/conversations/${target.id}`, { method: "DELETE" });
      if (state.conversationId === target.id) {
        state.conversationId = null;
        $("messages").replaceChildren();
        showEmptyState();
        updateHeaderTitle("New conversation");
        updateHeaderCase(null, null);
      }
    }
    $("delete-modal").classList.add("hidden");
    state.pendingDeleteTarget = null;
    await loadAppData();
  } catch (err) {
    alert(`Could not delete: ${err.message}`);
  }
};

/* ------------------- UNIFIED SEARCH IN SIDEBAR ------------------- */
let searchDebounceTimer = null;

$("sidebar-search").oninput = (e) => {
  const query = e.target.value;
  if (query.trim().length > 0) {
    $("sidebar-search-clear").classList.remove("hidden");
  } else {
    $("sidebar-search-clear").classList.add("hidden");
  }

  clearTimeout(searchDebounceTimer);
  searchDebounceTimer = setTimeout(() => {
    handleSidebarSearch(query);
  }, 220);
};

$("sidebar-search-clear").onclick = () => {
  $("sidebar-search").value = "";
  $("sidebar-search-clear").classList.add("hidden");
  clearSearch();
};

function clearSearch() {
  $("search-results-view").classList.add("hidden");
  $("sidebar-tree").classList.remove("hidden");
}

async function handleSidebarSearch(query) {
  const clean = query.trim();
  if (!clean) {
    clearSearch();
    return;
  }
  try {
    const res = await (await api(`/search?q=${encodeURIComponent(clean)}`)).json();
    $("sidebar-tree").classList.add("hidden");
    $("search-results-view").classList.remove("hidden");

    const casesContainer = $("search-cases-list");
    const convsContainer = $("search-convs-list");

    if (res.cases.length === 0) {
      casesContainer.innerHTML = `<span class="muted" style="font-size:0.75rem;padding:4px 8px;display:block">No matching cases</span>`;
    } else {
      casesContainer.replaceChildren(
        ...res.cases.map((cs) => {
          const btn = document.createElement("button");
          btn.className = "search-item";
          btn.innerHTML = `<i data-lucide="folder" class="lucide-sm"></i> <strong>${escapeHtml(cs.name)}</strong> <span class="muted">(${escapeHtml(cs.section)})</span>`;
          btn.onclick = () => {
            clearSearch();
            openCaseWorkspace(cs.id);
          };
          return btn;
        })
      );
    }

    if (res.conversations.length === 0) {
      convsContainer.innerHTML = `<span class="muted" style="font-size:0.75rem;padding:4px 8px;display:block">No matching conversations</span>`;
    } else {
      convsContainer.replaceChildren(
        ...res.conversations.map((cv) => {
          const btn = document.createElement("button");
          btn.className = "search-item";
          btn.innerHTML = `<i data-lucide="message-square" class="lucide-sm"></i> <strong>${escapeHtml(cv.title)}</strong> ${cv.case_name ? `<span class="muted">[Case: ${escapeHtml(cv.case_name)}]</span>` : ""}`;
          btn.onclick = () => {
            clearSearch();
            selectConversation(cv.id);
          };
          return btn;
        })
      );
    }
    refreshIcons($("search-results-view"));
  } catch (err) {
    console.error("Search failed:", err);
  }
}

/* ------------------- ATTACHMENTS & UPLOAD ------------------- */
$("file-input").onchange = async () => {
  const file = $("file-input").files[0];
  if (!file) return;
  const form = new FormData();
  form.append("file", file);
  if (state.currentCaseId) {
    form.append("case_id", state.currentCaseId);
  }
  $("file-status").textContent = "Uploading…";
  try {
    const uploaded = await (await api("/files/upload", { method: "POST", body: form })).json();
    state.pendingFiles.push(uploaded);
    renderChips();
    $("file-status").textContent = "";
  } catch (err) {
    $("file-status").textContent = "Upload failed.";
    alert(`Could not upload file: ${err.message}`);
  } finally {
    $("file-input").value = "";
  }
};

$("case-file-upload-input").onchange = async () => {
  const file = $("case-file-upload-input").files[0];
  if (!file || !state.currentCaseId) return;
  const form = new FormData();
  form.append("file", file);
  form.append("case_id", state.currentCaseId);
  try {
    await api("/files/upload", { method: "POST", body: form });
    await openCaseWorkspace(state.currentCaseId);
    await loadAppData();
  } catch (err) {
    alert(`Case file upload failed: ${err.message}`);
  } finally {
    $("case-file-upload-input").value = "";
  }
};

/* ------------------- COMPOSER & STREAMING ------------------- */
$("message-input").oninput = (e) => {
  autoResizeTextarea(e.target);
};

// Enter to send, Shift+Enter for newline
$("message-input").onkeydown = (e) => {
  if (e.key === "Enter" && !e.shiftKey) {
    e.preventDefault();
    if (!isSubmitting) {
      $("composer").requestSubmit();
    }
  }
};

$("composer").onsubmit = async (event) => {
  event.preventDefault();

  if (isSubmitting) return;

  const content = $("message-input").value.trim();
  if (!content) return;

  isSubmitting = true;
  const submittedFiles = [...state.pendingFiles];
  const submitBtn = $("composer").querySelector('button[type="submit"]');
  if (submitBtn) {
    submitBtn.disabled = true;
    submitBtn.innerHTML = '<i data-lucide="loader-2" class="lucide-sm"></i> Sending…';
    refreshIcons(submitBtn);
  }

  try {
    // If no active conversation, create one (independent if no case, or inside current case)
    if (!state.conversationId) {
      await createConversation(state.currentCaseId);
    }

    // Clear composer input immediately upon accepted submission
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

    let followScroll = true;
    let accumulatedText = "";
    let completed = false;

    for await (const event of readChatEvents(response)) {
      followScroll = isNearBottom();
      if (event.type === "error") {
        throw new Error(event.message || "Could not generate a response. Please try again.");
      }
      if (event.type === "done") completed = true;
      if (event.type === "title" && event.title) {
        updateHeaderTitle(event.title);
        const activeBtn = document.querySelector(`.conversation-link[data-id="${state.conversationId}"]`);
        if (activeBtn) {
          const span = activeBtn.querySelector("span");
          if (span) {
            span.textContent = event.title;
          } else {
            activeBtn.textContent = event.title;
          }
          activeBtn.title = event.title;
        }
      } else if (event.content) {
        accumulatedText += event.content;
        assistant.innerHTML = renderMarkdown(accumulatedText);
        if (followScroll) {
          $("messages").scrollTop = $("messages").scrollHeight;
        }
      }
    }
    if (!completed) throw new Error("The response was interrupted. Please try again.");
    if (accumulatedText) {
      assistant.innerHTML = renderMarkdown(accumulatedText);
    }
  } catch (err) {
    // Preserve message on submission failure
    $("message-input").value = content;
    for (const file of submittedFiles) {
      if (!state.pendingFiles.some((pending) => pending.id === file.id)) {
        state.pendingFiles.push(file);
      }
    }
    renderChips();
    autoResizeTextarea($("message-input"));
    alert(`Could not send instruction: ${err.message}`);
  } finally {
    isSubmitting = false;
    if (submitBtn) {
      submitBtn.disabled = false;
      submitBtn.innerHTML = '<i data-lucide="send" class="lucide-sm"></i> Send instruction';
      refreshIcons(submitBtn);
    }
    $("message-input").focus();
    scrollToBottom(true);
  }

  await loadAppData();
};

/* ------------------- EVENT LISTENERS ------------------- */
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
    await loadAppData();
    const lastConvId = localStorage.getItem("courtflow_active_conv_id");
    if (lastConvId && state.conversations.some((c) => c.id === lastConvId && !c.is_archived)) {
      await selectConversation(lastConvId);
    } else if (state.conversations.length > 0) {
      const firstActive = state.conversations.find((c) => !c.case_id && !c.is_archived) || state.conversations.find((c) => !c.is_archived);
      if (firstActive) {
        await selectConversation(firstActive.id);
      } else {
        await createConversation(null);
      }
    } else {
      await createConversation(null);
    }
    refreshIcons();
  } catch {
    $("login-error").textContent = "Unable to authenticate with those details.";
  }
};

// New Chat button always starts a normal independent chat (case_id = null)
$("new-conversation").onclick = () => createConversation(null);
$("btn-new-case").onclick = openNewCaseModal;

$("case-workspace-new-conv").onclick = () => createConversation(state.currentCaseId);
$("case-tab-new-conv-btn").onclick = () => createConversation(state.currentCaseId);
$("case-workspace-edit-btn").onclick = () => {
  if (state.activeCaseData) openEditCaseModal(state.activeCaseData);
};
$("case-workspace-back-btn").onclick = () => {
  state.viewMode = "chat";
  $("case-workspace-view").classList.add("hidden");
  $("chat-view").classList.remove("hidden");
  if (!state.conversationId && state.conversations.length > 0) {
    selectConversation(state.conversations[0].id);
  }
};

document.querySelectorAll(".case-tab").forEach((tab) => {
  tab.onclick = () => setCaseTab(tab.dataset.tab);
});

$("toggle-archived").onclick = () => {
  state.archivedExpanded = !state.archivedExpanded;
  renderSidebarTree();
};

$("logout").onclick = async () => {
  localStorage.removeItem("courtflow_active_conv_id");
  await api("/auth/logout", { method: "POST" });
  location.reload();
};

const titleEl = $("current-conversation-title");
if (titleEl) titleEl.onclick = startRename;

const renameBtn = $("rename-conversation-btn");
if (renameBtn) renameBtn.onclick = startRename;

const renameForm = $("rename-form");
if (renameForm) {
  renameForm.onsubmit = async (e) => {
    e.preventDefault();
    await saveRename($("rename-input").value);
  };
}

const cancelBtn = $("rename-cancel-btn");
if (cancelBtn) cancelBtn.onclick = cancelRename;

const renameInput = $("rename-input");
if (renameInput) {
  renameInput.onkeydown = (e) => {
    if (e.key === "Escape") {
      e.preventDefault();
      cancelRename();
    }
  };
}

async function initSession() {
  try {
    await loadProfile();
    $("login-view").classList.add("hidden");
    $("workspace-view").classList.remove("hidden");
    await loadAppData();
    const lastConvId = localStorage.getItem("courtflow_active_conv_id");
    if (lastConvId && state.conversations.some((c) => c.id === lastConvId && !c.is_archived)) {
      await selectConversation(lastConvId);
    } else if (state.conversations.length > 0) {
      const firstActive = state.conversations.find((c) => !c.case_id && !c.is_archived) || state.conversations.find((c) => !c.is_archived);
      if (firstActive) {
        await selectConversation(firstActive.id);
      } else {
        await createConversation(null);
      }
    } else {
      await createConversation(null);
    }
  } catch {
    // Session not active, show login
    $("login-view").classList.remove("hidden");
    $("workspace-view").classList.add("hidden");
  }
  refreshIcons();
}

// Initialise theme, suggestion listeners, and session
initThemeSwitcher();
attachSuggestionListeners();
initSession();
refreshIcons();
