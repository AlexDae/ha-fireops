"""Einsatzort auf der Karte – je Einsatz-Gerät.

Home Assistant zeigt `geo_location`-Entitäten auf der Karte. Der Zustand ist
die Entfernung vom Zuhause (laut HA-Einstellungen) in Kilometern.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from homeassistant.components.geo_location import GeolocationEvent
from homeassistant.const import UnitOfLength
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util.location import distance

from .const import DOMAIN, SLOT_CURRENT, SLOT_PREVIOUS
from .entity import FireOpsOperationEntity

if TYPE_CHECKING:
    from . import FireOpsConfigEntry, FireOpsRuntimeData

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: FireOpsConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Einsatzort für „Aktueller Einsatz“ und „Letzter Einsatz“ anlegen."""
    data = entry.runtime_data
    async_add_entities(
        [OperationLocation(data, SLOT_CURRENT), OperationLocation(data, SLOT_PREVIOUS)]
    )


class OperationLocation(FireOpsOperationEntity, GeolocationEvent):
    """Koordinaten des Einsatzes; Zustand = Entfernung zum Zuhause."""

    _attr_source = DOMAIN
    _attr_unit_of_measurement = UnitOfLength.KILOMETERS

    def __init__(self, data: FireOpsRuntimeData, slot: str) -> None:
        """Entität anlegen."""
        super().__init__(data, slot, "operation_location")

    @property
    def latitude(self) -> float | None:
        """Breitengrad des Einsatzortes."""
        return view.latitude if (view := self.view) else None

    @property
    def longitude(self) -> float | None:
        """Längengrad des Einsatzortes."""
        return view.longitude if (view := self.view) else None

    @property
    def distance(self) -> float | None:
        """Entfernung vom Zuhause in km."""
        lat, lon = self.latitude, self.longitude
        if lat is None or lon is None:
            return None
        meters = distance(
            self.hass.config.latitude, self.hass.config.longitude, lat, lon
        )
        return round(meters / 1000, 1) if meters is not None else None
