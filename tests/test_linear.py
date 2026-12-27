from __future__ import annotations

import math
import random

import pytest

from gsoc_trackr.forecast.linear import cholesky, climb, fit_logistic, sigmoid, solve


def test_solve_matches_a_known_system():
    a = [[4.0, 2.0, 0.6], [2.0, 5.0, 1.0], [0.6, 1.0, 3.0]]
    x = solve(cholesky(a), [1.0, 2.0, 3.0])
    assert [sum(r * v for r, v in zip(row, x, strict=True)) for row in a] == pytest.approx([1.0, 2.0, 3.0])


def test_singular_matrix_is_reported():
    with pytest.raises(ValueError, match="positive definite"):
        cholesky([[1.0, 1.0], [1.0, 1.0]])


def test_recovers_known_coefficients():
    rng = random.Random(3)
    rows = [(rng.gauss(2, 3),) for _ in range(20000)]
    outcomes = [int(rng.random() < sigmoid(-1 + 0.5 * x)) for (x,) in rows]
    fit = fit_logistic(rows, outcomes, penalty=1e-6)
    slope = fit.beta[1] / fit.scales[0]
    assert slope == pytest.approx(0.5, abs=0.03)
    assert fit.beta[0] - slope * fit.means[0] == pytest.approx(-1, abs=0.06)


def test_large_penalty_returns_the_base_rate():
    fit = fit_logistic([(0.0,), (1.0,), (2.0,), (3.0,)], [0, 0, 1, 1], penalty=1e9)
    assert sigmoid(fit.linear((3.0,))[0]) == pytest.approx(0.5, abs=1e-6)


def test_separable_and_constant_data_stay_finite():
    for outcomes in ([0, 0, 1, 1], [1, 1, 1, 1], [0, 0, 0, 0]):
        fit = fit_logistic([(0.0, 5.0), (1.0, 5.0), (2.0, 5.0), (3.0, 5.0)], outcomes, penalty=0.3)
        assert all(math.isfinite(b) for b in fit.beta)


def test_missing_value_counts_as_the_mean():
    fit = fit_logistic([(0.0,), (None,), (4.0,), (2.0,)], [0, 1, 1, 0], penalty=1.0)
    assert fit.linear((None,)) == fit.linear((2.0,))


def test_zero_weight_rows_do_not_matter():
    base = fit_logistic([(0.0,), (1.0,), (2.0,), (3.0,)], [0, 1, 0, 1], penalty=1.0)
    more = fit_logistic(
        [(0.0,), (1.0,), (2.0,), (3.0,), (50.0,)], [0, 1, 0, 1, 0], penalty=1.0, weights=[1, 1, 1, 1, 0]
    )
    assert more.beta == pytest.approx(base.beta)


def test_uncertainty_grows_away_from_the_data():
    fit = fit_logistic([(float(i),) for i in range(20)], [i % 2 for i in range(20)], penalty=0.1)
    assert fit.linear((60.0,))[1] > fit.linear((10.0,))[1]


def test_a_fit_that_does_not_converge_is_an_error():
    rows, outcomes = [(float(i),) for i in range(20)], [int(i > 9) for i in range(20)]
    with pytest.raises(ArithmeticError, match="converge"):
        fit_logistic(rows, outcomes, penalty=1.0, iterations=1)


def test_steps_that_go_too_far_are_taken_back():
    """log(cosh) is flat far out, so plain Newton steps from there jump further away each time."""

    def slope(at):
        x = at[0] - 1.0
        return -math.log(math.cosh(x)), [-math.tanh(x)], [[1 / math.cosh(x) ** 2]]

    (found,), _ = climb(slope, [3.5])
    assert found == pytest.approx(1.0, abs=1e-6)


def test_rare_outcomes_with_a_rare_feature_converge():
    """Three thousand rows, few successes, one column that is nearly always zero."""
    rng = random.Random(1)
    rows = [(float(i % 40 == 0), rng.random() * (i % 40 == 0), rng.gauss(0, 1)) for i in range(3000)]
    outcomes = [int(row[0] == 1 and rng.random() < 0.98) for row in rows]
    fit = fit_logistic(rows, outcomes, penalty=1.0)
    gradient = [-b for b in fit.beta]
    gradient[0] *= 1e-6
    for row, outcome in zip(rows, outcomes, strict=True):
        design = fit.design(row)
        error = outcome - sigmoid(sum(b * v for b, v in zip(fit.beta, design, strict=True)))
        gradient = [g + error * v for g, v in zip(gradient, design, strict=True)]
    assert max(map(abs, gradient)) < 1e-5
