"""Datenmodell: Einsätze aus Operations API und OÖLFV-Export zusammenführen.

Begriffe:
- **Operations-Einsatz**: Eintrag aus `/operations/active` bzw.
  `/operations/last` (schnell, Feldnamen wie `OperationEvent`).
- **Export-Einsatz**: Eintrag aus `/ooelfv/export/events` (langsam, mehr
  Details, Feldnamen wie die OÖLFV-API, Zeiten ohne Zeitzone).

Die Operations API bestimmt, welche Einsätze es gibt und welcher „aktuell“
bzw. „letzter“ ist. Der passende Export-Einsatz liefert zusätzliche Details.
Zugeordnet wird über die Einsatznummer `num_1`, ersatzweise über `eid`.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from homeassistant.util import dt as dt_util

from .const import EXPORT_TIME_ZONE, MAX_STATE_LENGTH

_OLDEST = datetime.min.replace(tzinfo=UTC)


# ----------------------------------------------------------------------
# Hilfsfunktionen
# ----------------------------------------------------------------------


def parse_datetime(value: Any, default_tz: str | None = None) -> datetime | None:
    """Zeitstempel der API in einen Zeitpunkt mit Zeitzone umwandeln.

    Zeiten ohne Zeitzone bekommen `default_tz` (OÖLFV: Europe/Vienna),
    sonst die Zeitzone von Home Assistant.
    """
    if not isinstance(value, str) or not value.strip():
        return None
    parsed = dt_util.parse_datetime(value.strip())
    if parsed is None:
        return None
    if parsed.tzinfo is None:
        tz = dt_util.get_time_zone(default_tz) if default_tz else None
        parsed = parsed.replace(tzinfo=tz or dt_util.get_default_time_zone())
    return parsed


def export_time(value: Any) -> datetime | None:
    """Zeit aus der OÖLFV-API (ohne Zeitzone = österreichische Zeit)."""
    return parse_datetime(value, EXPORT_TIME_ZONE)


def coordinate(value: Any, limit: float) -> float | None:
    """Koordinate aus Zahl ODER Text („48.31“, „48,31“) lesen.

    Laut OpenAPI sind Koordinaten Zahlen; geliefert werden sie teils als Text
    (bis 0.6.1 führte das zu „unbekannt“ beim device_tracker). Außerhalb des
    Wertebereichs oder genau 0 (= keine Position) -> None.
    """
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, str):
        value = value.strip().replace(",", ".")
        if not value:
            return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if number == 0 or not -limit <= number <= limit:
        return None
    return number


def text(value: Any) -> str | None:
    """Nicht-leeren Text auf HA-Zustandslänge gekürzt, sonst None."""
    if isinstance(value, str) and value.strip():
        return value.strip()[:MAX_STATE_LENGTH]
    return None


def first_text(*values: Any) -> str | None:
    """Erster nicht-leerer Text."""
    for value in values:
        if (result := text(value)) is not None:
            return result
    return None


def flatten(container: Any, key: str) -> list[dict[str, Any]]:
    """OÖLFV-Verschachtelung `[{"unit": [ ... ]}]` zu einer flachen Liste."""
    result: list[dict[str, Any]] = []
    if isinstance(container, dict):
        container = [container]
    if not isinstance(container, list):
        return result
    for item in container:
        if not isinstance(item, dict):
            continue
        inner = item.get(key)
        if isinstance(inner, list):
            result.extend(x for x in inner if isinstance(x, dict))
        elif isinstance(inner, dict):
            result.append(inner)
        elif key not in item:
            # Bereits flach geliefert.
            result.append(item)
    return result


def operation_sort_key(operation: dict[str, Any]) -> tuple[datetime, int]:
    """Alarmierungszeit, ersatzweise Anlagezeit; bei Gleichstand die ID."""
    for key in ("firstdispatch_time", "create_time", "created_at"):
        if parsed := parse_datetime(operation.get(key)):
            break
    else:
        parsed = _OLDEST
    op_id = operation.get("id")
    return parsed, op_id if isinstance(op_id, int) else 0


def _identity(operation: dict[str, Any]) -> Any:
    """Schlüssel zum Entfernen von Doppelten zwischen active und last."""
    return operation.get("id") or operation.get("num_1") or id(operation)


# ----------------------------------------------------------------------
# Einsätze
# ----------------------------------------------------------------------


@dataclass(frozen=True)
class OperationsData:
    """Ergebnis von `/operations/active` + `/operations/last`."""

    active: list[dict[str, Any]] = field(default_factory=list)
    last: list[dict[str, Any]] = field(default_factory=list)

    @property
    def active_ids(self) -> set[Any]:
        """Kennungen der laufenden Einsätze."""
        return {_identity(op) for op in self.active}

    @property
    def current(self) -> dict[str, Any] | None:
        """Aktueller Einsatz: der zuletzt alarmierte LAUFENDE Einsatz."""
        if not self.active:
            return None
        return max(self.active, key=operation_sort_key)

    @property
    def previous(self) -> dict[str, Any] | None:
        """Letzter Einsatz: der neueste Einsatz vor dem aktuellen.

        Egal ob noch offen oder beendet. Läuft kein Einsatz, ist es der
        zuletzt alarmierte überhaupt.
        """
        seen: dict[Any, dict[str, Any]] = {}
        for op in [*self.active, *self.last]:
            seen.setdefault(_identity(op), op)
        current = self.current
        candidates = [
            op
            for key, op in seen.items()
            if current is None or key != _identity(current)
        ]
        if not candidates:
            return None
        return max(candidates, key=operation_sort_key)

    def is_open(self, operation: dict[str, Any]) -> bool:
        """Läuft der Einsatz noch (ist er in `/operations/active`)?"""
        return _identity(operation) in self.active_ids


def match_export_event(
    operation: dict[str, Any], export_events: list[dict[str, Any]]
) -> dict[str, Any] | None:
    """Passenden OÖLFV-Einsatz zu einem Operations-Einsatz finden."""
    num = text(operation.get("num_1"))
    eid = operation.get("eid")
    for event in export_events:
        if num is not None and text(event.get("num_1")) == num:
            return event
    if eid not in (None, ""):
        for event in export_events:
            if event.get("eid") not in (None, "") and str(event.get("eid")) == str(eid):
                return event
    return None


@dataclass(frozen=True)
class OperationView:
    """Ein Einsatz mit allen Werten für die Sensoren.

    `op` stammt aus der Operations API, `export` (falls gefunden) aus der
    OÖLFV-API. Jede Eigenschaft liefert None, wenn der Wert fehlt.
    """

    op: dict[str, Any]
    export: dict[str, Any] | None
    is_open: bool
    unit_names: dict[str, str] = field(default_factory=dict)

    def _x(self, key: str) -> Any:
        return (self.export or {}).get(key)

    # --- Art ----------------------------------------------------------
    @property
    def type(self) -> str | None:
        return first_text(
            self.op.get("typ_eng"), self._x("typ_eng"), self.op.get("tycod")
        )

    @property
    def subtype(self) -> str | None:
        return first_text(
            self.op.get("sub_eng"), self._x("sub_eng"), self.op.get("sub_tycod")
        )

    @property
    def alarm_text(self) -> str | None:
        return first_text(self.op.get("event_alarmtext"), self._x("event_alarmtext"))

    @property
    def number(self) -> str | None:
        return first_text(self.op.get("num_1"), self._x("num_1"))

    @property
    def alarm_level(self) -> int | None:
        for value in (self.op.get("alarm_lev"), self._x("alarm_lev")):
            if isinstance(value, int):
                return value
        return None

    @property
    def priority(self) -> int | None:
        value = self._x("priority")
        return value if isinstance(value, int) else None

    @property
    def category(self) -> str | None:
        return text(self.op.get("category"))

    @property
    def exercise(self) -> bool | None:
        value = self.op.get("exercise")
        if isinstance(value, bool):
            return value
        value = self._x("exercise")
        if value in ("Y", "N"):
            return value == "Y"
        return None

    # --- Ort ----------------------------------------------------------
    @property
    def municipality(self) -> str | None:
        return first_text(self.op.get("municipal"), self._x("municipal"))

    @property
    def address(self) -> str | None:
        street = text(self._x("street"))
        if street:
            number = text(self._x("st_num"))
            return f"{street} {number}" if number else street
        return first_text(self.op.get("location"), self._x("location"))

    @property
    def postal_code(self) -> str | None:
        return text(self._x("plz"))

    @property
    def location_info(self) -> str | None:
        return first_text(self.op.get("location_info"), self._x("location_info"))

    @property
    def involved(self) -> str | None:
        return first_text(
            self.op.get("location_involved"), self._x("location_involved")
        )

    @property
    def latitude(self) -> float | None:
        for value in (self.op.get("latitude"), self._x("latitude")):
            if (number := coordinate(value, 90)) is not None:
                return number
        return None

    @property
    def longitude(self) -> float | None:
        for value in (self.op.get("longitude"), self._x("longitude")):
            if (number := coordinate(value, 180)) is not None:
                return number
        return None

    @property
    def esz(self) -> str | None:
        return first_text(self._x("esz_fw_name"), self._x("esz_name"))

    # --- Funk, Einheiten, Maßnahmen -------------------------------------
    @property
    def talk_group(self) -> str | None:
        return text(self._x("talk_group"))

    @property
    def call_source(self) -> str | None:
        return text(self._x("call_sour"))

    @property
    def export_units(self) -> list[dict[str, Any]]:
        return flatten(self._x("units"), "unit")

    @property
    def unit_count(self) -> int | None:
        return len(self.export_units) if self.export is not None else None

    @property
    def units_text(self) -> str | None:
        """Alarmierte Einheiten als Text, eigene Fahrzeuge mit Rufnamen."""
        names: list[str] = []
        for unit in self.export_units:
            unid = text(unit.get("unid"))
            name = (
                (self.unit_names.get(unid) if unid else None)
                or text(unit.get("s_name"))
                or text(unit.get("unid_long"))
                or unid
            )
            if name and name not in names:
                names.append(name)
        return text(", ".join(names)) if names else None

    @property
    def siren_program(self) -> str | None:
        programs = [
            program
            for u in self.export_units
            if (program := text(u.get("sirenprogram")))
        ]
        for program in programs:
            if program.upper() != "KEIN PROGRAMM":
                return program
        return programs[0] if programs else None

    @property
    def actions(self) -> list[dict[str, Any]]:
        return flatten(self._x("actions"), "action")

    @property
    def last_action(self) -> str | None:
        actions = sorted(
            self.actions,
            key=lambda a: export_time(a.get("timestamp")) or _OLDEST,
        )
        if not actions:
            return None
        last = actions[-1]
        name = text(last.get("action"))
        status = text(last.get("status"))
        if name and status:
            return text(f"{name} – {status}")
        return name or status

    @property
    def open_actions(self) -> int | None:
        if self.export is None:
            return None
        return sum(
            1
            for a in self.actions
            if (text(a.get("status")) or "").upper() != "ERLEDIGT"
        )

    # --- Zeiten ---------------------------------------------------------
    @property
    def dispatched(self) -> datetime | None:
        return (
            parse_datetime(self.op.get("firstdispatch_time"))
            or export_time(self._x("firstdispatch_time"))
            or parse_datetime(self.op.get("create_time"))
        )

    @property
    def created(self) -> datetime | None:
        return parse_datetime(self.op.get("create_time")) or export_time(
            self._x("create_time")
        )

    @property
    def ended(self) -> datetime | None:
        if self.is_open:
            return None
        return (
            parse_datetime(self.op.get("firedepartment_free_time"))
            or parse_datetime(self.op.get("free_time"))
            or export_time(self._x("free_time"))
        )

    @property
    def duration_minutes(self) -> int | None:
        start, end = self.dispatched, self.ended
        if start is None or end is None or end < start:
            return None
        return round((end - start).total_seconds() / 60)


# ----------------------------------------------------------------------
# Fahrzeuge
# ----------------------------------------------------------------------


def unit_key(unit: dict[str, Any]) -> str | None:
    """Stabiler Schlüssel einer Einheit: `unid` (ELS-Kennung), sonst `id`."""
    if unid := text(unit.get("unid")):
        return unid
    if isinstance(unit_id := unit.get("id"), int):
        return f"id{unit_id}"
    return None


def unit_display_name(unit: dict[str, Any]) -> str:
    """Anzeigename einer Einheit: Rufname, Langname, Ort + Typ oder Kennung."""
    if name := first_text(unit.get("callname"), unit.get("unid_long")):
        return name
    parts = [text(unit.get("s_name")), text(unit.get("unityp"))]
    if name := " ".join(p for p in parts if p):
        return name
    return str(unit.get("unid") or unit.get("id") or "Einheit")


def unit_event_entry(
    unid: str, export_events: list[dict[str, Any]]
) -> dict[str, Any] | None:
    """Zeiten (alarmiert, ausgerückt …) dieser Einheit im laufenden Einsatz.

    Gesucht wird im neuesten offenen OÖLFV-Einsatz, in dem die Einheit
    vorkommt. Ist sie dort schon wieder frei, steht das in `free_time`.
    """
    open_events = [e for e in export_events if not text(e.get("free_time"))]
    open_events.sort(
        key=lambda e: export_time(e.get("firstdispatch_time")) or _OLDEST,
        reverse=True,
    )
    for event in open_events:
        for unit in flatten(event.get("units"), "unit"):
            if text(unit.get("unid")) == unid:
                return unit
    return None
