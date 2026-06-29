"""Battery SoC Forecast integration."""

import asyncio

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er

PLATFORMS = ["sensor"]


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up Battery SoC Forecast from a config entry."""
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    # Trigger initial sensor update after setup completes
    hass.async_create_task(async_trigger_sensor_update(hass, entry))
    return True


async def async_trigger_sensor_update(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Trigger an immediate sensor update after a short delay."""
    # Wait for the sensor to be fully initialized
    await asyncio.sleep(0.5)

    # Resolve the entities that belong to this config entry instead of relying
    # on a hardcoded entity_id (which breaks with multiple instances or renames).
    ent_reg = er.async_get(hass)
    entity_ids = [
        e.entity_id
        for e in er.async_entries_for_config_entry(ent_reg, entry.entry_id)
    ]
    if entity_ids:
        await hass.services.async_call(
            "homeassistant",
            "update_entity",
            {"entity_id": entity_ids},
            blocking=True,
        )


async def async_reload_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Reload the config entry."""
    await async_unload_entry(hass, entry)
    await async_setup_entry(hass, entry)


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
