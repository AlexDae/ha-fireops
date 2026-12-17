"""Button „Abwesenheit beenden“ (`DELETE /user/absence`)."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import FireOpsConfigEntry
from .coordinator import AbsenceCoordinator
from .entity import FireOpsAbsenceEntity

PARALLEL_UPDATES = 1


async def async_setup_entry(
    hass: HomeAssistant,
    entry: FireOpsConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Button nur anlegen, wenn ein User-API-Token eingetragen ist."""
    if (absence := entry.runtime_data.absence) is not None:
        async_add_entities([EndAbsenceButton(absence)])


class EndAbsenceButton(FireOpsAbsenceEntity, ButtonEntity):
    """Beendet alle laufenden und geplanten Abwesenheiten sofort."""

    def __init__(self, coordinator: AbsenceCoordinator) -> None:
        """Entität anlegen."""
        super().__init__(coordinator, "end_absence")

    @property
    def available(self) -> bool:
        """Auch bedienbar, wenn die letzte Abfrage fehlschlug (z. B. Rate Limit)."""
        return True

    async def async_press(self) -> None:
        """Abwesenheit beenden."""
        await self.coordinator.async_end_absence()
