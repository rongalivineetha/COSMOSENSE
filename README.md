# COSMOSENSE – Explainable AI-Based Personalized Cosmetic Compatibility and Risk Assessment System

> **Responsible-Use Disclaimer:** COSMOSENSE is an informational research prototype, not a medical diagnostic system or proof that a cosmetic product is safe. It does not replace clinical evaluation or advice from a qualified dermatologist or healthcare professional.

---

## 1. Project Overview & Problem Statement

Consumers reading cosmetic packaging frequently encounter dense INCI (International Nomenclature of Cosmetic Ingredients) lists containing dozens of chemical, botanical, and polymeric names without knowing each ingredient's role, historical regulatory flags, or potential conflict with personal sensitivities. Conversely, opaque "compatibility scores" in consumer apps rarely explain *why* an ingredient matches or conflicts with a user's profile or whether information comes from curated databases versus machine-learning estimates.

**COSMOSENSE** addresses this gap by combining curated cosmetic ingredient registries, explainable multi-label machine learning, offline optical character recognition (OCR), deterministic catalog scoring, and rule-based Skin Profile matching inside a transparent full-stack web platform.

---

## 2. Project Objectives

1. Parse and normalize cosmetic INCI ingredient lists from manual entry, product datasets, or photographed packaging labels.
2. Distinguish **verified database records** (CosIng inventory & regulatory Annexes, California Safe Cosmetics Program filings) from **unverified ML estimates** and **unknown ingredients**.
3. Provide transparent, rule-based Skin Profile matching (allergies, fragrance-free and alcohol-free preferences, simple drying vs. fatty alcohol distinction, and skin concerns) secured by cryptographic ownership tokens.
4. Rank Open Beauty Facts skincare products using explainable compatibility rules with explicit data-quality gates (never issuing confident recommendations for incomplete labels).
5. Support side-by-side product ingredient comparisons, bounded profile-isolated history snapshots, and a deterministic, evidence-grounded skincare Q&A assistant.

---

## 3. Technology Stack

| Layer | Technologies |
| :--- | :--- |
| **Frontend** | React (`^19.3.1`), React Router DOM (`^7.18.7`), Vite (`^8.4.0`), Vanilla CSS (custom design tokens), ESLint (`^10.15.0`), Vitest (`^5.1.2`) |
| **Backend API** | Python (`3.13.1`), FastAPI (`0.165.0`), Uvicorn (`0.55.0`), Pydantic Settings (`2.16.3`), Python-Multipart (`0.0.37`) |
| **Database** | MongoDB Atlas (`cosmosense_db`), PyMongo AsyncMongoClient (`4.20.2`), `dnspython` (`2.9.2`) |
| **Machine Learning** | Scikit-learn (`1.9.1`), Word + Character-wb TF-IDF + One-vs-Rest Logistic Regression, Joblib (`1.6.0`), NumPy (`2.5.5`), SciPy (`1.18.1`) |
| **Offline Label OCR** | RapidOCR (`3.10.1`), ONNX Runtime (`1.32.0`), Pillow (`13.0.0`), OpenCV Headless (`5.1.0.95`) |

---

## 4. System Architecture & Module Descriptions

```text
React 19 + Vite SPA (frontend/)
  ├── Pages: Home, Analyzer (+ OCR Scanner), Recommendations, Compare, History, Assistant, Profile, About
  └── Shared Helpers: api.js, profileSession.js (sessionStorage), compareSelection.js, historySnapshots.js, parseListInput.js
          │
          │ HTTPS / REST JSON & Multipart Upload (CORS allowlist + X-Profile-Token)
          ▼
FastAPI Backend (backend/app/)
  ├── routes/       -> HTTP route validation & response contracts (8 routers, 14 paths)
  ├── services/     -> Business logic, rule-based compatibility, ML inference, RapidOCR & cleaner
  ├── schemas/      -> Strict Pydantic v2 request/response models (extra='forbid')
  └── database.py   -> AsyncMongoClient lifecycle, index creation, sanitized health checks
          │
          ▼
MongoDB Atlas (cosmosense_db)
  ├── ingredients       (25,379 records, 6 indexes)
  ├── products          (2,367 records, 5 indexes)
  ├── dataset_metadata  (3 provenance documents, 2 indexes)
  ├── skin_profiles     (HMAC-SHA256 hashed owner tokens, 3 indexes)
  └── profile_history   (50-record per-profile cap, 90-day TTL index, 4 indexes)
```

---

## 5. Implemented Features

1. **Skin Profile Management (`/profile`):** Create, inspect, update, and delete personal skin profiles (`skin_type`, `skin_concerns`, `allergies`, `preferred_products`, fragrance-free/alcohol-free preferences). Ownership tokens are generated once, stored as SHA-256 hashes in MongoDB (`owner_token_hash`), and kept strictly in browser `sessionStorage`. Deleting a profile cascades to its saved `profile_history`.
2. **Ingredient Intelligence & Analysis (`/analyzer`):** Supports comma-, semicolon-, newline-, and bullet-delimited INCI lists (preserving commas inside names such as `1,2-Hexanediol`). Returns verified CosIng functions, CAS numbers, historical Annex notices (`2016-02-15`), CSCP notices, rule-based profile alerts, duplicate occurrence positions, and ML fallback predictions clearly labeled as estimates.
3. **ML Ingredient Classification (`backend/app/services/ingredient_classifier_service.py`):** Predicts likely cosmetic functions from INCI nomenclature patterns only when database functions are unavailable, surfacing decision scores vs. per-label cutoffs and contributing TF-IDF n-grams.
4. **Product Catalog & Detail Analysis (`/recommendations`):** Publicly searchable Open Beauty Facts skincare catalog (`2,367` products) with ingredient-level modal breakdown and optional authenticated compatibility assessment.
5. **Personalized Recommendations (`/recommendations`):** Transparent rule-based ranking (`aligned_with_profile`, `use_with_caution`, `not_recommended`, `insufficient_data`). Enforces declared allergy overrides, fragrance-free/alcohol-free checks (distinguishing simple drying alcohols from fatty alcohols), and unknown-ingredient caps (`> 40%` unknown capped at `use_with_caution`).
6. **Product Comparison (`/compare`):** Side-by-side matrix for `2`–`4` selected catalog products showing shared/unique ingredients, formulation positions, verified vs. ML-estimated role coverage, fragrance/alcohol markers, historical/CSCP caveats, and optional personalized compatibility.
7. **Analysis & Recommendation History (`/history`):** Authenticated per-profile history (`ingredient_analysis`, `recommendation`, `product_comparison`) capped at `50` records per profile with `90`-day MongoDB TTL expiration. Public searches/comparisons never create history.
8. **Grounded AI Skincare Assistant (`/assistant`):** Deterministic retrieval-grounded assistant backed exclusively by MongoDB CosIng/Open Beauty Facts records, trained ML fallback (explicitly labeled), and authenticated profile context—with medical diagnosis refusals and prompt-injection guardrails. No external LLM APIs are used.
9. **Offline OCR Ingredient Label Scanner (`/analyzer`):** In-memory JPEG/PNG/WEBP upload and mobile camera capture (`<= 5 MB`, magic-byte verification, `25 MP` pixel cap) processed locally via RapidOCR. Preserves verbatim `raw_ocr_text`, flags low-confidence or noisy lines, and requires explicit user confirmation before loading text into the analyzer. Uploaded images are never stored on disk or in MongoDB.

---

## 6. Dataset Information & Attribution

All active datasets and provenance records are documented in [backend/data/manifest.json](backend/data/manifest.json) and excluded from Git (`backend/data/raw/`, `backend/data/processed/`):

| Dataset | Authority / Mirror | Snapshot / Rows | License & Obligations | Key Limitations |
| :--- | :--- | :--- | :--- | :--- |
| **CosIng v2 Inventory & Annexes (II–VI)** | European Commission (DG GROW), mirrored via Open Beauty Facts (`COSING_Ingredients-Fragrance.Inventory_v2.csv`, Annexes II–VI) | `2016-02-15` snapshot (`24,124` inventory rows + Annexes II–VI; `25,379` seeded `ingredients` records) | EU Decision 2011/833/EU (CC BY 4.0 excluding third-party PCPC/INCI IP); ODbL/DbCL for OBF packaging | **Historical `2016-02-15` snapshot only** — does not reflect post-2016 EU Cosmetics Regulation amendments or current legal status. |
| **Chemicals in Cosmetics (CSCP)** | California Department of Public Health (CDPH) | `114,635` product filings covering `123` unique reported chemicals (`109` active) | CHHS Open Data Portal Terms of Use; cite CDPH CSCP | **Absence from CSCP is NOT proof of safety.** Covers specific hazard lists (Prop 65 / IARC / NTP / EPA) reported by manufacturers meeting California thresholds, not general skin irritants or allergens. |
| **Open Beauty Facts Bulk Product Dump** | Open Beauty Facts / Open Food Facts Contributors | `2026-12-07` dump (`82,081` raw rows; `2,367` filtered skincare `products` records) | **ODbL v1.0** / **DbCL v1.0** (`CC BY-SA 3.0` for images). Derived product database redistribution requires ODbL attribution and Share-Alike compliance. | Crowdsourced catalog; may include OCR noise, localized names, or incomplete INCI lists (products with incomplete data are flagged and prevented from positive recommendations). |

*Excluded sources documented in manifest:* AGPL-3.0 taxonomies (`openfoodfacts-server`) and unverified/unlicensed third-party scrapes (e.g., unlicensed Kaggle/Hugging Face mirrors) were intentionally excluded.

---

## 7. AI Model Methodology & Actual Evaluation Metrics

Trained artifact metadata and evaluation results live in [backend/artifacts/ingredient_classifier/model_metadata.json](backend/artifacts/ingredient_classifier/model_metadata.json) and [backend/artifacts/ingredient_classifier/evaluation_report.json](backend/artifacts/ingredient_classifier/evaluation_report.json):

- **Model:** `COSMOSENSE-INCI-MultiLabel-Function-Classifier` (`v1.0.0`)
- **Architecture:** `FeatureUnion` (`40,748` total features: Word TF-IDF `(1, 2)` + Character-wb TF-IDF `(3, 5)`) + `OneVsRestClassifier(LogisticRegression(C=4.0, class_weight='balanced', solver='liblinear'))` with validation-tuned per-label decision thresholds.
- **Training Scope & Leak-Free Splits:** `23,725` trainable CosIng rows across **`62` target cosmetic function classes** (support >= 20; 3 ultra-rare classes with <= 6 examples were excluded and documented). Group-aware splitting on normalized chemical descriptions/CAS prevented leakage: `16,532` train / `3,588` validation / `3,605` held-out test records. CSCP filings were strictly excluded from training.
- **Held-Out Test Performance (Tuned Per-Label Thresholds):**
  - **Micro Precision:** `0.5315`
  - **Micro Recall:** `0.6081`
  - **Micro F1:** `0.5672`
  - **Macro Precision / Recall / F1:** `0.3441` / `0.3995` / `0.3552`
  - **Weighted F1:** `0.5732`
  - **Hamming Loss:** `0.026375`
  - **Subset Accuracy:** `0.2741`
- **Important Interpretation Caveat:** Predictions infer functional patterns strictly from INCI spelling morphology; decision scores are **uncalibrated** model outputs (not percentages of certainty), vary across rare labels, and are strictly separated from verified CosIng facts.

---

## 8. Project Folder Structure

```text
cosmosene/
├── .gitignore
├── README.md
├── backend/
│   ├── .env.example
│   ├── .gitignore
│   ├── requirements.txt
│   ├── app/
│   │   ├── config.py
│   │   ├── database.py
│   │   ├── main.py
│   │   ├── routes/        # assistant, comparison, health, history, ingredients, ocr, profiles, recommendations
│   │   ├── schemas/       # Pydantic v2 models per domain
│   │   └── services/      # Business logic, ML inference, RapidOCR, text cleaner
│   ├── artifacts/ingredient_classifier/
│   ├── data/              # manifest.json (+ gitignored raw/ and processed/)
│   ├── scripts/           # preprocess_datasets.py, seed_ingredients.py, train_ingredient_model.py, preprocess_products.py, seed_products.py
│   └── tests/             # 9 pytest suites (49 tests)
└── frontend/
    ├── .env.example
    ├── .gitignore
    ├── eslint.config.js
    ├── index.html
    ├── package.json
    ├── vite.config.js
    └── src/
        ├── App.css
        ├── App.jsx
        ├── index.css
        ├── components/    # analyzer/, forms/, layout/, recommendations/, ui/
        ├── constants/
        ├── pages/         # AboutPage, AnalyzerPage, AssistantPage, HistoryPage, HomePage, NotFoundPage, ProductComparisonPage, RecommendationsPage, SkinProfilePage
        ├── services/      # api.js
        ├── tests/         # 5 Vitest suites (22 tests)
        └── utils/         # compareSelection.js, historySnapshots.js, parseListInput.js, profileSession.js
```

---

## 9. Local Installation & Setup (Windows)

### Prerequisites
- Python **3.13** (`python --version`)
- Node.js **20+** / npm (`v24.4.1` and `npm 11.4.2` verified)
- A MongoDB Atlas cluster (or local MongoDB instance) with `cosmosense_db` populated

### 1) Configure Environment Variables
Copy the provided example files without committing real secrets:

```powershell
# Backend
Copy-Item backend\.env.example backend\.env

# Frontend
Copy-Item frontend\.env.example frontend\.env
```

Edit `backend/.env` with your local/Atlas values (never commit real connection strings):
```env
MONGODB_URL=<your-mongodb-connection-string>
MONGODB_DB_NAME=cosmosense_db
ALLOWED_ORIGINS=http://localhost:5173,http://localhost:5174,http://localhost,https://localhost,capacitor://localhost
```

Verify `frontend/.env` points to your local FastAPI URL:
```env
VITE_API_URL=http://127.0.0.1:8000
```

### 2) Backend Virtual Environment Setup
```powershell
cd backend
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
cd ..
```

*(Note: Datasets and trained `.joblib` artifacts remain local outside Git. Re-running dataset preprocessing/seeding scripts in `backend/scripts/` is only needed when setting up a fresh empty database.)*

### 3) Frontend Setup
```powershell
cd frontend
npm install
cd ..
```

---

## 10. Running Backend & Frontend Locally

Open two terminals from the project root (`cosmosene`):

**Terminal 1 – FastAPI Backend (`http://127.0.0.1:8000`):**
```powershell
cd backend
.\venv\Scripts\uvicorn.exe app.main:app --host 127.0.0.1 --port 8000
```

**Terminal 2 – React + Vite Frontend (`http://localhost:5173`):**
```powershell
cd frontend
npm run dev
```

Interactive OpenAPI documentation is available locally at `http://127.0.0.1:8000/docs` while FastAPI is running.

---

## 11. API Endpoint Overview (`14` Registered Paths)

| Method(s) | Path | Purpose | Auth Requirement |
| :--- | :--- | :--- | :--- |
| `GET` | `/` | Root service banner | Public |
| `GET` | `/api/health` | API & sanitized MongoDB Atlas ping status | Public |
| `POST` | `/api/profiles` | Create Skin Profile (returns one-time `access_token`) | Public |
| `GET`, `PUT`, `DELETE` | `/api/profiles/{profile_id}` | Read, update, or cascade-delete Skin Profile | `X-Profile-Token` |
| `POST` | `/api/ingredients/analyze` | Analyze INCI list (CosIng + ML + optional profile alerts) | Optional `X-Profile-Token` |
| `POST` | `/api/ingredients/ocr-extract` | In-memory RapidOCR label text extraction (`<= 5 MB`) | Public |
| `GET` | `/api/ingredients/search` | Search public CosIng ingredient fields | Public |
| `GET` | `/api/products/search` | Public catalog search over Open Beauty Facts products | Public |
| `GET` | `/api/products/{product_id}/analysis` | Full ingredient analysis for a catalog product | Optional `X-Profile-Token` |
| `POST` | `/api/recommendations` | Ranked personalized product recommendations | Required `X-Profile-Token` |
| `POST` | `/api/products/compare` | Side-by-side comparison (`2`–`4` products) | Optional `X-Profile-Token` |
| `GET`, `POST`, `DELETE` | `/api/history` | List, save (`50`-record cap, `90`-day TTL), or clear history | Required `X-Profile-Token` |
| `GET`, `DELETE` | `/api/history/{history_id}` | Fetch or delete single owned history entry | Required `X-Profile-Token` |
| `POST` | `/api/assistant/chat` | Evidence-grounded skincare Q&A with safety guardrails | Optional `X-Profile-Token` |

---

## 12. Testing Commands & Latest Verified Results

### Backend Suite (Offline + Live MongoDB Atlas + Offline RapidOCR)
```powershell
cd backend
$env:PYTHONPATH = "."
.\venv\Scripts\pytest.exe -v tests
```
- **Latest Verified Result:** **`49 passed, 0 failed, 0 skipped, 1 warning`** across all 10 test modules (`test_assistant_api.py`, `test_comparison_api.py`, `test_history_api.py`, `test_ingredients_api.py`, `test_ml_pipeline.py`, `test_ocr_api.py`, `test_preprocessing.py`, `test_product_pipeline.py`, `test_profiles.py`, `test_recommendations_api.py`).

### Frontend Tests, Lint & Production Build
```powershell
cd frontend
npm test
npm run lint
npm run build
```
- **Frontend Unit Tests (`npm test`):** **`5` files passed, `22 passed` (`0` failed)** covering `parseListInput`, `compareSelection`, `historySnapshots`, `profileSession`, and `api.js`.
- **ESLint (`npm run lint`):** **PASS (`0` errors)**.
- **Vite Production Build (`npm run build`):** **PASS (`✓ 51 modules transformed`)**.

---

## 13. Known Limitations & Future Improvements

- **Historical CosIng Scope:** Uses the `2016-02-15` CosIng inventory/Annex snapshot; does not reflect newer EU Cosmetics Regulation updates.
- **CSCP Scope:** Absence from California CSCP filings does not indicate clinical safety or absence of skin irritation risk.
- **Deterministic Assistant & Uncalibrated ML Scores:** The assistant retrieves only local database/service evidence (no generative LLM); ML function predictions reflect spelling-pattern logistic outputs rather than clinical probabilities.
- **OCR Label Variability:** Curved packaging, specular glare, or low-resolution photos can cause OCR errors; users must inspect and confirm extracted text before running analysis.
- **Network / DNS64 Note:** On ISP networks that synthesize `64:ff9b::` DNS64/NAT64 IPv6 records alongside IPv4 `A` records, configuring IPv4 DNS (`1.1.1.1` / `1.0.0.1`) ensures PyMongo connects cleanly over IPv4 `TLSv1.3` matching your Atlas Network Access entry.
- **Future Hardening:** Add API request rate limiting (especially around `/api/ingredients/ocr-extract` and `/api/ingredients/analyze`) and container/HTTPS deployment hardening prior to any public hosting.
