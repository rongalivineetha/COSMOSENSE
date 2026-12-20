# COSMOSENSE – Production Deployment Preparation Guide

> **Notice:** COSMOSENSE is an informational cosmetic research prototype, not a medical diagnostic system or guarantee of product safety. Ensure all UI/API disclaimers (`2016-02-15` CosIng snapshot caveat, California CSCP absence caveat, uncalibrated ML prediction notice, and Open Beauty Facts attribution) remain intact in production.
>
> **₹0/month Academic Deployment:** For the step-by-step free-hosting runbook using **Vercel Hobby + Oracle Cloud Always Free (`A1.Flex` ARM64) + MongoDB Atlas Free**, see [OCI_DEPLOYMENT.md](OCI_DEPLOYMENT.md).

---

## 1. Environment & Production CORS Security

Set the backend environment variables using your hosting provider's encrypted secrets manager (never commit `.env` files):

```env
ENVIRONMENT=production
MONGODB_URL=<encrypted-mongodb-atlas-uri-in-host-secrets>
MONGODB_DB_NAME=cosmosense_db
ALLOWED_ORIGINS=https://your-cosmosense-frontend.example
TRUST_PROXY_HEADERS=true
TRUSTED_PROXY_HOPS=1
MODEL_BUNDLE_PATH=/var/data/cosmosense/tfidf_lr_ovr_bundle.joblib
```

### Enforced `ENVIRONMENT=production` Startup Checks
When `ENVIRONMENT=production`, [backend/app/config.py](backend/app/config.py) automatically refuses to boot if:
- `MONGODB_URL` is empty.
- `ALLOWED_ORIGINS` is empty or contains `*`.
- Any web origin in `ALLOWED_ORIGINS` uses plain `http://` instead of `https://`, or points to `localhost` / `127.0.0.1` / `::1`.

---

## 2. Per-IP Rate Limiting (`HTTP 429`)

To protect CPU- and database-intensive routes from public abuse, [backend/app/services/rate_limiter.py](backend/app/services/rate_limiter.py) enforces sliding-window per-IP limits (returning HTTP `429 Too Many Requests` with `Retry-After`):

| Endpoint(s) | Default Limit | Setting Variable |
| :--- | :---: | :--- |
| `POST /api/ingredients/ocr-extract` | `15 / 60s` | `RATE_LIMIT_OCR_PER_MINUTE` |
| `POST /api/ingredients/analyze`, `GET /api/products/{id}/analysis` | `30 / 60s` | `RATE_LIMIT_ANALYZE_PER_MINUTE` |
| `POST /api/recommendations`, `POST /api/products/compare` | `30 / 60s` | `RATE_LIMIT_RECOMMEND_PER_MINUTE` |
| `POST /api/assistant/chat` | `30 / 60s` | `RATE_LIMIT_ASSISTANT_PER_MINUTE` |
| `POST /api/profiles` | `20 / 60s` | `RATE_LIMIT_PROFILE_CREATE_PER_MINUTE` |

- Enable `TRUST_PROXY_HEADERS=true` **only** when running behind a trusted TLS reverse proxy (Nginx, Cloudflare, Render, Railway, Cloud Run) so client IPs are resolved accurately from `X-Forwarded-For`. Never trust `X-Forwarded-For` when exposing Uvicorn directly without a trusted reverse proxy.
- Set `TRUSTED_PROXY_HOPS` (positive integer `>= 1`, default `1`) to match the exact number of trusted reverse proxies in front of FastAPI appending to `X-Forwarded-For` (e.g., `1` for Render/Cloud Run directly; `2` when Cloudflare fronts Render). Rate limiting selects the hop right-to-left at index `-TRUSTED_PROXY_HOPS` and ignores spoofed leftmost entries.

---

## 3. ML Classifier Bundle Provisioning & Resource Sizing

Because `backend/artifacts/ingredient_classifier/tfidf_lr_ovr_bundle.joblib` (`~15.65 MB`) is intentionally excluded from Git, provision it cleanly on the backend host:

1. **Option A – Persistent Volume / Secret Artifact Mount (Recommended):**
   - Upload `tfidf_lr_ovr_bundle.joblib` privately into a mounted volume (e.g., `/var/data/cosmosense/tfidf_lr_ovr_bundle.joblib`) and set `MODEL_BUNDLE_PATH` (or place it at `backend/artifacts/ingredient_classifier/tfidf_lr_ovr_bundle.joblib`).
2. **Option B – Build/Provision Hook from Audited Source:**
   - Regenerate deterministically (`random_seed=42`) from your private backup of `backend/data/processed/ml_multilabel_functions.jsonl` via `backend/scripts/train_ingredient_model.py`.
3. **Graceful Degradation:**
   - FastAPI startup logs ML bundle readiness without crashing if `.joblib` is absent, and `GET /api/health` exposes `ml_model.status` (`"ready"` or `"missing"`). Verified CosIng database lookups remain operational even while ML fallback is unprovisioned.
4. **Compute & RAM Requirements:**
   - `rapidocr==3.10.1` bundles `~30.3 MB` of local ONNX models (`PP-OCRv6_det_small.onnx`, `PP-OCRv6_rec_small.onnx`, `ch_ppocr_mobile_v2.0_cls_mobile.onnx`) alongside `onnxruntime`, `opencv-python-headless`, and `scikit-learn`.
   - Provision **at least `512 MB`–`1 GB` RAM** on the backend service container (run `uvicorn app.main:app --host 0.0.0.0 --port $PORT`).

---

## 4. Frontend Static Hosting & SPA Routing

All `9` React Router routes (`/`, `/analyzer`, `/recommendations`, `/compare`, `/history`, `/assistant`, `/profile`, `/about`, and `*`) are preserved across deep links and page refreshes:

- **Build Command:** `npm run build` (inside `frontend/`) → outputs static bundle to `frontend/dist/`.
- **Build-Time Env Variable:** Set `VITE_API_URL=https://your-cosmosense-api.example` (no trailing slash) in your frontend host's build environment. Never hardcode production API URLs or secrets in source files.
- **Included SPA Fallback & Security Header Configs:**
  - [frontend/public/_redirects](frontend/public/_redirects) (`/* /index.html 200`, copied automatically to `dist/_redirects` for Netlify / Cloudflare Pages).
  - [frontend/public/_headers](frontend/public/_headers) (`X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`, `Permissions-Policy: camera=(self)` copied to `dist/_headers` for Netlify / Cloudflare Pages).
  - [frontend/vercel.json](frontend/vercel.json) (SPA rewrite rule and static security headers for Vercel).

---

## 5. Secure MongoDB Atlas Network Configuration

1. Keep TLS verification enabled (standard `mongodb+srv://` with `certifi`).
2. Locate your backend hosting provider's **static outbound/egress IP address(es)**.
3. In **MongoDB Atlas → Security → Network Access**, add **only** those static outbound IP addresses (or private VPC peering / PrivateLink if supported).
4. **NEVER** add `0.0.0.0/0` in production as a shortcut.
5. Never place `MONGODB_URL` in source code, `frontend/.env`, build logs, or public error messages.

---

## 6. Licensing & Open Beauty Facts ODbL / DbCL Obligations

1. **Open Beauty Facts (`products` collection — `ODbL v1.0` / `DbCL v1.0`):**
   - Preserve visible Open Beauty Facts attribution (`Product catalog data derived from Open Beauty Facts (https://world.openbeautyfacts.org/), licensed under the Open Database License (ODbL).`) in the UI, API responses, and documentation.
   - **Share-Alike Obligation:** If you publicly redistribute bulk exports or derivative dumps incorporating Open Beauty Facts product records, you must license the adapted database under **ODbL v1.0** and keep attribution intact. Raw and processed product files stay excluded from Git.
2. **CosIng (`2016-02-15` Snapshot) & California CSCP:**
   - Preserve all historical `2016-02-15` Annex disclaimers and California CDPH CSCP disclaimers (*absence from CSCP is not proof of safety*).
