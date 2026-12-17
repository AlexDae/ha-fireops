"""DataUpdateCoordinators: fragen die API zyklisch ab.

Es gibt bis zu drei Coordinators pro Config Entry:

| Coordinator          | Endpunkt                  | Intervall      | Token          |
|----------------------|---------------------------|----------------|----------------|
| OperationsCoordinator| GET /operations/active    | Option (30 s)  | Operations API |
| UnitsCoordinator     | GET /operations/units     | 65 s           | Operations API |
| AbsenceCoordinator   | GET /user/absence         | 5 min          | User API       |

Alle Entitäten eines Coordinators teilen sich eine Abfrage – wichtig wegen
der Rate Limits.

**Keine endlosen Versuche bei Anmeldefehlern:** Bei 401 (und 403 wegen
fehlender Permission) wird `ConfigEntryAuthFailed` geworfen. Home Assistant
plant dann für diesen Coordinator KEINE weitere Abfrage mehr ein und zeigt
„Erneut authentifizieren“. Erst ein neuer Token (Reauth) lädt den Eintrag
neu. Ausnahme Fahrzeuge: Fehlt nur `unit:read`, wird die Fahrzeug-Abfrage
dauerhaft abgeschaltet (Einsätze laufen weiter).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any

from homeassistant.const import CONF_SCAN_INTERVAL
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import (
    ConfigEntryAuthFailed,
    HomeAssistantError,
    ServiceValidationError,
)
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .api import (
    FireOpsAccountBlockedError,
    FireOpsAuthError,
    FireOpsClient,
    FireOpsConnectionError,
    FireOpsError,
    FireOpsNoFiredepartmentError,
    FireOpsPermissionError,
    FireOpsRateLimitError,
    FireOpsUnprocessableError,
)
from .const import (
    ABSENCE_SCAN_INTERVAL,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    LOGGER,
    UNITS_SCAN_INTERVAL,
)

if TYPE_CHECKING:
    from . import FireOpsConfigEntry

_OLDEST = datetime.min.replace(tzinfo=UTC)


def parse_datetime(value: Any) -> datetime | None:
    """ISO-8601-String der API in einen Zeitpunkt mit Zeitzone umwandeln."""
    if not isinstance(value, str) or not value:
        return None
    parsed = dt_util.parse_datetime(value)
    if parsed is None:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=dt_util.get_default_time_zone())
    return parsed


def translate_api_error(err: FireOpsError, what: str) -> Exception:
    """API-Fehler in den passenden Home-Assistant-Fehler übersetzen.

    - Anmeldefehler -> ConfigEntryAuthFailed (keine weiteren Abfragen, Reauth)
    - alles andere  -> UpdateFailed (neuer Versuch im nächsten Intervall bzw.
      nach `Retry-After`)
    """
    if isinstance(err, FireOpsAuthError):
        return ConfigEntryAuthFailed(f"{what}: Anmeldung fehlgeschlagen ({err})")
    if isinstance(err, FireOpsAccountBlockedError):
        return UpdateFailed(f"{what}: Benutzerkonto ist gesperrt ({err})")
    if isinstance(err, FireOpsNoFiredepartmentError):
        return UpdateFailed(f"{what}: Team hat keine Feuerwehr zugeordnet ({err})")
    if isinstance(err, FireOpsRateLimitError):
        return UpdateFailed(
            f"{what}: Rate Limit erreicht (Retry-After {err.retry_after} s)",
            retry_after=err.retry_after,
        )
    if isinstance(err, FireOpsConnectionError):
        return UpdateFailed(f"{what}: {err}")
    return UpdateFailed(f"{what}: {err}")


class FireOpsCoordinator[DataT](DataUpdateCoordinator[DataT]):
    """Gemeinsame Basis: stoppt das Abfragen nach einem Anmeldefehler."""

    config_entry: FireOpsConfigEntry

    def _api_error(self, err: FireOpsError, what: str) -> Exception:
        """Fehler übersetzen; bei Anmeldefehler Polling endgültig abschalten.

        Home Assistant plant nach `ConfigEntryAuthFailed` zwar selbst keine
        Abfrage mehr ein, startet aber neu, sobald eine Entität sich danach
        als Zuhörer anmeldet (z. B. beim Laden der Plattformen). Ohne
        Intervall gibt es auch dann keine weitere Abfrage. Erst ein neuer
        Token (Reauth/Neu konfigurieren) lädt den Eintrag mit frischen
        Coordinators neu.
        """
        if isinstance(err, FireOpsAuthError):
            self.update_interval = None
        return translate_api_error(err, what)


# ----------------------------------------------------------------------
# Einsätze
# ----------------------------------------------------------------------


@dataclass(frozen=True)
class OperationsData:
    """Ergebnis einer Abfrage der aktiven Einsätze."""

    operations: list[dict[str, Any]] = field(default_factory=list)

    @property
    def sorted(self) -> list[dict[str, Any]]:
        """Einsätze, zuletzt alarmierter zuerst."""
        return sorted(self.operations, key=_operation_sort_key, reverse=True)

    def slot(self, index: int) -> dict[str, Any] | None:
        """Einsatz auf Platz `index` (0 = neuester) oder None."""
        ordered = self.sorted
        return ordered[index] if index < len(ordered) else None


def _operation_sort_key(operation: dict[str, Any]) -> tuple[datetime, int]:
    """Alarmierungszeit, ersatzweise Anlagezeit; bei Gleichstand die ID."""
    for key in ("firstdispatch_time", "create_time", "created_at"):
        if parsed := parse_datetime(operation.get(key)):
            break
    else:
        parsed = _OLDEST
    op_id = operation.get("id")
    return parsed, op_id if isinstance(op_id, int) else 0


class OperationsCoordinator(FireOpsCoordinator[OperationsData]):
    """Fragt `GET /operations/active` im eingestellten Intervall ab."""

    def __init__(
        self, hass: HomeAssistant, entry: FireOpsConfigEntry, client: FireOpsClient
    ) -> None:
        """Coordinator mit dem Intervall aus den Optionen anlegen."""
        interval = entry.options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)
        super().__init__(
            hass,
            LOGGER,
            config_entry=entry,
            name=f"{DOMAIN}_operations",
            update_interval=timedelta(seconds=interval),
        )
        self.client = client

    async def _async_update_data(self) -> OperationsData:
        try:
            operations = await self.client.async_get_active_operations()
        except FireOpsError as err:
            raise self._api_error(err, "Aktive Einsätze") from err
        return OperationsData(operations=operations)


# ----------------------------------------------------------------------
# Fahrzeuge / Einheiten
# ----------------------------------------------------------------------


def unit_key(unit: dict[str, Any]) -> str | None:
    """Stabiler Schlüssel einer Einheit: `unid` (ELS-Kennung), sonst `id`."""
    if isinstance(unid := unit.get("unid"), str) and unid:
        return unid
    if isinstance(unit_id := unit.get("id"), int):
        return f"id{unit_id}"
    return None


class UnitsCoordinator(FireOpsCoordinator[dict[str, dict[str, Any]]]):
    """Fragt `GET /operations/units` ab. Daten: Schlüssel -> Einheit."""

    def __init__(
        self, hass: HomeAssistant, entry: FireOpsConfigEntry, client: FireOpsClient
    ) -> None:
        """Coordinator mit festem Intervall (Limit: 1 Request / Minute)."""
        super().__init__(
            hass,
            LOGGER,
            config_entry=entry,
            name=f"{DOMAIN}_units",
            update_interval=UNITS_SCAN_INTERVAL,
        )
        self.client = client
        # False, sobald die API meldet, dass `unit:read` fehlt.
        self.permitted = True

    async def _async_update_data(self) -> dict[str, dict[str, Any]]:
        try:
            units = await self.client.async_get_units()
        except FireOpsPermissionError:
            # Token darf Einsätze lesen, aber keine Fahrzeuge. Kein Grund für
            # eine erneute Anmeldung – Fahrzeug-Abfrage einfach abschalten,
            # statt alle 65 s erneut einen 403 zu kassieren.
            if self.permitted:
                LOGGER.warning(
                    "Dem Operations-Token fehlt die Permission unit:read. "
                    "Fahrzeuge werden nicht abgefragt. Neuen Token mit unit:read "
                    "anlegen und unter „Neu konfigurieren“ eintragen."
                )
            self.permitted = False
            self.update_interval = None
            return {}
        except FireOpsError as err:
            raise self._api_error(err, "Fahrzeuge") from err

        result: dict[str, dict[str, Any]] = {}
        for unit in units:
            if key := unit_key(unit):
                result[key] = unit
        return result


# ----------------------------------------------------------------------
# Abwesenheit (User API)
# ----------------------------------------------------------------------


@dataclass(frozen=True)
class AbsenceData:
    """Abwesenheitsstatus laut `GET /user/absence`."""

    is_absent: bool
    starts_at: datetime | None
    ends_at: datetime | None
    upcoming_starts_at: datetime | None
    upcoming_ends_at: datetime | None

    @classmethod
    def from_api(cls, data: dict[str, Any]) -> AbsenceData:
        """Aus der API-Antwort erzeugen."""
        return cls(
            is_absent=bool(data.get("is_absent")),
            starts_at=parse_datetime(data.get("starts_at")),
            ends_at=parse_datetime(data.get("ends_at")),
            upcoming_starts_at=parse_datetime(data.get("upcoming_starts_at")),
            upcoming_ends_at=parse_datetime(data.get("upcoming_ends_at")),
        )


class AbsenceCoordinator(FireOpsCoordinator[AbsenceData]):
    """Fragt `GET /user/absence` ab und setzt/beendet Abwesenheiten."""

    def __init__(
        self, hass: HomeAssistant, entry: FireOpsConfigEntry, client: FireOpsClient
    ) -> None:
        """Coordinator anlegen."""
        super().__init__(
            hass,
            LOGGER,
            config_entry=entry,
            name=f"{DOMAIN}_absence",
            update_interval=ABSENCE_SCAN_INTERVAL,
        )
        self.client = client

    async def _async_update_data(self) -> AbsenceData:
        try:
            data = await self.client.async_get_absence()
        except FireOpsError as err:
            raise self._api_error(err, "Abwesenheit") from err
        return AbsenceData.from_api(data)

    async def async_set_absence(
        self, ends_at: datetime, starts_at: datetime | None = None
    ) -> None:
        """Abwesenheit setzen (Button, Datum/Uhrzeit-Entität oder Aktion)."""
        await self._async_write(self.client.async_set_absence(ends_at, starts_at))

    async def async_end_absence(self) -> None:
        """Abwesenheit sofort beenden."""
        await self._async_write(self.client.async_end_absence())

    async def _async_write(self, call: Any) -> None:
        """Schreibende Anfrage ausführen, Fehler verständlich melden, neu laden.

        Schreibende Anfragen werden nie automatisch wiederholt. Bei einem
        Anmeldefehler wird der Reauth-Dialog gestartet und abgebrochen.
        """
        try:
            await call
        except FireOpsAuthError as err:
            self.config_entry.async_start_reauth(self.hass)
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="absence_auth_failed"
            ) from err
        except FireOpsAccountBlockedError as err:
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="account_blocked"
            ) from err
        except FireOpsUnprocessableError as err:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="absence_rejected",
                translation_placeholders={"message": str(err)},
            ) from err
        except FireOpsRateLimitError as err:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="rate_limited",
                translation_placeholders={"seconds": str(err.retry_after or "?")},
            ) from err
        except FireOpsError as err:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="cannot_connect",
                translation_placeholders={"message": str(err)},
            ) from err
        await self.async_request_refresh()
