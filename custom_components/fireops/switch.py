"""Schalter „Abwesenheit“ (User API).

- Zustand: `an`, solange eine Abwesenheit aktiv ist (`is_absent`).
- Einschalten: Abwesenheit ab sofort für die in den Optionen eingestellte
  Dauer (Standard 8 Stunden) setzen – `POST /user/absence` mit `ends_at`.
- Ausschalten: Abwesenheit sofort beenden – `DELETE /user/absence`.

Für ein bestimmtes Ende gibt es zusätzlich „Abwesend bis“ (datetime.py)
und die Aktion `fireops.set_absence` (auch mit Beginn).

Laut API ersetzt jedes Einschalten alle noch offenen Abwesenheiten, und
Ausschalten beendet alle – auch eine bereits geplante.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from . import FireOpsConfigEntry
from .const import CONF_ABSENCE_DURATION, DEFAULT_ABSENCE_DURATION
from .coordinator import AbsenceCoordinator
from .entity import FireOpsAbsenceEntity

# Schreibende Aufrufe nacheinander, nie parallel.
PARALLEL_UPDATES = 1


async def async_setup_entry(
    hass: HomeAssistant,
    entry: FireOpsConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Schalter nur anlegen, wenn ein User-API-Token eingetragen ist."""
    if (absence := entry.runtime_data.absence) is not None:
        async_add_entities([AbsenceSwitch(absence)])


class AbsenceSwitch(FireOpsAbsenceEntity, SwitchEntity):
    """Bildet den Abwesenheitsstatus ab und schaltet ihn um."""

    # Kein eigener Name: die Entität heißt wie das Gerät („Abwesenheit“).
    _attr_name = None

    def __init__(self, coordinator: AbsenceCoordinator) -> None:
        """Entität anlegen."""
        super().__init__(coordinator, "absent")

    @property
    def is_on(self) -> bool:
        """True während einer aktiven Abwesenheit."""
        return self.coordinator.data.is_absent

    @property
    def duration(self) -> timedelta:
        """Dauer beim Einschalten laut Optionen."""
        hours = self.coordinator.config_entry.options.get(
            CONF_ABSENCE_DURATION, DEFAULT_ABSENCE_DURATION
        )
        return timedelta(hours=hours)

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Ab sofort abwesend für die eingestellte Dauer.

        Läuft bereits eine Abwesenheit, passiert nichts – sonst würde ein
        versehentliches Einschalten z. B. einen Urlaub auf 8 Stunden kürzen.
        """
        if self.coordinator.data is not None and self.coordinator.data.is_absent:
            return
        ends_at = dt_util.now().replace(microsecond=0) + self.duration
        await self.coordinator.async_set_absence(ends_at)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Abwesenheit beenden.

        Ist laut letzter Abfrage keine aktiv, passiert nichts – sonst würde
        ein Ausschalten im Zustand „aus“ eine geplante Abwesenheit löschen.
        Ist der Status unbekannt (Abfrage fehlgeschlagen), wird beendet.
        """
        if self.coordinator.data is not None and not self.coordinator.data.is_absent:
            return
        await self.coordinator.async_end_absence()

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Ende der aktiven Abwesenheit und Dauer beim Einschalten."""
        data = self.coordinator.data
        return {
            "ends_at": data.ends_at.isoformat()
            if data.is_absent and data.ends_at
            else None,
            "turn_on_duration_hours": self.duration.total_seconds() / 3600,
        }
