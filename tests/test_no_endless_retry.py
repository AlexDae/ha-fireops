"""Nachweis: Bei „Unauthenticated“ wird NICHT endlos weiter probiert.

Szenarien:
1. Token schon beim Start ungültig -> genau eine Anfrage, keine weiteren.
2. Token wird im Betrieb ungültig -> genau eine abgelehnte Anfrage, danach
   Stillstand, egal wie viel Zeit vergeht.
3. Nur der User-API-Token wird ungültig -> nur die Abwesenheit stoppt,
   Einsätze laufen weiter.
In allen Fällen wird genau ein Reauth-Dialog angeboten.
"""

from __future__ import annotations

from freezegun.api import FrozenDateTimeFactory
from homeassistant.config_entries import SOURCE_REAUTH, ConfigEntryState
from homeassistant.const import STATE_OFF, STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from .conftest import ABSENCE_URL, ACTIVE_URL, NO_ABSENCE, UNITS_URL
from .helpers import setup_entry, tick

UNAUTH = {"message": "Unauthenticated."}
ONE_DAY = 24 * 60 * 60


def _count(aioclient_mock: AiohttpClientMocker, url: str) -> int:
    return sum(1 for call in aioclient_mock.mock_calls if str(call[1]) == url)


def _reauth_flows(hass: HomeAssistant) -> list:
    return [
        f
        for f in hass.config_entries.flow.async_progress()
        if f["context"]["source"] == SOURCE_REAUTH
    ]


async def _run_for_a_day(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    """Einen Tag in 10-Minuten-Schritten simulieren (144 fällige Abfragen je Coordinator)."""
    for _ in range(ONE_DAY // 600):
        await tick(hass, freezer, 600)


async def test_unauthenticated_at_startup(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_entry_user: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    """401 beim Start: eine Anfrage, Eintrag wartet auf neuen Token."""
    aioclient_mock.get(ACTIVE_URL, status=401, json=UNAUTH)
    aioclient_mock.get(UNITS_URL, status=401, json=UNAUTH)
    aioclient_mock.get(ABSENCE_URL, status=401, json=UNAUTH)
    await setup_entry(hass, mock_entry_user)

    assert mock_entry_user.state is ConfigEntryState.SETUP_ERROR
    assert len(_reauth_flows(hass)) == 1
    # Der Reauth-Dialog prüft beim Öffnen jeden Token genau einmal.
    calls_after_setup = aioclient_mock.call_count

    await _run_for_a_day(hass, freezer)
    assert aioclient_mock.call_count == calls_after_setup
    assert _count(aioclient_mock, ACTIVE_URL) <= 2


async def test_unauthenticated_during_operation(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_entry_user: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    """Token wird im Betrieb ungültig: danach keine automatischen Anfragen mehr."""
    aioclient_mock.get(ACTIVE_URL, json=[])
    aioclient_mock.get(UNITS_URL, json=[])
    aioclient_mock.get(ABSENCE_URL, json=NO_ABSENCE)
    await setup_entry(hass, mock_entry_user)
    assert mock_entry_user.state is ConfigEntryState.LOADED

    aioclient_mock.clear_requests()
    aioclient_mock.get(ACTIVE_URL, status=401, json=UNAUTH)
    aioclient_mock.get(UNITS_URL, status=401, json=UNAUTH)
    aioclient_mock.get(ABSENCE_URL, status=401, json=UNAUTH)

    await _run_for_a_day(hass, freezer)

    # Jeder Endpunkt höchstens einmal abgelehnt + einmal durch den
    # Reauth-Dialog geprüft – nicht 144-mal.
    assert _count(aioclient_mock, ACTIVE_URL) <= 2
    assert _count(aioclient_mock, UNITS_URL) == 1
    assert _count(aioclient_mock, ABSENCE_URL) <= 2
    assert len(_reauth_flows(hass)) == 1
    assert hass.states.get("binary_sensor.aktiver_einsatz").state == STATE_UNAVAILABLE

    for coordinator in (
        mock_entry_user.runtime_data.operations,
        mock_entry_user.runtime_data.units,
        mock_entry_user.runtime_data.absence,
    ):
        assert coordinator.update_interval is None


async def test_only_user_token_rejected(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_entry_user: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    """User-Token ungültig: Abwesenheit stoppt, Einsätze laufen weiter."""
    aioclient_mock.get(ACTIVE_URL, json=[])
    aioclient_mock.get(UNITS_URL, json=[])
    aioclient_mock.get(ABSENCE_URL, status=401, json=UNAUTH)
    await setup_entry(hass, mock_entry_user)

    assert mock_entry_user.state is ConfigEntryState.LOADED
    absence_calls = _count(aioclient_mock, ABSENCE_URL)
    active_calls = _count(aioclient_mock, ACTIVE_URL)

    for _ in range(10):
        await tick(hass, freezer, 600)

    assert _count(aioclient_mock, ABSENCE_URL) == absence_calls
    assert _count(aioclient_mock, ACTIVE_URL) > active_calls
    assert hass.states.get("binary_sensor.aktiver_einsatz").state == STATE_OFF
    assert hass.states.get("binary_sensor.abwesenheit").state == STATE_UNAVAILABLE
    assert len(_reauth_flows(hass)) == 1
