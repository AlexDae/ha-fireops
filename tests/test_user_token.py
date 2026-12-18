"""Eigener Token für die Abwesenheit (User API).

Die Abwesenheit gehört dem Benutzer des Tokens. Mit einem eigenen Token läuft
sie über dessen Konto, auch wenn der Haupt-Token einem anderen gehört.
Alle Tokens sind Platzhalter.
"""

from __future__ import annotations

from homeassistant.const import CONF_API_TOKEN
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.components.diagnostics import (
    get_diagnostics_for_config_entry,
)
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker
from pytest_homeassistant_custom_component.typing import ClientSessionGenerator

from custom_components.fireops.const import DOMAIN

from .conftest import ABSENCE_URL, ACTIVE_URL, FORBIDDEN, NO_ABSENCE, TOKEN, mock_api
from .helpers import calls, setup_entry

USER_TOKEN = "3|testusertoken"
OPTIONS = {
    "operations_interval": 6,
    "export_interval": 6,
    "units_interval": 62,
    "user_interval": 10,
    "absence_duration": 24,
    "allow_create": False,
}


@pytest.fixture
def user_entry() -> MockConfigEntry:
    """Eintrag mit eigenem Token für die Abwesenheit."""
    return MockConfigEntry(
        domain=DOMAIN,
        data={CONF_API_TOKEN: TOKEN, "user_token": USER_TOKEN},
        options={"allow_create": False},
        unique_id="abc",
        version=2,
        minor_version=2,
    )


async def test_absence_uses_user_token(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, user_entry
) -> None:
    """Abwesenheit mit dem eigenen Token, alles andere mit dem Haupt-Token."""
    mock_api(aioclient_mock)
    await setup_entry(hass, user_entry)
    assert {c[3]["Authorization"] for c in calls(aioclient_mock, ABSENCE_URL)} == {
        f"Bearer {USER_TOKEN}"
    }
    assert {c[3]["Authorization"] for c in calls(aioclient_mock, ACTIVE_URL)} == {
        f"Bearer {TOKEN}"
    }
    assert hass.states.get("switch.abwesenheit") is not None


async def test_setup_with_user_token(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """Optionales Feld bei der Einrichtung; geprüft mit GET /user/absence."""
    aioclient_mock.get(ACTIVE_URL, json=[])
    aioclient_mock.get(ABSENCE_URL, status=403, json=FORBIDDEN)
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": "user"}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_API_TOKEN: TOKEN, "user_token": USER_TOKEN}
    )
    assert result["errors"] == {"user_token": "missing_absence_manage"}

    aioclient_mock.clear_requests()
    aioclient_mock.get(ACTIVE_URL, status=200, json=[])
    aioclient_mock.get(ABSENCE_URL, status=401, json={"message": "Unauthenticated."})
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_API_TOKEN: TOKEN, "user_token": "9|wrong"}
    )
    assert result["errors"] == {"user_token": "invalid_auth"}

    aioclient_mock.clear_requests()
    mock_api(aioclient_mock)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_API_TOKEN: TOKEN, "user_token": f" {USER_TOKEN} "}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"] == {CONF_API_TOKEN: TOKEN, "user_token": USER_TOKEN}


async def test_options_set_require_and_remove(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, mock_entry
) -> None:
    """Optionen: ohne Token -> Fehler; mit Token -> gespeichert; aus -> gelöscht."""
    mock_api(aioclient_mock, absence=NO_ABSENCE)
    await setup_entry(hass, mock_entry)

    result = await hass.config_entries.options.async_init(mock_entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {**OPTIONS, "use_user_token": True}
    )
    assert result["errors"] == {"user_token": "user_token_required"}

    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {**OPTIONS, "use_user_token": True, "user_token": USER_TOKEN},
    )
    await hass.async_block_till_done(wait_background_tasks=True)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert mock_entry.data["user_token"] == USER_TOKEN

    result = await hass.config_entries.options.async_init(mock_entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {**OPTIONS, "use_user_token": False}
    )
    await hass.async_block_till_done(wait_background_tasks=True)
    assert "user_token" not in mock_entry.data


async def test_options_invalid_user_token(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, user_entry
) -> None:
    """Falscher neuer Token: Fehler am Feld, alter bleibt."""
    mock_api(aioclient_mock)
    await setup_entry(hass, user_entry)
    aioclient_mock.clear_requests()
    aioclient_mock.get(ABSENCE_URL, status=401, json={"message": "Unauthenticated."})
    result = await hass.config_entries.options.async_init(user_entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {**OPTIONS, "use_user_token": True, "user_token": "9|wrong"},
    )
    assert result["errors"] == {"user_token": "invalid_auth"}
    assert user_entry.data["user_token"] == USER_TOKEN


async def test_diagnostics_hide_user_token(
    hass: HomeAssistant,
    hass_client: ClientSessionGenerator,
    aioclient_mock: AiohttpClientMocker,
    user_entry,
) -> None:
    """Auch der Token für die Abwesenheit ist geschwärzt."""
    mock_api(aioclient_mock)
    await setup_entry(hass, user_entry)
    result = await get_diagnostics_for_config_entry(hass, hass_client, user_entry)
    assert USER_TOKEN not in str(result)
    assert result["entry"]["data"]["user_token"] == "**REDACTED**"


@pytest.mark.parametrize(
    ("status", "body", "error"),
    [
        (403, {"message": "Your account has been blocked."}, "account_blocked"),
        (429, {}, "rate_limited"),
        (500, {"message": "x"}, "cannot_connect"),
    ],
)
async def test_user_token_check_errors(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    status: int,
    body: dict,
    error: str,
) -> None:
    """Weitere Prüf-Fehler des Abwesenheits-Tokens am Feld."""
    aioclient_mock.get(ACTIVE_URL, json=[])
    aioclient_mock.get(ABSENCE_URL, status=status, json=body)
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": "user"}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_API_TOKEN: TOKEN, "user_token": USER_TOKEN}
    )
    assert result["errors"] == {"user_token": error}


async def test_user_token_unexpected_error(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, monkeypatch
) -> None:
    """Unerwarteter Fehler: „unknown“."""

    async def boom(*_args, **_kwargs):
        raise ValueError("kaputt")

    aioclient_mock.get(ACTIVE_URL, json=[])
    monkeypatch.setattr(
        "custom_components.fireops.config_flow.FireOpsClient.async_get_absence", boom
    )
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": "user"}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_API_TOKEN: TOKEN, "user_token": USER_TOKEN}
    )
    assert result["errors"] == {"user_token": "unknown"}
