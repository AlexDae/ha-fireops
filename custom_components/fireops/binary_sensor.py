"""Binärsensoren.

- Aktueller Einsatz: `an`, solange mindestens ein Einsatz läuft (trägt den
  Gerätenamen: `binary_sensor.aktueller_einsatz`) – der Automations-Trigger
- Übung: je Einsatz-Gerät
- Offen: am Gerät „Letzter Einsatz“, solange dieser noch läuft
- Florianstation besetzt: je Einheit mit Florianstation
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity import Entity
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import SLOT_CURRENT, SLOT_PREVIOUS
from .entity import FireOpsOperationEntity, FireOpsUnitEntity, async_track_units

if TYPE_CHECKING:
    from . import FireOpsConfigEntry, FireOpsRuntimeData

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: FireOpsConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Binärsensoren anlegen."""
    data = entry.runtime_data
    async_add_entities(
        [
            OperationActiveSensor(data),
            ExerciseSensor(data, SLOT_CURRENT),
            ExerciseSensor(data, SLOT_PREVIOUS),
            PreviousOpenSensor(data),
        ]
    )

    def unit_entities(key: str, unit: dict[str, Any]) -> list[Entity]:
        if unit.get("status_florianstation") in ("0", "1"):
            return [FlorianStationOccupiedSensor(data, key)]
        return []

    async_track_units(entry, data.units, async_add_entities, unit_entities)


class OperationActiveSensor(FireOpsOperationEntity, BinarySensorEntity):
    """`an`, solange mindestens ein Einsatz läuft – der Automations-Trigger."""

    # Kein eigener Name: die Entität heißt wie das Gerät („Aktueller Einsatz“).
    _attr_name = None

    def __init__(self, data: FireOpsRuntimeData) -> None:
        """Entität anlegen."""
        super().__init__(data, SLOT_CURRENT, "operation_active")

    @property
    def is_on(self) -> bool:
        """True, solange die API mindestens einen laufenden Einsatz liefert."""
        return bool(self.coordinator.data.active)


class ExerciseSensor(FireOpsOperationEntity, BinarySensorEntity):
    """Übung ja/nein."""

    def __init__(self, data: FireOpsRuntimeData, slot: str) -> None:
        """Entität anlegen."""
        super().__init__(data, slot, "operation_exercise")

    @property
    def is_on(self) -> bool | None:
        """True bei Übung, unbekannt ohne Einsatz."""
        return view.exercise if (view := self.view) else None


class PreviousOpenSensor(FireOpsOperationEntity, BinarySensorEntity):
    """„Letzter Einsatz“ läuft noch."""

    _attr_device_class = BinarySensorDeviceClass.RUNNING

    def __init__(self, data: FireOpsRuntimeData) -> None:
        """Entität anlegen."""
        super().__init__(data, SLOT_PREVIOUS, "operation_open")

    @property
    def is_on(self) -> bool | None:
        """True, solange der Einsatz noch offen ist."""
        return view.is_open if (view := self.view) else None


class FlorianStationOccupiedSensor(FireOpsUnitEntity, BinarySensorEntity):
    """Florianstation besetzt (`status_florianstation` = 1)."""

    _attr_device_class = BinarySensorDeviceClass.OCCUPANCY

    def __init__(self, data: FireOpsRuntimeData, unit_key: str) -> None:
        """Entität anlegen."""
        super().__init__(data, unit_key, "florianstation")

    @property
    def is_on(self) -> bool | None:
        """`1` = besetzt, `0` = unbesetzt."""
        value = self.unit.get("status_florianstation")
        if value not in ("0", "1"):
            return None
        return value == "1"
