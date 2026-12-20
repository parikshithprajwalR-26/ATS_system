# Phase 3A API Security & Milestone 3.1 Report

**Date:** 2026-12-20  
**Scope:** Automated unit, ML, safety, auth, and 47-route OpenAPI access-policy testing (zero application source modifications).  
**Latest verified run:** `docker compose exec -T backend pytest tests -q -rxX` → **`152 passed, 61 xfailed, 10 warnings in 31.18s`**  
**Real Qdrant `resumes` count:** `73` before run → `73` after run (`71 of 71` untouched points byte-identical; points `11` and `12` restored under `DEF-048`).  
**Production `ats_db` row counts:** `resumes=200`, `screening_evaluations=47`, `job_postings=85`, `job_applications=53`, `users=10` (unchanged vs Phase 3 start snapshot).

> **Security Notice — Compromised Default Auth Secret (`DEF-036`):**  
> The default HMAC signing secret exists in `backend/app/services/auth_service.py:10` across all Git commits (`1fc84bc` through `HEAD`) and appeared in `f9290c4:backend/tests/unit/test_auth_service.py:106` (removed in `c1aafc3`). Git history was intentionally **not** rewritten. Treat the old default secret as **permanently compromised** and rotate immediately by setting the `AUTH_SECRET_KEY` environment variable (currently unset in the backend container).

---

## 1. Test Results by File

| Test File | Pass | XFail | Fail | Skipped | Total |
|---|---:|---:|---:|---:|---:|
| `tests/api/test_api_access_matrix.py` | 4 | 41 | 0 | 0 | 45 |
| `tests/api/test_auth_endpoints.py` | 10 | 2 | 0 | 0 | 12 |
| `tests/ml/test_embedding_model.py` | 6 | 0 | 0 | 0 | 6 |
| `tests/test_00_safety.py` | 10 | 0 | 0 | 0 | 10 |
| `tests/test_screening_and_integrity.py` | 2 | 0 | 0 | 0 | 2 |
| `tests/unit/test_auth_service.py` | 21 | 3 | 0 | 0 | 24 |
| `tests/unit/test_embeddings_and_evidence.py` | 15 | 2 | 0 | 0 | 17 |
| `tests/unit/test_resume_parser.py` | 39 | 10 | 0 | 0 | 49 |
| `tests/unit/test_scoring_math.py` | 45 | 3 | 0 | 0 | 48 |
| **TOTAL** | **152** | **61** | **0** | **0** | **213** |

*(Coverage snapshot from the preceding identical run: `auth_service.py` 96% (46 stmts, 2 miss), `router.py` 38% (822 stmts, 510 miss), overall `app/` 63% (2178 stmts, 795 miss).)*

---

## 2. Qdrant Incident Resolution (`DEF-048`)

- **Pre-restore backup (verified non-empty on host before any upsert):** `C:\Users\Parik\ats_private_backups\qdrant_11_12_pre_restore_20261220T174408Z.json` (`10,826` bytes).
- **Control check immediately before apply:** `id=13` cosine `1.0`, `id=14` cosine `1.0` (threshold `>= 0.999`).
- **Restore route:** Container execution via `restore_qdrant_11_12.py --apply` using the live loaded SentenceTransformer model; upserted only IDs `11` and `12` with the exact 4-key template payload (`candidate_name`, `experience_years`, `resume_text`, `skills`).
- **Post-restore verification:**
  - Real Qdrant `resumes` count: **`73`**.
  - `id=11`: `name_matches_postgres=true`, `cosine_vs_stored=1.0`.
  - `id=12`: `name_matches_postgres=true`, `cosine_vs_stored=1.0`.
  - Unmodified points (vs `qdrant_resumes_export_20261219.json`, excl. `11, 12, 22`): **`71 of 71 unchanged`** (exact ID set and SHA-256 of canonical `(id, payload, vector)`).

---

## 3. Defects Found in Phases 2–3 (by ID & Severity)

| ID | Severity | Status | Summary |
|---|---|---|---|
| DEF-036 | CRITICAL | OPEN | Hardcoded fallback signing secret in `auth_service.py:10` (`AUTH_SECRET_KEY` unset) |
| DEF-037 | CRITICAL | OPEN | `POST /auth/switch-role` unauthenticated; mints signed `recruiter` token for any email |
| DEF-038 | CRITICAL | OPEN | `DELETE`/`POST /screenings/clear` unauthenticated |
| DEF-039 | CRITICAL | OPEN | No `get_current_user` dependency; only 4 routes enforce token; `seed-demo` exposed |
| DEF-040 | CRITICAL | OPEN | `POST /auth/signup` accepts `role` from body and defaults omitted/unknown role to `"recruiter"` |
| DEF-041 | HIGH | OPEN | Broken object-level access / IDOR across `/applications*`, `/auth/profile` (defaults to `candidate@ats.ai`), highlights, screenings, optional dispute token |
| DEF-029a | HIGH | OPEN | `keyword_stuffing` false positive imposes 10% penalty (`14/47` real evaluations flagged) |
| DEF-031 | HIGH | OPEN | Fabricated citation `"Verified skill: '<skill>'"` (`confidence=0.95`) when sentence evidence absent |
| DEF-032 | HIGH | OPEN | Truncation at `2000` chars / `5` paragraphs; `model.max_seq_length=256` tokens |
| DEF-048 | HIGH | **RESOLVED** | Legacy `test_screening_and_integrity.py` overwrote Qdrant IDs `11`/`12`; restored from Postgres and verified (`71 of 71` unchanged) |
| DEF-011..019 | *(see log)* | OPEN | Scoring math discrepancies: linear vs sigmoid (`DEF-011`), no 70/30 split (`DEF-012`), 5-factor vs 3-factor (`DEF-013`), empty-skills free score (`DEF-014`), inconsistent `min_experience` (`DEF-015`), hardcoded ranker formula (`DEF-016`), missing clamps (`DEF-017`), empty-text placeholder (`DEF-018`), silent SHA-256 embedding fallback (`DEF-019`) |
| DEF-021 | MEDIUM | OPEN | Singleton shadowing (`app/services/__init__.py:2`) + import-time model load (`screening_service.py:631`) |
| DEF-029b | MEDIUM | OPEN | ZWJ/ZWNJ triggers `zero_width_unicode` (`+20` risk / `-20%` penalty; 0 real occurrences in `ats_db`) |
| DEF-030 | MEDIUM | OPEN | Cross-script Cyrillic homoglyphs bypass NFKC injection check |
| DEF-033 | MEDIUM | OPEN | Highlight service misses alias-only skills (`k8s`) and drops overlapping spans |
| DEF-042 | MEDIUM | OPEN | Auth tokens passed in query/form params instead of `Authorization: Bearer` |
| DEF-043 | MEDIUM | OPEN | PBKDF2-HMAC-SHA256 uses `100,000` iterations vs OWASP `600,000+` |
| DEF-047 | MEDIUM | OPEN | Qdrant `resumes` has `73` points vs `200` Postgres `resumes` rows |
| DEF-049 | MEDIUM | OPEN | Unauthenticated `POST /disputes` returns `409` on duplicate before auth runs (linked to `DEF-039`, `DEF-046`) |
| DEF-022..028 | *(see log)* | OPEN | Parser findings: unused `self.nlp` (`DEF-022`), silent errors on corrupt/encrypted/zero-page PDF & `.doc` (`DEF-023`), DOCX tables/headers ignored (`DEF-024`), spurious `JavaScript` from `"js"` (`DEF-025`, LOW), ambiguous/lossy aliases (`DEF-026`), first `"N years"` & default `3.0` (`DEF-027`), `"MS Office"` as Master's (`DEF-028`) |
| DEF-035 | LOW | OPEN | KPI `'Total Resumes Scanned'` displays uploaded resumes (`200`), not screenings (`47`) |
| DEF-044 | LOW | OPEN | 7-day token expiry, no `iat`, no server-side revocation |
| DEF-045 | LOW | OPEN | Roadmap external URLs unverified |
| DEF-046 | LOW | OPEN | Duplicate-dispute `409` leaks `dispute.id` and `status` |
| DEF-020 / DEF-034 | INFO | OPEN | Duplicate threshold `0.92` (`>` vs `>=`) ambiguity (`DEF-020`); unused roadmap args (`DEF-034`) |
| TI-001 | TEST INFRA | **FIXED** | Qdrant isolation leak fixed via `importlib.import_module` + autouse `_GuardedQdrantClient` + session count check |

**Observations (non-defect):**
- Mixed Qdrant payload schemas: existing points carry 4 keys (`candidate_name`, `experience_years`, `resume_text`, `skills`) while current upsert code (`screening_service.py:243-258`) writes 7 keys (adds `resume_id`, `education_level`, `quality_score`).

---

## 4. Access-Policy Matrix (`covered 47 of 47` OpenAPI Operations)

| Method | Path | Policy | Current Enforcement | Test Result / Defect |
|---|---|---|---|---|
| GET | `/health` | PUBLIC | None (200) | PASS |
| GET | `/api/v1/health` | PUBLIC | None (200) | PASS |
| POST | `/api/v1/screening/weights/validate` | PUBLIC | None (200) | PASS |
| POST | `/api/v1/auth/signup` | PUBLIC | None (200; accepts/defaults `role`) | PASS (auth); XFAIL `DEF-040` |
| POST | `/api/v1/auth/login` | PUBLIC | None (200/401) | PASS |
| GET | `/api/v1/jobs` | PUBLIC | None (200) | PASS |
| GET | `/api/v1/jobs/live-discovery` | PUBLIC | None (200) | PASS |
| GET | `/api/v1/auth/me` | AUTH | Token required (401) | PASS |
| GET | `/api/v1/auth/profile` | AUTH | Optional token; defaults `candidate@ats.ai` | XFAIL `DEF-041` |
| PUT | `/api/v1/auth/profile` | AUTH | Optional token; caller `email` overrides | XFAIL `DEF-041` |
| POST | `/api/v1/resumes/upload` | AUTH | None (200) | XFAIL `DEF-039` |
| POST | `/api/v1/screen-upload` | AUTH | None (200) | XFAIL `DEF-039` |
| POST | `/api/v1/candidate/optimize` | AUTH | None (200) | XFAIL `DEF-039` |
| POST | `/api/v1/candidate/skill-roadmap` | AUTH | None (200) | XFAIL `DEF-039` |
| GET | `/api/v1/applications` | AUTH | None (200) | XFAIL `DEF-039`, `DEF-041` |
| GET | `/api/v1/applications/stats` | AUTH | None (200) | XFAIL `DEF-039`, `DEF-041` |
| POST | `/api/v1/applications` | AUTH | None (200) | XFAIL `DEF-039` |
| GET | `/api/v1/applications/{app_id}` | AUTH | None (200) | XFAIL `DEF-039`, `DEF-041` |
| PUT | `/api/v1/applications/{app_id}` | AUTH | None (200) | XFAIL `DEF-039`, `DEF-041` |
| PATCH | `/api/v1/applications/{app_id}/status` | AUTH | None (200) | XFAIL `DEF-039`, `DEF-041` |
| PATCH | `/api/v1/applications/{app_id}/toggle-reminder` | AUTH | None (200) | XFAIL `DEF-039`, `DEF-041` |
| PATCH | `/api/v1/applications/{app_id}/notes` | AUTH | None (200) | XFAIL `DEF-039`, `DEF-041` |
| DELETE | `/api/v1/applications/{app_id}` | AUTH | None (200) | XFAIL `DEF-039`, `DEF-041` |
| POST | `/api/v1/disputes` | AUTH | Optional token; dup check returns 409 before auth | XFAIL `DEF-039`, `DEF-049` |
| GET | `/api/v1/disputes/my` | AUTH | Optional token | XFAIL `DEF-039`, `DEF-041` |
| POST | `/api/v1/jobs` | RECRUITER | None (200) | XFAIL `DEF-039` |
| POST | `/api/v1/jobs/sync-live` | RECRUITER | None (200) | XFAIL `DEF-039` |
| GET | `/api/v1/jobs/with-stats` | RECRUITER | None (200) | XFAIL `DEF-039` (401 & 403) |
| GET | `/api/v1/jobs/{job_id}/screenings` | RECRUITER | None (200) | XFAIL `DEF-039` |
| GET | `/api/v1/screenings` | RECRUITER | None (200) | XFAIL `DEF-039` (401 & 403) |
| DELETE | `/api/v1/screenings/clear` | RECRUITER | None (200) | XFAIL `DEF-038` |
| POST | `/api/v1/screenings/clear` | RECRUITER | None (200) | XFAIL `DEF-038` |
| GET | `/api/v1/screenings/{evaluation_id}/resume-highlight` | RECRUITER | None (200) | XFAIL `DEF-039` |
| GET | `/api/v1/resumes/{resume_id}/highlight` | RECRUITER | None (200) | XFAIL `DEF-039` |
| POST | `/api/v1/screen` | RECRUITER | None (200) | XFAIL `DEF-039` |
| POST | `/api/v1/search` | RECRUITER | None (200) | XFAIL `DEF-039` |
| GET | `/api/v1/stats` | RECRUITER | None (200) | XFAIL `DEF-039` (401 & 403) |
| POST | `/api/v1/recruiter/executive-summary` | RECRUITER | None (200) | XFAIL `DEF-039` |
| POST | `/api/v1/recruiter/record-decision` | RECRUITER | None (200) | XFAIL `DEF-039` |
| POST | `/api/v1/recruiter/generate-email` | RECRUITER | None (200) | XFAIL `DEF-039` |
| POST | `/api/v1/recruiter/rank-candidates` | RECRUITER | None (200) | XFAIL `DEF-039` |
| GET | `/api/v1/benchmark/comparative` | RECRUITER | None (200) | XFAIL `DEF-039` (401 & 403) |
| GET | `/api/v1/audit-logs` | RECRUITER | Enforced (401/403/200) | PASS |
| GET | `/api/v1/disputes` | RECRUITER | Enforced (401/403/200) | PASS |
| PUT | `/api/v1/disputes/{dispute_id}/review` | RECRUITER | Enforced (401/403/200/422) | PASS |
| POST | `/api/v1/applications/seed-demo` | REMOVED | None (200) | XFAIL `DEF-039` |
| POST | `/api/v1/auth/switch-role` | REMOVED | None (200) | XFAIL `DEF-037` |

---

## 5. Not Yet Tested (Honest API Testing Gaps)

The following areas were **not** tested in Phase 3A (Milestone 3.1 covered auth and access control only):
- Endpoint-level valid, invalid, and boundary input tests for: `/jobs` (POST), `/jobs/sync-live`, `/jobs/{id}/screenings`, `/screen`, `/screen-upload`, `/resumes/upload`, `/search`, `/applications*` (CRUD, status history append, invalid statuses, naive/aware datetimes, filters), `/disputes` (POST category/length/missing-eval/cross-candidate checks, `GET /disputes/my` filters, full state-machine transitions), `/recruiter/*`, and `/candidate/*`.
- Strict response-schema contract verification across all endpoints (required keys, types, nullability, rounding).
- File-upload validation & adversarial upload tests (empty files, oversized files, disallowed extensions, spoofed MIME types, path-traversal filenames, corrupt/encrypted PDFs and DOCX through HTTP multipart).
- Cross-role `403` tests for the 26 newly parametrized routes (currently tested for unauthenticated `401` only).
- CORS policy, HTTP security headers, rate limiting, and pagination bounds (`limit`/`offset` negative or huge values).
