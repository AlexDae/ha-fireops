"""Hilfsfunktionen für Tests."""

from __future__ import annotations

from datetime import timedelta

from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker


async def setup_entry(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    """Eintrag mit deutscher Sprache einrichten und Hintergrund-Abfragen abwarten."""
    hass.config.language = "de"
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)


async def tick(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, seconds: float
) -> None:
    """Zeit vorspulen und fällige Abfragen ausführen."""
    freezer.tick(timedelta(seconds=seconds))
    async_fire_time_changed(hass)
    await hass.async_block_till_done(wait_background_tasks=True)


def calls(aioclient_mock: AiohttpClientMocker, url: str, method: str = "GET") -> list:
    """Alle Anfragen an `url` mit `method`."""
    return [c for c in aioclient_mock.mock_calls if c[0] == method and str(c[1]) == url]


def device_by_identifier(
    hass: HomeAssistant, entry: MockConfigEntry, identifier: tuple[str, str]
) -> dr.DeviceEntry | None:
    """Gerät eines Eintrags anhand einer Kennung finden.

    Ersatz für `async_get_device`, das seit HA 2026.10 veraltet ist.
    """
    registry = dr.async_get(hass)
    for device in dr.async_entries_for_config_entry(registry, entry.entry_id):
        if identifier in device.identifiers:
            return device
    return None
