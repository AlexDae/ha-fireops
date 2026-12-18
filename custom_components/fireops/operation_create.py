"""Einsatzanlage: Einsätze in FireOPS anlegen und beenden.

**Kritisch** – `POST /operations` kann die Alarmierung der Mannschaft
auslösen (Push-Benachrichtigungen, ab Alarmstufe 2 Eskalation an BFK/AFK).
Deshalb mehrere unabhängige Schutzstufen; keine davon allein reicht für eine
Fehlauslösung:

1. **Opt-in:** Nur mit Häkchen „Einsatzanlage erlauben“ (Einrichtung bzw.
   Optionen) UND eigenem Token. Sonst wird jede Anfrage lokal abgelehnt.
2. **Keine Entität:** Nur die Aktionen `fireops.create_operation` und
   `fireops.close_operation` (als Admin-Aktionen registriert). Kein Button,
   kein Schalter -> kein Auslösen über Sprachassistenten, Dashboards,
   Bereichs-/Label-Aktionen.
3. **Alles ausdrücklich:** `tycod`, `sub_tycod`, `publish`, `full_chain`,
   `send_notification` sind Pflicht ohne Standardwert; die Kombination aus
   Art und Unterart wird lokal geprüft.
4. **Nie doppelt:** immer nur eine Anlage gleichzeitig (Lock); identische
   Anlage innerhalb von `DUPLICATE_BLOCK` wird abgelehnt.
5. **Kein blindes Wiederholen:** Nur nach HTTP 429 (laut API ist dann nichts
   angelegt) genau ein zweiter Versuch. Bei Zeitüberschreitung,
   Verbindungs- oder Serverfehler NIE – stattdessen wird über die aktiven
   Einsätze geprüft, ob der Einsatz doch angelegt wurde.
6. **Nichts beim Start:** Es gibt keine Warteschlange und kein Nachholen;
   beim Einrichten, Neuladen oder Neustart wird nichts gesendet.
7. **Trockenlauf:** `simulate: true` prüft alles und liefert die fertige
   Anfrage, ohne zu senden.
8. **Nachvollziehbar:** Ereignisse `fireops_operation_created/closed` (im
   Logbuch mit Auslöser), Log-Eintrag, Statistik am Gerät „FireOPS“.
"""

from __future__ import annotations

import asyncio
from datetime import datetime
from typing import TYPE_CHECKING, Any

from homeassistant.core import Context, HomeAssistant
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import issue_registry as ir
from homeassistant.util import dt as dt_util

from .api import (
    FireOpsAccountBlockedError,
    FireOpsAuthError,
    FireOpsClient,
    FireOpsError,
    FireOpsNotFoundError,
    FireOpsPermissionError,
    FireOpsRateLimitError,
    FireOpsUnprocessableError,
)
from .const import (
    CREATE_MATCH_WINDOW,
    CREATE_MAX_RETRY_AFTER,
    DOMAIN,
    DUPLICATE_BLOCK,
    EVENT_OPERATION_CLOSED,
    EVENT_OPERATION_CREATED,
    FREE_TIME_MAX_FUTURE,
    LOGGER,
    OPERATION_TYPES,
    RETRY_AFTER_MARGIN,
)
from .models import parse_datetime
from .tracking import CreateGuard

if TYPE_CHECKING:
    from . import FireOpsConfigEntry

# Optionale Felder, die unverändert an die API gehen (Namen wie in der API).
OPTIONAL_FIELDS = (
    "alarm_level",
    "alarm_text",
    "talk_group",
    "address_street",
    "address_street_number",
    "address_postal_code",
    "address_postal_name",
    "latitude",
    "longitude",
    "caller_name",
    "caller_number",
    "notify_by_type",
)
REQUIRED_FIELDS = ("tycod", "sub_tycod", "publish", "full_chain", "send_notification")

ISSUE_CREATE_TOKEN = "create_token_rejected"
ISSUE_CREATE_PERMISSION = "create_permission_missing"


def build_payload(data: dict[str, Any]) -> dict[str, Any]:
    """Anfrage aus den Feldern der Aktion bauen und prüfen (ohne zu senden).

    Nur Felder, die angegeben wurden, gehen an die API. Fehler sind
    Eingabefehler (`ServiceValidationError`).
    """
    tycod = data["tycod"]
    sub_tycod = data["sub_tycod"]
    if sub_tycod not in OPERATION_TYPES.get(tycod, ()):
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key="invalid_sub_tycod",
            translation_placeholders={
                "tycod": tycod,
                "sub_tycod": sub_tycod,
                "allowed": ", ".join(OPERATION_TYPES.get(tycod, ())),
            },
        )
    payload: dict[str, Any] = {key: data[key] for key in REQUIRED_FIELDS}
    for key in OPTIONAL_FIELDS:
        if data.get(key) is not None and data.get(key) != "":
            payload[key] = data[key]
    groups = data.get("notification_groups")
    if isinstance(groups, str):
        groups = [part.strip() for part in groups.split(",")]
    if groups:
        payload["notification_groups"] = [g for g in groups if g]
    return payload


def duplicate_key(payload: dict[str, Any]) -> tuple[Any, ...]:
    """Was eine Anlage „identisch“ macht (für die Sperrfrist)."""
    return (
        payload["tycod"],
        payload["sub_tycod"],
        tuple(sorted(payload.get("notification_groups", []))),
        payload.get("notify_by_type", True),
    )


class OperationCreator:
    """Legt Einsätze an bzw. beendet sie – mit allen Schutzstufen."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry: FireOpsConfigEntry,
        client: FireOpsClient,
        read_client: FireOpsClient,
        guard: CreateGuard,
    ) -> None:
        """`client` = Token der Einsatzanlage, `read_client` = normaler Token."""
        self.hass = hass
        self.entry = entry
        self.client = client
        self.read_client = read_client
        self.guard = guard
        # Ergebnis der ersten echten Anlage: Permission vorhanden? (Diagnose)
        self.permitted: bool | None = None

    # ------------------------------------------------------------------
    # Anlegen
    # ------------------------------------------------------------------

    async def async_create(
        self, data: dict[str, Any], context: Context | None
    ) -> dict[str, Any]:
        """Einsatz anlegen. Liefert id, num_1, simulated (und ggf. Hinweise)."""
        payload = build_payload(data)
        if data.get("simulate"):
            return {"simulated": True, "request": payload}

        key = duplicate_key(payload)
        async with self.guard.lock:
            self._check_duplicate(key)
            started = dt_util.utcnow()
            try:
                result = await self._async_send(payload)
            except _UnclearError as err:
                # Sicherheitshalber sperren: vielleicht wurde angelegt.
                self.guard.recent[key] = started
                found = await self._async_find_created(payload, started)
                if found is None:
                    raise HomeAssistantError(
                        translation_domain=DOMAIN,
                        translation_key="create_unclear",
                        translation_placeholders={"message": str(err.cause)},
                    ) from err.cause
                result = {
                    "id": found.get("id"),
                    "num_1": found.get("num_1"),
                    "confirmed_after_error": True,
                }
            self.guard.recent[key] = started
        self.mark_permitted()

        response = {
            "id": result.get("id"),
            "num_1": result.get("num_1"),
            "simulated": False,
            "confirmed_after_error": bool(result.get("confirmed_after_error")),
        }
        LOGGER.warning(
            "FireOPS-Einsatz angelegt: %s / %s, Einsatznummer %s (id %s)",
            payload["tycod"],
            payload["sub_tycod"],
            response["num_1"],
            response["id"],
        )
        self.hass.bus.async_fire(
            EVENT_OPERATION_CREATED,
            {
                "config_entry_id": self.entry.entry_id,
                "id": response["id"],
                "num_1": response["num_1"],
                "tycod": payload["tycod"],
                "sub_tycod": payload["sub_tycod"],
                "alarm_level": payload.get("alarm_level"),
                "send_notification": payload["send_notification"],
            },
            context=context,
        )
        # Neue Daten schnell zeigen (der Mindestabstand gilt trotzdem).
        await self.entry.runtime_data.operations.async_request_refresh()
        return response

    def _check_duplicate(self, key: tuple[Any, ...]) -> None:
        """Identische Anlage kurz hintereinander ablehnen."""
        now = dt_util.utcnow()
        for old_key, when in list(self.guard.recent.items()):
            if now - when >= DUPLICATE_BLOCK:
                del self.guard.recent[old_key]
        if (last := self.guard.recent.get(key)) is not None:
            remaining = DUPLICATE_BLOCK - (now - last)
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="duplicate_blocked",
                translation_placeholders={
                    "seconds": str(max(1, round(remaining.total_seconds())))
                },
            )

    async def _async_send(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Senden; nur bei 429 genau ein zweiter Versuch."""
        for attempt in (1, 2):
            try:
                return await self.client.async_create_operation(payload)
            except FireOpsRateLimitError as err:
                retry = err.retry_after
                if attempt == 2 or retry is None or retry > CREATE_MAX_RETRY_AFTER:
                    raise HomeAssistantError(
                        translation_domain=DOMAIN,
                        translation_key="create_rate_limited",
                    ) from err
                await asyncio.sleep(retry + RETRY_AFTER_MARGIN)
            except FireOpsUnprocessableError as err:
                raise ServiceValidationError(
                    translation_domain=DOMAIN,
                    translation_key="create_rejected",
                    translation_placeholders={"message": str(err)},
                ) from err
            except FireOpsError as err:
                self._raise_known(err)
                # Zeitüberschreitung, Verbindungs-/Serverfehler: unklar.
                raise _UnclearError(err) from err
        raise AssertionError("unreachable")  # pragma: no cover

    async def _async_find_created(
        self, payload: dict[str, Any], started: datetime
    ) -> dict[str, Any] | None:
        """Nach unklarem Ausgang: Steht der Einsatz bei den aktiven?

        Gilt nur als „unserer“, wenn Art, Unterart und – soweit angegeben –
        Alarmtext und Alarmstufe übereinstimmen und er frisch angelegt ist.
        So wird ein fremder Einsatz gleicher Art nicht fälschlich bestätigt.
        Im Zweifel: kein Treffer -> „unklar“.
        """
        try:
            active = await self.read_client.async_get_active_operations()
        except FireOpsError:
            return None
        for operation in active:
            if _matches(operation, payload, started):
                return operation
        return None

    # ------------------------------------------------------------------
    # Beenden
    # ------------------------------------------------------------------

    async def async_close(
        self,
        operation_id: int | None,
        free_time: datetime | None,
        context: Context | None,
    ) -> dict[str, Any]:
        """Aktiven bzw. bestimmten Einsatz beenden."""
        text = None
        if free_time is not None:
            local = dt_util.as_local(free_time)
            if local - dt_util.now() > FREE_TIME_MAX_FUTURE:
                raise ServiceValidationError(
                    translation_domain=DOMAIN, translation_key="free_time_future"
                )
            text = local.strftime("%Y-%m-%d %H:%M:%S")
        async with self.guard.lock:
            try:
                result = await self._async_close_once(operation_id, text)
            except FireOpsRateLimitError as err:
                if err.retry_after is None or err.retry_after > CREATE_MAX_RETRY_AFTER:
                    raise HomeAssistantError(
                        translation_domain=DOMAIN,
                        translation_key="create_rate_limited",
                    ) from err
                await asyncio.sleep(err.retry_after + RETRY_AFTER_MARGIN)
                try:
                    result = await self._async_close_once(operation_id, text)
                except FireOpsRateLimitError as err2:
                    raise HomeAssistantError(
                        translation_domain=DOMAIN,
                        translation_key="create_rate_limited",
                    ) from err2
        self.mark_permitted()
        response = {
            "id": result.get("id"),
            "num_1": result.get("num_1"),
            "free_time": result.get("free_time"),
        }
        LOGGER.warning(
            "FireOPS-Einsatz beendet: Einsatznummer %s (id %s)",
            response["num_1"],
            response["id"],
        )
        self.hass.bus.async_fire(
            EVENT_OPERATION_CLOSED,
            {"config_entry_id": self.entry.entry_id, **response},
            context=context,
        )
        await self.entry.runtime_data.operations.async_request_refresh()
        return response

    async def _async_close_once(
        self, operation_id: int | None, free_time: str | None
    ) -> dict[str, Any]:
        """Ein Versuch; Fehler außer 429 verständlich übersetzen."""
        try:
            return await self.client.async_close_operation(operation_id, free_time)
        except FireOpsRateLimitError:
            raise
        except FireOpsNotFoundError as err:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="close_not_found",
            ) from err
        except FireOpsUnprocessableError as err:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="create_rejected",
                translation_placeholders={"message": str(err)},
            ) from err
        except FireOpsError as err:
            self._raise_known(err)
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="cannot_connect",
                translation_placeholders={"message": str(err)},
            ) from err

    # ------------------------------------------------------------------
    # Gemeinsam
    # ------------------------------------------------------------------

    def _raise_known(self, err: FireOpsError) -> None:
        """Token-/Berechtigungs-/Sperrfehler: Meldung + Reparatur-Hinweis."""
        if isinstance(err, FireOpsPermissionError):
            self.permitted = False
            self._issue(ISSUE_CREATE_PERMISSION)
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="create_permission_missing",
            ) from err
        if isinstance(err, FireOpsAuthError):
            self._issue(ISSUE_CREATE_TOKEN)
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="create_token_rejected",
            ) from err
        if isinstance(err, FireOpsAccountBlockedError):
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="account_blocked"
            ) from err

    def mark_permitted(self) -> None:
        """Nach einer erfolgreichen Anlage/Beendigung: Permission belegt."""
        self.permitted = True
        for issue in (ISSUE_CREATE_TOKEN, ISSUE_CREATE_PERMISSION):
            ir.async_delete_issue(self.hass, DOMAIN, f"{self.entry.entry_id}_{issue}")

    def _issue(self, key: str) -> None:
        ir.async_create_issue(
            self.hass,
            DOMAIN,
            f"{self.entry.entry_id}_{key}",
            is_fixable=False,
            is_persistent=False,
            severity=ir.IssueSeverity.ERROR,
            translation_key=key,
        )


def _matches(
    operation: dict[str, Any], payload: dict[str, Any], started: datetime
) -> bool:
    """Passt ein aktiver Einsatz zur gesendeten Anlage?"""
    created = parse_datetime(operation.get("created_at"))
    if created is None or created < started - CREATE_MATCH_WINDOW:
        return False
    if (
        operation.get("tycod") != payload["tycod"]
        or operation.get("sub_tycod") != payload["sub_tycod"]
    ):
        return False
    if "alarm_text" in payload and (
        str(operation.get("event_alarmtext") or "").strip()
        != str(payload["alarm_text"]).strip()
    ):
        return False
    if "alarm_level" in payload and operation.get("alarm_lev") is not None:
        try:
            if int(operation["alarm_lev"]) != int(payload["alarm_level"]):
                return False
        except (TypeError, ValueError):
            return False
    return True


def delete_create_issues(hass: HomeAssistant, entry: FireOpsConfigEntry) -> None:
    """Hinweise der Einsatzanlage löschen (Start, Entfernen)."""
    for key in (ISSUE_CREATE_TOKEN, ISSUE_CREATE_PERMISSION):
        ir.async_delete_issue(hass, DOMAIN, f"{entry.entry_id}_{key}")


class _UnclearError(Exception):
    """Interner Hinweis: Ausgang der Anlage unklar (nicht erneut senden!)."""

    def __init__(self, cause: FireOpsError) -> None:
        super().__init__(str(cause))
        self.cause = cause
