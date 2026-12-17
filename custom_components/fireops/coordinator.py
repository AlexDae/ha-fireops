"""DataUpdateCoordinators: fragen die API zyklisch ab.

| Coordinator              | Endpunkte                                  | Intervall     | Permission |
|--------------------------|--------------------------------------------|---------------|------------|
| OperationsCoordinator    | /operations/active + /operations/last      | Option (30 s) | operation:read (Pflicht) |
| ExportEventsCoordinator  | /ooelfv/export/events                      | 30 s          | event:export |
| UnitsCoordinator         | /ooelfv/export/units, sonst /operations/units | 65 s       | event:export bzw. unit:read |
| AbsenceCoordinator       | /user/absence                              | 5 min         | absence:manage |

**Keine endlosen Versuche:**
- Anmeldefehler (401, oder 403 bei Pflicht-Permission) -> Polling dieses
  Coordinators endgültig aus + `ConfigEntryAuthFailed` (Reauth-Dialog).
- Fehlt eine optionale Permission (403) -> dieser Teil wird abgeschaltet,
  nie wieder abgefragt, und es erscheint ein Reparatur-Hinweis.
- 429 -> nächste Abfrage frühestens nach `Retry-After`.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any

from homeassistant.const import CONF_SCAN_INTERVAL
from homeassistant.core import HomeAssistant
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
    ABSENCE_SCAN_INTERVAL,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    EXPORT_EVENTS_SCAN_INTERVAL,
    LOGGER,
    PERMISSION_ABSENCE_MANAGE,
    PERMISSION_EVENT_EXPORT,
    PERMISSION_UNIT_READ,
    UNITS_SCAN_INTERVAL,
)
from .models import OperationsData, parse_datetime, unit_key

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
    """Gemeinsame Basis: Fehlerübersetzung, Polling-Stopp, Berechtigungen."""

    config_entry: FireOpsConfigEntry

    def _api_error(self, err: FireOpsError) -> Exception:
        """Fehler übersetzen; bei Anmeldefehler Polling endgültig abschalten.

        Home Assistant plant nach `ConfigEntryAuthFailed` zwar selbst keine
        Abfrage mehr ein, startet aber neu, sobald sich danach eine Entität
        als Zuhörer anmeldet. Ohne Intervall bleibt es dabei. Erst ein neuer
        Token lädt den Eintrag mit frischen Coordinators neu.
        """
        if isinstance(err, FireOpsAuthError):
            self.update_interval = None
        return translate_api_error(err)

    def _disable(self, permission: str) -> None:
        """Teil wegen fehlender Permission abschalten – einmal, ohne Wiederholung."""
        self.update_interval = None
        create_permission_issue(self.hass, self.config_entry, permission)


# ----------------------------------------------------------------------
# Einsätze (Operations API)
# ----------------------------------------------------------------------


class OperationsCoordinator(FireOpsCoordinator[OperationsData]):
    """Aktive und letzte Einsätze – der schnelle Auslöser."""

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
            active = await self.client.async_get_active_operations()
            last = await self.client.async_get_last_operations()
        except FireOpsError as err:
            raise self._api_error(err) from err
        return OperationsData(active=active, last=last)


# ----------------------------------------------------------------------
# ÖÖLFV-Einsätze
# ----------------------------------------------------------------------


class ExportEventsCoordinator(FireOpsCoordinator[list[dict[str, Any]]]):
    """Einsatzdetails aus der ÖÖLFV-Export-API (langsam, optional)."""

    def __init__(
        self, hass: HomeAssistant, entry: FireOpsConfigEntry, client: FireOpsClient
    ) -> None:
        """Coordinator anlegen."""
        super().__init__(
            hass,
            LOGGER,
            config_entry=entry,
            name=f"{DOMAIN}_export_events",
            update_interval=EXPORT_EVENTS_SCAN_INTERVAL,
        )
        self.client = client
        self.permitted = True

    @property
    def events(self) -> list[dict[str, Any]]:
        """Zuletzt erfolgreich geladene Einsätze (leer, wenn nicht verfügbar)."""
        if not self.permitted or not self.last_update_success:
            return []
        return self.data or []

    async def _async_update_data(self) -> list[dict[str, Any]]:
        try:
            return await self.client.async_get_export_events()
        except FireOpsPermissionError as err:
            self.permitted = False
            self._disable(PERMISSION_EVENT_EXPORT)
            raise UpdateFailed(
                translation_domain=DOMAIN,
                translation_key="missing_permission",
                translation_placeholders={"permission": "event:export"},
            ) from err
        except FireOpsError as err:
            raise self._api_error(err) from err


# ----------------------------------------------------------------------
# Fahrzeuge
# ----------------------------------------------------------------------


@dataclass
class UnitsMemory:
    """Was der Fahrzeug-Coordinator über ein Neuladen des Eintrags hinweg weiß.

    Hintergrund: Beide Fahrzeug-Endpunkte erlauben nur 1 Anfrage pro Minute.
    Home Assistant lädt einen Eintrag z. B. jedes Mal neu, wenn man eine
    standardmäßig deaktivierte Entität einschaltet. Ein frischer Coordinator
    würde dann sofort fragen und HTTP 429 bekommen. Mit diesem Gedächtnis
    übernimmt er stattdessen die letzten Daten und fragt erst wieder, wenn
    die Minute um ist.
    """

    last_request: datetime | None = None
    data: dict[str, dict[str, Any]] | None = None

    def requested_recently(self) -> bool:
        """Liegt die letzte Fahrzeug-Anfrage weniger als ein Intervall zurück?"""
        if self.last_request is None:
            return False
        return dt_util.utcnow() - self.last_request < UNITS_SCAN_INTERVAL


def units_memory(hass: HomeAssistant, entry_id: str) -> UnitsMemory:
    """Gedächtnis des Fahrzeug-Coordinators dieses Eintrags (bis HA-Neustart)."""
    store: dict[str, UnitsMemory] = hass.data.setdefault(f"{DOMAIN}_units_memory", {})
    return store.setdefault(entry_id, UnitsMemory())


def forget_units_memory(hass: HomeAssistant, entry_id: str) -> None:
    """Gedächtnis löschen (Eintrag wurde entfernt)."""
    hass.data.get(f"{DOMAIN}_units_memory", {}).pop(entry_id, None)


class UnitsCoordinator(FireOpsCoordinator[dict[str, dict[str, Any]]]):
    """Fahrzeuge: bevorzugt aus der ÖÖLFV-API (mit Position), sonst Operations API."""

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
        self.export_permitted = True
        self.operations_permitted = True
        self.memory = units_memory(hass, entry.entry_id)

    @property
    def permitted(self) -> bool:
        """Mindestens eine Quelle für Fahrzeuge ist erlaubt."""
        return self.export_permitted or self.operations_permitted

    async def _async_update_data(self) -> dict[str, dict[str, Any]]:
        self.memory.last_request = dt_util.utcnow()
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
            except FireOpsError as err:
                raise self._api_error(err) from err

        if units is None and self.operations_permitted:
            try:
                units = await self.client.async_get_units()
            except FireOpsPermissionError:
                self.operations_permitted = False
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

        result: dict[str, dict[str, Any]] = {}
        for unit in units:
            if key := unit_key(unit):
                result[key] = unit
        self.memory.data = result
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
        except FireOpsError as err:
            raise self._api_error(err) from err
        return AbsenceData.from_api(data)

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
