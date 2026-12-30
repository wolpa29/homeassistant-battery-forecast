"""Small, anonymous diagnostics. No source names, readings, curves or config IDs."""

from typing import Any

from homeassistant.core import HomeAssistant

from .const import ADVANCED, DEFAULT_INTERVAL_S, INTERVAL
from .coordinator import BatteryEntry


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: BatteryEntry
) -> dict[str, Any]:
    """Describe the configured calculation and coverage without household data."""
    coordinator = entry.runtime_data
    snapshot = coordinator.data
    forecast = snapshot.forecast
    return {
        "config_version": entry.version,
        "advanced_enabled": bool(entry.data.get(ADVANCED)),
        "update_interval_seconds": entry.data.get(INTERVAL, DEFAULT_INTERVAL_S),
        "enabled_sensors": sorted(coordinator.async_contexts()),
        "mode": forecast.mode if forecast else None,
        "status": forecast.status if forecast else "unavailable",
        "reason": forecast.reason if forecast else snapshot.issue,
        "load_method": snapshot.load_method,
        "power_issue": snapshot.power_issue,
        "coverage_shortened": snapshot.coverage_shortened,
        "point_count": len(forecast.points) if forecast else 0,
    }
