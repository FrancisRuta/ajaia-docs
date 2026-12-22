# Live demo URL

**Live URL:** https://excited-screensavers-donation-worked.trycloudflare.com

- Recorded: 2026-12-22T07:38:29Z (UTC)
- Last public verification: 2026-12-22T07:38:29Z (UTC) — `GET /` → 200, `GET /api/health` → 200
- This is a **free, account-less Cloudflare Quick Tunnel** running on this machine. It is temporary and has no uptime guarantee. See [Caveats](#caveats) and the durable Render + Vercel steps in [README.md](README.md#deployment-free-tier).

## What is running

| Component | Detail |
| --- | --- |
| App (frontend + API, single origin) | Uvicorn on `127.0.0.1:8010` — serves the built frontend at `/` and the API at `/api/*` |
| Backend process | PID `63595` (detached session, survives the task), log `.run/backend.log` |
| Tunnel process | `cloudflared` PID `63765`, log `.run/tunnel.log` |
| Public route | `https://excited-screensavers-donation-worked.trycloudflare.com` → `http://127.0.0.1:8010` (only the app port is forwarded) |
| Database | SQLite at `data/live.db` (persistent local file; `*.db` is gitignored) |
| Built frontend | `frontend/dist/`, built with `VITE_API_BASE_URL=` (empty) so the app calls **same-origin** `/api/...` |

Neither the DSH Web GUI (`127.0.0.1:3080`) nor any other local service is exposed: the tunnel forwards only port 8010, and the app binds to `127.0.0.1`.

Runtime artifacts (all in gitignored `.run/`): `start-backend.sh`, `start-tunnel.sh`, `backend.pid`, `tunnel.pid`, `tunnel.url`, `backend.log`, `tunnel.log`, and the downloaded `bin/cloudflared`.

## Verification performed through the public URL

All checks were made against `https://excited-screensavers-donation-worked.trycloudflare.com`, not localhost.

- `GET /` → **200** `text/html`, the built `index.html` (title “Ajaia Docs”), with hashed `/assets/...` references.
- `GET /assets/index-DPIU4Jzn.js` → **200** `text/javascript`; `GET /assets/index-BSUy1iJD.css` → **200** `text/css`.
- `GET /api/health` → **200** `{"status":"ok"}`.
- `GET /api/users` with `X-User-Id: 1` → **200**, demo users returned.
- `POST /api/documents` with `X-User-Id: 1` → **201** (write works through the tunnel). Created document `id=1`, title “Live smoke test”.
- `PATCH /api/documents/1` → **200** (second version created).
- `GET /api/documents/1/versions` → **200**, newest-first list with versions `2` and `1`.
- `GET /api/documents/1/versions/1` → **200**, version detail includes content.
- `POST /api/documents/1/versions/1/restore` → **200**, content restored to the v1 snapshot.
- `GET /api/documents/1/export/pdf` with `X-User-Id: 1` → **200** `application/pdf` (~1.9 KB, starts with `%PDF-1.4`), `Content-Disposition: attachment; filename="Live-smoke-test.pdf"`.
- The built JS bundle contains **no** `localhost` references, so the page has no mixed-content or localhost API calls; it uses relative same-origin `/api` paths.

The “Live smoke test” document (owner Alice, user 1) remains in `data/live.db` as a visible write/history/PDF example for testers.

## How to stop / restart

Stop both processes:

```bash
cd /home/ffdruta/Projects/ajaia-docs
kill "$(cat .run/backend.pid)" "$(cat .run/tunnel.pid)"
```

Restart the app (same port, same database):

```bash
cd /home/ffdruta/Projects/ajaia-docs
bash .run/start-backend.sh     # writes .run/backend.pid, log .run/backend.log
```

Restart the tunnel (a **new** random `trycloudflare.com` hostname is assigned, so update this file):

```bash
cd /home/ffdruta/Projects/ajaia-docs
bash .run/start-tunnel.sh      # writes .run/tunnel.pid, .run/tunnel.url, .run/tunnel.log
```

If cloudflared is missing (e.g. `.run/` was deleted), re-download it before starting:

```bash
mkdir -p .run/bin
curl -sSL -o .run/bin/cloudflared https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-amd64
chmod +x .run/bin/cloudflared
```

To rebuild the frontend after source changes: `cd frontend && VITE_API_BASE_URL= npm run build` (the empty value is required; `frontend/.env` sets `http://localhost:8000` for local dev).

To reset the live database (stop the backend first): delete `data/live.db`; it is recreated and seeded on next start.

## Caveats

- **Temporary and machine-bound.** Cloudflare Quick Tunnels are free and require no account, but they have no uptime guarantee. The URL changes every time `cloudflared` is restarted, dies if this machine sleeps/loses network, and only exists while both processes above are running. Do not treat this URL as a permanent deployment.
- **Public and unauthenticated.** The demo app identifies users with a plain `X-User-Id` header and has no real login. Anyone with the URL can create, edit, restore, and export documents. Use it for testing only; do not store sensitive data.
- **Durable hosting not provisioned here.** This environment has no Render/Vercel/Netlify credentials or CLIs and no git remote, so no provider deployment was made. For a permanent, free deployment, follow the Render (backend) + Vercel (frontend) instructions in [README.md](README.md#deployment-free-tier) — these require creating provider accounts and connecting a repository. Note Render's free tier has an ephemeral filesystem, so SQLite data resets unless Postgres is configured.
- **Tunnel fallback.** If Cloudflare Quick Tunnels are unavailable, a free localtunnel can be used instead: `npx localtunnel --port 8010` (prints a new public URL; it also has no uptime guarantee).
- **PDF export fonts.** The PDF renderer's built-in fonts cover Latin-1 only, so non-Latin scripts render as boxes in exported PDFs (known backend limitation, not a deployment issue).
