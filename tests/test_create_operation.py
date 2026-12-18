"""Einsatzanlage: Schutzstufen, Anlegen, Beenden, Einrichtung.

Alle Tokens sind Platzhalter. Nur Tests mit `@pytest.mark.allow_create`
dürfen `POST /operations…` senden – alle anderen prüft das Schutznetz in
conftest.py (`no_unexpected_alarm`).
"""

from __future__ import annotations

from datetime import UTC, timedelta
from typing import Any

from freezegun.api import FrozenDateTimeFactory
from homeassistant.const import CONF_API_TOKEN, STATE_OFF, STATE_ON
from homeassistant.core import Context, HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.exceptions import (
    HomeAssistantError,
    ServiceValidationError,
    Unauthorized,
)
from homeassistant.helpers import issue_registry as ir
import pytest
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    MockUser,
    async_capture_events,
)
from pytest_homeassistant_custom_component.components.diagnostics import (
    get_diagnostics_for_config_entry,
)
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker
from pytest_homeassistant_custom_component.typing import ClientSessionGenerator
import voluptuous as vol

from custom_components.fireops.const import DOMAIN

from .conftest import (
    ACTIVE_URL,
    CLOSE_URL,
    CREATE_TOKEN,
    CREATE_URL,
    TOKEN,
    mock_api,
    operation,
)
from .helpers import calls, setup_entry

CREATED = {"success": True, "id": 4271, "num_1": "M1", "message": "Operation created"}

KDO: dict[str, Any] = {
    "tycod": "SELBST",
    "sub_tycod": "BMT-SELBST",
    "publish": True,
    "full_chain": True,
    "send_notification": True,
    "alarm_level": 0,
    "alarm_text": "Nur KDO Alarmierung",
    "talk_group": "FW-TEST",
    "notify_by_type": False,
    "notification_groups": "kommando",
}


@pytest.fixture
def create_entry() -> MockConfigEntry:
    """Eintrag mit erlaubter Einsatzanlage und eigenem Token."""
    return MockConfigEntry(
        domain=DOMAIN,
        title="FireOPS (unofficial)",
        data={CONF_API_TOKEN: TOKEN, "create_token": CREATE_TOKEN},
        options={"allow_create": True},
        unique_id="abc",
        version=2,
        minor_version=2,
    )


async def create(
    hass: HomeAssistant, entry: MockConfigEntry, context: Context | None = None, **data
) -> dict[str, Any]:
    return await hass.services.async_call(
        DOMAIN,
        "create_operation",
        {"config_entry_id": entry.entry_id, **data},
        blocking=True,
        return_response=True,
        context=context,
    )


def posts(aioclient_mock: AiohttpClientMocker, url: str = CREATE_URL) -> list:
    return calls(aioclient_mock, url, "POST")


# ----------------------------------------------------------------------
# Schutzstufen: ohne Erlaubnis / falsche Eingaben -> nie eine Anfrage
# ----------------------------------------------------------------------


async def test_not_allowed_by_default(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, mock_entry
) -> None:
    """Ohne Häkchen: Ablehnung, kein Request (Schutznetz prüft zusätzlich)."""
    mock_api(aioclient_mock)
    await setup_entry(hass, mock_entry)
    with pytest.raises(ServiceValidationError) as err:
        await create(hass, mock_entry, **KDO)
    assert err.value.translation_key == "create_not_allowed"
    assert hass.states.get("binary_sensor.fireops_einsatzanlage_erlaubt").state == (
        STATE_OFF
    )
    assert (
        hass.states.get("binary_sensor.fireops_berechtigung_operation_create") is None
    )


async def test_token_without_option_is_not_allowed(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, create_entry
) -> None:
    """Token vorhanden, aber Häkchen aus: abgelehnt."""
    create_entry.add_to_hass(hass)
    hass.config_entries.async_update_entry(
        create_entry, options={"allow_create": False}
    )
    mock_api(aioclient_mock)
    await hass.config_entries.async_setup(create_entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    with pytest.raises(ServiceValidationError):
        await create(hass, create_entry, **KDO)


async def test_wrong_combination_rejected_locally(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, create_entry
) -> None:
    """Unterart passt nicht zur Einsatzart -> Fehler vor dem Senden."""
    mock_api(aioclient_mock)
    await setup_entry(hass, create_entry)
    with pytest.raises(ServiceValidationError) as err:
        await create(hass, create_entry, **{**KDO, "sub_tycod": "BMA1-BR"})
    assert err.value.translation_key == "invalid_sub_tycod"


@pytest.mark.parametrize(
    "missing", ["tycod", "publish", "full_chain", "send_notification"]
)
async def test_required_fields_have_no_default(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    create_entry,
    missing: str,
) -> None:
    """Fehlt ein Pflichtfeld, wird nichts gesendet."""
    mock_api(aioclient_mock)
    await setup_entry(hass, create_entry)
    data = {k: v for k, v in KDO.items() if k != missing}
    with pytest.raises(vol.Invalid):
        await create(hass, create_entry, **data)


async def test_simulate_sends_nothing(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, create_entry
) -> None:
    """Trockenlauf: fertige Anfrage zurück, kein POST."""
    mock_api(aioclient_mock)
    await setup_entry(hass, create_entry)
    result = await create(hass, create_entry, **KDO, simulate=True)
    assert result["simulated"] is True
    assert result["request"]["notification_groups"] == ["kommando"]
    assert result["request"]["notify_by_type"] is False
    assert "caller_name" not in result["request"]


async def test_admin_only(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    create_entry,
    hass_read_only_user: MockUser,
) -> None:
    """Benutzer ohne Admin-Rechte dürfen die Aktion nicht aufrufen."""
    mock_api(aioclient_mock)
    await setup_entry(hass, create_entry)
    with pytest.raises(Unauthorized):
        await create(hass, create_entry, Context(user_id=hass_read_only_user.id), **KDO)


async def test_setup_and_reload_never_send(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, create_entry
) -> None:
    """Einrichten und Neuladen mit erlaubter Einsatzanlage senden nichts."""
    mock_api(aioclient_mock)
    await setup_entry(hass, create_entry)
    assert await hass.config_entries.async_reload(create_entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert hass.states.get("binary_sensor.fireops_einsatzanlage_erlaubt").state == (
        STATE_ON
    )
    assert posts(aioclient_mock) == []


# ----------------------------------------------------------------------
# Anlegen
# ----------------------------------------------------------------------


@pytest.mark.allow_create
async def test_create_success(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, create_entry
) -> None:
    """Richtiger Token, genau die angegebenen Felder, Antwort, Ereignis."""
    mock_api(aioclient_mock)
    aioclient_mock.post(CREATE_URL, status=201, json=CREATED)
    await setup_entry(hass, create_entry)
    events = async_capture_events(hass, "fireops_operation_created")

    result = await create(hass, create_entry, **KDO)
    assert result == {
        "id": 4271,
        "num_1": "M1",
        "simulated": False,
        "confirmed_after_error": False,
    }
    (call,) = posts(aioclient_mock)
    assert call[3]["Authorization"] == f"Bearer {CREATE_TOKEN}"
    assert call[2] == {**KDO, "notification_groups": ["kommando"]}
    await hass.async_block_till_done()
    assert len(events) == 1
    assert events[0].data["num_1"] == "M1"
    assert "caller_name" not in events[0].data
    assert (
        hass.states.get("binary_sensor.fireops_berechtigung_operation_create").state
        == STATE_ON
    )
    assert hass.states.get("sensor.fireops_einsatzanlage_status").state == "ok"


@pytest.mark.allow_create
async def test_duplicate_blocked_different_allowed(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    create_entry,
    freezer: FrozenDateTimeFactory,
) -> None:
    """Identisch innerhalb 60 s gesperrt; KDO -> Alle sofort möglich."""
    mock_api(aioclient_mock)
    aioclient_mock.post(CREATE_URL, status=201, json=CREATED)
    await setup_entry(hass, create_entry)

    await create(hass, create_entry, **KDO)
    with pytest.raises(ServiceValidationError) as err:
        await create(hass, create_entry, **KDO)
    assert err.value.translation_key == "duplicate_blocked"
    await create(hass, create_entry, **{**KDO, "notification_groups": ["einsatze"]})
    assert len(posts(aioclient_mock)) == 2

    freezer.tick(timedelta(seconds=61))
    await create(hass, create_entry, **KDO)
    assert len(posts(aioclient_mock)) == 3


@pytest.mark.allow_create
async def test_validation_error_from_api(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, create_entry
) -> None:
    """422: Meldung der API, kein zweiter Versuch."""
    mock_api(aioclient_mock)
    aioclient_mock.post(
        CREATE_URL, status=422, json={"message": "The tycod field is required."}
    )
    await setup_entry(hass, create_entry)
    with pytest.raises(ServiceValidationError) as err:
        await create(hass, create_entry, **KDO)
    assert err.value.translation_key == "create_rejected"
    assert len(posts(aioclient_mock)) == 1


@pytest.mark.allow_create
@pytest.mark.parametrize(
    ("retry_after", "expected_posts"), [("5", 2), ("120", 1), (None, 1)]
)
async def test_rate_limit_retries_once_at_most(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    create_entry,
    no_sleep,
    retry_after: str | None,
    expected_posts: int,
) -> None:
    """429 (nichts angelegt): höchstens ein zweiter Versuch, nur bis 60 s."""
    mock_api(aioclient_mock)
    headers = {"Retry-After": retry_after} if retry_after else {}
    aioclient_mock.post(CREATE_URL, status=429, json={}, headers=headers)
    await setup_entry(hass, create_entry)
    with pytest.raises(HomeAssistantError) as err:
        await create(hass, create_entry, **KDO)
    assert err.value.translation_key == "create_rate_limited"
    assert len(posts(aioclient_mock)) == expected_posts
    if retry_after == "5":
        no_sleep.assert_any_await(6)


@pytest.mark.allow_create
@pytest.mark.parametrize(
    ("overrides", "confirmed"),
    [
        ({}, True),
        # Fremder Einsatz gleicher Art, aber anderer Alarmtext/Alarmstufe
        ({"event_alarmtext": "Anderer Alarm"}, False),
        ({"alarm_lev": 2}, False),
        # Zu alt (vor dem Senden angelegt)
        ({"created_at": "2026-12-18T10:50:00+01:00"}, False),
    ],
)
async def test_timeout_never_resends_but_confirms(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    create_entry,
    freezer: FrozenDateTimeFactory,
    overrides: dict[str, Any],
    confirmed: bool,
) -> None:
    """Zeitüberschreitung: kein zweiter POST; nur ein passender Einsatz bestätigt."""
    freezer.move_to("2026-12-18 10:00:00+00:00")
    mock_api(aioclient_mock)
    aioclient_mock.post(CREATE_URL, exc=TimeoutError())
    await setup_entry(hass, create_entry)

    aioclient_mock._mocks = [
        m for m in aioclient_mock._mocks if str(m.url) != ACTIVE_URL
    ]
    aioclient_mock.get(
        ACTIVE_URL,
        json=[
            operation(
                id=99,
                num_1="M99",
                **{
                    "tycod": "SELBST",
                    "sub_tycod": "BMT-SELBST",
                    "event_alarmtext": KDO["alarm_text"],
                    "alarm_lev": 0,
                    "created_at": "2026-12-18T11:00:01+01:00",
                    **overrides,
                },
            )
        ],
    )
    if confirmed:
        result = await create(hass, create_entry, **KDO)
        assert result["id"] == 99
        assert result["confirmed_after_error"] is True
    else:
        with pytest.raises(HomeAssistantError) as err:
            await create(hass, create_entry, **KDO)
        assert err.value.translation_key == "create_unclear"
    assert len(posts(aioclient_mock)) == 1


def test_match_with_invalid_alarm_level() -> None:
    """Unlesbare Alarmstufe beim gefundenen Einsatz: kein Treffer (im Zweifel unklar)."""
    from datetime import datetime

    from custom_components.fireops.operation_create import _matches

    started = datetime(2026, 12, 18, 10, 0, tzinfo=UTC)
    op = {
        "tycod": "PROBE",
        "sub_tycod": "SCHULUNG-PROBE",
        "alarm_lev": "x",
        "created_at": "2026-12-18T10:00:05+00:00",
    }
    payload = {"tycod": "PROBE", "sub_tycod": "SCHULUNG-PROBE", "alarm_level": 1}
    assert _matches(op, payload, started) is False
    assert _matches({**op, "created_at": None}, payload, started) is False
    assert _matches({**op, "alarm_lev": None}, payload, started) is True


@pytest.mark.allow_create
async def test_timeout_unclear_blocks_repeat(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, create_entry
) -> None:
    """Nicht gefunden: „unklar“, und ein sofortiger Wiederholversuch ist gesperrt."""
    mock_api(aioclient_mock)
    aioclient_mock.post(CREATE_URL, status=500, json={"message": "kaputt"})
    await setup_entry(hass, create_entry)
    with pytest.raises(HomeAssistantError) as err:
        await create(hass, create_entry, **KDO)
    assert err.value.translation_key == "create_unclear"
    with pytest.raises(ServiceValidationError) as err:
        await create(hass, create_entry, **KDO)
    assert err.value.translation_key == "duplicate_blocked"
    assert len(posts(aioclient_mock)) == 1


@pytest.mark.allow_create
@pytest.mark.parametrize(
    ("status", "body", "key"),
    [
        (401, {"message": "Unauthenticated."}, "create_token_rejected"),
        (403, {"message": "This action is unauthorized."}, "create_permission_missing"),
    ],
)
async def test_token_problems_create_issue_not_reauth(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    create_entry,
    status: int,
    body: dict,
    key: str,
) -> None:
    """Abgelehnter Anlage-Token: Fehler + Reparatur-Hinweis, kein Reauth des Eintrags."""
    mock_api(aioclient_mock)
    aioclient_mock.post(CREATE_URL, status=status, json=body)
    await setup_entry(hass, create_entry)
    with pytest.raises(HomeAssistantError) as err:
        await create(hass, create_entry, **KDO)
    assert err.value.translation_key == key
    assert ir.async_get(hass).async_get_issue(DOMAIN, f"{create_entry.entry_id}_{key}")
    assert not hass.config_entries.flow.async_progress()
    assert len(posts(aioclient_mock)) == 1


# ----------------------------------------------------------------------
# Beenden
# ----------------------------------------------------------------------


@pytest.mark.allow_create
async def test_close_active_and_by_id(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    create_entry,
    freezer: FrozenDateTimeFactory,
) -> None:
    """Ohne id: aktiver Einsatz; mit id: genau dieser; free_time als Ortszeit."""
    freezer.move_to("2026-12-18 10:00:00+00:00")
    await hass.config.async_set_time_zone("Europe/Vienna")
    mock_api(aioclient_mock)
    closed = {"success": True, "id": 7, "num_1": "M7", "free_time": "x"}
    aioclient_mock.post(CLOSE_URL, json=closed)
    aioclient_mock.post(f"{CLOSE_URL}/7", json=closed)
    await setup_entry(hass, create_entry)
    events = async_capture_events(hass, "fireops_operation_closed")

    result = await hass.services.async_call(
        DOMAIN,
        "close_operation",
        {"config_entry_id": create_entry.entry_id},
        blocking=True,
        return_response=True,
    )
    assert result["num_1"] == "M7"
    await hass.services.async_call(
        DOMAIN,
        "close_operation",
        {
            "config_entry_id": create_entry.entry_id,
            "id": 7,
            "free_time": "2026-12-18 11:05:00",
        },
        blocking=True,
    )
    assert posts(aioclient_mock, CLOSE_URL)[0][2] is None
    assert posts(aioclient_mock, f"{CLOSE_URL}/7")[0][2] == {
        "free_time": "2026-12-18 11:05:00"
    }
    await hass.async_block_till_done()
    assert len(events) == 2


@pytest.mark.allow_create
async def test_close_errors(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    create_entry,
    freezer: FrozenDateTimeFactory,
) -> None:
    """404 = kein aktiver Einsatz; Ende zu weit in der Zukunft = lokal abgelehnt."""
    freezer.move_to("2026-12-18 10:00:00+00:00")
    mock_api(aioclient_mock)
    aioclient_mock.post(CLOSE_URL, status=404, json={"message": "none"})
    await setup_entry(hass, create_entry)
    with pytest.raises(ServiceValidationError) as err:
        await hass.services.async_call(
            DOMAIN,
            "close_operation",
            {"config_entry_id": create_entry.entry_id},
            blocking=True,
        )
    assert err.value.translation_key == "close_not_found"
    with pytest.raises(ServiceValidationError) as err:
        await hass.services.async_call(
            DOMAIN,
            "close_operation",
            {
                "config_entry_id": create_entry.entry_id,
                "free_time": "2026-12-18 12:00:00+00:00",
            },
            blocking=True,
        )
    assert err.value.translation_key == "free_time_future"
    assert len(posts(aioclient_mock, CLOSE_URL)) == 1


# ----------------------------------------------------------------------
# Einrichtung und Optionen
# ----------------------------------------------------------------------


async def test_setup_with_create_token(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """Häkchen -> zweiter Schritt; 403 beim Lesen ist für den Anlage-Token ok."""
    aioclient_mock.get(
        ACTIVE_URL,
        json=[],
    )
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": "user"}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_API_TOKEN: TOKEN, "allow_create": True}
    )
    assert result["step_id"] == "create_token"

    aioclient_mock.clear_requests()
    aioclient_mock.get(ACTIVE_URL, status=401, json={"message": "Unauthenticated."})
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"create_token": "9|wrong"}
    )
    assert result["errors"] == {"create_token": "invalid_auth"}

    aioclient_mock.clear_requests()
    aioclient_mock.get(
        ACTIVE_URL, status=403, json={"message": "This action is unauthorized."}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"create_token": f" {CREATE_TOKEN} "}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"] == {CONF_API_TOKEN: TOKEN, "create_token": CREATE_TOKEN}
    assert result["options"] == {"allow_create": True}
    # Geprüft (und danach eingerichtet) wurde nur lesend.
    assert {c[0] for c in aioclient_mock.mock_calls} == {"GET"}


async def test_options_disable_deletes_token(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, create_entry
) -> None:
    """Ausschalten löscht den Anlage-Token; danach ist die Aktion gesperrt."""
    mock_api(aioclient_mock)
    await setup_entry(hass, create_entry)
    result = await hass.config_entries.options.async_init(create_entry.entry_id)
    assert "create_token" in result["data_schema"].schema
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            "operations_interval": 6,
            "export_interval": 6,
            "units_interval": 62,
            "user_interval": 10,
            "absence_duration": 24,
            "allow_create": False,
        },
    )
    await hass.async_block_till_done(wait_background_tasks=True)
    assert "create_token" not in create_entry.data
    assert create_entry.options["allow_create"] is False
    assert create_entry.runtime_data.creator is None


async def test_options_enable_asks_token(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, mock_entry
) -> None:
    """Einschalten in den Optionen fragt nach dem Anlage-Token."""
    mock_api(aioclient_mock)
    await setup_entry(hass, mock_entry)
    result = await hass.config_entries.options.async_init(mock_entry.entry_id)
    assert "create_token" not in result["data_schema"].schema
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            "operations_interval": 6,
            "export_interval": 6,
            "units_interval": 62,
            "user_interval": 10,
            "absence_duration": 24,
            "allow_create": True,
        },
    )
    assert result["step_id"] == "create_token"
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"create_token": CREATE_TOKEN}
    )
    await hass.async_block_till_done(wait_background_tasks=True)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert mock_entry.data["create_token"] == CREATE_TOKEN
    assert mock_entry.runtime_data.creator is not None


async def test_options_replace_token(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, create_entry
) -> None:
    """Bei aktiver Einsatzanlage lässt sich der Token austauschen."""
    mock_api(aioclient_mock)
    await setup_entry(hass, create_entry)
    result = await hass.config_entries.options.async_init(create_entry.entry_id)
    aioclient_mock.clear_requests()
    aioclient_mock.get(ACTIVE_URL, status=401, json={"message": "Unauthenticated."})
    form = {
        "operations_interval": 6,
        "export_interval": 6,
        "units_interval": 62,
        "user_interval": 10,
        "absence_duration": 24,
        "allow_create": True,
        "create_token": "9|wrong",
    }
    result = await hass.config_entries.options.async_configure(result["flow_id"], form)
    assert result["errors"] == {"create_token": "invalid_auth"}
    aioclient_mock.clear_requests()
    mock_api(aioclient_mock)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {**form, "create_token": "3|newcreatetoken"}
    )
    await hass.async_block_till_done(wait_background_tasks=True)
    assert create_entry.data["create_token"] == "3|newcreatetoken"


async def test_diagnostics_hide_create_token(
    hass: HomeAssistant,
    hass_client: ClientSessionGenerator,
    aioclient_mock: AiohttpClientMocker,
    create_entry,
) -> None:
    """Diagnose: auch der Anlage-Token ist geschwärzt."""
    mock_api(aioclient_mock)
    await setup_entry(hass, create_entry)
    result = await get_diagnostics_for_config_entry(hass, hass_client, create_entry)
    assert CREATE_TOKEN not in str(result)
    assert result["entry"]["data"]["create_token"] == "**REDACTED**"
    assert result["create"]["allowed"] is True


@pytest.mark.parametrize(
    ("status", "body", "exc", "error"),
    [
        (403, {"message": "Your account has been blocked."}, None, "account_blocked"),
        (429, {}, None, "rate_limited"),
        (500, {"message": "x"}, None, "cannot_connect"),
        (None, None, ValueError("kaputt"), "unknown"),
    ],
)
async def test_create_token_check_errors(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    status: int | None,
    body: dict | None,
    exc: Exception | None,
    error: str,
) -> None:
    """Fehler bei der Prüfung des Anlage-Tokens stehen am Feld."""
    aioclient_mock.get(ACTIVE_URL, json=[])
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": "user"}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_API_TOKEN: TOKEN, "allow_create": True}
    )
    aioclient_mock.clear_requests()
    if exc is not None:
        aioclient_mock.get(ACTIVE_URL, exc=exc)
    else:
        aioclient_mock.get(ACTIVE_URL, status=status, json=body)
    with pytest.MonkeyPatch.context() as mp:
        if exc is not None:
            mp.setattr(
                "custom_components.fireops.config_flow.FireOpsClient.async_get_active_operations",
                _raise(exc),
            )
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {"create_token": CREATE_TOKEN}
        )
    assert result["errors"] == {"create_token": error}


def _raise(exc: Exception):
    async def _fn(*_args, **_kwargs):
        raise exc

    return _fn


@pytest.mark.allow_create
async def test_unclear_when_check_fails(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, create_entry
) -> None:
    """Kann auch die Prüfung nicht lesen: „unklar“ (nie neu senden)."""
    mock_api(aioclient_mock)
    aioclient_mock.post(CREATE_URL, exc=TimeoutError())
    await setup_entry(hass, create_entry)
    aioclient_mock._mocks = [
        m for m in aioclient_mock._mocks if str(m.url) != ACTIVE_URL
    ]
    aioclient_mock.get(ACTIVE_URL, status=500, json={"message": "x"})
    with pytest.raises(HomeAssistantError) as err:
        await create(hass, create_entry, **KDO)
    assert err.value.translation_key == "create_unclear"
    assert len(posts(aioclient_mock)) == 1


@pytest.mark.allow_create
async def test_create_account_blocked(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, create_entry
) -> None:
    """Gesperrtes Konto: klare Meldung, kein zweiter Versuch."""
    mock_api(aioclient_mock)
    aioclient_mock.post(
        CREATE_URL, status=403, json={"message": "Your account has been blocked."}
    )
    await setup_entry(hass, create_entry)
    with pytest.raises(HomeAssistantError) as err:
        await create(hass, create_entry, **KDO)
    assert err.value.translation_key == "account_blocked"
    assert len(posts(aioclient_mock)) == 1


async def _close(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    await hass.services.async_call(
        DOMAIN, "close_operation", {"config_entry_id": entry.entry_id}, blocking=True
    )


@pytest.mark.allow_create
@pytest.mark.parametrize(
    ("status", "body", "headers", "key", "expected_posts"),
    [
        (429, {}, {"Retry-After": "3"}, "create_rate_limited", 2),
        (429, {}, {}, "create_rate_limited", 1),
        (422, {"message": "free_time invalid"}, {}, "create_rejected", 1),
        (500, {"message": "x"}, {}, "cannot_connect", 1),
        (401, {"message": "Unauthenticated."}, {}, "create_token_rejected", 1),
    ],
)
async def test_close_error_cases(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    create_entry,
    status: int,
    body: dict,
    headers: dict,
    key: str,
    expected_posts: int,
) -> None:
    """Beenden: 429 höchstens einmal wiederholt, andere Fehler verständlich."""
    mock_api(aioclient_mock)
    aioclient_mock.post(CLOSE_URL, status=status, json=body, headers=headers)
    await setup_entry(hass, create_entry)
    with pytest.raises(HomeAssistantError) as err:
        await _close(hass, create_entry)
    assert err.value.translation_key == key
    assert len(posts(aioclient_mock, CLOSE_URL)) == expected_posts


async def test_logbook_descriptions(hass: HomeAssistant) -> None:
    """Logbuch-Texte für Anlage und Beendigung."""
    from homeassistant.core import Event

    from custom_components.fireops import logbook

    described: dict[str, Any] = {}
    logbook.async_describe_events(
        hass, lambda _domain, event, fn: described.__setitem__(event, fn)
    )
    created = described["fireops_operation_created"](
        Event(
            "fireops_operation_created",
            {"num_1": "M1", "tycod": "PROBE", "sub_tycod": "ÜBUNGBR-PROBE"},
        )
    )
    assert created == {
        "name": "FireOPS",
        "message": "hat Einsatz M1 angelegt (PROBE / ÜBUNGBR-PROBE)",
    }
    closed = described["fireops_operation_closed"](
        Event("fireops_operation_closed", {"num_1": "M1"})
    )
    assert closed["message"] == "hat Einsatz M1 beendet"
