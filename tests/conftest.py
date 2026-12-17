"""Gemeinsame Test-Fixtures."""

from __future__ import annotations

from collections.abc import Generator
from typing import Any
from unittest.mock import AsyncMock, patch

from homeassistant.const import CONF_API_TOKEN
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.fireops.const import DEFAULT_BASE_URL, DOMAIN

ACTIVE_URL = f"{DEFAULT_BASE_URL}/operations/active"
TOKEN = "1|testtoken"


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
    """Ein eingerichteter FireOPS-Eintrag."""
    return MockConfigEntry(
        domain=DOMAIN,
        title="FireOPS (unofficial)",
        data={CONF_API_TOKEN: TOKEN},
        unique_id="abc",
    )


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
