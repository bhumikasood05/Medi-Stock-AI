<div align="center">

<img src="docs/cover.png" width="100%" alt="MediStock AI — Predictive Supply-Chain Intelligence"/>

<br/>

<p>
  <a href="https://github.com/bhumikasood05/Medi-Stock-AI/actions/workflows/ci.yml"><img src="https://github.com/bhumikasood05/Medi-Stock-AI/actions/workflows/ci.yml/badge.svg" alt="CI Status"/></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-1E293B?style=flat-square" alt="MIT License"/></a>
  <img src="https://img.shields.io/badge/Data-Simulated_Only-0F172A?style=flat-square&color=2DD4BF" alt="Simulated Data"/>
</p>

</div>

# MediStock AI

**Predictive Supply-Chain Intelligence for Last-Mile Healthcare**

> **Simulated Data & Non-Clinical Safety Disclaimer**
> All facilities, suppliers, medicines, inventory batches, consumption logs, cost estimates, and ML/AI outputs in **MediStock AI** are **100% simulated** (`is_simulated = true`) for hackathon demonstration. No real hospital or patient data is used, ML forecasts are **not clinically validated**, and the system is a **decision-support tool only**—it does not diagnose patients, prescribe medicines, or automatically execute transfers or procurement orders.

---

## 1. Overview & Problem Statement

Rural clinics and primary health centers (PHCs) in last-mile healthcare networks frequently experience simultaneous supply failures:
- **Preventable Stockouts:** Essential medicines (antibiotics, ORS, antimalarials, insulin, maternal care ampoules) run out before delayed replenishments arrive.
- **Unmonitored Expiry Wastage:** Excess stock held at district hubs expires unused while nearby clinics face shortages.
- **Cold-Chain & Lead-Time Blind Spots:** Manual spreadsheets fail to track batch-level expiry dates (FEFO), cold-chain storage constraints, or supplier lead-time buffers.

**MediStock AI** addresses this by unifying PostgreSQL inventory tracking, Scikit-learn demand forecasting, rule-based FEFO expiry monitoring, constraint-aware redistribution and procurement planning, and a grounded AI Decision Copilot into one modular web application.

---

## 2. Challenge Alignment: Last-Mile Healthcare Crisis

Built for the **PromptWars Hackathon** challenge *"The Last-Mile Healthcare Crisis: Preventing Essential Medicine Stockouts Before They Happen"*, MediStock AI helps supply-chain administrators:
1. **Anticipate shortages early** using leak-free time-series ML forecasting and explainable stock-runway alerts.
2. **Prevent medicine wastage** through deterministic First-Expired, First-Out (FEFO) expiry tracking and projected waste valuation.
3. **Balance stock across facilities** via cold-chain-safe, shelf-life-aware redistribution recommendations.
4. **Plan timely replenishment** using lead-time and safety-stock procurement math that avoids duplicate ordering.
5. **Explain risks transparently** through a read-only, grounded AI Decision Copilot backed by live system APIs.

---

## 3. Implemented Features (Stage 1 – Stage 5 Phase 1)

| Stage | Module | Capabilities Implemented |
| :--- | :--- | :--- |
| **Stage 1** | **Foundation & Schema** | FastAPI app with OpenAPI docs, CORS, centralized error handling, PostgreSQL SQLAlchemy 2.0 ORM (`facilities`, `suppliers`, `medicines`, `inventory_batches`, `consumption_logs`, `action_logs`), `/api/v1/health`, `/api/v1/system/metadata`, and React + Vite shell. |
| **Stage 2** | **Simulated Dataset & Core CRUD** | Idempotent seeder (`scripts/seed_db.py`) generating 3 suppliers, 7 facilities (1 District Hospital, 3 PHCs, 3 Rural Clinics), 10 essential medicines, 45 batches, and 5,490 daily consumption logs (90 days). Paginated, validated CRUD endpoints for facilities, suppliers, medicines, batches, and consumption logs, plus the **Simulated Data** explorer UI. |
| **Stage 3** | **Stockout ML & Expiry Intelligence** | Chronologically evaluated Scikit-learn demand forecaster predicting daily usage, days remaining, stockout dates, risk tiers (`Critical <=5d`, `High >5–12d`, `Medium >12–25d`, `Low >25d` or `0` demand), and factor explanations. Separate deterministic FEFO expiry engine identifying expired/critical/near-expiry batches, USD stock value at risk, and projected wastage. Interactive Recharts dashboards (`/stockout`, `/expiry`). |
| **Stage 4** | **Redistribution & Procurement Decision Center** | FEFO-aware transfer recommender enforcing donor 14-day safety stock, cold-chain compatibility, `>=14d` post-transit shelf life, and recipient absorption caps. Lead-time & safety-stock (`Z=1.65`) procurement planner deducting usable stock and approved pipeline. Non-mutating human **Approve / Reject** audit workflow persisted to `action_logs` (`/decisions`, `/redistribution`, `/procurement`). |
| **Stage 5 (Phase 1)** | **Grounded AI Decision Copilot** | Read-only chat assistant (`/decision-ai`) answering supply-chain questions from live Stage 1–4 APIs with structured evidence cards, supporting API citations, clinical/auto-mutation safety guardrails, anti-fabrication checks, and **Google Gemini REST (via `httpx`) + deterministic local synthesis fallback**. |

*(Note: Stage 5 Phase 2 What-if Simulator is not part of this submission.)*

---

## 4. System Architecture & Technology Stack

```text
+-------------------------------------------------------------------+
|  Frontend (React 18 + Vite + Recharts + Modular CSS)              |
|  Overview | Stockout ML | Expiry Risk | Decision Center | Copilot |
+---------------------------------+---------------------------------+
                                  | REST JSON (/api/v1)
+---------------------------------v---------------------------------+
|  Backend (Python 3.11 + FastAPI + Pydantic v2 + OpenAPI)          |
|  - Core CRUD & Seed Services                                      |
|  - ML Demand Forecasting (Pandas, NumPy, Scikit-learn, Joblib)    |
|  - FEFO Expiry, Redistribution & Procurement Engines              |
|  - Grounded Copilot Service (Gemini REST via httpx + Local Engine)|
+---------------------------------+---------------------------------+
                                  | SQLAlchemy 2.0 + psycopg
+---------------------------------v---------------------------------+
|  Database (PostgreSQL 17 — medistock_ai)                          |
|  facilities | suppliers | medicines | inventory_batches |         |
|  consumption_logs | action_logs                                   |
+-------------------------------------------------------------------+
```

- **Frontend:** React 18, Vite 6, React Router, Recharts, Lucide React, Modular CSS (`tokens.css`, `global.css`)
- **Backend:** Python 3.11, FastAPI, Uvicorn, Pydantic v2, SQLAlchemy 2.0, `psycopg[binary]`
- **Database:** PostgreSQL 17
- **ML & Analytics:** Pandas, NumPy, Scikit-learn, Joblib
- **AI Copilot:** Google Gemini REST API (`gemini-2.5-flash` via `httpx`, server-side `GEMINI_API_KEY` only) with built-in deterministic local synthesis fallback
- **Testing:** `pytest` (backend), Node built-in `node --test` (frontend)

---

## 5. ML Model Training & Evaluation Metrics

Consumption forecasting models are trained on **simulated** 90-day daily dispensing history (`consumption_logs`) using strictly causal lag/rolling features (`.shift(1)`) and a **chronological Train / Validation / Test split** (`3,538` train / `732` validation / `793` test supervised rows):

| Model | Validation MAE | Validation RMSE | Test MAE | Test RMSE | Test R² |
| :--- | :---: | :---: | :---: | :---: | :---: |
| `Baseline_7DayMovingAvg` | 3.809 | 6.662 | 3.822 | 6.827 | 0.9308 |
| `RidgeRegression` | 3.291 | 5.511 | 3.204 | 5.292 | 0.9584 |
| **`RandomForestRegressor` (Selected)** | **2.813** | **5.054** | **2.931** | **5.569** | **0.9539** |
| `GradientBoostingRegressor` | 2.856 | 5.153 | 2.797 | 4.823 | 0.9655 |

`RandomForestRegressor` was selected by lowest Validation MAE (`2.813` vs. `3.809` baseline). These metrics reflect simulated time-series data only and do not represent real-world clinical accuracy.

---

## 6. Setup Instructions (Fresh Clone on Windows)

### Prerequisites
- **Python 3.11+**
- **Node.js 20+** (with `npm.cmd` on Windows PowerShell)
- **PostgreSQL 17** running locally on port `5432`
- **Git**

### Step 1: Clone the Repository
```powershell
git clone https://github.com/bhumikasood05/Medi-Stock-AI.git
cd Medi-Stock-AI
```

---

## 7. PostgreSQL Database Setup & Simulated Data Seeding

### Step 2: Create the Database (`medistock_ai`)
If `psql` is on your `PATH`, run `psql`; otherwise use the full PostgreSQL 17 path on Windows:
```powershell
& "C:\Program Files\PostgreSQL\17\bin\psql.exe" -h localhost -p 5432 -U postgres -c "CREATE DATABASE medistock_ai;"
```

### Step 3: Set Up Backend Virtual Environment & Environment Variables
```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
```
Edit `backend\.env` and configure:
- `DATABASE_URL` with your PostgreSQL credentials, e.g.:
  `DATABASE_URL="postgresql+psycopg://postgres:YOUR_PASSWORD@localhost:5432/medistock_ai"`
- *(Optional)* `GEMINI_API_KEY` (kept backend-only; if left blank, the AI Copilot automatically runs using the grounded local synthesis engine).

### Step 4: Initialize Tables & Seed Simulated Data (Idempotent)
Run from inside `backend\`:
```powershell
.\.venv\Scripts\python.exe -m scripts.seed_db
```
This creates all 6 PostgreSQL tables if missing and safely inserts the simulated dataset (`is_simulated=true`) without duplicating existing records.

---

## 8. Model Training Instructions

Pre-trained artifacts are included under `backend/app/ml/artifacts/`, and you can reproducibly retrain and re-evaluate from PostgreSQL at any time (from `backend\`):
```powershell
.\.venv\Scripts\python.exe -m scripts.train_stockout_model
```
This outputs updated `stockout_model.joblib` and `evaluation_metrics.json` artifacts.

---

## 9. Running Backend & Frontend

### Start Backend (Terminal 1, from repo root)
```powershell
cd backend
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000
```
- Backend API root: `http://localhost:8000`
- Health check: `http://localhost:8000/api/v1/health`

### Start Frontend (Terminal 2, from repo root)
```powershell
cd frontend
npm.cmd install
Copy-Item .env.example .env
npm.cmd run dev
```
- Open the application at **`http://localhost:5173`**
- Available pages:
  - `/` — System Overview
  - `/stockout` — Predictive Stockout Intelligence
  - `/expiry` — FEFO Expiry Intelligence
  - `/decisions` (`/redistribution`, `/procurement`) — Decision Center & Audit Log
  - `/decision-ai` — Grounded AI Decision Copilot
  - `/inventory` — Simulated Dataset & Batch Explorer

---

## 10. Testing & Build Commands

### Backend Test Suite (`backend/tests/`, 35 tests across Stages 1–5 & Data-Integrity Audit)
```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest -v
```
*(Using `python.exe -m pytest` avoids Windows Application Control blocks on `Scripts\pytest.exe`.)*

### Frontend Unit Tests & Production Build
```powershell
cd frontend
npm.cmd test
npm.cmd run build
```

---

## 11. API Documentation

When the FastAPI server is running, interactive documentation is available at:
- **Swagger UI:** `http://localhost:8000/docs`
- **ReDoc:** `http://localhost:8000/redoc`
- **OpenAPI JSON:** `http://localhost:8000/openapi.json`

Key endpoint groups under `/api/v1`:
- `GET /health`, `GET /system/metadata`
- `GET/POST/PATCH/DELETE /facilities`, `/suppliers`, `/medicines`, `/inventory/batches`
- `GET/POST /inventory/consumption`, `POST /inventory/seed`
- `GET /predictions/stockout`, `/predictions/facilities/{id}`, `/predictions/medicines/{id}`, `/predictions/model-evaluation`
- `GET /expiry/summary`, `/expiry/batches`
- `GET /decisions/redistribution`, `/decisions/procurement`, `GET/POST /decisions/actions`
- `GET /copilot/status`, `POST /copilot/ask`

---

## 12. Google Cloud Run Deployment Guide

*(Container definitions are prepared in `backend/Dockerfile` and `frontend/Dockerfile`; nothing is deployed automatically.)*

1. **Managed PostgreSQL Database:**
   - Provision a PostgreSQL instance (e.g., Cloud SQL for PostgreSQL or Neon/Supabase).
   - Store the connection string in Google Secret Manager as `DATABASE_URL`. Both `postgres://` and `postgresql://` URLs are automatically normalized to `postgresql+psycopg://` in `app/core/config.py`.
2. **Deploy Backend Service (`medistock-api`):**
   - `backend/Dockerfile` runs as non-root `appuser` and binds `0.0.0.0:${PORT:-8080}`.
   - Configure runtime secrets/env vars on Cloud Run: `DATABASE_URL` (via Secret Manager), optional `GEMINI_API_KEY` (via Secret Manager), `APP_ENV=production`, and `CORS_ORIGINS=https://<your-frontend-cloud-run-url>`.
   - Seed tables once via a one-off job or secure `POST /api/v1/inventory/seed` / `python -m scripts.seed_db`.
3. **Deploy Frontend Service (`medistock-web`):**
   - Build `frontend/Dockerfile` passing `--build-arg VITE_API_BASE_URL=https://<your-backend-cloud-run-url>/api/v1` (do **not** use `localhost` or pass `GEMINI_API_KEY` to the frontend).
   - `frontend/nginx.conf` listens on `${PORT}` and routes all nested SPA paths (`/stockout`, `/expiry`, `/decisions`, `/decision-ai`) to `/index.html`.
4. **Cost & Security Notes:**
   - Use Cloud Run min-instances `0` for scale-to-zero hackathon cost control, keep `GEMINI_API_KEY` and `DATABASE_URL` strictly in Secret Manager, and restrict `CORS_ORIGINS` to your deployed frontend domain.

---

## 13. Assumptions, Limitations & Safety Disclaimers

- **Simulated Dataset Only:** All facilities, geo-coordinates, unit costs, supplier lead times, stock batches, and 90-day consumption histories are synthetic (`is_simulated=true`). Nothing represents real hospital or patient records.
- **Non-Clinical Decision Support:** MediStock AI does not diagnose medical conditions, recommend patient treatments or dosages, and has not undergone clinical validation.
- **Transport & Routing Approximation:** Redistribution distances use straight-line Haversine distance (`geo.py`) and heuristic road transit days rather than live traffic or road-network routing.
- **Non-Mutating Approvals & Read-Only Copilot:** Approving or rejecting a recommendation in the Decision Center records an audit entry in `action_logs` without altering `inventory_batches` or executing external transfers/orders. The AI Decision Copilot is strictly read-only and blocks clinical or automated mutation requests.
- **Sequential Multi-Batch Expiry Caveat:** Expiry wastage compares each batch's quantity against trailing 30-day consumption over its remaining days independently; if a facility holds multiple near-expiry batches of the same medicine in the same short window, cumulative cross-batch depletion is not sequentially subtracted.

---

## 14. License

MIT License — see [LICENSE](LICENSE).
