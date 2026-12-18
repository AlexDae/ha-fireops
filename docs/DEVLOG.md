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

## 2026-12-17 23:00 – Version 0.2.0: Geräte, Fahrzeuge, User API

**Auftrag:**
1. Geräte besser benennen: ein Gerät „Aktiver Einsatz“; zwei gleichzeitige
   Einsätze müssen möglich sein.
2. Fahrzeuge aus der Units API als eigene Geräte.
3. User API einbauen; bei der Einrichtung muss nach einem User-API-Key
   gefragt werden.
4. Bei „Unauthenticated“ darf nicht endlos weiter probiert werden.

**Vorab geprüft:** Home Assistant des Besitzers läuft mit Version
**2026.12.2** (über HA-MCP, nur lesend). Die Testumgebung nutzt 2026.2.3.
Mindestversion daher auf 2026.2.0 angehoben (gebraucht wird u. a.
`UpdateFailed(retry_after=…)`).

**Entscheidungen:**

| Entscheidung | Warum |
|---|---|
| „Aktiver Einsatz“ mit 2 festen Plätzen statt ein Gerät je Einsatz | Entitäts-IDs bleiben stabil, Automationen greifen immer; je Einsatz ein neues Gerät würde die Registry füllen und IDs ständig ändern |
| Platz 1 = zuletzt alarmiert, Platz 2 = davor; alle im Attribut `operations` | Der neue Einsatz ist der relevanteste; nichts geht verloren, auch bei 3+ |
| je Platz: Art, Ort, Alarmstufe, Alarmierung | häufig gebrauchte Felder als eigene Entitäten fürs Dashboard; Rest in Attributen |
| Gerätename über `translation_key` | Deutsch/Englisch je nach HA-Sprache |
| unique_ids `operation_active`, `active_operations`, `current_operation` (→ Platz 1) behalten | bestehende Installationen behalten ihre Entitäts-IDs; altes Gerät „FireOPS“ wird entfernt |
| Ein Gerät je Einheit, Kennung `unid` | Fahrzeuge sind dauerhafte Dinge; `unid` ist die stabile ELS-Kennung |
| Fahrzeug: Status (Code), letzte Änderung, Position, ggf. Florianstation | Status als Code ist für Automationen robust (Spec nennt nicht alle Codes, daher kein Enum); Klartext im Attribut |
| Fahrzeuge alle 65 s | API-Limit 1/Minute; 5 s Puffer gegen 429 |
| Fehlt nur `unit:read`: Fahrzeuge einmal überspringen, kein Reauth | Der Token taugt weiter für Einsätze; ständiges 403 wäre sinnlos |
| User-API-Token als **Schritt 2**, leer lassen erlaubt | Wird immer abgefragt (Auftrag), aber nicht jeder braucht die Abwesenheit |
| Zwei getrennte Tokens | Operations-Daten idealerweise von eigenem Account (Rate Limit), Abwesenheit gehört zum persönlichen Account |
| Abwesenheit: Binärsensor, 4 Zeit-Sensoren, „Abwesend bis“, Button, 2 Aktionen | Anzeigen, schnell setzen (Datum/Uhrzeit), schnell beenden (Button), voll steuerbar aus Automationen (Aktionen mit Beginn) |
| Schreibende Anfragen nie automatisch wiederholen | Eine Abwesenheit soll nicht doppelt gesetzt werden; Fehler wird dem Benutzer gezeigt |
| 422 beim Setzen → Meldung der API anzeigen | Die API prüft Zeiträume selbst (Vergangenheit, > 1 Monat, Start nach Ende) |
| Reauth prüft jeden Token einmal und fragt nur abgelehnte ab | HA sagt nicht, welcher Coordinator den Fehler auslöste |
| „Neu konfigurieren“ | User-API-Token nachtragen/entfernen ohne Neueinrichtung |

**„Nicht endlos probieren“ – Umsetzung:**
- Client: 401/403 werden nie wiederholt; 429 höchstens einmal und nur bei
  GET mit `Retry-After` ≤ 10 s.
- Coordinator: Bei Anmeldefehler `update_interval = None` + 
  `ConfigEntryAuthFailed`. Grund für das Abschalten des Intervalls: HA plant
  nach einer Auth-Ablehnung zwar keine Abfrage mehr ein, tut es aber wieder,
  sobald sich danach eine Entität als Zuhörer anmeldet (z. B. beim Laden der
  Plattformen). Im HA-Quelltext (`update_coordinator.py`) nachgesehen.
- Start mit abgelehntem Operations-Token: Eintrag bleibt „Einrichtung
  fehlgeschlagen“, HA wiederholt das bei Auth-Fehlern nicht.
- Bei 429 übernimmt der Coordinator `Retry-After` als Abstand zur nächsten
  Abfrage.

**Tests:** 39 Tests, alle bestanden. Neu u. a. `tests/test_no_endless_retry.py`:
ein simulierter Tag (in 10-Minuten-Schritten, 144 fällige Abfragen je Coordinator) mit abgelehntem Token ergibt je
Endpunkt höchstens eine abgelehnte Anfrage plus die einmalige Prüfung im
Reauth-Dialog. Bei abgelehntem User-Token laufen die Einsätze weiter.

Beim ersten Lauf zwei Fehler, beide in den Tests selbst: eine
Fixture-Hilfsfunktion übergab ein Feld doppelt, und ein Test spulte die Zeit
nicht weit genug für das simulierte `Retry-After` vor.

**Dokumentation:** README (Geräte, Tokens, Einrichtung, Intervalle,
Verhalten bei abgelehntem Token, Aktionen, Datenschutz), ARCHITEKTUR
(Geräte, Fehlerbehandlung, „nicht endlos“, Reauth), ENTWICKLUNG
(Testübersicht), CHANGELOG 0.2.0.

**GitHub:** Push von 0.2.0, Workflow komplett grün (secrets, hassfest, tests).
hassfest akzeptiert damit Geräte-Übersetzungen, Aktionen (`services.yaml`)
und die neuen Plattformen.

## 2026-12-17 23:30 – Version 0.3.0: Schalter für die Abwesenheit

**Auftrag:** Statt Button „Abwesenheit beenden“ einen Schalter, der den
aktuellen Status zeigt und die Abwesenheit umschalten kann. „Abwesend bis“
bleibt.

**Umsetzung:**
- Neuer Schalter `switch.abwesenheit` (Datei `switch.py`), trägt den
  Gerätenamen. Zustand = `is_absent` aus `GET /user/absence`.
- **Ausschalten** = `DELETE /user/absence`.
- **Einschalten:** Die API braucht zwingend ein Ende (`ends_at`). Ein
  Schalter liefert keines, daher neue Option **„Dauer beim Einschalten der
  Abwesenheit“** (1–720 h, Standard 8 h). Gesendet wird nur `ends_at` =
  jetzt + Dauer, die Abwesenheit beginnt also sofort.
- Binärsensor „Abwesenheit“ entfällt (der Schalter zeigt denselben Status),
  ebenso der Button. Beide werden beim Start aus der Entity-Registry
  entfernt, damit keine „nicht verfügbaren“ Reste bleiben.

**Schutzregeln (eigene Entscheidung):**

| Fall | Verhalten | Warum |
|---|---|---|
| Einschalten, Abwesenheit läuft schon | nichts senden | sonst würde z. B. ein Urlaub auf 8 h gekürzt (API ersetzt alle offenen) |
| Ausschalten, keine Abwesenheit läuft | nichts senden | sonst würde eine nur geplante Abwesenheit gelöscht (API löscht alle offenen) |
| Ausschalten, Status unbekannt | beenden | im Zweifel tut der Benutzer, was er will |

Grenze, in der README dokumentiert: Ausschalten während einer laufenden
Abwesenheit beendet laut API auch eine zusätzlich geplante.

**Standarddauer 8 h:** ein Arbeitstag bzw. eine Schicht. Für Urlaub ist
„Abwesend bis“ oder die Aktion `fireops.set_absence` gedacht.

**Optionen-Dialog:** Das Feld für die Dauer erscheint nur, wenn ein
User-API-Token eingetragen ist.

**Tests:** 46, alle bestanden. Neu: Schalter ein mit Standard- und
eingestellter Dauer (Inhalt des POST geprüft), Schalter aus, beide
Schutzregeln, Entfernen der alten Entitäten, Optionen mit/ohne User-Token.
Ein erster Testentwurf richtete zwei Einträge nacheinander ein und bekam
dadurch Entitäts-IDs mit `_2`; in zwei getrennte Tests aufgeteilt.

## 2026-12-17 23:40 – Home-Assistant-Best-Practices recherchiert

**Auftrag:** Für die Zukunft die Home-Assistant-Best-Practices heraussuchen.

**Quellen gelesen:**
- Integration Quality Scale (Übersicht und Regelliste) auf
  developers.home-assistant.io
- Skill „ha-integration-knowledge“ aus dem Repository home-assistant/core
  (Regeln, die das Core-Team KI-Assistenten mitgibt)
- Skill „home-assistant-best-practices“ des HA-MCP-Servers (für
  Automationen, Helfer, Dashboards)

**Ergebnis:**
- `docs/HA-BEST-PRACTICES.md`: Quellen, allgemeine Regeln, alle Regeln der
  Quality Scale mit Stand dieser Integration, priorisierte offene Punkte.
- `docs/quality_scale.yaml`: derselbe Stand maschinenlesbar im Core-Format.
- `CLAUDE.md`: Pflicht, vor jeder Änderung die Best Practices zu prüfen und
  den Stand nachzuziehen.
- Testabdeckung gemessen: gesamt 95 %, Config Flow 96 %, `api.py` und
  `coordinator.py` je 89 %.

**Stand 0.3.0:** Bronze bis auf vollständige Config-Flow-Testabdeckung
erfüllt, Silber bis auf die Testabdeckung je Modul. Bei Gold fehlen u. a.
Diagnose, Reparatur-Hinweise, Umgang mit verschwundenen Einheiten,
Entity Categories. Eine Abweichung von den Core-Regeln: die Option
„Abfrage-Intervall“ (Core: kein Intervall in Optionen).

**Gleich umgesetzt (nur Doku):**
- README: Abschnitt „Entfernen“ (Bronze-Regel `docs-removal-instructions`).
- README: „Add-on“ → „App“ (in HA seit 2026.2 umbenannt, laut HA-MCP-Skill).

Code wurde bewusst nicht geändert; die offenen Punkte stehen mit
Reihenfolge in `docs/HA-BEST-PRACTICES.md`.

## 2026-12-18 00:05 – Version 0.4.0: OÖLFV, ein Token, aktueller/letzter Einsatz

**Auftrag (vom Besitzer freigegeben):**
1. OÖLFV-Export-API nutzen (mehr Infos, Fahrzeugpositionen; API ist langsam).
2. Ein einziger Token mit allen Permissions.
3. „Aktueller Einsatz“ (nur laufend) und „Letzter Einsatz“ (der davor, auch
   wenn noch offen) statt „Einsatz 1/2“.
4. Keine Attribute – jeder Wert ein eigener Sensor.
5. Schalter „Abwesenheit“: Standarddauer 24 h. (Der Besitzer meinte, die API
   erlaube ein Weglassen von `ends_at`; laut Spec ist `ends_at` Pflicht und
   `starts_at` optional – daher weiter mit Dauer.)

**Best Practices vorab geprüft** (Pflicht laut CLAUDE.md): Archiv des
Entwickler-Blogs 2026 durchgesehen. Wichtigster Fund: Seit HA **2026.12**
ist ein eigener Update-Listener zusammen mit `async_update_reload_and_abort`
ein **Fehler**. Genau das machte 0.1–0.3 → Reauth und „Neu konfigurieren“
wären beim Besitzer (HA 2026.12.2) gescheitert. Die Tests liefen auf HA
2026.2 und konnten das nicht zeigen. Besitzer sofort informiert. Behoben
mit `OptionsFlowWithReload`; ein Test stellt sicher, dass kein Listener
registriert ist. Die GitHub-Tests laufen künftig zusätzlich mit Python 3.14
gegen das aktuelle Home Assistant. Weitere Blog-Einträge (Migration,
Geräte nur noch mit einem Eintrag, altes device_tracker-API) geprüft –
siehe `docs/HA-BEST-PRACTICES.md`.

**Umsetzung:**

| Bereich | Entscheidung | Warum |
|---|---|---|
| Struktur | neues Modul `models.py` mit reiner Logik (`OperationsData`, `OperationView`) | gut testbar ohne Home Assistant |
| Taktgeber | Operations API (active + last) bestimmt aktuell/letzter | schnell; OÖLFV ergänzt nur Details |
| Zuordnung | über `num_1`, ersatzweise `eid` (als Text verglichen) | in beiden APIs vorhanden; `eid` ist in der einen Zahl, in der anderen Text |
| „Letzter Einsatz“ | Quelle `/operations/last` (letzte 20, auch beendete) | schnell und ohne OÖLFV-Permission |
| OÖLFV-Zeiten | ohne Zeitzone → `Europe/Vienna` | österreichische API, unabhängig von der HA-Zeitzone |
| Langsame API | 60 s Zeitüberschreitung, erste Abfrage als Hintergrund-Aufgabe | Einrichtung und Alarmierung warten nie darauf |
| Fahrzeuge | OÖLFV-Units bevorzugt, sonst `/operations/units` | Positionen nur aus der OÖLFV (Aussage Besitzer) |
| Fahrzeugzeiten | aus `units` des neuesten offenen OÖLFV-Einsatzes | dort stehen alarmiert/ausgerückt/am Einsatzort |
| Einsatzort | `geo_location`, Zustand = Entfernung in km | Karte + Entfernung ohne Template |
| Permissions | 403 → Teil aus, `update_interval = None`, Reparatur-Hinweis | genau ein Versuch, Benutzer weiß, was fehlt |
| Ein Token | Migration v1 → v2 verwirft den zweiten Token | einfacher; optionale Teile werden erkannt |
| Sensoren | Entity Descriptions; selten Gebrauchtes deaktiviert, Kennungen „Diagnose“ | keine Attribute, trotzdem übersichtlich |
| Verschwundene Fahrzeuge | `async_remove_config_entry_device` erlaubt Löschen, nur wenn nicht mehr geliefert | Quality-Scale-Regel `stale-devices` (teilweise) |
| Aufräumen | alte Entitäten/Geräte aus 0.1–0.3 werden beim Start entfernt | keine „nicht verfügbaren“ Reste |
| Fehler | alle Coordinator-Fehler übersetzt | Regel `exception-translations` |

**Tests:** 81, alle bestanden. Abdeckung gesamt 99 %, jedes Modul ≥ 97 %,
Config Flow 100 %. Neu: `test_models.py`, `test_api.py`. Erster Lauf:
alles grün bis auf einen Test, der auch Fremd-Entitäten (zone.home) auf
Attribute prüfte – auf eigene Entitäten eingeschränkt. Beim Abdecken der
API-Zweige fiel auf, dass `response.reason` beim Test-Mock fehlt – jetzt
über `getattr` robust.

**Bekannte Grenze:** Die Zuordnung Operations ↔ OÖLFV ist nur mit
Beispieldaten aus der Spec getestet. Echte Daten lagen nicht vor.

## 2026-12-18 00:25 – Test gegen aktuelles Home Assistant schlägt an

- Erster CI-Lauf von 0.4.0: hassfest, secrets und Tests mit Python 3.13
  (HA 2026.2) grün; **Tests mit Python 3.14 (HA 2026.10.4) rot**.
- Ursache: `device_registry.async_get_device` ist seit HA 2026.10 veraltet
  (Gerätekennungen sind nicht mehr eintragsübergreifend eindeutig) und
  funktioniert ab **2027.8** nicht mehr. Die Integration nutzte es beim
  Aufräumen alter Geräte, die Tests beim Prüfen von Geräten.
- Die Nachfolger (`async_get_device_by_identifier` …) gibt es in HA 2026.2
  noch nicht. Lösung, die in beiden Versionen funktioniert: Geräte über
  `dr.async_entries_for_config_entry(...)` suchen und die Kennung
  vergleichen. In den Tests eine Hilfsfunktion `device_by_identifier`.
- Damit hat sich die neue CI-Prüfung gegen aktuelles HA sofort bezahlt
  gemacht. Eintrag in `docs/HA-BEST-PRACTICES.md` ergänzt.
- Außerdem: Die gewonnenen Informationen (Projekt, API-Eigenheiten,
  Entscheidungen, Best Practices, Arbeitsregeln, Umgebung) auf Wunsch des
  Besitzers im AI-Memory gespeichert – ohne Tokens.

## 2026-12-18 00:40 – 0.4.1: „Too many requests“ bei Fahrzeugen

**Meldung des Besitzers:** Mehrfach „Error fetching fireops_units data: Too
many requests … Try again in 59/35/49 seconds“.

**Analyse** (Log über HA-MCP gelesen, nur lesend):
- Die Integration wurde zwischen 00:27 und 00:32 **fünfmal neu geladen**.
  Ursache laut Log: „Reloading configuration entries because disabled_by
  changed in entity registry“ – der Besitzer hat standardmäßig deaktivierte
  Entitäten eingeschaltet; Home Assistant lädt den Eintrag dann jeweils
  neu.
- Jeder neue Fahrzeug-Coordinator fragte sofort ab. Die Fahrzeug-Endpunkte
  erlauben nur 1 Anfrage pro Minute → HTTP 429. Danach jeweils „recovered“,
  also kein Datenverlust, aber Fehlermeldungen im Log.
- Nebenbefund: Der Token hat (noch) kein `event:export`; Fahrzeuge kommen
  daher aus der Operations API, Positionen und OÖLFV-Details fehlen. Der
  Reparatur-Hinweis dazu ist vorhanden.
- Einmal kam 429 ohne `Retry-After` („in ? Sekunden“).

**Behebung:**
- `UnitsMemory` in `coordinator.py`: merkt sich je Eintrag Zeitpunkt und
  Ergebnis der letzten Fahrzeug-Anfrage in `hass.data` (überlebt ein
  Neuladen, nicht aber einen HA-Neustart). Beim Start: liegt die letzte
  Anfrage weniger als 65 s zurück, werden die alten Daten übernommen und
  es wird nicht sofort gefragt; die nächste Abfrage plant der Coordinator
  nach dem regulären Intervall. Beim Löschen des Eintrags wird das
  Gedächtnis entfernt.
- Eigene Meldung „rate_limited_unknown“ ohne Sekundenangabe.
- Tests: Neuladen nach 20 s → keine neue Anfrage, Werte sichtbar, nächste
  Anfrage nach dem Intervall; Neuladen nach > 1 Minute → sofortige Anfrage.
  83 Tests grün.

## 2026-12-18 10:15 – 0.5.0: Intervall je API, 429 ohne „nicht verfügbar“, Gerät „FireOPS“

**Wunsch des Besitzers:** Abfrage-Intervall je API (User, Operations, OÖLFV)
einstellbar, begrenzt durch die Rate Limits, Standard schnellstmöglich. Bei
„Too many requests“ sollen die Entitäten nicht auf „nicht verfügbar“ gehen.
Neues Gerät „FireOPS“ mit den Datenständen je API als Zeitstempel und
weiteren Health-Infos (Anfragen usw.).

**Best Practices geprüft** (Regelseiten über contributors.home-assistant.io,
developers.home-assistant.io ist aus der Sitzung gesperrt):
- `appropriate-polling`: Intervall ist Entscheidung des Entwicklers, kein
  Feld im Config Flow → bewusste, dokumentierte Abweichung (Wunsch).
- `entity-unavailable`: „An entity that keeps showing its last value after
  the device went offline is lying.“ → Abweichung nur für HTTP 429 und nur
  bis 5 Minuten; ein Rate Limit ist kein Ausfall, und der Datenstand-Sensor
  zeigt das Alter. Verbindungs-/Serverfehler weiterhin sofort „nicht
  verfügbar“.
- `diagnostics`: Token und Koordinaten schwärzen → umgesetzt, wir geben gar
  keine Einsatzinhalte aus.
- Entwickler-Blog: heute früh (Stand 18.12.) geprüft, nichts Neues.

**Umsetzung:**
- Optionen: `operations_interval` (5–600 s, Std. 5), `export_interval`
  (5–600 s, Std. 5), `user_interval` (1–600 s, Std. 1). Werte unter dem
  Minimum werden angehoben. Fahrzeuge: Intervall der Quell-API, mind. 60 s
  (vorher fest 65 s). Migration 2.1 → 2.2: `scan_interval` →
  `operations_interval` (MINOR_VERSION 2).
- Neues Modul `tracking.py` mit `RequestTracker` je Eintrag in `hass.data`
  (übersteht Neuladen): Mindestabstand je Endpunkt (aus den Rate Limits),
  Statistik je API (Anfragen, Fehler, Rate-Limit-Treffer, Antwortzeit,
  letzter Fehler, `X-RateLimit-Limit/Remaining`), letzte Fahrzeugdaten. Das
  frühere `UnitsMemory` aus 0.4.1 ist darin aufgegangen; der Sonderfall
  „Neuladen innerhalb einer Minute“ erledigt jetzt der allgemeine
  Mindestabstand.
- Client: mit Tracker wartet er Restzeiten bis 10 s ab, sonst
  `FireOpsRateLimitError(local=True)` ohne Server-Anfrage. Der Config Flow
  nutzt den Client weiter ohne Tracker.
- Coordinators haben eine gemeinsame Basis: Grund-Intervall, `data_updated`
  (Datenstand), `_rate_limited` (letzte Daten behalten, Intervall
  vorübergehend = `Retry-After`, ohne Angabe ≥ 60 s; nach Erfolg zurück),
  `_async_refresh_finished` → Tracker benachrichtigt die Diagnose-Entitäten
  (auch bei wiederholten Fehlern, die HA nicht erneut meldet). Operations:
  429 nur auf `/last` → frische aktive Einsätze + vorige Liste.
- Gerät „FireOPS“ (Kennung `<entry_id>_service` – die alten Kennungen
  `<entry_id>` und `_operations` werden als Altlast gelöscht), alles
  Diagnose, immer verfügbar: 4 × Datenstand, je API Status/Fehler/Rate-Limit-
  Treffer/letzter Fehler (sichtbar) und Anfragen/Antwortzeit/letzte Anfrage/
  letzter Fehler am/verbleibende Anfragen/Intervall (deaktiviert, weil sie
  sich bei jeder Abfrage ändern), 4 Binärsensoren „Berechtigung …“ (Namen
  über `translation_placeholders`).
- `diagnostics.py`: Token geschwärzt, nur Zahlen/Zeitpunkte/Zustände.
- Hinweis in der Doku: Datenstand-Sensoren erzeugen viele DB-Einträge;
  Recorder-Ausschluss als Beispiel.
- Tests: neue `tests/test_health.py`, Erweiterungen in `test_api.py`,
  `test_config_flow.py`, `test_operations.py`, `test_units.py`. 102 Tests
  grün, Abdeckung 99 %, jedes Modul ≥ 96 %.
- Doku: README (Optionen, Rate-Limit-Verhalten, Gerät „FireOPS“,
  Datenschutz/Datenbank, Fehlersuche), ARCHITEKTUR, ENTWICKLUNG,
  HA-BEST-PRACTICES, quality_scale.yaml, CHANGELOG.

## 2026-12-18 10:45 – 0.5.1: Reserve bei den Abständen, Fahrzeug-Intervall, Anleitung im Dialog

**Meldung des Besitzers:** Trotz 0.5.0 weiterhin „Too many requests“. Er
vermutete ein Limit pro Token und fragte, ob drei Tokens nötig sind.

**Analyse** (Diagnose des Eintrags über HA-MCP gelesen, nur lesend, ohne
Token):
- In gut 3 Minuten: Operations 45 Anfragen / 13 × 429, OÖLFV 33 / 8,
  User 124 / 4; Fahrzeuge seit dem Start nie erfolgreich.
- Header `X-RateLimit-Limit`: Operations 1, OÖLFV 12, **User 60** (Doku: 100).
- Laut OpenAPI gelten die Limits **pro Benutzer-Account, nicht pro Token**
  und je Endpunkt. Mehrere Tokens desselben Accounts helfen also nicht.
- Ursache 1: Mindestabstand exakt auf dem Limit (5,0 s). HA plant
  Coordinator-Abfragen auf ganze Sekunden, Laufzeiten schwanken → Anfragen
  kommen minimal zu früh an.
- Ursache 2: Der Eintrag wurde gelöscht und neu angelegt; der Tracker war
  je Eintrag und damit leer → Fahrzeuge sofort 429.
- Ursache 3 (wahrscheinlich): Der Screenshot der FireOPS-Tokenseite zeigt
  weitere Tokens desselben Accounts, die laufend benutzt werden („vor 2
  Sekunden“, „vor 10 Sekunden“, „vor 1 Minute“). Da das Limit pro Account
  gilt, konkurrieren sie mit der Integration. Dem Besitzer gemeldet.

**Umsetzung:**
- Abstände mit ~10 % Reserve (5,5 s / 61 s / 1,1 s), Standard = Minimum:
  Einsätze 6 s, Einsatzdetails 6 s, Fahrzeuge 62 s, Abwesenheit 2 s.
  Gespeicherte kleinere Werte werden beim Lesen angehoben.
- Eigene Option `units_interval` (Wunsch des Besitzers: keine separate
  Einstellung gefunden).
- `Retry-After` + 1 s (Client-Retry und Coordinator); `Retry-After: 0` gilt
  jetzt als Angabe statt „keine Angabe“.
- Tracker je Token (`entry.unique_id`) statt je Eintrag; beim Löschen
  bleibt er bis zum HA-Neustart.
- Statistik: Bereich „Fahrzeuge“ (beide Fahrzeug-Endpunkte) getrennt.
- Debug-Log je Antwort mit Status, Dauer, Rate-Limit-Headern.
- Einrichtungs-, Reauth- und Neu-konfigurieren-Dialog: Schritt-für-Schritt-
  Anleitung (Pfad in FireOPS, welche Häkchen, Rolle für `event:export`,
  Hinweis auf das Limit pro Account). README-Abschnitt entsprechend.
- Tests angepasst und ergänzt (Anheben alter Werte, Neuanlegen ohne 429).
  104 Tests grün.

## 2026-12-18 11:00 – 0.5.2: „Berechtigung unit:read“ wird geprüft

**Meldung des Besitzers:** `binary_sensor.fireops_berechtigung_unit_read`
bleibt `unbekannt`, obwohl der Token `unit:read` hat.

**Ursache:** So gebaut – mit `event:export` kommen die Fahrzeuge aus der
OÖLFV, `/operations/units` wurde nie gefragt, also war `unit:read`
ungeprüft. Für den Besitzer nicht nachvollziehbar.

**Änderung:**
- `UnitsCoordinator._async_check_unit_read`: nach einer erfolgreichen
  OÖLFV-Fahrzeugabfrage einmal `/operations/units` (eigenes Limit
  1/Minute). Ergebnis im `RequestTracker` (je Token, bis HA-Neustart), daher
  auch nach Neuladen keine weitere Anfrage. Fehlschlag (429 o. Ä.) →
  frühestens nach 10 Minuten erneut. 403 → „aus“, kein Reparatur-Hinweis
  (die Berechtigung wird nicht gebraucht), Fahrzeug-Ersatzweg gesperrt.
- Tests: einmalige Prüfung auch über Neuladen, 403, 429 mit neuem Versuch.
  106 Tests grün.

## 2026-12-18 12:00 – 0.6.0: Einsatzanlage, alle Werte aktiv, Abwesenheit 10 s, gemeinsame Mitschrift

**Wunsch des Besitzers:** Einsätze anlegen können – „sehr kritisch, darf
unter keinen Umständen versehentlich auslösen“. Plan mit ihm abgestimmt:
Häkchen „Einsatzanlage erlauben“ bei Einrichtung und in den Optionen, eigener
Token, nur Aktionen (keine Entität), Felder wie in der API (keine
Umbenennung wie `only_these_groups` – auf seinen Einwand hin), keine Sperre
einzelner Einsatzarten. Dazu die vorgemerkten Punkte: Abwesenheit Standard
10 s, alle Einsatz-/Fahrzeugwerte aktiv außer SYBOS-ID, Tracker gemeinsam.

**Vorab geprüft:**
- Seine bisherigen Skripte (eingefügt, ohne Token): „Alle“, „Kommando“
  (SELBST/BMT-SELBST mit `notify_by_type: false` und eigener Gruppe),
  „Brandmelder“ (B0-BMA/BMAFW-BR, Alarmtext per Vorlage) und „Einsatz
  beenden“. Alle abgedeckt. Im Skript „Brandmelder“ stand versehentlich ein
  ganzes Skript im `data:`-Block – gemeldet. Anruferfelder werden doch
  angeboten (seine Skripte nutzen sie mit Daten der Feuerwehr).
- OpenAPI: kein Idempotenz-Schutz bei `POST /operations` → größtes Risiko
  ist das Wiederholen nach Zeitüberschreitung (Doppelalarm). Daher nie neu
  senden außer nach 429 (laut Doku wird dann nichts angelegt).
- HA-Regeln (contributors.home-assistant.io): Aktionen in `async_setup`,
  `async_register_admin_service` für sicherheitsrelevante Aktionen,
  `SupportsResponse.OPTIONAL`, Fehlerarten, nicht vor dem Werfen loggen.
- hassfest: Optionsschlüssel in Übersetzungen müssen Kleinbuchstaben-Slugs
  sein → Auswahl für `tycod`/`sub_tycod` mit `label`/`value` direkt in
  services.yaml (Labels deutsch), damit die Werte genau den API-Werten
  entsprechen. Vorab per CI auf einem Hilfszweig geprüft (grün).

**Umsetzung:**
- `operation_create.py` (`OperationCreator`), `logbook.py`, Aktionen in
  `services.py`/`services.yaml`, Client-Methoden `async_create_operation` /
  `async_close_operation` (+ `FireOpsNotFoundError` für 404).
- Config Flow: Schritt `create_token`; Prüfung des zweiten Tokens nur mit
  `GET /operations/active` (403 = gültig ohne Leserecht). Optionen:
  Häkchen, Austausch des Tokens, Ausschalten löscht den Token.
- Schutz: Lock + Sperrfrist (`CreateGuard` im Tracker, übersteht
  Neuladen), 429 höchstens ein zweiter Versuch (≤ 60 s), Timeout/5xx →
  Prüfung über aktive Einsätze → „bestätigt“ oder „unklar“ (Sperrfrist
  trotzdem gesetzt), 401/403 → Reparatur-Hinweis, kein Reauth des
  Haupteintrags.
- Gerät „FireOPS“: „Einsatzanlage erlaubt“, „Berechtigung operation:create“
  (erst nach echter Anlage bekannt), Bereich „Einsatzanlage“ in der
  Statistik. Diagnose schwärzt auch den zweiten Token.
- Tests: neue `tests/test_create_operation.py`; Schutznetz
  `no_unexpected_alarm` in `conftest.py` (jeder unerwartete
  `POST /operations…` lässt den Test scheitern – stichprobenartig geprüft).
- Vorgemerktes: Abwesenheit 10 s; `entity_registry_enabled_default=False`
  nur noch bei SYBOS-ID und den laufend wechselnden Diagnose-Werten;
  `_async_enable_former_defaults` schaltet von der Integration deaktivierte
  Entitäten beim Update ein (vom Benutzer deaktivierte bleiben aus);
  `request_tracker(hass)` ohne Schlüssel (einer für alle Einträge).
- 146 Tests grün, Abdeckung 99 %.

## 2026-12-18 13:00 – 0.6.1: Funde der Sicherheitsprüfung, Fahrzeuge aufräumen, mypy, Doku

**Anlass:** Manuelle Sicherheitsprüfung (der Workflow-Scan von Claude
Security war in dieser Sitzung nicht verfügbar) und offene Punkte der
Quality Scale. Der Besitzer hat „Abwesenheit nur für Admins“ abgelehnt
(überflüssig) und den Rest freigegeben; 7 Tage für das Entfernen gelten.

**Änderungen:**
- Einsatzanlage: `_matches` – nach Zeitüberschreitung zählt ein aktiver
  Einsatz nur bei gleicher Art, Unterart, frischem `created_at` und – soweit
  angegeben – gleichem Alarmtext (`event_alarmtext`) und gleicher
  Alarmstufe (`alarm_lev`); unlesbare Stufe = kein Treffer (im Zweifel
  „unklar“).
- `stale_units.py`: „zuletzt geliefert“ je Fahrzeug im HA-Speicher,
  Entfernen nach 7 Tagen, nie bei Fehler/leerer Liste; `async_forget_unit`
  damit ein entferntes (auch manuell gelöschtes) Fahrzeug bei Wiederkehr neu
  angelegt wird. Speicher wird beim Entfernen des Eintrags gelöscht.
- CI: Actions auf Commit-SHAs (checkout v4.4.0, setup-python v5.6.0,
  gitleaks-action v2.3.9, hassfest master vom 18.12.), SHAs per
  `git ls-remote` ermittelt (gh-API für fremde Repos in der Sitzung
  gesperrt). `requirements_test.txt` fest je Python-Version
  (phcc 0.13.316 / 0.13.375, ruff 0.17.8, mypy 2.5.0), pre-commit 4.7.0,
  Dependabot für Actions und pip (monatlich). mypy-Schritt in der CI;
  4 Typ-Unschärfen bereinigt (keine Verhaltensänderung).
- README: Schnellstart, Inhaltsübersicht, „Update“ (ohne Datenverlust),
  „Anwendungsfälle“ (Gold-Regel docs-use-cases).
- 153 Tests grün, Abdeckung 99 %.
- Nachtrag: Der erste CI-Lauf von 0.6.1 scheiterte auf Python 3.14
  (HA 2026.10.4) an mypy: Seit HA 2026.9 ersetzt Probatio voluptuous
  (Entwickler-Blog 30.09.2026); `import voluptuous` funktioniert zur
  Laufzeit weiter (Alias), aber die Typen passen nicht. mypy läuft daher nur
  gegen die Mindestversion (Python 3.13 / HA 2026.2); Tests laufen auf
  beiden. In HA-BEST-PRACTICES.md als Breaking Change vermerkt.

## 2026-12-18 15:15 – 0.7.0: Token für die Abwesenheit, Positionen, OÖLFV

**Wünsche/Meldungen des Besitzers:**
1. „OÖLFV“, nicht „ÖÖLFV“ – überall korrigieren.
2. Die device_tracker funktionieren wohl nicht.
3. Option für einen separaten Token für die User API, weil die Abwesenheit
   an den Benutzer des Tokens gebunden ist.

**Analyse:**
- Schreibweise: „ÖÖLFV“ war mein Fehler (143 Stellen). Überall in OÖLFV
  geändert (Code, Übersetzungen, Doku, auch ältere DEVLOG-Einträge). Die
  Entitäts-IDs bleiben gleich (`oolfv` in beiden Fällen).
- device_tracker (über HA-MCP gelesen): alle 4 Fahrzeuge `unknown`. Der Code
  akzeptierte Koordinaten nur als Zahl (wie in der OpenAPI). Laravel-APIs
  liefern Dezimalzahlen oft als Text → vermutete Ursache. Ohne Token konnte
  ich die echte Antwort nicht sehen; deshalb zeigt die Diagnose jetzt, wie
  viele Fahrzeuge eine Position haben und in welchem Typ die Koordinaten
  kommen. Liefert FireOPS gar keine Positionen (`null`), bleibt `unknown`
  richtig.

**Umsetzung:**
- `models.coordinate()`: Zahl oder Text (auch Komma), 0/ungültig → None;
  genutzt von device_tracker und Einsatzort.
- `CONF_USER_TOKEN` in `entry.data`: Feld bei der Einrichtung, in den
  Optionen „Eigenen Token für die Abwesenheit verwenden“ + Token (setzen,
  tauschen, ohne Token → Fehler, Häkchen weg → gelöscht). Prüfung mit
  `GET /user/absence` (403 → `missing_absence_manage`). Der
  AbsenceCoordinator nutzt dann einen eigenen Client (gleicher Tracker).
- Tests: `tests/test_user_token.py`, Koordinaten in `test_models.py` und
  `test_units.py`. 175 Tests grün, Abdeckung 99 %.
- CI: `pull-requests: read` ergänzt – gitleaks scheiterte bei Pull Requests
  (zuerst bei den Dependabot-PRs aufgefallen, „Resource not accessible by
  integration“).
