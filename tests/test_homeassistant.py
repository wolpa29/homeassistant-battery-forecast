"""Exercise the actual HA Core flow, registry, coordinator and state machine offline."""

import asyncio
import json
import shutil
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from homeassistant import bootstrap, config_entries, core, loader, setup
from homeassistant.components.recorder.db_schema import StateAttributes
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import translation
from homeassistant.util import dt as dt_util

from custom_components.battery_soc_forecast.const import DOMAIN
from custom_components.battery_soc_forecast.diagnostics import (
    async_get_config_entry_diagnostics,
)
from custom_components.battery_soc_forecast.sensor import ISSUES

ROOT = Path(__file__).resolve().parents[1]
MAIN = "sensor.battery_forecast"
NOW = datetime(2026, 6, 1, 10, tzinfo=UTC)
DATA = {
    "battery_soc_entity": "sensor.actual",
    "charge_w_entity": "sensor.charge",
    "discharge_w_entity": "sensor.discharge",
    "battery_max_kwh": 10.0,
    "max_forecast_h": 24,
    "min_soc": 10.0,
    "max_soc": 100.0,
    "update_interval": 300,
    "use_advanced_mode": False,
}
SOLAR = {"pv_forecast_entity": "sensor.pv", "load_entity": "sensor.load"}


def test_core_lifecycle(tmp_path):
    shutil.copytree(
        ROOT / "custom_components" / DOMAIN, tmp_path / "custom_components" / DOMAIN
    )
    asyncio.run(run(tmp_path))


async def run(path, scenario=None):
    hass = core.HomeAssistant(str(path))
    loader.async_setup(hass)
    hass.config.skip_pip = True
    hass.config_entries = config_entries.ConfigEntries(hass, {})
    try:
        await loader.async_get_custom_components(hass)
        assert await bootstrap.async_load_base_functionality(hass)
        for domain in ("persistent_notification", "homeassistant", "sensor"):
            assert await setup.async_setup_component(hass, domain, {})
        await hass.config.async_set_time_zone("Europe/Vienna")
        await hass.async_start()
        with patch.object(dt_util, "now", return_value=NOW):
            await (scenario or exercise)(hass)
    finally:
        await hass.async_stop(force=True)


async def exercise(hass):
    for lang in ("de", "en"):
        labels = await translation.async_get_translations(
            hass, lang, "config", [DOMAIN]
        )
        assert f"component.{DOMAIN}.config.step.solar.data.load_entity" in labels
        source = json.loads(
            (
                ROOT / "custom_components" / DOMAIN / "translations" / f"{lang}.json"
            ).read_text()
        )
        assert set(source["entity"]["sensor"]["status"]["state"]) == set(ISSUES)

    registry = er.async_get(hass)
    registry.async_get_or_create(
        "sensor", "test", "charge", suggested_object_id="charge"
    )
    for entity, value, unit in (
        ("actual", 50, "%"),
        ("second", 60, "%"),
        ("charge", 0, "W"),
        ("discharge", 1, "kW"),
        ("load", 3, "kW"),
        ("energy", 5, "kWh"),
    ):
        hass.states.async_set(
            f"sensor.{entity}", str(value), {"unit_of_measurement": unit}
        )

    async def begin(entry=None):
        context = (
            {"source": "reconfigure", "entry_id": entry.entry_id}
            if entry
            else {"source": "user"}
        )
        flow = await hass.config_entries.flow.async_init(DOMAIN, context=context)
        assert flow["type"] == "form"
        return flow["flow_id"]

    async def submit(flow_id, inputs):
        response = await hass.config_entries.flow.async_configure(flow_id, inputs)
        await hass.async_block_till_done()
        return response

    def state():
        return hass.states.get(MAIN)

    async def update():
        await hass.services.async_call(
            "homeassistant", "update_entity", {"entity_id": MAIN}, blocking=True
        )
        return state().attributes

    flow = await begin()
    assert (await submit(flow, DATA | {"max_soc": 5}))["errors"]["max_soc"] == "limits"
    assert (await submit(flow, DATA | {"charge_w_entity": "sensor.energy"}))["errors"][
        "charge_w_entity"
    ] == "power_unit"
    assert (await submit(flow, DATA | {"discharge_w_entity": "sensor.charge"}))[
        "errors"
    ]["discharge_w_entity"] == "different_source"
    entry = (await submit(flow, DATA))["result"]
    assert entry.version == 2 and entry.state == config_entries.ConfigEntryState.LOADED
    assert state().state == "50.0"
    assert len(state().attributes["forecast"]) == 17
    assert state().attributes["interval_minutes"] == 15
    assert state().attributes["empty_at"] == "16:00"
    assert state().attributes["empty_at_iso"] == "2026-06-01T16:00:00+02:00"
    assert len(er.async_entries_for_config_entry(registry, entry.entry_id)) == 7
    assert registry.async_get(MAIN).unique_id == f"{entry.entry_id}_soc"
    assert (await submit(await begin(), DATA))["reason"] == "already_configured"
    assert await hass.config_entries.async_reload(entry.entry_id)
    hass.states.async_set("sensor.discharge", "1", {"unit_of_measurement": "W"})
    assert len((await update())["forecast"]) == 97
    stored = StateAttributes.shared_attrs_bytes_from_event(
        SimpleNamespace(data={"new_state": state()}), None
    )
    assert b'"forecast":' not in stored and b'"mode_key":' in stored
    hass.states.async_set("sensor.discharge", "1000", {"unit_of_measurement": "W"})
    hass.states.async_set("sensor.actual", "unavailable", {"unit_of_measurement": "%"})
    await hass.async_block_till_done()
    assert state().state == "unavailable"
    diagnostics = await async_get_config_entry_diagnostics(hass, entry)
    assert diagnostics["status"] == "unavailable"
    assert diagnostics["reason"] == "soc_unavailable"
    assert "sensor." not in json.dumps(diagnostics)
    hass.states.async_set("sensor.actual", "50", {"unit_of_measurement": "%"})
    await update()
    assert state().state == "50.0"

    def pv(values, status="fresh"):
        rows = [
            [(NOW + timedelta(minutes=15 * i)).isoformat(), x]
            for i, x in enumerate(values)
        ]
        hass.states.async_set(
            "sensor.pv",
            "2000",
            {
                "unit_of_measurement": "W",
                "generated_at": NOW.isoformat(),
                "status": status,
                "forecast": rows,
                "interval_minutes": 15,
                "valid_until": (NOW + timedelta(hours=1)).isoformat(),
            },
        )

    pv([2000] * 4)
    flow = await begin(entry)
    assert (
        await submit(flow, DATA | {"use_advanced_mode": True, "max_forecast_h": 1})
    )["step_id"] == "solar"
    assert (await submit(flow, SOLAR))["reason"] == "reconfigure_successful"
    attrs = await update()
    assert attrs["mode_key"] == "advanced"
    assert attrs["forecast_end_soc"] == 40
    assert attrs["status"] == "ok"
    hass.states.async_set("sensor.load", "unavailable", {"unit_of_measurement": "W"})
    attrs = await update()
    assert attrs["status"] == "linear_fallback"
    assert attrs["reason"] == "invalid_load" and attrs["forecast_end_soc"] == 40
    hass.states.async_set("sensor.load", "0", {"unit_of_measurement": "W"})
    pv([4000, 0, 0, 0])
    assert (await update())["forecast_end_soc"] == 60
    pv([0, 4000])
    attrs = await update()
    assert attrs["status"] == "partial" and attrs["forecast_end_soc"] == 60
    pv([4000, "bad"])
    assert (await update())["reason"] == "invalid_pv"
    pv([2000] * 4)
    hass.states.async_set(
        "sensor.pv",
        "2000",
        {**hass.states.get("sensor.pv").attributes, "expires_at": NOW.isoformat()},
    )
    assert (await update())["reason"] == "pv_expired"
    pv([0] * 4, "expired")
    assert (await update())["reason"] == "pv_expired"

    pv([2000] * 4)
    # Upgrading an early schema-v2 setup cleans obsolete inputs in place.
    saved = dict(entry.data)
    legacy = {"planned_load_entity": "sensor.retired"}
    hass.config_entries.async_update_entry(entry, data=saved | legacy, options=legacy)
    assert await hass.config_entries.async_reload(entry.entry_id)
    assert entry.version == 2 and entry.data == saved and not entry.options
    assert (await update())["forecast_end_soc"] == 70
    hass.states.async_set("sensor.load", "1500", {"unit_of_measurement": "W"})
    assert (await update())["forecast_end_soc"] == 55
    hass.states.async_set("sensor.load", "2500", {"unit_of_measurement": "W"})
    assert (await update())["forecast_end_soc"] == 45

    await submit(await begin(entry), DATA | {"battery_soc_entity": "sensor.second"})
    assert state().state == "60.0" and not hass.states.get(MAIN + "_2")
    registry.async_update_entity("sensor.charge", new_entity_id="sensor.renamed")
    await hass.async_block_till_done()
    assert entry.data["charge_w_entity"] == "sensor.renamed"
    await hass.config_entries.async_unload(entry.entry_id)
    registry.async_update_entity(MAIN, disabled_by=er.RegistryEntryDisabler.USER)
    assert await hass.config_entries.async_setup(entry.entry_id)
    assert not state()
    old = entry.runtime_data
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert list(old.async_contexts()) == []
    assert await hass.config_entries.async_remove(entry.entry_id)
    await migration_for_existing_configuration(hass, registry)


async def migration_for_existing_configuration(hass, registry):
    entry = config_entries.ConfigEntry(
        domain=DOMAIN,
        version=1,
        minor_version=1,
        data=DATA,
        options={},
        title="Our battery",
        unique_id=None,
        source="user",
        disabled_by=config_entries.ConfigEntryDisabler.USER,
        discovery_keys={},
        subentries_data=[],
    )
    await hass.config_entries.async_add(entry)
    registry.async_get_or_create(
        "sensor",
        DOMAIN,
        "sensor.actual_forecast",
        suggested_object_id="legacy",
        config_entry=entry,
    )
    assert await hass.config_entries.async_set_disabled_by(entry.entry_id, None)
    await hass.async_block_till_done()
    assert entry.version == 2
    assert entry.title == "Our battery"
    assert registry.async_get("sensor.legacy").unique_id == f"{entry.entry_id}_soc"
    assert await hass.config_entries.async_unload(entry.entry_id)


def test_upgrade_with_solar_and_monitoring(tmp_path):
    """Start from existing sensor IDs, including a user-renamed timestamp."""
    shutil.copytree(
        ROOT / "custom_components" / DOMAIN, tmp_path / "custom_components" / DOMAIN
    )
    asyncio.run(run(tmp_path, solar_upgrade))


async def solar_upgrade(hass):
    original = "sensor.battery_soc_forecast"

    def set_value(key, value, unit="W", **attrs):
        hass.states.async_set(
            f"sensor.{key}", str(value), {"unit_of_measurement": unit, **attrs}
        )

    def solar(n=4, status="fresh", **changes):
        rows = [[(NOW + i * timedelta(minutes=15)).isoformat(), 0] for i in range(n)]
        attrs = {
            "forecast": rows,
            "status": status,
            "forecast_format": ["datetime", "pv_power_w"],
        }
        set_value("pv", 0, "kW", **(attrs | changes))

    set_value("actual", 11, "%")
    set_value("charge", 1)
    set_value("discharge", 4000)
    set_value("load", 4000)
    solar()
    entry = config_entries.ConfigEntry(
        domain=DOMAIN,
        version=2,
        minor_version=1,
        data=DATA | SOLAR | {"use_advanced_mode": True, "max_forecast_h": 1},
        options={},
        title="Battery SoC Forecast",
        unique_id=None,
        source="user",
        disabled_by=config_entries.ConfigEntryDisabler.USER,
        discovery_keys={},
        subentries_data={},
    )
    await hass.config_entries.async_add(entry)
    registry = er.async_get(hass)
    ids = {}
    for key in [
        "soc",
        "full_at",
        "empty_at",
        "mode",
        "status",
        "remaining_time",
        "forecast_end_soc",
    ]:
        name = {"soc": "battery_soc_forecast", "empty_at": "meine_reserve"}.get(
            key, "old_" + key
        )
        ids[key] = registry.async_get_or_create(
            "sensor",
            DOMAIN,
            f"{entry.entry_id}_{key}",
            suggested_object_id=name,
            config_entry=entry,
        ).entity_id
    assert await hass.config_entries.async_set_disabled_by(entry.entry_id, None)
    await hass.async_block_till_done()
    assert ids["soc"] == original and not hass.states.get(MAIN)
    assert entry.title == "Battery Forecast"
    assert len(er.async_entries_for_config_entry(registry, entry.entry_id)) == 7

    def tick(minutes):
        # The state-change callback may run as soon as the source is set.
        dt_util.now.return_value = NOW + timedelta(minutes=minutes)

    async def read():
        await hass.services.async_call(
            "homeassistant", "update_entity", {"entity_id": original}, blocking=True
        )
        return hass.states.get(original).attributes

    attrs = await read()
    assert attrs["mode_key"] == "advanced" and attrs["load_method"] == "instant"
    assert attrs["household_w"] == 4000 and attrs["power_issue"] == "conflicting_power"
    assert attrs["empty_at_iso"] == "2026-06-01T12:01:30+02:00"
    assert attrs["forecast"][1] == [attrs["empty_at_iso"], 10.0]
    assert hass.states.get(ids["status"]).state == "conflicting_power"
    assert attrs["status"] == "partial" and not attrs["coverage_shortened"]
    set_value("charge", 0)
    set_value("discharge", "unavailable")
    attrs = await read()
    assert (
        attrs["mode_key"] == "advanced" and attrs["power_issue"] == "power_unavailable"
    )
    set_value("load", "unavailable")
    await read()
    assert hass.states.get(original).state == "unavailable"
    assert hass.states.get(ids["status"]).state == "power_unavailable"
    set_value("load", 4000)
    solar(n=0)
    await read()
    assert hass.states.get(original).state == "unavailable"
    set_value("discharge", 4000)
    assert (await read())["status"] == "linear_fallback"
    solar(forecast_format=["datetime", "pv_power_kw"])
    assert (await read())["reason"] == "invalid_pv"
    solar(valid_until=None)
    assert (await read())["reason"] == "invalid_pv"
    solar(status="cached")
    attrs = await read()
    assert attrs["reason"] == "pv_cached" and not attrs["coverage_shortened"]
    solar(2, "cached")
    attrs = await read()
    assert attrs["coverage_shortened"] and attrs["pv_condition"] == "pv_cached"
    assert attrs["reason"] == "pv_gap"
    solar(8)
    set_value("actual", 10, "%")
    stamp = (await read())["empty_at_iso"]
    assert stamp == "2026-06-01T12:00:00+02:00"
    for m in (5, 10):
        tick(m)
        attrs = await read()
        assert attrs["empty_at_iso"] == stamp and attrs["remaining_time"] == 0
        assert hass.states.get(ids["empty_at"]).state == NOW.isoformat()
    tick(11)
    set_value("actual", 15, "%")
    assert (await read())["empty_at_iso"] != stamp
    tick(12)
    set_value("actual", 10, "%")
    assert (await read())["empty_at_iso"] == "2026-06-01T12:12:00+02:00"
    tick(13)
    set_value("actual", 100, "%")
    set_value("load", 0)
    full = (await read())["full_at_iso"]
    assert full == "2026-06-01T12:13:00+02:00"
    tick(14)
    assert (await read())["full_at_iso"] == full
    await hass.async_block_till_done()
    assert await hass.config_entries.async_reload(entry.entry_id)
    for k, id_ in ids.items():
        assert registry.async_get(id_).unique_id == f"{entry.entry_id}_{k}"
    for field in ("battery_max_kwh", "update_interval"):
        current = entry.data
        hass.config_entries.async_update_entry(
            entry, data=dict(current) | {field: None}
        )
        assert await hass.config_entries.async_reload(entry.entry_id)
        assert hass.states.get(ids["status"]).state == "invalid_settings"
        hass.config_entries.async_update_entry(entry, data=current)
    assert await hass.config_entries.async_remove(entry.entry_id)
