"""Geräte „Aktueller Einsatz“ und „Letzter Einsatz“."""

from __future__ import annotations

from freezegun.api import FrozenDateTimeFactory
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import STATE_OFF, STATE_ON, STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr, entity_registry as er
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.fireops.const import DOMAIN

from .conftest import (
    ACTIVE_URL,
    EXPORT_EVENTS_URL,
    FORBIDDEN,
    LAST_URL,
    export_event,
    export_unit,
    mock_api,
    operation,
)
from .helpers import calls, setup_entry, tick

CUR = "sensor.aktueller_einsatz"
PREV = "sensor.letzter_einsatz"
ACTIVE = "binary_sensor.aktueller_einsatz"

ENDED = operation(
    id=1,
    num_1="OLD",
    sub_eng="Technischer Einsatz",
    typ_eng="Technisch",
    firstdispatch_time="2024-06-14T10:00:00+02:00",
    firedepartment_free_time="2024-06-14T11:30:00+02:00",
)


def state(hass: HomeAssistant, entity_id: str) -> str:
    return hass.states.get(entity_id).state


async def test_no_operation_at_all(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_entry: MockConfigEntry,
) -> None:
    """Nichts läuft, nichts gab es: beide „Kein Einsatz“."""
    mock_api(aioclient_mock)
    await setup_entry(hass, mock_entry)

    assert state(hass, ACTIVE) == STATE_OFF
    assert state(hass, f"{CUR}_aktive_einsatze") == "0"
    assert state(hass, f"{CUR}_einsatzart") == "Kein Einsatz"
    assert state(hass, f"{PREV}_einsatzart") == "Kein Einsatz"
    assert state(hass, f"{CUR}_gemeinde") == STATE_UNKNOWN
    assert state(hass, "geo_location.aktueller_einsatz_einsatzort") == STATE_UNKNOWN


async def test_only_ended_operation(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_entry: MockConfigEntry,
) -> None:
    """Kein laufender Einsatz: aktuell leer, letzter = beendeter mit Ende und Dauer."""
    mock_api(aioclient_mock, active=[], last=[ENDED])
    await setup_entry(hass, mock_entry)

    assert state(hass, f"{CUR}_einsatzart") == "Kein Einsatz"
    assert state(hass, f"{PREV}_einsatzart") == "Technisch"
    assert state(hass, f"{PREV}_unterart") == "Technischer Einsatz"
    assert state(hass, "binary_sensor.letzter_einsatz_offen") == STATE_OFF
    assert state(hass, f"{PREV}_einsatzende") == "2024-06-14T09:30:00+00:00"
    assert state(hass, f"{PREV}_dauer") == "90"


async def test_running_operation_with_export_details(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_entry: MockConfigEntry,
) -> None:
    """Laufender Einsatz, ergänzt um OÖLFV-Details; letzter = der davor."""
    running = operation()
    mock_api(
        aioclient_mock,
        active=[running],
        last=[running, ENDED],
        export_events=[export_event()],
        export_units=[export_unit()],
    )
    await setup_entry(hass, mock_entry)

    assert state(hass, ACTIVE) == STATE_ON
    assert state(hass, f"{CUR}_aktive_einsatze") == "1"
    assert state(hass, f"{CUR}_einsatzart") == "Brandmeldealarm"
    assert state(hass, f"{CUR}_unterart") == "Brandmeldealarm Objekt"
    assert state(hass, f"{CUR}_alarmtext") == "Brandmeldealarm ausgelöst"
    assert state(hass, f"{CUR}_einsatznummer") == "M99260527143421"
    assert state(hass, f"{CUR}_alarmstufe") == "1"
    assert state(hass, "binary_sensor.aktueller_einsatz_ubung") == STATE_OFF
    assert state(hass, f"{CUR}_gemeinde") == "Baumgartenberg"
    assert state(hass, f"{CUR}_adresse") == "Musterstraße 3"
    assert state(hass, f"{CUR}_ortsinfo") == "Erdgeschoß"
    assert state(hass, f"{CUR}_funkgruppe") == "FW-PE-HAUPT"
    assert state(hass, f"{CUR}_alarmierung") == "2024-06-15T10:30:15+00:00"
    # Eigenes Fahrzeug mit Rufnamen, fremde Feuerwehr mit Ortsnamen
    assert state(hass, f"{CUR}_alarmierte_einheiten") == "TANK, Nachbarort"
    assert state(hass, f"{PREV}_einsatznummer") == "OLD"
    # Karte: Koordinaten als Entität, Zustand = Entfernung in km
    geo = hass.states.get("geo_location.aktueller_einsatz_einsatzort")
    assert geo.attributes["latitude"] == 48.21516
    assert float(geo.state) > 0


async def test_no_data_attributes(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_entry: MockConfigEntry,
) -> None:
    """Keine Daten in Attributen – und nie Anruferdaten."""
    mock_api(aioclient_mock, active=[operation()], export_events=[export_event()])
    await setup_entry(hass, mock_entry)
    # Nur von Home Assistant selbst vergebene Attribute sind erlaubt.
    allowed = {
        "friendly_name",
        "icon",
        "device_class",
        "unit_of_measurement",
        "state_class",
        "source",
        "latitude",
        "longitude",
        "source_type",
        "gps_accuracy",
        "options",
    }
    registry = er.async_get(hass)
    ours = er.async_entries_for_config_entry(registry, mock_entry.entry_id)
    assert ours
    for entry in ours:
        if (st := hass.states.get(entry.entity_id)) is None:
            continue
        assert set(st.attributes) <= allowed, (st.entity_id, st.attributes)
        assert "Mustermann" not in st.state
        assert "+43123456789" not in st.state


async def test_two_running_operations(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_entry: MockConfigEntry,
) -> None:
    """Zwei laufen: aktuell = neuerer, letzter = älterer (noch offen)."""
    new = operation(id=5, num_1="NEU", firstdispatch_time="2024-06-15T12:00:00+02:00")
    old = operation(id=4, num_1="ALT", firstdispatch_time="2024-06-15T10:00:00+02:00")
    mock_api(aioclient_mock, active=[old, new], last=[new, old, ENDED])
    await setup_entry(hass, mock_entry)

    assert state(hass, f"{CUR}_einsatznummer") == "NEU"
    assert state(hass, f"{CUR}_aktive_einsatze") == "2"
    assert state(hass, f"{PREV}_einsatznummer") == "ALT"
    assert state(hass, "binary_sensor.letzter_einsatz_offen") == STATE_ON
    assert state(hass, f"{PREV}_einsatzende") == STATE_UNKNOWN
    assert state(hass, f"{PREV}_dauer") == STATE_UNKNOWN


async def test_disabled_by_default_and_diagnostic(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_entry: MockConfigEntry,
) -> None:
    """Seit 0.6.0 alle Einsatzwerte aktiv; Kennungen unter Diagnose."""
    mock_api(aioclient_mock, active=[operation()])
    await setup_entry(hass, mock_entry)
    registry = er.async_get(hass)
    prio = registry.async_get(f"{CUR}_prioritat")
    assert prio is not None and prio.disabled_by is None
    assert hass.states.get(f"{CUR}_prioritat") is not None
    assert registry.async_get(f"{CUR}_einsatzstelle").entity_category == "diagnostic"


async def test_formerly_disabled_entities_are_enabled(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_entry: MockConfigEntry,
) -> None:
    """Von 0.5.x deaktivierte Entitäten werden eingeschaltet – vom Benutzer
    deaktivierte bleiben aus."""
    mock_entry.add_to_hass(hass)
    registry = er.async_get(hass)
    by_integration = registry.async_get_or_create(
        "sensor",
        DOMAIN,
        f"{mock_entry.entry_id}_current_operation_priority",
        config_entry=mock_entry,
        disabled_by=er.RegistryEntryDisabler.INTEGRATION,
    )
    by_user = registry.async_get_or_create(
        "sensor",
        DOMAIN,
        f"{mock_entry.entry_id}_current_operation_category",
        config_entry=mock_entry,
        disabled_by=er.RegistryEntryDisabler.USER,
    )
    mock_api(aioclient_mock, active=[operation()])
    await setup_entry(hass, mock_entry)
    assert registry.async_get(by_integration.entity_id).disabled_by is None
    assert (
        registry.async_get(by_user.entity_id).disabled_by
        is er.RegistryEntryDisabler.USER
    )


@pytest.mark.usefixtures("entity_registry_enabled_by_default")
async def test_rare_values(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_entry: MockConfigEntry,
) -> None:
    """Die standardmäßig deaktivierten Sensoren liefern die richtigen Werte."""
    mock_api(aioclient_mock, active=[operation()], export_events=[export_event()])
    await setup_entry(hass, mock_entry)
    assert state(hass, f"{CUR}_prioritat") == "1"
    assert state(hass, f"{CUR}_kategorie") == "BRAND"
    assert state(hass, f"{CUR}_postleitzahl") == "4342"
    assert state(hass, f"{CUR}_einsatz_angelegt") == "2024-06-15T10:30:00+00:00"
    assert state(hass, f"{CUR}_sirenenprogramm") == "FEUER"
    assert state(hass, f"{CUR}_letzte_massnahme") == "Rettung nachalarmieren – OFFEN"
    assert state(hass, f"{CUR}_offene_massnahmen") == "1"
    assert state(hass, f"{CUR}_anrufquelle") == "122"
    assert state(hass, f"{CUR}_anzahl_einheiten") == "2"
    assert state(hass, f"{CUR}_einsatzstelle") == "Feuerwehr Baumgartenberg"


async def test_without_export_permission(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    """Ohne event:export: Grunddaten aus der Operations API, Hinweis, kein Polling."""
    mock_api(
        aioclient_mock,
        active=[operation()],
        statuses={EXPORT_EVENTS_URL: (403, FORBIDDEN)},
    )
    await setup_entry(hass, mock_entry)

    assert state(hass, f"{CUR}_einsatzart") == "Brandmeldealarm"
    assert state(hass, f"{CUR}_adresse") == "Musterstraße 3"
    assert state(hass, f"{CUR}_funkgruppe") == STATE_UNKNOWN
    issues = [i for (d, i) in hass.data["issue_registry"].issues if d == DOMAIN]
    assert f"{mock_entry.entry_id}_missing_event_export" in issues
    before = len(calls(aioclient_mock, EXPORT_EVENTS_URL))
    for _ in range(5):
        await tick(hass, freezer, 31)
    assert len(calls(aioclient_mock, EXPORT_EVENTS_URL)) == before


async def test_slow_export_does_not_block_setup(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_entry: MockConfigEntry,
) -> None:
    """Zeitüberschreitung der OÖLFV-API: Eintrag läuft, Grunddaten sind da."""
    mock_api(aioclient_mock, active=[operation()])
    aioclient_mock.clear_requests()
    mock_api(aioclient_mock, active=[operation()], statuses={})
    # OÖLFV-Einsätze laufen in eine Zeitüberschreitung
    aioclient_mock._mocks = [
        m for m in aioclient_mock._mocks if str(m.url) != EXPORT_EVENTS_URL
    ]
    aioclient_mock.get(EXPORT_EVENTS_URL, exc=TimeoutError())
    await setup_entry(hass, mock_entry)
    assert mock_entry.state is ConfigEntryState.LOADED
    assert state(hass, f"{CUR}_einsatzart") == "Brandmeldealarm"


async def test_legacy_entities_and_devices_removed(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_entry: MockConfigEntry,
) -> None:
    """Geräte/Entitäten aus 0.1–0.3 werden entfernt."""
    mock_entry.add_to_hass(hass)
    entities = er.async_get(hass)
    devices = dr.async_get(hass)
    eid = mock_entry.entry_id
    old_device = devices.async_get_or_create(
        config_entry_id=eid,
        identifiers={(DOMAIN, f"{eid}_operations")},
        name="Aktiver Einsatz",
    )
    for platform, key in (
        ("binary_sensor", "operation_active"),
        ("sensor", "current_operation"),
        ("sensor", "operation_location_2"),
        ("button", "absence_end_absence"),
    ):
        entities.async_get_or_create(
            platform,
            DOMAIN,
            f"{eid}_{key}",
            config_entry=mock_entry,
            device_id=old_device.id,
        )
    mock_api(aioclient_mock)
    await setup_entry(hass, mock_entry)

    assert devices.async_get(old_device.id) is None
    assert (
        entities.async_get_entity_id("sensor", DOMAIN, f"{eid}_current_operation")
        is None
    )
    assert (
        entities.async_get_entity_id("button", DOMAIN, f"{eid}_absence_end_absence")
        is None
    )
    assert state(hass, ACTIVE) == STATE_OFF


async def test_rate_limit_keeps_data_and_uses_retry_after(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    """HTTP 429: letzte Werte bleiben, nächster Versuch erst nach Retry-After."""
    mock_api(aioclient_mock, active=[operation()])
    await setup_entry(hass, mock_entry)
    assert state(hass, ACTIVE) == STATE_ON

    aioclient_mock.clear_requests()
    mock_api(aioclient_mock)
    aioclient_mock._mocks = [
        m for m in aioclient_mock._mocks if str(m.url) != ACTIVE_URL
    ]
    aioclient_mock.get(
        ACTIVE_URL, status=429, json={"message": "x"}, headers={"Retry-After": "120"}
    )
    await tick(hass, freezer, 6)
    assert len(calls(aioclient_mock, ACTIVE_URL)) == 1
    # Kein „nicht verfügbar“ – die letzten Daten sind ja erst Sekunden alt.
    assert state(hass, ACTIVE) == STATE_ON
    assert state(hass, "sensor.fireops_operations_api_status") == "rate_limited"
    assert state(hass, "sensor.fireops_operations_api_rate_limit_treffer") == "1"
    await tick(hass, freezer, 60)
    assert len(calls(aioclient_mock, ACTIVE_URL)) == 1

    aioclient_mock.clear_requests()
    mock_api(aioclient_mock)
    await tick(hass, freezer, 61)
    assert len(calls(aioclient_mock, ACTIVE_URL)) == 1
    assert state(hass, ACTIVE) == STATE_OFF
    assert state(hass, "sensor.fireops_operations_api_status") == "ok"
    # Wieder das normale Intervall (6 s).
    assert mock_entry.runtime_data.operations.update_interval.total_seconds() == 6


async def test_rate_limit_too_long_makes_unavailable(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    """Bleibt das Rate Limit länger als 5 Minuten, wird „nicht verfügbar“ gezeigt."""
    mock_api(aioclient_mock, active=[operation()])
    await setup_entry(hass, mock_entry)

    aioclient_mock.clear_requests()
    mock_api(
        aioclient_mock,
        statuses={ACTIVE_URL: (429, {"message": "Too many requests."})},
    )
    await tick(hass, freezer, 6)
    assert state(hass, ACTIVE) == STATE_ON
    # Ohne Retry-After: nächster Versuch nach 60 s.
    for _ in range(4):
        await tick(hass, freezer, 61)
    assert state(hass, ACTIVE) == STATE_ON
    for _ in range(2):
        await tick(hass, freezer, 61)
    assert state(hass, ACTIVE) == STATE_UNAVAILABLE


async def test_rate_limit_on_last_keeps_fresh_active(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    """429 nur bei /operations/last: neue aktive Einsätze werden trotzdem gezeigt."""
    mock_api(aioclient_mock, active=[], last=[ENDED])
    await setup_entry(hass, mock_entry)
    assert state(hass, ACTIVE) == STATE_OFF

    aioclient_mock.clear_requests()
    mock_api(
        aioclient_mock,
        active=[operation()],
        statuses={LAST_URL: (429, {"message": "Too many requests."})},
    )
    await tick(hass, freezer, 6)
    assert state(hass, ACTIVE) == STATE_ON
    assert state(hass, f"{PREV}_einsatzart") == "Technisch"


async def test_setup_retry_on_server_error(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_entry: MockConfigEntry,
) -> None:
    """Serverfehler beim Start -> HA versucht die Einrichtung später erneut."""
    aioclient_mock.get(ACTIVE_URL, status=500, json={"success": False, "message": "x"})
    await setup_entry(hass, mock_entry)
    assert mock_entry.state is ConfigEntryState.SETUP_RETRY


async def test_unload(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_entry: MockConfigEntry,
) -> None:
    """Eintrag lässt sich sauber entladen."""
    mock_api(aioclient_mock)
    await setup_entry(hass, mock_entry)
    assert await hass.config_entries.async_unload(mock_entry.entry_id)
    assert mock_entry.state is ConfigEntryState.NOT_LOADED
