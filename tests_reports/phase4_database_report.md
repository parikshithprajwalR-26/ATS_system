# Phase 4 Database Testing Report

**Date:** 2026-12-21  
**Target:** PostgreSQL `ats_test` (strictly isolated via `SELECT current_database() == 'ats_test'`); production `ats_db` inspected **read-only** only.  
**Latest verified runs:**
- `tests/db` (non-slow): **`43 passed, 1 deselected, 11 xfailed, 10 warnings in 8.49s`**
- `tests/db/test_query_perf.py -m slow`: **`1 passed, 10 warnings in 2.13s`**
- Full default suite (twice): **`224 passed, 5 deselected, 78 xfailed, 10 warnings`** (`40.75s` / `52.14s`), Qdrant `resumes` count `73 → 73` both runs.
- Coverage: `app/core/database.py` **`100%`** (`16/16`), `app/models/db_models.py` **`100%`** (`118/118`), `TOTAL` **`67%`** (`2178` stmts, `729` miss).
- Production `ats_db` counts (unchanged): `resumes=200`, `screening_evaluations=47`, `job_postings=85`, `job_applications=53`, `users=10`, `audit_logs=44`, `screening_disputes=0`.

---

## 1. Tests by File

| Test File | Pass | XFail | Fail | Skipped | Total |
|---|---:|---:|---:|---:|---:|
| `tests/db/test_constraints.py` | 26 | 6 | 0 | 0 | 32 |
| `tests/db/test_cascades.py` | 3 | 3 | 0 | 0 | 6 |
| `tests/db/test_transactions.py` | 3 | 0 | 0 | 0 | 3 |
| `tests/db/test_concurrency.py` | 3 | 1 | 0 | 0 | 4 |
| `tests/db/test_column_types.py` | 5 | 0 | 0 | 0 | 5 |
| `tests/db/test_schema.py` | 2 | 1 | 0 | 0 | 3 |
| `tests/db/test_query_perf.py` (`@pytest.mark.slow`) | 1 | 0 | 0 | 0 | 1 |
| **TOTAL** | **43 (+1 slow)** | **11** | **0** | **0** | **54** |

*(Note: `test_constraints.py` has 26 pass + 6 xfail = 32; exact full `tests/db` non-slow run collected `54` items = `43 passed, 11 xfailed`, plus `1` slow item in `test_query_perf.py`, total `55` items.)*

---

## 2. Phase 4 Defects by ID & Severity

| ID | Severity | Status | Summary |
|---|---|---|---|
| DEF-059 | MEDIUM | OPEN | `20` of `44` `audit_logs` rows outlive deleted `screening_evaluations` (no FK, partly intended for audit trail); root cause of deletion unknown (earlier `/screenings/clear` or manual cleanup); real gap is `screenings/clear` records no actor (`DEF-038`). |
| DEF-060 | MEDIUM | OPEN | `18` of `53` `job_applications` rows have `user_id IS NULL` (linked only by `user_email`). |
| DEF-061 | MEDIUM | OPEN | `users.email` UNIQUE is case-sensitive only. |
| DEF-062 | LOW-MEDIUM | OPEN | No DB `CHECK` constraints (scores, experience, role, status, `reason_category`, boolean-like ints). |
| DEF-063 | LOW | OPEN | Missing indexes on `screening_evaluations.resume_id`, `screening_evaluations.job_id`, and `job_postings.title`. |
| DEF-064 | MEDIUM | OPEN | Duplicate-dispute protection is app-level only; concurrent `POST /disputes` returned `[200, 200]` and inserted **`ROWS=2`**. |
| DEF-065 | MEDIUM | OPEN | No migration tool (Alembic absent); relies on `create_all` plus ad-hoc `ALTER` statements. |
| DEF-066 | LOW | OPEN | Naive `TIMESTAMP WITHOUT TIME ZONE` / deprecated `utcnow`; aware datetime raises `DBAPIError` (`DataError`). |
| DEF-067 | INFO | **VERIFIED** | `get_db()` closing the session rolled back a flushed `ScreeningEvaluation` after a mid-handler exception (`500`, `rows == []`). |
| DEF-068 | MEDIUM | OPEN | ORM `session.delete()` on `Resume`/`JobPosting` with a `ScreeningDispute` emits `UPDATE screening_disputes SET evaluation_id=NULL` and crashes with `IntegrityError (NotNullViolationError)` despite DB `ON DELETE CASCADE`. |
| DEF-069 | MEDIUM | OPEN | ORM `session.delete(User)` nulls `job_applications.user_id` instead of cascading delete (linked to `DEF-060`). |

*(Observations: exact NUL-byte exception chain is `DBAPIError → sqlalchemy.dialects.postgresql.asyncpg.Error → asyncpg.exceptions.CharacterNotInRepertoireError`; `app.core.database.engine` is pooled and not safe across pytest event loops, so tests use `NullPool`.)*

---

## 3. `DEF-059` Investigation Table (`ats_db`, Read-Only, No PII)

| `event_type` | `entity_type` | Date | Hour | Count | Min `entity_id` | Max `entity_id` |
|---|---|---|---:|---:|---:|---:|
| `screening_created` | `screening_evaluation` | `2026-10-29` | 9 | 1 | 126 | 126 |
| `screening_created` | `screening_evaluation` | `2026-10-30` | 7 | 4 | 173 | 176 |
| `screening_created` | `screening_evaluation` | `2026-11-03` | 4 | 8 | 177 | 184 |
| `screening_created` | `screening_evaluation` | `2026-11-03` | 5 | 7 | 198 | 204 |

- **Sequence check:** `screening_evaluations_id_seq.last_value = 251` (`is_called = t`), `max(id) = 251`, `min(id) = 205`, `count = 47` (`251 - 205 + 1 = 47` contiguous live rows). All `20` orphaned audit rows predate the surviving minimum ID `205`.

---

## 4. Query Plan Measurements (`EXPLAIN (ANALYZE, BUFFERS)`, No Thresholds)

Executed on `ats_test` after bulk-inserting `20,000` synthetic `screening_evaluations` and `100` `job_postings`, followed by `ANALYZE` and teardown `TRUNCATE`:

- **`GET /jobs/{id}/screenings` (`WHERE job_id = 1 ORDER BY overall_score DESC`, 200 matching / 20,000 rows):**
  - Plan: `Sort` (`quicksort`, `Memory: 48kB`) over `Seq Scan on screening_evaluations` (`Rows Removed by Filter: 19800`, `Buffers: shared hit=280`).
  - Measured timing: `Planning Time: 0.430 ms`, **`Execution Time: 1.488 ms`**.
- **`sync-live` title lookup (`WHERE title = 'Perf Job 99' LIMIT 1`, 100 rows):**
  - Plan: `Limit` over `Seq Scan on job_postings` (`Rows Removed by Filter: 99`, `Buffers: shared hit=1`).
  - Measured timing: `Planning Time: 0.322 ms`, **`Execution Time: 0.028 ms`**.

---

## 5. Honest Not-Tested List (Database)

- Full **backup and restore drill** (`pg_restore` into a clean throwaway database and row/checksum verification — only `pg_dump` was taken in Phase 1).
- **Connection pool exhaustion** and timeout behavior under heavy concurrent load (`pool_size` / `max_overflow` saturation).
- **Long-running queries**, lock contention, deadlock detection, and `statement_timeout` cancellation.
- **Real schema migrations** (upgrade/downgrade round-trips on non-empty databases — no Alembic/migration tool exists, `DEF-065`).
- Database server restart recovery / WAL durability.
