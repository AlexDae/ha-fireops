"""Fahrzeug-Geräte: ÖÖLFV bevorzugt, Operations API als Ersatz."""

from __future__ import annotations

from datetime import timedelta

from freezegun.api import FrozenDateTimeFactory
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import STATE_ON, STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import HomeAssistant
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.fireops.const import DOMAIN

from .conftest import (
    EXPORT_EVENTS_URL,
    EXPORT_UNITS_URL,
    FORBIDDEN,
    UNITS_URL,
    export_event,
    export_unit,
    florian_station,
    mock_api,
    operation,
)
from .helpers import calls, device_by_identifier, setup_entry, tick


def issues(hass: HomeAssistant) -> set[str]:
    return {i for (d, i) in hass.data["issue_registry"].issues if d == DOMAIN}


async def test_units_from_export(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_entry: MockConfigEntry,
) -> None:
    """ÖÖLFV liefert Fahrzeuge mit Position; Operations-Units nur zur Prüfung."""
    mock_api(
        aioclient_mock,
        export_units=[export_unit(), florian_station(status_florianstation="1")],
    )
    await setup_entry(hass, mock_entry)

    device = device_by_identifier(
        hass, mock_entry, (DOMAIN, f"{mock_entry.entry_id}_unit_4230401")
    )
    assert device.name == "TANK"
    assert device.model == "TLF-2"
    assert hass.states.get("sensor.tank_status").state == "FW"
    assert hass.states.get("sensor.tank_status_klartext").state == "Frei Wache"
    tracker = hass.states.get("device_tracker.tank_position")
    assert tracker.attributes["latitude"] == 48.2201
    assert (
        hass.states.get(
            "binary_sensor.florian_baumgartenberg_florianstation_besetzt"
        ).state
        == STATE_ON
    )
    # /operations/units nur einmal zur Prüfung von unit:read (Diagnose).
    assert len(calls(aioclient_mock, UNITS_URL)) == 1


async def test_unit_times_from_running_operation(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_entry: MockConfigEntry,
) -> None:
    """Alarmiert/Ausgerückt/Am Einsatzort kommen aus dem laufenden ÖÖLFV-Einsatz."""
    mock_api(
        aioclient_mock,
        active=[operation()],
        export_events=[export_event()],
        export_units=[export_unit(unit_status="AE", num_1="M99260527143421")],
    )
    await setup_entry(hass, mock_entry)
    assert hass.states.get("sensor.tank_status_klartext").state == "Am Einsatzort"
    assert hass.states.get("sensor.tank_aktueller_einsatz").state == "M99260527143421"
    assert (
        hass.states.get("sensor.tank_alarmiert_um").state == "2024-06-15T10:30:25+00:00"
    )
    assert (
        hass.states.get("sensor.tank_ausgeruckt_um").state
        == "2024-06-15T10:35:00+00:00"
    )
    assert (
        hass.states.get("sensor.tank_am_einsatzort_um").state
        == "2024-06-15T10:42:00+00:00"
    )


async def test_unit_times_unknown_without_operation(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_entry: MockConfigEntry,
) -> None:
    """Kein laufender Einsatz: Zeiten unbekannt."""
    mock_api(aioclient_mock, export_units=[export_unit()])
    await setup_entry(hass, mock_entry)
    assert hass.states.get("sensor.tank_alarmiert_um").state == STATE_UNKNOWN


async def test_fallback_to_operations_units(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    """Ohne event:export: Fahrzeuge aus der Operations API, Zeiten nicht verfügbar."""
    mock_api(
        aioclient_mock,
        units=[export_unit(lastStatusTimestamp="2024-06-15T12:20:00+02:00")],
        statuses={
            EXPORT_UNITS_URL: (403, FORBIDDEN),
            EXPORT_EVENTS_URL: (403, FORBIDDEN),
        },
    )
    await setup_entry(hass, mock_entry)

    assert hass.states.get("sensor.tank_status").state == "FW"
    assert hass.states.get("sensor.tank_alarmiert_um").state == STATE_UNAVAILABLE
    assert f"{mock_entry.entry_id}_missing_event_export" in issues(hass)
    # Danach nur noch die Operations API, ÖÖLFV nie wieder
    export_before = len(calls(aioclient_mock, EXPORT_UNITS_URL))
    await tick(hass, freezer, 66)
    await tick(hass, freezer, 66)
    assert len(calls(aioclient_mock, EXPORT_UNITS_URL)) == export_before
    assert len(calls(aioclient_mock, UNITS_URL)) == 3


async def test_no_vehicle_permission_at_all(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    """Weder event:export noch unit:read: Hinweis, keine Fahrzeuge, kein Polling."""
    mock_api(
        aioclient_mock,
        statuses={
            EXPORT_UNITS_URL: (403, FORBIDDEN),
            EXPORT_EVENTS_URL: (403, FORBIDDEN),
            UNITS_URL: (403, FORBIDDEN),
        },
    )
    await setup_entry(hass, mock_entry)
    assert mock_entry.state is ConfigEntryState.LOADED
    assert f"{mock_entry.entry_id}_missing_unit_read" in issues(hass)
    assert hass.config_entries.flow.async_progress() == []  # kein Reauth

    before = aioclient_mock.call_count
    for _ in range(5):
        await tick(hass, freezer, 66)
    vehicle_calls = len(calls(aioclient_mock, UNITS_URL)) + len(
        calls(aioclient_mock, EXPORT_UNITS_URL)
    )
    assert vehicle_calls == 2
    assert aioclient_mock.call_count > before  # Einsätze laufen weiter


async def test_new_and_vanished_units(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    """Neue Fahrzeuge erscheinen, verschwundene werden „nicht verfügbar“ und löschbar."""
    mock_api(aioclient_mock, export_units=[export_unit()])
    await setup_entry(hass, mock_entry)

    aioclient_mock.clear_requests()
    mock_api(
        aioclient_mock,
        export_units=[export_unit(unid="4230402", callname="KDOF", unit_status="AU")],
    )
    await tick(hass, freezer, 66)
    assert hass.states.get("sensor.kdof_status_klartext").state == "Ausgerückt"
    assert hass.states.get("sensor.tank_status").state == STATE_UNAVAILABLE

    # Verschwundenes Fahrzeug darf gelöscht werden, vorhandenes nicht.
    assert await async_setup_component(hass, "config", {})
    eid = mock_entry.entry_id
    from custom_components.fireops import async_remove_config_entry_device

    tank = device_by_identifier(hass, mock_entry, (DOMAIN, f"{eid}_unit_4230401"))
    kdof = device_by_identifier(hass, mock_entry, (DOMAIN, f"{eid}_unit_4230402"))
    current = device_by_identifier(hass, mock_entry, (DOMAIN, f"{eid}_current"))
    assert await async_remove_config_entry_device(hass, mock_entry, tank) is True
    assert await async_remove_config_entry_device(hass, mock_entry, kdof) is False
    assert await async_remove_config_entry_device(hass, mock_entry, current) is False


async def test_reload_does_not_hit_vehicle_rate_limit(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    """Neuladen innerhalb einer Minute (z. B. Entität eingeschaltet): keine
    neue Fahrzeug-Anfrage, die letzten Daten bleiben sichtbar; danach
    normales Intervall."""
    mock_api(aioclient_mock, export_units=[export_unit()])
    await setup_entry(hass, mock_entry)
    assert len(calls(aioclient_mock, EXPORT_UNITS_URL)) == 1

    await tick(hass, freezer, 20)
    assert await hass.config_entries.async_reload(mock_entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert len(calls(aioclient_mock, EXPORT_UNITS_URL)) == 1
    assert hass.states.get("sensor.tank_status").state == "FW"

    await tick(hass, freezer, 66)
    assert len(calls(aioclient_mock, EXPORT_UNITS_URL)) == 2


async def test_reload_after_a_minute_queries_immediately(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_entry: MockConfigEntry,
) -> None:
    """Liegt die letzte Anfrage über eine Minute zurück, wird sofort gefragt."""
    mock_api(aioclient_mock, export_units=[export_unit()])
    await setup_entry(hass, mock_entry)
    assert len(calls(aioclient_mock, EXPORT_UNITS_URL)) == 1

    tracker = mock_entry.runtime_data.tracker
    tracker.last_request["/ooelfv/export/units"] -= timedelta(seconds=70)
    assert await hass.config_entries.async_reload(mock_entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert len(calls(aioclient_mock, EXPORT_UNITS_URL)) == 2
