# Architecture

Ajaia Docs is a small full-stack demo: a FastAPI JSON API backed by SQLite and a React/TypeScript single-page editor. This document records the priorities, the important flows, and the tradeoffs we deliberately accepted.

## Priorities

1. **Correct permissions and safe content** — an unrelated user must not learn that a document exists; read-only users must not edit; stored HTML must not become XSS.
2. **A complete editing loop** — create/open/edit/autosave/upload/share/delete, including failure states (save retry, upload errors).
3. **Small surface area** — one page, one process, few dependencies, SQLite by default, no workers or caches.
4. **A free-tier deployment path** with its limitations stated plainly, and **verifiability** through real tests and builds.

## System overview

```
React SPA (Vite, hash routes #/doc/<id>)
  │ fetch JSON/multipart + X-User-Id; CORS limited to ALLOWED_ORIGINS
  ▼
FastAPI (uvicorn)
  ├─ /api/health, /api/users            public
  ├─ /api/documents*, /api/.../share    X-User-Id required
  │    ├─ deps.get_current_user → users
  │    ├─ _resolve_document → owner_id / document_shares (+ 404 vs 403)
  │    ├─ html_utils.sanitize_html on every write
  │    └─ upload: .txt/.md → text_to_html / markdown_to_html → sanitize
  └─ SQLAlchemy 2 ORM ── SQLite (default) or Postgres via psycopg 3
```

No server-side rendering, sessions, caches, queues, or workers. The API is stateless apart from the database; the SPA keeps UI state in memory and the open document id in `location.hash`.

## Data model

- **users**: `id`, `email` (unique), `name`. Three seeded users (`alice`/`bob`/`charlie` @ `ajaia.demo`), inserted idempotently at startup.
- **documents**: `id`, `owner_id` → users, `title` (≤ 200), `content` (sanitized HTML), `created_at`, `updated_at` (UTC, ISO `Z` on the wire), owner relationship.
- **document_shares**: `id`, `document_id` → documents, `shared_with_user_id` → users, `permission` (`read` | `write`, DB CHECK), unique on (document, user). FKs cascade; SQLite runs with `PRAGMA foreign_keys=ON`.

One owner per document; shares are a join table. Lists are derived: `owned` = caller's documents, `shared` = documents shared with the caller but not owned by them. Schema is created with `create_all`; no migration framework. `updated_at` changes on every PATCH.

## Identity and authorization

Identity is the `X-User-Id` header: an integer looked up in `users`. Missing, non-integer, or unknown ids → 401. `/api/users` and `/api/health` are public so the SPA can discover the demo accounts. **This is a demo identity mechanism, not authentication** — a real deployment would derive the user from a signed session/OAuth token. It was chosen to make the seeded-user sharing model demonstrable without a login UI, while keeping the permission checks real.

`routes._resolve_document` centralizes access: owner → `"owner"`; else a share row → `"read"`/`"write"`; missing document **or** no relationship → **404** (existence is not leaked); a related caller with insufficient permission → **403**.

| Action | owner | write | read | unrelated |
| --- | --- | --- | --- | --- |
| Appears in `GET /api/documents` | owned | shared | shared | no |
| `GET /api/documents/{id}` | yes | yes | yes | 404 |
| PATCH title/content | yes | yes | 403 | 404 |
| Delete, share, revoke | yes | 403 | 403 | 404 |
| `shares` in detail response | populated | `[]` | `[]` | — |

The UI mirrors this (read → view-only editor, write → edit but no Share/Delete, owner → everything). UI gating is convenience; the server is the boundary.

## Request flow (typical edit)

1. SPA loads seeded users, stores the selected id in `localStorage`, sends it as `X-User-Id` on every document call, and fills Owned/Shared lists from `GET /api/documents`.
2. Opening a document fetches `GET /api/documents/{id}`; the returned HTML becomes the editor's initial `innerHTML`; the id goes in the hash.
3. Editing marks a local revision dirty and debounces a save (~800 ms). Save sends `PATCH /api/documents/{id}` with `{title, content: innerHTML}`.
4. The server checks access, validates, sanitizes, updates `updated_at`, and returns the full detail. The SPA uses the response for metadata only — it never writes returned content back into the editable DOM.
5. Sharing/revoking calls `POST .../share` or `DELETE .../share/{user_id}` and refreshes the owner-visible share list.
6. Switching documents/accounts, creating, uploading, deleting the open document, and browser Back flush pending saves first; a failed flush aborts the navigation.

Errors are always `{"detail": "<string>"}`; 422 validation errors are flattened by an exception handler.

## HTML safety and upload conversion

Stored content is HTML because the editor is `contentEditable`. Every write path (create, PATCH, upload) runs `html_utils.sanitize_html` (`nh3`):

- Allow-list tags: `p div br h1–h6 strong b em i u ul ol li blockquote code pre a`; only `href` on `<a>`, with `http`/`https`/`mailto` schemes (relative URLs denied), plus `rel="noopener noreferrer"`.
- `script`/`style` are removed with their contents; comments and all other tags/attributes are stripped.

Sanitizing on **write** means reads need no cleaning; the tradeoff is that pre-existing rows are not retroactively cleaned until rewritten.

Uploads are converted server-side: `.txt` → escaped paragraphs (blank lines split `<p>`, single newlines → `<br>`); `.md` → Markdown (`fenced_code`, `sane_lists`) → sanitized HTML. Only the final path component of the client filename is used, extensions match case-insensitively, BOM is stripped, and the read is capped at 2 MB + 1 byte. The sanitizer runs on both upload paths as a final safety net.

## Autosave and last-write-wins

Saves are debounced (~800 ms) with a revision counter and an in-flight promise:

- Each local edit increments a revision; a save captures the revision it sends.
- Overlapping saves coalesce around the in-flight request. Responses update metadata but never the editable DOM, so a slow response cannot overwrite newer typing. Edits arriving mid-flight mark the document unsaved and schedule another pass; manual Save/flush loops until the latest revision is acknowledged.
- A failed save keeps the dirty state and offers Retry; navigation requiring a flush is cancelled. `beforeunload` warns while dirty or in flight.

The guard is per tab/editor instance. Across tabs or users there is **no locking or conflict detection: the last PATCH wins**, silently overwriting concurrent edits. That is the deliberate tradeoff for avoiding OT/CRDT infrastructure and server-side merging. `updated_at` and the full-detail response would let a future client detect staleness; this UI does not.

## Why `contentEditable` + `execCommand`

It needs zero runtime dependencies, supports the required formatting commands out of the box, and keeps the HTML boundary server-side. Known costs: `execCommand` is legacy, output markup varies by browser, and there is no schema-enforced document model — which is exactly why every write is sanitized. A Markdown-only editor would not deliver visible rich-text behavior; a full editor framework (ProseMirror/Slate/TipTap) was rejected as disproportionate.

## Testing strategy

- **Backend**: 117 pytest tests via `TestClient`, each with its own temp SQLite file through an app factory — real engine, sanitizer, and routing, no mocks. Covers auth 401s, CRUD and persistence across app instances, ordering, title/content validation and the 2 MB boundary in UTF-8 bytes, sanitization on all write paths, `.txt`/`.md` conversion, share grant/upsert/revoke/unknown email/self-share, the 403-vs-404 matrix, cascade deletes, error shapes, CORS, URL normalization, and seeding.
- **Frontend**: `npm run typecheck` and `npm run build`, plus an ad-hoc headless-Chromium pass against the real backend covering autosave, overlapping/failed saves, Ctrl/Cmd+S, flushes, uploads, sharing, read-only/write UIs, 404s, delete, and mobile layout. That script is not committed; there is no automated frontend unit/E2E suite.
- **Docs/deploy**: every README command, path, and endpoint was checked against the code; Render/Vercel/Docker configs match the real layout and entrypoint. Config drift (e.g. `--env-file` needing `python-dotenv`, now pinned) is reported and fixed, not footnoted.

## Deployment topology

```
Vercel (static CDN)                       Render (free Python web service)
ajaia-docs.vercel.app   ── HTTPS ──▶     ajaia-docs-api.onrender.com
Vite build in dist/                       rootDir backend; uvicorn app.main:app
VITE_API_BASE_URL baked in at build       ALLOWED_ORIGINS must include Vercel origin
                                          DATABASE_URL: sqlite (ephemeral) or Postgres
```

Hash routing needs no rewrites; `VITE_API_BASE_URL` is compiled in, so changing the backend URL requires a rebuild. On Render's free tier the filesystem is ephemeral and the service sleeps after inactivity, so SQLite is a demo store; Postgres is only a `DATABASE_URL` change (psycopg 3 pinned), with tables/seeds created on startup. `backend/Dockerfile` is an optional container alternative.

## Tradeoffs and rejected over-engineering

| Considered | Decision | Why |
| --- | --- | --- |
| Real auth (JWT/OAuth/sessions) | Not now; `X-User-Id` | Keeps seeded-user sharing demoable; auth would add login/token/secret infrastructure without changing the permission model under test. |
| CRDT/OT, WebSockets, cursors | Not now; autosave + last-write-wins | A correct simple-saving editor beats a fragile "realtime" claim; stated as a limitation. |
| ProseMirror/Slate/TipTap | Rejected | Extra runtime/schema complexity for a small formatting set. |
| Separate draft endpoint | Rejected | One PATCH per save keeps revision logic simple; debounce bounds request volume. |
| History, comments, soft delete | Deferred | Outside the product scope; v2. |
| Alembic migrations | Deferred | One schema created from models; first addition when the schema evolves. |
| Redis/queue/cache | Rejected | No expensive reads or background work. |
| Pagination/search | Rejected | Demo data volumes; lists are returned in full. |
| Frontend test framework | Deferred | Typecheck/build plus an exercised real-backend browser pass was proportionate. |

## AI usage

Built with AI agents coordinated through AgentTeams and split along the dependency graph:

- **backend** agent: FastAPI app, SQLAlchemy models, sanitizer/conversion, and the 117-test suite; verified with pytest and a uvicorn smoke test.
- **frontend** agent: React/TS editor, autosave state machine, sharing UI, hash routing; verified by typecheck, production build, and a headless-Chromium E2E pass against the running backend.
- **docs/deploy** agent: read the finished code first, then wrote README, ARCHITECTURE, Render/Vercel configs, the optional Dockerfile, and the root `.gitignore`; cross-checked commands and reported mismatches instead of editing application code.
- **reviewer** role: a separate QA/verification task runs after documentation to independently exercise the app and review the deliverable — implementers do not approve their own work.

Verification was evidence-based: test runs, build output, HTTP-level checks, and a code-first docs pass. Cross-cutting fixes went through the owning role (e.g. the `python-dotenv` finding was fixed by the captain).

## v2 ideas

- **Postgres by default** with Alembic migrations and durable storage; optional persistent disk for SQLite.
- **Real collaboration**: WebSocket presence + OT/CRDT (e.g. Yjs); at minimum optimistic concurrency/versions with a conflict UI.
- **OAuth/OIDC** (or magic links) and removal of `X-User-Id`.
- **Version history** with restore/diff, **comments**, notifications.
- **Richer import/export**: `.docx`, `.pdf`, images/attachments with object storage; Markdown/HTML export.
- **Schema-based editor** for tables/images/links and predictable HTML.
- **Hardening**: rate limiting, proxy size limits, structured logging/error tracking, automated frontend E2E in CI.
- **UX**: search, pagination, tags, ownership transfer, tokenized link sharing, offline draft recovery.
