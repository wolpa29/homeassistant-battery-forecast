"""Native configuration shared by new and existing batteries."""

from math import isfinite
from typing import Any

import probatio as vol
from homeassistant.config_entries import (
    SOURCE_RECONFIGURE,
    ConfigFlow,
    ConfigFlowResult,
)
from homeassistant.const import (
    ATTR_UNIT_OF_MEASUREMENT,
    PERCENTAGE,
    STATE_UNAVAILABLE,
    STATE_UNKNOWN,
    UnitOfEnergy,
    UnitOfPower,
    UnitOfTime,
)
from homeassistant.core import callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import selector
from homeassistant.util import dt as dt_util
from homeassistant.util.unit_conversion import PowerConverter

from .const import (
    ADVANCED,
    BASIC_SOURCES,
    CAPACITY,
    CHARGE,
    CHARGE_EFF,
    CHARGE_LIMIT,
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
    NAME,
    PV,
    SOC,
    SOLAR_SOURCES,
)
from .forecast import InvalidInput, validate_pv


def _box(
    minimum: float, maximum: float, unit: str, step: float = 1
) -> selector.NumberSelector:
    return selector.NumberSelector(
        selector.NumberSelectorConfig(
            min=minimum,
            max=maximum,
            step=step,
            unit_of_measurement=unit,
            mode=selector.NumberSelectorMode.BOX,
        )
    )


def _meter(percent: bool = False) -> selector.EntitySelector:
    return selector.EntitySelector(
        selector.EntitySelectorConfig(
            filter={
                "domain": ["sensor", "input_number", "number"],
                "unit_of_measurement": [PERCENTAGE]
                if percent
                else [
                    str(unit)
                    for unit in UnitOfPower
                    if unit in PowerConverter.VALID_UNITS
                ],
            }
        )
    )


BATTERY = vol.Schema(
    {
        vol.Required(SOC): _meter(True),
        vol.Required(CHARGE): _meter(),
        vol.Required(DISCHARGE): _meter(),
        vol.Required(CAPACITY): _box(0.1, 1000, UnitOfEnergy.KILO_WATT_HOUR, 0.1),
        vol.Required(MIN_SOC, default=DEFAULT_MIN_SOC): _box(0, 100, PERCENTAGE, 0.1),
        vol.Required(MAX_SOC, default=DEFAULT_MAX_SOC): _box(0, 100, PERCENTAGE, 0.1),
        vol.Required(HORIZON, default=DEFAULT_HORIZON_H): _box(
            1, MAX_HOURS, UnitOfTime.HOURS, 0.25
        ),
        vol.Required(INTERVAL, default=DEFAULT_INTERVAL_S): _box(
            30, 3600, UnitOfTime.SECONDS
        ),
        vol.Required(ADVANCED, default=False): selector.BooleanSelector(),
    }
)

SOLAR = vol.Schema(
    {
        vol.Required(PV): selector.EntitySelector(
            selector.EntitySelectorConfig(domain="sensor")
        ),
        vol.Required(LOAD): _meter(),
        vol.Required(LOAD_METHOD, default="profile"): selector.SelectSelector(
            selector.SelectSelectorConfig(
                options=["profile", "smoothed", "instant"],
                translation_key=LOAD_METHOD,
                mode=selector.SelectSelectorMode.DROPDOWN,
            )
        ),
        vol.Required(CHARGE_EFF, default=100): _box(1, 100, PERCENTAGE, 0.1),
        vol.Required(DISCHARGE_EFF, default=100): _box(1, 100, PERCENTAGE, 0.1),
        vol.Required(CHARGE_LIMIT, default=0): _box(0, 1_000_000, UnitOfPower.WATT),
        vol.Required(DISCHARGE_LIMIT, default=0): _box(0, 1_000_000, UnitOfPower.WATT),
    }
)


class BatteryFlow(ConfigFlow, domain=DOMAIN):
    """Configure one independent entry per physical battery SoC source."""

    VERSION = 2
    _battery: dict[str, Any]
    _pending_solar: dict[str, Any] | None = None

    @callback
    def _suggest_total(self) -> str | None:
        """Only suggest a complete site when it is unambiguous and usable."""
        totals = [
            s
            for s in self.hass.states.async_all("sensor")
            if s.attributes.get("pv_array_id") == "total"
        ]
        if len(totals) != 1:
            return None
        source = totals[0]
        if (
            source.state in (STATE_UNAVAILABLE, STATE_UNKNOWN)
            or source.attributes.get("restored")
            or self._validate_sources({PV: source.entity_id}, (PV,))
        ):
            return None
        return source.entity_id

    @callback
    def _validate_sources(
        self, data: dict[str, Any], keys: tuple[str, ...]
    ) -> dict[str, str]:
        errors = {}
        registry = er.async_get(self.hass)
        used = set()
        for key in keys:
            if key not in data:
                continue
            entity = er.async_resolve_entity_id(registry, data[key])
            if not entity or entity in used:
                errors[key] = "different_source" if entity else "missing_source"
                continue
            data[key] = entity
            used.add(entity)
            record = registry.async_get(entity)
            source = self.hass.states.get(entity)
            if (not record and source is None) or (record and record.disabled):
                errors[key] = "missing_source"
            elif record and record.platform == DOMAIN:
                errors[key] = "self_reference"
            elif key != PV:
                unit = (
                    source.attributes.get(ATTR_UNIT_OF_MEASUREMENT) if source else None
                )
                if unit is None and record:
                    unit = record.unit_of_measurement
                allowed = {PERCENTAGE} if key == SOC else PowerConverter.VALID_UNITS
                if not isinstance(unit, str) or unit not in allowed:
                    errors[key] = "percent_unit" if key == SOC else "power_unit"
            elif (
                source
                and source.state not in (STATE_UNAVAILABLE, STATE_UNKNOWN)
                and not source.attributes.get("restored")
            ):
                if "forecast" not in source.attributes:
                    errors[key] = "missing_curve"
                    continue
                try:
                    validate_pv(source.attributes, dt_util.DEFAULT_TIME_ZONE)
                except InvalidInput:
                    errors[key] = "invalid_curve"
        return errors

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        return await self._battery_step("user", user_input)

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        return await self._battery_step("reconfigure", user_input)

    async def _battery_step(
        self, step: str, data: dict[str, Any] | None
    ) -> ConfigFlowResult:
        errors = {}
        if data is not None:
            errors = self._validate_sources(data, BASIC_SOURCES)
            if not all(
                isfinite(data[key])
                for key in (CAPACITY, MIN_SOC, MAX_SOC, HORIZON, INTERVAL)
            ):
                errors["base"] = "invalid_number"
            elif data[MIN_SOC] >= data[MAX_SOC]:
                errors[MAX_SOC] = "limits"
            elif not float(data[INTERVAL]).is_integer():
                errors[INTERVAL] = "interval"
            if not errors:
                self._async_abort_entries_match({SOC: data[SOC]})
                data[INTERVAL] = int(data[INTERVAL])
                self._battery = data
                if data[ADVANCED]:
                    return await self.async_step_solar()
                return self._finish(data)
        return self._form(step, BATTERY, data, errors)

    async def async_step_solar(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        return await self._solar(user_input, check_array=True)

    async def async_step_confirm_array(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """An individual array is intentional for some batteries."""
        assert self._pending_solar is not None
        entity_id = self._pending_solar[PV]
        source = self.hass.states.get(entity_id)
        name = source.attributes.get("pv_array_name") if source else None
        return self.async_show_menu(
            step_id="confirm_array",
            menu_options=["solar", "keep_array"],
            description_placeholders={"array": str(name or entity_id)},
        )

    async def async_step_keep_array(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Validate all inputs again in case a sensor changed while the menu was open."""
        return await self._solar(self._pending_solar, check_array=False)

    async def _solar(
        self, user_input: dict[str, Any] | None, *, check_array: bool
    ) -> ConfigFlowResult:
        errors = {}
        suggestions = user_input if user_input is not None else self._pending_solar
        self._pending_solar = None
        if user_input is not None:
            data = self._battery | user_input
            errors = self._validate_sources(data, BASIC_SOURCES + SOLAR_SOURCES)
            if battery_errors := {k: errors[k] for k in BASIC_SOURCES if k in errors}:
                # Sources can be removed or disabled while this dialog is open.
                step = "reconfigure" if self.source == SOURCE_RECONFIGURE else "user"
                return self._form(step, BATTERY, self._battery, battery_errors)
            if not all(
                isfinite(data[key])
                for key in (CHARGE_EFF, DISCHARGE_EFF, CHARGE_LIMIT, DISCHARGE_LIMIT)
            ):
                errors["base"] = "invalid_number"
            if not errors:
                source = self.hass.states.get(data[PV])
                attrs = source.attributes if source else {}
                count = attrs.get("pv_array_count")
                if (
                    check_array
                    and isinstance(count, int)
                    and count > 1
                    and attrs.get("pv_array_id") not in (None, "total")
                    and (
                        self.source != SOURCE_RECONFIGURE
                        or self._get_reconfigure_entry().data.get(PV) != data[PV]
                    )
                ):
                    self._pending_solar = {**user_input, PV: data[PV]}
                    return await self.async_step_confirm_array()
                return self._finish(data)
        return self._form("solar", SOLAR, suggestions, errors)

    @callback
    def _form(
        self,
        step: str,
        schema: vol.Schema,
        data: dict[str, Any] | None,
        errors: dict[str, str],
    ) -> ConfigFlowResult:
        values = data
        if values is None and self.source == SOURCE_RECONFIGURE:
            values = {
                k: v
                for k, v in self._get_reconfigure_entry().data.items()
                if v not in (None, "")
            }
        if step == "solar":
            values = values or {}
            if not values.get(PV) and (total := self._suggest_total()):
                values = {**values, PV: total}
            # Suggested values populate the UI only. Clients can omit unchanged
            # fields, so preserve the selected method, efficiencies and caps too.
            schema = vol.Schema(
                {
                    vol.Required(key.schema, default=values[key.schema])
                    if key.default is not vol.UNDEFINED and key.schema in values
                    else key: field
                    for key, field in schema.schema.items()
                }
            )
        return self.async_show_form(
            step_id=step,
            data_schema=self.add_suggested_values_to_schema(schema, values),
            errors=errors,
            last_step=True if step == "solar" else None,
        )

    @callback
    def _finish(self, data: dict[str, Any]) -> ConfigFlowResult:
        self._async_abort_entries_match({SOC: data[SOC]})
        if self.source == SOURCE_RECONFIGURE:
            return self.async_update_reload_and_abort(
                self._get_reconfigure_entry(), data=data
            )
        title = NAME
        if self._async_current_entries():
            source = self.hass.states.get(data[SOC])
            title = f"{NAME} · {source.name if source else data[SOC]}"
        return self.async_create_entry(title=title, data=data)
