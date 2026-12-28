"""Serve only the bundled, read-only Lovelace card when HA has a frontend."""

from pathlib import Path

from homeassistant.components.frontend import add_extra_js_url
from homeassistant.components.http import StaticPathConfig
from homeassistant.core import HomeAssistant
from homeassistant.loader import async_get_integration
from homeassistant.setup import async_when_setup

from .const import DOMAIN


async def async_register_card(hass: HomeAssistant) -> None:
    """Load one ES module without modifying the user's Lovelace resources."""

    async def register(core: HomeAssistant, _: str) -> None:
        integration = await async_get_integration(core, DOMAIN)
        url = f"/{DOMAIN}/card.js"
        path = Path(__file__).parent / "www" / "card.js"
        await core.http.async_register_static_paths(
            [StaticPathConfig(url, str(path), False)]
        )
        add_extra_js_url(core, f"{url}?v={integration.version}")

    async_when_setup(hass, "frontend", register)
