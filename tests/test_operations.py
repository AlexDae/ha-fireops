"""Gerät „Aktiver Einsatz“: Plätze, Anzahl, Fehlerfälle."""

from __future__ import annotations

from freezegun.api import FrozenDateTimeFactory
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import STATE_OFF, STATE_ON, STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.fireops.const import DOMAIN

from .conftest import ACTIVE_URL, UNITS_URL, operation
from .helpers import setup_entry, tick

ACTIVE = "binary_sensor.aktiver_einsatz"
COUNT = "sensor.aktiver_einsatz_anzahl"
OP1 = "sensor.aktiver_einsatz_einsatz_1"
OP2 = "sensor.aktiver_einsatz_einsatz_2"


def _mock(aioclient_mock: AiohttpClientMocker, operations: list) -> None:
    aioclient_mock.get(ACTIVE_URL, json=operations)
    aioclient_mock.get(UNITS_URL, json=[])


async def test_no_operation(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_entry: MockConfigEntry,
) -> None:
    """Kein Einsatz: aus, Anzahl 0, beide Plätze „Kein Einsatz“."""
    _mock(aioclient_mock, [])
    await setup_entry(hass, mock_entry)

    assert hass.states.get(ACTIVE).state == STATE_OFF
    assert hass.states.get(COUNT).state == "0"
    assert hass.states.get(OP1).state == "Kein Einsatz"
    assert hass.states.get(OP2).state == "Kein Einsatz"
    assert hass.states.get(f"{OP1}_ort").state == STATE_UNKNOWN


async def test_device_name_and_legacy_device_removed(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_entry: MockConfigEntry,
) -> None:
    """Gerät heißt „Aktiver Einsatz“; das alte Gerät „FireOPS“ wird entfernt."""
    registry = dr.async_get(hass)
    mock_entry.add_to_hass(hass)
    registry.async_get_or_create(
        config_entry_id=mock_entry.entry_id,
        identifiers={(DOMAIN, mock_entry.entry_id)},
        name="FireOPS",
    )
    _mock(aioclient_mock, [])
    await setup_entry(hass, mock_entry)

    assert (
        registry.async_get_device(identifiers={(DOMAIN, mock_entry.entry_id)}) is None
    )
    device = registry.async_get_device(
        identifiers={(DOMAIN, f"{mock_entry.entry_id}_operations")}
    )
    assert device.name == "Aktiver Einsatz"


async def test_one_operation(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_entry: MockConfigEntry,
) -> None:
    """Ein Einsatz belegt Platz 1, Platz 2 bleibt leer."""
    _mock(aioclient_mock, [operation()])
    await setup_entry(hass, mock_entry)

    assert hass.states.get(ACTIVE).state == STATE_ON
    state = hass.states.get(OP1)
    assert state.state == "Brandmeldealarm"
    assert state.attributes["num_1"] == "M99260527143421"
    assert not any(
        k.startswith(("caller", "alternative_caller")) for k in state.attributes
    )
    assert hass.states.get(f"{OP1}_ort").state == "Musterstraße 3, Baumgartenberg"
    assert hass.states.get(f"{OP1}_alarmstufe").state == "1"
    assert hass.states.get(f"{OP1}_alarmierung").state == "2024-06-15T10:30:15+00:00"
    assert hass.states.get(OP2).state == "Kein Einsatz"


async def test_two_and_three_operations(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_entry: MockConfigEntry,
) -> None:
    """Neuester Einsatz auf Platz 1, zweitneuester auf Platz 2, alle im Attribut."""
    ops = [
        operation(
            id=1,
            num_1="A",
            sub_eng="Erster",
            firstdispatch_time="2024-06-15T10:00:00+02:00",
        ),
        operation(
            id=3,
            num_1="C",
            sub_eng="Dritter",
            firstdispatch_time="2024-06-15T12:00:00+02:00",
        ),
        operation(
            id=2,
            num_1="B",
            sub_eng="Zweiter",
            alarm_lev=2,
            location=None,
            firstdispatch_time="2024-06-15T11:00:00+02:00",
        ),
    ]
    _mock(aioclient_mock, ops)
    await setup_entry(hass, mock_entry)

    assert hass.states.get(OP1).state == "Dritter"
    assert hass.states.get(OP2).state == "Zweiter"
    assert hass.states.get(f"{OP2}_alarmstufe").state == "2"
    # Ohne Adresse (z. B. fehlende Berechtigung) bleibt die Gemeinde.
    assert hass.states.get(f"{OP2}_ort").state == "Baumgartenberg"
    count = hass.states.get(COUNT)
    assert count.state == "3"
    assert [op["num_1"] for op in count.attributes["operations"]] == ["C", "B", "A"]


async def test_title_fallback(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_entry: MockConfigEntry,
) -> None:
    """Fehlen Klartexte, wird auf den Code zurückgegriffen."""
    _mock(aioclient_mock, [operation(sub_eng=None, typ_eng="", event_alarmtext=None)])
    await setup_entry(hass, mock_entry)
    assert hass.states.get(OP1).state == "B0-BMA"


async def test_setup_retry_on_server_error(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_entry: MockConfigEntry,
) -> None:
    """Serverfehler beim Start -> HA versucht die Einrichtung später erneut."""
    aioclient_mock.get(ACTIVE_URL, status=500, json={"success": False, "message": "x"})
    await setup_entry(hass, mock_entry)
    assert mock_entry.state is ConfigEntryState.SETUP_RETRY


async def test_rate_limit_uses_retry_after(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    """Langes Retry-After: kein Sofort-Retry, nächster Versuch erst danach."""
    _mock(aioclient_mock, [operation()])
    await setup_entry(hass, mock_entry)
    assert hass.states.get(ACTIVE).state == STATE_ON

    aioclient_mock.clear_requests()
    aioclient_mock.get(
        ACTIVE_URL,
        status=429,
        json={"message": "Too many requests."},
        headers={"Retry-After": "120"},
    )
    aioclient_mock.get(UNITS_URL, json=[])
    await tick(hass, freezer, 31)
    assert hass.states.get(ACTIVE).state == STATE_UNAVAILABLE

    def active_calls() -> int:
        return sum(1 for c in aioclient_mock.mock_calls if str(c[1]) == ACTIVE_URL)

    assert active_calls() == 1

    # Normales Intervall (30 s) vergeht – wegen Retry-After noch keine Anfrage.
    await tick(hass, freezer, 31)
    assert active_calls() == 1

    # Retry-After (120 s ab der Ablehnung) ist abgelaufen -> wieder Daten.
    aioclient_mock.clear_requests()
    _mock(aioclient_mock, [])
    await tick(hass, freezer, 95)
    assert hass.states.get(ACTIVE).state == STATE_OFF


async def test_unload(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_entry: MockConfigEntry,
) -> None:
    """Eintrag lässt sich sauber entladen."""
    _mock(aioclient_mock, [])
    await setup_entry(hass, mock_entry)
    assert await hass.config_entries.async_unload(mock_entry.entry_id)
    assert mock_entry.state is ConfigEntryState.NOT_LOADED
