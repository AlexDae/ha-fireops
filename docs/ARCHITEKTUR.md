# Architektur

Dieses Dokument erklärt, wie die Integration aufgebaut ist und warum. Es
richtet sich an alle, die den Code verstehen oder erweitern wollen.

## Überblick

```
FireOPS-API                          Home Assistant
───────────                          ─────────────────────────────────────────────
                    Operations-Token
GET /operations/active  ◄──────────  OperationsCoordinator (30 s) ─► Gerät „Aktiver Einsatz“
GET /operations/units   ◄──────────  UnitsCoordinator      (65 s) ─► ein Gerät je Einheit
                    User-API-Token
GET /user/absence       ◄──────────  AbsenceCoordinator    (5 min)─► Gerät „Abwesenheit“
POST/DELETE /user/absence ◄────────  Schalter, Datum/Uhrzeit, Aktionen
```

Je Token gibt es einen `FireOpsClient`. Jeder Coordinator macht pro Intervall
genau **eine** Anfrage, egal wie viele Entitäten an ihm hängen.

## Dateien

| Datei | Aufgabe |
|---|---|
| `manifest.json` | Metadaten: Domain `fireops`, Version, `config_flow: true`, `iot_class: cloud_polling` |
| `const.py` | Alle Konstanten: URLs, Endpunkte, Intervalle, Anzahl Einsatz-Plätze, Statustexte |
| `api.py` | HTTP-Client (ein Token je Instanz), übersetzt HTTP-Fehler in eigene Ausnahmen |
| `coordinator.py` | Die drei Coordinators, Sortierung der Einsätze, Fehler → HA-Fehler, Schreiben der Abwesenheit |
| `__init__.py` | Start: Clients und Coordinators anlegen, Plattformen laden, altes Gerät aus 0.1.x entfernen, Aktionen registrieren |
| `config_flow.py` | Einrichtung (2 Schritte), Reauth (je Token), Neu konfigurieren, Optionen |
| `entity.py` | Basisklassen je Gerät, Gerätenamen, dynamisches Anlegen neuer Einheiten |
| `binary_sensor.py` | Aktiver Einsatz, Florianstation besetzt |
| `switch.py` | Schalter „Abwesenheit“: Zustand = `is_absent`, ein = POST für die Dauer aus den Optionen, aus = DELETE |
| `sensor.py` | Anzahl, Einsatz-Plätze (Art, Ort, Alarmstufe, Alarmierung), Fahrzeugstatus, Abwesenheitszeiten |
| `device_tracker.py` | Position je Einheit |
| `datetime.py` | „Abwesend bis“ (setzen = POST) |
| `services.py`, `services.yaml` | Aktionen `fireops.set_absence`, `fireops.end_absence` |
| `strings.json`, `translations/*.json` | Texte für Dialoge, Geräte, Entitäten, Fehler und Aktionen (Englisch, Deutsch) |
| `icons.json` | Symbole der Entitäten und Aktionen |
| `brand/icon.png`, `brand/icon@2x.png` | Symbol der Integration (256/512 px), angezeigt ab HA 2026.3 |

## Geräte

| Gerät | Kennung | Warum so |
|---|---|---|
| Aktiver Einsatz | `<entry_id>_operations` | Ein festes Gerät mit **festen Plätzen** statt ein Gerät je Einsatz: Entitäts-IDs bleiben gleich, Automationen funktionieren immer. Ein Gerät pro Einsatz würde bei jedem Einsatz neue Entitäten erzeugen und den Gerätebestand füllen |
| je Einheit | `<entry_id>_unit_<unid>` | Fahrzeuge sind echte, dauerhafte Dinge – ein Gerät je Fahrzeug passt zu HA. `unid` ist die stabile ELS-Kennung |
| Abwesenheit | `<entry_id>_absence` | Gehört zum User-Token, nicht zur Feuerwehr |

### Einsatz-Plätze

`OPERATION_SLOTS = 2`. Die Einsätze werden nach `firstdispatch_time`
(ersatzweise `create_time`, `created_at`, dann `id`) absteigend sortiert.
Platz 1 = neuester, Platz 2 = zweitneuester. Alle Einsätze, auch ab dem
dritten, stehen im Attribut `operations` des Sensors „Anzahl“. Die Anzahl
der Plätze lässt sich über die Konstante erhöhen.

Platz 1 übernimmt die unique_id `current_operation` aus 0.1.x, „Einsatz
aktiv“ und „Anzahl“ behalten ihre unique_ids ebenfalls. Bestehende
Installationen behalten dadurch ihre Entitäts-IDs.

## Fehlerbehandlung

| HTTP | Ausnahme (`api.py`) | Reaktion |
|---|---|---|
| 200/201 | – | Daten übernehmen |
| 401 | `FireOpsAuthError` | **Polling dieses Coordinators endgültig aus**, Reauth-Dialog |
| 403 (Permission) | `FireOpsPermissionError` | wie 401 – Ausnahme Fahrzeuge (siehe unten) |
| 403 (gesperrt) | `FireOpsAccountBlockedError` | vorübergehend, nächster Versuch im Intervall |
| 422 Einsätze/Fahrzeuge | `FireOpsNoFiredepartmentError` | vorübergehend |
| 422 Abwesenheit setzen | `FireOpsUnprocessableError` | Meldung der API wird dem Benutzer gezeigt |
| 429 | `FireOpsRateLimitError` | ≤ 10 s: einmal warten und neu (nur GET); sonst nächste Abfrage erst nach `Retry-After` |
| sonst / Timeout | `FireOpsConnectionError` | vorübergehend |

### Keine endlosen Versuche bei „Unauthenticated“

Anforderung: Kommt 401, darf nicht endlos weiter probiert werden. Umsetzung
auf drei Ebenen:

1. **Client:** 401/403 werden nie wiederholt.
2. **Coordinator:** Bei einem Anmeldefehler setzt `FireOpsCoordinator._api_error`
   `update_interval = None` und wirft `ConfigEntryAuthFailed`. Home Assistant
   plant danach selbst keine Abfrage mehr; ohne Intervall bleibt es auch
   dabei, wenn sich später noch eine Entität anmeldet (sonst würde HA
   genau dann wieder eine Abfrage einplanen).
3. **Reauth:** Erst ein neuer Token lädt den Eintrag neu, mit frischen
   Coordinators.

Beim Start gilt: Lehnt FireOPS den Operations-Token ab, bleibt der Eintrag im
Zustand „Einrichtung fehlgeschlagen“ – Home Assistant versucht bei
Anmeldefehlern nicht automatisch erneut.

Nachgewiesen in `tests/test_no_endless_retry.py`: ein simulierter Tag
(in 10-Minuten-Schritten, also 144 fällige Abfragen je Coordinator) mit abgelehntem Token erzeugt höchstens eine abgelehnte
Anfrage je Endpunkt plus die eine Prüfung durch den Reauth-Dialog.

### Fahrzeuge ohne `unit:read`

Fehlt nur diese Permission, ist das kein Grund für einen neuen Token. Der
`UnitsCoordinator` schreibt einmal eine Warnung ins Log, setzt `permitted =
False` und fragt nie wieder ab. Einsätze laufen normal weiter.

### Abfragen beim Start

Nur die aktiven Einsätze entscheiden, ob der Eintrag startet. Fahrzeuge und
Abwesenheit werden danach mit `async_refresh()` geholt, ein Fehler dort
blockiert nichts. Fahrzeug-Geräte entstehen, sobald die ersten Daten da sind
(z. B. nach einem 429 direkt nach einem Neustart).

## Reauth: welcher Token?

Home Assistant sagt beim Reauth nicht, welcher Coordinator den Fehler
ausgelöst hat. Der Dialog prüft deshalb beim Öffnen jeden gespeicherten Token
genau einmal und zeigt nur die Felder der abgelehnten Tokens. Lässt sich
nichts feststellen (Netzwerkfehler), zeigt er alle.

## Bewusste Entscheidungen

- **User-API-Token optional:** Viele brauchen nur Einsätze. Abgefragt wird er
  immer (Schritt 2), leer lassen überspringt.
- **Zwei Tokens statt einem:** Die Operations-Daten sollten von einem eigenen
  Account kommen (Rate Limit pro Account), die Abwesenheit gehört aber zum
  persönlichen Account. Wer will, trägt denselben Token zweimal ein.
- **Fahrzeugstatus als Code:** `FW`, `AU`, `AE` sind in Feuerwehrkreisen
  gängig und für Automationen robust. Die Spec nennt nicht alle Codes,
  daher kein Enum; Klartext im Attribut `status_text`.
- **Anruferdaten nie als Attribut** (Datenschutz).
- **Schalter statt Binärsensor + Button (seit 0.3.0):** Ein Schalter zeigt den
  Status und schaltet ihn um. Beim Einschalten braucht die API ein Ende –
  daher eine einstellbare Dauer. Die beiden Schutzregeln (nicht kürzen, keine
  geplante löschen) verhindern, dass ein Klick im „falschen“ Zustand Daten
  ändert. Die ersetzten Entitäten werden beim Start aus der Registry entfernt.
- **Keine externen Python-Pakete:** nur `aiohttp`, das HA mitbringt.
