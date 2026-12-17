"""Tests für Einrichtung, erneute Anmeldung und Optionen."""

from __future__ import annotations

from homeassistant.config_entries import SOURCE_USER
from homeassistant.const import CONF_API_TOKEN, CONF_SCAN_INTERVAL
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.fireops.config_flow import _token_unique_id
from custom_components.fireops.const import DOMAIN

from .conftest import ACTIVE_URL, TOKEN


async def test_user_flow_success(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """Gültiger Token legt den Eintrag an; Token wird mit Bearer gesendet."""
    aioclient_mock.get(ACTIVE_URL, json=[])

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_API_TOKEN: f"  {TOKEN}  "}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "FireOPS (unofficial)"
    assert result["data"] == {CONF_API_TOKEN: TOKEN}
    assert result["result"].unique_id == _token_unique_id(TOKEN)

    headers = aioclient_mock.mock_calls[0][3]
    assert headers["Authorization"] == f"Bearer {TOKEN}"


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
        (
            422,
            {"success": False, "message": "no valid firedepartment"},
            "no_firedepartment",
        ),
        (
            500,
            {"success": False, "message": "An unexpected error occurred."},
            "cannot_connect",
        ),
    ],
)
async def test_user_flow_errors(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    status: int,
    body: dict,
    error: str,
) -> None:
    """API-Fehler erscheinen als passende Meldung im Dialog."""
    aioclient_mock.get(ACTIVE_URL, status=status, json=body)

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_API_TOKEN: TOKEN}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": error}


async def test_user_flow_rate_limited(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """Zwei 429 hintereinander -> Fehler „rate_limited“ (nach einem Retry)."""
    aioclient_mock.get(
        ACTIVE_URL,
        status=429,
        json={"status": False, "message": "Too many requests.", "data": []},
        headers={"Retry-After": "3"},
    )
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_API_TOKEN: TOKEN}
    )
    assert result["errors"] == {"base": "rate_limited"}
    assert aioclient_mock.call_count == 2


async def test_user_flow_already_configured(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """Derselbe Token kann nicht zweimal eingerichtet werden."""
    MockConfigEntry(
        domain=DOMAIN, data={CONF_API_TOKEN: TOKEN}, unique_id=_token_unique_id(TOKEN)
    ).add_to_hass(hass)

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_API_TOKEN: TOKEN}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"
    assert aioclient_mock.call_count == 0


async def test_reauth_flow(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_entry: MockConfigEntry,
) -> None:
    """Erneute Anmeldung ersetzt den Token im bestehenden Eintrag."""
    mock_entry.add_to_hass(hass)
    aioclient_mock.get(ACTIVE_URL, json=[])

    result = await mock_entry.start_reauth_flow(hass)
    assert result["step_id"] == "reauth_confirm"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_API_TOKEN: "2|newtoken"}
    )
    await hass.async_block_till_done()
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"
    assert mock_entry.data[CONF_API_TOKEN] == "2|newtoken"
    assert mock_entry.unique_id == _token_unique_id("2|newtoken")


async def test_options_flow(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_entry: MockConfigEntry,
) -> None:
    """Abfrage-Intervall lässt sich ändern."""
    mock_entry.add_to_hass(hass)
    aioclient_mock.get(ACTIVE_URL, json=[])
    await hass.config_entries.async_setup(mock_entry.entry_id)
    await hass.async_block_till_done()

    result = await hass.config_entries.options.async_init(mock_entry.entry_id)
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {CONF_SCAN_INTERVAL: 60}
    )
    await hass.async_block_till_done()
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert mock_entry.options == {CONF_SCAN_INTERVAL: 60}
    assert mock_entry.runtime_data.update_interval.total_seconds() == 60
