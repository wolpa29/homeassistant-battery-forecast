"""Deterministic physical and temporal edge cases."""

from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from custom_components.battery_soc_forecast.forecast import (
    InvalidInput,
    Model,
    Series,
    curve,
    number,
    simulate,
)

NOW = datetime(2026, 6, 1, 10, tzinfo=UTC)
VIENNA = ZoneInfo("Europe/Vienna")
MODEL = Model(10, 10, 100, 1)
HOUR = timedelta(hours=1)
STEP = timedelta(minutes=15)


def powers(*values):
    return {NOW + i * STEP: v for i, v in enumerate(values)}


@pytest.mark.parametrize(
    "power,eta,final",
    [(1, 5000, 50.2), (-1, 4000, 49.8), (1e-310, None, 50), (-1e-310, None, 50)],
)
def test_horizon_and_tiny_power(power, eta, final):
    result = simulate(NOW, Model(10, 10, 100, 24), 50, power)
    assert len(result.points) == 97
    assert result.points[-1] == (NOW + 24 * HOUR, final)
    assert result.remaining_h == eta
    assert result.full_at is result.empty_at is None


def test_partial_boundary_and_duration():
    start = NOW + timedelta(minutes=7, seconds=30)
    result = simulate(start, MODEL, 50, 1000)
    assert result.points[1] == (NOW + STEP, 51.2)
    assert result.points[-1] == (start + HOUR, 60)
    assert result.remaining_h == 5
    assert len(result.points) == 6


def test_linear_finish_between_slots():
    result = simulate(NOW, MODEL, 15, -4000)
    assert result.points[-1] == (NOW + STEP / 2, 10)
    assert result.remaining_h == 0.125
    assert result.empty_at == NOW + STEP / 2
    assert len(result.points) == 2


@pytest.mark.parametrize(
    "soc,power,mode",
    [
        (5, -10, "empty"),
        (90, 10, "full"),
        (5, 0, "empty"),
        (90, 0, "full"),
        (70, 0, "idle"),
    ],
)
def test_hold_outside_operating_range(soc, power, mode):
    result = simulate(NOW, Model(10, 10, 80, 1), soc, power)
    assert result.mode == mode
    assert all(v == soc for _, v in result.points)
    assert len(result.points) == 5


def test_reserve_recovers():
    result = simulate(NOW, MODEL, 5, 0, Series(powers(5000, 0, 0, 0), 1000))
    assert [v for _, v in result.points] == [5, 15, 12.5, 10, 10]


def test_ac_efficiency_and_inverter_limits():
    model = Model(10, 10, 100, 1, 80, 80, 1000, 800)
    result = simulate(NOW, model, 50, 0, Series(powers(5000, 0, 5000, 0), 2000))
    assert [v for _, v in result.points] == [50, 52, 49.5, 51.5, 49]
    assert simulate(NOW, model, 50, 2000).points[-1][1] == 70


def test_use_first_slot_and_stop_after_last_interval():
    result = simulate(NOW, MODEL, 50, 0, Series(powers(4000, 0), 0))
    assert result.points == ((NOW, 50), (NOW + STEP, 60), (NOW + STEP * 2, 60))
    assert result.status == "partial"
    assert result.reason == "pv_gap"
    assert result.remaining_h is None


def test_gap_and_initial_fallback():
    series = Series({NOW: 4000, NOW + STEP * 2: 4000}, 0)
    assert simulate(NOW, MODEL, 50, 0, series).points[-1] == (NOW + STEP, 60)
    result = simulate(NOW + STEP, MODEL, 50, -1000, series)
    assert result.mode == "linear"
    assert result.status == "linear_fallback"
    assert result.points[-1][1] == 40


def test_first_threshold_while_advanced_cycle_continues():
    series = Series(powers(0, 8000, 8000, 0), 4000)
    result = simulate(NOW, Model(10, 10, 30, 1), 15, 0, series)
    assert result.remaining_h == 0.125
    assert result.empty_at == NOW + STEP / 2
    assert result.full_at == NOW + STEP * 3
    assert result.points[-1][1] == 20


@pytest.mark.parametrize(
    "day,start,expected",
    [(28, 3, "2027-03-28T03:45:00+02:00"), (31, 10, "2027-10-31T02:45:00+01:00")],
)
def test_dst_durations(day, start, expected):
    now = datetime(2027, start, day, 1 if start == 3 else 2, 45, tzinfo=VIENNA)
    result = simulate(now, MODEL, 50, -4000)
    assert result.empty_at.astimezone(VIENNA).isoformat() == expected
    assert result.empty_at - result.generated_at == HOUR


@pytest.mark.parametrize(
    "value", [None, True, "abc", float("inf"), "NaN", -2, "-inf", [], {}]
)
def test_invalid_numbers(value):
    with pytest.raises(InvalidInput):
        number(value, "bad")


@pytest.mark.parametrize(
    "rows",
    [
        None,
        {},
        [],
        [None],
        [[]],
        [["bad", 1]],
        [["2026-06-01T10:00", None]],
        [["2026-06-01T10:01", 100]],
        [["2027-03-28T02:30", 1]],
        [["2027-10-31T02:30", 1]],
        [["2026-06-01T10:00Z", 1], ["2026-06-01T12:00+02:00", 1]],
        [["2026-06-01T10:00Z", 0]] * 9999,
    ],
)
def test_invalid_curves(rows):
    with pytest.raises(InvalidInput):
        curve(rows, VIENNA, "bad")


def test_legacy_and_aware_pairs():
    assert curve([["2026-06-01T12:00", 42]], VIENNA, "bad") == {NOW: 42}
    assert (
        len(
            curve(
                [["2027-10-31T02:30+01:00", 0], ["2027-10-31T02:30+02:00", 1]],
                VIENNA,
                "bad",
            )
        )
        == 2
    )


def test_invalid_settings():
    with pytest.raises(InvalidInput):
        Model(10, 80, 20, 1)
    with pytest.raises(InvalidInput):
        Model(10, 10, 100, float("nan"))


@pytest.mark.parametrize(
    ("start_soc", "solar", "expected", "boundary"),
    [(11, 0, 10, "empty_at"), (99, 8000, 100, "full_at")],
)
def test_solar_exact_early_limit_and_plateau(start_soc, solar, expected, boundary):
    data = Series(powers(*([solar] * 4)), 4000)
    result = simulate(NOW, MODEL, start_soc, None, data)
    hit = NOW + timedelta(seconds=90)
    assert getattr(result, boundary) == hit
    assert result.points[1:3] == ((hit, expected), (NOW + STEP, expected))
    assert result.remaining_h == pytest.approx(90 / 3600)
    assert result.points[-1] == (NOW + HOUR, expected)


def test_multiple_crossings_and_exact_slot_boundary():
    data = Series(powers(0, 8000, 0, 8000), 4000)
    result = simulate(NOW, Model(10, 10, 20, 1), 15, None, data)
    times = [t for t, _ in result.points]
    assert times == sorted(set(times))
    assert result.empty_at == NOW + STEP / 2
    assert result.full_at == NOW + 2 * STEP
    assert times == [
        NOW,
        NOW + STEP / 2,
        NOW + STEP,
        NOW + 2 * STEP,
        NOW + 3 * STEP,
        NOW + 4 * STEP,
    ]


def test_profile_uses_each_utc_slot_and_does_not_make_up_a_fallback():
    series = Series(
        powers(2000, 2000, 2000, 2000), 1000, load_by_slot=powers(1000, 3000, 0, 4000)
    )
    assert [v for _, v in simulate(NOW, MODEL, 50, None, series).points] == [
        50,
        52.5,
        50,
        55,
        50,
    ]
    with pytest.raises(InvalidInput, match="invalid_power"):
        simulate(NOW + HOUR, MODEL, 50, None, series)


def test_unaligned_end_is_a_real_gap_not_an_extra_quarter():
    now = NOW + STEP / 2
    result = simulate(now, MODEL, 20, -1000, Series(powers(0, 0, 0, 0), 1000))
    assert result.status == "partial" and result.reason == "pv_gap"
    assert result.points[-1][0] == NOW + HOUR
    assert result.empty_at is None
