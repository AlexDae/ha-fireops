"""FireOPS-Integration für Home Assistant.

Ein Token, bis zu vier Datenquellen (siehe coordinator.py). Ablauf beim Start:

1. Aktive und letzte Einsätze sofort abfragen. Schlägt das fehl, gilt der
   Eintrag als nicht eingerichtet:
   - Anmeldefehler -> „Erneut authentifizieren“, KEIN automatischer Neuversuch
   - sonst -> Home Assistant versucht die Einrichtung später erneut
2. Abwesenheit abfragen (schnell). Fehlt `absence:manage`, wird das Gerät
   „Abwesenheit“ nicht angelegt.
3. Plattformen laden.
4. ÖÖLFV-Einsätze und Fahrzeuge im Hintergrund holen – die ÖÖLFV-API ist
   langsam, die Einrichtung wartet nicht darauf. Fahrzeug-Geräte entstehen,
   sobald Daten da sind.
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
from .const import DOMAIN, LEGACY_CONF_USER_API_TOKEN, LOGGER
from .coordinator import (
    AbsenceCoordinator,
    ExportEventsCoordinator,
    OperationsCoordinator,
    UnitsCoordinator,
    delete_permission_issues,
    forget_units_memory,
)
from .services import async_setup_services

PLATFORMS: list[Platform] = [
    Platform.BINARY_SENSOR,
    Platform.DATETIME,
    Platform.DEVICE_TRACKER,
    Platform.GEO_LOCATION,
    Platform.SENSOR,
    Platform.SWITCH,
]

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


@dataclass
class FireOpsRuntimeData:
    """Alles, was ein geladener Eintrag zur Laufzeit braucht."""

    operations: OperationsCoordinator
    export_events: ExportEventsCoordinator
    units: UnitsCoordinator
    absence: AbsenceCoordinator | None


type FireOpsConfigEntry = ConfigEntry[FireOpsRuntimeData]


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Aktionen (Services) einmalig registrieren – unabhängig von Einträgen."""
    async_setup_services(hass)
    return True


async def async_migrate_entry(hass: HomeAssistant, entry: FireOpsConfigEntry) -> bool:
    """Ältere Einträge auf das aktuelle Format bringen.

    Version 1 -> 2 (0.4.0): Es gibt nur noch einen Token. Ein zweiter
    „User-API-Token“ aus 0.2/0.3 wird verworfen; fehlt dem verbleibenden
    Token `absence:manage`, erscheint ein Reparatur-Hinweis.
    """
    if entry.version == 1:
        data = {CONF_API_TOKEN: entry.data[CONF_API_TOKEN]}
        if entry.data.get(LEGACY_CONF_USER_API_TOKEN):
            LOGGER.info(
                "FireOPS 0.4.0: Der zweite Token (User API) wird nicht mehr genutzt"
            )
        hass.config_entries.async_update_entry(entry, data=data, version=2)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: FireOpsConfigEntry) -> bool:
    """Config Entry einrichten."""
    client = FireOpsClient(async_get_clientsession(hass), entry.data[CONF_API_TOKEN])
    # Berechtigungen werden bei jedem Start neu festgestellt.
    delete_permission_issues(hass, entry)

    operations = OperationsCoordinator(hass, entry, client)
    await operations.async_config_entry_first_refresh()

    absence: AbsenceCoordinator | None = AbsenceCoordinator(hass, entry, client)
    await absence.async_refresh()
    if not absence.permitted:
        absence = None

    export_events = ExportEventsCoordinator(hass, entry, client)
    units = UnitsCoordinator(hass, entry, client)
    if units.memory.requested_recently() and units.memory.data is not None:
        # Neuladen innerhalb einer Minute: letzte Fahrzeugdaten übernehmen,
        # statt sofort zu fragen (Limit 1/Minute -> sonst HTTP 429).
        units.async_set_updated_data(units.memory.data)

    entry.runtime_data = FireOpsRuntimeData(operations, export_events, units, absence)
    _async_remove_legacy(hass, entry)

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    # Langsame ÖÖLFV-API im Hintergrund – blockiert die Einrichtung nicht.
    entry.async_create_background_task(
        hass, export_events.async_refresh(), f"{DOMAIN}_export_events_first_refresh"
    )
    if not units.memory.requested_recently():
        entry.async_create_background_task(
            hass, units.async_refresh(), f"{DOMAIN}_units_first_refresh"
        )
    # Sonst: Die letzte Fahrzeug-Anfrage ist keine Minute her (Neuladen des
    # Eintrags). Die Daten von davor wurden oben übernommen; die nächste
    # Abfrage plant der Coordinator nach dem regulären Intervall.
    return True


async def async_unload_entry(hass: HomeAssistant, entry: FireOpsConfigEntry) -> bool:
    """Config Entry entladen."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_remove_entry(hass: HomeAssistant, entry: FireOpsConfigEntry) -> None:
    """Beim Löschen auch die Reparatur-Hinweise und das Gedächtnis entfernen."""
    delete_permission_issues(hass, entry)
    forget_units_memory(hass, entry.entry_id)


async def async_remove_config_entry_device(
    hass: HomeAssistant, entry: FireOpsConfigEntry, device: dr.DeviceEntry
) -> bool:
    """Geräte löschen erlauben – aber nur Fahrzeuge, die FireOPS nicht mehr liefert."""
    units = entry.runtime_data.units.data or {}
    for domain, identifier in device.identifiers:
        if domain != DOMAIN:
            continue
        prefix = f"{entry.entry_id}_unit_"
        if identifier.startswith(prefix):
            return identifier.removeprefix(prefix) not in units
    return False


# ----------------------------------------------------------------------
# Aufräumen nach Updates
# ----------------------------------------------------------------------

# Entitäten früherer Versionen, die ersetzt wurden: (Plattform, Schlüssel).
LEGACY_ENTITIES: tuple[tuple[str, str], ...] = (
    # 0.1–0.3: Gerät „Aktiver Einsatz“ mit Plätzen 1/2
    ("binary_sensor", "operation_active"),
    ("sensor", "active_operations"),
    ("sensor", "current_operation"),
    ("sensor", "operation_2"),
    *(
        ("sensor", f"{key}_{slot}")
        for key in (
            "operation_location",
            "operation_alarm_level",
            "operation_dispatched",
        )
        for slot in (1, 2)
    ),
    # 0.2: Abwesenheit als Binärsensor und Button (seit 0.3 Schalter)
    ("binary_sensor", "absence_absent"),
    ("button", "absence_end_absence"),
)

# Geräte früherer Versionen: „FireOPS“ (0.1), „Aktiver Einsatz“ (0.2–0.3).
LEGACY_DEVICE_SUFFIXES: tuple[str, ...] = ("", "_operations")


def _async_remove_legacy(hass: HomeAssistant, entry: FireOpsConfigEntry) -> None:
    """Ersetzte Entitäten und Geräte entfernen (sonst bleiben „nicht verfügbare“ Reste)."""
    entities = er.async_get(hass)
    for platform, key in LEGACY_ENTITIES:
        unique_id = f"{entry.entry_id}_{key}"
        if entity_id := entities.async_get_entity_id(platform, DOMAIN, unique_id):
            entities.async_remove(entity_id)

    # Geräte über den Eintrag suchen statt `async_get_device`: Letzteres ist
    # seit HA 2026.10 veraltet (Kennungen sind nicht mehr eintragsübergreifend
    # eindeutig) und fällt mit 2027.8 weg; die Nachfolger gibt es in 2026.2
    # noch nicht.
    devices = dr.async_get(hass)
    legacy = {
        (DOMAIN, f"{entry.entry_id}{suffix}") for suffix in LEGACY_DEVICE_SUFFIXES
    }
    for device in dr.async_entries_for_config_entry(devices, entry.entry_id):
        if device.identifiers & legacy:
            devices.async_remove_device(device.id)
