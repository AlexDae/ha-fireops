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

# Zweiter, optionaler Token für die User API (Permission `absence:manage`).
# Der erste Token (Operations API) steht unter CONF_API_TOKEN.
CONF_USER_API_TOKEN: Final = "user_api_token"
CONF_REMOVE_USER_API_TOKEN: Final = "remove_user_api_token"

# Endpunkte
ENDPOINT_ACTIVE_OPERATIONS: Final = "/operations/active"  # operation:read
ENDPOINT_UNITS: Final = "/operations/units"  # unit:read
ENDPOINT_ABSENCE: Final = "/user/absence"  # absence:manage

# Aktive Einsätze: Limit 1 Request / 5 s pro Account. 30 s lassen Luft für
# andere Clients desselben Accounts. In den Optionen einstellbar.
DEFAULT_SCAN_INTERVAL: Final = 30
MIN_SCAN_INTERVAL: Final = 10
MAX_SCAN_INTERVAL: Final = 600

# Fahrzeuge: Limit 1 Request / Minute pro Account. 65 s statt 60 s, damit
# kleine Zeitabweichungen nicht zu HTTP 429 führen.
UNITS_SCAN_INTERVAL: Final = timedelta(seconds=65)

# Abwesenheit: Limit 100 / Minute. Ändert sich selten; nach eigenen
# Änderungen (setzen/beenden) wird sofort neu abgefragt.
ABSENCE_SCAN_INTERVAL: Final = timedelta(minutes=5)

# Schalter „Abwesenheit“: Einschalten setzt eine Abwesenheit ab sofort für
# diese Dauer (Stunden). In den Optionen einstellbar. Die API erlaubt
# höchstens einen Monat; 720 h = 30 Tage.
CONF_ABSENCE_DURATION: Final = "absence_duration"
DEFAULT_ABSENCE_DURATION: Final = 8
MIN_ABSENCE_DURATION: Final = 1
MAX_ABSENCE_DURATION: Final = 720

# Bei HTTP 429 wird bei GET-Abfragen höchstens so lange (Sekunden) auf
# `Retry-After` gewartet und dann genau einmal neu versucht. Längere
# Wartezeiten übernimmt der Coordinator (nächste Abfrage nach Retry-After).
MAX_RETRY_AFTER: Final = 10

REQUEST_TIMEOUT: Final = timedelta(seconds=15)

# Anzahl fester „Plätze“ für gleichzeitige Einsätze im Gerät „Aktiver Einsatz“.
# Platz 1 = zuletzt alarmierter Einsatz, Platz 2 = der davor. Weitere
# Einsätze stehen im Attribut `operations` des Sensors „Anzahl“.
OPERATION_SLOTS: Final = 2

# Zustand der Einsatz-Sensoren, wenn auf dem Platz kein Einsatz läuft.
STATE_NO_OPERATION: Final = "Kein Einsatz"

# Bekannte Fahrzeug-Statuscodes laut OpenAPI-Spec. Unbekannte Codes werden
# unverändert angezeigt.
UNIT_STATUS_TEXT: Final[dict[str, str]] = {
    "FW": "Frei Wache",
    "AU": "Ausgerückt",
    "AE": "Am Einsatzort",
}

# Service-Aktionen
SERVICE_SET_ABSENCE: Final = "set_absence"
SERVICE_END_ABSENCE: Final = "end_absence"
ATTR_CONFIG_ENTRY_ID: Final = "config_entry_id"
ATTR_STARTS_AT: Final = "starts_at"
ATTR_ENDS_AT: Final = "ends_at"
