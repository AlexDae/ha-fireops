"""Datum/Uhrzeit „Abwesend bis“.

Ein neuer Wert setzt sofort eine Abwesenheit von jetzt bis zu diesem
Zeitpunkt (`POST /user/absence` nur mit `ends_at`). Laut API ersetzt das
alle noch offenen Abwesenheiten, auch eine geplante.
"""

from __future__ import annotations

from datetime import datetime

from homeassistant.components.datetime import DateTimeEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from . import FireOpsConfigEntry
from .coordinator import AbsenceCoordinator
from .entity import FireOpsAbsenceEntity

# Schreibende Aufrufe nacheinander, nie parallel.
PARALLEL_UPDATES = 1


async def async_setup_entry(
    hass: HomeAssistant,
    entry: FireOpsConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Entität nur anlegen, wenn ein User-API-Token eingetragen ist."""
    if (absence := entry.runtime_data.absence) is not None:
        async_add_entities([AbsentUntil(absence)])


class AbsentUntil(FireOpsAbsenceEntity, DateTimeEntity):
    """Ende der aktiven Abwesenheit; setzen = ab sofort abwesend bis dahin."""

    def __init__(self, coordinator: AbsenceCoordinator) -> None:
        """Entität anlegen."""
        super().__init__(coordinator, "absent_until")

    @property
    def native_value(self) -> datetime | None:
        """Ende der aktiven Abwesenheit oder leer."""
        data = self.coordinator.data
        return data.ends_at if data.is_absent else None

    async def async_set_value(self, value: datetime) -> None:
        """Abwesenheit ab sofort bis `value` setzen."""
        await self.coordinator.async_set_absence(dt_util.as_local(value))
