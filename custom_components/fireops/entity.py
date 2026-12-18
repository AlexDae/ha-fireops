"""Basisklassen der Entitäten – eine je Geräteart.

Gerätestruktur je Config Entry:

| Gerät              | Kennung                    | Inhalt                               |
|--------------------|----------------------------|--------------------------------------|
| Aktueller Einsatz  | `<entry_id>_current`       | neuester laufender Einsatz            |
| Letzter Einsatz    | `<entry_id>_previous`      | Einsatz davor (offen oder beendet)    |
| <Fahrzeugname> …   | `<entry_id>_unit_<unid>`   | je Einheit                            |
| Abwesenheit        | `<entry_id>_absence`       | nur mit Permission `absence:manage`   |
| FireOPS            | `<entry_id>_service`       | Datenstände und Zustand der APIs      |

Achtung: Die Kennungen `<entry_id>` und `<entry_id>_operations` gehörten zu
Geräten früherer Versionen und werden beim Start gelöscht (__init__.py).

Alle Werte sind eigene Entitäten – es gibt bewusst keine Attribute.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from typing import TYPE_CHECKING, Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import callback
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity import Entity
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import CONFIGURATION_URL, DOMAIN, SLOT_CURRENT
from .coordinator import AbsenceCoordinator, OperationsCoordinator, UnitsCoordinator
from .models import (
    OperationView,
    match_export_event,
    unit_display_name,
    unit_event_entry,
)

if TYPE_CHECKING:
    from . import FireOpsRuntimeData


class FireOpsOperationEntity(CoordinatorEntity[OperationsCoordinator]):
    """Entität an „Aktueller Einsatz“ oder „Letzter Einsatz“.

    Hört auf drei Coordinators: Einsätze (bestimmt, welcher Einsatz),
    ÖÖLFV-Einsätze (Details) und Fahrzeuge (Rufnamen der Einheiten).
    """

    _attr_has_entity_name = True

    def __init__(self, data: FireOpsRuntimeData, slot: str, key: str) -> None:
        """Entität für Gerät `slot` (current/previous) und Wert `key` anlegen."""
        super().__init__(data.operations)
        self._runtime = data
        self.slot = slot
        entry_id = data.operations.config_entry.entry_id
        self._attr_unique_id = f"{entry_id}_{slot}_{key}"
        self._attr_translation_key = key
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, f"{entry_id}_{slot}")},
            translation_key=f"{slot}_operation",
            manufacturer="FireOPS",
            entry_type=DeviceEntryType.SERVICE,
            configuration_url=CONFIGURATION_URL,
        )

    async def async_added_to_hass(self) -> None:
        """Zusätzlich auf ÖÖLFV-Einsätze und Fahrzeuge hören."""
        await super().async_added_to_hass()
        for coordinator in (self._runtime.export_events, self._runtime.units):
            self.async_on_remove(
                coordinator.async_add_listener(self._handle_coordinator_update)
            )

    @property
    def view(self) -> OperationView | None:
        """Der Einsatz dieses Geräts mit allen Werten, oder None."""
        data = self.coordinator.data
        operation = data.current if self.slot == SLOT_CURRENT else data.previous
        if operation is None:
            return None
        units = self._runtime.units.data or {}
        return OperationView(
            op=operation,
            export=match_export_event(operation, self._runtime.export_events.events),
            is_open=data.is_open(operation),
            unit_names={key: unit_display_name(unit) for key, unit in units.items()},
        )


class FireOpsUnitEntity(CoordinatorEntity[UnitsCoordinator]):
    """Entität an einem Fahrzeug-/Einheiten-Gerät."""

    _attr_has_entity_name = True

    def __init__(self, data: FireOpsRuntimeData, unit_key: str, key: str) -> None:
        """Entität für die Einheit `unit_key` anlegen."""
        super().__init__(data.units)
        self._runtime = data
        entry_id = data.units.config_entry.entry_id
        self.unit_key = unit_key
        self._attr_unique_id = f"{entry_id}_unit_{unit_key}_{key}"
        self._attr_translation_key = key
        unit = data.units.data.get(unit_key, {}) if data.units.data else {}
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, f"{entry_id}_unit_{unit_key}")},
            name=unit_display_name(unit),
            manufacturer="FireOPS",
            model=unit.get("unityp") or None,
            serial_number=unit.get("unid") or None,
            configuration_url=CONFIGURATION_URL,
        )

    @property
    def unit(self) -> dict[str, Any]:
        """Aktuelle Daten der Einheit (leer, wenn sie nicht mehr geliefert wird)."""
        return (self.coordinator.data or {}).get(self.unit_key, {})

    @property
    def available(self) -> bool:
        """Nur verfügbar, solange die API die Einheit liefert."""
        return super().available and bool(self.unit)


class FireOpsUnitEventEntity(FireOpsUnitEntity):
    """Fahrzeug-Entität mit Werten aus dem laufenden ÖÖLFV-Einsatz (Zeiten)."""

    async def async_added_to_hass(self) -> None:
        """Zusätzlich auf ÖÖLFV-Einsätze hören."""
        await super().async_added_to_hass()
        self.async_on_remove(
            self._runtime.export_events.async_add_listener(
                self._handle_coordinator_update
            )
        )

    @property
    def event_entry(self) -> dict[str, Any] | None:
        """Eintrag dieser Einheit im laufenden ÖÖLFV-Einsatz."""
        return unit_event_entry(self.unit_key, self._runtime.export_events.events)

    @property
    def available(self) -> bool:
        """Nur mit ÖÖLFV-Daten (Permission `event:export`)."""
        return super().available and self._runtime.export_events.permitted


def async_track_units(
    entry: ConfigEntry,
    coordinator: UnitsCoordinator,
    async_add_entities: Callable[[Iterable[Entity]], None],
    factory: Callable[[str, dict[str, Any]], Iterable[Entity]],
) -> None:
    """Entitäten für jede (auch später neu auftauchende) Einheit anlegen.

    `factory(unit_key, unit)` liefert die Entitäten einer Einheit. Einheiten,
    die die API nicht mehr liefert, bleiben als „nicht verfügbar“ bestehen,
    lassen sich über das Gerät löschen und werden nach 7 Tagen automatisch
    entfernt (stale_units.py). Kommt eine gelöschte Einheit wieder, wird sie
    neu angelegt.
    """
    known: set[str] = set()

    @callback
    def _add_new_units() -> None:
        new = [key for key in (coordinator.data or {}) if key not in known]
        if not new:
            return
        known.update(new)
        async_add_entities(
            entity for key in new for entity in factory(key, coordinator.data[key])
        )

    _add_new_units()
    entry.async_on_unload(coordinator.async_add_listener(_add_new_units))
    entry.async_on_unload(coordinator.async_add_forget_listener(known.discard))


class FireOpsAbsenceEntity(CoordinatorEntity[AbsenceCoordinator]):
    """Entität am Gerät „Abwesenheit“."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: AbsenceCoordinator, key: str) -> None:
        """Entität anlegen."""
        super().__init__(coordinator)
        entry_id = coordinator.config_entry.entry_id
        self._attr_unique_id = f"{entry_id}_absence_{key}"
        self._attr_translation_key = key
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, f"{entry_id}_absence")},
            translation_key="absence",
            manufacturer="FireOPS",
            entry_type=DeviceEntryType.SERVICE,
            configuration_url=CONFIGURATION_URL,
        )


class FireOpsServiceEntity(Entity):
    """Diagnose-Entität am Gerät „FireOPS“ (Datenstände, Zustand der APIs).

    Hört nicht auf einen einzelnen Coordinator, sondern auf den
    `RequestTracker`: Der meldet sich nach jeder Abfrage – auch nach
    fehlgeschlagenen, die ein Coordinator seinen Zuhörern nicht meldet.
    Die Entität ist immer verfügbar; sie beschreibt ja gerade, ob die
    Abfragen klappen.
    """

    _attr_has_entity_name = True
    _attr_should_poll = False
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, data: FireOpsRuntimeData, key: str) -> None:
        """Entität mit Schlüssel `key` anlegen."""
        self._runtime = data
        entry_id = data.operations.config_entry.entry_id
        self._attr_unique_id = f"{entry_id}_service_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, f"{entry_id}_service")},
            translation_key="service",
            manufacturer="FireOPS",
            model="API",
            entry_type=DeviceEntryType.SERVICE,
            configuration_url=CONFIGURATION_URL,
        )

    async def async_added_to_hass(self) -> None:
        """Nach jeder Abfrage neu schreiben."""
        await super().async_added_to_hass()
        self.async_on_remove(
            self._runtime.tracker.async_add_listener(self.async_write_ha_state)
        )
