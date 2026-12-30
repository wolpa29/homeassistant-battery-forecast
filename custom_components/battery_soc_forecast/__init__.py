"""Battery Forecast."""

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.event import async_track_entity_registry_updated_event
from homeassistant.helpers.typing import ConfigType

from .const import BASIC_SOURCES, DOMAIN, NAME, PLATFORMS, SOC, SOLAR_SOURCES
from .coordinator import BatteryCoordinator, BatteryEntry, source_ids
from .frontend import async_register_card
from .load_profile import LoadProfile

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register the read-only dashboard card once for this integration."""
    await async_register_card(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: BatteryEntry) -> bool:
    """Share one calculation across all enabled entity listeners."""
    # Clear the obsolete optional source even if the entry already uses schema v2.
    # Drop it once on setup, without another migration or changing any source IDs.
    legacy = "planned_load_entity"
    # Only update the exact former factory title. Registry keys, names set
    # by the user and sensor IDs are independent of this display change.
    title = NAME if entry.title == "Battery SoC Forecast" else entry.title
    if title != entry.title or legacy in entry.data or legacy in entry.options:
        hass.config_entries.async_update_entry(
            entry,
            title=title,
            data={k: v for k, v in entry.data.items() if k != legacy},
            options={k: v for k, v in entry.options.items() if k != legacy},
        )

    @callback
    def source_renamed(event: Event[er.EventEntityRegistryUpdatedData]) -> None:
        if not (old := event.data.get("old_entity_id")):
            return
        data = dict(entry.data)
        for key in BASIC_SOURCES + SOLAR_SOURCES:
            if data.get(key) == old:
                data[key] = event.data["entity_id"]
        if hass.config_entries.async_update_entry(entry, data=data):
            hass.config_entries.async_schedule_reload(entry.entry_id)

    entry.async_on_unload(
        async_track_entity_registry_updated_event(
            hass, source_ids(entry.data), source_renamed
        )
    )
    entry.runtime_data = coordinator = BatteryCoordinator(hass, entry)
    await coordinator.async_config_entry_first_refresh()
    coordinator.track_sources()
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: BatteryEntry) -> bool:
    """HA removes coordinator listeners and subscriptions with their owner."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_migrate_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Preserve the registry ID, name, history and disabled state of the old sensor."""
    if entry.version > 2:
        return False
    if entry.version == 1:
        old = f"{entry.data.get(SOC)}_forecast"

        @callback
        def migrate(record: er.RegistryEntry) -> dict[str, str] | None:
            if (
                record.domain == "sensor"
                and record.platform == DOMAIN
                and record.unique_id == old
            ):
                return {"new_unique_id": f"{entry.entry_id}_soc"}
            return None

        await er.async_migrate_entries(hass, entry.entry_id, migrate)
        hass.config_entries.async_update_entry(entry, version=2, minor_version=1)
    return True


async def async_remove_entry(hass: HomeAssistant, entry: BatteryEntry) -> None:
    """Forget local consumption history when the user removes a battery."""
    await LoadProfile.async_remove(hass, entry)
