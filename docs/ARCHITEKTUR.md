# Architektur

Wie die Integration aufgebaut ist und warum. Für alle, die den Code
verstehen oder erweitern wollen.

## Überblick

```
FireOPS                                   Home Assistant
───────                                   ─────────────────────────────────────────────
                         ein Token
/operations/active ┐                      ┌► Aktueller Einsatz ┐
/operations/last   ┘──► OperationsCoordinator (30 s, Auslöser)  ├─ OperationView
/ooelfv/export/events ► ExportEventsCoordinator (30 s, langsam) ┤  (Zusammenführung
                                          └► Letzter Einsatz   ┘   über num_1/eid)
/ooelfv/export/units  ┐
/operations/units     ┘► UnitsCoordinator (65 s) ─► ein Gerät je Fahrzeug
/user/absence ◄──────► AbsenceCoordinator (5 min) ─► Abwesenheit (Schalter, Datum, Aktionen)
```

Alle Abfragen nutzen **einen** `FireOpsClient` mit **einem** Token. Jeder
Coordinator macht pro Intervall genau eine Abfrage (Operations: zwei
Endpunkte), egal wie viele Entitäten an ihm hängen.

## Dateien

| Datei | Aufgabe |
|---|---|
| `manifest.json` | Metadaten: Domain `fireops`, Version, `config_flow`, `cloud_polling` |
| `const.py` | Konstanten: URLs, Endpunkte, Permissions, Intervalle, Zeitüberschreitungen |
| `api.py` | HTTP-Client, übersetzt HTTP-Fehler in eigene Ausnahmen; ÖÖLFV mit 60 s Zeitüberschreitung |
| `models.py` | Reine Logik ohne HA-Abhängigkeiten: welcher Einsatz aktuell/letzter ist, Zuordnung zur ÖÖLFV, alle Werte (`OperationView`), Fahrzeughilfen |
| `coordinator.py` | Die vier Coordinators, Berechtigungen, Reparatur-Hinweise, Fehlerübersetzung, Schreiben der Abwesenheit |
| `__init__.py` | Start, Migration (v1→v2), Aufräumen alter Entitäten/Geräte, Löschen verschwundener Fahrzeuge |
| `config_flow.py` | Einrichtung (ein Token), Reauth, Neu konfigurieren, Optionen (`OptionsFlowWithReload`) |
| `entity.py` | Basisklassen je Geräteart, Hören auf mehrere Coordinators, dynamische Fahrzeug-Entitäten |
| `sensor.py` | Alle Sensoren über Entity Descriptions (ein Eintrag = ein Sensor) |
| `binary_sensor.py` | Aktueller Einsatz, Übung, Offen, Florianstation |
| `geo_location.py` | Einsatzort auf der Karte (Zustand = Entfernung in km) |
| `device_tracker.py` | Fahrzeugposition |
| `switch.py`, `datetime.py`, `services.py` | Abwesenheit |
| `strings.json`, `translations/*.json` | Texte (Englisch, Deutsch): Dialoge, Geräte, Entitäten, Fehler, Reparatur-Hinweise, Aktionen |
| `icons.json` | Symbole |
| `brand/` | Symbol der Integration |

## Aktueller und letzter Einsatz

`OperationsData` (in `models.py`) hält `active` und `last`:

- **current** = in `active` der mit der spätesten Alarmierungszeit
  (`firstdispatch_time`, ersatzweise `create_time`, `created_at`, dann `id`).
- **previous** = aus `active` ∪ `last` (doppelte nach `id` entfernt) ohne
  `current` der neueste – egal ob offen oder beendet.
- **offen** = in `active` enthalten.

Die Operations API ist der **Taktgeber**: Sie ist schnell und entscheidet,
was „aktuell“ ist. Die ÖÖLFV-Daten ergänzen nur Details. Dadurch kommt eine
Alarmierung so schnell an wie bisher, auch wenn die ÖÖLFV-API langsam ist.

`OperationView` vereint beide Quellen. Jede Eigenschaft nimmt zuerst den
Wert der Operations API und fällt auf die ÖÖLFV zurück (oder umgekehrt, wo
die ÖÖLFV genauer ist, z. B. Straße + Hausnummer).

### Zeiten der ÖÖLFV-API

Die ÖÖLFV-API liefert Zeiten ohne Zeitzone (`2026-07-18 19:20:00`). Sie
werden als `Europe/Vienna` gelesen – unabhängig von der Zeitzone des
Home Assistant.

## Fahrzeuge

`UnitsCoordinator` fragt **ÖÖLFV-Units** ab (mit Position, SYBOS-ID). Fehlt
`event:export`, schaltet er einmalig auf `/operations/units` um und fragt
die ÖÖLFV nie wieder. Fehlen beide Permissions, werden Fahrzeuge abgeschaltet.

Die Einsatzzeiten eines Fahrzeugs (alarmiert, ausgerückt, am Einsatzort …)
stehen in der ÖÖLFV-Einsatzliste (`units` je Einsatz). Gesucht wird im
neuesten offenen Einsatz, in dem das Fahrzeug vorkommt.

**Neuladen innerhalb einer Minute:** Home Assistant lädt einen Eintrag u. a.
jedes Mal neu, wenn man eine deaktivierte Entität einschaltet. Weil die
Fahrzeug-Endpunkte nur 1 Anfrage pro Minute erlauben, merkt sich
`UnitsMemory` (in `hass.data`, bis zum HA-Neustart) Zeitpunkt und Daten der
letzten Fahrzeug-Anfrage. Ein neuer Coordinator übernimmt dann die alten
Daten und fragt erst nach Ablauf des Intervalls.

Geräte entstehen dynamisch (`async_track_units`), sobald ein Fahrzeug
auftaucht. Verschwundene Fahrzeuge bleiben „nicht verfügbar“ und dürfen
über `async_remove_config_entry_device` gelöscht werden; noch gelieferte
nicht.

## Berechtigungen und Reparatur-Hinweise

| Permission | fehlt → |
|---|---|
| `operation:read` | Einrichtung scheitert bzw. Reauth (Pflicht) |
| `event:export` | ÖÖLFV aus, Fahrzeuge aus der Operations API, Hinweis `missing_event_export` |
| `unit:read` (und kein `event:export`) | Fahrzeuge aus, Hinweis `missing_unit_read` |
| `absence:manage` | Gerät „Abwesenheit“ wird nicht angelegt, Hinweis `missing_absence_manage` |

Erkannt wird an HTTP 403 (ohne „blocked“ in der Meldung). Der betroffene
Coordinator setzt `update_interval = None` – genau ein Versuch, keine
Wiederholung. Beim nächsten Start (Neu laden) werden die Hinweise gelöscht
und neu geprüft.

## Fehlerbehandlung

| HTTP | Ausnahme | Reaktion |
|---|---|---|
| 200/201 | – | Daten übernehmen |
| 401 | `FireOpsAuthError` | **Polling dieses Coordinators aus**, Reauth |
| 403 Pflicht-Permission | `FireOpsPermissionError` | wie 401 |
| 403 optionale Permission | `FireOpsPermissionError` | Teil aus, Reparatur-Hinweis |
| 403 gesperrt | `FireOpsAccountBlockedError` | vorübergehend |
| 422 Einsätze/Fahrzeuge | `FireOpsNoFiredepartmentError` | vorübergehend |
| 422 Abwesenheit setzen | `FireOpsUnprocessableError` | Meldung der API anzeigen |
| 429 | `FireOpsRateLimitError` | ≤ 10 s: einmal warten und neu (nur GET); sonst nächste Abfrage erst nach `Retry-After` |
| sonst / Timeout | `FireOpsConnectionError` | vorübergehend |

Alle Meldungen sind übersetzt (`exceptions` in `strings.json`).

### Keine endlosen Versuche bei „Unauthenticated“

1. **Client:** 401/403 werden nie wiederholt.
2. **Coordinator:** Bei Anmeldefehler `update_interval = None` +
   `ConfigEntryAuthFailed`. HA plant danach keine Abfrage mehr – auch nicht,
   wenn sich später noch eine Entität anmeldet.
3. **Reauth:** Erst ein neuer Token lädt den Eintrag mit frischen
   Coordinators neu.

Nachweis: `tests/test_no_endless_retry.py`.

## Start-Ablauf

1. Reparatur-Hinweise des Eintrags löschen (werden neu geprüft).
2. Einsätze abfragen – **blockierend**, entscheidet über Erfolg.
3. Abwesenheit abfragen (schnell) – ohne Permission kein Gerät.
4. Plattformen laden.
5. ÖÖLFV-Einsätze und Fahrzeuge als **Hintergrund-Aufgaben** – die
   Einrichtung wartet nicht auf die langsame API.

## Updates von älteren Versionen

- **Migration v1 → v2** (`async_migrate_entry`): zweiter Token aus 0.2/0.3
  wird verworfen.
- **Aufräumen** (`_async_remove_legacy`): Entitäten und Geräte früherer
  Versionen („FireOPS“, „Aktiver Einsatz“, Plätze 1/2, Binärsensor und
  Button der Abwesenheit) werden entfernt.

## Bewusste Entscheidungen

- **Kein Update-Listener.** Seit HA 2026.12 ist ein eigener Listener zusammen
  mit `async_update_reload_and_abort` im Config Flow verboten. Optionen laden
  über `OptionsFlowWithReload` neu.
- **Keine Attribute.** Jeder Wert ist eine Entität (Wunsch des Besitzers,
  passt zu den HA-Regeln). Selten gebrauchte sind standardmäßig deaktiviert,
  technische unter „Diagnose“.
- **Einsatzort als `geo_location`:** erscheint auf der Karte, Zustand ist
  die Entfernung – ohne eigene Rechnung in Automationen.
- **Einsatzzeiten am Fahrzeug, nicht am Einsatz:** ein Fahrzeug hat je
  Einsatz genau eine Zeitreihe, ein Einsatz hat viele Fahrzeuge.
- **Anruferdaten nie als Entität** (Datenschutz).
- **Keine externen Python-Pakete:** nur `aiohttp`, das HA mitbringt.
