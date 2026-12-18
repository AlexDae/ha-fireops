"""Binärsensoren.

- Aktueller Einsatz: `an`, solange mindestens ein Einsatz läuft (trägt den
  Gerätenamen: `binary_sensor.aktueller_einsatz`) – der Automations-Trigger
- Übung: je Einsatz-Gerät
- Offen: am Gerät „Letzter Einsatz“, solange dieser noch läuft
- Florianstation besetzt: je Einheit mit Florianstation
- Berechtigung …: am Gerät „FireOPS“, je Permission des Tokens (Diagnose)
"""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING, Any

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity import Entity
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import SLOT_CURRENT, SLOT_PREVIOUS
from .entity import (
    FireOpsOperationEntity,
    FireOpsServiceEntity,
    FireOpsUnitEntity,
    async_track_units,
)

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
            *(PermissionSensor(data, key) for key in PERMISSIONS),
            CreateAllowedSensor(data),
        ]
    )
    if data.creator is not None:
        async_add_entities([PermissionSensor(data, "operation:create")])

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


def _unit_read(data: FireOpsRuntimeData) -> bool | None:
    if not data.units.operations_permitted:
        return False
    # Kommen die Fahrzeuge aus der OÖLFV-API, wird unit:read nebenbei einmal
    # geprüft; bis dahin (oder solange die Prüfung scheitert) unbekannt.
    return data.tracker.unit_read


def _event_export(data: FireOpsRuntimeData) -> bool | None:
    if not (data.export_events.permitted and data.units.export_permitted):
        return False
    return True if data.export_events.data_updated else None


# Permission -> Wert (True = vorhanden, False = fehlt, None = nicht geprüft).
PERMISSIONS: dict[str, Callable[[FireOpsRuntimeData], bool | None]] = {
    "operation:read": lambda _: True,  # Pflicht – ohne läuft nichts
    "unit:read": _unit_read,
    "event:export": _event_export,
    "absence:manage": lambda d: d.absence is not None,
}


def _operation_create(data: FireOpsRuntimeData) -> bool | None:
    # Bekannt erst nach der ersten echten Anlage/Beendigung (nie geprüft,
    # weil eine Prüfung selbst etwas auslösen könnte).
    return data.creator.permitted if data.creator else None


# Nur mit erlaubter Einsatzanlage angelegt (Token der Einsatzanlage).
CREATE_PERMISSIONS: dict[str, Callable[[FireOpsRuntimeData], bool | None]] = {
    "operation:create": _operation_create,
}


class PermissionSensor(FireOpsServiceEntity, BinarySensorEntity):
    """Hat der Token diese Permission? (Gerät „FireOPS“, Diagnose)."""

    _attr_translation_key = "permission"

    def __init__(self, data: FireOpsRuntimeData, permission: str) -> None:
        """Entität für `permission` (z. B. „event:export“) anlegen."""
        super().__init__(data, f"permission_{permission.replace(':', '_')}")
        self.permission = permission
        self._attr_translation_placeholders = {"permission": permission}

    @property
    def is_on(self) -> bool | None:
        """True = vorhanden, False = fehlt, None = (noch) nicht geprüft."""
        value_fn = (
            PERMISSIONS.get(self.permission) or CREATE_PERMISSIONS[self.permission]
        )
        return value_fn(self._runtime)


class CreateAllowedSensor(FireOpsServiceEntity, BinarySensorEntity):
    """Ist die Einsatzanlage erlaubt (Häkchen + eigener Token)?"""

    _attr_translation_key = "create_allowed"

    def __init__(self, data: FireOpsRuntimeData) -> None:
        """Entität anlegen."""
        super().__init__(data, "create_allowed")

    @property
    def is_on(self) -> bool:
        """True, wenn Aktionen Einsätze anlegen dürfen."""
        return self._runtime.creator is not None
