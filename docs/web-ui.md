# Web UI

FileVault ships with a small web interface, served by the same process as the API. Open
`http://localhost:8000/` (it redirects to `/ui/`).

| Feature | Notes |
|---|---|
| Sign in / create account | The first account becomes the administrator. Sign-ups honour `FILEVAULT_ALLOW_REGISTRATION`. |
| Folders & search | Folders exist once they contain a file; **New folder** opens a path you can upload into. |
| Upload | Button or drag-and-drop, several files at once, with progress bars. |
| Download | Current version, or any older version from the version dialog. |
| Versions | See history and upload a new version. |
| Rename / move | Change the name or folder. |
| Trash | Soft-delete, restore, or delete forever. |
| Share links | Expiry, optional password and download limit; list and revoke existing links. |
| Quota | Usage bar in the header. |

## Share links

The UI produces links like `https://host/ui/share.html#<token>`. The token is in the URL
*fragment*, so browsers never send it to the server or write it to access logs. The page shows the
file name and size, asks for the password if one is set, and downloads without any account.
The raw API link (`/s/<token>`) also works for shares without a password.

## Security notes

* No build step, no framework and **no third-party scripts, fonts or CDNs**.
* A strict Content-Security-Policy applies to `/ui/`: scripts and styles only from the same origin, no
  inline code, no `eval`, no framing. A test fails the build if inline code or `innerHTML`-style sinks appear.
* All user data (file names, folder names) is inserted with `textContent`, never parsed as HTML.
* The access token is kept in memory; the refresh token in `sessionStorage` (cleared when the tab closes).
  Refresh tokens are single use, so the UI shares one in-flight refresh between concurrent requests.

## Limits

* Downloads are assembled in the browser's memory before saving, so very large files (multiple GB) may be
  better fetched with `curl` or the API. Uploads stream and are not limited this way.
* The UI has no administration screens yet; use the [admin API](api.md#admin-administrators-only).

## Developing the UI

The files are plain ES modules in `src/filevault/web/static/`. Edit and refresh — there is nothing to build.
`make e2e` (or `tests/e2e/run.sh`) starts a throwaway server and drives the UI in headless Chromium with Playwright.
