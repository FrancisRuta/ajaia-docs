# Ajaia Docs — Frontend

Lightweight collaborative document editor UI built with **React + TypeScript + Vite**.
It talks to the FastAPI backend in `../backend` using the API contract described below.

## Requirements

- Node.js 18+ (built and verified with Node 22) and npm

## Getting started

```bash
cd frontend
npm install
cp .env.example .env        # optional: adjust VITE_API_BASE_URL
npm run dev                 # http://localhost:5173
```

The backend must be running (default `http://localhost:8000`) and its CORS
`ALLOWED_ORIGINS` must include the frontend origin (the backend defaults to
`http://localhost:5173`). The dev server is pinned to port **5173**. When
testing the production bundle with `npm run preview` (port 4173), add
`http://localhost:4173` to `ALLOWED_ORIGINS` as well.

For a hosted deployment, set `VITE_API_BASE_URL` to the public backend URL at
build time and add the deployed frontend origin to the backend's
`ALLOWED_ORIGINS`. Hash-based routing means no SPA rewrite rules are required.

For a **single-origin** deployment (the backend serves this build at `/` and the
API at `/api`), build with an explicitly empty base so the client uses relative
same-origin URLs:

```bash
VITE_API_BASE_URL= npm run build
```

An absent variable still falls back to `http://localhost:8000`; only an
explicitly empty value means "same origin". `frontend/.env` sets
`http://localhost:8000` for local development, so the empty override is
required for a production build (or remove that line from your local `.env`).

### Environment

| Variable             | Default                 | Purpose                         |
| -------------------- | ----------------------- | ------------------------------- |
| `VITE_API_BASE_URL`  | `http://localhost:8000` when unset; relative when empty | Base URL of the FastAPI backend. Empty means same-origin `/api/...` |

## Scripts

| Script              | What it does                              |
| ------------------- | ----------------------------------------- |
| `npm run dev`       | Vite dev server on port 5173 (HMR)        |
| `npm run build`     | `tsc --noEmit` + production build → `dist/` |
| `npm run preview`   | Serve the production build locally        |
| `npm run typecheck` | TypeScript checking only (`tsc --noEmit`) |

## Features

- **Account switcher** populated from `GET /api/users`; persisted in
  `localStorage` (`ajaia-docs:selected-user`). Defaults to the stored account,
  otherwise to the first seeded user (Alice). Every `/api/documents*` request
  sends the selected account as the `X-User-Id` header.
- **Sidebar** with account switcher, New document, Upload (`.txt`/`.md`/`.docx`,
  up to 10 MB — helper text shown in the UI), separate **Owned** and **Shared with me**
  sections, empty states, and delete (with confirmation) for owned documents.
  Shared rows show the owner and effective access.
- **Rich-text editor** using a `contentEditable` surface and
  `document.execCommand` (`styleWithCSS` disabled): bold, italic, underline,
  paragraph/H1/H2/H3 selector, bulleted and numbered lists. Toolbar buttons
  expose `aria-label`/`title` and `aria-pressed` active states, and disabled
  controls for read-only documents.
- **Autosave + manual save**: changes to the title or content are debounced
  (~800 ms) and PATCHed. Manual **Save** and **Ctrl/Cmd+S** are also available.
  The status indicator shows `Saved`, `Unsaved changes`, `Saving…`, or
  `Save failed — retry`. Overlapping saves are coalesced around the in-flight
  request and stale responses can never overwrite newer local edits; responses
  only refresh metadata/lists, never the editable DOM. Pending saves are
  flushed before switching documents or accounts; `beforeunload` warns while
  dirty.
- **Hash routing**: the open document is kept in `location.hash` as
  `#/doc/<id>` so a refresh reopens it. `hashchange` and browser back/forward
  are handled; a 404 clears the selection/hash and shows an error.
- **Sharing (owner only)**: panel listing current shares with revoke buttons
  plus an email/second-permission form (`Can view`/`Can edit`). API errors (unknown
  email, self-share, etc.) are shown inline.
- **Version history**: the **History** button opens a newest-first list of
  snapshots (title, author, time) with a read-only preview of the selected
  snapshot. The preview is server-sanitized and re-sanitized in the browser by
  `lib/sanitize.ts` before injection. Loading, empty, error/retry, and refresh
  states are shown. Owner and edit-access users get a confirmed **Restore this
  version** action; read-only users see a "View only" note and no restore
  control. A restore first flushes pending edits (aborting if the flush fails),
  suspends autosave while the request is in flight, replaces the document with
  the returned `Detail`, remounts the editor, refreshes lists/history, and
  shows a success toast. A failed restore keeps the current content and
  re-enables autosave.
- **Export PDF**: an **Export PDF** button in the editor header is available to
  owner, edit, and read access. It calls the export endpoint, downloads the
  returned Blob as a client-built safe `<title>.pdf` filename, and revokes the
  object URL after the download. Errors are shown inline.
- **Uploads**: client-side guards reject unsupported extensions and files over
  10 MB with clear messages; server errors (413, 400, 422, network) are shown as
  toasts. A successful upload opens the new document and refreshes the lists.
- **Access control in the UI**: `read` → read-only (title read-only, content not
  editable, toolbar disabled, no share/delete); `write` → can edit and rename
  but cannot share or delete; `owner` → full controls.
- **Errors**: inline banners with retry for failed loads/saves; toasts for
  create/upload/delete/404 and other transient failures.

## Project structure

```
frontend/
├── index.html
├── vite.config.ts
├── tsconfig.json
├── .env.example
└── src/
    ├── main.tsx                 # React entry (StrictMode)
    ├── App.tsx                  # accounts, lists, hash routing, create/upload/delete, toasts
    ├── api.ts                   # typed API client, X-User-Id header, error normalization
    ├── types.ts                 # domain types mirroring the API contract
    ├── styles.css               # single stylesheet (responsive)
    ├── lib/format.ts            # date labels, initials, filename → title
    ├── lib/sanitize.ts          # browser-side sanitizer for history previews
    └── components/
        ├── Sidebar.tsx          # account switcher, actions, Owned / Shared lists
        ├── DocumentEditor.tsx   # title, autosave, toolbar, share/history toggles, Export PDF
        ├── HistoryPanel.tsx     # version list/preview/restore
        ├── Toolbar.tsx          # formatting controls + active-state presentation
        ├── SharePanel.tsx       # owner-only share management
        └── icons.tsx            # inline SVG icons
```

## API contract assumptions

- `GET /api/users` → `[{id, email, name}]`.
- `GET /api/documents` → `{owned: Summary[], shared: Summary[]}`.
- `POST /api/documents` (201), `GET/PATCH/DELETE /api/documents/{id}`,
  `POST /api/documents/{id}/share`, `DELETE /api/documents/{id}/share/{userId}`,
  `POST /api/documents/upload` (multipart `file` + optional `title`).
- `GET /api/documents/{id}/versions` → `{versions: VersionSummary[]}` (newest
  first, no content); `GET /api/documents/{id}/versions/{versionId}` →
  `VersionDetail` (adds `content`);
  `POST /api/documents/{id}/versions/{versionId}/restore` → `Detail` (owner or
  write only; read access → 403).
- `GET /api/documents/{id}/export/pdf` → `application/pdf` binary attachment
  (owner, read, or write).
- `VersionSummary` is `{id, document_id, title, created_by: User | null,
  created_at}`; `VersionDetail` adds `{content}`. Snapshot content is sanitized
  HTML, like document content.
- Document `content` is rich-text HTML (the editor reads `innerHTML` and PATCHes
  HTML back). Uploads of `.txt`/`.md`/`.docx` are converted to HTML by the backend.
- Errors are `{"detail": "<string>"}`. 404 means missing or not related to the
  selected account; 403 means insufficient access; 413 means file or content over 10 MB.
- IDs are normalized to strings on the client (the backend currently returns
  integers); `X-User-Id` and path parameters carry the raw id value.

## Verification

```bash
npm install
npm run typecheck   # tsc --noEmit
npm run build       # tsc --noEmit && vite build
```

The UI was additionally smoke-tested in headless Chromium against the real
backend (temporary script outside the repository): account default/persistence,
create/edit/format/autosave, overlapping saves, failed-save retry, Ctrl+S,
flush before switching documents/accounts and on browser back, upload guards and
markdown conversion, sharing grants/inline errors/revocation, read-only and
write-access UIs, 404 handling, deletion, and mobile overflow.

For v2, the same kind of throwaway Playwright pass covered the History
list/preview, owner/write restore with editor refresh, read-only history
access, and PDF download against the real backend. The final independent QA
results and the live URL are recorded in the root [README](../README.md) and
[SUBMISSION.md](../SUBMISSION.md).
