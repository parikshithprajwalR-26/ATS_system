# Phase 2 — Unit & ML Testing Report

**Date:** 2026-12-19  
**Source changes made:** None  
**Full suite command:** `docker compose exec -T backend pytest tests --cov=app --cov-report=term-missing -q`  
**Result:** **`116 passed, 15 xfailed, 10 warnings in 7.35s`** (`131` collected)

---

## 1. Tests per Module

| Module | Marker(s) | Passed | XFailed | Skipped | Blocked | Total |
|---|---|---|---|---|---|---|
| `backend/tests/test_00_safety.py` | `integration`, `unit` | 9 | 0 | 0 | 0 | 9 |
| `backend/tests/test_screening_and_integrity.py` *(pre-existing, SQLite)* | *(unmarked)* | 2 | 0 | 0 | 0 | 2 |
| `backend/tests/unit/test_scoring_math.py` | `unit` | 45 | 3 | 0 | 0 | 48 |
| `backend/tests/unit/test_resume_parser.py` | `unit` | 39 | 10 | 0 | 0 | 49 |
| `backend/tests/unit/test_embeddings_and_evidence.py` | `unit` | 15 | 2 | 0 | 0 | 17 |
| `backend/tests/ml/test_embedding_model.py` | `ml` | 6 | 0 | 0 | 0 | 6 |
| **Total** | | **116** | **15** | **0** | **0** | **131** |

*(Note: `test_screening_and_integrity.py` runs against in-memory SQLite, not `ats_test`.)*

---

## 2. Defects Logged in Phases 1–2 (by Severity)

- **HIGH:** `DEF-029a` (`keyword_stuffing` false positives; `14 / 47` real rows flagged with 10% penalty), `DEF-031` (fabricated `"Verified skill: '<skill>'"` evidence at `confidence: 0.95`), `DEF-032` (`generate_embedding` drops text past 2000 chars; `model.max_seq_length = 256` tokens).
- **MEDIUM:** `DEF-029b` (ZWJ/ZWNJ false positives, theoretical, 0 real rows), `DEF-030` (Cyrillic homoglyph evasion bypasses NFKC), `DEF-033` (highlight service misses alias-only skills like `k8s`, silently drops overlapping spans).
- **OPEN (prior/structural/unassigned severity):** `DEF-001`–`DEF-010` (job data/HTML/duplicates/fallbacks/UX/suspected auth IDOR), `DEF-011`–`DEF-019` (scoring formula discrepancies, empty-req free score, inconsistent `min_exp`, hardcoded ranker, silent empty/fallback embeddings), `DEF-022`–`DEF-024`, `DEF-026`–`DEF-028` (unused spaCy, silent corrupt/encrypted PDF return `""`, missing DOCX tables/headers, ambiguous aliases, silent `3.0` default exp, `"MS Office"` as Master's).
- **LOW:** `DEF-021` (import-time singleton shadowing/model load), `DEF-025` (spurious `JavaScript` from `"js"` in dotted names), `DEF-035` (KPI labelled `'Total Resumes Scanned'` counts `resumes` = `200`, not `screening_evaluations` = `47`).
- **INFO:** `DEF-020` (ambiguous `0.92` inclusive vs exclusive; code uses strict `>`), `DEF-034` (unused args in `generate_skill_roadmap`).

See full evidence in [defect_log.md](defect_log.md) and per-test status in [test_case_register.md](test_case_register.md).

---

## 3. Untested Items & Why

- **API routes & HTTP error handling (`router.py` — 14% line coverage):** Deferred to Phase 3 (API Testing).
- **Auth & RBAC (`auth_service.py` — 28% coverage):** Deferred to Phase 3 / Phase 7 (security testing).
- **Audit logging & disputes (`audit_service.py` — 39%):** Deferred to Phase 3 / Phase 4 (integration testing).
- **Live job fetchers (`job_fetcher_service.py` — 13%):** Deferred to Phase 3/5 (mocked HTTP / opt-in external tests).
- **Recruiter intelligence (`recruiter_intelligence.py` — 26%):** Not yet covered by unit tests.
- **Qdrant hybrid search (`screening_service.py:316-357`, `qdrant.py` — 47%):** Deferred to Phase 4 (integration tests against `resumes_test`).
- **`run_comparative_matching_benchmark` (`screening_service.py:511-581`):** Deferred to evaluation/API phase.
- **Frontend UI / browser flows:** Deferred to UI/E2E phase.

---

## 4. Coverage Table (Reported Without Quality Interpretation)

```
Name                                       Stmts   Miss  Cover   Missing
------------------------------------------------------------------------
app/__init__.py                                0      0   100%
app/api/v1/__init__.py                         2      0   100%
app/api/v1/router.py                         822    704    14%   40, 44-63, 72-78, 87-106, 115-123, 132-143, 154-174, 186-231, 243-258, 271-291, 302-303, 307-308, 312-351, 355-405, 426-468, 477-488, 504-527, 561-596, 617-621, 625-651, 665-740, 773-929, 964-972, 976-1027, 1044-1239, 1249-1271, 1283-1285, 1304-1329, 1340-1341, 1356-1376, 1381, 1394-1408, 1415-1466, 1475-1477, 1484-1527, 1531-1535, 1543-1575, 1583-1602, 1609-1619, 1627-1636, 1643-1650, 1658-1837, 1862-1879, 1925-2026, 2045-2063, 2091-2108, 2144-2202
app/core/__init__.py                           0      0   100%
app/core/config.py                            19      0   100%
app/core/database.py                          16      7    56%   23-32, 35-39
app/core/qdrant.py                            34     18    47%   20, 22, 25-34, 42-55
app/models/__init__.py                         2      0   100%
app/models/db_models.py                      118      0   100%
app/repositories/__init__.py                   0      0   100%
app/schemas/__init__.py                        5      0   100%
app/schemas/application_schema.py             88     20    77%   23-26, 30-32, 54-56, 60-65, 73-76
app/schemas/auth_schema.py                    54      5    91%   14-17, 25
app/schemas/job_schema.py                     15      0   100%
app/schemas/resume_schema.py                  16      0   100%
app/services/__init__.py                       5      0   100%
app/services/audit_service.py                 23     14    39%   50-63, 76-85
app/services/auth_service.py                  46     33    28%   14-16, 20-27, 31-42, 46-67
app/services/job_fetcher_service.py          187    163    13%   28-29, 32-48, 54-120, 133-176, 189-239, 252-298, 311-364, 377-386, 392, 428, 448, 468, 488
app/services/recruiter_intelligence.py        31     23    26%   20-45, 61, 78-103
app/services/resume_highlight_service.py      95     16    83%   74, 80-81, 92-93, 99-101, 106, 112-113, 150-153, 172, 174
app/services/resume_parser.py                227     83    63%   116-118, 160-196, 205-240, 265-273, 283-323, 326-327, 330-331, 334-340, 360-361, 368, 466-467, 475
app/services/roadmap_service.py               86     11    87%   408, 410, 412, 414, 416, 418, 420, 422, 424, 500, 504
app/services/screening_service.py            287     89    69%   77-79, 90-93, 98-99, 261-262, 316-357, 391, 511-581
------------------------------------------------------------------------
TOTAL                                       2178   1186    46%
```
