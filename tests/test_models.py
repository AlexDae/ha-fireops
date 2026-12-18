"""Reine Logik: welcher Einsatz ist „aktuell“, welcher „letzter“, Zuordnung."""

from __future__ import annotations

from homeassistant.core import HomeAssistant
import pytest

from custom_components.fireops.models import (
    OperationsData,
    OperationView,
    export_time,
    flatten,
    match_export_event,
    unit_display_name,
    unit_event_entry,
)

from .conftest import export_event, operation


def op(num: str, hour: int, op_id: int, **kw) -> dict:
    return operation(
        id=op_id,
        num_1=num,
        firstdispatch_time=f"2024-06-15T{hour:02d}:00:00+02:00",
        **kw,
    )


def test_nothing_at_all() -> None:
    data = OperationsData(active=[], last=[])
    assert data.current is None
    assert data.previous is None


def test_no_active_previous_is_last_ended() -> None:
    """Kein Einsatz läuft: aktuell leer, letzter = zuletzt alarmierter."""
    data = OperationsData(active=[], last=[op("A", 9, 1), op("B", 11, 2)])
    assert data.current is None
    assert data.previous["num_1"] == "B"
    assert not data.is_open(data.previous)


def test_one_active_previous_is_one_before() -> None:
    running = op("C", 12, 3)
    data = OperationsData(
        active=[running], last=[running, op("B", 11, 2), op("A", 9, 1)]
    )
    assert data.current["num_1"] == "C"
    assert data.previous["num_1"] == "B"


def test_two_active_previous_is_older_open() -> None:
    """Zwei laufen: letzter = der ältere, noch offene."""
    new, old = op("N", 12, 5), op("O", 10, 4)
    data = OperationsData(active=[old, new], last=[new, old, op("X", 8, 1)])
    assert data.current["num_1"] == "N"
    assert data.previous["num_1"] == "O"
    assert data.is_open(data.previous)


def test_newer_of_two_ended() -> None:
    """Der neuere endet: aktuell = älterer offener, letzter = gerade beendeter."""
    old = op("O", 10, 4)
    ended_new = op("N", 12, 5, firedepartment_free_time="2024-06-15T13:00:00+02:00")
    data = OperationsData(active=[old], last=[old, ended_new])
    assert data.current["num_1"] == "O"
    assert data.previous["num_1"] == "N"
    assert not data.is_open(data.previous)


def test_match_by_number_then_eid() -> None:
    events = [export_event(num_1="X", eid=1), export_event(num_1="Y", eid=9926)]
    assert match_export_event(operation(num_1="Y"), events)["eid"] == 9926
    assert match_export_event(operation(num_1="Z", eid="9926"), events)["num_1"] == "Y"
    assert match_export_event(operation(num_1="Z", eid="0"), events) is None


def test_flatten_variants() -> None:
    assert flatten([{"unit": [{"a": 1}, {"a": 2}]}], "unit") == [{"a": 1}, {"a": 2}]
    assert flatten([{"unit": {"a": 1}}], "unit") == [{"a": 1}]
    assert flatten([{"a": 1}], "unit") == [{"a": 1}]
    assert flatten(None, "unit") == []


def test_export_time_is_vienna(hass: HomeAssistant) -> None:
    """OÖLFV-Zeiten ohne Zone gelten als österreichische Zeit (Sommer: UTC+2)."""
    assert export_time("2024-06-15 12:30:00").isoformat() == "2024-06-15T12:30:00+02:00"
    assert export_time("") is None


def test_view_values() -> None:
    view = OperationView(
        op=operation(),
        export=export_event(),
        is_open=True,
        unit_names={"4230401": "TANK"},
    )
    assert view.type == "Brandmeldealarm"
    assert view.address == "Musterstraße 3"
    assert view.units_text == "TANK, Nachbarort"
    assert view.siren_program == "FEUER"
    assert view.last_action == "Rettung nachalarmieren – OFFEN"
    assert view.open_actions == 1
    assert view.ended is None
    assert view.duration_minutes is None


def test_view_without_export() -> None:
    view = OperationView(op=operation(), export=None, is_open=True)
    assert view.address == "Musterstraße 3"  # aus der Operations API
    assert view.talk_group is None
    assert view.unit_count is None
    assert view.open_actions is None


def test_unit_helpers() -> None:
    assert unit_display_name({"callname": "TANK", "unid_long": "TLF"}) == "TANK"
    assert unit_display_name({"callname": None, "unid_long": "TLF"}) == "TLF"
    assert unit_display_name({"s_name": "Ort", "unityp": "KDOF"}) == "Ort KDOF"
    entry = unit_event_entry("4230401", [export_event()])
    assert entry["enroute_time"] == "2024-06-15 12:35:00"
    assert (
        unit_event_entry("4230401", [export_event(free_time="2024-06-15 14:00:00")])
        is None
    )


def test_edge_cases() -> None:
    """Fehlende oder ungewöhnliche Werte führen nie zu Fehlern."""
    from custom_components.fireops.models import (
        operation_sort_key,
        parse_datetime,
        unit_key,
    )

    assert parse_datetime("kein datum") is None
    assert flatten({"unit": [{"a": 1}]}, "unit") == [{"a": 1}]
    assert flatten(["x", {"unit": [{"a": 1}]}], "unit") == [{"a": 1}]
    assert flatten("x", "unit") == []
    assert operation_sort_key({"id": "x"})[1] == 0
    assert unit_key({"id": 7}) == "id7"
    assert unit_key({}) is None
    assert unit_display_name({"unid": "123"}) == "123"
    assert unit_display_name({}) == "Einheit"

    bare = OperationView(
        op={"exercise": None, "alarm_lev": "x"},
        export={
            "exercise": "Y",
            "street": "Hauptplatz",
            "latitude": 48.1,
            "longitude": 14.1,
            "actions": [{"action": [{"action": "Nur Text", "timestamp": "x"}]}],
        },
        is_open=False,
    )
    assert bare.exercise is True
    assert bare.alarm_level is None
    assert bare.address == "Hauptplatz"
    assert bare.latitude == 48.1 and bare.longitude == 14.1
    assert bare.last_action == "Nur Text"
    assert bare.dispatched is None
    assert bare.duration_minutes is None

    empty = OperationView(op={}, export=None, is_open=False)
    assert empty.exercise is None
    assert empty.latitude is None and empty.longitude is None
    assert empty.last_action is None
    assert empty.units_text is None
    assert empty.siren_program is None


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (48.31, 48.31),
        (48, 48.0),
        ("48.31039", 48.31039),
        ("48,31", 48.31),
        (" 14.3 ", 14.3),
        ("", None),
        (None, None),
        (0, None),
        ("0", None),
        ("abc", None),
        (True, None),
        (91, None),
    ],
)
def test_coordinate(value, expected) -> None:
    """Koordinaten als Zahl oder Text; 0 und Unsinn = keine Position."""
    from custom_components.fireops.models import coordinate

    assert coordinate(value, 90) == expected
