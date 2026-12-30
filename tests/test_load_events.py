"""Record intervening changes without simulating the battery at meter frequency."""

import asyncio
import shutil
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import patch

import test_homeassistant as ha
from homeassistant.util import dt as dt_util

from custom_components.battery_soc_forecast.const import DOMAIN, INTERVAL, LOAD
from custom_components.battery_soc_forecast.load_profile import LoadProfile


def test_between_polls(tmp_path):
    shutil.copytree(
        ha.ROOT / "custom_components" / DOMAIN, tmp_path / "custom_components" / DOMAIN
    )
    asyncio.run(ha.run(tmp_path, _pulse))


async def _pulse(hass):
    for name, value, unit in (
        ("actual", 50, "%"),
        ("charge", 0, "W"),
        ("discharge", 500, "W"),
        ("load", 4000, "W"),
    ):
        hass.states.async_set(
            f"sensor.{name}", str(value), {"unit_of_measurement": unit}
        )
    rows = [[(ha.NOW + timedelta(minutes=i * 15)).isoformat(), 0] for i in range(100)]
    hass.states.async_set(
        "sensor.pv", "0", {"unit_of_measurement": "W", "forecast": rows}
    )
    flow = hass.config_entries.flow
    form = await flow.async_init(DOMAIN, context={"source": "user"})
    await flow.async_configure(
        form["flow_id"], ha.DATA | {"use_advanced_mode": True, INTERVAL: 3600}
    )
    entry = (await flow.async_configure(form["flow_id"], ha.SOLAR))["result"]
    await hass.async_block_till_done()
    coordinator = entry.runtime_data
    assert coordinator.data.household_w == 4000
    with patch.object(coordinator, "async_request_refresh") as refresh:
        dt_util.now.return_value = ha.NOW + timedelta(minutes=3)
        hass.states.async_set("sensor.load", "0.5", {"unit_of_measurement": "kW"})
        await hass.async_block_till_done()
        refresh.assert_not_called()
    dt_util.now.return_value = ha.NOW + timedelta(hours=1)
    await coordinator.async_refresh()
    assert coordinator.profile._history[int(ha.NOW.timestamp())] == 675
    assert coordinator.data.household_w == 500
    assert coordinator.data.forecast.remaining_h == 8
    assert await hass.config_entries.async_unload(entry.entry_id)


def test_fast_meter_keeps_an_hour_without_crossing_gaps():
    profile = LoadProfile(None, SimpleNamespace(data={LOAD: "sensor.load"}))
    for tick in range(7201):
        profile.observe(ha.NOW + timedelta(seconds=tick / 2), 500 if tick % 2 else 1000)
    assert len(profile._recent) < 2048
    assert profile._history[int(ha.NOW.timestamp())] == 750
    assert profile._recent[0][0] == ha.NOW.timestamp()
    end = ha.NOW + timedelta(hours=1)
    profile.observe(end + timedelta(seconds=1), None)
    profile.observe(end + timedelta(seconds=2), 500)
    profile.observe(end + timedelta(seconds=3), 500)
    assert profile._recent[-1][0] == profile._recent[-2][1] + 1
