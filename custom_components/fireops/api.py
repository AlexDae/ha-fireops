"""Schlanker API-Client für die FireOPS Operations API.

Der Client kennt bewusst nur einen Endpunkt (`GET /operations/active`) und
übersetzt die HTTP-Fehler der API in eigene Ausnahmen. So muss der Rest der
Integration keine Statuscodes kennen.
"""

from __future__ import annotations

import asyncio
from typing import Any

import aiohttp

from .const import (
    DEFAULT_BASE_URL,
    ENDPOINT_ACTIVE_OPERATIONS,
    LOGGER,
    MAX_RETRY_AFTER,
    REQUEST_TIMEOUT,
)


class FireOpsError(Exception):
    """Basisklasse für alle Fehler dieses Clients."""


class FireOpsConnectionError(FireOpsError):
    """Server nicht erreichbar, Zeitüberschreitung oder unerwartete Antwort."""


class FireOpsAuthError(FireOpsError):
    """HTTP 401: Token fehlt, ist falsch oder wurde gelöscht."""


class FireOpsPermissionError(FireOpsAuthError):
    """HTTP 403: Token hat nicht die Permission `operation:read`."""


class FireOpsAccountBlockedError(FireOpsError):
    """HTTP 403 mit Sperr-Meldung: Benutzerkonto ist gesperrt.

    Laut API bleibt der Token gültig und funktioniert nach dem Entsperren
    wieder. Das ist daher kein Anmeldefehler, sondern ein vorübergehender.
    """


class FireOpsNoFiredepartmentError(FireOpsError):
    """HTTP 422: Dem aktuellen Team des Benutzers ist keine Feuerwehr zugeordnet."""


class FireOpsRateLimitError(FireOpsError):
    """HTTP 429: Rate Limit überschritten."""

    def __init__(self, message: str, retry_after: int | None) -> None:
        """Speichert die vom Server genannte Wartezeit in Sekunden."""
        super().__init__(message)
        self.retry_after = retry_after


class FireOpsClient:
    """Asynchroner Client für die FireOPS-API."""

    def __init__(
        self,
        session: aiohttp.ClientSession,
        token: str,
        base_url: str = DEFAULT_BASE_URL,
    ) -> None:
        """Client mit der von Home Assistant verwalteten HTTP-Session anlegen."""
        self._session = session
        self._token = token
        self._base_url = base_url.rstrip("/")

    async def async_get_active_operations(self) -> list[dict[str, Any]]:
        """Liefert alle aktiven Einsätze der Feuerwehr (leere Liste = keiner).

        Kommt ein 429 mit kurzer `Retry-After`-Zeit, wird einmal gewartet und
        erneut gefragt. Das passiert typischerweise direkt nach der
        Einrichtung, weil der Config Flow den Token schon einmal geprüft hat.
        """
        try:
            data = await self._request(ENDPOINT_ACTIVE_OPERATIONS)
        except FireOpsRateLimitError as err:
            if err.retry_after is None or err.retry_after > MAX_RETRY_AFTER:
                raise
            LOGGER.debug("Rate Limit erreicht, warte %s s", err.retry_after)
            await asyncio.sleep(err.retry_after)
            data = await self._request(ENDPOINT_ACTIVE_OPERATIONS)

        if not isinstance(data, list):
            raise FireOpsConnectionError(
                f"Unerwartete Antwort: Liste erwartet, {type(data).__name__} erhalten"
            )
        return [item for item in data if isinstance(item, dict)]

    async def _request(self, path: str) -> Any:
        """GET-Request ausführen und das JSON oder eine passende Ausnahme liefern."""
        url = f"{self._base_url}{path}"
        headers = {
            "Authorization": f"Bearer {self._token}",
            "Accept": "application/json",
        }
        try:
            async with self._session.get(
                url,
                headers=headers,
                timeout=aiohttp.ClientTimeout(total=REQUEST_TIMEOUT.total_seconds()),
            ) as response:
                if response.status == 200:
                    return await response.json(content_type=None)

                message = await self._error_message(response)
                if response.status == 401:
                    raise FireOpsAuthError(message)
                if response.status == 403:
                    if "blocked" in message.lower():
                        raise FireOpsAccountBlockedError(message)
                    raise FireOpsPermissionError(message)
                if response.status == 422:
                    raise FireOpsNoFiredepartmentError(message)
                if response.status == 429:
                    raise FireOpsRateLimitError(
                        message, _parse_retry_after(response.headers)
                    )
                raise FireOpsConnectionError(f"HTTP {response.status}: {message}")
        except (aiohttp.ClientError, TimeoutError) as err:
            raise FireOpsConnectionError(
                f"Verbindung zu FireOPS fehlgeschlagen: {err}"
            ) from err
        except ValueError as err:
            # Ungültiges JSON im Body einer 200-Antwort.
            raise FireOpsConnectionError(f"Ungültiges JSON: {err}") from err

    @staticmethod
    async def _error_message(response: aiohttp.ClientResponse) -> str:
        """Liest das Feld `message` aus einer Fehlerantwort, falls vorhanden."""
        try:
            body = await response.json(content_type=None)
        except (aiohttp.ClientError, ValueError):
            return response.reason or ""
        if isinstance(body, dict) and isinstance(body.get("message"), str):
            return body["message"]
        return response.reason or ""


def _parse_retry_after(headers: Any) -> int | None:
    """Wertet den Header `Retry-After` (Sekunden) aus."""
    value = headers.get("Retry-After")
    if value is None:
        return None
    try:
        return max(0, int(value))
    except ValueError:
        return None
