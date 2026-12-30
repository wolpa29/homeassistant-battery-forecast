"""Local load learning with irregular readings, clock changes and HA statistics."""

import asyncio
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from zoneinfo import ZoneInfo

import pytest
from homeassistant import bootstrap, config_entries, core, loader, setup
from homeassistant.components.recorder import get_instance, statistics
from homeassistant.components.recorder.models import StatisticMeanType
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.recorder import async_initialize_recorder
from homeassistant.util import dt as dt_util
from sqlalchemy.exc import SQLAlchemyError

from custom_components.battery_soc_forecast import load_profile
from custom_components.battery_soc_forecast.const import (
    DOMAIN,
    INTERVAL,
    LOAD,
    LOAD_METHOD,
)
from custom_components.battery_soc_forecast.forecast import Model, Series, simulate
from custom_components.battery_soc_forecast.load_profile import LoadProfile

METER = "sensor.household_power"
START = datetime(2026, 6, 1, 0, tzinfo=UTC)
MINUTE = timedelta(minutes=1)
HOUR = 60 * MINUTE
DAY = 24 * HOUR


def _profile(interval=300):
    return LoadProfile(None, SimpleNamespace(data={LOAD: METER, INTERVAL: interval}))


def test_short_pulses_are_weighted_by_elapsed_time():
    p = _profile()
    p.observe(START, 500)
    for m in range(5, 56, 5):
        p.observe(START + m * MINUTE, 500)
    # A busy power meter reports every second during a three-minute peak.
    for second in range(57 * 60, 60 * 60 + 1):
        p.observe(START + timedelta(seconds=second), 4000)
    now = START + HOUR
    slots, mode = p.estimate(now, 24, "profile")
    assert mode == "smoothed"
    assert len(slots) == 96
    assert set(slots.values()) == {500}
    instant = p.estimate(now, 24, "instant")[0]
    assert instant[now] == 4000
    # Four kWh available, no solar yield for the next 24 hours.
    for values, expected_h in [(instant, 1), (slots, 8)]:
        series = Series(dict.fromkeys(values, 0), values[now], load_by_slot=values)
        forecast = simulate(now, Model(10, 10, 100, 24), 50, None, series)
        assert forecast.empty_at == now + expected_h * HOUR
    # A sustained increase must still reach the forecast.
    for m in range(5, 61, 5):
        p.observe(now + m * MINUTE, 4000)
    assert p.estimate(now + HOUR, 1, "smoothed")[0][now + HOUR] == 4000


def test_partial_slots_and_cold_start():
    now = START + 7.5 * MINUTE
    p = _profile()
    p.observe(now, 0)
    assert p.estimate(now, 1, "profile") == (
        {START + 15 * i * MINUTE: 0 for i in range(5)},
        "instant",
    )
    for m in (5, 10, 15):
        p.observe(now + m * MINUTE, 100 if m == 15 else 0)
    assert p.estimate(now + 15 * MINUTE, 1, "profile")[1] == "smoothed"
    assert p.estimate(now + 2 * HOUR, 1, "profile") == ({}, "instant")


@pytest.mark.parametrize("bad", [None, float("nan"), -1, True, float("inf")])
def test_bad_data_not_a_zero_or_a_bridge(bad):
    p = _profile()
    p.observe(START, 100)
    p.observe(START + 5 * MINUTE, bad)
    assert p.estimate(START + 5 * MINUTE, 24, "profile")[0] == {}
    p.observe(START + 15 * MINUTE, 500)
    assert p.estimate(START + 15 * MINUTE, 24, "profile")[1] == "instant"
    p.observe(START + DAY, 600)
    assert p.estimate(START + DAY, 24, "profile")[1] == "instant"


def test_hourly_learning_and_aging():
    p = _profile(3600)
    # Three full days. On just one day a daytime charge raises demand.
    for i in range(72):
        at = START + i * HOUR
        value = 4500 if i == 34 else 800 if 7 <= at.hour < 19 else 200
        p.observe(at, value)
    now = START + 3 * DAY
    p.observe(now, 3500)
    slots, mode = p.estimate(now, 24, "profile")
    assert mode == "profile"
    assert slots[now] == 200 and slots[now + 10 * HOUR] == 800
    assert slots[now + 19 * HOUR] == 200 and slots[now + 23.75 * HOUR] == 200
    assert p.estimate(now, 1, "instant")[0][now] == 3500
    later = now + 15 * DAY
    p.observe(later, 500)
    assert p.estimate(later, 1, "profile")[1] == "instant"


def test_sparse_hours_fall_back_per_slot():
    p = _profile()
    for day in range(3):
        at = START + day * DAY
        for m in range(0, 61, 5):
            p.observe(at + m * MINUTE, 200 if m <= 25 else None)
        for m in range(60, 121, 5):
            p.observe(at + m * MINUTE, 600)
    now = START + 3 * DAY
    p.observe(now, 300)
    slots, method = p.estimate(now, 2, "profile")
    assert method == "instant"
    assert slots[now] == 300 and slots[now + HOUR] == 600


@pytest.mark.parametrize(
    "change", [datetime(2027, 3, 28, tzinfo=UTC), datetime(2027, 10, 31, tzinfo=UTC)]
)
def test_dst_uses_local_hour_and_monotonic_utc(change):
    zone = ZoneInfo("Europe/Vienna")
    p = _profile(3600)
    with patch.object(dt_util, "DEFAULT_TIME_ZONE", zone):
        for i in range(-72, 1):
            t = change + i * HOUR
            p.observe(t, 100 + t.astimezone(zone).hour)
        slots, mode = p.estimate(change, 6, "profile")
        assert mode == "profile" and len(slots) == 24
        assert all(watts == 100 + t.astimezone(zone).hour for t, watts in slots.items())


def test_fractional_zone_and_repeated_autumn_hour():
    p = _profile(3600)
    with patch.object(dt_util, "DEFAULT_TIME_ZONE", ZoneInfo("Asia/Kathmandu")):
        for i in range(-72, 1):
            at = START + i * HOUR
            p.observe(at, 100 + at.hour)
        assert (
            list(p.estimate(START, 2, "profile")[0].values()) == [100] * 4 + [101] * 4
        )
    p = _profile(3600)
    with patch.object(dt_util, "DEFAULT_TIME_ZONE", ZoneInfo("Europe/Vienna")):
        # Two readings from the repeated hour amount to only one day of evidence.
        first = datetime(2027, 10, 31, 0, tzinfo=UTC)
        for i in (-24, -23, 0, 1, 2):
            p.observe(first + i * HOUR, 500)
        at = first + DAY + HOUR
        p.observe(at, 123)
        assert p.estimate(at, 1, "profile")[1] == "instant"


def test_no_recorder_or_storage_for_manual_modes():
    for method in ("instant", "smoothed"):
        entry = SimpleNamespace(data={LOAD: METER, INTERVAL: None, LOAD_METHOD: method})
        p = LoadProfile(None, entry)
        asyncio.run(p.async_load())
        for i in range(13):
            p.observe(START + i * 5 * MINUTE, 375)
        assert p.estimate(START + HOUR, 1, method)[1] == method
        assert p._history == {}


def test_private_storage_and_recorder(tmp_path):
    asyncio.run(_exercise(tmp_path))


async def _exercise(path):
    hass = core.HomeAssistant(str(path))
    loader.async_setup(hass)
    hass.config.skip_pip = True
    hass.config_entries = config_entries.ConfigEntries(hass, {})
    entry = config_entries.ConfigEntry(
        domain=DOMAIN,
        version=2,
        minor_version=1,
        data={LOAD: METER, INTERVAL: 3600, LOAD_METHOD: "profile"},
        options={},
        title="Battery",
        unique_id=None,
        source="user",
        discovery_keys={},
        subentries_data={},
    )
    try:
        assert await bootstrap.async_load_base_functionality(hass)
        async_initialize_recorder(hass)
        for domain in ("persistent_notification", "homeassistant", "recorder"):
            assert await setup.async_setup_component(hass, domain, {})
        await hass.async_start()
        registry = er.async_get(hass)
        registry.async_get_or_create(
            "sensor", "test", "load", suggested_object_id="household_power"
        )
        hass.states.async_set(METER, "700", {"unit_of_measurement": "W"})
        statistics.async_import_statistics(
            hass,
            {
                "statistic_id": METER,
                "unit_class": "power",
                "unit_of_measurement": "kW",
                "mean_type": StatisticMeanType.ARITHMETIC,
                "has_sum": False,
                "name": None,
                "source": "recorder",
            },
            [
                {"start": START - i * DAY, "mean": kw}
                for i, kw in [(1, 0.2), (2, 0.3), (3, 0.4), (4, -4), (0, 100)]
            ],
        )
        await get_instance(hass).async_block_till_done()
        store = Path(load_profile._store(hass, entry).path)
        with patch.object(dt_util, "now", return_value=START):
            p = LoadProfile(hass, entry)
            await p.async_load()
            p.observe(START, 700)
            assert p.estimate(START, 1, "profile")[0][START] == 300
            assert not store.exists()
            p.observe(START + HOUR, 700)
            await hass.async_block_till_done()
            payload = await hass.async_add_executor_job(store.read_text)
            assert METER not in payload and "700" in payload
        with patch.object(dt_util, "now", return_value=START + HOUR):
            # A temporary database error still leaves local measurements usable.
            p = LoadProfile(hass, entry)
            with (
                patch.object(statistics, "get_metadata", side_effect=SQLAlchemyError),
                patch.object(
                    load_profile, "async_call_later", return_value=lambda: None
                ) as retry,
            ):
                await p.async_load()
                assert retry.call_count == 1
            assert p._history == {int(START.timestamp()): 700}
            assert p._seed == {}
            await retry.call_args.args[2](START + HOUR)
            assert p._seed[int((START - DAY).timestamp())] == 200
            # A registry rename is the same meter. A different sensor is not.
            registry.async_update_entity(METER, new_entity_id="sensor.renamed")
            for meter, expected in [
                ("sensor.renamed", True),
                ("sensor.different", False),
            ]:
                changed = SimpleNamespace(
                    entry_id=entry.entry_id,
                    data={LOAD: meter},
                    async_on_unload=entry.async_on_unload,
                )
                other = LoadProfile(hass, changed)
                await other.async_load()
                assert bool(other._history) is expected
            assert not store.exists()
            with patch.object(load_profile.Store, "async_load", side_effect=OSError):
                other = LoadProfile(hass, entry)
                await other.async_load()
                other.observe(START + HOUR, 800)
                assert (
                    other.estimate(START + HOUR, 1, "profile")[0][START + HOUR] == 800
                )
            await LoadProfile.async_remove(hass, entry)
    finally:
        try:
            await entry._async_process_on_unload(hass)
        finally:
            await hass.async_stop(force=True)
