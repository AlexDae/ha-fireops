"""Einrichtung, erneute Anmeldung, Neu konfigurieren, Optionen, Migration."""

from __future__ import annotations

from homeassistant.config_entries import SOURCE_USER, ConfigEntryState
from homeassistant.const import CONF_API_TOKEN
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.fireops.config_flow import _token_unique_id
from custom_components.fireops.const import DOMAIN

from .conftest import ABSENCE_URL, ACTIVE_URL, FORBIDDEN, TOKEN, mock_api
from .helpers import calls


async def _start(hass: HomeAssistant) -> dict:
    return await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )


async def test_user_flow(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """Token + Häkchen (aus), genau eine Prüf-Anfrage (aktive Einsätze)."""
    mock_api(aioclient_mock)
    result = await _start(hass)
    assert result["step_id"] == "user"
    assert list(result["data_schema"].schema) == [
        CONF_API_TOKEN,
        "user_token",
        "allow_create",
    ]

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_API_TOKEN: f"  {TOKEN}  "}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "FireOPS (unofficial)"
    assert result["data"] == {CONF_API_TOKEN: TOKEN}
    assert result["options"] == {"allow_create": False}
    assert result["result"].unique_id == _token_unique_id(TOKEN)
    assert result["result"].version == 2
    first = aioclient_mock.mock_calls[0]
    assert str(first[1]) == ACTIVE_URL
    assert first[3]["Authorization"] == f"Bearer {TOKEN}"


@pytest.mark.parametrize(
    ("status", "body", "error"),
    [
        (401, {"message": "Unauthenticated."}, "invalid_auth"),
        (403, FORBIDDEN, "missing_permission"),
        (
            403,
            {"message": "Your account has been blocked. Please contact administrator."},
            "account_blocked",
        ),
        (422, {"success": False, "message": "no firedepartment"}, "no_firedepartment"),
        (500, {"success": False, "message": "unexpected"}, "cannot_connect"),
    ],
)
async def test_user_flow_errors(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    status: int,
    body: dict,
    error: str,
) -> None:
    """Fehler stehen am Feld; genau EINE Anfrage."""
    aioclient_mock.get(ACTIVE_URL, status=status, json=body)
    result = await _start(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_API_TOKEN: TOKEN}
    )
    assert result["errors"] == {CONF_API_TOKEN: error}
    assert aioclient_mock.call_count == 1


async def test_unexpected_error(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """Unerwarteter Fehler -> „unknown“."""
    aioclient_mock.get(ACTIVE_URL, exc=RuntimeError("boom"))
    result = await _start(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_API_TOKEN: TOKEN}
    )
    assert result["errors"] == {CONF_API_TOKEN: "unknown"}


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
    """Derselbe Token kann nicht zweimal eingerichtet werden."""
    MockConfigEntry(
        domain=DOMAIN,
        data={CONF_API_TOKEN: TOKEN},
        unique_id=_token_unique_id(TOKEN),
        version=2,
    ).add_to_hass(hass)
    result = await _start(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_API_TOKEN: TOKEN}
    )
    assert result["reason"] == "already_configured"
    assert aioclient_mock.call_count == 0


@pytest.mark.parametrize("flow", ["reauth", "reconfigure"])
async def test_replace_token(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_entry: MockConfigEntry,
    flow: str,
) -> None:
    """Reauth und Neu konfigurieren: neuer Token, neue unique_id, neu geladen."""
    mock_entry.add_to_hass(hass)
    mock_api(aioclient_mock)
    await hass.config_entries.async_setup(mock_entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)

    if flow == "reauth":
        result = await mock_entry.start_reauth_flow(hass)
        assert result["step_id"] == "reauth_confirm"
    else:
        result = await mock_entry.start_reconfigure_flow(hass)
        assert result["step_id"] == "reconfigure"

    # Fehler zuerst, dann Erfolg
    aioclient_mock.clear_requests()
    aioclient_mock.get(ACTIVE_URL, status=401, json={"message": "Unauthenticated."})
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_API_TOKEN: "7|wrong"}
    )
    assert result["errors"] == {CONF_API_TOKEN: "invalid_auth"}

    aioclient_mock.clear_requests()
    mock_api(aioclient_mock)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_API_TOKEN: "4|newtoken"}
    )
    await hass.async_block_till_done(wait_background_tasks=True)
    assert result["reason"] == f"{flow}_successful"
    assert mock_entry.data == {CONF_API_TOKEN: "4|newtoken"}
    assert mock_entry.unique_id == _token_unique_id("4|newtoken")
    assert mock_entry.state is ConfigEntryState.LOADED


INTERVALS = (
    "operations_interval",
    "export_interval",
    "units_interval",
    "user_interval",
)


async def test_options_with_absence(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_entry: MockConfigEntry,
) -> None:
    """Intervalle je API und Dauer ändern; Speichern lädt den Eintrag neu."""
    mock_entry.add_to_hass(hass)
    mock_api(aioclient_mock)
    await hass.config_entries.async_setup(mock_entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)

    result = await hass.config_entries.options.async_init(mock_entry.entry_id)
    assert set(result["data_schema"].schema) == {
        *INTERVALS,
        "absence_duration",
        "use_user_token",
        "user_token",
        "allow_create",
    }
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            "operations_interval": 60,
            "export_interval": 90,
            "units_interval": 120,
            "user_interval": 10,
            "absence_duration": 12,
        },
    )
    await hass.async_block_till_done(wait_background_tasks=True)
    assert mock_entry.options == {
        "operations_interval": 60,
        "export_interval": 90,
        "units_interval": 120,
        "user_interval": 10,
        "absence_duration": 12,
        "allow_create": False,
    }
    data = mock_entry.runtime_data
    assert data.operations.update_interval.total_seconds() == 60
    assert data.export_events.update_interval.total_seconds() == 90
    assert data.units.base_interval.total_seconds() == 120
    assert data.absence.update_interval.total_seconds() == 10


async def test_default_intervals_are_api_limits(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_entry: MockConfigEntry,
) -> None:
    """Ohne Optionen: Rate Limit plus Reserve."""
    mock_entry.add_to_hass(hass)
    mock_api(aioclient_mock)
    await hass.config_entries.async_setup(mock_entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    data = mock_entry.runtime_data
    assert data.operations.update_interval.total_seconds() == 6
    assert data.export_events.update_interval.total_seconds() == 6
    assert data.units.update_interval.total_seconds() == 62
    assert data.absence.update_interval.total_seconds() == 10


async def test_options_below_limit_are_raised(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_entry: MockConfigEntry,
) -> None:
    """Werte unter dem Limit (z. B. per Aktion gesetzt) werden angehoben."""
    mock_entry.add_to_hass(hass)
    mock_api(aioclient_mock)
    await hass.config_entries.async_setup(mock_entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    result = await hass.config_entries.options.async_init(mock_entry.entry_id)
    handler = hass.config_entries.options._progress[result["flow_id"]]
    result = await handler.async_step_init(
        {
            "operations_interval": 1,
            "export_interval": 1,
            "units_interval": 10,
            "user_interval": 0,
            "absence_duration": 24,
        }
    )
    assert result["data"]["operations_interval"] == 6
    assert result["data"]["export_interval"] == 6
    assert result["data"]["units_interval"] == 62
    assert result["data"]["user_interval"] == 2


async def test_stored_intervals_below_minimum_are_raised(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """Gespeicherte Werte aus 0.5.0 (5 s / 1 s) gelten mit dem neuen Minimum."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={CONF_API_TOKEN: TOKEN},
        options={"operations_interval": 5, "export_interval": 5, "user_interval": 1},
        unique_id="abc",
        version=2,
        minor_version=2,
    )
    entry.add_to_hass(hass)
    mock_api(aioclient_mock)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    data = entry.runtime_data
    assert data.operations.update_interval.total_seconds() == 6
    assert data.export_events.update_interval.total_seconds() == 6
    assert data.absence.update_interval.total_seconds() == 2


async def test_options_without_absence_permission(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_entry: MockConfigEntry,
) -> None:
    """Ohne absence:manage wird die Dauer nicht angeboten (und bleibt erhalten)."""
    mock_entry.add_to_hass(hass)
    mock_api(aioclient_mock, statuses={ABSENCE_URL: (403, FORBIDDEN)})
    await hass.config_entries.async_setup(mock_entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)

    result = await hass.config_entries.options.async_init(mock_entry.entry_id)
    assert set(result["data_schema"].schema) == {
        *INTERVALS,
        "use_user_token",
        "user_token",
        "allow_create",
    }
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            "operations_interval": 45,
            "export_interval": 45,
            "units_interval": 90,
            "user_interval": 45,
        },
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY


async def test_migration_from_two_tokens(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """Einträge aus 0.2/0.3 (zwei Tokens) werden auf einen Token umgestellt."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={CONF_API_TOKEN: TOKEN, "user_api_token": "2|olduser"},
        unique_id="old",
        version=1,
    )
    entry.add_to_hass(hass)
    mock_api(aioclient_mock)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)

    assert entry.version == 2
    assert entry.data == {CONF_API_TOKEN: TOKEN}
    assert entry.state is ConfigEntryState.LOADED
    # Abwesenheit läuft jetzt mit dem einen Token.
    headers = calls(aioclient_mock, ABSENCE_URL)[0][3]
    assert headers["Authorization"] == f"Bearer {TOKEN}"


async def test_migration_of_scan_interval(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """0.4.x: `scan_interval` wird zum Intervall der Operations API."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={CONF_API_TOKEN: TOKEN},
        options={"scan_interval": 30, "absence_duration": 8},
        unique_id="old",
        version=2,
        minor_version=1,
    )
    entry.add_to_hass(hass)
    mock_api(aioclient_mock)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)

    assert (entry.version, entry.minor_version) == (2, 2)
    assert entry.options == {"operations_interval": 30, "absence_duration": 8}
    assert entry.runtime_data.operations.update_interval.total_seconds() == 30


async def test_no_update_listener(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_entry: MockConfigEntry,
) -> None:
    """Seit HA 2026.12 verboten: Update-Listener + Reload-Methoden im Config Flow."""
    mock_entry.add_to_hass(hass)
    mock_api(aioclient_mock)
    await hass.config_entries.async_setup(mock_entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert mock_entry.update_listeners == []
