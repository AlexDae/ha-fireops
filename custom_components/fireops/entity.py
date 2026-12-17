"""Basisklassen der Entitäten – eine je Gerät.

Gerätestruktur je Config Entry:

| Gerät              | Kennung                          | Inhalt                         |
|--------------------|----------------------------------|--------------------------------|
| Aktiver Einsatz    | `<entry_id>_operations`          | Einsätze (bis zu 2 Plätze)     |
| <Fahrzeugname> …   | `<entry_id>_unit_<unid>`         | je Einheit aus der Units API   |
| Abwesenheit        | `<entry_id>_absence`             | nur mit User-API-Token         |
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import callback
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity import Entity
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import CONFIGURATION_URL, DOMAIN
from .coordinator import AbsenceCoordinator, OperationsCoordinator, UnitsCoordinator


class FireOpsOperationEntity(CoordinatorEntity[OperationsCoordinator]):
    """Entität am Gerät „Aktiver Einsatz“."""

    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: OperationsCoordinator,
        key: str,
        translation_key: str | None = None,
    ) -> None:
        """`key` bildet die unique_id, `translation_key` den Namen."""
        super().__init__(coordinator)
        entry_id = coordinator.config_entry.entry_id
        self._attr_unique_id = f"{entry_id}_{key}"
        self._attr_translation_key = translation_key or key
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, f"{entry_id}_operations")},
            translation_key="active_operation",
            manufacturer="FireOPS",
            entry_type=DeviceEntryType.SERVICE,
            configuration_url=CONFIGURATION_URL,
        )


def unit_display_name(unit: dict[str, Any]) -> str:
    """Anzeigename einer Einheit: Rufname, Langname, Typ oder Kennung."""
    for key in ("callname", "unid_long"):
        if isinstance(value := unit.get(key), str) and value.strip():
            return value.strip()
    parts = [unit.get("s_name"), unit.get("unityp")]
    if name := " ".join(p.strip() for p in parts if isinstance(p, str) and p.strip()):
        return name
    return str(unit.get("unid") or unit.get("id") or "Einheit")


class FireOpsUnitEntity(CoordinatorEntity[UnitsCoordinator]):
    """Entität an einem Fahrzeug-/Einheiten-Gerät."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: UnitsCoordinator, unit_key: str, key: str) -> None:
        """Entität für die Einheit `unit_key` anlegen."""
        super().__init__(coordinator)
        entry_id = coordinator.config_entry.entry_id
        self.unit_key = unit_key
        self._attr_unique_id = f"{entry_id}_unit_{unit_key}_{key}"
        self._attr_translation_key = key
        unit = coordinator.data.get(unit_key, {})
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


def async_track_units(
    entry: ConfigEntry,
    coordinator: UnitsCoordinator,
    async_add_entities: Callable[[Iterable[Entity]], None],
    factory: Callable[[str, dict[str, Any]], Iterable[Entity]],
) -> None:
    """Entitäten für jede (auch später neu auftauchende) Einheit anlegen.

    `factory(unit_key, unit)` liefert die Entitäten einer Einheit. Einheiten,
    die die API nicht mehr liefert, bleiben als „nicht verfügbar“ bestehen.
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
