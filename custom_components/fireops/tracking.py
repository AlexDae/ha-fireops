"""Mitschrift für alle Einträge: Abstände zwischen Anfragen, Statistik je API.

Der `RequestTracker` lebt in `hass.data` und übersteht damit ein Neuladen
des Eintrags (Optionen speichern, Entität einschalten …) und auch Löschen
und Neuanlegen – auch mit einem neuen Token –, nicht aber einen Neustart von
Home Assistant. Er erfüllt drei Aufgaben:

1. **Mindestabstand je Endpunkt** (`ENDPOINT_MIN_SPACING`): Der Client fragt
   einen Endpunkt nie öfter, als FireOPS es erlaubt. Kurze Wartezeiten
   (≤ `MAX_RETRY_AFTER`) wartet er ab, bei längeren meldet er selbst ein
   Rate Limit, ohne den Server zu fragen.
2. **Statistik je Bereich** (Operations-Einsätze, ÖÖLFV-Einsätze,
   Fahrzeuge aus beiden APIs, User API) für das Gerät „FireOPS“:
   Anfragen, Fehler, Rate-Limit-Treffer, Antwortzeit, letzter Fehler,
   verbleibende Anfragen laut `X-RateLimit-Remaining`.
3. **Letzte Fahrzeugdaten** (`units`), damit nach einem Neuladen nicht sofort
   wieder gefragt werden muss (Limit 1 / Minute).

Es werden keine Inhalte (Einsätze, Namen, Adressen) gespeichert und nie der
Token.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.util import dt as dt_util

from .const import ALL_APIS, API_PATHS, API_PREFIXES, DOMAIN, ENDPOINT_MIN_SPACING

# Zustände des Sensors „Status“ je API.
STATUS_OK = "ok"
STATUS_RATE_LIMITED = "rate_limited"
STATUS_AUTH_FAILED = "auth_failed"
STATUS_NO_PERMISSION = "no_permission"
STATUS_ACCOUNT_BLOCKED = "account_blocked"
STATUS_ERROR = "error"
API_STATUSES = [
    STATUS_OK,
    STATUS_RATE_LIMITED,
    STATUS_AUTH_FAILED,
    STATUS_NO_PERMISSION,
    STATUS_ACCOUNT_BLOCKED,
    STATUS_ERROR,
]


@dataclass
class ApiStats:
    """Zähler und letzte Werte einer API seit dem Start von Home Assistant."""

    requests: int = 0
    errors: int = 0
    rate_limit_hits: int = 0
    status: str | None = None
    last_request: datetime | None = None
    last_success: datetime | None = None
    response_time_ms: int | None = None
    last_error: str | None = None
    last_error_time: datetime | None = None
    rate_limit_limit: int | None = None
    rate_limit_remaining: int | None = None

    def as_dict(self) -> dict[str, Any]:
        """Für die Diagnose (Zeitpunkte als ISO-Text)."""
        return {
            key: value.isoformat() if isinstance(value, datetime) else value
            for key, value in self.__dict__.items()
        }


@dataclass
class UnitsMemory:
    """Letzte Fahrzeugdaten über ein Neuladen des Eintrags hinweg.

    Beide Fahrzeug-Endpunkte erlauben nur 1 Anfrage pro Minute. Home Assistant
    lädt einen Eintrag z. B. jedes Mal neu, wenn man eine standardmäßig
    deaktivierte Entität einschaltet. Mit diesem Gedächtnis übernimmt der neue
    Coordinator die letzten Daten, statt sofort zu fragen.
    """

    data: dict[str, dict[str, Any]] | None = None
    data_time: datetime | None = None


@dataclass
class CreateGuard:
    """Schutz der Einsatzanlage, der ein Neuladen überstehen muss.

    `lock`: immer nur eine Anlage/Beendigung gleichzeitig.
    `recent`: Zeitpunkt der letzten Anlage je „identischer“ Anfrage
    (Sperrfrist gegen Doppelauslösung).
    """

    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    recent: dict[tuple[Any, ...], datetime] = field(default_factory=dict)


@dataclass
class RequestTracker:
    """Abstände, Statistik und Fahrzeug-Gedächtnis (gemeinsam für alle Einträge)."""

    last_request: dict[str, datetime] = field(default_factory=dict)
    stats: dict[str, ApiStats] = field(
        default_factory=lambda: {api: ApiStats() for api in ALL_APIS}
    )
    units: UnitsMemory = field(default_factory=UnitsMemory)
    # Ergebnis der Prüfung von `unit:read` (None = noch nicht geprüft) und
    # Zeitpunkt des letzten Versuchs – siehe UnitsCoordinator.
    unit_read: bool | None = None
    create_guard: CreateGuard = field(default_factory=CreateGuard)
    unit_read_checked: datetime | None = None
    _listeners: list[Callable[[], None]] = field(default_factory=list)

    # --- Mindestabstand ------------------------------------------------

    def wait_time(self, path: str) -> float:
        """Sekunden bis zur nächsten erlaubten Anfrage an `path` (0 = sofort)."""
        spacing = ENDPOINT_MIN_SPACING.get(path)
        last = self.last_request.get(path)
        if spacing is None or last is None:
            return 0.0
        elapsed = (dt_util.utcnow() - last).total_seconds()
        return max(0.0, spacing - elapsed)

    # --- Statistik -----------------------------------------------------

    def stats_for(self, path: str) -> ApiStats | None:
        """Statistik der API, zu der `path` gehört."""
        if api := API_PATHS.get(path):
            return self.stats[api]
        for prefix, api in API_PREFIXES.items():
            if path.startswith(prefix):
                return self.stats[api]
        return None

    def request_started(self, path: str) -> None:
        """Anfrage geht an den Server (zählt für Abstand und Statistik)."""
        now = dt_util.utcnow()
        self.last_request[path] = now
        if stats := self.stats_for(path):
            stats.requests += 1
            stats.last_request = now

    def response_received(
        self, path: str, elapsed: float, headers: Any | None = None
    ) -> None:
        """Antwort (egal welcher Status) erhalten: Zeit und Rate-Limit-Header."""
        if not (stats := self.stats_for(path)):
            return
        stats.response_time_ms = round(elapsed * 1000)
        if headers is not None:
            if (limit := _int_header(headers, "X-RateLimit-Limit")) is not None:
                stats.rate_limit_limit = limit
            remaining = _int_header(headers, "X-RateLimit-Remaining")
            if remaining is not None:
                stats.rate_limit_remaining = remaining

    def request_succeeded(self, path: str) -> None:
        """Anfrage erfolgreich."""
        if stats := self.stats_for(path):
            stats.status = STATUS_OK
            stats.last_success = dt_util.utcnow()

    def request_failed(self, path: str, status: str, message: str) -> None:
        """Anfrage fehlgeschlagen (`status` = einer der STATUS_*-Werte)."""
        if not (stats := self.stats_for(path)):
            return
        stats.status = status
        stats.errors += 1
        if status == STATUS_RATE_LIMITED:
            stats.rate_limit_hits += 1
        stats.last_error = message or status
        stats.last_error_time = dt_util.utcnow()

    # --- Zuhörer (Diagnose-Entitäten) -----------------------------------

    @callback
    def async_add_listener(self, update: Callable[[], None]) -> CALLBACK_TYPE:
        """Zuhörer anmelden; liefert die Abmelde-Funktion."""
        self._listeners.append(update)

        @callback
        def remove() -> None:
            if update in self._listeners:
                self._listeners.remove(update)

        return remove

    @callback
    def async_notify(self) -> None:
        """Alle Zuhörer benachrichtigen (nach jeder Abfrage eines Coordinators)."""
        for update in list(self._listeners):
            update()


def _int_header(headers: Any, name: str) -> int | None:
    value = headers.get(name)
    if value is None:
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def request_tracker(hass: HomeAssistant) -> RequestTracker:
    """Der eine Tracker für alle FireOPS-Einträge (seit 0.6.0).

    Die Rate Limits gelten laut FireOPS je Benutzer-Account – nicht je Token
    oder Eintrag. Welcher Token zu welchem Account gehört, sieht die
    Integration nicht. Ein gemeinsamer Tracker ist daher die sichere Wahl:
    Auch ein gelöschter und mit einem NEUEN Token neu angelegter Eintrag kennt
    die Abstände des alten. Nachteil nur bei mehreren Einträgen mit
    verschiedenen Accounts: Sie bremsen sich unnötig gegenseitig.
    """
    tracker: RequestTracker | None = hass.data.get(f"{DOMAIN}_tracker")
    if tracker is None:
        tracker = hass.data[f"{DOMAIN}_tracker"] = RequestTracker()
    return tracker
