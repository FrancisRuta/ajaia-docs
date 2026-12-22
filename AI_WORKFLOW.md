# AI workflow

This note records how **Ajaia Docs** was produced with AI agents and AgentTeams. It is a process record, not a product claim: details that were not verified are marked as such. See [README.md](README.md) for the product, [ARCHITECTURE.md](ARCHITECTURE.md) for the design, [SUBMISSION.md](SUBMISSION.md) for the evaluator checklist, and [LIVE_URL.md](LIVE_URL.md) for the live URL mechanics.

## At a glance

| Phase | What was built | How it was coordinated | Outcome |
| --- | --- | --- | --- |
| 1. Initial team build | Documents CRUD, rich-text autosave editor, `.txt`/`.md` upload, seeded-user sharing, SQLite, README/ARCHITECTURE, free-tier configs | AgentTeams plan with backend, frontend, docs and reviewer roles; plan approved before work; work split along the API contract | 117 pytest tests; independent QA **PASS** |
| 2. Follow-up iteration | `.docx` import via `mammoth`; upload limit raised to **10 MB**; docs and UI refreshed | Captain-led change across backend, frontend, docs and reviewer; Playwright re-check | 122 pytest tests; Playwright re-check |
| 3. v2 (this phase) | Version history + restore, PDF export, single-origin static serving, temporary live URL, docs, QA | AgentTeams: backend and frontend in parallel against a frozen contract; deploy; docs; independent reviewer | 162 pytest tests (122 + 40); frontend typecheck/build; live URL verified; independent QA **PASS** (75 HTTP checks, 61 browser checks) |
| 4. Durable live deployment | The app is live on Render (backend) + Vercel (frontend) + Neon Postgres | User requested a deployment that persists when the local machine is off, created the GitHub repo and provider accounts, and completed the browser sign-in and dashboard steps; captain linked Neon, pushed the code, and verified the stack | Durable URL **live**; CORS, autosave, history/restore, PDF export and read-only access verified; data confirmed in Neon |

## Phase 1 — initial build

The team plan was created and approved before work started (the AgentTeams team state records the plan, roles and an `approvedAt` timestamp). The human supplied the product goal and the free-of-charge constraint; the captain decomposed it into roles:

- **backend**: FastAPI app, SQLAlchemy models, HTML sanitizer, upload conversion, pytest suite.
- **frontend**: React + TypeScript + Vite editor, autosave state machine, sharing UI, hash routing.
- **docs**: read the finished code first, then README, ARCHITECTURE, Render/Vercel configs, optional Dockerfile and root `.gitignore`.
- **reviewer**: an independent QA task after documentation; implementers do not approve their own work.

The initial team run hit a tooling problem: the AgentTeams plugin **0.1.32** failed to spawn workers under **DSH 0.3.0-rc.4**. The plugin was updated to **0.1.34**. Native subagents were used temporarily as a fallback while team workers could not be spawned; those helpers were then stood down and the AgentTeams team resumed its task chain. The phase finished with **117 passing backend tests** and a **QA PASS** from the reviewer (reported in the v1 team archive).

Cross-cutting issues were routed to their owner instead of being patched out of band; for example, a `python-dotenv` requirement for `uvicorn --env-file` was found during the docs pass and fixed by the captain.

## Phase 2 — `.docx` and 10 MB follow-up

After the initial QA pass, the captain led a follow-up iteration rather than opening a new team:

- backend added `.docx` → HTML conversion with **mammoth** (headings, emphasis, lists, tables; images dropped) and raised the upload/content limit to **10 MB**;
- frontend added the `.docx` upload guard and refreshed the helper text;
- docs updated the claims, and the suite grew from **117 to 122 tests**;
- a **Playwright** browser pass re-checked the refreshed UI against the real backend.

## Phase 3 — v2 (version history, PDF export, live URL, docs)

The v2 request was to extend the working app with document version history and PDF export, add this workflow note and `SUBMISSION.md`, publish a free live URL for external testing, and preserve all existing functionality.

The team plan assigned five workers:

| Role | Responsibility |
| --- | --- |
| backend | `DocumentVersion` model, three version routes, PDF export, optional static serving, pytest coverage |
| frontend | History list/preview/restore, Export PDF, relative API base for same-origin builds |
| deploy | Build a free live URL and record it in `LIVE_URL.md` |
| docs | README, ARCHITECTURE, frontend README, this note and `SUBMISSION.md` |
| reviewer | Independent QA after docs: tests, builds, real HTTP/Playwright, live URL, docs consistency |

The **API contract was frozen before implementation**: endpoints, JSON shapes, status codes, snapshot capture rules (create/upload/effective PATCH/restore), the 50-version cap, restore semantics, and PDF response/error behavior. Backend and frontend then worked **in parallel** against that contract; deploy waited for both, docs read the finished code, tests, `LIVE_URL.md` and task outputs, and the independent reviewer runs after docs. Implementers did not approve their own work.

What shipped in this phase:

- **Backend**: snapshots on create/upload/effective PATCH/restore, newest-first summary/detail routes, owner/write-only restore, 50-version retention, cascade deletes; PDF export with `xhtml2pdf` and sanitize-before-render; an optional `FRONTEND_DIST` static mount after `/api`; 40 new tests, **162 total**.
- **Frontend**: History panel with read-only, client-sanitized preview; confirmed restore that flushes pending edits, suspends autosave and remounts the editor; Export PDF for all access levels; relative API base when `VITE_API_BASE_URL` is explicitly empty (absent still defaults to `http://localhost:8000`).
- **Deploy**: built the frontend with an empty `VITE_API_BASE_URL`, ran the single-origin app with `FRONTEND_DIST` on `127.0.0.1:8010`, and exposed it through a free, account-less **Cloudflare Quick Tunnel**. The public checks (built page/assets, health, create/edit, versions, restore, PDF) are recorded in [LIVE_URL.md](LIVE_URL.md). The URL is temporary and machine-bound.
- **Docs**: this file, `SUBMISSION.md`, and updates for the new features, tests and deployment.

**The initial live deployment was the free Quick Tunnel.** It was chosen because it is free, account-less and requires no repository remote; the tradeoff was explicitly accepted as temporary.

## Phase 4 — durable live deployment

After the tunnel was live, the user asked for a deployment that **persists when the local machine is off**. That changed the deployment direction:

- **GitHub Pages was ruled out** because it serves static files only and cannot host the FastAPI backend.
- The chosen free durable stack is **Render (backend) + Vercel (frontend) + Neon free Postgres** for persistence.
- Render's free web service has an ephemeral filesystem, so SQLite data is lost on redeploy/restart/spin-down; Render's own free Postgres expires after 30 days under current terms, hence **Neon** is the recommended durable database.
- The required env vars and CORS order are documented in [README.md](README.md#deployment-free-tier): `DATABASE_URL` (Neon), `ALLOWED_ORIGINS` (exact Vercel origin), `VITE_API_BASE_URL` (Render URL, build time), with Vercel root directory `frontend`.

The deployment was then completed with the user's accounts:

1. The user created the public GitHub repo `FrancisRuta/ajaia-docs`; the captain committed the v2 code and pushed it to `main`.
2. **Neon:** the user created project `restless-bird-94774486` (org `org-cool-fire-30506759`). The captain installed the Neon CLI locally (a global npm install was denied by filesystem permissions), completed browser OAuth sign-in, and ran `neon init -y --no-agent-setup --no-config --org-id ... --project-id ...`. DeepSeek Harness is not a Neon-supported coding-agent target, so the optional agent skills/MCP setup was skipped rather than mislabelled. Neon linked the repo and pulled variables into `.env.local`; the captain copied the unpooled `DATABASE_URL` into `backend/.env` without printing it, then verified schema creation and the three seeded users in Neon.
3. **Render:** the user applied the Blueprint. `/` returning 404 was expected (the API only serves `/api/*`; `/api/health` was 200). A first persistence check showed Render was still on SQLite because `DATABASE_URL` was the Blueprint's default; the user replaced it with the Neon URL and redeployed. The same write-then-check-in-Neon test then passed.
4. **Vercel:** the user deployed the repository with root directory `frontend` and `VITE_API_BASE_URL` pointing at the Render service. The first CORS preflight from the Vercel origin was rejected; the user set Render's `ALLOWED_ORIGINS` to the exact Vercel origin, after which preflight returned 200.
5. The old local backend and Cloudflare tunnel were stopped after the durable deployment passed verification.

The live URLs and verification record are in [LIVE_URL.md](LIVE_URL.md).

## Verification philosophy

Claims in the repo are backed by evidence, and the evidence type is stated:

- **Backend**: real pytest runs through `TestClient` against a real SQLAlchemy engine and a temporary SQLite file per test, with no mocks apart from deliberate renderer-failure injection. Current command and result: `cd backend && .venv/bin/python -m pytest -q` → **162 passed, 1 warning**.
- **Frontend**: `npm run typecheck` and `npm run build` (both pass), plus real-browser Playwright checks against a running backend. Those browser scripts are temporary and not committed; there is no committed frontend unit/E2E suite or CI.
- **Live URL**: first verified through the public temporary tunnel, then verified end-to-end on the durable stack. CORS preflight and real requests from the Vercel origin succeed; Playwright against the Vercel app exercised create/edit autosave, three snapshots, preview/restore, PDF download, read-only Bob history/PDF access, and no page errors. A document created through the deployed UI was found in Neon by the captain and then deleted together with its versions and shares. See [LIVE_URL.md](LIVE_URL.md).
- **Docs**: written after reading the finished code, tests and task outputs; commands, paths, endpoint shapes and status codes were cross-checked. README/ARCHITECTURE/frontend README were re-read for stale claims (version history and PDF export are now described as present, with their real limits).
- **Independent QA**: v1 ended in a reviewer PASS. The v2 independent QA task ran after docs and **PASSED** with no blocking defects: 162 backend tests pass, 75/75 black-box HTTP checks pass (version history, permissions, retention, cascade delete, PDF export, static serving, upload boundaries), 61/61 Playwright browser checks pass (history list/preview/restore, stale-autosave safety, read/write permissions, PDF download, original flows, mobile), and the public tunnel URL passed 19/19 API + 10/10 browser checks. Three non-blocking doc wording nits were fixed by the captain; QA did not edit application code.

**Not run / not claimed:** a committed automated frontend test suite, load/security scanning, or non-Latin PDF font rendering. The known limits are listed in [README.md](README.md#known-limitations-and-non-goals).

## What AI did vs. what the human and captain decided

- **Human/stakeholder**: requested the product and the v2 asks (version history, PDF export, free live URL, AI workflow note, `SUBMISSION.md`), preserved-functionality requirement, and the free-of-charge constraint; later requested a deployment that persists when their machine is off; created the GitHub repository and provider accounts, completed the Neon browser sign-in, and entered the dashboard environment variables.
- **Captain (an AI agent leading the team)**: decomposed and assigned work, froze the API contract, coordinated parallel backend/frontend work, made deployment-tooling decisions, independently verified the live URLs, led the `.docx`/10 MB iteration, linked Neon locally, pushed the repo, verified Neon persistence and the durable stack, routed repairs to owners and owns final integration. The plan/roles were approved before execution per the team record.
- **AI worker agents**: wrote the application code, tests, frontend UI, deployment configs, live-tunnel scripts, documentation and independent QA evidence. The deploy agent ran the local processes and tunnel; the reviewer is separate from the implementers.
- **AI assistance was not used to hide gaps**: the early temporary tunnel (now retired), Latin-1 PDF fonts, lack of real authentication/realtime, 50-snapshot cap, free-tier sleeping/limits, and the user-completed provider dashboard steps are stated in the docs.

## Constraints honored

- **Free of charge**: no paid service, subscription or API was used in any phase. The live deployment uses the free Render web service, Vercel Hobby and Neon Free tiers; the retired tunnel was also free. Provider accounts were created by the user; the captain used the Neon sign-in session and never printed connection strings.
- **No overbuilding**: no realtime collaboration (WebSockets/CRDT), no real authentication/sessions, and no diff/OT version-history machinery. Version history is a bounded snapshot/restore feature (50 snapshots, no labels/diff/comments), and PDF export is print-oriented rather than a full document-conversion suite.
- **Preserve existing functionality**: the original 122 tests continue to pass alongside 40 new ones; the browser checks cover the original editor, autosave, sharing, uploads and account switching as well as the new features.

## Key files

- Product and API: [README.md](README.md)
- Design and tradeoffs: [ARCHITECTURE.md](ARCHITECTURE.md)
- Evaluator checklist: [SUBMISSION.md](SUBMISSION.md)
- Live URL record: [LIVE_URL.md](LIVE_URL.md)
- Backend tests: [`backend/tests/`](backend/tests) (version, PDF and static-serving tests are `test_versions.py`, `test_pdf_export.py`, `test_static_serving.py`)
- Backend implementation: [`backend/app/routes.py`](backend/app/routes.py), [`backend/app/models.py`](backend/app/models.py), [`backend/app/pdf_utils.py`](backend/app/pdf_utils.py)
- Frontend implementation: [`frontend/src/components/HistoryPanel.tsx`](frontend/src/components/HistoryPanel.tsx), [`frontend/src/components/DocumentEditor.tsx`](frontend/src/components/DocumentEditor.tsx), [`frontend/src/api.ts`](frontend/src/api.ts)
- Deployment configs: [render.yaml](render.yaml), [frontend/vercel.json](frontend/vercel.json), [backend/Dockerfile](backend/Dockerfile)
- Docs task details live in the AgentTeams task outputs; the team state itself is not part of the repository.
