"""Gerät „Abwesenheit“ (User API, gleicher Token)."""

from __future__ import annotations

from datetime import datetime, timedelta

from homeassistant.const import ATTR_ENTITY_ID, STATE_OFF, STATE_ON, STATE_UNKNOWN
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.util import dt as dt_util
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.fireops.const import DOMAIN

from .conftest import ABSENCE_URL, NO_ABSENCE, mock_api
from .helpers import calls, setup_entry

SWITCH = "switch.abwesenheit"
UNTIL = "datetime.abwesenheit_abwesend_bis"

ACTIVE_ABSENCE = {
    "is_absent": True,
    "starts_at": "2024-06-15T08:00:00+02:00",
    "ends_at": "2024-06-15T16:00:00+02:00",
    "upcoming_starts_at": None,
    "upcoming_ends_at": None,
}


async def test_absence_states(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_entry: MockConfigEntry,
) -> None:
    """Aktive Abwesenheit: Schalter an, Beginn/Ende, keine Attribute am Schalter."""
    mock_api(aioclient_mock, absence=ACTIVE_ABSENCE)
    await setup_entry(hass, mock_entry)

    switch = hass.states.get(SWITCH)
    assert switch.state == STATE_ON
    assert set(switch.attributes) <= {"friendly_name", "icon"}
    assert (
        hass.states.get("sensor.abwesenheit_beginn").state
        == "2024-06-15T06:00:00+00:00"
    )
    assert (
        hass.states.get("sensor.abwesenheit_ende").state == "2024-06-15T14:00:00+00:00"
    )
    assert hass.states.get("sensor.abwesenheit_geplant_ab").state == STATE_UNKNOWN
    assert hass.states.get(UNTIL).state == "2024-06-15T14:00:00+00:00"


async def test_no_permission_no_device(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_entry: MockConfigEntry,
) -> None:
    """Ohne absence:manage: kein Gerät, Reparatur-Hinweis, Aktion lehnt ab."""
    mock_api(
        aioclient_mock,
        statuses={ABSENCE_URL: (403, {"message": "Invalid ability provided."})},
    )
    await setup_entry(hass, mock_entry)

    assert hass.states.get(SWITCH) is None
    issues = {i for (d, i) in hass.data["issue_registry"].issues if d == DOMAIN}
    assert f"{mock_entry.entry_id}_missing_absence_manage" in issues
    with pytest.raises(ServiceValidationError) as err:
        await hass.services.async_call(
            DOMAIN,
            "end_absence",
            {"config_entry_id": mock_entry.entry_id},
            blocking=True,
        )
    assert err.value.translation_key == "no_absence_permission"


async def test_switch_on_default_24h(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_entry: MockConfigEntry,
) -> None:
    """Einschalten -> POST nur mit ends_at = jetzt + 24 h."""
    mock_api(aioclient_mock)
    aioclient_mock.post(ABSENCE_URL, json={})
    await setup_entry(hass, mock_entry)
    assert hass.states.get(SWITCH).state == STATE_OFF

    before = dt_util.now()
    await hass.services.async_call(
        "switch", "turn_on", {ATTR_ENTITY_ID: SWITCH}, blocking=True
    )
    body = calls(aioclient_mock, ABSENCE_URL, "POST")[0][2]
    assert set(body) == {"ends_at"}
    ends_at = datetime.fromisoformat(body["ends_at"])
    assert abs((ends_at - before) - timedelta(hours=24)) < timedelta(seconds=5)


async def test_switch_duration_option(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """Eingestellte Dauer wird verwendet."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={"api_token": "1|testtoken"},
        options={"absence_duration": 48},
        unique_id="dur",
        version=2,
    )
    mock_api(aioclient_mock)
    aioclient_mock.post(ABSENCE_URL, json={})
    await setup_entry(hass, entry)
    before = dt_util.now()
    await hass.services.async_call(
        "switch", "turn_on", {ATTR_ENTITY_ID: SWITCH}, blocking=True
    )
    ends_at = datetime.fromisoformat(
        calls(aioclient_mock, ABSENCE_URL, "POST")[0][2]["ends_at"]
    )
    assert abs((ends_at - before) - timedelta(hours=48)) < timedelta(seconds=5)


async def test_switch_on_does_not_shorten_running_absence(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_entry: MockConfigEntry,
) -> None:
    """Einschalten bei laufender Abwesenheit: nichts senden."""
    mock_api(aioclient_mock, absence=ACTIVE_ABSENCE)
    await setup_entry(hass, mock_entry)
    await hass.services.async_call(
        "switch", "turn_on", {ATTR_ENTITY_ID: SWITCH}, blocking=True
    )
    assert calls(aioclient_mock, ABSENCE_URL, "POST") == []


async def test_switch_off_keeps_planned_absence(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_entry: MockConfigEntry,
) -> None:
    """Ausschalten bei nur geplanter Abwesenheit: nichts löschen."""
    mock_api(
        aioclient_mock,
        absence={
            **NO_ABSENCE,
            "upcoming_starts_at": "2030-07-14T00:00:00+02:00",
            "upcoming_ends_at": "2030-07-21T00:00:00+02:00",
        },
    )
    await setup_entry(hass, mock_entry)
    assert (
        hass.states.get("sensor.abwesenheit_geplant_ab").state
        == "2030-07-13T22:00:00+00:00"
    )
    await hass.services.async_call(
        "switch", "turn_off", {ATTR_ENTITY_ID: SWITCH}, blocking=True
    )
    assert calls(aioclient_mock, ABSENCE_URL, "DELETE") == []


async def test_switch_off_and_service(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_entry: MockConfigEntry,
) -> None:
    """Schalter aus und Aktion senden jeweils ein DELETE."""
    mock_api(aioclient_mock, absence=ACTIVE_ABSENCE)
    aioclient_mock.delete(ABSENCE_URL, json={"message": "Abwesenheit wurde beendet"})
    await setup_entry(hass, mock_entry)
    await hass.services.async_call(
        "switch", "turn_off", {ATTR_ENTITY_ID: SWITCH}, blocking=True
    )
    await hass.services.async_call(
        DOMAIN, "end_absence", {"config_entry_id": mock_entry.entry_id}, blocking=True
    )
    assert len(calls(aioclient_mock, ABSENCE_URL, "DELETE")) == 2


async def test_set_absence_datetime_and_service(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_entry: MockConfigEntry,
) -> None:
    """„Abwesend bis“ und Aktion mit Beginn/Ende."""
    mock_api(aioclient_mock)
    aioclient_mock.post(ABSENCE_URL, json={})
    await setup_entry(hass, mock_entry)

    until = dt_util.now().replace(microsecond=0) + timedelta(hours=4)
    await hass.services.async_call(
        "datetime",
        "set_value",
        {ATTR_ENTITY_ID: UNTIL, "datetime": until},
        blocking=True,
    )
    await hass.services.async_call(
        DOMAIN,
        "set_absence",
        {
            "config_entry_id": mock_entry.entry_id,
            "starts_at": "2030-01-02 08:00:00",
            "ends_at": "2030-01-02 16:00:00",
        },
        blocking=True,
    )
    first, second = (c[2] for c in calls(aioclient_mock, ABSENCE_URL, "POST"))
    assert datetime.fromisoformat(first["ends_at"]) == until
    assert set(first) == {"ends_at"}
    assert datetime.fromisoformat(second["starts_at"]).hour == 8


async def test_rejected_absence_shows_api_message(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_entry: MockConfigEntry,
) -> None:
    """422 -> Meldung der API, kein Wiederholen."""
    mock_api(aioclient_mock)
    aioclient_mock.post(
        ABSENCE_URL,
        status=422,
        json={"message": "Der Startzeitpunkt darf nicht in der Vergangenheit liegen."},
    )
    await setup_entry(hass, mock_entry)
    with pytest.raises(ServiceValidationError) as err:
        await hass.services.async_call(
            DOMAIN,
            "set_absence",
            {"config_entry_id": mock_entry.entry_id, "ends_at": "2030-01-02 16:00:00"},
            blocking=True,
        )
    assert err.value.translation_key == "absence_rejected"
    assert "Vergangenheit" in err.value.translation_placeholders["message"]
    assert len(calls(aioclient_mock, ABSENCE_URL, "POST")) == 1


async def test_write_with_rejected_token_starts_reauth(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_entry: MockConfigEntry,
) -> None:
    """401 beim Beenden -> Fehler + Reauth, kein Wiederholen."""
    mock_api(aioclient_mock, absence=ACTIVE_ABSENCE)
    aioclient_mock.delete(ABSENCE_URL, status=401, json={"message": "Unauthenticated."})
    await setup_entry(hass, mock_entry)
    with pytest.raises(HomeAssistantError) as err:
        await hass.services.async_call(
            "switch", "turn_off", {ATTR_ENTITY_ID: SWITCH}, blocking=True
        )
    assert err.value.translation_key == "auth_failed"
    await hass.async_block_till_done()
    assert len(calls(aioclient_mock, ABSENCE_URL, "DELETE")) == 1
    flows = hass.config_entries.flow.async_progress()
    assert [f["context"]["source"] for f in flows] == ["reauth"]


async def test_service_unknown_entry(
    hass: HomeAssistant, aioclient_mock, mock_entry
) -> None:
    """Unbekannter Eintrag -> klare Meldung."""
    mock_api(aioclient_mock)
    await setup_entry(hass, mock_entry)
    with pytest.raises(ServiceValidationError) as err:
        await hass.services.async_call(
            DOMAIN, "end_absence", {"config_entry_id": "nope"}, blocking=True
        )
    assert err.value.translation_key == "entry_not_found"
