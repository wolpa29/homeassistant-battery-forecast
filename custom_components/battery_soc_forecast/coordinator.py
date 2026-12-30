"""One local, bounded calculation per battery, shared across all sensors."""

import logging
from collections.abc import Mapping
from dataclasses import dataclass, replace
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
    LOAD_METHOD,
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
    number,
    simulate,
    timestamp,
    validate_pv,
)
from .load_profile import LoadProfile

_LOGGER = logging.getLogger(__name__)
OFFLINE = {STATE_UNKNOWN, STATE_UNAVAILABLE}


@dataclass(frozen=True, slots=True)
class Snapshot:
    """Invalid source data does not prevent setup or hide diagnostics."""

    forecast: Forecast | None
    issue: str | None = None
    power_issue: str | None = None
    household_w: float | None = None
    load_method: str | None = None
    coverage_shortened: bool = False
    pv_condition: str | None = None


def build_model(settings: Mapping[str, Any]) -> Model:
    """Use the same validation for migrated entries and the UI."""

    def setting(key: str, default: float) -> float:
        return number(settings.get(key, default), "invalid_settings")

    return Model(
        capacity_kwh=setting(CAPACITY, DEFAULT_CAPACITY_KWH),
        minimum=setting(MIN_SOC, DEFAULT_MIN_SOC),
        maximum=setting(MAX_SOC, DEFAULT_MAX_SOC),
        hours=setting(HORIZON, DEFAULT_HORIZON_H),
        charge_efficiency=setting(CHARGE_EFF, 100),
        discharge_efficiency=setting(DISCHARGE_EFF, 100),
        max_charge_w=setting(CHARGE_LIMIT, 0),
        max_discharge_w=setting(DISCHARGE_LIMIT, 0),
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


def _load_watts(state: State | None) -> float | None:
    """Keep outages separate from a genuine zero in the time-weighted load."""
    if not state or state.state in OFFLINE or state.attributes.get("restored"):
        return None
    try:
        return power(state, "invalid_load")
    except InvalidInput:
        return None


def _until(attrs: Mapping[str, Any], now: datetime) -> datetime | None:
    if "valid_until" not in attrs:
        return None
    end = timestamp(attrs["valid_until"], dt_util.DEFAULT_TIME_ZONE, "invalid_pv")
    if end.minute % SLOT_MINUTES or end.second or end.microsecond:
        raise InvalidInput("invalid_pv")
    if end <= now:
        raise InvalidInput("pv_expired")
    return end


class BatteryCoordinator(DataUpdateCoordinator[Snapshot]):
    """Refresh on the configured clock and promptly when sources recover."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.settings = entry.data
        self._empty_since: datetime | None = None
        self._full_since: datetime | None = None
        self.profile = LoadProfile(hass, entry) if self.settings.get(ADVANCED) else None
        self.model = None
        interval = DEFAULT_INTERVAL_S
        try:
            seconds = number(
                self.settings.get(INTERVAL, DEFAULT_INTERVAL_S), "invalid_settings"
            )
            if not seconds.is_integer() or not 30 <= seconds <= 3600:
                raise InvalidInput("invalid_settings")
            interval = int(seconds)
            self.model = build_model(self.settings)
        except InvalidInput:
            # Even a corrupted legacy entry must expose its diagnostic sensor.
            pass
        super().__init__(
            hass,
            _LOGGER,
            name=DOMAIN,
            config_entry=entry,
            update_interval=timedelta(seconds=interval),
            always_update=False,
        )

    async def _async_setup(self) -> None:
        if self.profile and self.model:
            await self.profile.async_load()

    def track_sources(self) -> None:
        """Track readings independently of the forecast refresh rate."""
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
                if not self.model:
                    return "invalid"
                if soc <= self.model.minimum:
                    return "empty"
                if soc >= self.model.maximum:
                    return "full"
                return "normal"
            return "active" if power(state, "invalid_power") else "idle"
        except InvalidInput:
            return "invalid"

    async def _changed(self, event: Event[EventStateChangedData]) -> None:
        if not any(self.async_contexts()):
            return
        old, new = event.data["old_state"], event.data["new_state"]
        if self.profile and event.data["entity_id"] == self.settings.get(LOAD):
            # A brief change between polls must contribute its actual duration.
            # Only availability and idle/active transitions need a new forecast.
            before, after = _load_watts(old), _load_watts(new)
            if self.settings.get(LOAD_METHOD) != "instant":
                self.profile.observe(dt_util.now(), after)
            if (before is None) == (after is None) and bool(before) == bool(after):
                return
        elif event.data["entity_id"] == self.settings.get(PV):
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
                        "forecast_format",
                        "unit_of_measurement",
                        "forecast",
                    )
                )
            ):
                return
        elif self._condition(old) == self._condition(new):
            # Also wake up once the measured SoC has moved a whole percentage
            # point from the last calculation, including many small changes.
            if (
                event.data["entity_id"] != self.settings.get(SOC)
                or not new
                or not self.data.forecast
            ):
                return
            try:
                if abs(_soc(new) - self.data.forecast.points[0][1]) < 1:
                    return
            except InvalidInput:
                return
        await self.async_request_refresh()

    def _source(self, key: str, reason: str) -> State:
        entity_id = self.settings.get(key)
        state = self.hass.states.get(entity_id) if entity_id else None
        if not state or state.state in OFFLINE or state.attributes.get("restored"):
            raise InvalidInput(reason)
        return state

    def _series(self, now: datetime, model: Model) -> Series:
        """Learn the load independently of the availability of the PV feed."""
        assert self.profile is not None
        meter = self.settings.get(LOAD)
        load = _load_watts(self.hass.states.get(meter) if meter else None)
        self.profile.observe(now, load)
        if load is None:
            raise InvalidInput("invalid_load")
        attrs = self._source(PV, "pv_unavailable").attributes
        state = attrs.get("status")
        if state not in (None, "fresh", "partial", "cached"):
            raise InvalidInput("pv_expired" if state == "expired" else "pv_unavailable")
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
        valid = _until(attrs, now)
        pv = validate_pv(attrs, zone)
        current = now.replace(
            minute=now.minute // SLOT_MINUTES * SLOT_MINUTES, second=0, microsecond=0
        )
        if current not in pv:
            raise InvalidInput("pv_gap")
        loads, method = self.profile.estimate(
            now, model.hours, self.settings.get(LOAD_METHOD, "profile")
        )
        degraded = {"cached": "pv_cached", "partial": "pv_partial"}.get(state)
        return Series(
            pv,
            loads.get(current, load),
            valid_until=valid,
            degraded=degraded,
            load_by_slot=loads,
            load_method=method,
        )

    def _measured_power(self) -> float:
        charge = power(self._source(CHARGE, "power_unavailable"), "invalid_power")
        discharge = power(self._source(DISCHARGE, "power_unavailable"), "invalid_power")
        if charge and discharge:
            raise InvalidInput("conflicting_power")
        return charge - discharge

    def _record_limits(self, now: datetime, soc: float, model: Model) -> None:
        """Latch first observation, never backdate it to a predicted crossing."""
        self._empty_since = (self._empty_since or now) if soc <= model.minimum else None
        self._full_since = (self._full_since or now) if soc >= model.maximum else None

    async def _async_update_data(self) -> Snapshot:
        now = dt_util.now().astimezone(UTC)
        if not (model := self.model):
            return Snapshot(None, "invalid_settings")
        try:
            soc = _soc(self._source(SOC, "soc_unavailable"))
        except InvalidInput as err:
            self._empty_since = self._full_since = None
            return Snapshot(None, str(err))
        self._record_limits(now, soc, model)
        series = None
        fallback = None
        if self.profile:
            try:
                series = self._series(now, model)
            except InvalidInput as err:
                fallback = str(err)

        power_issue = None
        try:
            measured = self._measured_power()
        except InvalidInput as err:
            if not series:
                return Snapshot(None, str(err))
            # The PV balance uses home load and production. Invalid battery
            # readings are advisory here, but preclude any linear fallback.
            measured, power_issue = None, str(err)

        try:
            result = simulate(now, model, soc, measured, series, fallback)
        except InvalidInput as err:
            return Snapshot(None, power_issue or str(err))
        if self._empty_since and result.empty_at == now:
            result = replace(result, empty_at=self._empty_since)
        if self._full_since and result.full_at == now:
            result = replace(result, full_at=self._full_since)
        if power_issue and result.status == "ok":
            result = replace(result, status="partial", reason=power_issue)
        return Snapshot(
            result,
            power_issue=power_issue,
            household_w=series.household_w if series else None,
            load_method=series.load_method if series else None,
            coverage_shortened=result.reason == "pv_gap" and series is not None,
            pv_condition=series.degraded if series else None,
        )


type BatteryEntry = ConfigEntry[BatteryCoordinator]
