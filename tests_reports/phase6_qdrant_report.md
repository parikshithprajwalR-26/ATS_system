# Phase 6 Qdrant & Vector Sync Testing Report

**Date:** 2026-12-22  
**Target:** Qdrant `v1.8.0` (`resumes_test` and `resumes_test_<case>` under the extended autouse isolation guard) and PostgreSQL `ats_test`. Production `ats_db` and real Qdrant `resumes` (`73` points) were inspected **read-only** only.  
**Safety checks:** Real Qdrant `resumes` count was **`73`** before and after every run (`collections: ['resumes']` at session end); `ats_db` counts verified unchanged (`resumes=200`, `screening_evaluations=47`, `job_postings=85`, `job_applications=53`, `users=10`, `audit_logs=44`, `screening_disputes=0`).

---

## 1. Tests by File

| Test File | Pass | XFail | Fail | Skipped | Total |
|---|---:|---:|---:|---:|---:|
| `tests/qdrant/test_qdrant_integration.py` (default) | 20 | 7 | 0 | 0 | 27 |
| `tests/qdrant/test_qdrant_integration.py` (`@pytest.mark.slow`) | 1 | 0 | 0 | 0 | 1 |
| `tests/test_00_safety.py` (guard prefix + safety) | 11 | 0 | 0 | 0 | 11 |
| `tests/api/test_optimizer_pollution.py` | 3 | 1 | 0 | 0 | 4 |
| **Phase 6 targeted subtotal** | **35** | **8** | **0** | **0** | **43** |
| Full default suite — Run 1 (with `--cov`) | 264 | 91 | 0 | 6* | 361 |
| Full default suite — Run 2 (no `--cov`) | 270 | 91 | 0 | 0 | 361 |

*\*In Run 1 under `--cov`, the 6 tests in `tests/ml/test_embedding_model.py` skipped with `"Real sentence-transformers model is not loaded locally; skipping without downloading."`; in Run 2 without `--cov`, all 6 passed. Both runs excluded the 6 `@pytest.mark.slow` tests. The subsequent `tests/api/test_optimizer_pollution.py` run (`3 passed, 1 xfailed`) brings the total default-suite items to `365` (`+4` over Run 2).*

### Coverage (`qdrant.py` and `screening_service.py`, Run 1)

| File | Stmts | Miss | Cover | Missing Lines |
|---|---:|---:|---:|---|
| `app/core/qdrant.py` | 34 | 7 | 79% | `22, 25-34` |
| `app/services/screening_service.py` | 287 | 18 | 94% | `75-76, 87-99, 391, 555-557` |
| **TOTAL** | **321** | **25** | **92%** | — |

---

## 2. Phase 6 Defects by ID & Severity

| ID | Severity | Status | Summary |
|---|---|---|---|
| DEF-020 | INFO | INFO | Duplicate threshold `0.92` ambiguity settled empirically on real Qdrant v1.8.0: float32 `score=0.92`, so strict `> 0.92` evaluates to `False`. |
| DEF-047 | **HIGH** | OPEN | Only `71` of `200` resumes indexed (`129` never indexed); `53` of `73` vectors have no current evaluation; `27` of `47` screened resumes have no vector; `2` orphan vectors; `60` modern / `13` legacy payloads. Root cause: only `evaluate_candidate` upserts; `/resumes/upload` and `generate_candidate_optimizer_report` never upsert (`27/27` missing-vector evaluations are candidate-optimizer runs). |
| DEF-072 | MEDIUM | OPEN | `search_candidates_hybrid` swallows Qdrant errors and returns `[]` (confirmed against missing collection & unreachable port `127.0.0.1:1`). |
| DEF-073 | MEDIUM | OPEN | `min_quality_score` range filter silently excludes legacy 4-key payload points lacking `quality_score` (confirmed on real Qdrant v1.8.0). |
| DEF-077 | **HIGH** | OPEN | Running Qdrant API published on `0.0.0.0:6335` and `[::]:6335` with no API key; payloads contain `candidate_name` and `resume_text[:600]`. |
| DEF-078 | MEDIUM | OPEN | Qdrant vectors/payloads are never deleted on resume deletion or `DELETE /api/v1/screenings/clear`; `2` orphan vectors in production `resumes` (confirmed in `ats_test` + `resumes_test`). |
| DEF-079 | MEDIUM | OPEN | `init_qdrant_collection` does not validate existing vector size/distance (`dim=128` undetected; 384-dim upsert raises `UnexpectedResponse 400`) and only logs a warning when unreachable. |
| DEF-080 | MEDIUM | OPEN | `evaluate_candidate` swallows all Qdrant upsert/search exceptions (`screening_service.py:261-262`). |
| DEF-081 | LOW | OPEN | Duplicate detection stores only an int flag (`is_duplicate`), checks top-3 hits only (`limit=3`), and still upserts the duplicate point. |
| DEF-082 | LOW | OPEN | `get_qdrant_client()` configures no timeout or retry policy. |
| DEF-083 | INFO | OPEN | No payload indexes defined for `skills`, `experience_years`, `quality_score`, `education_level`, or `resume_id`. |
| DEF-084 | **MEDIUM-HIGH** | OPEN | Candidate self-optimization runs (`POST /api/v1/candidate/optimize`) are persisted in `screening_evaluations` (`27/47` rows), contaminating recruiter KPIs, averages, histograms, and `recent_screenings` in `GET /api/v1/stats`. Historically (`HEAD` & all 27 rows in `ats_db`), these runs also skipped integrity fields and audit logs. *(Uncommitted working-tree `router.py:1143-1184` adds integrity + audit fields, but still persists into `screening_evaluations` and pollutes `GET /stats`.)* |
| DEF-085 | **HIGH** | OPEN | Running containers publish Postgres (`5433`), pgAdmin (`5050`), backend (`8000`), frontend (`80`), and Qdrant (`6335`) on `0.0.0.0` and `[::]`. Uncommitted `docker-compose.yaml` binds **only Qdrant (`127.0.0.1:6335:6333`, line 31)** and is not yet applied to the running container; Postgres (`5433`), backend (`8000`), frontend (`80`), and pgAdmin (`5050`) remain unbound to loopback. |

---

## 3. Qdrant `73` vs Postgres `200` Analysis

| Metric | Count | Notes |
|---|---:|---|
| Postgres `resumes` rows | 200 | Total uploaded/stored resumes |
| Qdrant `resumes` points | 73 | Unchanged before/after all runs |
| Postgres resumes indexed in Qdrant | 71 | `73` total points − `2` orphan vectors |
| Postgres resumes never indexed | 129 | `200 − 71` (`102` never screened + `27` optimizer-only) |
| Screened resumes (`screening_evaluations`) | 47 | `47` distinct resumes (`0` resumes with >1 eval) |
| Screened resumes **with** a Qdrant vector | 20 | `20/20` created by `evaluate_candidate` (`integrity_detector_version IS NOT NULL`, `audit_cnt=1`, `"Candidate matches ..."`) |
| Screened resumes **without** a Qdrant vector | 27 | `27/27` created by `POST /api/v1/candidate/optimize` (`integrity_detector_version IS NULL`, `audit_cnt=0`, `"Candidate self-optimization screening evaluation."`) |
| Qdrant vectors without a current evaluation | 53 | `51` never-screened resumes + `2` orphan vectors |
| Orphan vectors (no matching Postgres `resumes.id`) | 2 | Explained by `DEF-078` (no vector deletion) |
| Modern 7-key payloads / Legacy 4-key payloads | 60 / 13 | Mixed schema; legacy lacks `resume_id`, `education_level`, `quality_score` (`DEF-073`) |
| `init_db.py` sample resumes in missing-27 / present-20 | 0 / 0 | Not caused by seed script |

**Breakdown of the 47 screened resumes by `date(created_at)` and hour (UTC):**

| Date & Hour | Without vector (27) | With vector (20) |
|---|---:|---:|
| `2026-11-03 05:00` | 10 | 12 |
| `2026-11-03 06:00` | 1 | 4 |
| `2026-11-03 08:00` | 12 | 3 |
| `2026-11-27 17:00` | 2 | 1 |
| `2026-11-28 01:00` | 2 | 0 |

*(Note: Backend container logs start at `2026-12-22T04:20Z` after restart, so historical logs from Nov 2026 are unavailable; past silent upsert failures under `DEF-080` cannot be strictly ruled out, though the 27/27 optimizer signature accounts for every missing vector.)*

---

## 4. Empirical Observations & Measurements (No Thresholds)

**Vector validation & scoring (Qdrant v1.8.0):**
- `dim=128` collection mismatch (`DEF-079`): `UnexpectedResponse` (`400 Bad Request`: `expected dim: 128, got 384`)
- Dimensions `383` and `385`: `UnexpectedResponse` (`400 Bad Request`: `expected dim: 384, got 383` / `got 385`)
- `NaN` and `inf`: `UnexpectedResponse` (`400 Bad Request`: `Format error in JSON body: expected value at line 1 column 31`)
- All-zero vector `[0.0]*384`: accepted, returns `score=0.0`
- Non-normalized `[3, 4, 0...]` vs `[1, 0, ...]`: `score=0.6` (`3.0 / (5.0 * 1.0)`)
- Nominal cosine-`0.92` boundary (`DEF-020`): `s90=0.90000004`, `s92=0.92` (`score > 0.92` is **`False`**), `s95=0.95`

**5,000 random unit vectors (`@pytest.mark.slow`, 7-key payload, batches of 250):**
- Upsert total time: `0.718 s`
- Upsert throughput: `6960.2 points/s`
- Unfiltered search latency (200 queries): median `47.77 ms`, p95 `48.65 ms`
- Filtered query latency (`experience_years >= 5.0` and `quality_score >= 70.0`): `56.23 ms`
- Exact brute-force NumPy top-10 parity: **`20 / 20`** queries identical

---

## 5. Honest Not-Tested List

- **Qdrant backup and restore** procedures (volume backup, recovery drill).
- **Qdrant collection snapshots** (creation, download, restore).
- **Multi-node / distributed clustering** (replication, sharding, failover).
- **Large-scale approximate nearest neighbor (HNSW) recall** above `10,000` points (Qdrant v1.8.0's default `indexing_threshold` is `20,000`, so the 5,000-point test exercised exact search).
- **Qdrant authentication / API key enforcement** (not yet enabled — `DEF-077`).
- **Real concurrent write/search contention** on Qdrant under high load.
