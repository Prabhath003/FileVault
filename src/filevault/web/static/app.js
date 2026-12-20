import { h, fmtBytes, fmtDate, saveBlob, filenameFrom, readError, toast, copyText } from "./lib.js";

const PAGE_SIZE = 50;
const $ = (id) => document.getElementById(id);

const state = {
  access: null,
  user: null,
  view: "files",      // "files" | "trash"
  folder: "/",
  query: "",
  offset: 0,
};

// ----------------------------------------------------------------------------- API client
const refreshStore = {
  get: () => sessionStorage.getItem("fv_refresh"),
  set: (token) => (token ? sessionStorage.setItem("fv_refresh", token) : sessionStorage.removeItem("fv_refresh")),
};

let refreshing = null; // refresh tokens are single use: share one in-flight refresh between callers
function refreshSession() {
  if (!refreshing) {
    refreshing = (async () => {
      const token = refreshStore.get();
      if (!token) return false;
      const res = await fetch("/api/v1/auth/refresh", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ refresh_token: token }),
      });
      if (!res.ok) { state.access = null; refreshStore.set(null); return false; }
      setTokens(await res.json());
      return true;
    })().finally(() => { refreshing = null; });
  }
  return refreshing;
}

function setTokens(pair) {
  state.access = pair.access_token;
  refreshStore.set(pair.refresh_token);
}

async function api(path, { method = "GET", json, form, retry = true } = {}) {
  const headers = {};
  if (state.access) headers.Authorization = `Bearer ${state.access}`;
  let body;
  if (json !== undefined) { headers["Content-Type"] = "application/json"; body = JSON.stringify(json); }
  if (form) body = form;
  const res = await fetch(`/api/v1${path}`, { method, headers, body });
  if (res.status === 401 && retry && !path.startsWith("/auth/") && (await refreshSession())) {
    return api(path, { method, json, form, retry: false });
  }
  if (!res.ok) {
    if (res.status === 401) showAuth();
    throw await readError(res);
  }
  return res;
}
const apiJson = async (path, opts) => (await api(path, opts)).json();

function xhrUpload(path, method, file, fields, onProgress, retry = true) {
  return new Promise((resolve, reject) => {
    const form = new FormData();
    for (const [k, v] of Object.entries(fields)) form.append(k, v);
    form.append("file", file);
    const xhr = new XMLHttpRequest();
    xhr.open(method, `/api/v1${path}`);
    xhr.setRequestHeader("Authorization", `Bearer ${state.access}`);
    xhr.upload.onprogress = (e) => e.lengthComputable && onProgress(e.loaded / e.total);
    xhr.onerror = () => reject(new Error("Network error"));
    xhr.onload = async () => {
      if (xhr.status === 401 && retry && (await refreshSession())) {
        return resolve(xhrUpload(path, method, file, fields, onProgress, false));
      }
      let body = {};
      try { body = JSON.parse(xhr.responseText); } catch { /* non-JSON error */ }
      if (xhr.status >= 200 && xhr.status < 300) resolve(body);
      else reject(new Error(body.error?.message || `Upload failed (${xhr.status})`));
    };
    xhr.send(form);
  });
}

// ----------------------------------------------------------------------------- auth screen
let authMode = "login";
function setAuthMode(mode) {
  authMode = mode;
  $("tab-login").setAttribute("aria-selected", String(mode === "login"));
  $("tab-register").setAttribute("aria-selected", String(mode === "register"));
  $("auth-submit").textContent = mode === "login" ? "Sign in" : "Create account";
  $("auth-hint").hidden = mode !== "register";
  $("password").autocomplete = mode === "login" ? "current-password" : "new-password";
  $("auth-error").textContent = "";
}

function showAuth() {
  state.access = null; state.user = null;
  $("app").hidden = true;
  $("auth").hidden = false;
}

async function submitAuth(event) {
  event.preventDefault();
  const email = $("email").value.trim();
  const password = $("password").value;
  $("auth-error").textContent = "";
  $("auth-submit").disabled = true;
  try {
    const post = async (path, payload) => {
      const res = await fetch(`/api/v1/auth/${path}`, {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload),
      });
      if (!res.ok) throw await readError(res);
      return res.json();
    };
    if (authMode === "register") await post("register", { email, password });
    setTokens(await post("login", { email, password }));
    $("password").value = "";
    await enterApp();
  } catch (err) {
    $("auth-error").textContent = err.message;
  } finally {
    $("auth-submit").disabled = false;
  }
}

async function enterApp() {
  state.user = await apiJson("/auth/me");
  $("auth").hidden = true;
  $("app").hidden = false;
  $("user-email").textContent = state.user.email;
  renderQuota();
  await load();
}

function renderQuota() {
  const { used_bytes: used, quota_bytes: quota } = state.user;
  $("quota-text").textContent = `${fmtBytes(used)} of ${fmtBytes(quota)}`;
  $("quota-bar").value = quota ? Math.min(100, (used / quota) * 100) : 0;
}

async function refreshUser() {
  state.user = await apiJson("/auth/me");
  renderQuota();
}

// ----------------------------------------------------------------------------- listing
// Several things can trigger a reload (typing, uploads, tab switches) and responses can arrive out
// of order. Only the most recent request may render, so an older, slower one never paints a stale list.
let loadSeq = 0;
async function load() {
  const seq = ++loadSeq;
  const params = new URLSearchParams({ limit: PAGE_SIZE, offset: state.offset });
  if (state.view === "trash") params.set("trashed", "true");
  else if (state.query) params.set("q", state.query);
  else params.set("folder", state.folder);
  try {
    const [page, folders] = await Promise.all([
      apiJson(`/files?${params}`),
      state.view === "files" && !state.query
        ? apiJson(`/files/folders?folder=${encodeURIComponent(state.folder)}`)
        : Promise.resolve({ subfolders: [] }),
    ]);
    if (seq !== loadSeq) return; // superseded by a newer load
    renderCrumbs();
    renderListing(page, folders.subfolders);
  } catch (err) {
    if (seq === loadSeq) toast(err.message, true);
  }
}

function renderCrumbs() {
  const nav = $("crumbs");
  nav.replaceChildren();
  $("drop").hidden = state.view !== "files";
  $("upload-btn").hidden = $("new-folder").hidden = state.view !== "files";
  if (state.view !== "files" || state.query) return;
  const parts = state.folder.split("/").filter(Boolean);
  nav.append(h("button", { class: "link", onclick: () => goFolder("/") }, "Home"));
  let path = "";
  for (const part of parts) {
    path += `/${part}`;
    const target = path;
    nav.append(h("span", { class: "sep" }, "/"), h("button", { class: "link", onclick: () => goFolder(target) }, part));
  }
}

function goFolder(path) { state.folder = path; state.offset = 0; state.query = ""; $("search").value = ""; load(); }

function renderListing(page, subfolders) {
  const box = $("listing");
  box.replaceChildren();
  const rows = [];
  for (const sub of subfolders) {
    const name = sub.split("/").pop();
    rows.push(h("tr", {},
      h("td", { class: "name" }, h("button", { class: "link", onclick: () => goFolder(sub) }, `📁 ${name}`)),
      h("td", { class: "muted" }, "—"), h("td", { class: "muted" }, "—"), h("td", {})));
  }
  for (const file of page.items) rows.push(fileRow(file));
  if (!rows.length) {
    box.append(h("div", { class: "empty" }, state.view === "trash" ? "Trash is empty." : "Nothing here yet. Upload a file to get started."));
  } else {
    box.append(h("table", {},
      h("thead", {}, h("tr", {}, h("th", {}, "Name"), h("th", {}, "Size"), h("th", {}, "Modified"), h("th", {}))),
      h("tbody", {}, rows)));
  }
  const pager = $("pager");
  pager.replaceChildren();
  const end = Math.min(state.offset + page.items.length, page.total);
  pager.append(
    h("button", { disabled: state.offset === 0, onclick: () => { state.offset = Math.max(0, state.offset - PAGE_SIZE); load(); } }, "← Previous"),
    h("span", {}, page.total ? `${state.offset + 1}–${end} of ${page.total}` : ""),
    h("button", { disabled: end >= page.total, onclick: () => { state.offset += PAGE_SIZE; load(); } }, "Next →"),
  );
}

function fileRow(file) {
  const inTrash = state.view === "trash";
  const buttons = inTrash
    ? [
        h("button", { onclick: () => act(() => api(`/files/${file.id}/restore`, { method: "POST" }), "Restored") }, "Restore"),
        h("button", { class: "danger", onclick: () => confirmPurge(file) }, "Delete forever"),
      ]
    : [
        h("button", { onclick: () => download(`/files/${file.id}/content`, file.name) }, "Download"),
        h("button", { onclick: () => openShare(file) }, "Share"),
        h("button", { onclick: () => openVersions(file) }, `v${file.version}`),
        h("button", { onclick: () => openEdit(file) }, "Rename / move"),
        h("button", { class: "danger", onclick: () => act(() => api(`/files/${file.id}/trash`, { method: "POST" }), "Moved to trash") }, "Trash"),
      ];
  const location = state.query || inTrash ? h("div", { class: "muted" }, file.folder) : null;
  return h("tr", {},
    h("td", { class: "name" }, file.name, location),
    h("td", {}, fmtBytes(file.size)),
    h("td", {}, fmtDate(file.updated_at)),
    h("td", { class: "actions" }, buttons));
}

async function act(fn, message) {
  try { await fn(); toast(message); await Promise.all([load(), refreshUser()]); }
  catch (err) { toast(err.message, true); }
}

async function download(path, fallbackName) {
  try {
    toast("Preparing download…");
    const res = await api(path);
    saveBlob(await res.blob(), filenameFrom(res, fallbackName));
  } catch (err) { toast(err.message, true); }
}

// ----------------------------------------------------------------------------- dialogs
const dialog = $("dialog");
function openDialog(title, ...content) {
  dialog.replaceChildren(h("h2", {}, title), ...content);
  if (!dialog.open) dialog.showModal();
}
const closeDialog = () => dialog.open && dialog.close();
const closeRow = (label = "Close") => h("div", { class: "row" }, h("button", { type: "button", onclick: closeDialog }, label));

function field(label, input) {
  const id = `f-${Math.random().toString(36).slice(2)}`;
  input.id = id;
  return [h("label", { for: id }, label), input];
}

function openEdit(file) {
  const name = h("input", { type: "text", value: file.name, required: true, maxLength: 255 });
  const folder = h("input", { type: "text", value: file.folder, required: true });
  const err = h("p", { class: "error", role: "alert" });
  openDialog("Rename / move",
    h("form", {
      onsubmit: async (e) => {
        e.preventDefault();
        try {
          await api(`/files/${file.id}`, { method: "PATCH", json: { name: name.value, folder: folder.value } });
          closeDialog(); toast("Saved"); load();
        } catch (ex) { err.textContent = ex.message; }
      },
    }, field("Name", name), field("Folder", folder), err,
    h("div", { class: "row" }, h("button", { type: "button", onclick: closeDialog }, "Cancel"), h("button", { class: "primary", type: "submit" }, "Save"))));
}

function confirmPurge(file) {
  openDialog("Delete forever?",
    h("p", {}, `“${file.name}” and all of its versions will be permanently deleted. This cannot be undone.`),
    h("div", { class: "row" },
      h("button", { onclick: closeDialog }, "Cancel"),
      h("button", { class: "danger", onclick: () => { closeDialog(); act(() => api(`/files/${file.id}`, { method: "DELETE" }), "Deleted"); } }, "Delete forever")));
}

async function openVersions(file) {
  const list = h("ul", { class: "list" });
  const picker = h("input", { type: "file", hidden: true, onchange: async () => {
    const f = picker.files[0];
    if (!f) return;
    try { await xhrUpload(`/files/${file.id}/content`, "PUT", f, {}, () => {}); closeDialog(); toast("New version uploaded"); await Promise.all([load(), refreshUser()]); }
    catch (ex) { toast(ex.message, true); }
  } });
  openDialog(`Versions of ${file.name}`, list,
    h("div", { class: "row" }, picker,
      h("button", { onclick: () => picker.click() }, "Upload new version"),
      h("button", { onclick: closeDialog }, "Close")));
  try {
    for (const v of await apiJson(`/files/${file.id}/versions`)) {
      list.append(h("li", {},
        h("span", {}, `v${v.number} · ${fmtBytes(v.size)} · ${fmtDate(v.created_at)}`),
        h("button", { onclick: () => download(`/files/${file.id}/content?version=${v.number}`, file.name) }, "Download")));
    }
  } catch (ex) { list.append(h("li", { class: "error" }, ex.message)); }
}

const EXPIRY = [["1 hour", 3600], ["1 day", 86400], ["7 days", 7 * 86400], ["30 days", 30 * 86400]];

async function openShare(file) {
  const expiry = h("select", {}, EXPIRY.map(([label, secs], i) => h("option", { value: secs, selected: i === 1 }, label)));
  const limit = h("input", { type: "number", min: 1, placeholder: "Unlimited" });
  const password = h("input", { type: "password", autocomplete: "new-password", placeholder: "Optional", minLength: 4 });
  const result = h("div", {});
  const existing = h("ul", { class: "list" });
  const err = h("p", { class: "error", role: "alert" });

  const loadExisting = async () => {
    existing.replaceChildren();
    for (const s of await apiJson(`/files/${file.id}/shares`)) {
      const inactive = s.revoked_at ? "revoked" : s.expires_at && new Date(s.expires_at) < new Date() ? "expired" : null;
      existing.append(h("li", {},
        h("span", {}, `${s.download_count}${s.max_downloads ? `/${s.max_downloads}` : ""} downloads · expires ${fmtDate(s.expires_at)}${s.has_password ? " · 🔒" : ""}${inactive ? ` · ${inactive}` : ""}`),
        inactive ? null : h("button", { class: "danger", onclick: async () => { await api(`/shares/${s.id}`, { method: "DELETE" }); toast("Revoked"); loadExisting(); } }, "Revoke")));
    }
    if (!existing.children.length) existing.append(h("li", { class: "muted" }, "No share links yet."));
  };

  openDialog(`Share ${file.name}`,
    h("form", {
      onsubmit: async (e) => {
        e.preventDefault();
        err.textContent = "";
        try {
          const share = await apiJson(`/files/${file.id}/shares`, { method: "POST", json: {
            expires_in_seconds: Number(expiry.value),
            max_downloads: limit.value ? Number(limit.value) : null,
            password: password.value || null,
          } });
          const pageLink = new URL(`share.html#${share.token}`, location.href).href; // relative: works under /ui/ and in the Pages demo
          result.replaceChildren(
            h("p", {}, "Share link (shown once — copy it now):"),
            h("div", { class: "secret" }, pageLink),
            h("div", { class: "row" }, h("button", { type: "button", onclick: () => copyText(pageLink) }, "Copy link")));
          password.value = "";
          loadExisting();
        } catch (ex) { err.textContent = ex.message; }
      },
    }, field("Expires after", expiry), field("Download limit", limit), field("Password", password), err,
    h("div", { class: "row" }, h("button", { class: "primary", type: "submit" }, "Create link"))),
    result,
    h("h3", {}, "Existing links"), existing,
    closeRow());
  loadExisting().catch((ex) => toast(ex.message, true));
}

function openNewFolder() {
  const input = h("input", { type: "text", placeholder: "e.g. projects/2026", required: true });
  openDialog("New folder",
    h("p", { class: "muted" }, "Folders appear once they contain a file. This opens the folder so you can upload into it."),
    h("form", { onsubmit: (e) => {
      e.preventDefault();
      const rel = input.value.trim().replace(/^\/+|\/+$/g, "");
      closeDialog();
      goFolder(`${state.folder === "/" ? "" : state.folder}/${rel}`);
    } }, field("Folder name", input),
    h("div", { class: "row" }, h("button", { type: "button", onclick: closeDialog }, "Cancel"), h("button", { class: "primary", type: "submit" }, "Open"))));
}

// ----------------------------------------------------------------------------- uploads
async function uploadFiles(files) {
  const tray = $("uploads");
  for (const file of files) {
    const bar = h("progress", { max: 1, value: 0 });
    const status = h("span", { class: "muted" }, "");
    const row = h("div", { class: "upload" }, h("span", {}, `${file.name} (${fmtBytes(file.size)})`), bar, status);
    tray.append(row);
    try {
      await xhrUpload("/files", "POST", file, { folder: state.folder, name: file.name }, (p) => { bar.value = p; });
      status.textContent = "✓";
      setTimeout(() => row.remove(), 2500);
    } catch (err) {
      status.textContent = err.message;
      status.className = "error";
      bar.hidden = true;
    }
  }
  await Promise.all([load(), refreshUser()]);
}

// ----------------------------------------------------------------------------- wiring
function setView(view) {
  state.view = view; state.offset = 0; state.query = ""; $("search").value = "";
  $("view-files").setAttribute("aria-selected", String(view === "files"));
  $("view-trash").setAttribute("aria-selected", String(view === "trash"));
  load();
}

function init() {
  $("tab-login").onclick = () => setAuthMode("login");
  $("tab-register").onclick = () => setAuthMode("register");
  $("auth-form").onsubmit = submitAuth;
  $("logout").onclick = async () => {
    const token = refreshStore.get();
    if (token) await fetch("/api/v1/auth/logout", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ refresh_token: token }) }).catch(() => {});
    refreshStore.set(null);
    showAuth();
  };
  $("view-files").onclick = () => setView("files");
  $("view-trash").onclick = () => setView("trash");
  $("upload-btn").onclick = () => $("file-input").click();
  $("file-input").onchange = (e) => { uploadFiles([...e.target.files]); e.target.value = ""; };
  $("new-folder").onclick = openNewFolder;
  let timer;
  $("search").oninput = (e) => { clearTimeout(timer); timer = setTimeout(() => { state.query = e.target.value.trim(); state.offset = 0; load(); }, 250); };

  const drop = $("drop");
  for (const type of ["dragenter", "dragover"]) drop.addEventListener(type, (e) => { e.preventDefault(); drop.classList.add("over"); });
  for (const type of ["dragleave", "drop"]) drop.addEventListener(type, (e) => { e.preventDefault(); drop.classList.remove("over"); });
  drop.addEventListener("drop", (e) => uploadFiles([...e.dataTransfer.files]));

  refreshSession().then((ok) => (ok ? enterApp() : showAuth())).catch(showAuth);
}

init();
