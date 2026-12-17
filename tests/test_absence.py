"""Gerät „Abwesenheit“ (User API)."""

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

from .conftest import ABSENCE_URL, ACTIVE_URL, NO_ABSENCE, UNITS_URL, USER_TOKEN
from .helpers import setup_entry

ABSENT = "binary_sensor.abwesenheit"
UNTIL = "datetime.abwesenheit_abwesend_bis"
END_BUTTON = "button.abwesenheit_abwesenheit_beenden"

ACTIVE_ABSENCE = {
    "is_absent": True,
    "starts_at": "2024-06-15T08:00:00+02:00",
    "ends_at": "2024-06-15T16:00:00+02:00",
    "upcoming_starts_at": None,
    "upcoming_ends_at": None,
}


def _mock(aioclient_mock: AiohttpClientMocker, absence: dict) -> None:
    aioclient_mock.get(ACTIVE_URL, json=[])
    aioclient_mock.get(UNITS_URL, json=[])
    aioclient_mock.get(ABSENCE_URL, json=absence)


def _calls(aioclient_mock: AiohttpClientMocker, method: str) -> list:
    return [
        c
        for c in aioclient_mock.mock_calls
        if c[0] == method and str(c[1]) == ABSENCE_URL
    ]


async def test_no_absence_device_without_user_token(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_entry: MockConfigEntry,
) -> None:
    """Ohne User-API-Token gibt es keine Abwesenheits-Entitäten und keine Abfrage."""
    _mock(aioclient_mock, NO_ABSENCE)
    await setup_entry(hass, mock_entry)
    assert hass.states.get(ABSENT) is None
    assert _calls(aioclient_mock, "GET") == []


async def test_absence_states(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_entry_user: MockConfigEntry,
) -> None:
    """Aktive Abwesenheit: an, Beginn/Ende gesetzt; Abfrage mit User-Token."""
    _mock(aioclient_mock, ACTIVE_ABSENCE)
    await setup_entry(hass, mock_entry_user)

    assert hass.states.get(ABSENT).state == STATE_ON
    assert (
        hass.states.get("sensor.abwesenheit_beginn").state
        == "2024-06-15T06:00:00+00:00"
    )
    assert (
        hass.states.get("sensor.abwesenheit_ende").state == "2024-06-15T14:00:00+00:00"
    )
    assert hass.states.get("sensor.abwesenheit_geplant_ab").state == STATE_UNKNOWN
    assert hass.states.get(UNTIL).state == "2024-06-15T14:00:00+00:00"
    headers = _calls(aioclient_mock, "GET")[0][3]
    assert headers["Authorization"] == f"Bearer {USER_TOKEN}"


async def test_set_absence_via_datetime(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_entry_user: MockConfigEntry,
) -> None:
    """„Abwesend bis“ setzen -> POST nur mit ends_at, danach neu abfragen."""
    _mock(aioclient_mock, NO_ABSENCE)
    aioclient_mock.post(ABSENCE_URL, json={"starts_at": "x", "ends_at": "y"})
    await setup_entry(hass, mock_entry_user)
    assert hass.states.get(ABSENT).state == STATE_OFF
    gets_before = len(_calls(aioclient_mock, "GET"))

    until = dt_util.now().replace(microsecond=0) + timedelta(hours=4)
    await hass.services.async_call(
        "datetime",
        "set_value",
        {ATTR_ENTITY_ID: UNTIL, "datetime": until},
        blocking=True,
    )
    await hass.async_block_till_done()

    posts = _calls(aioclient_mock, "POST")
    assert len(posts) == 1
    body = posts[0][2]
    assert set(body) == {"ends_at"}
    assert datetime.fromisoformat(body["ends_at"]) == until
    assert len(_calls(aioclient_mock, "GET")) == gets_before + 1


async def test_set_absence_service_with_start(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_entry_user: MockConfigEntry,
) -> None:
    """Aktion fireops.set_absence mit Beginn und Ende."""
    _mock(aioclient_mock, NO_ABSENCE)
    aioclient_mock.post(ABSENCE_URL, json={})
    await setup_entry(hass, mock_entry_user)

    await hass.services.async_call(
        DOMAIN,
        "set_absence",
        {
            "config_entry_id": mock_entry_user.entry_id,
            "starts_at": "2030-01-02 08:00:00",
            "ends_at": "2030-01-02 16:00:00",
        },
        blocking=True,
    )
    body = _calls(aioclient_mock, "POST")[0][2]
    assert datetime.fromisoformat(body["starts_at"]).hour == 8
    assert datetime.fromisoformat(body["ends_at"]).hour == 16
    assert datetime.fromisoformat(body["ends_at"]).tzinfo is not None


async def test_rejected_absence_shows_api_message(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_entry_user: MockConfigEntry,
) -> None:
    """422 der API -> verständliche Fehlermeldung mit dem Text der API."""
    _mock(aioclient_mock, NO_ABSENCE)
    aioclient_mock.post(
        ABSENCE_URL,
        status=422,
        json={"message": "Der Startzeitpunkt darf nicht in der Vergangenheit liegen."},
    )
    await setup_entry(hass, mock_entry_user)

    with pytest.raises(ServiceValidationError) as err:
        await hass.services.async_call(
            DOMAIN,
            "set_absence",
            {
                "config_entry_id": mock_entry_user.entry_id,
                "ends_at": "2030-01-02 16:00:00",
            },
            blocking=True,
        )
    assert err.value.translation_key == "absence_rejected"
    assert "Vergangenheit" in err.value.translation_placeholders["message"]
    assert len(_calls(aioclient_mock, "POST")) == 1  # nie automatisch wiederholt


async def test_end_absence_button_and_service(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_entry_user: MockConfigEntry,
) -> None:
    """Button und Aktion senden jeweils genau ein DELETE."""
    _mock(aioclient_mock, ACTIVE_ABSENCE)
    aioclient_mock.delete(ABSENCE_URL, json={"message": "Abwesenheit wurde beendet"})
    await setup_entry(hass, mock_entry_user)

    await hass.services.async_call(
        "button", "press", {ATTR_ENTITY_ID: END_BUTTON}, blocking=True
    )
    await hass.services.async_call(
        DOMAIN,
        "end_absence",
        {"config_entry_id": mock_entry_user.entry_id},
        blocking=True,
    )
    assert len(_calls(aioclient_mock, "DELETE")) == 2


async def test_service_without_user_token(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_entry: MockConfigEntry,
) -> None:
    """Aktion an einem Eintrag ohne User-API-Token -> klare Meldung."""
    _mock(aioclient_mock, NO_ABSENCE)
    await setup_entry(hass, mock_entry)
    with pytest.raises(ServiceValidationError) as err:
        await hass.services.async_call(
            DOMAIN,
            "end_absence",
            {"config_entry_id": mock_entry.entry_id},
            blocking=True,
        )
    assert err.value.translation_key == "no_user_api_token"


async def test_write_with_rejected_token_starts_reauth(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_entry_user: MockConfigEntry,
) -> None:
    """401 beim Beenden -> Fehlermeldung + Reauth, kein Wiederholen."""
    _mock(aioclient_mock, ACTIVE_ABSENCE)
    aioclient_mock.delete(ABSENCE_URL, status=401, json={"message": "Unauthenticated."})
    await setup_entry(hass, mock_entry_user)

    with pytest.raises(HomeAssistantError) as err:
        await hass.services.async_call(
            "button", "press", {ATTR_ENTITY_ID: END_BUTTON}, blocking=True
        )
    assert err.value.translation_key == "absence_auth_failed"
    await hass.async_block_till_done()
    assert len(_calls(aioclient_mock, "DELETE")) == 1
    flows = hass.config_entries.flow.async_progress()
    assert [f["context"]["source"] for f in flows] == ["reauth"]
