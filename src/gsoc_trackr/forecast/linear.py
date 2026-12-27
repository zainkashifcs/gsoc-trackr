"""Ridge logistic regression in plain Python. Small data, no dependencies, deterministic."""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace

Vector = Sequence[float]
Matrix = Sequence[Sequence[float]]


def sigmoid(x: float) -> float:
    if x >= 0:
        return 1.0 / (1.0 + math.exp(-x))
    e = math.exp(x)
    return e / (1.0 + e)


def logit(p: float) -> float:
    return math.log(p / (1.0 - p))


def cholesky(a: Matrix) -> list[list[float]]:
    n = len(a)
    lower = [[0.0] * n for _ in range(n)]
    for i in range(n):
        for j in range(i + 1):
            rest = a[i][j] - sum(lower[i][k] * lower[j][k] for k in range(j))
            if i == j:
                if rest <= 0:
                    raise ValueError("matrix is not positive definite")
                lower[i][i] = math.sqrt(rest)
            else:
                lower[i][j] = rest / lower[j][j]
    return lower


def solve(lower: Matrix, b: Vector) -> list[float]:
    n = len(b)
    y = [0.0] * n
    for i in range(n):
        y[i] = (b[i] - sum(lower[i][k] * y[k] for k in range(i))) / lower[i][i]
    x = [0.0] * n
    for i in reversed(range(n)):
        x[i] = (y[i] - sum(lower[k][i] * x[k] for k in range(i + 1, n))) / lower[i][i]
    return x


@dataclass(frozen=True, slots=True)
class LogisticFit:
    """Coefficients on standardised features. The first entry is the intercept."""

    beta: tuple[float, ...]
    lower: tuple[tuple[float, ...], ...]  # Cholesky factor of the penalised information matrix
    means: tuple[float, ...]
    scales: tuple[float, ...]
    # Whether a column took more than one value in training. Nothing was learnt about one that did not, so a
    # new value in it must not move a forecast or its uncertainty.
    learnt: tuple[bool, ...]

    def design(self, row: Sequence[float | None]) -> list[float]:
        """Standardise a row. A missing value becomes the training mean."""
        return [
            1.0,
            *(
                (v - m) / s if known and v is not None else 0.0
                for v, m, s, known in zip(row, self.means, self.scales, self.learnt, strict=True)
            ),
        ]

    def linear(self, row: Sequence[float | None]) -> tuple[float, float]:
        """Log-odds and the variance that comes from uncertain coefficients."""
        x = self.design(row)
        eta = sum(b * v for b, v in zip(self.beta, x, strict=True))
        return eta, sum(a * b for a, b in zip(x, solve(self.lower, x), strict=True))


def shake(lower: Matrix, z: Vector) -> list[float]:
    """Turn independent standard normal draws into one draw of the coefficients' error."""
    n = len(z)
    x = [0.0] * n
    for i in reversed(range(n)):
        x[i] = (z[i] - sum(lower[k][i] * x[k] for k in range(i + 1, n))) / lower[i][i]
    return x


def _standardise(rows: Sequence[Sequence[float | None]], weights: Vector) -> LogisticFit:
    means, scales, learnt = [], [], []
    for column in range(len(rows[0])):
        known = [(r[column], w) for r, w in zip(rows, weights, strict=True) if r[column] is not None]
        total = sum(w for _, w in known)
        mean = sum(v * w for v, w in known) / total if total else 0.0
        variance = sum(w * (v - mean) ** 2 for v, w in known) / total if total else 0.0
        means.append(mean)
        learnt.append(variance > 1e-12)
        scales.append(math.sqrt(variance) if learnt[-1] else 1.0)
    return LogisticFit((), (), tuple(means), tuple(scales), tuple(learnt))


Slope = tuple[float, list[float], list[list[float]]]


def climb(
    slope: Callable[[list[float]], Slope], start: Vector, *, iterations: int = 100, tolerance: float = 1e-8
) -> tuple[list[float], list[list[float]]]:
    """Newton's method for a concave function, with capped steps that are halved whenever one goes too far.

    ``slope`` gives the value, the gradient and the negated second derivatives at a point. Returns the
    highest point and the Cholesky factor of those derivatives there. A search that does not end is an
    error, because an unfinished fit looks like any other.
    """
    point, best = list(start), -math.inf
    anchor, step = point, [0.0] * len(point)
    for _ in range(iterations):
        value, gradient, information = slope(point)
        if value < best - 1e-9 * (1 + abs(best)):
            step = [s / 2 for s in step]
            point = [a + s for a, s in zip(anchor, step, strict=True)]
            continue
        best, anchor = value, point
        lower = cholesky(information)
        step = solve(lower, gradient)
        largest = max(map(abs, step))
        shrink = min(1.0, 4.0 / largest) if largest > 0 else 1.0
        step = [shrink * s for s in step]
        point = [a + s for a, s in zip(anchor, step, strict=True)]
        if largest < tolerance:
            return point, lower
    raise ArithmeticError(f"the fit did not converge in {iterations} steps")


def _softplus(x: float) -> float:
    return max(x, 0.0) + math.log1p(math.exp(-abs(x)))


def fit_logistic(
    rows: Sequence[Sequence[float | None]],
    outcomes: Sequence[int],
    *,
    penalty: float,
    weights: Vector | None = None,
    weighted_scale: bool = True,
    iterations: int = 100,
) -> LogisticFit:
    """Ridge logistic regression. The intercept is not penalised.

    ``weighted_scale`` says whether the weights also count when features are standardised.
    """
    if not rows or len(rows) != len(outcomes):
        raise ValueError("need one outcome per row and at least one row")
    w = list(weights) if weights is not None else [1.0] * len(rows)
    blank = _standardise(rows, w if weighted_scale else [1.0] * len(rows))
    x = [blank.design(row) for row in rows]
    size = len(x[0])
    ridge = [1e-6] + [penalty] * (size - 1)

    def slope(beta: list[float]) -> Slope:
        value = -sum(r * b * b for r, b in zip(ridge, beta, strict=True)) / 2
        gradient = [-r * b for r, b in zip(ridge, beta, strict=True)]
        information = [[0.0] * size for _ in range(size)]
        for xi, outcome, weight in zip(x, outcomes, w, strict=True):
            eta = sum(b * v for b, v in zip(beta, xi, strict=True))
            p = sigmoid(eta)
            value += weight * (outcome * eta - _softplus(eta))
            error, curve = weight * (outcome - p), weight * p * (1 - p)
            for j in range(size):
                gradient[j] += error * xi[j]
                scaled = curve * xi[j]
                target = information[j]
                for k in range(j + 1):
                    target[k] += scaled * xi[k]
        for j in range(size):
            information[j][j] += ridge[j]
            for k in range(j):
                information[k][j] = information[j][k]
        return value, gradient, information

    base = min(max(sum(o * v for o, v in zip(outcomes, w, strict=True)) / sum(w), 1e-3), 1 - 1e-3)
    beta, lower = climb(slope, [logit(base)] + [0.0] * (size - 1), iterations=iterations)
    return replace(blank, beta=tuple(beta), lower=tuple(tuple(r) for r in lower))
