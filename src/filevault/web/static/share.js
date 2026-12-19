import { h, fmtBytes, fmtDate, saveBlob, filenameFrom, readError } from "./lib.js";

// The token lives in the URL *fragment*, which browsers never send to the server.
const token = decodeURIComponent(location.hash.slice(1));
const body = document.getElementById("share-body");

async function main() {
  if (!token) { body.replaceChildren(h("p", { class: "error" }, "This link is incomplete.")); return; }
  const res = await fetch(`/api/v1/public/${encodeURIComponent(token)}`);
  if (!res.ok) { body.replaceChildren(h("p", { class: "error" }, (await readError(res)).message)); return; }
  const info = await res.json();

  const password = h("input", { type: "password", autocomplete: "off", placeholder: "Password" });
  const error = h("p", { class: "error", role: "alert" });
  const button = h("button", { class: "primary", type: "submit" }, "Download");

  body.replaceChildren(
    h("h2", {}, info.name),
    h("p", { class: "muted" }, `${fmtBytes(info.size)}${info.expires_at ? ` · expires ${fmtDate(info.expires_at)}` : ""}`),
    h("form", {
      onsubmit: async (e) => {
        e.preventDefault();
        error.textContent = "";
        button.disabled = true;
        try {
          const headers = info.requires_password ? { "X-Share-Password": password.value } : {};
          const file = await fetch(`/api/v1/public/${encodeURIComponent(token)}/content`, { headers });
          if (!file.ok) throw await readError(file);
          saveBlob(await file.blob(), filenameFrom(file, info.name));
        } catch (err) { error.textContent = err.message; }
        finally { button.disabled = false; }
      },
    }, info.requires_password ? password : null, error, button));
}

main().catch((err) => body.replaceChildren(h("p", { class: "error" }, err.message)));
