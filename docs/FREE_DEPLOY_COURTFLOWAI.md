# Deploy `courtflowai` for $0 / Month (Zero Credit Card)

**Live URL you get:** `https://<your-hf-username>-courtflowai.hf.space`
**Hosting:** Hugging Face Spaces (`Docker`, CPU Basic: **2 vCPU · 16 GB RAM · 50 GB disk — $0 forever**)
**Data Storage:** Private Hugging Face Dataset (holds the ~320 MB RAG index + 1.05 GB PDFs for **$0**)

## Step 1 — Create Free Account & Access Token
1. Sign up free at https://huggingface.co/join (no credit card needed).
2. Create a token at https://huggingface.co/settings/tokens with **Write** permission (save it safely — never paste it in public repos).

## Step 2 — Upload Your Index & PDFs to a Private HF Dataset
Create a **Private** dataset named `courtflowai-data` at https://huggingface.co/new-dataset, then run from PowerShell:
```powershell
pip install huggingface_hub
huggingface-cli login
# Upload RAG index (~320 MB)
huggingface-cli upload <your-username>/courtflowai-data "C:\Users\kushw\OneDrive\Desktop\projects\courtflow-ai\storage\knowledge" knowledge --repo-type dataset
# Upload original JUDI PDFs (~1.05 GB)
huggingface-cli upload <your-username>/courtflowai-data "C:\Users\kushw\Desktop\judi files" judi_files --repo-type dataset
```

## Step 3 — Create the Space Named `courtflowai`
1. Go to https://huggingface.co/new-space
2. Name: **`courtflowai`** | SDK: **Docker** | Hardware: **CPU basic (Free)** | Visibility: Public or Private.
3. In your local repo copy, use `Dockerfile.hf` as `Dockerfile` and `README_HF_SPACE.md` as `README.md`, then push (without `.env` or `storage/`!).

## Step 4 — Add Secrets in Space Settings → Variables and secrets
Add these **Secrets**:
- `FREE_LLM_BASE_URL` = `https://integrate.api.nvidia.com/v1`
- `FREE_LLM_MODEL` = `nvidia/nemotron-3.5-lightning-30b-a3b`
- `FREE_LLM_API_KEY` = *(your rotated NVIDIA API key)*
- `GOOGLE_CLIENT_ID` = `846126781172-o6rvu31aut8lhqbc27r1p42o61dgnfaq.apps.googleusercontent.com`
- `GOOGLE_CLIENT_SECRET` = *(your rotated Google OAuth secret)*
- `GOOGLE_REDIRECT_URI` = `https://<your-hf-username>-courtflowai.hf.space/auth/google/callback`
- `HF_DATASET_REPO` = `<your-username>/courtflowai-data`
- `HF_TOKEN` = *(your HF Read token)*

## Step 5 — Whitelist Your Live URL in Google Cloud Console
Open your Web OAuth client in Google Cloud Console and add:
- Authorized JavaScript origin: `https://<your-hf-username>-courtflowai.hf.space`
- Authorized redirect URI: `https://<your-hf-username>-courtflowai.hf.space/auth/google/callback`

*(Keep `http://127.0.0.1:8000` in the same list so local dev keeps working!)*

## Honest Free-Tier Caveats
- **Cold sleep:** Free HF Spaces sleep after 48h of inactivity (first visit after sleep takes ~20–60s to pull the dataset).
- **Local user accounts:** On free ephemeral Space storage, `courtflow_users.sqlite` resets on full container rebuild — **Google Sign-In** re-creates the user instantly with zero data loss, and conversations persist longer once you connect a free Supabase PostgreSQL `DATABASE_URL` (500 MB free).
- **Custom exact domain `courtflowai.com`:** `.com` domains cost ~$10/yr — the `courtflowai.hf.space` HTTPS subdomain is **$0 forever**.
