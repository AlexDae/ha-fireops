"""Gerät „FireOPS“, Mindestabstände, Statistik und Diagnose."""

from __future__ import annotations

from freezegun.api import FrozenDateTimeFactory
from homeassistant.const import STATE_OFF, STATE_ON, STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.components.diagnostics import (
    get_diagnostics_for_config_entry,
)
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker
from pytest_homeassistant_custom_component.typing import ClientSessionGenerator

from custom_components.fireops.const import DOMAIN

from .conftest import (
    ABSENCE_URL,
    ACTIVE_URL,
    EXPORT_EVENTS_URL,
    EXPORT_UNITS_URL,
    FORBIDDEN,
    TOKEN,
    UNITS_URL,
    export_unit,
    mock_api,
    operation,
)
from .helpers import calls, device_by_identifier, setup_entry, tick

TOO_MANY = (429, {"message": "Too Many Attempts."})


def state(hass: HomeAssistant, entity_id: str) -> str:
    return hass.states.get(entity_id).state


async def test_service_device_and_data_ages(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    """Gerät „FireOPS“ mit Datenständen; alles Kategorie „Diagnose“."""
    freezer.move_to("2026-12-18 08:00:00+00:00")
    mock_api(aioclient_mock, export_units=[export_unit()])
    await setup_entry(hass, mock_entry)

    device = device_by_identifier(
        hass, mock_entry, (DOMAIN, f"{mock_entry.entry_id}_service")
    )
    assert device.name == "FireOPS"
    for key in ("einsatze", "oolfv_einsatze", "fahrzeuge", "abwesenheit"):
        assert (
            state(hass, f"sensor.fireops_datenstand_{key}")
            == "2026-12-18T08:00:00+00:00"
        )

    registry = er.async_get(hass)
    for entry in er.async_entries_for_device(registry, device.id):
        assert entry.entity_category == "diagnostic", entry.entity_id

    await tick(hass, freezer, 6)
    assert state(hass, "sensor.fireops_datenstand_einsatze") == (
        "2026-12-18T08:00:06+00:00"
    )
    # Fahrzeuge erst nach einer Minute wieder.
    assert state(hass, "sensor.fireops_datenstand_fahrzeuge") == (
        "2026-12-18T08:00:00+00:00"
    )


async def test_api_status_and_counters(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_entry: MockConfigEntry,
) -> None:
    """Status, Fehler und Berechtigungen je API."""
    mock_api(
        aioclient_mock,
        statuses={
            EXPORT_EVENTS_URL: (403, FORBIDDEN),
            EXPORT_UNITS_URL: (403, FORBIDDEN),
            ABSENCE_URL: (403, FORBIDDEN),
        },
    )
    await setup_entry(hass, mock_entry)

    assert state(hass, "sensor.fireops_operations_api_status") == "ok"
    assert state(hass, "sensor.fireops_operations_api_fehler") == "0"
    assert state(hass, "sensor.fireops_oolfv_api_status") == "no_permission"
    assert state(hass, "sensor.fireops_oolfv_api_fehler") == "1"
    # Fahrzeuge: OÖLFV verboten -> Operations API liefert sie.
    assert state(hass, "sensor.fireops_fahrzeuge_status") == "ok"
    assert state(hass, "sensor.fireops_fahrzeuge_fehler") == "1"
    assert state(hass, "sensor.fireops_oolfv_api_letzter_fehler") == (
        "This action is unauthorized."
    )
    assert state(hass, "sensor.fireops_user_api_status") == "no_permission"
    # Ohne absence:manage gibt es keinen Datenstand der Abwesenheit.
    assert hass.states.get("sensor.fireops_datenstand_abwesenheit") is None
    assert state(hass, "sensor.fireops_datenstand_oolfv_einsatze") == STATE_UNAVAILABLE

    assert state(hass, "binary_sensor.fireops_berechtigung_operation_read") == STATE_ON
    assert state(hass, "binary_sensor.fireops_berechtigung_event_export") == STATE_OFF
    assert state(hass, "binary_sensor.fireops_berechtigung_unit_read") == STATE_ON
    assert state(hass, "binary_sensor.fireops_berechtigung_absence_manage") == (
        STATE_OFF
    )


async def test_unit_read_checked_once_with_export(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    """Fahrzeuge aus der OÖLFV: unit:read wird genau einmal nebenbei geprüft."""
    mock_api(aioclient_mock, export_units=[export_unit()])
    await setup_entry(hass, mock_entry)
    assert state(hass, "binary_sensor.fireops_berechtigung_unit_read") == STATE_ON
    assert state(hass, "binary_sensor.fireops_berechtigung_event_export") == STATE_ON
    assert len(calls(aioclient_mock, UNITS_URL)) == 1

    await tick(hass, freezer, 63)
    await tick(hass, freezer, 63)
    # Ergebnis bekannt -> nie wieder gefragt, auch nicht nach Neuladen.
    assert await hass.config_entries.async_reload(mock_entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    await tick(hass, freezer, 63)
    assert len(calls(aioclient_mock, UNITS_URL)) == 1
    assert state(hass, "binary_sensor.fireops_berechtigung_unit_read") == STATE_ON


async def test_unit_read_missing_with_export(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_entry: MockConfigEntry,
) -> None:
    """403 bei der Prüfung: „aus“, ohne Reparatur-Hinweis (wird nicht gebraucht)."""
    mock_api(
        aioclient_mock,
        export_units=[export_unit()],
        statuses={UNITS_URL: (403, FORBIDDEN)},
    )
    await setup_entry(hass, mock_entry)
    assert state(hass, "binary_sensor.fireops_berechtigung_unit_read") == STATE_OFF
    assert state(hass, "sensor.tank_status") == "FW"
    assert not hass.data["issue_registry"].issues


async def test_unit_read_check_retried_after_rate_limit(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    """429 bei der Prüfung: unbekannt, neuer Versuch frühestens nach 10 Minuten."""
    mock_api(
        aioclient_mock, export_units=[export_unit()], statuses={UNITS_URL: TOO_MANY}
    )
    await setup_entry(hass, mock_entry)
    assert state(hass, "binary_sensor.fireops_berechtigung_unit_read") == (
        STATE_UNKNOWN
    )
    assert state(hass, "sensor.tank_status") == "FW"
    for _ in range(5):
        await tick(hass, freezer, 63)
    assert len(calls(aioclient_mock, UNITS_URL)) == 1

    aioclient_mock.clear_requests()
    mock_api(aioclient_mock, export_units=[export_unit()])
    for _ in range(6):
        await tick(hass, freezer, 63)
    assert len(calls(aioclient_mock, UNITS_URL)) == 1
    assert state(hass, "binary_sensor.fireops_berechtigung_unit_read") == STATE_ON


async def test_disabled_health_sensors(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_entry: MockConfigEntry,
    entity_registry_enabled_by_default: None,
) -> None:
    """Anfragen, Antwortzeit, verbleibende Anfragen, Intervall (sonst deaktiviert)."""
    mock_api(aioclient_mock)
    aioclient_mock._mocks = [
        m for m in aioclient_mock._mocks if str(m.url) != ACTIVE_URL
    ]
    aioclient_mock.get(
        ACTIVE_URL,
        json=[],
        headers={"X-RateLimit-Limit": "1", "X-RateLimit-Remaining": "0"},
    )
    await setup_entry(hass, mock_entry)

    # active + last
    assert state(hass, "sensor.fireops_operations_api_anfragen") == "2"
    assert state(hass, "sensor.fireops_operations_api_antwortzeit") != STATE_UNKNOWN
    assert state(hass, "sensor.fireops_operations_api_abfrage_intervall") == "6.0"
    assert state(hass, "sensor.fireops_user_api_abfrage_intervall") == "10.0"
    assert state(hass, "sensor.fireops_fahrzeuge_abfrage_intervall") == "62.0"
    assert state(hass, "sensor.fireops_operations_api_letzte_anfrage") != (
        STATE_UNKNOWN
    )
    # Header der letzten Antwort (/operations/last ohne Header) bleibt stehen.
    assert state(hass, "sensor.fireops_operations_api_verbleibende_anfragen") == "0"


async def test_failures_keep_updating_health(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    """Auch wiederholte Fehler (die HA nicht erneut meldet) zählen sofort."""
    mock_api(aioclient_mock)
    await setup_entry(hass, mock_entry)

    aioclient_mock.clear_requests()
    mock_api(aioclient_mock, statuses={ACTIVE_URL: (500, {"message": "kaputt"})})
    await tick(hass, freezer, 6)
    await tick(hass, freezer, 6)
    assert state(hass, "sensor.fireops_operations_api_status") == "error"
    assert state(hass, "sensor.fireops_operations_api_fehler") == "2"
    assert state(hass, "binary_sensor.aktueller_einsatz") == STATE_UNAVAILABLE
    # Das Gerät „FireOPS“ selbst bleibt verfügbar.
    assert state(hass, "sensor.fireops_datenstand_einsatze") != STATE_UNAVAILABLE


async def test_client_keeps_minimum_spacing(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    """Fahrzeuge (1/Minute) werden nie öfter gefragt – auch nicht bei Neuladen."""
    mock_api(aioclient_mock, export_units=[export_unit()])
    await setup_entry(hass, mock_entry)
    units = mock_entry.runtime_data.units
    assert len(calls(aioclient_mock, EXPORT_UNITS_URL)) == 1

    await units.async_refresh()
    await hass.async_block_till_done()
    # Kein Server-Treffer, keine Statistik-Fehler, Daten bleiben.
    assert len(calls(aioclient_mock, EXPORT_UNITS_URL)) == 1
    assert state(hass, "sensor.fireops_fahrzeuge_rate_limit_treffer") == "0"
    assert state(hass, "sensor.tank_status") == "FW"

    await tick(hass, freezer, 63)
    assert len(calls(aioclient_mock, EXPORT_UNITS_URL)) == 2


async def test_vehicles_keep_data_on_rate_limit(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    """HTTP 429 bei Fahrzeugen: Werte bleiben, nächster Versuch nach Retry-After."""
    mock_api(aioclient_mock, export_units=[export_unit()])
    await setup_entry(hass, mock_entry)

    aioclient_mock.clear_requests()
    mock_api(aioclient_mock)
    aioclient_mock._mocks = [
        m for m in aioclient_mock._mocks if str(m.url) != EXPORT_UNITS_URL
    ]
    aioclient_mock.get(
        EXPORT_UNITS_URL,
        status=429,
        json={"message": "Too Many Attempts."},
        headers={"Retry-After": "30"},
    )
    await tick(hass, freezer, 63)
    assert len(calls(aioclient_mock, EXPORT_UNITS_URL)) == 1
    assert state(hass, "sensor.tank_status") == "FW"
    assert state(hass, "sensor.fireops_fahrzeuge_status") == "rate_limited"
    # Retry-After 30 + 1 s Reserve
    assert mock_entry.runtime_data.units.update_interval.total_seconds() == 31


async def test_absence_keeps_data_on_rate_limit(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    """HTTP 429 bei der Abwesenheit: Schalter bleibt verfügbar."""
    mock_api(aioclient_mock)
    await setup_entry(hass, mock_entry)
    aioclient_mock.clear_requests()
    mock_api(aioclient_mock, statuses={ABSENCE_URL: TOO_MANY})
    await tick(hass, freezer, 11)
    assert len(calls(aioclient_mock, ABSENCE_URL)) == 1
    assert state(hass, "switch.abwesenheit") == STATE_OFF
    assert state(hass, "sensor.fireops_user_api_rate_limit_treffer") == "1"


async def test_rate_limit_without_data_is_unavailable(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_entry: MockConfigEntry,
) -> None:
    """Gibt es noch keine Daten, hilft auch kein Aufschub: nicht verfügbar."""
    mock_api(aioclient_mock, statuses={UNITS_URL: TOO_MANY, EXPORT_UNITS_URL: TOO_MANY})
    await setup_entry(hass, mock_entry)
    assert not mock_entry.runtime_data.units.last_update_success
    assert state(hass, "sensor.fireops_datenstand_fahrzeuge") == STATE_UNKNOWN


async def test_diagnostics_without_secrets_or_content(
    hass: HomeAssistant,
    hass_client: ClientSessionGenerator,
    aioclient_mock: AiohttpClientMocker,
    mock_entry: MockConfigEntry,
) -> None:
    """Diagnose: Token geschwärzt, keine Einsatzinhalte."""
    mock_api(aioclient_mock, active=[operation()], export_units=[export_unit()])
    await setup_entry(hass, mock_entry)

    result = await get_diagnostics_for_config_entry(hass, hass_client, mock_entry)
    text = str(result)
    assert TOKEN not in text
    assert result["entry"]["data"]["api_token"] == "**REDACTED**"
    for secret in ("Mustermann", "+43123456789", "Musterstraße", "48.2", "14.7"):
        assert secret not in text
    assert result["operations"]["active_count"] == 1
    assert result["units"]["count"] == 1
    assert result["api_stats"]["operations"]["requests"] == 2


async def test_diagnostics_without_absence(
    hass: HomeAssistant,
    hass_client: ClientSessionGenerator,
    aioclient_mock: AiohttpClientMocker,
    mock_entry: MockConfigEntry,
) -> None:
    """Ohne absence:manage steht die Abwesenheit als abgeschaltet drin."""
    mock_api(aioclient_mock, statuses={ABSENCE_URL: (403, FORBIDDEN)})
    await setup_entry(hass, mock_entry)
    result = await get_diagnostics_for_config_entry(hass, hass_client, mock_entry)
    assert result["absence"] == {"enabled": False}


async def test_tracker_survives_delete_and_readd(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_entry: MockConfigEntry,
) -> None:
    """Eintrag löschen und mit demselben Token neu anlegen: kein sofortiges 429."""
    mock_api(aioclient_mock, export_units=[export_unit()])
    await setup_entry(hass, mock_entry)
    assert len(calls(aioclient_mock, EXPORT_UNITS_URL)) == 1
    await hass.config_entries.async_remove(mock_entry.entry_id)
    await hass.async_block_till_done()

    again = MockConfigEntry(
        domain=DOMAIN,
        data=dict(mock_entry.data),
        unique_id=mock_entry.unique_id,
        version=2,
        minor_version=2,
    )
    await setup_entry(hass, again)
    # Fahrzeuge: keine neue Anfrage, letzte Daten sofort da.
    assert len(calls(aioclient_mock, EXPORT_UNITS_URL)) == 1
    assert state(hass, "sensor.tank_status") == "FW"
