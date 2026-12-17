"""Konstanten der FireOPS-Integration."""

from __future__ import annotations

from datetime import timedelta
import logging
from typing import Final

LOGGER = logging.getLogger(__package__)

DOMAIN: Final = "fireops"

# Anzeigename der Integration und Titel des Config Entries. Das Gerät heißt
# weiterhin nur „FireOPS“, damit die Entitäts-IDs kurz und stabil bleiben.
INTEGRATION_NAME: Final = "FireOPS (unofficial)"

# Basis-URL der FireOPS-API (v1). Laut OpenAPI-Spec gibt es nur diesen
# Produktiv-Server, deshalb wird sie bei der Einrichtung nicht abgefragt.
DEFAULT_BASE_URL: Final = "https://einsatz.bfk-perg.at/api/v1"

# Seite, auf der Benutzer ihre persönlichen API-Tokens anlegen.
TOKEN_URL: Final = "https://einsatz.bfk-perg.at/user/api-tokens"

# Endpunkt für aktive Einsätze (Permission `operation:read`).
ENDPOINT_ACTIVE_OPERATIONS: Final = "/operations/active"

# Die API erlaubt 1 Request alle 5 Sekunden pro Benutzer-Account.
# 30 Sekunden lassen Luft für andere Clients desselben Accounts.
DEFAULT_SCAN_INTERVAL: Final = 30
MIN_SCAN_INTERVAL: Final = 10
MAX_SCAN_INTERVAL: Final = 600

# Bei HTTP 429 wird höchstens so lange (Sekunden) auf `Retry-After`
# gewartet und dann genau einmal neu versucht. Längere Wartezeiten
# überlassen wir dem nächsten regulären Abfrage-Intervall.
MAX_RETRY_AFTER: Final = 10

REQUEST_TIMEOUT: Final = timedelta(seconds=15)

# Zustand des Sensors "Aktueller Einsatz", wenn kein Einsatz läuft.
STATE_NO_OPERATION: Final = "Kein Einsatz"
