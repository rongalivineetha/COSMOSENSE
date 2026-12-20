# COSMOSENSE – Stage 9.3B Reference: ₹0/month Public Deployment Guide
### (Vercel Hobby Frontend + Oracle Cloud Always Free Backend + MongoDB Atlas Free)

> **Preparation Notice:** These are step-by-step instructions prepared during **Stage 9.3A** for future execution in **Stage 9.3B**. No cloud VM, DNS domain, Atlas rule, or Vercel deployment has been provisioned yet. Every step below stays strictly within **₹0/month** free-tier limits.
>
> **Medical & Dataset Notice:** Keep all CosIng `2016-02-15` snapshot notices, California CSCP disclaimers, uncalibrated ML prediction notices, and Open Beauty Facts (`ODbL v1.0` / `DbCL v1.0`) attribution intact in production.

---

## Architecture Summary (₹0/month)

| Layer | Provider / Tier | Cost | Role |
| :--- | :--- | :---: | :--- |
| **Frontend SPA** | **Vercel Hobby** (personal/academic use only) | ₹0/mo | Builds `frontend/` (`vite build` -> `dist/`), serves all 9 React routes via `vercel.json` |
| **Backend API** | **OCI Always Free** `VM.Standard.A1.Flex` (`aarch64` Ubuntu, Python `3.13`) | ₹0/mo | Runs FastAPI (`--workers 1`), ML bundle (`15.65 MB`), and RapidOCR behind HTTPS proxy |
| **Database** | **MongoDB Atlas M0 Free** (`cosmosense_db`) | ₹0/mo | Stores ingredients, products, skin profiles, and TTL history; `/32` IP allowlist |
| **HTTPS / TLS** | **Caddy** (or Nginx + Certbot) + Let's Encrypt on free DNS (e.g., DuckDNS) | ₹0/mo | Provides `https://` backend API required by HTTPS Vercel frontend |

---

## 1. Oracle Cloud Always Free Account & Eligibility (Future Stage 9.3B)

1. Sign up for an Oracle Cloud Free Tier account (1 account per person).
2. **Card Verification Warning:** OCI requires a valid credit card or international-enabled Visa/Mastercard debit card for identity verification (a temporary refundable hold around `$1`–`$10` may appear). Indian domestic-only RuPay or virtual cards are usually rejected.
3. **Home Region Selection:** Pick `India South (Mumbai)` (`ap-mumbai-1`) or `India West (Hyderabad)` (`ap-hyderabad-1`). Your Home Region cannot be changed later.
4. **No Auto-Upgrade Rule:** OCI gives a 30-day `$300` Free Trial alongside Always Free. **Do not click "Upgrade to Pay As You Go"**. Once the trial ends, Oracle automatically disables any resource exceeding Always Free quotas while keeping Always Free resources active at **₹0/month**.
5. **Stay Strictly Within Always Free Quotas:**
   - **Compute (`VM.Standard.A1.Flex`):** Up to `2` OCPUs and `12 GB` RAM total/month (recommended single VM: **`1 OCPU` + `4 GB` RAM** — keeps peak OCR headroom safe while avoiding `~2%` memory readings under OCI's 7-day idle-reclamation policy).
   - **Storage:** Up to `200 GB` total Boot + Block Volumes (`>= 47 GB` per boot volume; use default `47`–`50 GB`).
   - **Outbound Traffic:** Up to `10 TB/month` free.
   - **Capacity Note:** India regions frequently report *"Out of host capacity"* on `A1.Flex`; retry during off-peak IST hours (late night/early morning) if needed.

---

## 2. Ubuntu ARM64 VM & Reserved Public IPv4 Preparation

In the OCI Console:
1. **Create VCN (if needed):** Networking -> Virtual Cloud Networks -> **Start VCN Wizard -> Create VCN with Internet Connectivity**.
2. **Launch Compute Instance:**
   - Name: `cosmosense-api`
   - Image: **Canonical Ubuntu 24.04 Minimal aarch64** (or Ubuntu 24.04 ARM64)
   - Shape: **`VM.Standard.A1.Flex`**, **`1` OCPU**, **`4 GB` RAM**
   - Boot Volume: Default (~`47 GB`, well under the `200 GB` Always Free limit)
   - SSH Keys: **Generate/Upload your ED25519/RSA `.pub` key** and save the private key locally (`chmod 600` / restricted permissions). Never share private keys.
3. **Convert Public IP to Reserved IPv4 (Free Static `/32` IP):**
   - Go to **Instance Details -> Attached VNICs -> Primary VNIC -> IPv4 Addresses -> Edit**.
   - Change Public IP type from *Ephemeral* to **Reserved Public IP** (keeps `<VM_PUBLIC_IP>` permanent across reboots and maintenance at ₹0/month).
4. **Configure VCN Security List Ingress Rules:**
   - Allow TCP **`22`** (SSH) from **`<YOUR_ADMIN_IP>/32`** ONLY (avoid `0.0.0.0/0` for SSH).
   - Allow TCP **`80`** (HTTP / Let's Encrypt ACME challenge) from `0.0.0.0/0`.
   - Allow TCP **`443`** (HTTPS API) from `0.0.0.0/0`.

---

## 3. Secure SSH Access & Server Firewall

From your Windows PowerShell / terminal:

```powershell
ssh -i "<PATH_TO_OCI_PRIVATE_KEY>" ubuntu@<VM_PUBLIC_IP>
```

Once connected to the Ubuntu VM, update base packages and enable `ufw`:

```bash
sudo apt update && sudo apt upgrade -y
sudo ufw allow OpenSSH
sudo ufw allow 80/tcp
sudo ufw allow 443/tcp
sudo ufw enable
sudo ufw status
```

*(Never disable SSH key authentication or enable root password login.)*

---

## 4. Install Python 3.13 on Ubuntu ARM64

COSMOSENSE's pinned wheels (`onnxruntime==1.32.0`, `scikit-learn==1.9.1`, `numpy==2.5.5`, `scipy==1.18.1`, `pillow==13.0.0`, etc.) are verified for **Python `3.13` on `aarch64`**. Install Python `3.13` from the `deadsnakes` PPA:

```bash
sudo apt install -y software-properties-common git curl
sudo add-apt-repository -y ppa:deadsnakes/ppa
sudo apt update
sudo apt install -y python3.13 python3.13-venv python3.13-dev
python3.13 --version
```

---

## 5. Clone COSMOSENSE & Install Backend Dependencies

```bash
sudo mkdir -p /opt/cosmosense/models
sudo chown -R ubuntu:ubuntu /opt/cosmosense
cd /opt/cosmosense
git clone https://github.com/rongalivineetha/COSMOSENSE.git repo
cd /opt/cosmosense/repo/backend

python3.13 -m venv venv
source venv/bin/activate
pip install --upgrade pip
pip install --no-cache-dir -r requirements.txt
pip check
```

All dependencies in `backend/requirements.txt` resolve via prebuilt `cp313`/`abi3`/`none-any` `manylinux_*_aarch64` wheels on ARM64 without C++ compilation.

---

## 6. Transfer ML Model Artifact via SCP & Verify SHA-256

The trained ML bundle (`tfidf_lr_ovr_bundle.joblib`, `16,411,511` bytes) is intentionally excluded from GitHub. Transfer it privately from your Windows workstation to the OCI VM:

**Run from local Windows PowerShell (in the project folder):**
```powershell
scp -i "<PATH_TO_OCI_PRIVATE_KEY>" `
  backend\artifacts\ingredient_classifier\tfidf_lr_ovr_bundle.joblib `
  ubuntu@<VM_PUBLIC_IP>:/opt/cosmosense/models/tfidf_lr_ovr_bundle.joblib
```

**Verify exact size and SHA-256 checksum on the OCI VM:**
```bash
chmod 640 /opt/cosmosense/models/tfidf_lr_ovr_bundle.joblib
ls -lh /opt/cosmosense/models/tfidf_lr_ovr_bundle.joblib
sha256sum /opt/cosmosense/models/tfidf_lr_ovr_bundle.joblib
```

Expected verified checksum:
- **Bytes:** `16411511`
- **SHA-256:** `164d8f34276fc1af988cad650ea306a839323970c8fc3b9a2ae0f91fd1df0666`

Do not use the model if the SHA-256 hash does not match.

---

## 7. Allowlist the VM `/32` IP in MongoDB Atlas

1. Log in to **MongoDB Atlas -> Security -> Network Access -> Add IP Address**.
2. Enter **`<VM_PUBLIC_IP>/32`** (comment: `OCI Always Free Backend`).
3. **NEVER add `0.0.0.0/0`** and **never disable TLS verification**. Keep `mongodb+srv://` intact so PyMongo uses `TLSv1.3`.

---

## 8. Configure Server-Side `backend/.env`

Create `/opt/cosmosense/repo/backend/.env` strictly on the VM (`chmod 600`; never commit):

```bash
cat <<'EOF' > /opt/cosmosense/repo/backend/.env
ENVIRONMENT=production
MONGODB_URL=<PASTE_REAL_MONGODB_ATLAS_SRV_URI_WITH_TLS>
MONGODB_DB_NAME=cosmosense_db

# Replace with your exact deployed Vercel HTTPS origin (no trailing slash, no wildcard *)
ALLOWED_ORIGINS=https://<YOUR_VERCEL_APP>.vercel.app

# Keep false until Step 11 confirms your live reverse-proxy X-Forwarded-For chain!
TRUST_PROXY_HEADERS=false
TRUSTED_PROXY_HOPS=1

# Provisioned ML artifact outside Git
MODEL_BUNDLE_PATH=/opt/cosmosense/models/tfidf_lr_ovr_bundle.joblib

RATE_LIMIT_ENABLED=true
RATE_LIMIT_WINDOW_SECONDS=60
RATE_LIMIT_OCR_PER_MINUTE=15
RATE_LIMIT_ANALYZE_PER_MINUTE=30
RATE_LIMIT_RECOMMEND_PER_MINUTE=30
RATE_LIMIT_ASSISTANT_PER_MINUTE=30
RATE_LIMIT_PROFILE_CREATE_PER_MINUTE=20
EOF
chmod 600 /opt/cosmosense/repo/backend/.env
```

> **Security Note:** `ENVIRONMENT=production` automatically refuses to boot if `MONGODB_URL` is empty, `ALLOWED_ORIGINS` contains `*`, or any web origin uses `http://` / `localhost`.

---

## 9. Configure Single-Worker FastAPI `systemd` Service

Create `/etc/systemd/system/cosmosense-api.service`:

```ini
[Unit]
Description=COSMOSENSE FastAPI Backend
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=ubuntu
Group=ubuntu
WorkingDirectory=/opt/cosmosense/repo/backend
EnvironmentFile=/opt/cosmosense/repo/backend/.env
ExecStart=/opt/cosmosense/repo/backend/venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000 --workers 1
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
```

> **Why `--workers 1` is mandatory:**
> 1. `SlidingWindowRateLimiter` stores per-IP sliding buckets in process memory — multiple workers would split rate limits across processes.
> 2. FastAPI + TF-IDF bundle + RapidOCR + dense image buffers reach **`~366 MB`–`~700 MB` peak RSS**; keeping `--workers 1` prevents duplicated ML/ONNX memory.

Enable and start the service:

```bash
sudo systemctl daemon-reload
sudo systemctl enable cosmosense-api
sudo systemctl start cosmosense-api
sudo systemctl status cosmosense-api --no-pager
```

Confirm local health before configuring HTTPS:
```bash
curl -s http://127.0.0.1:8000/api/health
```

---

## 10. Free Domain & Automatic HTTPS (Caddy + Let's Encrypt)

Because Vercel serves the React UI over `https://`, browsers block `http://` API calls as Mixed Content. Configure a free subdomain + Caddy reverse proxy on port `443`:

1. Create a free subdomain (for example `<YOUR_SUBDOMAIN>.duckdns.org`) pointing its `A` record to `<VM_PUBLIC_IP>`.
2. Install Caddy on Ubuntu ARM64:
   ```bash
   sudo apt install -y debian-keyring debian-archive-keyring apt-transport-https curl
   curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/gpg.key' | sudo gpg --dearmor -o /usr/share/keyrings/caddy-stable-archive-keyring.gpg
   curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/debian.deb.txt' | sudo tee /etc/apt/sources.list.d/caddy-stable.list
   sudo apt update && sudo apt install -y caddy
   ```
3. Configure `/etc/caddy/Caddyfile`:
   ```caddyfile
   <YOUR_BACKEND_DOMAIN> {
       request_body {
           max_size 6MB
       }
       reverse_proxy 127.0.0.1:8000
   }
   ```
4. Reload Caddy (`sudo systemctl reload caddy`). Caddy automatically obtains and renews a free **Let's Encrypt TLS certificate** on port `443` and appends the visitor's real IP as a single trusted proxy hop (`1` hop) in `X-Forwarded-For`.

*(Alternative: Nginx + `certbot --nginx` with `proxy_pass http://127.0.0.1:8000`, `client_max_body_size 6M`, and `proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;`.)*

---

## 11. Enable `TRUST_PROXY_HEADERS` Only After Verifying Proxy Chain

By default, `TRUST_PROXY_HEADERS=false` so clients cannot spoof `X-Forwarded-For`. After Caddy/Nginx HTTPS is active in front of Uvicorn (`127.0.0.1:8000`):

1. Confirm traffic reaches Uvicorn only via localhost (`127.0.0.1:8000`) through Caddy/Nginx (port `8000` is NOT exposed in OCI Security List or `ufw`).
2. Confirm only **1** trusted reverse proxy (Caddy or Nginx on the VM) sits between visitors and Uvicorn (`TRUSTED_PROXY_HOPS=1`). *(If you ever add Cloudflare proxy orange-cloud in front of Caddy/Nginx, count both hops and set `TRUSTED_PROXY_HOPS=2`.)*
3. Update `/opt/cosmosense/repo/backend/.env`:
   ```env
   TRUST_PROXY_HEADERS=true
   TRUSTED_PROXY_HOPS=1
   ```
4. Restart FastAPI (`sudo systemctl restart cosmosense-api`). Rate limiting now resolves `parts[-TRUSTED_PROXY_HOPS]` safely from right to left and ignores spoofed leftmost `X-Forwarded-For` entries.

---

## 12. Deploy Vercel Hobby Frontend & Production CORS

1. In Vercel -> **Add New Project -> Import `rongalivineetha/COSMOSENSE`**:
   - **Framework Preset:** `Vite`
   - **Root Directory:** `frontend`
   - **Build Command:** `npm run build`
   - **Output Directory:** `dist`
   - **Environment Variable:** `VITE_API_URL` = `https://<YOUR_BACKEND_DOMAIN>` (no trailing slash)
2. Deploy and copy your live URL (`https://<YOUR_VERCEL_APP>.vercel.app`).
3. Ensure `ALLOWED_ORIGINS` in `/opt/cosmosense/repo/backend/.env` matches that exact `https://<YOUR_VERCEL_APP>.vercel.app` origin (comma-separate if adding a custom domain), then restart:
   ```bash
   sudo systemctl restart cosmosense-api
   ```

---

## 13. Post-Deploy Health Verification & Troubleshooting

**Verify HTTPS Health Check:**
```bash
curl -i https://<YOUR_BACKEND_DOMAIN>/api/health
```
Expected `HTTP/2 200` JSON with `"database": {"status": "connected", "database": "cosmosense_db"}` and `"ml_model": {"status": "ready"}` (and no secrets or file paths exposed).

**Safe Service Management & Updates:**
```bash
# View recent FastAPI logs
sudo journalctl -u cosmosense-api -n 100 --no-pager

# Pull future verified main commits without touching .env or /opt/cosmosense/models/
cd /opt/cosmosense/repo
git pull origin main
/opt/cosmosense/repo/backend/venv/bin/pip install -r /opt/cosmosense/repo/backend/requirements.txt
sudo systemctl restart cosmosense-api
```

**Common Troubleshooting:**
- **OCI *"Out of host capacity"* during `A1.Flex` creation:** Retry during off-peak IST hours (late night / early morning) in your home region (`ap-mumbai-1` / `ap-hyderabad-1`). If persistent and you use `VM.Standard.E2.1.Micro` (`1 GB` RAM), create a `2 GB` Linux swapfile (`/swapfile`) to cushion OCR memory spikes.
- **Database `"status": "error"` in `/api/health`:** Confirm `<VM_PUBLIC_IP>/32` is Active in MongoDB Atlas Network Access and `MONGODB_URL` in `.env` uses quotes if special characters exist, without committing `.env`.
- **CORS blocked in browser:** Verify `ALLOWED_ORIGINS` matches the browser's exact origin (scheme + domain, no trailing `/`) and `VITE_API_URL` matches `https://<YOUR_BACKEND_DOMAIN>` (trigger a Vercel **Redeploy** whenever `VITE_API_URL` changes).
