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

## 2026-12-17 22:35 – Schutz vor Geheimnissen im Code

**Auftrag:** Sicherstellen, dass nie Passwörter, Keys oder API-Tokens des
Besitzers in diesem Code auftauchen.

**1. Bestandsaufnahme:** Jede Dateiversion aus der gesamten Git-Historie
(32 Blobs) mit detect-secrets 1.5.0 gescannt, zusätzlich die komplette
Historie (`git log -p --all`) nach Token-, Bearer-, Passwort- und
GitHub-Key-Mustern durchsucht. **Ergebnis: 0 Funde.** Der einzige Token in
den Tests ist der Platzhalter `1|testtoken`.

**2. Schutzschichten eingebaut:**

| Datei | Zweck |
|---|---|
| `.gitignore` | ignoriert `secrets.yaml`, `.storage/`, `.env*`, `*.key`, `*.pem`, `*.token` u. a. |
| `.pre-commit-config.yaml` | Hooks vor jedem Commit: detect-secrets, FireOPS-Token-Muster (`<zahl>|<40 Zeichen>`), fest eingetragener Bearer-Header, verbotene Dateinamen, ruff |
| `.secrets.baseline` | leere Ausgangsliste von detect-secrets (keine erlaubten Ausnahmen) |
| `.gitleaks.toml` | gitleaks-Standardregeln plus FireOPS-Token und Bearer-Header |
| `.github/workflows/validate.yml` | neuer Job `secrets`: gitleaks über die gesamte Historie und alle pre-commit-Hooks |
| `CLAUDE.md` | verbindliche Regeln für KI-Assistenten und Mitwirkende |
| `docs/SICHERHEIT.md` | Erklärung der Schichten, Einrichtung, Vorgehen bei einem Leck, Grenzen |

**Werkzeugwahl:** Der Versuch, das gitleaks-Programm direkt aus den
GitHub-Releases in die Arbeitsumgebung zu laden, wurde von der
Sicherheitsprüfung der Umgebung abgelehnt (fremdes Programm herunterladen
und ausführen). Lokal wird daher detect-secrets aus PyPI verwendet;
gitleaks läuft nur auf GitHub über die offizielle Action.

**3. Nachweis:** Hooks in diesem Arbeitsklon aktiviert (`pre-commit install`)
und fünf absichtlich erzeugte **Fake**-Geheimnisse (zufällig generiert, keine
echten Zugangsdaten) zu committen versucht. Alle fünf wurden blockiert, nichts
wurde committet:

| Versuch | blockiert von |
|---|---|
| FireOPS-Token als Python-String | Keine FireOPS-API-Tokens |
| `Authorization: Bearer …` | FireOPS-Token + Bearer-Header |
| `secrets.yaml` (mit `git add -f` an `.gitignore` vorbei) | Keine Dateien mit Zugangsdaten |
| `password = "…"` | detect-secrets |
| AWS-Secret-Key | detect-secrets |

`pre-commit run --all-files` auf dem aktuellen Stand: alles grün.

**4. GitHub:** Push erfolgreich, Workflow komplett grün – auch der neue Job
`secrets` (gitleaks über die gesamte Historie). Das Einschalten von
GitHubs eigenem „Secret scanning“ und „Push protection“ war aus der
Arbeitsumgebung nicht erlaubt (Repository-Einstellungen sind gesperrt) und
muss vom Besitzer selbst in den Repository-Einstellungen erfolgen.

## 2026-12-17 22:50 – Symbol und Umbenennung (0.1.1)

**Auftrag:** Ein Icon für die Integration; Integration umbenennen in
„FireOPS (unofficial)“.

**Symbol:**
- Seit Home Assistant **2026.3** dürfen Custom Integrations ihre Bilder
  selbst mitbringen, im Ordner `custom_components/<domain>/brand/`
  (Quelle: Home-Assistant-Developer-Blog vom 24.02.2026, „Custom integrations
  can now ship their own brand images“). Vorher ging das nur per Pull
  Request an das `home-assistant/brands`-Repository.
- Vom Besitzer bereitgestelltes FireOPS-Logo (900 × 900 px, quadratisch)
  verkleinert auf `brand/icon.png` (256 × 256) und `brand/icon@2x.png`
  (512 × 512), PNG mit Lanczos-Filter. Hintergrund bleibt dunkelgrau wie im
  Original, damit es in hellem und dunklem Design gleich gut lesbar ist.
- Kein separates `logo.png`: ohne Logo verwendet Home Assistant das Symbol.
- Ältere HA-Versionen ignorieren den Ordner und zeigen einen Platzhalter;
  die Mindestversion (2025.2) bleibt deshalb unverändert.

**Umbenennung:**
- `manifest.json` und `hacs.json`: `name` = „FireOPS (unofficial)“.
- Neuer Eintrag erhält den Titel „FireOPS (unofficial)“ (Konstante
  `INTEGRATION_NAME` in `const.py`).
- **Bewusst nicht geändert:** Domain `fireops` und der Gerätename „FireOPS“.
  Die Entitäts-IDs werden aus dem Gerätenamen gebildet; eine Änderung würde
  sie verlängern (`…fireops_unofficial_einsatz_aktiv`) und bestehende
  Automationen brechen.
- README: deutlicher Hinweis, dass die Integration inoffiziell ist und Name
  und Logo den Inhabern gehören.
- Version 0.1.1, CHANGELOG ergänzt. Tests angepasst: 18/18 bestanden,
  ruff grün.
