# Zero-Cost Hosting & Deployment Guide (₹0 Required)

This project supports two completely free deployment options with **zero credit card or paid plan requirements**.

---

## Option A: Zero-Cost Local Full AI Mode (Recommended)

Everything runs locally on your machine: React Frontend + FastAPI Backend + SQLite + Scikit-learn ML + **Ollama Open-Source LLM**.

- **Cost:** ₹0
- **Privacy:** All campaign data and model prompts stay 100% local.
- **Persistence:** `code/data/app_state.sqlite` persists permanently on local disk.
- **Windows Quick Start:**
  1. Run `setup.bat` (optional model pull, e.g., `qwen2.5:3b`).
  2. Run `start.bat`.
- **Docker Compose:**
  - With host Ollama or deterministic fallback: `docker compose -f deployment/docker-compose.yml up --build`
  - With containerized Ollama: `docker compose -f deployment/docker-compose.yml --profile ollama up --build`

---

## Option B: Zero-Cost Public Demonstration (Cloudflare Pages + Render Free Tier)

Because free cloud tiers provide ~512 MB RAM and 0.1 vCPU, **they cannot host a multi-GB Ollama LLM**. In public hosted mode, the backend transparently runs **Mode 2: Free Hosted Deterministic Mode** (`HOSTED_MODE=true`), displaying `Mode 2: Free Hosted (Deterministic Fallback)` honestly in the UI.

### Verified Free-Tier Provider Comparison (2026)

| Component | Recommended Free Provider | Free-Tier Limits | Credit Card Required? | Important Caveats |
| --- | --- | --- | --- | --- |
| **Frontend** | **Cloudflare Pages** | Unlimited static bandwidth, 500 builds/mo, 20k files, 25 MiB max file | **No** | Commercial use allowed; Worker SSR functions capped at 100k req/day (not needed for static Vite SPA). |
| *Frontend Alt* | **Netlify Free** | 300 credits/mo (~15 GB bandwidth or ~20 prod builds) | **No** | Hard-pauses all sites if monthly credits reach 0. |
| *Frontend Alt* | **GitHub Pages** | 100 GB/mo soft bandwidth, static only | **No** | Public repositories on Free plan. |
| **Backend** | **Render Free Tier** | 750 instance hrs/mo, 0.1 vCPU, 512 MB RAM, 5 GB outbound bandwidth/mo, 500 build mins/mo | **No** | **Sleeps after 15 min inactivity** (30–60s cold start). **Ephemeral disk**: SQLite execution history resets on redeploy/restart! |
| *Backend Alt* | **Self-Hosted Docker** | Unlimited (your hardware / free VM) | **No** | Full SQLite persistence + optional Ollama. |

> Note: **Vercel Hobby** is excluded for commercial/client work (restricted to personal non-commercial use). **Koyeb** requires a credit card pre-authorization ($29 hold). **Hugging Face Spaces** custom Docker containers typically require a paid PRO plan ($9/mo).

### Step-by-Step Free Public Deployment

#### 1. Deploy Backend on Render (Free Tier)
1. Push this repository to GitHub (keep `dataset/` accessible if deploying the public demo, or mount it in your container build; note `code/data/app_state.sqlite` uses `/tmp/app_state.sqlite` on Render).
2. Sign in to [Render](https://render.com/) without adding a credit card.
3. Click **New + → Blueprint** (or **Web Service**) and point to `deployment/render.yaml` (or `deployment/Dockerfile.backend`).
4. Set environment variables:
   - `HOSTED_MODE=true`
   - `AGENT_OPERATING_MODE=free_hosted`
   - `APP_DB_PATH=/tmp/app_state.sqlite`
   - `CORS_ORIGINS=https://<your-pages-subdomain>.pages.dev`
5. Note your free Render URL: `https://<your-service>.onrender.com`.

#### 2. Deploy Frontend on Cloudflare Pages (Free Tier)
1. Sign in to [Cloudflare Dashboard](https://dash.cloudflare.com/) → **Workers & Pages → Create → Pages → Connect to Git**.
2. Configure build settings:
   - **Root directory:** `frontend`
   - **Build command:** `npm run build`
   - **Build output directory:** `dist`
   - **Environment variable:** `VITE_API_BASE_URL=https://<your-service>.onrender.com`
3. Deploy! Your app will be live on `https://<project>.pages.dev`.
4. Update `CORS_ORIGINS` on Render to match your exact `https://<project>.pages.dev` URL.

### Persistence Limitation on Free Hosted Backend
Render Free Web Services use an **ephemeral filesystem**. New interactive agent runs stored in `/tmp/app_state.sqlite` persist while the container stays awake, but **reset whenever the instance sleeps/restarts or redeploys**. The 500 scored requests, 30 campaign briefs, and ML artifacts are baked read-only into the container image and always remain available.

