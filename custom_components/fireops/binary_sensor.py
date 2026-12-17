"""Binärsensoren.

- Aktiver Einsatz: `an`, solange mindestens ein Einsatz aktiv ist
  (Entität trägt den Gerätenamen, z. B. `binary_sensor.aktiver_einsatz`)
- Florianstation besetzt: je Einheit mit Florianstation
- Abwesenheit: `an`, solange die eigene Abwesenheit aktiv ist
"""

from __future__ import annotations

from typing import Any

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity import Entity
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import FireOpsConfigEntry
from .coordinator import AbsenceCoordinator, OperationsCoordinator, UnitsCoordinator
from .entity import (
    FireOpsAbsenceEntity,
    FireOpsOperationEntity,
    FireOpsUnitEntity,
    async_track_units,
)

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: FireOpsConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Binärsensoren anlegen."""
    data = entry.runtime_data
    entities: list[Entity] = [OperationActiveSensor(data.operations)]
    if data.absence is not None:
        entities.append(AbsentSensor(data.absence))
    async_add_entities(entities)

    def unit_entities(key: str, unit: dict[str, Any]) -> list[Entity]:
        if unit.get("status_florianstation") in ("0", "1"):
            return [FlorianStationOccupiedSensor(data.units, key)]
        return []

    async_track_units(entry, data.units, async_add_entities, unit_entities)


class OperationActiveSensor(FireOpsOperationEntity, BinarySensorEntity):
    """`an`, solange mindestens ein Einsatz aktiv ist – der Automations-Trigger."""

    # Kein eigener Name: die Entität heißt wie das Gerät („Aktiver Einsatz“).
    _attr_name = None

    def __init__(self, coordinator: OperationsCoordinator) -> None:
        """Entität anlegen (unique_id seit 0.1.0 unverändert)."""
        super().__init__(coordinator, "operation_active")

    @property
    def is_on(self) -> bool:
        """True, wenn die API mindestens einen aktiven Einsatz liefert."""
        return bool(self.coordinator.data.operations)


class FlorianStationOccupiedSensor(FireOpsUnitEntity, BinarySensorEntity):
    """Florianstation besetzt (`status_florianstation` = 1)."""

    _attr_device_class = BinarySensorDeviceClass.OCCUPANCY

    def __init__(self, coordinator: UnitsCoordinator, unit_key: str) -> None:
        """Entität anlegen."""
        super().__init__(coordinator, unit_key, "florianstation")

    @property
    def is_on(self) -> bool | None:
        """`1` = besetzt, `0` = unbesetzt."""
        value = self.unit.get("status_florianstation")
        if value not in ("0", "1"):
            return None
        return value == "1"


class AbsentSensor(FireOpsAbsenceEntity, BinarySensorEntity):
    """`an`, solange eine Abwesenheit aktiv ist (Einsätze werden abgelehnt)."""

    _attr_name = None

    def __init__(self, coordinator: AbsenceCoordinator) -> None:
        """Entität anlegen."""
        super().__init__(coordinator, "absent")

    @property
    def is_on(self) -> bool:
        """True während einer aktiven Abwesenheit."""
        return self.coordinator.data.is_absent
