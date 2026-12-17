"""Binärsensor „Einsatz aktiv“."""

from __future__ import annotations

from homeassistant.components.binary_sensor import BinarySensorEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import FireOpsConfigEntry
from .coordinator import FireOpsCoordinator
from .entity import FireOpsEntity

# Die Plattform liest nur aus dem Coordinator, daher keine Parallel-Limits.
PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: FireOpsConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Binärsensor anlegen."""
    async_add_entities([FireOpsOperationActiveSensor(entry.runtime_data)])


class FireOpsOperationActiveSensor(FireOpsEntity, BinarySensorEntity):
    """`on`, solange mindestens ein Einsatz der Feuerwehr aktiv ist.

    Das ist der empfohlene Trigger für Automationen (z. B. Licht an,
    Ansage, Benachrichtigung).
    """

    def __init__(self, coordinator: FireOpsCoordinator) -> None:
        """Entität anlegen."""
        super().__init__(coordinator, "operation_active")

    @property
    def is_on(self) -> bool:
        """True, wenn die API mindestens einen aktiven Einsatz liefert."""
        return bool(self.coordinator.data.operations)
