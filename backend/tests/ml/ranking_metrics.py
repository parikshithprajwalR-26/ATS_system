"""
TEST-SUPPORT EVALUATION CODE — NOT APPLICATION CODE.

Implements ranking metrics for Phase 5 offline IR evaluation:
  - precision_at_k
  - recall_at_k
  - ndcg_at_k  (graded gain: 2**rel - 1, discount: log2(rank + 2), 0-indexed)
  - mrr        (binary relevance threshold: rel >= 1)
  - evaluate_with_ties (best-case, worst-case, and average over tie permutations;
    never relies on input-order stability)
  - bootstrap_ci_95    (per-query bootstrap 95% confidence interval, fixed seed)
"""

from __future__ import annotations

import itertools
import math
import random
from typing import Dict, List, Sequence, Tuple

VALID_RELEVANCE = frozenset({0, 1, 2})


def _validate_labels(labels: Sequence[int]) -> List[int]:
    out = []
    for v in labels:
        if isinstance(v, bool) or not isinstance(v, int) or v not in VALID_RELEVANCE:
            raise ValueError(f"Relevance label {v!r} must be an integer in {{0, 1, 2}}.")
        out.append(v)
    return out


def _validate_k(k: int) -> int:
    if isinstance(k, bool) or not isinstance(k, int) or k <= 0:
        raise ValueError(f"K must be a positive integer, got {k!r}.")
    return k


def precision_at_k(labels: Sequence[int], k: int) -> float:
    """Fraction of top-K slots containing a relevant item (rel >= 1)."""
    labs = _validate_labels(labels)
    k = _validate_k(k)
    if not labs:
        return 0.0
    hits = sum(1 for r in labs[:k] if r >= 1)
    return hits / float(k)


def recall_at_k(labels: Sequence[int], k: int) -> float:
    """Fraction of all relevant items (rel >= 1) found in top-K. 0.0 if none exist."""
    labs = _validate_labels(labels)
    k = _validate_k(k)
    total_rel = sum(1 for r in labs if r >= 1)
    if total_rel == 0:
        return 0.0
    hits = sum(1 for r in labs[:k] if r >= 1)
    return hits / float(total_rel)


def ndcg_at_k(labels: Sequence[int], k: int) -> float:
    """Standard graded nDCG@K with gain (2**rel - 1) and discount log2(i + 2)."""
    labs = _validate_labels(labels)
    k = _validate_k(k)
    if not labs:
        return 0.0
    top = labs[:k]
    dcg = sum(((2 ** rel) - 1) / math.log2(i + 2) for i, rel in enumerate(top))
    ideal = sorted(labs, reverse=True)[:k]
    idcg = sum(((2 ** rel) - 1) / math.log2(i + 2) for i, rel in enumerate(ideal))
    if idcg == 0.0:
        return 0.0
    return dcg / idcg


def mrr(labels: Sequence[int]) -> float:
    """Reciprocal rank (1-based) of the first relevant item (rel >= 1); 0.0 if none."""
    labs = _validate_labels(labels)
    for i, rel in enumerate(labs):
        if rel >= 1:
            return 1.0 / float(i + 1)
    return 0.0


def evaluate_with_ties(
    scores: Sequence[float],
    labels: Sequence[int],
    k: int,
    *,
    metric: str = "ndcg",
    max_exact_perms: int = 720,
    seed: int = 42,
) -> Dict[str, float]:
    """
    Compute best-case, worst-case, and average metric across tie-group permutations.
    NEVER relies on input order stability to break equal scores.

    For small tie groups (product of factorials <= max_exact_perms), enumerates
    all permutations exactly; otherwise computes exact best/worst by sorting each
    tie group DESC/ASC by label and estimates average via deterministic Monte Carlo.
    """
    labs = _validate_labels(labels)
    k = _validate_k(k)
    if len(scores) != len(labs):
        raise ValueError("scores and labels must have the same length.")
    if not labs:
        return {"best": 0.0, "worst": 0.0, "average": 0.0}

    metric_fn = {
        "precision": lambda ord_l: precision_at_k(ord_l, k),
        "recall": lambda ord_l: recall_at_k(ord_l, k),
        "ndcg": lambda ord_l: ndcg_at_k(ord_l, k),
        "mrr": lambda ord_l: mrr(ord_l),
    }.get(metric)
    if metric_fn is None:
        raise ValueError(f"Unknown metric {metric!r}.")

    # Group labels by distinct score descending
    groups_map: Dict[float, List[int]] = {}
    for s, r in zip(scores, labs):
        groups_map.setdefault(float(s), []).append(r)
    ordered_groups = [groups_map[s] for s in sorted(groups_map.keys(), reverse=True)]

    best_labels: List[int] = []
    worst_labels: List[int] = []
    total_perms = 1
    for g in ordered_groups:
        best_labels.extend(sorted(g, reverse=True))
        worst_labels.extend(sorted(g))
        total_perms *= math.factorial(len(g))

    best_val = metric_fn(best_labels)
    worst_val = metric_fn(worst_labels)

    if total_perms <= max_exact_perms:
        per_group_perms = [list(itertools.permutations(g)) for g in ordered_groups]
        vals = []
        for combo in itertools.product(*per_group_perms):
            flat = [x for grp in combo for x in grp]
            vals.append(metric_fn(flat))
        avg_val = sum(vals) / float(len(vals))
    else:
        rng = random.Random(seed)
        samples = 500
        acc = 0.0
        for _ in range(samples):
            flat = []
            for g in ordered_groups:
                copy = list(g)
                rng.shuffle(copy)
                flat.extend(copy)
            acc += metric_fn(flat)
        avg_val = acc / float(samples)

    return {"best": best_val, "worst": worst_val, "average": avg_val}


def bootstrap_ci_95(
    per_query_values: Sequence[float],
    *,
    n_resamples: int = 1000,
    seed: int = 12345,
) -> Tuple[float, float, float]:
    """
    Deterministic per-query bootstrap 95% CI (percentile method, fixed seed).
    Returns (mean, lower_2_5, upper_97_5).
    """
    vals = list(per_query_values)
    if not vals:
        raise ValueError("per_query_values must not be empty.")
    if n_resamples <= 0:
        raise ValueError("n_resamples must be positive.")

    n = len(vals)
    mean_obs = sum(vals) / float(n)
    rng = random.Random(seed)
    boot_means = []
    for _ in range(n_resamples):
        sample = [vals[rng.randrange(n)] for _ in range(n)]
        boot_means.append(sum(sample) / float(n))
    boot_means.sort()
    lo_idx = int(0.025 * (n_resamples - 1))
    hi_idx = int(0.975 * (n_resamples - 1))
    return (mean_obs, boot_means[lo_idx], boot_means[hi_idx])
