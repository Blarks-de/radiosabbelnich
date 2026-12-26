# RadioSabbelNich fernsteuern (API v1)

Anleitung für Skripte und KI-Agenten. Alle Antworten sind JSON.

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
