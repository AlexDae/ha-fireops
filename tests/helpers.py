"""Hilfsfunktionen für Tests."""

from __future__ import annotations

from datetime import timedelta

from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)


async def setup_entry(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    """Eintrag mit deutscher Sprache einrichten (Entitäts-IDs auf Deutsch)."""
    hass.config.language = "de"
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


async def tick(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, seconds: float
) -> None:
    """Zeit vorspulen und fällige Abfragen ausführen."""
    freezer.tick(timedelta(seconds=seconds))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
