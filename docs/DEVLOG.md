# Entwicklungs-Log

Dieses Log hält fest, **was** an der Integration gemacht wurde, **warum** und mit
welchem Ergebnis. Neue Einträge kommen unten dazu (chronologisch).

Zeitangaben in Europe/Vienna.

---

## 2026-12-17 22:20 – Start, Ausgangslage

**Auftrag:** Eigene Home-Assistant-Integration für FireOPS. Erster Umfang:

- per HACS bzw. manuell installierbar
- fragt bei der Einrichtung nur nach dem API-Token
- liest ausschließlich `GET /operations/active` (aktuelle Einsätze)

**Grundlage:** OpenAPI-Specs `openapi-v1-operations.json` (v1.8.0),
`openapi-v1-user.json`, `openapi-v1-ooelfv-export.json`. Für diesen Umfang ist nur
die Operations-Spec relevant.

**Relevante Fakten aus der Spec für `GET /operations/active`:**

| Punkt | Wert |
|---|---|
| URL | `https://einsatz.bfk-perg.at/api/v1/operations/active` |
| Auth | `Authorization: Bearer <token>` |
| Token-Permission | `operation:read` |
| Rate Limit | 1 Request / 5 Sekunden **pro Benutzer-Account** |
| Antwort | JSON-Array von `OperationEvent`, leer wenn kein Einsatz |
| Fehler | 401 (Token ungültig), 403 (Permission fehlt / Konto gesperrt), 422 (Team ohne Feuerwehr), 429 (Rate Limit, mit `Retry-After`), 500 |

**Umgebung:** Die GitHub-CLI ist in der Arbeitsumgebung nicht angemeldet (Token
ungültig). Das Repository wird lokal mit Git aufgebaut und später gepusht.

## 2026-12-17 22:22 – Projektgerüst

- Ordnerstruktur nach HACS-Konvention: `custom_components/fireops/`
- `git init` mit Branch `main`
- Dieses Log unter `docs/DEVLOG.md`

## 2026-12-17 22:25 – Testumgebung

- Virtuelle Python-Umgebung mit `pytest-homeassistant-custom-component`
  installiert. Damit laufen die Tests gegen ein echtes Home Assistant
  (installierte Version: **2026.2.3**).

## 2026-12-17 22:30 – Integration geschrieben

**Dateien unter `custom_components/fireops/`:** `manifest.json`, `const.py`,
`api.py`, `coordinator.py`, `__init__.py`, `config_flow.py`, `entity.py`,
`binary_sensor.py`, `sensor.py`, `strings.json`, `translations/de.json`,
`translations/en.json`, `icons.json`.

**Entscheidungen und Begründung:**

| Entscheidung | Warum |
|---|---|
| Nur Token im Einrichtungsdialog, URL fest in `const.py` | Auftrag „fragt nach dem API key“; die Spec kennt nur einen Produktivserver |
| Token wird beim Einrichten sofort gegen `/operations/active` geprüft | Fehler (falscher Token, fehlende Permission) sieht der Benutzer direkt im Dialog statt später im Log |
| `unique_id` = SHA-256 des Tokens (16 Zeichen) | Verhindert doppelte Einrichtung desselben Tokens, ohne den Token als ID zu verwenden |
| Ein `DataUpdateCoordinator` für alle Entitäten | Ein Request pro Intervall – wichtig wegen 1 Request / 5 s pro Account |
| Standard-Intervall 30 s, einstellbar 10–600 s | Abstand zum Rate Limit, Raum für andere Clients desselben Accounts |
| Bei 429 mit `Retry-After` ≤ 10 s: einmal warten und neu versuchen | Direkt nach dem Config Flow fragt der Coordinator innerhalb von 5 s erneut – ohne Retry würde die erste Einrichtung oft scheitern |
| 401 und 403 (Permission) → Reauth-Dialog; 403 „blocked“ → vorübergehender Fehler | Laut Spec bleibt der Token bei Sperre gültig, ein neuer Token wäre die falsche Lösung |
| Drei Entitäten: „Einsatz aktiv“, „Aktueller Einsatz“, „Aktive Einsätze“ | Binärsensor als sauberer Automations-Trigger, Text + Attribute für Anzeige, Anzahl für Mehrfach-Einsätze |
| Aktueller Einsatz = spätestes `firstdispatch_time` | `/operations/active` kann mehrere Einsätze liefern |
| Anruferdaten (`caller_*`) nie als Attribut | Attribute landen im HA-Verlauf und sind für alle HA-Benutzer sichtbar (DSGVO) |
| Keine externen Python-Abhängigkeiten | `aiohttp` ist in HA enthalten, keine Installationsprobleme |
| `AddConfigEntryEntitiesCallback`, `runtime_data`, `data_updates` im Reauth | Aktuelle HA-APIs; Mindestversion daher HA **2025.2** |

## 2026-12-17 22:35 – Tests

- `tests/test_config_flow.py`: Einrichtung, sechs Fehlerfälle, doppelter
  Token, Reauth, Optionen
- `tests/test_init.py`: Entitäten ohne/mit Einsatz, Auswahl des neuesten
  Einsatzes, Bezeichnungs-Fallback, keine Anruferdaten, Setup-Retry,
  Reauth bei 401, Ablauf Einsatz → Rate Limit → kein Einsatz, Entladen
- **Ergebnis: 18 von 18 Tests bestanden** (erster Lauf).
- `ruff` mit Import-Regeln wie im HA-Core eingerichtet; nach automatischer
  Korrektur der Import-Reihenfolge und `datetime.UTC` alle Prüfungen grün,
  Tests erneut 18/18.
- Alle JSON-Dateien syntaktisch geprüft; `strings.json` und `de.json` haben
  dieselbe Struktur.

**Nicht getestet:** Ein Aufruf gegen die echte FireOPS-API (kein Token in der
Entwicklungsumgebung). Das ist der erste Schritt beim Ausprobieren auf dem
eigenen Home Assistant.

## 2026-12-17 22:40 – Dokumentation und Repository-Dateien

- `README.md`: Funktion, Token anlegen, Installation (manuell und HACS),
  Einrichtung mit Fehlermeldungen, Optionen, Beispiel-Automation,
  Datenschutz, Fehlersuche
- `docs/ARCHITEKTUR.md`: Aufbau, Ablauf, Fehlerbehandlung, Entscheidungen
- `docs/ENTWICKLUNG.md`: Tests ausführen, Code-Stil, Release
- `CHANGELOG.md`, `hacs.json` (Mindestversion 2025.2.0), `.gitignore`,
  `requirements_test.txt`, `pyproject.toml`
- `.github/workflows/validate.yml`: hassfest, ruff, pytest bei jedem Push

**Hinweis HACS:** HACS kann keine privaten Repositories einbinden. Solange
das Repository privat ist, wird die Integration manuell kopiert (siehe
README, Variante A).

## 2026-12-17 22:45 – Übergabe

- Erster Commit auf `main` erstellt.
- **Offen:** Push auf GitHub. Ein neues Repository konnte aus der
  Arbeitsumgebung nicht angelegt werden (GitHub-Anmeldung ungültig). Sobald
  ein leeres privates Repository existiert, wird `main` dorthin gepusht.
- **Offen:** `documentation` und `issue_tracker` in `manifest.json` zeigen
  noch auf einen Platzhalter (`fireops-ha/ha-fireops`) und werden auf die
  echte Repository-URL geändert, sobald sie feststeht.
- Übergeben als ZIP: komplettes Repository inklusive Git-Historie.

## 2026-12-17 22:28 – GitHub-Repository

- Privates Repository `AlexDae/ha-fireops` wurde vom Benutzer angelegt
  (aus der Arbeitsumgebung war das Anlegen nicht erlaubt).
- `manifest.json`: `documentation` und `issue_tracker` auf
  `https://github.com/AlexDae/ha-fireops` gesetzt, `codeowners` auf
  `@AlexDae`.
- Bestehende lokale Historie als Remote `origin` verbunden und `main` gepusht.
- Auf GitHub lag bereits ein „Initial commit“ mit einzeiligem README.
  Statt Force-Push wurde er per Merge übernommen; das ausführliche README
  dieses Projekts bleibt erhalten.
- GitHub-Workflow „Validate“ auf dem Push-Stand: **hassfest bestanden,
  ruff + Tests bestanden**. Damit ist auch die offizielle Home-Assistant-
  Prüfung von `manifest.json` und Übersetzungen grün.
