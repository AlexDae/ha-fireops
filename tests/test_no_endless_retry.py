"""Nachweis: Bei „Unauthenticated“ wird NICHT endlos weiter probiert.

1. Token schon beim Start ungültig -> nach der Ablehnung keine Anfragen mehr.
2. Token wird im Betrieb ungültig -> je Endpunkt höchstens eine Ablehnung
   (+ die einmalige Prüfung, wenn der Reauth-Dialog geöffnet wird), danach
   Stillstand, egal wie viel Zeit vergeht.
3. Fehlende optionale Permissions -> je Teil genau ein Versuch.
"""

from __future__ import annotations

from freezegun.api import FrozenDateTimeFactory
from homeassistant.config_entries import SOURCE_REAUTH, ConfigEntryState
from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from .conftest import (
    ABSENCE_URL,
    ACTIVE_URL,
    EXPORT_EVENTS_URL,
    EXPORT_UNITS_URL,
    FORBIDDEN,
    LAST_URL,
    UNAUTH,
    UNITS_URL,
    mock_api,
)
from .helpers import calls, setup_entry, tick

ALL_URLS = (
    ACTIVE_URL,
    LAST_URL,
    ABSENCE_URL,
    EXPORT_EVENTS_URL,
    EXPORT_UNITS_URL,
    UNITS_URL,
)
ONE_DAY_IN_10_MIN_STEPS = 144


def _reauth_flows(hass: HomeAssistant) -> list:
    return [
        f
        for f in hass.config_entries.flow.async_progress()
        if f["context"]["source"] == SOURCE_REAUTH
    ]


async def _run_for_a_day(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    for _ in range(ONE_DAY_IN_10_MIN_STEPS):
        await tick(hass, freezer, 600)


async def test_unauthenticated_at_startup(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    """401 beim Start: Eintrag wartet auf neuen Token, keine weiteren Anfragen."""
    mock_api(aioclient_mock, statuses={url: (401, UNAUTH) for url in ALL_URLS})
    await setup_entry(hass, mock_entry)

    assert mock_entry.state is ConfigEntryState.SETUP_ERROR
    assert len(_reauth_flows(hass)) == 1
    after_setup = aioclient_mock.call_count
    await _run_for_a_day(hass, freezer)
    assert aioclient_mock.call_count == after_setup


async def test_unauthenticated_during_operation(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    """Token wird im Betrieb ungültig: danach keine automatischen Anfragen mehr."""
    mock_api(aioclient_mock)
    await setup_entry(hass, mock_entry)
    assert mock_entry.state is ConfigEntryState.LOADED

    aioclient_mock.clear_requests()
    mock_api(aioclient_mock, statuses={url: (401, UNAUTH) for url in ALL_URLS})
    await _run_for_a_day(hass, freezer)

    # Je Endpunkt höchstens: eine Ablehnung im Betrieb + eine Prüfung im
    # Reauth-Dialog – nicht 144-mal.
    for url in (ACTIVE_URL, ABSENCE_URL, EXPORT_EVENTS_URL, EXPORT_UNITS_URL):
        assert len(calls(aioclient_mock, url)) <= 2, url
    assert calls(aioclient_mock, UNITS_URL) == []
    assert len(_reauth_flows(hass)) == 1
    assert hass.states.get("binary_sensor.aktueller_einsatz").state == STATE_UNAVAILABLE
    data = mock_entry.runtime_data
    for coordinator in (data.operations, data.export_events, data.units, data.absence):
        assert coordinator.update_interval is None


async def test_missing_optional_permissions_tried_once(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    """Nur operation:read: jeder optionale Teil genau einmal versucht, dann Ruhe."""
    mock_api(
        aioclient_mock,
        statuses={
            url: (403, FORBIDDEN)
            for url in (ABSENCE_URL, EXPORT_EVENTS_URL, EXPORT_UNITS_URL, UNITS_URL)
        },
    )
    await setup_entry(hass, mock_entry)
    assert mock_entry.state is ConfigEntryState.LOADED
    for _ in range(20):
        await tick(hass, freezer, 600)

    for url in (ABSENCE_URL, EXPORT_EVENTS_URL, EXPORT_UNITS_URL, UNITS_URL):
        assert len(calls(aioclient_mock, url)) == 1, url
    assert len(calls(aioclient_mock, ACTIVE_URL)) > 20  # Einsätze laufen weiter
    assert _reauth_flows(hass) == []
