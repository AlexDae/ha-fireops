"""Aktionen (Services) der FireOPS-Integration.

- `fireops.set_absence`: Abwesenheit setzen (Ende Pflicht, Beginn optional)
- `fireops.end_absence`: Abwesenheit sofort beenden
- `fireops.create_operation`: Einsatz anlegen (Einsatzanlage)
- `fireops.close_operation`: Einsatz beenden (Einsatzanlage)

Die Abwesenheit braucht `absence:manage`, die Einsatzanlage das Häkchen
„Einsatzanlage erlauben“ und einen eigenen Token mit `operation:create`
(siehe operation_create.py). Die Einsatzanlage ist als Admin-Aktion
registriert: Benutzer ohne Admin-Rechte können sie nicht aufrufen;
Automationen und Skripte schon. Die Felder heißen wie in der FireOPS-API.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import (
    HomeAssistant,
    ServiceCall,
    ServiceResponse,
    SupportsResponse,
    callback,
)
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.service import async_register_admin_service
from homeassistant.util import dt as dt_util
import voluptuous as vol

from .const import (
    ATTR_CONFIG_ENTRY_ID,
    ATTR_ENDS_AT,
    ATTR_FREE_TIME,
    ATTR_OPERATION_ID,
    ATTR_SIMULATE,
    ATTR_STARTS_AT,
    DOMAIN,
    OPERATION_TYPES,
    SERVICE_CLOSE_OPERATION,
    SERVICE_CREATE_OPERATION,
    SERVICE_END_ABSENCE,
    SERVICE_SET_ABSENCE,
)

if TYPE_CHECKING:
    from . import FireOpsConfigEntry
    from .coordinator import AbsenceCoordinator
    from .operation_create import OperationCreator

SET_ABSENCE_SCHEMA = vol.Schema(
    {
        vol.Required(ATTR_CONFIG_ENTRY_ID): cv.string,
        vol.Required(ATTR_ENDS_AT): cv.datetime,
        vol.Optional(ATTR_STARTS_AT): cv.datetime,
    }
)
END_ABSENCE_SCHEMA = vol.Schema({vol.Required(ATTR_CONFIG_ENTRY_ID): cv.string})

ALL_SUB_TYCODS = [sub for subs in OPERATION_TYPES.values() for sub in subs]


def _text(max_length: int) -> Any:
    return vol.All(cv.string, vol.Length(max=max_length))


# Pflichtfelder OHNE Standardwert: Ein unvollständiger Aufruf löst nichts aus.
CREATE_OPERATION_SCHEMA = vol.Schema(
    {
        vol.Required(ATTR_CONFIG_ENTRY_ID): cv.string,
        vol.Required("tycod"): vol.In(list(OPERATION_TYPES)),
        vol.Required("sub_tycod"): vol.In(ALL_SUB_TYCODS),
        vol.Required("publish"): cv.boolean,
        vol.Required("full_chain"): cv.boolean,
        vol.Required("send_notification"): cv.boolean,
        vol.Optional("alarm_level"): vol.All(vol.Coerce(int), vol.Range(min=0, max=3)),
        vol.Optional("alarm_text"): _text(255),
        vol.Optional("talk_group"): _text(255),
        vol.Optional("address_street"): _text(255),
        vol.Optional("address_street_number"): _text(50),
        vol.Optional("address_postal_code"): _text(20),
        vol.Optional("address_postal_name"): _text(255),
        vol.Optional("latitude"): vol.All(
            vol.Coerce(float), vol.Range(min=-90, max=90)
        ),
        vol.Optional("longitude"): vol.All(
            vol.Coerce(float), vol.Range(min=-180, max=180)
        ),
        vol.Optional("caller_name"): _text(255),
        vol.Optional("caller_number"): _text(255),
        vol.Optional("notify_by_type"): cv.boolean,
        vol.Optional("notification_groups"): vol.Any(_text(2000), [_text(255)]),
        vol.Optional(ATTR_SIMULATE, default=False): cv.boolean,
    }
)

CLOSE_OPERATION_SCHEMA = vol.Schema(
    {
        vol.Required(ATTR_CONFIG_ENTRY_ID): cv.string,
        vol.Optional(ATTR_OPERATION_ID): cv.positive_int,
        vol.Optional(ATTR_FREE_TIME): cv.datetime,
    }
)


def _loaded_entry(hass: HomeAssistant, call: ServiceCall) -> FireOpsConfigEntry:
    """Geladenen FireOPS-Eintrag holen oder verständlich ablehnen."""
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
    return entry


def _absence_coordinator(hass: HomeAssistant, call: ServiceCall) -> AbsenceCoordinator:
    """Abwesenheits-Coordinator des gewählten Eintrags oder Ablehnung."""
    entry = _loaded_entry(hass, call)
    if entry.runtime_data.absence is None:
        raise ServiceValidationError(
            translation_domain=DOMAIN, translation_key="no_absence_permission"
        )
    return entry.runtime_data.absence


def _creator(hass: HomeAssistant, call: ServiceCall) -> OperationCreator:
    """Einsatzanlage des Eintrags – nur, wenn sie ausdrücklich erlaubt ist."""
    entry = _loaded_entry(hass, call)
    if entry.runtime_data.creator is None:
        raise ServiceValidationError(
            translation_domain=DOMAIN, translation_key="create_not_allowed"
        )
    return entry.runtime_data.creator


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

    async def create_operation(call: ServiceCall) -> ServiceResponse:
        creator = _creator(hass, call)
        data = {k: v for k, v in call.data.items() if k != ATTR_CONFIG_ENTRY_ID}
        result = await creator.async_create(data, call.context)
        return result if call.return_response else None

    async def close_operation(call: ServiceCall) -> ServiceResponse:
        creator = _creator(hass, call)
        result = await creator.async_close(
            call.data.get(ATTR_OPERATION_ID),
            call.data.get(ATTR_FREE_TIME),
            call.context,
        )
        return result if call.return_response else None

    # Admin-Aktionen: Einsätze anlegen/beenden hat Sicherheitsfolgen.
    async_register_admin_service(
        hass,
        DOMAIN,
        SERVICE_CREATE_OPERATION,
        create_operation,
        schema=CREATE_OPERATION_SCHEMA,
        supports_response=SupportsResponse.OPTIONAL,
    )
    async_register_admin_service(
        hass,
        DOMAIN,
        SERVICE_CLOSE_OPERATION,
        close_operation,
        schema=CLOSE_OPERATION_SCHEMA,
        supports_response=SupportsResponse.OPTIONAL,
    )
