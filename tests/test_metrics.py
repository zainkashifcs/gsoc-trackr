from __future__ import annotations

import math

import pytest

from gsoc_trackr.forecast.metrics import (
    auc,
    brier,
    calibration_line,
    expected_calibration_error,
    log_loss,
    meets_claim_rule,
    paired_difference,
    reliability,
)


def test_brier_and_log_loss_by_hand():
    assert brier([0.8, 0.4], [1, 0]) == pytest.approx((0.04 + 0.16) / 2)
    assert log_loss([0.8, 0.4], [1, 0]) == pytest.approx(-(math.log(0.8) + math.log(0.6)) / 2)
    assert log_loss([0.0], [1]) == pytest.approx(-math.log(0.01))


def test_auc_counts_ties_as_half():
    assert auc([0.1, 0.9], [0, 1]) == 1.0
    assert auc([0.9, 0.1], [0, 1]) == 0.0
    assert auc([0.5, 0.5, 0.5], [0, 1, 1]) == 0.5
    assert auc([0.2, 0.2, 0.8, 0.5], [0, 1, 1, 0]) == pytest.approx(0.625)
    assert auc([0.5], [1]) is None


def test_reliability_and_ece():
    table = reliability([0.05, 0.05, 1.0, 1.0], [0, 1, 1, 1])
    assert [(r["bin"], r["n"]) for r in table] == [("0.0-0.1", 2), ("0.9-1.0", 2)]
    assert expected_calibration_error(table) == pytest.approx(0.5 * 0.45)


def test_calibration_line_detects_overconfidence():
    p = [0.9] * 100 + [0.1] * 100
    honest = [1] * 90 + [0] * 10 + [1] * 10 + [0] * 90
    timid_truth = [1] * 70 + [0] * 30 + [1] * 30 + [0] * 70
    assert calibration_line(p, honest) == pytest.approx((0, 1), abs=0.01)
    assert calibration_line(p, timid_truth)[1] < 0.5


def test_claim_rule_needs_interval_and_size():
    clear = paired_difference([0.10, 0.11, 0.09, 0.10], [0.20, 0.21, 0.20, 0.19])
    assert clear["years_better"] == 4
    assert meets_claim_rule(clear)
    tiny = paired_difference([0.1999, 0.1998, 0.1999], [0.2, 0.2, 0.2])
    assert not meets_claim_rule(tiny)
    noisy = paired_difference([0.10, 0.30, 0.10], [0.20, 0.20, 0.20])
    assert not meets_claim_rule(noisy)


def test_sign_flip_p_value_by_hand():
    assert paired_difference([0.0, 0.0, 0.0], [1.0, 1.0, 1.0])["sign_flip_p"] == pytest.approx(2 / 8)
