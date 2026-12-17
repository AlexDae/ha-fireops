# FireOPS (unofficial) für Home Assistant

<img src="custom_components/fireops/brand/icon.png" alt="FireOPS" width="96" align="right">

> **Inoffizielle Integration.** Sie wird nicht vom FireOPS-Team entwickelt
> oder unterstützt. Name und Logo „FireOPS“ gehören ihren Inhabern.

Eigene Home-Assistant-Integration für [FireOPS](https://einsatz.bfk-perg.at).
Sie zeigt in Home Assistant an:

- ob deine Feuerwehr gerade im Einsatz ist, und welche Einsätze (auch zwei gleichzeitig),
- den Status und die Position jedes Fahrzeugs,
- deine eigene Abwesenheit – und lässt dich sie setzen und beenden.

Die Integration legt **keine** Einsätze an, beendet keine und löst keine
Alarmierung aus.

## Geräte und Entitäten

Entitäts-IDs gelten für eine deutschsprachige Home-Assistant-Installation.

### Gerät „Aktiver Einsatz“

| Entität | Inhalt |
|---|---|
| `binary_sensor.aktiver_einsatz` | `an`, solange mindestens ein Einsatz läuft. **Der Auslöser für Automationen.** |
| `sensor.aktiver_einsatz_anzahl` | Anzahl laufender Einsätze. Attribut `operations` listet **alle** (Nummer, Art, Ort, Alarmstufe, Übung, Zeit), neuester zuerst |
| `sensor.aktiver_einsatz_einsatz_1` | Einsatzart des **neuesten** Einsatzes (z. B. „Brandmeldealarm“), sonst „Kein Einsatz“. Alle Details als Attribute |
| `sensor.aktiver_einsatz_einsatz_1_ort` | Adresse und Gemeinde |
| `sensor.aktiver_einsatz_einsatz_1_alarmstufe` | Alarmstufe 0–3 |
| `sensor.aktiver_einsatz_einsatz_1_alarmierung` | Zeitpunkt der ersten Alarmierung |
| `sensor.aktiver_einsatz_einsatz_2` … | dasselbe für den **zweitneuesten** Einsatz |

**Mehrere Einsätze gleichzeitig:** Platz 1 ist immer der zuletzt alarmierte
Einsatz, Platz 2 der davor. Kommt ein neuer Einsatz dazu, rückt der bisherige
auf Platz 2. Läuft nur einer, zeigt Platz 2 „Kein Einsatz“. Ab dem dritten
gleichzeitigen Einsatz stehen die weiteren im Attribut `operations` des
Sensors „Anzahl“.

**Attribute von „Einsatz 1/2“:** `id`, `num_1` (Einsatznummer), `eid`,
`tycod`, `sub_tycod`, `typ_eng`, `sub_eng`, `category`, `alarm_lev`,
`exercise`, `event_alarmtext`, `municipal`, `location`, `location_info`,
`location_involved`, `latitude`, `longitude`, `create_time`,
`firstdispatch_time`, `firedepartment_id`, `firedepartment_name`,
`firedepartment_dispatch_time`, `firedepartment_accepted_time`.

### Ein Gerät je Fahrzeug bzw. Einheit

Aus der Units API entsteht für jede Einheit ein eigenes Gerät, benannt nach
dem Rufnamen (z. B. „TANK“), ersatzweise dem Langnamen („Florian
Baumgartenberg“). Beispiel für das Fahrzeug „TANK“:

| Entität | Inhalt |
|---|---|
| `sensor.tank_status` | Statuscode, z. B. `FW` (Frei Wache), `AU` (Ausgerückt), `AE` (Am Einsatzort). Attribut `status_text` mit Klartext, außerdem Kennung, Typ, Funkgruppe und Einsatznummer |
| `sensor.tank_letzte_statusanderung` | Zeitpunkt der letzten Statusänderung |
| `device_tracker.tank_position` | GPS-Position (für die Karte) |
| `binary_sensor.<name>_florianstation_besetzt` | nur bei Einheiten mit Florianstation |

Neue Einheiten erscheinen automatisch. Einheiten, die FireOPS nicht mehr
liefert, werden „nicht verfügbar“ und können über das Gerät gelöscht werden.

### Gerät „Abwesenheit“ (nur mit User-API-Token)

| Entität | Inhalt |
|---|---|
| `switch.abwesenheit` | **Schalter**: zeigt, ob du abwesend bist, und schaltet um. **Ein** = ab sofort abwesend für die eingestellte Dauer (Standard 8 Stunden, siehe Optionen). **Aus** = Abwesenheit sofort beenden. Während einer Abwesenheit unterdrückt FireOPS laute Benachrichtigungen und lehnt Einsätze automatisch ab |
| `sensor.abwesenheit_beginn` / `_ende` | Zeitraum der aktiven Abwesenheit |
| `sensor.abwesenheit_geplant_ab` / `_geplant_bis` | eine bevorstehende, geplante Abwesenheit |
| `datetime.abwesenheit_abwesend_bis` | **Setzen** = ab sofort abwesend bis zu genau diesem Zeitpunkt |

**Verhalten des Schalters im Detail:**

- Einschalten, während schon eine Abwesenheit läuft, ändert nichts – ein
  laufender Urlaub wird also nicht versehentlich auf 8 Stunden gekürzt.
  Für ein anderes Ende „Abwesend bis“ verwenden.
- Ausschalten, wenn gerade keine Abwesenheit läuft, ändert nichts – eine
  nur **geplante** Abwesenheit bleibt erhalten.
- Ausschalten während einer laufenden Abwesenheit beendet laut API **alle**
  offenen Abwesenheiten, also auch eine zusätzlich geplante.
- Das Attribut `ends_at` zeigt das Ende der laufenden Abwesenheit,
  `turn_on_duration_hours` die eingestellte Dauer.

Dazu gibt es zwei **Aktionen** für Automationen und Skripte:

```yaml
# Abwesenheit mit Beginn und Ende (Beginn optional, max. 1 Monat im Voraus)
action: fireops.set_absence
data:
  config_entry_id: <FireOPS-Eintrag auswählen>
  starts_at: "2027-01-10 08:00:00"
  ends_at: "2027-01-17 18:00:00"

# Abwesenheit beenden
action: fireops.end_absence
data:
  config_entry_id: <FireOPS-Eintrag auswählen>
```

**Achtung:** Laut FireOPS-API **ersetzt** jede neue Abwesenheit alle noch
offenen, auch eine geplante.

## Voraussetzungen

- Home Assistant **2026.2** oder neuer (das Symbol erscheint ab 2026.3)
- Ein FireOPS-Benutzerkonto, dessen aktuellem Team eine Feuerwehr zugeordnet ist
- Persönliche API-Tokens (siehe unten)

### API-Tokens anlegen

Tokens werden in FireOPS unter **Profil → API Tokens**
(`https://einsatz.bfk-perg.at/user/api-tokens`) erstellt. Sie werden nur
einmal angezeigt.

| Token | Permissions | Pflicht? | Wofür |
|---|---|---|---|
| **Operations-API-Token** | `operation:read`, `unit:read` | ja (`unit:read` optional) | Einsätze; mit `unit:read` auch Fahrzeuge |
| **User-API-Token** | `absence:manage` | nein | eigene Abwesenheit |

Wähle je Token **nur** die genannten Permissions. Ohne `unit:read` läuft
alles außer den Fahrzeugen; die Integration fragt sie dann gar nicht erst ab.

**Empfehlung:** Für den Operations-Token einen eigenen FireOPS-Benutzer
verwenden. Die Rate Limits gelten **pro Benutzer-Account**. Der User-API-Token
muss dagegen von **dem** Benutzer stammen, dessen Abwesenheit verwaltet
werden soll. Ein Token mit allen drei Permissions darf auch in beide Felder.

## Installation

### Variante A: Manuell (funktioniert mit dem privaten Repository)

1. Den Ordner `custom_components/fireops` aus diesem Repository nach
   `/config/custom_components/fireops` auf deinem Home Assistant kopieren,
   z. B. mit der App **Samba share**, **Studio Code Server** oder per SSH.
   Danach muss es `/config/custom_components/fireops/manifest.json` geben.
2. Home Assistant **neu starten**.

### Variante B: HACS

HACS kann nur **öffentliche** GitHub-Repositories einbinden. Solange dieses
Repository privat ist, bitte Variante A verwenden. Ist es öffentlich:

1. HACS → Menü (⋮) → **Benutzerdefinierte Repositories**
2. URL dieses Repositories eintragen, Typ **Integration**
3. „FireOPS (unofficial)“ installieren und Home Assistant neu starten

## Entfernen

1. **Einstellungen → Geräte & Dienste → FireOPS (unofficial) → ⋮ → Löschen.**
   Damit verschwinden alle Geräte und Entitäten; die gespeicherten Tokens
   werden aus Home Assistant gelöscht.
2. Optional die Tokens in FireOPS unter **Profil → API Tokens** löschen.
3. Bei manueller Installation den Ordner `/config/custom_components/fireops`
   löschen und Home Assistant neu starten. Bei HACS dort „Entfernen“ wählen.

## Einrichtung

1. **Einstellungen → Geräte & Dienste → Integration hinzufügen**
2. Nach **FireOPS (unofficial)** suchen
3. **Schritt 1:** Operations-API-Token einfügen → **Absenden**
4. **Schritt 2:** User-API-Token einfügen – oder leer lassen, wenn du die
   Abwesenheit nicht brauchst → **Absenden**

Jeder Token wird sofort mit **einer** Anfrage geprüft. Mögliche Meldungen:

| Meldung | Bedeutung / Lösung |
|---|---|
| Der Token ist ungültig | Token falsch kopiert oder in FireOPS gelöscht |
| Dem Token fehlt die Permission … | Neuen Token mit der genannten Permission anlegen |
| Benutzerkonto ist gesperrt | Administrator kontaktieren; der Token funktioniert nach dem Entsperren wieder |
| Keine Feuerwehr zugeordnet | Im FireOPS-Team des Benutzers fehlt die Feuerwehr |
| Zu viele Anfragen | Ein paar Sekunden warten und erneut absenden |
| Keine Verbindung | Internet/DNS von Home Assistant prüfen |

### Tokens später ändern

**Geräte & Dienste → FireOPS → ⋮ → Neu konfigurieren:** Operations- oder
User-API-Token austauschen, einen User-API-Token nachtragen oder ihn
entfernen. Leere Felder behalten den gespeicherten Token.

### Optionen

**Geräte & Dienste → FireOPS → Konfigurieren:**

- **Abfrage-Intervall** der Einsätze (Standard 30 s, erlaubt 10–600 s)
- **Dauer beim Einschalten der Abwesenheit** (nur mit User-API-Token;
  Standard 8 Stunden, erlaubt 1–720 Stunden = 30 Tage)

Die anderen Intervalle sind fest, passend zu den Rate Limits der API:

| Daten | Intervall | API-Limit |
|---|---|---|
| Aktive Einsätze | 30 s (einstellbar) | 1 Anfrage / 5 s |
| Fahrzeuge | 65 s | 1 Anfrage / Minute |
| Abwesenheit | 5 min, sofort nach eigenen Änderungen | 100 / Minute |

Meldet die API „Zu viele Anfragen“, wartet die Integration so lange, wie die
API es verlangt (`Retry-After`), und fragt erst dann wieder.

### Wenn ein Token abgelehnt wird

Sobald FireOPS einen Token ablehnt (ungültig, gelöscht oder Permission
entzogen), **stellt die Integration alle automatischen Anfragen mit diesem
Token ein** – es wird nicht endlos weiter probiert. Home Assistant zeigt
unter **Einstellungen** den Hinweis **„Erneut authentifizieren“**. Der
Dialog erkennt, welcher der beiden Tokens betroffen ist, und fragt nur diesen
ab. Danach läuft alles wieder; Entitäten und Automationen bleiben erhalten.

Wird nur der User-API-Token abgelehnt, laufen Einsätze und Fahrzeuge
normal weiter.

## Beispiel-Automation

```yaml
alias: Einsatz – Flurlicht an
triggers:
  - trigger: state
    entity_id: binary_sensor.aktiver_einsatz
    from: "off"
    to: "on"
actions:
  - action: light.turn_on
    target:
      entity_id: light.flur
  - action: notify.notify
    data:
      title: "Einsatz: {{ states('sensor.aktiver_einsatz_einsatz_1') }}"
      message: "{{ states('sensor.aktiver_einsatz_einsatz_1_ort') }}"
mode: single
```

`from: "off"` sorgt dafür, dass die Automation nicht auslöst, wenn der Sensor
nach einem Neustart oder einer kurzen Störung von „nicht verfügbar“ auf „an“
wechselt. Für einen **zweiten** gleichzeitigen Einsatz eignet sich ein
Trigger auf `sensor.aktiver_einsatz_anzahl` (Zustand steigt).

## Datenschutz

- **Anruferdaten** (`caller_*`) speichert die Integration **nie** als
  Attribut, auch wenn der Token sie liefern dürfte – Attribute landen im
  Verlauf der HA-Datenbank und sind für alle HA-Benutzer sichtbar.
- Einsatzort und Alarmtext werden gespeichert. Wenn das nicht gewünscht ist,
  die Entitäten `sensor.aktiver_einsatz_einsatz_*` in der
  [Recorder-Konfiguration](https://www.home-assistant.io/integrations/recorder/)
  ausschließen.
- Fahrzeugpositionen werden wie jeder `device_tracker` im Verlauf gespeichert.
- Tokens werden nur in der Home-Assistant-Konfiguration gespeichert und nur
  an `einsatz.bfk-perg.at` gesendet.

## Sicherheit

In diesem Repository stehen **nie** echte Tokens oder Passwörter. Tokens
werden nur im Einrichtungsdialog eingegeben und von Home Assistant
gespeichert. Mehrere automatische Sperren (pre-commit-Hooks, Prüfung auf
GitHub) verhindern, dass versehentlich etwas eingecheckt wird – Details in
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
- [Home-Assistant-Best-Practices](docs/HA-BEST-PRACTICES.md): Regeln, Quellen und Stand der Integration
- [Changelog](CHANGELOG.md)
