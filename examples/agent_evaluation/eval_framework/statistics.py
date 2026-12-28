"""eval_framework/statistics.py -- Statistical significance and regression detection."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

import numpy as np


@dataclass
class ComparisonResult:
    """Result of comparing two evaluation runs."""

    dimension: str
    baseline_mean: float
    candidate_mean: float
    mean_diff: float
    ci_lower: float  # Lower bound of confidence interval for the diff
    ci_upper: float  # Upper bound of confidence interval for the diff
    is_significant: bool  # CI does not contain 0
    effect_size: float  # Cohen's d
    effect_magnitude: str  # "negligible", "small", "medium", "large"
    p_value: float  # From permutation test
    n_baseline: int
    n_candidate: int


@dataclass
class RegressionReport:
    """Full regression analysis across all dimensions."""

    comparisons: dict[str, ComparisonResult]
    has_regression: bool
    regression_dimensions: list[str]
    summary: str


class StatisticalAnalyzer:
    """Determines whether score differences are statistically significant.

    Why this matters: you change a prompt and correctness goes from 0.82 to 0.85.
    Is that a real improvement or noise? With 50 test cases, a 3-point difference
    is often NOT significant (p > 0.05). Without statistical testing, you ship
    noise and call it progress.

    Uses bootstrap confidence intervals (not t-tests) because:
    1. LLM scores are not normally distributed (they cluster at extremes)
    2. Bootstrap makes no distributional assumptions
    3. Bootstrap gives confidence intervals, not just p-values

    Also computes Cohen's d for effect size because:
    - Statistical significance depends on sample size. With 10,000 cases,
      a 0.001 difference is "significant." But it is meaningless.
    - Effect size measures the MAGNITUDE of the difference, independent of
      sample size. A small effect size means "real but not worth caring about."
    """

    def __init__(
        self,
        confidence_level: float = 0.95,
        n_bootstrap: int = 10_000,
        regression_threshold: float = 0.02,
        random_seed: int = 42,
    ) -> None:
        self._confidence_level = confidence_level
        self._n_bootstrap = n_bootstrap
        self._regression_threshold = regression_threshold
        self._rng = np.random.default_rng(random_seed)

    def compare_runs(
        self,
        baseline_scores: list[float],
        candidate_scores: list[float],
        dimension: str = "unknown",
    ) -> ComparisonResult:
        """Bootstrap comparison of two score distributions.

        Algorithm:
        1. Compute observed mean difference (candidate - baseline)
        2. Bootstrap: resample both distributions N times, compute mean diff each time
        3. The 2.5th and 97.5th percentiles of bootstrapped diffs = 95% CI
        4. If the CI does not contain 0, the difference is significant
        5. Compute Cohen's d for effect size

        Returns: ComparisonResult with mean_diff, CI, significance, and effect size
        """
        baseline = np.array(baseline_scores, dtype=np.float64)
        candidate = np.array(candidate_scores, dtype=np.float64)

        observed_diff = float(np.mean(candidate) - np.mean(baseline))

        # Bootstrap confidence interval for the mean difference
        bootstrap_diffs = np.empty(self._n_bootstrap)

        for i in range(self._n_bootstrap):
            boot_baseline = self._rng.choice(baseline, size=len(baseline), replace=True)
            boot_candidate = self._rng.choice(candidate, size=len(candidate), replace=True)
            bootstrap_diffs[i] = np.mean(boot_candidate) - np.mean(boot_baseline)

        alpha = 1.0 - self._confidence_level
        ci_lower = float(np.percentile(bootstrap_diffs, 100 * alpha / 2))
        ci_upper = float(np.percentile(bootstrap_diffs, 100 * (1 - alpha / 2)))

        # Significance: CI does not contain 0
        is_significant = not (ci_lower <= 0 <= ci_upper)

        # Effect size: Cohen's d
        effect_size = self._cohens_d(baseline, candidate)
        effect_magnitude = self._effect_magnitude(effect_size)

        # Permutation test p-value for additional rigor
        p_value = self._permutation_test(baseline, candidate)

        return ComparisonResult(
            dimension=dimension,
            baseline_mean=round(float(np.mean(baseline)), 4),
            candidate_mean=round(float(np.mean(candidate)), 4),
            mean_diff=round(observed_diff, 4),
            ci_lower=round(ci_lower, 4),
            ci_upper=round(ci_upper, 4),
            is_significant=is_significant,
            effect_size=round(effect_size, 4),
            effect_magnitude=effect_magnitude,
            p_value=round(p_value, 4),
            n_baseline=len(baseline),
            n_candidate=len(candidate),
        )

    def detect_regression(
        self,
        baseline_scores: dict[str, list[float]],
        candidate_scores: dict[str, list[float]],
        threshold: Optional[float] = None,
    ) -> RegressionReport:
        """Detect regressions across multiple dimensions.

        A regression is: statistically significant AND effect size > threshold.

        Why both conditions:
        - Significant but tiny (0.001 drop): not worth blocking a deploy
        - Large but not significant: noise, not a real regression
        - Significant AND large: real regression, block the deploy
        """
        threshold = threshold or self._regression_threshold
        comparisons: dict[str, ComparisonResult] = {}
        regression_dims: list[str] = []

        for dim in baseline_scores:
            if dim not in candidate_scores:
                continue

            result = self.compare_runs(
                baseline_scores[dim],
                candidate_scores[dim],
                dimension=dim,
            )
            comparisons[dim] = result

            # Regression = significant drop that exceeds threshold
            is_drop = result.mean_diff < 0
            exceeds_threshold = abs(result.mean_diff) > threshold
            if result.is_significant and is_drop and exceeds_threshold:
                regression_dims.append(dim)

        has_regression = len(regression_dims) > 0

        # Build summary
        if has_regression:
            dim_details = ", ".join(
                f"{d} ({comparisons[d].mean_diff:+.4f})" for d in regression_dims
            )
            summary = (
                f"REGRESSION DETECTED in {len(regression_dims)} dimension(s): "
                f"{dim_details}. "
                f"All regressions are statistically significant (p < "
                f"{1 - self._confidence_level:.2f}) with effect size > "
                f"{threshold}."
            )
        else:
            summary = (
                f"No regressions detected across {len(comparisons)} dimensions. "
                f"Threshold: {threshold}, confidence: {self._confidence_level}."
            )

        return RegressionReport(
            comparisons=comparisons,
            has_regression=has_regression,
            regression_dimensions=regression_dims,
            summary=summary,
        )

    @staticmethod
    def _cohens_d(group1: np.ndarray, group2: np.ndarray) -> float:
        """Compute Cohen's d effect size.

        Cohen's d = (mean2 - mean1) / pooled_std

        Interpretation:
        - |d| < 0.2: negligible
        - 0.2 <= |d| < 0.5: small
        - 0.5 <= |d| < 0.8: medium
        - |d| >= 0.8: large

        Uses pooled standard deviation with Bessel's correction.
        """
        n1, n2 = len(group1), len(group2)
        var1, var2 = np.var(group1, ddof=1), np.var(group2, ddof=1)

        # Pooled standard deviation
        pooled_var = ((n1 - 1) * var1 + (n2 - 1) * var2) / (n1 + n2 - 2)
        pooled_std = np.sqrt(pooled_var)

        if pooled_std == 0:
            return 0.0

        return float((np.mean(group2) - np.mean(group1)) / pooled_std)

    @staticmethod
    def _effect_magnitude(d: float) -> str:
        """Classify effect size magnitude using Cohen's conventions."""
        abs_d = abs(d)
        if abs_d < 0.2:
            return "negligible"
        elif abs_d < 0.5:
            return "small"
        elif abs_d < 0.8:
            return "medium"
        else:
            return "large"

    def _permutation_test(
        self,
        group1: np.ndarray,
        group2: np.ndarray,
        n_permutations: int = 5000,
    ) -> float:
        """Two-sided permutation test for difference in means.

        Under the null hypothesis (no difference), the group labels are
        exchangeable. We shuffle labels N times and count how often the
        permuted difference exceeds the observed difference.
        """
        observed_diff = abs(np.mean(group2) - np.mean(group1))
        combined = np.concatenate([group1, group2])
        n1 = len(group1)

        count_extreme = 0
        for _ in range(n_permutations):
            self._rng.shuffle(combined)
            perm_diff = abs(np.mean(combined[:n1]) - np.mean(combined[n1:]))
            if perm_diff >= observed_diff:
                count_extreme += 1

        return (count_extreme + 1) / (n_permutations + 1)
