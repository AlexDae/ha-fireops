"""Gemeinsame Test-Fixtures."""

from __future__ import annotations

from collections.abc import Generator
from typing import Any
from unittest.mock import AsyncMock, patch

from homeassistant.const import CONF_API_TOKEN
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.fireops.const import (
    CONF_USER_API_TOKEN,
    DEFAULT_BASE_URL,
    DOMAIN,
)

ACTIVE_URL = f"{DEFAULT_BASE_URL}/operations/active"
UNITS_URL = f"{DEFAULT_BASE_URL}/operations/units"
ABSENCE_URL = f"{DEFAULT_BASE_URL}/user/absence"

# Platzhalter – NIE echte Tokens verwenden (siehe CLAUDE.md).
TOKEN = "1|testtoken"
USER_TOKEN = "2|testusertoken"

NO_ABSENCE: dict[str, Any] = {
    "is_absent": False,
    "starts_at": None,
    "ends_at": None,
    "upcoming_starts_at": None,
    "upcoming_ends_at": None,
}


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations: None) -> None:
    """Custom Components in allen Tests laden."""


@pytest.fixture(autouse=True)
def no_sleep() -> Generator[AsyncMock]:
    """Wartezeiten nach HTTP 429 in Tests überspringen."""
    with patch("custom_components.fireops.api.asyncio.sleep", AsyncMock()) as mock:
        yield mock


@pytest.fixture
def mock_entry() -> MockConfigEntry:
    """Ein eingerichteter FireOPS-Eintrag ohne User-API-Token."""
    return MockConfigEntry(
        domain=DOMAIN,
        title="FireOPS (unofficial)",
        data={CONF_API_TOKEN: TOKEN},
        unique_id="abc",
    )


@pytest.fixture
def mock_entry_user() -> MockConfigEntry:
    """Ein eingerichteter FireOPS-Eintrag mit User-API-Token."""
    return MockConfigEntry(
        domain=DOMAIN,
        title="FireOPS (unofficial)",
        data={CONF_API_TOKEN: TOKEN, CONF_USER_API_TOKEN: USER_TOKEN},
        unique_id="abcd",
    )


def unit(**overrides: Any) -> dict[str, Any]:
    """Beispiel-Einheit nach Schema `OperationUnit` aus der OpenAPI-Spec."""
    data: dict[str, Any] = {
        "id": 145,
        "unid": "4230401",
        "unid_long": "TLF Baumgartenberg",
        "eid": 0,
        "num_1": None,
        "callname": "TANK",
        "unityp": "TLF-2",
        "unit_status": "FW",
        "lastStatusTimestamp": "2024-06-15T12:30:00+02:00",
        "status_florianstation": "",
        "latitude": 48.21516,
        "longitude": 14.74387,
        "s_name": "Baumgartenberg",
        "act_tetragroup": "FW-PE-HAUPT",
        "event_id": None,
        "created_at": "2024-06-15T12:30:00+02:00",
        "updated_at": "2024-06-15T12:30:00+02:00",
    }
    data.update(overrides)
    return data


def florian_station(**overrides: Any) -> dict[str, Any]:
    """Die Florianstation als Einheit (Typ FEUERW)."""
    data: dict[str, Any] = {
        "id": 144,
        "unid": "4230400",
        "unid_long": "Florian Baumgartenberg",
        "callname": None,
        "unityp": "FEUERW",
        "status_florianstation": "0",
    }
    data.update(overrides)
    return unit(**data)


def operation(**overrides: Any) -> dict[str, Any]:
    """Beispiel-Einsatz nach Schema `OperationEvent` aus der OpenAPI-Spec."""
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
        "sub_eng": "Brandmeldealarm",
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
