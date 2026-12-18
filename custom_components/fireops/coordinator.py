"""DataUpdateCoordinators: fragen die API zyklisch ab.

| Coordinator              | Endpunkte                                     | Intervall (Standard)        | Permission |
|--------------------------|-----------------------------------------------|-----------------------------|------------|
| OperationsCoordinator    | /operations/active + /operations/last         | Operations API (5 s)        | operation:read (Pflicht) |
| ExportEventsCoordinator  | /ooelfv/export/events                         | ÖÖLFV-API (5 s)             | event:export |
| UnitsCoordinator         | /ooelfv/export/units, sonst /operations/units | wie Quell-API, mind. 60 s   | event:export bzw. unit:read |
| AbsenceCoordinator       | /user/absence                                 | User API (1 s)              | absence:manage |

**Keine endlosen Versuche:**
- Anmeldefehler (401, oder 403 bei Pflicht-Permission) -> Polling dieses
  Coordinators endgültig aus + `ConfigEntryAuthFailed` (Reauth-Dialog).
- Fehlt eine optionale Permission (403) -> dieser Teil wird abgeschaltet,
  nie wieder abgefragt, und es erscheint ein Reparatur-Hinweis.
- 429 -> nächste Abfrage frühestens nach `Retry-After`. Bis dahin bleiben
  die letzten Daten sichtbar (höchstens `STALE_DATA_LIMIT` alt).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any

from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import (
    ConfigEntryAuthFailed,
    HomeAssistantError,
    ServiceValidationError,
)
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .api import (
    FireOpsAccountBlockedError,
    FireOpsAuthError,
    FireOpsClient,
    FireOpsError,
    FireOpsNoFiredepartmentError,
    FireOpsPermissionError,
    FireOpsRateLimitError,
    FireOpsUnprocessableError,
)
from .const import (
    CONF_EXPORT_INTERVAL,
    CONF_OPERATIONS_INTERVAL,
    CONF_UNITS_INTERVAL,
    CONF_USER_INTERVAL,
    DOMAIN,
    INTERVALS,
    LOGGER,
    MAX_INTERVAL,
    PERMISSION_ABSENCE_MANAGE,
    PERMISSION_EVENT_EXPORT,
    PERMISSION_UNIT_READ,
    RETRY_AFTER_MARGIN,
    STALE_DATA_LIMIT,
    UNIT_READ_RECHECK,
)
from .models import OperationsData, parse_datetime, unit_key
from .tracking import RequestTracker

if TYPE_CHECKING:
    from . import FireOpsConfigEntry

ALL_PERMISSION_ISSUES = (
    PERMISSION_UNIT_READ,
    PERMISSION_EVENT_EXPORT,
    PERMISSION_ABSENCE_MANAGE,
)


def permission_issue_id(entry: FireOpsConfigEntry, permission: str) -> str:
    """ID des Reparatur-Hinweises je Eintrag und Permission."""
    return f"{entry.entry_id}_missing_{permission}"


def create_permission_issue(
    hass: HomeAssistant, entry: FireOpsConfigEntry, permission: str
) -> None:
    """Reparatur-Hinweis „Dem Token fehlt …“ anlegen (einmal je Permission)."""
    ir.async_create_issue(
        hass,
        DOMAIN,
        permission_issue_id(entry, permission),
        is_fixable=False,
        is_persistent=False,
        severity=ir.IssueSeverity.WARNING,
        translation_key=f"missing_{permission}",
        learn_more_url="https://einsatz.bfk-perg.at/user/api-tokens",
    )


def delete_permission_issues(hass: HomeAssistant, entry: FireOpsConfigEntry) -> None:
    """Alle Berechtigungs-Hinweise des Eintrags löschen (beim Start/Entladen)."""
    for permission in ALL_PERMISSION_ISSUES:
        ir.async_delete_issue(hass, DOMAIN, permission_issue_id(entry, permission))


def translate_api_error(err: FireOpsError) -> Exception:
    """API-Fehler in den passenden, übersetzten Home-Assistant-Fehler."""
    if isinstance(err, FireOpsAuthError):
        return ConfigEntryAuthFailed(
            translation_domain=DOMAIN, translation_key="auth_failed"
        )
    if isinstance(err, FireOpsAccountBlockedError):
        return UpdateFailed(
            translation_domain=DOMAIN, translation_key="account_blocked"
        )
    if isinstance(err, FireOpsNoFiredepartmentError):
        return UpdateFailed(
            translation_domain=DOMAIN, translation_key="no_firedepartment"
        )
    if isinstance(err, FireOpsRateLimitError):
        if err.retry_after is None:
            return UpdateFailed(
                translation_domain=DOMAIN, translation_key="rate_limited_unknown"
            )
        return UpdateFailed(
            translation_domain=DOMAIN,
            translation_key="rate_limited",
            translation_placeholders={"seconds": str(err.retry_after)},
            retry_after=err.retry_after,
        )
    return UpdateFailed(
        translation_domain=DOMAIN,
        translation_key="cannot_connect",
        translation_placeholders={"message": str(err)},
    )


class FireOpsCoordinator[DataT](DataUpdateCoordinator[DataT]):
    """Gemeinsame Basis: Intervall, Fehlerübersetzung, Rate Limits, Statistik."""

    config_entry: FireOpsConfigEntry

    def __init__(
        self,
        hass: HomeAssistant,
        entry: FireOpsConfigEntry,
        client: FireOpsClient,
        tracker: RequestTracker,
        name: str,
        interval: timedelta,
    ) -> None:
        """Coordinator mit Grund-Intervall anlegen."""
        super().__init__(
            hass,
            LOGGER,
            config_entry=entry,
            name=f"{DOMAIN}_{name}",
            update_interval=interval,
        )
        self.client = client
        self.tracker = tracker
        self.base_interval = interval
        # Zeitpunkt der letzten erfolgreich geladenen Daten („Datenstand“).
        self.data_updated: datetime | None = None
        # True, solange wegen Rate Limit die letzten Daten gezeigt werden.
        self.rate_limited = False

    @callback
    def _async_refresh_finished(self) -> None:
        """Nach jeder Abfrage (auch fehlgeschlagener) die Diagnose aktualisieren."""
        self.tracker.async_notify()

    def _success(self, data: DataT) -> DataT:
        """Neue Daten übernehmen; ein Rate-Limit-Aufschub endet."""
        self.data_updated = dt_util.utcnow()
        self.rate_limited = False
        if self.update_interval is not None:
            self.update_interval = self.base_interval
        return data

    def _data_fresh(self) -> bool:
        """Sind die vorhandenen Daten jung genug, um sie weiter zu zeigen?"""
        if self.data is None or self.data_updated is None:
            return False
        limit = max(STALE_DATA_LIMIT, 3 * self.base_interval)
        return dt_util.utcnow() - self.data_updated <= limit

    def _rate_limited(self, err: FireOpsRateLimitError) -> DataT:
        """HTTP 429 (oder Mindestabstand): letzte Daten behalten, später fragen.

        Die Entitäten bleiben verfügbar, solange die Daten nicht älter als
        `STALE_DATA_LIMIT` (bzw. 3 Intervalle) sind. Die nächste Abfrage kommt
        nach `Retry-After` + 1 s; ohne Angabe nach dem Intervall, mind. 60 s.
        Gibt es keine (jungen) Daten, wird die Abfrage als fehlgeschlagen
        gemeldet – die Entitäten werden „nicht verfügbar“.
        """
        if not self._data_fresh():
            raise self._api_error(err)
        if err.retry_after is not None:
            # Server-Angabe plus Reserve; lokal ist sie schon aufgerundet.
            margin = 0 if err.local else RETRY_AFTER_MARGIN
            delay = timedelta(seconds=max(1, err.retry_after + margin))
        else:
            delay = max(self.base_interval, timedelta(seconds=60))
        if self.update_interval is not None:
            self.update_interval = delay
        self.rate_limited = True
        LOGGER.debug(
            "%s: Rate Limit (%s), zeige letzte Daten, nächste Abfrage in %s",
            self.name,
            "lokal" if err.local else "Server",
            delay,
        )
        return self.data

    def _api_error(self, err: FireOpsError) -> Exception:
        """Fehler übersetzen; bei Anmeldefehler Polling endgültig abschalten.

        Home Assistant plant nach `ConfigEntryAuthFailed` zwar selbst keine
        Abfrage mehr ein, startet aber neu, sobald sich danach eine Entität
        als Zuhörer anmeldet. Ohne Intervall bleibt es dabei. Erst ein neuer
        Token lädt den Eintrag mit frischen Coordinators neu.
        """
        self.rate_limited = False
        if isinstance(err, FireOpsAuthError):
            self.update_interval = None
        elif self.update_interval is not None:
            self.update_interval = self.base_interval
        return translate_api_error(err)

    def _disable(self, permission: str) -> None:
        """Teil wegen fehlender Permission abschalten – einmal, ohne Wiederholung."""
        self.update_interval = None
        create_permission_issue(self.hass, self.config_entry, permission)


def option_interval(entry: FireOpsConfigEntry, key: str) -> timedelta:
    """Intervall aus den Optionen, begrenzt auf Minimum und Maximum."""
    default, minimum = INTERVALS[key]
    seconds = int(entry.options.get(key, default))
    return timedelta(seconds=min(MAX_INTERVAL, max(minimum, seconds)))


# ----------------------------------------------------------------------
# Einsätze (Operations API)
# ----------------------------------------------------------------------


class OperationsCoordinator(FireOpsCoordinator[OperationsData]):
    """Aktive und letzte Einsätze – der schnelle Auslöser."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry: FireOpsConfigEntry,
        client: FireOpsClient,
        tracker: RequestTracker,
    ) -> None:
        """Coordinator mit dem Intervall der Operations API anlegen."""
        super().__init__(
            hass,
            entry,
            client,
            tracker,
            "operations",
            option_interval(entry, CONF_OPERATIONS_INTERVAL),
        )

    async def _async_update_data(self) -> OperationsData:
        try:
            active = await self.client.async_get_active_operations()
        except FireOpsRateLimitError as err:
            return self._rate_limited(err)
        except FireOpsError as err:
            raise self._api_error(err) from err
        try:
            last = await self.client.async_get_last_operations()
        except FireOpsRateLimitError as err:
            if self.data is None:
                raise self._api_error(err) from err
            # Die aktiven Einsätze sind frisch – nur die Liste der letzten
            # Einsätze kommt diesmal aus der vorigen Abfrage.
            LOGGER.debug("Rate Limit auf /operations/last, nutze vorige Liste")
            last = self.data.last
        except FireOpsError as err:
            raise self._api_error(err) from err
        return self._success(OperationsData(active=active, last=last))


# ----------------------------------------------------------------------
# ÖÖLFV-Einsätze
# ----------------------------------------------------------------------


class ExportEventsCoordinator(FireOpsCoordinator[list[dict[str, Any]]]):
    """Einsatzdetails aus der ÖÖLFV-Export-API (langsam, optional)."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry: FireOpsConfigEntry,
        client: FireOpsClient,
        tracker: RequestTracker,
    ) -> None:
        """Coordinator mit dem Intervall der ÖÖLFV-API anlegen."""
        super().__init__(
            hass,
            entry,
            client,
            tracker,
            "export_events",
            option_interval(entry, CONF_EXPORT_INTERVAL),
        )
        self.permitted = True

    @property
    def events(self) -> list[dict[str, Any]]:
        """Zuletzt erfolgreich geladene Einsätze (leer, wenn nicht verfügbar)."""
        if not self.permitted or not self.last_update_success:
            return []
        return self.data or []

    async def _async_update_data(self) -> list[dict[str, Any]]:
        try:
            events = await self.client.async_get_export_events()
        except FireOpsPermissionError as err:
            self.permitted = False
            self._disable(PERMISSION_EVENT_EXPORT)
            raise UpdateFailed(
                translation_domain=DOMAIN,
                translation_key="missing_permission",
                translation_placeholders={"permission": "event:export"},
            ) from err
        except FireOpsRateLimitError as err:
            return self._rate_limited(err)
        except FireOpsError as err:
            raise self._api_error(err) from err
        return self._success(events)


# ----------------------------------------------------------------------
# Fahrzeuge
# ----------------------------------------------------------------------


class UnitsCoordinator(FireOpsCoordinator[dict[str, dict[str, Any]]]):
    """Fahrzeuge: bevorzugt aus der ÖÖLFV-API (mit Position), sonst Operations API."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry: FireOpsConfigEntry,
        client: FireOpsClient,
        tracker: RequestTracker,
    ) -> None:
        """Coordinator anlegen (Limit beider Quellen: 1 Request / Minute)."""
        super().__init__(
            hass,
            entry,
            client,
            tracker,
            "units",
            option_interval(entry, CONF_UNITS_INTERVAL),
        )
        self.export_permitted = True
        # Ein früher (auch vor einem Neuladen) erkanntes Fehlen von unit:read gilt.
        self.operations_permitted = tracker.unit_read is not False
        self.memory = tracker.units
        # Wird gerufen, wenn ein Fahrzeug-Gerät gelöscht wurde (siehe
        # async_track_units), damit es bei Wiederkehr neu angelegt wird.
        self._forget_listeners: list[Callable[[str], None]] = []

    @callback
    def async_add_forget_listener(
        self, listener: Callable[[str], None]
    ) -> Callable[[], None]:
        """Zuhörer für gelöschte Fahrzeuge anmelden; liefert die Abmeldung."""
        self._forget_listeners.append(listener)
        return lambda: self._forget_listeners.remove(listener)

    @callback
    def async_forget_unit(self, unit_key: str) -> None:
        """Fahrzeug-Gerät wurde gelöscht: Plattformen vergessen es."""
        for listener in list(self._forget_listeners):
            listener(unit_key)

    @property
    def permitted(self) -> bool:
        """Mindestens eine Quelle für Fahrzeuge ist erlaubt."""
        return self.export_permitted or self.operations_permitted

    async def _async_check_unit_read(self) -> None:
        """`unit:read` prüfen, obwohl die Fahrzeuge aus der ÖÖLFV kommen.

        Nur für den Diagnose-Sensor „Berechtigung unit:read“ und als Wissen für
        den Fall, dass `event:export` später wegfällt. Eine einzige Anfrage an
        `/operations/units` (eigenes Limit, 1/Minute); klappt sie wegen Rate
        Limit o. Ä. nicht, frühestens nach `UNIT_READ_RECHECK` erneut. Ist das
        Ergebnis bekannt, wird nie wieder gefragt (bis zum HA-Neustart).
        """
        tracker = self.tracker
        if tracker.unit_read is not None:
            return
        now = dt_util.utcnow()
        if (
            tracker.unit_read_checked is not None
            and now - tracker.unit_read_checked < UNIT_READ_RECHECK
        ):
            return
        tracker.unit_read_checked = now
        try:
            await self.client.async_get_units()
        except FireOpsPermissionError:
            tracker.unit_read = False
            self.operations_permitted = False
        except FireOpsError as err:
            LOGGER.debug("Prüfung von unit:read nicht möglich: %s", err)
        else:
            tracker.unit_read = True

    def restore_from_memory(self) -> bool:
        """Fahrzeugdaten von vor dem Neuladen übernehmen (falls vorhanden)."""
        if self.memory.data is None:
            return False
        self.async_set_updated_data(self.memory.data)
        self.data_updated = self.memory.data_time
        return True

    async def _async_update_data(self) -> dict[str, dict[str, Any]]:
        units: list[dict[str, Any]] | None = None
        if self.export_permitted:
            try:
                units = await self.client.async_get_export_units()
            except FireOpsPermissionError:
                LOGGER.info(
                    "Token ohne event:export – Fahrzeuge aus der Operations API"
                )
                self.export_permitted = False
                create_permission_issue(
                    self.hass, self.config_entry, PERMISSION_EVENT_EXPORT
                )
            except FireOpsRateLimitError as err:
                return self._rate_limited(err)
            except FireOpsError as err:
                raise self._api_error(err) from err

        if units is None and self.operations_permitted:
            try:
                units = await self.client.async_get_units()
                self.tracker.unit_read = True
            except FireOpsPermissionError:
                self.operations_permitted = False
                self.tracker.unit_read = False
            except FireOpsRateLimitError as err:
                return self._rate_limited(err)
            except FireOpsError as err:
                raise self._api_error(err) from err

        if units is None:
            # Weder event:export noch unit:read: Fahrzeuge dauerhaft aus.
            self._disable(PERMISSION_UNIT_READ)
            raise UpdateFailed(
                translation_domain=DOMAIN,
                translation_key="missing_permission",
                translation_placeholders={"permission": "unit:read / event:export"},
            )

        if self.export_permitted:
            await self._async_check_unit_read()

        result: dict[str, dict[str, Any]] = {}
        for unit in units:
            if key := unit_key(unit):
                result[key] = unit
        self._success(result)
        self.memory.data = result
        self.memory.data_time = self.data_updated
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
        self,
        hass: HomeAssistant,
        entry: FireOpsConfigEntry,
        client: FireOpsClient,
        tracker: RequestTracker,
    ) -> None:
        """Coordinator mit dem Intervall der User API anlegen."""
        super().__init__(
            hass,
            entry,
            client,
            tracker,
            "absence",
            option_interval(entry, CONF_USER_INTERVAL),
        )
        self.permitted = True

    async def _async_update_data(self) -> AbsenceData:
        try:
            data = await self.client.async_get_absence()
        except FireOpsPermissionError as err:
            self.permitted = False
            self._disable(PERMISSION_ABSENCE_MANAGE)
            raise UpdateFailed(
                translation_domain=DOMAIN,
                translation_key="missing_permission",
                translation_placeholders={"permission": "absence:manage"},
            ) from err
        except FireOpsRateLimitError as err:
            return self._rate_limited(err)
        except FireOpsError as err:
            raise self._api_error(err) from err
        return self._success(AbsenceData.from_api(data))

    async def async_set_absence(
        self, ends_at: datetime, starts_at: datetime | None = None
    ) -> None:
        """Abwesenheit setzen (Schalter, Datum/Uhrzeit-Entität oder Aktion)."""
        await self._async_write(self.client.async_set_absence(ends_at, starts_at))

    async def async_end_absence(self) -> None:
        """Abwesenheit sofort beenden."""
        await self._async_write(self.client.async_end_absence())

    async def _async_write(self, call: Any) -> None:
        """Schreibende Anfrage ausführen, Fehler verständlich melden, neu laden.

        Schreibende Anfragen werden nie automatisch wiederholt. Bei einem
        Anmeldefehler wird der Reauth-Dialog gestartet.
        """
        try:
            await call
        except FireOpsPermissionError as err:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="missing_permission",
                translation_placeholders={"permission": "absence:manage"},
            ) from err
        except FireOpsAuthError as err:
            self.config_entry.async_start_reauth(self.hass)
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="auth_failed"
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
            if err.retry_after is None:
                raise HomeAssistantError(
                    translation_domain=DOMAIN, translation_key="rate_limited_unknown"
                ) from err
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="rate_limited",
                translation_placeholders={"seconds": str(err.retry_after)},
            ) from err
        except FireOpsError as err:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="cannot_connect",
                translation_placeholders={"message": str(err)},
            ) from err
        await self.async_request_refresh()
