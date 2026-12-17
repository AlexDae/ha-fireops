# FireOPS (unofficial) für Home Assistant

<img src="custom_components/fireops/brand/icon.png" alt="FireOPS" width="96" align="right">

> **Inoffizielle Integration.** Sie wird nicht vom FireOPS-Team entwickelt
> oder unterstützt. Name und Logo „FireOPS“ gehören ihren Inhabern.

Eigene Home-Assistant-Integration für [FireOPS](https://einsatz.bfk-perg.at).
Sie zeigt in Home Assistant an, ob deine Feuerwehr gerade im Einsatz ist und
um welchen Einsatz es sich handelt.

> **Stand 0.1.0:** Die Integration liest ausschließlich die **aktiven Einsätze**
> (`GET /operations/active`). Sie legt keine Einsätze an, beendet keine und
> löst keine Alarmierung aus.

## Was du bekommst

Nach der Einrichtung gibt es ein Gerät **FireOPS** mit drei Entitäten (das Gerät
heißt bewusst nur „FireOPS“, damit die Entitäts-IDs kurz bleiben):

| Entität (bei deutscher HA-Sprache) | Typ | Inhalt |
|---|---|---|
| `binary_sensor.fireops_einsatz_aktiv` | Binärsensor | `an`, solange mindestens ein Einsatz aktiv ist. **Der beste Auslöser für Automationen.** |
| `sensor.fireops_aktueller_einsatz` | Sensor | Einsatzart des aktuellen Einsatzes (z. B. „Brandmeldealarm“), sonst „Kein Einsatz“. Details stehen in den Attributen. |
| `sensor.fireops_aktive_einsatze` | Sensor | Anzahl aktiver Einsätze; Attribut `operation_numbers` mit allen Einsatznummern. |

Bei englischer HA-Sprache heißen die Entitäten `…_operation_active`,
`…_current_operation` und `…_active_operations`.

**Attribute von „Aktueller Einsatz“** (direkt aus der API übernommen):
`id`, `num_1` (Einsatznummer), `eid`, `tycod`, `sub_tycod`, `typ_eng`,
`sub_eng`, `category`, `alarm_lev`, `exercise`, `event_alarmtext`,
`municipal`, `location`, `location_info`, `location_involved`, `latitude`,
`longitude`, `create_time`, `firstdispatch_time`, `firedepartment_id`,
`firedepartment_name`, `firedepartment_dispatch_time`,
`firedepartment_accepted_time`.

Laufen mehrere Einsätze gleichzeitig, gilt der **zuletzt alarmierte** als
„aktueller“ Einsatz (nach `firstdispatch_time`).

## Symbol

Das Symbol liegt in `custom_components/fireops/brand/` (`icon.png` 256 px,
`icon@2x.png` 512 px). Home Assistant zeigt es ab **Version 2026.3** in der
Integrationsliste an; ältere Versionen zeigen einen Platzhalter, die
Integration funktioniert trotzdem.

## Voraussetzungen

- Home Assistant **2025.2** oder neuer
- Ein FireOPS-Benutzerkonto, dessen aktuellem Team eine Feuerwehr zugeordnet ist
- Ein persönlicher API-Token mit der Permission **`operation:read`**

### API-Token anlegen

1. In FireOPS unter **Profil → API Tokens** (`https://einsatz.bfk-perg.at/user/api-tokens`) einen neuen Token erstellen.
2. **Nur** die Permission `operation:read` auswählen. Mehr braucht die Integration nicht.
3. Den Token kopieren; er wird nur einmal angezeigt.

**Empfehlung:** Für Home Assistant einen eigenen FireOPS-Benutzer verwenden.
Das Rate Limit (1 Abfrage alle 5 Sekunden) gilt **pro Benutzer-Account**.
Teilt sich Home Assistant den Account mit anderen Skripten, bremsen sie sich
gegenseitig aus.

## Installation

### Variante A: Manuell (funktioniert mit dem privaten Repository)

1. Den Ordner `custom_components/fireops` aus diesem Repository nach
   `/config/custom_components/fireops` auf deinem Home Assistant kopieren,
   z. B. mit dem Add-on **Samba share**, **Studio Code Server** oder per SSH.
   Danach muss es `/config/custom_components/fireops/manifest.json` geben.
2. Home Assistant **neu starten**.

### Variante B: HACS

HACS kann nur **öffentliche** GitHub-Repositories einbinden. Solange dieses
Repository privat ist, bitte Variante A verwenden. Ist es öffentlich:

1. HACS → Menü (⋮) → **Benutzerdefinierte Repositories**
2. URL dieses Repositories eintragen, Typ **Integration**
3. „FireOPS (unofficial)“ installieren und Home Assistant neu starten

## Einrichtung

1. **Einstellungen → Geräte & Dienste → Integration hinzufügen**
2. Nach **FireOPS (unofficial)** suchen
3. API-Token einfügen → **Absenden**

Der Token wird dabei sofort geprüft. Mögliche Meldungen:

| Meldung | Bedeutung / Lösung |
|---|---|
| Der Token ist ungültig | Token falsch kopiert oder in FireOPS gelöscht |
| Dem Token fehlt die Permission operation:read | Neuen Token mit `operation:read` anlegen |
| Benutzerkonto ist gesperrt | Administrator kontaktieren; der Token funktioniert nach dem Entsperren wieder |
| Keine Feuerwehr zugeordnet | Im FireOPS-Team des Benutzers fehlt die Feuerwehr |
| Zu viele Anfragen | Ein paar Sekunden warten und erneut absenden |
| Keine Verbindung | Internet/DNS von Home Assistant prüfen |

### Optionen

Unter **Geräte & Dienste → FireOPS → Konfigurieren** lässt sich das
**Abfrage-Intervall** einstellen (Standard 30 s, erlaubt 10–600 s).

Kürzer ist nicht immer besser: Die API erlaubt höchstens eine Abfrage alle
5 Sekunden pro Account. Bei Überschreitung werden die Entitäten für ein
Intervall „nicht verfügbar“.

### Token läuft ab oder wird gelöscht

Meldet die API, dass der Token ungültig ist oder die Permission fehlt, zeigt
Home Assistant unter **Einstellungen** den Hinweis **„Erneut
authentifizieren“**. Dort einfach einen neuen Token einfügen; Entitäten und
Automationen bleiben erhalten.

## Beispiel-Automation

```yaml
alias: Einsatz – Flurlicht an
triggers:
  - trigger: state
    entity_id: binary_sensor.fireops_einsatz_aktiv
    from: "off"
    to: "on"
actions:
  - action: light.turn_on
    target:
      entity_id: light.flur
  - action: notify.notify
    data:
      title: "Einsatz: {{ states('sensor.fireops_aktueller_einsatz') }}"
      message: >-
        {{ state_attr('sensor.fireops_aktueller_einsatz', 'municipal') }}
        {{ state_attr('sensor.fireops_aktueller_einsatz', 'location') }}
mode: single
```

`from: "off"` sorgt dafür, dass die Automation nicht auslöst, wenn der Sensor
nach einem Neustart oder einer kurzen Störung von „nicht verfügbar“ auf „an“
wechselt.

## Datenschutz

- **Anruferdaten** (`caller_*`) liefert die API nur mit der Permission
  `event:view-personal-details`. Die Integration speichert sie **nie** als
  Attribut, auch wenn der Token diese Permission hat, denn Attribute landen
  im Verlauf der HA-Datenbank und sind für alle HA-Benutzer sichtbar.
- Einsatzort und Alarmtext werden dagegen gespeichert (Attribute
  `location`, `location_info`, `location_involved`, `event_alarmtext`).
  Wenn das nicht gewünscht ist, die Entität
  `sensor.fireops_aktueller_einsatz` in der
  [Recorder-Konfiguration](https://www.home-assistant.io/integrations/recorder/)
  ausschließen.
- Der Token wird nur in der Home-Assistant-Konfiguration gespeichert und nur
  an `einsatz.bfk-perg.at` gesendet.

## Sicherheit

In diesem Repository stehen **nie** echte Tokens oder Passwörter. Dein Token
wird nur im Einrichtungsdialog eingegeben und von Home Assistant gespeichert.
Mehrere automatische Sperren (pre-commit-Hooks, Prüfung auf GitHub) verhindern,
dass versehentlich etwas eingecheckt wird – Details in
[docs/SICHERHEIT.md](docs/SICHERHEIT.md).

## Fehlersuche

Ausführliches Logging aktivieren (Einstellungen → Geräte & Dienste → FireOPS →
⋮ → **Debug-Protokollierung aktivieren**) oder in `configuration.yaml`:

```yaml
logger:
  logs:
    custom_components.fireops: debug
```

## Weitere Dokumentation

- [Architektur und Ablauf](docs/ARCHITEKTUR.md): wie die Integration intern funktioniert
- [Entwicklung und Tests](docs/ENTWICKLUNG.md): Tests lokal ausführen
- [Entwicklungs-Log](docs/DEVLOG.md): was wann warum gemacht wurde
- [Sicherheit](docs/SICHERHEIT.md): warum hier nie Tokens oder Passwörter stehen und wie das erzwungen wird
- [Changelog](CHANGELOG.md)
