# Submission — Ajaia Docs v2

A lightweight collaborative document editor with rich-text autosave, `.txt`/`.md`/`.docx` upload, seeded-user sharing, **document version history and restore**, and **PDF export**. Backend: FastAPI + SQLAlchemy (SQLite/Postgres). Frontend: React + TypeScript + Vite. This file is the evaluator-facing checklist: what is included, how to test it, what was verified, and what is explicitly pending or limited.

## Live URL

| Deployment | URL | Status |
| --- | --- | --- |
| Current temporary demo | **<https://excited-screensavers-donation-worked.trycloudflare.com>** | Live now, **temporary** (see caveat) |
| Durable deployment | **`<FILL IN AFTER RENDER + VERCEL + NEON DEPLOYMENT>`** | **Pending** the user's Render/Vercel/Neon accounts |

The current URL is a **free Cloudflare Quick Tunnel** forwarding this machine's single-origin app (the FastAPI process serves the built frontend at `/` and the API at `/api`). It is **not a permanent deployment**:

- it requires this machine, the backend process, and the `cloudflared` process to stay running;
- the hostname changes whenever the tunnel restarts, and the link dies if the machine sleeps or loses network;
- it is public and unauthenticated — anyone with the URL can create, edit, restore, and export documents; use it for testing only and do not store sensitive data.

The durable free path chosen after the user asked for persistence when the local machine is off is **Render (backend) + Vercel (frontend) + Neon free Postgres**. GitHub Pages cannot host the FastAPI backend (static hosting only). It is **not yet deployed** from this environment because no Render/Vercel/Neon credentials or git remote are available. Steps, environment variables, CORS sync order and free-tier caveats are in [README.md](README.md#deployment-free-tier). Once the durable deployment is done, replace the placeholder above with its Vercel URL; details of the current tunnel are in [LIVE_URL.md](LIVE_URL.md).

The live database contains one intentional example document, **“Live smoke test”** (owner Alice), with snapshots and a PDF export.

## Demo accounts and identity

The app seeds three users; the **Signed in as** selector in the sidebar switches between them. The chosen id is stored in `localStorage` (`ajaia-docs:selected-user`) and sent as `X-User-Id`.

| `X-User-Id` | Email | Name |
| --- | --- | --- |
| 1 | alice@ajaia.demo | Alice |
| 2 | bob@ajaia.demo | Bob |
| 3 | charlie@ajaia.demo | Charlie |

There are no passwords or sessions. **`X-User-Id` is a demo identity, not authentication.** Sharing is done by these email addresses.

## How to test

Open the live URL (or run locally — see [README.md](README.md#run-locally)). Use a fresh document for destructive checks; the demo database is shared and public.

### 1. Original functionality (should be unchanged)

1. **Account switching**: in **Signed in as**, switch Alice → Bob → Alice. The choice persists across reloads.
2. **Create/edit/autosave**: **New document**, type a title and body, apply bold/italic/underline, headings, bulleted/numbered lists. Wait for **Saved**; **Unsaved changes**/`Saving…` appear while editing. Use **Save** or Ctrl/Cmd+S.
3. **Rename/delete**: edit the title and wait for it to save. As owner, use the trash control to delete a document (confirmation appears).
4. **Upload** (`.txt`, `.md`, `.docx`, ≤10 MB): use **Upload file**. `.txt` becomes escaped paragraphs; `.md` is rendered as Markdown; `.docx` (headings, emphasis, lists, tables; images dropped) is converted server-side. Unsupported extensions and files over 10 MB are rejected client-side and by the server.
5. **Sharing**: as Alice, open **Share**, add `bob@ajaia.demo` with **Can view** and `charlie@ajaia.demo` with **Can edit**. Switch to Bob: the document appears under **Shared with me** and is read-only (view-only editor, no Share/Delete/restore). Switch to Charlie: edit, rename, and restore work, but Share/Delete remain owner-only (see the permission matrix below). Revoke a share from Alice's Share panel.
6. **Deep links/refresh**: the open document is in the URL hash (`#/doc/<id>`); refresh and browser Back/Forward work.
7. **Read-only/write/owner UI**: read = view only; write = edit/rename but no share/delete; owner = full controls. The server enforces the same matrix even if the UI is bypassed.

### 2. Version history

1. As Alice, open (or create) a document and save an initial state. A snapshot is created on create/upload.
2. Edit the content or title and wait for **Saved**. Only a real change (title or sanitized content that differs) adds a snapshot.
3. Click **History**. A newest-first list shows each snapshot's title, author, and time. Select a snapshot to load a read-only preview.
4. Click **Restore this version** (owner or edit access) and confirm. The current title/content are replaced by the snapshot, a **new** snapshot of the restored state is appended (attributed to you), and the editor reloads; a success toast appears. The restore does **not** create a new document or change sharing.
5. Verify **read-only history**: as Alice share a document with Bob as **Can view**; switch to Bob, open **History**, preview a snapshot. Bob sees **View only** and no restore control. Calling the restore endpoint as Bob returns 403.
6. **Retention**: the backend keeps the newest **50** snapshots per document and prunes older ones. Backend tests cover this (`test_only_the_newest_versions_are_retained`); testing it through the UI would require 51 effective edits.
7. **Not included**: diffs/comparison, version labels/names, manual snapshots, comments, per-version deletion.

### 3. PDF export

1. Open a document and click **Export PDF** (available to owner, read, and write access).
2. The browser downloads `<safe-title>.pdf` (ASCII-only; falls back to `document.pdf` if the title has no usable characters). Contents include the document title as a heading plus headings, paragraphs, lists, blockquotes, code, and tables.
3. Confirm export is side-effect-free: the document's content and `Updated` time are unchanged and **History** does not gain a snapshot.
4. As a **read-only** shared user, **Export PDF** still works (unrelated users get 404).
5. Limits: output is print/format-oriented (not a pixel copy of the screen), there is no image support, and the built-in PDF fonts cover **Latin-1 only** — Cyrillic/CJK or other non-Latin text may render as boxes. There is no PDF import.

### 4. Sharing and permissions quick matrix

| Action | owner | write | read | unrelated |
| --- | --- | --- | --- | --- |
| See in list | Owned | Shared with me | Shared with me | no |
| Open document | yes | yes | yes | 404 |
| Edit title/content | yes | yes | 403 | 404 |
| View version history | yes | yes | yes | 404 |
| Restore a version | yes | yes | 403 | 404 |
| Export PDF | yes | yes | yes | 404 |
| Delete / share / revoke | yes | 403 | 403 | 404 |

### 5. Uploads and limits

- `.txt` and `.md` must be UTF-8; `.docx` must be a valid Word document. Filename extension matching is case-insensitive; only the final path component is used.
- Empty files, invalid UTF-8, unsupported extensions, or malformed `.docx` return 400; files or content over **10 MB** return 413.
- `.docx` conversion keeps headings, emphasis/underline, bulleted/numbered lists, and tables; images are dropped. Complex Word features (footnotes, comments, headers/footers, custom styles) are not reproduced.
- Markdown support is basic (`fenced_code`, `sane_lists`); no Markdown tables/footnotes. There is no `.pdf`, image, or archive upload.

## Deliverables and file inventory

Everything below exists in `/home/ffdruta/Projects/ajaia-docs` unless marked git-ignored. Paths are repository-relative.

### Root

| Path | Purpose |
| --- | --- |
| [`README.md`](README.md) | Authoritative product, API, test and deployment guide |
| [`ARCHITECTURE.md`](ARCHITECTURE.md) | Design, data model, version/PDF pipelines, tradeoffs, AI roles, v2 ideas |
| [`AI_WORKFLOW.md`](AI_WORKFLOW.md) | Truthful multi-phase process note (AgentTeams, phases, verification, roles) |
| [`SUBMISSION.md`](SUBMISSION.md) | This evaluator checklist |
| [`LIVE_URL.md`](LIVE_URL.md) | Current tunnel URL, PIDs, stop/restart commands, verification, caveats |
| [`render.yaml`](render.yaml) | Render Blueprint: free Python web service for `backend/` |
| [`.gitignore`](.gitignore) | Python/Node/SQLite/env/logs and local `.run/` deployment state |

Screenshots (refreshed for v2, showing History/Export PDF): [`docs/screenshots/home.png`](docs/screenshots/home.png), [`docs/screenshots/editor.png`](docs/screenshots/editor.png), [`docs/screenshots/mobile.png`](docs/screenshots/mobile.png).

### Backend

| Path | Purpose |
| --- | --- |
| `backend/app/__init__.py` | Package marker |
| `backend/app/config.py` | Environment settings/limits: 10 MB title/content, 50 versions, `FRONTEND_DIST` |
| `backend/app/database.py` | Engine/session, `create_all`, seed users |
| `backend/app/deps.py` | DB session and `X-User-Id` dependency |
| `backend/app/html_utils.py` | `nh3` sanitizer; `.txt`/`.md`/`.docx` → HTML |
| `backend/app/main.py` | App factory, CORS, 422 shape, optional `StaticFiles` mount |
| `backend/app/models.py` | `User`, `Document`, `DocumentShare`, `DocumentVersion` |
| `backend/app/pdf_utils.py` | Sanitize-before-render PDF generation with `xhtml2pdf` |
| `backend/app/routes.py` | API routes, version snapshot/prune/restore, PDF export, sharing |
| `backend/app/schemas.py` | Pydantic request/response shapes |
| `backend/tests/__init__.py`, `conftest.py`, `helpers.py` | Test harness: isolated temp SQLite app/database per test |
| `backend/tests/test_config.py` (4), `test_documents.py` (51), `test_health_users.py` (8), `test_sharing.py` (27), `test_upload.py` (32) | Original 122 tests |
| `backend/tests/test_versions.py` (17), `test_pdf_export.py` (16), `test_static_serving.py` (7) | 40 new v2 tests |
| `backend/requirements.txt` | Pinned runtime/test dependencies (incl. `xhtml2pdf==0.2.29`, `pypdf==7.4.2`, `mammoth`) |
| `backend/pytest.ini`, `backend/.env.example`, `backend/.gitignore` | Test config, env template, local ignores |
| `backend/Dockerfile` | Optional container image for the API |

Local, git-ignored files: `backend/.env`, `backend/ajaia.db` (local dev DB), `backend/.venv/`, caches. No test writes to the dev database.

### Frontend

| Path | Purpose |
| --- | --- |
| `frontend/README.md` | UI-specific guide (features, History/restore, Export PDF, relative API base, API calls) |
| `frontend/src/App.tsx` | Accounts, lists, hash routing, create/upload/delete, restore orchestration |
| `frontend/src/api.ts` | Typed fetch client, `X-User-Id`, error normalization, version/PDF calls |
| `frontend/src/types.ts` | Domain/API types including `VersionSummary`/`VersionDetail` |
| `frontend/src/components/DocumentEditor.tsx` | Title, autosave, toolbar, History/Share toggles, Export PDF |
| `frontend/src/components/HistoryPanel.tsx` | Version list, read-only preview, confirmation/restore states |
| `frontend/src/components/SharePanel.tsx`, `Sidebar.tsx`, `Toolbar.tsx`, `icons.tsx` | Sharing, lists/account switcher, formatting, SVG icons |
| `frontend/src/lib/format.ts`, `frontend/src/lib/sanitize.ts` | Formatting helpers; browser-side preview sanitizer |
| `frontend/src/main.tsx`, `styles.css`, `vite-env.d.ts` | Entry, responsive stylesheet, Vite typings |
| `frontend/index.html`, `package.json`, `package-lock.json`, `tsconfig.json`, `vite.config.ts` | App shell, dependencies, TypeScript/Vite config |
| `frontend/vercel.json`, `frontend/.env.example`, `frontend/.gitignore` | Vercel build/output config, env template, local ignores |

Local, git-ignored files: `frontend/.env` (sets localhost API for dev), `frontend/node_modules/`, `frontend/dist/` (the current same-origin production build served by the live app), caches.

### Deployment/runtime artifacts

- `LIVE_URL.md` documents the current free Quick Tunnel deployment; the running processes are recorded there and in the git-ignored `.run/` directory: `start-backend.sh`, `start-tunnel.sh`, `backend.pid`, `tunnel.pid`, `tunnel.url`, `backend.log`, `tunnel.log`, and `bin/cloudflared`.
- The live SQLite database is the git-ignored `data/live.db`; it contains the intentional “Live smoke test” document.
- Durable deployment configuration is shipped (`render.yaml`, `frontend/vercel.json`), but **no Render/Vercel/Neon deployment has been made**.

Not part of the deliverable: virtualenvs, `node_modules`, Python/JS caches, local `.env` files, SQLite files, `.run/`, and `frontend/dist` are intentionally git-ignored/generated. The repository has not been pushed to a remote.

## Verification evidence

Run on 2026-12-22 (UTC) unless noted.

### Backend tests — PASS

```bash
cd backend
.venv/bin/python -m pytest -q
# 162 passed, 1 warning in 21.81s
```

The one warning is a pre-existing Starlette/httpx test-client deprecation warning. `--collect-only` reports 162 tests: 4 config, 51 documents, 8 health/users, 27 sharing, 32 upload, **17 versions, 16 PDF, 7 static serving**. The original 122 tests still pass; v2 added 40.

### Frontend — PASS

```bash
cd frontend
npm run typecheck          # tsc --noEmit — no errors
VITE_API_BASE_URL= npm run build
# 40 modules transformed; dist/index.html 0.86 kB; CSS 19.02 kB; JS 186.36 kB; built in 860 ms
```

The same-origin build is required for the live single-origin app; the built JS bundle contains **no** `localhost` references.

### Live URL checks — PASS (temporary tunnel)

Deploy-agent verification at 2026-12-22T07:38:29Z, against the public hostname: `GET /` 200 (built index), hashed JS/CSS assets 200, `GET /api/health` 200, `GET /api/users` 200, `POST /api/documents` 201, `PATCH` 200 (second snapshot), versions list/detail 200, restore 200, PDF export 200 `application/pdf` with attachment filename. Details in [LIVE_URL.md](LIVE_URL.md).

Docs re-check at 2026-12-22T07:45:35Z, also through the public URL: `GET /` 200 `text/html`; `GET /api/health` 200 `{"status":"ok"}`; `GET /api/documents/1/versions` 200 newest-first list; `GET /api/documents/1/export/pdf` 200 `application/pdf` (1943 bytes, starts `%PDF-`), `Content-Disposition: attachment; filename="Live-smoke-test.pdf"`; public index references hashed `/assets/index-DPIU4Jzn.js` and `/assets/index-BSUy1iJD.css`; built bundle has no `localhost`.

### Browser/UI evidence

Temporary Playwright/headless-Chromium passes against the real backend were used by the frontend and QA roles for the original flows and for v2 History/list/preview/restore and PDF download. Those scripts are **not committed**. The three screenshots in `docs/screenshots/` were regenerated for this submission in headless Chromium against the live single-origin app with no page errors; `editor.png` shows the History panel open with a selected snapshot and the Export PDF button.

### QA status

- v1 independent QA: **PASS** with 117 tests (v1 team record), before the `.docx`/10 MB follow-up.
- v2 independent QA: **PASS** after the docs task, no blocking defects. Evidence: 162 backend tests pass; 75/75 black-box HTTP checks (version history, permissions, 55→50 retention, cascade delete, PDF export, static serving, upload boundaries); 61/61 Playwright browser checks (history/preview/restore, pending-edit flush, no stale PATCH after restore, read-only restrictions, PDF download, original flows, mobile, zero page errors); live tunnel passed 19/19 API and 10/10 browser checks; docs/inventory checks pass (49 paths exist, links resolve, counts match). Three non-blocking doc wording nits were fixed by the captain; QA made no application-code changes.

## Mapping of the user's asks

| Ask | Delivered |
| --- | --- |
| Document version history | `DocumentVersion` model; automatic snapshots on create/upload/effective PATCH/restore, 50-version retention, newest-first list, snapshot preview, restore (owner/write) and read-only history; `GET /api/documents/{id}/versions`, `GET .../versions/{version_id}`, `POST .../restore`; History panel; 17 version tests plus frontend checks. Documented in README/ARCHITECTURE/frontend README. |
| PDF export | `GET /api/documents/{id}/export/pdf` using `xhtml2pdf`, sanitize-before-render, safe ASCII filename, 500 on renderer failure, no mutation/new version; **Export PDF** button for owner/read/write; 16 tests. Latin-1 limitation stated. |
| Free live URL | Currently live on a free, account-less Cloudflare Quick Tunnel at the URL above; exposes the single-origin app with real verification evidence. Marked clearly temporary. |
| AI workflow note | [`AI_WORKFLOW.md`](AI_WORKFLOW.md): AgentTeams phases/roles, plugin 0.1.32→0.1.34 issue and fallback, parallel build, `.docx`/10 MB iteration, v2, verification philosophy, AI vs captain/human, constraints, and what was not run. |
| `SUBMISSION.md` | This file: live URL/caveat, accounts, step-by-step tests, inventory, evidence, limits, ask mapping. |
| Preserve original functionality | All original 122 backend tests pass alongside 40 new (162 total); frontend typecheck/build and browser checks cover editing/autosave, sharing, uploads, account switching, hash routing, failures and mobile. |
| Durable deployment when the local machine is off (follow-up) | Render + Vercel + Neon free path documented with steps, env vars and CORS order; GitHub Pages ruled out; **pending provider accounts**, current live URL remains the temporary tunnel. |
| Free-of-charge constraint | No paid services used. Tunnel, Render, Vercel and Neon free tiers; no account signups or credentials were used in this environment. |

## Constraints, limitations, and non-goals

- **Free of charge**: all work and the current live demo use free tooling/tiers. The durable Render + Vercel + Neon path is free-tier only; Render free services may sleep/cold-start, and provider terms (including free-tier expiry) should be checked before relying on them.
- **No real authentication**: `X-User-Id` is trusted as-is; no passwords, sessions, OAuth, signup, or rate limiting. The public tunnel is therefore open to writes — test only.
- **No realtime collaboration**: no WebSockets/SSE, presence, cursors, or conflict detection. Across tabs/users the server is **last-write-wins**; version history provides snapshots/restore, not merging or diffs.
- **Version history limits**: automatic snapshots only, max 50 per document (oldest pruned), no manual labels, diff/compare, comments, or per-version deletion. Deleting a document deletes its history; restoring replaces the current state (the pre-restore state is recoverable only while within the 50-snapshot cap).
- **PDF limits**: print/format-oriented, no images, Latin-1 built-in fonts only (non-Latin text may render as boxes), no PDF import.
- **Upload limits**: `.txt`/`.md` (UTF-8) and `.docx` only, ≤10 MB; `.docx` images dropped, complex Word features not reproduced; no `.pdf`/images/archives.
- **Editor limits**: `contentEditable` + legacy `execCommand`; no table/image/link insertion UI; imported tables and safe links are retained.
- **Sharing limits**: seeded emails only, `read`/`write`, no link sharing, ownership transfer, or public-document mode.
- **Data/storage**: SQLite locally and on Render is ephemeral; durable data requires Neon/Postgres. No migrations (`create_all` only); no search/pagination/tags/notifications/audit log.
- **Testing limits**: no committed automated frontend test suite or CI; browser scripts were ad hoc (the v2 QA result is recorded above).
- **Deployment limits**: current live URL is a temporary machine-bound tunnel; durable Render + Vercel + Neon deployment is **pending accounts**, not completed. GitHub Pages cannot host the backend. Render's free filesystem is ephemeral (SQLite data is lost on redeploy/restart/spin-down) and Render's own free Postgres expires after 30 days under current terms, which is why Neon is recommended.
