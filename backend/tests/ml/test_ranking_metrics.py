"""
Phase 5.1 - Unit tests for test-support ranking_metrics.py (@pytest.mark.unit).

Every expected value is hand-calculated in a comment BEFORE comparing.
Also cross-checks each metric against an independent plain-Python reference.
"""

import math
import sys
import os

import pytest

ML_DIR = os.path.dirname(__file__)
if ML_DIR not in sys.path:
    sys.path.insert(0, ML_DIR)

from ranking_metrics import (
    bootstrap_ci_95,
    evaluate_with_ties,
    mrr,
    ndcg_at_k,
    precision_at_k,
    recall_at_k,
)


def _independent_ref_metrics(labels: list[int], k: int) -> dict[str, float]:
    """Independent loop-based plain-Python implementation for cross-checking."""
    rel_count = 0
    for r in labels:
        if r > 0:
            rel_count += 1

    hits = 0
    idx = 0
    dcg = 0.0
    first_rel = None
    while idx < len(labels):
        r = labels[idx]
        if first_rel is None and r > 0:
            first_rel = idx + 1
        if idx < k:
            if r > 0:
                hits += 1
            gain = 0.0 if r == 0 else (1.0 if r == 1 else 3.0)
            dcg += gain / math.log(idx + 2, 2)
        idx += 1

    sorted_r = sorted(labels, reverse=True)
    idcg = 0.0
    for j in range(min(k, len(sorted_r))):
        rj = sorted_r[j]
        gain = 0.0 if rj == 0 else (1.0 if rj == 1 else 3.0)
        idcg += gain / math.log(j + 2, 2)

    return {
        "p": hits / k,
        "r": (hits / rel_count) if rel_count else 0.0,
        "ndcg": (dcg / idcg) if idcg else 0.0,
        "mrr": (1.0 / first_rel) if first_rel else 0.0,
    }


@pytest.mark.unit
class TestRankingMetricsHandDerived:
    def test_toy_case_0_2_1_0_at_k3(self):
        # labels = [0, 2, 1, 0], K = 3
        # Relevant (rel >= 1): indices 1 (rel=2) and 2 (rel=1) -> total_rel = 2
        # P@3 = 2 / 3 = 0.6666666666666666
        # R@3 = 2 / 2 = 1.0
        # MRR = 1 / (1 + 1) = 0.5
        # DCG@3  = (2^0-1)/log2(2) + (2^2-1)/log2(3) + (2^1-1)/log2(4)
        #        = 0/1.0 + 3/1.584962500721156 + 1/2.0 = 1.8927892607143724 + 0.5 = 2.3927892607143724
        # IDCG@3 = (2^2-1)/log2(2) + (2^1-1)/log2(3) + (2^0-1)/log2(4)
        #        = 3/1.0 + 1/1.584962500721156 + 0 = 3.6309297535714578
        # nDCG@3 = 2.3927892607143724 / 3.6309297535714578 = 0.6590018053377211
        labs = [0, 2, 1, 0]
        assert precision_at_k(labs, 3) == pytest.approx(2.0 / 3.0, abs=1e-9)
        assert recall_at_k(labs, 3) == pytest.approx(1.0, abs=1e-9)
        assert mrr(labs) == pytest.approx(0.5, abs=1e-9)
        assert ndcg_at_k(labs, 3) == pytest.approx(0.6590018053, abs=1e-6)

        ref = _independent_ref_metrics(labs, 3)
        assert precision_at_k(labs, 3) == pytest.approx(ref["p"], abs=1e-12)
        assert recall_at_k(labs, 3) == pytest.approx(ref["r"], abs=1e-12)
        assert ndcg_at_k(labs, 3) == pytest.approx(ref["ndcg"], abs=1e-12)
        assert mrr(labs) == pytest.approx(ref["mrr"], abs=1e-12)

    def test_all_irrelevant_perfect_reversed_and_single_item(self):
        # All irrelevant: [0, 0, 0], K=2 -> P=0, R=0.0 (defined), nDCG=0, MRR=0
        assert precision_at_k([0, 0, 0], 2) == 0.0
        assert recall_at_k([0, 0, 0], 2) == 0.0
        assert ndcg_at_k([0, 0, 0], 2) == 0.0
        assert mrr([0, 0, 0]) == 0.0

        # Perfect: [2, 1, 0], K=3 -> nDCG = 1.0, MRR = 1.0
        assert ndcg_at_k([2, 1, 0], 3) == pytest.approx(1.0, abs=1e-12)
        assert mrr([2, 1, 0]) == 1.0

        # Reversed: [0, 1, 2], K=3
        # DCG@3 = 0 + 1/log2(3) + 3/2.0 = 0.63092975357 + 1.5 = 2.13092975357
        # IDCG@3 = 3.63092975357
        # nDCG@3 = 2.13092975357 / 3.63092975357 = 0.58688266996
        assert ndcg_at_k([0, 1, 2], 3) == pytest.approx(0.58688267, abs=1e-6)
        assert mrr([0, 1, 2]) == pytest.approx(0.5, abs=1e-12)

        # Single-item relevant & irrelevant
        assert precision_at_k([2], 1) == 1.0
        assert recall_at_k([2], 1) == 1.0
        assert ndcg_at_k([2], 1) == 1.0
        assert mrr([2]) == 1.0
        assert ndcg_at_k([0], 1) == 0.0

    def test_k_larger_than_list_and_invalid_inputs(self):
        # K=5 on [2, 0] -> P@5 = 1/5 = 0.2, R@5 = 1/1 = 1.0, nDCG@5 = 1.0
        assert precision_at_k([2, 0], 5) == pytest.approx(0.2, abs=1e-12)
        assert recall_at_k([2, 0], 5) == 1.0
        assert ndcg_at_k([2, 0], 5) == 1.0

        for bad_k in (0, -1, -5):
            with pytest.raises(ValueError):
                precision_at_k([1, 0], bad_k)
            with pytest.raises(ValueError):
                recall_at_k([1, 0], bad_k)
            with pytest.raises(ValueError):
                ndcg_at_k([1, 0], bad_k)

        for bad_labels in ([3], [-1], [1.5], [True]):
            with pytest.raises(ValueError):
                precision_at_k(bad_labels, 1)
            with pytest.raises(ValueError):
                mrr(bad_labels)

    def test_tie_case_best_worst_average_independent_of_input_order(self):
        # scores = [0.9, 0.9, 0.5], labels = [0, 2, 1], K = 2
        # Tie group at 0.9 has labels {0, 2} -> 2 permutations:
        #   Best  [2, 0, 1]: DCG@2 = 3/1 + 0 = 3.0; IDCG@2 = 3/1 + 1/log2(3) = 3.63092975357 -> 0.82623465728
        #   Worst [0, 2, 1]: DCG@2 = 0 + 3/log2(3) = 1.89278926071 -> 0.52129599945
        #   Average = (0.82623465728 + 0.52129599945) / 2 = 0.67376532837
        res_a = evaluate_with_ties([0.9, 0.9, 0.5], [0, 2, 1], 2, metric="ndcg")
        res_b = evaluate_with_ties([0.9, 0.9, 0.5], [2, 0, 1], 2, metric="ndcg")
        assert res_a == pytest.approx(res_b, abs=1e-12)  # immune to input order!
        assert res_a["best"] == pytest.approx(3.0 / (3.0 + 1.0 / math.log2(3)), abs=1e-6)
        assert res_a["worst"] == pytest.approx((3.0 / math.log2(3)) / (3.0 + 1.0 / math.log2(3)), abs=1e-6)
        assert res_a["average"] == pytest.approx((res_a["best"] + res_a["worst"]) / 2.0, abs=1e-12)

    def test_bootstrap_ci_zero_width_and_determinism(self):
        # Every resample from [0.75, 0.75, 0.75, 0.75] gives 0.75 -> CI width 0
        mean, lo, hi = bootstrap_ci_95([0.75, 0.75, 0.75, 0.75], n_resamples=200, seed=7)
        assert mean == 0.75 and lo == 0.75 and hi == 0.75

        # Same seed -> identical CI
        data = [0.2, 0.5, 0.8, 1.0, 0.4]
        assert bootstrap_ci_95(data, n_resamples=500, seed=99) == bootstrap_ci_95(data, n_resamples=500, seed=99)

        with pytest.raises(ValueError):
            bootstrap_ci_95([])
