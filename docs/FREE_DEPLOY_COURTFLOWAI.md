# Deploy `courtflowai` on Hugging Face Spaces ($0 / Month)

**Live URL:** `https://<your-hf-username>-courtflowai.hf.space`
**Hosting:** Hugging Face Spaces (`Docker`, CPU Basic: **2 vCPU · 16 GB RAM · 50 GB disk — $0/mo**)
**Persistence (Phase 1 Preview):** `DEMO_MODE=true` + Google Sign-In (`RAG_ENTAILMENT_JUDGE=false`, fast deterministic entailment active on every reply)
**Data Bundle:** Private HF Dataset (~**367 MB** active SQLite + INT8 ONNX models + ~**1.12 GB** PDFs = **~1.49 GB** total; skips 151 MB legacy TF-IDF files)

---

## Step 1 — Create Free HF Account & Tokens
1. Sign up free at https://huggingface.co/join (no credit card required).
2. Create **two** tokens at https://huggingface.co/settings/tokens:
   - One **Write** token (local upload only — never commit or paste into Space secrets).
   - One **Read** token scoped to your private dataset (`HF_TOKEN` secret in the Space).

## Step 2 — Upload Active Knowledge Bundle to a Private HF Dataset
Create a **Private** dataset named `courtflowai-data` at https://huggingface.co/new-dataset, then run in PowerShell:

```powershell
pip install -U huggingface_hub
hf auth login

# 1) Active RAG index + INT8 ONNX models (~367 MB; excludes legacy TF-IDF & user DB)
hf upload <your-username>/courtflowai-data `
  "C:\Users\kushw\OneDrive\Desktop\projects\courtflow-ai\storage\knowledge" knowledge `
  --repo-type dataset `
  --exclude "vectorizer.pkl" --exclude "embeddings.npz" --exclude "courtflow_users.sqlite*" `
  --exclude "*.sqlite-shm" --exclude "*.sqlite-wal" --exclude "**/.cache/**"

# 2) Original JUDI PDFs (~1.12 GB, 1,453 files)
hf upload <your-username>/courtflowai-data `
  "C:\Users\kushw\Desktop\judi files" judi_files `
  --repo-type dataset
```

*(Older `huggingface_hub` versions use `huggingface-cli upload` with the same `--repo-type dataset` and `--exclude` flags.)*

## Step 3 — Push Clean Code to a New HF Space (`courtflowai`)
1. Go to https://huggingface.co/new-space
2. Name: **`courtflowai`** | SDK: **Docker** | Hardware: **CPU basic (Free)** | Visibility: **Private** (recommended while testing).
3. Push from a clean staging folder (so `.env` and `storage/` are **never** pushed):

```powershell
$stage = "C:\Users\kushw\tmp\courtflow-hf-space"
Remove-Item -Recurse -Force $stage -ErrorAction SilentlyContinue
New-Item -ItemType Directory -Force $stage | Out-Null

$src = "C:\Users\kushw\OneDrive\Desktop\projects\courtflow-ai"
foreach ($dir in @("app","db","scripts","eval")) {
  Copy-Item -Recurse -LiteralPath "$src\$dir" -Destination "$stage\$dir"
}
Copy-Item -LiteralPath "$src\requirements.txt","$src\pyproject.toml","$src\VERSION","$src\.dockerignore" -Destination $stage
Copy-Item -LiteralPath "$src\Dockerfile.hf" -Destination "$stage\Dockerfile"
Copy-Item -LiteralPath "$src\README_HF_SPACE.md" -Destination "$stage\README.md"

# Remove any stray __pycache__ or local eval result artifacts if desired
Get-ChildItem -Path $stage -Recurse -Directory -Filter "__pycache__" | Remove-Item -Recurse -Force

Set-Location $stage
git init -b main
git add .
git commit -m "Deploy CourtFlow AI (P0-P3) to HF Spaces"
git remote add space "https://huggingface.co/spaces/<your-hf-username>/courtflowai"
git push --force space main
```

## Step 4 — Add ONLY These Secrets in Space Settings → Variables and secrets
> Rotate `FREE_LLM_API_KEY` and `GOOGLE_CLIENT_SECRET` before pasting if they were ever shared in chat. Do **not** copy unrelated keys (`NODE_ENV`, `JWT_SECRET`, `SUPABASE_BUCKET_NAME`, etc.).

| Secret / Variable | Value |
|---|---|
| `FREE_LLM_BASE_URL` | `https://integrate.api.nvidia.com/v1` |
| `FREE_LLM_MODEL` | `nvidia/nemotron-3.5-lightning-30b-a3b` |
| `FREE_LLM_API_KEY` | *(rotated NVIDIA API key)* |
| `GOOGLE_CLIENT_ID` | `846126781172-o6rvu31aut8lhqbc27r1p42o61dgnfaq.apps.googleusercontent.com` |
| `GOOGLE_CLIENT_SECRET` | *(rotated Google OAuth secret)* |
| `GOOGLE_REDIRECT_URI` | `https://<your-hf-username>-courtflowai.hf.space/auth/google/callback` |
| `HF_DATASET_REPO` | `<your-username>/courtflowai-data` |
| `HF_TOKEN` | *(HF Read token)* |

Optional (already defaulted in `Dockerfile.hf`): `DEMO_MODE=true`, `RAG_EMBEDDING_BACKEND=onnx_bge`, `RAG_RERANKER_ENABLED=auto`, `RAG_ENTAILMENT_JUDGE=false`, `COOKIE_SECURE=true`.

## Step 5 — Whitelist Live URL in Google Cloud Console
In **Credentials → Web OAuth Client**, keep `http://127.0.0.1:8000` and add:
- Authorized JavaScript origin: `https://<your-hf-username>-courtflowai.hf.space`
- Authorized redirect URI: `https://<your-hf-username>-courtflowai.hf.space/auth/google/callback`

## Step 6 — Post-Deploy Smoke Checks
1. **Health:** open `https://<your-hf-username>-courtflowai.hf.space/health` — verify `"status": "ok"`, `"provider": "live"`, and matching `"rag_corpus_version"`.
2. **Startup logs:** confirm `[hf_bootstrap] Bootstrap complete (~367.x MB knowledge/models, ... PDFs).` with **zero** missing ONNX/reranker warnings.
3. **Google Sign-In:** log in, confirm `/knowledge/stats` loads, confirm `/knowledge/sources` contains **no** `original_rel_path`.
4. **PDF viewer:** open a source link with `#page=20` and confirm inline PDF renders.
5. **RAG quality check:** ask *"Must an agreement to sell agricultural land worth 5 lakh rupees be registered in Andhra Pradesh?"* — confirm AP `s.17(1)(g)` note appears and zero AP Apartments / Karnataka leakage.

## Phase 2 Upgrade (After Preview Works)
Switch from ephemeral preview to durable **Supabase PostgreSQL**:
1. Run migrations `0001–0008` on your dedicated Supabase database.
2. Add `DATABASE_URL` (least-privilege `courtflow_app` pooler URL) to Space Secrets.
3. Set `DEMO_MODE=false` and `APP_ENV=simulation` (or `production` once ready).

## Honest Free-Tier Caveats
- **Cold sleep:** Free HF Spaces sleep after ~48h idle; first wake takes ~20–60s (faster when the dataset stays cached on the container disk).
- **Ephemeral accounts/chats in `DEMO_MODE=true`:** Container rebuilds wipe `courtflow_users.sqlite` and RAM chat history — Google Sign-In recreates users automatically until you connect Supabase PostgreSQL.
