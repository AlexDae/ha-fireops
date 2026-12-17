"""Position je Einheit (Fahrzeug, Florianstation) für die Karte.

Die Position kommt aus der ÖÖLFV-Export-API (Permission `event:export`),
ersatzweise aus der Operations API.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from homeassistant.components.device_tracker import SourceType, TrackerEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity import Entity
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .entity import FireOpsUnitEntity, async_track_units

if TYPE_CHECKING:
    from . import FireOpsConfigEntry, FireOpsRuntimeData

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: FireOpsConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Positions-Entitäten anlegen."""
    data = entry.runtime_data

    def unit_entities(key: str, unit: dict[str, Any]) -> list[Entity]:
        return [UnitPosition(data, key)]

    async_track_units(entry, data.units, async_add_entities, unit_entities)


class UnitPosition(FireOpsUnitEntity, TrackerEntity):
    """GPS-Position der Einheit."""

    _attr_source_type = SourceType.GPS

    def __init__(self, data: FireOpsRuntimeData, unit_key: str) -> None:
        """Entität anlegen."""
        super().__init__(data, unit_key, "position")

    @property
    def latitude(self) -> float | None:
        """Breitengrad."""
        value = self.unit.get("latitude")
        return float(value) if isinstance(value, (int, float)) else None

    @property
    def longitude(self) -> float | None:
        """Längengrad."""
        value = self.unit.get("longitude")
        return float(value) if isinstance(value, (int, float)) else None
