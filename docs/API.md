# RadioSabbelNich fernsteuern (API v1)

Anleitung für Skripte und KI-Agenten. Alle Antworten sind JSON. Statistik und
Ereignisse abholen: [Lese-API](#statistik-und-ereignisse-abholen-lese-api-v1) weiter unten.

## Zugang

Die API ist standardmäßig aus. Einschalten auf dem Rechner, auf dem das Radio läuft:

```bash
openssl rand -hex 32                  # Token erzeugen
# in .env eintragen: REMOTE_API_TOKEN=<Token>
docker compose up -d radiosabbelnich  # startet das Radio kurz neu
```

Beim Start steht im Log `🤖 Fernsteuer-API: aktiv …` oder `inaktiv …`.

Jede Anfrage braucht den Header `Authorization: Bearer <Token>`. Erlaubt sind
nur private Adressen (LAN) und `100.64.0.0/10` (VPN), enger einstellbar mit
`REMOTE_API_ALLOWED_NETS`. Anfragen über einen Reverse-Proxy werden abgewiesen.

Für die Beispiele unten:

```bash
export RADIO=https://radio.example:5000   # ohne TLS: http://…
export RADIO_TOKEN=…                      # nicht ausgeben, nicht ins Git
```

## Regeln für Agenten

1. Erst `status` lesen, dann handeln.
2. Die Antwort auf einen Befehl enthält den neuen Status. Danach nicht extra
   `status` abfragen.
3. Ein Befehl dauert meist 1 bis 3 Sekunden, `zap` auch länger. Timeout auf
   mindestens 45 Sekunden setzen und nicht vorher wiederholen: `next` und `zap`
   schalten jedes Mal weiter.
4. Bei `202` mit `"pending": true` läuft der Befehl noch. Einige Sekunden warten,
   dann `status` lesen, nicht erneut senden.
5. `artist` und `title` sind direkt nach einem Wechsel oft `null`. Der Titel
   kommt nach einigen Sekunden, manche Sender liefern keinen.
6. Alle Hörer hören dasselbe. Jeder Befehl gilt für alle.

## Lesen (GET)

```bash
curl -s -H "Authorization: Bearer $RADIO_TOKEN" $RADIO/api/v1/status
curl -s -H "Authorization: Bearer $RADIO_TOKEN" $RADIO/api/v1/stations
```

`status`:

```json
{
  "ok": true,
  "mode": "radio",
  "state": "playing",
  "station": {"id": "swr3", "name": "SWR3"},
  "news_break": false,
  "artist": "Russ Ballard",
  "title": "The fire still burns",
  "radio_text": "Russ Ballard - The fire still burns"
}
```

| Feld | Bedeutung |
|---|---|
| `mode` | `radio` oder `music` (Musiksammlung) |
| `state` | `playing` oder `stopped` |
| `station` | Laufender Sender, im Musikmodus `null` |
| `news_break` | `true`, solange statt des Senders eine Pausen-MP3 läuft |
| `artist`, `title` | Erkannter Titel oder `null` |
| `radio_text` | Roher Text des Senders oder `null`, kann auch ein Slogan sein |

`stations` liefert die aktiven Sender:
`{"ok": true, "stations": [{"id": "swr3", "name": "SWR3"}, …]}`

## Befehle (POST)

```bash
curl -s -X POST -H "Authorization: Bearer $RADIO_TOKEN" $RADIO/api/v1/next
```

| Befehl | Radiomodus | Musikmodus |
|---|---|---|
| `next` | Nächster Sender | Nächster Titel |
| `prev` | Letzter Sender | Vorheriger Titel |
| `zap` | Weg vom Gerede: sucht den nächsten Sender mit Musik | Fehler 409 |
| `mp3` | Schaltet auf die Musiksammlung um | Startet sie, falls sie stillsteht |
| `radio` | Setzt fort, falls angehalten | Zurück zum letzten Sender |
| `stop` | Hält an | Hält an |
| `play` | Setzt fort | Setzt fort, der Titel beginnt von vorn |

`next`, `prev`, `zap`, `mp3` und `radio` heben ein `stop` auf.

Bestimmter Sender, per ID, Name oder eindeutigem Teil des Namens (Groß- und
Kleinschreibung egal). Im Musikmodus wechselt das zurück ins Radio:

```bash
curl -s -X POST -H "Authorization: Bearer $RADIO_TOKEN" \
     -H "Content-Type: application/json" \
     -d '{"station": "swr3"}' $RADIO/api/v1/play
```

**Was `stop` tut:** Der Stream läuft mit Stille weiter. Hörer bleiben verbunden
und hören nach `play` von selbst wieder etwas. Gespart wird dabei kein
Datenvolumen. Je nach Gerät läuft der alte Ton noch einige Sekunden nach.
Nach einem Neustart des Radios läuft die Wiedergabe wieder.

## Fehler

Fehler haben die Form `{"ok": false, "error": "…"}`.

| Code | Bedeutung | Was tun |
|---|---|---|
| 400 | Body ist kein gültiges JSON-Objekt oder `station` ist leer | Anfrage korrigieren |
| 401 | Token fehlt oder ist falsch | Nicht wiederholen, Nutzer fragen |
| 403 | Absender nicht erlaubt oder Zugriff über einen Proxy | Nicht wiederholen, Nutzer fragen |
| 404 | API aus, Befehl unbekannt oder kein passender aktiver Sender | `error` lesen, `stations` abfragen |
| 405 | GET und POST verwechselt | Methode ändern |
| 409 | Name nicht eindeutig (Auswahl in `candidates`) oder Befehl passt nicht zum Modus | ID aus `candidates` nehmen |
| 413 | Body größer als 4 KB | Anfrage korrigieren |
| 429 | Zu viele wartende Befehle | Einige Sekunden warten |

---

# Statistik und Ereignisse abholen (Lese-API v1)

Für Agenten, die alle Zahlen regelmäßig abholen und in eine eigene Datenbank
schreiben. Nur `GET`, nur JSON, schaltet nie etwas.

## Zugang

Eigener Token, damit der Leser nicht auch steuern kann. Standardmäßig aus:

```bash
openssl rand -hex 32                  # Token erzeugen
# in .env eintragen: READ_API_TOKEN=<Token>, nicht derselbe wie REMOTE_API_TOKEN
docker compose up -d radiosabbelnich  # startet das Radio kurz neu
```

Beim Start steht im Log `📖 Lese-API: aktiv …` oder `inaktiv …`. Token-Header,
erlaubte Netze (`READ_API_ALLOWED_NETS`) und Proxy-Sperre wie oben.

```bash
export RADIO=https://radio.example:5000/api/read/v1
export READ_TOKEN=…                      # nicht ausgeben, nicht ins Git
get() { curl -sf --max-time 30 -H "Authorization: Bearer $READ_TOKEN" "$RADIO/$1"; }
```

## Endpunkte

| Pfad | Inhalt |
|---|---|
| `status` | Läuft der Stream, Sender, Titel, seit wann, Hörerzahl, letzter Fehler, Uptime |
| `events` | Umschaltungen, Senderausfälle, Stille, Abbrüche, Hänger, Neustarts, getrennte Hörer, stockende Wiedergabe |
| `stations` | Alle Sender mit Gewichtung, Spielzeit, Ausfällen, letztem Erfolg |
| `stats` | Summen pro Stunde oder Tag, gesamt und je Sender |
| `titles` | Gehörte Titel |
| `listeners` | Hörerzahl nach Geräteart und Netz, eine Messung pro Minute |
| `schema` | Beschreibt alle Endpunkte, Parameter, Felder, Ereignistypen und Gründe |

Welche Felder es gibt, steht vollständig in `schema`. Neue Felder und
Ereignistypen können dazukommen, unbekannte also nicht als Fehler behandeln.

Alle Zeitstempel sind ISO 8601 in UTC (`2026-01-31T12:00:00.000Z`). Jede Antwort
hat `ok` und `generated_at`. Hörer erscheinen nur als Anzahl
mit Geräteart, nie mit Adresse, Sender-Adressen ohne Zugangsdaten und Parameter.

## Beispiele

```bash
get schema
get status
get stations
get 'events?after=0&limit=500'
get 'stats?bucket=hour'                                    # letzte 24 Stunden
get 'stats?bucket=day&from=2026-01-01&to=2026-02-01'       # Januar, Tage in UTC
get 'titles?after=0'
get 'listeners?after=0'
```

Ein Ereignis:

```json
{
  "id": 61,
  "at": "2026-01-31T10:24:51.090Z",
  "type": "switch",
  "station": {"id": "swr3", "name": "SWR3"},
  "reason": "no_audio",
  "duration_seconds": 1.53,
  "listening": true,
  "data": {"from": {"id": "ffn", "name": "ffn"}, "buffered": false}
}
```

## Lückenlos abholen

Gilt für `events`, `titles` und `listeners`:

1. Mit `after=0` anfangen, `limit` höchstens 1000.
2. Einträge und `next_after` **in derselben Transaktion** speichern, `id` als
   Primärschlüssel. Dann schadet auch ein abgebrochener Abruf nicht.
3. Mit `after=<next_after>` weitermachen, solange `has_more` `true` ist.
4. Beim nächsten Lauf mit dem gespeicherten `next_after` fortsetzen.

IDs steigen und werden nie neu vergeben. Nach `id` sortieren, nicht nach `at`:
Stille und Abbrüche werden erst am Ende eingetragen, `at` ist aber ihr Beginn.

`db_id` mitspeichern. Ändert sie sich, ist die Datenbank neu: wieder bei
`after=0` anfangen. Ist `last_id` kleiner als das eigene `after`, wurde eine
ältere Sicherung zurückgespielt.

```bash
after=$(cat after.txt 2>/dev/null || echo 0)
while :; do
  page=$(get "events?after=$after&limit=1000") || exit 1
  jq -c '.events[]' <<<"$page" >> events.jsonl     # hier in die eigene Datenbank
  after=$(jq .next_after <<<"$page"); echo "$after" > after.txt
  [ "$(jq .has_more <<<"$page")" = true ] || break
done
```

`stats` hat keine IDs. Zeiträume mit `"complete": false` ändern sich noch, also
beim nächsten Mal erneut holen und überschreiben (Schlüssel: `bucket`, `start`,
Sender-ID). Höchstens 31 Tage pro Abruf bei `hour`, 366 bei `day`. Einmal pro
Minute abholen reicht, die Zähler werden nicht öfter geschrieben.

## Aussetzer untersuchen

| Ereignis | Bedeutung |
|---|---|
| `dropout`, `reconnect` | Der Sender lieferte nichts. `data.detail` nennt die Meldung von ffmpeg |
| `station_blocked` | Sender ausgefallen und für einige Minuten gesperrt |
| `silence`, `dead_air` | Der Sender schickt Ton, der ist aber still |
| `icecast_disconnect` | Verbindung vom Radio zu Icecast abgebrochen |
| `loop_stall` | Das Radio selbst hing. `data.during` nennt, was dabei geschah |
| `listener_left` | Ein Hörer ist weg. `reason: too_slow`: Icecast hat ihn getrennt, weil er zu weit zurücklag |
| `playback_stall` | Die Wiedergabe im Browser stockte, mit Dauer und Verbindungsart |
| `start` | Neustart. `data.downtime_seconds` ist die Ausfallzeit, auf eine Minute genau |

- `running: false` in `status` heißt: seit 30 Sekunden geht nichts mehr an
  Icecast. Ein noch andauernder Hänger steht erst danach in `events`, deshalb
  zusätzlich `status` überwachen.
- `playing` bedeutet nicht, dass Ton zu hören ist. Bei `state: stopped` läuft
  Stille, und `running` bleibt `true`.

### Lag es am Mobilfunk?

```bash
get 'events?after=0&limit=1000' | jq -c '.events[]
  | select(.type == "playback_stall" or .reason == "too_slow")
  | {at, type, duration_seconds, data}'
```

| Befund | Deutung |
|---|---|
| `playback_stall` mit `connection: cellular`, zur selben Zeit kein `loop_stall`, `dropout` oder `icecast_disconnect` | Wahrscheinlich Mobilfunk |
| `connection` und `connection_after` verschieden | Wechsel zwischen WLAN und Mobilfunk |
| `online: false` | Das Gerät hatte gar kein Netz |
| `listener_left` mit `too_slow` und `device: mobile` | Handy kam nicht hinterher. Eine angehaltene Wiedergabe kann dasselbe auslösen |
| Mehrere Geräte zur selben Zeit betroffen | Eher Radio, Icecast oder der eigene Internetanschluss |

`playback_stall` meldet nur die Startseite des Radios, keine anderen Player.
WLAN oder Mobilfunk nennt nur Chrome auf Android, sonst steht dort `unknown`.
Ohne Netz merkt sich die Seite die Meldung und schickt sie später, `at` bleibt
der echte Beginn. Über ein VPN sieht `network` zu Hause und unterwegs gleich aus.
Eine Seite, die beim Update schon offen war, meldet erst nach dem Neuladen.

`outcome: reconnected` heißt: Die Verbindung war weg, die Seite hat neu verbunden
(seit v1.33.0). `duration_seconds` ist die ganze Zeit ohne Ton.

## Grenzen

- Umschaltungen, Senderausfälle, Neustarts, Icecast-Abbrüche, Hänger und
  Hörerzahlen gibt es erst seit v1.32.0. `silence`, `dead_air` und `dropout`
  wurden aus der älteren Statistik übernommen, Stundensummen reichen weiter zurück.
- `listening_seconds` zählt nur Zeiten mit eingeschaltetem Sabbelfilter,
  `monitored_seconds` jede auf Lücken geprüfte Radiozeit.
- Ein Titel erscheint in `titles` erst rund 30 Minuten nach seinem Ende. Vorher
  kann sich der Eintrag noch ändern.
- `listener_left` lässt Verbindungen unter 2 Sekunden weg. Was endet, während das
  Radio selbst neu startet, wird nicht erfasst.
- Die Geräteart ist aus der Gerätekennung geschätzt.
- `playback_stall` kommt über das Web-Interface ohne Anmeldung herein. Wer es
  erreicht, könnte falsche Meldungen schicken.
- `listening` ist im Zweifel `true`, etwa wenn Icecast nicht antwortet.

## Fehler

Form wie oben: `{"ok": false, "error": "…"}`.

| Code | Bedeutung |
|---|---|
| 400 | Parameter unbekannt, doppelt oder ungültig |
| 401 | Token fehlt oder ist falsch |
| 403 | Absender nicht erlaubt oder Zugriff über einen Proxy |
| 404 | Lese-API aus oder Endpunkt unbekannt (Auswahl in `endpoints`) |
| 405 | Nur `GET` ist erlaubt |
| 503 | Datenbank gerade nicht lesbar, später wiederholen |
