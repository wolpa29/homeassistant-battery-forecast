"""Verify frontend registration and serving under HA Core, using loopback only."""

import asyncio
import json
import shutil
import socket
from pathlib import Path

import aiohttp
from homeassistant import auth, bootstrap, config_entries, core, loader, setup
from homeassistant.components.frontend import DATA_EXTRA_MODULE_URL

from custom_components.battery_soc_forecast.const import DOMAIN

ROOT = Path(__file__).resolve().parents[1]
COMPONENT = Path("custom_components") / DOMAIN


def test_frontend(tmp_path):
    shutil.copytree(ROOT / COMPONENT, tmp_path / COMPONENT)
    asyncio.run(serve(tmp_path))


async def serve(path):
    hass = core.HomeAssistant(str(path))
    loader.async_setup(hass)
    hass.config.skip_pip = True
    hass.config_entries = config_entries.ConfigEntries(hass, {})
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    config = {"http": {"server_host": "127.0.0.1", "server_port": port}, "frontend": {}}
    manifest = json.loads((ROOT / COMPONENT / "manifest.json").read_text())
    card = (ROOT / COMPONENT / "www/card.js").read_bytes()
    try:
        await loader.async_get_custom_components(hass)
        assert await bootstrap.async_load_base_functionality(hass)
        hass.auth = await auth.auth_manager_from_config(
            hass, [{"type": "homeassistant"}], []
        )
        for domain in (
            "persistent_notification",
            "homeassistant",
            "http",
            "frontend",
            DOMAIN,
        ):
            assert await setup.async_setup_component(hass, domain, config)
        await hass.async_start()
        await hass.async_block_till_done()
        url = f"/{DOMAIN}/card.js?v={manifest['version']}"
        assert url in hass.data[DATA_EXTRA_MODULE_URL].urls
        async with (
            aiohttp.ClientSession() as session,
            session.get(f"http://127.0.0.1:{port}" + url) as resp,
        ):
            assert resp.status == 200
            assert await resp.read() == card
    finally:
        await hass.async_stop(force=True)
