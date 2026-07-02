// ===================================================================
// Единый инбокс — мобильный фронтенд (обычный сайт + Telegram Mini App)
// ===================================================================

const API = "/api";

const THEMES = {
  bw:    { name: "Чёрно-белая", bg:"#0f1012", card:"#1a1b1e", card2:"#222327", fg:"#f3f3f3", muted:"#9a9ca3", border:"#2c2d31", accent:"#ffffff", accentFg:"#0f1012", bubbleIn:"#26272d", bubbleOut:"#f3f3f3", bubbleOutFg:"#0f1012" },
  dark:  { name: "Тёмная",      bg:"#0f1012", card:"#1a1b1e", card2:"#222327", fg:"#f3f3f3", muted:"#9a9ca3", border:"#2c2d31", accent:"#5b8cff", accentFg:"#ffffff", bubbleIn:"#26272d", bubbleOut:"#5b8cff", bubbleOutFg:"#ffffff" },
  slate: { name: "Серо-синяя",  bg:"#11151b", card:"#1b212b", card2:"#232a35", fg:"#eef1f5", muted:"#8b97a8", border:"#2c3540", accent:"#5d8fc2", accentFg:"#ffffff", bubbleIn:"#232a35", bubbleOut:"#5d8fc2", bubbleOutFg:"#ffffff" },
  sand:  { name: "Тёплая бежевая", bg:"#1a1611", card:"#241f18", card2:"#2c261d", fg:"#f3ece0", muted:"#a89a85", border:"#372f24", accent:"#c79a5f", accentFg:"#1a1611", bubbleIn:"#2c261d", bubbleOut:"#c79a5f", bubbleOutFg:"#1a1611" },
  mint:  { name: "Мятная",      bg:"#101713", card:"#19221c", card2:"#212c24", fg:"#eaf5ee", muted:"#8fae9b", border:"#2a3a30", accent:"#3fae7e", accentFg:"#ffffff", bubbleIn:"#212c24", bubbleOut:"#3fae7e", bubbleOutFg:"#ffffff" },
};

const state = {
  tab: "dialogs",
  dialogs: [],
  accounts: [],
  platforms: {},
  openConv: null,
  convMessages: [],
  convLastSignature: "",
  editingAccount: null,
  editingMessage: null,
};

const $ = (sel) => document.querySelector(sel);
const $$ = (sel) => Array.from(document.querySelectorAll(sel));

function applyTheme(key) {
  const t = THEMES[key] || THEMES.dark;
  const root = document.documentElement.style;
  root.setProperty("--bg", t.bg);
  root.setProperty("--card", t.card);
  root.setProperty("--card2", t.card2);
  root.setProperty("--fg", t.fg);
  root.setProperty("--muted", t.muted);
  root.setProperty("--border", t.border);
  root.setProperty("--accent", t.accent);
  root.setProperty("--accent-fg", t.accentFg);
  root.setProperty("--bubble-in", t.bubbleIn);
  root.setProperty("--bubble-out", t.bubbleOut);
  root.setProperty("--bubble-out-fg", t.bubbleOutFg);
  localStorage.setItem("inbox_theme", key);
}

function currentTheme() {
  return localStorage.getItem("inbox_theme") || "dark";
}

function escapeHtml(s) {
  return (s || "").replace(/[&<>"']/g, (c) => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
}

function timeStr(ts) {
  if (!ts) return "";
  const d = new Date(ts * 1000);
  const pad = (n) => String(n).padStart(2, "0");
  return `${pad(d.getDate())}.${pad(d.getMonth()+1)} ${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

function toast(msg) {
  const el = $("#toast");
  el.textContent = msg;
  el.classList.add("show");
  setTimeout(() => el.classList.remove("show"), 2200);
}

async function api(path, opts = {}) {
  const resp = await fetch(API + path, {
    headers: opts.body instanceof FormData ? {} : { "Content-Type": "application/json" },
    ...opts,
  });
  if (!resp.ok) {
    let detail = resp.statusText;
    try { detail = (await resp.json()).detail || detail; } catch (_) {}
    throw new Error(detail);
  }
  const ct = resp.headers.get("content-type") || "";
  return ct.includes("application/json") ? resp.json() : null;
}

let audioCtx = null;
function playClick() {
  try {
    audioCtx = audioCtx || new (window.AudioContext || window.webkitAudioContext)();
    const osc = audioCtx.createOscillator();
    const gain = audioCtx.createGain();
    osc.frequency.value = 1150;
    osc.type = "sine";
    gain.gain.setValueAtTime(0.18, audioCtx.currentTime);
    gain.gain.exponentialRampToValueAtTime(0.001, audioCtx.currentTime + 0.1);
    osc.connect(gain).connect(audioCtx.destination);
    osc.start();
    osc.stop(audioCtx.currentTime + 0.1);
  } catch (_) { /* звук недоступен — не критично */ }
}

function switchTab(tab) {
  state.tab = tab;
  $$(".tab").forEach((el) => el.classList.toggle("active", el.dataset.tab === tab));
  render();
}

function renderDialogsTab() {
  const unreadCount = state.dialogs.filter((d) => d.unread).length;
  const stats = `
    <div class="grid">
      <div class="stat"><div class="num">${state.dialogs.length}</div><div class="lbl">Диалогов</div></div>
      <div class="stat"><div class="num">${unreadCount}</div><div class="lbl">Непрочитано</div></div>
      <div class="stat"><div class="num">${state.accounts.length}</div><div class="lbl">Аккаунтов</div></div>
    </div>`;

  const rows = state.dialogs.length
    ? state.dialogs.map(dialogRowHtml).join("")
    : `<div class="empty">Сообщений пока нет.<br>Добавьте аккаунт на вкладке «Аккаунты».</div>`;

  return `
    ${stats}
    <div class="section">
      <div class="card">
        <div class="card-header">
          <h2>Диалоги</h2>
          <div class="btn-row">
            <button class="btn" id="btnMarkAllRead">✔ Прочитать всё</button>
            <button class="btn" id="btnRefresh">🔄</button>
          </div>
        </div>
        ${rows}
      </div>
    </div>`;
}

function dialogRowHtml(d) {
  let preview = d.last_text || "";
  if (d.last_kind === "image" && !preview) preview = "📷 Изображение";
  if (d.last_direction === "out") preview = "Вы: " + preview;
  const initial = (d.peer_name || "?").trim().charAt(0).toUpperCase() || "?";
  return `
    <div class="dialog-row" data-account="${d.account_id}" data-chat="${escapeHtml(d.chat_id)}">
      <div class="avatar">${initial}</div>
      <div class="dialog-info">
        <div class="dialog-top">
          <div class="dialog-peer">${escapeHtml(d.peer_name || "—")}${d.unread ? '<span class="badge">❗</span>' : ""}</div>
          <div class="dialog-time">${timeStr(d.last_ts)}</div>
        </div>
        <div class="dialog-bottom">
          <div class="dialog-text">${escapeHtml(preview)}</div>
          <div class="dialog-meta">${escapeHtml(d.platform_label)} · ${escapeHtml(d.account_name)}</div>
        </div>
      </div>
    </div>`;
}

function renderAccountsTab() {
  const rows = state.accounts.length
    ? state.accounts.map(accountRowHtml).join("")
    : `<div class="empty">Аккаунтов пока нет — добавьте первый.</div>`;

  const swatches = Object.keys(THEMES).map((key) => {
    const t = THEMES[key];
    const active = currentTheme() === key ? "active" : "";
    return `<div class="swatch ${active}" data-theme="${key}" style="background:${t.accent}" title="${t.name}"></div>`;
  }).join("");

  return `
    <div class="section" style="padding-top:14px;">
      <div class="card">
        <div class="card-header">
          <h2>Аккаунты</h2>
          <button class="btn accent" id="btnAddAccount">+ Добавить</button>
        </div>
        ${rows}
      </div>

      <div class="card">
        <div class="card-header"><h2>Оформление</h2></div>
        <div class="swatches">${swatches}</div>
      </div>

      <div class="card">
        <div class="card-header"><h2>О платформах</h2></div>
        <div class="note" style="margin:0 12px 12px;">
          VK / Avito / Telegram работают полностью: приём, ответы, картинки, правка и
          удаление своих сообщений (Avito — без правки/удаления, это ограничение их API).
          WhatsApp, MAX и Сайт можно добавить заранее — карточка покажет, что нужно для запуска.
        </div>
      </div>
    </div>`;
}

function accountRowHtml(a) {
  const label = (state.platforms[a.platform] || {}).label || a.platform;
  return `
    <div class="account-row" data-id="${a.id}">
      <div class="avatar">${label.charAt(0)}</div>
      <div class="account-info">
        <div class="account-name">${escapeHtml(a.name)} · ${escapeHtml(label)}</div>
        <div class="account-status">${escapeHtml(a.status || "")}</div>
      </div>
      <button class="icon-btn" data-action="edit-account" data-id="${a.id}">✏️</button>
      <button class="icon-btn" data-action="delete-account" data-id="${a.id}">🗑</button>
    </div>`;
}

function render() {
  $("#main").innerHTML = state.tab === "dialogs" ? renderDialogsTab() : renderAccountsTab();
  bindMainEvents();
}

function bindMainEvents() {
  if (state.tab === "dialogs") {
    $$(".dialog-row").forEach((row) => {
      row.addEventListener("click", () => openConversation(row.dataset.account, row.dataset.chat));
      let pressTimer;
      row.addEventListener("touchstart", () => { pressTimer = setTimeout(() => confirmDeleteDialog(row.dataset.account, row.dataset.chat), 550); });
      row.addEventListener("touchend", () => clearTimeout(pressTimer));
    });
    $("#btnMarkAllRead").addEventListener("click", markAllRead);
    $("#btnRefresh").addEventListener("click", loadDialogs);
  } else {
    $("#btnAddAccount").addEventListener("click", () => openAccountModal(null));
    $$('[data-action="edit-account"]').forEach((b) => b.addEventListener("click", () => openAccountModal(b.dataset.id)));
    $$('[data-action="delete-account"]').forEach((b) => b.addEventListener("click", () => deleteAccount(b.dataset.id)));
    $$(".swatch").forEach((s) => s.addEventListener("click", () => { applyTheme(s.dataset.theme); render(); }));
  }
}

async function loadPlatforms() {
  state.platforms = await api("/platforms");
}

async function loadAccounts() {
  state.accounts = await api("/accounts");
  if (state.tab === "accounts") render();
}

async function loadDialogs() {
  const prevUnread = new Set(state.dialogs.filter((d) => d.unread).map((d) => d.account_id + "::" + d.chat_id));
  const fresh = await api("/dialogs");
  const newUnread = fresh.some((d) => d.unread && !prevUnread.has(d.account_id + "::" + d.chat_id));
  state.dialogs = fresh;
  if (state.tab === "dialogs") render();
  if (newUnread) playClick();
}

async function markAllRead() {
  await api("/dialogs/mark_all_read", { method: "POST" });
  toast("Все диалоги отмечены прочитанными");
  loadDialogs();
}

function confirmDeleteDialog(accountId, chatId) {
  if (!confirm("Удалить этот чат из истории приложения?")) return;
  api(`/dialogs/${accountId}/${encodeURIComponent(chatId)}`, { method: "DELETE" }).then(() => {
    toast("Чат удалён");
    loadDialogs();
  });
}

async function openConversation(accountId, chatId) {
  const dialog = state.dialogs.find((d) => d.account_id === accountId && d.chat_id === chatId);
  if (!dialog) return;
  state.openConv = dialog;
  $("#convName").textContent = dialog.peer_name || "—";
  $("#convSub").textContent = `${dialog.platform_label} · ${dialog.account_name}`;
  $("#conv").classList.add("open");
  state.convLastSignature = "";
  await api(`/dialogs/${accountId}/${encodeURIComponent(chatId)}/mark_read`, { method: "POST" });
  await loadConversation();
  loadDialogs();
}

function closeConversation() {
  $("#conv").classList.remove("open");
  state.openConv = null;
}

async function loadConversation() {
  if (!state.openConv) return;
  const { account_id, chat_id } = state.openConv;
  const rows = await api(`/dialogs/${account_id}/${encodeURIComponent(chat_id)}/messages`);
  const signature = JSON.stringify(rows.map((r) => [r.id, r.text, r.edited]));
  if (signature === state.convLastSignature) return;
  state.convLastSignature = signature;
  state.convMessages = rows;
  renderConversation();
}

function renderConversation() {
  const box = $("#convMessages");
  const wasAtBottom = box.scrollTop + box.clientHeight >= box.scrollHeight - 40;
  box.innerHTML = state.convMessages.map(messageBubbleHtml).join("");
  bindConvEvents();
  if (wasAtBottom || state.convLastSignature === "") {
    box.scrollTop = box.scrollHeight;
  }
}

function messageBubbleHtml(m) {
  const out = m.direction === "out";
  const who = out ? "Вы" : (state.openConv ? state.openConv.peer_name : m.author);
  const editedMark = m.edited ? " (изменено)" : "";
  let body = "";
  if (m.kind === "image" && m.media_url) {
    body += `<img src="${m.media_url}" alt="изображение">`;
    if (m.text) body += `<div style="margin-top:4px;">${escapeHtml(m.text)}</div>`;
  } else {
    body = escapeHtml(m.text || "");
  }
  let actions = "";
  if (out) {
    const editIcon = m.kind === "text" ? `<span data-action="edit" data-id="${m.id}" data-native="${m.native_id || ""}">✏</span>` : "";
    actions = `<div class="bubble-actions">${editIcon}<span data-action="delete" data-id="${m.id}" data-native="${m.native_id || ""}">🗑</span></div>`;
  }
  return `
    <div class="bubble-row ${out ? "out" : "in"}">
      <div class="bubble">
        <div class="meta">${escapeHtml(who)} · ${timeStr(m.ts)}${editedMark}</div>
        ${body}
        ${actions}
      </div>
    </div>`;
}

function bindConvEvents() {
  $$('[data-action="edit"]').forEach((el) => el.addEventListener("click", () => openEditModal(el.dataset.id, el.dataset.native)));
  $$('[data-action="delete"]').forEach((el) => el.addEventListener("click", () => deleteMessage(el.dataset.id, el.dataset.native)));
}

async function sendReplyText() {
  const ta = $("#replyText");
  const text = ta.value.trim();
  if (!text || !state.openConv) return;
  const { account_id, chat_id } = state.openConv;
  ta.value = "";
  ta.style.height = "auto";
  try {
    await api(`/dialogs/${account_id}/${encodeURIComponent(chat_id)}/send_text`, {
      method: "POST", body: JSON.stringify({ text }),
    });
    await loadConversation();
    loadDialogs();
  } catch (e) {
    toast("Ошибка отправки: " + e.message);
  }
}

async function sendReplyImage(file) {
  if (!file || !state.openConv) return;
  const { account_id, chat_id } = state.openConv;
  const caption = $("#replyText").value.trim();
  const fd = new FormData();
  fd.append("file", file);
  fd.append("caption", caption);
  try {
    await api(`/dialogs/${account_id}/${encodeURIComponent(chat_id)}/send_image`, { method: "POST", body: fd });
    $("#replyText").value = "";
    await loadConversation();
    loadDialogs();
  } catch (e) {
    toast("Ошибка отправки изображения: " + e.message);
  }
}

function openEditModal(msgId, nativeId) {
  const msg = state.convMessages.find((m) => m.id === msgId);
  if (!msg) return;
  state.editingMessage = { msg_id: msgId, native_id: nativeId };
  $("#editText").value = msg.text || "";
  $("#editModalBg").classList.add("open");
}

async function saveEditedMessage() {
  if (!state.editingMessage || !state.openConv) return;
  const text = $("#editText").value.trim();
  if (!text) return;
  const { account_id, chat_id } = state.openConv;
  const { msg_id, native_id } = state.editingMessage;
  try {
    await api(`/messages/${account_id}/${encodeURIComponent(chat_id)}/${encodeURIComponent(native_id)}?msg_id=${msg_id}`, {
      method: "PUT", body: JSON.stringify({ text }),
    });
    $("#editModalBg").classList.remove("open");
    await loadConversation();
    loadDialogs();
  } catch (e) {
    toast("Не удалось изменить: " + e.message);
  }
}

async function deleteMessage(msgId, nativeId) {
  if (!state.openConv) return;
  if (!confirm("Удалить это сообщение?")) return;
  const { account_id, chat_id } = state.openConv;
  try {
    await api(`/messages/${account_id}/${encodeURIComponent(chat_id)}/${encodeURIComponent(nativeId)}?msg_id=${msgId}`, { method: "DELETE" });
  } catch (e) {
    if (confirm(`${e.message}\n\nУдалить только из истории в приложении?`)) {
      await api(`/messages/${account_id}/${encodeURIComponent(chat_id)}/${encodeURIComponent(nativeId)}?msg_id=${msgId}&local_only=true`, { method: "DELETE" });
    } else {
      return;
    }
  }
  await loadConversation();
  loadDialogs();
}

function openAccountModal(accountId) {
  state.editingAccount = accountId ? state.accounts.find((a) => a.id === accountId) : null;
  $("#accountModalTitle").textContent = state.editingAccount ? "Изменить аккаунт" : "Добавить аккаунт";

  const select = $("#platformSelect");
  select.innerHTML = Object.entries(state.platforms).map(([key, info]) => `<option value="${key}">${info.label}</option>`).join("");
  select.value = state.editingAccount ? state.editingAccount.platform : Object.keys(state.platforms)[0];
  select.disabled = !!state.editingAccount;

  $("#accountName").value = state.editingAccount ? state.editingAccount.name : "";
  rebuildDynamicFields();
  $("#accountModalBg").classList.add("open");
}

function rebuildDynamicFields() {
  const platformKey = $("#platformSelect").value;
  const info = state.platforms[platformKey] || { fields: [] };
  const container = $("#dynamicFields");
  const existingCreds = state.editingAccount && state.editingAccount.platform === platformKey ? state.editingAccount.credentials : {};

  container.innerHTML = info.fields.map(([key, label, secret]) => `
    <div class="field">
      <label>${escapeHtml(label)}</label>
      <input type="${secret ? "password" : "text"}" data-field="${key}" value="${escapeHtml(existingCreds[key] || "")}">
    </div>`).join("");

  const noteEl = $("#platformNote");
  if (!info.implemented) {
    noteEl.style.display = "block";
    noteEl.textContent = "⚠ " + (info.note || "пока не подключено");
  } else {
    noteEl.style.display = "none";
  }
}

async function saveAccount() {
  const platform = $("#platformSelect").value;
  const name = $("#accountName").value.trim();
  if (!name) { toast("Введите название аккаунта"); return; }

  const credentials = {};
  for (const input of $$('#dynamicFields [data-field]')) {
    const v = input.value.trim();
    if (!v) { toast("Заполните все поля"); return; }
    credentials[input.dataset.field] = v;
  }

  try {
    if (state.editingAccount) {
      await api(`/accounts/${state.editingAccount.id}`, { method: "PUT", body: JSON.stringify({ platform, name, credentials }) });
      toast("Аккаунт обновлён");
    } else {
      await api("/accounts", { method: "POST", body: JSON.stringify({ platform, name, credentials }) });
      toast("Аккаунт добавлен");
    }
    $("#accountModalBg").classList.remove("open");
    await loadAccounts();
  } catch (e) {
    toast("Ошибка: " + e.message);
  }
}

async function deleteAccount(id) {
  if (!confirm("Удалить аккаунт и всю его историю сообщений?")) return;
  await api(`/accounts/${id}`, { method: "DELETE" });
  toast("Аккаунт удалён");
  await loadAccounts();
  await loadDialogs();
}

function bindStaticEvents() {
  $$(".tab").forEach((el) => el.addEventListener("click", () => switchTab(el.dataset.tab)));

  $("#convBack").addEventListener("click", closeConversation);
  $("#convDelete").addEventListener("click", () => {
    if (!state.openConv) return;
    confirmDeleteDialog(state.openConv.account_id, state.openConv.chat_id);
    closeConversation();
  });

  const replyText = $("#replyText");
  replyText.addEventListener("input", () => { replyText.style.height = "auto"; replyText.style.height = replyText.scrollHeight + "px"; });
  replyText.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); sendReplyText(); }
  });
  $("#sendBtn").addEventListener("click", sendReplyText);

  $("#attachBtn").addEventListener("click", () => $("#fileInput").click());
  $("#fileInput").addEventListener("change", (e) => { if (e.target.files[0]) sendReplyImage(e.target.files[0]); e.target.value = ""; });

  $("#platformSelect").addEventListener("change", rebuildDynamicFields);
  $("#accountCancel").addEventListener("click", () => $("#accountModalBg").classList.remove("open"));
  $("#accountSave").addEventListener("click", saveAccount);

  $("#editCancel").addEventListener("click", () => $("#editModalBg").classList.remove("open"));
  $("#editSave").addEventListener("click", saveEditedMessage);
}

async function init() {
  if (window.Telegram && window.Telegram.WebApp) {
    const tg = window.Telegram.WebApp;
    tg.ready();
    tg.expand();
  }

  applyTheme(currentTheme());
  bindStaticEvents();
  render();

  await loadPlatforms();
  await loadAccounts();
  await loadDialogs();
  render();

  setInterval(loadDialogs, 4000);
  setInterval(() => { if (state.openConv) loadConversation(); }, 2500);
}

init();
