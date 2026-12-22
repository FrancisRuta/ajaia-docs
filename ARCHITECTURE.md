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
  ├─ /api/documents*, /api/.../share, /api/.../versions*, /api/.../export/pdf  X-User-Id required
  │    ├─ deps.get_current_user → users
  │    ├─ _resolve_document → owner_id / document_shares (+ 404 vs 403)
  │    ├─ html_utils.sanitize_html on every write
  │    ├─ _add_version: snapshot on create/upload/effective PATCH/restore, 50-version prune
  │    ├─ pdf_utils.document_to_pdf: strip script/style → sanitize → xhtml2pdf
  │    └─ upload: .txt/.md/.docx → text_to_html / markdown_to_html / docx_to_html → sanitize
  ├─ optional StaticFiles at "/" after the API router (FRONTEND_DIST)
  └─ SQLAlchemy 2 ORM ── SQLite (default) or Postgres via psycopg 3
```

No server-side rendering, sessions, caches, queues, or workers. The API is stateless apart from the database; the SPA keeps UI state in memory and the open document id in `location.hash`.

## Data model

- **users**: `id`, `email` (unique), `name`. Three seeded users (`alice`/`bob`/`charlie` @ `ajaia.demo`), inserted idempotently at startup.
- **documents**: `id`, `owner_id` → users, `title` (≤ 200), `content` (sanitized HTML), `created_at`, `updated_at` (UTC, ISO `Z` on the wire), owner relationship.
- **document_shares**: `id`, `document_id` → documents, `shared_with_user_id` → users, `permission` (`read` | `write`, DB CHECK), unique on (document, user). FKs cascade; SQLite runs with `PRAGMA foreign_keys=ON`.
- **document_versions**: `id`, `document_id` → documents (`ON DELETE CASCADE`), `title`, `content` (sanitized HTML snapshot), `created_by_id` → users (`ON DELETE SET NULL`, nullable), `created_at`. Rows are immutable (there is no `updated_at`) and are read newest-first. `Document.versions` cascades on delete-orphan; deleting a user keeps snapshots with no author.

One owner per document; shares are a join table. Lists are derived: `owned` = caller's documents, `shared` = documents shared with the caller but not owned by them. Schema is created with `create_all`; no migration framework. `updated_at` changes on every PATCH and restore. The `document_versions` table is new in v2 and is created automatically on an existing database.

## Identity and authorization

Identity is the `X-User-Id` header: an integer looked up in `users`. Missing, non-integer, or unknown ids → 401. `/api/users` and `/api/health` are public so the SPA can discover the demo accounts. **This is a demo identity mechanism, not authentication** — a real deployment would derive the user from a signed session/OAuth token. It was chosen to make the seeded-user sharing model demonstrable without a login UI, while keeping the permission checks real.

`routes._resolve_document` centralizes access: owner → `"owner"`; else a share row → `"read"`/`"write"`; missing document **or** no relationship → **404** (existence is not leaked); a related caller with insufficient permission → **403**.

| Action | owner | write | read | unrelated |
| --- | --- | --- | --- | --- |
| Appears in `GET /api/documents` | owned | shared | shared | no |
| `GET /api/documents/{id}` | yes | yes | yes | 404 |
| PATCH title/content | yes | yes | 403 | 404 |
| List/view version history | yes | yes | yes | 404 |
| Restore a version | yes | yes | 403 | 404 |
| Export PDF | yes | yes | yes | 404 |
| Delete, share, revoke | yes | 403 | 403 | 404 |
| `shares` in detail response | populated | `[]` | `[]` | — |

The UI mirrors this (read → view-only editor, write → edit but no Share/Delete, owner → everything). UI gating is convenience; the server is the boundary.

## Request flow (typical edit)

1. SPA loads seeded users, stores the selected id in `localStorage`, sends it as `X-User-Id` on every document call, and fills Owned/Shared lists from `GET /api/documents`.
2. Opening a document fetches `GET /api/documents/{id}`; the returned HTML becomes the editor's initial `innerHTML`; the id goes in the hash.
3. Editing marks a local revision dirty and debounces a save (~800 ms). Save sends `PATCH /api/documents/{id}` with `{title, content: innerHTML}`.
4. The server checks access, validates, sanitizes, updates `updated_at`, appends a snapshot when the title or sanitized content actually changed, and returns the full detail. The SPA uses the response for metadata only — it never writes returned content back into the editable DOM.
5. Sharing/revoking calls `POST .../share` or `DELETE .../share/{user_id}` and refreshes the owner-visible share list.
6. Switching documents/accounts, creating, uploading, deleting the open document, and browser Back flush pending saves first; a failed flush aborts the navigation.
7. **History**: the **History** button mounts `HistoryPanel`, which fetches `GET .../versions` and, on selection, `GET .../versions/{version_id}`. The preview is re-sanitized in the browser before injection. Owner/write users may restore: the app flushes pending edits first (aborting the restore if the flush fails), suspends autosave, calls `POST .../restore`, replaces the document state, remounts the editor with a new nonce, refreshes lists/history, and shows a toast. Read-only users see the same list/preview without a restore control. The server takes the same permission decision.
8. **Export PDF**: the button calls `GET .../export/pdf`; the app downloads the returned Blob as `<safe-title>.pdf` and revokes the object URL after the download. The backend renders the current title/content without mutating the document or adding a snapshot.

Errors are always `{"detail": "<string>"}`; 422 validation errors are flattened by an exception handler.

## HTML safety and upload conversion

Stored content is HTML because the editor is `contentEditable`. Every write path (create, PATCH, upload) runs `html_utils.sanitize_html` (`nh3`):

- Allow-list tags: `p div br h1–h6 strong b em i u ul ol li blockquote code pre a` plus table structure (`table thead tbody tfoot tr th td`); only `href` on `<a>`, with `http`/`https`/`mailto` schemes (relative URLs denied), plus `rel="noopener noreferrer"`.
- `script`/`style` are removed with their contents; comments and all other tags/attributes are stripped.

Sanitizing on **write** means reads need no cleaning; the tradeoff is that pre-existing rows are not retroactively cleaned until rewritten.

Uploads are converted server-side: `.txt` → escaped paragraphs (blank lines split `<p>`, single newlines → `<br>`); `.md` → Markdown (`fenced_code`, `sane_lists`) → sanitized HTML; `.docx` → `mammoth` → sanitized HTML, preserving headings, emphasis/underline, lists, and tables. Only the final path component of the client filename is used, extensions match case-insensitively, text uploads strip a UTF-8 BOM, and the read is capped at 10 MB + 1 byte. Images inside `.docx` files are intentionally dropped (the editor has no image support); malformed `.docx` input returns 400. The sanitizer runs on all upload paths as a final safety net.

## Autosave and last-write-wins

Saves are debounced (~800 ms) with a revision counter and an in-flight promise:

- Each local edit increments a revision; a save captures the revision it sends.
- Overlapping saves coalesce around the in-flight request. Responses update metadata but never the editable DOM, so a slow response cannot overwrite newer typing. Edits arriving mid-flight mark the document unsaved and schedule another pass; manual Save/flush loops until the latest revision is acknowledged.
- A failed save keeps the dirty state and offers Retry; navigation requiring a flush is cancelled. `beforeunload` warns while dirty or in flight.

The guard is per tab/editor instance. Across tabs or users there is **no locking or conflict detection: the last PATCH wins**, silently overwriting concurrent edits. That is the deliberate tradeoff for avoiding OT/CRDT infrastructure and server-side merging. `updated_at` and the full-detail response would let a future client detect staleness; this UI does not.

## Version history

Version history is implemented as **full, immutable snapshots** of a document's title and sanitized HTML, not as an operation log. `routes._add_version` inserts a `DocumentVersion` and immediately prunes to the newest `MAX_VERSIONS_PER_DOCUMENT` (50) in the same transaction.

- **Capture points**: create (one snapshot), upload (one snapshot), PATCH only when the new title or post-sanitization content differs from the current values, and every restore. Sanitizer-only differences (for example a PATCH whose extra `<script>` is stripped) are not treated as changes. Restore always appends, even if the current state already matches the snapshot.
- **Which version is "current"**: the `documents` row remains the authoritative current state. Snapshots are write-only history; listing/detail/restore never mutate the live row except through the restore route.
- **Restore semantics**: the server copies the snapshot's title/content into the document, updates `updated_at`, appends a snapshot of the restored state attributed to the restoring user, and returns the normal `Detail`. It does not create a document, change shares, or delete history. Because a snapshot is appended, the pre-restore state is still recoverable (subject to the 50-version cap). Read access → 403; unrelated/missing → 404.
- **Access**: owner, read, and write users can list summaries and fetch a snapshot's content. Only owner/write can restore. The list response deliberately omits content; content is fetched per selected snapshot.
- **Integrity**: deleting a document cascades to its versions. `created_by_id` is nullable with `ON DELETE SET NULL`, so deleting a user keeps the snapshot without an author.
- **UI**: the `History` button opens a newest-first list; selecting a row loads a sanitized read-only preview. The preview is run through the server allow-list on write and again through `lib/sanitize.ts` in the browser (defense in depth). Restore requires a confirmation; the app flushes pending edits and suspends autosave before the request, remounts the editor from the returned `Detail`, and refreshes list/history.

Tradeoffs: full copies duplicate content and are bounded by the 50-row cap; there are no diffs, labels, comments, manual snapshots, or per-version deletion. History provides recovery and an audit trail of snapshots, but it is **not** concurrency control — concurrent tabs still use last-write-wins.

## PDF export pipeline

`GET /api/documents/{id}/export/pdf` resolves access with the same helper as other document routes (owner, read, or write; unrelated/missing → 404), then:

1. `pdf_utils.document_to_pdf(title, content)` removes complete `<script>`/`<style>` blocks, runs `html_utils.sanitize_html` again (defense in depth and safe for direct callers), and HTML-escapes the title.
2. `_build_html` wraps the sanitized body in a minimal HTML document with inline CSS (A4, 18/16/20/16 mm margins, Helvetica base font, styled headings, lists, blockquotes, code/pre, and tables) and the title as the first `<h1>`.
3. `xhtml2pdf.pisa.CreatePDF` renders to an in-memory buffer. A raised exception, a non-zero `result.err`, or output that does not start with `%PDF` becomes `PdfGenerationError`.
4. The route returns `application/pdf` with `Content-Disposition: attachment; filename="<ascii-title>.pdf"`. The filename is built from an ASCII-folded title reduced to `[A-Za-z0-9._-]`, capped in length, and falls back to `document.pdf`; this prevents quotes/CR/LF from reaching the header. Renderer failures become a clean 500 `{"detail":"Could not generate PDF."}` and the document stays readable.

**Why xhtml2pdf**: it is a pure-Python dependency with no browser, system libraries, or external service, so it runs on the free Render/container path and in tests. It handles the HTML shape this editor stores (headings, emphasis, lists, tables, blockquotes, code). The costs are deliberate and visible: limited CSS/HTML fidelity (print/format-oriented output, not a pixel copy of the editor), no scripting, and built-in fonts limited to Latin-1, so Cyrillic/CJK and other non-Latin text may render as boxes. Alternatives rejected: a headless browser (heavy runtime and process management for a free tier), WeasyPrint (native system libraries), and hand-built ReportLab layout (more code for less coverage of stored HTML). Future work could embed a Unicode font and add page-break controls. Export is read-only: no document update and no version snapshot.

## Why `contentEditable` + `execCommand`

It needs zero runtime dependencies, supports the required formatting commands out of the box, and keeps the HTML boundary server-side. Known costs: `execCommand` is legacy, output markup varies by browser, and there is no schema-enforced document model — which is exactly why every write is sanitized. A Markdown-only editor would not deliver visible rich-text behavior; a full editor framework (ProseMirror/Slate/TipTap) was rejected as disproportionate.

## Testing strategy

- **Backend**: **162 pytest tests** via `TestClient`, each with its own temp SQLite file through an app factory — real engine, sanitizer, and routing, no mocks. The original 122 cover auth 401s, CRUD and persistence across app instances, ordering, title/content validation and the 10 MB boundary in UTF-8 bytes, sanitization on all write paths, `.txt`/`.md`/`.docx` conversion (including malformed `.docx`), share grant/upsert/revoke/unknown email/self-share, the 403-vs-404 matrix, cascade deletes, error shapes, CORS, URL normalization, and seeding. The 40 v2 tests cover snapshots on create/upload/effective PATCH/restore, newest-first listing without content, version permissions and 404s for unrelated/missing documents or versions, per-user restore attribution, the 50-version prune, cascade/user deletion, PDF content/format/filename safety/permissions/no-mutation/500 failure paths (parsed with `pypdf`), and optional static serving (root/assets, `/api` precedence, invalid `FRONTEND_DIST`).
- **Frontend**: `npm run typecheck` and `npm run build`, plus ad-hoc headless-Chromium/Playwright passes against the real backend covering autosave, overlapping/failed saves, Ctrl/Cmd+S, flushes, uploads, sharing, read-only/write UIs, 404s, delete, mobile layout, and v2 History/restore and PDF download. Those scripts are not committed; there is no committed automated frontend unit/E2E suite. Independent QA runs the final verification pass.
- **Docs/deploy**: every README command, path, and endpoint was checked against the code; Render/Vercel/Docker configs match the real layout and entrypoint. The earlier single-origin tunnel and the final durable Render + Vercel + Neon deployment were verified through real public HTTP and browser checks (page/assets, health, CORS, write, versions, restore, PDF, read-only access, Neon persistence) — see `LIVE_URL.md`. Config drift (e.g. `--env-file` needing `python-dotenv`, now pinned) is reported and fixed, not footnoted.

## Deployment topology

```
Live (free, durable) — no dependency on the developer's machine
Vercel (Hobby)                            Render (free Python web service)
https://ajaia-docs-ecru-gamma.vercel.app ──HTTPS──▶ https://ajaia-docs-api-mqwl.onrender.com
Vite build in dist/                        rootDir backend; uvicorn app.main:app
VITE_API_BASE_URL baked at build            ALLOWED_ORIGINS = exact Vercel origin
                                           DATABASE_URL = Neon unpooled Postgres URL
Neon (free Postgres, project                Render's own SQLite filesystem is ephemeral
restless-bird-94774486)  ◀── psycopg 3 ──

Optional local demo (retired from production): built SPA + API in one Uvicorn process
with FRONTEND_DIST, exposed by a free account-less Cloudflare Quick Tunnel; the tunnel
and local process were stopped after the durable deployment was verified.
```

**Single-origin mode** is an optional backend feature: when `FRONTEND_DIST` points at a built frontend, `main.create_app` validates that the directory exists, is a directory, and contains `index.html`, then mounts `StaticFiles(..., html=True)` at `/` **after** the API router. `/api/*` always resolves to the API (unknown API paths still 404 as JSON), and unknown non-API assets 404. With no `FRONTEND_DIST`, `/` is 404 and the API-only mode is unchanged. The built SPA must be compiled with an explicitly empty `VITE_API_BASE_URL` so it calls same-origin `/api`; an absent variable still defaults to `http://localhost:8000` for local dev. This removes CORS and the separate frontend host (and lets a free tunnel expose one port), at the cost of coupling frontend/backend versions and losing CDN caching/independent deploys. The SPA uses hash routing, so no history-mode rewrite is needed.

**Free deployment tradeoff**: the first live URL was a free, account-less Cloudflare Quick Tunnel, which was useful for immediate testing but machine-bound: it rotated on restart and died if the machine slept or lost network. The user then asked for a deployment that persists when their machine is off, so the app moved to **Render (backend) + Vercel (frontend) + Neon free Postgres**. Render's free filesystem is ephemeral and Render's own free Postgres expires after 30 days under current terms, hence Neon for durable data. GitHub Pages cannot host the FastAPI backend (static hosting only) and is not used. Provider accounts and dashboard environment variables were completed by the user; the captain pushed the repository, linked Neon, and verified CORS, the deployed flows, and a write-through-to-Neon check. The old tunnel process and local backend were stopped once the durable stack passed. `backend/Dockerfile` remains an optional container alternative.

Hash routing needs no rewrites; in split hosting `VITE_API_BASE_URL` is compiled in, so changing the backend URL requires a rebuild. On Render's free tier the filesystem is ephemeral and the service sleeps after inactivity, so SQLite is a demo store; Postgres is only a `DATABASE_URL` change (psycopg 3 pinned), with tables/seeds created on startup.

## Tradeoffs and rejected over-engineering

| Considered | Decision | Why |
| --- | --- | --- |
| Real auth (JWT/OAuth/sessions) | Not now; `X-User-Id` | Keeps seeded-user sharing demoable; auth would add login/token/secret infrastructure without changing the permission model under test. |
| CRDT/OT, WebSockets, cursors | Not now; autosave + last-write-wins | A correct simple-saving editor beats a fragile "realtime" claim; stated as a limitation. |
| ProseMirror/Slate/TipTap | Rejected | Extra runtime/schema complexity for a small formatting set. |
| Separate draft endpoint | Rejected | One PATCH per save keeps revision logic simple; debounce bounds request volume. |
| Version history | Implemented in v2 as automatic full snapshots, capped at 50 | Satisfies "restore an earlier version" with one table and one helper; no diff/OT machinery. History is recovery, not concurrency control. |
| Version diff/labels, manual snapshots | Deferred | Useful but not required; would add UI and data-model surface beyond restore. |
| Browser / WeasyPrint / ReportLab PDF rendering | Rejected in favour of xhtml2pdf | Pure Python, no system libraries or browser process; visible costs are limited CSS fidelity and Latin-1 fonts. |
| Comments, soft delete | Deferred | Outside the product scope. |
| Alembic migrations | Deferred | One schema created from models; first addition when the schema evolves. |
| Redis/queue/cache | Rejected | No expensive reads or background work. |
| Pagination/search | Rejected | Demo data volumes; lists are returned in full. |
| Frontend test framework | Deferred | Typecheck/build plus an exercised real-backend browser pass was proportionate. |

## AI usage

Built with AI agents coordinated through AgentTeams and split along the dependency graph:

- **v1 backend** agent: FastAPI app, SQLAlchemy models, sanitizer/conversion, and the original 117-test suite; verified with pytest and a uvicorn smoke test. A captain-led follow-up added `.docx` import and the 10 MB limit (mammoth) and grew the suite to 122.
- **v1 frontend** agent: React/TS editor, autosave state machine, sharing UI, hash routing; verified by typecheck, production build, and a headless-Chromium E2E pass against the running backend. A later Playwright pass rechecked the `.docx`/10 MB iteration.
- **v1 docs/deploy** agent: read the finished code first, then wrote README, ARCHITECTURE, Render/Vercel configs, the optional Dockerfile, and the root `.gitignore`; cross-checked commands and reported mismatches instead of editing application code.
- **v2 backend** agent: `DocumentVersion` model, snapshot/prune/restore routes, `pdf_utils` (xhtml2pdf), optional static serving, and 40 new tests (162 total); verified with the full pytest suite.
- **v2 frontend** agent: `HistoryPanel` + restore flow, `Export PDF` download, relative API base for same-origin builds, and client-side preview sanitizer; verified by typecheck, production build, and a real-browser pass.
- **v2 deploy** agent: built the frontend with an empty `VITE_API_BASE_URL`, ran the single-origin app, exposed it through a free Cloudflare Quick Tunnel, and verified the public URL. After the user asked for machine-independent persistence, the captain (with the user) moved the live app to Render + Vercel + Neon, linked Neon via the CLI, pushed the repo, and verified the durable stack; the tunnel was then stopped.
- **v2 docs** agent: read the finished code, tests, and live URL, then updated README/ARCHITECTURE/frontend README and wrote `AI_WORKFLOW.md` and `SUBMISSION.md`; no application code.
- **reviewer** role: a separate QA/verification task runs after documentation to independently exercise the app and review the deliverable — implementers do not approve their own work.

Verification was evidence-based: test runs, build output, real HTTP/Playwright checks, direct Neon row checks, and a code-first docs pass. Cross-cutting fixes went through the owning role (e.g. the `python-dotenv` finding was fixed by the captain, and the v2 live URL by the deploy agent). The durable Render + Vercel + Neon deployment is live; the earlier tunnel is retired.

## v2 ideas

- **Postgres by default** with Alembic migrations and durable storage; optional persistent disk for SQLite. (The durable free deployment already uses Neon Postgres; Alembic remains future work.)
- **Real collaboration**: WebSocket presence + OT/CRDT (e.g. Yjs); at minimum optimistic concurrency/conflict detection on top of the existing snapshots.
- **OAuth/OIDC** (or magic links) and removal of `X-User-Id`.
- **Version history enhancements**: diff/compare view, labels, manual snapshots, configurable retention, pagination.
- **Comments**, notifications.
- **Richer import/export**: `.pdf` import, higher-fidelity `.docx` (images, footnotes, custom styles), images/attachments with object storage; Markdown/HTML export; PDF improvements such as embedded Unicode fonts and page-break controls.
- **Schema-based editor** for tables/images/links and predictable HTML.
- **Hardening**: rate limiting, proxy size limits, structured logging/error tracking, automated frontend E2E in CI.
- **UX**: search, pagination, tags, ownership transfer, tokenized link sharing, offline draft recovery.
