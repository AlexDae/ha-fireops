"""Diagnose-Download (Einstellungen › Geräte & Dienste › FireOPS › ⋮).

Die Datei landet oft in öffentlichen Fehlerberichten. Deshalb enthält sie
**keinen Token** (geschwärzt) und **keine Einsatzinhalte** – keine Adressen,
Namen, Telefonnummern oder Koordinaten –, sondern nur Zahlen, Zeitpunkte und
Zustände: Wie viele Einsätze/Fahrzeuge geliefert wurden, wann zuletzt, welche
Permissions erkannt wurden und die Statistik je API.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.const import CONF_API_TOKEN
from homeassistant.core import HomeAssistant

from .const import CONF_CREATE_TOKEN, CONF_USER_TOKEN
from .coordinator import FireOpsCoordinator
from .models import coordinate

if TYPE_CHECKING:
    from . import FireOpsConfigEntry

TO_REDACT = {CONF_API_TOKEN, CONF_CREATE_TOKEN, CONF_USER_TOKEN}


def _coordinator(coordinator: FireOpsCoordinator[Any] | None) -> dict[str, Any]:
    """Zustand eines Coordinators ohne Inhalte."""
    if coordinator is None:
        return {"enabled": False}
    interval = coordinator.update_interval
    return {
        "enabled": True,
        "last_update_success": coordinator.last_update_success,
        "last_exception": repr(coordinator.last_exception)
        if coordinator.last_exception
        else None,
        "update_interval_seconds": interval.total_seconds() if interval else None,
        "base_interval_seconds": coordinator.base_interval.total_seconds(),
        "data_updated": coordinator.data_updated.isoformat()
        if coordinator.data_updated
        else None,
        "showing_last_data_after_rate_limit": coordinator.rate_limited,
    }


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: FireOpsConfigEntry
) -> dict[str, Any]:
    """Diagnose eines Eintrags."""
    data = entry.runtime_data
    operations = data.operations.data
    units = data.units.data or {}
    return {
        "entry": {
            "version": f"{entry.version}.{entry.minor_version}",
            "data": async_redact_data(dict(entry.data), TO_REDACT),
            "options": dict(entry.options),
        },
        "operations": {
            **_coordinator(data.operations),
            "active_count": len(operations.active) if operations else None,
            "last_count": len(operations.last) if operations else None,
        },
        "export_events": {
            **_coordinator(data.export_events),
            "permitted": data.export_events.permitted,
            "count": len(data.export_events.data or []),
        },
        "units": {
            **_coordinator(data.units),
            "from_export": data.units.export_permitted,
            "operations_permitted": data.units.operations_permitted,
            "count": len(units),
            # Ohne Inhalte: nur, wie viele Fahrzeuge eine Position liefern
            # und in welcher Form (Zahl/Text/leer) – zur Fehlersuche.
            "with_position": sum(
                1
                for unit in units.values()
                if coordinate(unit.get("latitude"), 90) is not None
                and coordinate(unit.get("longitude"), 180) is not None
            ),
            "latitude_types": sorted(
                {type(unit.get("latitude")).__name__ for unit in units.values()}
            ),
        },
        "absence": _coordinator(data.absence),
        "create": {
            "allowed": data.creator is not None,
            "permission_confirmed": data.creator.permitted if data.creator else None,
        },
        "api_stats": {
            api: stats.as_dict() for api, stats in data.tracker.stats.items()
        },
    }
