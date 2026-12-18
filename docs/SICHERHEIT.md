# Sicherheit: Keine Geheimnisse im Code

Grundregel: In diesem Repository stehen **nie** echte Passwörter, API-Keys
oder Tokens. Der FireOPS-Token wird nur im Einrichtungsdialog von Home
Assistant eingegeben und von Home Assistant selbst gespeichert
(`/config/.storage/core.config_entries`), nicht in diesem Code.

## Bis zu drei Tokens (seit 0.6.0/0.7.0)

| Token | Permissions | Wofür |
|---|---|---|
| normaler Token | `operation:read`, optional `unit:read`, `event:export`, `absence:manage` | alles Lesende und die Abwesenheit |
| Token für die Abwesenheit (optional, seit 0.7.0) | `absence:manage` | Abwesenheit des Token-Benutzers, wenn der normale Token einem anderen Konto gehört |
| Token der Einsatzanlage (optional) | **nur** `operation:create` | Einsätze anlegen und beenden |

Die Zusatz-Tokens liegen nur, wenn gesetzt, in Home Assistant
(`entry.data["user_token"]`, `entry.data["create_token"]`); Ausschalten in
den Optionen löscht sie. In der Diagnose-Datei sind alle geschwärzt. So kann der normale Token keine
Alarmierung auslösen, und die Einsatzanlage lässt sich in FireOPS unabhängig
sperren (Token löschen).

## Die Schutzschichten

| Schicht | Wo | Was sie tut |
|---|---|---|
| **1. Design** | Code | Die Integration hat keinen Ort für Tokens im Code. Die Tokens kommen zur Laufzeit aus dem Config Entry |
| **2. `.gitignore`** | lokal | Typische Geheimnis-Dateien (`secrets.yaml`, `.env`, `*.key`, `*.pem`, `*.token`, `.storage/` …) werden von Git ignoriert |
| **3. pre-commit-Hooks** | lokal, vor jedem Commit | Blockieren den Commit bei Fund (Details unten) |
| **4. GitHub Actions** | bei jedem Push | Job `secrets`: gitleaks über die **gesamte Historie** plus dieselben Hooks. Ein Fund macht den Workflow rot. Alle Actions sind auf Commit-SHAs gepinnt (Schutz vor veränderten Tags), Updates kommen über Dependabot als Pull Request |
| **5. Regeln** | `CLAUDE.md` | Verbindliche Regeln für KI-Assistenten und Mitwirkende |

### Was die Hooks erkennen

- **detect-secrets**: allgemeine Muster (AWS-, GitHub-, Slack-Keys, private
  Schlüssel, Passwörter in Zuweisungen, Strings mit hoher Zufälligkeit usw.)
- **FireOPS-Token**: das Sanctum-Format `<zahl>|<40 Zeichen>`
- **Bearer-Header** mit fest eingetragenem Wert
- **Dateinamen** wie `secrets.yaml`, `.env`, `*.key`, `*.pem`, `*.token`

Die Datei `.secrets.baseline` ist die Ausgangsliste von detect-secrets. Sie
ist leer – es gibt also keine akzeptierten Ausnahmen.

## Einrichtung auf deinem Rechner (einmalig)

```bash
pip install pre-commit
pre-commit install
```

Ab dann prüft jeder `git commit` automatisch. Alle Dateien manuell prüfen:

```bash
pre-commit run --all-files
```

## Wenn doch ein Geheimnis eingecheckt wurde

Ein Geheimnis, das einmal auf GitHub war, gilt als **kompromittiert** –
auch in einem privaten Repository und auch nach dem Löschen.

1. **Sofort widerrufen:** In FireOPS unter Profil → API Tokens den Token
   löschen und einen neuen anlegen. Bei anderen Keys/Passwörtern beim
   jeweiligen Anbieter ändern.
2. Neuen Token in Home Assistant eintragen (Geräte & Dienste → FireOPS →
   „Erneut authentifizieren“ bzw. Eintrag neu einrichten; den Token der
   Einsatzanlage unter **Konfigurieren**).
3. Erst danach die Datei bereinigen und den Vorfall in `docs/DEVLOG.md`
   festhalten (ohne den Wert selbst).

Ein Umschreiben der Git-Historie ist optional und ersetzt Schritt 1 nicht.

## Grenzen

- Die lokalen Hooks schützen nur Rechner, auf denen `pre-commit install`
  ausgeführt wurde. Dafür gibt es den Job auf GitHub als zweite Sperre.
- Der GitHub-Job **verhindert den Push nicht**, er meldet ihn sofort
  (roter Workflow, Mail von GitHub). Der Token muss dann widerrufen werden.
- Kein Scanner erkennt alles. Die Regel in `CLAUDE.md` bleibt die
  wichtigste Schicht.
