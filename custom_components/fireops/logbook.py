"""Logbuch-Einträge für die Einsatzanlage.

Home Assistant zeigt die Ereignisse `fireops_operation_created` und
`fireops_operation_closed` damit im Logbuch an – samt der Automation, dem
Skript oder dem Benutzer, der die Aktion ausgelöst hat (über den Kontext).
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from homeassistant.core import Event, HomeAssistant, callback

from .const import DOMAIN, EVENT_OPERATION_CLOSED, EVENT_OPERATION_CREATED

# Schlüssel laut Logbuch-Plattform (homeassistant.components.logbook).
NAME = "name"
MESSAGE = "message"


@callback
def async_describe_events(
    hass: HomeAssistant,
    async_describe_event: Callable[[str, str, Callable[[Event], dict[str, Any]]], None],
) -> None:
    """Beschreibungen der eigenen Ereignisse registrieren."""

    @callback
    def describe_created(event: Event) -> dict[str, Any]:
        data = event.data
        return {
            NAME: "FireOPS",
            MESSAGE: (
                f"hat Einsatz {data.get('num_1')} angelegt "
                f"({data.get('tycod')} / {data.get('sub_tycod')})"
            ),
        }

    @callback
    def describe_closed(event: Event) -> dict[str, Any]:
        return {
            NAME: "FireOPS",
            MESSAGE: f"hat Einsatz {event.data.get('num_1')} beendet",
        }

    async_describe_event(DOMAIN, EVENT_OPERATION_CREATED, describe_created)
    async_describe_event(DOMAIN, EVENT_OPERATION_CLOSED, describe_closed)
