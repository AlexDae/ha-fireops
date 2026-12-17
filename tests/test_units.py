"""Fahrzeug-Geräte aus der Units API."""

from __future__ import annotations

from freezegun.api import FrozenDateTimeFactory
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import STATE_OFF, STATE_ON, STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.fireops.const import DOMAIN

from .conftest import ACTIVE_URL, UNITS_URL, florian_station, unit
from .helpers import setup_entry, tick


def _units_calls(aioclient_mock: AiohttpClientMocker) -> int:
    return sum(1 for call in aioclient_mock.mock_calls if str(call[1]) == UNITS_URL)


async def test_units_become_devices(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_entry: MockConfigEntry,
) -> None:
    """Jede Einheit ist ein eigenes Gerät mit Status, Zeit und Position."""
    aioclient_mock.get(ACTIVE_URL, json=[])
    aioclient_mock.get(
        UNITS_URL, json=[unit(), florian_station(status_florianstation="1")]
    )
    await setup_entry(hass, mock_entry)

    registry = dr.async_get(hass)
    tank = registry.async_get_device(
        identifiers={(DOMAIN, f"{mock_entry.entry_id}_unit_4230401")}
    )
    assert tank.name == "TANK"
    assert tank.model == "TLF-2"

    status = hass.states.get("sensor.tank_status")
    assert status.state == "FW"
    assert status.attributes["status_text"] == "Frei Wache"
    assert (
        hass.states.get("sensor.tank_letzte_statusanderung").state
        == "2024-06-15T10:30:00+00:00"
    )
    tracker = hass.states.get("device_tracker.tank_position")
    assert tracker.attributes["latitude"] == 48.21516

    # Nur die Florianstation hat den Binärsensor „besetzt“.
    assert (
        hass.states.get(
            "binary_sensor.florian_baumgartenberg_florianstation_besetzt"
        ).state
        == STATE_ON
    )
    assert hass.states.get("binary_sensor.tank_florianstation_besetzt") is None


async def test_units_update_and_new_unit(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    """Statuswechsel kommt an, neue Einheiten werden ergänzt, fehlende unavailable."""
    aioclient_mock.get(ACTIVE_URL, json=[])
    aioclient_mock.get(UNITS_URL, json=[unit()])
    await setup_entry(hass, mock_entry)

    aioclient_mock.clear_requests()
    aioclient_mock.get(ACTIVE_URL, json=[])
    aioclient_mock.get(
        UNITS_URL,
        json=[
            florian_station(),
            unit(unid="4230402", callname="KDOF", unityp="KDOF", unit_status="AU"),
        ],
    )
    await tick(hass, freezer, 66)

    assert hass.states.get("sensor.kdof_status").state == "AU"
    assert (
        hass.states.get("sensor.kdof_status").attributes["status_text"] == "Ausgerückt"
    )
    assert (
        hass.states.get(
            "binary_sensor.florian_baumgartenberg_florianstation_besetzt"
        ).state
        == STATE_OFF
    )
    assert hass.states.get("sensor.tank_status").state == STATE_UNAVAILABLE


async def test_unknown_status_code(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_entry: MockConfigEntry,
) -> None:
    """Unbekannter Code wird unverändert angezeigt."""
    aioclient_mock.get(ACTIVE_URL, json=[])
    aioclient_mock.get(UNITS_URL, json=[unit(unit_status="ZZ")])
    await setup_entry(hass, mock_entry)
    state = hass.states.get("sensor.tank_status")
    assert state.state == "ZZ"
    assert state.attributes["status_text"] == "ZZ"


async def test_missing_unit_permission_stops_polling(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    """Fehlt unit:read: Einsätze laufen, Fahrzeuge werden nie wieder abgefragt."""
    aioclient_mock.get(ACTIVE_URL, json=[])
    aioclient_mock.get(
        UNITS_URL, status=403, json={"message": "This action is unauthorized."}
    )
    await setup_entry(hass, mock_entry)

    assert mock_entry.state is ConfigEntryState.LOADED
    assert hass.config_entries.flow.async_progress() == []  # kein Reauth
    assert _units_calls(aioclient_mock) == 1
    for _ in range(5):
        await tick(hass, freezer, 66)
    assert _units_calls(aioclient_mock) == 1


async def test_units_rate_limit_does_not_block_setup(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    """429 bei Fahrzeugen (z. B. kurz nach Neustart) blockiert nichts."""
    aioclient_mock.get(ACTIVE_URL, json=[])
    aioclient_mock.get(
        UNITS_URL,
        status=429,
        json={"message": "Too Many Attempts."},
        headers={"Retry-After": "50"},
    )
    await setup_entry(hass, mock_entry)
    assert mock_entry.state is ConfigEntryState.LOADED
    assert hass.states.get("sensor.tank_status") is None

    aioclient_mock.clear_requests()
    aioclient_mock.get(ACTIVE_URL, json=[])
    aioclient_mock.get(UNITS_URL, json=[unit()])
    await tick(hass, freezer, 66)
    assert hass.states.get("sensor.tank_status").state == "FW"
