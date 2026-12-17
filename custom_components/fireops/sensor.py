"""Sensoren – jeder Wert ein eigener Sensor, keine Attribute.

Sichtbarkeit nach den Home-Assistant-Regeln:
- häufig gebraucht -> sichtbar
- selten gebraucht -> angelegt, aber standardmäßig deaktiviert
  (`entity_registry_enabled_default=False`, mit einem Klick einschaltbar)
- technische Kennungen -> Kategorie „Diagnose“
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import TYPE_CHECKING, Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
)
from homeassistant.const import EntityCategory, UnitOfTime
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity import Entity
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import (
    EXPORT_TIME_ZONE,
    SLOT_CURRENT,
    SLOT_PREVIOUS,
    STATE_NO_OPERATION,
    UNIT_STATUS_TEXT,
)
from .coordinator import AbsenceCoordinator, AbsenceData
from .entity import (
    FireOpsAbsenceEntity,
    FireOpsOperationEntity,
    FireOpsUnitEntity,
    FireOpsUnitEventEntity,
    async_track_units,
)
from .models import OperationView, export_time, parse_datetime, text

if TYPE_CHECKING:
    from . import FireOpsConfigEntry, FireOpsRuntimeData

PARALLEL_UPDATES = 0

BOTH = (SLOT_CURRENT, SLOT_PREVIOUS)

# ----------------------------------------------------------------------
# Einsatz-Sensoren (Geräte „Aktueller Einsatz“ und „Letzter Einsatz“)
# ----------------------------------------------------------------------


@dataclass(frozen=True, kw_only=True)
class OperationSensorDescription(SensorEntityDescription):
    """Beschreibung eines Einsatz-Sensors."""

    value_fn: Callable[[OperationView], str | int | datetime | None]
    slots: tuple[str, ...] = BOTH


OPERATION_SENSORS: tuple[OperationSensorDescription, ...] = (
    # --- sichtbar ---
    OperationSensorDescription(
        key="operation_type",
        value_fn=lambda v: v.type or v.subtype or "Einsatz",
    ),
    OperationSensorDescription(key="operation_subtype", value_fn=lambda v: v.subtype),
    OperationSensorDescription(
        key="operation_alarm_text", value_fn=lambda v: v.alarm_text
    ),
    OperationSensorDescription(key="operation_number", value_fn=lambda v: v.number),
    OperationSensorDescription(
        key="operation_alarm_level", value_fn=lambda v: v.alarm_level
    ),
    OperationSensorDescription(
        key="operation_municipality", value_fn=lambda v: v.municipality
    ),
    OperationSensorDescription(key="operation_address", value_fn=lambda v: v.address),
    OperationSensorDescription(
        key="operation_location_info", value_fn=lambda v: v.location_info
    ),
    OperationSensorDescription(
        key="operation_talk_group", value_fn=lambda v: v.talk_group
    ),
    OperationSensorDescription(
        key="operation_dispatched",
        device_class=SensorDeviceClass.TIMESTAMP,
        value_fn=lambda v: v.dispatched,
    ),
    OperationSensorDescription(key="operation_units", value_fn=lambda v: v.units_text),
    # --- nur „Letzter Einsatz“ ---
    OperationSensorDescription(
        key="operation_ended",
        device_class=SensorDeviceClass.TIMESTAMP,
        value_fn=lambda v: v.ended,
        slots=(SLOT_PREVIOUS,),
    ),
    OperationSensorDescription(
        key="operation_duration",
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.MINUTES,
        value_fn=lambda v: v.duration_minutes,
        slots=(SLOT_PREVIOUS,),
    ),
    # --- standardmäßig deaktiviert ---
    OperationSensorDescription(
        key="operation_priority",
        entity_registry_enabled_default=False,
        value_fn=lambda v: v.priority,
    ),
    OperationSensorDescription(
        key="operation_category",
        entity_registry_enabled_default=False,
        value_fn=lambda v: v.category,
    ),
    OperationSensorDescription(
        key="operation_postal_code",
        entity_registry_enabled_default=False,
        value_fn=lambda v: v.postal_code,
    ),
    OperationSensorDescription(
        key="operation_involved",
        entity_registry_enabled_default=False,
        value_fn=lambda v: v.involved,
    ),
    OperationSensorDescription(
        key="operation_created",
        device_class=SensorDeviceClass.TIMESTAMP,
        entity_registry_enabled_default=False,
        value_fn=lambda v: v.created,
    ),
    OperationSensorDescription(
        key="operation_siren_program",
        entity_registry_enabled_default=False,
        value_fn=lambda v: v.siren_program,
    ),
    OperationSensorDescription(
        key="operation_last_action",
        entity_registry_enabled_default=False,
        value_fn=lambda v: v.last_action,
    ),
    OperationSensorDescription(
        key="operation_open_actions",
        entity_registry_enabled_default=False,
        value_fn=lambda v: v.open_actions,
    ),
    OperationSensorDescription(
        key="operation_call_source",
        entity_registry_enabled_default=False,
        value_fn=lambda v: v.call_source,
    ),
    OperationSensorDescription(
        key="operation_unit_count",
        entity_registry_enabled_default=False,
        value_fn=lambda v: v.unit_count,
    ),
    # --- Diagnose ---
    OperationSensorDescription(
        key="operation_esz",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda v: v.esz,
    ),
)


class OperationSensor(FireOpsOperationEntity, SensorEntity):
    """Ein Wert des aktuellen bzw. letzten Einsatzes."""

    entity_description: OperationSensorDescription

    def __init__(
        self,
        data: FireOpsRuntimeData,
        slot: str,
        description: OperationSensorDescription,
    ) -> None:
        """Sensor anlegen."""
        super().__init__(data, slot, description.key)
        self.entity_description = description

    @property
    def native_value(self) -> str | int | datetime | None:
        """Wert des Einsatzes; ohne Einsatz „Kein Einsatz“ bzw. unbekannt."""
        view = self.view
        if view is None:
            return (
                STATE_NO_OPERATION
                if self.entity_description.key == "operation_type"
                else None
            )
        return self.entity_description.value_fn(view)


class ActiveOperationsCountSensor(FireOpsOperationEntity, SensorEntity):
    """Anzahl laufender Einsätze (am Gerät „Aktueller Einsatz“)."""

    def __init__(self, data: FireOpsRuntimeData) -> None:
        """Sensor anlegen."""
        super().__init__(data, SLOT_CURRENT, "operation_active_count")

    @property
    def native_value(self) -> int:
        """Anzahl laufender Einsätze."""
        return len(self.coordinator.data.active)


# ----------------------------------------------------------------------
# Fahrzeug-Sensoren
# ----------------------------------------------------------------------


@dataclass(frozen=True, kw_only=True)
class UnitSensorDescription(SensorEntityDescription):
    """Beschreibung eines Fahrzeug-Sensors (Werte aus den Fahrzeugdaten)."""

    value_fn: Callable[[dict[str, Any]], str | datetime | None]


UNIT_SENSORS: tuple[UnitSensorDescription, ...] = (
    UnitSensorDescription(
        key="unit_status", value_fn=lambda u: text(u.get("unit_status"))
    ),
    UnitSensorDescription(
        key="unit_status_text",
        value_fn=lambda u: (
            UNIT_STATUS_TEXT.get(status, status)
            if (status := text(u.get("unit_status")))
            else None
        ),
    ),
    UnitSensorDescription(
        key="unit_operation", value_fn=lambda u: text(u.get("num_1"))
    ),
    UnitSensorDescription(
        key="unit_last_status",
        device_class=SensorDeviceClass.TIMESTAMP,
        entity_registry_enabled_default=False,
        value_fn=lambda u: parse_datetime(
            u.get("lastStatusTimestamp"), EXPORT_TIME_ZONE
        ),
    ),
    UnitSensorDescription(
        key="unit_talk_group",
        entity_registry_enabled_default=False,
        value_fn=lambda u: text(u.get("act_tetragroup")),
    ),
    UnitSensorDescription(
        key="unit_type",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda u: text(u.get("unityp")),
    ),
    UnitSensorDescription(
        key="unit_unid",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda u: text(u.get("unid")),
    ),
    UnitSensorDescription(
        key="unit_sybos_id",
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
        value_fn=lambda u: text(u.get("sybosId")),
    ),
)

# Zeiten der Einheit im laufenden ÖÖLFV-Einsatz: (key, Feld, sichtbar?)
UNIT_EVENT_TIMES: tuple[tuple[str, str, bool], ...] = (
    ("unit_alerted", "alert_time", True),
    ("unit_accepted", "accepted_time", False),
    ("unit_enroute", "enroute_time", True),
    ("unit_arrived", "arrive_time", True),
    ("unit_free", "free_time", False),
)


class UnitSensor(FireOpsUnitEntity, SensorEntity):
    """Ein Wert aus den Fahrzeugdaten."""

    entity_description: UnitSensorDescription

    def __init__(
        self,
        data: FireOpsRuntimeData,
        unit_key: str,
        description: UnitSensorDescription,
    ) -> None:
        """Sensor anlegen."""
        super().__init__(data, unit_key, description.key)
        self.entity_description = description

    @property
    def native_value(self) -> str | datetime | None:
        """Wert aus den Fahrzeugdaten."""
        return self.entity_description.value_fn(self.unit)


class UnitEventTimeSensor(FireOpsUnitEventEntity, SensorEntity):
    """Zeitpunkt (alarmiert, ausgerückt …) im laufenden ÖÖLFV-Einsatz."""

    _attr_device_class = SensorDeviceClass.TIMESTAMP

    def __init__(
        self,
        data: FireOpsRuntimeData,
        unit_key: str,
        key: str,
        field: str,
        visible: bool,
    ) -> None:
        """Sensor anlegen."""
        super().__init__(data, unit_key, key)
        self._field = field
        self._attr_entity_registry_enabled_default = visible

    @property
    def native_value(self) -> datetime | None:
        """Zeit aus dem ÖÖLFV-Einsatz oder unbekannt, wenn kein Einsatz läuft."""
        entry = self.event_entry
        return export_time(entry.get(self._field)) if entry else None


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


# ----------------------------------------------------------------------
# Einrichtung
# ----------------------------------------------------------------------


async def async_setup_entry(
    hass: HomeAssistant,
    entry: FireOpsConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Sensoren anlegen."""
    data = entry.runtime_data

    entities: list[Entity] = [ActiveOperationsCountSensor(data)]
    entities += [
        OperationSensor(data, slot, description)
        for description in OPERATION_SENSORS
        for slot in description.slots
    ]
    if data.absence is not None:
        entities += [
            AbsenceTimeSensor(data.absence, key) for key in AbsenceTimeSensor.KEYS
        ]
    async_add_entities(entities)

    def unit_entities(key: str, unit: dict[str, Any]) -> list[Entity]:
        result: list[Entity] = [
            UnitSensor(data, key, description) for description in UNIT_SENSORS
        ]
        result += [
            UnitEventTimeSensor(data, key, sensor_key, field, visible)
            for sensor_key, field, visible in UNIT_EVENT_TIMES
        ]
        return result

    async_track_units(entry, data.units, async_add_entities, unit_entities)
