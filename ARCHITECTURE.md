# Automated Resume Screening & ATS System — Complete Architecture

This document provides the full architectural blueprint, microservices breakdown, machine learning pipeline, data flow, and feature catalog for the ATS system.

---

## 1. Visual Architecture Diagrams

- **Interactive High-Res Viewer**: Open [http://localhost/architecture.html](http://localhost/architecture.html) in your browser. It includes 1-click **Download as PNG Image** and **Download SVG** buttons.
- **Standalone Vector Graphic**: View or open [SYSTEM_ARCHITECTURE.svg](file:///c:/Users/Parik/OneDrive/Desktop/ATS_system/SYSTEM_ARCHITECTURE.svg) in any web browser or image viewer.

---

## 2. High-Level ASCII System Architecture

```text
┌────────────────────────────────────────────────────────────────────────────────────────┐
│                        TIER 1: PRESENTATION & CLIENT UI (NGINX :80)                    │
│                                                                                        │
│  ┌─────────────────────────┐  ┌─────────────────────────┐  ┌────────────────────────┐  │
│  │   Candidate AI Portal   │  │    Recruiter Center     │  │    Evaluation & XAI    │  │
│  │ (frontend/candidate.html│  │  (frontend/index.html)  │  │(frontend/results.html) │  │
│  │ • Resume Fit Meter      │  │ • Candidate Leaderboard │  │ • Score Factor Gauges  │  │
│  │ • Live Job Explorer     │  │ • Weight Calibration    │  │ • What-If Simulator    │  │
│  │ • Personal Job Tracker  │  │ • Batch Screener        │  │ • Citation Grounding   │  │
│  └─────────────────────────┘  └─────────────────────────┘  └────────────────────────┘  │
│  ┌─────────────────────────┐  ┌─────────────────────────────────────────────────────┐  │
│  │    Vector Search UI     │  │             Modals & Shared Controllers             │  │
│  │  (frontend/search.html) │  │ • User Profile Modal (profile.js)                   │  │
│  │ • Semantic k-NN Search  │  │ • Skill-Gap Roadmap Modal (roadmap_viewer.js)       │  │
│  │ • Natural Language Query│  │ • Evidence Highlight Viewer (resume_viewer.js)      │  │
│  └─────────────────────────┘  └─────────────────────────────────────────────────────┘  │
└───────────────────────────────────────────┬────────────────────────────────────────────┘
                                            │ HTTP REST (/api/v1 - JSON)
                                            ▼
┌────────────────────────────────────────────────────────────────────────────────────────┐
│                    TIER 2: APPLICATION & ML SERVICE (FASTAPI :8000)                    │
│                                                                                        │
│  ┌───────────────────────┐  ┌───────────────────────┐  ┌────────────────────────────┐  │
│  │     Resume Parser     │  │  Hybrid Match Engine  │  │    Recruiter Intelligence  │  │
│  │ (resume_parser.py)    │  │ (screening_service.py)│  │ (recruiter_intelligence.py)│  │
│  │ • PDF/DOCX Extraction │  │ • 40% Semantic Match  │  │ • XAI Executive Summary    │  │
│  │ • UTF-8 Null Sanitizer│  │ • 35% Skills Coverage │  │ • Tailored Outreach Email  │  │
│  │ • Skill Synonym Map   │  │ • 25% Experience Rating│ • Evidence Citations Link    │  │
│  │ • Adversarial Guard   │  │ • JD-Weighted Embed   │  │ • Human-in-the-Loop Loop   │  │
│  └───────────────────────┘  └───────────────────────┘  └────────────────────────────┘  │
│  ┌───────────────────────┐  ┌───────────────────────────────────────────────────────┐  │
│  │   Roadmap Generator   │  │            Multi-Source Live Career Ingestion         │  │
│  │  (roadmap_service.py) │  │ • Google Careers (Live Official Portal)               │  │
│  │ • 4-Week Action Plans │  │ • Amazon Jobs (Live Official REST Search API)         │  │
│  │ • Curated Free Repos  │  │ • Stripe & GitLab Careers (Official Greenhouse APIs)  │  │
│  │ • Actionable Bullets  │  │ • Remote Tech (Live Global Remotive API)              │  │
│  └───────────────────────┘  └───────────────────────────────────────────────────────┘  │
└───────────────┬───────────────────────────┬─────────────────────────────┬──────────────┘
                │ Asyncpg / SQLAlchemy      │ 384-d Cosine Vectors        │ HTTP Fetch
                ▼                           ▼                             ▼
┌───────────────────────────────┐ ┌───────────────────────────┐ ┌────────────────────────┐
│    TIER 4: POSTGRESQL 15      │ │  TIER 4: QDRANT VECTOR DB │ │ TIER 5: EXTERNAL FEEDS │
│ (Port 5433:5432 - ats_db)     │ │ (Port 6335:6333)          │ │                        │
│ • users (Profiles & Roles)    │ │ • Collection: 'resumes'   │ │ • Google Careers       │
│ • job_postings (JDs & Skills) │ │ • 384-d SBERT Vectors     │ │ • Amazon Jobs API      │
│ • resumes (Parsed Raw Text)   │ │ • HNSW Cosine Metric      │ │ • Stripe Greenhouse    │
│ • screening_evaluations       │ │ • Duplicate Check (>=92%) │ │ • GitLab Greenhouse    │
│ • job_applications (Pipeline) │ │ • Fast k-NN Search        │ │ • Remotive API         │
│ • pgAdmin 4 Console (:5050)   │ │ • Web Dashboard (:6335)   │ │                        │
└───────────────────────────────┘ └───────────────────────────┘ └────────────────────────┘
```

---

## 3. End-to-End Processing & Screening Data Flow

```text
[Candidate / Recruiter]
         │
         │  1. Uploads Resume (PDF/DOCX) or Selects Live Job
         ▼
[Nginx Web Server (:80)]
         │
         │  2. Proxies Request to FastAPI
         ▼
[FastAPI Backend (:8000) /api/v1/candidate/optimize]
         │
         ├──► 3. Resume Parser: Strips null bytes (\x00), normalizes synonyms (k8s -> Kubernetes),
         │                      screens for adversarial injection attacks.
         │
         ├──► 4. ONNX Runtime Engine: Generates 384-dimensional dense semantic embedding
         │                            using quantized `all-MiniLM-L6-v2`.
         │
         ├──► 5. Qdrant Vector Engine: Queries cosine similarity for candidate ranking
         │                             and checks for duplicate submissions (>= 92%).
         │
         ├──► 6. Multi-Factor Formula:
         │         Final Score = (0.40 * Semantic Similarity)
         │                     + (0.35 * Hard Skill Requirement Coverage)
         │                     + (0.25 * Experience Alignment Score)
         │
         ├──► 7. Evidence Citations: Links matched skills to exact sentences in resume.
         │
         ├──► 8. PostgreSQL Database: Persists Resume, JobPosting, and ScreeningEvaluation.
         │
         ▼
[Candidate AI Portal]
         │
         └──► 9. Displays Interactive Dual Fit Gauges, Skill-Gap Roadmap, and Highlight Viewer.
```

---

## 4. Multi-Factor Scoring Formula Details

Instead of black-box ranking or naive keyword counts, the screening engine evaluates candidates through a mathematically grounded multi-factor equation:

$$\text{Final Match Score} = \left( 0.40 \times S_{\text{semantic}} \right) + \left( 0.35 \times S_{\text{skills}} \right) + \left( 0.25 \times S_{\text{exp}} \right)$$

Where:
- **$S_{\text{semantic}}$**: Cosine similarity between candidate SBERT vector and JD-weighted vector:
  $$\text{Cosine Similarity} = \frac{\mathbf{u} \cdot \mathbf{v}}{\|\mathbf{u}\| \|\mathbf{v}\|}$$
- **$S_{\text{skills}}$**: Mandatory skills coverage weighted at 70%, optional/preferred skills weighted at 30%.
- **$S_{\text{exp}}$**: Sigmoidal calibration of candidate experience years relative to requisition minimum requirements.

---

## 5. Docker Containers & Port Map

All services run in isolated Docker containers orchestrated via `docker-compose.yaml`:

| Container Name | Technology | Host Port | Internal Port | Description |
| :--- | :--- | :--- | :--- | :--- |
| **`ats_nginx_frontend`** | Nginx Alpine | `80` | `80` | Serves client application and reverse-proxies `/api` |
| **`ats_fastapi_backend`** | Python 3.10 / FastAPI | `8000` | `8000` | REST API with ONNX CPU inference |
| **`ats_postgres_db`** | PostgreSQL 15 Alpine | `5433` | `5432` | Relational database (ACID, JSONB) |
| **`ats_qdrant_vector`** | Qdrant v1.8.0 | `6335` | `6333` | Vector similarity engine with HNSW indexing |
| **`ats_pgadmin`** | pgAdmin 4 | `5050` | `80` | Web administration GUI for database inspection |

