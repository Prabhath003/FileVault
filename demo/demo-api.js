/*
 * FileVault browser-only demo backend.
 *
 * The real web UI (app.js / share.js) talks to the server through fetch() and XMLHttpRequest on
 * /api/v1/*. This script is loaded *before* the UI and answers those calls inside the browser, so
 * the exact same UI code runs on GitHub Pages with no server.
 *
 *   - Data lives in IndexedDB, in this browser only.
 *   - File contents are encrypted with AES-256-GCM (WebCrypto). Each file version gets its own
 *     random data key, wrapped by a non-extractable master key kept in IndexedDB.
 *   - Passwords are hashed with PBKDF2-SHA256; tokens are random and only their SHA-256 is stored.
 *
 * It is a demonstration, not secure storage: anyone with access to this browser profile can use
 * the data, and nothing is shared between devices. Differences from the real server are listed
 * in docs/browser-demo.md.
 */
(() => {
  "use strict";

  const API = "/api/v1";
  const LIMITS = {
    maxUpload: 25 * 1024 * 1024,
    quota: 100 * 1024 * 1024,
    maxVersions: 20,
    accessTtl: 900,
    refreshTtl: 7 * 86400,
    pbkdf2: 210000,
    minPassword: 12,
  };
  const enc = new TextEncoder();
  const subtle = crypto.subtle;

  // ------------------------------------------------------------------------------ errors
  class ApiError extends Error {
    constructor(status, code, message) {
      super(message);
      this.status = status;
      this.code = code;
    }
  }
  const E = {
    validation: (m) => new ApiError(422, "validation_error", m),
    unauth: (m = "authentication required") => new ApiError(401, "unauthenticated", m),
    forbidden: (m) => new ApiError(403, "forbidden", m),
    notFound: (m = "not found") => new ApiError(404, "not_found", m),
    conflict: (m) => new ApiError(409, "conflict", m),
    gone: (m) => new ApiError(410, "gone", m),
    tooLarge: (m) => new ApiError(413, "payload_too_large", m),
    quota: (m) => new ApiError(507, "quota_exceeded", m),
    integrity: (m) => new ApiError(500, "integrity_failure", m),
  };

  // ------------------------------------------------------------------------------ helpers
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  const now = () => new Date().toISOString();
  const uuid = () => crypto.randomUUID();
  const rand = (n) => crypto.getRandomValues(new Uint8Array(n));

  function b64(bytes) {
    let s = "";
    for (const b of new Uint8Array(bytes)) s += String.fromCharCode(b);
    return btoa(s);
  }
  const unb64 = (s) => Uint8Array.from(atob(s), (c) => c.charCodeAt(0));
  const b64url = (bytes) => b64(bytes).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
  const hex = (buf) => [...new Uint8Array(buf)].map((b) => b.toString(16).padStart(2, "0")).join("");
  const sha256hex = async (data) => hex(await subtle.digest("SHA-256", typeof data === "string" ? enc.encode(data) : data));

  async function pbkdf2(password, salt, iterations) {
    const key = await subtle.importKey("raw", enc.encode(password), "PBKDF2", false, ["deriveBits"]);
    return new Uint8Array(await subtle.deriveBits({ name: "PBKDF2", hash: "SHA-256", salt, iterations }, key, 256));
  }
  async function hashPassword(password) {
    const salt = rand(16);
    return `pbkdf2$${LIMITS.pbkdf2}$${b64(salt)}$${b64(await pbkdf2(password, salt, LIMITS.pbkdf2))}`;
  }
  async function verifyPassword(stored, password) {
    const [, iterations, salt, expected] = (stored || "").split("$");
    if (!expected) return false;
    const actual = b64(await pbkdf2(password, unb64(salt), Number(iterations)));
    return actual === expected;
  }

  // Same rules as the server (services/auth.py and services/files.py).
  function validatePassword(password) {
    if (password.length < LIMITS.minPassword) throw E.validation(`password must be at least ${LIMITS.minPassword} characters long`);
    if (password.toLowerCase() === password || password.toUpperCase() === password || /^\p{L}+$/u.test(password)) {
      throw E.validation("password must mix upper and lower case letters and include a digit or symbol");
    }
  }
  function cleanName(raw) {
    const name = String(raw ?? "").trim();
    if (!name || name === "." || name === ".." || /[/\\\x00]/.test(name) || name.length > 255 || /[\x00-\x1f]/.test(name)) {
      throw E.validation("invalid file name");
    }
    return name;
  }
  function cleanFolder(raw) {
    const folder = String(raw ?? "/");
    if (folder.includes("\x00") || folder.includes("\\")) throw E.validation("invalid folder path");
    const parts = [];
    for (const part of ("/" + folder.trim().replace(/^\/+/, "")).split("/")) {
      if (!part || part === ".") continue;
      if (part === "..") parts.pop();
      else parts.push(part);
    }
    const out = "/" + parts.join("/");
    if (out.length > 1024) throw E.validation("folder path too long");
    return out;
  }

  // ------------------------------------------------------------------------------ IndexedDB
  const DB_NAME = "filevault-demo";
  let dbPromise;
  function openDb() {
    if (!dbPromise) {
      dbPromise = new Promise((resolve, reject) => {
        const request = indexedDB.open(DB_NAME, 1);
        request.onupgradeneeded = () => {
          const db = request.result;
          db.createObjectStore("users", { keyPath: "id" }).createIndex("email", "email", { unique: true });
          db.createObjectStore("files", { keyPath: "id" }).createIndex("owner", "owner_id");
          db.createObjectStore("versions", { keyPath: "id" }).createIndex("file", "file_id");
          db.createObjectStore("blobs", { keyPath: "id" });
          const shares = db.createObjectStore("shares", { keyPath: "id" });
          shares.createIndex("file", "file_id");
          shares.createIndex("token", "token_hash", { unique: true });
          db.createObjectStore("sessions", { keyPath: "hash" }).createIndex("family", "family");
          db.createObjectStore("meta", { keyPath: "key" });
        };
        request.onsuccess = () => {
          const connection = request.result;
          // Another tab is resetting the demo (or upgrading): release this connection so the
          // delete is not blocked, and reopen lazily on the next request.
          connection.onversionchange = () => { connection.close(); dbPromise = null; };
          resolve(connection);
        };
        request.onerror = () => reject(request.error);
      });
    }
    return dbPromise;
  }
  const wrap = (r) => new Promise((res, rej) => { r.onsuccess = () => res(r.result); r.onerror = () => rej(r.error); });
  const open = async (name, mode = "readonly") => (await openDb()).transaction(name, mode).objectStore(name);
  const db = {
    get: async (s, k) => wrap((await open(s)).get(k)),
    put: async (s, v) => wrap((await open(s, "readwrite")).put(v)),
    del: async (s, k) => wrap((await open(s, "readwrite")).delete(k)),
    all: async (s) => wrap((await open(s)).getAll()),
    byIndex: async (s, i, k) => wrap((await open(s)).index(i).getAll(k)),
    oneByIndex: async (s, i, k) => wrap((await open(s)).index(i).get(k)),
  };

  // Requests are processed one at a time: quota accounting and name checks stay consistent.
  let chain = Promise.resolve();
  function exclusive(fn) {
    const run = chain.then(fn);
    chain = run.catch(() => {});
    return run;
  }

  // ------------------------------------------------------------------------------ crypto
  async function masterKey() {
    const row = await db.get("meta", "master");
    if (row) return row.value;
    const key = await subtle.generateKey({ name: "AES-GCM", length: 256 }, false, ["wrapKey", "unwrapKey"]);
    await db.put("meta", { key: "master", value: key });
    return key;
  }

  async function sealVersion(plain) {
    const master = await masterKey();
    const dataKey = await subtle.generateKey({ name: "AES-GCM", length: 256 }, true, ["encrypt", "decrypt"]);
    const iv = rand(12);
    const wrapIv = rand(12);
    const ciphertext = await subtle.encrypt({ name: "AES-GCM", iv }, dataKey, plain);
    const wrapped = await subtle.wrapKey("raw", dataKey, master, { name: "AES-GCM", iv: wrapIv });
    return { iv, wrapIv, wrapped, ciphertext };
  }

  async function openVersion(version) {
    const blob = await db.get("blobs", version.id);
    if (!blob) throw E.integrity("stored content is missing");
    const master = await masterKey();
    try {
      const dataKey = await subtle.unwrapKey("raw", version.wrapped, master, { name: "AES-GCM", iv: version.wrapIv }, { name: "AES-GCM" }, false, ["decrypt"]);
      const plain = await subtle.decrypt({ name: "AES-GCM", iv: version.iv }, dataKey, blob.data);
      if ((await sha256hex(plain)) !== version.sha256) throw new Error("digest mismatch");
      return plain;
    } catch {
      throw E.integrity("stored content failed its integrity check");
    }
  }

  // ------------------------------------------------------------------------------ sessions
  const accessTokens = new Map(); // access token -> { userId, exp }

  async function issueTokens(userId, family = uuid()) {
    const access = b64url(rand(32));
    const refresh = b64url(rand(32));
    accessTokens.set(access, { userId, exp: Date.now() + LIMITS.accessTtl * 1000 });
    await db.put("sessions", {
      hash: await sha256hex(refresh), user_id: userId, family, used: false,
      expires: Date.now() + LIMITS.refreshTtl * 1000,
    });
    return { access_token: access, refresh_token: refresh, token_type: "bearer", expires_in: LIMITS.accessTtl };
  }

  async function revokeFamily(family) {
    for (const row of await db.byIndex("sessions", "family", family)) await db.del("sessions", row.hash);
  }

  async function currentUser(headers) {
    const match = /^Bearer (.+)$/.exec(headers.get("Authorization") || "");
    const entry = match && accessTokens.get(match[1]);
    if (!entry || entry.exp < Date.now()) throw E.unauth("invalid or expired access token");
    const user = await db.get("users", entry.userId);
    if (!user) throw E.unauth("account no longer exists");
    return user;
  }

  // ------------------------------------------------------------------------------ serialisers
  const userOut = (u) => ({
    id: u.id, email: u.email, is_active: true, is_admin: u.is_admin,
    quota_bytes: LIMITS.quota, used_bytes: u.used_bytes, created_at: u.created_at,
  });
  const fileOut = (f) => ({
    id: f.id, name: f.name, folder: f.folder, content_type: f.content_type, size: f.size,
    sha256: f.sha256, version: f.version, created_at: f.created_at, updated_at: f.updated_at, deleted_at: f.deleted_at,
  });
  const versionOut = (v) => ({ id: v.id, number: v.number, size: v.size, sha256: v.sha256, created_at: v.created_at });
  const shareOut = (s) => ({
    id: s.id, file_id: s.file_id, expires_at: s.expires_at, max_downloads: s.max_downloads,
    download_count: s.download_count, has_password: Boolean(s.password_hash), revoked_at: s.revoked_at, created_at: s.created_at,
  });

  const jsonResponse = (status, body) =>
    new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
  const noContent = () => new Response(null, { status: 204 });

  function attachment(plain, name, contentType) {
    const ascii = name.replace(/[^\x20-\x7e]/g, "_").replace(/["\\]/g, "_");
    return new Response(plain, {
      status: 200,
      headers: {
        "Content-Type": contentType || "application/octet-stream",
        "Content-Length": String(plain.byteLength),
        "Content-Disposition": `attachment; filename="${ascii}"; filename*=UTF-8''${encodeURIComponent(name)}`,
        "Cache-Control": "no-store",
      },
    });
  }

  // ------------------------------------------------------------------------------ domain logic
  async function ownedFile(user, id, { deleted = false } = {}) {
    const file = await db.get("files", id);
    if (!file || file.owner_id !== user.id || Boolean(file.deleted_at) !== deleted) throw E.notFound("file not found");
    return file;
  }

  async function assertNameFree(user, folder, name, exceptId = null) {
    const clash = (await db.byIndex("files", "owner", user.id)).some(
      (f) => !f.deleted_at && f.id !== exceptId && f.folder === folder && f.name === name,
    );
    if (clash) throw E.conflict("a file with this name already exists in this folder");
  }

  async function addVersion(user, file, upload) {
    if (upload.size > LIMITS.maxUpload) throw E.tooLarge(`upload exceeds the demo maximum of ${LIMITS.maxUpload / 1048576} MiB`);
    const plain = await upload.arrayBuffer();
    if (user.used_bytes + plain.byteLength > LIMITS.quota) throw E.quota("storage quota exceeded");
    const sealed = await sealVersion(plain);
    const stamp = now();
    const version = {
      id: uuid(), file_id: file.id, number: file.version + 1, size: plain.byteLength,
      sha256: await sha256hex(plain), created_at: stamp,
      iv: sealed.iv, wrapIv: sealed.wrapIv, wrapped: sealed.wrapped,
    };
    await db.put("blobs", { id: version.id, data: sealed.ciphertext });
    await db.put("versions", version);
    user.used_bytes += version.size;
    Object.assign(file, {
      version: version.number, size: version.size, sha256: version.sha256, updated_at: stamp,
      content_type: upload.type || file.content_type || "application/octet-stream",
    });
    // Keep the newest LIMITS.maxVersions versions, like the real server's version pruning.
    const all = (await db.byIndex("versions", "file", file.id)).sort((a, b) => b.number - a.number);
    for (const old of all.slice(LIMITS.maxVersions)) {
      user.used_bytes -= old.size;
      await db.del("versions", old.id);
      await db.del("blobs", old.id);
    }
    await db.put("files", file);
    await db.put("users", user);
  }

  async function purge(user, file) {
    for (const v of await db.byIndex("versions", "file", file.id)) {
      user.used_bytes -= v.size;
      await db.del("versions", v.id);
      await db.del("blobs", v.id);
    }
    for (const s of await db.byIndex("shares", "file", file.id)) await db.del("shares", s.id);
    await db.del("files", file.id);
    user.used_bytes = Math.max(0, user.used_bytes);
    await db.put("users", user);
  }

  function intParam(query, name, def, min, max) {
    if (!query.has(name)) return def;
    const n = Number(query.get(name));
    if (!Number.isInteger(n) || n < min || n > max) throw E.validation(`${name} must be an integer between ${min} and ${max}`);
    return n;
  }

  async function activeShare(token) {
    const share = await db.oneByIndex("shares", "token", await sha256hex(token));
    if (!share) throw E.notFound("share link not found");
    if (share.revoked_at) throw E.gone("this share link has been revoked");
    if (share.expires_at && new Date(share.expires_at) < new Date()) throw E.gone("this share link has expired");
    if (share.max_downloads && share.download_count >= share.max_downloads) throw E.gone("this share link has reached its download limit");
    const file = await db.get("files", share.file_id);
    if (!file || file.deleted_at) throw E.notFound("share link not found");
    return { share, file };
  }

  // ------------------------------------------------------------------------------ routes
  const routes = [];
  const route = (method, pattern, options, handler) => {
    if (typeof options === "function") { handler = options; options = {}; }
    routes.push({ method, regex: new RegExp(`^${pattern}$`), auth: options.auth !== false, handler });
  };
  const ID = "([^/]+)";

  // --- auth
  route("POST", "/auth/register", { auth: false }, async (c) => {
    const { email, password } = await c.json();
    const normalized = String(email || "").trim().toLowerCase();
    if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(normalized)) throw E.validation("a valid email address is required");
    validatePassword(String(password || ""));
    if (await db.oneByIndex("users", "email", normalized)) throw E.conflict("email already registered");
    const user = {
      id: uuid(), email: normalized, password_hash: await hashPassword(password),
      is_admin: (await db.all("users")).length === 0, used_bytes: 0, created_at: now(),
    };
    await db.put("users", user);
    return jsonResponse(201, userOut(user));
  });

  route("POST", "/auth/login", { auth: false }, async (c) => {
    const { email, password } = await c.json();
    const user = await db.oneByIndex("users", "email", String(email || "").trim().toLowerCase());
    const ok = await verifyPassword(user && user.password_hash, String(password || ""));
    if (!user || !ok) throw E.unauth("invalid email or password");
    return jsonResponse(200, await issueTokens(user.id));
  });

  route("POST", "/auth/refresh", { auth: false }, async (c) => {
    const { refresh_token: token } = await c.json();
    const hash = await sha256hex(String(token || ""));
    const row = await db.get("sessions", hash);
    if (!row || row.expires < Date.now()) throw E.unauth("invalid refresh token");
    if (row.used) {
      await revokeFamily(row.family); // replay of a spent token: kill the whole session family
      throw E.unauth("refresh token was already used");
    }
    row.used = true;
    await db.put("sessions", row);
    return jsonResponse(200, await issueTokens(row.user_id, row.family));
  });

  route("POST", "/auth/logout", { auth: false }, async (c) => {
    const { refresh_token: token } = await c.json();
    const row = await db.get("sessions", await sha256hex(String(token || "")));
    if (row) await revokeFamily(row.family);
    return noContent();
  });

  route("GET", "/auth/me", async (c) => jsonResponse(200, userOut(c.user)));

  route("POST", "/auth/change-password", async (c) => {
    const { current_password: current, new_password: next } = await c.json();
    if (!(await verifyPassword(c.user.password_hash, String(current || "")))) throw E.unauth("current password is incorrect");
    validatePassword(String(next || ""));
    c.user.password_hash = await hashPassword(next);
    await db.put("users", c.user);
    return noContent();
  });

  // --- files
  route("POST", "/files", async (c) => {
    const form = await c.form();
    const upload = form.get("file");
    if (!(upload instanceof Blob)) throw E.validation("a file is required");
    const name = cleanName(form.get("name") || upload.name);
    const folder = cleanFolder(form.get("folder") || "/");
    await assertNameFree(c.user, folder, name);
    const stamp = now();
    const file = {
      id: uuid(), owner_id: c.user.id, name, folder, content_type: upload.type || "application/octet-stream",
      size: 0, sha256: "", version: 0, created_at: stamp, updated_at: stamp, deleted_at: null,
    };
    await addVersion(c.user, file, upload);
    return jsonResponse(201, fileOut(file));
  });

  route("GET", "/files", async (c) => {
    const limit = intParam(c.query, "limit", 50, 1, 200);
    const offset = intParam(c.query, "offset", 0, 0, Number.MAX_SAFE_INTEGER);
    const trashed = c.query.get("trashed") === "true";
    const folder = c.query.has("folder") ? cleanFolder(c.query.get("folder")) : null;
    const q = (c.query.get("q") || "").toLowerCase();
    if (q.length > 255) throw E.validation("q is too long");
    const rows = (await db.byIndex("files", "owner", c.user.id))
      .filter((f) => Boolean(f.deleted_at) === trashed)
      .filter((f) => folder === null || f.folder === folder)
      .filter((f) => !q || f.name.toLowerCase().includes(q))
      .sort((a, b) => (a.name < b.name ? -1 : a.name > b.name ? 1 : a.id < b.id ? -1 : 1));
    return jsonResponse(200, { items: rows.slice(offset, offset + limit).map(fileOut), total: rows.length, limit, offset });
  });

  route("GET", "/files/folders", async (c) => {
    const base = cleanFolder(c.query.get("folder") || "/");
    const prefix = base.endsWith("/") ? base : base + "/";
    const children = new Set();
    for (const f of await db.byIndex("files", "owner", c.user.id)) {
      if (f.deleted_at || f.folder === base || !f.folder.startsWith(prefix)) continue;
      children.add(prefix + f.folder.slice(prefix.length).split("/")[0]);
    }
    return jsonResponse(200, { folder: base, subfolders: [...children].sort() });
  });

  route("GET", `/files/${ID}`, async (c) => jsonResponse(200, fileOut(await ownedFile(c.user, c.params[0]))));

  route("PATCH", `/files/${ID}`, async (c) => {
    const file = await ownedFile(c.user, c.params[0]);
    const body = await c.json();
    const name = body.name == null ? file.name : cleanName(body.name);
    const folder = body.folder == null ? file.folder : cleanFolder(body.folder);
    await assertNameFree(c.user, folder, name, file.id);
    Object.assign(file, { name, folder, updated_at: now() });
    await db.put("files", file);
    return jsonResponse(200, fileOut(file));
  });

  route("GET", `/files/${ID}/content`, async (c) => {
    const file = await ownedFile(c.user, c.params[0]);
    const number = c.query.has("version") ? intParam(c.query, "version", 0, 1, Number.MAX_SAFE_INTEGER) : file.version;
    const version = (await db.byIndex("versions", "file", file.id)).find((v) => v.number === number);
    if (!version) throw E.notFound("version not found");
    return attachment(await openVersion(version), file.name, file.content_type);
  });

  route("PUT", `/files/${ID}/content`, async (c) => {
    const file = await ownedFile(c.user, c.params[0]);
    const upload = (await c.form()).get("file");
    if (!(upload instanceof Blob)) throw E.validation("a file is required");
    await addVersion(c.user, file, upload);
    return jsonResponse(200, fileOut(file));
  });

  route("GET", `/files/${ID}/versions`, async (c) => {
    const file = await ownedFile(c.user, c.params[0]);
    return jsonResponse(200, (await db.byIndex("versions", "file", file.id)).sort((a, b) => b.number - a.number).map(versionOut));
  });

  route("POST", `/files/${ID}/trash`, async (c) => {
    const file = await ownedFile(c.user, c.params[0]);
    file.deleted_at = now();
    await db.put("files", file);
    return noContent();
  });

  route("POST", `/files/${ID}/restore`, async (c) => {
    const file = await ownedFile(c.user, c.params[0], { deleted: true });
    await assertNameFree(c.user, file.folder, file.name, file.id);
    file.deleted_at = null;
    file.updated_at = now();
    await db.put("files", file);
    return jsonResponse(200, fileOut(file));
  });

  route("DELETE", `/files/${ID}`, async (c) => {
    const file = await db.get("files", c.params[0]);
    if (!file || file.owner_id !== c.user.id) throw E.notFound("file not found");
    await purge(c.user, file);
    return noContent();
  });

  // --- shares
  route("POST", `/files/${ID}/shares`, async (c) => {
    const file = await ownedFile(c.user, c.params[0]);
    const body = await c.json();
    const seconds = body.expires_in_seconds === undefined ? 86400 : body.expires_in_seconds;
    if (seconds !== null && (!Number.isInteger(seconds) || seconds <= 0)) throw E.validation("expires_in_seconds must be a positive integer");
    const max = body.max_downloads ?? null;
    if (max !== null && (!Number.isInteger(max) || max <= 0)) throw E.validation("max_downloads must be a positive integer");
    const password = body.password ?? null;
    if (password !== null && (typeof password !== "string" || password.length < 4)) throw E.validation("password must be at least 4 characters long");
    const token = b64url(rand(32));
    const share = {
      id: uuid(), file_id: file.id, token_hash: await sha256hex(token),
      expires_at: seconds === null ? null : new Date(Date.now() + seconds * 1000).toISOString(),
      max_downloads: max, download_count: 0, password_hash: password ? await hashPassword(password) : null,
      revoked_at: null, created_at: now(),
    };
    await db.put("shares", share);
    return jsonResponse(201, { ...shareOut(share), token, url: `share.html#${token}` });
  });

  route("GET", `/files/${ID}/shares`, async (c) => {
    const file = await ownedFile(c.user, c.params[0]);
    return jsonResponse(200, (await db.byIndex("shares", "file", file.id)).sort((a, b) => (a.created_at < b.created_at ? 1 : -1)).map(shareOut));
  });

  route("DELETE", `/shares/${ID}`, async (c) => {
    const share = await db.get("shares", c.params[0]);
    const file = share && (await db.get("files", share.file_id));
    if (!share || !file || file.owner_id !== c.user.id) throw E.notFound("share not found");
    share.revoked_at = share.revoked_at || now();
    await db.put("shares", share);
    return noContent();
  });

  // --- public share links (no login)
  route("GET", `/public/${ID}`, { auth: false }, async (c) => {
    const { share, file } = await activeShare(decodeURIComponent(c.params[0]));
    return jsonResponse(200, {
      name: file.name, size: file.size, content_type: file.content_type, sha256: file.sha256,
      expires_at: share.expires_at, requires_password: Boolean(share.password_hash),
    });
  });

  route("GET", `/public/${ID}/content`, { auth: false }, async (c) => {
    const { share, file } = await activeShare(decodeURIComponent(c.params[0]));
    if (share.password_hash && !(await verifyPassword(share.password_hash, c.headers.get("X-Share-Password") || ""))) {
      throw E.forbidden("incorrect or missing share password");
    }
    const version = (await db.byIndex("versions", "file", file.id)).find((v) => v.number === file.version);
    const response = attachment(await openVersion(version), file.name, file.content_type);
    share.download_count += 1;
    await db.put("shares", share);
    return response;
  });

  // ------------------------------------------------------------------------------ dispatcher
  async function handle(method, url, headers, body) {
    const request_id = uuid();
    try {
      const path = url.pathname.slice(API.length) || "/";
      if (path.startsWith("/admin")) throw E.notFound("the admin API is not part of the browser demo");
      for (const r of routes) {
        if (r.method !== method) continue;
        const match = r.regex.exec(path);
        if (!match) continue;
        return await exclusive(async () => {
          const ctx = {
            params: match.slice(1), query: url.searchParams, headers,
            json: async () => {
              try { return JSON.parse(typeof body === "string" ? body : "{}") || {}; }
              catch { throw E.validation("request body must be valid JSON"); }
            },
            form: async () => {
              if (!(body instanceof FormData)) throw E.validation("multipart form data required");
              return body;
            },
          };
          if (r.auth) ctx.user = await currentUser(headers);
          return r.handler(ctx);
        });
      }
      throw E.notFound("no such endpoint");
    } catch (err) {
      if (!(err instanceof ApiError)) console.error("[demo]", err); // eslint-disable-line no-console
      const known = err instanceof ApiError;
      return jsonResponse(known ? err.status : 500, {
        error: { code: known ? err.code : "internal_error", message: known ? err.message : "unexpected error in the demo backend", details: {}, request_id },
      });
    }
  }

  // ------------------------------------------------------------------------------ fetch / XHR shims
  const realFetch = window.fetch.bind(window);
  window.fetch = async function demoFetch(input, init = {}) {
    const url = new URL(typeof input === "string" || input instanceof URL ? String(input) : input.url, location.href);
    if (!url.pathname.startsWith(API)) return realFetch(input, init);
    const isRequest = typeof input !== "string" && !(input instanceof URL);
    const method = (init.method || (isRequest ? input.method : "GET")).toUpperCase();
    const headers = new Headers(init.headers || (isRequest ? input.headers : undefined));
    const body = init.body !== undefined ? init.body : isRequest && method !== "GET" ? await input.clone().text() : undefined;
    return handle(method, url, headers, body);
  };

  class DemoXHR {
    constructor() {
      this.upload = { onprogress: null };
      this.onload = null;
      this.onerror = null;
      this.status = 0;
      this.responseText = "";
      this._headers = new Headers();
    }
    open(method, url) { this._method = method.toUpperCase(); this._url = new URL(url, location.href); }
    setRequestHeader(key, value) { this._headers.set(key, value); }
    send(body) {
      (async () => {
        const steps = 5;
        for (let i = 1; i <= steps && this.upload.onprogress; i++) {
          this.upload.onprogress({ lengthComputable: true, loaded: i, total: steps });
          await sleep(25);
        }
        const response = await handle(this._method, this._url, this._headers, body);
        this.status = response.status;
        this.responseText = await response.text();
        if (this.onload) await this.onload();
      })().catch(() => this.onerror && this.onerror());
    }
  }
  window.XMLHttpRequest = DemoXHR;

  // ------------------------------------------------------------------------------ reset button
  async function resetDemo() {
    if (!window.confirm("Delete every account and file stored by this demo in your browser?")) return;
    try { (await openDb()).close(); } catch { /* nothing open */ }
    await new Promise((resolve) => {
      const request = indexedDB.deleteDatabase(DB_NAME);
      request.onsuccess = request.onerror = () => resolve();
      setTimeout(resolve, 3000); // blocked by a tab that is not responding: carry on anyway
    });
    sessionStorage.clear();
    location.reload();
  }
  document.addEventListener("DOMContentLoaded", () => {
    const button = document.getElementById("demo-reset");
    if (button) button.addEventListener("click", resetDemo);
  });

  window.__FILEVAULT_DEMO__ = true;
})();
