"""Verschwundene Fahrzeuge automatisch entfernen (HA-Regel „stale-devices“).

Liefert FireOPS ein Fahrzeug länger als `STALE_UNIT_AFTER` (7 Tage) nicht
mehr, wird sein Gerät samt Entitäten gelöscht. Taucht es später wieder auf,
wird es neu angelegt.

Wann ein Fahrzeug zuletzt geliefert wurde, steht in einem eigenen Speicher
(`.storage/fireops.<entry_id>.units_seen`), damit die 7 Tage auch über
Neustarts von Home Assistant hinweg zählen. Gespeichert werden nur
Fahrzeug-Kennungen und Zeitpunkte – keine Namen, Positionen oder Tokens.

Sicherheitsnetz: Nur nach einer erfolgreichen Abfrage mit mindestens einem
Fahrzeug wird aufgeräumt. Liefert die API einmal eine leere Liste (Störung),
wird nichts gelöscht.
"""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .const import DOMAIN, LOGGER, STALE_UNIT_AFTER

if TYPE_CHECKING:
    from . import FireOpsConfigEntry
    from .coordinator import UnitsCoordinator

STORAGE_VERSION = 1
SAVE_DELAY = 60


def unit_device_prefix(entry: FireOpsConfigEntry) -> str:
    """Anfang der Gerätekennung eines Fahrzeugs dieses Eintrags."""
    return f"{entry.entry_id}_unit_"


def _store(hass: HomeAssistant, entry: FireOpsConfigEntry) -> Store[dict[str, str]]:
    return Store(hass, STORAGE_VERSION, f"{DOMAIN}.{entry.entry_id}.units_seen")


class StaleUnitCleaner:
    """Merkt sich, wann jedes Fahrzeug zuletzt kam, und räumt alte Geräte auf."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry: FireOpsConfigEntry,
        coordinator: UnitsCoordinator,
    ) -> None:
        """Noch ohne Daten – `async_load` lädt den Speicher."""
        self.hass = hass
        self.entry = entry
        self.coordinator = coordinator
        self._store = _store(hass, entry)
        self._seen: dict[str, str] = {}

    async def async_load(self) -> None:
        """Gespeicherte Zeitpunkte laden."""
        self._seen = await self._store.async_load() or {}

    @callback
    def async_handle_update(self) -> None:
        """Nach jeder Fahrzeug-Abfrage: Zeitpunkte setzen, Altes löschen."""
        units = self.coordinator.data
        if not self.coordinator.last_update_success or not units:
            return
        now = dt_util.utcnow()
        for key in units:
            self._seen[key] = now.isoformat()

        prefix = unit_device_prefix(self.entry)
        registry = dr.async_get(self.hass)
        for device in dr.async_entries_for_config_entry(registry, self.entry.entry_id):
            unit_key = _unit_key(device, prefix)
            if unit_key is None or unit_key in units:
                continue
            last = _parse(self._seen.get(unit_key))
            if last is None:
                # Ohne Zeitpunkt (z. B. erste Version mit dieser Funktion):
                # ab jetzt zählen.
                self._seen[unit_key] = now.isoformat()
            elif now - last > STALE_UNIT_AFTER:
                LOGGER.info(
                    "Fahrzeug %s seit über %s nicht mehr geliefert – Gerät entfernt",
                    unit_key,
                    STALE_UNIT_AFTER,
                )
                registry.async_update_device(
                    device.id, remove_config_entry_id=self.entry.entry_id
                )
                self._seen.pop(unit_key, None)
                self.coordinator.async_forget_unit(unit_key)
        self._store.async_delay_save(lambda: dict(self._seen), SAVE_DELAY)


async def async_remove_store(hass: HomeAssistant, entry: FireOpsConfigEntry) -> None:
    """Speicher löschen (Eintrag wurde entfernt)."""
    await _store(hass, entry).async_remove()


def _unit_key(device: dr.DeviceEntry, prefix: str) -> str | None:
    for domain, identifier in device.identifiers:
        if domain == DOMAIN and identifier.startswith(prefix):
            return identifier.removeprefix(prefix)
    return None


def _parse(value: str | None) -> datetime | None:
    return dt_util.parse_datetime(value) if value else None
