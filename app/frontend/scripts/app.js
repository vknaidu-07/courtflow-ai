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
let activeStreamAbortController = null;
let streamAbortedByUser = false;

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
    messages.forEach((item) => renderMessage(item.role, item.content, {
      messageId: item.id,
      fileIds: item.file_ids || [],
      attachments: item.attachments || [],
    }));
    updateRegenerateVisibility();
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

const UNIFIED_STARTERS = [
  "Identify missing information in attached documents",
  "Prepare a draft office note",
  "Summarise attached records into a comparison table",
  "Check a statutory section or court procedure",
];

function renderMessage(role, content, meta = {}) {
  const wrapper = document.createElement("article");
  wrapper.className = `message ${role}`;
  if (meta.messageId) wrapper.dataset.messageId = meta.messageId;
  wrapper.dataset.rawContent = content || "";
  if (meta.fileIds && meta.fileIds.length) {
    wrapper.dataset.fileIds = JSON.stringify(meta.fileIds);
  }

  const label = document.createElement("span");
  label.className = "message-label";
  label.textContent = role === "user" ? "YOU" : "COURTFLOW AI — DRAFT";
  const body = document.createElement("div");
  body.className = "message-body";
  if (content) {
    body.innerHTML = renderMarkdown(content);
  }
  wrapper.append(label, body);

  if (role === "user" && meta.attachments && meta.attachments.length > 0) {
    const attRow = document.createElement("div");
    attRow.className = "msg-attachments";
    meta.attachments.forEach((att) => {
      const chip = document.createElement("span");
      chip.className = "msg-att-chip";
      chip.innerHTML = `<i data-lucide="paperclip" class="lucide-sm"></i> <span>${escapeHtml(att.filename || "attachment")}</span>`;
      attRow.appendChild(chip);
    });
    wrapper.appendChild(attRow);
  }

  if (role === "user" && content) {
    attachUserActions(wrapper);
  } else if (role === "assistant" && content) {
    attachAssistantActions(wrapper, { content });
  }

  $("messages").append(wrapper);
  refreshIcons(wrapper);
  scrollToBottom(true);
  return body;
}

function updateRegenerateVisibility() {
  const allAssistant = document.querySelectorAll("#messages .message.assistant");
  allAssistant.forEach((msg, idx) => {
    const regenBtn = msg.querySelector('[data-action="regen"]');
    if (regenBtn) {
      regenBtn.classList.toggle("hidden", idx !== allAssistant.length - 1);
    }
  });
}

function attachUserActions(wrapper) {
  if (!wrapper || wrapper.querySelector(".message-actions")) return;
  const bar = document.createElement("div");
  bar.className = "message-actions";

  const copyBtn = document.createElement("button");
  copyBtn.type = "button";
  copyBtn.className = "msg-action-btn";
  copyBtn.title = "Copy prompt";
  copyBtn.innerHTML = '<i data-lucide="copy" class="lucide-sm"></i><span>Copy</span>';
  copyBtn.onclick = () => copyMessageText(wrapper.dataset.rawContent || "", copyBtn);

  const editBtn = document.createElement("button");
  editBtn.type = "button";
  editBtn.className = "msg-action-btn";
  editBtn.title = "Edit and resend prompt";
  editBtn.innerHTML = '<i data-lucide="edit-3" class="lucide-sm"></i><span>Edit</span>';
  editBtn.onclick = () => startInlineEdit(wrapper);

  bar.append(copyBtn, editBtn);
  wrapper.appendChild(bar);
  refreshIcons(bar);
}

function attachAssistantActions(wrapper, opts = {}) {
  if (!wrapper) return;
  if (typeof opts.content === "string") {
    wrapper.dataset.rawContent = opts.content;
  }
  const existing = wrapper.querySelector(".message-actions");
  if (existing) existing.remove();

  const rawText = wrapper.dataset.rawContent || "";
  if (!rawText.trim()) return;

  const bar = document.createElement("div");
  bar.className = "message-actions";

  const copyBtn = document.createElement("button");
  copyBtn.type = "button";
  copyBtn.className = "msg-action-btn";
  copyBtn.title = "Copy response text";
  copyBtn.innerHTML = '<i data-lucide="copy" class="lucide-sm"></i><span>Copy</span>';
  copyBtn.onclick = () => copyMessageText(wrapper.dataset.rawContent || "", copyBtn);

  const docxBtn = document.createElement("button");
  docxBtn.type = "button";
  docxBtn.className = "msg-action-btn";
  docxBtn.title = "Download formatted Word (.docx) draft";
  docxBtn.innerHTML = '<i data-lucide="file-text" class="lucide-sm"></i><span>DOCX</span>';
  docxBtn.onclick = () => exportMessageDocx(wrapper.dataset.rawContent || "", docxBtn);

  const printBtn = document.createElement("button");
  printBtn.type = "button";
  printBtn.className = "msg-action-btn";
  printBtn.title = "Print or Save as PDF";
  printBtn.innerHTML = '<i data-lucide="printer" class="lucide-sm"></i><span>Print / PDF</span>';
  printBtn.onclick = () => printMessageDraft(wrapper.dataset.rawContent || "");

  const regenBtn = document.createElement("button");
  regenBtn.type = "button";
  regenBtn.className = "msg-action-btn";
  regenBtn.dataset.action = "regen";
  regenBtn.title = "Regenerate this response";
  regenBtn.innerHTML = '<i data-lucide="rotate-cw" class="lucide-sm"></i><span>Regenerate</span>';
  regenBtn.onclick = () => regenerateFromMessage(wrapper);

  bar.append(copyBtn, docxBtn, printBtn, regenBtn);
  wrapper.appendChild(bar);
  refreshIcons(bar);
  updateRegenerateVisibility();
}

async function copyMessageText(text, btn) {
  try {
    if (navigator.clipboard && navigator.clipboard.writeText) {
      await navigator.clipboard.writeText(text);
    } else {
      const ta = document.createElement("textarea");
      ta.value = text;
      ta.style.position = "fixed";
      ta.style.opacity = "0";
      document.body.appendChild(ta);
      ta.select();
      document.execCommand("copy");
      ta.remove();
    }
    if (btn) {
      const orig = btn.innerHTML;
      btn.classList.add("copied");
      btn.innerHTML = '<i data-lucide="check" class="lucide-sm"></i><span>Copied</span>';
      refreshIcons(btn);
      setTimeout(() => {
        btn.classList.remove("copied");
        btn.innerHTML = orig;
        refreshIcons(btn);
      }, 1800);
    }
  } catch (err) {
    alert(`Could not copy text: ${err.message}`);
  }
}

async function exportMessageDocx(content, btn) {
  if (!state.conversationId || !content.trim()) return;
  const orig = btn ? btn.innerHTML : "";
  if (btn) {
    btn.disabled = true;
    btn.innerHTML = '<i data-lucide="loader-2" class="lucide-sm"></i><span>Exporting…</span>';
    refreshIcons(btn);
  }
  try {
    const res = await api(`/conversations/${state.conversationId}/export-docx`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        title: state.conversationTitle || "CourtFlow Draft",
        content,
      }),
    });
    const blob = await res.blob();
    const disp = res.headers.get("Content-Disposition") || "";
    const match = /filename="([^"]+)"/.exec(disp);
    const filename = match ? match[1] : "courtflow_draft.docx";
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  } catch (err) {
    alert(`Could not export DOCX: ${err.message}`);
  } finally {
    if (btn) {
      btn.disabled = false;
      btn.innerHTML = orig;
      refreshIcons(btn);
    }
  }
}

function printMessageDraft(content) {
  if (!content.trim()) return;
  const win = window.open("", "_blank", "width=880,height=720");
  if (!win) {
    alert("Popup blocked. Allow popups for this site to print or save as PDF.");
    return;
  }
  const officer = state.profile
    ? `${escapeHtml(state.profile.display_name)} (${escapeHtml(state.profile.designation)})`
    : "CourtFlow Officer";
  const section = escapeHtml(state.profile?.primary_section || "District Court");
  const title = escapeHtml(state.conversationTitle || "CourtFlow Working Draft");
  const today = new Date().toISOString().slice(0, 10);
  const rendered = renderMarkdown(content);

  win.document.write(`<!doctype html>
<html><head><meta charset="utf-8"><title>${title}</title>
<style>
  body { font-family: "Segoe UI", Arial, sans-serif; color: #111; max-width: 780px; margin: 36px auto; padding: 0 24px; line-height: 1.6; }
  .eyebrow { font-size: 11px; font-weight: 700; letter-spacing: 0.08em; color: #9b1c1c; margin-bottom: 6px; }
  h1.doc-title { font-size: 22px; margin: 0 0 6px; }
  .meta { font-size: 12px; color: #555; border-bottom: 1px solid #ccc; padding-bottom: 12px; margin-bottom: 20px; }
  table { width: 100%; border-collapse: collapse; margin: 14px 0; font-size: 13px; }
  th, td { border: 1px solid #999; padding: 6px 10px; text-align: left; }
  th { background: #f2f2f2; }
  blockquote { border-left: 3px solid #9b1c1c; margin: 12px 0; padding: 6px 12px; color: #333; background: #fafafa; }
  pre, code { font-family: Consolas, monospace; font-size: 12px; background: #f5f5f5; }
  pre { padding: 10px; border-radius: 4px; overflow-x: auto; }
  .footer { margin-top: 32px; padding-top: 10px; border-top: 1px solid #ddd; font-size: 11px; color: #666; }
  @media print { body { margin: 12mm; } }
</style></head>
<body>
  <div class="eyebrow">COURTFLOW AI — WORKING DRAFT (NOT AN OFFICIAL COURT RECORD)</div>
  <h1 class="doc-title">${title}</h1>
  <div class="meta">Prepared for: ${officer} &nbsp;|&nbsp; Section: ${section} &nbsp;|&nbsp; Date: ${today}</div>
  <div class="content">${rendered}</div>
  <div class="footer">Verify all citations, dates, and statutory provisions against original court records before official use.</div>
</body></html>`);
  win.document.close();
  win.focus();
  setTimeout(() => win.print(), 250);
}

function startInlineEdit(wrapper) {
  if (isSubmitting) return;
  const body = wrapper.querySelector(".message-body");
  const actions = wrapper.querySelector(".message-actions");
  if (!body || wrapper.querySelector(".msg-edit-box")) return;

  const original = wrapper.dataset.rawContent || "";
  body.classList.add("hidden");
  if (actions) actions.classList.add("hidden");

  const box = document.createElement("div");
  box.className = "msg-edit-box";
  const ta = document.createElement("textarea");
  ta.className = "msg-edit-textarea";
  ta.value = original;
  const btnRow = document.createElement("div");
  btnRow.className = "msg-edit-actions";

  const cancelBtn = document.createElement("button");
  cancelBtn.type = "button";
  cancelBtn.className = "btn-secondary";
  cancelBtn.textContent = "Cancel";

  const saveBtn = document.createElement("button");
  saveBtn.type = "button";
  saveBtn.className = "btn-primary";
  saveBtn.textContent = "Save & resend";

  const restore = () => {
    box.remove();
    body.classList.remove("hidden");
    if (actions) actions.classList.remove("hidden");
  };
  cancelBtn.onclick = restore;

  saveBtn.onclick = async () => {
    const edited = ta.value.trim();
    if (!edited) return;
    let preservedFileIds = [];
    try {
      preservedFileIds = JSON.parse(wrapper.dataset.fileIds || "[]");
    } catch {}
    const msgId = wrapper.dataset.messageId;
    if (msgId && state.conversationId) {
      try {
        await api(`/conversations/${state.conversationId}/messages/from/${msgId}`, {
          method: "DELETE",
        });
      } catch (err) {
        alert(`Could not replace message: ${err.message}`);
        return;
      }
    }
    // Remove this message and all messages after it from DOM
    let node = wrapper;
    while (node) {
      const next = node.nextSibling;
      node.remove();
      node = next;
    }
    $("message-input").value = edited;
    if (preservedFileIds.length > 0) {
      state.pendingFiles = preservedFileIds.map((fid) => ({
        id: fid,
        filename: "attached file",
      }));
      // Try to keep friendly names from attachment chips
      const chipNames = Array.from(wrapper.querySelectorAll(".msg-att-chip span")).map((s) => s.textContent);
      state.pendingFiles.forEach((f, idx) => {
        if (chipNames[idx]) f.filename = chipNames[idx];
      });
      renderChips();
    }
    autoResizeTextarea($("message-input"));
    $("composer").requestSubmit();
  };

  btnRow.append(cancelBtn, saveBtn);
  box.append(ta, btnRow);
  body.after(box);
  ta.focus();
  ta.setSelectionRange(ta.value.length, ta.value.length);
}

async function regenerateFromMessage(assistantWrapper) {
  if (isSubmitting || !state.conversationId) return;
  // Find immediately preceding user message
  let prev = assistantWrapper.previousElementSibling;
  while (prev && !prev.classList.contains("user")) {
    prev = prev.previousElementSibling;
  }
  if (!prev) return;

  const promptText = (prev.dataset.rawContent || "").trim();
  if (!promptText) return;

  let preservedFileIds = [];
  try {
    preservedFileIds = JSON.parse(prev.dataset.fileIds || "[]");
  } catch {}
  const chipNames = Array.from(prev.querySelectorAll(".msg-att-chip span")).map((s) => s.textContent);

  const userMsgId = prev.dataset.messageId;
  if (userMsgId) {
    try {
      await api(`/conversations/${state.conversationId}/messages/from/${userMsgId}`, {
        method: "DELETE",
      });
    } catch (err) {
      alert(`Could not regenerate: ${err.message}`);
      return;
    }
  }
  // Remove preceding user message and everything after it so resend stays clean
  let node = prev;
  while (node) {
    const next = node.nextSibling;
    node.remove();
    node = next;
  }
  $("message-input").value = promptText;
  if (preservedFileIds.length > 0) {
    state.pendingFiles = preservedFileIds.map((fid, idx) => ({
      id: fid,
      filename: chipNames[idx] || "attached file",
    }));
    renderChips();
  }
  autoResizeTextarea($("message-input"));
  $("composer").requestSubmit();
}

function setStopButtonVisible(visible) {
  const stopBtn = $("stop-generation-btn");
  if (!stopBtn) return;
  stopBtn.classList.toggle("hidden", !visible);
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
  const buttonsHtml = UNIFIED_STARTERS
    .map((text) => `<button type="button">${escapeHtml(text)}</button>`)
    .join("");
  container.innerHTML = `
    <div class="empty-state" id="empty-state">
      <p class="eyebrow">BEGIN WITH AN INSTRUCTION</p>
      <h2>The conversation is your workspace.</h2>
      <div class="suggestions">
        ${buttonsHtml}
      </div>
      <p class="suggestions-hint">Tip: Drag &amp; drop multiple PDF, DOCX, XLSX, or TXT files anywhere in this chat.</p>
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
async function uploadFilesToComposer(fileList) {
  const files = Array.from(fileList || []);
  if (files.length === 0) return;

  const allowedExt = [".txt", ".pdf", ".docx", ".xlsx"];
  const valid = [];
  const rejected = [];
  for (const file of files) {
    const lower = (file.name || "").toLowerCase();
    if (allowedExt.some((ext) => lower.endsWith(ext))) {
      valid.push(file);
    } else {
      rejected.push(file.name);
    }
  }
  if (rejected.length > 0) {
    alert(`Unsupported file type(s) skipped: ${rejected.join(", ")}. Allowed: PDF, DOCX, XLSX, TXT.`);
  }
  if (valid.length === 0) return;

  const failed = [];
  for (let i = 0; i < valid.length; i++) {
    const file = valid[i];
    const form = new FormData();
    form.append("file", file);
    if (state.currentCaseId) {
      form.append("case_id", state.currentCaseId);
    }
    $("file-status").textContent = valid.length > 1
      ? `Uploading ${i + 1} of ${valid.length}…`
      : "Uploading…";
    try {
      const uploaded = await (await api("/files/upload", { method: "POST", body: form })).json();
      if (!state.pendingFiles.some((f) => f.id === uploaded.id)) {
        state.pendingFiles.push(uploaded);
      }
      renderChips();
    } catch (err) {
      failed.push(`${file.name} (${err.message})`);
    }
  }
  $("file-status").textContent = failed.length > 0 ? `${failed.length} upload(s) failed.` : "";
  if (failed.length > 0) {
    alert(`Could not upload:\n- ${failed.join("\n- ")}`);
  }
}

$("file-input").onchange = async () => {
  try {
    await uploadFilesToComposer($("file-input").files);
  } finally {
    $("file-input").value = "";
  }
};

$("case-file-upload-input").onchange = async () => {
  const files = Array.from($("case-file-upload-input").files || []);
  if (files.length === 0 || !state.currentCaseId) return;
  const failed = [];
  try {
    for (const file of files) {
      const form = new FormData();
      form.append("file", file);
      form.append("case_id", state.currentCaseId);
      try {
        await api("/files/upload", { method: "POST", body: form });
      } catch (err) {
        failed.push(`${file.name} (${err.message})`);
      }
    }
    await openCaseWorkspace(state.currentCaseId);
    await loadAppData();
    if (failed.length > 0) {
      alert(`Some case uploads failed:\n- ${failed.join("\n- ")}`);
    }
  } finally {
    $("case-file-upload-input").value = "";
  }
};

// Drag-and-drop onto chat workspace
(function initChatDragAndDrop() {
  const chatView = $("chat-view");
  const overlay = $("drop-overlay");
  if (!chatView || !overlay) return;
  let dragDepth = 0;

  const hasFiles = (e) => e.dataTransfer && Array.from(e.dataTransfer.types || []).includes("Files");

  chatView.addEventListener("dragenter", (e) => {
    if (!hasFiles(e)) return;
    e.preventDefault();
    dragDepth += 1;
    overlay.classList.remove("hidden");
    refreshIcons(overlay);
  });

  chatView.addEventListener("dragover", (e) => {
    if (!hasFiles(e)) return;
    e.preventDefault();
    e.dataTransfer.dropEffect = "copy";
  });

  chatView.addEventListener("dragleave", (e) => {
    if (!hasFiles(e)) return;
    e.preventDefault();
    dragDepth = Math.max(0, dragDepth - 1);
    if (dragDepth === 0) overlay.classList.add("hidden");
  });

  chatView.addEventListener("drop", async (e) => {
    if (!hasFiles(e)) return;
    e.preventDefault();
    dragDepth = 0;
    overlay.classList.add("hidden");
    await uploadFilesToComposer(e.dataTransfer.files);
  });
})();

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
  if (typeof streamAbortedByUser !== "undefined") streamAbortedByUser = false;
  const abortCtrl = typeof AbortController !== "undefined" ? new AbortController() : null;
  if (typeof activeStreamAbortController !== "undefined") activeStreamAbortController = abortCtrl;
  if (typeof setStopButtonVisible === "function") setStopButtonVisible(true);

  const submittedFiles = [...state.pendingFiles];
  const submitBtn = $("composer").querySelector('button[type="submit"]');
  if (submitBtn) {
    submitBtn.disabled = true;
    submitBtn.innerHTML = '<i data-lucide="loader-2" class="lucide-sm"></i> Sending…';
    refreshIcons(submitBtn);
  }

  let assistant = null;
  let accumulatedText = "";
  let messageCitations = [];
  let messageDepts = [];
  let messageMeta = null;

  try {
    // If no active conversation, create one (independent if no case, or inside current case)
    if (!state.conversationId) {
      await createConversation(state.currentCaseId);
    }

    // Clear composer input immediately upon accepted submission
    $("message-input").value = "";
    autoResizeTextarea($("message-input"));

    const fileIds = state.pendingFiles.map((f) => f.id);
    const attachmentsMeta = state.pendingFiles.map((f) => ({ id: f.id, filename: f.filename }));
    state.pendingFiles = [];
    renderChips();
    $("file-status").textContent = "";

    const emptyState = $("empty-state");
    if (emptyState) emptyState.remove();

    const userBody = renderMessage("user", content, {
      fileIds,
      attachments: attachmentsMeta,
    });
    const userWrapper = userBody && userBody.closest ? userBody.closest(".message") : null;

    assistant = renderMessage("assistant", "");
    const assistantWrapper = assistant && assistant.closest ? assistant.closest(".message") : null;
    scrollToBottom(true);

    const fetchOpts = {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ content, file_ids: fileIds }),
    };
    if (abortCtrl) fetchOpts.signal = abortCtrl.signal;

    const response = await api(`/conversations/${state.conversationId}/messages`, fetchOpts);

    let followScroll = true;
    let completed = false;

    for await (const event of readChatEvents(response)) {
      followScroll = isNearBottom();
      if (event.type === "error") {
        throw new Error(event.message || "Could not generate a response. Please try again.");
      }
      if (event.type === "citations") {
        messageCitations = Array.isArray(event.citations) ? event.citations : [];
        messageDepts = Array.isArray(event.departments) ? event.departments : [];
      }
      if (event.type === "meta") {
        messageMeta = event;
        if (event.user_message_id && userWrapper) {
          userWrapper.dataset.messageId = event.user_message_id;
        }
        if (event.assistant_message_id && assistantWrapper) {
          assistantWrapper.dataset.messageId = event.assistant_message_id;
        }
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
      if (assistantWrapper && typeof attachAssistantActions === "function") {
        attachAssistantActions(assistantWrapper, { content: accumulatedText });
      }
    }
    if (messageCitations.length > 0 || messageDepts.length > 0 || messageMeta) {
      renderCitationBar(assistant, messageCitations, messageDepts, messageMeta);
    }
  } catch (err) {
    const wasStopped = (typeof streamAbortedByUser !== "undefined" && streamAbortedByUser)
      || (err && err.name === "AbortError");
    if (wasStopped) {
      const assistantWrapper = assistant && assistant.closest ? assistant.closest(".message") : null;
      if (assistant && !accumulatedText) {
        assistant.innerHTML = '<p class="muted"><em>Generation stopped.</em></p>';
      } else if (assistantWrapper && typeof document !== "undefined") {
        const note = document.createElement("div");
        note.className = "msg-stopped-note";
        note.textContent = "Generation stopped before completion.";
        assistantWrapper.appendChild(note);
        if (typeof attachAssistantActions === "function") {
          attachAssistantActions(assistantWrapper, { content: accumulatedText });
        }
      }
    } else {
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
    }
  } finally {
    isSubmitting = false;
    if (typeof activeStreamAbortController !== "undefined") activeStreamAbortController = null;
    if (typeof streamAbortedByUser !== "undefined") streamAbortedByUser = false;
    if (typeof setStopButtonVisible === "function") setStopButtonVisible(false);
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

const stopGenBtn = $("stop-generation-btn");
if (stopGenBtn) {
  stopGenBtn.onclick = () => {
    if (activeStreamAbortController) {
      streamAbortedByUser = true;
      activeStreamAbortController.abort();
    }
  };
}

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

// ==========================================================================
// COURTFLOW AI — CITATIONS BAR, AUTHENTICATED PDF SOURCE VIEWER & LEGAL LIBRARY
// ==========================================================================
function renderCitationBar(container, citations, departments, meta) {
  if (!container) return;
  const bar = document.createElement("div");
  bar.className = "rag-sources-bar";

  if (departments && departments.length > 0) {
    const dt = document.createElement("div");
    dt.className = "rag-sources-title";
    dt.textContent = "Documented Administrative Section";
    bar.appendChild(dt);

    const dl = document.createElement("div");
    dl.className = "rag-sources-list";
    departments.forEach((d) => {
      const chip = document.createElement("span");
      chip.className = "rag-source-chip";
      const label = document.createElement("span");
      label.textContent = d.section || "Court Section";
      chip.title = d.role || "";
      chip.appendChild(label);
      dl.appendChild(chip);
    });
    bar.appendChild(dl);
  }

  if (citations && citations.length > 0) {
    const title = document.createElement("div");
    title.className = "rag-sources-title";
    title.textContent = `Sources (${citations.length})`;
    bar.appendChild(title);

    const list = document.createElement("div");
    list.className = "rag-sources-list";
    citations.forEach((cit) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "rag-source-chip";
      const cid = document.createElement("span");
      cid.className = "rag-cid";
      cid.textContent = `[${cit.citation_id || "SRC"}]`;
      const name = document.createElement("span");
      name.className = "rag-chip-title";
      name.textContent = cit.title || cit.doc_id;
      const pg = document.createElement("span");
      pg.className = "rag-cid";
      pg.textContent = cit.page_label || "";
      btn.title = `${cit.title || ""} (${cit.page_label || ""}) — Click to verify source`;
      btn.appendChild(cid);
      btn.appendChild(name);
      if (cit.page_label) btn.appendChild(pg);
      btn.addEventListener("click", () => openSourceViewer(cit));
      list.appendChild(btn);
    });
    bar.appendChild(list);
  }

  if (meta) {
    const mline = document.createElement("div");
    mline.className = "rag-meta-line";
    const cv = meta.citation_validation;
    const validLabel = cv && cv.referenced && cv.referenced.length > 0
      ? `citations validated: ${cv.valid.length}/${cv.referenced.length}`
      : "";
    const modeLabel = meta.deterministic_fallback ? "direct source mode" : "";
    mline.textContent = [validLabel, modeLabel].filter(Boolean).join(" · ");
    if (mline.textContent) bar.appendChild(mline);
  }

  container.appendChild(bar);
}

function openSourceViewer(cit) {
  const modal = $("source-viewer-modal");
  if (!modal) return;
  $("sv-meta-label").textContent = `${cit.doc_id || ""} · ${cit.category || "Legal Source"} · ${cit.page_label || ""}`;
  $("sv-title").textContent = cit.title || cit.doc_id || "Source Document";
  $("sv-excerpt").textContent = cit.excerpt || "No excerpt available.";

  const pills = $("sv-pills");
  pills.innerHTML = "";
  [cit.provision, cit.jurisdiction, cit.current_status, cit.extraction_quality && `extraction: ${cit.extraction_quality}`]
    .filter(Boolean)
    .forEach((txt) => {
      const sp = document.createElement("span");
      sp.className = "pill pill-category";
      sp.textContent = txt;
      pills.appendChild(sp);
    });

  const pdfUrl = cit.pdf_url || `/knowledge/sources/${cit.doc_id}/pdf`;
  $("sv-pdf-frame").src = pdfUrl;
  $("sv-open-link").href = pdfUrl;
  modal.classList.remove("hidden");
  refreshIcons(modal);
}

function closeSourceViewer() {
  const modal = $("source-viewer-modal");
  if (!modal) return;
  modal.classList.add("hidden");
  const frame = $("sv-pdf-frame");
  if (frame) frame.src = "about:blank";
}

async function openLegalLibrary() {
  const modal = $("legal-library-modal");
  if (!modal) return;
  modal.classList.remove("hidden");
  refreshIcons(modal);
  try {
    const res = await api("/knowledge/stats");
    const st = await res.json();
    $("ll-stats").textContent = `${st.documents_approved || 0} APPROVED DOCS · ${(st.chunks_total || 0).toLocaleString()} CHUNKS · ${(st.pages_total || 0).toLocaleString()} PAGES · ${st.documents_quarantined || 0} QUARANTINED/OCR`;
  } catch (e) {
    $("ll-stats").textContent = "INTERNAL JUDI KNOWLEDGE REPOSITORY";
  }
  const input = $("ll-search-input");
  if (input) input.focus();
}

async function runLegalLibrarySearch() {
  const q = ($("ll-search-input")?.value || "").trim();
  const box = $("ll-results");
  if (!box) return;
  box.innerHTML = "";
  if (!q) return;
  try {
    const res = await api(`/knowledge/search?q=${encodeURIComponent(q)}&top_k=8`);
    const data = await res.json();
    if (!data.results || data.results.length === 0) {
      const empty = document.createElement("div");
      empty.className = "ll-item-excerpt";
      empty.textContent = "No matching authorized passages found in the internal JUDI repository.";
      box.appendChild(empty);
      return;
    }
    const meta = document.createElement("div");
    meta.className = "rag-meta-line";
    meta.textContent = `${data.results.length} result${data.results.length === 1 ? "" : "s"}`;
    box.appendChild(meta);

    data.results.forEach((cit) => {
      const item = document.createElement("div");
      item.className = "ll-item";
      const t = document.createElement("div");
      t.className = "ll-item-title";
      t.textContent = cit.title || cit.doc_id;
      const m = document.createElement("div");
      m.className = "ll-item-meta";
      m.textContent = `${cit.doc_id} · ${cit.provision || cit.category} · ${cit.page_label || ""} · ${cit.current_status || ""}`;
      const ex = document.createElement("div");
      ex.className = "ll-item-excerpt";
      ex.textContent = cit.excerpt || "";
      item.appendChild(t);
      item.appendChild(m);
      item.appendChild(ex);
      item.addEventListener("click", () => {
        $("legal-library-modal").classList.add("hidden");
        openSourceViewer(cit);
      });
      box.appendChild(item);
    });
  } catch (err) {
    const e = document.createElement("div");
    e.className = "ll-item-excerpt";
    e.textContent = `Search failed: ${err.message}`;
    box.appendChild(e);
  }
}

document.addEventListener("DOMContentLoaded", () => {
  $("sv-close")?.addEventListener("click", closeSourceViewer);
  $("sv-done-btn")?.addEventListener("click", closeSourceViewer);
  $("open-legal-library")?.addEventListener("click", openLegalLibrary);
  $("ll-close")?.addEventListener("click", () => $("legal-library-modal")?.classList.add("hidden"));
  $("ll-done-btn")?.addEventListener("click", () => $("legal-library-modal")?.classList.add("hidden"));
  $("ll-search-btn")?.addEventListener("click", runLegalLibrarySearch);
  $("ll-search-input")?.addEventListener("keydown", (e) => {
    if (e.key === "Enter") {
      e.preventDefault();
      runLegalLibrarySearch();
    }
  });
});

// ==========================================================================
// AUTH MODE TABS, SIGNUP & GOOGLE OAUTH STATUS HANDLING
// ==========================================================================
function setAuthMode(mode) {
  const isSignup = mode === "signup";
  $("tab-signin")?.classList.toggle("active", !isSignup);
  $("tab-signup")?.classList.toggle("active", isSignup);
  $("tab-signin")?.setAttribute("aria-selected", String(!isSignup));
  $("tab-signup")?.setAttribute("aria-selected", String(isSignup));
  $("signin-panel")?.classList.toggle("hidden", isSignup);
  $("signup-panel")?.classList.toggle("hidden", !isSignup);
  if ($("login-error")) $("login-error").textContent = "";
  if ($("signup-error")) $("signup-error").textContent = "";
}

async function enterWorkspaceAfterAuth() {
  $("login-view").classList.add("hidden");
  $("workspace-view").classList.remove("hidden");
  await loadProfile();
  await loadAppData();
  const lastConvId = localStorage.getItem("courtflow_active_conv_id");
  if (lastConvId && state.conversations.some((c) => c.id === lastConvId)) {
    await openConversation(lastConvId);
  } else {
    showEmptyState();
  }
  refreshIcons();
}

document.addEventListener("DOMContentLoaded", () => {
  $("tab-signin")?.addEventListener("click", () => setAuthMode("signin"));
  $("tab-signup")?.addEventListener("click", () => setAuthMode("signup"));
  $("switch-to-signup")?.addEventListener("click", () => setAuthMode("signup"));
  $("switch-to-signin")?.addEventListener("click", () => setAuthMode("signin"));

  // Check URL auth_error query param (e.g. from Google OAuth callback)
  const params = new URLSearchParams(window.location.search);
  const authError = params.get("auth_error");
  if (authError) {
    const messages = {
      google_not_configured: "Google Sign-In is not configured yet. Add GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET in .env and restart the server.",
      google_cancelled: "Google Sign-In was cancelled.",
      google_state_invalid: "Google Sign-In session expired. Please try again.",
      google_failed: "Google Sign-In failed. Please try again or use Email & Password.",
    };
    const msg = messages[authError] || "Authentication could not be completed.";
    if ($("login-error")) $("login-error").textContent = msg;
    if ($("signup-error")) $("signup-error").textContent = msg;
    window.history.replaceState({}, document.title, window.location.pathname);
  }

  $("signup-form")?.addEventListener("submit", async (event) => {
    event.preventDefault();
    $("signup-error").textContent = "";
    try {
      const res = await fetch("/auth/signup", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          full_name: $("signup-name").value.trim(),
          email: $("signup-email").value.trim(),
          password: $("signup-password").value,
          designation: $("signup-designation").value,
          primary_section: $("signup-section").value,
          court_unit: $("signup-court").value.trim(),
        }),
      });
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        const detail = typeof err.detail === "string" ? err.detail : "Could not create account. Check all fields.";
        $("signup-error").textContent = detail;
        return;
      }
      await enterWorkspaceAfterAuth();
    } catch {
      $("signup-error").textContent = "Could not connect to server. Please try again.";
    }
  });
});
