"""Sensoren „Aktueller Einsatz“ und „Aktive Einsätze“."""

from __future__ import annotations

from typing import Any

from homeassistant.components.sensor import SensorEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import FireOpsConfigEntry
from .const import STATE_NO_OPERATION
from .coordinator import FireOpsCoordinator
from .entity import FireOpsEntity

PARALLEL_UPDATES = 0

# Felder aus `OperationEvent`, die als Attribute des aktuellen Einsatzes
# erscheinen. Anruferdaten (`caller_*`, `alternative_caller_*`) sind bewusst
# NICHT dabei: Attribute landen in der HA-Datenbank (Verlauf/Logbuch) und
# sind für jede Person mit Zugriff auf Home Assistant sichtbar.
OPERATION_ATTRIBUTES: tuple[str, ...] = (
    "id",
    "num_1",
    "eid",
    "tycod",
    "sub_tycod",
    "typ_eng",
    "sub_eng",
    "category",
    "alarm_lev",
    "exercise",
    "event_alarmtext",
    "municipal",
    "location",
    "location_info",
    "location_involved",
    "latitude",
    "longitude",
    "create_time",
    "firstdispatch_time",
    "firedepartment_id",
    "firedepartment_name",
    "firedepartment_dispatch_time",
    "firedepartment_accepted_time",
)

# HA-Zustände dürfen höchstens 255 Zeichen lang sein.
MAX_STATE_LENGTH = 255


async def async_setup_entry(
    hass: HomeAssistant,
    entry: FireOpsConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Sensoren anlegen."""
    coordinator = entry.runtime_data
    async_add_entities(
        [
            FireOpsCurrentOperationSensor(coordinator),
            FireOpsActiveOperationsSensor(coordinator),
        ]
    )


def operation_title(operation: dict[str, Any]) -> str:
    """Kurzbezeichnung eines Einsatzes für den Sensor-Zustand.

    Reihenfolge: Unterart (z. B. „Brandmeldealarm“), Einsatzart, Alarmtext,
    zuletzt der Code (`tycod`).
    """
    for key in ("sub_eng", "typ_eng", "event_alarmtext", "tycod"):
        value = operation.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()[:MAX_STATE_LENGTH]
    return "Einsatz"


class FireOpsCurrentOperationSensor(FireOpsEntity, SensorEntity):
    """Zeigt den aktuellen Einsatz; Details stehen in den Attributen."""

    def __init__(self, coordinator: FireOpsCoordinator) -> None:
        """Entität anlegen."""
        super().__init__(coordinator, "current_operation")

    @property
    def native_value(self) -> str:
        """Einsatzart des aktuellen Einsatzes oder „Kein Einsatz“."""
        current = self.coordinator.data.current
        if current is None:
            return STATE_NO_OPERATION
        return operation_title(current)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Ausgewählte Felder des aktuellen Einsatzes."""
        current = self.coordinator.data.current
        if current is None:
            return {}
        return {key: current.get(key) for key in OPERATION_ATTRIBUTES}


class FireOpsActiveOperationsSensor(FireOpsEntity, SensorEntity):
    """Anzahl der gerade aktiven Einsätze."""

    def __init__(self, coordinator: FireOpsCoordinator) -> None:
        """Entität anlegen."""
        super().__init__(coordinator, "active_operations")

    @property
    def native_value(self) -> int:
        """Anzahl aktiver Einsätze."""
        return len(self.coordinator.data.operations)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Einsatznummern aller aktiven Einsätze."""
        return {
            "operation_numbers": [
                op.get("num_1") for op in self.coordinator.data.operations
            ]
        }
