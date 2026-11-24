"""Unit tests for the generator's pure helper utilities (interpolation, time, noise)."""

from datetime import UTC, datetime

import numpy as np
import pytest
from telco_generator.utils.interpolation import interpolate_yearly, interpolate_yearly_dict
from telco_generator.utils.noise import (
    lognormal_noise,
    normal_noise,
    occasional_anomaly,
    seasonal_factor,
)
from telco_generator.utils.time import (
    ReportingPeriod,
    generate_periods,
    linear_progress,
    parse_reporting_period,
)

ANCHORS = {2020: 100.0, 2021: 200.0, 2023: 400.0}


# --- interpolation -----------------------------------------------------------


def test_interpolate_within_year_moves_from_previous_anchor() -> None:
    assert interpolate_yearly(ANCHORS, 2021, 6) == pytest.approx(150.0)
    assert interpolate_yearly(ANCHORS, 2021, 12) == pytest.approx(200.0)


def test_interpolate_first_anchor_year_has_no_previous_value() -> None:
    assert interpolate_yearly(ANCHORS, 2020, 3) == 100.0


def test_interpolate_gap_year_between_anchors() -> None:
    assert interpolate_yearly(ANCHORS, 2022, 1) == pytest.approx(300.0)


def test_interpolate_clamps_outside_anchor_range() -> None:
    assert interpolate_yearly(ANCHORS, 2015, 5) == 100.0
    assert interpolate_yearly(ANCHORS, 2030, 5) == 400.0


def test_interpolate_rejects_empty_anchors() -> None:
    with pytest.raises(ValueError, match="at least one"):
        interpolate_yearly({}, 2021, 1)


def test_interpolate_yearly_dict_reads_requested_key() -> None:
    shares = {2020: {"3G": 0.6, "4G": 0.4}, 2021: {"3G": 0.4, "4G": 0.6}}
    assert interpolate_yearly_dict(shares, 2021, 6, "4G") == pytest.approx(0.5)


def test_interpolate_yearly_dict_missing_key_raises() -> None:
    with pytest.raises(ValueError):
        interpolate_yearly_dict({2020: {"3G": 1.0}}, 2020, 1, "5G")


# --- time --------------------------------------------------------------------


def test_reporting_period_formatting_and_start_date() -> None:
    period = ReportingPeriod(2024, 3)
    assert period.period_str == "2024-03"
    assert period.start_date.isoformat() == "2024-03-01"


def test_submission_timestamp_rolls_over_year_end() -> None:
    period = ReportingPeriod(2024, 12)
    assert period.submission_timestamp() == datetime(2025, 1, 5, 14, 23, 11, tzinfo=UTC)
    assert period.submission_timestamp(day_offset=10).day == 10


def test_generate_periods_is_inclusive_and_ordered() -> None:
    periods = generate_periods(2023, 2024)
    assert len(periods) == 24
    assert periods[0].period_str == "2023-01"
    assert periods[-1].period_str == "2024-12"


@pytest.mark.parametrize("raw", ["2024-1", "2024-13", "2024-00", "24-01", "2024/01", ""])
def test_parse_reporting_period_rejects_bad_input(raw: str) -> None:
    with pytest.raises(ValueError, match="Expected YYYY-MM"):
        parse_reporting_period(raw)


def test_parse_reporting_period_round_trips() -> None:
    assert parse_reporting_period("2025-11").period_str == "2025-11"


def test_linear_progress_spans_zero_to_one() -> None:
    assert linear_progress(ReportingPeriod(2020, 1), 2020, 2022) == 0.0
    assert linear_progress(ReportingPeriod(2022, 12), 2020, 2022) == 1.0
    assert linear_progress(ReportingPeriod(2020, 1), 2020, 2020) == 0.0


# --- noise -------------------------------------------------------------------


def test_seasonal_factor_peaks_in_december_and_dips_in_june() -> None:
    factors = {month: seasonal_factor(month, amplitude=0.05) for month in range(1, 13)}
    assert max(factors, key=lambda m: factors[m]) == 12
    assert min(factors, key=lambda m: factors[m]) == 6
    assert factors[12] == pytest.approx(1.05)
    assert factors[6] == pytest.approx(0.95)
    assert all(isinstance(value, float) for value in factors.values())


def test_seasonal_factor_zero_amplitude_is_neutral() -> None:
    assert all(seasonal_factor(m, amplitude=0.0) == 1.0 for m in range(1, 13))


def test_noise_helpers_are_deterministic_for_a_seed() -> None:
    a, b = np.random.default_rng(42), np.random.default_rng(42)
    assert lognormal_noise(a) == lognormal_noise(b)
    assert normal_noise(a) == normal_noise(b)


def test_noise_helpers_stay_positive_and_bounded() -> None:
    rng = np.random.default_rng(7)
    assert all(lognormal_noise(rng) > 0 for _ in range(500))
    assert all(normal_noise(rng, sigma=1.0) >= 0.5 for _ in range(500))


def test_occasional_anomaly_always_and_never() -> None:
    rng = np.random.default_rng(1)
    value, flagged = occasional_anomaly(rng, 100.0, anomaly_rate=0.0)
    assert (value, flagged) == (100.0, False)

    for _ in range(50):
        value, flagged = occasional_anomaly(rng, 100.0, anomaly_rate=1.0, severity=0.3)
        assert flagged
        assert 70.0 <= value <= 100.0
