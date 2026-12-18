"""Schlanker API-Client für die FireOPS-API.

Ein Client-Objekt gehört zu genau einem Token. Seit 0.4.0 nutzt die
Integration einen einzigen Token für alle drei APIs (Operations API,
OÖLFV-Export-API, User API); welche Teile funktionieren, hängt von den
Permissions des Tokens ab.

Der Client übersetzt HTTP-Fehler in eigene Ausnahmen, damit der Rest der
Integration keine Statuscodes kennen muss.

Wichtig für „nicht endlos probieren“: Bei 401/403 wird hier NIE wiederholt.
Nur bei 429 mit kurzer Wartezeit gibt es genau einen zweiten Versuch, und
das nur bei lesenden Abfragen (GET).

Seit 0.5.0 kann der Client einen `RequestTracker` bekommen (siehe
tracking.py). Dann hält er je Endpunkt den Mindestabstand laut Rate Limit
ein und führt eine Statistik je API. Der Config Flow nutzt den Client ohne
Tracker.
"""

from __future__ import annotations

import asyncio
from datetime import datetime
import math
from time import monotonic
from typing import Any

import aiohttp

from .const import (
    CREATE_REQUEST_TIMEOUT,
    DEFAULT_BASE_URL,
    ENDPOINT_ABSENCE,
    ENDPOINT_ACTIVE_OPERATIONS,
    ENDPOINT_CLOSE_OPERATION,
    ENDPOINT_CREATE_OPERATION,
    ENDPOINT_EXPORT_EVENTS,
    ENDPOINT_EXPORT_UNITS,
    ENDPOINT_LAST_OPERATIONS,
    ENDPOINT_UNITS,
    EXPORT_REQUEST_TIMEOUT,
    LOGGER,
    MAX_RETRY_AFTER,
    REQUEST_TIMEOUT,
    RETRY_AFTER_MARGIN,
)
from .tracking import (
    STATUS_ACCOUNT_BLOCKED,
    STATUS_AUTH_FAILED,
    STATUS_ERROR,
    STATUS_NO_PERMISSION,
    STATUS_RATE_LIMITED,
    RequestTracker,
)


class FireOpsError(Exception):
    """Basisklasse für alle Fehler dieses Clients."""


class FireOpsConnectionError(FireOpsError):
    """Server nicht erreichbar, Zeitüberschreitung oder unerwartete Antwort."""


class FireOpsAuthError(FireOpsError):
    """HTTP 401: Token fehlt, ist falsch oder wurde gelöscht."""


class FireOpsPermissionError(FireOpsAuthError):
    """HTTP 403: Dem Token fehlt die nötige Permission."""


class FireOpsAccountBlockedError(FireOpsError):
    """HTTP 403 mit Sperr-Meldung: Benutzerkonto ist gesperrt.

    Laut API bleibt der Token gültig und funktioniert nach dem Entsperren
    wieder. Das ist daher kein Anmeldefehler, sondern ein vorübergehender.
    """


class FireOpsUnprocessableError(FireOpsError):
    """HTTP 422. Bedeutung hängt vom Endpunkt ab (siehe Unterklasse)."""


class FireOpsNoFiredepartmentError(FireOpsUnprocessableError):
    """HTTP 422 bei Einsätzen/Fahrzeugen: Team hat keine Feuerwehr zugeordnet."""


class FireOpsNotFoundError(FireOpsError):
    """HTTP 404, z. B. Beenden ohne aktiven Einsatz."""


class FireOpsRateLimitError(FireOpsError):
    """HTTP 429: Rate Limit überschritten."""

    def __init__(
        self, message: str, retry_after: int | None, *, local: bool = False
    ) -> None:
        """Speichert die Wartezeit in Sekunden.

        `local=True`: Der Client hat gar nicht erst gefragt, weil der
        Mindestabstand zum Endpunkt noch nicht um ist (kein Treffer am Server).
        """
        super().__init__(message)
        self.retry_after = retry_after
        self.local = local


class FireOpsClient:
    """Asynchroner Client für die FireOPS-API (ein Token pro Instanz)."""

    def __init__(
        self,
        session: aiohttp.ClientSession,
        token: str,
        base_url: str = DEFAULT_BASE_URL,
        tracker: RequestTracker | None = None,
    ) -> None:
        """Client mit der von Home Assistant verwalteten HTTP-Session anlegen."""
        self._session = session
        self._token = token
        self._base_url = base_url.rstrip("/")
        self._tracker = tracker

    # ------------------------------------------------------------------
    # Operations API
    # ------------------------------------------------------------------

    async def async_get_active_operations(self) -> list[dict[str, Any]]:
        """Aktive Einsätze der Feuerwehr (leere Liste = keiner). `operation:read`."""
        return await self._get_list(ENDPOINT_ACTIVE_OPERATIONS)

    async def async_get_last_operations(self) -> list[dict[str, Any]]:
        """Die letzten 20 Einsätze inkl. beendeter. `operation:read`."""
        return await self._get_list(ENDPOINT_LAST_OPERATIONS)

    async def async_get_units(self) -> list[dict[str, Any]]:
        """Status aller Einheiten (Florianstation, Fahrzeuge). `unit:read`."""
        return await self._get_list(ENDPOINT_UNITS)

    # ------------------------------------------------------------------
    # OÖLFV-Export-API (langsam, daher eigene Zeitüberschreitung)
    # ------------------------------------------------------------------

    async def async_get_export_events(self) -> list[dict[str, Any]]:
        """Offene und bis 3 Tage alte Einsätze, Feldnamen wie OÖLFV. `event:export`."""
        return await self._get_wrapped_list(ENDPOINT_EXPORT_EVENTS, "event")

    async def async_get_export_units(self) -> list[dict[str, Any]]:
        """Fahrzeuge inkl. Position, Feldnamen wie OÖLFV. `event:export`."""
        return await self._get_wrapped_list(ENDPOINT_EXPORT_UNITS, "unit")

    # ------------------------------------------------------------------
    # User API
    # ------------------------------------------------------------------

    async def async_get_absence(self) -> dict[str, Any]:
        """Aktive und ggf. bevorstehende Abwesenheit. `absence:manage`."""
        data = await self._get_with_retry(ENDPOINT_ABSENCE)
        if not isinstance(data, dict):
            raise FireOpsConnectionError(
                f"Unerwartete Antwort: Objekt erwartet, {type(data).__name__} erhalten"
            )
        return data

    async def async_set_absence(
        self, ends_at: datetime, starts_at: datetime | None = None
    ) -> dict[str, Any]:
        """Neue Abwesenheit setzen. Ersetzt laut API alle noch offenen.

        Zeitpunkte müssen eine Zeitzone haben. Ohne `starts_at` beginnt die
        Abwesenheit sofort. Bei ungültigen Zeiten antwortet die API mit 422;
        die Meldung steht dann in `FireOpsUnprocessableError`.
        """
        payload: dict[str, str] = {"ends_at": _iso(ends_at)}
        if starts_at is not None:
            payload["starts_at"] = _iso(starts_at)
        data = await self._request("POST", ENDPOINT_ABSENCE, json=payload)
        return data if isinstance(data, dict) else {}

    async def async_end_absence(self) -> None:
        """Alle nicht beendeten Abwesenheiten sofort beenden."""
        await self._request("DELETE", ENDPOINT_ABSENCE)

    # ------------------------------------------------------------------
    # Einsatzanlage (Token mit `operation:create`)
    #
    # NIE automatisch wiederholen: Die API kennt keinen Schutz gegen doppelte
    # Anlage. Wiederholungen entscheidet ausschließlich operation_create.py.
    # ------------------------------------------------------------------

    async def async_create_operation(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Einsatz anlegen (`POST /operations`). Antwort: id, num_1, message."""
        data = await self._request(
            "POST",
            ENDPOINT_CREATE_OPERATION,
            json=payload,
            timeout=CREATE_REQUEST_TIMEOUT.total_seconds(),
        )
        return data if isinstance(data, dict) else {}

    async def async_close_operation(
        self, operation_id: int | None = None, free_time: str | None = None
    ) -> dict[str, Any]:
        """Aktiven (ohne id) bzw. bestimmten Einsatz beenden."""
        path = ENDPOINT_CLOSE_OPERATION
        if operation_id is not None:
            path = f"{path}/{operation_id}"
        payload = {"free_time": free_time} if free_time else None
        data = await self._request(
            "POST", path, json=payload, timeout=CREATE_REQUEST_TIMEOUT.total_seconds()
        )
        return data if isinstance(data, dict) else {}

    # ------------------------------------------------------------------
    # Interna
    # ------------------------------------------------------------------

    async def _get_list(self, path: str) -> list[dict[str, Any]]:
        """GET auf einen Listen-Endpunkt der Operations API."""
        try:
            data = await self._get_with_retry(path)
        except FireOpsUnprocessableError as err:
            raise FireOpsNoFiredepartmentError(str(err)) from err
        if not isinstance(data, list):
            raise FireOpsConnectionError(
                f"Unerwartete Antwort: Liste erwartet, {type(data).__name__} erhalten"
            )
        return [item for item in data if isinstance(item, dict)]

    async def _get_wrapped_list(self, path: str, key: str) -> list[dict[str, Any]]:
        """GET auf einen OÖLFV-Endpunkt: Antwort `{"<key>": [ ... ]}`."""
        try:
            data = await self._get_with_retry(
                path, EXPORT_REQUEST_TIMEOUT.total_seconds()
            )
        except FireOpsUnprocessableError as err:
            raise FireOpsNoFiredepartmentError(str(err)) from err
        if isinstance(data, dict):
            data = data.get(key, [])
        if data is None:
            data = []
        if not isinstance(data, list):
            raise FireOpsConnectionError(
                f"Unerwartete Antwort: Liste erwartet, {type(data).__name__} erhalten"
            )
        return [item for item in data if isinstance(item, dict)]

    async def _get_with_retry(
        self, path: str, timeout: float = REQUEST_TIMEOUT.total_seconds()
    ) -> Any:
        """GET mit höchstens einem Wiederholungsversuch – nur bei kurzem 429.

        Typischer Fall: Direkt nach der Einrichtung hat der Config Flow den
        Token gerade geprüft, und Sekunden später fragt der Coordinator ab.
        """
        try:
            return await self._request("GET", path, timeout=timeout)
        except FireOpsRateLimitError as err:
            if err.retry_after is None or err.retry_after > MAX_RETRY_AFTER:
                raise
            wait = err.retry_after + RETRY_AFTER_MARGIN
            LOGGER.debug("Rate Limit auf %s, warte %s s", path, wait)
            await asyncio.sleep(wait)
            return await self._request("GET", path, timeout=timeout)

    async def _request(
        self,
        method: str,
        path: str,
        json: dict[str, Any] | None = None,
        timeout: float = REQUEST_TIMEOUT.total_seconds(),
    ) -> Any:
        """Request ausführen; mit Tracker: Abstand einhalten und mitschreiben."""
        tracker = self._tracker
        if tracker is None:
            return await self._send(method, path, json, timeout)

        if (wait := tracker.wait_time(path)) > 0:
            if wait > MAX_RETRY_AFTER:
                # Nicht fragen – der Server würde sicher mit 429 antworten.
                raise FireOpsRateLimitError(
                    f"Mindestabstand zu {path} noch nicht um",
                    math.ceil(wait),
                    local=True,
                )
            LOGGER.debug("Warte %.1f s vor der Anfrage an %s", wait, path)
            await asyncio.sleep(wait)

        tracker.request_started(path)
        try:
            data = await self._send(method, path, json, timeout)
        except FireOpsRateLimitError as err:
            tracker.request_failed(path, STATUS_RATE_LIMITED, str(err))
            raise
        except FireOpsAccountBlockedError as err:
            tracker.request_failed(path, STATUS_ACCOUNT_BLOCKED, str(err))
            raise
        except FireOpsPermissionError as err:
            tracker.request_failed(path, STATUS_NO_PERMISSION, str(err))
            raise
        except FireOpsAuthError as err:
            tracker.request_failed(path, STATUS_AUTH_FAILED, str(err))
            raise
        except FireOpsError as err:
            tracker.request_failed(path, STATUS_ERROR, str(err))
            raise
        tracker.request_succeeded(path)
        return data

    async def _send(
        self,
        method: str,
        path: str,
        json: dict[str, Any] | None,
        timeout: float,
    ) -> Any:
        """Den eigentlichen HTTP-Request senden und auswerten."""
        url = f"{self._base_url}{path}"
        headers = {
            "Authorization": f"Bearer {self._token}",
            "Accept": "application/json",
        }
        start = monotonic()
        try:
            async with self._session.request(
                method,
                url,
                headers=headers,
                json=json,
                timeout=aiohttp.ClientTimeout(total=timeout),
            ) as response:
                elapsed = monotonic() - start
                if self._tracker is not None:
                    self._tracker.response_received(path, elapsed, response.headers)
                # Nur Status und Rate-Limit-Header – nie Token oder Inhalte.
                LOGGER.debug(
                    "%s %s -> %s in %.2f s (Limit %s, verbleibend %s, Retry-After %s)",
                    method,
                    path,
                    response.status,
                    elapsed,
                    response.headers.get("X-RateLimit-Limit"),
                    response.headers.get("X-RateLimit-Remaining"),
                    response.headers.get("Retry-After"),
                )
                if response.status in (200, 201):
                    return await response.json(content_type=None)

                message = await self._error_message(response)
                if response.status == 401:
                    raise FireOpsAuthError(message)
                if response.status == 403:
                    if "blocked" in message.lower():
                        raise FireOpsAccountBlockedError(message)
                    raise FireOpsPermissionError(message)
                if response.status == 404:
                    raise FireOpsNotFoundError(message)
                if response.status == 422:
                    raise FireOpsUnprocessableError(message)
                if response.status == 429:
                    raise FireOpsRateLimitError(
                        message, _parse_retry_after(response.headers)
                    )
                raise FireOpsConnectionError(f"HTTP {response.status}: {message}")
        except (aiohttp.ClientError, TimeoutError) as err:
            if self._tracker is not None:
                self._tracker.response_received(path, monotonic() - start)
            raise FireOpsConnectionError(
                f"Verbindung zu FireOPS fehlgeschlagen: {err}"
            ) from err
        except ValueError as err:
            # Ungültiges JSON im Body einer Erfolgsantwort.
            raise FireOpsConnectionError(f"Ungültiges JSON: {err}") from err

    @staticmethod
    async def _error_message(response: aiohttp.ClientResponse) -> str:
        """Liest das Feld `message` aus einer Fehlerantwort, falls vorhanden."""
        try:
            body = await response.json(content_type=None)
        except (aiohttp.ClientError, ValueError):
            return getattr(response, "reason", None) or ""
        if isinstance(body, dict) and isinstance(body.get("message"), str):
            return body["message"]
        return getattr(response, "reason", None) or ""


def _iso(value: datetime) -> str:
    """Zeitpunkt als ISO 8601 mit Offset (die User API erwartet `date-time`)."""
    if value.tzinfo is None:
        raise ValueError("Zeitpunkt ohne Zeitzone")
    return value.isoformat(timespec="seconds")


def _parse_retry_after(headers: Any) -> int | None:
    """Wertet den Header `Retry-After` (Sekunden) aus."""
    value = headers.get("Retry-After")
    if value is None:
        return None
    try:
        return max(0, int(value))
    except ValueError:
        return None
