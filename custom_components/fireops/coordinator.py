"""DataUpdateCoordinator: fragt die aktiven Einsätze zyklisch ab.

Alle Entitäten teilen sich diesen einen Coordinator. Dadurch gibt es pro
Abfrage-Intervall genau einen API-Request, egal wie viele Entitäten es gibt.
Das ist wegen des Rate Limits (1 Request / 5 s pro Account) wichtig.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any

from homeassistant.const import CONF_SCAN_INTERVAL
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .api import (
    FireOpsAccountBlockedError,
    FireOpsAuthError,
    FireOpsClient,
    FireOpsConnectionError,
    FireOpsNoFiredepartmentError,
    FireOpsRateLimitError,
)
from .const import DEFAULT_SCAN_INTERVAL, DOMAIN, LOGGER

if TYPE_CHECKING:
    from . import FireOpsConfigEntry

_OLDEST = datetime.min.replace(tzinfo=UTC)


@dataclass(frozen=True)
class FireOpsData:
    """Ergebnis einer Abfrage."""

    operations: list[dict[str, Any]] = field(default_factory=list)

    @property
    def current(self) -> dict[str, Any] | None:
        """Der „aktuelle“ Einsatz: bei mehreren der zuletzt alarmierte."""
        if not self.operations:
            return None
        return max(self.operations, key=_sort_key)


def _sort_key(operation: dict[str, Any]) -> tuple[datetime, int]:
    """Sortierschlüssel: Alarmierungszeit, ersatzweise Anlagezeit, dann ID."""
    for key in ("firstdispatch_time", "create_time", "created_at"):
        value = operation.get(key)
        if isinstance(value, str) and (parsed := dt_util.parse_datetime(value)):
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=dt_util.get_default_time_zone())
            break
    else:
        parsed = _OLDEST
    op_id = operation.get("id")
    return parsed, op_id if isinstance(op_id, int) else 0


class FireOpsCoordinator(DataUpdateCoordinator[FireOpsData]):
    """Holt `GET /operations/active` im eingestellten Intervall."""

    config_entry: FireOpsConfigEntry

    def __init__(
        self,
        hass: HomeAssistant,
        config_entry: FireOpsConfigEntry,
        client: FireOpsClient,
    ) -> None:
        """Coordinator mit dem Intervall aus den Optionen anlegen."""
        interval = config_entry.options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)
        super().__init__(
            hass,
            LOGGER,
            config_entry=config_entry,
            name=DOMAIN,
            update_interval=timedelta(seconds=interval),
        )
        self.client = client

    async def _async_update_data(self) -> FireOpsData:
        """Einsätze abrufen und API-Fehler in HA-Fehler übersetzen.

        - Token ungültig/Permission fehlt -> ConfigEntryAuthFailed. HA startet
          dann den „Erneut authentifizieren“-Dialog.
        - Alles andere -> UpdateFailed. Die Entitäten werden kurz
          „nicht verfügbar“ und beim nächsten Intervall wird neu versucht.
        """
        try:
            operations = await self.client.async_get_active_operations()
        except FireOpsAuthError as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except FireOpsAccountBlockedError as err:
            raise UpdateFailed(f"Benutzerkonto ist gesperrt: {err}") from err
        except FireOpsNoFiredepartmentError as err:
            raise UpdateFailed(
                f"Dem Team des Benutzers ist keine Feuerwehr zugeordnet: {err}"
            ) from err
        except FireOpsRateLimitError as err:
            raise UpdateFailed(
                f"Rate Limit der FireOPS-API erreicht (Retry-After: {err.retry_after} s)"
            ) from err
        except FireOpsConnectionError as err:
            raise UpdateFailed(str(err)) from err

        return FireOpsData(operations=operations)
