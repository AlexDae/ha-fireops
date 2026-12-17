"""Tests für Einrichtung, erneute Anmeldung, Neu konfigurieren und Optionen."""

from __future__ import annotations

from homeassistant.config_entries import SOURCE_USER
from homeassistant.const import CONF_API_TOKEN, CONF_SCAN_INTERVAL
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.fireops.config_flow import _token_unique_id
from custom_components.fireops.const import (
    CONF_REMOVE_USER_API_TOKEN,
    CONF_USER_API_TOKEN,
    DOMAIN,
)

from .conftest import ABSENCE_URL, ACTIVE_URL, NO_ABSENCE, TOKEN, UNITS_URL, USER_TOKEN


def _mock_ok(aioclient_mock: AiohttpClientMocker) -> None:
    aioclient_mock.get(ACTIVE_URL, json=[])
    aioclient_mock.get(UNITS_URL, json=[])
    aioclient_mock.get(ABSENCE_URL, json=NO_ABSENCE)


async def _start(hass: HomeAssistant) -> dict:
    return await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )


async def test_flow_with_user_token(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """Beide Schritte: Operations-Token, dann User-API-Token."""
    _mock_ok(aioclient_mock)
    result = await _start(hass)
    assert result["step_id"] == "user"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_API_TOKEN: f"  {TOKEN}  "}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user_api"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_USER_API_TOKEN: USER_TOKEN}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "FireOPS (unofficial)"
    assert result["data"] == {CONF_API_TOKEN: TOKEN, CONF_USER_API_TOKEN: USER_TOKEN}
    assert result["result"].unique_id == _token_unique_id(TOKEN)

    # Jeder Token wurde an seinem Endpunkt geprüft.
    checked = {
        (str(url), headers["Authorization"])
        for _, url, _, headers in aioclient_mock.mock_calls[:2]
    }
    assert (ACTIVE_URL, f"Bearer {TOKEN}") in checked
    assert (ABSENCE_URL, f"Bearer {USER_TOKEN}") in checked


async def test_flow_without_user_token(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """User-API-Token leer lassen -> Eintrag ohne Abwesenheit."""
    _mock_ok(aioclient_mock)
    result = await _start(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_API_TOKEN: TOKEN}
    )
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"] == {CONF_API_TOKEN: TOKEN}


@pytest.mark.parametrize(
    ("status", "body", "error"),
    [
        (401, {"message": "Unauthenticated."}, "invalid_auth"),
        (403, {"message": "This action is unauthorized."}, "missing_permission"),
        (
            403,
            {"message": "Your account has been blocked. Please contact administrator."},
            "account_blocked",
        ),
        (422, {"success": False, "message": "no firedepartment"}, "no_firedepartment"),
        (500, {"success": False, "message": "unexpected"}, "cannot_connect"),
    ],
)
async def test_operations_token_errors(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    status: int,
    body: dict,
    error: str,
) -> None:
    """Fehler beim Operations-Token stehen am Feld; genau EINE Anfrage."""
    aioclient_mock.get(ACTIVE_URL, status=status, json=body)
    result = await _start(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_API_TOKEN: TOKEN}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {CONF_API_TOKEN: error}
    assert aioclient_mock.call_count == 1


@pytest.mark.parametrize(
    ("status", "body", "error"),
    [
        (401, {"message": "Unauthenticated."}, "invalid_auth"),
        (403, {"message": "Invalid ability provided."}, "missing_permission_absence"),
    ],
)
async def test_user_token_errors(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    status: int,
    body: dict,
    error: str,
) -> None:
    """Fehler beim User-API-Token; danach lässt sich ohne Token abschließen."""
    aioclient_mock.get(ACTIVE_URL, json=[])
    aioclient_mock.get(UNITS_URL, json=[])
    aioclient_mock.get(ABSENCE_URL, status=status, json=body)
    result = await _start(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_API_TOKEN: TOKEN}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_USER_API_TOKEN: USER_TOKEN}
    )
    assert result["step_id"] == "user_api"
    assert result["errors"] == {CONF_USER_API_TOKEN: error}

    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["type"] is FlowResultType.CREATE_ENTRY


async def test_rate_limited(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """Zwei 429 hintereinander -> Fehler; insgesamt genau zwei Anfragen."""
    aioclient_mock.get(
        ACTIVE_URL,
        status=429,
        json={"status": False, "message": "Too many requests.", "data": []},
        headers={"Retry-After": "3"},
    )
    result = await _start(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_API_TOKEN: TOKEN}
    )
    assert result["errors"] == {CONF_API_TOKEN: "rate_limited"}
    assert aioclient_mock.call_count == 2


async def test_already_configured(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """Derselbe Operations-Token kann nicht zweimal eingerichtet werden."""
    MockConfigEntry(
        domain=DOMAIN, data={CONF_API_TOKEN: TOKEN}, unique_id=_token_unique_id(TOKEN)
    ).add_to_hass(hass)
    result = await _start(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_API_TOKEN: TOKEN}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"
    assert aioclient_mock.call_count == 0


async def test_reauth_asks_only_for_rejected_user_token(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_entry_user: MockConfigEntry,
) -> None:
    """Nur der User-Token wird abgelehnt -> nur dieses Feld wird abgefragt."""
    mock_entry_user.add_to_hass(hass)
    aioclient_mock.get(ACTIVE_URL, json=[])
    aioclient_mock.get(ABSENCE_URL, status=401, json={"message": "Unauthenticated."})

    result = await mock_entry_user.start_reauth_flow(hass)
    assert result["step_id"] == "reauth_confirm"
    assert list(result["data_schema"].schema) == [CONF_USER_API_TOKEN]

    aioclient_mock.clear_requests()
    _mock_ok(aioclient_mock)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_USER_API_TOKEN: "3|newusertoken"}
    )
    await hass.async_block_till_done()
    assert result["reason"] == "reauth_successful"
    assert mock_entry_user.data[CONF_USER_API_TOKEN] == "3|newusertoken"
    assert mock_entry_user.data[CONF_API_TOKEN] == TOKEN
    assert mock_entry_user.unique_id == "abcd"


async def test_reauth_operations_token(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_entry: MockConfigEntry,
) -> None:
    """Operations-Token abgelehnt -> neuer Token, neue unique_id."""
    mock_entry.add_to_hass(hass)
    aioclient_mock.get(ACTIVE_URL, status=401, json={"message": "Unauthenticated."})
    result = await mock_entry.start_reauth_flow(hass)
    assert list(result["data_schema"].schema) == [CONF_API_TOKEN]

    # Leeres Formular -> Hinweis statt Abbruch.
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["errors"] == {"base": "token_required"}

    aioclient_mock.clear_requests()
    _mock_ok(aioclient_mock)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_API_TOKEN: "4|newtoken"}
    )
    await hass.async_block_till_done()
    assert result["reason"] == "reauth_successful"
    assert mock_entry.data[CONF_API_TOKEN] == "4|newtoken"
    assert mock_entry.unique_id == _token_unique_id("4|newtoken")


async def test_reconfigure_add_and_remove_user_token(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_entry: MockConfigEntry,
) -> None:
    """User-API-Token nachträglich eintragen und wieder entfernen."""
    mock_entry.add_to_hass(hass)
    _mock_ok(aioclient_mock)
    await hass.config_entries.async_setup(mock_entry.entry_id)
    await hass.async_block_till_done()

    result = await mock_entry.start_reconfigure_flow(hass)
    assert result["step_id"] == "reconfigure"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_USER_API_TOKEN: USER_TOKEN}
    )
    await hass.async_block_till_done()
    assert result["reason"] == "reconfigure_successful"
    assert mock_entry.data == {CONF_API_TOKEN: TOKEN, CONF_USER_API_TOKEN: USER_TOKEN}
    assert mock_entry.runtime_data.absence is not None

    result = await mock_entry.start_reconfigure_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_REMOVE_USER_API_TOKEN: True}
    )
    await hass.async_block_till_done()
    assert mock_entry.data == {CONF_API_TOKEN: TOKEN}
    assert mock_entry.runtime_data.absence is None


async def test_options_flow(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_entry: MockConfigEntry,
) -> None:
    """Abfrage-Intervall lässt sich ändern."""
    mock_entry.add_to_hass(hass)
    _mock_ok(aioclient_mock)
    await hass.config_entries.async_setup(mock_entry.entry_id)
    await hass.async_block_till_done()

    result = await hass.config_entries.options.async_init(mock_entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {CONF_SCAN_INTERVAL: 60}
    )
    await hass.async_block_till_done()
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert mock_entry.options == {CONF_SCAN_INTERVAL: 60}
    assert mock_entry.runtime_data.operations.update_interval.total_seconds() == 60


async def test_options_absence_duration(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_entry_user: MockConfigEntry,
) -> None:
    """Mit User-Token gibt es zusätzlich die Dauer für den Schalter."""
    mock_entry_user.add_to_hass(hass)
    _mock_ok(aioclient_mock)
    await hass.config_entries.async_setup(mock_entry_user.entry_id)
    await hass.async_block_till_done()

    result = await hass.config_entries.options.async_init(mock_entry_user.entry_id)
    assert "absence_duration" in result["data_schema"].schema
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {CONF_SCAN_INTERVAL: 30, "absence_duration": 24}
    )
    await hass.async_block_till_done()
    assert mock_entry_user.options == {CONF_SCAN_INTERVAL: 30, "absence_duration": 24}


async def test_options_without_user_token_has_no_duration(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_entry: MockConfigEntry,
) -> None:
    """Ohne User-Token wird die Dauer nicht angeboten."""
    mock_entry.add_to_hass(hass)
    _mock_ok(aioclient_mock)
    await hass.config_entries.async_setup(mock_entry.entry_id)
    await hass.async_block_till_done()
    result = await hass.config_entries.options.async_init(mock_entry.entry_id)
    assert "absence_duration" not in result["data_schema"].schema
