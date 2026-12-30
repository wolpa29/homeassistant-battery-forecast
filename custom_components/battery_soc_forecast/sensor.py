"""One device with a live curve and small, automation-friendly sensors."""

from datetime import datetime
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import PERCENTAGE, EntityCategory, UnitOfTime
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.util import dt as dt_util

from .const import (
    DEFAULT_INTERVAL_S,
    DEFAULT_MAX_SOC,
    DEFAULT_MIN_SOC,
    DOMAIN,
    INTERVAL,
    MAX_SOC,
    MIN_SOC,
    MODES,
    SLOT_MINUTES,
)
from .coordinator import BatteryCoordinator, BatteryEntry
from .forecast import Forecast

PARALLEL_UPDATES = 0

ISSUES = [
    "ok",
    "invalid_settings",
    "invalid_measurement",
    "soc_unavailable",
    "invalid_soc",
    "power_unavailable",
    "invalid_power",
    "conflicting_power",
    "invalid_load",
    "pv_unavailable",
    "invalid_pv",
    "pv_gap",
    "pv_expired",
    "pv_partial",
    "pv_cached",
]
SENSORS = (
    SensorEntityDescription(
        key="soc",
        name=None,
        device_class=SensorDeviceClass.BATTERY,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=PERCENTAGE,
        suggested_display_precision=1,
    ),
    SensorEntityDescription(
        key="forecast_end_soc",
        translation_key="forecast_end_soc",
        native_unit_of_measurement=PERCENTAGE,
        suggested_display_precision=1,
    ),
    SensorEntityDescription(
        key="full_at",
        translation_key="full_at",
        device_class=SensorDeviceClass.TIMESTAMP,
    ),
    SensorEntityDescription(
        key="empty_at",
        translation_key="empty_at",
        device_class=SensorDeviceClass.TIMESTAMP,
    ),
    SensorEntityDescription(
        key="remaining_time",
        translation_key="remaining_time",
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.HOURS,
        suggested_display_precision=2,
    ),
    SensorEntityDescription(
        key="mode",
        translation_key="mode",
        device_class=SensorDeviceClass.ENUM,
        options=list(MODES),
    ),
    SensorEntityDescription(
        key="status",
        translation_key="status",
        device_class=SensorDeviceClass.ENUM,
        options=ISSUES,
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: BatteryEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Let CoordinatorEntity start polling only once HA adds enabled entities."""
    async_add_entities(BatterySensor(entry, description) for description in SENSORS)


def _iso(at: datetime | None) -> str | None:
    return dt_util.as_local(at).isoformat() if at else None


def _clock(at: datetime | None) -> str:
    return dt_util.as_local(at).strftime("%H:%M") if at else "N/A"


def _remaining(result: Forecast) -> float | None:
    return round(result.remaining_h, 4) if result.remaining_h is not None else None


class BatterySensor(CoordinatorEntity[BatteryCoordinator], SensorEntity):
    """Preserve historical values and keep the forecast curve live only."""

    _attr_has_entity_name = True
    _unrecorded_attributes = frozenset(
        {"forecast", "generated_at", "forecast_end", "household_w"}
    )

    def __init__(
        self, entry: BatteryEntry, description: SensorEntityDescription
    ) -> None:
        super().__init__(entry.runtime_data, context=description.key)
        self.entity_description = description
        self._attr_unique_id = f"{entry.entry_id}_{description.key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name=entry.title,
            entry_type=DeviceEntryType.SERVICE,
        )

    @property
    def available(self) -> bool:
        return super().available and (
            self.entity_description.key == "status"
            or self.coordinator.data.forecast is not None
        )

    @property
    def native_value(self) -> str | float | datetime | None:
        snapshot = self.coordinator.data
        result = snapshot.forecast
        key = self.entity_description.key
        if key == "status":
            return (
                snapshot.issue
                or snapshot.power_issue
                or (result.reason if result else None)
                or "ok"
            )
        if not result:
            return None
        match key:
            case "soc":
                return result.points[0][1]
            case "forecast_end_soc":
                return result.points[-1][1]
            case "remaining_time":
                return _remaining(result)
            case "mode":
                return result.mode
            case "full_at":
                return result.full_at
            case "empty_at":
                return result.empty_at
        return None

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        snapshot = self.coordinator.data
        result = snapshot.forecast
        if self.entity_description.key != "soc" or not result:
            return None
        settings = self.coordinator.settings
        return {
            "generated_at": _iso(result.generated_at),
            "interval_minutes": SLOT_MINUTES,
            "update_interval_seconds": settings.get(INTERVAL, DEFAULT_INTERVAL_S),
            "forecast": [[_iso(stamp), soc] for stamp, soc in result.points],
            "forecast_end": _iso(result.points[-1][0]),
            "forecast_end_soc": result.points[-1][1],
            "empty_at": _clock(result.empty_at),
            "full_at": _clock(result.full_at),
            "empty_at_iso": _iso(result.empty_at),
            "full_at_iso": _iso(result.full_at),
            "remaining_time": _remaining(result),
            "min_soc_limit": settings.get(MIN_SOC, DEFAULT_MIN_SOC),
            "max_soc_limit": settings.get(MAX_SOC, DEFAULT_MAX_SOC),
            "mode": MODES[result.mode],
            "mode_key": result.mode,
            "status": result.status,
            "reason": result.reason,
            "power_issue": snapshot.power_issue,
            "household_w": round(snapshot.household_w, 1)
            if snapshot.household_w is not None
            else None,
            "load_method": snapshot.load_method,
            "coverage_shortened": snapshot.coverage_shortened,
            "pv_condition": snapshot.pv_condition,
        }

    async def async_update(self) -> None:
        """A manual update_entity request must observe the current inputs immediately."""
        if self.enabled:
            await self.coordinator.async_refresh()
