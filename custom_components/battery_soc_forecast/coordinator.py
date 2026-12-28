"""One local, bounded calculation per battery, shared across all sensors."""

import logging
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import (
    ATTR_UNIT_OF_MEASUREMENT,
    PERCENTAGE,
    STATE_UNAVAILABLE,
    STATE_UNKNOWN,
    UnitOfPower,
)
from homeassistant.core import Event, EventStateChangedData, HomeAssistant, State
from homeassistant.helpers.event import async_track_state_change_event
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from homeassistant.util import dt as dt_util
from homeassistant.util.unit_conversion import PowerConverter

from .const import (
    ADVANCED,
    BASIC_SOURCES,
    CAPACITY,
    CHARGE,
    CHARGE_EFF,
    CHARGE_LIMIT,
    DEFAULT_CAPACITY_KWH,
    DEFAULT_HORIZON_H,
    DEFAULT_INTERVAL_S,
    DEFAULT_MAX_SOC,
    DEFAULT_MIN_SOC,
    DISCHARGE,
    DISCHARGE_EFF,
    DISCHARGE_LIMIT,
    DOMAIN,
    HORIZON,
    INTERVAL,
    LOAD,
    MAX_HOURS,
    MAX_SOC,
    MIN_SOC,
    PV,
    SLOT_MINUTES,
    SOC,
    SOLAR_SOURCES,
)
from .forecast import (
    Forecast,
    InvalidInput,
    Model,
    Series,
    curve,
    number,
    simulate,
    timestamp,
)

_LOGGER = logging.getLogger(__name__)
OFFLINE = {STATE_UNKNOWN, STATE_UNAVAILABLE}


@dataclass(frozen=True, slots=True)
class Snapshot:
    """Invalid source data does not prevent setup or hide diagnostics."""

    forecast: Forecast | None
    issue: str | None = None


def build_model(settings: Mapping[str, Any]) -> Model:
    """Use the same validation for migrated entries and the UI."""
    return Model(
        capacity_kwh=settings.get(CAPACITY, DEFAULT_CAPACITY_KWH),
        minimum=settings.get(MIN_SOC, DEFAULT_MIN_SOC),
        maximum=settings.get(MAX_SOC, DEFAULT_MAX_SOC),
        hours=settings.get(HORIZON, DEFAULT_HORIZON_H),
        charge_efficiency=settings.get(CHARGE_EFF, 100),
        discharge_efficiency=settings.get(DISCHARGE_EFF, 100),
        max_charge_w=settings.get(CHARGE_LIMIT, 0),
        max_discharge_w=settings.get(DISCHARGE_LIMIT, 0),
    )


def source_ids(settings: Mapping[str, Any]) -> set[str]:
    keys = BASIC_SOURCES + (SOLAR_SOURCES if settings.get(ADVANCED) else ())
    return {settings[key] for key in keys if settings.get(key)}


def power(state: State, reason: str) -> float:
    """Use HA's power converter for W, kW and other actual power units."""
    unit = state.attributes.get(ATTR_UNIT_OF_MEASUREMENT)
    if not isinstance(unit, str) or unit not in PowerConverter.VALID_UNITS:
        raise InvalidInput(reason)
    value = PowerConverter.convert(number(state.state, reason), unit, UnitOfPower.WATT)
    return number(value, reason)


def _soc(state: State) -> float:
    if state.attributes.get(ATTR_UNIT_OF_MEASUREMENT) != PERCENTAGE:
        raise InvalidInput("invalid_soc")
    soc = number(state.state, "invalid_soc")
    if soc > 100:
        raise InvalidInput("invalid_soc")
    return soc


def _until(attrs: Mapping[str, Any], now: datetime, reason: str) -> datetime | None:
    if "valid_until" not in attrs:
        return None
    end = timestamp(attrs["valid_until"], dt_util.DEFAULT_TIME_ZONE, reason)
    if end <= now or end.minute % SLOT_MINUTES or end.second or end.microsecond:
        raise InvalidInput(reason)
    return end


class BatteryCoordinator(DataUpdateCoordinator[Snapshot]):
    """Refresh on the configured clock and promptly when sources recover."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.settings = entry.data
        super().__init__(
            hass,
            _LOGGER,
            name=DOMAIN,
            config_entry=entry,
            update_interval=timedelta(
                seconds=entry.data.get(INTERVAL, DEFAULT_INTERVAL_S)
            ),
            always_update=False,
        )

    def track_sources(self) -> None:
        """Track readiness and new forecasts, not every watt fluctuation."""
        self.config_entry.async_on_unload(
            async_track_state_change_event(
                self.hass, source_ids(self.settings), self._changed
            )
        )

    def _condition(self, state: State | None) -> str:
        """Only wake up for readiness, direction or operating limit changes."""
        if not state or state.state in OFFLINE or state.attributes.get("restored"):
            return "offline"
        try:
            if state.entity_id == self.settings.get(SOC):
                soc = _soc(state)
                if soc <= self.settings.get(MIN_SOC, DEFAULT_MIN_SOC):
                    return "empty"
                if soc >= self.settings.get(MAX_SOC, DEFAULT_MAX_SOC):
                    return "full"
                return "normal"
            return "active" if power(state, "invalid_power") else "idle"
        except InvalidInput:
            return "invalid"

    async def _changed(self, event: Event[EventStateChangedData]) -> None:
        if not any(self.async_contexts()):
            return
        old, new = event.data["old_state"], event.data["new_state"]
        if event.data["entity_id"] == self.settings.get(PV):
            if (
                old
                and new
                and old.state not in OFFLINE
                and new.state not in OFFLINE
                and all(
                    new.attributes.get(key) == old.attributes.get(key)
                    for key in (
                        "restored",
                        "generated_at",
                        "status",
                        "valid_until",
                        "expires_at",
                        "interval_minutes",
                        "forecast",
                    )
                )
            ):
                return
        elif self._condition(old) == self._condition(new):
            return
        await self.async_request_refresh()

    def _source(self, key: str, reason: str) -> State:
        entity_id = self.settings.get(key)
        state = self.hass.states.get(entity_id) if entity_id else None
        if not state or state.state in OFFLINE or state.attributes.get("restored"):
            raise InvalidInput(reason)
        return state

    def _series(self, now: datetime) -> Series:
        """Hold the current total household demand constant until the next update."""
        load = power(self._source(LOAD, "invalid_load"), "invalid_load")
        attrs = self._source(PV, "pv_unavailable").attributes
        state = attrs.get("status")
        if state not in (None, "fresh", "partial", "cached"):
            raise InvalidInput("pv_expired" if state == "expired" else "pv_unavailable")
        if attrs.get("interval_minutes", SLOT_MINUTES) != SLOT_MINUTES:
            raise InvalidInput("invalid_pv")
        zone = dt_util.DEFAULT_TIME_ZONE
        if "generated_at" in attrs:
            generated = timestamp(attrs["generated_at"], zone, "invalid_pv")
            if generated > now + timedelta(minutes=5) or generated < now - timedelta(
                hours=MAX_HOURS
            ):
                raise InvalidInput("pv_expired")
        # A long forecast can remain in state for one tick after the cache expires.
        if (
            "expires_at" in attrs
            and timestamp(attrs["expires_at"], zone, "invalid_pv") <= now
        ):
            raise InvalidInput("pv_expired")
        valid = _until(attrs, now, "pv_expired")
        pv = curve(attrs.get("forecast"), zone, "invalid_pv")
        degraded = {"cached": "pv_cached", "partial": "pv_partial"}.get(state)
        return Series(pv, load, valid_until=valid, degraded=degraded)

    async def _async_update_data(self) -> Snapshot:
        now = dt_util.now().astimezone(UTC)
        try:
            model = build_model(self.settings)
            soc = _soc(self._source(SOC, "soc_unavailable"))
            charge = power(self._source(CHARGE, "power_unavailable"), "invalid_power")
            discharge = power(
                self._source(DISCHARGE, "power_unavailable"), "invalid_power"
            )
            if charge and discharge:
                raise InvalidInput("conflicting_power")
            series = None
            fallback = None
            if self.settings.get(ADVANCED):
                try:
                    series = self._series(now)
                except InvalidInput as err:
                    fallback = str(err)
            return Snapshot(
                simulate(now, model, soc, charge - discharge, series, fallback)
            )
        except InvalidInput as err:
            return Snapshot(None, str(err))


type BatteryEntry = ConfigEntry[BatteryCoordinator]
