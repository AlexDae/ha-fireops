"""Gemeinsame Test-Fixtures.

Alle Tokens hier sind Platzhalter – NIE echte Tokens verwenden (CLAUDE.md).
"""

from __future__ import annotations

from collections.abc import Generator
from typing import Any
from unittest.mock import AsyncMock, PropertyMock, patch

from homeassistant.const import CONF_API_TOKEN
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.fireops.const import DEFAULT_BASE_URL, DOMAIN

ACTIVE_URL = f"{DEFAULT_BASE_URL}/operations/active"
LAST_URL = f"{DEFAULT_BASE_URL}/operations/last"
UNITS_URL = f"{DEFAULT_BASE_URL}/operations/units"
ABSENCE_URL = f"{DEFAULT_BASE_URL}/user/absence"
EXPORT_EVENTS_URL = f"{DEFAULT_BASE_URL}/ooelfv/export/events"
EXPORT_UNITS_URL = f"{DEFAULT_BASE_URL}/ooelfv/export/units"

TOKEN = "1|testtoken"

NO_ABSENCE: dict[str, Any] = {
    "is_absent": False,
    "starts_at": None,
    "ends_at": None,
    "upcoming_starts_at": None,
    "upcoming_ends_at": None,
}
FORBIDDEN = {"message": "This action is unauthorized."}
UNAUTH = {"message": "Unauthenticated."}


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations: None) -> None:
    """Custom Components in allen Tests laden."""


@pytest.fixture(autouse=True)
def no_sleep() -> Generator[AsyncMock]:
    """Wartezeiten nach HTTP 429 in Tests überspringen."""
    with (
        patch("custom_components.fireops.api.asyncio.sleep", AsyncMock()) as mock,
        patch("custom_components.fireops.operation_create.asyncio.sleep", mock),
    ):
        yield mock


CREATE_URL = f"{DEFAULT_BASE_URL}/operations"
CLOSE_URL = f"{DEFAULT_BASE_URL}/operations/close"
CREATE_TOKEN = "2|testcreatetoken"


@pytest.fixture(autouse=True)
def no_unexpected_alarm(
    request: pytest.FixtureRequest, aioclient_mock: AiohttpClientMocker
) -> Generator[None]:
    """Schutznetz: Kein Test darf unbemerkt einen Einsatz anlegen/beenden.

    Nur Tests mit `@pytest.mark.allow_create` dürfen `POST /operations…`
    senden. Alle anderen schlagen fehl, sobald so eine Anfrage auftaucht.
    """
    yield
    if request.node.get_closest_marker("allow_create"):
        return
    posts = [
        str(call[1])
        for call in aioclient_mock.mock_calls
        if call[0] == "POST" and str(call[1]).startswith(CREATE_URL)
    ]
    assert not posts, f"Unerwartete Einsatzanlage: {posts}"


@pytest.fixture
def mock_entry() -> MockConfigEntry:
    """Ein eingerichteter FireOPS-Eintrag (aktuelles Format, Version 2)."""
    return MockConfigEntry(
        domain=DOMAIN,
        title="FireOPS (unofficial)",
        data={CONF_API_TOKEN: TOKEN},
        unique_id="abc",
        version=2,
    )


def mock_api(
    aioclient_mock: AiohttpClientMocker,
    *,
    active: list | None = None,
    last: list | None = None,
    export_events: list | None = None,
    export_units: list | None = None,
    units: list | None = None,
    absence: dict | None = None,
    statuses: dict[str, tuple[int, dict]] | None = None,
) -> None:
    """Alle Endpunkte registrieren. `statuses` überschreibt einzelne mit Fehlern."""
    active = active or []
    bodies: dict[str, Any] = {
        ACTIVE_URL: active,
        LAST_URL: last if last is not None else list(active),
        EXPORT_EVENTS_URL: {"event": export_events or []},
        EXPORT_UNITS_URL: {"unit": export_units or []},
        UNITS_URL: units or [],
        ABSENCE_URL: absence or NO_ABSENCE,
    }
    statuses = statuses or {}
    for url, body in bodies.items():
        if url in statuses:
            status, error = statuses[url]
            aioclient_mock.get(url, status=status, json=error)
        else:
            aioclient_mock.get(url, json=body)


def operation(**overrides: Any) -> dict[str, Any]:
    """Beispiel-Einsatz nach Schema `OperationEvent` (Operations API)."""
    data: dict[str, Any] = {
        "id": 4271,
        "created_at": "2024-06-15T12:30:00+02:00",
        "updated_at": "2024-06-15T12:31:00+02:00",
        "hashcode": None,
        "eid": "9926061512300",
        "num_1": "M99260527143421",
        "exercise": False,
        "alarm_lev": 1,
        "category": "BRAND",
        "tycod": "B0-BMA",
        "sub_tycod": "BMA1-BR",
        "typ_eng": "Brandmeldealarm",
        "sub_eng": "Brandmeldealarm Objekt",
        "event_alarmtext": "Brandmeldealarm ausgelöst",
        "create_time": "2024-06-15T12:30:00+02:00",
        "firstdispatch_time": "2024-06-15T12:30:15+02:00",
        "free_time": None,
        "municipal": "Baumgartenberg",
        "location": "Musterstraße 3",
        "location_info": "Erdgeschoß",
        "location_involved": None,
        "latitude": 48.21516,
        "longitude": 14.74387,
        "caller_name": "Max Mustermann",
        "caller_adress": "Musterstraße 3, 4342 Baumgartenberg",
        "caller_number": "+43123456789",
        "alternative_caller_name": None,
        "alternative_caller_number": None,
        "firedepartment_id": 407105,
        "firedepartment_name": "FF Baumgartenberg",
        "firedepartment_dispatch_time": "2024-06-15T12:30:20+02:00",
        "firedepartment_accepted_time": "2024-06-15T12:30:45+02:00",
        "firedepartment_free_time": None,
    }
    data.update(overrides)
    return data


def export_event(**overrides: Any) -> dict[str, Any]:
    """Beispiel-Einsatz nach Schema `OoelfvEvent` (OÖLFV-Export, ohne Zeitzone)."""
    data: dict[str, Any] = {
        "eid": 122,
        "num_1": "M99260527143421",
        "municipal": "Baumgartenberg",
        "street": "Musterstraße",
        "st_num": "3",
        "plz": "4342",
        "location": "Musterstraße 3 Baumgartenberg",
        "location_info": "Erdgeschoß",
        "tycod": "B0-BMA",
        "sub_tycod": "BMA1-BR",
        "typ_eng": "Brandmeldealarm",
        "sub_eng": "Brandmeldealarm Objekt",
        "priority": 1,
        "alarm_lev": 1,
        "event_alarmtext": "Brandmeldealarm ausgelöst",
        "exercise": "N",
        "create_time": "2024-06-15 12:30:00",
        "firstdispatch_time": "2024-06-15 12:30:15",
        "free_time": None,
        "esz_name": "401010001",
        "esz_fw_name": "Feuerwehr Baumgartenberg",
        "latitude": 48.21516,
        "longitude": 14.74387,
        "talk_group": "FW-PE-HAUPT",
        "caller_name": "Max Mustermann",
        "caller_number": "+43123456789",
        "call_sour": "122",
        "units": [
            {
                "unit": [
                    {
                        "unid": "4230401",
                        "unid_long": "TLF",
                        "s_name": "Baumgartenberg",
                        "dispatch_time": "2024-06-15 12:30:20",
                        "alert_time": "2024-06-15 12:30:25",
                        "accepted_time": "2024-06-15 12:31:00",
                        "enroute_time": "2024-06-15 12:35:00",
                        "arrive_time": "2024-06-15 12:42:00",
                        "free_time": None,
                        "sirenprogram": "FEUER",
                    },
                    {
                        "unid": "9999999",
                        "unid_long": "Feuerwehr/Florian Nachbarort",
                        "s_name": "Nachbarort",
                        "alert_time": "2024-06-15 12:31:00",
                        "sirenprogram": "KEIN PROGRAMM",
                    },
                ]
            }
        ],
        "calldata": [
            {"call": [{"name": "Max Mustermann", "anrufertelefon": "+43123456789"}]}
        ],
        "actions": [
            {
                "action": [
                    {
                        "action": "Polizei verständigen",
                        "status": "ERLEDIGT",
                        "timestamp": "2024-06-15 12:33:00",
                    },
                    {
                        "action": "Rettung nachalarmieren",
                        "status": "OFFEN",
                        "timestamp": "2024-06-15 12:40:00",
                    },
                ]
            }
        ],
    }
    data.update(overrides)
    return data


def export_unit(**overrides: Any) -> dict[str, Any]:
    """Beispiel-Fahrzeug nach Schema `OoelfvUnit` (mit Position)."""
    data: dict[str, Any] = {
        "unid": "4230401",
        "unid_long": "TLF",
        "eid": 122,
        "num_1": None,
        "callname": "TANK",
        "sybosId": "1234",
        "unityp": "TLF-2",
        "unit_status": "FW",
        "lastStatusTimestamp": "2024-06-15 12:20:00",
        "status_florianstation": "",
        "latitude": 48.2201,
        "longitude": 14.7502,
        "station": "40710501",
        "s_name": "Baumgartenberg",
        "act_tetragroup": "FW_PE_HAUPT",
    }
    data.update(overrides)
    return data


def florian_station(**overrides: Any) -> dict[str, Any]:
    """Die Florianstation als Einheit (Typ FEUERW)."""
    data: dict[str, Any] = {
        "unid": "4230400",
        "unid_long": "Florian Baumgartenberg",
        "callname": None,
        "unityp": "FEUERW",
        "status_florianstation": "0",
        "sybosId": None,
    }
    data.update(overrides)
    return export_unit(**data)


@pytest.fixture
def entity_registry_enabled_by_default() -> Generator[None]:
    """Auch standardmäßig deaktivierte Entitäten aktivieren (wie im HA-Core)."""
    with patch(
        "homeassistant.helpers.entity.Entity.entity_registry_enabled_default",
        new_callable=PropertyMock,
        return_value=True,
    ):
        yield
