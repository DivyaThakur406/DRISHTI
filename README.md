# 🛡️ 🌐 GEOSHIELD – AI-Powered Geospatial Disaster Intelligence Platform
### *"Predict. Protect. Respond."*

[![Python Version](https://img.shields.io/badge/Python-3.10%2B-blue.svg)](https://python.org)
[![Frontend](https://img.shields.io/badge/Frontend-Streamlit-red.svg)](https://streamlit.io)
[![Backend API](https://img.shields.io/badge/Backend-FastAPI-009688.svg)](https://fastapi.tiangolo.com)
[![Database](https://img.shields.io/badge/Database-SQLAlchemy%20%7C%20SQLite%20%7C%20Postgres-blue.svg)](https://sqlite.org)
[![Security](https://img.shields.io/badge/Security-PBKDF2--HMAC--SHA256%20%7C%20Rate--Limited-brightgreen.svg)](https://csrc.nist.gov)
[![Status](https://img.shields.io/badge/EOC%20Readiness-Operational-green.svg)](#)

**GEOSHIELD** (upgraded from DRISHTI 2.0) is an intelligent, predictive, verified, and operational disaster management and geospatial intelligence platform. Engineered to meet international emergency coordination standards, GEOSHIELD aggregates multi-source physical environmental telemetry, machine learning risk forecasting with Explainable AI (XAI), context-aware natural language processing, computer vision ground evidence inspection, topological graph evacuation routing, cascading disaster domino modeling, and automated NDMA-compliant early warnings.

Targeted specifically at high-vulnerability mountainous terrains—including **Northeast India (Sikkim, Arunachal Pradesh, Meghalaya, Assam, Manipur, Mizoram, Nagaland, Tripura)** and **Jammu & Kashmir (NH-44 arterial corridor)**—GEOSHIELD integrates genuine real-world observations from Open-Meteo, USGS, India Meteorological Department (IMD), and Geological Survey of India (GSI) with strict data validation, provenance tracking, and role-based operational command.

---

## 🏛️ System Architecture

GEOSHIELD operates with a **resilient dual-mode architecture**:
1. **Client-Server REST Mode:** Streamlit communicates over HTTP/HTTPS with a high-throughput FastAPI backend and relational database (SQLite/PostgreSQL).
2. **Persistent Standalone Mode:** When deployed in single-node environments (e.g. Streamlit Cloud) where local socket listening is isolated, the unified client (`api_client.py`) transparently manages direct SQLAlchemy ORM operations against the persistent database, guaranteeing **zero broken buttons, zero downtime, and complete audit logging**.

```mermaid
flowchart TD
    subgraph Multi-Source Ingestion Pipeline
        OM[Open-Meteo Live Numerical Weather API]
        USGS[USGS Real-time GeoJSON Earthquake Feed]
        GSI[GSI & NASA Historical Landslide Disasters Catalog]
        IMD[IMD & CWC Critical Basin Hydrological Baselines]
        CIT[Citizen Emergency Ground Reports]
    end

    subgraph Security & Access Layer
        AUTH[PBKDF2-HMAC-SHA256 Auth]
        RATELIM[Brute-Force Rate Limiting Lockout]
        RBAC[Role-Based Access Control: Admin | Responder | Citizen]
        RESET[Signed Cryptographic Password Recovery]
    end

    subgraph GEOSHIELD Presentation Layer
        ST[Streamlit Emergency Operations Center]
        CC[Command Center]
        LRM[Landslide ML & Explainable AI]
        NER[Regional Geospatial Risk Map & Seismic Layer]
        AIA[AI Incident Analyzer & Negation NLP]
        IV[Incident Verification Center & CV Evidence]
        SRA[Smart Resource Allocation & GIS Routing]
        MDE[Multi-Disaster Domino Chains & Early Warnings]
        ANA[Real SQL Analytics & CSV Data Exports]
    end

    subgraph Core Intelligence Engines
        ML[Gradient Boosting ML Predictor + SHAP XAI]
        NLP[Context-Aware Negation & Multilingual NER]
        GIS[NetworkX Dijkstra / A* Evacuation Routing]
        CV[Computer Vision Hazard Object Detection]
        EWS[Automated Early Warning & Escalation Rules]
        INGEST[backend.services.ingestion - Caching & Normalization]
    end

    subgraph Storage & Audit Trails
        DB[(drishti.db - Persistent SQLAlchemy Relational Database)]
        AUD[IncidentAuditLog - Immutable Historical Provenance]
    end

    OM & USGS & GSI & IMD & CIT --> INGEST
    INGEST --> ST
    AUTH & RATELIM & RBAC & RESET --> ST
    ST --> CC & LRM & NER & AIA & IV & SRA & MDE & ANA
    CC & LRM & NER & AIA & IV & SRA & MDE & ANA --> ML & NLP & GIS & CV & EWS
    ML & NLP & GIS & CV & EWS --> DB
    DB --> AUD
```

---

## 🚀 The 10 Core Modules

### 1. 🚨 Emergency Command Center
- **Dynamic KPI Dashboard:** Active incidents, critical emergencies, affected population, and operational fleet readiness calculated directly from live database tables.
- **Active Early Warning Banner:** Displays official supervisor-authorized emergency broadcasts and draft alerts needing verification.
- **Interactive Multi-Layer Map:** Geospatial mapping of active incidents color-coded by severity, alongside nearby emergency fleet positions.
- **Priority Incident Queue:** Live incident queue with 10-stage lifecycle badges and audit trail modal.

### 2. ⛰️ Landslide Risk Monitoring & Explainable AI (XAI)
- **Six Environmental Parameters:** 24h Rainfall (mm), Soil Moisture (%), Slope Angle (°), Elevation (m), Vegetation Loss (%), and Terrain Instability Index (%).
- **Multi-Model Benchmark:** Comparative evaluation of Random Forest, Gradient Boosting, and HistGradientBoosting classifiers.
- **Truth in AI:** Transparent cross-validation accuracy (**81.5% to 82.0%**) and empirical slope stability physical calibration without fabricated 99% claims.
- **Explainable AI (XAI):** Feature contribution percentages explaining the primary drivers behind each prediction (e.g. `Rainfall: +32.3% impact`).
- **Responder Action Guidance:** Tailored preventive action plans generated for on-duty field teams.

### 3. 🗺️ Regional Geospatial Risk Map & Himalayan Seismic Feed
- **Multi-Source Environmental Ingestion:** Live telemetry ingestion via `backend.services.ingestion` fetching Open-Meteo weather APIs and calibrated IMD/GSI ground station baselines across 8 strategic monitoring hubs (Gangtok/Teesta HQ, Ramban NH-44 Sector Hub, Cherrapunji Hydrology Post, Tawang Post, Guwahati Station, Kohima Ridge, Imphal Valley, Aizawl Inclinometer Hub).
- **Physical Metrics Inspector:** Real-time displays for 24h Rainfall (`mm`), Soil Moisture (`%`), Slope (`°`), Elevation (`m MSL`), Vegetation Loss (`%`), Terrain Instability (`%`), Temperature (`°C`), and Relative Humidity (`%`) with explicit provenance badges (`🟢 OPEN-METEO LIVE TELEMETRY` or `🟡 GSI / IMD HISTORICAL BASELINE`).
- **Himalayan Seismic Activity Feed:** Live real-time ingestion of earthquake events along the Indian / Himalayan collision zone ($M \ge 3.0$) from the USGS National Earthquake Information Center (NEIC).

### 4. 🤖 Context-Aware AI Incident Analyzer
- **Disaster Classification:** Categorizes emergencies into Landslide, Flood, Earthquake, Cyclone, and Fire.
- **Context-Aware Negation Parsing:** Accurately distinguishes between positive distress ("*People are trapped in collapsed structure*") and negative reports ("*No people are trapped and no casualties reported*").
- **Multilingual Entity Extraction:** Resolves geographic locations across all districts of Northeast India and J&K, including English, Hindi (Devanagari: e.g. गंगटोक, शिलांग), and Bengali transliterations.
- **Impact Extraction:** Automatically extracts numbers of casualties, injuries, trapped persons, and infrastructure damage.
- **Duplicate Detection:** Calculates Jaccard semantic similarity and Haversine geographic distance (<25 km) against active incidents.

### 5. 🔎 Intelligent Incident Verification Center
- **Dynamic Verification Dashboard:** Real-time metrics for total reports, investigations under review, corroborated signals, and mean verification confidence.
- **Photographic Ground Evidence:** Integration of computer vision hazard detection (debris, road cuts, flood inundation) with bounding box visualization.
- **Multi-Signal Confidence Engine:** Calibrated verification confidence factoring reporter credentials, responder notes, and environmental telemetry.
- **Spatial Incident Clustering:** Groups reports within a 30 km radius without auto-rejecting uncorroborated citizen reports.
- **Verification Workflow:** Enables authorized responders to transition incidents between `PENDING`, `CORROBORATED`, `VERIFIED`, `CONFLICTING`, `DUPLICATE`, and `REJECTED`.

### 6. 🚑 Smart Resource Allocation & GIS Evacuation Routing
- **Multi-Criteria Decision Analysis (MCDA):** Ranks emergency units based on a composite score combining Geographic Proximity/ETA (40%), Specialization Fit (35%), and Operational Readiness (25%).
- **NetworkX Topological Routing:** Calculates optimal evacuation corridors using Dijkstra and A* graph algorithms across mountain transit networks.
- **Road Closure Detours:** Dynamic registry of active road closures (e.g. shooting stones at Panthyal Pass on NH-44) with automatic bypass detour calculation.
- **Disaster Impact Forecasting:** Estimates hazard buffer radius (km), population at risk, displaced evacuees, shelter bed needs, and trauma/blood supply requirements with documented assumptions and uncertainty margins.
- **Persistent Dispatch:** Updates fleet availability in the database and creates immutable incident audit trail records.

### 7. 📱 Citizen Emergency Reporting
- **Mobile-Responsive Intake:** Citizens submit disaster type, location description, GPS coordinates, affected count, and contact details.
- **Evidence Attachment:** Secure photo upload integrated directly into the verification pipeline.
- **Automatic Lifecycle Ingestion:** New citizen reports enter the system at Stage 1 (`REPORTED`) and are processed by the NLP analyzer.

### 8. 🌊 Multi-Disaster Intelligence & Early Warnings
- **Multi-Hazard Profiles:** Landslides ⛰️, Floods 🌊, Earthquakes 🏚️, Cyclones 🌀, Forest Fires 🔥.
- **Cascading Domino Chains:** Step-by-step cascading analysis (e.g. *Torrential Rain → Slope Instability → Highway Blockage → Dam Breach & Downstream Flash Flooding → Healthcare Disruption*).
- **Automated Escalation Matrix:**
  - `LOW`: Routine monitoring bulletin.
  - `MODERATE`: Internal monitoring notification to duty watch officers.
  - `HIGH`: Priority dispatch to emergency responders and hospital triage.
  - `CRITICAL`: Urgent mass broadcast (In-App, SMS, Siren) **requiring authorized human supervisor verification** before public release.
- **Responder Acknowledgement:** Duty personnel can acknowledge alert receipt with timestamped logging.

### 9. 📊 Advanced Disaster Analytics & Operational Reporting
- **Real SQL Metrics:** Live aggregated counts directly from database queries (active, critical, resolved, affected, casualties, injuries, fleet utilization %).
- **Multidimensional Slicing:** Interactive filters by hazard domain, severity, and regional corridor.
- **Historical Landslide Catalog:** Historical trends from 19 documented GSI/NASA events across Northeast India and J&K (1998–2024).
- **Data Export:** Instant download of CSV reports for Active Incidents (`geoshield_incidents.csv`), Emergency Fleet Telemetry (`geoshield_fleet.csv`), and Audit Trails (`geoshield_audit_trails.csv`).

### 10. 🛡️ Role-Based Access Control (RBAC) & Secure Login
- **Strict Role-less Authentication:** Users log in using username and password only; their true role (`Administrator`, `Emergency Responder`, `Citizen`) is retrieved securely from the verified database record.
- **Brute-Force Rate Limiting:** Account lockout after 5 consecutive failed login attempts within a 10-minute sliding window.
- **Cryptographic Password Recovery:** Self-service password recovery using HMAC-signed, time-limited reset tokens.
- **Initial Administrator Provisioning:** Built-in secure setup wizard enabling first-time administrator configuration without hardcoded credentials.

---

## 🔄 10-Stage Incident Lifecycle

Every incident in GEOSHIELD progresses through an audited 10-stage operational state machine:

```text
[1] REPORTED
     │
     ▼
[2] ANALYZED (NLP & Geocoding)
     │
     ▼
[3] UNDER VERIFICATION (Multi-Signal Corroboration)
     │
     ▼
[4] VERIFIED
     │
     ▼
[5] PRIORITIZED (Criticality Assessment)
     │
     ▼
[6] RESOURCE ASSIGNED (MCDA Matching)
     │
     ▼
[7] DISPATCHED (Fleet Mobilization)
     │
     ▼
[8] RESPONSE IN PROGRESS (On-Scene Operations)
     │
     ▼
[9] RESOLVED (Hazard Stabilized)
     │
     ▼
[10] ARCHIVED (Post-Incident Audit)
```

Each transition creates an immutable record in `IncidentAuditLog` tracking `action`, `old_status`, `new_status`, `actor_name`, `timestamp`, and `notes`.

---

## 📈 Machine Learning Benchmark & Truth in AI

GEOSHIELD rejects fabricated 99% accuracy claims. Models were evaluated using 5-fold cross-validation on an empirical physical slope stability benchmark (4,000 samples) and tested against 19 documented Geological Survey of India (GSI) historical landslide events:

| Model Architecture | Cross-Validation Accuracy | ROC-AUC | GSI Historical Benchmark Agreement | Status |
|---|---|---|---|---|
| **Gradient Boosting Classifier** | **82.0%** | **0.891** | **47.4%** | Primary Operational Engine |
| **HistGradientBoosting** | 81.9% | 0.887 | 47.4% | High-Speed Telemetry Engine |
| **Random Forest (Baseline)** | 81.5% | 0.886 | 47.4% | Comparative Baseline Engine |

*Note: GSI historical agreement honestly reflects the complex geotechnical reality that real mountain disasters involve unmodeled micro-topography, tectonic fault fracturing, and human construction cuts. GEOSHIELD uses calibrated risk probabilities and Explainable AI (XAI) rather than false certitude.*

---

## ⚙️ Installation & Quickstart

### Prerequisites
- Python 3.10, 3.11, 3.12, or 3.13
- Git

### 1. Clone the Repository
```bash
git clone https://github.com/DivyaThakur406/DRISHTI.git
cd DRISHTI
```

### 2. Set Up Virtual Environment
```bash
# Windows (PowerShell)
python -m venv venv
.\venv\Scripts\Activate.ps1

# Linux / macOS
python3 -m venv venv
source venv/bin/activate
```

### 3. Install Dependencies
```bash
pip install -r requirements.txt
```

### 4. Configure Environment
Copy the example environment configuration:
```bash
# Windows
copy .env.example .env

# Linux / macOS
cp .env.example .env
```
Default `.env` values:
```env
BACKEND_URL=http://127.0.0.1:8000
DATABASE_URL=sqlite:///./drishti.db
SECRET_KEY=geoshield-secret-key-change-in-production-2026
```

### 5. Launch the Application

#### Option A: Standalone Launch (Simplest / Cloud Deployment)
Launches Streamlit directly with transparent local database fallback:
```bash
streamlit run app.py
```

#### Option B: Full Client-Server Launch (Production EOC)
Start the FastAPI backend in Terminal 1:
```bash
uvicorn backend.main:app --port 8000 --reload
```
Start the Streamlit Emergency Operations Center in Terminal 2:
```bash
streamlit run app.py
```

---

## 🔑 Default Accounts (Seeded Credentials)

| Role | Username | Password | Access Scope |
|---|---|---|---|
| **Administrator** | `admin` | `1234` | Full System Governance, User Management, Analytics |
| **Emergency Responder** | `responder` | `1234` | Command Center, Verification, Routing, Resource Dispatch |
| **Citizen** | `citizen` | `1234` | Emergency Reporting, Public Alerts, Shelter Lookup |

*All passwords are automatically hashed with PBKDF2-HMAC-SHA256 upon database initialization. The login page automatically derives the true account role from the database.*

---

## 🧪 Automated Testing & Verification

GEOSHIELD includes an automated regression test suite:

```bash
# Run the complete GEOSHIELD end-to-end integration test:
python scratch/test_geoshield.py

# Run the 8-stage unified system integration audit:
python scratch/test_e2e_unified.py

# Individual component tests:
python scratch/test_phase2.py   # Database Schema & Authentication
python scratch/test_phase4.py   # ML Training & XAI Prediction
python scratch/test_phase5.py   # Open-Meteo & Context-Aware NLP
python scratch/test_phase6.py   # Computer Vision & Verification Confidence
python scratch/test_phase7.py   # GIS Routing & MCDA Dispatch
python scratch/test_phase8.py   # Multi-Disaster & Early Warnings
python scratch/test_phase9.py   # Real SQL Analytics & User Management
```

---

## 📂 Repository Structure

```text
DRISHTI/
├── app.py                         # Streamlit GEOSHIELD EOC Application & Module Dispatcher
├── api_client.py                  # Dual-Mode Data Access Client (HTTP REST & SQLite Fallback)
├── requirements.txt               # Locked Production Dependencies
├── .env.example                   # Environment Configuration Template
├── README.md                      # Complete Project Documentation
├── drishti.db                     # Persistent SQLite Relational Database
│
├── backend/                       # FastAPI Backend Engine
│   ├── main.py                    # FastAPI Entrypoint & Middleware
│   ├── database.py                # SQLAlchemy Engine & Session Factory
│   ├── models.py                  # ORM Models (User, Incident, Resource, AuditLog, Alert)
│   ├── schemas.py                 # Pydantic Request / Response Validation Schemas
│   ├── security.py                # PBKDF2 Hashing, Access Tokens, Rate Limiting, Signed Tokens
│   ├── seed.py                    # Initial Data Seeding Script
│   │
│   ├── routes/                    # REST API Endpoints
│   │   ├── auth.py                # Login, Rate Limiting, Setup, Password Reset
│   │   ├── incidents.py           # Incident Lifecycle & Audit Endpoints
│   │   ├── resources.py           # Resource Fleet & Dispatch Endpoints
│   │   ├── verification.py        # Incident Verification Actions
│   │   ├── alerts.py              # Early Warning Creation & Approval
│   │   └── analytics.py           # Aggregated SQL Analytics Summary
│   │
│   ├── ml/                        # Machine Learning Engine
│   │   ├── train_model.py         # Multi-Model Benchmark & Training Pipeline
│   │   ├── ml_predictor.py        # Model Inference, XAI & Explanations
│   │   ├── landslide_model.joblib # Serialized Trained Model Artifact
│   │   └── model_metadata.json    # Versioning, Parameters & Benchmark Metrics
│   │
│   └── services/                  # Operational Intelligence Services
│       ├── ingestion.py           # Modular Environmental & Seismic Ingestion Pipeline
│       ├── lifecycle.py           # 10-Stage Incident State Machine
│       ├── environmental.py       # Open-Meteo API & GSI/IMD Historical Baselines
│       ├── nlp_analyzer.py        # Context-Aware Negation & Multilingual Location NLP
│       ├── image_analyzer.py      # Computer Vision Hazard Detection & Bounding Boxes
│       ├── verification_engine.py # Multi-Signal Confidence Scoring & Clustering
│       ├── routing_and_resources.py # NetworkX Dijkstra/A*, Road Closures, MCDA Matching
│       └── multi_disaster.py      # Cascading Disaster Chains & Early Warning Rules
│
├── data/                          # Reference Datasets
│   ├── calibration_landslide_dataset.csv # Empirical Slope Stability Benchmark (4,000 samples)
│   └── historical_landslides_india.csv   # GSI Documented Disasters Catalog (1998–2024)
│
├── uploads/                       # Uploaded Evidence Photos & Annotated CV Bounding Boxes
│
└── scratch/                       # Automated Regression & E2E Test Suites
    ├── test_geoshield.py          # Complete End-to-End GEOSHIELD Verification Suite
    ├── test_e2e_unified.py        # Unified 8-Stage System Integration Audit
    ├── test_phase2.py
    ├── test_phase4.py
    ├── test_phase5.py
    ├── test_phase6.py
    ├── test_phase7.py
    ├── test_phase8.py
    └── test_phase9.py
```

---

## 🛡️ License & Ethical Disaster AI Commitment
GEOSHIELD is developed for open-source humanitarian disaster management and public safety research. In accordance with responsible disaster response principles:
- **No Fabricated Data:** Live weather observations, historical calibration records, and synthetic demos are explicitly labeled with provenance badges.
- **Human in the Loop:** AI outputs serve strictly as decision support; critical emergency dispatches and public siren broadcasts require human supervisor authorization.

---

## 🚀 Production Deployment & Security Checklist

1. **Environment Variables (`.env`, never committed):**
   - Set `APP_ENV=production`.
   - Set `SECRET_KEY` to a persistent random secret of at least 32 characters (`python -c "import secrets; print(secrets.token_urlsafe(48))"`). Startup fails fast if missing or insecure.
   - Set `DATABASE_URL` (SQLite for single-node or PostgreSQL for multi-worker deployments).
2. **Database Migration & Initial Administrator Setup:**
   - On startup, `backend/main.py` automatically runs `migrate_add_must_change_password()` without deleting existing users, incidents, or resources.
   - In production, no default user accounts are seeded. Provision the first `Administrator` via the login screen's Initial Administrator Provisioning wizard or `POST /auth/setup-initial-admin` (enforces >=12-char strong passwords).
3. **Startup Commands:**
   ```bash
   # Backend API
   uvicorn backend.main:app --host 0.0.0.0 --port 8000

   # Frontend Dashboard
   streamlit run app.py --server.port 8501
   ```
