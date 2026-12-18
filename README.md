# FireOPS (unofficial) für Home Assistant

<img src="custom_components/fireops/brand/icon.png" alt="FireOPS" width="96" align="right">

> **Inoffizielle Integration.** Sie wird nicht vom FireOPS-Team entwickelt
> oder unterstützt. Name und Logo „FireOPS“ gehören ihren Inhabern.

Eigene Home-Assistant-Integration für [FireOPS](https://einsatz.bfk-perg.at).
Sie zeigt in Home Assistant an:

- ob deine Feuerwehr gerade im Einsatz ist – mit allen Details zum
  **aktuellen** und zum **letzten** Einsatz,
- Status, Position und Einsatzzeiten jedes **Fahrzeugs**,
- deine eigene **Abwesenheit** – und lässt dich sie ein- und ausschalten.

Optional – nur nach ausdrücklicher Freigabe und mit eigenem Token – kann sie
über Aktionen **Einsätze anlegen und beenden**, z. B. für eine
Brandmeldeanlage oder eine manuelle Alarmierung (siehe
[Einsatzanlage](#einsatzanlage)). Standardmäßig ist das aus: Ohne Freigabe
legt die Integration keine Einsätze an und löst keine Alarmierung aus.

Jeder Wert ist ein **eigener Sensor** – es gibt keine Daten in Attributen.

## Schnellstart

1. In FireOPS unter **API Tokens** einen Token anlegen: `operation:read`
   (Pflicht), dazu `event:export`, `unit:read`, `absence:manage` –
   [Details](#api-token-anlegen).
2. Den Ordner `custom_components/fireops` nach
   `/config/custom_components/fireops` kopieren und Home Assistant neu
   starten – [Details](#installation).
3. **Einstellungen → Geräte & Dienste → Integration hinzufügen → FireOPS
   (unofficial)**, Token einfügen – [Details](#einrichtung).
4. Fertig: Geräte „Aktueller Einsatz“, „Letzter Einsatz“, je Fahrzeug eins,
   „Abwesenheit“ und „FireOPS“ erscheinen. Ideen gibt es unter
   [Anwendungsfälle](#anwendungsfälle).

**Inhalt:** [Geräte und Entitäten](#geräte-und-entitäten) ·
[Einsatzanlage](#einsatzanlage) · [Installation](#installation) ·
[Update](#update) · [Einrichtung](#einrichtung) · [Optionen](#optionen) ·
[Anwendungsfälle](#anwendungsfälle) · [Datenschutz](#datenschutz) ·
[Fehlersuche](#fehlersuche)

## Datenquellen

| API | Wofür | Permission am Token |
|---|---|---|
| Operations API | aktive und letzte Einsätze (schnell, Auslöser) | `operation:read` – **Pflicht** |
| OÖLFV-Export-API | Einsatzdetails, alarmierte Einheiten, Fahrzeugzeiten, **Fahrzeugpositionen** (langsam) | `event:export` – optional |
| Operations API (Einheiten) | Fahrzeuge, falls `event:export` fehlt | `unit:read` – optional |
| User API | eigene Abwesenheit | `absence:manage` – optional |

Es gibt **einen einzigen Token**. Fehlt eine optionale Permission, lässt die
Integration den Teil weg und zeigt unter **Einstellungen → Reparaturen**
einen Hinweis. Sie fragt diesen Teil dann nicht mehr ab.

## Geräte und Entitäten

Entitäts-IDs gelten für eine deutschsprachige Home-Assistant-Installation.

Legende: ● sichtbar · ○ angelegt, aber **standardmäßig deaktiviert**
(unter Gerät → Entitäten mit einem Klick einschaltbar) · ⚙ Diagnose

### „Aktueller Einsatz“ und „Letzter Einsatz“

- **Aktueller Einsatz** = der zuletzt alarmierte Einsatz, der **noch läuft**.
  Läuft keiner, zeigt „Einsatzart“ „Kein Einsatz“, alle anderen Werte sind
  unbekannt.
- **Letzter Einsatz** = der Einsatz **davor**, egal ob noch offen oder schon
  beendet. Läuft keiner, ist es der zuletzt beendete.

| Situation | Aktueller Einsatz | Letzter Einsatz |
|---|---|---|
| Kein Einsatz läuft | Kein Einsatz | zuletzt beendeter |
| Ein Einsatz läuft | dieser | der davor |
| Zwei laufen gleichzeitig | der neuere | der ältere (noch offen) |
| Der neuere von zwei endet | der ältere, noch offene | der gerade beendete |

Beide Geräte haben dieselben Sensoren (Beispiel-ID für „Aktueller Einsatz“;
bei „Letzter Einsatz“ beginnt sie mit `…letzter_einsatz_…`):

| Entität | Inhalt | Quelle | |
|---|---|---|---|
| `binary_sensor.aktueller_einsatz` | an, solange ein Einsatz läuft – **der Auslöser für Automationen** (nur „Aktueller Einsatz“) | Operations | ● |
| `sensor.aktueller_einsatz_aktive_einsatze` | Anzahl laufender Einsätze (nur „Aktueller Einsatz“) | Operations | ● |
| `sensor.aktueller_einsatz_einsatzart` | z. B. „Brandmeldealarm“ | beide | ● |
| `sensor.aktueller_einsatz_unterart` | z. B. „Brandmeldealarm Objekt“ | beide | ● |
| `sensor.aktueller_einsatz_alarmtext` | Freitext der Alarmierung | beide | ● |
| `sensor.aktueller_einsatz_einsatznummer` | Einsatznummer | beide | ● |
| `sensor.aktueller_einsatz_alarmstufe` | 0–3 | beide | ● |
| `binary_sensor.aktueller_einsatz_ubung` | Übung ja/nein | beide | ● |
| `sensor.aktueller_einsatz_gemeinde` | Gemeinde | beide | ● |
| `sensor.aktueller_einsatz_adresse` | Straße und Hausnummer | OÖLFV, sonst Operations | ● |
| `sensor.aktueller_einsatz_ortsinfo` | z. B. „Erdgeschoß“ | beide | ● |
| `geo_location.aktueller_einsatz_einsatzort` | Einsatzort auf der Karte, Zustand = Entfernung von zu Hause in km | beide | ● |
| `sensor.aktueller_einsatz_funkgruppe` | Funkgruppe | OÖLFV | ● |
| `sensor.aktueller_einsatz_alarmierung` | Zeitpunkt der Alarmierung | beide | ● |
| `sensor.aktueller_einsatz_alarmierte_einheiten` | z. B. „TANK, KDOF, Nachbarort“ – eigene Fahrzeuge mit Rufnamen | OÖLFV | ● |
| `binary_sensor.letzter_einsatz_offen` | läuft noch (nur „Letzter Einsatz“) | Operations | ● |
| `sensor.letzter_einsatz_einsatzende` | Ende (nur „Letzter Einsatz“) | beide | ● |
| `sensor.letzter_einsatz_dauer` | Dauer in Minuten (nur „Letzter Einsatz“) | beide | ● |
| `…_prioritat` | Priorität | OÖLFV | ● |
| `…_kategorie` | BRAND, TECHNISCH … | Operations | ● |
| `…_postleitzahl` | PLZ | OÖLFV | ● |
| `…_beteiligte` | beteiligte Person/Objekt | beide | ● |
| `…_einsatz_angelegt` | Zeitpunkt der Anlage | beide | ● |
| `…_sirenenprogramm` | z. B. „FEUER“ | OÖLFV | ● |
| `…_letzte_massnahme` | z. B. „Polizei verständigen – ERLEDIGT“ | OÖLFV | ● |
| `…_offene_massnahmen` | Anzahl nicht erledigter Maßnahmen | OÖLFV | ● |
| `…_anrufquelle` | z. B. „122“ | OÖLFV | ● |
| `…_anzahl_einheiten` | Anzahl alarmierter Einheiten | OÖLFV | ● |
| `…_einsatzstelle` | Einsatzstelle/ESZ | OÖLFV | ⚙ |

**Ein dritter gleichzeitiger Einsatz** wird nur in „Aktive Einsätze“
mitgezählt.

**OÖLFV-Details** gibt es nur für Einsätze, die die OÖLFV-API kennt:
laufende und bis zu 3 Tage alte. Zugeordnet wird über die Einsatznummer.

### Ein Gerät je Fahrzeug bzw. Einheit

Benannt nach dem Rufnamen (z. B. „TANK“), ersatzweise dem Langnamen.
Beispiel für „TANK“:

| Entität | Inhalt | |
|---|---|---|
| `device_tracker.tank_position` | Position auf der Karte (OÖLFV). `unbekannt`, wenn FireOPS für das Fahrzeug keine Position liefert (die Diagnose-Datei zeigt unter `units.with_position`, wie viele eine haben) | ● |
| `sensor.tank_status` | Statuscode, z. B. `FW`, `AU`, `AE` | ● |
| `sensor.tank_status_klartext` | z. B. „Ausgerückt“ | ● |
| `sensor.tank_aktueller_einsatz` | Einsatznummer, falls zugeordnet | ● |
| `sensor.tank_alarmiert_um` | im laufenden Einsatz (OÖLFV) | ● |
| `sensor.tank_ausgeruckt_um` | im laufenden Einsatz (OÖLFV) | ● |
| `sensor.tank_am_einsatzort_um` | im laufenden Einsatz (OÖLFV) | ● |
| `binary_sensor.<name>_florianstation_besetzt` | nur bei Florianstationen | ● |
| `sensor.tank_ubernommen_um` | im laufenden Einsatz (OÖLFV) | ● |
| `sensor.tank_einsatzbereit_um` | wieder frei (OÖLFV) | ● |
| `sensor.tank_letzte_statusanderung` | Zeitpunkt | ● |
| `sensor.tank_funkgruppe` | aktuelle Funkgruppe | ● |
| `sensor.tank_fahrzeugtyp` | z. B. „TLF-2“ | ⚙ |
| `sensor.tank_kennung` | ELS-Kennung (unid) | ⚙ |
| `sensor.tank_sybos_id` | SYBOS-ID | ⚙ ○ |

Neue Fahrzeuge erscheinen automatisch. Fahrzeuge, die FireOPS nicht mehr
liefert, werden „nicht verfügbar“ und **nach 7 Tagen automatisch entfernt**
(auch über Neustarts hinweg gezählt; bei einer leeren Liste – Störung – wird
nichts gelöscht). Früher geht es von Hand über **Gerät → ⋮ → Löschen**.
Kommt ein entferntes Fahrzeug wieder, wird es neu angelegt.

### Gerät „Abwesenheit“ (Permission `absence:manage`)

Die Abwesenheit gehört immer dem **Benutzer des Tokens**. Gehört der
API-Token nicht dir (z. B. einem Dienstkonto der Feuerwehr), trag bei der
Einrichtung oder unter **Konfigurieren** einen **eigenen Token für die
Abwesenheit** ein (dein persönliches Konto, `absence:manage`). Dann läuft nur
die Abwesenheit darüber, alles andere weiter über den API-Token.

| Entität | Inhalt |
|---|---|
| `switch.abwesenheit` | **Schalter**: zeigt, ob du abwesend bist. **Ein** = ab sofort abwesend für die eingestellte Dauer (Standard **24 Stunden**). **Aus** = Abwesenheit sofort beenden |
| `sensor.abwesenheit_beginn` / `_ende` | Zeitraum der laufenden Abwesenheit |
| `sensor.abwesenheit_geplant_ab` / `_geplant_bis` | eine geplante Abwesenheit |
| `datetime.abwesenheit_abwesend_bis` | **Setzen** = ab sofort abwesend bis genau zu diesem Zeitpunkt |

Während einer Abwesenheit unterdrückt FireOPS laute Benachrichtigungen und
lehnt Einsätze automatisch ab.

**Warum eine Dauer?** Die FireOPS-API verlangt für jede Abwesenheit ein
Ende (höchstens 1 Monat). Ein vergessener Schalter läuft so von selbst ab.

**Verhalten des Schalters:**

- Einschalten, während schon eine Abwesenheit läuft, ändert nichts – ein
  Urlaub wird nicht versehentlich gekürzt.
- Ausschalten, wenn gerade keine läuft, ändert nichts – eine nur
  **geplante** Abwesenheit bleibt erhalten.
- Ausschalten während einer laufenden Abwesenheit beendet laut API **alle**
  offenen, also auch eine zusätzlich geplante.

**Aktionen** für Automationen und Skripte:

```yaml
action: fireops.set_absence
data:
  config_entry_id: <FireOPS-Eintrag auswählen>
  starts_at: "2027-01-10 08:00:00"   # optional, ohne = sofort
  ends_at: "2027-01-17 18:00:00"     # max. 1 Monat im Voraus
```

```yaml
action: fireops.end_absence
data:
  config_entry_id: <FireOPS-Eintrag auswählen>
```

Jede neue Abwesenheit **ersetzt** laut API alle noch offenen.

### Gerät „FireOPS“ (Zustand der Integration)

Alles hier ist **⚙ Diagnose** und beschreibt, wie aktuell die Daten sind und
ob die Abfragen klappen. Das Gerät ist immer verfügbar – auch wenn die
Einsatz-Entitäten gerade „nicht verfügbar“ sind.

**Datenstände** – wann die Daten zuletzt erfolgreich geladen wurden:

| Entität | Datensatz (API) |
|---|---|
| ● `sensor.fireops_datenstand_einsatze` | aktive + letzte Einsätze (Operations API) |
| ● `sensor.fireops_datenstand_oolfv_einsatze` | Einsatzdetails (OÖLFV-API); „nicht verfügbar“ ohne `event:export` |
| ● `sensor.fireops_datenstand_fahrzeuge` | Fahrzeuge (OÖLFV-API, sonst Operations API) |
| ● `sensor.fireops_datenstand_abwesenheit` | Abwesenheit (User API); nur mit `absence:manage` |

**Je Bereich** – `operations_api` (Einsätze), `oolfv_api` (Einsatzdetails),
`fahrzeuge` (Fahrzeuge aus OÖLFV- oder Operations API), `user_api`
(Abwesenheit) –, z. B.
`sensor.fireops_operations_api_status`. Zähler laufen seit dem letzten Start
von Home Assistant:

| Entität (Endung) | Inhalt |
|---|---|
| ● `_status` | OK · Rate Limit erreicht · Anmeldung fehlgeschlagen · Permission fehlt · Konto gesperrt · Fehler |
| ● `_fehler` | Anzahl fehlgeschlagener Anfragen |
| ● `_rate_limit_treffer` | wie oft FireOPS „Zu viele Anfragen“ (HTTP 429) geantwortet hat |
| ● `_letzter_fehler` | Meldung des letzten Fehlers |
| ○ `_anfragen` | Anzahl Anfragen an den Server |
| ○ `_antwortzeit` | Dauer der letzten Anfrage (ms) |
| ○ `_letzte_anfrage` | Zeitpunkt der letzten Anfrage |
| ○ `_letzter_fehler_am` | Zeitpunkt des letzten Fehlers |
| ○ `_verbleibende_anfragen` | Header `X-RateLimit-Remaining` der letzten Antwort (falls die API ihn schickt) |
| ○ `_abfrage_intervall` | aktuelles Intervall in s – nach einem Rate Limit vorübergehend länger |

Die mit ○ ändern sich bei jeder Abfrage und sind deshalb standardmäßig
deaktiviert (siehe [Datenschutz und Datenbank](#datenschutz)).

**Berechtigungen** des Tokens – `an` = vorhanden, `aus` = fehlt,
`unbekannt` = (noch) nicht geprüft:

| Entität | Hinweis |
|---|---|
| ● `binary_sensor.fireops_berechtigung_operation_read` | Pflicht, immer `an` |
| ● `binary_sensor.fireops_berechtigung_event_export` | `unbekannt` bis zur ersten OÖLFV-Antwort |
| ● `binary_sensor.fireops_berechtigung_unit_read` | Kommen die Fahrzeuge aus der OÖLFV-API, wird `unit:read` nach dem Start mit **einer** Anfrage geprüft; bis dahin `unbekannt`. Scheitert die Prüfung (z. B. Rate Limit), neuer Versuch nach 10 Minuten |
| ● `binary_sensor.fireops_berechtigung_absence_manage` | |

**Einsatzanlage** (nur wenn erlaubt, siehe [Einsatzanlage](#einsatzanlage)):

| Entität | Inhalt |
|---|---|
| ● `binary_sensor.fireops_einsatzanlage_erlaubt` | `an`, wenn die Aktionen Einsätze anlegen dürfen (immer vorhanden) |
| ● `binary_sensor.fireops_berechtigung_operation_create` | `unbekannt` bis zur ersten echten Anlage – geprüft wird nie mit einer Testanlage |
| ● / ○ `sensor.fireops_einsatzanlage_…` | Status, Fehler, Rate-Limit-Treffer, letzter Fehler usw. wie oben |

**Diagnose-Datei:** **Geräte & Dienste → FireOPS → ⋮ → Diagnose
herunterladen** liefert dieselben Zahlen als Datei für Fehlerberichte – ohne
Token und ohne Einsatzinhalte (keine Adressen, Namen, Koordinaten).

## Einsatzanlage

> ⚠️ **Kritische Funktion.** Ein angelegter Einsatz kann die Mannschaft per
> Push alarmieren und ab Alarmstufe 2 automatisch an BFK und AFK
> eskalieren. Vor dem ersten echten Einsatz mit dem Kommando absprechen und
> mit `simulate: true` testen.

### Freigeben

1. Bei der Einrichtung (oder später unter **Konfigurieren**) das Häkchen
   **„Einsatzanlage erlauben“** setzen.
2. Im nächsten Schritt einen **eigenen Token** eintragen – in FireOPS unter
   **API Tokens** anlegen, z. B. `HA_Einsatzanlage`, **nur** mit
   `operation:create`. Der normale Token kann so nichts auslösen, und du
   kannst die Einsatzanlage in FireOPS getrennt sperren.
3. Der Token wird nur **lesend** geprüft – dabei wird nichts angelegt. Ob
   `operation:create` wirklich gesetzt ist, zeigt sich bei der ersten
   Anlage (`binary_sensor.fireops_berechtigung_operation_create`).

Ausschalten: **Konfigurieren** → Häkchen weg. Der Token der Einsatzanlage
wird dabei gelöscht.

### Schutz vor Fehlauslösung

| Schutz | Wirkung |
|---|---|
| Freigabe | Ohne Häkchen und eigenen Token wird jede Anlage abgelehnt – ohne Anfrage an FireOPS |
| Keine Entität | Kein Button, kein Schalter: kein Auslösen über Sprachassistenten, Dashboards oder Aktionen auf Bereiche/Labels. Nur die Aktionen unten |
| Nur für Administratoren | Benutzer ohne Admin-Rechte können die Aktionen nicht aufrufen (Automationen und Skripte schon) |
| Pflichtfelder ohne Standard | `tycod`, `sub_tycod`, `publish`, `full_chain`, `send_notification` müssen angegeben sein; Unterart muss zur Einsatzart passen |
| Kein Doppel | Immer nur eine Anlage gleichzeitig; eine **identische** Anlage (gleiche Art, Unterart, Gruppen, `notify_by_type`) innerhalb von 60 s wird abgelehnt. Verschiedene (z. B. erst Kommando, dann alle) gehen sofort |
| Kein blindes Wiederholen | Nur nach „Zu viele Anfragen“ (dann ist laut API nichts angelegt) genau ein zweiter Versuch, höchstens nach 60 s. Bei Zeitüberschreitung oder Serverfehler **nie** – die Integration prüft stattdessen die aktiven Einsätze und meldet „angelegt“ oder „unklar“ |
| Nichts beim Start | Einrichten, Neuladen, Neustart senden nie etwas; es gibt keine Warteschlange |
| Trockenlauf | `simulate: true` prüft alles und liefert die fertige Anfrage, ohne zu senden |
| Nachvollziehbar | Eintrag im Log und im **Logbuch** (mit auslösender Automation), Ereignisse `fireops_operation_created` / `fireops_operation_closed`, Zähler am Gerät „FireOPS“ |

### Aktion `fireops.create_operation`

Die Felder heißen wie in der FireOPS-API. Im UI-Modus erscheinen sie als
Formular (Pflichtfelder fest, optionale mit Häkchen; Benachrichtigung,
Einsatzort und Anrufer als aufklappbare Bereiche).

| Feld | Pflicht | Inhalt |
|---|---|---|
| `config_entry_id` | ja | FireOPS-Eintrag |
| `tycod` | ja | `B0-BMA` (Brandmeldealarm), `PROBE` (Probe/Übung), `SELBST` (selbstständiger Einsatz) |
| `sub_tycod` | ja | B0-BMA: `BMA1-BR`, `BMAFW-BR` · PROBE: `BMATEST-PROBE`, `SCHULUNG-PROBE`, `TECHNISCH-PROBE`, `ÜBUNGBR-PROBE`, `ÜBUNGTE-PROBE` · SELBST: `BMT-SELBST`, `SIRFEUER-SELBST` |
| `publish` | ja | in der App veröffentlichen |
| `full_chain` | ja | vollständige Alarmierungskette |
| `send_notification` | ja | Push-Benachrichtigung (Gruppe „Einsätze“ bzw. bei PROBE „Probealarme“) |
| `alarm_level` | nein | 0–3; **ab 2 Eskalation an BFK/AFK** |
| `alarm_text`, `talk_group` | nein | Alarmtext (Vorlagen möglich), Funkgruppe |
| `notify_by_type` | nein | Standardgruppe benachrichtigen; `false` = nur `notification_groups` |
| `notification_groups` | nein | Liste von Gruppennamen aus den Team-Einstellungen (auch ein einzelner Text) |
| `address_street`, `address_street_number`, `address_postal_code`, `address_postal_name`, `latitude`, `longitude` | nein | Einsatzort; ohne Angabe nimmt FireOPS Adresse und Koordinaten der Feuerwehr |
| `caller_name`, `caller_number` | nein | Anrufer (nur für das Kommando sichtbar) |
| `simulate` | nein | nur testen, nichts senden |

Antwort (mit `response_variable`): `id`, `num_1` (Einsatznummer),
`simulated`, `confirmed_after_error` (angelegt, aber erst nach einem Fehler
über die aktiven Einsätze bestätigt).

Beispiel – nur das Kommando alarmieren:

```yaml
alias: FireOPS Alarmierung Kommando
mode: single
sequence:
  - action: fireops.create_operation
    data:
      config_entry_id: <FireOPS-Eintrag>
      tycod: SELBST
      sub_tycod: BMT-SELBST
      publish: true
      full_chain: true
      send_notification: true
      alarm_level: 0
      alarm_text: Nur KDO Alarmierung
      talk_group: FW-XX-HAUPT
      notify_by_type: false
      notification_groups:
        - kommando
    response_variable: einsatz
```

Beispiel – Brandmelder im Feuerwehrhaus, Alarmtext aus den ausgelösten
Meldern:

```yaml
alias: FireOPS Alarmierung Brandmelder
mode: single
sequence:
  - action: fireops.create_operation
    data:
      config_entry_id: <FireOPS-Eintrag>
      tycod: B0-BMA
      sub_tycod: BMAFW-BR
      publish: true
      full_chain: true
      send_notification: true
      alarm_level: 0
      alarm_text: >-
        Brandmelder ausgelöst: {{ expand('binary_sensor.melder_halle',
        'binary_sensor.melder_werkstatt') | selectattr('state', 'eq', 'on')
        | map(attribute='name') | join(', ') or 'unbekannter Melder' }}
      notify_by_type: false
      notification_groups:
        - brandmeldealarm
```

Erst testen – in **Entwicklerwerkzeuge → Aktionen** mit `simulate: true`.

### Aktion `fireops.close_operation`

```yaml
action: fireops.close_operation
data:
  config_entry_id: <FireOPS-Eintrag>
  # id: "{{ einsatz.id }}"     # optional: genau diesen (nur über die API angelegte)
  # free_time: "2027-01-10 14:30:00"  # optional, max. 10 min in der Zukunft
```

Ohne `id` wird der aktive Einsatz der Feuerwehr beendet.

## Voraussetzungen

- Home Assistant **2026.2** oder neuer (das Symbol erscheint ab 2026.3)
- Ein FireOPS-Benutzerkonto, dessen aktuellem Team eine Feuerwehr zugeordnet ist
- Ein persönlicher API-Token (siehe unten)

### API-Token anlegen

Dieselbe Anleitung steht auch im Einrichtungsdialog.

1. In FireOPS **[API Tokens](https://einsatz.bfk-perg.at/user/api-tokens)**
   öffnen (oben rechts auf deinen Namen → **API Tokens**).
2. Unter **Token Name** einen Namen eintragen, z. B. `Home Assistant`.
3. Unter **Berechtigungen** diese Häkchen setzen:

   | Berechtigung | wofür | nötig? |
   |---|---|---|
   | `operation:read` | aktuelle und letzte Einsätze | **Pflicht** |
   | `event:export` | Adresse, Funkgruppe, alarmierte Einheiten, Einsatzzeiten, **Fahrzeugpositionen** | empfohlen – nur für Benutzer mit der FireOPS-Rolle `admin`, `command` oder `edge_device` |
   | `unit:read` | Fahrzeugstatus, falls `event:export` nicht möglich ist | optional |
   | `absence:manage` | eigene Abwesenheit anzeigen und schalten | optional |

   Alle anderen Häkchen **nicht** setzen – ein Token sollte nur so viel
   dürfen wie nötig.
4. **Anlegen** klicken und den angezeigten Token **sofort kopieren**.
5. In Home Assistant einfügen (siehe [Einrichtung](#einrichtung)).

Die Abwesenheit gehört immer dem Benutzer des Tokens. Stammt der API-Token
nicht von deinem Konto, gib bei der Einrichtung zusätzlich einen **Token für
die Abwesenheit** an (dein Konto, nur `absence:manage`).

> **Ein Token reicht – mehrere bringen nichts.** Die Rate Limits gelten
> laut FireOPS **pro Benutzer-Account**, nicht pro Token. Fragt ein anderes
> Programm mit deinem Account dieselben Endpunkte ab (z. B. ein älterer
> REST-Sensor mit eigenem Token), teilen sich beide das Limit, und es kommt
> zu „Zu viele Anfragen“. Solche Abfragen am besten abschalten. Welche
> Tokens zuletzt benutzt wurden, zeigt die Seite **API Tokens**
> („Zuletzt verwendet vor …“).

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

## Update

Beim Update gehen **keine Daten verloren**: Tokens, Optionen, Entitäten
(Namen, Bereiche, ein/aus) und der Verlauf liegen in Home Assistant, nicht im
Integrationsordner.

1. Optional: **Einstellungen → System → Backups → Backup erstellen**.
2. Neue Version holen (Code → Download ZIP) und entpacken.
3. Den **Inhalt** von `/config/custom_components/fireops/` löschen und durch
   den Inhalt von `custom_components/fireops/` ersetzen (ganzen Ordner, nicht
   einzelne Dateien).
4. Home Assistant **neu starten** („Neu laden“ reicht nicht).

**Nicht** den FireOPS-Eintrag löschen und neu anlegen – dabei gehen eigene
Anpassungen (Namen, Bereiche, ausgeschaltete Entitäten, Optionen) verloren.
Neuer Token: **⋮ → Neu konfigurieren**.

## Entfernen

1. **Einstellungen → Geräte & Dienste → FireOPS (unofficial) → ⋮ → Löschen.**
   Damit verschwinden alle Geräte, Entitäten und Reparatur-Hinweise; der
   gespeicherte Token wird aus Home Assistant gelöscht.
2. Optional den Token in FireOPS unter **Profil → API Tokens** löschen.
3. Bei manueller Installation den Ordner `/config/custom_components/fireops`
   löschen und Home Assistant neu starten. Bei HACS dort „Entfernen“ wählen.

## Einrichtung

1. **Einstellungen → Geräte & Dienste → Integration hinzufügen**
2. Nach **FireOPS (unofficial)** suchen
3. Der Dialog erklärt Schritt für Schritt, wie der Token angelegt wird
   (siehe [API-Token anlegen](#api-token-anlegen)). Token einfügen –
   optional einen eigenen **Token für die Abwesenheit** – → **Absenden**
4. Optional: **„Einsatzanlage erlauben“** anhaken – dann folgt ein Schritt für
   den eigenen Token der Einsatzanlage (siehe [Einsatzanlage](#einsatzanlage)).
   Standard: aus.

Der Token wird mit **einer** Anfrage geprüft (aktive Einsätze). Mögliche
Meldungen:

| Meldung | Bedeutung / Lösung |
|---|---|
| Der Token ist ungültig | Token falsch kopiert oder in FireOPS gelöscht |
| Dem Token fehlt die Permission operation:read | Token mit `operation:read` anlegen |
| Benutzerkonto ist gesperrt | Administrator kontaktieren; der Token funktioniert nach dem Entsperren wieder |
| Keine Feuerwehr zugeordnet | Im FireOPS-Team fehlt die Feuerwehr |
| Zu viele Anfragen | Ein paar Sekunden warten und erneut absenden |
| Keine Verbindung | Internet/DNS von Home Assistant prüfen |

Die optionalen Permissions prüft die Integration **nach** der Einrichtung
selbst. Fahrzeuge und OÖLFV-Daten erscheinen nach wenigen Sekunden bis etwa
einer Minute – die OÖLFV-API ist langsam.

### Reparatur-Hinweise

| Hinweis | Ursache | Lösung |
|---|---|---|
| OÖLFV-Details nicht verfügbar | `event:export` fehlt oder deine Rolle reicht nicht | Permission ergänzen, dann Integration neu laden |
| Fahrzeuge nicht verfügbar | weder `event:export` noch `unit:read` | eine davon ergänzen |
| Abwesenheit nicht verfügbar | `absence:manage` fehlt | Permission ergänzen |

Hast du die Permissions am bestehenden Token geändert: **Geräte & Dienste →
FireOPS → ⋮ → Neu laden**. Hast du einen neuen Token angelegt:
**⋮ → Neu konfigurieren**.

### Optionen

**Geräte & Dienste → FireOPS → Konfigurieren:**

Je Bereich ein **Abfrage-Intervall**. Standard ist das Rate Limit plus etwa
10 % Reserve (Abwesenheit: 10 s, eigene Änderungen werden ohnehin sofort neu
abgefragt); kürzere Werte als das Minimum sind nicht möglich (auch
gespeicherte ältere Werte werden angehoben).

Außerdem:

- **Eigenen Token für die Abwesenheit verwenden** (Häkchen) und den Token
  dazu – setzen, austauschen; Häkchen weg löscht ihn.
- **Einsatzanlage erlauben** (Häkchen, Standard aus) und – wenn an –
  optional ein neuer Token für die Einsatzanlage. Ausschalten löscht den
  gespeicherten Token der Einsatzanlage.

| Option | Standard | Endpunkt | Limit |
|---|---|---|---|
| Abfrage-Intervall Einsätze (Operations API) | 6 s | `/operations/active` + `/operations/last` | je 1 Anfrage / 5 s |
| Abfrage-Intervall Einsatzdetails (OÖLFV-API) | 6 s | `/ooelfv/export/events` | 12 / Minute |
| Abfrage-Intervall Fahrzeuge | 62 s | `/ooelfv/export/units`, ohne `event:export` `/operations/units` | 1 / Minute |
| Abfrage-Intervall Abwesenheit (User API) | **10 s** (Minimum 2 s) | `/user/absence` | 60 / Minute laut Header (Doku: 100) |
| Dauer beim Einschalten der Abwesenheit | 24 h (1–720 h) | – | nur mit `absence:manage` |

Maximum für alle Intervalle: 600 s. Das Intervall zählt ab dem Ende einer
Abfrage. Die OÖLFV-API braucht oft viele Sekunden für eine Antwort
(Zeitüberschreitung nach 60 s). Nach eigenen Änderungen an der Abwesenheit
wird sofort neu abgefragt.

Die Limits gelten **pro FireOPS-Benutzer-Account** – siehe den Hinweis bei
[API-Token anlegen](#api-token-anlegen).

**Schutz vor „Zu viele Anfragen“ (HTTP 429):**

- Die Integration merkt sich je Endpunkt, wann sie zuletzt gefragt hat – auch
  über ein Neuladen des Eintrags hinweg (z. B. nach dem Einschalten einer
  Entität). Sie fragt nie öfter, als das Limit erlaubt; kurze Wartezeiten
  (bis 10 s) wartet sie ab, sonst verschiebt sie die Abfrage.
- Antwortet FireOPS trotzdem mit 429 (z. B. weil ein anderes Programm mit
  demselben Konto fragt), **bleiben die letzten Werte sichtbar**, statt auf
  „nicht verfügbar“ zu springen. Die nächste Abfrage kommt nach der von
  FireOPS genannten Wartezeit (`Retry-After` plus 1 s Reserve, ohne Angabe
  nach 60 s).
- Das gilt höchstens **5 Minuten** lang (bei langen Intervallen: 3
  Intervalle). Sind die Daten älter, werden die Entitäten „nicht
  verfügbar“ – veraltete Einsatzdaten sollen nicht als aktuell erscheinen.
  Wie alt sie gerade sind, zeigen die Sensoren „Datenstand …“.
- Verbindungs- und Serverfehler machen die Entitäten weiterhin **sofort**
  „nicht verfügbar“.

Hinweis: Home Assistant rät Integrationen, das Intervall nicht einstellbar zu
machen. Hier ist es auf ausdrücklichen Wunsch trotzdem so – begrenzt durch
die Rate Limits (Details: [docs/HA-BEST-PRACTICES.md](docs/HA-BEST-PRACTICES.md)).

### Wenn der Token abgelehnt wird

Sobald FireOPS den Token ablehnt, **stellt die Integration alle
automatischen Anfragen ein** – es wird nicht endlos weiter probiert. Home
Assistant zeigt **„Erneut authentifizieren“**. Neuen Token einfügen, fertig;
Entitäten und Automationen bleiben erhalten.

## Anwendungsfälle

| Wofür | Womit |
|---|---|
| Licht im Flur/Hof an, Benachrichtigung aufs Handy bei Alarmierung | `binary_sensor.aktueller_einsatz` (Beispiel unten) |
| Einsatzinfo auf einem Tablet/Dashboard im Feuerwehrhaus | Sensoren von „Aktueller Einsatz“ (Einsatzart, Adresse, Funkgruppe, alarmierte Einheiten) und `geo_location.aktueller_einsatz_einsatzort` auf einer Karte |
| Wo sind die Fahrzeuge? | `device_tracker.<fahrzeug>_position` auf einer Kartenkarte |
| Torsteuerung/Heizung nach Ausrücken | Fahrzeug-Status (`sensor.<fahrzeug>_status` = `AU`) |
| Abwesenheit automatisch bei Urlaub oder Nachtschicht | `switch.abwesenheit` bzw. `fireops.set_absence` aus Kalender oder Zeitplan |
| Brandmeldeanlage oder Taster im Feuerwehrhaus alarmiert über FireOPS | [Einsatzanlage](#einsatzanlage) (`fireops.create_operation`) |
| Erkennen, ob die Daten aktuell sind | `sensor.fireops_datenstand_…`, `sensor.fireops_…_status` |

### Beispiel-Automation

Ausgelöst durch einen laufenden Einsatz (die Operations API ist schnell):

```yaml
alias: Einsatz – Flurlicht an und Benachrichtigung
triggers:
  - trigger: state
    entity_id: binary_sensor.aktueller_einsatz
    from: "off"
    to: "on"
actions:
  - action: light.turn_on
    target:
      entity_id: light.flur
  - action: notify.notify
    data:
      title: "Einsatz: {{ states('sensor.aktueller_einsatz_einsatzart') }}"
      message: >-
        {{ states('sensor.aktueller_einsatz_gemeinde') }},
        {{ states('sensor.aktueller_einsatz_adresse') }}
mode: single
```

`from: "off"` verhindert ein Auslösen nach einem Neustart oder einer kurzen
Störung („nicht verfügbar“ → „an“). Die OÖLFV-Details (z. B. Adresse,
Funkgruppe) können einige Sekunden nach dem Auslöser ankommen.

## Bekannte Grenzen

- Die OÖLFV-Details kennt die API nur für laufende und bis zu 3 Tage alte
  Einsätze.
- Die Zuordnung zwischen Operations- und OÖLFV-Daten erfolgt über die
  Einsatznummer (ersatzweise die EID). Mit echten Daten noch nicht geprüft.
- Ein dritter gleichzeitiger Einsatz erscheint nur in „Aktive Einsätze“.
- Fahrzeug-Statuscodes außer FW, AU und AE werden unverändert angezeigt.

## Datenschutz

- **Anruferdaten** (Name, Telefon, Adresse des Anrufers) gibt es in **keiner**
  Entität – Zustände landen im Verlauf und sind für alle HA-Benutzer sichtbar.
- Einsatzort, Alarmtext und „Beteiligte“ werden gespeichert. Wenn das nicht
  gewünscht ist, die Entitäten in der
  [Recorder-Konfiguration](https://www.home-assistant.io/integrations/recorder/)
  ausschließen.
- Fahrzeugpositionen werden wie jeder `device_tracker` im Verlauf gespeichert.
- **Datenbank:** Die Sensoren „Datenstand …“ ändern sich bei jeder Abfrage –
  mit den Standard-Intervallen alle paar Sekunden (Abwesenheit alle
  2 Sekunden). Das sind viele Einträge in der Datenbank. Wer den Verlauf dieser
  Werte nicht braucht, schließt sie aus (`configuration.yaml`, danach Home
  Assistant neu starten):

  ```yaml
  recorder:
    exclude:
      entity_globs:
        - sensor.fireops_datenstand_*
  ```
- Der Token wird nur in der Home-Assistant-Konfiguration gespeichert und nur
  an `einsatz.bfk-perg.at` gesendet.

## Sicherheit

In diesem Repository stehen **nie** echte Tokens oder Passwörter. Mehrere
automatische Sperren (pre-commit-Hooks, Prüfung auf GitHub) verhindern, dass
versehentlich etwas eingecheckt wird – Details in
[docs/SICHERHEIT.md](docs/SICHERHEIT.md).

## Fehlersuche

| Problem | Lösung |
|---|---|
| Keine Fahrzeuge / keine Adresse | **Einstellungen → Reparaturen** prüfen; nach dem Start bis zu einer Minute warten (OÖLFV-API ist langsam) |
| Alle FireOPS-Entitäten „nicht verfügbar“ | Hinweis „Erneut authentifizieren“ prüfen; sonst Log (siehe unten) |
| Einzelne Sensoren fehlen | Wenige sind standardmäßig deaktiviert (SYBOS-ID, Zähler am Gerät „FireOPS“): Gerät → Entitäten → einschalten. Seit 0.6.0 sind alle Einsatz- und Fahrzeugwerte aktiv; früher automatisch deaktivierte werden beim Update eingeschaltet |
| Aktion „Einsatz anlegen“: „nicht erlaubt“ | Optionen → „Einsatzanlage erlauben“ |
| Aktion „Einsatz anlegen“: „Ausgang unklar“ | Zeitüberschreitung o. Ä. und der Einsatz war danach nicht bei den aktiven zu finden. In FireOPS nachsehen – **nicht** einfach erneut auslösen |
| Werte zum letzten Einsatz fehlen teils | OÖLFV-Details gibt es nur bis 3 Tage nach Einsatzende |
| „Too many requests“ im Log | Die Integration hält die Limits selbst ein (mit Reserve), und bei einem 429 bleiben die Werte bis zu 5 Minuten sichtbar. Häufen sich Treffer (`sensor.fireops_…_rate_limit_treffer`), fragt fast sicher ein anderes Programm mit demselben **Account** dieselben Daten ab – auch mit einem anderen Token. In FireOPS unter **API Tokens** nachsehen, welche Tokens laufend „zuletzt verwendet“ werden, und diese Abfragen abschalten; sonst Intervall erhöhen |
| Werte aktualisieren sich nicht | `sensor.fireops_datenstand_…` und `sensor.fireops_…_status` am Gerät „FireOPS“ zeigen, welche API hängt und warum |

Ausführliches Logging: **Einstellungen → Geräte & Dienste → FireOPS → ⋮ →
Debug-Protokollierung aktivieren**, oder in `configuration.yaml`:

```yaml
logger:
  logs:
    custom_components.fireops: debug
```

## Weitere Dokumentation

- [Architektur und Ablauf](docs/ARCHITEKTUR.md): wie die Integration intern funktioniert
- [Entwicklung und Tests](docs/ENTWICKLUNG.md): Tests lokal ausführen
- [Entwicklungs-Log](docs/DEVLOG.md): was wann warum gemacht wurde
- [Sicherheit](docs/SICHERHEIT.md): warum hier nie Tokens oder Passwörter stehen
- [Home-Assistant-Best-Practices](docs/HA-BEST-PRACTICES.md): Regeln, Quellen und Stand der Integration
- [Changelog](CHANGELOG.md)
