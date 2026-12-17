"""Hilfsfunktionen für Tests."""

from __future__ import annotations

from datetime import timedelta

from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant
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
