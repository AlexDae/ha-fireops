"""FireOPS-Integration für Home Assistant.

Ablauf beim Start eines Config Entries:
1. API-Client mit dem gespeicherten Token und der HA-HTTP-Session anlegen.
2. Coordinator anlegen und einmal sofort abfragen. Schlägt das fehl, meldet
   HA den Eintrag als „Einrichtung wird erneut versucht“ bzw. fordert bei
   Token-Problemen eine erneute Anmeldung an.
3. Plattformen (binary_sensor, sensor) laden.
"""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_API_TOKEN, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import FireOpsClient
from .coordinator import FireOpsCoordinator

PLATFORMS: list[Platform] = [Platform.BINARY_SENSOR, Platform.SENSOR]

type FireOpsConfigEntry = ConfigEntry[FireOpsCoordinator]


async def async_setup_entry(hass: HomeAssistant, entry: FireOpsConfigEntry) -> bool:
    """Config Entry einrichten."""
    client = FireOpsClient(async_get_clientsession(hass), entry.data[CONF_API_TOKEN])
    coordinator = FireOpsCoordinator(hass, entry, client)
    await coordinator.async_config_entry_first_refresh()

    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    # Bei geänderten Optionen (Abfrage-Intervall) den Eintrag neu laden.
    entry.async_on_unload(entry.add_update_listener(_async_update_listener))
    return True


async def async_unload_entry(hass: HomeAssistant, entry: FireOpsConfigEntry) -> bool:
    """Config Entry entladen."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def _async_update_listener(
    hass: HomeAssistant, entry: FireOpsConfigEntry
) -> None:
    """Nach Änderung der Optionen neu laden."""
    await hass.config_entries.async_reload(entry.entry_id)
