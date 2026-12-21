"""
Phase 5.1 - Evaluation dataset CSV loader & strict validator (@pytest.mark.unit).

NOTE: eval_dataset.template.csv contains SYNTHETIC PLACEHOLDER labels only and
must NOT be used for any reported model quality metric.
"""

from __future__ import annotations

import csv
import io
import os
from typing import Dict, List

import pytest

REQUIRED_COLUMNS = (
    "job_id",
    "job_title",
    "job_description",
    "required_skills",
    "resume_id",
    "resume_text",
    "relevance",
)


def load_eval_dataset_csv(csv_text: str) -> List[Dict]:
    reader = csv.DictReader(io.StringIO(csv_text))
    if not reader.fieldnames:
        raise ValueError("CSV is empty or missing header row.")
    missing = [c for c in REQUIRED_COLUMNS if c not in reader.fieldnames]
    if missing:
        raise ValueError(f"Missing required CSV columns: {missing}")

    rows: List[Dict] = []
    seen_pairs: set[tuple[str, str]] = set()
    by_job: Dict[str, List[int]] = {}

    for line_no, raw in enumerate(reader, start=2):
        for col in ("job_id", "job_title", "job_description", "resume_id", "resume_text", "relevance"):
            if not (raw.get(col) or "").strip():
                raise ValueError(f"Row {line_no}: empty required field {col!r}.")

        pair = (raw["job_id"].strip(), raw["resume_id"].strip())
        if pair in seen_pairs:
            raise ValueError(f"Row {line_no}: duplicate (job_id, resume_id) pair {pair}.")
        seen_pairs.add(pair)

        try:
            rel = int(raw["relevance"].strip())
        except ValueError as exc:
            raise ValueError(f"Row {line_no}: non-integer relevance {raw['relevance']!r}.") from exc
        if rel not in (0, 1, 2):
            raise ValueError(f"Row {line_no}: relevance {rel} outside {{0, 1, 2}}.")

        skills = [s.strip() for s in (raw.get("required_skills") or "").split(";") if s.strip()]
        rows.append({
            "job_id": pair[0],
            "job_title": raw["job_title"].strip(),
            "job_description": raw["job_description"].strip(),
            "required_skills": skills,
            "resume_id": pair[1],
            "resume_text": raw["resume_text"].strip(),
            "relevance": rel,
        })
        by_job.setdefault(pair[0], []).append(rel)

    if not rows:
        raise ValueError("CSV contains zero data rows.")

    for jid, rels in by_job.items():
        if len(rels) < 2:
            raise ValueError(f"Job {jid!r} has fewer than 2 resumes ({len(rels)}).")
        if not any(r >= 1 for r in rels):
            raise ValueError(f"Job {jid!r} has zero relevant resumes (relevance >= 1).")

    return rows


TEMPLATE_PATH = os.path.join(os.path.dirname(__file__), "eval_dataset.template.csv")


@pytest.mark.unit
class TestEvalDatasetLoader:
    def test_template_csv_validates_and_parses_semicolon_skills(self):
        with open(TEMPLATE_PATH, "r", encoding="utf-8") as f:
            rows = load_eval_dataset_csv(f.read())
        assert len(rows) == 6
        assert rows[0]["required_skills"] == ["Python", "FastAPI", "PostgreSQL", "Docker"]
        assert {r["job_id"] for r in rows} == {"J1", "J2"}

    def test_rejects_missing_required_column(self):
        bad = "job_id,job_title,resume_id,resume_text,relevance\nJ1,T,R1,txt,1\n"
        with pytest.raises(ValueError, match="Missing required CSV columns"):
            load_eval_dataset_csv(bad)

    def test_rejects_empty_field(self):
        bad = (
            "job_id,job_title,job_description,required_skills,resume_id,resume_text,relevance\n"
            "J1,T,,Python,R1,cv,1\n"
            "J1,T,desc,Python,R2,cv2,0\n"
        )
        with pytest.raises(ValueError, match="empty required field"):
            load_eval_dataset_csv(bad)

    def test_rejects_duplicate_job_resume_pair(self):
        bad = (
            "job_id,job_title,job_description,required_skills,resume_id,resume_text,relevance\n"
            "J1,T,desc,Python,R1,cv1,1\n"
            "J1,T,desc,Python,R1,cv1,0\n"
        )
        with pytest.raises(ValueError, match="duplicate"):
            load_eval_dataset_csv(bad)

    @pytest.mark.parametrize("bad_rel", ["3", "-1", "high"])
    def test_rejects_invalid_relevance(self, bad_rel):
        bad = (
            "job_id,job_title,job_description,required_skills,resume_id,resume_text,relevance\n"
            f"J1,T,desc,Python,R1,cv1,{bad_rel}\n"
            "J1,T,desc,Python,R2,cv2,0\n"
        )
        with pytest.raises(ValueError, match="relevance"):
            load_eval_dataset_csv(bad)

    def test_rejects_job_with_no_relevant_resume(self):
        bad = (
            "job_id,job_title,job_description,required_skills,resume_id,resume_text,relevance\n"
            "J1,T,desc,Python,R1,cv1,0\n"
            "J1,T,desc,Python,R2,cv2,0\n"
        )
        with pytest.raises(ValueError, match="zero relevant"):
            load_eval_dataset_csv(bad)

    def test_rejects_job_with_fewer_than_two_resumes(self):
        bad = (
            "job_id,job_title,job_description,required_skills,resume_id,resume_text,relevance\n"
            "J1,T,desc,Python,R1,cv1,2\n"
        )
        with pytest.raises(ValueError, match="fewer than 2"):
            load_eval_dataset_csv(bad)
