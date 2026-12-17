"""Sensoren.

Gerät „Aktiver Einsatz“:
- Anzahl aktiver Einsätze (Attribut `operations` listet ALLE Einsätze)
- je Platz 1 und 2: Einsatz N, Einsatz N Ort, Einsatz N Alarmstufe,
  Einsatz N Alarmierung. Platz 1 = zuletzt alarmierter Einsatz.

Fahrzeug-Geräte: Status (Code), Letzte Statusänderung.

Gerät „Abwesenheit“: Beginn, Ende, Geplant ab, Geplant bis.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity import Entity
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import FireOpsConfigEntry
from .const import OPERATION_SLOTS, STATE_NO_OPERATION, UNIT_STATUS_TEXT
from .coordinator import (
    AbsenceCoordinator,
    AbsenceData,
    OperationsCoordinator,
    UnitsCoordinator,
    parse_datetime,
)
from .entity import (
    FireOpsAbsenceEntity,
    FireOpsOperationEntity,
    FireOpsUnitEntity,
    async_track_units,
)

PARALLEL_UPDATES = 0

# Felder aus `OperationEvent`, die als Attribute eines Einsatzes erscheinen.
# Anruferdaten (`caller_*`, `alternative_caller_*`) sind bewusst NICHT dabei:
# Attribute landen in der HA-Datenbank und sind für alle HA-Benutzer sichtbar.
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

# Felder einer Einheit als Attribute des Status-Sensors.
UNIT_ATTRIBUTES: tuple[str, ...] = (
    "unid",
    "unid_long",
    "callname",
    "unityp",
    "s_name",
    "act_tetragroup",
    "num_1",
    "event_id",
)

# HA-Zustände dürfen höchstens 255 Zeichen lang sein.
MAX_STATE_LENGTH = 255


async def async_setup_entry(
    hass: HomeAssistant,
    entry: FireOpsConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Sensoren anlegen."""
    data = entry.runtime_data
    operations = data.operations

    entities: list[Entity] = [OperationCountSensor(operations)]
    for slot in range(1, OPERATION_SLOTS + 1):
        entities += [
            OperationTitleSensor(operations, slot),
            OperationLocationSensor(operations, slot),
            OperationAlarmLevelSensor(operations, slot),
            OperationDispatchedSensor(operations, slot),
        ]
    if data.absence is not None:
        entities += [
            AbsenceTimeSensor(data.absence, key) for key in AbsenceTimeSensor.KEYS
        ]
    async_add_entities(entities)

    def unit_entities(key: str, unit: dict[str, Any]) -> list[Entity]:
        return [
            UnitStatusSensor(data.units, key),
            UnitLastStatusSensor(data.units, key),
        ]

    async_track_units(entry, data.units, async_add_entities, unit_entities)


def operation_title(operation: dict[str, Any]) -> str:
    """Kurzbezeichnung: Unterart, Einsatzart, Alarmtext, zuletzt der Code."""
    for key in ("sub_eng", "typ_eng", "event_alarmtext", "tycod"):
        value = operation.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()[:MAX_STATE_LENGTH]
    return "Einsatz"


def operation_location(operation: dict[str, Any]) -> str | None:
    """Ort als Text: „<Adresse>, <Gemeinde>“, je nachdem was vorhanden ist."""
    parts = [operation.get("location"), operation.get("municipal")]
    text = ", ".join(p.strip() for p in parts if isinstance(p, str) and p.strip())
    return text[:MAX_STATE_LENGTH] or None


# ----------------------------------------------------------------------
# Gerät „Aktiver Einsatz“
# ----------------------------------------------------------------------


class OperationCountSensor(FireOpsOperationEntity, SensorEntity):
    """Anzahl aktiver Einsätze. Das Attribut listet alle, auch über Platz 2 hinaus."""

    def __init__(self, coordinator: OperationsCoordinator) -> None:
        """unique_id seit 0.1.0 unverändert."""
        super().__init__(coordinator, "active_operations", "operation_count")

    @property
    def native_value(self) -> int:
        """Anzahl aktiver Einsätze."""
        return len(self.coordinator.data.operations)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Kurzinfo zu allen aktiven Einsätzen, neuester zuerst."""
        return {
            "operations": [
                {
                    "num_1": op.get("num_1"),
                    "title": operation_title(op),
                    "location": operation_location(op),
                    "alarm_lev": op.get("alarm_lev"),
                    "exercise": op.get("exercise"),
                    "firstdispatch_time": op.get("firstdispatch_time"),
                }
                for op in self.coordinator.data.sorted
            ]
        }


class _OperationSlotSensor(FireOpsOperationEntity, SensorEntity):
    """Basis für die Sensoren eines Einsatz-Platzes (1 = neuester)."""

    KEY: str

    def __init__(self, coordinator: OperationsCoordinator, slot: int) -> None:
        """Sensor für Platz `slot` anlegen."""
        super().__init__(coordinator, self._unique_key(slot), self.KEY)
        self.slot = slot
        self._attr_translation_placeholders = {"slot": str(slot)}

    def _unique_key(self, slot: int) -> str:
        return f"{self.KEY}_{slot}"

    @property
    def operation(self) -> dict[str, Any] | None:
        """Einsatz auf diesem Platz oder None."""
        return self.coordinator.data.slot(self.slot - 1)


class OperationTitleSensor(_OperationSlotSensor):
    """Einsatz N: Einsatzart als Zustand, alle Details als Attribute."""

    KEY = "operation"

    def _unique_key(self, slot: int) -> str:
        # Platz 1 übernimmt die unique_id von „Aktueller Einsatz“ aus 0.1.x.
        return "current_operation" if slot == 1 else super()._unique_key(slot)

    @property
    def native_value(self) -> str:
        """Einsatzart oder „Kein Einsatz“."""
        if (op := self.operation) is None:
            return STATE_NO_OPERATION
        return operation_title(op)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Ausgewählte Felder des Einsatzes (ohne Anruferdaten)."""
        if (op := self.operation) is None:
            return {}
        return {key: op.get(key) for key in OPERATION_ATTRIBUTES}


class OperationLocationSensor(_OperationSlotSensor):
    """Einsatz N Ort."""

    KEY = "operation_location"

    @property
    def native_value(self) -> str | None:
        """Adresse und Gemeinde, sonst unbekannt."""
        return operation_location(op) if (op := self.operation) else None


class OperationAlarmLevelSensor(_OperationSlotSensor):
    """Einsatz N Alarmstufe (0–3)."""

    KEY = "operation_alarm_level"

    @property
    def native_value(self) -> int | None:
        """Alarmstufe oder unbekannt."""
        if (op := self.operation) is None:
            return None
        level = op.get("alarm_lev")
        return level if isinstance(level, int) else None


class OperationDispatchedSensor(_OperationSlotSensor):
    """Einsatz N Alarmierung (Zeitpunkt der ersten Alarmierung)."""

    KEY = "operation_dispatched"
    _attr_device_class = SensorDeviceClass.TIMESTAMP

    @property
    def native_value(self) -> datetime | None:
        """`firstdispatch_time`, ersatzweise `create_time`."""
        if (op := self.operation) is None:
            return None
        return parse_datetime(op.get("firstdispatch_time")) or parse_datetime(
            op.get("create_time")
        )


# ----------------------------------------------------------------------
# Fahrzeuge
# ----------------------------------------------------------------------


class UnitStatusSensor(FireOpsUnitEntity, SensorEntity):
    """Status-Code der Einheit (z. B. FW, AU, AE) mit Klartext als Attribut."""

    def __init__(self, coordinator: UnitsCoordinator, unit_key: str) -> None:
        """Entität anlegen."""
        super().__init__(coordinator, unit_key, "unit_status")

    @property
    def native_value(self) -> str | None:
        """Statuscode wie von der API geliefert."""
        status = self.unit.get("unit_status")
        return status if isinstance(status, str) and status else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Klartext des Status und Stammdaten der Einheit."""
        status = self.native_value
        return {
            "status_text": UNIT_STATUS_TEXT.get(status or "", status),
            **{key: self.unit.get(key) for key in UNIT_ATTRIBUTES},
        }


class UnitLastStatusSensor(FireOpsUnitEntity, SensorEntity):
    """Zeitpunkt der letzten Statusänderung."""

    _attr_device_class = SensorDeviceClass.TIMESTAMP

    def __init__(self, coordinator: UnitsCoordinator, unit_key: str) -> None:
        """Entität anlegen."""
        super().__init__(coordinator, unit_key, "unit_last_status")

    @property
    def native_value(self) -> datetime | None:
        """`lastStatusTimestamp`."""
        return parse_datetime(self.unit.get("lastStatusTimestamp"))


# ----------------------------------------------------------------------
# Abwesenheit
# ----------------------------------------------------------------------


class AbsenceTimeSensor(FireOpsAbsenceEntity, SensorEntity):
    """Beginn/Ende der aktiven bzw. der geplanten Abwesenheit."""

    KEYS = ("starts_at", "ends_at", "upcoming_starts_at", "upcoming_ends_at")
    _attr_device_class = SensorDeviceClass.TIMESTAMP

    def __init__(self, coordinator: AbsenceCoordinator, key: str) -> None:
        """Entität für das Feld `key` anlegen."""
        super().__init__(coordinator, f"absence_{key}")
        self._field = key

    @property
    def native_value(self) -> datetime | None:
        """Zeitpunkt oder unbekannt."""
        data: AbsenceData = self.coordinator.data
        return getattr(data, self._field)
