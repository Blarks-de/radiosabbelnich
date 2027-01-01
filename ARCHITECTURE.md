# Architektur

## Inhaltsverzeichnis

- [Gesamtbild](#gesamtbild)
- [Audio-Pfad](#audio-pfad)
- [Rotation und Sender-Gewichtung (rotation.py)](#rotation-und-sender-gewichtung-rotationpy)
- [Prebuffering + Playout-Delay](#prebuffering--playout-delay)
- [Watchdog gegen tote Sender](#watchdog-gegen-tote-sender)
- [Sprache-Erkennung (VAD, speech_detector.py)](#sprache-erkennung-vad-speech_detectorpy)
- [Fingerprinting](#fingerprinting)
  - [Aufnahmen beim ZAPPEN (zap_recorder.py)](#aufnahmen-beim-zappen-zap_recorderpy)
  - [Trailer wiedererkennen (trailer.py)](#trailer-wiedererkennen-trailerpy)
  - [KI-Prüfung der Samples (sample_recorder.py, ai_review.py)](#ki-prüfung-der-samples-sample_recorderpy-ai_reviewpy)
- [Sender-Titel (now_playing.py)](#sender-titel-now_playingpy)
- [Album und Jahr (song_info.py)](#album-und-jahr-song_infopy)
- [Interpreten-Schutzliste (protection.py)](#interpreten-schutzliste-protectionpy)
- [Titel-Logbuch (logbook.py)](#titel-logbuch-logbookpy)
- [Statistik (stats.py)](#statistik-statspy)
- [Lückenprüfung (gaps.py)](#lückenprüfung-gapspy)
- [Sender-Infos (station_info.py)](#sender-infos-station_infopy)
- [Song-Erkennung (song_fingerprint.py)](#song-erkennung-song_fingerprintpy)
- [Logging](#logging)
- [Sender-Import](#sender-import)
- [Nachrichten-Pause (news_break.py)](#nachrichten-pause-news_breakpy)
  - [Werbeblock-Vorbuffering (ad_skip_prebuffer.py, seit 2026-08-21)](#werbeblock-vorbuffering-ad_skip_prebufferpy-seit-2026-08-21)
  - [Sprache-Gate für den Pause-Start (seit 2026-08-21)](#sprache-gate-für-den-pause-start-seit-2026-08-21)
- [Radio-/Musik-Modus (Top-Level-Fork)](#radio-musik-modus-top-level-fork)
- [Anhalten und Fortsetzen](#anhalten-und-fortsetzen)
- [Probehören](#probehören)
- [Fernsteuer-API (remote_api.py)](#fernsteuer-api-remote_apipy)
- [Ereignisprotokoll und Lese-API (events.py, read_api.py)](#ereignisprotokoll-und-lese-api-eventspy-read_apipy)
  - [Aussetzer beim Hörer (listener_watch.py)](#aussetzer-beim-hörer-listener_watchpy)
- [Musik-Library-Baukasten](#musik-library-baukasten)
- [STT-Sprachfilter (stt_filter.py)](#stt-sprachfilter-stt_filterpy)
- [Nächtlicher Sender-Scan (night_scan.py)](#nächtlicher-sender-scan-night_scanpy)
- [Config-Seite](#config-seite)
- [Media Session (Medientasten, "Aktuelle Wiedergabe")](#media-session-medientasten-aktuelle-wiedergabe)
- [Mehrsprachiges Web-Interface (i18n.py)](#mehrsprachiges-web-interface-i18npy)
- [Freiwillige Meldung (usage_report.py)](#freiwillige-meldung-usage_reportpy)
- [Automatische Update-Prüfung (update_check.py)](#automatische-update-prüfung-update_checkpy)
- [Docker: Host- vs. Container-Layout](#docker-host--vs-container-layout)
- [TLS/HTTPS (optional, `TLS_CERT_FILE`/`TLS_KEY_FILE` in `.env`)](#tlshttps-optional-tls_cert_filetls_key_file-in-env)
- [Auffindbarkeit im Heimnetz (dlna_server.py)](#auffindbarkeit-im-heimnetz-dlna_serverpy)
- [Sicherheitsmodell](#sicherheitsmodell)
- [Offene Punkte](#offene-punkte)

Dieses Dokument ist die **einzige, vollständige** Beschreibung der
RadioSabbelNich-Architektur — Diagramme und die dazugehörigen
Begründungen ("warum genau so, warum ein naheliegender Ansatz
nachweislich nicht funktioniert hat") stehen **nur hier**, nicht mehr
zusätzlich in `CLAUDE.md`. Wer an einem der unten genannten Module
arbeitet, liest den passenden Abschnitt **vor** der Änderung.

Abgrenzung zu den anderen Doku-Dateien (hierarchisch, keine
Doppelung — jede Information hat genau einen Ort):

- **`README.md`** — Nutzersicht: was das Projekt tut, Setup, Bedienung,
  Konfigurationswerte, vollständige Datei-Tabelle. Kein Architektur-Wissen.
- **`ARCHITECTURE.md`** (dieses Dokument) — wie und warum das System so
  gebaut ist, inklusive aller offenen/bekannten Baustellen.
- **`CLAUDE.md`** — Meta-Regeln fürs Arbeiten in diesem Repo (Sprache,
  Doku-Pflege, Versionierung, Test-Muster ohne Live-Deployment
  anzufassen, Sicherheitspolicy). Verweist für Architektur hierher,
  enthält selbst keine architekturbeschreibenden Inhalte mehr.
- **`SESSION.md`** — chronologisches Arbeitsprotokoll mit echten
  Messwerten pro Arbeitseinheit; die Historie *hinter* den hier
  beschriebenen Entscheidungen.

## Gesamtbild

Ein einziger Python-Prozess, zwei Akteure, geteilter In-Memory-Zustand —
kein IPC, kein Datei-Polling zwischen den beiden:

```mermaid
flowchart TB
    subgraph Proc["Ein Python-Prozess"]
        direction TB
        subgraph ML["Hauptloop — radiosabbelnich.main() (~1×/s)"]
            direction TB
            A["StreamSource / PrebufferedSource<br/>(ffmpeg: Analyse-Pipe mono + Playback-Pipe stereo)"]
            B["Klassifikation<br/>(VAD/Heuristik + Fingerprint + STT)"]
            C["Switch-/Streak-Logik, Watchdog,<br/>Nachrichten-Pause, Radio/Musik-Fork"]
            D["Playout-Deque → write_audio()"]
            A --> B --> C --> A
            C --> D
        end
        subgraph WS["Webserver-Thread (Daemon) — webui.start_server()"]
            E["ThreadingHTTPServer :5000<br/>Player-/Config-/Musik-Seite + JSON-API"]
        end
        S[("SwitcherState<br/>lock-geschützt, In-Memory")]
        ML <-. "request_* setzen / pop_* abholen" .-> S
        WS <-. "request_* setzen, Status lesen" .-> S
    end
    Disk[("stations.json / settings.json<br/>(stations_store / settings_store)")]
    Disk --> ML
    Disk <--> WS
    D --> Icecast[["Icecast-Container :8000"]]
    Icecast --> Hoerer(("Hörer"))
```

**Kommunikationsmuster request/pop**: der Webserver-Thread setzt ein Flag
(`request_switch`, `request_reload`, `request_skip`,
`request_music_play/_stop/_skip`, `request_filter_toggle`,
`request_mode_change`, …), der Hauptloop holt es einmal pro Durchlauf ab
(`pop_*`) und führt die Aktion aus. Grund: nur der Hauptloop darf
`source`/`current` und die Streak-Buchhaltung anfassen — direktes
Umschalten aus dem Webserver-Thread würde Puffer-Übergabe und Sprach-Streak
inkonsistent machen. Reine Status-/Info-Werte, die nur der Hauptloop kennt
und die Web-UI nur anzeigt (kein Auslösen einer Aktion), laufen dagegen
einfach als Setter/Property in die Gegenrichtung — `set_stt_status()`,
`set_speech_probability()` (Rohwert der Klassifikation fürs
"Bullshitometer" auf der Startseite). Ein dritter, noch einfacherer Fall
ist `host_paths` (Konstruktor-Parameter von `webui.start_server()`, NICHT
Teil von `SwitcherState`): rein statische Werte aus `.env`
(`NEWS_MP3_FOLDER_HOST`/`VOSK_MODEL_FOLDER_HOST`), einmalig beim Start
durchgereicht, damit die Config-Seite den echten Host-Pfad neben dem
Container-Pfad anzeigen kann — der Container kennt den Host-Pfad sonst
grundsätzlich nicht (Docker übersetzt Host→Container-Pfad nur einmalig
beim Anlegen des Containers). Deshalb gibt es dafür bewusst keinen
Auswahl-/Browse-Dialog: der könnte ohnehin nur Container-Pfade zeigen,
echter Host-Zugriff gäbe es nur über volle Host-Filesystem- oder
Docker-Socket-Freigabe — beides ein Sicherheitsrückschritt angesichts des
authlosen Web-Interfaces (siehe "Sicherheitsmodell" unten).

`stations.json`/`settings.json` sind die Quelle der Wahrheit,
`SwitcherState` ist nur ein Cache für die laufende Rotation. Deshalb liest
die Config-Seite bewusst frisch von der Platte
(`GET /api/config/stations` → `stations_store.load_all()`), während der
Hauptloop erst beim nächsten `pop_reload_request()` nachzieht. Sender
werden immer über ihre stabile `id` referenziert, nie über eine
Listenposition — die Reihenfolge liefert der Fahrplan (siehe "Rotation und
Sender-Gewichtung"). Hinzufügen/Löschen/Deaktivieren darf die laufende Wiedergabe
nicht durcheinanderbringen.

## Audio-Pfad

Ein ffmpeg-Prozess pro Quelle, zwei Ausgänge — Analyse und Ausstrahlung
laufen parallel auf demselben Rohdaten-Strom, nicht nacheinander:

```mermaid
flowchart LR
    URL[["Sender-URL"]] --> FF["ffmpeg"]
    FF -->|"pipe:1, mono PCM"| Analyse["Analyse:<br/>VAD/Heuristik, Fingerprint, STT-Sampling"]
    FF -->|"2. Pipe, stereo PCM"| Deque["Playout-Deque<br/>(prebuffer_seconds tief)"]
    Deque -->|"push_and_drain(), 1 Push + max. 1 Pop pro Tick"| Write["write_audio()"]
    Write --> IC[["IcecastOutput"]]
```

`read_window()` liest beide Pipes parallel per `select` — läuft eine voll,
blockiert ffmpeg und die andere bekommt auch nichts mehr (der Timeout dort
verhindert nur, dass eine tote Quelle den einzelnen Read blockiert; gegen
die Endlosschleife drumherum hilft der Watchdog, siehe unten).
`IcecastOutput` besteht über Senderwechsel hinweg (Hörer merkt keinen
Verbindungsabbruch), nur die `StreamSource` wird getauscht. Analyse ist
mono, Ausstrahlung stereo — wer am Audio-Pfad arbeitet, muss beide Seiten
bedienen. Audio verlässt den Prozess ausschließlich über `write_audio()`
(aufgerufen aus `push_and_drain()` bzw. direkt aus `quick_forward()` im
Passthrough-Fall) — `output.write()` direkt aufzurufen würde die
Playout-Deque komplett umgehen.

**VU-Meter im Web-Interface (seit 2026-08-20):** rein lesend auf dem
bereits gelesenen `pcm`-Mono-Array obendrauf, ohne `read_window()`/die
Pipe-Timing-Logik selbst anzufassen. `sub_window_dbfs()` zerlegt das
1-Sekunden-Fenster in `VU_SLICES_PER_WINDOW` (10) Teilstücke und liefert
pro Teilstück den RMS-Pegel (`window_dbfs()`, ursprünglich für den
Totluft-Watchdog gebaut). Der Hauptloop reicht die Liste an
`state.set_audio_levels()` durch (kein `_version`-Bump — kontinuierlicher
Wert, gleiches Muster wie `speech_probability`), `/api/status` liefert sie
als `audio_levels_dbfs`. Läuft im **Radio-** UND im **Musik-Zweig** (beide
lesen `pcm` über dieselbe `StreamSource.read_window()`), im Radio-Zweig
bewusst außerhalb des `news_break_active`-Gates des Totluft-Watchdogs —
der Pegel soll auch während einer News-Break-MP3 aktualisiert werden.
Frontend-seitig animiert ein 100ms-Tick durch die 10 Werte, damit sich der
Balken trotz nur 1×/Sekunde eintreffender Daten flüssig bewegt, statt
1×/Sekunde zu springen.

## Rotation und Sender-Gewichtung (rotation.py)

```mermaid
flowchart LR
    W["aktive Sender + weight"] --> C["build_cycle(): Runde,<br/>jeder w+1-mal"]
    C --> R["Rotation: Position"]
    R -->|candidates| S["do_switch() / Weiter"]
    R -->|upcoming| P["prebuffer_targets()"]
    L["Hauptloop: note_listened()"] --> H["History"] --> Z["Zurück"]
```

**Fahrplan statt Zufall.** Gewichteter Zufall mit Sperre der zuletzt
gespielten Sender deckelt ausgerechnet die hoch gewichteten: simuliert mit
21 Sendern kam Gewicht 9 nur 4,2-mal so oft wie 0 (ohne Sperre, nur ohne
direkte Wiederholung: 6,9-mal). Der Fahrplan hält 10 genau ein und macht die
Vorpufferung trivial: gepuffert wird, was als Nächstes dran ist.

**Aufbau.** Jeder Sender verteilt seine w+1 Plätze gleichmäßig, versetzt um
seinen alphabetischen Rang. Bei lauter 0 ist die Runde dadurch genau die
alphabetische Liste, ohne Sonderweg. Verbleibende Doppelungen werden in eine
Lücke verschoben; das geht immer, solange niemand mehr als die Hälfte der
Plätze hält, deshalb wird darauf gekappt.

**Position.** Nur der Hauptloop bewegt sie (`sync()`): auf den nächsten Platz
des laufenden Senders. Damit zählen auch manuelle Wechsel, ohne eigenen Pfad.
Der Webserver liest nur. `candidates()` liefert jeden Sender einmal, den
laufenden zuletzt — sonst würde ein mehrfach gelisteter Sender in derselben
Suche erneut geprüft.

**Historie.** `note_listened()` läuft am Anfang jedes Durchlaufs, sieht also
nur Sender, auf denen eine Suche stehen geblieben ist, nicht die in
`do_switch()` verworfenen. "Zurück" schneidet die Historie ab, statt
anzuhängen, sonst pendelte ein zweiter Klick wieder nach vorn. Sie lebt nur
im Speicher; nach einem Neustart gilt der alphabetische Vorgänger.

**Statistik.** "Zapps pro Stunde" teilt durch die Hörzeit des Senders und
verschiebt sich durch Gewichtung nicht. Top-Songs zählen, was lief, und damit
mehr von stark gewichteten Sendern.

## Prebuffering + Playout-Delay

`PrebufferedSource` hält pro Sender eine eigene `StreamSource` plus
Reader-Thread und einen Ringpuffer der letzten `prebuffer_seconds`
Sekunden (fenstergenau: zwei parallele Deques mit `maxlen`, kein
konkateniertes Array). Seit 2026-08-06 ist dieser Puffer nicht nur ein
Vorrat für die Wechsel-Übergabe, sondern gleichzeitig ein echtes
**Playout-Delay** für den GERADE laufenden Sender: Klassifikation passiert
dadurch **vor** der Ausgabe, nicht danach — ein frisches Fenster wird
hinten an die `playout`-Deque angehängt, klassifiziert, und erst wenn die
Deque über `prebuffer_seconds` hinausgewachsen ist, wird vorne das älteste
Fenster ausgegeben. Ein Push, höchstens ein Pop pro Durchlauf — dadurch
bleibt die Ausgabe im Realzeit-Takt.

```mermaid
flowchart TB
    subgraph Kandidaten["Hintergrund-Kandidaten (PrebufferedSource, je eigener Reader-Thread + Ringpuffer)"]
        K1["Sender B"]
        K2["Sender C"]
        K3["Sender D"]
    end
    Cur["Laufender Sender A<br/>playout-Deque"] -->|"push_and_drain(), 1×/Tick"| Out[["Icecast"]]
    K1 -.->|"promote() bei manuellem Wechsel:<br/>Fensterliste + weiterlaufende Quelle"| Cur
    K1 -.->|"adopt_windows() bei Rotation zu vorgewärmtem Sender:<br/>Deque auf einen Schlag, höchstens Zieltiefe"| Cur
```

Wechsel zu einem **vorgewärmten** Kandidaten übernimmt dessen komplette
Fensterliste auf einen Schlag (`adopt_windows()`) und gibt das älteste
Fenster sofort aus (sonst käme es erst ein Lesefenster plus Puffer-Aufräumen
später) — danach läuft der Drain ohne Lücke weiter. Die gehaltene Tiefe ist
`min(übrige Fenster, Zieltiefe)`: ein erst teilweise gefüllter Puffer
wird NICHT aufgefüllt (das wäre Stille, bei einem Fenster fast die volle
Verzögerung), sondern behält bis zum nächsten Wechsel den kürzeren Vorlauf.
Kein Bridge-Timing
nötig (die frühere `promote_bridge()`/`stereo_tail()`-Mechanik ist damit
komplett entfallen). Wechsel zu einem **nicht vorgewärmten** Sender
(`reset_playout()`) schaltet auf reinen Passthrough (kein Delay, sofortige
Ausgabe) — ein lückenloser Sprung von 0 auf volle Verzögerung ist ohne
Zeitdehnung nicht möglich, deshalb bewusst als Grenze akzeptiert. Diese
Fälle sind selten (nur außerhalb der nächsten `prebuffer_count` Sender in
der Rotation oder im Notfall, wenn alle Kandidaten-Puffer selbst tot sind).

Drei harte Regeln bei `PrebufferedSource`:

1. **Eine Pipe hat genau einen Leser.** `promote()`/`stop()` joinen den
   Reader-Thread; überlebt er den Join, wird die Quelle als `dead`
   markiert und verworfen statt übernommen.
2. **`pb.stop()` blockiert den Hauptloop** (bis ~9 s pro Quelle, weil es
   auf ein laufendes `read_window()` wartet). `sync_prebuffer()` läuft
   einmal pro Durchlauf — dort keine weiteren blockierenden Operationen
   einbauen.
3. **Audio verlässt den Prozess ausschließlich über `write_audio()`**
   (siehe Audio-Pfad oben).

**Kasten "Parallel gepuffert".** `buffered_rows()` liest nur: Titel kommen aus
`source.song` der Puffer, die ihren Stream ohnehin selbst lesen (liest ffmpeg
direkt, bleibt die Zeile ohne Titel). Der Hauptloop legt die Zeilen als Feld
`buffered` in `/api/status` ab, mit Versionssprung nur bei Änderung, also über
den vorhandenen Long-Poll. Nach einem manuellen Wechsel werden sie **vor**
`sync_prebuffer()` veröffentlicht, weil dessen `stop()`-Aufrufe Sekunden
dauern können; neue Plätze stehen so lange ohne Titel da.

**Verlassener Sender.** Nach einem manuellen Wechsel beendet
`switch_to_station(keep=…)` die alte Quelle nicht, sondern übergibt sie samt
Playout-Deque (`take_over()`) an eine `PrebufferedSource`: keine neue
Verbindung, und der Rücksprung setzt beim noch nicht gehörten Audio an. Sie
belegt den ersten der `prebuffer_count` Plätze (`prebuffer_targets(keep_id=…)`),
`do_switch()` bleibt beim Fahrplan, und der Platz verfällt beim nächsten
Wechsel. Nicht nach automatischen Wechseln (dort wurde geredet), nicht aus der
Pausen-MP3 und nicht bei hängender Quelle.

**Klick auf eine Zeile** (`/api/switch` mit `"from": "buffer"`): Ist die Quelle
tot, auch wenn `sync_prebuffer()` sie erst im selben Durchlauf aussortiert hat,
wird **nicht** frisch verbunden; `switch_error` meldet es. Der Klick auf die
Senderliste verbindet dagegen wie bisher neu. Kein manueller Wechsel zählt als
Zapp.

`sync_prebuffer()` startet gestorbene Puffer **nicht** selbst neu, sondern
gibt deren IDs zurück; der Hauptloop sperrt sie (siehe Watchdog) — sonst
gäbe es bei einer dauerhaft toten URL einen ffmpeg-Spawn pro Sekunde.

Ändert sich `prebuffer_seconds`/`prebuffer_count` über `/config` während
die `playout`-Deque primed ist, wird sie verworfen (Reset auf Passthrough)
statt auf die neue Zieltiefe umgerechnet — aus demselben Grund wie oben
(kein gapless Übergang zwischen zwei Zieltiefen). Die Nachrichten-Pause
resettet die Deque ebenfalls explizit (siehe unten).

## Watchdog gegen tote Sender

`dead_until` (Sender-ID → Ablaufzeitpunkt) im Hauptloop wird aus vier
Quellen gespeist: `STREAM_FAILURE_LIMIT` leere Reads des laufenden
Senders, anhaltende Stille des laufenden Senders (s.u.), ein im
Hintergrund gestorbener Puffer, oder ein Kandidat, der beim
Durchprobieren nichts liefert. `do_switch()` und `prebuffer_targets()`
überspringen gesperrte Sender; der Fahrplan selbst bleibt unverändert,
damit nicht alle Pufferpositionen verrutschen. Manuelles Umschalten
hebt die Sperre auf, und sind *alle* Sender gesperrt, werden die Sperren
verworfen statt hängenzubleiben. `mark_dead_and_switch()` bündelt "sperren
+ ggf. alle Sperren aufheben + weiterschalten" für beide unten
beschriebenen Watchdog-Zweige an einer Stelle.

Ohne diesen Mechanismus legte historisch ein einziger toter Sender den
Player für 8,5 Stunden still — Grund, warum Switch-Logik und Pufferung
diese Pfade immer mitdenken müssen.

**Totluft-Erkennung (seit 2026-08-20):** Der Leere-Reads-Zähler oben
erkennt nur, wenn eine Quelle *gar keine* Daten mehr liefert. Ein Sender
kann aber technisch einwandfrei verbunden bleiben und trotzdem nur noch
Stille/Rauschen senden (senderseitiges Problem, real beobachtet bei
Hamburg Zwei) — dagegen hilft der Leere-Reads-Check nicht, `pcm.size`
bleibt > 0. Deshalb misst `window_dbfs()` den RMS-Pegel jedes
Analysefensters; bleibt er `SILENCE_DURATION_LIMIT` (30s) am Stück unter
`SILENCE_DBFS_THRESHOLD` (-50dBFS), greift derselbe `dead_until`-
Mechanismus wie beim Leere-Reads-Watchdog. Schwelle/Dauer bewusst
grosszügig gewählt (gemessen: normaler Sender ~-18dBFS im Mittel, eine
real beobachtete Totluft-Quelle durchgehend ~-75dBFS) — eine kurze
Sprechpause oder ein leiser Songausklang soll keinen Fehlalarm auslösen.
Läuft während einer Nachrichten-Pause (`news_break_active`), ist der
Check ausgesetzt: `current` zeigt dabei weiter auf den *pausierten* echten
Sender, eine leise Stelle in der News-MP3 darf den nicht fälschlich als
tot markieren. Bewusst NICHT gemacht: Kandidaten beim Durchprobieren in
`do_switch()` auf Stille zu prüfen (nur auf Sprache) — trifft die
Auto-Suche doch einmal eine ebenfalls stille Quelle, korrigiert sich das
von selbst beim nächsten Durchlauf des Totluft-Watchdogs, zusätzliche
Komplexität an der Stelle schien den Nutzen nicht wert.

## Sprache-Erkennung (VAD, speech_detector.py)

`SpeechDetector` ist eine einzige, im Hauptloop gehaltene Instanz um
Silero VAD herum (`classify()`-Closure in `main()`, Fallback auf die
Signal-Heuristik `classify_window()`, falls `silero-vad-lite` fehlt oder
scheitert). **Jeder echte Wechsel des klassifizierten Audiostroms ruft
`detector.reset()` auf**, bevor das erste Fenster des neuen Stroms
klassifiziert wird — bei `switch_to_station()`, in `do_switch()` vor jeder
Kandidaten-Klassifikation (gepuffert wie frisch), beim Rekonnekt nach
Stream-Ausfall und beim Musik→Radio-Übergang. Zwei unabhängige Gründe,
warum das nötig ist, nicht nur einer:

1. `self.leftover` sind Resample-Reste des vorigen Fensters — ohne Reset
   landen sie im ersten Fenster des neuen Streams und verzerren dessen
   erste VAD-Auswertung.
2. `SileroVAD.process()` hält zusätzlich einen rekurrenten Modellzustand
   über aufeinanderfolgende `process()`-Aufrufe, den die C-Erweiterung
   NICHT über eine eigene `reset()`-Methode freigibt — der einzige Weg,
   ihn loszuwerden, ist ein frisches `SileroVAD`-Objekt (klein/billig
   genug für einen Reset pro Streamwechsel).

Ohne (2) würde eine reine `leftover`-Bereinigung nicht reichen — ein
naheliegender Ansatz, der bei genauerem Blick in die Bibliotheks-API
nicht funktioniert hätte. Relevant vor allem, sobald mehr als ein
Audiostrom gleichzeitig klassifiziert wird (z.B. ein zusätzlicher
Hintergrund-Detector): der muss eine EIGENE `SpeechDetector`-Instanz
bekommen, kein Teilen der Hauptloop-Instanz — sonst vermischen sich
Leftover/Modellzustand beider Ströme.

## Fingerprinting

`fingerprint.py` lernt jeden Sprach-Clip, der keinen Treffer erzeugt — die
DB wächst also im Betrieb (kein Pruning, siehe "Offene Punkte" unten).
Matching läuft per Constellation-Map mit Delta-Konsistenz;
`MIN_HASH_MATCHES` trennt echte Treffer (gemessen: hunderte) von
Zufallstreffern (gemessen: ≤7). Die `FingerprintDB`-Connection gehört dem
Hauptloop; `delete_clip()`/`clear_all()` öffnen aus dem Webserver-Thread
bewusst eigene kurzlebige Connections, weil sqlite3-Connections nicht
thread-übergreifend sicher sind — dasselbe Muster wie bei
`music_query.py`/`music_scan.py` (siehe Musik-Library-Baukasten unten).

### Aufnahmen beim ZAPPEN (zap_recorder.py)

```mermaid
flowchart LR
    B["Browser: ZAPPEN<br/>+ Rückstand des Players"] --> H[Hauptloop]
    H -- "snapshot(), nur Verweise" --> J[Aufnahme im Speicher]
    H -- umschalten --> U[nächster Sender]
    U -- "save()" --> T["Thread zap-rec<br/>ffmpeg, nice 15"]
    J --> T --> D[(data/zapp_aufnahmen)]
```

- **Nichts davon liegt vor dem Umschalten**, außer dem Kopieren einer Liste mit
  Verweisen. Fenster werden einzeln an ffmpeg geschrieben: 9 MB am Stück zu
  kopieren hielte den Hauptloop auf.
- **Zwei Stellen statt einer.** Der Loop liest dem Hörer um den Playout-Delay voraus,
  der Player hinkt noch einmal hinterher. Nur der Browser kennt seinen Rückstand
  (`buffered` minus `currentTime`). Was zwischen Icecast und Browser unterwegs ist,
  fehlt darin.
- **`adopt()`:** Ein vorgepufferter Sender bringt Ton mit, den der Hörer erst noch
  hört. Ohne ihn fehlte der Anfang der Aufnahme.
- **Eigener Ringpuffer** statt dem von `sample_recorder.py`: Beide laufen unabhängig
  und lassen sich einzeln abschalten.

### Trailer wiedererkennen (trailer.py)

```mermaid
flowchart LR
    Z[(data/zapp_aufnahmen)] --> G["scripts/trailer_pruefung.py<br/>auf dem Host, von Hand"]
    G -- "Kategorie, Anfang" --> A[("gemini.db")]
    Z --> P["Seite /trailer"]
    A -. "erst nach 20 Markierungen" .-> P
    P -- "Ja des Nutzers" --> D[("trailer.db")]
    H[Hauptloop] -- "Fenster, put_nowait" --> W["Thread trailer<br/>jede Sekunde die letzten 3 s"]
    D -- "Index im Speicher" --> W
    W -- "Treffer mit Ton" --> D
```

- **Probebetrieb:** `TrailerWatch` hat keinen Weg zurück in den Hauptloop. Umschalten
  kommt erst, wenn beurteilte Treffer `THRESHOLD` festlegen. Notiert wird schon ab
  `NOTE_FROM`, sonst sähe man nicht, was knapp darunter liegt.
- **Eigene Datenbank statt `fingerprints.db`:** Dort landet automatisch Gelerntes,
  hier nur Bestätigtes. Verglichen wird außerdem ständig, nicht erst bei Sprache. Ein
  versehentlich gelernter Song würde sonst jedes Mal weggeschaltet.
- **Zwei Datenbanken, je ein Schreiber:** Container (root) und Skript (Nutzer) kämen
  sich sonst bei Rechten und Sperren in die Quere.
- **Der Hauptloop reicht nur Fenster herein.** Kommt der Thread nicht nach, fallen sie
  weg. Ohne bestätigte Trailer kostet es nichts.
- **Gelernt werden 5 s ab dem ersten Ton.** Mit 3-s-Fenstern steht ein Treffer damit
  schon wenige Sekunden nach Beginn fest.
- **Verdeckte KI-Antworten:** Der Server liefert sie erst nach `BLIND_MARKS`
  Markierungen aus. Mit Vorschlag markiert, würde die KI an sich selbst gemessen.
- **`snap()`:** Gemini nennt keine Genauigkeit für Zeitangaben. Der genannte Anfang
  rückt deshalb auf den deutlichsten Klangwechsel im Umkreis von 3 s. Ob das hilft,
  zeigt `genauigkeit` (roh und eingerastet nebeneinander).

### KI-Prüfung der Samples (sample_recorder.py, ai_review.py)

Testlauf, ob eine audiofähige KI Fehlerkennungen findet. Drei Teile, die nur
über `data/ki_test/` verbunden sind:

```mermaid
flowchart LR
    L[Hauptloop] -- Fenster, Sample, Umschalten --> R[SampleRecorder-Thread]
    R -- FLAC + aufnahmen.db --> D[(data/ki_test)]
    S[scripts/ki_pruefung.py auf dem Host] -- Auswahl, KI-Urteile --> D
    S <--> G[Gemini, auf Wunsch OpenAI]
    W[Testseite /ki-test] -- Urteile des Nutzers --> D
```

- **Der Rekorder hört nur mit.** Jede seiner Methoden fängt alle Fehler und
  schaltet ihn dann ab; ffmpeg und SQLite laufen im eigenen Thread. Ein Test fährt
  den Hauptloop mit und ohne ihn und vergleicht Zapps, Clip-Datenbank und Ausgabe.
- **`last_switch_time` steckt im Schlüssel des Ringpuffers.** Sender und Quelle
  allein reichen nicht: Ein Wechsel kann beim selben Sender auf derselben
  `StreamSource` enden, dann hinge alter Ton am neuen.
- **"Neu gelernt" erkennt nur die Clip-Nummer.** `match_or_learn()` gibt auch dann
  `None` zurück, wenn es mangels Merkmalen nichts gelernt hat.
- **Unklare Erkennungsart wird verworfen:** Reißt der Ton ab, während noch geredet
  wird, ist offen, ob umgeschaltet worden wäre.
- **Der API-Schlüssel bleibt auf dem Host.** Der Container bekommt ihn nicht, denn
  die Weboberfläche hat keine Anmeldung.
- **Kein Ausweichen auf einen anderen Anbieter.** OpenAI kostet Geld, deshalb
  entscheidet allein `KI_ANBIETER`. Fehlt der Schlüssel des gewählten, bricht das
  Skript ab, auch wenn der andere vorhanden ist.
- **Erschöpfte Kontingente sind kein Fehler:** Bei Gemini wartet das Skript eine Minute
  oder bis Mitternacht pazifischer Zeit. Google nennt die Limits des kostenlosen
  Tarifs nur in AI Studio, daher sind sie einstellbar. Ausnahme ist "limit: 0", sonst
  würde es ewig warten. Bei OpenAI heißt 429 oft "Guthaben leer", das bricht ab.
- **OpenAI über die Responses API mit `gpt-6.3-astra`:** Nur dieses Modell hat laut Doku
  Audio-Eingabe und Structured Outputs. FLAC nimmt es nicht, daher WAV; den Kopf
  schreibt Python, weil ffmpeg in einer Pipe die Länge nicht nachtragen kann.
- **Blind heißt serverseitig blind:** `/api/ki-test` enthält für offene Samples weder
  KI-Urteil noch Erkennungsart. Das erste Urteil des Nutzers ist endgültig.
- Die KI bekommt die ganze Aufnahme und zusätzlich den herausgeschnittenen
  Abschnitt, damit sie ihn nicht anhand von Zeitangaben suchen muss.
- Ausgewählte Aufnahmen werden kopiert, die Originale fallen dem Limit zum Opfer.

## Sender-Titel (now_playing.py)

```mermaid
flowchart LR
  S[Stream] -->|HTTP + Icy-MetaData| F[icy-feed-Thread<br/>in StreamSource]
  F -->|Audio, stdin| FF[ffmpeg]
  F -->|StreamTitle| T[source.song]
  T --> H[Hauptloop] --> W[SwitcherState / WebUI]
  B[flow.json] -.nur Songdauer, BOB.-> T
  F -.kein Audio erhalten.-> D[ffmpeg liest die URL selbst]
  D -.kurze ICY-Abfrage.-> W
```

**Warum Python den Stream selbst holt** (alle http/https-Adressen ohne
Playlist-Endung):

- Viele Sender nennen direkt nach dem Verbinden nur ihren Namen (BOB, R.SH,
  ANTENNE BAYERN, 80s80s, Spreeradio, Rockland ...), der Song folgt erst
  danach. Beim Titel-Check am 2026-11-29 fand die Kurzabfrage bei 11 von 21
  Sendern in 0 von 3 Versuchen einen Song, mitgehört lieferten 20 von 21.
- `flow.json` (BOB) taugt nicht als "läuft gerade": es eilt dem Ton einer
  frischen Verbindung um 47 s bzw. 75 s voraus, nach zwei Stunden um bis zu
  120 s.
- Die Verzögerung wächst je Verbindung. Titel und Ton aus derselben
  Verbindung passen trotzdem, und es kostet keine zusätzliche Bandbreite.

**Rückfall**: Kam über Python gar kein Audio (Playlist/HLS ohne passende
Endung, TLS-/Verbindungsfehler, "ICY 200 OK"-Server), startet
`read_window()` dieselbe Adresse mit ffmpeg direkt (`direct=True`) -- ohne
Wartezeit für den Watchdog. `reads_titles` sagt dem Rest, welcher Weg läuft.
urllib prüft TLS-Zertifikate strenger als ffmpeg; auch das fängt der Rückfall.

**Invarianten**: `source.song` gehört zur Quelle und wandert beim Befördern
eines Vorpuffers mit. Ein alter Feed-Thread darf nach `stop()`/`start()`
nichts mehr überschreiben. Die BOB-Dauerabfrage läuft in einem eigenen Thread,
damit sie das Audio nie anhält. Bricht der Feed später ab, schließt er ffmpegs
stdin; den Rest erledigt der vorhandene Watchdog.

**Rohtext und geprüfter Song sind getrennt**: `/api/status` liefert
`radio_text` (reine Anzeige) und `now_playing` (nur was `split_song_title()`
als "A - B" durchlässt). Schutzliste, Logbuch und Lernen dürfen nie
`radio_text` lesen. Der Filter verwirft nur eindeutige Fälle, weil Wörter
wie "Radio", "Live" oder "Hit" in echten Titeln vorkommen. Die Reihenfolge
der beiden Teile ist nicht verlässlich (NDR sendet "Titel - Interpret").
Cache-, AcoustID- und manuelle Titel zeigt die Radio-Box nicht, solange der
Fingerprint-Cache unkalibriert ist.

**Grenzen**: Der erste Titel nach dem Verbinden gehört zu einem schon
laufenden Song, sein Verfall liegt entsprechend zu spät (der nächste
Titelwechsel ersetzt ihn). Playout-Delay und Hörer-Puffer werden nicht
eingerechnet; maßgeblich ist das Audio, das die Erkennung gerade analysiert.

## Album und Jahr (song_info.py)

Reine Anzeige zum Sender-Titel. `get()` blockiert nie und fragt zwei
Quellen in getrennten Hintergrund-Threads. Getrennt, weil der einzelne
MusicBrainz-Thread zwischen Versuchen bis zu 30 s schläft und erst danach merkt,
dass ein anderer Song gefragt ist; iTunes darf darauf nicht warten:

1. **iTunes** (`_quick`): antwortet in rund 0,1 s und wird sofort angezeigt. Die
   Suche nennt oft Sammelalben/Soundtracks, deshalb holt ein zweiter Abruf
   (`lookup`) die Daten der Alben: Das früheste, dessen Name nicht nach Sampler,
   Live oder Single klingt, ist das Original. Eine Suche deckt beide
   Reihenfolgen ab ("Titel - Interpret"-Sender). Nennt iTunes hinter dem
   Interpreten noch Begleitband oder Partner, gilt das als Treffer.
2. **MusicBrainz** (`_cache`): kennzeichnet Studioalben und ersetzt die
   iTunes-Angabe, außer es kennt kein Album. Weist unter Last viele Suchen mit
   503 ab (21 von 32 am 2026-11-29, 6 von 8 am 2026-12-27), daher gestaffelte
   Wiederholungen und nach Aufgabe 5 Minuten Ruhe; iTunes bleibt so lange
   stehen. Hat iTunes die Reihenfolge geklärt, wird nur diese gefragt.

**Nicht Deezer**: nennt meist die Daten der Neuauflagen. Albumregel für beide:
keine Zukunftsdaten, höchstens 8 Jahre nach der Erstveröffentlichung, sonst nur
das Jahr.

**Pausen-MP3s** (`complete_tags()`, aufgerufen in `_build_status()`): füllt nur
Lücken in den Datei-Tags, rein für die Anzeige. Ein Album aus der Datei
bleibt immer stehen und bekommt nur dann ein Jahr, wenn die Suche dasselbe Album
nennt. Live-, Unplugged- und Akustikfassungen werden nicht gesucht, das
Studioalbum wäre dort falsch. Der Player-Modus zeigt weiter nur die Datei-Tags.

**Tags nachtragen** (`mp3_tagger.py`, Option `news_break.tag_missing`, Default
AUS): füllt nur leere Felder, benennt nie um. Anders als die Anzeige wartet es
auf MusicBrainz (`final_answer()`), weil Falsches in der Datei stehen bliebe.
Der Thread sucht auch ohne offene Seite, aber nur, solange die MP3 läuft: es
gibt nur einen Suchplatz (`_wanted`), und der gehört danach dem Radiosong.
Geschrieben wird erst nach dem Stück, denn ffmpeg liest sonst noch, und über SMB
lässt sich eine offene Datei nicht ersetzen. Nie direkt ins Original: Kopie im
selben Ordner, Vergleich der Tondaten, dann `os.replace()`. ID3v2.3 bleibt v2.3
(mutagen schriebe sonst v2.4, das ältere Geräte nicht lesen). Der Mount ist
`:ro`, außer `NEWS_MP3_MODE=rw` steht in `.env`. Die letzten drei Ergänzungen
gehen 15 Minuten lang als `tags_added` an die Startseite, nur im Speicher.

## Interpreten-Schutzliste (protection.py)

Zweck: Redet die Moderation in einen Song eines Lieblingsinterpreten hinein,
soll nicht weggeschaltet werden.

```mermaid
flowchart TD
  T[Zap-Auslöser: Moderation / Jingle / Deutsch-Skip] --> P{geschützter Interpret<br/>laut Sender?}
  P -- ja --> B[bleiben, eine Logzeile]
  P -- nein/keine Daten --> S[do_switch]
  K[ZAPPEN-Knopf, Watchdogs] --> S
  ST[source.song: BOB/R.SH] --> P
  W[IcyWatcher-Thread: andere Sender] --> P
```

**Invarianten**: Der Hauptloop liest nur Zwischengespeichertes und wartet nie
auf das Netz. Gelesen wird `now_playing.Song`, nie der Rohtext. Bei Schutz
wird auch die Jingle-DB NICHT befragt, weil `match_or_learn()` einen als
Sprache verkannten Songausschnitt als Werbung lernen würde. Die
Nachrichten-Pause blockiert die Liste nicht (kein Zappen).

**Verfall**: mit Songdauer (BOB) bis Songende, sonst `max_minutes` ab dem ersten
Auftauchen. Der Watcher merkt sich das Auftauchen je Sender, ein stehender
Titel wird durch Zurückschalten nicht wieder frisch.

**Grenzen**: Bis der Titel nach dem Wechsel bekannt ist (meist wenige
Sekunden, vereinzelt bis ~20 s), wird normal gezappt. Die
Kandidatensuche von `do_switch()` selbst berücksichtigt die Liste nicht (ein
Sender mit Sprache wird übersprungen, auch wenn dort ein geschützter Song
läuft). Bei Sendern mit offener Reihenfolge zählt auch der Titelteil, ein Song
namens "Queen" schützt dort also ebenfalls.

## Titel-Logbuch (logbook.py)

Eigene Datenbank `data/titel/title_log.db`, Tabelle `title_log`. Getrennt von
`song_fingerprints.db`, weil das Gesammelte unwiederbringlich ist, und als
**Verzeichnis** gemountet: bei einem Einzeldatei-Mount läge das SQLite-Journal
im Container und ginge bei dessen Neubau verloren. Die Tabelle aus der alten
Datenbank wird einmalig kopiert (`PRAGMA user_version`) und dort stehen
gelassen.

`observe()` läuft pro Fenster im Hauptloop und tut nur Billiges, die Datenbank
bedient ein eigener Thread. Gezählt wird nur der aktuelle Sender nach 20 s am
Stück (Zapp-Durchgänge sonst im Buch) und nur, wenn laut Icecast jemand hört
(im Zweifel ja). Neue Ausstrahlung = derselbe Song 15 Minuten nicht gesehen,
geprüft gegen die Datenbank, also auch nach Neustart. Dazu:

- Die Nachrichtenpause (`pause()`) zählt nicht als Abstand: eine Pause kann
  samt letzter MP3 länger als 15 Minuten werden.
- Blieb `observe()` länger als 30 s aus (Musiksammlung, toter Stream), beginnt
  die Zählung neu, sonst entstünden Einträge mit alter Startzeit.
- Laut Metadaten abgelaufene Titel (`Song.is_running()`) zählen nicht.
- Gelöscht wird nur bei eingeschaltetem Logbuch: fehlt der Block in
  `settings.json`, gelten Defaults, und die dürfen nichts kosten.

`raw` ist der StreamTitle des Senders (nur Leerraum am Rand entfernt), `origin`
die Herkunft (`sender`; Erkennung schreibt bisher nicht), `source` der
technische Weg (`Stream`/`Kurzabfrage`), `order_sure` 0, wenn Interpret und
Titel vertauscht sein könnten. NDR sendet "Titel - Interpret" und wird beim
Einlesen gedreht (`stream_order()`). Bei Einträgen von vor der Umstellung sind
`raw` und `order_sure` leer. Zeiten sind Unix-Zeit.

Grenze: Zeigt ein Sender nach der Pause noch einen schon beendeten Song ohne
bekannte Dauer, zählt er mit.

Sicherung: `scripts/backup_titel_log.py` (SQLite-Backup-Funktion, lokal
geprüft und gepackt, dann aufs Ziel).

## Statistik (stats.py)

```mermaid
flowchart LR
  H[Hauptloop] -->|window / zap / probe| M[Zähler im Speicher]
  M -->|1× pro Minute, eigener Thread| DB[(title_log.db<br/>station_stats + title_log)]
  DB -->|build, eigene Verbindung| API[/api/stats]
  API --> P[/stats: HTML/CSS-Balken]
```

Eine Zeile je Stunde (UTC), Sender und "hört jemand?" mit Zählern, keine
Einzelereignisse. Sie liegt in `title_log.db`, weil sie so unwiederbringlich
ist wie das Logbuch und dessen Sicherung sie mitnimmt. Erfasst wird immer,
`statistics.enabled` schaltet nur Knopf, Seite und API.

**Was zählt, entscheidet `stats_counting()` im Hauptloop**: nicht in der
Nachrichtenpause und nicht im Sprache-Gate davor (dort laufen die Nachrichten
und es wird absichtlich nicht gezappt), nicht bei abgeschaltetem Sabbelfilter
(ohne Zappen sähe jeder Sender gut aus), nicht bei Kalibrierung. Fenster mit
`silence_streak > 0` und leere Reads sind keine Hörzeit. Watchdog-Wechsel und
manuelle Senderwahl sind keine Zapps. Beim ZAPPEN!-Knopf wird
`stats_counting()` VOR dem Beenden der Pause gefragt.

**Sprachanteil aus Stichproben**: Der naheliegende Wert "Sprache / Hörzeit"
taugt nicht, weil nach drei Sprachfenstern weggeschaltet wird, jeder Sender
sähe fast sprachfrei aus. Die Prüfung eines Wechselkandidaten in
`do_switch()` trifft ihn dagegen zu einem Zeitpunkt, den er nicht bestimmt.
Gezählt wird dort das reine VAD-Urteil, nicht das mit STT verknüpfte: der
STT-Befund stammt noch vom vorigen Sender.

**Titel zusammenführen** passiert erst beim Lesen (`merge_songs()`), das
Logbuch bleibt unverändert. Der Schlüssel ist das ungeordnete Paar aus
Interpret und Titel, weil manche Sender "Titel - Interpret" senden.

**Zeitzone**: Der Container läuft auf UTC, die Seite schickt ihre Zone mit
und die Tageszeit wird beim Lesen umgerechnet.

Keine Diagramm-Bibliothek: Balken und Heatmap sind HTML/CSS.

## Lückenprüfung (gaps.py)

```mermaid
flowchart LR
  V[sub_window_dbfs<br/>10 Pegel je Fenster] --> VU[VU-Meter]
  V --> G[GapDetector]
  R[leerer oder unvollständiger Read] --> G
  W[Totluft-Watchdog] --> G
  G -->|fertige Lücke| Q[StationStats-Warteschlange]
  Q --> DB[(title_log.db<br/>station_gaps + gap_time)]
```

**Keine eigene Audio-Analyse**: Die 100-ms-Pegel fallen fürs VU-Meter ohnehin
an, dazu kommen zehn Vergleiche pro Sekunde. VAD hilft hier nicht, es
unterscheidet Sprache von Musik und nicht Ton von Stille.

**Stille ist nicht Abbruch**: Fehlende Daten erscheinen nie als leiser Ton,
sondern als leeres oder zu kurzes Fenster. Daraus wird `dropout`. `dead_air`
schreibt der Totluft-Watchdog, der mit eigener fester Schwelle misst; eine
Änderung an der Lückenprüfung ändert deshalb nie das Umschalten. In Anzahl,
Dauer und "pro Stunde" zählt nur `silence`.

**Senderwechsel fallen an der id auf**: Der Hauptloop wechselt `current` an
vielen Stellen. Der Detektor schließt eine offene Lücke beim ersten Fenster
des neuen Senders, statt an jeder Stelle gerufen zu werden.

**`gap_time` neben `station_stats`**: Als Nenner taugt die Hörzeit der
Statistik nicht, sie läuft bei abgeschaltetem Sabbelfilter nicht mit.

**Zeitstempel** gelten für den Empfang. Bei Wiedergabe mit Playout-Delay hört
man die Lücke bis zu `prebuffer_seconds` später. Fenster, die ein Sender im
Vorpuffer gesammelt hat, werden nicht geprüft.

## Sender-Infos (station_info.py)

```mermaid
flowchart LR
  RB[radio-browser.info] --> T
  S[Stream-Kopfzeilen] --> T
  L[Logo-Adresse] -->|ffmpeg, max. 64 px| T
  T[Thread station-info<br/>nur bei Schalter an] --> DB[(title_log.db<br/>station_info + station_override + station_csv<br/>+ titel/logos/)]
  DB --> M[Stand im Speicher]
  ST[stats.chatter] --> M
  M -->|snapshot, ohne Netz| API[/api/status: stations.info]
```

**Eigener Thread, nicht der Audio-Pfad**: Codec und Bitrate stehen in
Kopfzeilen, die auch `now_playing.feed()` liest. Von dort kämen sie aber nur
für gerade laufende oder vorgepufferte Sender; die kurze eigene Verbindung je
Sender hält den Audio-Pfad unberührt.

**Standortprüfung, nur Vorschläge**: Ein einmal gespeichertes Land oder
Bundesland wird von keinem Abruf mehr ersetzt, er füllt nur Lücken. Eine
Abweichung landet in `station_info.proposal`, eine abgelehnte in `rejected`
und kommt nicht wieder. Ein leerer Fund ist kein Widerspruch. Das
Bundesland kommt zuerst aus `iso_3166_2`, erst dann aus dem Freitext. Im
Fenster des Nacht-Scans holt derselbe Thread zusätzlich je Durchlauf einen
der übrigen Sender (Pause 10 s), damit radio-browser nicht in Serie befragt
wird. Koordinaten werden gespeichert, aber noch nicht angezeigt.

**Lieber leer als geraten**: Ein radio-browser-Eintrag zählt nur bei gleichem
Host und Pfad. Alles hinter `mp3-192`/`aac-64` wird ignoriert, weil dort nur
eine Kennung des Abspielers folgt; der exakte URL-Vergleich traf 10 von 21
Sendern, diese Regel 14. Widersprechen sich Treffer bei Land oder Bundesland,
bleibt das Feld leer. Ein Land aus der Domain abzuleiten ist ausgeschlossen.

**Ausfall ist nicht "kein Treffer"**: Antwortet kein API-Server, wird nichts
gespeichert und eine Stunde gewartet. Ein erreichbarer Server ohne Treffer
wird dagegen 30 Tage gemerkt.

**Handwerte getrennt** (`station_override`): so kann kein Abruf sie
überschreiben. Ein von Hand gesetztes Land verdrängt auch das gefundene
Bundesland. Umgekehrt legt ein Bundesland ohne Land das Land auf DE fest, auch
wenn der Abruf ein anderes fand; ein ausdrücklich anderes Land bleibt ein Fehler.

**Logos kommen von Fremden**: nur öffentliche Adressen (auch nach
Weiterleitungen), höchstens 1 MB, nur Rasterformate nach den ersten Bytes
(kein SVG), ffmpeg mit fest vorgegebenem Eingabeformat. Nicht abgedeckt ist
DNS-Rebinding zwischen Prüfung und Abruf.

**Ampel ohne zweite Rechnung**: `stats.chatter()` nutzt dieselbe Funktion wie
das Ranking, nur mit eigener Mindestzeit (30 Tage, 5 min zwischengespeichert).

## Weihnachtslieder (christmas.py)

Reihenfolge der Entscheidung: Handmarkierung (`christmas_marks` nach Interpret
und Titel, bzw. `song_fingerprints.is_christmas`), dann Stichwörter, dann die
gemerkte Antwort der iTunes-Suche (`christmas_lookup`).

**Stream-Titel vor Erkennung**: Die Liederkennung hinkt nach und kann noch den
vorigen Song melden. Nennt der Stream "Interpret - Titel", zählt nur der.

**Genre-Anteil statt erster Treffer**: Bei der iTunes-Suche müssen mindestens
zwei und ein Viertel der Treffer mit gleichem Titel unter "Holiday" oder
"Christmas" laufen. Gemessen am 2026-12-19: Weihnachtstitel 40 bis 60 %, sechs
andere Songs 0 %. Höchstens eine Anfrage je 4 s, im eigenen Thread.

**Statistik** (`christmas_log` in `title_log.db`): eine Zeile je Skip, Meldung
oder gehörtem Lied (dasselbe je Sender höchstens alle 10 Minuten). Die
Erkennung läuft dafür auch ohne Skip, die iTunes-Nachfrage nur, solange der
Skip gilt.

**Bremse**: 5 Skips in 10 Minuten halten den Skip 10 Minuten an, weil im
Advent sonst jeder Sender gleich wieder verlassen würde.

## Song-Erkennung (song_fingerprint.py)

Phase 1: erkennt WIEDERHOLTE Musikstücke per lokalem Chromaprint-
Fingerprint-Cache. Phase 2: identifiziert einen bei Phase 1 unbekannten
Song optional per AcoustID-Cloud-Lookup
(`song_recognition.acoustid_lookup_enabled` UND `ACOUSTID_API_KEY` gesetzt,
siehe unten) — `on_unknown_fingerprint()` ist dafür kein reiner
Logging-Stub mehr. Phase 2 lief bis 2026-09 über AudD; dessen kostenloses
Kontingent war verbraucht und es gab kein Abo mehr, seitdem übernimmt das
dauerhaft kostenlose AcoustID (dieselbe Chromaprint-Technik, siehe unten)
dieselbe Rolle an derselben Stelle der Kette.
Komplett getrennt von `fingerprint.py`/`fingerprints.db` oben: andere
Domäne (Musikstücke statt wiederkehrende Sprache-Clips/Jingles), eigene
DB-Datei (`song_fingerprints.db`), eigenes Matching-Verfahren.

**`song_recognition.enabled` defaultet auf `false` UND fehlt trotzdem oft
als Key in einer bestehenden `data/settings.json`** — das ist kein Bug,
sondern dasselbe Verhalten wie bei jedem anderen `DEFAULTS`-Unterblock in
`settings_store.py` (`news_break`/`stt_filter`/`music_library`):
`_read_raw()` schreibt die Datei nur beim allerersten Fehlen komplett neu
(`if not os.path.exists(...): _write(DEFAULTS)`) — eine schon vorher
existierende `settings.json` bekommt einen neu hinzugekommenen Top-Level-
Key nie automatisch nachgetragen, der Default lebt nur im In-Memory-Merge
(`_defaults_copy()` + Merge-Loop). Live erlebt (siehe SESSION.md
2026-08-24): das sah beim Debugging erst nach einem stillen Fehler aus
("Key fehlt komplett in settings.json"), war aber genau dieses erwartete
Verhalten — betrifft künftig JEDEN neuen `settings_store`-Unterblock,
nicht nur diesen. Seit demselben Datum loggt `main()` deshalb beim Start
zusätzlich explizit "Song-Erkennung: aktiv/inaktiv" (statt nur den
DB-Pfad wie zuvor), damit der aktive/inaktive Zustand nicht erst über
`settings.json` oder Log-Rotations-Archäologie rekonstruiert werden muss.

Dem Diagramm unten vorgeschaltet: das Hörer-Gate (siehe unten) — ohne
Hörer auf dem Restream-Mount passiert hier gar nichts, auch `feed()` wird
dann nicht aufgerufen.

```mermaid
flowchart LR
    PCM["PCM-Fenster<br/>(label == music)"] -->|feed| Ring["Ringpuffer<br/>(snippet_seconds tief)"]
    Ring -->|"alle interval_seconds, voll + nicht busy"| FP["fpcalc -raw<br/>(Chromaprint)"]
    FP --> Cmp{"Ähnlich zum letzten<br/>Song DIESES Senders?"}
    Cmp -->|ja| Skip["nichts weiter tun"]
    Cmp -->|nein| DB["SongFingerprintDB.match_or_learn()<br/>Sliding-Offset-Vergleich gegen alle Songs"]
    DB -->|Treffer| Hit["play_count++, last_seen/station_id aktualisieren<br/>_current_song aus title/artist (falls bekannt)"]
    DB -->|kein Treffer| Miss["neuer Eintrag (title/artist NULL)"]
    Miss --> Gate{"acoustid_lookup_enabled UND<br/>ACOUSTID_API_KEY gesetzt?"}
    Gate -->|nein| Stub["nur Logging (Phase-1-Verhalten)"]
    Gate -->|ja| Cooldown{"ACOUSTID_MIN_INTERVAL_SECONDS<br/>seit letztem Call verstrichen?"}
    Cooldown -->|nein| Skip2["Anfrage übersprungen, geloggt"]
    Cooldown -->|ja| FP2["fpcalc -json (ohne -raw)<br/>Base64-Fingerprint + duration"]
    FP2 --> AcoustID["AcoustID-Lookup (Formular-POST)"]
    AcoustID -->|Treffer| SetMeta["set_cloud_metadata()<br/>+ _current_song aktualisieren"]
    AcoustID -->|kein Treffer| None2["_current_song bleibt leer<br/>Status: ok"]
    AcoustID -->|"HTTP 429 (Rate-Limit)"| RateLimited["Status: rate_limited"]
    AcoustID -->|sonstiger AcoustID-Fehler| AcoustidErr["Status: acoustid_error"]
    AcoustID -->|Netzwerk/Timeout| NetErr["Status: network_error"]
```

Warum Chromaprint statt desselben Constellation-Map-Eigenbaus wie
`fingerprint.py`: Sprache-Clips/Jingles werden dort immer vom Anfang an neu
mitgeschnitten (Trigger ist ein frischer Sprache-Lauf), zwei Aufnahmen
desselben Songs im Radio starten dagegen fast nie an derselben Stelle im
Song. Chromaprint ist genau für robuste Ausschnitts-Fingerprints gebaut,
ein eigenes Constellation-Map-Verfahren dafür neu zu entwickeln wäre eine
deutlich größere Baustelle als das vorhandene Kompilat (`fpcalc`, Debian-
Paket `libchromaprint-tools`) zu nutzen.

`fpcalc -raw -json` liefert nur das rohe Chromaprint-Integer-Array, KEINEN
fertigen Ähnlichkeits-Score. Das eigentliche Matching (`similarity()` in
`song_fingerprint.py`) ist bewusst eigener, simpler Python-Code (nur
`subprocess` + stdlib Bit-Operationen) statt einer zusätzlichen
pip-Abhängigkeit wie `pyacoustid` — aus demselben Grund wie bei
`fingerprint.py`: in Python+SQLite komplett selbst verständlich und
wartbar. Weil zwei Aufnahmen desselben Songs an unterschiedlichen Stellen
im Song anfangen können, vergleicht `similarity()` nicht Index-für-Index,
sondern probiert mehrere Zeitverschiebungen zwischen den beiden Arrays
durch (Sliding-Offset-Suche, begrenzt auf `MAX_OFFSET`) und nimmt die beste
Hamming-Ähnlichkeit — das dokumentierte Funktionsprinzip hinter
Chromaprint-basiertem Matching.

Anders als `FingerprintDB` (deren Connection dem Hauptloop-Thread gehört,
weil `match_or_learn()` dort SYNCHRON läuft) öffnet `SongFingerprintDB`
für JEDEN Aufruf eine eigene kurzlebige Connection statt eine dauerhafte zu
halten: `match_or_learn()` läuft hier IMMER im Hintergrund-Thread von
`SongRecognizer` (siehe unten), eine vom Hauptloop-Thread erzeugte
Connection dürfte sqlite3 zufolge nicht aus einem anderen Thread benutzt
werden ("SQLite objects created in a thread can only be used in that same
thread" — live beim Testen aufgetreten, kein theoretisches Risiko).

`SongRecognizer` sammelt PCM-Fenster nur, solange `label == "music"` ist
(Aufrufer im Hauptloop entscheidet das), und stößt die eigentliche
Chromaprint-Berechnung asynchron an — Async-Muster 1:1 von
`SttFilter.sample_async()` übernommen (Lock + `_busy`-Guard, kein
Thread-Stapeln, falls `fpcalc` mal länger braucht als `interval_seconds`).
`interval_seconds`/`similarity_threshold` werden bei jedem Aufruf frisch
aus `settings.json` gelesen (wirken ohne Neustart, wie
`stt_filter.confidence_threshold`); `snippet_seconds` legt dagegen nur beim
Prozessstart die Tiefe des Ringpuffers fest — eine Änderung braucht wie bei
`tls_enabled` einen Container-Neustart.

**Reset an jedem echten Streamwechsel ist Pflicht, nicht optional**: an
JEDER Stelle im Hauptloop, an der auch `detector.reset()` läuft (echter
Senderwechsel, Rekonnekt nach Stream-Ausfall, Musik→Radio-Übergang — sechs
Stellen, siehe `SpeechDetector.reset()`-Docstring), läuft auch
`song_recognizer.reset()`. Ohne das würde der Ringpuffer Audio zweier
verschiedener Sender vermischen (ein Datenmüll-Fingerprint aus zwei
Songs), UND die Songwechsel-Erkennung würde den neuen Sender fälschlich
gegen den zuletzt gehörten Song des ALTEN Senders vergleichen — derselbe
Bug-Mechanismus wie beim ursprünglich gefixten "SpeechDetector
leftover"-Problem, hier auf ein zweites, unabhängiges Stück Zustand
angewendet. `stt_ring` (STT-Sampling) macht das bewusst NICHT: ein
einzelnes STT-Sample ist nicht positionssensitiv, ein kurzer Sendermix an
der Nahtstelle verzerrt dort kein Songwechsel-Urteil. Läuft automatisch nur
im Radio-Modus: `current_mode == "music"` überspringt `classify()` im
Hauptloop komplett (siehe "Radio-/Musik-Modus" unten), der Hook-Punkt
(`else`-Zweig bei `label != "speech"`) wird im Library-Modus dadurch nie
erreicht, kein Extra-Gate nötig.

**AcoustID-Cloud-Lookup (Phase 2, `acoustid_lookup()`/
`on_unknown_fingerprint()`):** läuft NUR bei einem lokalen Cache-Miss
(Phase 1 hat bereits eine neue, title/artist=NULL-Zeile angelegt) UND nur,
wenn sowohl `song_recognition.acoustid_lookup_enabled` als auch
`ACOUSTID_API_KEY` (aus der Umgebung, einmal beim Modul-Import gelesen —
Grund: keine Secrets in `settings.json`, das Web-Interface hat keine Auth,
siehe CLAUDE.md) gesetzt sind — fehlt eine der beiden Voraussetzungen,
unverändertes Phase-1-Verhalten (reines Logging).

Anders als das frühere AudD (Datei-Upload) sendet AcoustID nur den
Fingerprint selbst als Formularfeld — braucht dafür aber ein ANDERES
Fingerprint-Format als das, was `compute_fingerprint()` für den lokalen
Sliding-Offset-Vergleich erzeugt: AcoustID erwartet den komprimierten,
Base64-kodierten Fingerprint-String (fpcalcs Standardausgabe OHNE `-raw`),
nicht die rohe Integer-Sequenz. `_compute_acoustid_submission()` ruft
deshalb `fpcalc -json` (ohne `-raw`) ein zweites Mal auf einer eigenen
Temp-WAV auf — nur im seltenen Cache-Miss-Pfad, kein Einfluss auf den
Hot-Path. Aus derselben fpcalc-Antwort kommt auch `duration` (von AcoustID
als Pflichtparameter verlangt: "Dauer der eingereichten Audiodatei in
Sekunden" — bei einem ~11s-Snippet entsprechend klein, nicht die volle
Songlänge). Kein neuer pip-Dependency: `urllib.parse.urlencode()` reicht
für den Formular-POST, kein Datei-Upload wie bei AudD nötig, damit entfällt
auch der frühere handgebaute `multipart/form-data`-Body
(`_multipart_encode()`, jetzt entfernt).

Bei Erfolg schreibt `SongFingerprintDB.set_cloud_metadata()`
Titel/Interpret/Album/Jahr über den `fingerprint_hash`-Text in die von
`match_or_learn()` angelegte Zeile zurück. `title`/`artist` existierten als
Spalten bereits (waren nur immer `NULL`); `album`/`year` sind neu (Nutzer-
Wunsch, siehe SESSION.md) — Migration per `PRAGMA table_info()` +
`ALTER TABLE ... ADD COLUMN` in `_init_schema()`, identisches Muster wie
die `bpm`-Spalte in `music_scan.py` (SQLite kennt kein "ADD COLUMN IF NOT
EXISTS", `CREATE TABLE IF NOT EXISTS` allein reicht bei einer schon
bestehenden Tabelle nicht). `match_or_learn()` liefert Album/Jahr/Länge
auch bei einem lokalen Hit mit (aus der DB, nicht erneut abgefragt) — ein
einmal per Cloud identifizierter Song zeigt sie deshalb bei jeder
Wiederholung weiter an, auch ganz ohne erneuten Cloud-Call.

**Response-Format (`meta=recordings+releasegroups+releases`,
`_parse_acoustid_result()`)**: AcoustID verschachtelt Titel/Interpret/
Songlänge unter `results[].recordings[0]` (`title`/`duration`/
`artists[0].name`), Album unter `recordings[0].releasegroups[0].title` und
das Erscheinungsjahr noch eine Ebene tiefer unter
`releasegroups[0].releases[0].date.year` — Letzteres kommt nur mit,
`releases` explizit in `meta` mitanzufordern (per Live-Test gegen
`acoustid.org/webservice` verifiziert: `meta=recordings+releasegroups`
allein liefert Album, aber KEIN Jahr). Bei mehreren `results[]` wird das
mit dem höchsten `score` gewählt. Alles per `.get()`/`try` statt fester
Indizierung — eine von der Doku abweichende Verschachtelung liefert
lediglich weniger Metadaten statt einer Exception (gleiches defensives
Muster wie der Rest des Moduls). Songlänge kommt seitdem direkt aus
`recordings[0].duration` (ein einzelnes Integer-Feld) — deutlich einfacher
als AudDs frühere verschachtelte `spotify`/`apple_music`-Felder.

**Cooldown gegen wiederholte Cloud-Requests**: `similarity_threshold` ist
weiterhin ein unkalibrierter Platzhalter (siehe unten) — greift er in der
Praxis zu locker/streng, könnte `match_or_learn()` denselben Song
wiederholt als "neu" einstufen und bei JEDEM Intervall einen Request
auslösen. `ACOUSTID_MIN_INTERVAL_SECONDS` (60s, Modulkonstante, kein
Settings-Wert — gleiche Kategorie wie `MAX_OFFSET`/`MIN_OVERLAP`) erzwingt
einen Mindestabstand zwischen Cloud-Calls, unabhängig davon, wie oft
`on_unknown_fingerprint()` aufgerufen wird. AcoustID ist zwar kostenlos,
dokumentiert aber ein Fair-Use-Limit von 3 Requests/Sekunde — der Cooldown
bleibt trotzdem bestehen (unnötige Last auf einen kostenlosen,
spendenfinanzierten Dienst ist weiterhin vermeidenswert, auch ohne
Kontingent-Risiko wie bei AudD).

**Live-Anzeige (`_current_song`, `SongRecognizer.get_current_song()`)**:
gesetzt, sobald `match_or_learn()` eine `song_id` liefert (sowohl bei
einem Cache-Hit als auch beim frischen Anlegen einer Zeile bei Cache-Miss
— seit der "Deutsch!"-Button-Erweiterung unten NICHT mehr erst ab
bekanntem Titel, siehe dort), sonst auf `None` — lock-geschützt wie
`_last_fingerprint`, aus demselben Grund bei JEDEM `reset()` mitgeleert
(echter Streamwechsel darf nicht den Song des ALTEN Senders weiter
anzeigen). `webui.py`s
`_build_status()` liest das im Radio-Zweig (`state.song_recognizer`, dort
registriert von `radiosabbelnich.py`s `main()`, analog `news_break_tags`/
`music_tags`) und befüllt `now_playing_tags` — derselbe Anzeige-Slot, den
News-Pause und Musiksammlung-Modus schon nutzen, keine neuen Templates/JS
nötig. Läuft `song_recognition.enabled`, aber `get_current_song()` liefert
`None` ODER (noch) keinen Titel, bleibt `now_playing_tags` NICHT einfach
`None` (Nutzer-Wunsch, "zum Debuggen sichtbar statt still leer") —
stattdessen ein Dict mit `pending: true` (aktiv, wartet auf den nächsten
Treffer) oder zusätzlich `paused_no_listeners: true`, falls das Hörer-Gate
unten gerade greift. `song_id`/`is_german` reisen in BEIDEN Zweigen mit
(siehe "Deutsch!"-Button unten) — auch im `pending`-Fall, sobald
`get_current_song()` überhaupt schon eine `song_id` liefert. Ohne
`enabled` bleibt es unverändert bei `None`, kein Anzeige-Rauschen für
Installationen ohne Song-Erkennung. Die JS-Seite (`applyStatus()`) rendert
das über zwei neue i18n-Keys (`idx_song_pending`/
`idx_song_paused_no_listeners`) in dieselbe Titel-Zeile, statt eines echten
Songtitels.

**AcoustID-Statusanzeige (`get_acoustid_status()`/`_record_acoustid_status()`,
Nutzer-Wunsch, siehe SESSION.md, ursprünglich für AudD gebaut)**: ohne das
wäre "AcoustID kennt den Song nicht" (`status: "ok"` ohne Treffer) UND jede
AcoustID-eigene Fehlerantwort (`status: "error"`, siehe unten) in derselben
Rückgabe (`None`) gelandet — für den Betreiber ununterscheidbar von "läuft
normal, hat den Song nur noch nicht gefunden". `acoustid_lookup()`
unterscheidet deshalb explizit und merkt sich den letzten Aufrufstatus
(`"ok"`/`"rate_limited"`/`"network_error"`/`"acoustid_error"` + Fehlercode)
als reines In-Memory-Modulfeld, ANALOG zu `_acoustid_last_call_at` —
bewusst NICHT in `settings.json` persistiert: das ist Live-Betriebszustand,
kein Setting, und ein Neustart braucht dafür keine Sonderbehandlung, der
nächste tatsächliche Aufruf (spätestens nach
`ACOUSTID_MIN_INTERVAL_SECONDS`) setzt ihn ohnehin sofort neu.

Anders als AudD (das über `#900`/`#901`/`#902` ein dokumentiertes, wenn
auch unvollständiges Fehlercode-Schema für Token-/Kontingent-Probleme
hatte) dokumentiert AcoustID laut `acoustid.org/webservice` KEINERLEI
Fehlercode-Liste. Per Live-Test verifiziert (siehe SESSION.md): ein
ungültiger `client`-Key liefert `{"status":"error","error":{"code":4,
"message":"invalid API key"}}` — Code/Message landen deshalb ungefiltert
als generischer `"acoustid_error"` statt geraten zu werden. Das einzige
dokumentierte Limit (3 Requests/Sekunde) wird separat über den HTTP-Status
429 als `"rate_limited"` erkannt, falls AcoustID das so signalisiert.

`_build_status()` zeigt `"rate_limited"`/`"network_error"`/
`"acoustid_error"` anstelle des neutralen `pending`-Platzhalters an (drei
`now_playing_tags`-Felder `acoustid_problem`/`acoustid_error_code`, drei
i18n-Keys) — ABER NUR, wenn Cloud-Lookup gerade aktiv ist UND weder ein
Titel erkannt noch das Hörer-Gate aktiv ist. `"not_configured"` (fehlender
Key/Cloud-Lookup aus) wird hier bewusst NICHT angezeigt: sonst sähe das für
jeden, der Cloud-Lookup nie aktiviert hat, dauerhaft nach einem Fehler aus,
statt einer bewussten Konfigurationsentscheidung.

**Statistik-Sektion Config-Seite (`song_cloud_request_log`,
`build_recognition_stats()`, Nutzer-Wunsch, siehe SESSION.md)**: bis
hierhin gab es für "wie viele Cloud-Requests heute/gesamt" und eine echte
Erfolgsquote (Treffer vs. kein Treffer, getrennt von sonstigen Fehlern)
KEINE Datenquelle — nur unzuverlässige, schnell rotierende Logfile-Zeilen
(DEBUG-Level, bei aktuellem Verkehrsaufkommen ~1-2 Tage Retention, siehe
SESSION.md). Tabelle `song_cloud_request_log` (gleiches additives Muster
wie `song_match_log`, hieß bis zur AcoustID-Umstellung `audd_request_log`
— siehe Migrationshinweis unten): EINE Zeile pro tatsächlich versuchtem
`acoustid_lookup()`-Aufruf mit `source` (`"acoustid"`, historische Zeilen
`"audd_legacy"`) und `outcome`
(`"hit"`/`"no_match"`/`"rate_limited"`/`"acoustid_error"`/
`"network_error"`) — Cooldown-Skips zählen bewusst NICHT mit (kein
tatsächlicher Request, würde die Zählung sonst künstlich aufblähen).
`acoustid_lookup()` bekommt dafür einen `log_request(station_id, source,
outcome)`-Callback (Parameter, kein Import von `SongFingerprintDB` in der
Funktion selbst) — GENAU dasselbe Callback-Muster wie
`update_check.UpdateChecker.on_result`, damit `acoustid_lookup()`
weiterhin isoliert mit einem simplen Stub statt einer echten DB testbar
bleibt. `outcome` ist dabei feiner als `get_acoustid_status()`s `state`:
"hit"/"no_match" statt beide unter "ok" -- das Live-Banner oben braucht
nur "läuft/läuft nicht", die Statistik-Sektion explizit die Erfolgsquote.

**Migration von `audd_request_log` (seit der AcoustID-Umstellung)**:
`_init_schema()` benennt eine bestehende `audd_request_log`-Tabelle per
`ALTER TABLE ... RENAME TO song_cloud_request_log` um und ergänzt eine
neue Spalte `source`, rückwirkend auf `'audd_legacy'` gesetzt für alle
Bestandszeilen (Prüfung über `sqlite_master`, da SQLite kein
`RENAME TO ... IF NOT EXISTS` kennt) — Historie bleibt erhalten
(CLAUDE.md: keine SESSION.md-/Daten-Historie rückwirkend verfälschen),
`build_recognition_stats()` filtert für die aktuelle Erfolgsquote/
Requests-Zählung explizit auf `source = 'acoustid'` und zeigt die Zahl der
`audd_legacy`-Zeilen nur noch als reinen Transparenz-Hinweis
(`legacy_audd_requests_total`).

`build_recognition_stats()` (`song_fingerprint.py`) berechnet ALLES on-
demand per SQL (kein Caching -- bei Zeilenzahlen im Tausenderbereich für
SQLite trivial schnell) und portiert die Perzentil-/Histogramm-/
Lücken-Analyse aus `check_song_calibration.py` 1:1 (`_percentiles()`/
`_histogram()`/`_separation_gap()`) -- BEWUSST dupliziert statt von dort
importiert, da jenes Skript ein eigenständiges CLI-Tool außerhalb von
`python/` ist (siehe `CLAUDE.md`-Dateitabelle) und ein Refactoring dort
diese Funktion sonst versehentlich mitreißen könnte. Der DB-Pfad kommt aus
`state.song_recognizer.db.db_path` -- kein neues Durchreichen über
`host_paths`/`args` nötig, der laufende `SongRecognizer` hält die
`SongFingerprintDB`-Instanz ohnehin schon.

**Kein Kostenmodell mehr**: anders als AudD (Kontingent + Kostenschätzung,
siehe SESSION.md-Historie) ist AcoustID dauerhaft kostenlos, begrenzt nur
durch das Fair-Use-Rate-Limit oben — die Statistik-Sektion zeigt deshalb
keine Kostenschätzung mehr, nur noch Requests/Erfolgsquote/Status.

**Hörer-Gate (`ListenerGate`, Nutzer-Wunsch)**: Song-Erkennung (lokales
Fingerprinting UND Cloud-Lookup) läuft nur, solange
`ListenerGate.has_listeners()` `True` liefert — ohne Publikum auf dem
Restream-Mount kostet die Analyse CPU (fpcalc) bzw. unnötige AcoustID-
Anfragen ohne Gegenwert. Gate sitzt im Hauptloop VOR `song_recognizer.feed()` (siehe
`radiosabbelnich.py`), nicht in `song_fingerprint.py` selbst — spart damit
auch das Auffüllen des Ringpuffers, nicht nur den teuren Analyse-Schritt.
Pollt Icecasts `/admin/listclients`-Route (dieselbe Route/dieselben
`ICECAST_ADMIN_*`-Werte wie `webui._fetch_listeners()`, hier bewusst
eigenständig nachgebaut statt importiert — `song_fingerprint.py` bleibt ein
reines Audio-/Matching-Modul ohne HTTP-Server-Abhängigkeit) alle
`LISTENER_CHECK_INTERVAL_SECONDS` (60s) in einem eigenen Hintergrund-Thread,
NICHT synchron im Hauptloop — eine blockierende Netzwerk-Abfrage dort wäre
genau die Art Hauptloop-Stall, die der ganze Async-Aufbau in diesem Modul
vermeiden soll (vgl. `sync_prebuffer()`, "Offene Punkte" unten). Fail-open
bei fehlender Konfiguration, falschen Credentials oder Timeout — ein
Admin-API-Problem soll die Song-Erkennung nicht stillschweigend lahmlegen.
Erster Check verzögert (`LISTENER_CHECK_STARTUP_DELAY_SECONDS`, 15s): live
beim Rollout gefunden, dass ein Check direkt beim Konstruktor-Aufruf
(also VOR der eigentlichen Icecast-Source-Verbindung des Hauptloops) einen
noch nicht existierenden Mount abfragt — Icecast antwortet dafür mit
`400 Bad Request` statt einer leeren Hörerliste. Kein Funktionsfehler
(Fail-Open griff korrekt), aber unnötige Warnung bei jedem Start.

**"Stop" statt "Pause" (`on_change`-Callback, Nutzer-Korrektur nach dem
ersten Rollout)**: ein simples "bei 0 Hörern kein `feed()`/
`maybe_recognize_async()` mehr aufrufen" (erste Version dieses Features)
lässt den Ringpuffer mit dem Audio-Stand VOR dem Verschwinden der letzten
Hörer eingefroren stehen. Kommt später ein Hörer zurück, enthält der
Puffer dann fast ausschließlich veraltetes Vor-Pause-Audio (nur ein
einzelnes frisches Fenster kommt pro `feed()`-Aufruf dazu, der Puffer
braucht `snippet_seconds`, um sich komplett zu erneuern) — die erste
Analyse nach der Rückkehr liefe auf einem Frankenstein-Schnipsel aus zwei
Zeiträumen, potenziell ein sinnloser Fingerprint samt unnötigem
AcoustID-Call.
`ListenerGate` bekommt deshalb einen optionalen `on_change`-Callback,
aufgerufen bei JEDEM tatsächlichen Wechsel des Hörer-Zustands (nicht bei
jedem Poll, nur beim Flip) — `radiosabbelnich.py` verdrahtet ihn so, dass
er bei "keine Hörer mehr" `song_recognizer.reset()` auslöst: derselbe
Reset wie bei einem echten Streamwechsel (Ringpuffer leeren,
`_last_fingerprint`/`_last_station_id`/`_current_song` zurücksetzen). Nach
Rückkehr eines Hörers startet die Erkennung dadurch bewusst komplett neu
(erst wieder `snippet_seconds` Puffer sammeln, dann `interval_seconds`
abwarten) statt mit kontaminierten Altdaten weiterzumachen — exakt das vom
Nutzer gewünschte "Stop", nicht "Pause".

**Kalibrierungs-Logging (`song_match_log`, seit 2026-08-23):**
`similarity_threshold` (Default 0.65) ist wie oben erwähnt ein
ungeprüfter Platzhalter. `match_or_learn()` protokolliert deshalb JEDEN
tatsächlichen Cache-Vergleich zusätzlich in einer zweiten Tabelle
`song_match_log` in derselben `song_fingerprints.db` (voller
Similarity-Float, der zu dem Zeitpunkt geltende Threshold, Hit/Miss,
bei Miss zusätzlich der beste — aber abgelehnte — Kandidat als Kontext)
— rein additiv, ändert nichts an Matching-Verhalten oder Rückgabewert.
Keine eigene Datei/kein eigener Bind-Mount nötig: dieselbe kurzlebige
Connection, die `match_or_learn()` ohnehin schon pro Aufruf öffnet
(siehe `SongFingerprintDB`-Docstring), erledigt den zusätzlichen Insert
mit. Bewusst NICHT geloggt: die Songwechsel-Kurzschluss-Vergleiche in
`SongRecognizer._run()` (gegen den zuletzt gesehenen Fingerprint
DERSELBEN Station) — die laufen nie gegen den Cache, sind also kein
"Matching-Versuch" im Sinne dieser Tabelle. Wächst wie
`song_fingerprints`/`fingerprints.db` ohne Pruning (siehe "Offene
Punkte") — hier unkritisch, weil nur für eine begrenzte
Sammelphase gedacht.

**Wichtige Einschränkung, live am echten Datensatz gefunden (siehe
SESSION.md, Eintrag zu diesem Gespräch)**: `is_hit` in `song_match_log`
wird direkt aus `best_score >= similarity_threshold` abgeleitet (siehe
`match_or_learn()`) — die Hit/Miss-Verteilung, die
`check_song_calibration.py` auswertet, ist damit tautologisch, KEINE
unabhängige Ground Truth. Sie zeigt zwangsläufig eine "perfekte Lücke"
exakt am aktuellen Threshold, egal wie lange gesammelt wird — das
bestätigt nur, dass der Code tut, was er soll, sagt aber nichts darüber
aus, ob der Threshold richtig sitzt. Der AcoustID-Cloud-Lookup oben liefert
eine echte externe Referenz (AcoustID sagt unabhängig vom lokalen
Threshold, welcher Song es ist) und ist der bessere Weg zu einer fundierten
Kalibrierung — bislang aber nicht dafür automatisiert ausgewertet, siehe
"Offene Punkte".

**Deutschsprachige Musik ausblenden (`is_german_language`, "Deutsch!"-
Button, seit 2026-09-09)**: eigenständig vom STT-Sprachfilter oben — der
filtert gesprochene Sprache (Moderation/Werbung), hier geht es um
GESUNGENE Sprache innerhalb eines als Musik erkannten Songs, dafür taugt
STT nichts. Neue, nullable `is_german_language`-Spalte auf
`song_fingerprints` (Migration per `PRAGMA table_info()` +
`ALTER TABLE`, identisches Muster wie `album`/`year`/`duration_seconds`
oben) — bewusst `NULL`/`0`/`1` statt eines echten Boolean-Typs (den kennt
SQLite ohnehin nicht): `NULL` = unklassifiziert, `0`/`1` = bewusst
klassifiziert. Drei Wege, wie eine Zeile klassifiziert wird:

1. **Kuratierte Interpreten-Liste (`guess_is_german()`)**: kleine
   Handliste bekannter deutschsprachiger Interpreten (Substring-Vergleich
   auf den kleingeschriebenen `artist`-String, gleiches Muster wie die
   Genre-Filter in `music_query.py`) — liefert absichtlich NUR `True`
   oder `None`, NIE `False`: ein fehlender Listentreffer heißt nicht
   "garantiert nicht deutsch", nur "unbekannt". Läuft automatisch in
   `SongRecognizer._run()` (sobald ein `artist` aus einem AcoustID-Treffer
   bekannt wird, direkt für die Live-Anzeige) UND in
   `set_cloud_metadata()` (schreibt die DB-Zeile) — dort per
   `COALESCE(is_german_language, ?)`, damit eine bereits VORHER manuell
   gesetzte Klassifizierung (Nutzer war schneller als AcoustID, siehe Punkt 2)
   nicht überschrieben wird.
2. **Manuell per "Deutsch!"-Button** (Player-Seite, direkt neben "⚡
   ZAPPEN!"): markiert den GERADE laufenden, erkannten Song. Bewusst schon
   sichtbar/klickbar, sobald `now_playing_tags.song_id` existiert — NICHT
   erst ab bekanntem Titel: der Hörer erkennt "das ist deutsch" oft am
   Klang, lange bevor (oder ganz ohne dass) AcoustID den Song je
   identifiziert.
   Dafür musste `match_or_learn()` seinen Rückgabewert ändern: liefert
   seit dieser Erweiterung IMMER ein dict (auch bei Cache-Miss, mit der
   frisch per `INSERT`/`c.lastrowid` vergebenen `song_id`, `new: True`)
   statt vorher `None` bei Cache-Miss — der einzige Aufrufer
   (`SongRecognizer._run()`) unterscheidet seitdem über das `new`-Flag
   statt über `is not None`. `SongRecognizer._set_current_song()`/
   `_current_song` sind entsprechend von "nur bei bekanntem Titel" auf
   "sobald `song_id` bekannt" umgestellt (siehe Live-Anzeige-Absatz oben).
   Ruft `POST /api/song/mark-german` (`{song_id, is_german}`) →
   `SongFingerprintDB.set_language()` — schreibt DIREKT (nicht per
   COALESCE), ein manueller Klick gewinnt also immer gegen einen späteren
   `guess_is_german()`-Treffer, aber nicht umgekehrt (Punkt 1 respektiert
   Punkt 2, nicht andersrum).
3. **Korrektur-Liste auf der Config-Seite**: dieselbe "Meistgespielte
   erkannte Songs"-Tabelle wie in der Statistik-Sektion oben, jetzt mit
   Sprache-Spalte + zwei Buttons ("Als deutsch markieren"/"Als nicht
   deutsch markieren") pro Zeile — ruft denselben `/api/song/mark-german`-
   Endpoint, kann aber JEDEN der Top-10-Songs klassifizieren, nicht nur
   den gerade laufenden. Eigener `renderSongsTable()`-Renderer statt des
   generischen `renderStatsTable()`-Helpers (der kann nur Text-Zellen,
   keine Event-Handler).

4. **Automatisch per Whisper (`SongLanguageDetector`, seit 2026-10-17)**:
   `SongRecognizer._run()` ruft nach Fingerprint-Match/AcoustID
   `_classify_language()` auf, aber NUR, wenn der aktuelle Song noch
   `is_german is None` ist (manuell, per Liste oder früher schon
   klassifiziert → kein teurer Whisper-Lauf). `detect_language()` läuft auf
   demselben `snippet_seconds`-Snapshot wie der Fingerprint (auf 16 kHz
   resampelt, `vad_filter=False`, weil Whispers VAD Gesang über
   Instrumenten teilweise verwirft). Eigenes, lazy geladenes WhisperModel
   über `night_scan.load_whisper_engine()` (gleicher Cache-Ordner); ein
   fehlgeschlagener Ladeversuch wird pro Modellgröße gemerkt statt bei
   jedem Song wiederholt. Geschrieben wird nur ein "de"-Ergebnis ab
   `auto_language_min_confidence`, und zwar per
   `SongFingerprintDB.set_german_auto()` mit `WHERE is_german_language IS
   NULL` — ein manueller Klick, der zwischen Snippet und Whisper-Ergebnis
   kam, gewinnt dadurch. Bewusst NIE `0` (gleiche Logik wie
   `guess_is_german()`): eine falsche "nicht deutsch"-Schätzung würde den
   Song dauerhaft vom Skip ausnehmen, ein unklassifizierter Song wird beim
   nächsten Abspielen einfach erneut geprüft. Läuft im selben
   Hintergrund-Thread wie fpcalc/AcoustID (der `_busy`-Guard verhindert
   Stapeln), der Hauptloop sieht das Ergebnis wie bei Punkt 1 über
   `get_current_song()`.

**Skip-Filter (`song_recognition.skip_german_enabled`, Hauptloop)**: rein
additiv zur bestehenden Song-Erkennung — direkt nach dem bestehenden
`maybe_recognize_async()`-Aufruf prüft der Hauptloop
`song_recognizer.get_current_song().get("is_german")` und ruft bei
`True` `do_switch()` auf, exakt wie beim bekannten Jingle-Match oben. Kein
zusätzlicher State fürs "nicht doppelt für denselben Song auslösen" nötig:
`do_switch()` ruft für jeden geprüften Kandidaten ohnehin schon
`song_recognizer.reset()` auf (siehe "Reset an jedem echten Streamwechsel"
oben), das leert `_current_song` von selbst. Eigener Schalter,
UNABHÄNGIG von `song_recognition.enabled`/`cloud_lookup_enabled` — wer nur
Phase 1 (Wiedererkennung/Anzeige) oder nur das manuelle Anlernen nutzen
will, soll nicht überraschend anfangen, Sender zu überspringen. Seit
2026-09-17 eigene Checkbox in `#song-stats-section` auf der Config-Seite
(eigenes kleines `<form>` + Save-Button, gleiches Muster wie `tls-form`/
`update-check-form` — bewusst NICHT als sofortiger `change`-Listener, um
konsistent mit dem Rest der Seite zu bleiben) sowie eine eigene
Startup-Logzeile ("🇩🇪 Deutsch-Skip: aktiv/inaktiv", direkt neben der
AcoustID-Statuszeile in `main()`). `song_recognition.enabled`/
`cloud_lookup_enabled` selbst haben weiterhin keine UI-Checkbox, nur die
generische Settings-API (gleiches Muster wie `/api/library/scan`) — dieser
eine Schalter ist die bewusste Ausnahme, weil er im Gegensatz zu den
beiden anderen unmittelbar hörbares Verhalten (Sender-Wechsel) auslöst.

**Manuelle Song-Kennzeichnung (`source`-Spalte, "✏️ Manuell benennen"-
Button, seit 2026-09-17)**: Ergänzung zur automatischen Erkennung, kein
Ersatz — löst das Problem, dass Chromaprint/AcoustID manchmal falsch liegen
oder gar nichts liefern. Neue, nullable `source TEXT`-Spalte auf
`song_fingerprints` (gleiches Migrationsmuster wie `is_german_language`
oben), Werte `NULL` (unklassifiziert), `'acoustid'`, `'manual'`. Einmaliger
Backfill in derselben Migration: `UPDATE ... SET source = 'acoustid' WHERE
source IS NULL AND title IS NOT NULL` — vor dieser Spalte konnte ein
gesetzter Titel nur von AcoustID stammen, das ist also im Gegensatz zu
einer Rate-Migration eindeutig ableitbar (gleiches Prinzip wie die
`audd_legacy`-Backfill-Migration bei `song_cloud_request_log`).

Button-Gating identisch zum "Deutsch!"-Button: sichtbar, sobald
`now_playing_tags.song_id` existiert, unabhängig von bekanntem Titel.
`POST /api/song/manual-edit` (`{song_id, title, artist, year}`) →
`SongFingerprintDB.set_manual_metadata()` — direktes UPDATE (`title`,
`artist`, `year`, `source='manual'`), überschreibt auch eine bereits per
AcoustID gefüllte Zeile (explizit gewünscht). Validierung serverseitig
(Titel/Interpret nicht-leer, Jahr `None` oder vierstellig 1000-9999) UND
clientseitig fürs sofortige Feedback ohne Roundtrip.

Die eigentliche Vorrang-Garantie sitzt NICHT im neuen Endpoint, sondern in
`set_cloud_metadata()` (dem bestehenden AcoustID-Schreibpfad): dessen
WHERE-Klausel wurde um `AND (source IS NULL OR source != 'manual')`
ergänzt, plus `source = 'acoustid'` im SET. Ein späterer oder parallel
laufender AcoustID-Treffer für denselben Song kann eine `source='manual'`-
Zeile dadurch nie mehr überschreiben — unabhängig von der zeitlichen
Reihenfolge zwischen Button-Klick und Cloud-Antwort, exakt dasselbe Muster
wie der bestehende `COALESCE`-Schutz bei `is_german_language` (Punkt 1
respektiert Punkt 2, nicht andersrum), nur als direkter WHERE-Ausschluss
statt `COALESCE`, weil hier — anders als beim Deutsch-Flag — eine
vorhandene AcoustID-Identifikation vollständig überschrieben statt nur
ergänzt werden muss.

`source` wird zusätzlich durch `match_or_learn()`/`_set_current_song()`/
`now_playing_tags` bis in den Player-JS durchgereicht (gleicher Signalweg
wie `is_german`), damit der Button sein Label wechseln kann ("✏️ Manuell
benennen" → "✏️ Bearbeiten", sobald `source === 'manual'`).

## Logging

`logging_setup.setup()` wird **in `main()`** aufgerufen, also nach dem
Modul-Import — Log-Aufrufe auf Modulebene (z.B. beim Banner-Laden in
`webui.py`) landen deshalb noch beim `lastResort`-Handler und nicht in der
Datei. Konsole = INFO (mit `--verbose` DEBUG), Datei = **immer** DEBUG,
rotierend. Neue Diagnose-Ausgaben gehören auf DEBUG: die Datei ist dafür
da, dass ein Vorfall im Nachhinein rekonstruierbar ist, ohne den Container
vorher zufällig im richtigen Modus gestartet zu haben. Geloggt wird mit
`%s`-Platzhaltern, nicht mit f-Strings.

## Sender-Import

`station_import.check_reachable()` prüft nicht "kommt Audio", sondern
"kommt am **Ende** eines Zeitfensters noch Audio" — DASH/HLS-Quellen
schütten sonst einen Fragment-Vorrat aus, bestehen jeden kurzen Check und
verstummen danach für immer. Importierte Sender landen **deaktiviert** in
"Unsortiert".

### CSV-Import (csv_import.py)

```mermaid
flowchart LR
  F[CSV-Datei im Browser] -->|preview| B[_build: Abgleich]
  B --> V[Vorschau + Prüfsumme]
  V -->|apply: dieselbe Datei + Prüfsumme| B2[_build erneut]
  B2 -->|Summe gleich| W[stations.json: nur neue<br/>title_log.db: Herkunft + station_csv]
  B2 -->|Summe anders| X[409, neue Vorschau nötig]
```

**Kein Zwischenstand auf dem Server**: Der Browser schickt die Datei zweimal.
Die Prüfsumme über das ganze Ergebnis stellt sicher, dass genau das
geschrieben wird, was die Vorschau gezeigt hat.

**Abgleich strenger als bei radio-browser**: `station_info.url_key()` ignoriert
Port und Query. Das reicht für "gehört dieser Fund zum Sender", würde hier aber
verschiedene Sender eines Anbieters zusammenwerfen; `address_key()` vergleicht
beides mit (außer hinter `mp3-192`). Adresstreffer aller Zeilen werden vor den
Namen vergeben, damit die Reihenfolge der Zeilen nichts ändert.

**Getrennte Ablage**: `stations.json` wird für vorhandene Sender nicht
angefasst. Alle Spalten liegen als JSON in `station_csv`. Die Herkunft geht nach
`station_info`, nicht nach `station_override`, sonst wäre sie von Handwerten
nicht mehr zu unterscheiden. Ein dabei ersetzter Fund gilt als abgelehnter
Vorschlag, der nächste Abruf schlägt ihn also nicht wieder vor. Neue Sender
bekommen dort eine Zeile mit `fetched_at` 0, Codec und Logo folgen beim nächsten
Abruf.

**Upload ohne Anmeldung**: Verlangt wird `Content-Type: text/csv`. Das darf eine
fremde Webseite nicht ohne CORS-Vorabfrage senden, und die beantwortet hier
niemand.

**Weltreise-Sender als Skript** (`scripts/weltreise_csv.py`): Es schreibt nur
eine CSV-Datei. Vorschau, Abgleich und "nichts löschen" kommen damit vom Import,
ein zweiter Schreibweg in die Senderliste entfällt. Ein Land ist eine einzige
Abfrage, sortiert wird danach lokal.

- Stream-Test zweimal mit 20 s Abstand: ein Sender bestand den ersten Lauf und
  fiel im nächsten durch.
- Adressen mit Sitzungs-Token (`zt=`, `token=`) laufen nach Minuten ab und werden
  verworfen, auch wenn der Test sie gerade noch besteht.
- Höchstens zwei Sender je Anbieter, seltener Sprache und Musikrichtung. Hoster
  wie `zeno.fm` zählen nicht als Anbieter, sonst fehlte der halbe Senegal.
- Stichwörter zählen nur als ganze Wörter ("native" steckt in "alternative").

## Nachrichten-Pause (news_break.py)

Reine Domänenlogik (Zeitfenster-Berechnung), getrennt vom
Hauptloop, der die eigentliche Audio-Umschaltung übernimmt —
`news_break.py` kennt weder `StreamSource` noch `SwitcherState`.

```mermaid
flowchart LR
    Slot["news_break.active_slot()<br/>Zeitfenster erreicht?"] -->|ja, Slot noch nicht bedient| Start["start_news_break_mp3()<br/>(realtime=True, -re-Flag)"]
    Start --> Play["news_break_active = true<br/>current bleibt der PAUSIERTE Sender"]
    Play -->|"MP3 zu Ende (pcm.size == 0)"| Next{"aktiver Slot noch derselbe?"}
    Next -->|ja| Start
    Next -->|nein| Resume["switch_to_station(current)<br/>= normaler Wechsel"]
```

Zwei Punkte, an denen sich das lokale Verhalten von einem Live-Sender
unterscheidet:

- **`current` bleibt während der Pause bewusst der pausierte Sender**,
  nicht ein synthetisches "News"-Objekt — dadurch laufen
  `sync_prebuffer()` und Watchdog mit korrekten Daten weiter, und der
  Resume nutzt einfach `switch_to_station(current)`. Die Web-UI zeigt
  trotzdem korrekt "📰 Nachrichten-Pause": `SwitcherState.current_station()`
  liefert währenddessen eine virtuelle Station (`NEWS_BREAK_STATION_ID`).
- **Lokale Dateien werden von ffmpeg NICHT in Echtzeit gelesen** — anders
  als eine Radio-URL dekodiert ffmpeg eine lokale Datei so schnell wie
  CPU/Disk erlauben. `StreamSource.start(path, realtime=True)` (`-re`) ist
  deshalb für die MP3 PFLICHT (live gemessen: ohne das landet ein 35s-Clip
  in 0,1s statt 35s komplett in den Pipes).

Ein Zeitfenster wird per Slot-ID (`news_break.active_slot()`) höchstens
einmal bedient — MP3-Ende, Fensterablauf und manueller Interrupt markieren
den Slot alle gleichermaßen als "schon dran". **Seit 2026-08-12 bricht ein
Fensterablauf eine laufende MP3 nicht mehr mitten in der Wiedergabe ab**:
`news_break_active` ist ausschließlich dann `True`, wenn bereits
erfolgreich eine MP3 gestartet wurde, der Übergang zurück passiert
ausschließlich noch im `pcm.size == 0`-Zweig (MP3 zu Ende) — eine laufende
MP3 spielt dadurch immer bis zum natürlichen Ende, auch wenn das die Pause
über `window_minutes` hinaus verlängert. Der Nachlade-Check dabei vergleicht
Slot-Identität (`active_slot(cfg) == news_break_served_slot`), nicht nur
einen Wahrheitswert — sonst würde eine ungewöhnlich lange MP3-Kette, die
zufällig ins nächste Halbe-Stunde-Fenster hineinreicht, fälschlich als
"noch dasselbe Fenster" durchgehen.

**Manueller Skip innerhalb der Pause (Nutzer-Wunsch)**: eigener Knopf
"⏭ Andere Pause-MP3" auf der Player-Seite, unabhängig vom bestehenden
"⚡ ZAPPEN!"-Knopf. Wichtige Unterscheidung: `request_skip()`/
`note_news_break_interrupted()` (ZAPPEN) BEENDET eine laufende Pause
komplett und markiert den Slot als bedient — der neue
`request_news_break_skip()`/`pop_news_break_skip_request()` löst
stattdessen einfach `start_news_break_mp3(cfg)` ERNEUT aus, während
`news_break_active` weiter `True` bleibt. Funktioniert ohne Sonderfall,
weil `start_news_break_mp3()` ohnehin für den Erstaufruf gebaut ist:
`source.start(path, realtime=True)` räumt die noch laufende alte MP3
selbst auf (gleiches Verhalten wie beim Wechsel Sender→MP3), und
`news_folders` gibt eine Datei erst nach einer vollen Runde wieder heraus —
ein Skip liefert also so gut wie nie zweimal hintereinander dieselbe Datei. Im Web-Interface nur klickbar, während
`news_break_active` true ist (`disabled`-Attribut wie bei den
Musiksammlung-Track-Buttons); der Hauptloop ignoriert eine Anfrage
außerhalb einer aktiven Pause zusätzlich selbst (Verteidigung gegen einen
Race zwischen Klick und Pausen-Ende).

### Musikordner (folder_scan.py, news_folders.py, music_folders.py)

```mermaid
flowchart LR
    subgraph FS["folder_scan.py, je Liste ein eigenes Objekt"]
        S["Einlese-Thread"]
    end
    S --> P[("Titel, je Datei einmal")]
    P --> N["news_folders.py<br/>Thread news-next:<br/>wählt, prüft, liest Tags"]
    N --> T["ein Titel liegt bereit"]
    T -->|"take()"| H[Hauptloop]
    S --> L["music_folders.py<br/>fertige Playlist"]
    L -->|"tracks()"| H
    S & N <--> D[("data/news_state")]
```

`folder_scan.FolderScanner` liest ein, `news_folders` und `music_folders` legen nur
fest, was daraus wird. Pause und Player haben getrennte Listen und Zustandsdateien.

- **Der Hauptloop fasst für die Auswahl keine Datei an.** Bis v1.43 (Pause) und v1.45
  (Player) las er den Ordner selbst ein. Bei 160.000 Dateien stünde der Stream, bei
  einem hängenden SMB-Mount unbegrenzt. Auch das Umrechnen in relative Pfade
  passiert deshalb im Einlese-Thread.
- **Zwei Threads bei der Pause**, damit während eines langen Einlesens weiter Titel
  bereitliegen. Hängt das Laufwerk, veraltet die Prüfung des bereitliegenden Titels:
  `take()` gibt nach 60 s nichts mehr heraus, das Radio läuft weiter. Geprüft wird
  nur rund um die Pause, sonst schliefe die Platte im NAS nie.
- **Eine Runde statt der letzten drei Titel:** `played` merkt sich, was lief. Zurückgesetzt
  werden nur die gerade vorhandenen Titel, ein fehlender Ordner behält seinen Stand.
- **Der Player wartet statt leer zu starten:** `tracks()` meldet, ob noch etwas
  eingelesen wird. Der Hauptloop fragt bis zu `MUSIC_SCAN_WAIT_SECONDS` im Takt
  nach und bleibt dabei bedienbar.
- **Die Suche** kann abbrechen, meldet einen verschwundenen Ordner und prüft
  Symlinks, ohne für jede Datei übers Netz zu fragen.
- **Basisordner:** `is_allowed()` löst Symlinks auf. Geprüft wird beim Speichern (400)
  und noch einmal beim Einlesen, denn `settings.json` ist auch von Hand änderbar.
  Beim Speichern passiert das vor der Sperre von `settings_store`, unter der auch
  der Hauptloop liest.

### Werbeblock-Vorbuffering (ad_skip_prebuffer.py, seit 2026-08-21)

Optionales Zusatzfeature (`news_break.ad_prebuffer_enabled`, Default
AUS): nach der Pause-MP3 folgt auf vielen Sendern erst ein Werbeblock,
bevor wieder Musik läuft — der Hörer bekäme den live komplett ab. Ein
Live-Stream lässt sich aber nicht schneller als Echtzeit lesen, "vorspulen"
geht nicht. Der Trick ist deshalb, die ohnehin verstreichende Pause-Zeit
doppelt zu nutzen: in den letzten `ad_prebuffer_lead_seconds` der Pause-MP3
schon im Hintergrund auf den pausierten Sender verbinden und mitklassifizieren
(`AdSkipPrebuffer`, eigene `StreamSource` + eigener `SpeechDetector`, siehe
dessen Moduldocstring) — läuft der Werbeblock dort kürzer als die Restzeit,
ist er beim Pause-Ende bereits vorbei.

```mermaid
flowchart LR
    Trigger["Restzeit Pause-MP3 <= lead_seconds?<br/>(mutagen-Dauer minus verstrichene Zeit)"] -->|ja, einmal pro Pause| Start["AdSkipPrebuffer.start()<br/>eigene StreamSource + eigener SpeechDetector"]
    Start --> Loop["Fenster für Fenster klassifizieren,<br/>NICHT gespeichert/abgespielt"]
    Loop -->|"N Musik-Fenster am Stück"| Ready["is_ready() = True"]
    Play["Pause-MP3 zu Ende"] --> Check{"bg vorhanden, URL passt,<br/>is_ready()?"}
    Check -->|ja| Promote["promote(): StreamSource übernehmen,<br/>detector.reset(), reset_playout()"]
    Check -->|nein| Fallback["switch_to_station()<br/>= heutiges Verhalten unverändert"]
```

Harte Punkte:

- **Trigger über MP3-Restdauer, nicht über eine feste Fensterposition**:
  `window_minutes` kann durch die "MP3 spielt immer bis zum natürlichen
  Ende"-Regel oben beliebig überschritten werden, ein Trigger relativ zum
  Fenster-Ende wäre also unzuverlässig. `start_news_break_mp3()` liest die
  Dauer stattdessen einmalig per `audio_tags.read_duration_seconds()`
  (mutagen, bereits Projektabhängigkeit) und merkt sich den Startzeitpunkt;
  der Hauptloop berechnet daraus pro Tick die Restzeit. Datei nicht lesbar
  → Trigger bleibt für diese MP3 einfach inaktiv, kein Fehler.
- **Eigene `SpeechDetector`-Instanz zwingend** (siehe deren `reset()`-
  Docstring/Abschnitt "Sprache-Erkennung (VAD)" oben): der Hintergrund-
  Strom und der Hauptloop-Strom laufen gleichzeitig, eine geteilte Instanz
  würde Leftover/Modellzustand beider vermischen.
- **Bewusst NUR VAD, kein STT/Fingerprint**: `SttFilter` lädt pro Instanz
  eigene Sprachmodelle (RAM-Verdopplung bei einer zweiten Instanz),
  `FingerprintDB`-Connections sind laut Abschnitt "Fingerprinting" oben
  exklusiv dem Hauptloop-Thread vorbehalten. Reine VAD-Klassifikation
  reicht, um "ist das noch Sprache" zu beantworten; ist VAD nicht
  verfügbar, bleibt der Hintergrund-Detector dauerhaft "nicht bereit" —
  Feature deaktiviert sich dadurch faktisch selbst.
- **Kein Audio wird zwischengespeichert** — jedes Hintergrund-Fenster wird
  nach der Klassifikation verworfen. Bei der Übernahme (`promote()`) gibt
  es deshalb bewusst KEIN `adopt_windows()` wie beim normalen
  Prebuffering-Wechsel — `reset_playout()` (Passthrough) ist hier
  inhaltlich richtig, nicht nur technisch nötig.
- **`bg.dead` erst NACH `promote()`/`_join()` verlässlich** (gleiches
  Muster wie `PrebufferedSource`): ein hängender Hintergrund-Thread wird
  erst beim Join als tot erkannt, ein Check davor wäre ein Race.
- **Best-Effort, kein hartes Versprechen**: läuft der Werbeblock länger
  als `ad_prebuffer_lead_seconds`, oder liegt der exakte Pause-Ende-
  Zeitpunkt zufällig auf einer kurzen Wortmeldung/einem Jingle des
  Zielsenders (real beim Testen beobachtet — `is_ready()` kann durch ein
  einzelnes Sprache-Fenster zwischen zwei Ticks kurzzeitig wieder `False`
  werden), fällt der Code auf den heutigen Pfad (`switch_to_station()`)
  zurück — keine Verschlechterung gegenüber dem Verhalten ohne dieses
  Feature.
- **`AdSkipPrebuffer.stop()`/`promote()` können den Hauptloop kurz
  blockieren** (bis zu `STREAM_READ_TIMEOUT + 1` ≈ 9s, falls der
  Hintergrund-Thread gerade mitten in einem Read hängt) — dieselbe
  bekannte, akzeptierte Grenze wie bei `PrebufferedSource`/
  `sync_prebuffer()` (siehe "Offene Punkte" unten), nicht neu eingeführt,
  nur an einer weiteren Stelle wirksam.
- **Ressourcen, real gemessen** (`/api/resources`, SESSION.md
  2026-08-21 Phase 3): ein laufender Hintergrund-Reader kostet ~40MB
  zusätzliches RSS (~25MB im Python-Hauptprozess für das zweite geladene
  Silero-VAD-Modell, ~16MB fürs zusätzliche ffmpeg) und ~1 CPU-
  Prozentpunkt on top, jeweils nur für die Dauer von
  `ad_prebuffer_lead_seconds` innerhalb einer Pause — außerhalb einer
  aktiven Pause exakt 0, da `ad_skip_bg` dann `None` ist. Auf dem
  Zielhost (61,95GiB RAM-Limit des Containers) nicht spürbar.

### Sprache-Gate für den Pause-Start (seit 2026-08-21)

Optionales Zusatzfeature (`news_break.require_speech_in_window`, Default
AUS): der Pause-Trigger war bis dahin rein zeitbasiert
(`news_break.active_slot()`) — die Pause konnte dadurch auch starten,
während der Live-Sender noch hörbar Musik spielte. Bei aktiviertem Gate
muss zusätzlich zum normalen Zeitfenster (`window_minutes`) ein eigenes,
meist engeres Toleranzfenster (`speech_gate_window_minutes`, Default 2
Min.) erreicht UND `speech_gate_streak` Analysefenster am Stück als
Sprache klassifiziert worden sein, bevor die Pause tatsächlich startet.

```mermaid
flowchart LR
    Tick["Hauptloop-Tick"] --> InWindow{"speech_gate_window_minutes<br/>um :00/:30 erreicht?"}
    InWindow -->|nein| NoGate["speech_gate_active = false<br/>bestehende Skip-Logik unverändert"]
    InWindow -->|ja| Gate["speech_gate_active = true<br/>Fingerprint-Match- UND<br/>CONSECUTIVE_SPEECH_TO_SWITCH-Switch AUSGESETZT"]
    Gate -->|"speech_streak >= speech_gate_streak"| Start["Pause startet"]
    Gate -->|"Fenster verstreicht ohne genug Sprache"| Skip["Pause fällt für diesen Termin aus"]
```

Harte Punkte:

- **Kein Duplikat der Datumsmathematik**: die enge Toleranzprüfung ruft
  `news_break.active_slot()` UNVERÄNDERT mit einer temporär
  überschriebenen Config auf (`{**news_break_cfg, "window_minutes":
  speech_gate_window_minutes}`) — dieselbe Slot-Identität, dieselben
  `enabled`/`enabled_hours`-Regeln, kein eigenständiger, potenziell
  driftender Zweitcode in `news_break.py`.
- **Wiederverwendung von `speech_streak` statt eines zweiten Detectors**:
  das Gate liest denselben, ohnehin pro Tick berechneten Streak-Zähler,
  den auch die bestehende Skip-Logik nutzt — kein zusätzlicher
  Klassifikations-Durchlauf, keine zweite `SpeechDetector`-Instanz nötig
  (anders als beim Werbeblock-Vorbuffering oben, wo zwei PARALLELE
  Audioströme klassifiziert werden — hier läuft alles auf demselben,
  einzigen Live-Strom).
- **Race mit der bestehenden Skip-Logik — real beim Testen gefunden, kein
  theoretisches Risiko**: `speech_streak` wird auch vom Fingerprint-Match-
  Trigger (`FINGERPRINT_TRIGGER_SECONDS=2`) und vom normalen
  "Moderation erkannt"-Trigger (`CONSECUTIVE_SPEECH_TO_SWITCH=3`)
  konsumiert und dabei auf 0 zurückgesetzt — UND ZWAR NOCH IM SELBEN
  Tick, in dem die jeweilige Schwelle erreicht wird. Das Sprache-Gate
  sitzt dagegen am Anfang des NÄCHSTEN Ticks (vor dem Lesen des neuen
  Analysefensters) und hätte den Zähler dadurch fast immer schon wieder
  auf 0 vorgefunden — mit dem ursprünglichen `speech_gate_streak`-Default
  (3, zufällig identisch mit `CONSECUTIVE_SPEECH_TO_SWITCH`) live
  reproduziert: die bestehende "Moderation erkannt"-Logik gewann JEDES
  Mal, das Gate sah nie einen Streak ≥3. Lösung: solange
  `speech_gate_active` true ist (enges Fenster erreicht, Feature an,
  Sabbelfilter an), werden BEIDE bestehenden Trigger (Fingerprint-Match
  UND `CONSECUTIVE_SPEECH_TO_SWITCH`) ausgesetzt — sustained speech soll
  in diesem engen Fenster als "das ist wahrscheinlich die Nachrichten-
  Anmoderation" interpretiert werden, nicht als "das ist Werbung, weg
  damit". Außerhalb des engen Fensters (auch wenn `window_minutes`
  selbst noch träfe) ist die bestehende Skip-Logik komplett unverändert
  aktiv.
- **`speech_gate_window_minutes` sollte ≤ `window_minutes` bleiben** —
  nicht hart erzwungen (gleiche "grobe Leitplanke, keine strenge
  Produktentscheidung"-Philosophie wie bei den übrigen `LIMITS`), aber
  bei einem größeren Wert könnte das enge Fenster theoretisch erreicht
  sein, während der äußere `slot`-Check (der weiterhin zusätzlich geprüft
  wird) noch `None` liefert — der Trigger bleibt dann bis zum äußeren
  Fenster stumm, kein Absturz, nur ein überraschendes Timing bei
  Fehlkonfiguration.
- **Bypass bei deaktiviertem Sabbelfilter**: ohne ihn wird `speech_streak`
  nirgends mehr fortgeschrieben (derselbe `if not state.filter_enabled:
  continue`-Zweig, der auch die restliche Klassifikation überspringt) —
  das Gate würde sonst dauerhaft blockieren, obwohl der Nutzer nur die
  automatische ERKENNUNG abschalten wollte, nicht News-Break selbst.
  Verifiziert: Gate an + Filter aus verhält sich exakt wie Gate aus.
- **Fenster verstreicht ohne genug Sprache**: braucht keinen eigenen
  Code-Pfad — `news_break.active_slot()` liefert danach von selbst
  `None`, die äußere `if slot and ...`-Bedingung greift dann nicht mehr,
  `news_break_served_slot` bleibt unangetastet (wird erst beim
  TATSÄCHLICHEN Pause-Start gesetzt) — keine Gefahr eines doppelten
  Trigger-Versuchs.

## Radio-/Musik-Modus (Top-Level-Fork)

Der Musik-Modus ist **kein** Sonderfall der Nachrichten-Pause (die
pausiert nur einen einzelnen Sender kurz und kehrt automatisch zurück),
sondern ein persistenter Top-Level-Zustand ganz oben im Hauptloop:

```mermaid
flowchart TB
    Start(["Hauptloop-Tick"]) --> Mode{"current_mode?"}
    Mode -->|"radio"| Radio["sync_prebuffer() · classify()<br/>Switch-/Streak-Logik · News-Break-Slot-Check · Watchdog"]
    Mode -->|"music"| Music["Musik-Tick: Play/Stop/Zurück/Nächster<br/>write_audio() DIREKT, kein VAD/Fingerprint/STT"]
    Radio --> End(["weiter im Loop"])
    Music --> End
```

Solange `current_mode == "music"` ist, laufen VAD/STT/Fingerprint/
News-Break-Prüfung/Watchdog schlicht nicht — nicht nur pausiert, komplett
aus (Anforderung war "STT/VAD im Musik-Modus komplett aus", nicht nur
pausiert; die beiden Zweige durchflechten zu wollen wäre deutlich
fehleranfälliger gewesen als ein sauberer Fork). Der Übergang radio→music
stoppt `source`, räumt alle Hintergrund-Puffer ab und setzt
`reset_playout()` — eine laufende Nachrichten-Pause wird dabei sauber
beendet. Der Übergang music→radio verbindet frisch zum letzten
`current`-Sender (bleibt während des gesamten Musik-Modus unverändert).
Beide Richtungen persistieren `current_mode` per `settings_store.update()`
**vor** `state.set_mode()` — kein Fenster für "UI zeigt neuen Modus,
Neustart würde aber den alten wiederherstellen".

Programmstart fährt immer erst bedingungslos als Radio hoch
(`source.start()`/`sync_prebuffer()` passieren unabhängig vom Modus), ein
einmaliger Cleanup-Block direkt nach dem Lesen von `state.mode` macht das
danach rückgängig, falls `current_mode` bereits `"music"` war — ein
einzelner Startpfad ist weniger fehleranfällig als zwei.

**Autoresume (seit 2026-08-15)**: beim (Wieder-)Eintritt in den
Player-Modus (Programmstart mit persistiertem `current_mode="music"` ODER
manueller Radio→Musik-Wechsel) startet automatisch Track 0 der
Playlist über einen gemeinsamen `start_folder_playback()`-
Helper (holt die Playlist von `music_folders`, startet Track 0),
aufgerufen an drei Stellen: Programmstart-Cleanup, manueller Play-Klick
und direkt nach `state.set_mode("music")`. Vorher blieb die Wiedergabe in
beiden Fällen inaktiv, bis manuell auf ▶ getippt wurde — vom Nutzer
fälschlich als "Modus wird nicht gemerkt" wahrgenommen (der Modus lief
schon vorher zu 100% serverseitig über `/api/status`, es gibt im ganzen
Repo keine einzige Verwendung von `localStorage`). Kein Persistieren der
exakten Track-Position — jeder (Wieder-)Eintritt beginnt alphabetisch beim
ersten Track (Nutzervorgabe: "ersten Track bzw. weiterlaufend", nicht
"exakte letzte Stelle merken"). Wichtig: das serverseitige Schreiben in
den Icecast-Mount ist von der Browser-Autoplay-Problematik des
`/musik`-Play-Knopfs (siehe SESSION.md) komplett unabhängig — die betrifft
nur das lokale `<audio>`-Element im Browser, nicht die Streamerzeugung.

Der Musik-Tick selbst (Play/Stop/Zurück/Nächster über
`music_folders.tracks()`, rekursiv bis zu `MAX_SCAN_DEPTH`=5
Unterordner-Ebenen, zyklische Playlist) schreibt Audio **direkt** über
`write_audio()`, nicht über die Playout-Deque — es gibt im Musik-Modus
nichts zu erkennen, ein Delay hätte keinen Zweck.

## Anhalten und Fortsetzen

**Stille statt Trennen.** Bliebe die Icecast-Quelle ohne Daten, würfe Icecast sie
nach 10 s (`source-timeout`) hinaus und damit alle Hörer; viele Geräte verbinden
sich danach nicht von selbst neu. Der Hauptloop schreibt deshalb Stille in
Häppchen von `SILENCE_CHUNK_SECONDS` und taktet sich selbst: ffmpeg nimmt aus der
Pipe, so schnell es kann.

**Eigener Zweig oben im Loop**, noch vor dem Modus-Fork. Watchdog, Erkennung,
Nachrichten-Pause und Vorpuffer laufen angehalten schlicht nicht, wie im
Musik-Modus. Die Puffer werden in einem Hintergrund-Thread beendet, weil
`pb.stop()` länger als die 10 s dauern kann.

**Fortsetzen verbindet immer erst die aktuelle Quelle.** Ein gleichzeitig
gewünschter Wechsel (`resume_wanted()`) läuft danach über den normalen Weg im
Loop. Der setzt voraus, dass eine Quelle da ist, und ignoriert etwa einen Klick
auf den laufenden Sender. Der Zustand wird nicht gespeichert. Änderungen an der
Senderliste greifen wie im Musik-Modus erst danach.

## Probehören

Eigener Zustand im Hauptloop (`probe`), gebaut wie das Anhalten: alle Quellen
weg, dann spielt nur der Probesender, der Rest des Loops läuft nicht. Ein
normaler Senderwechsel taugte nicht: Der Filter hätte sofort weitergezappt, und
deaktivierte Sender lehnt er ab.

- `current` bleibt der alte Sender, dorthin geht es zurück. Bei einem Wechsel von
  Probe zu Probe ändert sich das Ziel nicht. Statistik, Titel-Logbuch und
  Ereignisprotokoll zählen die Probe nicht mit.
- Liefert der Sender nichts, geht es nach vier leeren Versuchen zurück. Das muss
  unter 10 s bleiben, sonst wirft Icecast die Quelle samt Hörern hinaus.
- `probe_id` im Status zählt schon den noch nicht abgeholten Wunsch, sonst spränge
  der Knopf kurz zurück.
- Beim Schließen der eingeblendeten Config-Seite schickt die **Startseite** den
  Stopp. Anfragen aus dem Rahmen (auch `sendBeacon`) gehen in Chromium verloren,
  sobald er entfernt wird.
- Änderungen an der Senderliste wirken erst nach der Probe.

## Fernsteuer-API (remote_api.py)

```mermaid
sequenceDiagram
    participant A as Agent
    participant R as RemoteApi (Webserver-Thread)
    participant S as SwitcherState
    participant H as Hauptloop
    A->>R: POST /api/v1/next
    R->>R: Token, Netz, Warteschlange
    R->>S: request_*()
    R->>S: wait_for_requests(Plätze)
    H->>S: pop_*() und umschalten
    H->>S: loop_tick() im nächsten Durchlauf
    S-->>R: erledigt
    R-->>A: neuer Status
```

**Kein eigener Schaltweg.** Die API setzt dieselben Requests wie die WebUI
(`request_switch_relative()` ist der gemeinsame Teil von Weiter und Zurück).
Damit gelten Tot-Markierung, Cooldown und das Beenden der Nachrichten-Pause
ohne Sonderfälle.

**Einer nach dem anderen.** Jeder Request hat in `SwitcherState` nur einen Platz,
und das Ziel von "Weiter" hängt am laufenden Sender. Zwei schnelle `next`
ergäben sonst zusammen einen Schritt. Die Warteschlange hält die Reihenfolge ein.

**Fertig heißt: nächster Durchlauf.** Ein leerer Request-Platz zeigt nur, dass
der Hauptloop ihn abgeholt hat, nicht dass umgeschaltet ist. `loop_tick()` prüft
am Anfang des Durchlaufs: Was dann leer ist, hat ein früherer Durchlauf ganz
erledigt.

**Zugang.** Der Token steht nur in `.env`, weil `settings.json` im Git liegt.
Die Netzprüfung sieht die echte Absenderadresse, Docker reicht sie durch.
Hinter einem Reverse-Proxy sähe sie nur dessen private Adresse, deshalb werden
Anfragen mit `X-Forwarded-For` und Verwandten abgewiesen.

## Ereignisprotokoll und Lese-API (events.py, read_api.py)

```mermaid
flowchart LR
  H[Hauptloop] -->|add / tick / heard| Q[Warteschlange]
  L[Listener-Gate] -->|Hörerzahl| Q
  Q -->|ein Schreib-Thread| DB[(title_log.db<br/>events, listener_samples,<br/>station_heard, event_meta)]
  S[(station_stats, gap_time,<br/>station_gaps, title_log)] --> R
  DB --> R[ReadApi, nur lesend] --> A[/api/read/v1/]
```

**Eigener Pfad und eigener Token.** Der Token der Fernsteuer-API darf schalten,
ein Statistik-Sammler soll das nicht können. Sind beide gleich, bleibt die
Lese-API aus. Zugangsregeln wie dort.

**IDs ohne Lücke für den Leser.** `AUTOINCREMENT`, damit SQLite nach einem
Löschen keine ID neu vergibt, und genau ein Schreib-Thread: Bei mehreren könnte
eine kleinere ID nach einer größeren sichtbar werden, "alles nach x" überspränge
sie. Lücken aus `station_gaps` wurden beim Anlegen einmal übernommen, in
derselben Transaktion wie die `db_id`.

**Titel erscheinen verzögert.** `title_log.last_seen` wird nachgeführt, solange
der Titel läuft. Der erste noch offene Eintrag hält alle späteren zurück, sonst
liefe der Leser an seinem Endstand vorbei.

**Eingriffe ins Umschalten gibt es nicht.** `do_switch()` ruft die frühere
Funktion (jetzt `find_station()`) auf und vergleicht den Sender davor und danach.

**ffmpeg-Fehlertext.** stderr der Quelle geht an einen kleinen Lese-Thread statt
nach /dev/null. Er muss laufend leeren, eine volle Pipe hielte ffmpeg an.
Behalten werden drei Zeilen, Adressen werden entfernt.

**Hänger** misst `tick()` als Abstand zweier Loop-Durchläufe über 2 s. Läufe mit
Umschalten zählen nicht, deren Dauer steht am Ereignis `switch`. Solange der
Loop hängt, kann er nichts eintragen; dafür zeigt `/status` `running: false`,
sobald 30 s nichts mehr an den Encoder ging.

**Schema gegen Antworten:** `SCHEMA` ist Beschreibung und Prüfliste zugleich, ein
Test vergleicht jedes Feld mit echten Antworten.

### Aussetzer beim Hörer (listener_watch.py)

```mermaid
flowchart LR
  I[Icecast] -->|Hörerliste, 1× pro Minute| G[Listener-Gate] --> E[Ereignisprotokoll]
  I -->|access.log + error.log<br/>Volume icecast-logs, nur lesend| T[IcecastLog] --> E
  B[Startseite] -->|POST /api/playback-report| P[PlaybackReports] --> E
```

**Drei Quellen, weil keine allein reicht.** Icecast kennt Gerät und Trennung,
sieht aber kein kurzes Stocken. Ob WLAN oder Mobilfunk, weiß nur der Browser,
über ein VPN ist die Adresse dieselbe.

**Protokolle statt Abfrage:** Den Grund einer Trennung ("fallen too far behind")
nennt nur `error.log`, Dauer und Datenmenge nur `access.log`. Beide Zeilen werden
über die Adresse zusammengeführt, deshalb erscheint ein Abgang bis zu 6 s
verzögert. Die Adresse bleibt im Speicher und wird nicht gespeichert.

**Warteschlange im Browser:** Ein Funkloch lässt sich nicht währenddessen melden.
Die Seite hält Meldungen im `localStorage` und schickt sie nach. Jede hat eine
Kennung, damit eine verlorene Antwort nicht doppelt zählt.

**Neu verbinden macht die Startseite selbst**, der Browser tut es nicht. Auslöser
sind `ended`, `error` und 20 s ohne Ton, denn ein Funkloch lässt die Verbindung
oft ohne Fehler stehen. `wantPlaying` hält fest, ob der Nutzer hören will. An
`pause` allein ist das nicht zu erkennen: Chrome schickt es auch nach einem
Fehler, die Seite gab dadurch im Test nach dem ersten Fehlversuch auf. Während
des Verbindens zählt es als ein Aussetzer mit `outcome: reconnected`.

**Eintrag aus anderen Threads** geht an `add()` vorbei: `_recorded` gehört dem
Hauptloop, eine Änderung mitten in dessen Auswertung bräche ihn ab.

## Musik-Library-Baukasten

Vier Module mit klar getrennten Zuständigkeiten — kein Modul kennt die
Aufgabe der anderen:

```mermaid
flowchart LR
    Player["music_folders.py<br/>PLAYER: alle Ordner, rekursiv bis 5 Ebenen<br/>(Play/Pause/Skip-Button)"] -->|"im Hauptloop, write_audio()"| Out[["Icecast"]]
    Scan["music_scan.py<br/>SCANNER: dieselben Ordner, unbegrenzt tief,<br/>ID3 via mutagen, inkrementell per mtime+Größe"] --> DB[("music_library.db")]
    BPM["music_bpm.py<br/>Tempo-Schätzung via aubio<br/>(60s-Schnipsel pro Track)"] --> DB
    Query["music_query.py<br/>QUERY: Artist/Genre-Teilstring,<br/>Tempo-Schwelle, Duplikat-Erkennung"] --> DB
    Query -->|"fertig aufgelöste Trackliste"| Player
```

**Scan** (`music_scan.py`, Phase 1) läuft ausschließlich aus dem
Webserver-Thread (`POST /api/library/scan`, Hintergrund-Thread +
Progress-Poll wie `station_import.py`, zweiter Start während eines
laufenden Scans wird mit 409 abgelehnt). Eigene DB
(`music_library.db`, getrennt von `fingerprints.db` — andere Domäne, eine
gemeinsame DB wäre nur zufällige Kopplung). Cover werden als Dateien in
einem eigenen beschreibbaren Mount (`music_library_covers/`) gecacht,
Dateiname = SHA1-Hash des relativen Track-Pfads (kein DB-Lookup nötig, um
zu wissen, wohin ein Re-Scan das Cover schreibt). **Inkrementell per
mtime+Größe**: nur bei Änderung wird tatsächlich mutagen/ID3-APIC gelesen
(teurer Teil) — der erste Scan einer Sammlung bleibt zwangsläufig
langsam, jeder folgende wird massiv billiger. Ein "Gefunden"-Set schützt
vor Fehlbereinigung: eine Datei, die zwar noch auf der Platte liegt aber
gerade nicht lesbar ist (kaputte MP3, kurzer SMB-Hänger), wird trotzdem
zum "gefunden"-Set hinzugefügt (nur das Parsing wird übersprungen) — sonst
würde die Aufräum-Phase einen gültigen DB-Eintrag für eine nur
VORÜBERGEHEND defekte Datei fälschlich als "gelöscht" werten und
entfernen. Upsert läuft über `filepath` (UNIQUE-Constraint).

**Query** (`music_query.py`, Phase 2) läuft ebenfalls nie im Hauptloop —
gleiche Kurzlebige-Connection-Begründung wie bei `fingerprint.py`
(sqlite3 nicht thread-sicher). Bewusst **kein echter Query-Parser**: nur
zwei Filterarten (`query_by_artist()`/`query_by_genre()`, simples
`LIKE '%wert%'`) für eine Handvoll fester Buttons, kein freies
Eingabefeld — Genre-Tags sind ID3-Freitext ohne feste Taxonomie ("Rock"
vs. "Classic Rock"), Teilstring-Match ist die einzige praktikable
Näherung ohne eigene Genre-Normalisierung. "klassik" matcht deshalb NICHT
automatisch "Classical" (keine Synonym-Liste, bewusste Grenze). Ein
Query-Play **ersetzt** eine laufende Wiedergabe sofort (Klick = "ab jetzt
DIESE Playlist"), anders als der große Play-Button, der nur bei Idle
wirkt. Die DB speichert `filepath` relativ zum festen Mount
`/app/music_library`, nicht zum gewählten Ordner: So bleiben Einträge gültig, wenn
sich die Ordnerliste ändert. Ältere DBs rechnet `migrate_paths()` beim nächsten Scan
einmalig um (`PRAGMA user_version`). Fehlt ein Ordner beim Scan, behält er seine
Einträge.

**Duplikat-Erkennung** (`music_query.find_duplicates()`) ist reiner
**Metadaten**-Abgleich (normalisiertes Artist+Titel-Paar: klein
geschrieben, Whitespace getrimmt+kollabiert in Python, SQLite kennt kein
eingebautes "mehrere Leerzeichen kollabieren"), KEIN Audio-Fingerprint-
Vergleich (bräuchte eigenen Analyse-Code, bewusst zurückgestellt).
Erkennt dadurch z.B. denselben Song als MP3 UND FLAC, aber NICHT
inhaltlich identisches Audio mit abweichenden/fehlenden Tags. Tracks ohne
Artist ODER Titel werden von der Gruppierung ausgeschlossen (sonst würden
alle untaggten Dateien fälschlich als eine riesige Gruppe erscheinen);
nur Gruppen mit ≥2 Treffern werden zurückgegeben, inklusive Dateigröße
als Entscheidungshilfe. `GET /api/library/duplicates` ist reiner
Lese-Endpoint, bewusst ohne UI-Anschluss (nur Anzeige/Meldung, keine
Lösch-Aktion).

**BPM** (`music_bpm.py`, Phase 3) liefert die Datengrundlage für
`query_by_tempo(db, "fast"|"slow")` mit festen Schwellwerten
(`FAST_BPM_MIN=120`, `SLOW_BPM_MAX=90` in `music_query.py`) — der Bereich
dazwischen fällt bei beiden raus, eine grobe, nachjustierbare Konvention,
keine Musikwissenschaft. **aubio statt librosa** (Nutzer-Entscheidung):
librosa zieht einen sehr schweren Dependency-Baum (numba+llvmlite allein
>100 MB); aubio ist zur Laufzeit sehr leicht (~0,25s pro Track inkl.
ffmpeg-Decode eines 60s-Schnipsels). **aubio 0.4.9 (PyPI, 2019) baut
nicht sauber gegen aktuelles numpy** (live aufgetreten:
`PyUFuncGenericFunction` erwartet seit numpy>=1.22 `const npy_intp*`) —
das Dockerfile lädt den Source-Tarball per `curl` direkt von PyPI
(`pip download` hängt sich in diesem Image an einer isolierten
Build-Umgebung auf), patcht die zwei betroffenen Funktionssignaturen per
`sed` und installiert mit `pip install --no-build-isolation`. Nur ein
60s-Schnipsel wird dekodiert, nicht der komplette Track. BPM-Analyse
läuft im selben Scan-Durchlauf wie das ID3-Parsing; ein dritter Zweig in
`scan_library()` (unverändert + `bpm IS NULL` → nur `UPDATE ... SET bpm`
statt vollem Reparse) sorgt dafür, dass die BPM-Migration auch bereits
gescannte, unveränderte Dateien nachträglich befüllt (`bpm_backfilled`-
Zähler), ohne sie als "unverändert, also überspringen" dauerhaft bei
`bpm=NULL` zu belassen.

**Format-Erweiterung**: `AUDIO_EXTENSIONS` (in
`music_library.py`, geteilt zwischen Einlesen und Scan) deckt MP3, FLAC, OGG, M4A, rohes
ADTS-AAC, WAV und APE ab. Playback brauchte keine Änderung (ffmpeg ist
container-/codec-agnostisch), die Arbeit steckt in der Metadaten-/
Cover-Extraktion, an echten Testdateien verifiziert:

- FLAC/OGG/MP4 liefern über `mutagen.File(pfad, easy=True)` normalisierte
  Text-Tags; nur die Cover-Extraktion braucht Format-spezifischen Code
  (`_read_cover_bytes()`: FLACs `.pictures`, OGGs Base64-`metadata_block_picture`,
  MP4s `covr`-Atom) — kein gemeinsames mutagen-API dafür.
- **WAV wird von mutagen NICHT "easy"-gewrappt** — `WAVE(pfad).get("artist")`
  liefert IMMER `None`, obwohl ID3-Tags unter rohen Frame-IDs (`TPE1`)
  durchaus vorhanden sein können.
- **Rohes ADTS-AAC**: mutagens Auto-Erkennung erkennt eine getaggte
  `.aac`-Datei FÄLSCHLICH als MP3 (wegen des ID3v2-Headers) und crasht am
  MPEG-Frame-Sync (`HeaderNotFoundError`, live reproduziert) — ohne
  Sonderbehandlung wäre jede getaggte AAC-Datei bei jedem Scan als Fehler
  markiert und nie eingelesen worden.
- **APE hat kein standardisiertes Cover-Feld** — Cover-Extraktion wird
  dafür bewusst nicht versucht. **Nicht gegen eine echte `.ape`-Datei
  verifiziert** (siehe "Offene Punkte" unten): das Image-ffmpeg hat einen
  Decoder, aber keinen Encoder für Monkey's Audio.

`audio_tags.py` bündelt die dafür nötige format-übergreifende Weiche
(`RawId3EasyAdapter` für WAV/AAC, `open_tags()`, `extract_year()`) und
wird von zwei Seiten genutzt: `music_scan.py` (Scan) UND dem Hauptloop
(`radiosabbelnich.py`s `start_music_track()`/`start_news_break_mp3()`) für
die **Live-Tag-Anzeige während der Wiedergabe** — Titel/Interpret/Album/
Jahr, mit Fallback-Kaskade (fehlender Titel-Tag → Dateiname; fehlende
weitere Felder → `None`, Darstellung entscheidet der Aufrufer). Aufruf
passiert einmal PRO TRACK-START, nicht im ~1s-Analysetakt. Bewusst EIN
Codepfad für Ordner- UND Query-Modus (frischer Read von der Datei statt
der in `music_query.py` bereits vorhandenen DB-Werte) statt zweier
divergierender Pfade. Kein Cover, keine Restzeit/Dauer in der Anzeige
(siehe "Offene Punkte" unten).

## STT-Sprachfilter (stt_filter.py)

Zusätzliches Signal per Speech-to-Text, komplett unabhängig von
`fingerprint.py`: wo VAD/Heuristik nur "menschliche Stimme" erkennen
(Gesang zählt da mit), prüft `stt_filter.py` den Inhalt.

```mermaid
flowchart LR
    Win["Analyse-Fenster (mono)"] --> Sample["SttFilter.sample_async()<br/>(Hintergrund-Thread, Busy-Guard)"]
    Sample --> Engine{"Engine?"}
    Engine -->|Vosk| VoskC["pro Sprache eigenes Modell,<br/>LRU-Cache (MAX_LOADED_VOSK_LANGUAGES)"]
    Engine -->|Whisper| WhisperC["ein multilinguales Modell,<br/>Sprachcode pro Aufruf"]
    VoskC --> Verdict["Verdict: Text + Konfidenz + Sprache"]
    WhisperC --> Verdict
    Verdict --> Combine["combine_label()<br/>verknüpft mit VAD/Heuristik-Label (and/or)"]
    Combine --> SwitchLogik["Switch-/Streak-Logik"]
```

Die einzige Kopplungsstelle mit der bestehenden Switch-Logik ist
`stt_filter.combine_label()`, eingehängt in die `classify()`-Closure in
`main()` — Streak-Zählung/Fingerprint-Trigger/`do_switch()` bleiben
dadurch unverändert, Fingerprint merkt von alldem nichts.

**Mehrsprachigkeit**: die erwartete Sprache hängt seit 2026-08-29 primär
am **Sender selbst** (`station["language"]`, Freitext-Override, gepflegt
über die Senderliste), mit Rückfall auf die alte, weiterhin bestehende
**Kategorie**-Zuordnung (`cfg["category_languages"]`) und zuletzt
`DEFAULT_STT_LANGUAGE` — Priorität und Auflösung sitzen komplett in
`settings_store.resolve_stt_language(station, cfg)`. Der Hauptloop reicht
dasselbe `stt_lang` an `stt.sample_async()` (Sampling-Ziel) UND
`classify()` (Verdict-Interpretation) weiter, sonst würde z.B. im ersten
Fenster nach einem Senderwechsel mit falscher Sprache gesampelt.
`_fresh_verdict()` prüft neben dem Alter auch, ob das Sprach-Tag des
Verdicts zu `expected_language` passt — sonst würde ein noch nicht
abgelaufener Befund einer VORHERIGEN Sprache fälschlich mit der Schwelle
der neuen Sprache bewertet. Der Kategorie-Fallback bleibt bewusst
erhalten (nicht durch den Sender-Override ersetzt), weil er sich für
Sender eignet, die noch keine eigene Sprache gepflegt bekommen haben
(z.B. frisch importierte) — additiv statt Breaking Change.

**Engine-Asymmetrie bestimmt die Architektur**: Whisper ist multilingual
(ein geladenes Modell, Sprachcode nur pro `transcribe()`-Aufruf) — eine
zusätzliche Sprache kostet dort kein zusätzliches RAM. Vosk braucht ein
komplett eigenes Modell PRO Sprache, deshalb Lazy-Load
(`_get_vosk_engine()`) plus `MAX_LOADED_VOSK_LANGUAGES` (Default 2) als
LRU-Cache. Sowohl Erfolg ALS AUCH Fehlschlag werden gecacht
(Fehlertext statt `_VoskEngine`-Objekt), damit ein kaputter Modellpfad
nicht bei jedem Sample-Tick erneut das Dateisystem anfasst.
Engine-Reload bei laufendem Sample ist sicher: `sample_async()` kopiert
die Engine-Referenz lokal in den Thread, bevor `reload()` sie austauschen
kann — ein bereits laufender Sample läuft sauber zu Ende.

**Modell-Download ohne Konsolenzugriff** (`vosk_catalog.py`/
`vosk_download.py`, seit 2026-08-29): die alten `VOSK_MODEL_FOLDER(_EN)`-
Mounts in `docker-compose.yml` sind `:ro` (read-only) UND erfordern für
jede weitere Sprache eine manuelle Compose-Zeile + Neustart — beides
unvereinbar mit "per WebUI ohne Konsole". Deshalb ein zusätzlicher,
BESCHREIBBARER Sammel-Mount `VOSK_MODELS_FOLDER` (Container-Pfad
`/app/vosk-models`, Konstante `webui.VOSK_MODELS_DIR`), analog zum
bereits bestehenden `whisper_cache`-Mount (dort lädt faster-whisper
genauso selbst nach). `vosk_catalog.CATALOG` ist eine statische, von Hand
kuratierte Liste (kein JSON-Index bei alphacephei.com verfügbar, siehe
SESSION.md-Recherche) — `key` (Sprachcode+Variante, z.B. `"en-small"`) ist
NICHT der Sprachcode selbst, weil ein Sprachcode in
`stt_filter.languages` nur einen Modellpfad gleichzeitig halten kann.

`vosk_download.download_and_install()` läuft komplett unter Temp-Namen
(`.download-<code>.zip`, `.extract-<code>/`) INNERHALB von
`VOSK_MODELS_FOLDER` -- der finale Zielordner `<code>/` entsteht
AUSSCHLIESSLICH durch einen einzigen abschließenden `os.rename()`
(atomar, weil alles auf demselben gemounteten Dateisystem liegt — anders
als bei `stations_store._write()`, das betrifft nur einzeln
gebindmountete DATEIEN, hier ist der ganze Ordner gemountet). Ein
`finally`-Block räumt Temp-Reste bei JEDEM Ausgang auf (Erfolg wie
Fehlschlag) — dadurch kann nie ein halb entpackter Ordner unter dem
finalen Namen liegen bleiben, der fälschlich als "vorhanden" durchgeht.
Speicherplatz wird VOR dem Download per `shutil.disk_usage()` geprüft
(Sicherheitsfaktor 2.5x der grob geschätzten Katalog-Größe, weil Zip UND
entpackte Kopie kurzzeitig gleichzeitig auf der Platte liegen).
Fortschritt läuft über Polling (`webui.VoskDownloadState`, Kopie des
`ImportState`-Musters vom Sender-Import) statt SSE/WebSocket — der
`ThreadingHTTPServer` hier ist synchron, Polling ist damit konsistent mit
JEDEM anderen Langläufer im Projekt (Sender-Import, Musik-Scan,
Kalibrierung), keine neue Infrastruktur für nur dieses eine Feature.

Herkunft eines Sprach-Eintrags (`languages[code]["source"]`, `"manual"` |
`"downloaded"`) entscheidet beim Löschen, ob zusätzlich `shutil.rmtree()`
auf die Modell-Dateien erlaubt ist — NUR wenn `source == "downloaded"`
UND der Pfad nachweislich (per `os.path.realpath()` + Präfix-Vergleich
`real_path == real_root or real_path.startswith(real_root + os.sep)`,
NICHT nur `startswith(real_root)` ohne Trennzeichen, das ließe
`/app/vosk-models-evil/` fälschlich durch) unter `VOSK_MODELS_DIR` liegt.
Doppelte Absicherung bewusst: ein alter, `:ro` gemounteter Pfad ist zwar
ohnehin nicht schreibbar, aber die Herkunfts-Prüfung verhindert den
riskanten `rmtree()`-Versuch schon davor, statt sich auf den impliziten
Fehlschlag durch fehlende Schreibrechte zu verlassen.

**Automatische Sender-Sprach-Erkennung** (`vosk_language_check.py`, seit
2026-08-29): eigenständiges CLI-Werkzeug (`docker exec`), KEIN Teil von
Hauptloop oder WebUI — erkennt die gesprochene Sprache je Sender, um das
`language`-Feld (siehe oben, "Mehrsprachigkeit") automatisch statt von
Hand zu befüllen. Nimmt CAPTURE_SECONDS (Default 30s) Audio per ffmpeg
auf (exakt `station_import.check_reachable()`s select()-Lese-Loop, hier
aber mit tatsächlich aufgehobenem PCM statt nur Byte-Zählung), zerlegt in
`stt_filter.CLIP_SECONDS`-Häppchen und lässt JEDE konfigurierte Sprache
(alle gleichzeitig geladen, NICHT der Lazy-Load+LRU-Cache aus
`stt_filter.SttFilter` — der ist fürs Live-Sampling einer einzigen
erwarteten Sprache gebaut) gegen jeden Häppchen antreten. Sieger nur bei
mindestens `MIN_CONFIDENT_CLIPS` Treffern UND `MIN_LEAD` Vorsprung vor der
zweitplatzierten Sprache — sonst "unklar" statt eines geratenen, aber
stillschweigend falschen Tags.

Zwei beim Bau/Testen tatsächlich aufgetretene Fallstricke, deshalb hier
festgehalten:
- `capture_pcm()` darf NICHT nur die Wall-Clock-Wartezeit begrenzen,
  sondern muss zusätzlich hart bei `seconds` Sekunden AUFGENOMMENEM Audio
  abbrechen -- eine Quelle, die schneller als Echtzeit liefert (z.B. ein
  CDN-Vorrat, siehe der bekannte BBC-Radio-Scotland-Fall in
  `station_import.py`), würde sonst unbegrenzt viel Audio in den Speicher
  lesen, bevor die Zeit-Deadline überhaupt greift (per Testserver mit
  einer schneller-als-Echtzeit servierten Datei tatsächlich reproduziert).
- Das Skript schreibt bei `--apply` direkt über `stations_store.py` in
  `stations.json`, läuft aber als SEPARATER Prozess (`docker exec`) OHNE
  Zugriff auf das In-Memory `SwitcherState` des Hauptloops -- die neuen
  `language`-Werte würden dadurch NICHT sofort wirken.
  `SwitcherState.active_stations` ist ein reiner Cache
  (`self._active_stations`), der nur in `reload()` aktualisiert wird, und
  `reload()` läuft nur, wenn `state.pop_reload_request()` true liefert --
  ein Flag, das ausschließlich von `state.request_reload()` in den
  WebUI-Handlern gesetzt wird. Ein externer Prozess kann dieses
  In-Memory-Flag nicht direkt setzen. Lösung: `trigger_reload()` löst nach
  einem erfolgreichen `--apply` automatisch eine beliebige, unveränderte
  POST-Anfrage über die reguläre Config-API aus (`localhost:5000`,
  Container-intern fest verdrahtet, siehe `Dockerfile`-ENTRYPOINT) --
  `reload()` liest dabei ohnehin die GESAMTE `stations.json` neu ein,
  welcher Sender die Anfrage ausgelöst hat, ist egal. Schema (HTTP vs.
  HTTPS) ist von außen nicht bekannt (`tls_enabled` ist
  Laufzeit-Konfiguration, siehe TLS-Abschnitt) -- deshalb HTTPS mit
  deaktivierter Zertifikatsprüfung zuerst probiert, bei Fehlschlag HTTP
  als Fallback. Rein informativ scheiternd (WebUI deaktiviert oder gerade
  nicht erreichbar): dann bleibt die bereits korrekt geschriebene
  `stations.json`-Änderung einfach bis zum nächsten ohnehin fälligen
  Reload liegen, kein harter Fehler.

Sampling läuft kontinuierlich (nicht nur bei VAD-Label "speech"), sonst
wäre `combine_mode="or"` wirkungslos — pausiert nur während
`news_break_active` und wenn der Filter global deaktiviert ist. Ohne
(passenden/frischen) Befund ist `combine_label()` ein reines No-Op und
gibt das VAD-Label unverändert zurück — dadurch deaktiviert sich das
Feature bei einem Modell-Ladefehler faktisch selbst.

Konfidenzwerte sind **Best-Effort-Proxys, keine kalibrierten
Wahrscheinlichkeiten** (Vosk: echte Wort-Konfidenz nur bei manchen
Modellen, sonst Wortanzahl-Proxy; Whisper: gar keine Sprache-Konfidenz,
nur `1 - no_speech_prob` als Näherung). Gemessen am
`vosk-model-small-de-0.15`-Default gegen echte Sender:
Deutschlandfunk-Sprache nie unter 0.83, Schlager-Gesang im Schnitt 0.38 —
`confidence_threshold=0.75` (Default) liegt mit Marge dazwischen. Klar/
langsam gesungener Schlager erzeugt aber gelegentlich kurze, grammatisch
plausible Wortfetzen mit hoher Konfidenz (~20% der gemessenen
Schlager-Clips lagen trotzdem über 0.75) — `combine_mode="and"`
reduziert das deutlich, ist aber kein Allheilmittel (siehe "Offene
Punkte" unten).

Ein geführter **Kalibrierungs-Wizard** hilft bei der Schwellwertwahl pro
Sprache: `SwitcherState` hält dafür `_calibration` (Sprache/Stufe/beide
Sample-Listen) bewusst OHNE request/pop, weil eine Kalibrierungs-Session
keinen der Player-kritischen Zustände berührt — der Webserver-Thread
schreibt direkt lock-geschützt, der Hauptloop hängt per
`add_calibration_sample()` an. Ist eine Session aktiv, erzwingt der
Hauptloop ihre Sprache als STT-Ziel UND pausiert die komplette Switch-/
Streak-Logik für den Tick — sonst könnte ein durch die Kalibrierungssprache
verfälschtes `combine_label()`-Ergebnis mitten in der Kalibrierung einen
automatischen Wechsel auslösen. `add_calibration_sample()` verwirft
Samples ohne erkannten Text (leerer Text = "keine Wort-Hypothese",
semantisch etwas anderes als "niedrige Konfidenz" — beides ungefiltert
zieht `speech_min` künstlich auf 0). `suggest_confidence_threshold()`
schlägt die Grenze zwischen `max(music_samples)` und `min(speech_samples)`
vor (`_THRESHOLD_MARGIN_RATIO=0.7` Richtung Sprache gewichtet); der Wizard
schaltet selbst NIEMALS einen Sender um.

## Nächtlicher Sender-Scan (night_scan.py)

Erkennt automatisch die gesprochene Sprache je Sender per Whisper-
Sprach-ID (`WhisperModel.detect_language()`, faster-whisper ≥1.5, im
laufenden Container geprüft: Version 1.2.1) — ein einzelner,
leichtgewichtiger Encoder-Durchlauf statt echter Transkription (kein
Beam-Search), braucht KEIN sprachspezifisches Modell wie Vosk. Ergebnis
landet NUR als Vorschlag in `settings.json` (`night_scan.suggestions`),
NIE automatisch im `language`-Feld eines Senders — der Nutzer bestätigt
jeden Fund einzeln über die Config-Seite.

```mermaid
flowchart LR
    Sched["NightScanScheduler (webui.py)<br/>Hintergrund-Thread, prüft alle 60s<br/>Zeitfenster + last_run_date"]
    Sched -->|"Fenster erreicht ODER<br/>'Jetzt scannen'-Knopf"| Run["night_scan.run_scan()"]
    Run -->|"Batches à concurrency<br/>(Default 1 = sequenziell)"| Scan["night_scan.scan_station()<br/>pro Sender"]
    Scan --> FFmpeg["ffmpeg-Verbindung<br/>(wie station_import.py)"]
    FFmpeg --> VAD["speech_detector.SpeechDetector<br/>NUR Sprache-Fenster sammeln"]
    VAD -->|"genug Sprache (min_speech_seconds)"| Whisper["WhisperModel.detect_language()"]
    VAD -->|"Timeout, zu wenig Sprache"| Music["label='music'"]
    FFmpeg -->|"gar kein Audio"| Unreachable["label='unreachable'"]
    Whisper --> Suggestion["settings_store.set_night_scan_suggestion()"]
    Music --> Suggestion
    Unreachable --> Suggestion
    Suggestion --> UI["Config-Seite: Vorschlags-Tabelle<br/>Übernehmen -> stations_store.set_language()"]
```

**Warum ein Sammel-Fenster statt einer festen Aufnahmedauer** (anders als
`vosk_language_check.py`, das immer exakt `CAPTURE_SECONDS` am Stück
aufnimmt und danach die Clips bewertet): Whisper-Sprach-ID braucht
zusammenhängende Sprache, keine durchmischten Musik/Sprache-Clips wie bei
Vosks Mehrheitsentscheid über viele kurze Häppchen. `scan_station()`
liest deshalb Fenster für Fenster (`WINDOW_SECONDS=3.0`, wie
`stt_filter.CLIP_SECONDS`), klassifiziert JEDES per
`speech_detector.SpeechDetector.classify()` (dasselbe Silero-VAD wie im
Live-Betrieb, nicht Whispers eigenes gebündeltes VAD — Konsistenz mit dem
Rest des Systems) und sammelt NUR die als "speech" erkannten Fenster in
einen Puffer, bis `min_speech_seconds` erreicht ist. Erst DANN läuft
`detect_language()` auf dem zusammenhängenden Sprache-Puffer.

Zwei mögliche Abbruchgründe für die Sammelschleife, beide ZWINGEND
notwendig (siehe unten für den konkret aufgetretenen Bug): die
Wall-Clock-Deadline (`time_left <= 0`) UND ein zusätzlicher
Byte/Sekunden-Deckel (`total_seconds < capture_timeout_seconds` als
Schleifenbedingung). Ohne den zweiten Deckel würde eine schneller-als-
Echtzeit liefernde Quelle (z.B. ein CDN-Vorrat, siehe der bekannte
BBC-Radio-Scotland-Fall in `station_import.py`) beliebig viel Audio
verarbeiten, bevor die Wall-Clock-Zeit die Deadline überhaupt erreicht --
per Testserver (60s Audio ohne Echtzeit-Drosselung ausgeliefert)
tatsächlich reproduziert: `capture_timeout_seconds=8` verarbeitete ohne
den zweiten Deckel 60s statt der erwarteten ~8-9s. Exakt dieselbe
Fehlerklasse wie der analoge, in derselben Session zuerst in
`vosk_language_check.capture_pcm()` gefundene und gefixte Bug.

Drei (plus ein Fehlerfall) mögliche `label`-Werte, "music" ist ein
NÜTZLICHES Ergebnis, kein Fehlschlag: "detected" (Sprache+Konfidenz),
"music" (Audio kam an, nie genug Sprache im Zeitbudget), "unreachable"
(nie Audio angekommen), "error" (Whisper-Aufruf selbst scheiterte, z.B.
korrupter Puffer -- von "unreachable" unterschieden, weil hier
durchaus Sprache gefunden wurde).

**Scheduling** (`webui.NightScanScheduler`, Kopie des
`update_check.UpdateChecker`-Musters): Hintergrund-Thread pollt alle 60s,
startet automatisch höchstens EINMAL pro Kalendertag
(`night_scan.last_run_date`), nur innerhalb `night_scan.enabled_hours`
(gleiches `[start, end)`-Schema wie `news_break.active_slot()`). Der
manuelle "🌙 Jetzt scannen"-Knopf teilt sich denselben `NightScanState`
wie der automatische Pfad (`state.start()` lehnt einen zweiten
gleichzeitigen Lauf ab) und ignoriert bewusst Zeitfenster/Kalendertag.
Ein AUTOMATISCHER Lauf bricht sauber ab, sobald das Fenster endet
(`should_stop()` prüft bei jedem Batch `_in_window()` erneut), ein
MANUELLER Lauf nur über den expliziten Stop-Knopf.

**Priorisierung**: seit 2026-08-29 wird die GESAMTE Senderliste
abgedeckt (`stations_store.load_all()`, vorher nur `load_active()`) --
die meisten der 300+ deaktivierten Sender wurden nie bewusst deaktiviert,
sondern nur nie geprüft (Sender-Import legt neue Sender standardmäßig
deaktiviert an). Zweistufiger Sortierschlüssel:
`(not station["enabled"], scanned_at.get(id, 0))` -- AKTIVE Sender
IMMER zuerst (Tupel-Vergleich: `(False, ts)` < `(True, ts)`), erst
INNERHALB jeder der beiden Gruppen greift die bisherige "nie gescannt
zuerst, dann längste Zeit her"-Logik. Bei mehreren hundert Sendern zieht
sich ein erster kompletter Durchlauf über mehrere Nächte -- das ist
unproblematisch, weil `scanned_at` PRO SENDER SOFORT geschrieben wird
(`NightScanState.record_result()`, nicht erst am Lauf-Ende), ein
abgebrochener/fenster-endender Lauf hinterlässt also für alles bis dahin
Geprüfte korrekte Zeitstempel; das nächste Fenster sortiert automatisch
weiter dort, wo aufgehört wurde -- kein eigener Resume-Mechanismus nötig.

`scanned_at` wird bewusst GETRENNT von `suggestions` gehalten (siehe
`settings_store.py`-DEFAULTS-Kommentar) -- ein Bestätigen/Verwerfen
entfernt nur den Vorschlag, NICHT den Zeitstempel, sonst würde der Sender
beim nächsten Lauf wieder ganz vorne in der Warteschlange landen
(fälschlich wieder als "nie gescannt" behandelt).

**Fortschrittsanzeige** (Config-Seite, `renderNightScanCoverage()`):
reine Frontend-Berechnung ohne eigenen Endpoint -- die nötigen Daten
(`lastStationsData` aus `/api/config/stations`, das schon `load_all()`
liefert, UND `night_scan.scanned_at` aus `/api/config/settings`) sind
beim Laden der Config-Seite ohnehin schon da. Zählt getrennt nach
aktiv/deaktiviert, wie viele der noch offenen (kein `language`-Feld)
Sender bereits einen `scanned_at`-Eintrag haben -- beantwortet die zwei
Fragen, die bei 350+ Sendern sonst schwer zu überblicken wären: "ist der
Aktiv-Durchlauf durch?" und "wie weit ist der große Rest?". Die
Vorschlags-Tabelle selbst hatte schon vorher keinen Aktiv-Filter (zeigt
einfach alles in `night_scan.suggestions`) -- Vorschläge für deaktivierte
Sender erscheinen deshalb ohne Zusatzarbeit in derselben Tabelle, nur um
eine Status-Spalte ("aktiv"/"deaktiviert") und dieselbe
Aktiv-zuerst-Sortierung wie beim Scan selbst ergänzt. "Übernehmen" setzt
bewusst NUR das `language`-Feld, NIE `enabled` -- das Freischalten eines
Senders bleibt eine getrennte, manuelle Entscheidung über die normale
Sender-Liste.

**Ressourcen-Abwägung**: `concurrency` Default **1** (strikt sequenziell),
bewusst konservativer als `vosk_language_check.py` (Default 4) -- dieser
Job läuft unbeaufsichtigt nachts und teilt sich den Host mit dem
laufenden Hauptloop (Silero-VAD/Vosk-STT/Icecast-Encoding laufen dort
kontinuierlich weiter, siehe `resource_monitor.py`). Ein eigenes
`WhisperModel`-Objekt (nicht `stt_filter.SttFilter`s Live-Engine-Slot --
dessen "Vosk/Whisper nie gleichzeitig geladen"-Regel gilt nur für DESSEN
einen Switching-Slot, siehe STT-Sprachfilter-Kapitel oben) wird pro
Scan-Lauf frisch geladen (`night_scan.load_whisper_engine()`), nutzt aber
denselben beschreibbaren `whisper_cache`-Mount wie der Live-Betrieb
(`WHISPER_DOWNLOAD_ROOT`) -- ein zweiter Download derselben Modellgröße
entfällt dadurch.

Live gegen echte Sender verifiziert (19 aktive Sender, 13 davon ohne
eigenes `language`-Feld): 3 sprachlastige Sender korrekt mit 0.98-0.996
Konfidenz als `de` erkannt, alle übrigen (musiklastigen, darunter auch
ein tatsächlich englischsprachiger Sender bei knapp bemessenem
Test-Zeitbudget) korrekt als "music" statt eines falschen Sprachtipps --
kein einziger Fehltreffer. Nach der Erweiterung auf die komplette
Senderliste (2026-08-29) erneut live verifiziert: `total` im
Scan-Status zeigte korrekt 351 (358 Sender insgesamt minus 7 bereits
zugeordnete), der Scan wechselte nach genau den 12 verbliebenen aktiven
Sendern nahtlos zu deaktivierten (per Log/Status-Polling live
mitverfolgt), ein per Stop-Knopf abgebrochener Lauf hinterließ konsistent
sowohl Vorschläge als auch `scanned_at`-Einträge für alle bis dahin
geprüften Sender (aktiv UND deaktiviert).

## Config-Seite

Ein Template (`_CONFIG_PAGE_HTML` in `webui.py`), kein Framework. Alle
Abschnitte liegen gleichzeitig im DOM; die Reiter blenden nur um, damit
Laden, Pollen und Speichern unabhängig vom sichtbaren Reiter laufen.

```mermaid
flowchart LR
  H[URL-Hash] --> T[showTab]
  T --> S[#sender: Senderliste, Sender-Infos]
  T --> P[#pausen: Nachrichten-Pause, Schutzliste, Deutsch-Skip, Puffer]
  T --> R[#sprache: STT, Sprachen, Kalibrierung, Nachtscan, Fingerprint-DB]
  T --> M[#musik: Player, Logbuch, Statistik, Song-Kennzahlen]
  T --> Y[#system: HTTPS, Stream-Adresse, Update, Sprache, Ressourcen]
```

- Der Hash wird mit `history.replaceState` gesetzt, nicht über
  `location.hash`: die Seite läuft auch als Fenster (iframe) über dem
  Player, dessen "zurück" `history.back()` benutzt. Jeder zusätzliche
  Verlaufseintrag schlösse nur den Reiter statt des Fensters.
- Die Meldung (`#msg`) ist fest am unteren Rand. Ist der Dialog "Sender
  hinzufügen" offen, wird sie in ihn umgehängt, weil ein modaler Dialog
  alles außerhalb verdeckt.
- Herkunft und Codec der Senderliste kommen aus dem Feld `info` von
  `/api/status` (nur aktive Sender, nur bei eingeschalteten Sender-Infos).
  `/api/config/stations` liefert nur die von Hand gesetzten Werte.

## Media Session (Medientasten, "Aktuelle Wiedergabe")

Startseite und `/musik` teilen sich `_MEDIA_SESSION_JS` in `webui.py`
(eingesetzt wie `_UPDATE_JS`), jede Seite hat ihr eigenes `updateMediaSession()`.

- **Logos werden im Browser vergrößert.** Chromium verwirft Cover unter 71 px und
  zeigt dann das Browser-Logo, die gespeicherten Senderlogos haben höchstens
  64 px. Ein Canvas macht daraus 256 px als `data:`-Adresse.
- Ein Logo, das nicht lädt, wird gemerkt. `showCurrent()` baut das Bild bei jedem
  Status neu, sonst wechselte das Cover im Sekundentakt zwischen Logo und Icon.
- **Die Tasten klicken die vorhandenen Knöpfe.** `click()` auf einem gesperrten
  Knopf tut nichts, die Sperren gelten also mit. Start/Stopp ist ein Umschalter,
  deshalb prüfen `play` und `pause` vorher den Zustand.
- `playbackState` folgt auf der Startseite dem Knopf, nicht nur `audio.paused`:
  Während des Neuverbindens soll das System "Pause" anbieten.
- Stopp entlädt auf der Startseite die Quelle. Chromium beendet damit die
  Sitzung, die Play-Taste kommt danach nicht mehr an. Unter `/musik` bleibt die
  Quelle gesetzt, dort geht es.
- **Dauer und Position** (`track_position` in `/api/status`): Vorssaint sucht
  Liedtexte nur mit einer Dauer, die auf 2 s zu lrclib.net passt. Die Dauer kommt
  von iTunes (`_itunes_duration()`), sonst aus der BOB-Schnittstelle, bei Dateien
  aus der Datei. Die Position ist geschätzt: Zeit seit dem Auftauchen des Titels,
  minus Playout-Deque, minus Puffer im Browser. Nach einem Wechsel mitten in einen
  Song ist sie falsch, der Beginn ist dann nicht zu ermitteln. Ohne Dauer wird
  nichts gemeldet.

## Mehrsprachiges Web-Interface (i18n.py)

`i18n.py` ist reine Domänenlogik, übersetzt ausschließlich das, was der
Nutzer im Browser sieht (Labels, Buttons, `alert()`/`confirm()`) — Logs,
Code-Kommentare und die von den `*_store.py`-Modulen geworfenen
`ValueError`-Texte bleiben deutsch.

Englisch ist die im Code eingebettete Basissprache (`_BASE_STRINGS`,
immer vollständig). Weitere Sprachen kommen als externe `.lng`-
Sprachpakete aus `language/` (Key=Value, `#!code=`/`#!name=`/`#!flag=`-Metazeilen)
— gewählt statt JSON, weil alle Strings Ein-Zeiler ohne echte
Zeilenumbrüche sind und Key=Value ohne Anführungszeichen-Escaping von
Hand editierbar bleibt. Eine `.lng`-Datei muss NICHT vollständig sein:
`_discover_languages()` merged pro Sprache `_BASE_STRINGS` mit den in der
Datei gefundenen Keys, ein fehlender Key fällt für GENAU diesen Key auf
Englisch zurück statt die ganze Sprache scheitern zu lassen.

Beide Templates (`_PAGE_HTML`/`_CONFIG_PAGE_HTML`) bleiben je ein
Quelltext mit `data-i18n*`-Attributen, einmal PRO SPRACHE beim
Modul-Import vorgerendert (`_render_i18n_variants()`, drei Platzhalter
ersetzt) statt pro Request neu — `do_GET` wählt nur per
`state.language`-Lookup aus den fertigen `_PAGE_HTML_BYTES`.
`_check_i18n_coverage()` läuft beim selben Modul-Import: ein Regex
sammelt alle verwendeten `data-i18n*`/`t('key'`-Keys und gleicht sie
gegen `i18n.STRINGS` ab — wirft sofort beim Start bei einem fehlenden/
vertippten Key (übernimmt hier die Rolle des fehlenden Test-Frameworks).
Der Regex für `t('key'` braucht zwingend ein Lookbehind
(`(?<![A-Za-z0-9_])t\('`), sonst matcht er in jedem Bezeichner, der
zufällig auf "t(" endet (`document.createElemen`**`t('`**`div')`, real
aufgetreten).

**Flaggen und Sprachauswahl**: `#!flag=` nennt eine SVG in `web/flags/`
(Englisch hat keine `.lng`, dort steht `gb` in `i18n.py`). Die Zuordnung
liegt damit bei der Sprachdatei, eine neue Sprache braucht keine
Codeänderung. Die Auswahl auf der Config-Seite besteht aus Radio-Kacheln,
weil ein `<option>` keine Bilder darstellen kann; Emoji-Flaggen scheiden
aus, weil Windows sie als Buchstaben zeigt. `tests/test_i18n.py` hält jede
`.lng` auf denselben Keys, Platzhaltern und HTML-Tags wie die Basis.

**Bildknöpfe nur auf Deutsch**: Die Neon-Bilder tragen eingezeichnete
Schrift. Bild und Text stehen beide im Markup, CSS `:lang(de)` entscheidet
(Startseite und `/musik`). Andere Sprachen bekommen flachere Kästen mit
Text, wie vor v1.23.0.

**Schreibrichtung**: `#!dir=rtl` in der `.lng` landet als `dir` auf `<html>`.
Die CSS aller Seiten benutzt logische Eigenschaften (`inset-inline-end`,
`margin-inline-start`, `text-align: start`), neue Regeln also ebenso, sonst
bricht die Spiegelung. Was CSS dafür nicht kann, steht gesammelt in
`webui._I18N_CSS` (an jedes `<style>` angehängt): Richtung dynamischer Texte
aus dem Inhalt (`unicode-bidi: plaintext`), damit Sendernamen wie "Radio X
(FM)" ihre Klammern behalten; Abspieltasten der Musikseite bleiben
links-nach-rechts. Zusätzlich kapselt `t()` im Browser eingesetzte Werte in
Unicode-Isolate (U+2068/U+2069). Die Richtungspfeile (⏮ ⏭ ←) sind in
`Arabic.lng` vertauscht, weil sie Teil des Texts sind.

**Schriften und Formate**: Für `zh-Hans`, `zh-Hant` und Arabisch stehen
Systemschriften ausdrücklich in `_I18N_CSS` (ohne Angabe wählt manches System
japanische Zeichenformen); mitgeliefert wird nichts. `LOCALE` im Browser
weicht für Plattdeutsch (`de-DE`), Schwiizerdütsch (`de-CH`) und Arabisch
(westliche Ziffern) vom Sprachcode ab, siehe `webui._JS_LOCALES`.

`language` läuft über denselben request/pop-Zyklus wie andere
`settings_store`-Felder, aber OHNE Neustart (reiner Dict-Lookup statt
Socket-Rewrap wie bei `tls_enabled`) — die Config-Seite lädt sich nach
dem Speichern trotzdem per `location.reload()` neu, weil ein
Sprachwechsel ohne Reload nur die bereits injizierten `I18N`-Strings der
aktuell offenen Seite treffen würde. `DEFAULT_LANGUAGE` (aus
`UI_LANGUAGE` in `.env`) wirkt nur bei einer Neuinstallation ohne
bestehende `settings.json`.

## Freiwillige Meldung (usage_report.py)

```mermaid
flowchart LR
    W[Radio oder Musik im Browser] -->|claim, yes, once, no| A[POST /api/usage]
    S[Konfiguration System] -->|status, on, single, off| A
    A --> R[Reporter im Webserver]
    R <--> F[data/usage/state.json]
    R -->|nur mit Zustimmung, HTTPS| B[radiosabbelnich.de/radio/aktiv]
    B --> T[Getrennte Tageszähler]
```

Der Webserver startet genau einen eigenen Thread. Bei abgeschaltetem Webserver startet auch kein Melder. Nur eine sichtbare Hauptseite reserviert die Frage, kein einfacher Seitenabruf, keine Vorschau im iframe und kein Service Worker. Die erste Reservierung schreibt unter einer Sperre vor der Anzeige den ausgeschalteten Zustand. Damit erscheint die Frage auch bei gleichzeitigen Browsern höchstens einmal. Wird die Seite ohne Entscheidung verlassen, bleibt nur noch die Auswahl in System. Eine dort getroffene Entscheidung hat Vorrang vor einem noch offenen Dialog. Änderungen brauchen einen lokalen JSON-POST, ohne zusätzliche Anmeldung wie die übrige Konfiguration.

Das eigene Verzeichnis wird als Ganzes eingebunden, damit der Melder atomar schreiben kann. Ein fehlender oder fehlerhafter Zustand erlaubt keine Übertragung. Der Melder wacht bei Änderungen und alle fünf Minuten auf. Er trägt den UTC-Tag des Versuchs vor dem Senden ein, damit ein Neustart oder ein verlorenes Antwortpaket keinen zweiten Versuch auslöst. Nur HTTP 204 setzt den ersten und letzten bestätigten Tag. Der Audiopfad wartet nie auf das Netz.

Die bisherige Eigenschaft `enabled` gilt ausschließlich für tägliche Meldungen. Im Einmalmodus bleibt sie auch für alte Programmversionen aus. `once` erlaubt genau einen Versuch, solange `attempt` fehlt. Auch ein früherer Tagesversuch zählt. Das Umschalten zwischen den Modi löscht diese Historie nicht. Die Dialogaktionen sind nur bei offener Frage zulässig, die Systemauswahl gilt auch danach.

Der HTTPS-POST ergänzt `version`, `gap` und `long` um `mode` (once oder daily) und das separat freizugebende `geo` (standardmäßig false). Erst bei Freigabe schätzt der Empfänger Land und Ort aus der Verbindungs-IP mit einer lokalen Datenbank. Die IP wird nicht gespeichert. Es gibt keine zweite Zieladresse und keine Weiterleitung. Frühere Versionen erreichen denselben Empfänger weiter über die alte Domain.

Das Radio übermittelt keine Kennung. Für ein Zeitfenster zählt der Empfänger jede Meldung, deren Vorgänger vor dem Fenster liegt. Dafür reichen getrennte Tageszähler nach Abstand (0 für Erstmeldung, 1 bis 30, größere Abstände als 30), Version und ein Zähler für Erstmeldung vor mindestens 90 Tagen. Dadurch lässt sich auch bei mehrtägigen Pausen die Zahl der meldenden Installationen für bis zu 30 Tage schätzen. Ausbleibende Bestätigungen, falsche Systemuhren, Meldungen über Mitternacht, gelöschte oder kopierte Datenordner und unberechtigte Einsendungen können die Zahlen verzerren.

## Automatische Update-Prüfung (update_check.py)

Die Docker-Installation läuft ausschließlich per `git clone`/`git pull` —
es gibt kein Image-Registry-Deployment. `update_check.UpdateChecker` ist
ein reiner Lese-Hintergrund-Thread, der alle 24h prüft, ob die `VERSION`-
Datei im `main`-Branch (per `raw.githubusercontent.com`, unversioniert)
weiter ist als die im Container gebackene lokale Version. Installiert wird nur
auf Knopfdruck oder per Konsole.

**Update auf Knopfdruck** (`scripts/update_helper.sh`): Der Container kann sich
nicht selbst ersetzen. **Kein `docker.sock` im Container**: das wäre praktisch
Root auf dem Host, erreichbar über eine Webseite ohne Anmeldung. Stattdessen:

```mermaid
flowchart LR
    B["Knopf"] -->|"POST /api/update/start"| R["data/update/request"]
    R -->|"systemd-Path-Unit"| H["update_helper.sh run (Host)"]
    H --> G["fetch, merge --ff-only"] --> D["docker compose build"] --> U["up -d"]
    U -->|"3x gesund"| OK["ok"]
    U -->|"nicht gesund"| Z["altes Image + alter Commit"]
    H -->|"status.json"| W["Seite fragt alle 2 s"]
```

- Der Inhalt von `request` wird nie gelesen: aus dem Container kommt nur
  "bitte aktualisieren". `status.json` wird ersetzt statt beschrieben, sonst
  könnte ein Symlink aus dem Container Dateien des Hosts überschreiben.
- `merge` statt `pull --autostash`: der Stash nimmt `settings.json` dem noch
  laufenden Dienst kurz weg, der Einzeldatei-Mount hinge danach an der alten
  Datei.
- Das laufende Image wird vor dem Neubau als `radiosabbelnich-rollback:previous`
  festgehalten; das jeweils vorletzte wird gelöscht.
- Eine Anforderung, die 30 s niemand abholt, verfällt. Sonst startete das Update
  irgendwann unerwartet, sobald der Helfer wieder da ist.
- Beide POST-Endpunkte verlangen `application/json`, damit keine fremde Webseite
  im Browser eines Hörers ein Update auslöst.
- Als Nutzer-Unit braucht der Helfer "linger", als root läuft er per `User=` als
  Besitzer des Ordners.

**Zwei Stände, die auseinanderlaufen können**: der Git-Checkout und das
laufende Image. Die Web-Oberfläche zeigt die ins Image gebackene `VERSION`
(`COPY VERSION` im Dockerfile), nicht die im Checkout. Wer direkt im
Checkout committet oder von Hand pullt, ohne neu zu bauen, hat ein aktuelles
Repo und einen alten Container. `radiosabbelnich.sh update` prüft deshalb
nach dem Git-Vergleich zusätzlich `/app/VERSION` im Container und baut bei
Abweichung neu (seit v1.28.2, vorher meldete es in diesem Fall "Bereits
aktuell").

**Wiederverwendung der bestehenden `VERSION`-Datei statt einer neuen
`version.json`**: `VERSION` (Repo-Root) wird laut `CLAUDE.md`
("Versionspflege") ohnehin bei JEDEM Commit gepflegt (SemVer-Präfix
`vMAJOR.MINOR.PATCH`) — sie ist damit schon die Quelle der Wahrheit für
"ist `main` weiter als mein Checkout". Eine zweite, separat gepflegte
Versionsdatei hätte nur das Risiko geschaffen, dass beide auseinander-
laufen. Der "was ist neu"-Link im Update-Banner zeigt deshalb fest auf
den GitHub-`CHANGELOG.md`-Blob (`update_check.CHANGELOG_URL`) statt aus
einer Remote-JSON gelesen zu werden.

**State-Persistenz über einen neuen `update_check`-Block in
`settings.json`** statt einer eigenen Datei: `settings_store.py` folgt
für `last_checked_at`/`last_known_remote_version`/`update_available`
demselben `DEFAULTS`-Unterblock-Muster wie `news_break`/`stt_filter`/
`song_recognition` (siehe "Song-Erkennung" oben — die dortige Regel zu
neuen Default-Keys, die nie automatisch in eine bestehende
`settings.json` nachgetragen werden, gilt hier identisch). Vorteil
gegenüber einer eigenen Datei: kein neues Bind-Mount in
`docker-compose.yml`, kein neuer `touch`-Schritt beim Setup — `settings.
json` ist ohnehin schon gemountet. `record_update_check_result()` ist
dabei bewusst eine EIGENE Funktion neben `update()`: sie kommt aus dem
Hintergrund-Thread, nicht aus einem validierten Nutzer-Request, und
schreibt nur die drei State-Felder, nie `enabled` (das bleibt
ausschließlich über die Config-Seite steuerbar).

```mermaid
flowchart LR
    Thread["UpdateChecker._run()<br/>Daemon-Thread, Poll alle 5 Min."] -->|"enabled + (24h fällig ODER<br/>Cache widerspricht lokaler Version)"| Check["check_now()"]
    Check -->|GET| GitHub["raw.githubusercontent.com/…/main/VERSION"]
    GitHub -->|Erfolg| Cmp{"Remote-SemVer ><br/>lokale SemVer?"}
    GitHub -->|Fehler: kein Internet/<br/>404/Timeout/Parse| Silent["log.debug, kein State-Update,<br/>nächster Versuch regulär in 24h"]
    Cmp -->|ja| Persist["settings_store.<br/>record_update_check_result()"]
    Cmp -->|nein| Persist
    Persist --> API["GET /api/update_check<br/>(liest NUR den Cache)"]
    API --> Banner["Update-Banner<br/>Player- + Config-Seite"]
```

**Kein Live-Check im Request-Handler**: `GET /api/update_check` liest
ausschließlich den zuletzt persistierten `update_check`-Block aus
`settings.json` und den Stand des Helfers, macht selbst NIE einen Netzwerk-Request — ein
Seitenaufruf des Web-Interfaces darf nie auf GitHub warten (Latenz,
Ausfälle), das ist strikt Aufgabe des Hintergrund-Threads. Aus demselben
Grund läuft der Thread nur innerhalb von `start_server()` (also nur bei
`webui_port != 0`, siehe `radiosabbelnich.py main()`,
`if args.webui_port:`) — ein isolierter Testlauf mit `--webui-port 0`
(siehe CLAUDE.md-Testmuster) bekommt dadurch automatisch KEINEN
Hintergrund-Thread und macht keinen ungewollten echten Internet-Request.

**Poll-Intervall des Threads (5 Min.) ≠ Check-Intervall (24h)**: der
Thread wacht alle 5 Minuten auf und prüft nur, ob `enabled` UND
`last_checked_at` fällig sind, statt einmal pro Start in einen einzelnen
24h-`sleep()` zu gehen — ein Deaktivieren über die Config-Seite wirkt
dadurch binnen Minuten statt erst nach bis zu 24h nach. `last_checked_at`
wird beim Thread-Start aus der persistierten `settings.json` gelesen
(nicht bei jedem Container-Neustart auf `None` zurückgesetzt), damit
häufige `docker compose up -d --build`-Zyklen während der Entwicklung
nicht bei jedem Neustart einen frischen GitHub-Request auslösen.

**`UpdateChecker._due()`: zweiter Fällig-Grund neben den 24h (Bugfix,
Nutzer-Wunsch, siehe SESSION.md)**: genau das eben beschriebene
"last_checked_at übersteht einen Neustart" hatte einen Nebeneffekt, live
beobachtet: ein Check lief noch auf einer ÄLTEREN Container-Instanz (fand
z.B. "v1.2.35 verfügbar" gegenüber lokal v1.2.34), kurz danach folgte ein
Rebuild GENAU auf die gefundene Version — `_VERSION_STRING` sprang sofort
auf v1.2.35, aber `update_available: true` blieb in `settings.json` bis zu
24h lang unverändert stehen, weil der nächste reguläre Check gar nicht
fällig war. Für den Betreiber sah das aus wie "identische Version wird als
eigenes Update angezeigt" — der Vergleich selbst (SemVer-Tupel, nicht
String) war dabei nie falsch, nur der GECACHTE Zustand veraltet. `_due()`
löst deshalb zusätzlich sofort aus, wenn das gecachte `update_available`
nicht mehr zur AKTUELL laufenden `get_local_version()` passt (geparste
SemVer-Tupel, `remote <= local`) — bewusst weiterhin OHNE
`last_checked_at` selbst anzufassen, wenn kein Check nötig war: ein
Rebuild, das die 24h-Kadenz nicht betrifft, soll auch weiterhin keinen
zusätzlichen GitHub-Request bei jedem Neustart auslösen (siehe Absatz
oben) — nur der EINE Stale-Fall (gecachtes Ergebnis widerspricht der
aktuellen Version) ist ein Sonderfall.

**Default AN, bewusste Ausnahme von der sonstigen "Default AUS"-
Konvention** (siehe README für den Nutzer-seitigen Hinweis): anders als
STT/Fingerprinting/Song-Erkennung kostet dieses Feature keine laufende
CPU/RAM, nur alle 24h einen einzelnen HTTP-GET — reiner Lesezugriff ohne
jeden Eingriff in den Radiobetrieb, das Risiko/Nutzen-Verhältnis ist
grundsätzlich anders als bei aktiv Erkennung betreibenden Features.

## Docker: Host- vs. Container-Layout

Host-Layout und Container-Layout sind bewusst entkoppelt — im Container
landet unabhängig von der Host-Ordnerstruktur alles flach in `/app/`:

```mermaid
flowchart LR
    subgraph Host
        H1["python/*.py"]
        H2["pics/, web/ (Bilder, JS/JSON-Assets)"]
        H3["data/stations.json<br/>data/settings.json<br/>data/fingerprints.db<br/>data/music_library.db"]
        H4[".env:<br/>NEWS_MP3_FOLDER<br/>MUSIC_LIBRARY_FOLDER<br/>VOSK_MODEL_FOLDER<br/>VOSK_MODELS_FOLDER"]
    end
    subgraph Container["Container, alles flach in /app/"]
        C1["*.py"]
        C2["stations.json / settings.json /<br/>fingerprints.db / music_library.db<br/>(je einzelne Datei gebindmountet)"]
        C3["news_mp3/ · music_library/ ·<br/>vosk-model-de/ · vosk-models/ (rw) ·<br/>whisper_cache/ (rw)"]
    end
    H1 -->|"Dockerfile COPY, jede Datei einzeln<br/>(Ausnahmen: language/ und web/flags/<br/>als ganze Ordner)"| C1
    H3 -->|"Bind-Mount, einzelne Datei"| C2
    H4 -->|"Bind-Mount, Verzeichnis"| C3
```

`_load_static()`/`STATIONS_FILE`/`SETTINGS_FILE`/`FINGERPRINT_DB_FILE`/
`DEFAULT_LOG_FILE` sind alle `__file__`-relativ zum jeweiligen
`.py`-Modul — wer eine neue Datei hinzufügt, muss nur den **Host-Pfad**
(Dockerfile-`COPY`-Quelle bzw. linke Seite eines Volume-Mounts) der
Ordnerstruktur folgen lassen, das Container-interne Ziel bleibt immer
flach.

- `stations.json`/`settings.json`/`fingerprints.db` sind als **einzelne
  Dateien** gebindmountet. Deshalb schreibt `stations_store._write()`
  direkt statt über `os.replace()` — ein Rename über einen Mountpoint
  scheitert mit "Device or resource busy". Nicht auf "atomares
  Schreiben" umbauen.
- Der Dockerfile kopiert jede `.py`-Datei **einzeln**: neue Module dort
  eintragen, sonst fehlen sie im Image. `language/` (siehe i18n oben) ist
  die eine bewusste Ausnahme (`COPY language/ language/`) — `i18n.py`
  durchsucht den Ordner zur Laufzeit per `glob`, eine neue Sprachdatei
  soll durch bloßes Ablegen + Rebuild wirken, ohne eine eigene COPY-Zeile
  zu brauchen (sonst fehlt die Sprache im Image lautlos statt mit Fehler).
  Ebenso als Ordner kommt `web/flags/` ins Image (`flags/`): rund 290
  Flaggendateien einzeln aufzuführen wäre unsinnig.
- `fix_silero_execstack.py` patcht zur Build-Zeit das PT_GNU_STACK-Bit der
  silero-vad-lite-`.so`. Ohne den Patch verweigert der Kernel dieses
  Hosts das `dlopen()` und die Spracherkennung fällt dauerhaft auf die
  Heuristik zurück.
- Der Icecast-Service überschreibt den Entrypoint des Basis-Images
  (`icegen` kennt `<location>`/`<admin>` nicht, und ohne
  `rm -f icecast.xml` hängt es bei jedem Neustart eine zweite Kopie an →
  ungültiges XML, Absturzschleife).
- `news_break.mp3_folders`/`music_library.paths` in `settings.json` sind
  **Container-interne** Pfade (Default `/app/news_mp3` bzw.
  `/app/music_library`), nicht die Host-Pfade — letztere kommen über
  `NEWS_MP3_FOLDER`/`MUSIC_LIBRARY_FOLDER` in `.env` rein. Beide Mounts
  sind zusätzlich die festen Roots für die Breadcrumb-Ordnerauswahl
  (`webui._BROWSE_ROOTS`, `folder_browse.py`) — ein neuer dritter
  "Browse-Root" bräuchte dort einen weiteren Eintrag plus Bind-Mount.
  `folder_browse.py` selbst kennt keinen der beiden Config-Keys, nur
  einen festen Root und einen relativen Unterpfad; `rel_path` wird per
  `realpath()` + Prefix-Check gegen Verzeichnis-Traversal abgesichert und
  fällt bei einem Versuch (geloggt) auf den Root zurück.

## TLS/HTTPS (optional, `TLS_CERT_FILE`/`TLS_KEY_FILE` in `.env`)

Beide Dienste bekommen bei Bedarf HTTPS, aber auf grundverschiedene Art:

- **Web-Interface** (`webui.start_server()`): `settings.json`-Feld
  `tls_enabled` entscheidet, ob das Server-Socket in
  `ssl.SSLContext.wrap_socket()` eingewickelt wird — nur beim Start
  gelesen (ein `ThreadingHTTPServer` kann sein Socket nicht live neu
  einwickeln, wirkt also erst nach Container-Neustart). Kein
  Parallelbetrieb: sobald aktiv, läuft nur noch HTTPS. Fehlt das
  Zertifikat trotz `tls_enabled=true`, fängt `start_server()` den
  `ssl.SSLError` ab und bleibt bei HTTP statt abzustürzen.
- **Icecast**: kein Python-Code, kein `settings.json`-Bezug — separater
  Drittanbieter-Container, gesteuert über `.env`. Sind
  `TLS_CERT_FILE`/`TLS_KEY_FILE` gesetzt, patcht das `command:`-Skript in
  `docker-compose.yml` einen **zusätzlichen** SSL-`<listen-socket>` in
  die generierte `icecast.xml` (Port `ICECAST_SSL_PORT`, Default 8443) —
  der bestehende Klartext-Port bleibt unverändert. Icecast braucht dafür
  kurz Root, um die 0600-Zertifikatsdatei zu lesen, gibt die Rechte
  danach über `<security><changeowner>` selbst wieder ab. **Der
  icegen-Generator hat dabei einen Bug**: er trägt `<group>icecast2</group>`
  ein, tatsächlich heißt im Image die Gruppe `icecast` (nur der User
  heißt `icecast2`, uid/gid sind zufällig beide 101) — ohne `sed`-Fix
  verweigert Icecast als root generell den Start, unabhängig davon, ob
  überhaupt ein Zertifikat konfiguriert ist. Zusätzlich reicht Icecast
  eine `<ssl-certificate>` mit getrennten Cert-/Key-Dateien nicht: beide
  werden zu einer PEM-Datei zusammengefügt (`cat cert key >
  icecast-tls.pem`) und explizit auf `icecast2:icecast` gechownt, weil
  Icecast diese Datei nachweislich erst **nach** dem internen
  Privilegien-Drop liest, nicht währenddessen als root (per isoliertem
  Testcontainer verifiziert) — root-only 0600 hätte dort nicht gereicht.
- Beide Mounts fallen ohne gesetzte `TLS_CERT_FILE`/`TLS_KEY_FILE` auf
  `/dev/null` zurück statt auf eine Repo-Platzhalterdatei — `/dev/null`
  ist auf jedem Host ein gültiges Bind-Mount-Ziel und liefert 0 Byte,
  genau das, was die jeweiligen "ist überhaupt ein Zertifikat
  da?"-Prüfungen erwarten.
- **Zertifikatserneuerung erfordert Neustart BEIDER Container, nicht
  nur eines** — nachweislich am 2026-09-09 live so aufgetreten: das
  Web-Interface liest sein Zertifikat nur beim eigenen Start (siehe
  oben), Icecast baut sein kombiniertes `icecast-tls.pem` ebenfalls nur
  beim eigenen Containerstart zusammen. Ein erneuertes Host-Zertifikat
  wirkt auf keinen der beiden Dienste, solange nicht *beide* neu
  gestartet wurden — sonst bleibt z.B. der Icecast-Stream (Browser
  verbindet sich per HTTPS zum SSL-Port) mit dem alten, ggf.
  abgelaufenen Zertifikat hängen, während das frisch neu gestartete
  Web-Interface schon wieder normal antwortet (Symptom war ein
  grauer/stummer `<audio>`-Player trotz korrekter Backend-Statusanzeige
  "spielt", weil Letztere unabhängig vom tatsächlichen Audio-Stream
  ist). Die Erneuerung (certbot auf dem Host) braucht deshalb einen
  Deploy-Hook, der explizit `radiosabbelnich` **und** `icecast` neu
  startet.

**Browser-Vorrat:** Chrome (Mac) hält am Live-Stream rund 2,3 s vor, um die
jeder Senderwechsel nachhinkt. Weder ein halbierter Icecast-Burst (32 statt
64 KB) noch ein Sprung per `currentTime` ans Pufferende änderte daran etwas
(gemessen am 2026-12-19). Wer darunter will, braucht einen eigenen
Wiedergabeweg (z.B. MediaSource).

## Auffindbarkeit im Heimnetz (dlna_server.py)

Optionaler dritter Container (`discovery`, Compose-Profil gleichen Namens), der
keinen Code und keinen Zustand mit dem Hauptprogramm teilt. Er ist für Icecast
nur ein weiterer Hörer, solange jemand über ihn abspielt.

```mermaid
flowchart LR
    Geraet(("VLC, Fernseher,<br/>AV-Receiver"))
    subgraph D["discovery (Netz des Hosts)"]
        SSDP["SSDP, UDP 1900<br/>nur LAN-Schnittstelle"]
        HTTP["HTTP, TCP 8201<br/>Beschreibung, Browse, /stream.mp3"]
    end
    Geraet -- "Suche (Multicast)" --> SSDP
    Geraet -- "Eintrag lesen, abspielen" --> HTTP
    HTTP -- "127.0.0.1:8000" --> Icecast[["Icecast"]]
```

- **DLNA statt mDNS/Bonjour:** VLC sucht per mDNS nur nach FTP, SMB, NFS, SFTP,
  WebDAV, RTSP, NDI und Chromecast (`bonjour.m`, `avahi.c`, `microdns.c`). Ein
  als HTTP angemeldeter MP3-Stream erschiene dort nie.
- **Eigener Dienst statt fertigem Medienserver:** Die üblichen Server verwalten
  Dateisammlungen; hier geht es um einen einzigen endlosen Stream.
- **Durchreichen statt Verweis auf Icecast:** Icecast 2.4 beantwortet HEAD mit
  400 und sendet keine DLNA-Header, beides fragen Fernseher oft vorher ab.
- **`network_mode: host` ist nötig:** Multicast aus dem LAN erreicht Container
  im Bridge-Netz nicht.
- **Nur LAN, mehrfach abgesichert:** Beitritt zur Multicast-Gruppe nur auf der
  Schnittstelle mit `DISCOVERY_IP`; `IP_MULTICAST_ALL=0`, weil Linux sonst auch
  Pakete zustellt, deren Gruppe ein anderer Prozess auf einer anderen
  Schnittstelle abonniert hat; Prüfung der Eingangsschnittstelle per
  `IP_PKTINFO`; TTL 1. HTTP bindet nur an `DISCOVERY_IP` und weist Absender
  außerhalb von `DISCOVERY_NET` ab, denn über eine Subnetz-Route kann auch
  VPN-Verkehr auf der LAN-Adresse ankommen. Grenze: Setzt ein anderer Router
  die Absenderadresse auf eine LAN-Adresse um, ist das nicht erkennbar.
- **`musicTrack` statt `audioBroadcast`** als Objektklasse, weil ältere Geräte
  unbekannte Unterklassen ausblenden.
- **Eigenes Cover als JPEG unter `/cover.jpg`:** quadratischer Ausschnitt des
  Banners, 480 px (DLNA-Profil `JPEG_SM`). JPEG, weil DLNA-Geräte PNG nicht
  können müssen. Das Symbol des Medienservers ist das PWA-Icon
  `icon-192.png`.
- Bricht Icecast ab, endet die Wiedergabe wie bei direktem Hören. Verschwindet
  die LAN-Adresse, beendet sich der Dienst und Docker startet ihn neu, damit er
  der Multicast-Gruppe frisch beitritt.

## Sicherheitsmodell

Web-Interface und Config-Seite haben keinerlei Authentifizierung. Die
volle Begründung und die daraus folgende Verhaltensregel für
Codeänderungen stehen als Direktive in `CLAUDE.md` ("Kein Auth, nur
hinter VPN") — hier nur der architekturelle Fakt: es gibt keinen
Auth-Layer vor `webui.py`, jeder mit Netzwerkzugriff auf Port 5000/8000
hat vollen Zugriff.

Ausnahme sind die Fernsteuer-API `/api/v1/` und die Lese-API `/api/read/v1/` mit
Token und Netzprüfung. Sie machen das übrige Web-Interface nicht
sicherer: dessen Endpunkte bleiben offen.

## Offene Punkte

- Media Session: Liedtexte in Vorssaint klappen trotz gemeldeter Dauer nicht wie
  gewünscht, Ursache nicht untersucht. Play nach Pause startet die Startseite nicht wieder.
- `sync_prebuffer()`/`pb.stop()` können den Hauptloop blockieren (bis
  ~9 s pro Quelle, siehe Prebuffering oben).
- Das Web-Interface zeigt keinen Stream-Health-Status (die Lese-API schon).
- Verschwindet Icecast, ohne die Verbindung zu schließen (Rechner oder Container
  weg statt neu gestartet), blockiert `IcecastOutput.write()` den ganzen
  Hauptloop, bis Icecast wieder da ist oder TCP aufgibt. In der Testinstanz 53 s.
- Ist der Bildschirm lange aus, kann Android die Zeitgeber der Startseite bremsen.
  Das automatische Neuverbinden kommt dann verspätet, am echten Handy ungetestet.
- `events` und `listener_samples` werden nie aufgeräumt (eine Hörerzeile pro
  Minute). Ohne Song-Erkennung (`--no-song-recognition`) gibt es keine Hörerzahlen.
- DLNA-Dienst: Die Wiedergabe läuft auf einem Yamaha RX-V6A, direkt auf einem
  Fernseher ist sie noch nicht geprüft. In der Hörerliste stehen seine Hörer mit der Adresse der
  Docker-Bridge, nur der User-Agent zeigt das echte Gerät.
- Statistik: Beim harten Beenden des Containers geht höchstens die letzte
  Minute Zähler verloren. `station_stats` wird nie aufgeräumt. Bei Zeiträumen
  über eine Zeitumstellung stimmt die Heatmap, die UTC-Stundenzeilen werden
  einzeln umgerechnet; Zonen mit halben Stunden werden gerundet.
- Lückenprüfung: `station_gaps` und `gap_time` werden nie aufgeräumt. Schwelle
  und Mindestdauer sind an 7,3 Stunden Pop, Rock und Wortprogramm geprüft, mit
  nur einer echten Lücke darin; Klassik war nicht dabei.
- Sender-Infos: Die Ampelschwellen (4/8 Zapps/h) stammen aus Logauswertungen
  und sind noch nicht an den echten Zählern nachgeprüft. Logos werden mit
  höchstens 64 px gespeichert, in der Box "Läuft gerade" aber mit 104 px
  gezeigt (etwas weich). Der Logo-Abruf ist nicht gegen DNS-Rebinding
  geschützt, und nicht mehr benutzte Dateien in `titel/logos/` werden nicht
  gelöscht. Die Android-App zeigt die Angaben nicht.
- CSV-Import: Per Klick angenommene Herkunftsvorschläge sind nicht als Handwert
  markiert, ein Import ersetzt sie (in der Vorschau sichtbar). Neue Sender werden
  nicht auf Audio geprüft.
- Die Knopfleiste der Startseite ist bei 360 px Breite zu breit (rund 434 px).
- KI-Prüfung: Die Vorgabe von 5 Anfragen pro Minute für Gemini ist vorsichtig geraten.
  Die OpenAI-Anbindung ist nur nach der Doku gebaut und nie mit Audio gelaufen.
- KI-Prüfung der Samples: Die Ampelschwelle (85 %) ist eine Vorgabe und noch nicht an
  echten Urteilen geprüft. Ein einzelnes Sample lässt sich weiter nur löschen, nicht
  deaktivieren; ein gelöschtes wird beim nächsten Vorkommen neu gelernt.
- Die Fingerprint-DB wächst ohne Pruning. Gleiches gilt für die
  `song_fingerprints.db` (Song-Erkennung) — zusätzlich läuft deren Matching
  per Brute-Force gegen ALLE gecachten Songs, was nur bis zu einigen
  hundert/tausend Einträgen praktikabel bleibt (kein Index/keine
  Kandidaten-Vorauswahl). `similarity_threshold` (Default 0.65) ist
  weiterhin ein Platzhalter, noch nicht gegen echtes Stream-Audio
  kalibriert — das bisherige `song_match_log`-Kalibrierungs-Logging ist
  dafür ungeeignet (tautologisch, siehe Abschnitt "Song-Erkennung" oben);
  die seit Phase 2 verfügbaren AcoustID-Identifikationen wären die bessere
  Datenquelle, werden dafür aber noch nicht automatisiert ausgewertet.
  AcoustID-Cloud-Lookup (Phase 2, bis 2026-09 AudD, seitdem AcoustID) selbst
  ist implementiert (inkl. Album/Jahr), aber: keine Vorbefüllung der
  Referenz-DB aus eigenen ID3-Tags (separates, größeres Vorhaben, siehe
  README-Roadmap-Notiz), und der feste 60s-Cooldown
  (`ACOUSTID_MIN_INTERVAL_SECONDS`) ist eine grobe Sicherheitsleitplanke
  gegen unnötige Requests, kein an AcoustIDs dokumentiertes 3-req/s-Limit
  angepasster Backoff-Mechanismus. Anders als bei AudD gibt es bei AcoustID
  kein Kontingent, das aufgebraucht werden kann (dauerhaft kostenlos) — die
  Statistik-Sektion (Config-Seite, `song_cloud_request_log`) zeigt deshalb
  auch keine Kostenschätzung mehr, nur noch Requests/Erfolgsquote/Status.
  **Trefferquote bei kurzen Snippets unklar (manuell getestet, siehe
  SESSION.md 2026-09-12)**: ein voller Track-Fingerprint (volle Länge) traf
  im Test zuverlässig (Score 1.0) und das offizielle Doku-Beispiel ebenso —
  die Anfrage-Mechanik ist also nachweislich korrekt. Kurze, radiotypische
  Snippets (11-120s, exakt das, was `SongRecognizer` tatsächlich sendet)
  blieben dagegen in 5 von 6 manuellen Tests ohne Treffer, ohne erkennbares
  "länger=besser"-Muster (15/60/90/120s ab Songanfang: kein Treffer, 30s ab
  Songanfang: Treffer) — deutet auf einen für Voll-Track-Fingerprints (wie
  MusicBrainz Picard sie erzeugt) optimierten Such-Index hin, nicht auf
  kurze Clip-Erkennung wie bei AudD/Shazam. Noch keine belastbare
  Datenbasis für eine Reaktion (z.B. `snippet_seconds` erhöhen) — bewusst
  NICHT spekulativ geändert, sondern auf eine tagelange Live-Beobachtung
  über die Statistik-Sektion verschoben, sobald der Nutzer das Feature
  aktiviert.
  Das Hörer-Gate (`ListenerGate`) pollt ebenfalls nur
  alle 60s (`LISTENER_CHECK_INTERVAL_SECONDS`) — nach einem frischen
  Hörer-Zulauf kann es dadurch bis zu 60s dauern, bis Song-Erkennung
  überhaupt wieder anspringt, PLUS danach `snippet_seconds`, bis der beim
  Stop geleerte Ringpuffer wieder voll ist (siehe "Stop statt Pause" oben)
  — kein Instant-Trigger auf den ersten Client-Connect.
- Automatische Gesangs-Spracherkennung (Whisper): nur an 36 Snippets von
  10 Sendern kalibriert (Default `small`/0.8: 12 von 18 deutschen Snippets
  erkannt, 0 Fehlalarme). Keine Messung auf schwacher Hardware (z.B. Raspberry
  Pi) — dort könnte `small` pro Song deutlich länger als die gemessenen
  1-2s brauchen. Nicht-deutsche Songs werden bei jedem Abspielen erneut
  geprüft (kein "nicht deutsch"-Cache, siehe oben).
- Trailer-Erkennung: `THRESHOLD` (40) und `NOTE_FROM` (25) sind an Musik und an
  Testaufnahmen gemessen, nicht an echten Trailern. Umschalten fehlt bewusst, bis der
  Probebetrieb ausgewertet ist. Wie genau die KI den Anfang trifft, ist ungemessen.
- Die Config-Seite skaliert nicht auf mehrere hundert Sender (keine
  Suche, kein Bulk-Delete).
- STT-Sprachfilter: `confidence_threshold=0.75` ist an einem kleinen
  echten Sample (Deutschlandfunk + 3 Schlager-Sender) kalibriert, klar/
  langsam gesungener Schlager bleibt eine bekannte Schwachstelle (~20%
  falsch-positive Konfidenz trotz Schwelle). Whisper wurde noch gar
  nicht gegen echtes Audio getestet. `suggest_confidence_threshold()`s
  Formel ist bislang nur an den ursprünglichen DE-Messwerten
  plausibilisiert, nicht an einer zweiten Sprache in echtem Betrieb
  verifiziert — bei sehr kleinen Sample-Zahlen bleibt der Vorschlag
  entsprechend grob (die Web-UI warnt bei überlappenden Verteilungen).
- Das Playout-Delay schützt Hörer nur bei Wechseln zu vorgewärmten
  Sendern — bei einem frischen Wechsel läuft der Sender bis zum
  nächsten warmen Wechsel ohne Delay/Vorausschau, bewusst in Kauf
  genommen statt eines gapless-Übergangs, der ohne Zeitdehnung nicht
  möglich ist.
- Musik-Modus: schnell/langsam-Buttons sind seit Phase 3 (BPM) nutzbar,
  rock/klassik/Queen/Pavarotti seit Phase 2 (Query). Die APE-
  Unterstützung ist mangels Encoder im Image NICHT gegen eine echte
  `.ape`-Datei verifiziert — nur Playback (ffmpeg-Decoder vorhanden) und
  Text-Tag-Extraktion sind plausibilisiert. Eine während des Musik-Modus
  eigentlich fällige Nachrichten-Pause wird beim Rückweg zu Radio NICHT
  nachgeholt (die Slot-Prüfung läuft im Musik-Modus nicht mit) —
  bewusste Grenze, kein Bug. Die Preflight-/Start-Checks in
  `radiosabbelnich.sh` prüfen `MUSIC_LIBRARY_FOLDER` bislang NICHT wie
  `NEWS_MP3_FOLDER` (Existenz/Lesbarkeit/Dateianzahl) — ein leerer/
  fehlender Ordner liefert beim Play-Klick nur keine Tracks statt eines
  Fehlers.
- Die Tag-Anzeige während der Wiedergabe deckt bewusst nur Titel/
  Interpret/Album/Jahr ab, kein Cover und keine Restzeit/Dauer — Cover
  bräuchte einen neuen Endpoint samt On-the-fly-Extraktion für Dateien
  außerhalb der gescannten `music_library.db` (News-Break-Ordner wird
  nie gescannt), Restzeit bräuchte zusätzlich einen tickenden
  Client-Timer, nicht nur den rohen `mutagen`-Dauerwert.
- Nächtlicher Sender-Scan (`night_scan.py`): `night_scan.suggestions`/
  `scanned_at` werden nie automatisch bereinigt, wenn ein Sender
  gelöscht wird — ein verwaister Eintrag bleibt bis zum nächsten Scan-
  Lauf (der ihn ohnehin nicht mehr anfasst, da nicht mehr in
  `stations_store.load_active()`) unsichtbar in `settings.json` liegen,
  kein Speicher-/Korrektheitsproblem, nur unnötiger Datenmüll. Keine
  Integration mit `song_fingerprint.ListenerGate` (Hörerzahl des
  eigenen Restreams) — technisch nicht nötig (der Scan verbindet sich
  mit EIGENEN, vom Hauptloop unabhängigen ffmpeg-Prozessen zu den
  geprüften Sendern, siehe Kapitel oben), könnte aber als zusätzliches
  Sicherheitssignal für einen manuell tagsüber gestarteten Lauf dienen.
  Kein automatischer Vorschlag "kleines auf großes Whisper-Modell
  hochstufen", falls eine Erkennung wiederholt knapp unter der
  Konfidenz-Schwelle bleibt.
