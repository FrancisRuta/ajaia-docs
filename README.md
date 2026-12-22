# Ajaia Docs

A lightweight collaborative document editor: create rich-text documents, edit them with autosave, upload `.txt` / `.md` files, and share documents with seeded demo users. The backend is **FastAPI + SQLAlchemy + SQLite**, the frontend is **React + TypeScript + Vite**.

This root README is the authoritative guide. The frontend also has a [frontend/README.md](frontend/README.md) with UI-specific detail, and [ARCHITECTURE.md](ARCHITECTURE.md) explains the design and tradeoffs.

## Features

- **Documents**: create, open, rename, delete (with confirmation), in an Owned / Shared-with-me sidebar.
- **Rich-text editing** on a `contentEditable` surface with bold, italic, underline, paragraph/H1/H2/H3, bulleted and numbered lists. Formatting buttons show active state and are disabled for read-only documents.
- **Autosave** ~800 ms after the last edit, plus manual Save and Ctrl/Cmd+S. The editor shows `Saved`, `Unsaved changes`, `Saving…`, or `Save failed — retry`. Pending edits are flushed before switching documents/accounts and before leaving the page.
- **Upload**: `.txt` and `.md` files only, up to **2 MB**. The sidebar upload control has `accept=".txt,.md"` and shows the helper text “.txt or .md, up to 2 MB”; the same limit is stated in the empty-editor state and enforced by both client and server. `.txt` becomes escaped paragraphs; `.md` is rendered as Markdown, then sanitized.
- **Seeded-user sharing**: an owner can grant **Can view** (`read`) or **Can edit** (`write`) access by email and revoke it. Shared users see the document in their sidebar; read-only users get a view-only editor and write users can edit/rename but cannot share or delete.
- **HTML safety**: document content is treated as HTML and passed through a server-side allow-list sanitizer on every write (create, update, upload), so stored XSS payloads are stripped.
- **Demo identity**: an account switcher sends the selected seeded user as `X-User-Id`. This is a demo identity, not authentication.
- **Persistence**: SQLite by default; any Postgres URL can be supplied through `DATABASE_URL` (psycopg 3 is pinned).
- **Deep links**: the open document lives in `#/doc/<id>`, so refresh/back/forward work without server-side rewrites.

## Screenshots

| Home | Owner editor | Mobile |
| --- | --- | --- |
| ![Empty workspace](docs/screenshots/home.png) | ![Owner editing a document](docs/screenshots/editor.png) | ![Mobile layout](docs/screenshots/mobile.png) |

## Tech stack

| Layer | Choice |
| --- | --- |
| Backend | Python 3.12, FastAPI 0.168, Uvicorn, SQLAlchemy 2.1, Pydantic 2, `nh3` (HTML sanitizer), `Markdown`, `python-multipart` |
| Database | SQLite by default (`backend/ajaia.db`); Postgres via `DATABASE_URL` with `psycopg[binary]` |
| Frontend | React 18, TypeScript 5.6, Vite 5 (only `react` / `react-dom` at runtime; no router library) |
| Tests | pytest 9 + httpx (117 tests); frontend verified with `tsc --noEmit`, `vite build`, and an ad-hoc headless-browser pass |
| Deployment | Render (backend, `render.yaml`) + Vercel (frontend, `frontend/vercel.json`); optional Dockerfile |

## Repository layout

```
ajaia-docs/
├── README.md                 # this file
├── ARCHITECTURE.md           # design, tradeoffs, v2 ideas
├── render.yaml               # Render Blueprint: free Python web service for the backend
├── .gitignore                # Python, Node, SQLite, env files
├── backend/
│   ├── app/
│   │   ├── main.py           # app factory, CORS, 422 shape, lifespan init
│   │   ├── config.py         # env settings and limits (2 MB, title length)
│   │   ├── database.py       # engine/session, create_all, seed users
│   │   ├── models.py         # User, Document, DocumentShare
│   │   ├── schemas.py        # Pydantic request/response models
│   │   ├── deps.py           # DB session + X-User-Id dependency
│   │   ├── routes.py         # /api endpoints
│   │   └── html_utils.py     # sanitizer and .txt/.md → HTML conversion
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
    │   ├── components/       # Sidebar, DocumentEditor, Toolbar, SharePanel, icons
    │   ├── lib/format.ts     # date, initials, filename → title helpers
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

Open http://localhost:5173. The dev server is pinned to that port. `VITE_API_BASE_URL` is read at **build time** by Vite; restart the dev server (or rebuild for production) after changing it. The default when unset is `http://localhost:8000`.

> Troubleshooting on this machine: if `npm install` fails with `EACCES` while reading the user-level npm cache (root-owned files under `~/.npm`), use a temporary cache: `npm install --cache /tmp/ajaia-docs-npm-cache`. This is a local environment issue, not a project requirement.

### Environment variables

| Variable | Where | Default | Purpose |
| --- | --- | --- | --- |
| `DATABASE_URL` | backend | `sqlite:///./ajaia.db` | SQLAlchemy URL. `sqlite:///...` or a Postgres URL. `postgres://` and `postgresql://` are normalized to `postgresql+psycopg://`. |
| `ALLOWED_ORIGINS` | backend | `http://localhost:5173` | Comma-separated CORS allow-list of exact browser origins. Add the real frontend origin in production. |
| `VITE_API_BASE_URL` | frontend (build time) | `http://localhost:8000` | Base URL of the API. No trailing slash needed (one is stripped). |

Each side ships a `.env.example`; copy it to `.env`. Environment files are git-ignored, examples are not.

## Demo users and the account switcher

The database seeds three users on every startup (existing users are left untouched):

| `X-User-Id` | Email | Name |
| --- | --- | --- |
| 1 | alice@ajaia.demo | Alice |
| 2 | bob@ajaia.demo | Bob |
| 3 | charlie@ajaia.demo | Charlie |

The frontend loads them from `GET /api/users` and shows a **Signed in as** selector in the sidebar. The choice is stored in `localStorage` (`ajaia-docs:selected-user`), defaults to the first user (Alice), and the selected user's id is sent as the `X-User-Id` header on every `/api/documents*` request. Switching accounts flushes unsaved edits first. Sharing is done against these emails: for example, Alice opens **Share** on a document and grants `bob@ajaia.demo` “Can view”; switch to Bob to see it under **Shared with me**.

**`X-User-Id` is a demo identity, not authentication.** There are no passwords or sessions; anyone who can call the API can claim any seeded user id. Do not expose this as-is to untrusted users.

## API reference

Base URL: `http://localhost:8000`. All endpoints are under `/api`. All document endpoints require the `X-User-Id` header; `/api/health` and `/api/users` are public. Request and response bodies are JSON unless noted.

| Method | Path | Auth | Success | Notes |
| --- | --- | --- | --- | --- |
| GET | `/api/health` | none | 200 `{status:"ok"}` | Render health check |
| GET | `/api/users` | none | 200 `User[]` | Seeded accounts, ordered by id |
| GET | `/api/documents` | `X-User-Id` | 200 `{owned: Summary[], shared: Summary[]}` | Owned docs (`access:"owner"`) and docs shared with the caller (`access:"read"` or `"write"`), each newest-updated first |
| POST | `/api/documents` | `X-User-Id` | 201 `Detail` | Body optional: `{title?, content?}`. Content is sanitized HTML. Default title `Untitled document` |
| POST | `/api/documents/upload` | `X-User-Id` | 201 `Detail` | `multipart/form-data`: `file` (required) + optional `title`. `.txt`/`.md`, UTF-8, ≤ 2 MB. Title defaults to the filename stem |
| GET | `/api/documents/{id}` | `X-User-Id` | 200 `Detail` | 404 if the document is missing or not related to the caller |
| PATCH | `/api/documents/{id}` | `X-User-Id` (owner or write) | 200 `Detail` | Body `{title?, content?}`; at least one field required. Updates `updated_at` |
| DELETE | `/api/documents/{id}` | `X-User-Id` (owner) | 204 | Cascades shares |
| POST | `/api/documents/{id}/share` | `X-User-Id` (owner) | 200 `{shares: Share[]}` | Body `{email, permission:"read"|"write"}`. Grants or updates access; returns the full share list |
| DELETE | `/api/documents/{id}/share/{user_id}` | `X-User-Id` (owner) | 204 | Revokes that user's access |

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
```

- Document `content` is **HTML**, not Markdown. The editor reads/writes `innerHTML`; uploads are converted server-side (see below).
- `shares` is populated only when the caller is the owner; for `read`/`write` callers it is `[]`.
- Errors always have the shape `{"detail": "<message>"}` (validation errors are flattened to a single string).

### Status codes

| Code | When |
| --- | --- |
| 400 | Upload is not `.txt`/`.md`, is empty, or is not valid UTF-8; PATCH has neither `title` nor `content`; sharing with yourself |
| 401 | `X-User-Id` missing, non-integer, or not a seeded user |
| 403 | Authenticated user lacks permission: a `read` user PATCHing; a non-owner deleting, sharing, or revoking |
| 404 | Document missing **or** no relationship to the caller (deliberately indistinguishable); share target email unknown; share to revoke not found |
| 413 | `content` or uploaded file exceeds 2 MB (content is measured as UTF-8 bytes) |
| 422 | Request validation: title blank or > 200 characters, invalid email/permission, missing upload file, invalid JSON, non-integer path id |

### Behavior details

- **Titles** are trimmed and must be 1–200 characters. Omitted titles default to `Untitled document` (create/upload fallback).
- **Uploads**: only the final path component of the filename is used; extension matching is case-insensitive. A UTF-8 BOM is stripped. `.txt` → blank lines separate `<p>` paragraphs, single newlines become `<br>`, and all HTML is escaped. `.md` → Markdown (with fenced code and sane lists) → sanitized HTML. Both paths run through the sanitizer.
- **Sanitization**: only `p div br h1–h6 strong b em i u ul ol li blockquote code pre a` survive; the only attribute is `href` on links with `http`/`https`/`mailto` schemes; `script`/`style` elements are removed with their contents; comments are stripped; links get `rel="noopener noreferrer"`. Unknown tags are stripped, not escaped.
- **Sharing** is upsert-style: granting a second time changes the permission. Unknown emails return 404; sharing with the owner returns 400.
- **CORS**: `ALLOWED_ORIGINS` is an exact-origin allow-list; allowed headers are `X-User-Id` and `Content-Type`, and allowed methods are GET, POST, PATCH, DELETE, OPTIONS. No cookies/credentials are used.

## Tests

```bash
cd backend
.venv/bin/python -m pytest -q      # or: pytest -q (with the venv activated)
```

Expected: **117 passed**. Each test gets its own temporary SQLite database, so the dev database is untouched. The suite covers documents CRUD and permission rules, HTML sanitization, upload conversion and limits, sharing, CORS/config, health/users, and error shapes.

Frontend checks:

```bash
cd frontend
npm run typecheck    # tsc --noEmit
npm run build        # tsc --noEmit && vite build → dist/
```

There is no automated frontend unit/E2E suite in the repository. The UI was exercised with a temporary headless-Chromium script against the real backend (account persistence, autosave/overlapping saves/failed-save retry, upload conversion and guards, sharing, read-only/write UIs, 404 handling, delete, mobile layout) plus the typecheck/build above.

## Deployment (free tier)

The repository ships a Render Blueprint for the backend and a Vercel config for the frontend.

### Backend → Render

1. Push this repository to GitHub/GitLab. (If the folder is not a Git repository yet, run `git init`, add your remote, and make an initial commit before pushing.)
2. In Render: **New → Blueprint**, choose the repository, and apply. [render.yaml](render.yaml) defines one free Python web service:
   - root directory `backend`
   - build command `pip install -r requirements.txt`
   - start command `uvicorn app.main:app --host 0.0.0.0 --port $PORT`
   - health check `/api/health`
   - `PYTHON_VERSION=3.12.3`, `DATABASE_URL=sqlite:///./ajaia.db`, and an `ALLOWED_ORIGINS` placeholder
3. Deploy the frontend first (or use a temporary value), then set `ALLOWED_ORIGINS` on the Render service to the exact Vercel origin, e.g. `https://ajaia-docs.vercel.app`. Comma-separate multiple origins. Redeploy/restart after changing it.
4. Note the backend URL, e.g. `https://ajaia-docs-api.onrender.com`; that becomes `VITE_API_BASE_URL` on Vercel.

Render's free web services spin down after inactivity (the first request then cold-starts) and have an **ephemeral filesystem**: the SQLite database is reset on every redeploy, restart, or spin-down, so demo-created documents will disappear. The Blueprint's comments explain how to swap in Postgres.

### Frontend → Vercel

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

`postgres://` and `postgresql://` URLs are accepted and rewritten to `postgresql+psycopg://`; `psycopg[binary]` is already in `requirements.txt`. On startup the app creates missing tables and seed users. There are no migrations, so point it at an empty database (or one with a compatible schema). Remember that Render's free Postgres is time-limited (check Render's current terms) — any managed Postgres such as Neon or Supabase works the same way.

### Optional Docker alternative

The primary backend deployment is Render; [backend/Dockerfile](backend/Dockerfile) is provided for container hosts:

```bash
docker build -t ajaia-docs-api backend
docker run --rm -p 8000:8000 -e ALLOWED_ORIGINS=http://localhost:5173 ajaia-docs-api
```

It is a `python:3.12-slim` image that installs `requirements.txt` and runs `uvicorn app.main:app --host 0.0.0.0 --port $PORT` (default `PORT=8000`). For a durable SQLite file, mount a volume at `/data` and set `DATABASE_URL=sqlite:////data/ajaia.db`.

## Known limitations and non-goals

- **Not real authentication**: `X-User-Id` is trusted as-is. No passwords, sessions, OAuth, API keys, or per-user tokens. The three users are fixed seeds; there is no signup.
- **No realtime collaboration**: no WebSockets/SSE, presence, cursors, or live updates. Autosave, flush-before-switch, and an in-flight revision guard protect a single tab's edits; across tabs/users the server is **last-write-wins**, so a later PATCH silently overwrites an earlier one. No conflict detection, merging, or version history.
- **SQLite on Render's free tier is ephemeral** (and the free service sleeps); this is a demo deployment, not durable storage. Postgres is supported but no migrations are provided.
- **Uploads** are limited to UTF-8 `.txt`/`.md` up to 2 MB. No `.docx`, `.pdf`, images, attachments, or zip archives. Markdown support is basic (`fenced_code`, `sane_lists`); no tables, footnotes, etc.
- **Editor**: `contentEditable` + the legacy `document.execCommand`, so exact formatting behavior varies slightly by browser and there is no tables/images/links UI (links in pasted HTML are retained when safe). Formatting is intentionally small.
- **Sharing**: by seeded email only, two permission levels, no link sharing, no ownership transfer, no public documents.
- **No search, pagination, tags, comments, notifications, or audit log**; document lists are returned in full.
- **No automated frontend test suite** in the repo (typecheck/build + the ad-hoc headless pass described above).
- **No rate limiting or abuse protection**; fine for a demo, not for an untrusted public deployment.
