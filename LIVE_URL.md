# Live deployment

**Live app:** https://ajaia-docs-ecru-gamma.vercel.app

**API:** https://ajaia-docs-api-mqwl.onrender.com (`/api/health` → `{"status":"ok"}`)

- Last verified: 2026-12-22T08:27–08:30 UTC
- This is the **durable** deployment. It does not depend on this machine being on.
- The earlier temporary Cloudflare Quick Tunnel demo has been retired (both local processes were stopped); its old URL is no longer expected to work.

## Stack

| Component | Detail |
| --- | --- |
| Frontend | Vercel (Hobby, free) at `https://ajaia-docs-ecru-gamma.vercel.app`; project root `frontend`; build-time `VITE_API_BASE_URL=https://ajaia-docs-api-mqwl.onrender.com` |
| Backend | Render free web service `ajaia-docs-api-mqwl` at `https://ajaia-docs-api-mqwl.onrender.com`; root `backend`; `render.yaml` Blueprint |
| Database | Neon free Postgres project `restless-bird-94774486`, branch `production` (org `org-cool-fire-30506759`); the app connects with the unpooled `DATABASE_URL` |
| Source | https://github.com/FrancisRuta/ajaia-docs (`main`) |
| CORS | Render `ALLOWED_ORIGINS=https://ajaia-docs-ecru-gamma.vercel.app` (exact origin) |

Environment variables live in the Render and Vercel dashboards, not in git. Locally, Neon also linked the repo: `.neon`, `.env.local` and `backend/.env` are gitignored and contain the connection string; the string is never printed in chat or committed.

## Verification performed on the durable stack

- **CORS:** preflight `OPTIONS /api/documents` with `Origin: https://ajaia-docs-ecru-gamma.vercel.app` → **200** with matching `Access-Control-Allow-Origin`; actual `GET /api/documents` with the Vercel origin → **200**.
- **Frontend:** the Vercel page loads, its JS bundle contains the Render API URL and no `localhost` API references.
- **Browser E2E (Playwright against the Vercel app):**
  - users load from the Render API over CORS; default account is Alice;
  - create/edit autosave reached **Saved**;
  - History listed 3 snapshots, previewed an older one, and **Restore this version** reverted the editor;
  - **Export PDF** downloaded `Durable E2E.pdf` (1,930 bytes, starts with `%PDF`);
  - sharing Bob as **Can view** worked; Bob saw the document under Shared with me, got a read-only editor with no Save/Share, could preview history with no restore control, and exported a PDF (`Durable E2E.pdf`, 1,918 bytes);
  - no page or console errors.
- **Neon persistence:** the document created through the Vercel UI was read directly from Neon by the captain (4 snapshots), then deleted through the Render API. Deleting it also removed its versions and shares from Neon.
- **Health:** `GET https://ajaia-docs-api-mqwl.onrender.com/api/health` → **200** `{"status":"ok"}`; `/` on the API host returning 404 is expected (the API serves `/api/*`; the UI is on Vercel).
- The earlier tunnel deployment passed its own checks before it was retired; that evidence is retained in the AI workflow history and is not a claim about the current URLs.

## Re-deploying / changing environment variables

- **Frontend:** Vercel redeploys on pushes to `main`. `VITE_API_BASE_URL` is a build-time variable; changing it requires a redeploy. The root directory must stay `frontend`.
- **Backend:** Render deploys from `main` using `render.yaml`. The live service overrides `DATABASE_URL` (Neon) and `ALLOWED_ORIGINS` in the dashboard; if the Blueprint is re-synced, ensure those values remain set. Render's free instance spins down after inactivity, so the first request can take 30–60 seconds.
- **Database:** Neon Free includes 1 GB storage and 100 CU-hours per project; Render's free web filesystem is ephemeral, which is why Postgres is used for data that must survive.
- **Schema:** the app creates tables and seeds the three demo users at startup; there are no migrations.

## Caveats

- **Demo identity only:** `X-User-Id` is trusted as-is; there are no passwords or sessions. The public URLs are unauthenticated — anyone with the link can create, edit, restore, and export documents. Test only; do not store sensitive data.
- **Free tiers:** Render sleeps on inactivity; Neon and Vercel free tiers have usage/storage limits. No paid service is used.
- **Known product limits:** 50 snapshots per document (oldest pruned), no diff/labels, no realtime collaboration, last-write-wins across tabs, PDF export is print-oriented with Latin-1 built-in fonts (non-Latin text may render as boxes), `.docx` images dropped.
- **Local temporary demo (optional, not live):** the git-ignored `.run/` directory still has `start-backend.sh` / `start-tunnel.sh` for a free same-origin Cloudflare Quick Tunnel demo. Any such URL is temporary and machine-bound; it is not the production link.
