"""API-Client und Fehlerübersetzung im Detail."""

from __future__ import annotations

from datetime import datetime

from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed, HomeAssistantError
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.update_coordinator import UpdateFailed
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.fireops.api import (
    FireOpsAccountBlockedError,
    FireOpsAuthError,
    FireOpsClient,
    FireOpsConnectionError,
    FireOpsNoFiredepartmentError,
    FireOpsRateLimitError,
    FireOpsUnprocessableError,
    _iso,
    _parse_retry_after,
)
from custom_components.fireops.coordinator import translate_api_error
from custom_components.fireops.tracking import RequestTracker

from .conftest import (
    ABSENCE_URL,
    ACTIVE_URL,
    EXPORT_EVENTS_URL,
    EXPORT_UNITS_URL,
    TOKEN,
    mock_api,
)
from .helpers import calls, setup_entry

BLOCKED = {"message": "Your account has been blocked. Please contact administrator."}


def client(hass: HomeAssistant) -> FireOpsClient:
    return FireOpsClient(async_get_clientsession(hass), TOKEN)


async def test_retry_once_after_short_rate_limit(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, no_sleep
) -> None:
    """429 mit kurzem Retry-After: warten, genau einmal neu, dann Erfolg/Fehler."""
    aioclient_mock.get(ACTIVE_URL, status=429, json={}, headers={"Retry-After": "2"})
    with pytest.raises(FireOpsRateLimitError) as err:
        await client(hass).async_get_active_operations()
    assert err.value.retry_after == 2
    no_sleep.assert_awaited_once_with(3)  # Retry-After + 1 s Reserve
    assert aioclient_mock.call_count == 2


@pytest.mark.parametrize(
    ("status", "body", "exc"),
    [
        (401, {"message": "Unauthenticated."}, FireOpsAuthError),
        (403, BLOCKED, FireOpsAccountBlockedError),
        (422, {"message": "x"}, FireOpsNoFiredepartmentError),
        (503, {"message": "down"}, FireOpsConnectionError),
    ],
)
async def test_export_errors(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    status: int,
    body: dict,
    exc: type[Exception],
) -> None:
    """Fehler der OÖLFV-Endpunkte werden passend übersetzt."""
    aioclient_mock.get(EXPORT_EVENTS_URL, status=status, json=body)
    with pytest.raises(exc):
        await client(hass).async_get_export_events()


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        ({"unit": None}, []),
        ([{"unid": "1"}, "junk"], [{"unid": "1"}]),
        ({"unit": [{"unid": "1"}]}, [{"unid": "1"}]),
    ],
)
async def test_export_payload_shapes(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, body, expected
) -> None:
    """OÖLFV-Antworten: verpackt, leer oder direkt als Liste."""
    aioclient_mock.get(EXPORT_UNITS_URL, json=body)
    assert await client(hass).async_get_export_units() == expected


async def test_unexpected_shapes(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """Falscher Datentyp oder kaputtes JSON -> Verbindungsfehler."""
    aioclient_mock.get(ACTIVE_URL, json={"not": "a list"})
    aioclient_mock.get(ABSENCE_URL, json=[1, 2])
    aioclient_mock.get(EXPORT_EVENTS_URL, json={"event": "x"})
    with pytest.raises(FireOpsConnectionError):
        await client(hass).async_get_active_operations()
    with pytest.raises(FireOpsConnectionError):
        await client(hass).async_get_absence()
    with pytest.raises(FireOpsConnectionError):
        await client(hass).async_get_export_events()


async def test_invalid_json_and_error_without_message(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """Ungültiges JSON in Erfolgs- und Fehlerantwort."""
    aioclient_mock.get(ACTIVE_URL, text="<html>")
    aioclient_mock.post(ABSENCE_URL, status=422, text="kaputt")
    with pytest.raises(FireOpsConnectionError):
        await client(hass).async_get_active_operations()
    with pytest.raises(FireOpsUnprocessableError):
        await client(hass).async_set_absence(
            datetime.fromisoformat("2030-01-01T10:00:00+01:00")
        )


async def test_timeout(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """Zeitüberschreitung -> Verbindungsfehler."""
    aioclient_mock.get(EXPORT_EVENTS_URL, exc=TimeoutError())
    with pytest.raises(FireOpsConnectionError):
        await client(hass).async_get_export_events()


def test_helpers() -> None:
    """Zeitformat und Retry-After."""
    with pytest.raises(ValueError):
        _iso(datetime(2030, 1, 1))
    assert _parse_retry_after({"Retry-After": "abc"}) is None
    assert _parse_retry_after({"Retry-After": "-5"}) == 0
    assert _parse_retry_after({}) is None


@pytest.mark.parametrize(
    ("err", "expected", "key"),
    [
        (FireOpsAuthError("x"), ConfigEntryAuthFailed, "auth_failed"),
        (FireOpsAccountBlockedError("x"), UpdateFailed, "account_blocked"),
        (FireOpsNoFiredepartmentError("x"), UpdateFailed, "no_firedepartment"),
        (FireOpsRateLimitError("x", 30), UpdateFailed, "rate_limited"),
        (FireOpsConnectionError("x"), UpdateFailed, "cannot_connect"),
    ],
)
def test_translate_api_error(err, expected, key) -> None:
    """Jeder API-Fehler hat eine übersetzte Meldung."""
    result = translate_api_error(err)
    assert isinstance(result, expected)
    assert result.translation_key == key


@pytest.mark.parametrize(
    ("status", "body", "key"),
    [
        (403, BLOCKED, "account_blocked"),
        (403, {"message": "Invalid ability provided."}, "missing_permission"),
        (429, {"message": "x"}, "rate_limited_unknown"),
        (500, {"message": "x"}, "cannot_connect"),
    ],
)
async def test_write_errors(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_entry: MockConfigEntry,
    status: int,
    body: dict,
    key: str,
) -> None:
    """Fehler beim Beenden der Abwesenheit: übersetzt, genau ein Versuch."""
    mock_api(aioclient_mock, absence={"is_absent": True})
    aioclient_mock.delete(ABSENCE_URL, status=status, json=body)
    await setup_entry(hass, mock_entry)
    with pytest.raises(HomeAssistantError) as err:
        await mock_entry.runtime_data.absence.async_end_absence()
    assert err.value.translation_key == key
    assert len(calls(aioclient_mock, ABSENCE_URL, "DELETE")) == 1


async def test_tracker_spacing_short_wait_and_local_limit(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, no_sleep
) -> None:
    """Mit Tracker: kurz warten (≤ 10 s), länger -> lokales Rate Limit ohne Anfrage."""
    tracker = RequestTracker()
    api = FireOpsClient(async_get_clientsession(hass), TOKEN, tracker=tracker)
    mock_api(aioclient_mock)

    await api.async_get_active_operations()
    await api.async_get_active_operations()
    # Zweite Anfrage an /operations/active: ~5,5 s gewartet, dann gefragt.
    assert no_sleep.await_count == 1
    assert 5 < no_sleep.await_args.args[0] <= 5.5
    assert len(calls(aioclient_mock, ACTIVE_URL)) == 2

    await api.async_get_export_units()
    with pytest.raises(FireOpsRateLimitError) as err:
        await api.async_get_export_units()
    assert err.value.local
    assert 56 <= err.value.retry_after <= 61
    assert len(calls(aioclient_mock, EXPORT_UNITS_URL)) == 1
    assert tracker.stats["units"].requests == 1
    assert tracker.stats["units"].rate_limit_hits == 0
    assert tracker.stats["export"].requests == 0
    assert tracker.stats["operations"].requests == 2


async def test_tracker_counts_errors(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, no_sleep
) -> None:
    """Fehler werden je API gezählt, ohne Token in der Meldung."""
    tracker = RequestTracker()
    api = FireOpsClient(async_get_clientsession(hass), TOKEN, tracker=tracker)
    aioclient_mock.get(ABSENCE_URL, status=429, json={"message": "Too Many Attempts."})
    with pytest.raises(FireOpsRateLimitError):
        await api.async_get_absence()
    stats = tracker.stats["user"]
    assert (stats.requests, stats.errors, stats.rate_limit_hits) == (1, 1, 1)
    assert stats.status == "rate_limited"
    assert stats.last_error == "Too Many Attempts."
    assert TOKEN not in str(stats.as_dict())


def test_tracker_edge_cases() -> None:
    """Unbekannte Pfade, kaputte Header, doppeltes Abmelden."""
    tracker = RequestTracker()
    assert tracker.wait_time("/unknown") == 0
    tracker.request_started("/unknown")
    tracker.response_received("/unknown", 0.1, {})
    tracker.request_succeeded("/unknown")
    tracker.request_failed("/unknown", "error", "x")
    assert all(stats.requests == 0 for stats in tracker.stats.values())

    tracker.response_received(
        "/user/absence",
        0.25,
        {"X-RateLimit-Limit": "100", "X-RateLimit-Remaining": "x"},
    )
    assert tracker.stats["user"].response_time_ms == 250
    assert tracker.stats["user"].rate_limit_limit == 100
    assert tracker.stats["user"].rate_limit_remaining is None

    seen: list[int] = []
    remove = tracker.async_add_listener(lambda: seen.append(1))
    tracker.async_notify()
    remove()
    remove()
    tracker.async_notify()
    assert seen == [1]
