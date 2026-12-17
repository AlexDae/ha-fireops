# Architektur

Dieses Dokument erklärt, wie die Integration aufgebaut ist und warum. Es
richtet sich an alle, die den Code verstehen oder erweitern wollen.

## Überblick

```
FireOPS-API                    Home Assistant
───────────                    ─────────────────────────────────────────────
                               ┌────────────────┐
GET /operations/active  ◄───── │ FireOpsClient  │  api.py
  (alle 30 s)                  └───────┬────────┘
                                       │ Liste von Einsätzen
                               ┌───────▼────────┐
                               │ FireOpsCoord.  │  coordinator.py
                               │ (ein Request   │
                               │  pro Intervall)│
                               └───────┬────────┘
                    ┌──────────────────┼──────────────────┐
           ┌────────▼───────┐ ┌────────▼───────┐ ┌────────▼───────┐
           │ Einsatz aktiv  │ │ Aktueller      │ │ Aktive         │
           │ (binary_sensor)│ │ Einsatz        │ │ Einsätze       │
           └────────────────┘ └────────────────┘ └────────────────┘
```

## Dateien

| Datei | Aufgabe |
|---|---|
| `manifest.json` | Metadaten für Home Assistant: Domain `fireops`, Version, `config_flow: true` (Einrichtung über die Oberfläche), `iot_class: cloud_polling` |
| `const.py` | Alle Konstanten: Basis-URL, Endpunkt, Standard-Intervall, Grenzen |
| `api.py` | HTTP-Client. Kennt nur `GET /operations/active` und übersetzt HTTP-Fehler in eigene Ausnahmen |
| `coordinator.py` | Fragt die API zyklisch ab und verteilt das Ergebnis an alle Entitäten. Bestimmt den „aktuellen“ Einsatz |
| `__init__.py` | Einstiegspunkt: baut Client und Coordinator beim Start, lädt die Plattformen |
| `config_flow.py` | Einrichtungsdialog (Token), erneute Anmeldung (Reauth) und Optionen (Intervall) |
| `entity.py` | Gemeinsame Basisklasse: Gerät „FireOPS“, eindeutige IDs, übersetzte Namen |
| `binary_sensor.py` | Entität „Einsatz aktiv“ |
| `sensor.py` | Entitäten „Aktueller Einsatz“ und „Aktive Einsätze“ |
| `strings.json`, `translations/*.json` | Texte für Dialoge und Entitätsnamen (Englisch als Basis, Deutsch) |
| `icons.json` | Symbole der Entitäten (Material Design Icons) |
| `brand/icon.png`, `brand/icon@2x.png` | Symbol der Integration (256/512 px), angezeigt ab HA 2026.3 |

## Ablauf

### Einrichtung (Config Flow)

1. Benutzer gibt den Token ein, Leerzeichen am Rand werden entfernt.
2. Aus dem Token wird eine **unique_id** berechnet (erste 16 Zeichen des
   SHA-256-Hashs). So kann derselbe Token nicht zweimal eingerichtet werden,
   ohne dass der Token selbst als ID irgendwo auftaucht.
3. Ein Test-Request gegen `/operations/active` prüft den Token. Jeder
   Fehlerfall hat eine eigene, verständliche Meldung (siehe README).
4. Bei Erfolg wird der Eintrag mit Titel „FireOPS“ angelegt.

### Start eines Eintrags

1. `async_setup_entry` legt den `FireOpsClient` mit der gemeinsamen
   HTTP-Session von Home Assistant an.
2. Der Coordinator fragt **sofort** einmal ab
   (`async_config_entry_first_refresh`). Schlägt das fehl, zeigt HA den
   Eintrag als „Einrichtung wird erneut versucht“ und probiert es später
   automatisch wieder.
3. Erst danach werden die Entitäten angelegt.

### Laufender Betrieb

Der Coordinator fragt im eingestellten Intervall ab. Alle drei Entitäten
lesen nur aus dem gemeinsamen Ergebnis. Es gibt also **einen** Request pro
Intervall, egal wie viele Entitäten es gibt.

## Fehlerbehandlung

| HTTP-Antwort | Ausnahme in `api.py` | Reaktion in Home Assistant |
|---|---|---|
| 200 | – | Daten werden übernommen |
| 401 | `FireOpsAuthError` | `ConfigEntryAuthFailed` → Hinweis „Erneut authentifizieren“ |
| 403 (Permission fehlt) | `FireOpsPermissionError` | wie 401 |
| 403 (Konto gesperrt) | `FireOpsAccountBlockedError` | vorübergehender Fehler, Entitäten „nicht verfügbar“, neuer Versuch im nächsten Intervall |
| 422 | `FireOpsNoFiredepartmentError` | vorübergehender Fehler |
| 429 | `FireOpsRateLimitError` | siehe unten |
| sonst / Timeout / kein Netz | `FireOpsConnectionError` | vorübergehender Fehler |

**Gesperrtes Konto vs. fehlende Permission:** Beide liefern HTTP 403. Laut
API-Doku bleibt der Token bei einer Sperre gültig. Deshalb unterscheidet der
Client anhand der Fehlermeldung („blocked“). Eine Sperre soll keinen neuen
Token erzwingen.

**Rate Limit (429):** Die API erlaubt 1 Request alle 5 Sekunden pro Account
und schickt bei Überschreitung `Retry-After` mit. Ist die Wartezeit
höchstens 10 Sekunden, wartet der Client und versucht es **genau einmal**
erneut. Das fängt vor allem den Fall direkt nach der Einrichtung ab: Der
Config Flow hat den Token gerade geprüft, Sekunden später fragt der
Coordinator zum ersten Mal ab. Längere Wartezeiten werden nicht abgewartet,
sondern dem nächsten regulären Intervall überlassen.

## Der „aktuelle“ Einsatz

`/operations/active` kann mehrere Einsätze liefern. Als aktueller Einsatz
gilt der mit dem spätesten `firstdispatch_time`, ersatzweise `create_time`
bzw. `created_at`, bei Gleichstand die höhere `id`.

Der Zustand des Sensors ist die beste vorhandene Klartext-Bezeichnung in
dieser Reihenfolge: `sub_eng` → `typ_eng` → `event_alarmtext` → `tycod`.
Zustände sind in Home Assistant auf 255 Zeichen begrenzt, daher wird
gekürzt.

## Bewusste Entscheidungen

- **Keine URL-Abfrage bei der Einrichtung:** Die Spec kennt nur einen
  Produktivserver. Der Benutzer soll nur den Token eingeben müssen. Die URL
  steht in `const.py`.
- **Anruferdaten nie als Attribut:** Attribute werden im HA-Verlauf
  gespeichert und sind für alle HA-Benutzer sichtbar.
- **Zustand „Kein Einsatz“ als fester Text:** Freitext-Zustände (Einsatzart)
  lassen sich in Home Assistant nicht übersetzen. Für Automationen ist daher
  der Binärsensor gedacht, nicht der Text.
- **Keine externen Python-Pakete:** Nur `aiohttp`, das in Home Assistant
  ohnehin enthalten ist. Dadurch gibt es keine Installationsprobleme.
