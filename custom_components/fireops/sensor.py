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
    SensorStateClass,
)
from homeassistant.const import EntityCategory, UnitOfTime
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity import Entity
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import (
    ALL_APIS,
    API_EXPORT,
    API_OPERATIONS,
    API_UNITS,
    API_USER,
    EXPORT_TIME_ZONE,
    MAX_STATE_LENGTH,
    SLOT_CURRENT,
    SLOT_PREVIOUS,
    STATE_NO_OPERATION,
    UNIT_STATUS_TEXT,
)
from .coordinator import AbsenceCoordinator, AbsenceData, FireOpsCoordinator
from .entity import (
    FireOpsAbsenceEntity,
    FireOpsOperationEntity,
    FireOpsServiceEntity,
    FireOpsUnitEntity,
    FireOpsUnitEventEntity,
    async_track_units,
)
from .models import OperationView, export_time, parse_datetime, text
from .tracking import API_STATUSES, ApiStats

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
# Gerät „FireOPS“: Datenstände und Zustand der APIs (alles Diagnose)
# ----------------------------------------------------------------------


@dataclass(frozen=True, kw_only=True)
class DataAgeDescription(SensorEntityDescription):
    """„Datenstand …“: Zeitpunkt der letzten erfolgreich geladenen Daten."""

    coordinator_fn: Callable[[FireOpsRuntimeData], FireOpsCoordinator[Any] | None]
    permitted_fn: Callable[[FireOpsRuntimeData], bool] = lambda _: True


DATA_AGE_SENSORS: tuple[DataAgeDescription, ...] = (
    DataAgeDescription(key="data_operations", coordinator_fn=lambda d: d.operations),
    DataAgeDescription(
        key="data_export_events",
        coordinator_fn=lambda d: d.export_events,
        permitted_fn=lambda d: d.export_events.permitted,
    ),
    DataAgeDescription(
        key="data_units",
        coordinator_fn=lambda d: d.units,
        permitted_fn=lambda d: d.units.permitted,
    ),
    DataAgeDescription(
        key="data_absence",
        coordinator_fn=lambda d: d.absence,
        permitted_fn=lambda d: d.absence is not None,
    ),
)


class DataAgeSensor(FireOpsServiceEntity, SensorEntity):
    """Datenstand eines Datensatzes (Einsätze, ÖÖLFV-Einsätze, …)."""

    entity_description: DataAgeDescription
    _attr_device_class = SensorDeviceClass.TIMESTAMP

    def __init__(
        self, data: FireOpsRuntimeData, description: DataAgeDescription
    ) -> None:
        """Entität anlegen."""
        super().__init__(data, description.key)
        self.entity_description = description
        self._attr_translation_key = description.key

    @property
    def available(self) -> bool:
        """Nicht verfügbar, wenn dem Token die Permission fehlt."""
        return self.entity_description.permitted_fn(self._runtime)

    @property
    def native_value(self) -> datetime | None:
        """Zeitpunkt der letzten erfolgreichen Abfrage."""
        coordinator = self.entity_description.coordinator_fn(self._runtime)
        return coordinator.data_updated if coordinator else None


# Anzeigenamen der Bereiche (Platzhalter `{api}` in den Entitätsnamen).
# „ÖÖLFV-API“ = nur Einsatzdetails; die Fahrzeuge (aus der ÖÖLFV-API oder
# ersatzweise der Operations API) haben seit 0.5.1 einen eigenen Bereich.
API_NAMES: dict[str, str] = {
    API_OPERATIONS: "Operations API",
    API_EXPORT: "ÖÖLFV-API",
    API_UNITS: "Fahrzeuge",
    API_USER: "User API",
}


def api_coordinator(
    data: FireOpsRuntimeData, api: str
) -> FireOpsCoordinator[Any] | None:
    """Coordinator, dessen Intervall für die API steht."""
    if api == API_OPERATIONS:
        return data.operations
    if api == API_EXPORT:
        return data.export_events
    if api == API_UNITS:
        return data.units
    return data.absence


@dataclass(frozen=True, kw_only=True)
class ApiSensorDescription(SensorEntityDescription):
    """Ein Wert je API (Status, Anfragen, Fehler …)."""

    value_fn: Callable[[ApiStats, FireOpsCoordinator[Any] | None], Any]


def _interval(_stats: ApiStats, coordinator: FireOpsCoordinator[Any] | None) -> Any:
    if coordinator is None or coordinator.update_interval is None:
        return None
    return round(coordinator.update_interval.total_seconds(), 1)


def _short(value: str | None) -> str | None:
    return value[:MAX_STATE_LENGTH] if value else None


API_SENSORS: tuple[ApiSensorDescription, ...] = (
    ApiSensorDescription(
        key="api_status",
        device_class=SensorDeviceClass.ENUM,
        options=API_STATUSES,
        value_fn=lambda s, _: s.status,
    ),
    ApiSensorDescription(
        key="api_errors",
        state_class=SensorStateClass.TOTAL_INCREASING,
        value_fn=lambda s, _: s.errors,
    ),
    ApiSensorDescription(
        key="api_rate_limit_hits",
        state_class=SensorStateClass.TOTAL_INCREASING,
        value_fn=lambda s, _: s.rate_limit_hits,
    ),
    ApiSensorDescription(
        key="api_last_error", value_fn=lambda s, _: _short(s.last_error)
    ),
    # --- ändern sich bei jeder Abfrage -> standardmäßig deaktiviert ---
    ApiSensorDescription(
        key="api_requests",
        state_class=SensorStateClass.TOTAL_INCREASING,
        entity_registry_enabled_default=False,
        value_fn=lambda s, _: s.requests,
    ),
    ApiSensorDescription(
        key="api_response_time",
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.MILLISECONDS,
        state_class=SensorStateClass.MEASUREMENT,
        entity_registry_enabled_default=False,
        value_fn=lambda s, _: s.response_time_ms,
    ),
    ApiSensorDescription(
        key="api_last_request",
        device_class=SensorDeviceClass.TIMESTAMP,
        entity_registry_enabled_default=False,
        value_fn=lambda s, _: s.last_request,
    ),
    ApiSensorDescription(
        key="api_last_error_time",
        device_class=SensorDeviceClass.TIMESTAMP,
        entity_registry_enabled_default=False,
        value_fn=lambda s, _: s.last_error_time,
    ),
    ApiSensorDescription(
        key="api_rate_limit_remaining",
        state_class=SensorStateClass.MEASUREMENT,
        entity_registry_enabled_default=False,
        value_fn=lambda s, _: s.rate_limit_remaining,
    ),
    ApiSensorDescription(
        key="api_interval",
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.SECONDS,
        entity_registry_enabled_default=False,
        value_fn=_interval,
    ),
)


class ApiSensor(FireOpsServiceEntity, SensorEntity):
    """Ein Wert zum Zustand einer API (seit dem Start von Home Assistant)."""

    entity_description: ApiSensorDescription

    def __init__(
        self, data: FireOpsRuntimeData, api: str, description: ApiSensorDescription
    ) -> None:
        """Entität für API `api` anlegen."""
        super().__init__(data, f"{api}_{description.key.removeprefix('api_')}")
        self.entity_description = description
        self.api = api
        self._attr_translation_key = description.key
        self._attr_translation_placeholders = {"api": API_NAMES[api]}

    @property
    def native_value(self) -> Any:
        """Aktueller Wert aus der Statistik."""
        stats = self._runtime.tracker.stats[self.api]
        return self.entity_description.value_fn(
            stats, api_coordinator(self._runtime, self.api)
        )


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
    entities += [
        DataAgeSensor(data, description)
        for description in DATA_AGE_SENSORS
        if description.key != "data_absence" or data.absence is not None
    ]
    entities += [
        ApiSensor(data, api, description)
        for api in ALL_APIS
        for description in API_SENSORS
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
