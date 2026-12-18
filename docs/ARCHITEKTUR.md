# Architektur

Wie die Integration aufgebaut ist und warum. Für alle, die den Code
verstehen oder erweitern wollen.

## Überblick

```
FireOPS                                   Home Assistant
───────                                   ─────────────────────────────────────────────
                         ein Token
/operations/active ┐                      ┌► Aktueller Einsatz ┐
/operations/last   ┘──► OperationsCoordinator (6 s, Auslöser)   ├─ OperationView
/ooelfv/export/events ► ExportEventsCoordinator (6 s, langsam)  ┤  (Zusammenführung
                                          └► Letzter Einsatz   ┘   über num_1/eid)
/ooelfv/export/units  ┐
/operations/units     ┘► UnitsCoordinator (62 s) ─► ein Gerät je Fahrzeug
/user/absence ◄──────► AbsenceCoordinator (2 s) ─► Abwesenheit (Schalter, Datum, Aktionen)

        alle Anfragen ──► RequestTracker (Abstände, Statistik) ─► Gerät „FireOPS“
```

Alle Abfragen nutzen **einen** `FireOpsClient` mit **einem** Token – außer
der Abwesenheit, wenn ein eigener Token für die User API gesetzt ist
(`entry.data["user_token"]`, seit 0.7.0; die Abwesenheit gehört dem
Token-Benutzer), und der Einsatzanlage (eigener Token). Jeder
Coordinator macht pro Intervall genau eine Abfrage (Operations: zwei
Endpunkte), egal wie viele Entitäten an ihm hängen. Die Intervalle (in
Klammern die Standardwerte = Minimum: Rate Limit plus ~10 % Reserve) sind
je Bereich einstellbar: Einsätze, Einsatzdetails, Fahrzeuge, Abwesenheit.

## Dateien

| Datei | Aufgabe |
|---|---|
| `manifest.json` | Metadaten: Domain `fireops`, Version, `config_flow`, `cloud_polling` |
| `const.py` | Konstanten: URLs, Endpunkte, Permissions, Intervalle, Zeitüberschreitungen |
| `api.py` | HTTP-Client, übersetzt HTTP-Fehler in eigene Ausnahmen; OÖLFV mit 60 s Zeitüberschreitung |
| `models.py` | Reine Logik ohne HA-Abhängigkeiten: welcher Einsatz aktuell/letzter ist, Zuordnung zur OÖLFV, alle Werte (`OperationView`), Fahrzeughilfen |
| `coordinator.py` | Die vier Coordinators (gemeinsame Basis: Intervall, Rate-Limit-Aufschub, Datenstand), Berechtigungen, Reparatur-Hinweise, Fehlerübersetzung, Schreiben der Abwesenheit |
| `tracking.py` | `RequestTracker` (einer für alle Einträge) in `hass.data`: Mindestabstand je Endpunkt, Statistik je Bereich, letzte Fahrzeugdaten, Schutz der Einsatzanlage (Lock, Sperrfrist) – übersteht Neuladen und Neuanlegen |
| `operation_create.py` | **Einsatzanlage**: Anlegen/Beenden mit allen Schutzstufen (siehe unten) |
| `logbook.py` | Logbuch-Texte für `fireops_operation_created/closed` |
| `stale_units.py` | Verschwundene Fahrzeuge nach 7 Tagen entfernen (gespeicherter „zuletzt gesehen“-Zeitpunkt) |
| `diagnostics.py` | Diagnose-Download ohne Token und ohne Einsatzinhalte |
| `__init__.py` | Start, Migration (v1→v2, 2.1→2.2), Aufräumen alter Entitäten/Geräte, Löschen verschwundener Fahrzeuge |
| `config_flow.py` | Einrichtung (ein Token), Reauth, Neu konfigurieren, Optionen (`OptionsFlowWithReload`) |
| `entity.py` | Basisklassen je Geräteart, Hören auf mehrere Coordinators, dynamische Fahrzeug-Entitäten |
| `sensor.py` | Alle Sensoren über Entity Descriptions (ein Eintrag = ein Sensor) |
| `binary_sensor.py` | Aktueller Einsatz, Übung, Offen, Florianstation, Berechtigungen (Gerät „FireOPS“) |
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
was „aktuell“ ist. Die OÖLFV-Daten ergänzen nur Details. Dadurch kommt eine
Alarmierung so schnell an wie bisher, auch wenn die OÖLFV-API langsam ist.

`OperationView` vereint beide Quellen. Jede Eigenschaft nimmt zuerst den
Wert der Operations API und fällt auf die OÖLFV zurück (oder umgekehrt, wo
die OÖLFV genauer ist, z. B. Straße + Hausnummer).

### Zeiten der OÖLFV-API

Die OÖLFV-API liefert Zeiten ohne Zeitzone (`2026-07-18 19:20:00`). Sie
werden als `Europe/Vienna` gelesen – unabhängig von der Zeitzone des
Home Assistant.

## Fahrzeuge

`UnitsCoordinator` fragt **OÖLFV-Units** ab (mit Position, SYBOS-ID). Fehlt
`event:export`, schaltet er einmalig auf `/operations/units` um und fragt
die OÖLFV nie wieder. Fehlen beide Permissions, werden Fahrzeuge abgeschaltet.

Kommen die Fahrzeuge aus der OÖLFV, prüft er `unit:read` trotzdem **einmal**
mit `/operations/units` (für den Diagnose-Sensor „Berechtigung unit:read“).
Das Ergebnis liegt im `RequestTracker` und gilt bis zum HA-Neustart;
scheitert die Prüfung (z. B. 429), frühestens nach 10 Minuten erneut
(`UNIT_READ_RECHECK`). Ein 403 dabei erzeugt keinen Reparatur-Hinweis.

Die Einsatzzeiten eines Fahrzeugs (alarmiert, ausgerückt, am Einsatzort …)
stehen in der OÖLFV-Einsatzliste (`units` je Einsatz). Gesucht wird im
neuesten offenen Einsatz, in dem das Fahrzeug vorkommt.

**Neuladen innerhalb einer Minute:** Home Assistant lädt einen Eintrag u. a.
jedes Mal neu, wenn man eine deaktivierte Entität einschaltet. Weil die
Fahrzeug-Endpunkte nur 1 Anfrage pro Minute erlauben, merkt sich der
`RequestTracker` (in `hass.data`, bis zum HA-Neustart) die letzten
Fahrzeugdaten (`UnitsMemory`) und den Zeitpunkt jeder Anfrage. Ein neuer
Coordinator übernimmt die alten Daten; seine erste Abfrage blockt der Client
lokal (Mindestabstand), und der Coordinator plant sie für den Zeitpunkt, ab
dem sie erlaubt ist.

## Mindestabstände, Rate Limits und Gerät „FireOPS“

Es gibt seit 0.6.0 **einen** `RequestTracker` (`tracking.py`) für alle
FireOPS-Einträge, abgelegt in `hass.data`. Er überlebt Neuladen und auch
Löschen und Neuanlegen – auch mit einem neuen Token; erst ein HA-Neustart
setzt ihn zurück. Grund: Die Limits gelten laut FireOPS pro
**Benutzer-Account**, und welcher Token zu welchem Account gehört, sieht die
Integration nicht (0.5.1 war je Token: ein neuer Token löste ein 429 aus).
Nachteil nur bei mehreren Einträgen mit verschiedenen Accounts: Sie bremsen
sich gegenseitig. Andere Programme desselben Accounts kann die Integration
nicht sehen.

1. **Mindestabstand je Endpunkt** (`ENDPOINT_MIN_SPACING`, aus den Rate
   Limits plus ~10 % Reserve): Vor jeder Anfrage prüft der Client, wann derselbe Endpunkt zuletzt
   gefragt wurde. Bis 10 s Rest wartet er, sonst wirft er
   `FireOpsRateLimitError(local=True)` – ohne Server-Anfrage, ohne Eintrag in
   der Statistik.
2. **HTTP 429 vom Server oder lokale Sperre:** `FireOpsCoordinator._rate_limited`
   liefert die bisherigen Daten zurück (Entitäten bleiben verfügbar) und
   setzt `update_interval` vorübergehend auf `Retry-After` + 1 s (ohne Angabe:
   Intervall, mind. 60 s). Die nächste erfolgreiche Abfrage stellt das
   Grund-Intervall wieder her. Sind die Daten älter als `STALE_DATA_LIMIT`
   (5 min, bzw. 3 Intervalle), wird normal `UpdateFailed` geworfen → „nicht
   verfügbar“. Ohne Daten (z. B. erste Abfrage) ebenso.
   Operations: Trifft das Limit nur `/operations/last`, werden die frischen
   aktiven Einsätze mit der vorigen Liste der letzten Einsätze kombiniert.
3. **Statistik je API** (`ApiStats`): Der Client meldet jede Anfrage
   (Start, Antwortzeit, `X-RateLimit-*`-Header, Erfolg/Fehlerart). Zuordnung
   über den Pfad: Fahrzeug-Endpunkte beider APIs → Bereich „Fahrzeuge“,
   sonst Pfad-Anfang (`/operations/`, `/ooelfv/`, `/user/`). Jede Antwort
   wird zusätzlich auf Debug-Ebene geloggt (Status, Dauer,
   `X-RateLimit-Limit/-Remaining`, `Retry-After` – nie Token oder Inhalt).
4. **Benachrichtigung:** Jeder Coordinator ruft nach jeder Abfrage
   `tracker.async_notify()` (`_async_refresh_finished`). Darauf hören die
   Entitäten am Gerät „FireOPS“ (`FireOpsServiceEntity`) – auch nach
   wiederholten Fehlern, die der `DataUpdateCoordinator` seinen Zuhörern
   nicht erneut meldet.

„Datenstand …“ ist `coordinator.data_updated`: der Zeitpunkt der letzten
**echten** neuen Daten, nicht der letzten Abfrage. Bei einem Rate-Limit-
Aufschub bleibt er stehen und zeigt so, wie alt die angezeigten Werte sind.

Geräte entstehen dynamisch (`async_track_units`), sobald ein Fahrzeug
auftaucht. Verschwundene Fahrzeuge bleiben „nicht verfügbar“ und dürfen
über `async_remove_config_entry_device` gelöscht werden; noch gelieferte
nicht.

**Automatisches Entfernen** (`stale_units.py`, seit 0.6.1): Der
`StaleUnitCleaner` hört auf den Fahrzeug-Coordinator und speichert je
Fahrzeug, wann es zuletzt geliefert wurde (`homeassistant.helpers.storage`,
Datei `.storage/fireops.<entry_id>.units_seen`, nur Kennung + Zeitpunkt).
Fehlt ein Fahrzeug länger als `STALE_UNIT_AFTER` (7 Tage), wird sein Gerät
mit `async_update_device(remove_config_entry_id=…)` entfernt. Nie nach einer
fehlgeschlagenen Abfrage oder einer leeren Liste. Danach (und nach manuellem
Löschen) meldet `UnitsCoordinator.async_forget_unit` den Plattformen, das
Fahrzeug zu vergessen – kommt es wieder, wird es neu angelegt. Der Speicher
wird beim Entfernen des Eintrags gelöscht.

## Einsatzanlage (`operation_create.py`)

Optional und standardmäßig aus. Aktiv nur, wenn `entry.options["allow_create"]`
gesetzt ist **und** `entry.data["create_token"]` existiert; dann legt
`async_setup_entry` einen `OperationCreator` mit eigenem `FireOpsClient`
(Token der Einsatzanlage) an. Beim Setup wird dabei **nichts** gesendet.

```
fireops.create_operation (Admin-Aktion, Schema ohne Standardwerte für Pflichtfelder)
  └─ OperationCreator.async_create
       ├─ build_payload: Art/Unterart prüfen, nur angegebene Felder
       ├─ simulate? -> fertige Anfrage zurück, ENDE
       ├─ Lock (eine Anlage gleichzeitig) + Sperrfrist für identische Anfragen (60 s)
       ├─ POST /operations  (Token der Einsatzanlage, 30 s Timeout)
       │    ├─ 201 -> Antwort, Ereignis, Log, Refresh der Einsätze
       │    ├─ 429 -> ≤ 60 s warten, genau EIN zweiter Versuch
       │    ├─ 422 -> ServiceValidationError mit Meldung der API
       │    ├─ 401/403 -> HomeAssistantError + Reparatur-Hinweis (kein Reauth des Eintrags)
       │    └─ Timeout/Verbindung/5xx -> NIE neu senden:
       │         GET /operations/active (normaler Token): frischer Einsatz mit
       │         gleicher Art, Unterart und – soweit angegeben – gleichem
       │         Alarmtext und gleicher Alarmstufe -> Erfolg
       │         (confirmed_after_error), sonst „unklar“
       └─ Sperrfrist auch nach „unklar“ gesetzt
```

`fireops.close_operation` nutzt denselben Lock; 429 genau einmal wiederholt,
404 = kein passender Einsatz, `free_time` als Ortszeit `Y-m-d H:i:s`
(höchstens 10 min in der Zukunft).

Der Lock und die Sperrfrist liegen im `RequestTracker` (`CreateGuard`) und
überstehen damit ein Neuladen. Tests: `tests/test_create_operation.py`;
zusätzlich lässt das Fixture `no_unexpected_alarm` in `conftest.py` **jeden**
Test fehlschlagen, der ohne Markierung `allow_create` ein `POST /operations…`
sendet.

## Berechtigungen und Reparatur-Hinweise

| Permission | fehlt → |
|---|---|
| `operation:read` | Einrichtung scheitert bzw. Reauth (Pflicht) |
| `event:export` | OÖLFV aus, Fahrzeuge aus der Operations API, Hinweis `missing_event_export` |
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
| 429 | `FireOpsRateLimitError` | ≤ 10 s: einmal warten und neu (nur GET); sonst letzte Daten behalten (max. 5 min) und nächste Abfrage erst nach `Retry-After` |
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
5. OÖLFV-Einsätze und Fahrzeuge als **Hintergrund-Aufgaben** – die
   Einrichtung wartet nicht auf die langsame API.

## Updates von älteren Versionen

- **Migration v1 → v2** (`async_migrate_entry`): zweiter Token aus 0.2/0.3
  wird verworfen.
- **Migration 2.1 → 2.2** (0.5.0): Option `scan_interval` wird zu
  `operations_interval`. Ohne eigene Einstellung gelten die neuen Standards
  (schnellstmöglich).
- **Aufräumen** (`_async_remove_legacy`): Entitäten und Geräte früherer
  Versionen („FireOPS“, „Aktiver Einsatz“, Plätze 1/2, Binärsensor und
  Button der Abwesenheit) werden entfernt.

## Bewusste Entscheidungen

- **Intervall je API einstellbar** (0.5.0), obwohl HA davon abrät: Wunsch
  des Besitzers. Begrenzt durch Minimum = Rate Limit und durch den
  Mindestabstand im Client.
- **Bei 429 letzte Werte zeigen** (0.5.0), höchstens 5 Minuten: Ein Rate
  Limit ist kein Ausfall. Der Datenstand-Sensor macht das Alter sichtbar.
- **Gerät „FireOPS“ immer verfügbar:** Es beschreibt den Zustand der
  Abfragen und muss gerade dann lesbar sein, wenn sie scheitern.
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
