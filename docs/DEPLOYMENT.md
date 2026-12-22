# CourtFlow AI — Deployment Guide (Docker · Render · Railway)

> **Security First:** Never commit `.env`, API keys, Google secrets, `*.sqlite`, `*.npz`, `*.pkl`, or private court PDFs to Git. Also rotate any NVIDIA/Google secret previously pasted in chat before going live.

## Storage Requirement
The container is ~180 MB. The persistent volume mounted at `/data` holds:
- `/data/knowledge/` (~320 MB): `courtflow_rag.sqlite` (258 MB), `embeddings.npz` (61.8 MB), `vectorizer.pkl`, and `courtflow_users.sqlite`
- `/data/judi_files/` (~1.05 GB): Original 489 JUDI legal PDFs (required for `/knowledge/sources/{doc_id}/pdf`)

Use at least a **2–5 GB persistent disk** (`render.yaml` provisions 5 GB).

## Quick One-Line Code Fix Check
In `app/main.py`, local user accounts are stored at `storage/knowledge/courtflow_users.sqlite`. On Render/Railway, point `COURTFLOW_USERS_DB=/data/knowledge/courtflow_users.sqlite` (or mount `/data/knowledge` directly at `/app/storage/knowledge` — already supported via `docker-compose.yml`!).

---

## Option A: Deploy on Render (Easiest with Persistent Disk)
1. Push this repository (without `.env` or `storage/`) to a **private** GitHub repo.
2. Go to **Render Dashboard → New → Blueprint** and select the repo (`render.yaml` is auto-detected).
3. Fill the 4 secret env vars in Render:
   - `FREE_LLM_API_KEY` (rotated NVIDIA key)
   - `GOOGLE_CLIENT_ID`
   - `GOOGLE_CLIENT_SECRET` (rotated secret)
   - `GOOGLE_REDIRECT_URI` = `https://<your-app>.onrender.com/auth/google/callback`
4. After first deploy, open **Render Shell** (or `scp` over SSH) and upload:
   - `storage/knowledge/{courtflow_rag.sqlite,embeddings.npz,vectorizer.pkl}` → `/data/knowledge/`
   - `C:\Users\kushw\Desktop\judi files\*` → `/data/judi_files/`
5. In **Google Cloud Console → Credentials → your Web OAuth Client**, add:
   - Authorized JavaScript origin: `https://<your-app>.onrender.com`
   - Authorized redirect URI: `https://<your-app>.onrender.com/auth/google/callback`
6. In **OAuth Consent Screen**, publish from *Testing* to *In production* so all employees can sign in.

## Option B: Deploy on Railway
1. Push this repo to a **private** GitHub repo.
2. Create a **New Project → Deploy from GitHub Repo** (`railway.toml` + `Dockerfile` auto-detected).
3. Add a **Volume** mounted at `/data` (5 GB).
4. Set the same env vars as Render above, with `GOOGLE_REDIRECT_URI=https://<your-app>.up.railway.app/auth/google/callback`.
5. Upload `/data/knowledge/` and `/data/judi_files/` via Railway SSH/CLI.

## Option C: Any VPS with Docker Compose
```bash
# On the VPS (Ubuntu):
git clone <your-private-repo> courtflow-ai && cd courtflow-ai
cp .env.example .env  # fill secrets + GOOGLE_REDIRECT_URI
# Copy local index & PDFs into ./storage/knowledge and /srv/judi_files
JUDI_HOST_CORPUS_DIR=/srv/judi_files docker compose up -d --build
```
Put Caddy or Nginx in front with HTTPS pointing to `127.0.0.1:8000` (required for `COOKIE_SECURE=true` and Google OAuth).

## Production Cutover Note (PostgreSQL / Supabase)
When moving off local SQLite storage to Supabase PostgreSQL:
1. Run `db/migrations/0009_knowledge_rag.sql` using `scripts/migrate.py`.
2. Set `APP_ENV=production`, `DEMO_MODE=false`, `COOKIE_SECURE=true`, and your `DATABASE_URL` (non-superuser `courtflow_app` role).
3. Verify external LLM data-handling approval before routing confidential case records through NVIDIA's cloud API.
