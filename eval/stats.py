"""Small-sample statistics for the benchmark tables: Wilson intervals and a stratified estimate."""

import math

import numpy as np

Z95 = 1.959964


def wilson(k: int, n: int, z: float = Z95) -> tuple[float, float]:
    """95 % Wilson score interval for k successes in n, in percent. Unlike the normal
    approximation it stays inside [0, 100] and is usable at n = 50 with p near 0 or 1."""
    if n == 0:
        return (float("nan"), float("nan"))
    p = k / n
    centre = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return (round(100 * (centre - half), 1), round(100 * (centre + half), 1))


def stratified(k: dict, n: dict, population: dict, z: float = Z95) -> dict:
    """Accuracy on the whole population from a stratified sample (k correct of n per stratum).

    Each stratum is weighted by its population share W_h = N_h / N. The variance uses the
    finite-population correction (1 - n_h / N_h), because 50 of 166 "extra" questions is a
    large share of that level: V = sum W_h^2 (1 - n_h/N_h) p_h (1 - p_h) / (n_h - 1).
    """
    total = sum(population.values())
    est, var = 0.0, 0.0
    for h, big_n in population.items():
        if not n.get(h):
            continue
        w, p = big_n / total, k[h] / n[h]
        est += w * p
        if n[h] > 1:
            var += w * w * (1 - n[h] / big_n) * p * (1 - p) / (n[h] - 1)
    se = math.sqrt(var)
    return {
        "estimate": round(100 * est, 1),
        "se": round(100 * se, 1),
        "ci95": (round(100 * (est - z * se), 1), round(100 * (est + z * se), 1)),
    }


def stratified_bayes(
    k: dict, n: dict, population: dict, draws: int = 200_000, seed: int = 0
) -> tuple[float, float]:
    """95 % interval, in percent, for accuracy on the whole population from a stratified sample.

    The normal approximation in stratified() gives a stratum with 50 of 50 correct no variance at
    all, so the interval is too narrow exactly where a model does well. Here each stratum's
    accuracy gets a Jeffreys posterior Beta(k + 1/2, n - k + 1/2), the N_h - n_h questions that
    were not sampled are drawn as Binomial(N_h - n_h, p_h), and the interval is the 2.5 and 97.5
    percentiles of the population share correct. The finite-population correction comes for free:
    the sampled questions are counted as they are.
    """
    if any(not n.get(h) for h in population):
        return (float("nan"), float("nan"))  # a stratum without a sample (e.g. a --limit run)
    rng = np.random.default_rng(seed)
    correct = np.zeros(draws)
    for h, big_n in population.items():
        p = rng.beta(k[h] + 0.5, n[h] - k[h] + 0.5, draws)
        correct += k[h] + rng.binomial(big_n - n[h], p)
    lo, hi = np.percentile(100 * correct / sum(population.values()), [2.5, 97.5])
    return (round(float(lo), 1), round(float(hi), 1))
