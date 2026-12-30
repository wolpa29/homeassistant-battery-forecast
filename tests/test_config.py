"""Battery Forecast configuration and source selection using local HA Core."""

import asyncio
import json
import shutil

import probatio as vol
import pytest
import test_homeassistant as ha
from homeassistant.helpers import translation

from custom_components.battery_soc_forecast.config_flow import BATTERY, SOLAR
from custom_components.battery_soc_forecast.const import (
    ADVANCED,
    CAPACITY,
    CHARGE_EFF,
    CHARGE_LIMIT,
    DISCHARGE_EFF,
    DOMAIN,
    LOAD_METHOD,
    PV,
)

COMPONENT = ha.ROOT / "custom_components" / DOMAIN


def test_capacity_required_and_load_choices():
    with pytest.raises(vol.Invalid):
        BATTERY({k: v for k, v in ha.DATA.items() if k != CAPACITY})
    defaults = SOLAR(ha.SOLAR)
    assert defaults[LOAD_METHOD] == "profile"
    assert defaults[CHARGE_EFF] == defaults[DISCHARGE_EFF] == 100
    with pytest.raises(vol.Invalid):
        SOLAR(ha.SOLAR | {LOAD_METHOD: "unknown"})
    assert (COMPONENT / "strings.json").read_bytes() == (
        COMPONENT / "translations/en.json"
    ).read_bytes()


def suggestion(form, field):
    marker = next(key for key in form["data_schema"].schema if key == field)
    return (marker.description or {}).get("suggested_value")


def test_solar_selection(tmp_path):
    shutil.copytree(COMPONENT, tmp_path / "custom_components" / DOMAIN)
    asyncio.run(ha.run(tmp_path, exercise_selection))


async def exercise_selection(hass):
    for lang in ("de", "en"):
        labels = await translation.async_get_translations(
            hass, lang, "selector", [DOMAIN]
        )
        for method in ("profile", "smoothed", "instant"):
            assert (
                f"component.{DOMAIN}.selector.{LOAD_METHOD}.options.{method}" in labels
            )
        source = json.loads((COMPONENT / "translations" / f"{lang}.json").read_text())
        assert source["title"] == "Battery Forecast"
        assert set(source["config"]["step"]["confirm_array"]["menu_options"]) == {
            "solar",
            "keep_array",
        }

    flow = hass.config_entries.flow
    for name, value, unit in (
        ("actual", 50, "%"),
        ("charge", 0, "W"),
        ("discharge", 500, "W"),
        ("load", 1000, "W"),
    ):
        hass.states.async_set(
            f"sensor.{name}", str(value), {"unit_of_measurement": unit}
        )

    def solar(name, **attrs):
        # The display unit can be kW even though the forecast is in W.
        hass.states.async_set(
            f"sensor.{name}",
            "2",
            {
                "unit_of_measurement": "kW",
                "pv_array_id": "total",
                "pv_array_count": 2,
                "forecast": [[ha.NOW.isoformat(), 2000]],
                "forecast_format": ["datetime", "pv_power_w"],
                **attrs,
            },
        )

    async def begin(entry=None):
        context = (
            {"source": "reconfigure", "entry_id": entry.entry_id}
            if entry
            else {"source": "user"}
        )
        form = await flow.async_init(DOMAIN, context=context)
        assert suggestion(form, CAPACITY) == (ha.DATA[CAPACITY] if entry else None)
        return await flow.async_configure(form["flow_id"], ha.DATA | {ADVANCED: True})

    solar("pv")
    solar("other")
    form = await begin()
    assert suggestion(form, PV) is None
    flow.async_abort(form["flow_id"])
    hass.states.async_remove("sensor.other")
    solar("roof", pv_array_id="primary", pv_array_name="Dach")
    form = await begin()
    assert suggestion(form, PV) == "sensor.pv"
    flow_id = form["flow_id"]

    for attrs in (
        {"forecast_format": ["datetime", "pv_power_kw"]},
        {"forecast": "bad"},
        {"interval_minutes": 60},
    ):
        solar("pv", **attrs)
        result = await flow.async_configure(flow_id, ha.SOLAR)
        assert result["errors"] == {PV: "invalid_curve"}

    solar("pv")
    choice = ha.SOLAR | {
        PV: "sensor.roof",
        LOAD_METHOD: "smoothed",
        CHARGE_EFF: 95,
        CHARGE_LIMIT: 1800,
    }
    menu = await flow.async_configure(flow_id, choice)
    assert menu["step_id"] == "confirm_array"
    assert menu["description_placeholders"] == {"array": "Dach"}
    same = await flow.async_configure(flow_id, {"next_step_id": "solar"})
    assert suggestion(same, LOAD_METHOD) == "smoothed"
    assert suggestion(same, PV) == "sensor.roof"

    # A sensor can disappear while the user is deciding.
    await flow.async_configure(flow_id, choice)
    hass.states.async_remove("sensor.roof")
    result = await flow.async_configure(flow_id, {"next_step_id": "keep_array"})
    assert result["errors"] == {PV: "missing_source"}
    solar("roof", pv_array_id="primary", pv_array_name="Dach")
    await flow.async_configure(flow_id, choice)
    response = await flow.async_configure(flow_id, {"next_step_id": "keep_array"})
    await hass.async_block_till_done()
    entry = response["result"]
    assert entry.title == "Battery Forecast"
    assert entry.data[PV] == "sensor.roof"
    assert entry.data[LOAD_METHOD] == "smoothed"

    # Editing an intentionally chosen array must not replace it with a site.
    form = await begin(entry)
    assert suggestion(form, PV) == "sensor.roof"
    assert suggestion(form, LOAD_METHOD) == "smoothed"
    result = await flow.async_configure(
        form["flow_id"], choice | {LOAD_METHOD: "instant"}
    )
    assert result["reason"] == "reconfigure_successful"
    await hass.async_block_till_done()
    assert entry.data[LOAD_METHOD] == "instant"
    hass.states.async_set("sensor.pv", "unavailable")
    form = await begin(entry)
    result = await flow.async_configure(form["flow_id"], ha.SOLAR)
    assert result["reason"] == "reconfigure_successful"
    await hass.async_block_till_done()
    assert entry.data[PV] == "sensor.pv"
    assert entry.data[LOAD_METHOD] == "instant"
    assert entry.data[CHARGE_EFF] == 95
    assert entry.data[CHARGE_LIMIT] == 1800
    assert await hass.config_entries.async_unload(entry.entry_id)
