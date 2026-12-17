"""Aktionen (Services) der FireOPS-Integration.

- `fireops.set_absence`: Abwesenheit setzen (Ende Pflicht, Beginn optional)
- `fireops.end_absence`: Abwesenheit sofort beenden

Beide brauchen einen Eintrag mit User-API-Token (Permission
`absence:manage`). Sie werden nie automatisch wiederholt.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant, ServiceCall, callback
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.util import dt as dt_util
import voluptuous as vol

from .const import (
    ATTR_CONFIG_ENTRY_ID,
    ATTR_ENDS_AT,
    ATTR_STARTS_AT,
    DOMAIN,
    SERVICE_END_ABSENCE,
    SERVICE_SET_ABSENCE,
)

if TYPE_CHECKING:
    from .coordinator import AbsenceCoordinator

SET_ABSENCE_SCHEMA = vol.Schema(
    {
        vol.Required(ATTR_CONFIG_ENTRY_ID): cv.string,
        vol.Required(ATTR_ENDS_AT): cv.datetime,
        vol.Optional(ATTR_STARTS_AT): cv.datetime,
    }
)
END_ABSENCE_SCHEMA = vol.Schema({vol.Required(ATTR_CONFIG_ENTRY_ID): cv.string})


def _absence_coordinator(hass: HomeAssistant, call: ServiceCall) -> AbsenceCoordinator:
    """Coordinator des gewählten Eintrags holen oder verständlich ablehnen."""
    entry_id = call.data[ATTR_CONFIG_ENTRY_ID]
    entry = hass.config_entries.async_get_entry(entry_id)
    if entry is None or entry.domain != DOMAIN:
        raise ServiceValidationError(
            translation_domain=DOMAIN, translation_key="entry_not_found"
        )
    if entry.state is not ConfigEntryState.LOADED:
        raise ServiceValidationError(
            translation_domain=DOMAIN, translation_key="entry_not_loaded"
        )
    if entry.runtime_data.absence is None:
        raise ServiceValidationError(
            translation_domain=DOMAIN, translation_key="no_user_api_token"
        )
    return entry.runtime_data.absence


@callback
def async_setup_services(hass: HomeAssistant) -> None:
    """Aktionen registrieren."""

    async def set_absence(call: ServiceCall) -> None:
        coordinator = _absence_coordinator(hass, call)
        ends_at = dt_util.as_local(call.data[ATTR_ENDS_AT])
        starts_at = call.data.get(ATTR_STARTS_AT)
        await coordinator.async_set_absence(
            ends_at, dt_util.as_local(starts_at) if starts_at else None
        )

    async def end_absence(call: ServiceCall) -> None:
        await _absence_coordinator(hass, call).async_end_absence()

    hass.services.async_register(
        DOMAIN, SERVICE_SET_ABSENCE, set_absence, schema=SET_ABSENCE_SCHEMA
    )
    hass.services.async_register(
        DOMAIN, SERVICE_END_ABSENCE, end_absence, schema=END_ABSENCE_SCHEMA
    )
