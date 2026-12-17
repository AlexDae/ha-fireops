"""Tests für Setup, Entitäten und Fehlerbehandlung im laufenden Betrieb."""

from __future__ import annotations

from datetime import timedelta

from freezegun.api import FrozenDateTimeFactory
from homeassistant.config_entries import SOURCE_REAUTH, ConfigEntryState
from homeassistant.const import STATE_OFF, STATE_ON, STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from .conftest import ACTIVE_URL, operation

BINARY = "binary_sensor.fireops_einsatz_aktiv"
CURRENT = "sensor.fireops_aktueller_einsatz"
COUNT = "sensor.fireops_aktive_einsatze"


async def _setup(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    hass.config.language = "de"
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


async def test_no_operation(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_entry: MockConfigEntry,
) -> None:
    """Leere Liste -> aus, „Kein Einsatz“, 0."""
    aioclient_mock.get(ACTIVE_URL, json=[])
    await _setup(hass, mock_entry)

    assert mock_entry.state is ConfigEntryState.LOADED
    assert hass.states.get(BINARY).state == STATE_OFF
    assert hass.states.get(CURRENT).state == "Kein Einsatz"
    assert hass.states.get(COUNT).state == "0"


async def test_active_operation(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_entry: MockConfigEntry,
) -> None:
    """Ein Einsatz -> an, Einsatzart als Zustand, Details als Attribute."""
    aioclient_mock.get(ACTIVE_URL, json=[operation()])
    await _setup(hass, mock_entry)

    assert hass.states.get(BINARY).state == STATE_ON
    state = hass.states.get(CURRENT)
    assert state.state == "Brandmeldealarm"
    assert state.attributes["num_1"] == "M99260527143421"
    assert state.attributes["location"] == "Musterstraße 3"
    assert state.attributes["alarm_lev"] == 1
    # Anruferdaten werden nie als Attribut gespeichert.
    assert not any(
        key.startswith(("caller", "alternative_caller")) for key in state.attributes
    )
    assert hass.states.get(COUNT).state == "1"


async def test_newest_operation_is_current(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_entry: MockConfigEntry,
) -> None:
    """Bei mehreren Einsätzen gilt der zuletzt alarmierte als aktuell."""
    older = operation(id=1, num_1="OLD", firstdispatch_time="2024-06-15T10:00:00+02:00")
    newer = operation(
        id=2,
        num_1="NEW",
        sub_eng="Übungsalarm Brandeinsatz",
        firstdispatch_time="2024-06-15T11:00:00+02:00",
    )
    aioclient_mock.get(ACTIVE_URL, json=[newer, older])
    await _setup(hass, mock_entry)

    state = hass.states.get(CURRENT)
    assert state.state == "Übungsalarm Brandeinsatz"
    assert state.attributes["num_1"] == "NEW"
    assert hass.states.get(COUNT).state == "2"
    assert hass.states.get(COUNT).attributes["operation_numbers"] == ["NEW", "OLD"]


async def test_title_fallback(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_entry: MockConfigEntry,
) -> None:
    """Fehlen Klartexte, wird auf Alarmtext bzw. Code zurückgegriffen."""
    aioclient_mock.get(
        ACTIVE_URL,
        json=[operation(sub_eng=None, typ_eng="", event_alarmtext=None)],
    )
    await _setup(hass, mock_entry)
    assert hass.states.get(CURRENT).state == "B0-BMA"


async def test_setup_retry_on_connection_error(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_entry: MockConfigEntry,
) -> None:
    """Serverfehler beim Start -> HA versucht die Einrichtung später erneut."""
    aioclient_mock.get(ACTIVE_URL, status=500, json={"success": False, "message": "x"})
    await _setup(hass, mock_entry)
    assert mock_entry.state is ConfigEntryState.SETUP_RETRY


async def test_auth_error_starts_reauth(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_entry: MockConfigEntry,
) -> None:
    """HTTP 401 beim Start -> Eintrag fordert erneute Anmeldung an."""
    aioclient_mock.get(ACTIVE_URL, status=401, json={"message": "Unauthenticated."})
    await _setup(hass, mock_entry)

    assert mock_entry.state is ConfigEntryState.SETUP_ERROR
    flows = hass.config_entries.flow.async_progress()
    assert len(flows) == 1
    assert flows[0]["context"]["source"] == SOURCE_REAUTH


async def test_update_and_temporary_failure(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    """Einsatz kommt hinzu, danach Rate Limit -> nicht verfügbar, dann wieder ok."""
    aioclient_mock.get(ACTIVE_URL, json=[])
    await _setup(hass, mock_entry)
    assert hass.states.get(BINARY).state == STATE_OFF

    async def tick() -> None:
        freezer.tick(timedelta(seconds=31))
        async_fire_time_changed(hass)
        await hass.async_block_till_done()

    aioclient_mock.clear_requests()
    aioclient_mock.get(ACTIVE_URL, json=[operation()])
    await tick()
    assert hass.states.get(BINARY).state == STATE_ON

    aioclient_mock.clear_requests()
    aioclient_mock.get(
        ACTIVE_URL,
        status=429,
        json={"message": "Too many requests."},
        headers={"Retry-After": "60"},
    )
    await tick()
    assert hass.states.get(BINARY).state == STATE_UNAVAILABLE
    # Retry-After (60 s) > Maximum (10 s): kein sofortiger zweiter Versuch.
    assert aioclient_mock.call_count == 1

    aioclient_mock.clear_requests()
    aioclient_mock.get(ACTIVE_URL, json=[])
    await tick()
    assert hass.states.get(BINARY).state == STATE_OFF


async def test_unload(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_entry: MockConfigEntry,
) -> None:
    """Eintrag lässt sich sauber entladen."""
    aioclient_mock.get(ACTIVE_URL, json=[])
    await _setup(hass, mock_entry)
    assert await hass.config_entries.async_unload(mock_entry.entry_id)
    assert mock_entry.state is ConfigEntryState.NOT_LOADED
