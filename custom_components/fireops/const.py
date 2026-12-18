"""Konstanten der FireOPS-Integration."""

from __future__ import annotations

from datetime import timedelta
import logging
from typing import Final

LOGGER = logging.getLogger(__package__)

DOMAIN: Final = "fireops"

# Anzeigename der Integration und Titel des Config Entries.
INTEGRATION_NAME: Final = "FireOPS (unofficial)"

# Basis-URL der FireOPS-API (v1). Laut OpenAPI-Spec gibt es nur diesen
# Produktiv-Server, deshalb wird sie bei der Einrichtung nicht abgefragt.
DEFAULT_BASE_URL: Final = "https://einsatz.bfk-perg.at/api/v1"
CONFIGURATION_URL: Final = "https://einsatz.bfk-perg.at"

# Seite, auf der Benutzer ihre persönlichen API-Tokens anlegen.
TOKEN_URL: Final = "https://einsatz.bfk-perg.at/user/api-tokens"

# Bis 0.3.0 gab es einen zweiten Token für die User API. Seit 0.4.0 gibt es
# nur noch einen Token (CONF_API_TOKEN); der Schlüssel wird nur noch bei der
# Migration alter Einträge gebraucht.
LEGACY_CONF_USER_API_TOKEN: Final = "user_api_token"

# ----------------------------------------------------------------------
# Endpunkte und Permissions
# ----------------------------------------------------------------------
ENDPOINT_ACTIVE_OPERATIONS: Final = "/operations/active"  # operation:read
ENDPOINT_LAST_OPERATIONS: Final = "/operations/last"  # operation:read
ENDPOINT_UNITS: Final = "/operations/units"  # unit:read
ENDPOINT_ABSENCE: Final = "/user/absence"  # absence:manage
ENDPOINT_EXPORT_EVENTS: Final = "/ooelfv/export/events"  # event:export
ENDPOINT_EXPORT_UNITS: Final = "/ooelfv/export/units"  # event:export

# Optionale Permissions. Fehlt eine, wird der Teil abgeschaltet und ein
# Reparatur-Hinweis angezeigt (Schlüssel = translation_key des Hinweises).
PERMISSION_UNIT_READ: Final = "unit_read"
PERMISSION_EVENT_EXPORT: Final = "event_export"
PERMISSION_ABSENCE_MANAGE: Final = "absence_manage"

# ----------------------------------------------------------------------
# Abfrage-Intervalle (Rate Limits laut OpenAPI-Specs, je Benutzerkonto)
# ----------------------------------------------------------------------
# Seit 0.5.0 je API einstellbar (Optionen). Standard = so schnell, wie es
# die Rate Limits erlauben. Werte in Sekunden.
#
# | API            | Endpunkt(e)                     | Limit            |
# |----------------|---------------------------------|------------------|
# | Operations API | /operations/active, /last       | je 1 / 5 s       |
# | Operations API | /operations/units               | 1 / Minute       |
# | ÖÖLFV-API      | /ooelfv/export/events           | 12 / Minute      |
# | ÖÖLFV-API      | /ooelfv/export/units            | 1 / Minute       |
# | User API       | /user/absence                   | 100 / Minute     |
CONF_OPERATIONS_INTERVAL: Final = "operations_interval"
CONF_EXPORT_INTERVAL: Final = "export_interval"
CONF_UNITS_INTERVAL: Final = "units_interval"
CONF_USER_INTERVAL: Final = "user_interval"

# Standard = Minimum = Rate Limit plus Sicherheitsabstand (~10 %, auf ganze
# Sekunden). Ohne Reserve kamen Anfragen durch die Planung von Home Assistant
# (ganze Sekunden) und schwankende Laufzeiten öfter minimal zu früh an (0.5.0).
# Die User API meldet im Header `X-RateLimit-Limit: 60` (Doku: 100) – daher 2 s.
DEFAULT_OPERATIONS_INTERVAL: Final = 6
MIN_OPERATIONS_INTERVAL: Final = 6
DEFAULT_EXPORT_INTERVAL: Final = 6
MIN_EXPORT_INTERVAL: Final = 6
DEFAULT_UNITS_INTERVAL: Final = 62
MIN_UNITS_INTERVAL: Final = 62
DEFAULT_USER_INTERVAL: Final = 2
MIN_USER_INTERVAL: Final = 2
MAX_INTERVAL: Final = 600

# Option -> (Standard, Minimum). Gespeicherte Werte unter dem Minimum (z. B.
# aus 0.5.0 mit 5 s) werden beim Lesen angehoben.
INTERVALS: Final[dict[str, tuple[int, int]]] = {
    CONF_OPERATIONS_INTERVAL: (DEFAULT_OPERATIONS_INTERVAL, MIN_OPERATIONS_INTERVAL),
    CONF_EXPORT_INTERVAL: (DEFAULT_EXPORT_INTERVAL, MIN_EXPORT_INTERVAL),
    CONF_UNITS_INTERVAL: (DEFAULT_UNITS_INTERVAL, MIN_UNITS_INTERVAL),
    CONF_USER_INTERVAL: (DEFAULT_USER_INTERVAL, MIN_USER_INTERVAL),
}

# Bis 0.4.x hieß das Intervall der Einsätze `scan_interval` (Standard 30 s).
LEGACY_CONF_SCAN_INTERVAL: Final = "scan_interval"

# Mindestabstand zwischen zwei Anfragen an denselben Endpunkt (Sekunden),
# Rate Limit plus ~10 % Reserve. Der Client hält ihn selbst ein – auch über
# ein Neuladen oder Neuanlegen des Eintrags hinweg (je Token) –, damit Home
# Assistant gar nicht erst in ein Rate Limit läuft.
ENDPOINT_MIN_SPACING: Final[dict[str, float]] = {
    "/operations/active": 5.5,
    "/operations/last": 5.5,
    "/operations/units": 61,
    "/ooelfv/export/events": 5.5,
    "/ooelfv/export/units": 61,
    "/user/absence": 1.1,
}

# Bereiche für Statistik und Diagnose-Entitäten am Gerät „FireOPS“.
API_OPERATIONS: Final = "operations"
API_EXPORT: Final = "export"
API_UNITS: Final = "units"
API_USER: Final = "user"
# Erst exakte Pfade (Fahrzeuge aus beiden APIs), dann Pfad-Anfänge.
API_PATHS: Final[dict[str, str]] = {
    "/operations/units": API_UNITS,
    "/ooelfv/export/units": API_UNITS,
}
API_PREFIXES: Final[dict[str, str]] = {
    "/operations/": API_OPERATIONS,
    "/ooelfv/": API_EXPORT,
    "/user/": API_USER,
}
ALL_APIS: Final = (API_OPERATIONS, API_EXPORT, API_UNITS, API_USER)

# `unit:read` wird einmal geprüft, auch wenn die Fahrzeuge aus der ÖÖLFV
# kommen (Diagnose). Scheitert die Prüfung (z. B. Rate Limit), frühestens
# nach dieser Zeit erneut.
UNIT_READ_RECHECK: Final = timedelta(minutes=10)

# Bei HTTP 429 wird zusätzlich zu `Retry-After` so viele Sekunden gewartet.
RETRY_AFTER_MARGIN: Final = 1

# Bei HTTP 429 (oder wenn der Client selbst warten muss) behalten die
# Entitäten ihre letzten Werte, solange diese höchstens so alt sind – bzw.
# höchstens drei Abfrage-Intervalle, falls das länger ist. Danach werden sie
# „nicht verfügbar“. Verbindungsfehler machen sie sofort „nicht verfügbar“.
STALE_DATA_LIMIT: Final = timedelta(minutes=5)

# Zeitüberschreitungen. Die ÖÖLFV-Export-API antwortet oft langsam.
REQUEST_TIMEOUT: Final = timedelta(seconds=15)
EXPORT_REQUEST_TIMEOUT: Final = timedelta(seconds=60)

# Bei HTTP 429 wird bei GET-Abfragen höchstens so lange (Sekunden) auf
# `Retry-After` gewartet und dann genau einmal neu versucht. Längere
# Wartezeiten übernimmt der Coordinator (nächste Abfrage nach Retry-After).
MAX_RETRY_AFTER: Final = 10

# Die ÖÖLFV-API liefert Zeiten ohne Zeitzone; sie sind österreichische Zeit.
EXPORT_TIME_ZONE: Final = "Europe/Vienna"

# ----------------------------------------------------------------------
# Abwesenheit
# ----------------------------------------------------------------------
# Schalter „Abwesenheit“: Einschalten setzt eine Abwesenheit ab sofort für
# diese Dauer (Stunden). Die API verlangt immer ein Ende (max. 1 Monat).
CONF_ABSENCE_DURATION: Final = "absence_duration"
DEFAULT_ABSENCE_DURATION: Final = 24
MIN_ABSENCE_DURATION: Final = 1
MAX_ABSENCE_DURATION: Final = 720

# ----------------------------------------------------------------------
# Anzeige
# ----------------------------------------------------------------------
# Zustand „Einsatzart“, wenn auf dem Gerät kein Einsatz vorhanden ist.
STATE_NO_OPERATION: Final = "Kein Einsatz"

# Die zwei Einsatz-Geräte.
SLOT_CURRENT: Final = "current"  # Aktueller Einsatz (nur laufend)
SLOT_PREVIOUS: Final = "previous"  # Letzter Einsatz (offen oder beendet)

# Bekannte Fahrzeug-Statuscodes laut OpenAPI-Spec. Unbekannte Codes werden
# unverändert angezeigt.
UNIT_STATUS_TEXT: Final[dict[str, str]] = {
    "FW": "Frei Wache",
    "AU": "Ausgerückt",
    "AE": "Am Einsatzort",
}

# HA-Zustände dürfen höchstens 255 Zeichen lang sein.
MAX_STATE_LENGTH: Final = 255

# Service-Aktionen
SERVICE_SET_ABSENCE: Final = "set_absence"
SERVICE_END_ABSENCE: Final = "end_absence"
ATTR_CONFIG_ENTRY_ID: Final = "config_entry_id"
ATTR_STARTS_AT: Final = "starts_at"
ATTR_ENDS_AT: Final = "ends_at"
