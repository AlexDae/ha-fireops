"""Gemeinsame Basisklasse aller FireOPS-Entitäten."""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import FireOpsCoordinator


class FireOpsEntity(CoordinatorEntity[FireOpsCoordinator]):
    """Hängt alle Entitäten an ein gemeinsames Gerät „FireOPS“."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: FireOpsCoordinator, key: str) -> None:
        """Entität mit stabiler unique_id anlegen."""
        super().__init__(coordinator)
        entry = coordinator.config_entry
        self._attr_translation_key = key
        self._attr_unique_id = f"{entry.entry_id}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name="FireOPS",
            manufacturer="FireOPS",
            entry_type=DeviceEntryType.SERVICE,
            configuration_url="https://einsatz.bfk-perg.at",
        )
