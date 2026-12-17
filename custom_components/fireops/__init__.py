"""FireOPS-Integration für Home Assistant.

Ablauf beim Start eines Config Entries:
1. Client für die Operations API anlegen, aktive Einsätze sofort abfragen.
   Schlägt das fehl, gilt der Eintrag als nicht eingerichtet:
   - Anmeldefehler -> „Erneut authentifizieren“, KEIN automatischer Neuversuch
   - sonst -> Home Assistant versucht die Einrichtung später erneut
2. Fahrzeuge abfragen. Ein Fehler hier blockiert die Einrichtung nicht;
   Fahrzeug-Geräte entstehen, sobald Daten da sind.
3. Falls ein User-API-Token eingetragen ist: Abwesenheit abfragen
   (ebenfalls nicht blockierend).
4. Plattformen laden.
"""

from __future__ import annotations

from dataclasses import dataclass

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_API_TOKEN, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import (
    config_validation as cv,
    device_registry as dr,
    entity_registry as er,
)
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.typing import ConfigType

from .api import FireOpsClient
from .const import CONF_USER_API_TOKEN, DOMAIN
from .coordinator import AbsenceCoordinator, OperationsCoordinator, UnitsCoordinator
from .services import async_setup_services

PLATFORMS: list[Platform] = [
    Platform.BINARY_SENSOR,
    Platform.DATETIME,
    Platform.DEVICE_TRACKER,
    Platform.SENSOR,
    Platform.SWITCH,
]

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


@dataclass
class FireOpsRuntimeData:
    """Alles, was ein geladener Eintrag zur Laufzeit braucht."""

    operations: OperationsCoordinator
    units: UnitsCoordinator
    absence: AbsenceCoordinator | None


type FireOpsConfigEntry = ConfigEntry[FireOpsRuntimeData]


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Aktionen (Services) einmalig registrieren – unabhängig von Einträgen."""
    async_setup_services(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: FireOpsConfigEntry) -> bool:
    """Config Entry einrichten."""
    session = async_get_clientsession(hass)

    operations_client = FireOpsClient(session, entry.data[CONF_API_TOKEN])
    operations = OperationsCoordinator(hass, entry, operations_client)
    await operations.async_config_entry_first_refresh()

    units = UnitsCoordinator(hass, entry, operations_client)
    await units.async_refresh()

    absence: AbsenceCoordinator | None = None
    if user_token := entry.data.get(CONF_USER_API_TOKEN):
        absence = AbsenceCoordinator(hass, entry, FireOpsClient(session, user_token))
        await absence.async_refresh()

    entry.runtime_data = FireOpsRuntimeData(operations, units, absence)
    _async_remove_legacy_device(hass, entry)
    _async_remove_legacy_entities(hass, entry)

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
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


def _async_remove_legacy_device(hass: HomeAssistant, entry: FireOpsConfigEntry) -> None:
    """Gerät „FireOPS“ aus Version 0.1.x entfernen.

    Seit 0.2.0 hängen die Einsatz-Entitäten am Gerät „Aktiver Einsatz“. Das
    alte Gerät hatte als Kennung nur die Entry-ID.
    """
    registry = dr.async_get(hass)
    if device := registry.async_get_device(identifiers={(DOMAIN, entry.entry_id)}):
        registry.async_update_device(device.id, remove_config_entry_id=entry.entry_id)


# Entitäten, die es in früheren Versionen gab und die ersetzt wurden.
# 0.2.0 -> 0.3.0: Binärsensor „Abwesenheit“ und Button „Abwesenheit beenden“
# sind im Schalter „Abwesenheit“ aufgegangen.
LEGACY_ENTITIES: tuple[tuple[str, str], ...] = (
    (Platform.BINARY_SENSOR, "absence_absent"),
    ("button", "absence_end_absence"),
)


def _async_remove_legacy_entities(
    hass: HomeAssistant, entry: FireOpsConfigEntry
) -> None:
    """Ersetzte Entitäten aus der Registry entfernen (sonst „nicht verfügbar“)."""
    registry = er.async_get(hass)
    for platform, key in LEGACY_ENTITIES:
        unique_id = f"{entry.entry_id}_{key}"
        if entity_id := registry.async_get_entity_id(platform, DOMAIN, unique_id):
            registry.async_remove(entity_id)
