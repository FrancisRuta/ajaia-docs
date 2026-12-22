# Ajaia Docs

A lightweight collaborative document editor: create rich-text documents, edit them with autosave, upload `.txt` / `.md` / `.docx` files, share documents with seeded demo users, review and restore document version history, and export documents as PDF. The backend is **FastAPI + SQLAlchemy + SQLite**, the frontend is **React + TypeScript + Vite**.

This root README is the authoritative guide. The frontend also has a [frontend/README.md](frontend/README.md) with UI-specific detail, [ARCHITECTURE.md](ARCHITECTURE.md) explains the design and tradeoffs, [AI_WORKFLOW.md](AI_WORKFLOW.md) records how the project was built with AI agents, and [SUBMISSION.md](SUBMISSION.md) is the evaluator-facing checklist with the live URL.

## Prerequisites

- Python 3.12 (the code is verified on 3.12; requirements are pinned)
- Node.js 18+ and npm (verified with Node 22 / npm 12)

## Run locally

Two terminals: the backend on **http://localhost:8000** and the frontend on **http://localhost:5173**.

### 1. Backend

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate            # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env                 # optional; defaults work without it
uvicorn app.main:app --reload --port 8000 --env-file .env
```

- `--env-file .env` requires `python-dotenv`, which is pinned in `requirements.txt`. If you skip `cp`/`--env-file`, the defaults are `DATABASE_URL=sqlite:///./ajaia.db` and `ALLOWED_ORIGINS=http://localhost:5173`.
- On first startup the app creates `backend/ajaia.db` (relative to the directory you start it from, i.e. `backend/`) and seeds the demo users. Schema creation is automatic (`create_all`); there is no migration tool.
- Check it: `curl http://localhost:8000/api/health` → `{"status":"ok"}`. Interactive API docs are at http://localhost:8000/docs.

### 2. Frontend

```bash
cd frontend
npm install
cp .env.example .env                 # optional; defaults to http://localhost:8000
npm run dev
```

Open http://localhost:5173. The dev server is pinned to that port. `VITE_API_BASE_URL` is read at **build time** by Vite; restart the dev server (or rebuild for production) after changing it. When the variable is **absent** the default is `http://localhost:8000`; when it is **explicitly empty** (for example `VITE_API_BASE_URL= npm run build`, or an empty value in `.env`) the client makes same-origin relative `/api/...` calls, which is what the single-origin deployment uses.

> Troubleshooting on this machine: if `npm install` fails with `EACCES` while reading the user-level npm cache (root-owned files under `~/.npm`), use a temporary cache: `npm install --cache /tmp/ajaia-docs-npm-cache`. This is a local environment issue, not a project requirement.

### Environment variables

| Variable            | Where                 | Default                                                 | Purpose                                                                                                                                                                                                                              |
| ------------------- | --------------------- | ------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| `DATABASE_URL`      | backend               | `sqlite:///./ajaia.db`                                  | SQLAlchemy URL. `sqlite:///...` or a Postgres URL. `postgres://` and `postgresql://` are normalized to `postgresql+psycopg://`.                                                                                                      |
| `ALLOWED_ORIGINS`   | backend               | `http://localhost:5173`                                 | Comma-separated CORS allow-list of exact browser origins. Add the real frontend origin in production.                                                                                                                                |
| `FRONTEND_DIST`     | backend               | unset (API only)                                        | Optional path to a built frontend directory (`frontend/dist`). When set, the app serves it at `/` after the API routes; the directory must exist and contain `index.html`, otherwise app creation fails with a clear `RuntimeError`. |
| `VITE_API_BASE_URL` | frontend (build time) | `http://localhost:8000` when unset; relative when empty | Base URL of the API. Empty means same-origin `/api` (single-origin build). No trailing slash needed (one is stripped).                                                                                                               |

Each side ships a `.env.example`; copy it to `.env`. Environment files are git-ignored, examples are not.

## Features

- **Documents**: create, open, rename, delete (with confirmation), in an Owned / Shared-with-me sidebar.
- **Rich-text editing** on a `contentEditable` surface with bold, italic, underline, paragraph/H1/H2/H3, bulleted and numbered lists. Formatting buttons show active state and are disabled for read-only documents.
- **Autosave** ~800 ms after the last edit, plus manual Save and Ctrl/Cmd+S. The editor shows `Saved`, `Unsaved changes`, `Saving…`, or `Save failed — retry`. Pending edits are flushed before switching documents/accounts and browser Back; leaving the page warns while edits are unsaved.
- **Upload**: `.txt`, `.md`, and `.docx` files only, up to **10 MB**. The sidebar upload control has `accept=".txt,.md,.docx"` and shows the helper text “.txt, .md or .docx, up to 10 MB”; the same limit is stated in the empty-editor state and enforced by both client and server. `.txt` becomes escaped paragraphs; `.md` is rendered as Markdown; `.docx` is converted with `mammoth` (headings, bold/italic/underline, lists, and tables; images dropped), then sanitized.
- **Seeded-user sharing**: an owner can grant **Can view** (`read`) or **Can edit** (`write`) access by email and revoke it. Shared users see the document in their sidebar; read-only users get a view-only editor and write users can edit/rename but cannot share or delete.
- **Version history**: creating, uploading, and effectively editing a document appends an immutable snapshot of its title and sanitized HTML; restoring a snapshot also appends one. The **History** button opens a newest-first list and a read-only, sanitized preview. Owner and edit-access users can restore a snapshot (with confirmation); read-only users can view history but not restore. The newest **50** snapshots per document are retained.
- **PDF export**: the **Export PDF** button (available to owner, edit, and read access) asks the backend to render the current title and content as an A4 PDF and downloads it as `<safe-title>.pdf`. Export is print/format-oriented, does not modify the document, and does not create a version. Built-in PDF fonts cover Latin-1 only (see [Known limitations](#known-limitations-and-non-goals)).
- **HTML safety**: document content is treated as HTML and passed through a server-side allow-list sanitizer on every write (create, update, upload), so stored XSS payloads are stripped.
- **Demo identity**: an account switcher sends the selected seeded user as `X-User-Id`. This is a demo identity, not authentication.
- **Persistence**: SQLite by default; any Postgres URL can be supplied through `DATABASE_URL` (psycopg 3 is pinned).
- **Deep links**: the open document lives in `#/doc/<id>`, so refresh/back/forward work without server-side rewrites.

## Screenshots

| Home                                                          | Owner editor with version history                                        | Mobile                                        |
| ------------------------------------------------------------- | ------------------------------------------------------------------------ | --------------------------------------------- |
| ![Workspace with no document open](docs/screenshots/home.png) | ![Owner editor with the History panel open](docs/screenshots/editor.png) | ![Mobile layout](docs/screenshots/mobile.png) |

## Tech stack

| Layer      | Choice                                                                                                                                                                                                                     |
| ---------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Backend    | Python 3.12, FastAPI 0.168, Uvicorn, SQLAlchemy 2.1, Pydantic 2, `nh3` (HTML sanitizer), `mammoth` (`.docx` → HTML), `Markdown`, `xhtml2pdf` (PDF export), `python-multipart`                                              |
| Database   | SQLite by default (`backend/ajaia.db`); Postgres via `DATABASE_URL` with `psycopg[binary]`                                                                                                                                 |
| Frontend   | React 18, TypeScript 5.6, Vite 5 (only `react` / `react-dom` at runtime; no router library)                                                                                                                                |
| Tests      | pytest 9 + httpx (162 tests); frontend verified with `tsc --noEmit`, `vite build`, and an ad-hoc headless-browser pass                                                                                                     |
| Deployment | Durable free path: Render (backend, `render.yaml`) + Vercel (frontend, `frontend/vercel.json`) + Neon free Postgres; temporary live demo: single-origin runtime behind a free Cloudflare Quick Tunnel; optional Dockerfile |

## Repository layout

```
ajaia-docs/
├── README.md                 # this file
├── ARCHITECTURE.md           # design, tradeoffs, v2 ideas
├── AI_WORKFLOW.md            # how the project was produced with AI agents
├── SUBMISSION.md             # evaluator checklist, live URL, deliverables
├── LIVE_URL.md               # current live URL, processes, verification, caveats
├── render.yaml               # Render Blueprint: free Python web service for the backend
├── .gitignore                # Python, Node, SQLite, env files
├── backend/
│   ├── app/
│   │   ├── main.py           # app factory, CORS, 422 shape, lifespan init
│   │   ├── config.py         # env settings and limits (10 MB, title length)
│   │   ├── database.py       # engine/session, create_all, seed users
│   │   ├── models.py         # User, Document, DocumentShare, DocumentVersion
│   │   ├── schemas.py        # Pydantic request/response models
│   │   ├── deps.py           # DB session + X-User-Id dependency
│   │   ├── routes.py         # /api endpoints, version capture and restore
│   │   ├── pdf_utils.py      # sanitize-before-render PDF generation (xhtml2pdf)
│   │   └── html_utils.py     # sanitizer and .txt/.md/.docx → HTML conversion
│   ├── tests/                # pytest suite (isolated temp SQLite per test)
│   ├── requirements.txt      # pinned runtime + test dependencies
│   ├── pytest.ini
│   ├── .env.example
│   ├── Dockerfile            # optional container alternative
│   └── .gitignore
└── frontend/
    ├── src/
    │   ├── App.tsx           # accounts, lists, hash routing, create/upload/delete
    │   ├── api.ts            # typed API client, X-User-Id header, error normalization
    │   ├── types.ts          # types mirroring the API contract
    │   ├── components/       # Sidebar, DocumentEditor, Toolbar, SharePanel, HistoryPanel, icons
    │   ├── lib/format.ts     # date, initials, filename → title helpers
    │   ├── lib/sanitize.ts   # client-side defense-in-depth sanitizer for history previews
    │   ├── main.tsx          # React entry
    │   └── styles.css        # single responsive stylesheet
    ├── index.html
    ├── package.json / package-lock.json
    ├── vite.config.ts        # dev server pinned to port 5173
    ├── tsconfig.json
    ├── vercel.json           # Vite build + dist output
    ├── .env.example
    ├── README.md             # UI-specific notes
    └── .gitignore
```

## Demo users and the account switcher

The database seeds three users on every startup (existing users are left untouched):

| `X-User-Id` | Email              | Name    |
| ----------- | ------------------ | ------- |
| 1           | alice@ajaia.demo   | Alice   |
| 2           | bob@ajaia.demo     | Bob     |
| 3           | charlie@ajaia.demo | Charlie |

The frontend loads them from `GET /api/users` and shows a **Signed in as** selector in the sidebar. The choice is stored in `localStorage` (`ajaia-docs:selected-user`), defaults to the first user (Alice), and the selected user's id is sent as the `X-User-Id` header on every `/api/documents*` request. Switching accounts flushes unsaved edits first. Sharing is done against these emails: for example, Alice opens **Share** on a document and grants `bob@ajaia.demo` “Can view”; switch to Bob to see it under **Shared with me**.

**`X-User-Id` is a demo identity, not authentication.** There are no passwords or sessions; anyone who can call the API can claim any seeded user id. Do not expose this as-is to untrusted users.

## API reference

Base URL: `http://localhost:8000`. All endpoints are under `/api`. All document endpoints require the `X-User-Id` header; `/api/health` and `/api/users` are public. Request and response bodies are JSON unless noted.

| Method | Path                                                | Auth                                | Success                                     | Notes                                                                                                                                                                                                         |
| ------ | --------------------------------------------------- | ----------------------------------- | ------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------- |
| GET    | `/api/health`                                       | none                                | 200 `{status:"ok"}`                         | Render health check                                                                                                                                                                                           |
| GET    | `/api/users`                                        | none                                | 200 `User[]`                                | Seeded accounts, ordered by id                                                                                                                                                                                |
| GET    | `/api/documents`                                    | `X-User-Id`                         | 200 `{owned: Summary[], shared: Summary[]}` | Owned docs (`access:"owner"`) and docs shared with the caller (`access:"read"` or `"write"`), each newest-updated first                                                                                       |
| POST   | `/api/documents`                                    | `X-User-Id`                         | 201 `Detail`                                | Body optional: `{title?, content?}`. Content is sanitized HTML. Default title `Untitled document`                                                                                                             |
| POST   | `/api/documents/upload`                             | `X-User-Id`                         | 201 `Detail`                                | `multipart/form-data`: `file` (required) + optional `title`. `.txt`/`.md` (UTF-8) or `.docx`, ≤ 10 MB. Title defaults to the filename stem                                                                    |
| GET    | `/api/documents/{id}`                               | `X-User-Id`                         | 200 `Detail`                                | 404 if the document is missing or not related to the caller                                                                                                                                                   |
| PATCH  | `/api/documents/{id}`                               | `X-User-Id` (owner or write)        | 200 `Detail`                                | Body `{title?, content?}`; at least one field required. Updates `updated_at`                                                                                                                                  |
| GET    | `/api/documents/{id}/versions`                      | `X-User-Id` (owner, read, or write) | 200 `{versions: VersionSummary[]}`          | Newest first; metadata only, no content. 404 for missing/unrelated documents                                                                                                                                  |
| GET    | `/api/documents/{id}/versions/{version_id}`         | `X-User-Id` (owner, read, or write) | 200 `VersionDetail`                         | Adds the snapshot's sanitized HTML `content`. 404 if the version is missing or belongs to another document                                                                                                    |
| POST   | `/api/documents/{id}/versions/{version_id}/restore` | `X-User-Id` (owner or write)        | 200 `Detail`                                | Replaces the current title/content with the snapshot, updates `updated_at`, and appends a new snapshot attributed to the caller. Read access → 403 `{"detail":"You only have read access to this document."}` |
| GET    | `/api/documents/{id}/export/pdf`                    | `X-User-Id` (owner, read, or write) | 200 `application/pdf`                       | Renders the current title/content. `Content-Disposition: attachment; filename="<ascii-title>.pdf"` (fallback `document.pdf`). 500 `{"detail":"Could not generate PDF."}`. No mutation and no new version      |
| DELETE | `/api/documents/{id}`                               | `X-User-Id` (owner)                 | 204                                         | Cascades shares and version history                                                                                                                                                                           |
| POST   | `/api/documents/{id}/share`                         | `X-User-Id` (owner)                 | 200 `{shares: Share[]}`                     | Body `{email, permission:"read"                                                                                                                                                                               | "write"}`. Grants or updates access; returns the full share list |
| DELETE | `/api/documents/{id}/share/{user_id}`               | `X-User-Id` (owner)                 | 204                                         | Revokes that user's access                                                                                                                                                                                    |

### Shapes

```jsonc
// User
{ "id": 1, "email": "alice@ajaia.demo", "name": "Alice" }

// Summary (list rows)
{
  "id": 1,
  "title": "Untitled document",
  "owner": { "id": 1, "email": "alice@ajaia.demo", "name": "Alice" },
  "access": "owner",                     // "owner" | "read" | "write"
  "created_at": "2026-01-01T12:00:00Z",  // ISO-8601 UTC
  "updated_at": "2026-01-01T12:00:00Z"
}

// Detail (create / get / patch / upload)
{
  "id": 1,
  "title": "Untitled document",
  "owner": { "...": "User" },
  "access": "owner",
  "created_at": "...",
  "updated_at": "...",
  "content": "<p>Hello <strong>world</strong></p>",  // sanitized HTML
  "shares": [ { "user": { "...": "User" }, "permission": "read" } ]
}

// Share list returned by POST .../share
{ "shares": [ { "user": { "id": 2, "email": "bob@ajaia.demo", "name": "Bob" }, "permission": "read" } ] }

// VersionSummary (list rows; newest first)
{
  "id": 7,
  "document_id": 1,
  "title": "Project plan",
  "created_by": { "id": 1, "email": "alice@ajaia.demo", "name": "Alice" },  // or null if the author was deleted
  "created_at": "2026-01-01T12:00:00Z"
}

// VersionDetail (GET .../versions/{version_id})
{ "...": "VersionSummary fields", "content": "<p>Sanitized snapshot HTML</p>" }

// Version list
{ "versions": [ { "...": "VersionSummary" } ] }
```

- Document `content` is **HTML**, not Markdown. The editor reads/writes `innerHTML`; uploads are converted server-side (see below).
- `shares` is populated only when the caller is the owner; for `read`/`write` callers it is `[]`.
- Version snapshots store the title and sanitized HTML as they were at snapshot time. `created_by` is the user who created/edited/restored; deleting a user keeps their snapshots with `created_by: null`.
- Errors always have the shape `{"detail": "<message>"}` (validation errors are flattened to a single string).

### Status codes

| Code | When                                                                                                                                                                                                                                     |
| ---- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 400  | Upload is not `.txt`/`.md`/`.docx`, is empty, is not valid UTF-8 (`.txt`/`.md`), or is not a valid `.docx`; PATCH has neither `title` nor `content`; sharing with yourself                                                               |
| 401  | `X-User-Id` missing, non-integer, or not a seeded user                                                                                                                                                                                   |
| 403  | Authenticated user lacks permission: a `read` user PATCHing or restoring a version; a non-owner deleting, sharing, or revoking                                                                                                           |
| 404  | Document missing **or** no relationship to the caller (deliberately indistinguishable); a version id missing or belonging to another document (`{"detail":"Version not found."}`); share target email unknown; share to revoke not found |
| 413  | `content` or uploaded file exceeds 10 MB (content is measured as UTF-8 bytes)                                                                                                                                                            |
| 422  | Request validation: title blank or > 200 characters, invalid email/permission, missing upload file, invalid JSON, non-integer path id                                                                                                    |
| 500  | PDF rendering failed (`{"detail":"Could not generate PDF."}`); the document remains readable                                                                                                                                             |

### Behavior details

- **Titles** are trimmed and must be 1–200 characters. Omitted titles default to `Untitled document` (create/upload fallback).
- **Uploads**: only the final path component of the filename is used; extension matching is case-insensitive. The file is read up to 10 MB + 1 byte. `.txt` → blank lines separate `<p>` paragraphs, single newlines become `<br>`, and all HTML is escaped; a UTF-8 BOM is stripped. `.md` → Markdown (with fenced code and sane lists) → sanitized HTML. `.docx` → `mammoth` conversion → sanitized HTML, preserving headings, bold/italic/underline, bulleted and numbered lists, and tables. Images embedded in `.docx` files are dropped, and malformed `.docx` input returns 400. All three paths run through the sanitizer.
- **Sanitization**: only `p div br h1–h6 strong b em i u ul ol li blockquote code pre a` plus table structure (`table thead tbody tfoot tr th td`) survive; the only attribute is `href` on links with `http`/`https`/`mailto` schemes; `script`/`style` elements are removed with their contents; comments are stripped; links get `rel="noopener noreferrer"`. Unknown tags are stripped, not escaped.
- **Sharing** is upsert-style: granting a second time changes the permission. Unknown emails return 404; sharing with the owner returns 400.
- **Version snapshots** are appended on create, upload, PATCH only when the title or the sanitized content actually changes, and on every restore (a restore always appends, even if the document already matches the snapshot). Each snapshot records the title, content, author, and time. After each append, snapshots beyond the newest 50 for that document are pruned. There are no manual snapshots, labels, diffs, or per-snapshot deletion.
- **Restore** sets the document's current title and content to the snapshot, updates `updated_at`, and returns the same `Detail` shape as `GET /api/documents/{id}`. It does not create a new document, does not change sharing, and the previous current state remains recoverable because a snapshot of the restored state is appended. The new snapshot is attributed to the user who performed the restore.
- **PDF export** renders the current title as an `<h1>` plus the sanitized HTML body with `xhtml2pdf` (A4, Helvetica base fonts). The content is re-sanitized and `<script>`/`<style>` blocks are removed immediately before rendering; the sanitizer's allow-list leaves no images, style blocks, or other external resources in the markup. Filenames are reduced to ASCII letters, digits, dots, dashes, and underscores (fallback `document.pdf`). The endpoint is read-only: it changes neither the document, `updated_at`, nor snapshots.
- **CORS**: `ALLOWED_ORIGINS` is an exact-origin allow-list; allowed headers are `X-User-Id` and `Content-Type`, and allowed methods are GET, POST, PATCH, DELETE, OPTIONS. No cookies/credentials are used.

## Tests

```bash
cd backend
.venv/bin/python -m pytest -q      # or: pytest -q (with the venv activated)
```

Expected: **162 passed** (1 warning from the test client dependency). Each test gets its own temporary SQLite database, so the dev database is untouched. The suite covers documents CRUD and permission rules, HTML sanitization, upload conversion and limits (`.txt`, `.md`, `.docx`), sharing, CORS/config, health/users, error shapes, version snapshots/retention/restore/permissions, PDF export rendering/permissions/failure/no-mutation, and optional single-origin static serving.

Frontend checks:

```bash
cd frontend
npm run typecheck    # tsc --noEmit
npm run build        # tsc --noEmit && vite build → dist/
```

There is no automated frontend unit/E2E suite in the repository. The UI was exercised with temporary headless-Chromium/Playwright scripts against the real backend (account persistence, autosave/overlapping saves/failed-save retry, upload conversion and guards, sharing, read-only/write UIs, 404 handling, delete, mobile layout, and in v2 the history list/preview/restore and PDF download) plus the typecheck/build above. Those scripts are not committed; the final v2 QA pass is recorded in [AI_WORKFLOW.md](AI_WORKFLOW.md) and [SUBMISSION.md](SUBMISSION.md).

## Deployment (free tier)

### Durable deployment: Render + Vercel + Neon (recommended)

The Quick Tunnel demo below is temporary and dies when this machine is off. For a **durable** free deployment that survives this machine being off, run the backend on Render, the frontend on Vercel, and a free Postgres database on **Neon** for persistence. All three have free tiers; no paid service is required. This is the deployment direction requested by the user after the initial tunnel demo was verified.

**Not yet deployed from this environment**: no Render/Vercel/Neon credentials or git remote are available here, so these steps are documented rather than executed. The current live URL is the temporary tunnel; the durable URLs should be recorded in [SUBMISSION.md](SUBMISSION.md) once provider accounts are connected.

**Why Postgres**: Render's free web services have an **ephemeral filesystem** — a SQLite file is lost on every redeploy, restart, or spin-down, so demo documents would disappear. Render's own free Postgres is time-limited (it expires after 30 days under Render's current terms). Neon's free Postgres tier is therefore the recommended durable store. `DATABASE_URL` is the only change needed; the app creates tables and seed users on startup (no migrations).

**GitHub Pages cannot host this app**: Pages serves static files only and cannot run the FastAPI backend (or SQLite/Postgres). The frontend is a static Vite build and can be served by Vercel, but the API must run on a host such as Render.

Steps:

1. **Create the database (Neon)**: sign up at Neon, create a project and database, and copy its Postgres connection string (it usually ends with `?sslmode=require`). Use it as Render's `DATABASE_URL`. Point it at an empty database; tables and seed users are created on first startup. `postgres://` and `postgresql://` URLs are accepted and routed through `psycopg[binary]`.
2. **Push the repository**: create a GitHub (or GitLab) repository and push this folder. If it is not a git repository yet, run `git init`, add the remote, and make an initial commit.
3. **Deploy the backend on Render**: **New → Blueprint**, pick the repository, and apply [render.yaml](render.yaml) (one free Python web service, root directory `backend`). Set `DATABASE_URL` to the Neon string. Leave `ALLOWED_ORIGINS` as the placeholder until the Vercel URL exists. Copy the resulting backend URL, e.g. `https://ajaia-docs-api.onrender.com`.
4. **Deploy the frontend on Vercel**: **Add New → Project**, import the repository, set **Root Directory** to `frontend`, and add the build-time variable `VITE_API_BASE_URL=https://<your-render-service>.onrender.com` for Production (and Preview if used). Deploy. Copy the resulting frontend origin, e.g. `https://ajaia-docs.vercel.app`.
5. **Sync CORS**: set Render's `ALLOWED_ORIGINS` to the **exact** Vercel production origin (scheme + host, no trailing slash; comma-separate multiple origins such as Preview URLs). Saving restarts the Render service. If `VITE_API_BASE_URL` later changes, redeploy the Vercel frontend; if the Vercel origin changes, update `ALLOWED_ORIGINS` again. The order matters: backend first, then frontend build, then `ALLOWED_ORIGINS`.
6. **Verify**: open the Vercel URL, switch accounts, create/edit a document, confirm it survives a Render restart, then check version history and PDF export. Record the public URL in [SUBMISSION.md](SUBMISSION.md).

| Where  | Variable            | Value                                                                          |
| ------ | ------------------- | ------------------------------------------------------------------------------ |
| Render | `DATABASE_URL`      | Neon Postgres connection string                                                |
| Render | `ALLOWED_ORIGINS`   | Exact Vercel origin(s), comma-separated                                        |
| Render | `PYTHON_VERSION`    | `3.12.3` (already in `render.yaml`)                                            |
| Vercel | `VITE_API_BASE_URL` | Render backend origin, e.g. `https://ajaia-docs-api.onrender.com` (build time) |
| Vercel | Root Directory      | `frontend`                                                                     |

Render's free web service still sleeps after inactivity and cold-starts on the next request; this affects latency, not data, once Postgres is used. The detailed Render/Vercel configuration notes below match the Blueprint and [frontend/vercel.json](frontend/vercel.json).

### Temporary live demo (current; free Quick Tunnel)

**Live URL: <https://excited-screensavers-donation-worked.trycloudflare.com>** — the currently reachable demo, running as a **single-origin** app (built frontend served by the FastAPI process) behind a free, account-less **Cloudflare Quick Tunnel**. The public checklist was done through this URL (static page, assets, health, create/edit, versions, restore, PDF). Full details, process ids, verification, and stop/restart commands are in [LIVE_URL.md](LIVE_URL.md).

This URL is for external testing, **not a durable deployment**: it is **temporary and machine-bound**. The hostname changes whenever the tunnel restarts, the URL dies if this machine sleeps or loses network, and anyone with the URL can write documents because the demo has no real authentication. No paid service is used. The tunnel forwards only the app port; the DSH Web GUI and other local services are not exposed. Use the Render + Vercel + Neon path above for persistence when this machine is off.

### Free single-origin runtime (what the live demo runs)

Serving the built SPA and the API from one FastAPI process avoids a second host and CORS; it is the cheapest way to get a free public URL with a tunnel.

```bash
# 1. Build the frontend for same-origin requests (the empty value is required;
#    frontend/.env sets http://localhost:8000 for local development).
cd frontend
VITE_API_BASE_URL= npm run build

# 2. Run the backend with the built frontend mounted at / (API stays at /api).
cd ../backend
FRONTEND_DIST=../frontend/dist .venv/bin/python -m uvicorn app.main:app \
  --host 127.0.0.1 --port 8010

# 3. In another terminal, expose it for free with a Cloudflare Quick Tunnel
#    (prints a random https://<name>.trycloudflare.com URL; no account needed).
cloudflared tunnel --url http://127.0.0.1:8010
```

Open `http://127.0.0.1:8010` locally, or the printed tunnel URL publicly. `FRONTEND_DIST` is validated at startup (it must be a directory containing `index.html`); an invalid path fails fast with a clear error. `ALLOWED_ORIGINS` is not needed for same-origin requests. `cloudflared` is not vendored; if it is missing, download the release binary (see [LIVE_URL.md](LIVE_URL.md)). As a tunnel fallback, `npx localtunnel --port 8010` also works but is equally temporary. The exact scripts used for the live instance live in the git-ignored `.run/` directory (`start-backend.sh`, `start-tunnel.sh`). Any tunnel URL is ephemeral; use the Render + Vercel + Neon path above for a permanent deployment.

### Backend → Render: detailed configuration

1. Push this repository to GitHub/GitLab. (If the folder is not a Git repository yet, run `git init`, add your remote, and make an initial commit before pushing.)
2. In Render: **New → Blueprint**, choose the repository, and apply. [render.yaml](render.yaml) defines one free Python web service:
   - root directory `backend`
   - build command `pip install -r requirements.txt`
   - start command `uvicorn app.main:app --host 0.0.0.0 --port $PORT`
   - health check `/api/health`
   - `PYTHON_VERSION=3.12.3`, `DATABASE_URL=sqlite:///./ajaia.db`, and an `ALLOWED_ORIGINS` placeholder
3. After the Vercel frontend exists (next section), set `ALLOWED_ORIGINS` on the Render service to the exact Vercel origin, e.g. `https://ajaia-docs.vercel.app`. Comma-separate multiple origins. Redeploy/restart after changing it.
4. Note the backend URL, e.g. `https://ajaia-docs-api.onrender.com`; that becomes `VITE_API_BASE_URL` on Vercel.

Render's free web services spin down after inactivity (the first request then cold-starts) and have an **ephemeral filesystem**: the SQLite database is reset on every redeploy, restart, or spin-down, so demo-created documents will disappear. Set `DATABASE_URL` to the Neon Postgres connection string to keep data; the Blueprint's comments also explain the swap.

### Frontend → Vercel: detailed configuration

1. In Vercel: **Add New → Project**, import the repository.
2. Set **Root Directory** to `frontend` (important: `vercel.json` lives there and the repo root has no frontend build).
3. Framework preset: Vite; build command `npm run build` (runs `tsc --noEmit` first); output directory `dist` — these come from [frontend/vercel.json](frontend/vercel.json).
4. Add the build-time environment variable `VITE_API_BASE_URL=https://<your-render-service>.onrender.com` for Production (and Preview if you use it). Changing it requires a redeploy.
5. Deploy, then copy the resulting origin (e.g. `https://ajaia-docs.vercel.app`) into the Render service's `ALLOWED_ORIGINS`.

Hash routing (`#/doc/<id>`) means no SPA rewrite/fallback rules are needed. For local production-bundle checks, `npm run preview` serves on port 4173; add `http://localhost:4173` to `ALLOWED_ORIGINS` if the API should accept that origin.

### Switch from SQLite to Postgres

Set `DATABASE_URL` (locally in `backend/.env`; on Render under Environment) to a Postgres connection string:

```bash
DATABASE_URL=postgresql://USER:PASSWORD@HOST:5432/DBNAME
```

`postgres://` and `postgresql://` URLs are accepted and rewritten to `postgresql+psycopg://`; `psycopg[binary]` is already in `requirements.txt`. On startup the app creates missing tables and seed users. There are no migrations, so point it at an empty database (or one with a compatible schema). Remember that Render's free Postgres is time-limited (it expires after 30 days under current Render terms) — **Neon's free Postgres tier is the recommended durable option**; Supabase works the same way.

### Optional Docker alternative

The primary backend deployment is Render; [backend/Dockerfile](backend/Dockerfile) is provided for container hosts:

```bash
docker build -t ajaia-docs-api backend
docker run --rm -p 8000:8000 -e ALLOWED_ORIGINS=http://localhost:5173 ajaia-docs-api
```

It is a `python:3.12-slim` image that installs `requirements.txt` and runs `uvicorn app.main:app --host 0.0.0.0 --port $PORT` (default `PORT=8000`). For a durable SQLite file, mount a volume at `/data` and set `DATABASE_URL=sqlite:////data/ajaia.db`.

## Known limitations and non-goals

- **Not real authentication**: `X-User-Id` is trusted as-is. No passwords, sessions, OAuth, API keys, or per-user tokens. The three users are fixed seeds; there is no signup.
- **No realtime collaboration**: no WebSockets/SSE, presence, cursors, or live updates. Autosave, flush-before-switch, and an in-flight revision guard protect a single tab's edits; across tabs/users the server is **last-write-wins**, so a later PATCH silently overwrites an earlier one. Version history preserves snapshots that can be restored, but there is no conflict detection, merging, or diff UI.
- **Version history is automatic snapshots only**: at most 50 snapshots per document (older ones are pruned); no manual snapshot/naming, labels, comments, diff/compare view, per-version deletion, or configurable retention. An edit only snapshots when the title or sanitized content actually changes. Deleting a document deletes its history. Restore replaces the current state (it does not merge).
- **PDF export is export only**: no PDF import; no images (the editor has no image support and `.docx` images are dropped); output is print/format-oriented rather than a pixel-perfect copy of the on-screen editor, and the built-in PDF fonts cover **Latin-1 only**, so Cyrillic, CJK, and other non-Latin text may render as boxes. Export does not create a version.
- **SQLite on Render's free tier is ephemeral** (and the free service sleeps); use the Neon Postgres connection string for durable data. Postgres is supported but no migrations are provided.
- **Live demo is temporary and unauthenticated**: the Cloudflare Quick Tunnel URL is free but machine-bound and changes when the tunnel restarts; anyone with the URL can create, edit, restore, and export documents. It is for external testing only — use the durable Render + Vercel path for anything permanent.
- **Uploads** are limited to `.txt`/`.md` (UTF-8) and `.docx` up to 10 MB. No `.pdf`, images, attachments, or other archive formats. `.docx` conversion is formatting-focused: images are dropped (and there is no image UI), tables are preserved as HTML but cannot be structurally edited from the toolbar, and complex Word features (footnotes, comments, headers/footers, custom styles) are not reproduced. Markdown support is basic (`fenced_code`, `sane_lists`); no Markdown tables or footnotes.
- **Editor**: `contentEditable` + the legacy `document.execCommand`, so exact formatting behavior varies slightly by browser and there is no table/image/link insertion UI (imported `.docx` tables and safe links in pasted HTML are retained). Formatting controls are intentionally small.
- **Sharing**: by seeded email only, two permission levels, no link sharing, no ownership transfer, no public documents.
- **No search, pagination, tags, comments, notifications, or audit log**; document lists are returned in full.
- **No automated frontend test suite** in the repo (typecheck/build + the ad-hoc headless pass described above).
- **No rate limiting or abuse protection**; fine for a demo, not for an untrusted public deployment.
