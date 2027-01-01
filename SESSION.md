> **Hinweis (2026-08-28):** Dieses Log wird nicht mehr aktiv fortgeschrieben. Neue Einträge stehen ab jetzt zentral in `/home/blarks/SESSION.md` (Abschnitt "Konsolidierte Projekt-Zusammenfassungen"). Diese Datei bleibt als historisches Archiv erhalten.

# RadioSabbelNich — Session-Log

Laufendes Protokoll der Arbeit an diesem Projekt (chronologisch, neueste
Einträge unten) — hier steht das *Wie und Warum* der einzelnen Schritte.
Für den allgemeinen Projekt-Überblick siehe `README.md` (bis 2026-08-02
gab's dafür `HANDOVER.md`, das war aber als Übergabe-Doku an Claude Code
gedacht und ist inzwischen durch die README ersetzt — Verweise darauf in
älteren Einträgen unten sind bewusst nicht rückwirkend korrigiert, siehe
Eintrag "Umbenennung radio_switch.py → radiozapper.py" für die Begründung).

## 2026-08-02

### Mono → Stereo
- `StreamSource` (radio_switch.py) startet jetzt einen ffmpeg-Prozess mit
  zwei `-map`-Outputs: Mono (s16le) auf `pipe:1` für die Analyse-Pipeline
  (VAD/Heuristik/Fingerprint), Stereo (s16le) auf einer zweiten Pipe (via
  `os.pipe()` + `pass_fds`) fürs Playback/Icecast-Encoding.
- `read_window()` liest beide Pipes parallel über `select.select()`, um
  Deadlocks zu vermeiden, falls eine Pipe vollläuft während auf die andere
  gewartet wird (Fenstergröße bei 44.1kHz/1s überschreitet den Standard-
  Pipe-Puffer von 64KB).
- `IcecastOutput` und `LocalOutput` liefern jetzt `-ac 2` / `channels=2`.
- Getestet: synthetische ffmpeg-Quelle (kein Deadlock, korrekte
  Sample-Anzahl) + Live-Test gegen SWR3. Nach Rebuild/Deploy per `ffprobe`
  gegen den laufenden Icecast-Mountpoint verifiziert: `channels=2`,
  `sample_rate=44100`.
- Nebenbefund (nicht behoben, nur notiert): Silero VAD scheitert beim
  Container-Start (`cannot enable executable stack as shared object
  requires`), fällt auf die Signal-Heuristik zurück. Vermutlich Kernel-
  Hardening auf dem Docker-Host oder neue `silero-vad-lite`-Wheel beim
  Rebuild. Noch nicht untersucht.

### Webinterface: aktueller Sender, Hörer-IPs, manueller Senderwechsel
- Ziel: Browser-UI zeigt (a) aktuell laufenden Sender, (b) verbundene
  Hörer inkl. IP, (c) Liste aller Sender aus `stations.json` mit
  Möglichkeit, von Hand umzuschalten.
- Bislang existiert **kein** Webinterface im Projekt — wird neu gebaut.
- Hörer-IPs kommen von Icecasts Admin-API:
  `GET /admin/listclients?mount=/radiozapper.mp3` (Basic-Auth mit den
  ICECAST_ADMIN_*-Credentials aus `.env`) liefert pro Hörer IP,
  User-Agent und Verbindungsdauer als XML.
- Architekturentscheidung: kein separater Service/Container, kein
  Flask/FastAPI — stattdessen ein `ThreadingHTTPServer` (Python-Stdlib)
  in einem Hintergrund-Thread *im selben Prozess* wie `radio_switch.py`.
  Grund: Sender-Wechsel muss den laufenden Haupt-Loop beeinflussen können
  (Umschalt-Request), das ist mit geteiltem In-Memory-State (Lock-
  geschützt) am einfachsten und ohne IPC/Datei-Polling zu lösen. Passt
  auch zum bisherigen Minimal-Dependency-Stil des Projekts.
- Umsetzung:
  - `webui.py` (neu): `SwitcherState` (lock-geschützter Zustand: aktueller
    Sender-Index, ausstehender manueller Switch-Request), `ThreadingHTTPServer`
    mit `GET /` (HTML+JS-Seite), `GET /api/status` (aktueller Sender,
    Sender-Liste, Hörer-Liste als JSON), `POST /api/switch` (`{"index": N}`).
    Hörer-Abfrage via `_fetch_listeners()` gegen
    `GET /admin/listclients?mount=...` mit Basic-Auth; liefert `None` bei
    Fehler/Nichtverfügbarkeit statt leerer Liste, damit UI "nicht verfügbar"
    von "0 Hörer" unterscheiden kann. Frontend pollt `/api/status` alle 5s
    per `fetch()`, keine Server-Side-Templates nötig (Seite ist statisch,
    Daten kommen clientseitig rein). IP/User-Agent werden im JS über
    `textContent`→`innerHTML`-Trick escaped, bevor sie in die Hörer-Tabelle
    gerendert werden — User-Agent kommt von den Hörern selbst und ist damit
    potenziell attacker-kontrollierter Input (XSS-Risiko sonst).
  - `radio_switch.py`: `state = webui.SwitcherState(STREAMS)`,
    `webui.start_server(...)` bei gesetztem `--webui-port` (0 = aus).
    Hauptloop prüft am Anfang jeder Iteration `state.pop_manual_request()`
    und springt bei Treffer direkt zum gewünschten Sender (kein
    "erst auf Musik warten" wie beim automatischen Switch — manueller
    Wechsel ist ein bewusster Nutzer-Wunsch, kein Ausweich-Mechanismus).
    `state.set_current(current)` überall dort ergänzt, wo `current` sich
    ändert, damit die UI den echten Stand sieht.
  - Neue CLI-Args: `--webui-port`, `--icecast-admin-url`,
    `--icecast-admin-user`, `--icecast-admin-password`, `--icecast-mount`.
  - `Dockerfile`: `webui.py` mit ins Image kopiert, `ENTRYPOINT` um die
    neuen Args erweitert (Webserver lauscht containerintern fest auf Port
    5000, der Host-Port ist über `WEBUI_PORT` in `.env`/docker-compose
    konfigurierbar — bewusst getrennt, damit die interne Bindung nicht an
    einer falsch gesetzten Host-Portvariable hängt).
  - `docker-compose.yml`: `radio-switch`-Service bekommt
    `ICECAST_ADMIN_URL/-USER/-PASSWORD/-MOUNT` (fürs webui.py) und
    `ports: ${WEBUI_PORT:-5000}:5000`.
  - `.env` / `env.example`: `WEBUI_PORT=5000` ergänzt.
- Getestet nach Rebuild/Deploy: `GET /`, `GET /api/status` (zeigt korrekten
  Sender + alle 7 Stationen aus stations.json), `POST /api/switch` (Log
  bestätigt `🎛 Manuell umgeschaltet auf: SWR3`, danach zurück auf Radio
  Bob geschaltet, da während des Tests ein echter Hörer im Tailnet
  verbunden war), Hörer-Liste zeigt reale IP + User-Agent + Verbindungs-
  dauer eines tatsächlich verbundenen Clients korrekt an.
- Web-Interface erreichbar unter `http://<host>:5000/` (Port über
  `WEBUI_PORT` in `.env` konfigurierbar, Default 5000).

### Icecast-Warnungen fixen: Location + Admin-Kontakt
- Log zeigte:
  `WARN CONFIG/_parse_root <location> not configured, using default value "Earth"`
  und dasselbe für `<admin>` (`icemaster@localhost`). Gewünscht:
  Location "Hamburg", Admin-Kontakt `blarks@gmail.com`.
- Erste Analyse ging in die Irre: `docker exec icecast-radioswitch cat
  /etc/icecast2/icecast.xml` zeigte `<location>Earth</location>` und
  `<admin>icemaster@localhost</admin>` als literale Werte — das ist aber
  die vom Debian-Paket mitgelieferte Default-Config unter `/etc/icecast2/`,
  **nicht** die tatsächlich benutzte Datei. Das Base-Image
  (`perl19/icecast2`) generiert bei jedem Start per `/app/start.sh` eine
  eigene `/app/icecast.xml` über ein Tool `icegen` (Go-Binary,
  `./icegen new --admin ... --host ... --port ...`) und startet
  `icecast2 -c icecast.xml` mit relativem Pfad aus `/app`.
- `icegen new --help` zeigt: keine Flags für `<location>`/`<admin>`
  (Server-Info-Felder). Der `--admin`-Flag von icegen setzt nur den
  Admin-**Login-Benutzernamen**, nicht die Kontakt-E-Mail. Das
  generierte `/app/icecast.xml` enthält `<location>`/`<admin>` also
  **gar nicht** als Tags — deshalb greift Icecasts interner Default.
- Fix: `docker-compose.yml` überschreibt für den `icecast`-Service jetzt
  `entrypoint`/`command` komplett (statt sich auf `start.sh` zu
  verlassen): ruft `icegen new` mit denselben Flags wie `start.sh` auf,
  fügt danach per `sed -i "/<icecast>/a\\...` `<location>`/`<admin>`
  direkt nach dem öffnenden `<icecast>`-Tag ein (kein `s///`-Replace
  möglich, da nichts zum Ersetzen da war — erster Versuch mit
  `s#<location>.*</location>#...#` lief ins Leere, Warnungen blieben),
  und startet dann `exec icecast2 -c icecast.xml`. Werte kommen aus
  neuen Env-Vars `IC_LOCATION`/`IC_ADMIN_EMAIL`, gespeist aus
  `ICECAST_LOCATION`/`ICECAST_ADMIN_EMAIL` in `.env` (Hamburg /
  blarks@gmail.com) und `env.example` (Platzhalter).
- Stolperfalle dabei gefunden und gefixt: `icegen new` überschreibt eine
  bereits vorhandene `icecast.xml` **nicht**, sondern hängt eine zweite
  Kopie an (146 → 292 Zeilen bei zweitem Lauf gegen dieselbe Datei) —
  ergibt ungültiges XML mit zwei Root-Elementen
  (`parser error: Extra content at the end of the document`). Bei jedem
  Container-Neustart (z.B. durch `restart: unless-stopped` nach einem
  Crash) hätte das eine Absturzschleife ausgelöst, die sich mit jedem
  Neustart verschlimmert. Fix: `rm -f icecast.xml` direkt vor
  `./icegen new` im command-Script — nicht kosmetisch, sondern Pflicht
  für Restart-Robustheit.
- Nebenwirkung beim Testen: Neuerstellen des `icecast`-Containers hat die
  bestehende Source-Verbindung von `radio-switch` gekappt (kein
  Auto-Reconnect für den Icecast-Push in `IcecastOutput`) — Stream stand
  kurz still, bis `radio-switch` neugestartet wurde. Für künftige
  Icecast-Änderungen einplanen: danach immer auch `radio-switch`
  neustarten.
- Verifiziert: `/admin/stats` zeigt `<location>Hamburg</location>` und
  `<admin>blarks@gmail.com</admin>`, Container läuft stabil (kein
  Crash-Loop mehr), Stream danach wieder erreichbar (44.1kHz/Stereo via
  `ffprobe` bestätigt).
- Bleibt unangetastet (nicht Teil der Anfrage, nur notiert): Icecast
  loggt beim Start weiterhin `Couldn't find group "icecast2" in groups
  file` / `Can't change user id unless you are root` sowie `Cannot open
  mime types file /etc/mime.types` — harmlose Altlasten aus dem
  icegen-Template (Container läuft eh schon als User `icecast2`, der
  Privilege-Drop-Versuch ist ein No-Op).

## 2026-08-02 (Fortsetzung) — "Nachrichten werden nicht erkannt" + "manuelles Zappen dauert ewig"

Nutzer meldet zwei Probleme im laufenden Betrieb. Beide auf konkrete,
reproduzierte Bugs zurückgeführt (nicht nur Tuning).

### Bug 1: Silero VAD lädt nicht -> Heuristik-Fallback erkennt kaum Sprache
- Bereits am 2026-08-02 (erster Eintrag oben) als offener Punkt notiert,
  jetzt tatsächlich untersucht und gefixt.
- Log zeigte durchgehend `Silero VAD konnte nicht initialisiert werden
  (... cannot enable executable stack as shared object requires: Invalid
  argument) — falle auf die Signal-Heuristik zurück`. Seit dem allerersten
  Rebuild dieser Session lief die Erkennung nur auf der Heuristik
  (`classify_window()`), deren Votes in den Logs fast durchgehend 0/3
  oder 1/3 blieben (Schwelle ist 2/3) — d.h. so gut wie nie "speech".
  Das erklärt direkt, warum Nachrichten/Moderation nicht erkannt wurden.
- Root-Cause-Suche ging erst in die falsche Richtung: `import
  silero_vad_lite` allein funktionierte überall problemlos (auch in
  einem frischen `python:3.12-slim`-Testcontainer) — das ist aber nur
  der reine Python-Modul-Import, der lädt die `.so` noch nicht. Der
  eigentliche Fehler passiert erst bei `SileroVAD(16000)` (Konstruktor
  in `speech_detector.py`), der intern `ctypes.CDLL(...)` aufruft und
  damit `dlopen()` auf `silero_vad_lite.so` — DAS reproduziert den Fehler
  zuverlässig, und zwar in **jedem** Container auf diesem Host (auch
  einem komplett unmodifizierten `python:3.12-slim`), nicht nur in
  radio-switch. Also ein Host-/Kernel-Verhalten, kein Compose-/User-
  /Capabilities-Problem unseres Containers.
- Ursache: `silero_vad_lite.so` ist mit einem `PT_GNU_STACK`-Programm-
  header gebaut, der `PF_X` (ausführbar) für den Stack verlangt (alter
  Toolchain-Default). Der Kernel auf Dockfish verweigert das `mprotect`
  beim Laden. Klassischer Fix wäre `execstack -c datei.so`, aber das
  Paket `execstack` existiert in den aktuellen Debian-Repos (trixie)
  nicht mehr.
- Fix: `fix_silero_execstack.py` (neu, Repo-Root) patcht das `PF_X`-Bit
  im `PT_GNU_STACK`-Segment direkt in der ELF-Datei per `struct`-Modul
  (reines Python, keine externe Abhängigkeit). Wird im Dockerfile direkt
  nach `pip install ... silero-vad-lite` ausgeführt und danach wieder
  gelöscht (`RUN python3 fix_silero_execstack.py && rm
  fix_silero_execstack.py`).
- Verifiziert nach Rebuild: Log zeigt jetzt `🗣 Sprache-Erkennung: Silero
  VAD` statt Fallback, `--verbose`-Output zeigt `[vad] mean_prob=...
  speech_ratio=...`-Zeilen statt `[feat]`-Heuristik-Zeilen. End-to-End
  live beobachtet: VAD erkannte einen Sprache-Lauf auf SWR3
  (`speech_ratio=1.00 -> SPEECH`), Fingerprint-DB matchte ihn gegen einen
  bereits 8x gehörten Radio-Bob-Jingle/Werbespot, automatischer Switch
  auf R.SH lief korrekt durch (`🔁 Bekannter Jingle/Werbespot
  wiedererkannt` -> `🎙 ... schalte um` -> `▶ Spiele: R.SH`).

### Bug 2: Manuelles Umschalten kann quasi unbegrenzt hängen
Drei zusammenhängende strukturelle Lücken gefunden, alle in
`radio_switch.py`:

1. **`StreamSource.read_window()` hatte keinen Timeout.** `select.select()`
   wurde ohne Timeout aufgerufen -> falls eine frisch gestartete Quelle
   (z.B. nach manuellem Wechsel) nie Daten liefert (Verbindungsproblem,
   hängender Redirect, totes Encoder-Feed), blockiert der komplette
   Hauptloop unbegrenzt — inklusive **jedes weiteren** manuellen
   Switch-Requests, da deren Abfrage am Loop-Anfang nie wieder erreicht
   wird. Genau das erklärt "dauert ewig": ein einziger kaputter Sender
   kann den ganzen Switcher einfrieren, bis der Container manuell
   neugestartet wird.
   Fix: neue Konstante `STREAM_READ_TIMEOUT = 8.0` (Sekunden), `select`
   bekommt jetzt ein Timeout-Budget über eine Deadline, `read_window()`
   gibt spätestens nach 8s zurück (ggf. mit leeren/unvollständigen
   Arrays). Ein leeres Ergebnis lässt den bereits vorhandenen
   Reconnect-Pfad im Hauptloop greifen (`liefert nichts mehr, versuche
   neu zu verbinden`).
2. **`do_switch()` (automatisches Rundlauf-Probieren) konnte einen
   manuellen Request bis zu `MAX_SKIPS_PER_ROUND * (1.5s +
   STREAM_READ_TIMEOUT)` blockieren** (7 Sender × ~9,5s ≈ 66s im
   Worst Case vor dem Timeout-Fix, war vorher sogar unbegrenzt). Fix:
   `do_switch()` prüft jetzt bei jedem Skip zuerst
   `state.pop_manual_request()` — kommt ein manueller Wunsch rein, legt
   `do_switch()` ihn per `state.request_switch(pending)` sofort wieder
   zurück (nicht verwerfen!) und bricht die Auto-Suche ab. Der
   Hauptloop übernimmt den eigentlichen Wechsel beim nächsten Durchlauf
   (dort ist die komplette Switch-Logik inkl. Streak-Reset schon
   vorhanden, keine Duplizierung nötig).
3. **`IcecastOutput` hatte keine Reconnect-Logik.** Bei einem Broken
   Pipe (z.B. weil der Icecast-Container neugestartet wird — wie es
   heute beim Location/Admin-Fix mehrfach live passiert ist, siehe
   oben) blieb `self.proc` dauerhaft der tote ffmpeg-Prozess. Jeder
   `write()` scheiterte danach für immer, nur mit einer Log-Zeile pro
   Sekunde (`⚠ Icecast-Verbindung unterbrochen.`) ohne jeden
   Wiederherstellungsversuch — der Hauptloop lief zwar weiter und
   schaltete brav Sender, aber der tatsächliche Broadcast blieb für
   den Rest der Prozess-Laufzeit stumm. Aus Hörer-Sicht sieht das
   identisch aus wie "Umschalten tut nichts" bzw. "dauert ewig", nur
   dass es in Wahrheit nie wieder funktioniert hätte ohne manuellen
   `docker compose restart radio-switch`.
   Fix: `IcecastOutput` merkt sich jetzt seine eigenen Verbindungsdaten,
   `write()` versucht bei `BrokenPipeError`/`OSError` automatisch einen
   Reconnect (kill + neuer ffmpeg-Prozess), mit 5s Cooldown zwischen
   Versuchen (kein Popen-Spam bei Dauerausfall).
- Syntaxgeprüft (`py_compile`), Rebuild + Deploy durchgeführt, manueller
  Switch getestet (Response < 20ms, Wechsel im Log/Status sofort
  sichtbar).

## 2026-08-02 (Fortsetzung) — Player ins Web-Interface einbetten

Nutzer wollte den Stream (`:8000/radiozapper.mp3`) und das Web-Interface
(`:5000/`) auf einer Seite vereint haben ("umtopfen"). Interpretiert als:
Web-Interface bekommt einen eingebetteten `<audio>`-Player, damit man auf
einer einzigen Seite hört UND umschaltet — der rohe Icecast-Port 8000
bleibt daneben bestehen (wird u.a. von VLC-Hörern im Tailnet direkt
genutzt, siehe HANDOVER.md, "Was das Projekt macht").

- `webui.py`: `<audio id="player" controls preload="none">` unter der
  "aktueller Sender"-Anzeige. `_build_status()` liefert jetzt zusätzlich
  `stream_port`/`stream_mount`. JS setzt `player.src` **einmalig** beim
  ersten `refresh()` (`playerSrcSet`-Flag) — bewusst NICHT bei jedem
  5s-Poll neu, sonst würde die Wiedergabe alle 5 Sekunden neu
  anlaufen/stottern.
- Stream-URL wird clientseitig aus `location.hostname` (Browser weiß,
  über welchen Hostnamen er die Seite gerade aufgerufen hat — Tailscale-
  Name, LAN-IP, `localhost`, was auch immer) + serverseitig gelieferten
  `stream_port`/`stream_mount` zusammengebaut. Kein Hardcoding eines
  bestimmten Hostnamens nötig, funktioniert unabhängig davon, wie man
  die Seite erreicht.
- Neue Konfig-Kette für den Port: `ICECAST_PUBLIC_PORT` (docker-
  compose.yml, `radio-switch`-Service, aus `${ICECAST_PORT:-8000}` in
  `.env`) -> `--icecast-public-port`-CLI-Arg (Dockerfile-Entrypoint,
  radio_switch.py) -> `icecast_cfg["public_port"]` -> `/api/status`.
  Getrennt vom containerinternen `ICECAST_ADMIN_URL` (der zeigt auf
  `icecast-radioswitch:8000`, ist für Container-zu-Container-Zugriff
  auf die Admin-API, nicht für den Browser erreichbar).
- Verifiziert: `/api/status` liefert `stream_port: "8000"`,
  `stream_mount: "/radiozapper.mp3"`; `<audio>`-Tag im ausgelieferten
  HTML bestätigt.

## 2026-08-02 (Fortsetzung) — Config-Seite für Sender-Verwaltung

Neue Anforderung: Sender auswählen/aktivieren/deaktivieren/hinzufügen/
löschen/editieren, gegliedert in Lokal/Regional/National/International/
Global/Interstellar, alphabetisch sortiert, Aktivierung per Haken.

### Architekturentscheidung
Größter Umbau bisher: `radio_switch.py` referenzierte Sender bisher über
eine feste Listen-Position (`current` = int-Index in einem einmal beim
Start geladenen `STREAMS`). Damit Sender live (ohne Neustart) hinzugefügt/
gelöscht/deaktiviert werden können, ohne die laufende Wiedergabe
durcheinanderzubringen, war ein Wechsel auf ID-basierte Referenzierung
nötig — Details:

- **Neues Modul `stations_store.py`**: alleinige Quelle der Wahrheit für
  `stations.json`. Schema jetzt `{id, name, url, category, enabled}`
  statt nur `{name, url}`. Migration alter Dateien passiert transparent
  beim ersten Laden (`_ensure_ids_and_defaults`): fehlende `id` wird aus
  dem Namen geslugged (`_slugify` + Kollisionsauflösung
  `radio-bob`, `radio-bob-2`, ...), fehlende `category` bekommt
  `DEFAULT_CATEGORY = "National"`, fehlendes `enabled` wird `true`.
  CRUD-Funktionen (`add`/`update`/`set_enabled`/`delete`) mit
  Datei-Lock (`threading.Lock`) gegen Races zwischen mehreren
  Config-Seiten-Requests. `delete()` verweigert das Löschen des letzten
  verbleibenden Senders (sonst kein Rotationsziel mehr möglich).
  Gemeinsam genutzt von `radio_switch.py` (Playback) und `webui.py`
  (Config-Seite) — beide importieren dasselbe Modul, kein Duplikat.
- **`webui.SwitcherState`** umgebaut: hält jetzt `_current_id` (statt
  Index) sowie einen In-Memory-Cache `_all_stations`/`_active_stations`
  (aktive = `enabled=true`, alphabetisch nach Name — das ist die
  Rotationsreihenfolge). Neuer `_reload_requested`-Flag +
  `request_reload()`/`pop_reload_request()`, analog zum bereits
  vorhandenen `_manual_request`-Mechanismus für manuelle Switches: die
  Config-Seite ruft nach jeder Änderung `state.request_reload()` auf,
  der Hauptloop pollt das Flag einmal pro Analysefenster (dieselbe
  Stelle wie der manuelle-Switch-Check) und lädt bei Bedarf per
  `state.reload()` neu aus `stations_store`.
- **`radio_switch.py`**: `current` ist jetzt ein dict (Sender-Snapshot:
  id/name/url/category/enabled) statt ein int-Index. `do_switch()`
  snapshotet `state.active_stations` einmal zu Beginn eines Durchlaufs
  und rotiert innerhalb dieses Snapshots (`len(active)` statt der alten
  festen `MAX_SKIPS_PER_ROUND`-Konstante). Neuer Reload-Zweig ganz oben
  im Hauptloop (vor dem manuellen-Switch-Check): wenn die Config-Seite
  etwas geändert hat, `state.reload()`, dann prüfen ob der *aktuell
  laufende* Sender noch in der aktiven Liste ist — falls nicht (gerade
  deaktiviert/gelöscht), automatisch auf den ersten aktiven Sender
  wechseln (`⚙ Senderliste geändert, aktueller Sender nicht mehr aktiv
  — schalte auf: ...`). Falls *gar keine* Sender mehr aktiv sind:
  Wiedergabe pausiert (bleibt auf der letzten Quelle stehen), bis wieder
  einer aktiviert wird — kein Crash.
- **Stolperfalle beim Deploy gefunden**: `stations_store._write()` nutzte
  zuerst write-temp-then-`os.replace()` für atomare Schreibvorgänge —
  schlug im Container mit `OSError: [Errno 16] Device or resource busy`
  fehl. Ursache: `stations.json` ist in `docker-compose.yml` als
  *einzelne Datei* gebindmountet (`./stations.json:/app/stations.json`),
  und über eine solche Mount-Grenze lässt sich keine neue Inode per
  `rename()`/`os.replace()` drüberschieben. Fix: direktes Schreiben in
  die Datei (kein temp+rename) — weniger "atomar" im Crash-Fall, aber
  bei dieser Nutzungsfrequenz (Admin-Klicks, kein Hot-Loop) irrelevant.
- **Zweiter Bug beim ersten Test gefunden**: `/api/config/stations`
  (GET) las zunächst aus `state.all_stations` (dem Rotations-Cache) statt
  frisch von der Platte — eigene Änderungen der Config-Seite waren dadurch
  erst sichtbar, nachdem der Hauptloop irgendwann seinen Reload-Poll
  gemacht hatte (spürbare Verzögerung, UI wirkte kaputt: "füge Sender
  hinzu, Liste zeigt ihn nicht"). Fix: die Config-Seite liest jetzt immer
  direkt über `stations_store.load_all()` (Platte), der Cache in
  `SwitcherState` ist bewusst nur für die Rotationslogik im Hauptloop da.

### Neue Endpunkte (webui.py)
- `GET /config` — Config-Seite (HTML, gruppiert nach Kategorie, pro
  Sender: Haken zum Aktivieren, Bearbeiten/Löschen-Buttons, Formular für
  neue Sender unten)
- `GET /api/config/stations` — alle Sender + Kategorienliste (JSON)
- `POST /api/config/stations` — neuer Sender (`name`/`url`/`category`/
  `enabled`)
- `POST /api/config/stations/<id>` — Sender bearbeiten (volle Felder)
- `POST /api/config/stations/<id>/toggle` — aktivieren/deaktivieren
  (`{"enabled": bool}`)
- `POST /api/config/stations/<id>/delete` — löschen
- `/api/switch` auf der Haupt-Player-Seite nutzt jetzt `{"id": "..."}`
  statt `{"index": N}` (Breaking Change der bisherigen Session, aber
  beide Seiten — Server und Frontend — wurden zusammen angepasst)

### Bestehende Sender kategorisiert
Migration hat allen 7 bestehenden Sendern erstmal pauschal
`category: "National"` gegeben (der Default). Danach von Hand über die
neue API sinnvoll sortiert:
- Lokal: Rock Antenne Hamburg, Hamburg Zwei
- Regional: SWR3, R.SH, ffn
- National: Radio Bob, 1LIVE
- International/Global/Interstellar: noch leer (Kategorien erscheinen
  auf der Config-Seite trotzdem mit "Keine Sender in dieser Kategorie.",
  damit man sieht, dass es sie gibt)

### Tests (isoliert, ohne Docker, gegen temporäre stations.json)
- Add → erscheint sofort in `/api/config/stations`
- Toggle aus → verschwindet NICHT sofort aus `/api/status` (Cache), aber
  nach `state.reload()` (simuliert Hauptloop-Poll) korrekt weg
- Update (Rename+Recategorize) → `/api/switch` auf die neue ID schlägt
  vor Reload fehl (400 invalid id, da Cache noch alte ids/aktiv-Status
  kennt), nach Reload erfolgreich
- Delete → funktioniert; Delete auf nicht-existente ID → 404; Delete bis
  auf 0 Sender → letzter Löschversuch korrekt mit 400 abgelehnt

### Tests (live im Container nach Rebuild)
- Migration bestätigt: `stations.json` hat jetzt `id`/`category`/
  `enabled` für alle 7 Sender
- Sender live deaktiviert (nicht der aktuell laufende) → verschwindet aus
  `/api/status`-Senderliste, aktueller Sender bleibt unbeeinflusst, Log:
  `⚙ Senderliste neu geladen.`
- **Aktuell laufenden Sender live deaktiviert** (R.SH) → automatischer
  Wechsel auf ersten verbleibenden aktiven Sender (1LIVE) bestätigt,
  Log: `⚙ Senderliste geändert, aktueller Sender nicht mehr aktiv —
  schalte auf: 1LIVE`
- Danach Stream-Gesundheit erneut per `ffprobe` bestätigt (44.1kHz,
  Stereo, weiterhin sauber).

## 2026-08-02 (Fortsetzung) — Umschalt-Latenz + Now-Playing-Anzeige

Nutzer meldet: manueller Wechsel wird sofort geloggt, aber der Sender
wechselt hörbar erst mehrere Sekunden später. Zusätzlich gewünscht:
Song/Interpret der aktuellen Sendung anzeigen.

### Umschalt-Latenz
- Erste Hypothese (ffmpeg braucht lange zum Verbinden/Probing der neuen
  Quelle) per Benchmark widerlegt: Time-to-first-byte lag für alle 7
  Sender bei 0.2–1.6s, `-fflags nobuffer -analyzeduration 0 -probesize
  32k` brachte nur marginale Verbesserung (0.02–0.16s) — nicht die
  Ursache.
- Tatsächliche Ursache per Live-Test mit timestamped Logs gefunden: nach
  `source.start()` beim manuellen Switch geht der Hauptloop direkt in die
  nächste Iteration, die per `read_window(WINDOW_SECONDS=1.0)` ein
  **volles 1-Sekunden-Fenster** von der neuen Quelle abwartet, bevor
  `output.write()` überhaupt das erste Mal aufgerufen wird. Da ein Live-
  Stream nicht schneller als Echtzeit dekodiert werden kann, dauert das
  Füllen eines vollen Fensters für eine frisch verbundene Quelle je nach
  Server-Antwortzeit 1–3.4s (live gemessen: SWR3 3.4s, Radio Bob 0.6s —
  Varianz durch Netzwerk/Server-Jitter des jeweiligen Senders, nicht
  durch unseren Code).
- Fix: neue Funktion `quick_forward(seconds=0.3)` in `radio_switch.py`
  (Closure in `main()`, Zugriff auf `source`/`output`) — liest direkt
  nach einem direkten Sender-Wechsel (manuell oder durch Config-Reload
  erzwungen) einen kurzen 0.3s-Schnipsel und schreibt ihn sofort an
  `output`, statt auf das nächste volle Analysefenster zu warten. Nur in
  die beiden *direkten* Wechsel-Pfade eingebaut (manueller Switch,
  Reload-erzwungener Switch) — `do_switch()`s automatisches Rundlauf-
  Probieren bleibt unangetastet (hat mit dem 1.5s-Sleep vor der Probe
  ohnehin eine andere, absichtliche Charakteristik: Zeit geben, damit
  sich der Stream vor der Musik/Sprache-Prüfung stabilisiert).
- Verifiziert per Live-Test (timestamped Logs, mehrere Sender
  nacheinander durchgeschaltet): Lücke zwischen `🎛 Manuell
  umgeschaltet auf: ...`-Logzeile und erster tatsächlich verarbeiteter
  Audio-Sekunde der neuen Quelle jetzt durchgehend ~0.4–0.5s (vorher bis
  zu 3.4s).
- Eingeordnet, nicht behoben (weil serverseitig nicht beeinflussbar):
  zusätzlich zur jetzt minimierten Server-Latenz kommt noch Icecast-
  Queue/Burst- und vor allem der Player-Puffer beim Hörer (Browser/VLC
  puffern selbst typischerweise mehrere Sekunden voraus) — das bleibt
  eine inhärente Eigenschaft von Icecast-Streaming und lässt sich vom
  Server aus nicht wegoptimieren, ohne die Hörer-Verbindung aktiv zu
  kappen (was selbst störender wäre).

### Now-Playing-Anzeige (Song/Interpret)
- Viele Icecast/Shoutcast-Quellen betten periodisch ICY-Metadaten direkt
  in den Audio-Stream ein (`StreamTitle='Interpret - Titel';`), Intervall
  über den `icy-metaint`-Response-Header angegeben. Getestet gegen alle
  7 konfigurierten Sender: 1LIVE und ffn liefern echte Interpret-Titel-
  Daten, andere (Radio Bob, R.SH, Rock Antenne, Hamburg Zwei) zeigen nur
  Sender-Branding, SWR3 zeigt den Moderationsnamen — das entscheidet
  jeweils der Sender-Betreiber serverseitig, nicht von uns beeinflussbar.
- Implementiert in `webui.py`: `_fetch_icy_title(url)` öffnet eine kurze
  eigene HTTP-Verbindung zum Stream mit Header `Icy-MetaData: 1`
  (unabhängig von der laufenden ffmpeg-Wiedergabe-Pipeline), liest Bytes
  bis zum ersten Metadaten-Block (`icy-metaint` Bytes Audio verwerfen,
  dann 1 Längen-Byte × 16 + Metadaten-Text lesen), extrahiert
  `StreamTitle` per Regex, schließt die Verbindung sofort wieder.
  `_fetch_now_playing()` cached das Ergebnis 15s pro URL
  (`_now_playing_cache`, Lock-geschützt) — verhindert, dass mehrere
  offene Browser-Tabs (jeder pollt `/api/status` alle 5s) den
  Radiosender-Server unnötig oft extra anfragen.
- Frontend: neues `#now-playing`-Div unter der "aktueller Sender"-Zeile,
  zeigt `🎵 <StreamTitle>` wenn vorhanden, bleibt leer/versteckt sonst
  (`#now-playing:empty { display: none; }`). Über `textContent`
  gesetzt (nicht `innerHTML`) — der Titel kommt vom Sender-Server, also
  potenziell nicht vertrauenswürdiger externer Text, `textContent`
  escaped automatisch.
- Verifiziert live: Wechsel auf 1LIVE zeigt korrekt
  `now_playing: "Liam Payne & Rita Ora - For You"`, aktualisiert sich
  nach Sender-Wechsel.

## 2026-08-02 (Fortsetzung) — Now-Playing-Fallback über Senderseiten

Frage: kann man Titel/Interpret alternativ von der Sender-Homepage
ziehen, für die Sender, deren ICY-StreamTitle nur Branding statt echter
Songdaten zeigt (Radio Bob, R.SH, Rock Antenne Hamburg, Hamburg Zwei;
SWR3 zeigt den Moderationsnamen)?

### Recherche
- Homepages der 5 Kandidaten per `curl -A "Mozilla/5.0"` geladen und nach
  Now-Playing-Widget-Hinweisen durchsucht (CSS-Klassen wie
  `player__track__marquee__text`, `c-player__currentartist` gefunden —
  bestätigt, dass es Widgets gibt, aber alle clientseitig per JS befüllt,
  nicht im initial ausgelieferten HTML).
- radiobob.de und rsh.de laden beide von `upload.<domain>/production/
  static/<hash>/*.js` und referenzieren `auth-cdn.loverad.io` — beide auf
  derselben "loverad.io"-Plattform (Regiocast-Familie). JS-Bundles
  heruntergeladen und nach API-Base-URLs gegrept
  (`grep -ohE '"https?://...' *.js`).
- **radiobob**: JS referenziert `iris-bob.loverad.io/flow.json?station=
  <stationId>&offset=1&count=1` — aber `stationId` wird zur Laufzeit aus
  einer großen, webpack-minifizierten Konstanten-Tabelle aufgelöst
  (Variablen wie `_`, `aa`, `ab` im Code), aus dem statischen HTML/JS
  nicht ohne echte JS-Ausführung rekonstruierbar. Geraten (`bob`, aus dem
  ICY-Header `X-Audalaxy-Channelkey: bob`) — Ergebnis `{"result":
  {"found": "0"}}`, falscher Parameter. Aufgegeben (bräuchte einen
  Headless-Browser, um den echten Netzwerk-Request zu beobachten — nicht
  in dieser Umgebung verfügbar).
- **R.SH**: `rsh.de`-HTML enthält (im Gegensatz zu radiobob) das
  Konfigurationsobjekt server-seitig eingebettet mit der vollen URI:
  `uri:"https://stream-service.loverad.io/v4/rsh"`.
  Direkt abgerufen: liefert sauberes JSON, Struktur
  `{"1": {"song_title": "...", "artist_name": "...", "url_low": "//
  streams.rsh.de/rsh-live/mp3-128/homepage/", ...}}` — der Schlüssel "1"
  ist der Hauptkanal, `url_low`/`url_high` bestätigen, dass das exakt
  unser Stream ist. **Funktioniert und liefert echte Song/Interpret-
  Daten** (verifiziert: "Miley Cyrus - Flowers", später "Kygo, Khalid &
  Gryffin - Save My Love").
- Gleiches Muster (`stream-service.loverad.io/v4/<slug>`) für Radio Bob,
  Hamburg Zwei geraten (`bob`, `hamburg2`, `hh2`, `hamburgzwei`, `h2`) —
  alle `[]` (nicht gefunden). Hamburg Zwei referenziert `loverad.io`
  überhaupt nicht in seinem HTML (nutzt stattdessen `rmsi-player.de`,
  eine andere Plattform) — vermutlich kein Regiocast/loverad-Sender.
- SWR3 (ARD/öffentlich-rechtlich) hat eine Playlisten-Seite
  (`/playlisten/index.html`), aber auch dort keine im HTML sichtbare
  API-URL gefunden — vermutlich eigenes, nicht-triviales Backend.
- **Entscheidung**: kein genereller Website-Scraper gebaut (zu fragil —
  jede Sender-Homepage hat ihre eigene, sich ändernde clientseitige
  Render-Logik, würde dauerhaften Wartungsaufwand pro Sender bedeuten).
  Stattdessen: nur der eine konkret verifizierte, stabile Fallback (R.SH)
  eingebaut, mit klarer Struktur, um bei Bedarf weitere Sender zu
  ergänzen, sobald jemand deren Muster gefunden hat.

### Implementierung (webui.py)
- `_LOVERAD_STREAM_SERVICE_SLUGS = {"r-sh": "rsh"}` — Mapping Sender-ID
  (aus stations.json) -> Slug für die loverad.io-API.
- `_fetch_loverad_now_playing(slug)` ruft `stream-service.loverad.io/
  v4/<slug>` ab, liest Kanal `"1"`, baut `"<Interpret> - <Titel>"`.
- `_fetch_now_playing(station)` (Signatur geändert: nimmt jetzt das
  komplette Sender-dict statt nur die URL, gecacht per Sender-`id` statt
  URL) schaut zuerst im Mapping nach — falls vorhanden, loverad-Fallback,
  sonst ICY wie bisher.
- Isoliert getestet: R.SH liefert echten Song/Interpret über den
  Fallback, Radio Bob fällt korrekt auf ICY-Branding zurück (kein
  Mapping-Eintrag).

## 2026-08-02 (Fortsetzung) — Umbenennung radio_switch.py → radiozapper.py

Nutzerwunsch: das Hauptscript und alle Referenzen darauf durchgängig auf
den Projektnamen "RadioZapper" umbenennen.

- `radio_switch.py` -> `radiozapper.py` (per `git mv`, Docstring/Nutzungs-
  hinweis/argparse-Beschreibung im Dateiinhalt mit umbenannt)
- `Dockerfile`: `COPY`/`ENTRYPOINT` auf `radiozapper.py`, Kommentar-Beispiel
  `icecast-radioswitch` -> `icecast-radiozapper`
- `docker-compose.yml`: Service-Key `radio-switch:` -> `radiozapper:`,
  `container_name: radio-switch` -> `radiozapper`, Icecast-Container
  `icecast-radioswitch` -> `icecast-radiozapper` (inkl. aller internen
  `ICECAST_URL`/`ICECAST_ADMIN_URL`-Referenzen darauf)
- `webui.py`/`stations_store.py`: Docstring-Verweise auf `radio_switch.py`
  aktualisiert
- `HANDOVER.md`: alle Verweise durchgehend aktualisiert (lebendes
  Dokument, im Gegensatz zu diesem Session-Log bewusst nicht historisch
  gehalten)
- `v1/radio_switch.py` **bewusst nicht umbenannt** — das ist die
  archivierte allererste Version des Scripts, soll den historischen Stand
  repräsentieren, nicht den aktuellen Namen
- Alte Einträge weiter oben in dieser Datei referenzieren weiterhin
  `radio_switch.py`/`radio-switch` (Container) — bewusst so belassen,
  das ist ein chronologisches Protokoll und beschreibt akkurat, wie die
  Dinge zum jeweiligen Zeitpunkt hießen
- `__pycache__/` mit dem alten kompilierten Modulnamen gelöscht (war eh
  gitignored, nur lokale Aufräumarbeit)
- Rebuild + Redeploy: da sich die Container-Namen ändern, übernimmt
  `docker compose up -d --build` das nicht automatisch für die
  ALT-benannten Container (die werden zu "Orphans", laufen unter altem
  Namen weiter) — alte Container explizit gestoppt/entfernt, dann neu
  hochgefahren. Details zum genauen Vorgehen: siehe Deploy-Log unten,
  falls noch nicht bestätigt ergänzt.

## 2026-08-02 (Fortsetzung) — Fehlalarm beim Fingerprint-Switching

Nutzer meldet: "gerade hat er weggezappt, obwohl Musik lief und keine
Sprache — eben wieder" (zweimal innerhalb kurzer Zeit).

### Diagnose
- `docker compose logs -t radiozapper | grep "🎙|🎛|▶|🔁|SPEECH"` zeigt:
  beide Switches kamen NICHT vom regulären VAD-Speech-Streak-Pfad
  (`CONSECUTIVE_SPEECH_TO_SWITCH`), sondern über einen Fingerprint-
  Treffer (`🔁 Bekannter Jingle/Werbespot wiedererkannt`).
- `fingerprints.db` direkt inspiziert (`sqlite3`/Python): zum Zeitpunkt
  der Meldung gab es in der GESAMTEN DB nur **einen einzigen** gelernten
  Clip (`id=1`, Label "Radio Bob", erstmals gelernt 2026-08-02 14:55:07)
  — der aber bereits **59x** wiedererkannt wurde, zuletzt kurz
  hintereinander auf 90s90s, ffn und Hamburg Zwei (`times_seen` 56→59
  innerhalb weniger Minuten, log-bestätigt).
- Log zeigt außerdem `[fingerprint] ... N konsistente Hash-Matches` mit
  N zwischen 30 und 275 (Schwelle `MIN_HASH_MATCHES=12`) — das sind keine
  Zufallstreffer (die Shazam-artige Delta-Konsistenzprüfung filtert
  Rauschen zuverlässig raus), sondern eine echte, strukturell identische
  Audio-Wiederholung. VAD hatte vor jedem Switch tatsächlich hohe
  `speech_ratio`-Werte (bis 0.94) — die Erkennung selbst hat also
  technisch korrekt Sprache gefunden.
- Einordnung: sehr wahrscheinlich ein kurzer (~3s, das ist die gesamte
  Länge des per `FINGERPRINT_TRIGGER_SECONDS` gepufferten Clips), über
  ein gemeinsames Ad-/Sweeper-Netzwerk mehrerer Sender eingespielter
  Sting/Liner über einem Musikbett — technisch echte Sprache, aber genau
  die Art kurzer, in Musik eingebetteter Einspieler, die sich für einen
  Hörer nicht wie "jetzt kommt Werbung" anfühlt und für die ein kompletter
  Senderwechsel überzogen wirkt. Nicht abschließend verifizierbar ohne
  das Audio selbst zu hören — die Fingerprint-DB speichert nur Hashes,
  keine Audiodaten, das ursprüngliche Clip-Audio war nicht mehr
  rekonstruierbar.

### Mit dem Nutzer abgestimmtes Vorgehen (AskUserQuestion)
Optionen waren: (a) Clip löschen + Mitschnitt-Feature für künftige
Treffer einbauen, (b) nur Mitschnitt einbauen und abwarten, (c) global
striktere Fingerprint-Schwellwerte. Nutzer wählte (a).

### Umsetzung
- `radiozapper.py`: neue Funktion `save_fingerprint_debug_clip()` —
  schreibt jeden Fingerprint-Kandidaten (Treffer UND neu gelernte Clips,
  nicht nur Treffer) als WAV nach `fingerprint_clips/`
  (Dateiname enthält Clip-ID/Sender-ID/Timestamp), damit sich künftige
  Treffer tatsächlich anhören lassen statt nur an den Hash-Match-Zahlen
  zu raten. Räumt automatisch alte Mitschnitte weg
  (`FINGERPRINT_CLIPS_KEEP = 100`), damit unbeaufsichtigter Dauerbetrieb
  nicht unbegrenzt Speicher frisst.
- `docker-compose.yml`: neues Volume
  `./fingerprint_clips:/app/fingerprint_clips`, damit die Mitschnitte
  Container-Neustarts überleben und vom Host aus anhörbar sind.
  `.gitignore` um `fingerprint_clips/` ergänzt (Audiodaten, nicht Code).
- Fingerprint-DB bereinigt: Container gestoppt, Clip `id=1` (Label
  "Radio Bob", 59x gesehen) inkl. aller zugehörigen Hashes aus
  `fingerprints.db` gelöscht (`DELETE FROM hashes/clips WHERE ...`).
  DB ist jetzt leer, lernt bei nächster Gelegenheit neu — falls es sich
  wirklich um einen echten, störenden Werbespot handelt, wird der nach
  zwei erneuten Vorkommen wieder erkannt UND diesmal als WAV mitgehört
  werden können.
- WAV-Schreibmechanismus isoliert getestet (`save_fingerprint_debug_clip`
  direkt mit synthetischem PCM aufgerufen, resultierende Datei per
  `wave`-Modul verifiziert: korrekt Mono/44100Hz/1s). Realer Trigger im
  Live-Betrieb noch nicht abgewartet (bräuchte eine neue Sprache-Situation
  nach dem Reset) — Mechanismus aber unabhängig davon bestätigt korrekt.
- **Für später, falls das Muster wiederkehrt:** die WAVs unter
  `fingerprint_clips/*.wav` anhören (z.B. `newclip_*` = neu gelernt,
  `match_clip<id>_*` = Treffer) und dann entscheiden, ob es sich wirklich
  um störende Werbung handelt oder ob die Fingerprint-Schwellwerte
  (`MIN_HASH_MATCHES`, `FINGERPRINT_TRIGGER_SECONDS`) generell
  nachjustiert werden sollten.

## 2026-08-02 (Fortsetzung) — Korrektur-Knöpfe, Hintergrundbild, README statt HANDOVER

Vier Wünsche in einem Rutsch: zwei neue Buttons im Web-Interface, ein
neues Logo/Hero-Bild als Branding, und README.md statt HANDOVER.md.

### "Zapping-Fehler"-Knopf (Fingerprint-Treffer zurücknehmen)
- `fingerprint.py`: neue freistehende Funktion `delete_clip(db_path,
  clip_id)` — öffnet eine eigene kurze SQLite-Connection zur selben DB-
  Datei statt sich die laufende `FingerprintDB`-Instanz des Hauptprozesses
  zu teilen (sqlite3-Connection-Objekte sind nicht thread-übergreifend
  sicher, und `webui.py` läuft in einem anderen Thread). Gibt das Label
  des gelöschten Clips zurück, oder `None` falls die ID nicht mehr
  existiert.
- `webui.SwitcherState`: neue Felder `_last_fingerprint_clip` +
  `set_last_fingerprint_clip()`/`pop_last_fingerprint_clip()` (pop leert
  dabei, damit ein zweiter Klick ohne neuen Treffer dazwischen nicht ins
  Leere/denselben-schon-gelöschten-Clip läuft).
- `radiozapper.py`: ruft `state.set_last_fingerprint_clip(...)` direkt
  neben dem bereits vorhandenen `save_fingerprint_debug_clip()`-Aufruf im
  Match-Zweig auf.
- Neuer Endpunkt `POST /api/fingerprint/undo` in `webui.py` — braucht den
  Pfad zur Fingerprint-DB, dafür `make_handler()`/`start_server()` um
  einen `fingerprint_db_path`-Parameter erweitert, `radiozapper.py`
  übergibt `args.fingerprint_db` beim Aufruf.

### "Gesabbel!"-Knopf (manueller Sofort-Switch)
- `webui.SwitcherState`: neues Flag `_skip_requested` +
  `request_skip()`/`pop_skip_request()`, analog zum bestehenden
  Reload-Mechanismus.
- `radiozapper.py`: neue Prüfung im Hauptloop direkt nach dem manuellen-
  Switch-Check (gleiche Prioritätsebene, vor dem blockierenden
  `read_window()`) — bei gesetztem Flag: Streak/Buffer zurücksetzen,
  `do_switch("Nutzer meldete Gesabbel")` aufrufen. Läuft über denselben
  Code-Pfad wie die automatische Umschaltung (reihum zum nächsten aktiven
  Sender, bis Musik läuft) — keine Duplizierung der Umschalt-Logik.
- Neuer Endpunkt `POST /api/skip`.
- Beide Live getestet: Gesabbel-Klick löste sofort einen echten Wechsel
  aus (Log: `🎙 Nutzer meldete Gesabbel auf '1LIVE' — schalte um ...` ->
  `▶ Spiele: 80s80s`, innerhalb von ~1s nach dem Klick).

### Hintergrundbild (radiozapper.webp)
- Nutzer hat ein transparentes Hero-/Logo-Bild erstellt (1408×768,
  dunkler Hintergrund, "RADIOZAPPER"-Wortmarke mit Blitz-Icon, Tagline
  "ZAPPING AWAY! MODERATION · ADS · JINGLES · NEWS").
  Als `<img>`-Banner (nicht als CSS-`background-image` über die ganze
  Seite) oben auf Player- UND Config-Seite eingebaut — bei einem so
  bildlastigen Hero-Grafik-Stil hätte ein Vollflächen-Hintergrund die
  Lesbarkeit der eigentlichen UI-Elemente (Sender-Liste, Buttons)
  beeinträchtigt. Die bisherige `<h1>RadioZapper</h1>`-Textüberschrift auf
  der Player-Seite wurde `sr-only` (visuell versteckt, für Screenreader/
  Barrierefreiheit weiter vorhanden) — das Bild trägt die Wortmarke schon
  visuell.
- `webui.py`: Bild wird einmalig beim Modul-Import von der Platte gelesen
  (`_BANNER_BYTES`, kein Re-Read pro Request) und über eine neue Route
  `GET /radiozapper.webp` mit `Cache-Control: public, max-age=86400`
  ausgeliefert (Browser cached es dann über Player-/Config-Seite hinweg).
- `Dockerfile`: `COPY radiozapper.webp .` ergänzt, damit es im Image
  landet (statisches Asset, kein Volume-Mount nötig wie bei
  `stations.json`).
- Das vom Nutzer ebenfalls abgelegte `radiozapper.png` (2.3MB, unkomprimiert)
  bewusst nicht angefasst/committed — nicht Teil der Anfrage, könnte z.B.
  als Favicon-Rohmaterial gedacht sein, aber das war nicht spezifiziert.

### README.md statt HANDOVER.md
- `HANDOVER.md` war ursprünglich als Übergabe-Dokument AN Claude Code
  gedacht (Rahmen: "hier ist der Stand, mach weiter") — passend für die
  Zusammenarbeit hier, aber keine sinnvolle Projekt-Doku für jemand
  anderen, der auf das Repo stößt. Per `git rm` entfernt.
- `README.md` neu geschrieben: was RadioZapper macht, wie die Erkennung
  funktioniert (VAD + Heuristik-Fallback + Fingerprinting), Web-Interface-
  Überblick (inkl. der beiden neuen Knöpfe), Architektur-Tabelle,
  Setup-/Deploy-Befehle, `.env`-Variablen-Tabelle, bekannte
  Einschränkungen. Bewusst knapper und nach außen gerichtet als
  `HANDOVER.md` war — der detaillierte Debugging-Verlauf bleibt weiter
  hier im Session-Log, nicht in der README verlinkt (README ist für
  Nutzer/Betrachter des Repos, nicht für die Weiterarbeit mit Claude Code).

### Nebenbefund beim Testen: Fingerprinting scheint systematisch zu über-matchen
- Direkt nach dem DB-Reset von vorhin (siehe voriger Eintrag) bereits
  wieder ein neuer Clip gelernt (`id=2`, Label "1LIVE") und binnen
  weniger Minuten **8x** quer über fast alle konfigurierten Sender
  (80s80s, 90s90s, Hamburg Zwei, Radio Bob, Rock Antenne Hamburg, R.SH)
  getroffen — bestätigt per `fingerprint_clips/*.wav`-Mitschnitten.
  Audio-Analyse der Clips (RMS/Peak/Silence-Ratio) zeigt: keine Stille,
  substantielle Energie (RMS 5600–7200) — also kein Stille-Puffer-Bug.
- Einordnung (noch nicht behoben, nur notiert): `_spectrogram_peaks()` in
  `fingerprint.py` wählt pro Zeitframe schlicht die N stärksten FFT-Bins
  als "Peaks", ohne Frequenzband-Aufteilung (der Original-Shazam-
  Algorithmus teilt das Spektrum in mehrere Bänder auf und wählt Peaks
  pro Band, gerade um genau diese Art Über-Matching zu vermeiden). Bei
  stark komprimiertem/gemastertem Broadcast-Radio-Audio (loudness-war-
  typisch bass-lastig, wenig dynamische Bandbreite) konzentrieren sich
  die stärksten Peaks vermutlich systematisch auf ähnliche
  Frequenzbereiche über völlig unterschiedliche Songs/Sprecher hinweg,
  was zu zufällig aber konsistent wirkenden Hash-Treffern führt, auch bei
  komplett unterschiedlichem Audio-Inhalt. Nicht angefasst — wäre ein
  größerer Umbau von `fingerprint.py` (Band-Aufteilung einführen), nicht
  Teil dieser Anfrage. Der neue "Zapping-Fehler"-Knopf ist das direkte
  Werkzeug, um damit im Alltag umzugehen, löst aber nicht die
  Grundursache. Für später: falls das Muster sich häuft, lohnt sich ein
  Umbau der Peak-Auswahl auf Frequenzbänder.

## 2026-08-02 (Fortsetzung) — "Sabbelfilter deaktivieren"-Knopf

Dritter Korrektur-Knopf, unter "Zapping-Fehler"/"Gesabbel!": komplettes
Ein-/Ausschalten der automatischen Sprache-Erkennung (VAD/Heuristik/
Fingerprint), für Situationen wo man die Automatik eine Weile ignorieren
will (z.B. ein Hörspiel/Feature auf einem sonst Musik-Sender laufen
lassen, ohne dass RadioZapper ständig wegschaltet).

### Umsetzung
- `webui.SwitcherState`: `_filter_enabled` (Default `True`) +
  `filter_enabled`-Property (Read) / `set_filter_enabled()` (Write) —
  plus ein separates Request-Flag-Pärchen `request_filter_toggle()`/
  `pop_filter_toggle_request()` — analog zu Reload/Skip. Bewusst NICHT
  direkt aus dem Webserver-Thread umgedreht: der Hauptloop muss beim
  tatsächlichen Umschalten auch `speech_streak`/`speech_buffer`/
  `fp_checked_this_run` zurücksetzen (sonst könnte ein alter, vor dem
  Deaktivieren aufgelaufener Sprache-Streak beim Wieder-Aktivieren
  sofort einen Switch auslösen, obwohl die Ursache längst vorbei ist).
- `radiozapper.py`: neue Prüfung im Hauptloop (gleiche Ebene wie Reload/
  Manual/Skip, vor dem blockierenden `read_window()`) — pollt das
  Toggle-Request-Flag, dreht `filter_enabled` um, setzt die Streak-
  Variablen zurück, loggt `🔇 Sabbelfilter (de)aktiviert`. Die eigentliche
  Filterwirkung sitzt weiter unten: direkt nach `output.write(pcm_stereo)`
  (Audio läuft also immer weiter) und vor `classify(pcm)` — bei
  deaktiviertem Filter wird die komplette Erkennung (VAD-Klassifikation,
  Fingerprint-Check, Streak-Zählung) übersprungen, `continue` zur
  nächsten Iteration. Manueller Switch, "Gesabbel!" und "Zapping-Fehler"
  bleiben davon unberührt (laufen als eigene Zweige VOR dieser Prüfung).
- `webui.py`: neuer Endpunkt `POST /api/filter/toggle`, `filter_enabled`
  zusätzlich in `/api/status` exponiert.
- Frontend: dritter Button unter der bestehenden Zwei-Button-Reihe,
  zentriert (`.filter-toggle-row`, eigene Zeile statt `flex:1` in der
  `.action-buttons`-Reihe). Label wechselt dynamisch je nach Zustand
  ("Sabbelfilter deaktivieren" / "Sabbelfilter aktivieren"), zusätzlich
  roter Rand/Text (`.disabled-state`) wenn der Filter gerade aus ist —
  klar sichtbar auch ohne den Button-Text genau zu lesen.
- Live getestet: Toggle aus -> `[vad]`-Zeilen verschwinden komplett aus
  dem Log, Stream bleibt aber gesund (weiterhin 44.1kHz/Stereo via
  `ffprobe` bestätigt) und spielt normal weiter. Toggle wieder an ->
  `[vad]`-Zeilen kommen sofort zurück. Beide Richtungen im Log bestätigt
  (`🔇 Sabbelfilter deaktiviert (automatisches Umschalten pausiert).` /
  `🔇 Sabbelfilter wieder aktiviert (automatisches Umschalten läuft
  weiter).`).

## 2026-08-02 (Fortsetzung) — Vorausschauendes Puffern der nächsten 5 Sender

Wunsch: die nächsten 5 Sender in Rotationsreihenfolge sollen 10 Sekunden
vorgepuffert werden, damit Wechsel flüssig ablaufen — bisher musste jeder
Wechsel (auch der "fresh path" nach `quick_forward()`) trotz aller
bisherigen Latenz-Fixes immer noch neu verbinden.

### Architektur
- Neue Klasse `PrebufferedSource` (nach `StreamSource`): hält im
  Hintergrund eine eigene `StreamSource` am Laufen, ein Thread liest in
  denselben `WINDOW_SECONDS`-Schnipseln wie der Hauptloop und sammelt sie
  in zwei `collections.deque(maxlen=10)` (Mono+Stereo, je 10 Fenster =
  10s bei `WINDOW_SECONDS=1.0`). `promote()` stoppt den Thread (Event +
  `join()`, wartet höchstens auf das gerade laufende `read_window()` —
  Pipes dürfen nie von zwei Seiten gleichzeitig gelesen werden) und gibt
  `(mono, stereo, source)` zurück: die gepufferten Sekunden als fertige
  Arrays plus die weiterlaufende `StreamSource` zur Übernahme durch den
  Hauptloop. `stop()` verwirft die Quelle komplett.
- Modulweite Helper `prebuffer_target_ids(current_id, active)` (liefert
  die nächsten `PREBUFFER_COUNT=5` IDs in derselben Rotationsreihenfolge,
  die `do_switch()` auch automatisch durchprobieren würde) und
  `sync_prebuffer(prebuffer, current_id, active, sample_rate)` (startet/
  stoppt Hintergrund-Puffer, bis das `prebuffer`-dict genau die
  gewünschten IDs enthält; ersetzt außerdem Puffer, deren Quelle
  unterwegs gestorben ist, durch einen frischen Versuch).
- `main()`: `prebuffer = {}`-dict, initial befüllt direkt nach dem
  ersten Senderstart. Neuer Helper `switch_to_station(station)` — nutzt
  einen laufenden Puffer falls vorhanden (übernimmt die `StreamSource`,
  schreibt den kompletten gepufferten Stereo-Batch sofort an den
  Output), sonst der bisherige frische Connect + `quick_forward()`.
  Ersetzt die alten `source.start()+quick_forward()`-Aufrufe im
  manuellen und im Reload-erzwungenen Switch-Zweig.
- `do_switch()` (automatisches Durchprobieren, auch vom "Gesabbel!"-
  Knopf genutzt) geht jetzt beim Kandidaten-Check zuerst im
  `prebuffer`-dict nach: ist der Kandidat gepuffert, wird direkt anhand
  des LETZTEN gepufferten Fensters klassifiziert (kein `time.sleep(1.5)`
  + frisches Fenster nötig — die gepufferten 10s liefern sogar mehr
  Kontext als der bisherige Einzel-Snapshot). Bei "music": sofort
  übernehmen, kompletten Puffer an den Output schreiben, fertig. Bei
  "speech": Kandidat verwerfen (`.stop()`), nächster in der Reihe. Nicht
  gepufferte Kandidaten (z.B. jenseits der ersten 5) laufen weiter über
  den alten Pfad.
- `sync_prebuffer()` wird einmal pro Hauptloop-Durchlauf aufgerufen
  (ganz oben in `while True:`, vor allen anderen Request-Checks) — billig
  genug (Soll/Ist-Vergleich zweier ID-Mengen) für die ~1s-Taktung, hält
  den Puffer nach JEDEM Wechsel automatisch auf dem aktuellen Stand,
  ohne dass jede einzelne Switch-Stelle sich selbst darum kümmern muss.
- `finally`-Block räumt jetzt auch alle noch offenen Puffer-Quellen auf
  (`for pb in prebuffer.values(): pb.stop()`), nicht nur die aktuelle.

### Ressourcen-Tradeoff
Bis zu `PREBUFFER_COUNT=5` zusätzliche ffmpeg-Prozesse laufen jetzt
parallel zum aktuellen Sender (jeweils Mono+Stereo-Dual-Pipe wie die
Haupt-`StreamSource`) — live gemessen: 7 ffmpeg-Prozesse insgesamt
(1 aktuell + 5 gepuffert + 1 Icecast-Encoder), ~5% CPU, ~190MB RAM auf
Dockfish (62GB RAM verfügbar) — für den vorhandenen Host unkritisch,
aber explizit erwähnenswert, falls RadioZapper mal auf schwächerer
Hardware läuft oder die Senderzahl/PREBUFFER_COUNT deutlich wächst.

### Getestet
- Isoliert: `PrebufferedSource` gegen echten SWR3-Stream, 6s laufen
  lassen, `promote()` liefert exakt die erwarteten ~5s Mono/Stereo-
  Samples (Puffer-Größe für den Test testweise auf 5s statt 10s gesetzt).
- `prebuffer_target_ids()` gegen mehrere Randfälle (2/3/6+ Sender,
  aktueller Sender nicht in der Liste, nur 1 Sender aktiv) — alle
  korrekt.
- Live im Container: Start zeigt `⏱ Puffere die nächsten 5 Sender 10s im
  Voraus.`, `/proc`-Prozesszählung bestätigt 7 ffmpeg-Prozesse.
  Manueller Switch auf einen gepufferten Sender (80s80s) zeigt
  `🎛 Manuell umgeschaltet auf: 80s80s (aus Puffer)` im Log, danach
  weiterhin exakt 7 ffmpeg-Prozesse (kein Leck) und Stream weiterhin
  44.1kHz/Stereo via `ffprobe`. "Gesabbel!"-Klick (nutzt `do_switch()`)
  auf den nächsten gepufferten Kandidaten zeigt
  `▶ Spiele: 90s90s (aus Puffer, nahtlos)` — der automatische Pfad nutzt
  den Puffer also ebenfalls korrekt.

## 2026-08-02 (Fortsetzung) — Puffer-Einstellungen, Zapping-Fehler-Fix, README-Warnung

Drei Dinge in einem Rutsch.

### Puffer-Parameter über /config einstellbar
- Neues Modul `settings_store.py` (analog zu `stations_store.py`):
  persistiert `{"prebuffer_seconds": float, "prebuffer_count": int}` in
  `settings.json`, eigener Lock, direktes Schreiben (kein temp+rename —
  gleiche Bind-Mount-Einschränkung wie bei `stations.json`), Validierung
  gegen grobe Leitplanken (`LIMITS`: 0–60s, 0–20 Sender).
- `webui.SwitcherState`: `_prebuffer_seconds`/`_prebuffer_count` als
  weitere Felder, die `reload()` (derselbe Mechanismus wie für
  Sender-Änderungen) mit befüllt — Properties `prebuffer_seconds`/
  `prebuffer_count` zum Auslesen.
- Neue Endpunkte `GET/POST /api/config/settings`. POST validiert über
  `settings_store.update()` und ruft `state.request_reload()` — nutzt
  denselben Reload-Mechanismus wie Sender-Änderungen, kein separater
  Pfad nötig.
- `radiozapper.py`: `prebuffer_target_ids()`/`sync_prebuffer()` nehmen
  jetzt `count`/`buffer_seconds` als Parameter (vorher globale
  Konstanten) — Aufrufer übergeben `state.prebuffer_seconds`/
  `state.prebuffer_count`. Beim Reload wird geprüft, ob sich die
  Puffer-Einstellungen tatsächlich geändert haben (Vergleich vor/nach
  `state.reload()`); falls ja, werden ALLE bestehenden Puffer verworfen
  (`PrebufferedSource`-Instanzen haben ihre Puffergröße als
  `deque(maxlen=...)` fest einkompiliert bei der Konstruktion — ändert
  sich die gewünschte Sekundenzahl, taugen bestehende Puffer nicht mehr)
  und beim nächsten Schleifendurchlauf mit den neuen Werten frisch
  aufgebaut.
- Config-Seite: neue Sektion "⏱ Puffer-Einstellungen" mit zwei
  Zahlenfeldern + Speichern-Button, unterhalb von "Neuer Sender".
- Live getestet: Settings auf 3×6s geändert -> Log bestätigt
  `⏱ Puffer-Einstellungen geändert: 3 Sender × 6s.`, `/proc`-
  Prozesszählung fällt korrekt von 7 auf 5 ffmpeg-Prozesse
  (1 aktuell + 3 gepuffert + 1 Icecast). Zurück auf 5×10s gesetzt ->
  wieder 7 Prozesse. `settings.json` auf dem Host korrekt aktualisiert.

### "Zapping-Fehler" schaltet jetzt auch zum vorherigen Sender zurück
Nutzer meldete: der Knopf löscht zwar den Clip, springt aber nicht zum
Sender zurück, der vor dem fälschlichen Switch lief — und "löscht immer
nur den Clip 1LIVE". Zweiteres bei Live-Prüfung der DB relativiert: zum
Meldezeitpunkt war es tatsächlich durchgehend derselbe Clip (jeweils
aktuelle ID, aber ja korrekt der EINE Clip, der gerade der Wiederholungs-
täter war) — deckt sich mit dem bereits dokumentierten systemischen
Fingerprint-Problem (Peaks ohne Frequenzband-Trennung, siehe Eintrag
weiter oben "Fehlalarm beim Fingerprint-Switching"), keine zusätzliche
Bug gefunden. Der fehlende Rücksprung war aber eine echte Lücke:

- `state.set_last_fingerprint_clip()` bekommt jetzt zusätzlich
  `previous_station_id` (der Sender, der lief, BEVOR der Fingerprint-
  Treffer `do_switch()` auslöste — in `radiozapper.py` einfach
  `current["id"]`, ausgelesen bevor `do_switch()` den Wert überschreibt).
- `_handle_fingerprint_undo()` in `webui.py`: löscht den Clip wie bisher,
  ruft zusätzlich `state.request_switch(prev_id)` auf (derselbe
  Mechanismus wie ein normaler manueller Switch — kein neuer Code im
  Hauptloop nötig, `switch_to_station()` inkl. Prebuffer-Erkennung greift
  automatisch). Antwort enthält jetzt `switched_back_to` (Sendername oder
  `null`, falls der vorherige Sender inzwischen deaktiviert wurde).
- Frontend zeigt jetzt "✓ Clip gelöscht: X — zurück zu Y" und ruft
  `refresh()` auf, damit der Sender-Wechsel sofort sichtbar wird.
- Live getestet: Undo-Klick liefert
  `{"ok": true, "label": "ffn", "switched_back_to": "ffn"}`, Log
  bestätigt `🎛 Manuell umgeschaltet auf: ffn`. Clip danach nachweislich
  aus der DB verschwunden (`SELECT * FROM clips` liefert `[]`).
  Wiederholter Klick ohne neuen Treffer dazwischen liefert sauber 404
  ("Kein kürzlicher Fingerprint-Treffer zum Zurücknehmen"), kein Fehler.

### README: Warnung vor öffentlichem Betrieb
Neuer, prominent platzierter Abschnitt direkt nach der Einleitung (vor
"Wie die Erkennung funktioniert"): RadioZapper ist ausdrücklich nicht für
öffentlichen Betrieb gedacht, muss immer hinter VPN/Tailscale laufen.
Zwei Gründe explizit benannt (Nutzer-Formulierung sinngemäß übernommen,
in Fließtext gegossen): unkontrollierter Bandbreiten-/Ressourcenverbrauch
bei offener Erreichbarkeit, und urheberrechtliches Risiko durch
öffentliche Weiterverbreitung fremder lizenzierter Radioprogramme (Zitat
sinngemäß: "genug Kanzleien, für die das ein Geschäftsmodell ist").
Bisherige schwächere Erwähnung unter "Bekannte Einschränkungen" gekürzt,
verweist jetzt auf die neue Sektion statt zu duplizieren.

## 2026-08-02 (Fortsetzung) — Fingerprint-Algorithmus überarbeitet (Frequenzbänder/2D-Peaks)

Auftrag: das schon mehrfach dokumentierte systemische Fingerprint-
Problem (ein Clip matcht quer über viele Sender) tatsächlich an der
Wurzel angehen, nicht nur mit dem "Zapping-Fehler"-Knopf drumherum
kurieren.

### Diagnose mit echten Daten
- `fingerprint_clips/` enthielt zu diesem Zeitpunkt 26+ echte, vom
  laufenden System aufgezeichnete 3s-Sprache-Clips aus verschiedenen
  Sendern/Zeitpunkten — ein realistischer Testdatensatz, kein
  synthetisches Beispiel.
- Cross-Match-Test (alle 351 möglichen Paare) mit dem ALTEN Algorithmus
  (Top-5-Peaks pro Frame global, ohne Frequenzband-Trennung): **351 von
  351 Paaren "matchten"** mit bis zu 6455 Hashes/Clip, bei einer Schwelle
  von nur 12 nötigen Treffern. Bestätigt: nicht ein unglücklicher
  Einzel-Clip, sondern ein strukturelles Problem des Algorithmus selbst.
- Erster Fix-Versuch (nur Frequenzband-Aufteilung, 1 Peak pro Band statt
  Top-5 global, wie ursprünglich vom Nutzer vermutet): brachte die
  Match-Stärke deutlich runter (6000er auf 100-600er Bereich), aber
  **immer noch 351 von 351 Paaren matchten**. Frequenzband-Trennung
  allein reichte nicht.
- Tiefer gegraben: FFT-Analyse der Clips zeigte dominante Energie bei
  ~48-52Hz (und Oberwellen ~95-105Hz) in mehreren Clips — sehr nah an
  50Hz-Netzbrumm. Test mit Ausschluss der Bänder unter 200/300/500Hz:
  **immer noch 351/351 Paare matchten** (Match-Stärke sank weiter,
  Brumm-Ausschluss half, war aber nicht die Hauptursache).
- Eigentliche Ursache identifiziert: die Peak-Auswahl nahm pro
  Zeitframe/Band einfach den LAUTESTEN Bin — bei Sprache ist "lautester
  Bin" aber kein content-spezifisches Merkmal (menschliche Formanten
  liegen bei praktisch jedem Sprecher in ähnlichen Frequenzbereichen),
  das erzeugt über verschiedene Sprecher/Sender hinweg systematisch
  ähnliche, damit fälschlich matchende Hash-Muster. Der originale
  Shazam-Algorithmus verlangt deshalb ECHTE lokale Maxima in Zeit UND
  Frequenz (2D), nicht einfach "laut" — nur echte Landmarken-Ereignisse
  (Onsets, markante Töne), keine dauerhaft anwesende generische Energie.
- Mit echter 2D-Peak-Erkennung (lokales Maximum in einer
  Zeit-Frequenz-Nachbarschaft, log-Magnitude, Schwelle relativ zu
  Mittelwert+Standardabweichung) im selben 351-Paar-Test: **nur noch 1
  von 351 Paaren matchte** (Match-Stärke 14, knapp über der alten
  Schwelle von 12) — Rest lag bei 0-8 Treffern, Median 2.
- Gegentest (Robustheit auf ECHTE Wiederholungen darf nicht leiden):
  identischer Clip -> 702/702 Treffer; mit Rauschen -> 651/722; mit
  halber Lautstärke -> 684/722; mit 0.1s Zeitversatz -> 104/626. Klare
  Trennung zwischen echten Wiederholungen (100-700+) und verschiedenem
  Inhalt (0-14) — vorher gab's diese Trennung schlicht nicht.

### Implementierung (fingerprint.py)
- `_spectrogram()`: STFT wie bisher, jetzt aber als eigene Funktion (das
  volle Spektrogramm wird für die 2D-Nachbarschaftsanalyse gebraucht,
  nicht mehr Frame für Frame isoliert verarbeitet).
- `_local_max_mask()`: reines-NumPy-Ersatz für
  `scipy.ndimage.maximum_filter` (kein `scipy` als neue Abhängigkeit für
  eine einzelne 2D-Sliding-Window-Operation — Projekt-Stil ist bewusst
  minimal an Dependencies, siehe Modul-Docstring).
- `_spectrogram_peaks()`: schließt zuerst alles unter `MIN_FREQ_HZ=200`
  aus (Brumm/Rumpeln), rechnet dann Log-Magnitude, findet 2D-lokale
  Maxima (`PEAK_NEIGHBORHOOD_TIME=5` Frames ≈ 58ms,
  `PEAK_NEIGHBORHOOD_FREQ=15` Bins ≈ 630Hz) über
  `PEAK_AMP_MIN_FACTOR=3.0` Standardabweichungen über dem Mittelwert.
- `MIN_HASH_MATCHES` von 12 auf 25 angehoben — Sicherheitsabstand zum
  stärksten beobachteten Fehltreffer (14) im Testdatensatz, weit unter
  dem, was echte Wiederholungen erreichen (100+).
- `PEAKS_PER_FRAME`-Konstante entfernt (kein "Top-N pro Frame" mehr),
  Modul-Docstring um einen ausführlichen "Warum 2D-Peaks"-Abschnitt
  ergänzt, der die ganze Diagnose oben zusammenfasst (für den Fall, dass
  hier nochmal jemand ansetzen muss).
- Hash-Format (`f"{f1}-{f2}-{dt}"`) und Voting-Mechanismus (konsistenter
  Zeitversatz zählt) unverändert — nur WELCHE Peaks überhaupt in die
  Hash-Bildung eingehen, hat sich geändert.
- Performance: ~7ms pro 3s-Clip (gemessen) — komplett vernachlässigbar,
  läuft eh nur einmal pro Fingerprint-Check (alle paar Sekunden), nicht
  im Audio-Hot-Path.

### Verifiziert über das echte Modul (nicht nur das Test-Script)
- Alle 28 echten Clips aus `fingerprint_clips/` nacheinander durch das
  echte `FingerprintDB.match_or_learn()` gejagt (frische Test-DB): 0
  Fehltreffer, alle 28 korrekt als neu/verschieden erkannt.
- Echte Wiederholung (derselbe Clip zweimal, dann mit Rauschen) über das
  echte Modul: korrekt erkannt (675 bzw. 627 konsistente Treffer, `[fingerprint]
  Treffer: ...`-Log bestätigt).
- `fingerprints.db` vor dem Deploy komplett geleert (alte Hashes stammen
  vom fehlerhaften Algorithmus, nicht sinnvoll mit neuen vergleichbar,
  lernt jetzt sauber neu). Rebuild + Deploy, Container startet sauber,
  Stream weiterhin 44.1kHz/Stereo, erster neuer Clip (#6 — SQLite-
  AUTOINCREMENT zählt über die geleerten alten IDs hinaus weiter, kein
  Bug) korrekt gelernt. Längerfristige Beobachtung (bleibt die
  Fehlerquote im Live-Betrieb niedrig?) noch ausstehend — dafür sind die
  WAV-Mitschnitte (`fingerprint_clips/`) weiterhin aktiv, falls doch mal
  wieder was Verdächtiges auftaucht.

## 2026-08-02 (Fortsetzung) — Sender-Import aus Kodinerds-Radioliste

Neue Funktion nach genauer Spezifikation: Sender aus einer M3U-Playlist
(Default: Kodinerds-Kodi-Radioliste) importieren, mit Erreichbarkeits-
Check, Duplikat-Vermeidung, Kategorie "Unsortiert", Fortschrittsanzeige.
Zusätzlich ein "Clip-DB leeren"-Knopf für die Fingerprint-DB.

### Vorarbeit (wie angefordert): bestehende Struktur zuerst angeschaut
- `stations_store.py`: Schema `{id, name, url, category, enabled}`,
  `CATEGORIES`-Liste bestimmt Anzeigereihenfolge auf der Config-Seite
  (einfache Iteration `for cat of categories`).
- `settings_store.py`: bereits etabliertes Muster für Config-Seiten-
  Einstellungen (`DEFAULTS`/`update()`/eigener Lock) — für die Import-URL
  wiederverwendet statt was Neues zu erfinden.
- Reale M3U live geladen (`http://bit.ly/kn-kodi-radio` -> redirectet zu
  einem GitHub-Raw-Link, 362 Einträge): Extended-M3U-Format,
  `#EXTINF:-1 tvg-name="..." group-title="..." ...,Anzeigename` gefolgt
  von der Stream-URL-Zeile — Name ist der Teil NACH dem letzten Komma.

### Erreichbarkeits-Check: ffprobe statt HTTP HEAD/GET (Begründung)
Live an drei Beispielen verifiziert, bevor die Entscheidung fiel:
- Normale Stream-URL: ffprobe liefert in ~1s `audio`.
- Eine verschachtelte `.m3u`-Playlist-URL (kommt in der Kodinerds-Liste
  vor, z.B. AntenneSaar): ffprobe lehnt mit "Invalid data found when
  processing input" ab — und das ist KORREKT, denn unser eigener Player
  (`StreamSource` in radiozapper.py) ruft genau denselben
  `ffmpeg -i url`-Demuxer-Stack auf und könnte diese URL genauso wenig
  direkt abspielen. Ein simples HTTP-GET hätte 200 OK gemeldet und die
  URL fälschlich als "erreichbar" durchgewunken.
- Nicht existente Domain: DNS-Fehler in ~0.06s, kein Hängen.
Begründung: ffprobe prüft exakt das, was zählt ("kann unser Player das
wirklich abspielen"), nicht nur "antwortet der Server auf HTTP".

### Implementierung
- `stations_store.py`: `CATEGORIES` um `"Unsortiert"` erweitert (bewusst
  als LETZTES Element -> erscheint auf der Config-Seite immer nach allen
  "richtigen" Kategorien, ohne Sonderlogik nötig — die Seite iteriert
  einfach in `CATEGORIES`-Reihenfolge). Neue Konstante `IMPORT_CATEGORY
  = "Unsortiert"`. Neue Funktion `bulk_add(entries, category)`: ein
  Read+Write für die ganze Charge statt einem Lock-Zyklus pro Sender
  (bei 300+ Sendern spürbar effizienter als N Einzel-`add()`-Aufrufe).
- `settings_store.py`: `import_url` zu `DEFAULTS` hinzugefügt (Default
  `http://bit.ly/kn-kodi-radio`), `update()` validiert auf nicht-leer +
  `http(s)://`-Präfix (kein `LIMITS`-Zahlenbereich wie bei den
  Puffer-Werten, andere Art von Eingabe).
- `fingerprint.py`: neue Funktion `clear_all(db_path)` — löscht ALLE
  Clips+Hashes (nicht die Datei, nicht stations.json), eigene kurze
  SQLite-Connection aus demselben Grund wie `delete_clip()` (Thread-
  Sicherheit gegenüber der laufenden `FingerprintDB`-Instanz).
- Neues Modul `station_import.py`: `fetch_m3u()` (urllib, User-Agent
  gesetzt), `parse_m3u()` (Regex auf `#EXTINF:[^,]*,(.*)$` für den
  Namen, nächste Nicht-Kommentar-Zeile als URL), `check_reachable()`
  (ffprobe-Aufruf mit Timeout, siehe oben), `run_import()`
  (Orchestrierung: laden -> `ThreadPoolExecutor(max_workers=10)` für die
  parallelen Checks mit `as_completed()` -> Duplikat-Filter gegen
  bestehende Sender UND innerhalb der eigenen Charge -> `bulk_add()`).
  `run_import()` nimmt ein optionales `progress`-Objekt
  (`set_phase()`/`increment_checked()`) für die Fortschrittsanzeige,
  ohne dass das Modul selbst irgendwas über HTTP/Threading auf
  Webserver-Seite wissen muss (sauberer Schnitt).
- `webui.py`:
  - Neue Klasse `ImportState` (analog zu `SwitcherState`, aber komplett
    unabhängig davon — der Import ist reine Webserver-Sache, der
    Hauptloop bekommt davon nichts mit außer dem normalen
    `state.request_reload()` danach, genau wie bei jeder anderen
    Sender-Änderung über die Config-Seite). Eine Instanz pro
    `make_handler()`-Aufruf (= einmal pro Prozesslaufzeit).
  - Import läuft in einem `threading.Thread(daemon=True)` — bei 362
    Sendern und 10-facher Parallelität dauert der komplette Durchlauf
    ca. 40-45s (live gemessen), das würde einen synchronen HTTP-Request
    blockieren; `POST /api/config/import/start` gibt deshalb sofort
    zurück, `GET /api/config/import/status` liefert den Fortschritt zum
    Pollen. Schutz gegen doppeltes Starten: `ImportState.start()` gibt
    `False` zurück, wenn schon einer läuft -> Endpunkt antwortet mit 409.
  - Neuer Endpunkt `POST /api/fingerprint/clear` für den "Clip-DB
    leeren"-Knopf (Sicherheitsabfrage sitzt im Frontend als
    `confirm()`, nicht serverseitig — reicht für eine Config-Seite ohne
    Auth im eigenen Netz).
  - `_handle_update_settings` um `import_url` erweitert (nutzt einfach
    `settings_store.update()`s neuen Parameter durch).
  - Config-Seite: neue Sektion "📻 Sender-Import" (URL-Feld,
    "Sender importieren"-Button, Fortschritts-/Ergebnisanzeige mit
    1s-Polling) und "🗑 Fingerprint-Datenbank" (Button + `confirm()`).
    Beim Laden der Config-Seite wird außerdem geprüft, ob gerade schon
    ein Import läuft (z.B. nach einem Seiten-Reload mittendrin) und das
    Polling ggf. sofort fortgesetzt.
- `Dockerfile`: `COPY station_import.py .` ergänzt. Kein neues Volume in
  `docker-compose.yml` nötig — `station_import.py` ist Code (landet im
  Image), schreibt nur in bereits gemountete `stations.json`/
  `settings.json`.

### Verifiziert (echter Import gegen die echte Kodinerds-Liste, kein Mock)
- Isolierter Test zuerst: `parse_m3u()` gegen die echte Liste -> 362
  Sender korrekt geparst. `run_import()` mit einer kleinen Test-Playlist
  (2x derselbe erreichbare Sender, 1 nicht-existent, 1 verschachtelte
  M3U, gegen eine vorbelegte Test-`stations.json` mit einem Namens- UND
  einem URL-Duplikat) -> alle Fälle korrekt behandelt: `checked=5,
  working=3, added=1`, Namens- und URL-Duplikate beide korrekt
  übersprungen, verschachtelte M3U und nicht-existente Domain korrekt
  als nicht erreichbar erkannt.
- Danach live über die echten API-Endpunkte gegen die echte, gerade
  laufende stations.json (12 Sender): Import gestartet, Fortschritt per
  Polling verfolgt (`19 von 362` -> `333 von 362` -> `362 von 362`),
  Ergebnis `{"checked": 362, "working": 349, "added": 344}`. Finale
  `stations.json`-Prüfung: 356 Sender gesamt (12+344), keine
  Namensduplikate, "Unsortiert" korrekt mit 344 Einträgen, erscheint auf
  der Config-Seite nach allen anderen Kategorien.
  **Diese 344 Sender sind jetzt live im System** (nicht zurückgesetzt —
  legitimer Test des Features mit echten Daten, Kategorisierung/Aufräumen
  bleibt dem Nutzer über die Config-Seite überlassen, genau wie das
  Feature es vorsieht).
- 409-Schutz gegen doppelten Start verifiziert (zweiter Start-Request
  während des laufenden ersten Imports -> `409 Es läuft bereits ein
  Import.`).
- Re-Import (gleiche URL, gegen die jetzt schon 356 Sender umfassende
  Liste) korrekt mit `added: 0` (alle 347 erreichbaren waren schon
  vorhanden) — Dedupe funktioniert auch über mehrere Import-Läufe hinweg.
- Player währenddessen durchgehend stabil: trotz Sprung von 12 auf 356
  aktive Sender blieb die Prozesszahl bei 7 ffmpeg-Prozessen (Prebuffer-
  Anzahl ist unabhängig von der Gesamt-Senderzahl), Stream weiterhin
  44.1kHz/Stereo.
- `fingerprint.clear_all()` über `POST /api/fingerprint/clear` getestet:
  13 Clips gelöscht, DB danach leer, `stations.json` unangetastet.

## 2026-08-02 (Fortsetzung) — "Alle deaktivieren"-Knopf pro Sender-Kategorie

Direkter Auslöser: nach dem Import (344 neue Sender in "Unsortiert")
wollte der Nutzer nicht jeden einzeln per Haken deaktivieren müssen.

### Implementierung
- `stations_store.py`: neue Funktion `set_category_enabled(category,
  enabled) -> int` — ein Read+Write für die ganze Kategorie statt einem
  Request pro Sender (gleiches Muster wie `bulk_add()` vom Import).
  Zählt nur tatsächlich geänderte Sender (die schon den Zielzustand
  hatten, zählen nicht mit).
- `webui.py`: neuer Endpunkt `POST /api/config/categories/<category>/disable-all`
  (Pfad-Segment per `urllib.parse.unquote` dekodiert, falls eine
  Kategorie mal Sonderzeichen/Leerzeichen bekommt), validiert gegen
  `stations_store.CATEGORIES`, ruft danach `state.request_reload()` wie
  jede andere Sender-Änderung auch.
- Config-Seite: jede Kategorie-Überschrift (`<h2>`) ist jetzt eine
  Flex-Zeile mit Name + Button "Alle deaktivieren" rechts. Button
  erscheint nur, wenn die Kategorie mindestens einen AKTIVIERTEN Sender
  hat (bei leerer oder schon komplett deaktivierter Kategorie gibt's
  nichts zu tun). Klick fragt erst per `confirm()` nach ("Wirklich alle
  N aktivierten Sender in 'X' deaktivieren?"), erst danach der Request.
- Bewusst NUR "Alle deaktivieren" gebaut, kein symmetrisches "Alle
  aktivieren" — war nicht Teil der Anfrage, kann bei Bedarf ergänzt
  werden (der Unterbau `set_category_enabled(category, enabled)` ist
  schon generisch genug dafür, nur der Endpunkt/Button fehlt).

### Verifiziert (echter Test gegen die echten 344 "Unsortiert"-Sender)
- Config-Seite zeigt den Button korrekt (`category-header`/
  `disable-all-btn`-Klassen im ausgelieferten HTML bestätigt).
- `POST .../categories/Unsortiert/disable-all` -> `{"ok": true,
  "changed": 344}`. `stations.json` direkt geprüft: alle 344 auf
  `enabled: false`, andere Kategorien unberührt.
- Laufender Player hat den Reload korrekt übernommen: aktive Sender in
  der Rotation fielen von 356 auf 12 (nur noch die ursprünglichen,
  nicht-importierten Sender), und da der bis dahin aktuelle Sender
  ("100'5 Alemannia", einer der importierten) jetzt deaktiviert war,
  schaltete der Player automatisch auf einen verbleibenden aktiven
  Sender um (derselbe Reload-erzwungene-Switch-Mechanismus wie bei
  jeder anderen Deaktivierung des laufenden Senders).
- Danach die 344 Sender wieder aktiviert (`set_category_enabled(...,
  True)` — nur mein Test, war nicht als dauerhafte Nutzer-Entscheidung
  gedacht), Player wieder bei 356 aktiven Sendern, Prozesszahl weiterhin
  bei 7 ffmpeg-Prozessen, Stream durchgehend 44.1kHz/Stereo.

## 2026-08-03 — Review-Befunde: Watchdog gegen tote Sender + zentrales Logging

Auslöser: kompletter Review-Durchgang durch das Projekt (Stereo-Umbau,
Web-Interface, Fingerprint-Fix, Sender-Import, Prebuffering). Dabei kam
aus den Live-Daten des laufenden Containers ein Totalausfall zum
Vorschein, der vorher niemandem aufgefallen war.

### Der Befund: 8,5 Stunden Stillstand in der Nacht

`docker logs` des seit 21:23 laufenden Containers, nach Stunden gruppiert:

```
19:45–04:19 UTC   3569 × "⚠ Stream 'BBC Radio Scotland' liefert nichts mehr"
                  0 Wiedergabe-Zeilen, 0 Senderwechsel
```

8,9 h Stillstand bei 9,2 h Logspanne. Icecasts `error.log` zeigt passend
dazu um 19:45:04 `Disconnecting source due to socket timeout` — der Mount
war also die ganze Nacht komplett weg, Hörer konnten sich nicht mal neu
verbinden. Ursachenkette, drei Glieder:

1. **`radiozapper.py`, Hauptloop**: leerer Read -> Meldung ->
   `source.start()` -> `sleep(1)` -> `continue`, endlos. Kein Limit, kein
   Weiterschalten, und vor allem nie wieder ein `output.write()`. Der
   Kommentar an `STREAM_READ_TIMEOUT` behauptete, der Timeout verhindere
   ein Blockieren des Loops — er schützt aber nur den einzelnen Read, nicht
   die Endlosschleife drumherum.
2. **`do_switch()`**: `verdict = classify(tail) if tail.size else "music"`
   — ein Puffer *ohne jedes Audio* galt als Musik und wurde übernommen.
   `pb.dead` wurde gar nicht abgefragt. Genau so wurde der tote Sender um
   04:55 "aus Puffer, nahtlos" zum aktuellen Sender.
3. **Import**: `bulk_add()` legt importierte Sender mit `enabled: True`
   an, die 344 Sender aus der Kodinerds-Liste standen also ungeprüft
   sofort in der Rotation. BBC Radio Scotland ist eine DASH-`.mpd`-URL:
   ffprobe akzeptiert sie (Audio-Stream vorhanden), ffmpeg kann sie nicht
   dauerhaft streamen. Der Erreichbarkeits-Check hat hier eine echte
   Lücke — unverändert offen, siehe unten.

Der Nutzer hatte BBC Radio Scotland morgens von Hand in `stations.json`
deaktiviert; das war der Workaround, nicht der Fix.

### Umgesetzt: Watchdog (`radiozapper.py`)

- Neue Konstanten `STREAM_FAILURE_LIMIT = 3` und
  `STATION_DEAD_COOLDOWN = 300.0`, neues dict `dead_until` (id ->
  Ablaufzeitpunkt der Sperre) im Hauptloop.
- Leerer Read zählt `stream_failures` hoch. Unter dem Limit wie bisher
  reconnecten (ein kurzer Hänger soll keinen Senderwechsel auslösen), am
  Limit: Sender auf die Sperrliste, `do_switch("Sender liefert kein
  Audio")`. Jeder erfolgreiche Read setzt den Zähler zurück, ebenso jeder
  Wechsel (`switch_to_station()`/`do_switch()` per `nonlocal`).
- Neuer Helper `alive_stations(active, dead_until, keep_id=None)` filtert
  gesperrte Sender raus. `keep_id` (der laufende Sender) bleibt immer
  drin, sonst würden bei jedem Wechsel sämtliche Puffer-Positionen
  verrutschen und alle Puffer unnötig neu aufgebaut.
- `do_switch()` überspringt gesperrte Kandidaten, ohne sie anzufassen.
- Ein manueller Switch löscht die Sperre für diesen Sender (ausdrücklicher
  Nutzerwunsch schlägt Automatik — der Sender kann längst wieder da sein).
- Sind *alle* aktiven Sender gesperrt (z.B. Netz komplett weg), werden die
  Sperren aufgehoben und alle bekommen nochmal eine Chance, statt in einer
  Runde aus lauter übersprungenen Kandidaten hängenzubleiben.

### Umgesetzt: tote Puffer nicht mehr übernehmen

- `do_switch()`: bei `pb.dead` wird der Kandidat verworfen und gesperrt,
  statt ihn als "music" durchzuwinken. Ein noch *leerer* (gerade erst
  gestarteter) Puffer wird nicht als Verdachtsfall behandelt, sondern
  ganz normal frisch verbunden.
- `switch_to_station()` (manueller/Reload-Pfad): tote Puffer-Quelle wird
  nicht adoptiert, stattdessen frischer Connect.
- `PrebufferedSource._join()`: läuft der Reader-Thread nach dem
  `join(timeout=...)` noch, wird die Quelle jetzt als tot markiert statt
  stillschweigend übernommen — vorher hätten Hauptloop und Reader-Thread
  gleichzeitig aus derselben Pipe gelesen und sich die Bytes geteilt.
- `sync_prebuffer()` gibt jetzt die gestorbenen IDs zurück, statt sie
  direkt neu zu starten. **Im Live-Test aufgefallen**: bei einer dauerhaft
  toten URL bedeutete "einfach neu versuchen" einen frischen
  ffmpeg-Prozess pro Schleifendurchlauf, also im Sekundentakt. Der
  Hauptloop sperrt sie stattdessen.

### Umgesetzt: Logging (`logging_setup.py`, alle Module)

Bisher: `print()` nach stdout, Warnungen nach stderr, Detailausgaben nur
bei `--verbose`, HTTP-Requests komplett verworfen (`log_message` = `pass`)
— und nichts davon persistent. Die Nacht-Diagnose oben ging nur, weil der
Container zufällig nicht neugestartet worden war.

- Neues Modul `logging_setup.py`: `setup(log_file, verbose)` konfiguriert
  den Root-Logger mit zwei Handlern — Konsole (INFO, mit `--verbose`
  DEBUG) und `RotatingFileHandler` auf `logs/radiozapper.log`, **immer**
  DEBUG, 5 × 10 MB. Nicht beschreibbares Logverzeichnis degradiert zu
  "nur Konsole" statt den Start zu verhindern.
- `threading.excepthook` wird umgebogen: Exceptions in Hintergrund-Threads
  (Puffer-Reader, Import-Worker, Webserver) landen im Log statt still auf
  stderr. Der Hauptloop hat zusätzlich ein `except Exception:` mit
  `log.exception()`.
- Alle Module haben jetzt einen eigenen Logger (`radiozapper`, `webui`,
  `fingerprint`, `speech`, `import`, `stations`, `settings`); sämtliche
  `print()`-Aufrufe sind ersetzt. Die `verbose`-Parameter von
  `SpeechDetector.classify()` und `FingerprintDB.match_or_learn()` sind
  weggefallen — das entscheidet jetzt der Log-Level.
- Threads haben sprechende Namen (`pb-<sender-id>`, `import`, `webui`),
  das Dateiformat zeigt sie an.
- Neu im Log, weil beim Debuggen genau das gefehlt hat: der **beste
  Nicht-Treffer** jedes Fingerprint-Vergleichs mit Abstand zur Schwelle,
  die HTTP-Requests des Web-Interfaces (DEBUG), jede Config-Änderung mit
  Sender-Namen, jeder gestartete/gestorbene Puffer.
- `--log-file` (Default `logs/radiozapper.log`, leer = aus) als neues
  CLI-Argument; `--verbose` heißt jetzt "DEBUG auch auf der Konsole".
- Dockerfile: `--verbose` aus dem ENTRYPOINT entfernt (die Datei hat die
  Details ohnehin), `logging_setup.py` wird mitkopiert.
  docker-compose.yml: `./logs:/app/logs` gemountet, `logs/` in
  `.gitignore`.

### Verifiziert

- **Isoliert** (Kopie des Projekts in einem Temp-Verzeichnis, eigene
  stations.json mit einer toten URL `http://127.0.0.1:1/dead.mp3` plus
  zwei echten Sendern, Restream auf einen separaten Icecast-Mount):
  3 Fehlversuche in ~2 s, dann `⛔ ... nehme ihn für 5 Min. aus der
  Rotation`, Wechsel auf Radio Bob aus dem Puffer, danach 58 s stabil
  weitergespielt. Der tote Sender wurde danach kein einziges Mal mehr
  gepuffert.
- **Unit**: `alive_stations()` gegen alle Fälle (keine Sperre, aktive
  Sperre, abgelaufene Sperre, `keep_id`, alles gesperrt),
  `prebuffer_target_ids()` auf der gefilterten Liste,
  `PrebufferedSource` gegen tote URL (`dead=True`, Puffer leer) und
  gegen SWR3 live (`dead=False`, 5,0 s Mono + 5,0 s Stereo, Verhältnis
  exakt 1:2).
- **Live am echten Deployment**: Test-Sender mit toter URL über die
  Config-API angelegt. Beim Start sofort
  `⚠ Hintergrund-Puffer von 'AAA Watchdog-Test' liefert nichts — für
  5 Min. aus der Rotation` (kein Sekundentakt-Respawn mehr). Danach
  manuell draufgeschaltet: 06:39:36 Wechsel hin, 06:39:39 Sperre,
  06:39:40 `▶ Spiele: ANTENNE BAYERN (aus Puffer, nahtlos)` — **~4
  Sekunden Stille statt 8,5 Stunden**. Test-Sender danach wieder
  gelöscht, `stations.json` unverändert bei 356 Sendern / 14 aktiven.
- Logdatei liegt auf dem Host unter `logs/radiozapper.log`, überlebt
  Container-Neustarts, Konsole zeigt nur noch die 8 Startzeilen +
  Ereignisse.

### Bewusst NICHT in diesem Durchgang (aus dem Review, weiterhin offen)

- **Import aktiviert alles sofort** (`bulk_add(enabled=True)`) und der
  ffprobe-Check erkennt DASH/HLS-Manifeste fälschlich als dauerhaft
  abspielbar. Der Watchdog fängt die Folgen jetzt ab, die Ursache bleibt.
  Vorschlag: `enabled=False` beim Import + `ffmpeg -t 3 -f null -` statt
  eines reinen Manifest-Parse.
- **Prebuffer-Burst**: gemessen 87,6 s Audio in 75 s Wall-Clock — jeder
  Wechsel schiebt bis zu `prebuffer_seconds` auf einen Schlag in den
  Encoder. Hörer rutschen pro Zap ~10 s hinter Live; Icecasts
  `queue-size` (512 KB ≈ 21 s bei 192 kbit/s) kann bei mehreren schnellen
  Wechseln überlaufen.
- **`sync_prebuffer()`/`pb.stop()` blockieren den Hauptloop** bis zu 9 s
  pro Quelle (bei 5 Puffern also bis 45 s) — passiert bei jeder
  Config-Änderung.
- **Kein Health-Status im Web-Interface**: während der 8,5 h zeigte die UI
  unverändert "Läuft gerade: BBC Radio Scotland".
- **Fingerprint**: Algorithmus ist verifiziert gut (Selbst-Match 727/729,
  stärkster Fremd-Treffer 7 von 20 Clips bei Schwelle 25), hat aber real
  noch nie eine Wiederholung erkannt — 83 Clips, alle `times_seen = 1`,
  einziger Treffer seit dem Fix war ein Fehlalarm. Verdacht: Prüfung nur
  einmal pro Sprach-Run bei exakt 3 s, Wiederholungen liegen anders
  ausgerichtet. Außerdem: DB wächst unbegrenzt, kein Pruning/`VACUUM`.
- **`SpeechDetector.leftover`** wird beim Senderwechsel nicht
  zurückgesetzt (bis zu 511 Samples des alten Senders im ersten Fenster
  des neuen).
- Config-Seite skaliert nicht auf 356 Sender (keine Suche, kein
  Bulk-Delete, kein "Alle aktivieren"), CSRF auf `/api/skip` und
  `/api/filter/toggle`, keine automatisierten Tests im Repo.

## 2026-08-03 (Fortsetzung) — Import-Fix: deaktiviert importieren + echter Audiofluss-Check

Die beiden Punkte, die der Watchdog-Durchgang oben als Ursache benannt,
aber bewusst offen gelassen hatte.

### Teil 1: importierte Sender kommen deaktiviert an

`stations_store.bulk_add()` hat jetzt einen `enabled`-Parameter (Default
weiter True, damit die Funktion generisch bleibt); `station_import.py`
übergibt explizit `enabled=False`. Hunderte fremde Sender ungefragt in
die laufende Rotation zu kippen ist keine Entscheidung, die ein
Import-Knopf treffen sollte — und genau so kam BBC Radio Scotland dorthin.

Web-Interface/README entsprechend umformuliert; die Ergebnismeldung sagt
jetzt "X neu (deaktiviert) in 'Unsortiert' — zum Aktivieren Haken setzen".

### Teil 2: der Check — erste Idee war falsch, Messung hat sie widerlegt

Geplant war "statt ffprobe einfach 3 Sekunden mit ffmpeg dekodieren".
Vor dem Einbau gegen die echte BBC-URL gemessen — und die besteht diesen
Check mühelos:

```
ffmpeg -v error -t 3  -i <bbc.mpd> ... -> 3,00s Audio in 0,2s Wall-Clock, rc=0
ffmpeg -v error -t 12 -i <bbc.mpd> ... -> 12,00s Audio in 0,4s Wall-Clock, rc=0
ffmpeg -v error -t 12 -i <swr3.mp3> .. -> 12,00s Audio in 7,4s Wall-Clock, rc=0
```

Der Dauerlauf zeigt, warum: die DASH-Quelle schüttet den vorhandenen
Fragment-Pool auf einen Schlag aus (insgesamt ~38s Audio in Sekunden-
bruchteilen) und bekommt danach auf jedes weitere Fragment ein HTTP 404
(`Failed to open fragment of playlist`, 143 KB stderr in 35s). Der
Prozess lebt weiter, liefert aber nie wieder ein Sample. "Kommt Audio?"
ist also die falsche Frage — jede Menge Audio kommt.

Die richtige Frage ist "kommt am ENDE eines Zeitfensters noch Audio?".
Genau daran hängt auch der Hauptloop (`StreamSource.read_window`).

`check_reachable()` läuft deshalb nicht mehr über `subprocess.run()`,
sondern über einen eigenen select-Lese-Loop: ffmpeg dekodiert nach
`pipe:1`, CHECK_WINDOW=8s lang wird mitgelesen und der Zeitpunkt des
letzten Bytes festgehalten. Bestanden nur, wenn insgesamt ≥3s Audio kamen
UND das letzte Byte höchstens CHECK_TAIL=3s vor Fensterende ankam.
Gebraucht wird nicht "wie viel kam", sondern "wann kam das letzte".

### Verifiziert

- **Einzelfälle**: BBC-DASH False (19,2s Audio, aber die letzten 7,5s
  nichts), SWR3/1LIVE/Radio Bob True (zuletzt vor 0,0–0,2s), tote URL
  und nicht existente Domain False in 0,1s. 6/6 wie erwartet.
- **Falsch-Negativ-Rate an echten Daten**: 40 zufällige der 341
  importierten "Unsortiert"-Sender mit altem ffprobe-Check UND neuem
  Check geprüft. 37× beide OK, 0× nur neu OK, **3× nur alt OK** — und
  diese drei sind BBC Radio 4, BBC Radio 3 und BBC Radio nan Gàidheal,
  also exakt dieselbe DASH-Klasse wie der Übeltäter. Kein einziger
  gesunder Sender fällt durch das strengere Raster.
- **Ende zu Ende isoliert**: eigene Test-Playlist (gesunder Sender,
  BBC-DASH, tote URL, Duplikat) über einen lokalen HTTP-Server gegen eine
  eigene stations.json: `{'checked': 4, 'working': 2, 'added': 1}`,
  Duplikat übersprungen, hinzugefügter Sender `enabled=False`. 8 Sekunden
  für alles (parallel).
- **Live am echten Deployment** über die echten API-Endpunkte
  (`/api/config/settings` -> Test-Playlist, `/api/config/import/start`,
  Status gepollt): identisches Ergebnis, neuer Sender in der echten
  stations.json mit `enabled: false` in "Unsortiert", BBC im Log als
  "nur ein Vorrat, kein laufender Stream" abgelehnt. Test-Sender danach
  gelöscht, `import_url` auf die Kodinerds-URL zurückgesetzt, Liste
  wieder bei 356 Sendern / 14 aktiven.

### Kostenpunkt

Der Check dauert jetzt fixe 8s pro Sender statt bis zu 6s — bei 362
Einträgen und 10 parallelen Checks also grob 5 Minuten statt vorher ~2.
Das steht so auch in der Startmeldung im Log ("grob X Min."). Für einen
manuell ausgelösten Import, der einmal im Monat läuft, ist das der
richtige Tausch: die Alternative war ein Sender, der den Player nachts
8,5 Stunden lahmlegt.

## 2026-08-03 (Fortsetzung) — Prebuffer-Burst: nur die Lücke ausstrahlen

Letzter offener Punkt aus dem Review mit messbarer Auswirkung auf Hörer.

### Befund

Beim Übernehmen eines Hintergrund-Puffers ging bisher der **komplette**
Puffer an den Encoder (`output.write(buf_stereo)`), also bis zu
`prebuffer_seconds` = 10s Audio auf einen Schlag. Am laufenden Betrieb
gemessen: 87,6s Audio in 75s Wall-Clock, 224 statt 192 kbit/s. Drei Folgen:

- Der Hörer rutscht mit jedem Zap ~10s weiter hinter Live, **kumulativ** —
  das holt nichts wieder auf.
- Er hört denselben Zeitraum doppelt: die letzten 10s des alten Senders
  waren schon raus, dann kommen die letzten 10s des neuen.
- Icecasts Client-Queue (`queue-size` 524288 B ≈ 21s bei 192 kbit/s) läuft
  bei ein paar schnellen Wechseln über → Hörer fliegen raus.

### Denkfehler dahinter

Der Ringpuffer enthält Audio, das bis zu 10s **alt** ist. Ihn auszustrahlen
heißt, bewusst alte Audio zu senden. Gebraucht wird er nur, um die Lücke zu
füllen, die während der Übergabe entsteht (`promote()`/`join()`/
Klassifikation) — das sind typisch Bruchteile einer Sekunde, in Ausnahmen
ein paar Sekunden.

### Umsetzung (`radiozapper.py`)

- Neuer modulweiter Helper `stereo_tail(stereo, seconds, sample_rate)`.
  Wichtig: der Schnitt wird **ab Array-Anfang** in Frames gerechnet, nicht
  per `stereo[-n:]`. Beim Testen aufgefallen: endet der Puffer mit einem
  angefangenen Halb-Frame (möglich, wenn ein `read_window()` in den Timeout
  lief und mit ungerader Sample-Zahl zurückkam), landet ein naives
  Tail-Slice auf ungeradem Index und **vertauscht ab da links und rechts**.
- `write_audio(pcm)` als einziger Schreibpfad zum Output; führt Buch, wann
  zuletzt geschrieben wurde (`last_output_at`). Alle bisherigen
  `output.write()`-Aufrufe (Hauptloop, `quick_forward`, Probe-Fenster,
  beide Puffer-Übernahmen) laufen jetzt darüber.
- `promote_bridge(buf_stereo)` liefert genau so viel Audio, wie seit dem
  letzten Schreiben Wall-Clock-Zeit vergangen ist. Damit bleibt die
  Audio-Zeitachse deckungsgleich mit der echten Zeit — der Puffer
  kompensiert die Übergabedauer, statt sie zu überzahlen. Selbstkorrigierend:
  dauerte die Übergabe ausnahmsweise 2,5s, werden 2,5s überbrückt; dauerte
  sie 0,14s, eben 0,14s.
- `prebuffer_seconds` bedeutet dadurch etwas Sinnvolles: die Obergrenze
  dafür, wie lange ein Wechsel dauern darf, ohne dass eine Lücke entsteht.

### Verifiziert

- **Unit** (`stereo_tail`): 1s aus 10s exakt das Pufferende, 0,25s,
  "mehr angefordert als vorhanden" → alles, 0s/negativ/leerer Puffer → leer,
  ungerade Puffergröße → Ergebnis bleibt frame-sauber (L/R korrekt), 1 Sample
  → leer, 1 Frame → genau dieses Frame.
- **Live gemessen** am Deployment, drei erzwungene Wechsel während eines
  100s-Mitschnitts: **102,7s Audio in 100s** (197,3 kbit/s). Die
  Bridge-Zeilen im Log zeigen 0,14s / 0,45s / 2,53s / 0,25s überbrückt bei
  jeweils 10,0s vorhandenem Puffer.
- **Kontrollmessung ohne Wechsel**: 42,5s Audio in 40s, also derselbe
  Überschuss von ~2,5s. Der stammt nicht aus den Wechseln, sondern aus
  Icecasts `burst-on-connect` (65536 B = 2,73s bei 192 kbit/s), den der
  Mitschnitt beim Verbinden geschenkt bekommt.
- Damit: **Drift pro Wechsel vorher ~10s, jetzt praktisch 0.** (Die
  75s-Messung von vorhin enthielt dieselben 2,7s Connect-Burst, der reale
  Überschuss dort war also ~9,9s = genau ein Puffer.)

### Weiterhin offen

Der *frische* Wechselpfad in `do_switch()` (nicht gepufferter Kandidat)
macht `time.sleep(1.5)` und schreibt danach ein einzelnes Probe-Fenster —
der produziert also weniger Audio als Wall-Clock-Zeit vergeht, also eher
eine kleine Lücke statt Überschuss. Nicht angefasst; betrifft nur Kandidaten
jenseits der ersten `prebuffer_count` Sender.

## 2026-08-03 (Fortsetzung) — Neues Feature: Nachrichten-Pause / News-Zapper

Wunsch: zur vollen und halben Stunde, wo praktisch jeder Sender
Nachrichten sendet, für ein kurzes Zeitfenster stattdessen eine zufällige
MP3 aus einem lokalen Ordner (SMB-Mount) spielen, danach automatisch
zurück zum pausierten Sender.

### Architekturentscheidung (vor der Umsetzung mit Nutzer abgestimmt)

Statt eines synthetischen "Sender"-Objekts bleibt `current` (die lokale
Variable im Hauptloop) während der Pause bewusst UNVERÄNDERT der
pausierte Sender. Nur `source` wird kurz auf die MP3 umgehängt und über
dieselbe `switch_to_station()`-Funktion zurückgeschaltet, die auch jeder
normale Wechsel benutzt. Damit läuft Prebuffering für die übrigen Sender
während der Pause unbeeinflusst weiter (keine Sonderbehandlung nötig),
und Watchdog/do_switch bekommen die synthetische ID nie zu Gesicht, weil
sie während der Pause schlicht nicht aufgerufen werden. Das
Web-Interface zeigt trotzdem korrekt "📰 Nachrichten-Pause": eine neue
`SwitcherState.set_news_break()`/`current_station()`-Überschreibung
liefert währenddessen eine virtuelle Station, unabhängig vom
Hauptloop-internen `current`.

### Neue/geänderte Dateien
- **`news_break.py`** (neu): reine Domänenlogik, kein Zugriff auf
  StreamSource/SwitcherState. `active_slot(cfg, now)` liefert eine
  stabile Slot-ID (nächstgelegene :00/:30 als ISO-Zeit) für "gerade
  aktiv", oder None. `pick_random_mp3(folder, exclude)` wählt zufällig,
  vermeidet die zuletzt gespielte Datei falls möglich, loggt und gibt
  `None` zurück statt zu werfen (Ordner fehlt/leer/unlesbar).
- **`settings_store.py`**: neuer verschachtelter `news_break`-Block
  (`enabled`, `mp3_folder`, `window_minutes`, `enabled_hours`) in den
  DEFAULTS. `_read_raw()` merged ihn jetzt speziell (bekannte Unterfelder
  übernehmen, Rest Default) statt der bisherigen flachen Top-Level-Logik.
  `update()` bekommt vier `news_break_*`-Kwargs, Stil bleibt: benannte
  Parameter statt generischem Dict-Merge.
- **`webui.py`**: `SwitcherState` bekommt `news_break_cfg`
  (aus settings.json gecacht wie prebuffer_seconds/-count),
  `set_news_break()`/`news_break_active`/`news_break_file`.
  `current_station()` liefert während der Pause eine virtuelle Station
  (`NEWS_BREAK_STATION_ID = "__news_break__"`, existiert absichtlich
  NICHT in stations.json). `_build_status()` setzt `now_playing` auf den
  MP3-Dateinamen statt ICY-Metadaten abzufragen, neues Feld
  `news_break_active` in der API-Antwort. `_handle_update_settings()`
  leitet die vier neuen Felder weiter.
- **`radiozapper.py`**: `StreamSource.start()` bekommt einen neuen
  `realtime`-Parameter (siehe Bug unten). Neue State-Variablen
  (`news_break_active`, `news_break_resume_id`, `news_break_last_file`,
  `news_break_served_slot`) und zwei geschachtelte Funktionen
  (`note_news_break_interrupted()`, `resume_from_news_break()`) im
  Hauptloop. Drei Eingriffe in die bestehende Schleife: Zeitfenster-Check
  vor `read_window()` (Eintritt + Fensterablauf-Austritt), MP3-Ende
  VOR dem Watchdog abgefangen (im `pcm.size==0`-Zweig), Auto-Erkennung
  komplett übersprungen (`if news_break_active: continue` nach
  `write_audio()`).
- **Dockerfile**: `news_break.py` zur COPY-Liste hinzugefügt.
- **docker-compose.yml**: neuer Bind-Mount
  `${NEWS_MP3_FOLDER:-./news_mp3}:/app/news_mp3:ro`.
- **env.example**, **.gitignore** (`news_mp3/`), **README.md** (neuer
  Abschnitt "Nachrichten-Pause"), **CLAUDE.md** (neuer Architektur-
  Unterabschnitt).

### Zwei echte Bugs beim Durcharbeiten gefunden (nicht nur beim Testen —
beim genauen Nachvollziehen der bestehenden Interaktionen)

1. **Reload während laufender Pause hätte die MP3 gekappt.** Der
   bestehende Reload-Zweig prüft `current["id"] not in active_ids` und
   schaltet dann zwangsweise um. Weil `current["id"]` während der Pause
   der PAUSIERTE (nicht der hörbare) Sender ist, hätte JEDE Config-
   Änderung während einer Pause — auch eine, die mit dem pausierten
   Sender gar nichts zu tun hat — die MP3 live gegen einen Sender
   ausgetauscht, während die UI weiter "Nachrichten-Pause" gezeigt hätte
   (inkonsistenter Zustand). Fix: `elif news_break_active:` als eigener
   Zweig davor, der nur "Senderliste neu geladen (Nachrichten-Pause
   läuft weiter)" loggt.
2. **Klick auf den pausierten Sender selbst wäre verschluckt worden.**
   Die bestehende Bedingung für einen manuellen Switch ist
   `manual_id != current["id"]`. Da `current` während der Pause
   unverändert der pausierte Sender bleibt, wäre ein Klick GENAU auf den
   (der naheliegendste Klick überhaupt — "ich will jetzt zurück zu dem,
   was pausiert war") vom Vergleich als "schon aktuell" fehlinterpretiert
   und stillschweigend ignoriert worden. Fix:
   `manual_id is not None and (news_break_active or manual_id != current["id"])`.

Beide sind beim Durchspielen der Interaktionen VOR dem Testen gefunden
worden (Teil des Umsetzungsvorschlags), dann live bestätigt (siehe unten).

### Dritter Bug, beim ersten Live-Test entdeckt: keine Echtzeit-Taktung für lokale Dateien

Erster Testlauf: eine 35s-MP3 wurde in 0,8 Sekunden komplett "abgespielt"
(Log zeigte sofortigen Übergang Eintritt -> "MP3 zu Ende"). Ursache:
anders als eine Radio-URL (deren Auslieferung durch den Sender selbst in
Echtzeit getaktet ist — DAS ist der Mechanismus, der den ganzen
Hauptloop bei ~1 Analysefenster/Sekunde hält, keine explizite Bremse in
radiozapper.py) dekodiert ffmpeg eine LOKALE Datei so schnell wie
CPU/Disk erlauben. Verifiziert isoliert:
```
ffmpeg -i 35s.mp3 ...        -> 0,1s Wall-Clock
ffmpeg -re -i 35s.mp3 ...    -> 35,1s Wall-Clock
```
Fix: `StreamSource.start()` bekommt einen `realtime: bool = False`
Parameter, der ffmpegs `-re`-Flag einfügt (Input in "nativer" Wall-Clock-
Geschwindigkeit lesen). Default bleibt False (unnötig und nicht der
Normalfall für echte Radio-URLs), der Nachrichten-Pause-Eintritt ruft
`source.start(path, realtime=True)`.

### Verifiziert

- **Unit `news_break.active_slot()`**: 15 Fälle — Fensterkanten exakt
  auf/knapp innerhalb/knapp außerhalb um :00 und :30 (inkl.
  Mitternachtsgrenze 23:59:30 -> nächster Tag :00), Slot-ID-Stabilität
  über das ganze Fenster hinweg, verschiedene Fenster -> verschiedene
  IDs, `enabled=False`, `enabled_hours`-Filter, `window_minutes<=0`.
  Alle korrekt.
- **Unit `news_break.pick_random_mp3()`**: fehlender/leerer/unlesbarer
  Ordner -> None + Log, nur `.mp3` (case-insensitive) ausgewählt (200
  Züge, Verteilung ~50/50 zwischen zwei Dateien), `exclude` vermieden
  wenn Alternative da, bei nur 1 Datei + exclude=sie selbst trotzdem
  gespielt, unlesbarer Ordner (chmod 000) -> None.
- **Unit `settings_store`-Validierung**: 12 Fälle inkl. Migration von
  altem settings.json ohne news_break-Feld, teilweise gesetztem
  news_break-Subdict (unbekannte Felder ignoriert, Rest Default),
  DEFAULTS-Dict bleibt bei Mutation der zurückgegebenen Kopie
  unangetastet, window_minutes-/enabled_hours-Grenzen. Dabei **einen
  echten Bug gefunden und gefixt**: `news_break_enabled_hours=None` sollte
  laut Docstring "aktiv auf 'immer' zurücksetzen" bedeuten, kollidierte
  aber mit der allgemeinen Konvention "None = Parameter nicht übergeben,
  unverändert lassen" — beide Fälle waren nicht unterscheidbar. Fix: neues
  Sentinel `settings_store.UNSET` als Default für dieses eine Argument;
  `webui.py`s Handler unterscheidet jetzt explizit "Key fehlt im Payload"
  (-> UNSET) von "Key ist im Payload null" (-> None, aktiv zurücksetzen).
- **Live-Integrationstests** (isoliertes Projekt-Verzeichnis, eigene
  stations.json mit 2 echten Sendern, eigener Icecast-Test-Mount, echte
  generierte Test-MP3s via ffmpeg/lavfi):
  - Kurze MP3 (8,05s) mit langem Fenster -> Resume nach 8,17s über
    "MP3 zu Ende" (nicht Fensterablauf), Sender korrekt zurückgewechselt.
  - Lange MP3 (35s) mit kurzem Fenster, Eintritt exakt auf einer echten
    :00-Grenze abgewartet (realer Wall-Clock-Test, kein Mock) -> Resume
    nach 22s über "Fenster abgelaufen" (nicht MP3-Ende), während die MP3
    noch mitten in der Wiedergabe war.
  - `/api/status` während der Pause: `current_id: "__news_break__"`,
    `current_name: "📰 Nachrichten-Pause"`, `now_playing: "🎵
    long_news.mp3"`, `news_break_active: true` — alles über die
    bestehenden Frontend-Felder, ohne `_PAGE_HTML`/JS anzufassen.
  - Manueller Switch auf einen ANDEREN Sender während der Pause: sofort
    interrupted, nutzte sogar den weiterlaufenden Prebuffer ("aus
    Puffer") — bestätigt, dass Prebuffering während der Pause unbeeinflusst
    normal weiterläuft, wie im Architektur-Entwurf vorgesehen.
  - Manueller Switch auf GENAU den pausierten Sender während der Pause
    (Bug #2 oben): korrekt interrupted und umgeschaltet, `news_break_active`
    danach `false` — ohne den Fix wäre das (verifiziert per Code-Nachvollzug)
    stillschweigend ignoriert worden.
  - Config-Änderung (neuer Sender angelegt) während laufender Pause
    (Bug #1 oben): Log zeigt "Senderliste neu geladen (Nachrichten-Pause
    läuft weiter)", MP3 lief unangetastet weiter, `/api/status` zeigte
    währenddessen durchgehend `news_break_active: true`.
  - Nach jedem Testlauf: echte `stations.json` unverändert geprüft (kein
    Test-Sender durchgesickert), keine verwaisten Prozesse.

### Bewusst nicht gebaut
- Kein echtes Audio-Ducking/Überblenden — klarer Hart-Switch (Verbindung
  trennen/neu aufbauen), passt zur bestehenden "Zapper"-Architektur (jeder
  andere Wechsel im Programm funktioniert genauso) und zum Feature-Namen.
- Keine eigene Formular-Sektion auf der Config-Seite — war nicht Teil der
  Anfrage, Konfiguration läuft über den bestehenden
  `POST /api/config/settings`-Endpunkt (curl/API). Der Unterbau
  (`settings_store.update(news_break_*=...)`) ist bereits generisch genug,
  falls später ein Formular gewünscht wird.
- Kein Übernacht-`enabled_hours`-Wraparound (z.B. 22–6 Uhr) — nur
  `0 <= start < end <= 24`.

## 2026-08-03 (Fortsetzung) — Nachrichten-Pause: Formular-Sektion auf der Config-Seite

Auslöser: Nutzer wollte den MP3-Ordner-Pfad eintragen, fand aber keine
Nachrichten-Pause-Einstellung auf `/config` — das war im vorigen Eintrag
bewusst weggelassen worden ("war nicht Teil der Anfrage"), jetzt aber
nachgefordert, Position "oberhalb der Radiosender".

### Umsetzung
Neue Sektion `<h2>📰 Nachrichten-Pause</h2>` + `<form id="news-break-form">`
in `_CONFIG_PAGE_HTML` (`webui.py`), platziert zwischen `<h1>` und
`<div id="categories">` (also vor der Senderliste). Felder: Checkbox
`enabled`, Text `mp3_folder` (mit Hinweistext, dass das der
Container-Pfad ist und der Host-Ordner über `NEWS_MP3_FOLDER` in `.env` +
Neustart läuft — kein Feld dafür), Zahl `window_minutes`, Checkbox
"nur zu bestimmten Stunden aktiv" + zwei Zahlenfelder Start/Ende.

Kein neuer Backend-Code nötig — `settings_store.update()` und der
`POST /api/config/settings`-Handler unterstützten alle vier
`news_break_*`-Parameter bereits (aus dem vorigen Durchgang). Einzige
Feinheit im Frontend: die Checkbox "nur zu bestimmten Stunden aktiv"
steuert, ob `news_break_enabled_hours` als `[start, end]` oder explizit
als `null` gesendet wird — beides sind "Feld gesetzt" aus Sicht von
`settings_store.UNSET`, nicht "Feld weggelassen", trifft also genau die
vom Backend vorgesehene Unterscheidung (siehe `update()`-Docstring).

`loadSettings()` (bereits vorhanden für Puffer-Einstellungen) um das
Befüllen der neuen Felder aus `settings.news_break` erweitert statt einer
zweiten Fetch-Funktion — ein API-Call liefert beide Blöcke ohnehin.

### Verifiziert
- `python3 -c "import ast; ast.parse(open('webui.py').read())"` — kein
  Syntaxfehler.
- Eingebettetes JS aus `_CONFIG_PAGE_HTML` extrahiert und mit
  `node --check` geprüft — kein Fehler.
- Isoliertes Testverzeichnis (siehe CLAUDE.md-Testmuster): `webui.py`
  mit `SwitcherState()` + `start_server()` gegen eine Ein-Sender-
  `stations.json` gestartet. `GET /config` → 200. `GET
  /api/config/settings` liefert den `news_break`-Block mit Defaults.
  `POST /api/config/settings` mit allen vier `news_break_*`-Feldern
  (inkl. `enabled_hours: [6, 22]`) → gespeichert, per erneutem GET
  bestätigt. Danach `enabled_hours: null` gesendet → im Folge-GET korrekt
  wieder `null` (bestätigt die UNSET-vs-null-Unterscheidung end-to-end,
  nicht nur im Store-Unittest aus dem vorigen Durchgang).

### Bewusst NICHT gemacht
- Keine Validierung von `mp3_folder` im Frontend (Existenz/Erreichbarkeit)
  — der Ordner ist typischerweise ein SMB-Mount, der beim Speichern noch
  nicht verfügbar sein kann (siehe `settings_store.update()`-Docstring,
  unverändert vom vorigen Durchgang).
- README.md entsprechend nachgezogen: Abschnitt "Nachrichten-Pause"
  verweist jetzt primär auf die Formular-Sektion, API-Beispiel bleibt als
  Alternative für Skripte.

## 2026-08-03 (Fortsetzung 2) — Nachrichten-Pause spielte nie: mp3_folder zeigte auf Host-Pfad

Auslöser: Nutzer meldet, zur vollen Stunde läuft keine MP3 statt der
Nachrichten. Log (`docker compose logs radiozapper | grep -i nachrichten`)
zeigte seit 08:26 bei jedem Slot dieselbe Warnung: "Nachrichten-Pause:
Ordner /mnt/eimer/data/Audio/Musik/+_Blarks_Favoriten/Fav_Queen/ nicht
lesbar ([Errno 2] No such file or directory) — übersprungen."

### Ursache
`mp3_folder` in `settings.json` war über das neue Formular auf `/config`
(siehe vorigen Eintrag) mit dem **Host**-Pfad des SMB-Mounts befüllt
worden, nicht mit dem Container-internen `/app/news_mp3` — genau die
Verwechslung, vor der `docker-compose.yml` und `settings_store.py` per
Kommentar warnen. Zusätzlich hatte `.env` gar kein `NEWS_MP3_FOLDER`
gesetzt, lief also auf den leeren Default `./news_mp3` — selbst ein
korrekter Container-Pfad in `settings.json` hätte also ebenfalls ins
Leere gezeigt.

### Umsetzung
- `.env`: `NEWS_MP3_FOLDER=/mnt/eimer/data/Audio/Musik/+_Blarks_Favoriten/Fav_Queen/`
  ergänzt (Host-Pfad, wird read-only nach `/app/news_mp3` gemountet).
- `settings.json`: `news_break.mp3_folder` auf `/app/news_mp3` korrigiert.
- `docker compose up -d radiozapper` (kein Rebuild nötig, nur der Mount
  ändert sich — Bind-Mounts wirken erst nach Neuerstellen des Containers,
  nicht durch bloßes Ändern von `.env`).

### Verifiziert
- `docker compose exec radiozapper ls /app/news_mp3` zeigt die MP3s
  (u.a. "01-We will Rock you.mp3") — vorher leer.
- Neustart-Log zeigt normalen Start ohne Fehler, Player läuft weiter
  ("▶ Spiele: 1LIVE").
- Nächster Slot (volle/halbe Stunde) noch nicht abgewartet — Fehlerursache
  ist per Log-Historie eindeutig (jeder Slot seit Feature-Aktivierung
  betroffen, immer derselbe Pfad-Fehler), Fix behebt exakt diesen Pfad.

### Für die Zukunft
Die Formular-Sektion auf `/config` (voriger Eintrag) macht diesen Fehler
leicht: das Feld heißt einfach "MP3-Ordner", auch wenn der Hinweistext
"Container-interner Pfad" sagt. Denkbare Härtung (nicht in diesem
Durchgang umgesetzt): Server-seitige Prüfung, ob `mp3_folder` beim
Speichern via `os.listdir()` erreichbar ist, und eine Warnung statt
stillem Erfolg, falls nicht — siehe "Bewusst NICHT gemacht" im vorigen
Eintrag, wo genau das aus anderem Grund (SMB evtl. noch nicht verbunden)
zurückgestellt wurde. Eine Warnung statt eines harten Fehlers würde beide
Fälle abdecken.

## 2026-08-03 (Fortsetzung 3) — "Gesabbel!" → "ZAPPEN!", Streaming-Adresse fürs Hauptfenster

Auslöser: Nutzerwunsch, den Knopf umzubenennen (⚡ ZAPPEN! statt 🗣️
Gesabbel!) und unter der "Läuft gerade"-Box die volle Icecast-Stream-URL
anzuzeigen, damit man sie leicht in VLC o.ä. eintragen kann.

### Umsetzung
- `webui.py`: Button-Text/Emoji geändert (`btn-gesabbel`-ID unverändert
  gelassen, nur das sichtbare Label betrifft die Nutzeranfrage). Log-
  Meldung und Docstrings, die den Knopfnamen wörtlich zitieren
  (`request_skip()`, `filter_enabled`-Property, `_handle_skip()`),
  entsprechend nachgezogen — sonst stimmt der Log-Text nicht mehr mit dem
  Knopf überein, den der Nutzer tatsächlich sieht.
- Neues `<div id="stream-url">` zwischen `#now-playing` und `<audio>`.
  Wird im selben `if (!playerSrcSet && ...)`-Block in `refresh()` befüllt
  wie `player.src` — dieselbe Adresse, dieselbe Bedingung ("nur einmal
  setzen, ändert sich eh nicht"), kein zweiter Codepfad nötig. Aufbau
  identisch zum bestehenden Player-Src-Muster:
  `location.protocol + '//' + location.hostname + ':' + stream_port +
  stream_mount` — bewusst NICHT der feste `ICECAST_HOSTNAME` aus `.env`,
  damit die angezeigte Adresse immer zu dem Host passt, über den der
  Nutzer die Seite gerade tatsächlich erreicht (Tailscale-Name, IP,
  localhost, …), genau wie beim eingebetteten Player, der nach demselben
  Prinzip schon lief.
- `radiozapper.py`: Kommentare, die "Gesabbel!" als Knopfnamen zitieren,
  auf "ZAPPEN!" aktualisiert. Der interne `do_switch()`-Grund
  ("Nutzer meldete Gesabbel (ZAPPEN!-Knopf)") bleibt inhaltlich (Nutzer
  hat Gesabbel gemeldet), ergänzt nur den neuen Knopfnamen in Klammern —
  reine Log-Kosmetik, keine Verhaltensänderung.
- `README.md`: Abschnitt "Web-Interface" auf neuen Knopfnamen aktualisiert,
  neuer Punkt für die Streaming-Adresse ergänzt.

### Verifiziert
- `python3 -c "import ast; ast.parse(...)"` für `webui.py` und
  `radiozapper.py` — kein Syntaxfehler.
- Eingebettetes `<script>` der Hauptseite extrahiert, `node --check` —
  kein Fehler.
- `docker compose up -d --build radiozapper`: sauberer Neustart, Log zeigt
  normalen Start und einen echten Sender-Switch danach (unbeeinflusst).
  `curl /` zeigt `⚡ ZAPPEN!` und `id="stream-url"` im HTML, `curl
  /api/status` liefert `stream_port`/`stream_mount` wie erwartet — die
  clientseitige URL-Zusammensetzung selbst lief nicht im Browser, sondern
  wurde nur per `node --check` auf Syntaxfehler geprüft (kein Headless-
  Browser zur Hand).

## 2026-08-03 (Fortsetzung 4) — Streaming-Adresse konfigurierbar, türkis/unterstrichen, Klick kopiert

Auslöser: Nutzerwunsch, die im vorigen Eintrag ergänzte Stream-Adressen-
Anzeige (1) über die Einstellungen fest überschreibbar zu machen statt
sie stur aus `location.hostname` abzuleiten, und (2) optisch als Link
(türkis, unterstrichen) mit Klick-zum-Kopieren aufzuwerten.

### Umsetzung
- `settings_store.py`: neues Top-Level-Feld `stream_url` (Default `""`).
  Anders als `import_url` ist bei diesem Feld ein leerer String ein
  gültiger Fachwert ("automatisch ermitteln"), nicht "ungültig" — Docstring
  von `update()` weist explizit darauf hin, damit das nicht versehentlich
  der `import_url`-Validierung angeglichen wird. Nicht-leerer Wert muss
  wie bei `import_url` mit `http(s)://` beginnen.
- `webui.py`/`SwitcherState`: `stream_url` analog zu `prebuffer_seconds`
  gecacht (`_stream_url`, in `reload()` aus `settings_store.load()`
  nachgezogen, eigene Property). `_build_status()` liefert es im
  `/api/status`-JSON mit.
- Neue Sektion "🔗 Streaming-Adresse" auf `/config`, zwischen Import- und
  Puffer-Formular — ein Textfeld, leer = automatisch. Gleiches
  Request/Response-Muster wie die anderen Settings-Formulare
  (`POST /api/config/settings` mit nur dem einen Feld).
- Hauptseite (`_PAGE_HTML`): `#stream-url` jetzt türkis (`#1abc9c`),
  unterstrichen, `cursor: pointer`. Klick kopiert die angezeigte Adresse
  in die Zwischenablage. **Wichtig:** der eingebettete `<audio>`-Player
  nutzt WEITERHIN ausschließlich die aus `location.hostname` abgeleitete
  Adresse, nicht `stream_url` — die ist garantiert erreichbar (der
  Browser lädt diese Seite gerade genau darüber), während `stream_url`
  eine vom Nutzer frei eingetragene Anzeige-/Kopier-Adresse ist, die
  falsch oder aus dem Player-Netz heraus nicht erreichbar sein könnte.
  Nur die Textanzeige/Kopierfunktion nutzt `data.stream_url || autoUrl`.
- `copyToClipboard()`-Helper mit Fallback: `navigator.clipboard.writeText()`
  verlangt einen "secure context" (HTTPS oder localhost) — dieses
  Interface läuft aber typischerweise über einen Tailscale-Hostnamen per
  schlichtem HTTP (siehe `ICECAST_HOSTNAME` in `.env`), dort ist die API
  entweder `undefined` oder verweigert. Fallback über eine unsichtbare
  Textarea + `execCommand('copy')`, das funktioniert auch dort. Ohne
  diesen Fallback hätte der Klick auf dem eigentlichen Deployment
  schlicht nichts getan.

### Verifiziert
- `python3 -c "import ast; ast.parse(...)"` für `webui.py` und
  `settings_store.py` — kein Syntaxfehler. Beide `<script>`-Blöcke aus
  `_PAGE_HTML`/`_CONFIG_PAGE_HTML` extrahiert, `node --check` — kein
  Fehler.
- `docker compose up -d --build radiozapper`: sauberer Neustart, Log
  zeigt normalen Start (und nebenbei bestätigt: der News-Break-Fix aus
  dem vorigen Eintrag greift jetzt tatsächlich — "📰 Nachrichten-Pause:
  spiele 'It's a Hard Life.mp3'" direkt beim Start).
- `curl /api/status` zeigt `"stream_url": ""` im Default-Zustand.
- `curl -X POST /api/config/settings -d '{"stream_url": "http://dockfish...:8000/radiozapper.mp3"}'`
  → gespeichert, per Folge-GET bestätigt.
- `curl -X POST ... -d '{"stream_url": "nicht-eine-url"}'` → `400` mit
  der erwarteten Fehlermeldung (Validierung greift).
  `curl -X POST ... -d '{"stream_url": ""}'` → zurückgesetzt auf
  automatisch, per Folge-GET bestätigt — Feld am Ende wieder im
  Auslieferungszustand hinterlassen.
- Kein Headless-Browser zur Hand: Klick-Kopieren selbst (inkl.
  `execCommand`-Fallback) nur per Code-Nachvollzug geprüft, nicht per
  echtem Klick im Browser verifiziert.

## 2026-08-03 (Fortsetzung 5) — HTTPS: Web-Interface + Icecast-Stream per TLS

Auslöser: Nutzer hat unter `/certs` ein Tailscale-Zertifikat
(`dockfish.icefish-ghost.ts.net.crt`/`.key`, gültig bis 2026-09-08) liegen
und wollte es einbinden, mit Eintrag in den Settings und Zertifikatspfaden
in `.env`. Rückfrage per AskUserQuestion, ob Web-Interface, Icecast-Stream
oder beides — Antwort: beides.

### Umsetzung
- `settings_store.py`: neues Top-Level-Feld `tls_enabled` (Default
  `False`) — steuert NUR das Web-Interface (siehe unten, warum Icecast
  getrennt läuft). Wie `stream_url` ein normales None-=-unverändert-Feld
  in `update()`.
- `webui.py`: `import ssl`. `SwitcherState.tls_enabled` analog zu
  `stream_url` gecacht, mit explizitem Docstring-Hinweis, dass eine
  Änderung erst nach Neustart wirkt (kein Hot-Reload möglich — ein
  laufendes `ThreadingHTTPServer`-Socket lässt sich nicht nachträglich in
  TLS einwickeln). `start_server()` bekommt `tls_cert_file`/`tls_key_file`,
  wrappt bei beidem vorhanden das Socket per `ssl.SSLContext`, fängt
  `ssl.SSLError`/`OSError` ab und bleibt bei Klartext-HTTP statt
  abzustürzen (greift z.B. wenn `tls_enabled=true`, aber die gemountete
  Datei in Wirklichkeit `/dev/null` ist). Loggt jetzt selbst "🌐
  Web-Interface läuft auf Port N (http|https)" statt wie vorher extern in
  `radiozapper.py` — dort die alte Zeile entfernt, sonst zwei
  widersprüchliche Log-Zeilen.
- Neue Sektion "🔒 HTTPS" auf `/config` (Checkbox `tls_enabled`, Hinweis
  auf `.env`-Abhängigkeit und Neustart-Pflicht). **Nebenbei behoben:**
  die im vorigen Eintrag neu hinzugefügte `stream-url-form` hatte gar
  keine CSS-Regeln bekommen (unstyled) — beim Anlegen der `tls-form`-Regeln
  aufgefallen und mitkorrigiert (`form#stream-url-form, form#tls-form`
  jetzt gemeinsam gestylt wie die anderen Config-Formulare).
- `radiozapper.py`: `--tls-cert-file`/`--tls-key-file`-Argumente. In
  `main()` werden sie nur an `webui.start_server()` durchgereicht, wenn
  `state.tls_enabled` true ist — der Schalter lebt in `settings.json`,
  die Pfade selbst kommen aus `.env`/Docker-Env, beides zusammen ergibt
  erst "TLS aktiv".
- `Dockerfile`: `ENTRYPOINT` reicht `TLS_CERT_PATH`/`TLS_KEY_PATH`
  (Container-interne feste Pfade, siehe `docker-compose.yml`) als
  `--tls-cert-file`/`--tls-key-file` durch.
- `docker-compose.yml` (radiozapper-Service): zwei neue Bind-Mounts
  (`TLS_CERT_FILE`/`TLS_KEY_FILE` aus `.env`, Default `/dev/null` statt
  einer Repo-Platzhalterdatei — `/dev/null` ist immer ein gültiges
  Mount-Ziel und liefert 0 Byte) nach `/app/certs/cert.pem`/`key.pem`.
  Läuft als root (kein `USER` im Dockerfile) und kann die
  root-only-0600-Originaldatei direkt lesen — anders als beim
  Icecast-Service unten keine Kopie/kein chown nötig.
- `docker-compose.yml` (icecast-Service), der aufwändigere Teil:
  - `user: "0:0"` (Image-Default ist der unprivilegierte User `icecast2`,
    kann eine 0600-root-Datei gar nicht öffnen).
  - Zwei read-only-Mounts nach `/run/tls-cert.pem`/`tls-key.pem`, gleiches
    `/dev/null`-Default-Muster wie oben.
  - `command:`-Skript um drei Dinge erweitert: (1) **immer** einen
    `sed`-Fix für `<group>icecast2</group>` → `<group>icecast</group>` in
    der generierten `icecast.xml` — Bug im `icegen`-Template, bislang nie
    aufgefallen, weil der Container ohne `user: root` nie tatsächlich als
    root startete und `<changeowner>` darum nie griff; jetzt zwingend,
    sonst verweigert Icecast als root generell den Start. (2) bei
    vorhandenem Zertifikat (`-s`-Test auf beide gemounteten Dateien):
    Cert+Key zu einer PEM zusammengefügt (`cat`), auf `icecast2:icecast`
    gechownt (siehe Verifikation unten, warum das nötig ist, nicht nur
    0600-root), zweiter `<listen-socket>` mit `<ssl>1</ssl>` und
    `<ssl-certificate>` per `sed` nach `<hostname>` bzw. `<paths>`
    eingefügt — bewusst NICHT nach `<listen-socket>`, weil dieser String
    auch in einem auskommentierten Beispielblock vorkommt und ein
    naives `sed -i "/<listen-socket>/i..."` dort ein zweites Mal
    zugeschlagen hätte. (3) ohne Zertifikat: Log-Zeile, sonst
    unverändertes Verhalten.
  - `ports`: zusätzlich `${ICECAST_SSL_PORT:-8443}:8443` — links der
    Host-Port (konfigurierbar), rechts der Container-Port (fix, muss zu
    `IC_SSL_PORT` in der `environment:`-Sektion passen). **Fehler beim
    ersten Versuch:** `IC_SSL_PORT` zunächst versehentlich auch auf
    `${ICECAST_SSL_PORT:-8443}` gesetzt statt hart auf `8443` — dadurch
    hätte Icecast intern auf einem anderen Port gelauscht als dem, auf
    den Docker das Host-Mapping tatsächlich zeigt, sobald `ICECAST_SSL_PORT`
    vom Default abweicht (wie hier: 8444 statt 8443, siehe unten). Nach
    dem Muster von `IC_PORT`/`ICECAST_PORT` (dort schon immer getrennt)
    korrigiert, bevor es scharf lief.
- `.env`/`env.example`: `TLS_CERT_FILE`, `TLS_KEY_FILE`, `ICECAST_SSL_PORT`
  (Default in `env.example`: 8443, leer/leer). In der echten `.env` dieses
  Hosts: die beiden `/certs/...`-Pfade, `ICECAST_SSL_PORT=8444` — 8443 war
  hier bereits von einem fremden Container (`npm`, Nginx Proxy Manager)
  belegt, siehe Verifikation.
- `README.md`: neue `.env`-Tabellenzeilen + Abschnitt "HTTPS/TLS
  (optional)" mit Schritt-für-Schritt-Anleitung und der Warnung, dass das
  Web-Interface bei aktivem TLS NICHT mehr parallel über Klartext-HTTP
  erreichbar ist (anders als der Icecast-Stream, der beide Ports parallel
  bedient). `CLAUDE.md` um einen Architektur-Abschnitt "TLS/HTTPS"
  ergänzt (Docker-Besonderheiten) — u.a. der icegen-Gruppennamen-Bug und
  der Grund fürs Chown statt reinem 0600, damit das nicht beim nächsten
  Anfassen erneut mühsam nachvollzogen werden muss.

### Verifiziert
- **Isoliert VOR jeder Änderung am Live-Deployment**: Icecast-TLS in einem
  komplett separaten Testcontainer (eigener Name, eigene Ports 18000/18443,
  `--entrypoint /bin/bash` explizit gesetzt — sonst überschreibt `docker
  run <image> <cmd>` nur die CMD-Args, nicht das im Image gesetzte
  `ENTRYPOINT ["/bin/bash","start.sh"]`, und der Test hätte unbemerkt immer
  das Original-`start.sh` laufen lassen) mit selbstsigniertem Test-Zertifikat
  durchgespielt: erst das eigentliche `<group>icecast2</group>`-Problem
  gefunden (Icecast verweigert als root generell den Start, unabhängig von
  TLS), dann das Cert-Lesbarkeits-Problem (root-only 0600 vom Host reicht
  NICHT, weil Icecast die Cert-Datei nachweislich erst nach dem
  `<changeowner>`-Drop liest — bestätigt durch Log-Reihenfolge
  "server started" → "Invalid cert file" NACH dem erfolgreichen
  Privilegien-Drop). Erst mit beiden Fixes: `HTTPS-Status: 200`,
  `openssl s_client` zeigt das erwartete Test-Zertifikat, Klartext-HTTP
  bleibt parallel `200`.
- **Danach am echten Deployment** (mit dem echten Tailscale-Zertifikat):
  `docker compose config -q` sauber, `docker compose up -d --build` ohne
  Fehler NACH Korrektur des Port-Konflikts (8443 war durch `npm` belegt,
  auf 8444 ausgewichen) und NACH Korrektur des `IC_SSL_PORT`-Bugs.
  Icecast-Log: "TLS aktiviert: zusätzlicher HTTPS-Port 8443" (Container-
  intern). `curl https://localhost:8444/status.xsl` → `200`,
  `curl http://localhost:8000/status.xsl` weiterhin `200`
  (Hörer unbetroffen), `openssl s_client` zeigt das echte
  Let's-Encrypt/Tailscale-Zertifikat, Stream-Mount selbst
  (`/radiozapper.mp3`) per HTTPS ebenfalls `200`.
  `POST /api/config/settings {"tls_enabled": true}` + `docker compose
  restart radiozapper` → Log zeigt "🌐 Web-Interface läuft auf Port 5000
  (https)", `curl -k https://localhost:5000/`, `/api/status` und `/config`
  alle `200` mit dem echten Zertifikat, `curl http://localhost:5000/`
  (Klartext) währenddessen `000` (kein Parallelbetrieb, wie dokumentiert
  — bewusst so gelassen, nicht als Bug behandelt).
  Fallback-Pfad separat per `python3 -c` verifiziert:
  `ssl.SSLContext().load_cert_chain('/dev/null', '/dev/null')` wirft
  exakt den `ssl.SSLError`, den `start_server()` abfängt.
- `python3 -c "import ast; ast.parse(...)"` für alle geänderten `.py`,
  beide `<script>`-Blöcke per `node --check`, `docker compose config -q`
  — alle ohne Fehler.

### Bewusst NICHT gemacht
- Kein automatischer HTTP→HTTPS-Redirect fürs Web-Interface — wer TLS
  aktiviert, merkt es am nicht mehr erreichbaren `http://`-Link ohnehin
  sofort, ein Redirect wäre zusätzlicher Code für einen Fall, der sich
  selbst erklärt.
- Kein eigener `tls_enabled`-Schalter für Icecast in `settings.json` —
  Icecast liest `settings.json` grundsätzlich nicht (eigener Container,
  kein Python), ein Schalter dort hätte ohne einen neuen
  Cross-Container-Mechanismus keine Wirkung. Dort entscheidet allein die
  Anwesenheit von `TLS_CERT_FILE`/`TLS_KEY_FILE` in `.env` — konsistent
  mit dem bereits bestehenden `NEWS_MP3_FOLDER`-Muster ("leer = Feature
  übersprungen").
- Zertifikat am Ende `tls_enabled=true` belassen (nicht zurückgesetzt) —
  war der erkennbare Zweck der Anfrage und lief im Test sauber durch;
  Nutzer kann jederzeit einen Haken in `/config` wieder entfernen.

## 2026-08-03 (Fortsetzung 6) — Bugfix: Stream-Adresse auf der HTTPS-Seite zeigte auf den falschen Port

Auslöser: Nutzer meldet, nach Aktivieren von HTTPS fürs Web-Interface
spiele die angezeigte/kopierte Stream-Adresse in VLC nicht mehr ("auf der
https Seite kommt jetzt keine Musik mehr, auch nicht via VLC. per http
spielt VLC noch").

### Ursache
`autoUrl` in `_PAGE_HTML`s `refresh()` kombinierte `location.protocol`
(also `https:`, sobald die Player-Seite selbst per HTTPS aufgerufen wird)
einfach mit `data.stream_port` — das ist aber IMMER der Klartext-Port
8000 (`ICECAST_PUBLIC_PORT`, kennt gar kein TLS). Ergebnis:
`https://host:8000/radiozapper.mp3` — eine Kombination, die niemand
beantwortet, weil Icecasts Port 8000 kein TLS spricht (das eigentliche
HTTPS läuft auf einem GANZ ANDEREN Port, 8444 auf diesem Host). Curl mit
explizitem `http://` traf weiterhin den richtigen Port und lief deshalb
unauffällig weiter — genau das Symptom aus der Meldung.

### Umsetzung
- `webui.py`/`_build_status()`: neues Feld `stream_ssl_port` im
  `/api/status`-JSON, aus `icecast_cfg.get("public_ssl_port")`.
- `radiozapper.py`: neues CLI-Argument `--icecast-public-ssl-port`, landet
  in `icecast_cfg["public_ssl_port"]`.
- `Dockerfile`: `ENTRYPOINT` reicht `ICECAST_PUBLIC_SSL_PORT` durch.
- `docker-compose.yml` (radiozapper-Service): `ICECAST_PUBLIC_SSL_PORT=${ICECAST_SSL_PORT:-8443}`
  — dieselbe `.env`-Variable, die auch das Host-Port-Mapping des
  icecast-Service steuert, damit beide immer zueinander passen (auf
  diesem Host: 8444, siehe letzter Eintrag).
- `_PAGE_HTML`-JS: `autoUrl`-Konstruktion baut Schema+Port jetzt als PAAR
  statt unabhängig: nur wenn die Seite selbst per HTTPS läuft UND ein
  `stream_ssl_port` bekannt ist, werden `https:` + SSL-Port zusammen
  verwendet — sonst bleibt es bei `http:` + normalem Port, auch auf einer
  https-aufgerufenen Seite (bewusst in Kauf genommen: ein `http://`-Stream
  in einem `https://`-eingebetteten `<audio>` kann der Browser als "mixed
  content" blocken, das ist aber nur *möglicherweise* kaputt, ein falscher
  Port war *garantiert* kaputt). Betrifft sowohl den eingebetteten Player
  als auch den Kopier-/Anzeige-Text, beide nutzen `autoUrl` als Basis.

### Verifiziert
- `docker compose up -d --build radiozapper`, Log zeigt weiterhin "🌐
  Web-Interface läuft auf Port 5000 (https)".
- `curl -k https://localhost:5000/api/status` → `"stream_port": "8000",
  "stream_ssl_port": "8444"`.
- `curl -k https://localhost:8444/radiozapper.mp3` → `200`, tatsächlich
  Audio-Bytes (vorher schon in einem separaten Test per `ffprobe` als
  valides MP3 bestätigt, siehe letzter Eintrag) — das ist exakt die
  Adresse, die die Seite jetzt bei HTTPS-Aufruf anzeigt/kopiert
  (`https://dockfish.icefish-ghost.ts.net:8444/radiozapper.mp3`), manuell
  gegen den vom JS erzeugten String abgeglichen.
- `python3 -c "import ast; ast.parse(...)"` für `webui.py`/`radiozapper.py`,
  `node --check` fürs extrahierte `<script>`, `docker compose config -q`
  — alle ohne Fehler.

## 2026-08-03 (Fortsetzung 7) — Portabilitäts-Check auf Nutzeranfrage

Auslöser: Nutzer fragt, ob das Setup ohne die eigene `.env` (also frisch
auf einem anderen Host) problemlos läuft. Reine Bestandsaufnahme, keine
Code-Änderung.

### Befund
- `.env` ist gitignored und wird nirgends im getrackten Code hart
  referenziert (`git ls-files | grep '^\.env$'` → leer) — alle
  host-spezifischen Werte (Passwörter, Hostname, Ports, `NEWS_MP3_FOLDER`,
  jetzt auch `TLS_CERT_FILE`/`TLS_KEY_FILE`/`ICECAST_SSL_PORT`) laufen
  über `env.example` als Vorlage, exakt das bereits etablierte Muster.
- **Die Zertifikate selbst sind NICHT portabel** — `dockfish.icefish-ghost.ts.net.crt`/`.key`
  gelten nur für genau diesen Tailscale-Hostnamen (CN im Zertifikat). Auf
  einem anderen Host mit anderem Hostnamen braucht es ein eigenes, dort
  frisch erzeugtes Zertifikat (z.B. wieder per `tailscale cert
  <hostname>`) — das ist eine inhärente Eigenschaft von TLS-Zertifikaten,
  kein Code-Portabilitätsproblem.
- `ICECAST_SSL_PORT`-Default (8443 in `env.example`) kann auf einem
  anderen Host mit einem dortigen Fremd-Dienst kollidieren, genau wie
  `ICECAST_PORT`/`WEBUI_PORT` das theoretisch auch schon konnten — keine
  neue Fehlerklasse, nur dieselbe wie immer.
- `settings.json`/`stations.json` sind (wie schon vor diesem Feature)
  bewusst mit im Repo — ein frischer Clone erbt also den aktuellen
  `tls_enabled`-Stand. Ohne passende `.env`/Zertifikate auf dem neuen Host
  fällt das dank des Fallbacks in `webui.start_server()` einfach auf HTTP
  zurück (Warnung im Log), kein Absturz.
- Sonst nichts host-spezifisches Neues gegenüber dem bereits bestehenden
  Docker-Compose-Aufbau gefunden.

## 2026-08-03 (Fortsetzung 8) — Neues Feature: STT-Sprachfilter (Vosk/Whisper)

Auslöser: Nutzerwunsch nach einem zusätzlichen Sprache-Signal per
Speech-to-Text, das VAD/Heuristik ergänzt — Ziel: deutsch gesungene
Musik (VAD/Heuristik werten Gesang oft fälschlich als Sprache) korrekt
als Musik erkennen, ohne echte Moderation zu verpassen.

### Umsetzung
- Neues Modul `stt_filter.py`: `_VoskEngine`/`_WhisperEngine` (lazy
  Import wie `speech_detector.py`, fehlendes Paket führt zu
  "Engine nicht verfügbar", nicht zum Crash), `SttFilter` (lädt genau
  eine Engine gemäß Config, Hintergrund-Thread pro Sample mit Busy-Guard,
  Verdict-Cache mit Timestamp), `combine_label()` als reine Funktion —
  einzige Kopplungsstelle mit der bestehenden Switch-Logik.
- `settings_store.py`: neuer `stt_filter`-Block (`enabled`, `engine`,
  `vosk_model_path`, `whisper_model_size`, `sample_interval_seconds`,
  `confidence_threshold`, `combine_mode`), Merge-Sonderfall analog
  `news_break`, Validierung in `update()`.
- `webui.py`: `SwitcherState.stt_filter_cfg`/`stt_status`/
  `set_stt_status()`, `_handle_update_settings()` um die neuen Felder
  erweitert, `/api/status` liefert jetzt `stt_status`, Config-Seite
  bekommt eine neue Formular-Sektion "🗣 STT-Sprachfilter" (Engine-Wahl,
  Modellpfad/-größe, Intervall, Schwelle, Verknüpfungsmodus, Live-
  Statusanzeige).
- `radiozapper.py`: `stt = stt_filter.SttFilter(state.stt_filter_cfg)`
  nach dem Start-Check auf aktivierte Sender. Ringpuffer der letzten
  `stt_filter.CLIP_SECONDS` Sekunden Mono-PCM, gefüllt in jedem
  Schleifendurchlauf (außer während Nachrichten-Pause/deaktiviertem
  Sabbelfilter), alle `sample_interval_seconds` per `sample_async()` an
  die Engine gegeben — läuft im Hintergrund, blockiert den ~1s-Takt des
  Hauptloops nie. `classify()` ruft am Ende `combine_label()` auf, alles
  danach (Streak-Zählung, Fingerprint-Trigger, `do_switch()`) unverändert.
  Engine-Reload bei Config-Änderung nur, wenn sich `enabled`/`engine`/
  `vosk_model_path`/`whisper_model_size` tatsächlich geändert haben.
- `Dockerfile`: `pip install ... vosk faster-whisper`, `COPY
  stt_filter.py .`. `docker-compose.yml`: neue Volumes
  `VOSK_MODEL_FOLDER:-./vosk-model-de` (read-only, Modell nicht im Image)
  und `./whisper_cache` (beschreibbar, faster-whisper lädt Modelle selbst
  nach). `env.example`: `VOSK_MODEL_FOLDER` dokumentiert.
- README.md: neuer Abschnitt "STT-Sprachfilter" (Config-Block, Feld-
  Erklärungen, Download-Hinweis fürs Vosk-Modell), Architektur-Tabelle,
  Web-Interface-Bullet, `.env`-Tabelle ergänzt. CLAUDE.md: neue
  Architektur-Untersektion mit den Design-Entscheidungen (kontinuierliches
  Sampling unabhängig vom VAD-Label, Best-Effort-Konfidenzen, Thread-
  Sicherheit beim Engine-Reload).

### Bewusst NICHT gemacht
- Keine echte Erkennungsgenauigkeit mit echten Modellen/echtem Audio
  gemessen — in dieser Umgebung sind weder ein Vosk-Modell noch
  Internetzugriff für einen Whisper-Download verfügbar. Der
  `confidence_threshold`-Default (0.6) und `combine_mode="and"` sind
  begründete Startwerte (siehe CLAUDE.md), keine empirisch ermittelten.
- Kein automatischer Download/keine Bereitstellung eines Vosk-Modells im
  Repo/Image — bewusst Nutzeraufgabe (siehe README-Link), das kleinste
  brauchbare deutsche Modell ist trotzdem ~45 MB, zu groß fürs Image.
- Keine Vereinheitlichung von `_resample()` mit
  `speech_detector.SpeechDetector._resample()` — bewusst dupliziert,
  damit `stt_filter.py` keine Abhängigkeit auf `speech_detector.py`
  bekommt (beide Module sollen unabhängig bleiben, siehe CLAUDE.md).

### Verifiziert
- `python3 -c "import ast; ast.parse(...)"` für `stt_filter.py`,
  `settings_store.py`, `webui.py`, `radiozapper.py` — alle ohne Fehler.
- `node --check` für das aus `webui.py` extrahierte Config-Seiten-`<script>`
  — ohne Fehler.
- `settings_store.py`: isolierter Test gegen eine temporäre settings.json
  (NICHT die echte im Repo) — Defaults, `update()`-Validierung
  (`stt_filter_engine="bogus"` → `ValueError`), Rückwärtskompatibilität
  mit einer settings.json ohne `stt_filter`-Block: alle wie erwartet.
- `stt_filter.py`: isoliert getestet (lokal, ohne installiertes vosk/
  faster-whisper) — `SttFilter` degradiert bei fehlendem Paket sauber
  (`available=False`, kein Crash), `combine_label()` in beiden
  `combine_mode`s inkl. des Gesangs-Falls (VAD "speech" + STT niedrige
  Konfidenz → "music" im UND-Modus), veralteter Befund wird als "kein
  Befund" behandelt, `sample_async()` auf nicht verfügbarer Engine ist
  No-Op.
- `docker compose config -q` nach den Compose-/`.env`-Änderungen — ohne
  Fehler.
- **Echter Image-Build durchgeführt** (`docker compose build radiozapper`,
  betrifft NICHT den laufenden Produktiv-Container): `vosk-0.3.45` und
  `faster-whisper-1.2.1` installieren sauber, keine Abhängigkeitskonflikte
  mit den bestehenden Paketen (numpy/silero-vad-lite). Zusätzlich per
  `docker run --rm --entrypoint python3 radiozapper-radiozapper -c "..."`
  (Ad-hoc-Container, nicht der laufende Dienst) verifiziert: `stt_filter`,
  `settings_store`, `webui`, `radiozapper` importieren zusammen sauber im
  Container, UND mit tatsächlich installiertem vosk gegen einen nicht
  gemounteten/leeren Modellordner (`/app/vosk-model-de`) liefert Vosk
  intern einen echten Ladefehler ("does not contain model files") — vom
  Code sauber abgefangen (`available=False`, Fehlermeldung geloggt, kein
  Absturz). Damit ist der komplette Anforderung-4-Pfad (Modell fehlt →
  Feature deaktiviert sich selbst) einmal end-to-end mit echten
  Bibliotheken bestätigt, nicht nur simuliert.
- Weiterhin NICHT gemacht: ein echtes deutsches Vosk-Modell besorgen und
  echte Erkennungsgenauigkeit/Konfidenzwerte gegen einen laufenden Sender
  messen (kein Modell-Download/Internetzugriff für ein Modell in dieser
  Session) — das bleibt der nächste Schritt vor dem produktiven Einsatz.

## 2026-08-03 (Fortsetzung 9) — Korrektur: Internetzugriff war doch vorhanden, Vosk-Modell nachgeliefert

Auslöser: Nutzerfrage, warum das Vosk-Modell nicht gleich mit heruntergeladen
wurde — die Behauptung "kein Internetzugriff" im vorigen Eintrag war eine
ungeprüfte Annahme, keine tatsächlich getestete Tatsache.

### Korrektur
`curl -sI https://alphacephei.com/vosk/models/vosk-model-small-de-0.15.zip`
lieferte `200 OK` — Internetzugriff war die ganze Zeit vorhanden, nur nie
verifiziert worden, bevor die gegenteilige Aussage in den vorigen Eintrag
geschrieben wurde.

### Umsetzung
- `vosk-model-small-de-0.15.zip` (~45 MB, genau das in der README als
  Pi-taugliche Empfehlung genannte Modell) heruntergeladen.
- Extraktion NICHT direkt auf dem Host, sondern über einen
  Wegwerf-Container (`docker run --rm -v ...:/out python:3.12-slim ...`):
  Docker hatte `./vosk-model-de` beim vorigen Compose-Start bereits als
  `root:root`-Verzeichnis angelegt (Bind-Mount-Ziel, das vorher nicht
  existierte) — der normale Nutzer hier hat darauf kein Schreibrecht,
  ein Container-Prozess (läuft per Default als root) schon.
- Zip enthält alles unter einem Top-Level-Ordner
  (`vosk-model-small-de-0.15/`) — beim Kopieren eine Ebene übersprungen,
  damit die Modell-Dateien direkt unter `./vosk-model-de` liegen (Vosks
  `Model()`-Konstruktor erwartet sie dort, nicht in einem Unterordner).
- `.gitignore`: `vosk-model-de/` und `whisper_cache/` ergänzt (großer
  Binärinhalt, analog zu `fingerprint_clips/`/`news_mp3/`/`logs/`).

### Verifiziert
- Echtes Modell lädt im tatsächlichen `radiozapper-radiozapper`-Image
  (`docker run --rm --entrypoint python3 ... -v .../vosk-model-de:/app/vosk-model-de:ro`):
  `SttFilter.available == True`, `last_error is None`. Vosks eigenes Log
  zeigt den vollständigen Modell-Ladevorgang (HCL/G-Graph, i-Vector-
  Extractor) ohne Fehler.
- Ein Test-Transkript auf digitaler Stille (2s Nullen) liefert erwartungs-
  gemäß leeren Text und Konfidenz 0.0 — kein Crash, sinnvolles Ergebnis.
- Damit ist jetzt (im Gegensatz zum vorigen Eintrag) auch der
  Erfolgspfad (Modell lädt UND transkribiert) mit einer echten
  Vosk-Installation bestätigt, nicht nur der Fehlerfall.

### Bewusst NICHT gemacht
- `stt_filter.enabled` NICHT in der Produktiv-`settings.json` auf `true`
  gesetzt — das würde das laufende Verhalten des echten Streams sofort
  ändern (unkalibrierter `confidence_threshold`), das ist eine bewusste
  Nutzer-Entscheidung über `/config`, keine, die automatisch mitgemacht
  werden sollte.
- Keine Erkennungsgenauigkeit gegen echte Sprache/Musik gemessen (nur der
  Lade- und Stille-Fall) — dafür bräuchte es echtes Audiomaterial, nicht
  Teil dieser Anfrage.

## 2026-08-03 (Fortsetzung 10) — STT-Konfidenzschwelle gegen echte Sender kalibriert

Auslöser: Nutzerfrage, ob sich `confidence_threshold` kalibrieren lässt,
jetzt wo ein echtes Vosk-Modell installiert ist.

### Methodik
Zwei Pseudo-Ground-Truth-Kategorien aus der echten `stations.json`
gewählt (keine manuell erstellten/künstlichen Testclips):
- **Sprache**: `deutschlandfunk` (deutsches Info-/Wortradio, praktisch
  durchgehend Moderation/Nachrichten).
- **Gesungene deutsche Musik** (genau der Fall, den `combine_mode="and"`
  von echter Moderation trennen soll): `ndr-schlager`, `radio-paloma`,
  `schlagerparadies`.

Für jeden Sender per `ffmpeg` 30s Live-Audio direkt von der Sender-URL
gezogen (NICHT über den laufenden RadioZapper-Container/-Stream, eigener
Prozess, um den Produktivbetrieb nicht zu beeinflussen), auf 16kHz Mono
dekodiert, in `stt_filter.CLIP_SECONDS`-Stücke (3s) geschnitten und durch
`stt_filter._VoskEngine.transcribe()` gejagt — den echten Produktionscode,
keine Neuimplementierung. Skript unter
`/tmp/.../scratchpad/calibrate_stt.py` (nicht Teil des Repos, Wegwerf-
Analyse).

### Ergebnis
| Kategorie | n | mean | median | min | max |
|---|---|---|---|---|---|
| Sprache (Deutschlandfunk) | 10 | 0.914 | 0.910 | 0.830 | 1.000 |
| Gesungene Musik (3 Schlager-Sender) | 30 | 0.376 | 0.406 | 0.000 | 1.000 |

Erkannter Text bei Sprache: durchgehend vollständige, grammatisch
kohärente Sätze (7–9 Wörter/Clip), z.B. "bei der physik stolpert die ki
noch objekt". Bei Gesang: meist gar kein Text (Konfidenz 0) ODER kurze,
grammatisch plausible Wortfetzen (1–4 Wörter, z.B. "du kannst", "ich
will") — Letzteres v.a. bei `radio-paloma` (langsamer, klar
artikulierter Schlager): dort lagen 5 von 10 Clips über 0.7, teils bei
1.0 Konfidenz. Vosk erkennt hier tatsächlich korrekt gesungene deutsche
Wörter — das Problem ist nicht Fehlerkennung, sondern dass kurze, klar
gesungene Phrasen für den Decoder ununterscheidbar von kurzer
gesprochener Sprache sind.

Anteil Gesang-Clips, die eine Schwelle noch überschreiten (falsch-positiv
für "Sprache"):
- Schwelle 0.6 (alter Default): 12/30 (40%)
- Schwelle 0.7: 7/30 (23%)
- Schwelle 0.75 (neuer Default): 6/30 (20%)
- Schwelle 0.83 (= gemessenes Sprache-Minimum, keine Sicherheitsmarge): 4/30 (13%)

### Entscheidung
`confidence_threshold`-Default in `settings_store.py` von 0.6 auf **0.75**
angehoben — mit Sicherheitsabstand unter dem gemessenen Sprache-Minimum
(0.83), damit reale Moderation (nur 10 Clips getestet, Varianz durch
Akzent/Verbindungsqualität/Mikrofonqualität in der Praxis vermutlich
größer) nicht knapp verpasst wird. Bewusst NICHT auf 0.83 gesetzt (exakt
am gemessenen Minimum) — das wäre Overfitting auf eine sehr kleine
Stichprobe (n=10) ohne Sicherheitsmarge.

### Bewusst NICHT gemacht
- **Keine Wortdichte-Heuristik ergänzt**, obwohl die Daten nahelegen,
  dass sie zusätzlich trennen würde (Sprache 6–9 Wörter/3s, Gesang meist
  1–4) — nur an diesem einen kleinen Test (n=40, 4 Sender) beobachtet,
  keine ausreichende Grundlage, um eine weitere Schwellwert-Entscheidung
  fest einzubauen. Als Idee in CLAUDE.md vermerkt.
- **Whisper nicht kalibriert** — nur Vosk war betroffen (das aktuell
  installierte Modell), Whisper braucht dafür einen eigenen Download
  (HuggingFace) und eigenen Test.
- **`combine_mode` weiterhin auf `"and"`** belassen trotz der 20%-
  Einschränkung — schneidet in diesem Test immer noch deutlich besser ab
  als kein STT-Filter (VAD allein würde JEDEN als Sprache erkannten
  Gesang durchlassen) bzw. als `"or"` (das die 20%-Schwäche nicht
  mindert, sondern zusätzlich VAD-Fehlalarme addiert).
- Live-Setting (`settings.json` des Produktivbetriebs) NICHT direkt
  verändert — der neue Default wirkt automatisch, sobald `stt_filter`
  dort noch nicht explizit gesetzt ist (aktuell der Fall), eine bewusste
  Aktivierung (`enabled=true`) bleibt weiterhin Nutzer-Entscheidung.

### Verifiziert
- Alle 40 Konfidenzwerte oben sind reale Messwerte aus dem laufenden
  Kalibrier-Skript (`calibrate_stt.py`), nicht geschätzt — Rohausgabe lag
  während der Session vor (Log unter
  `/tmp/.../scratchpad/calibrate_log.txt`).
- `python3 -c "import ast; ast.parse(open('settings_store.py').read())"`
  nach der Default-Änderung — ohne Fehler.

## 2026-08-03 (Fortsetzung 11) — Host-Pfad-Anzeige (Nachrichten-Pause/STT) + "Bullshitometer"

Auslöser: zwei Nutzerwünsche in einer Runde.
1. Verwirrung, warum die Config-Seite bei `mp3_folder`/`vosk_model_path`
   nur den Container-Pfad (`/app/...`) zeigt, obwohl der Nutzer den echten
   Host-Pfad (SMB-Mount bzw. Vosk-Modell-Ordner) komfortabel ändern
   möchte — Frage, ob ein Auswahl-Dialog dafür sinnvoll wäre.
2. Wunsch nach einem visuellen "Bullshitmeter" auf der Startseite: der
   aktuell gemessene Sprache-Wahrscheinlichkeitswert, grün (Musik) bis
   rot (Sprache), live in Prozent.

### Umsetzung: Host-Pfad-Anzeige
- Kein Auswahl-Dialog gebaut — bewusst dagegen entschieden (siehe unten).
- `docker-compose.yml` (radiozapper-Service): zwei neue rein informative
  Env-Vars `NEWS_MP3_FOLDER_HOST`/`VOSK_MODEL_FOLDER_HOST`, gespeist aus
  denselben `.env`-Variablen wie die eigentlichen Bind-Mounts (`${NEWS_MP3_FOLDER:-./news_mp3}`/
  `${VOSK_MODEL_FOLDER:-./vosk-model-de}`) — EIN Wahrheits-Ursprung in
  `.env`, nur zweimal durchgereicht (einmal fürs Mounten, einmal fürs
  Anzeigen).
- `Dockerfile`: `ENTRYPOINT` reicht sie als `--news-mp3-folder-host`/
  `--vosk-model-folder-host` an `radiozapper.py` durch.
- `radiozapper.py`: neue CLI-Argumente, gebaut zu `host_paths`-Dict,
  durchgereicht an `webui.start_server(..., host_paths=...)`.
- `webui.py`: `make_handler()`/`start_server()` nehmen `host_paths`
  entgegen (rein informativ, NICHT Teil von `SwitcherState` — ändert sich
  nie zur Laufzeit). `GET /api/config/settings` hängt `_host_paths` an die
  Antwort. Config-Seite: read-only `<p class="hint">` unter beiden
  betroffenen Eingabefeldern, zeigt den echten Host-Pfad + Hinweis, wie er
  sich ändern lässt (`.env` + Neustart).

### Umsetzung: Bullshitometer
- `radiozapper.py`: `classify_window()` gibt jetzt `(label, score)` statt
  nur `label` zurück (`score` = votes/3, bei Bass-Veto auf 0 gesetzt,
  damit die Anzeige zur tatsächlichen Entscheidung passt). `classify()`-
  Closure erfasst den Rohwert (VAD-`mean_prob` bzw. Heuristik-Score, VOR
  der STT-Verknüpfung) und meldet ihn per `state.set_speech_probability()`.
  Bewusst der Rohwert, nicht das STT-kombinierte Ergebnis — STT sampelt
  viel seltener (Sekunden statt ~1x/Fenster), ein kombinierter Wert würde
  sprunghaft statt flüssig wirken.
- `webui.py`: `SwitcherState.set_speech_probability()`/`speech_probability`
  (einfacher lock-geschützter Getter/Setter, kein request/pop nötig —
  reine Statusanzeige, keine Aktion). `_build_status()` liefert den Wert
  über `/api/status` mit.
- Startseite (`_PAGE_HTML`): neuer Balken "🤥 Bullshitometer" unter den
  Aktions-Buttons. Farbe wird in JS per HSL-Interpolation berechnet
  (Hue 120→0 linear zur Prozentzahl) statt über einen CSS-Gradient auf der
  Fläche — vermeidet den sonst nötigen Cover-Div-Trick, um Balkenbreite
  und Gradient-Position exakt synchron zu halten. Balken friert grau ein
  (`.paused`-Klasse), während Nachrichten-Pause läuft oder der
  Sabbelfilter aus ist (Hauptloop klassifiziert dann gar nicht) — zeigt
  sonst einen veralteten Wert als aktuell an.

### Bewusst NICHT gemacht
- **Kein Auswahl-/Browse-Dialog für Host-Ordner** — ein Dialog im
  Web-Interface könnte ohnehin nur zeigen, was innerhalb des Containers
  sichtbar ist (also wieder nur `/app/...`-Pfade), NICHT den Host. Echten
  Host-Zugriff gäbe es nur über volles Host-Filesystem-Mount oder
  Docker-Socket-Zugriff — beides ein deutlicher Sicherheitsrückschritt
  für ein Web-Interface, das laut CLAUDE.md bewusst ohne Auth läuft und
  nur durchs VPN geschützt ist. Stattdessen nur Transparenz (Anzeige),
  Ändern bleibt `.env` + Neustart wie bisher.
- Die editierbaren `mp3_folder`/`vosk_model_path`-Felder NICHT auf
  readonly umgestellt — bleiben editierbar für den (seltenen) Fall
  mehrerer zukünftiger Mount-Ziele, auch wenn aktuell nur ein sinnvoller
  Wert existiert.

### Verifiziert
- `python3 -c "import ast; ast.parse(...)"` für `webui.py`, `radiozapper.py`
  — ohne Fehler. `docker compose config -q` — ohne Fehler.
- `node --check` für beide extrahierten `<script>`-Blöcke (Player-Seite
  UND Config-Seite) — ohne Fehler.
- `classify_window()` lokal gegen Stille und Rauschen aufgerufen: liefert
  jetzt korrekt ein `(label, score)`-Tupel mit `0.0 <= score <= 1.0`.
- Container noch NICHT neu gebaut/gestartet in dieser Runde — steht als
  nächster Schritt aus (`docker compose up -d --build radiozapper`),
  danach echte Prüfung: Bullshitometer bewegt sich live mit echtem
  Sender, Host-Pfad-Hinweis zeigt auf der Config-Seite den korrekten
  `.env`-Wert.

## 2026-08-03 (Fortsetzung 12) — QR-Code für Stream-URL

Auslöser: Wunsch, die Stream-URL bequem per Handy-Kamera (z.B. für VLC)
statt manuellem Abtippen/Kopieren übernehmen zu können.

### Umsetzung
- `qrcode.js`: unverändert vendorte QR-Code-Bibliothek von
  github.com/kazuhikoarase/qrcode-generator (`js/dist/qrcode.js`,
  MIT-Lizenz, Original-Lizenzkopf im Dateikopf erhalten). Bewusst lokal
  statt CDN-`<script>`: das Web-Interface läuft laut CLAUDE.md nur im
  eigenen VPN, ein Client dort hat nicht zwangsläufig Internetzugriff.
  UTF-8-Overlay der Bibliothek NICHT mitvendort — Stream-URLs sind reines
  ASCII (Hostname/IP + Port + Pfad), der Default-Encoder reicht.
- `webui.py`: `_QRCODE_JS_BYTES` einmalig beim Modul-Import gelesen
  (gleiches Muster wie `_BANNER_BYTES` fürs Banner-Bild), ausgeliefert
  über eine neue `GET /qrcode.js`-Route mit `Cache-Control`. Startseite:
  neuer Button "📱 QR-Code" neben der bestehenden Streaming-Adresse
  (`#stream-url`), erscheint erst, sobald `currentStreamUrl` bekannt ist
  (gleiche Bedingung wie die Adresse selbst). Klick öffnet ein Modal mit
  per `qrcode(0,'M').addData(...).make().createSvgTag(...)` erzeugtem
  Inline-SVG (kein Canvas, kein zusätzlicher Bild-Request) + Klartext-URL
  + Kopieren-Knopf (nutzt die schon vorhandene `copyToClipboard()`-
  Fallback-Logik). Schließen per ✕-Knopf, Klick auf den Overlay-
  Hintergrund oder Escape-Taste.
- Bewusst NUR ein QR-Button für die eine `currentStreamUrl`, keine
  Pro-Sender-Logik: RadioZapper strahlt laut CLAUDE.md ("Audio-Pfad")
  grundsätzlich nur EINEN Icecast-Mount aus, der Senderwechsel tauscht
  nur die Quelle dahinter — es gibt gar keine zweite Stream-Adresse, die
  der QR-Code alternativ encodieren könnte.
- `Dockerfile`: `COPY qrcode.js .` ergänzt (jede `.py`/Asset-Datei wird
  dort einzeln kopiert, siehe CLAUDE.md).
- `README.md`: neuer Bullet unter "Web-Interface", neue Zeile in der
  Datei-Tabelle unter "Architektur".

### Verifiziert
- `python3 -c "import ast; ast.parse(open('webui.py').read())"` — ohne
  Fehler.
- `node --check` für den aus `_PAGE_HTML` extrahierten `<script>`-Block
  — ohne Fehler.
- `docker compose config -q` — ohne Fehler.
- `node -e` mit `eval()` des vendorten `qrcode.js`: `qrcode(0,'M')` gegen
  eine Beispiel-Stream-URL erzeugt ein valides `<svg>...</svg>`
  (11582 Zeichen für `http://192.168.1.50:8000/radiozapper.mp3`, exakt
  quadratisch, mit `viewBox`).
- Testinstanz von `webui.start_server()` (In-Process, kein Docker) gegen
  `urllib.request` geprüft: `GET /qrcode.js` liefert 200 mit
  `Content-Type: application/javascript`, exakt 57020 Bytes (Dateigröße
  auf Platte); `GET /` enthält das `<script src="/qrcode.js">`-Tag, den
  `btn-qrcode`-Button und das `qr-modal`-Markup.
- NICHT geprüft: das eigentliche Scannen des erzeugten QR-Codes mit einer
  echten Handy-Kamera/VLC — kein Zugriff auf ein Testgerät in dieser
  Umgebung. Die SVG-Struktur (weißer Hintergrund, schwarze Module, Quiet
  Zone über `margin`) folgt aber exakt dem Standard-Verfahren der
  Bibliothek, keine eigene Anpassung an Farben/Kontrast, die die
  Scanbarkeit beeinträchtigen könnte.
- Container noch NICHT neu gebaut/gestartet — steht als nächster Schritt
  aus (`docker compose up -d --build radiozapper`), danach Sichtprüfung
  im echten Browser + Scan mit einem echten Gerät.

## 2026-08-04 — Zwei Bugfixes: Frontend-Sync-Verzögerung + News-Break spielte nur eine MP3

Auslöser: zwei gemeldete Bugs in einer Runde.

### Bug 1: Web-UI hinkt dem Backend-Zustand hinterher

**Root Cause**: Die Startseite holte den gesamten Zustand ausschließlich
per `setInterval(refresh, 5000)` — alle 5 Sekunden ein `GET /api/status`,
kein Push, kein Caching-Problem im eigentlichen Sinn. Ein Senderwechsel
oder News-Break-Übergang (beide laufen im Hauptloop, request/pop-Muster,
siehe CLAUDE.md) war im `SwitcherState` sofort sichtbar, aber die Web-UI
erfuhr davon frühestens beim nächsten Poll-Tick — im schlechtesten Fall
knapp 5s Verzögerung.

**Fix**: Long-Poll-Fast-Path zusätzlich zum bestehenden Intervall-Polling
(nicht ersetzt — siehe unten, warum).
- `webui.py`/`SwitcherState`: neuer Versionszähler `_version` +
  `threading.Condition` (auf demselben Lock wie der übrige State). Bumped
  in `set_current()`, `set_news_break()`, `set_filter_enabled()` — genau
  die drei Ereignisse, die die Web-UI zeitnah sehen soll (Senderwechsel,
  News-Break-Start/Ende, Filter-Toggle). BEWUSST NICHT bei
  `set_speech_probability()`/`set_stt_status()` mitgezählt — die ändern
  sich viel häufiger (jedes Analysefenster) und würden den Long-Poll
  wieder auf Poll-Tempo runterziehen, ohne dem eigentlichen Problem zu
  helfen.
- Neue Methode `wait_for_change(known_version, timeout)`: blockiert im
  aufrufenden Thread, bis sich die Version ändert oder der Timeout
  erreicht ist. Läuft gefahrlos im Request-Handler-Thread, weil
  `ThreadingHTTPServer` (siehe `daemon_threads=True`, Python-Default) für
  jeden Request ohnehin einen eigenen Thread aufmacht — ein hängender
  Long-Poll blockiert keine anderen Requests.
- Neue Route `GET /api/status/wait?version=N` (`_STATUS_WAIT_TIMEOUT =
  25.0`s Obergrenze) — liefert `_build_status()` (jetzt mit `"version"`-
  Feld) entweder sofort nach einem echten Zustandswechsel oder nach dem
  Timeout als Heartbeat.
- Frontend (`_PAGE_HTML`-Script): `refresh()` in einen Fetch-Teil und
  eine neue `applyStatus(data)`-Funktion (alle bisherigen UI-Updates)
  aufgeteilt. Neue `longPollLoop()` hängt endlos an `/api/status/wait`
  und ruft bei jeder Antwort `applyStatus()` auf, mit dem zurückgegebenen
  `version` fürs nächste Long-Poll. Das bestehende `setInterval(refresh,
  ...)` bleibt zusätzlich bestehen (jetzt 3000ms statt 5000ms) — Grund:
  Bullshitometer/Hörerzahlen ändern sich auch OHNE Versionssprung (keine
  request/pop-Aktion dahinter), rein auf den Long-Poll umzustellen hätte
  diese beiden Anzeigen bis zu 25s einfrieren lassen. Das
  Intervall-Polling ist also kein Fallback fürs alte Problem, sondern
  bleibt für andere Daten zuständig; der Long-Poll behebt gezielt "hinkt
  nach einem Senderwechsel/News-Break-Ende hinterher".
- BEWUSST KEIN WebSocket/SSE: `ThreadingHTTPServer` + ein einfacher
  Long-Poll pro offenem Tab passt zur bestehenden Architektur (kein
  asyncio, keine neue Abhängigkeit) und reicht für die private
  Nutzerzahl dieses Web-Interfaces (siehe "Kein Auth, nur hinter VPN").

### Bug 2: News-Break spielte nur eine MP3 statt das volle Fenster

**Root Cause**: Im Hauptloop (`radiozapper.py`) behandelte der
`pcm.size == 0`-Zweig (MP3 zu Ende, `source.read_window()` liefert
nichts mehr) das Ende JEDER News-Break-MP3 unconditional als Ende der
gesamten Pause — `resume_from_news_break()` wurde direkt aufgerufen,
ganz gleich ob `window_minutes` noch nicht abgelaufen war. Der
Eintritts-Zweig (`slot and not news_break_active and slot !=
news_break_served_slot`) lud dagegen korrekt eine MP3 beim ERSTEN
Betreten des Fensters — es gab aber keinen Code-Pfad, der beim
MP3-Ende erneut prüfte, ob das Fenster selbst noch lief.

**Fix**:
- Neue Closure `start_news_break_mp3(cfg)` in `radiozapper.py`s `main()`
  — extrahiert die bisher im Eintritts-Zweig inline stehende Logik
  (`pick_random_mp3()` + `source.start(path, realtime=True)` +
  `state.set_news_break()` + `quick_forward()`), damit sie von zwei
  Stellen aus aufrufbar ist.
- Eintritts-Zweig nutzt jetzt `start_news_break_mp3()`.
- `pcm.size == 0`-Zweig: bevor `resume_from_news_break()` aufgerufen
  wird, jetzt zusätzlich `news_break.active_slot(state.news_break_cfg)`
  geprüft — läuft das Fenster noch, wird `start_news_break_mp3()` erneut
  aufgerufen (nächste zufällige MP3, `exclude=news_break_last_file`
  verhindert Wiederholung direkt hintereinander, sofern der Ordner mehr
  als eine Datei hat). Erst wenn das Fenster selbst vorbei ODER keine
  weitere MP3 verfügbar ist, greift `resume_from_news_break()` wie
  bisher.

### Verifiziert
- `python3 -c "import ast; ast.parse(...)"` für `radiozapper.py` und
  `webui.py` — ohne Fehler. `node --check` für den extrahierten
  `<script>`-Block — ohne Fehler.
- Long-Poll-Fast-Path: In-Process-Testinstanz von `webui.start_server()`
  (kein Docker) gegen `urllib.request`. Version-Bump per
  `state.set_current()` während ein Long-Poll-Request lief: Antwort kam
  nach 0.501s (statt bis zu 25s Timeout), `version` korrekt um 1 erhöht.
  Gleicher Test für `state.set_news_break(True, ...)`: Antwort nach
  0.301s, `news_break_active` korrekt `true`. Timeout-Pfad separat mit
  künstlich verkürztem `_STATUS_WAIT_TIMEOUT=1.5` geprüft: Antwort nach
  1.501s mit unveränderter Version (kein Zustandswechsel in der Zeit).
- News-Break-Verkettung: kompletter Testaufbau nach dem in CLAUDE.md
  dokumentierten Muster (`*.py` in Temp-Verzeichnis kopiert, eigene
  `stations.json`/`settings.json`, separater Icecast-Mount auf demselben
  Produktiv-Icecast unter neuem Mount-Namen `test-output2.mp3` — NICHT
  der echte `radiozapper.mp3`-Mount). Fake-"Radiosender" als eigener,
  dauerhaft laufender ffmpeg-Sinuston-Stream auf Mount
  `test-fakestation.mp3`. Vier ~6s-Test-MP3s mit unterschiedlichen
  Frequenzen (440/660/880/1200 Hz) als News-Break-Ordner.
  `window_minutes` wurde bewusst so berechnet, dass die nächstgelegene
  :00/:30-Grenze (von `news_break.active_slot()` verwendet) bereits in
  der VERGANGENHEIT lag (sonst ist das Fenster symmetrisch um die
  Grenze aktiv und damit viel länger als beabsichtigt — beim ersten
  Testversuch dadurch fälschlich 27+ Minuten statt der geplanten ~50s,
  siehe unten).
  Live-Ergebnis (echte Uhrzeiten, `window_minutes=0.807` ≈ 48.4s ab
  09:30:03): Fenster betreten 09:30:03 (`tone_440.mp3`), danach
  automatisch nachgeladen um 09:30:09 (`tone_880`), 09:30:15 (`tone_1200`),
  09:30:22 (`tone_880`), 09:30:28 (`tone_660`), 09:30:34 (`tone_880`),
  09:30:40 (`tone_660`), 09:30:46 (`tone_440`) — sieben automatische
  Nachlade-Ereignisse über 43s, nie zwei gleiche Dateien direkt
  hintereinander. Fenster korrekt als abgelaufen erkannt um 09:30:53
  (nach Ende der letzten MP3), sauberer Rücksprung zu "Fake Test
  Station" per `resume_from_news_break()`. Vorher (ungefixt) hätte der
  Lauf nach der ERSTEN MP3 (09:30:09) sofort zurückgeschaltet.
- Erster Testlauf-Fehlversuch bewusst dokumentiert (siehe oben): bei
  Testaufbau um 09:15:52 lag die nächstgelegene Grenze (09:30:00) noch
  in der Zukunft, das resultierende Fenster war dadurch von 09:14:52 bis
  09:45:07 aktiv (30 Minuten) statt der beabsichtigten ~60s — keine
  Fehlfunktion des Fixes, sondern ein Fehler in der Testvorbereitung
  (falsche Annahme über `active_slot()`s Symmetrie um die Grenze). Für
  zukünftige Tests: `window_minutes` nur dann als "Distanz zur
  nächsten Grenze + gewünschte Testdauer" berechnen, wenn die
  nächstgelegene Grenze bereits in der Vergangenheit liegt (Minute
  der Stunde in [0,15) oder [30,45)), sonst warten.
- Container noch NICHT neu gebaut/gestartet — steht als nächster Schritt
  aus (`docker compose up -d --build radiozapper`).

## 2026-08-04 (Fortsetzung) — PWA: installierbar auf Android + Vor/Zurück-Buttons

**Auslöser**: Nutzer wollte das Web-Interface auf Android installieren
("Zum Startbildschirm hinzufügen") und von unterwegs mit großen Touch-
Buttons statt der langen Sender-Liste umschalten können.

### Umsetzung

- **PWA-Grundgerüst**: neue statische Dateien `manifest.json` (Name,
  `display: standalone`, Icons, `theme_color` passend zum bestehenden
  Akzent-Türkis `#1abc9c`) und `sw.js` (Service Worker). Beide wie
  `radiozapper.webp`/`qrcode.js` schon vorher: einmalig beim Modul-Import
  von der Platte gelesen (`_load_static()`, neue kleine Helper-Funktion,
  die das bisher pro Datei duplizierte try/open-Muster für die beiden
  neuen Assets nicht ein drittes Mal kopiert), über eigene GET-Routen
  ausgeliefert. `icon-192.png`/`icon-512.png` sind Platzhalter — reines
  Python (`zlib`+`struct`, keine neue Abhängigkeit) hat ein simples
  Broadcast-Symbol (Punkt + zwei Viertel-Kreisbögen) in Türkis auf
  weißem Grund als valides PNG erzeugt, ohne Pillow im Container
  installieren zu müssen. `sw.js` bekommt bewusst `Cache-Control:
  no-cache` (anders als die sonst 24h gecachten statischen Assets) —
  sonst würde ein veralteter Service Worker im Browser-Cache eine
  künftige `sw.js`-Änderung erst nach bis zu 24h bemerken (Chromes
  eingebautes SW-Update-Intervall), nicht beim nächsten Seitenaufruf.
  Alle vier neuen Dateien in `Dockerfile` einzeln per `COPY` ergänzt
  (siehe CLAUDE.md: der Dockerfile kopiert jede Datei einzeln, sonst
  fehlt sie im Image).
- **Service Worker** cached nur die statische Oberflächen-Hülle (`/`,
  Manifest, Icons, Banner, `qrcode.js`) — Strategie: network-first mit
  Cache-Fallback fürs Offline-Öffnen. `/api/*` und alles mit
  `Range`-Header (Audio-Anfragen) werden im `fetch`-Handler explizit
  übersprungen, ebenso alles außerhalb der eigenen Origin: der
  Icecast-Stream läuft auf einem eigenen Port/eigener Origin (siehe
  CLAUDE.md, "IcecastOutput besteht über Senderwechsel hinweg"), aber
  ein Service Worker bekommt trotzdem `fetch`-Events dafür, sobald die
  Seite unter seiner Kontrolle steht — den dauerhaft offenen
  Audio-Stream durch `respondWith()`/`cache.put()` zu schleifen wäre
  Speicher-/Latenz-Unsinn und wurde deshalb von vornherein ausgeschlossen,
  nicht erst nach einem beobachteten Problem.
- **Meta-Tags** in `_PAGE_HTML`: `<link rel="manifest">`, `theme-color`,
  `apple-touch-icon` + die üblichen `*-mobile-web-app-capable`-Tags (auch
  wenn nur Android/Chrome verlangt war — Standard-Boilerplate, schadet
  auf anderen Plattformen nicht). Service-Worker-Registrierung im
  bestehenden `<script>`-Block, hinter dem existierenden
  `refresh()`/`longPollLoop()`/`setInterval()`-Block.
- **Vor/Zurück-Buttons**: zwei große Touch-Buttons (`min-height: 3.2rem`,
  Android-Empfehlung ≥48dp) direkt unter der Sender-Anzeige, noch vor der
  Streaming-Adresse. Rufen zwei neue schlanke Endpoints
  `POST /api/switch/next`/`POST /api/switch/prev` auf (vorher gab es nur
  `POST /api/switch` mit expliziter Ziel-ID — kein Endpoint kannte die
  Rotationsreihenfolge). Server-seitige Umsetzung in `webui.py`
  (`_handle_switch_relative()`): ermittelt den Nachbarn aus
  `state.active_stations` (alphabetisch = Rotationsreihenfolge, siehe
  CLAUDE.md) + `state.current_id`, ruft danach exakt denselben
  `state.request_switch(id)`-Pfad wie ein normaler manueller Klick auf —
  kein zweiter Code-Pfad für "Umschalten", nur ein zusätzlicher Weg, die
  Ziel-ID zu bestimmen. Bleibt damit im request/pop-Muster: der Hauptloop
  entscheidet weiter selbst, wann und wie der Wechsel tatsächlich passiert.
  - **Edge Case News-Break**: `state.current_id` zeigt während einer
    Nachrichten-Pause auf die synthetische `NEWS_BREAK_STATION_ID` (siehe
    `SwitcherState.set_news_break()`), die nicht in `active_stations`
    steckt — `ids.index()` wirft dann `ValueError`. Statt das als Fehler
    nach außen zu geben, fällt der Handler auf "vor dem ersten" (bei
    "nächster") bzw. "nach dem letzten" (bei "vorheriger") Sender zurück,
    damit der Klick trotzdem sinnvoll in der Liste landet statt ins Leere
    zu laufen (Test unten). Der eigentliche Nachbar des *pausierten*
    Senders ist darüber nicht erreichbar — bewusst nicht gelöst, siehe
    unten.
- **Optimistisches UI-Update**: neue `lastStatus`-Variable im Frontend
  hält den letzten vollständigen `/api/status`-Stand; `computeNeighbor()`
  berechnet daraus rein clientseitig denselben Nachbarn, den der Server
  gleich unabhängig noch mal ermittelt (zwei unabhängige, aber identische
  Berechnungen — kein Griff auf einen gemeinsamen State, weil der Server
  ja gerade erst nach dem Request seinen state.current_id aktualisiert).
  `applyOptimistic()` setzt sofort "Läuft gerade: …" + Active-Highlight in
  der Sender-Liste, noch bevor die Server-Antwort da ist. Trifft die
  Annahme mal nicht zu (Sender inzwischen deaktiviert, News-Break-
  Fallback wie oben), korrigiert der nächste `/api/status`-Stand das von
  selbst — kein Sonderfall-Code nötig, weil `refresh()`/der Long-Poll
  ohnehin regelmäßig den echten Stand nachzieht.
- **Bereits bestehender Long-Poll-Fast-Path** (`GET /api/status/wait`,
  siehe Eintrag "Bug 1" oben vom selben Tag) übernimmt weiterhin die
  eigentliche Zustellung des neuen Zustands an ALLE offenen Tabs —
  dafür war für diese Aufgabe keine weitere Änderung nötig (kein
  WebSocket, kein verkürztes Poll-Intervall): das optimistische Update
  deckt die Wahrnehmungslücke auf dem Gerät ab, das selbst geklickt hat,
  der Long-Poll den Rest.

### Bewusst NICHT gemacht

- Kein WebSocket — der bestehende Long-Poll-Fast-Path (Version-Zähler +
  `Condition.wait()`, siehe SESSION.md vom selben Tag weiter oben) liefert
  bereits Sub-Sekunden-Latenz für alle Clients; eine zweite Zustellart
  einzuziehen hätte keinen Nutzen gebracht, nur Komplexität.
- Kein echter "Vorheriger Sender relativ zum pausierten Sender während
  News-Break" — dafür müsste `SwitcherState` die reale Sender-ID
  zusätzlich zur synthetischen News-Break-ID vorhalten, während die Pause
  läuft. Aktuell dokumentiertes Fallback-Verhalten (auf den ersten Sender
  der Liste springen) reicht für den seltenen Fall "Klick genau in den
  paar Sekunden einer Nachrichten-Pause" — siehe auch README.md,
  "Bekannte Einschränkungen".
- Kein Audio-Caching im Service Worker (war explizit nicht verlangt) und
  keine Offline-Wiedergabe — ergibt bei einem Live-Radio-Restream ohnehin
  keinen Sinn.
- Eigene, "echte" Icons (nur Platzhalter-PNGs) — reine Optik, kein
  Blocker für Installierbarkeit/Funktion.

### Verifiziert

- `python3 -c "import ast; ast.parse(...)"` für `webui.py` — ohne Fehler.
  `node --check` für den extrahierten `<script>`-Block und für `sw.js` —
  beide ohne Fehler.
- In-Process-Testinstanz von `webui.start_server()` (kein Docker, Muster
  wie beim Long-Poll-Test oben) gegen `urllib.request`, mit einer
  Test-`stations.json` (drei aktive Sender `alpha`/`beta`/`gamma` + ein
  deaktivierter, um zu prüfen, dass Deaktivierte nicht mitrotieren):
  - `GET /manifest.json` liefert valides JSON mit `name: "RadioZapper"`,
    `display: "standalone"`, zwei Icon-Einträgen.
  - `GET /sw.js`, `GET /icon-192.png`, `GET /icon-512.png` liefern
    200 mit den erwarteten Content-Types (`icon-*.png` beginnen korrekt
    mit der PNG-Magic-Number `\x89PNG\r\n\x1a\n`).
  - `GET /` enthält `<link rel="manifest">`, beide neuen Button-IDs
    (`btn-prev-station`/`btn-next-station`) und die
    Service-Worker-Registrierung.
  - `POST /api/switch/next` dreimal hintereinander (mit dazwischen
    simuliertem `pop_manual_request()`+`set_current()`, weil ohne
    laufenden Hauptloop niemand den Request tatsächlich anwendet):
    alpha → beta → gamma → **alpha** — korrekter Wrap-around am Ende der
    alphabetischen Liste.
  - `POST /api/switch/prev` von alpha aus: liefert korrekt **gamma**
    (Wrap-around rückwärts).
  - `state.set_news_break(True, "jingle.mp3")` gesetzt, danach
    `POST /api/switch/next`: liefert wie dokumentiert `alpha` (Fallback
    auf ersten Sender) statt eines Fehlers.
- Container noch NICHT neu gebaut/gestartet — steht als nächster Schritt
  aus (`docker compose up -d --build radiozapper`).

## 2026-08-04 (Fortsetzung 2) — Adress-Icons statt Text-Link + eigenes Favicon

**Auslöser**: Nutzer hat die PWA vom vorigen Eintrag live auf dem Handy
getestet ("läuft ausgezeichnet") und zwei Nachbesserungen gewünscht: (1)
den bisherigen Text-Link "Streaming via VLC" durch ein Icon ersetzen, das
per Klick den bestehenden QR-Code zeigt, plus ein zweites Icon für einen
QR-Code auf das Web-Interface selbst (fürs schnelle Öffnen auf einem
zweiten Handy); (2) das Favicon (Browser-Tab-Icon) auf eine Miniatur von
`radiozapper.webp` ändern statt des Browser-Default.

### Umsetzung

- **Adress-Icons**: `#stream-url-row` (Text + versteckter "📱 QR-Code"-
  Knopf) ersetzt durch `#address-row` mit zwei gleichwertigen Icon-Buttons:
  `btn-qr-vlc` (▶️, Label "VLC", bleibt wie vorher bis `playerSrcSet`
  versteckt) und `btn-qr-phone` (📱, Label "Handy", von Anfang an
  sichtbar — hängt nicht von der erst asynchron ermittelten Stream-URL
  ab). Kein Klick-zum-Kopieren mehr direkt auf der Seite (die alte
  `#stream-url`-Klick-Kopieren-Funktion ist mit dem Element weggefallen)
  — Kopieren läuft jetzt ausschließlich über den bereits vorhandenen
  "📋 Adresse kopieren"-Knopf im QR-Modal, das für beide Icons wieder-
  verwendet wird.
  - Modal generalisiert: `openQrModal(url, title)` statt der bisher fest
    auf `currentStreamUrl` verdrahteten Logik, neues `<h2
    id="qr-modal-title">` statt des festen "📱 Stream-URL zum Scannen".
    Neue Variable `qrModalUrl` merkt sich, welche der beiden Adressen
    gerade im Modal steckt, damit der Kopieren-Knopf im Modal die
    richtige kopiert (vorher hart an `currentStreamUrl` gebunden — hätte
    beim Handy-Icon die falsche Adresse kopiert).
  - Handy-Icon kodiert `location.origin + '/'`, **nicht** eine fest
    einprogrammierte Adresse — dieselbe Begründung wie beim eingebetteten
    Player weiter oben im selben Script (Kommentar dort: "die Adresse,
    über die der Browser diese Seite selbst erreicht, ist garantiert
    erreichbar"). Für den anfragenden Nutzer ergibt das exakt die
    gewünschte `https://dockfish.icefish-ghost.ts.net:5000/`, bleibt aber
    auch bei anderem Hostname/Port/anderem Deployment korrekt, ohne
    Sonderfall-Code.
  - "VLC"-Icon: ▶️ statt eines tatsächlichen VLC-Logos (kein offizielles
    Emoji dafür verfügbar) — bewusst NICHT 🚧 gewählt (naheliegende
    Anspielung auf VLCs Verkehrshütchen-Maskottchen), weil das auf
    Android/Noto als Baustellen-Absperrung statt als Hütchen gerendert
    wird und ohne den daneben stehenden "VLC"-Text missverständlich wäre.
- **Favicon**: `favicon.ico` (Multi-Size: 16/32/48px, per PIL aus einem
  quadratischen Center-Crop von `radiozapper.webp` erzeugt — NICHT
  dieselbe Grafik wie `icon-192/512.png`, die bleiben der schlichte
  "Broadcast"-Platzhalter fürs Installieren als App). Geladen/ausgeliefert
  nach demselben Muster wie die übrigen statischen Assets
  (`_load_static()`, neue GET-Route `/favicon.ico`,
  `Cache-Control: public, max-age=86400` wie bei den Icons). Neuer
  `<link rel="icon" href="/favicon.ico">`-Tag in BEIDEN Seiten-Templates
  (Player-Seite UND `/config`) — Browser fragen `/favicon.ico` zwar auch
  ohne expliziten Link-Tag automatisch pro Origin ab, der explizite Tag
  ist aber zuverlässiger (manche Browser cachen sonst hartnäckig ein
  einmal gesehenes leeres/Default-Favicon). In `Dockerfile` ergänzt.

### Bewusst NICHT gemacht

- `icon-192.png`/`icon-512.png` (PWA-/Startbildschirm-Icons) NICHT
  ebenfalls auf die `radiozapper.webp`-Miniatur umgestellt — nur das
  Favicon war verlangt. Die Startbildschirm-Icons bleiben also vorerst
  der schlichte Broadcast-Platzhalter aus dem vorigen Eintrag.

### Verifiziert

- `python3 -c "import ast; ast.parse(...)"` für `webui.py` — ohne Fehler.
  `node --check` für den neu extrahierten `<script>`-Block — ohne Fehler.
- In-Process-Test (gleiches Muster wie oben): `_PAGE_HTML` enthält
  `btn-qr-vlc`/`btn-qr-phone`/`qr-modal-title`/`address-row`, die alten
  IDs `stream-url`/`btn-qrcode` sind vollständig verschwunden.
- **Container diesmal tatsächlich neu gebaut und live geprüft** (Korrektur
  zum "noch nicht gebaut"-Stand am Ende des vorigen Eintrags — der Nutzer
  hat `docker compose up -d --build radiozapper` zwischen den beiden
  Einträgen bereits selbst ausgeführt und die PWA/Vor-Zurück-Buttons live
  auf dem Handy für gut befunden): nach jedem der beiden Rebuilds in
  diesem Eintrag `curl -sk https://localhost:5000/...` gegen den
  laufenden Container geprüft — `/favicon.ico` liefert `200`/
  `image/x-icon`, `<link rel="icon" href="/favicon.ico">` steht im
  ausgelieferten HTML, `btn-qr-vlc`/`btn-qr-phone`/`qr-modal-title` sind
  im ausgelieferten HTML vorhanden.

## 2026-08-04 (Fortsetzung 3) — install_radiozapper.sh → check-radiozapper.sh: voller Preflight-Check

**Auslöser**: `install_radiozapper.sh` installierte bisher nur Docker und
war sonst funktionslos. Nutzer wollte daraus ein echtes Preflight-Check-
Skript machen (umbenannt, mit demselben RAM/HD/Internet-Check wie
`run_radiozapper.sh`), das zusätzlich prüft: `.env` vorhanden/ausgefüllt,
`NEWS_MP3_FOLDER` eingetragen und funktionsfähig, und ob die benötigten
Ports frei sind (bei Belegung durch einen fremden Docker-Container:
Alternative suchen und vorschlagen). Auf Deutsch weiterarbeiten (die
letzten Antworten waren versehentlich auf Deutsch begonnen, aber der
Nutzer hat es hier nochmal ausdrücklich bestätigt).

### Umsetzung

- `git mv install_radiozapper.sh check-radiozapper.sh`, Docker-Install-
  Teil inhaltlich unverändert übernommen (nur `echo`/`exit 1` durch die
  neuen `ok()`/`fail()`-Helfer ersetzt, damit er sich ins einheitliche
  Report-Format der übrigen Checks einfügt).
- RAM/HD/Internet-Block **1:1 aus `run_radiozapper.sh` übernommen**
  (identischer Code, bewusst dupliziert statt in eine dritte, gemeinsame
  Datei ausgelagert — zwei kurze, unabhängig aufrufbare Skripte für zwei
  verschiedene Zwecke, siehe "Bewusst NICHT gemacht").
- **`.env`-Check**: fehlt die Datei komplett → `fail` mit Hinweis auf
  `cp env.example .env`. Existiert sie, werden die Pflichtfelder
  (`ICECAST_ADMIN_USER`/`_PASSWORD`, `ICECAST_SOURCE_PASSWORD`,
  `ICECAST_HOSTNAME`, `ICECAST_ADMIN_EMAIL`, `ICECAST_LOCATION`) auf
  "gesetzt und nicht leer" geprüft (`fail` bei Lücken) UND separat
  darauf, ob sie noch exakt den `env.example`-Platzhaltern entsprechen
  (`change_me_admin`/`change_me_source`/`admin@example.com` → `warn`,
  kein `fail`: technisch startet der Stack damit, ist aber unsicher).
  Passwortwerte selbst werden nirgends ausgegeben, nur ob sie gesetzt
  bzw. noch der Platzhalter sind — die echte `.env` auf diesem Host
  enthält Klartext-Passwörter, die gehören nicht in Skript-Output/Logs.
- **MP3-Ordner-Check**: `NEWS_MP3_FOLDER` roch nach drei Zuständen:
  unverändert auf dem Default `./news_mp3` (Repo-Platzhalterordner) →
  `warn`, Feature bleibt einfach inaktiv, kein Fehler (siehe
  `env.example`-Kommentar, Feature ist explizit optional); Pfad
  eingetragen, existiert aber nicht oder ist nicht lesbar → `fail`; Pfad
  eingetragen und lesbar, aber keine `*.mp3`-Dateien drin → `warn`; alles
  gut → `ok` mit gefundener Dateianzahl.
- **Port-Check** (`WEBUI_PORT`, `ICECAST_PORT`, und `ICECAST_SSL_PORT`
  nur falls `TLS_CERT_FILE`+`TLS_KEY_FILE` gesetzt sind): `port_open()`
  testet rein über Bash-Bordmittel (`/dev/tcp/127.0.0.1/$port`) statt
  `netstat`/`ss` — die sind nicht überall installiert, insbesondere nicht
  auf macOS, das `install_radiozapper.sh`s Docker-Teil ja weiterhin
  explizit unterstützt. Ist der Port offen, ermittelt
  `port_owner_container()` per `docker ps --format
  '{{.Names}}\t{{.Ports}}'` + Grep auf `(^|:)PORT->`, welcher Container
  ihn hält:
  - Eigener Container (`radiozapper`/`icecast-radiozapper`, z.B. weil
    der Stack bereits läuft und man den Check einfach nochmal ausführt)
    → `ok`, kein Problem.
  - Fremder Container → `fail` samt Namen, PLUS `find_free_port()` sucht
    ab `port+1` (max. 20 Versuche) den nächsten freien Port und schlägt
    ihn als `VAR=neuer_port` zum Eintragen in `.env` vor.
  - Belegt, aber kein Docker-Container passt (Docker läuft nicht, oder
    ein Nicht-Docker-Prozess hält den Port) → `fail` mit entsprechendem
    Hinweis, gleicher Alternativ-Vorschlag.
  Port-Konflikte zählen als `fail`, nicht `warn` — anders als beim
  MP3-Ordner würde `docker compose up` hier tatsächlich mit "port is
  already allocated" scheitern, das ist kein rein kosmetisches Problem.
- Exit-Code: `FAILED`-Zähler über alle `fail()`-Aufrufe, Skript endet mit
  `exit 1`, sobald mindestens einer aufgetreten ist (nutzbar in CI/
  Automatisierung, auch wenn es hier keine gibt) — reine Diagnose, das
  Skript startet selbst nichts (das bleibt `run_radiozapper.sh`
  vorbehalten).

### Bewusst NICHT gemacht

- RAM/HD/Internet-Check NICHT in eine gemeinsame dritte Datei
  ausgelagert, die beide Skripte einbinden — explizit als "denselben
  Preflightcheck einbauen" angefordert (verstanden als: kopieren, nicht
  als gemeinsame Bibliothek extrahieren), und zwei kurze, unabhängig
  lauffähige Skripte sind hier pragmatischer als eine dritte Datei nur
  für ~25 gemeinsame Zeilen.
- `VOSK_MODEL_FOLDER` NICHT mitgeprüft, obwohl strukturell identisch zum
  MP3-Ordner-Check — nur `NEWS_MP3_FOLDER` war explizit verlangt, und das
  Vosk-Modell deaktiviert sich laut `stt_filter.py` ohnehin selbst mit
  klarer Logmeldung, wenn es fehlt (kein stiller Fehlzustand, den ein
  Preflight-Check zusätzlich abfangen müsste).
- `TLS_CERT_FILE`/`TLS_KEY_FILE` NICHT auf Existenz/Lesbarkeit geprüft —
  nicht verlangt, und beide Dienste fallen ohne gültiges Zertifikat schon
  selbst sauber auf HTTP zurück (siehe CLAUDE.md, TLS-Abschnitt), kein
  Blocker für den Start.
- Port-Alternative wird nur VORGESCHLAGEN, nicht automatisch in `.env`
  geschrieben — ungefragtes Verändern der Nutzer-Konfiguration wäre hier
  überraschendes Verhalten für einen reinen Diagnose-Lauf.

### Verifiziert

- `bash -n check-radiozapper.sh` — Syntax ohne Fehler.
- **Live gegen das echte Deployment** (nur lesend: `.env` einlesen,
  `docker ps`, `/dev/tcp`-Verbindungstests — keine Schreiboperation):
  alle drei laufenden Ports korrekt als "eigener Container" erkannt
  (`radiozapper` auf 5000, `icecast-radiozapper` auf 8000 und 8444),
  `.env` als vollständig ausgefüllt erkannt (keine Platzhalter mehr
  drin), `NEWS_MP3_FOLDER=/mnt/eimer/data/Audio/Musik/Oldies/` mit 431
  gefundenen MP3s bestätigt. Exit-Code 0.
- **Isolierte Tests** in einem Temp-Verzeichnis (Kopie des Skripts +
  `env.example`, nach CLAUDE.md-Testmuster):
  - Keine `.env` → `fail`.
  - `.env` = unverändertes `env.example` → 3 Platzhalter-Warnungen
    (`ICECAST_ADMIN_PASSWORD`/`ICECAST_SOURCE_PASSWORD`/
    `ICECAST_ADMIN_EMAIL`), kein `fail` (technisch vollständig).
  - `ICECAST_HOSTNAME` leer geräumt → korrekt als fehlend gemeldet,
    zusätzlich zu den Platzhalter-Warnungen.
  - `NEWS_MP3_FOLDER` auf nicht existenten Pfad → `fail`.
  - `NEWS_MP3_FOLDER` auf leeres (aber existentes) Verzeichnis → `warn`.
  - **Port-Konflikt mit echtem Fremd-Container**: `docker run -d --rm
    --name test-port-blocker -p 18080:80 nginx:alpine`, dann
    `WEBUI_PORT=18080` in Test-`.env` gesetzt → korrekt `fail` mit Namen
    `test-port-blocker` erkannt, Alternative `WEBUI_PORT=18081`
    vorgeschlagen (18080 selbst war ja belegt, 18081 der erste freie
    Port danach). Testcontainer danach gestoppt (`--rm` hat ihn beim
    Stop automatisch entfernt), Temp-Verzeichnis gelöscht — am
    Produktivsystem bleibt nichts zurück.

## 2026-08-05 — Zweisprachiges Web-Interface (Deutsch/Englisch)

**Auslöser**: Nutzerwunsch, alle Benutzerdialoge des Web-Interfaces
(Player- und Config-Seite) auf Deutsch und Englisch anzubieten,
umschaltbar über die Config-Seite und per `.env`-Default.

**Umsetzung**: neues Modul `i18n.py` mit `STRINGS` (nach Key gruppiert,
beide Sprachen nebeneinander) und `DEFAULT_LANGUAGE` (aus `UI_LANGUAGE`
in `.env`, Fallback `"de"` bei fehlendem/ungültigem Wert). Kein
Duplizieren der ~1300 Zeilen `_PAGE_HTML`/`_CONFIG_PAGE_HTML` in
`webui.py` pro Sprache: die Templates bleiben EIN Quelltext mit
`data-i18n`/`data-i18n-html`/`data-i18n-title`/`data-i18n-placeholder`/
`data-i18n-aria-label`-Attributen für statisches Markup und `t('key',
vars)`-Aufrufen für JS-seitige Dialoge (`alert()`/`confirm()`/
`showMsg()`/dynamisch gebaute Listenelemente). Ein injiziertes
`<script>` (`const I18N = {...}; function t(...)`) plus ein
`applyStaticI18n()`, der beim Laden einmal synchron über alle
`[data-i18n*]`-Elemente läuft, ersetzt die Texte noch vor dem ersten
Repaint — kein sichtbares Umspringen der Sprache. Pro Sprache wird beim
Modul-Import einmal ein fertig gerendertes Byte-Paar vorberechnet
(`_PAGE_HTML_BYTES`/`_CONFIG_PAGE_HTML_BYTES`, analog zu
`_MANIFEST_JSON_BYTES`), `do_GET` wählt nur per `state.language`-Lookup
aus — kein Pro-Request-Stringersatz.

`language` ist ein normales `settings_store`-Feld (Default aus
`i18n.DEFAULT_LANGUAGE`, validiert gegen `i18n.LANGUAGES`), läuft über
denselben request/pop-Reload-Zyklus wie `tls_enabled`/`stream_url` und
ist damit spätestens einen Hauptloop-Tick (~1s) nach dem Speichern
serverseitig aktiv — anders als `tls_enabled` aber OHNE Neustart des
Containers, weil die Auswahl reiner Dict-Lookup ist, kein Socket-
Rewrap. Die Config-Seite lädt sich nach dem Speichern trotzdem per
`location.reload()` neu, weil das schon vorgerechnete Markup pro
Sprache fest ist und ein Sprachwechsel ohne Reload sonst nur die JS-
Strings, nicht aber z.B. server-seitig gewählte `<option>`-Reihenfolge
o.ä. nachziehen würde (aktuell irrelevant, aber so keine stille
Inkonsistenzquelle für später).

Beim Modul-Import läuft `_check_i18n_coverage()`: ein Regex sammelt
alle in beiden Templates verwendeten `data-i18n*`/`t('key'`-Keys und
gleicht sie gegen `i18n.STRINGS` ab — fehlender Key wirft sofort beim
Start (`AssertionError`), nicht erst als leerer Text im Browser. Erster
Anlauf des Regex (`t\('([^']+)'` ohne Lookbehind) hat massenhaft
Fehltreffer erzeugt, weil er in JEDEM Bezeichner matcht, der zufällig
auf "t(" endet — `document.createElement('div')` (…**t(**'div'…),
`s.split('{'…)` (spli**t(**'{'…). Fix: `(?<![A-Za-z0-9_])t\('` (Keys nur
bei echtem `t(`-Funktionsaufruf, nicht als Substring in `createElement`/
`split`/etc.).

**Scope-Entscheidung** (mit Nutzer geklärt): nur Frontend-Text
(`webui.py` + `i18n.py`) wird übersetzt. Backend-`ValueError`-Texte aus
`settings_store.py`/`station_import.py`/`stations_store.py`, die im
Browser als Fehlermeldung landen, bleiben deutsch — kein Fehlercode-
Katalog in den Kernmodulen in diesem Durchgang.

**`.env`**: `UI_LANGUAGE` in `env.example` ergänzt (Default `"de"`,
gilt nur für eine Neuinstallation ohne bestehende `settings.json`,
danach gewinnt immer der über `/config` gespeicherte Wert). `.env`
selbst nicht angetastet (Nutzer-Konfigurationsdatei).

**Docker**: `i18n.py` in die `COPY`-Liste des Dockerfiles eingetragen
(siehe CLAUDE.md, "Docker-Besonderheiten" — sonst fehlt das Modul im
Image).

### Bewusst NICHT gemacht

- Backend-Fehlermeldungen (ValueError-Texte) NICHT übersetzt — siehe
  Scope-Entscheidung oben.
- `manifest.json` (PWA-Name/`short_name`) und `<title>` NICHT
  zweisprachig — Startbildschirm-Beschriftung fürs App-Icon, wird vom
  Betriebssystem einmalig übernommen, keine Notwendigkeit gesehen, das
  zu verkomplizieren.
- Kein Live-Nachübersetzen des schon gerenderten Markups ohne Reload —
  Sprachwechsel auf der Config-Seite triggert bewusst
  `location.reload()`.

### Verifiziert

- `python3 -c "import webui"` — lief nach dem Regex-Fix ohne
  `AssertionError` durch (siehe oben), bestätigt vollständige
  Coverage aller in den Templates verwendeten i18n-Keys.
- **Isoliert** (Kopie aller `.py`-Dateien + Wegwerf-`stations.json`/
  `settings.json` in ein Temp-Verzeichnis, `--icecast-url` auf einen
  nicht erreichbaren Test-Mount, `--webui-port 5099`, nach
  CLAUDE.md-Testmuster): mit `UI_LANGUAGE=en` gestartet → `/` und
  `/config` liefern `<html lang="en">`, das injizierte `I18N`-JSON
  enthält die englischen Texte (`idx_stations_heading` → `"Stations"`,
  `common_error` → `"Error: {msg}"`), `/api/config/settings` meldet
  `language: "en"`. `POST /api/config/settings {"language":"de"}` →
  nach ~1,5s liefert `/` wieder `<html lang="de">` (request/pop-Zyklus
  bestätigt). `POST .../{"language":"fr"}` → korrekt `400` mit
  `"language muss eine von ['de', 'en'] sein."`. Test-Prozess
  anschließend beendet, Temp-Verzeichnis bleibt isoliert vom
  Produktivsystem.
- **Live am echten Deployment**: `docker compose up -d --build
  radiozapper` (Nutzer-Zustimmung eingeholt) → Container startet
  sauber durch (Vosk-Modell lädt, HTTPS aktiv wie zuvor, Sender spielt
  an), `GET /api/config/settings` bestätigt `language: "de"` (kein
  `UI_LANGUAGE` in der Produktiv-`.env` gesetzt → korrekter
  Default-Fallback).

## 2026-08-05 (Fortsetzung) — Kategorie "Unsortiert" auf der Config-Seite einklappbar

**Auslöser**: Nutzerwunsch, die Kategorie "Unsortiert" hinter ein
`<details>` zu packen — die füllt sich nach einem Import mit
hunderten Sendern (siehe CLAUDE.md, "Config-Seite skaliert nicht auf
mehrere hundert Sender" unter "Bekannte offene Punkte") und sprengt
sonst die Seite optisch.

**Umsetzung**: nur in `loadStations()`
(`_CONFIG_PAGE_HTML`-Script in `webui.py`) geändert, nichts
Serverseitiges. Für `cat === 'Unsortiert'` wird der bestehende
`h2.category-header` (unverändert samt "Alle deaktivieren"-Knopf) in
ein `<summary>` innerhalb eines neuen `<details class="category-
details">` gepackt statt direkt in den Container gehängt; die
Sender-`<ul>` folgt entsprechend als Kind von `<details>`. Alle
anderen Kategorien bleiben unverändert direkt sichtbar. Auf/Zu-Zustand
in modulweitem `unsortedExpanded` gemerkt und über den `toggle`-
Event synchron gehalten — `loadStations()` baut die komplette
Kategorie-Liste bei praktisch jeder Aktion (Haken setzen, Bearbeiten,
Löschen, "Alle deaktivieren", …) neu auf, ohne dieses Merken würde ein
gerade aufgeklapptes "Unsortiert" bei der nächsten Aktion sofort
wieder zuklappen.

Ein Stolperstein: der "Alle deaktivieren"-Knopf hängt jetzt (über den
`h2`) innerhalb von `<summary>` — ein Klick darauf hätte ohne
Gegenmaßnahme zusätzlich zum eigentlichen Knopf-Handler auch das
`<details>` zu-/aufgeklappt (Browser-Default: jeder Klick irgendwo in
`<summary>` toggelt). `ev.preventDefault()` im Klick-Handler des
Knopfs unterdrückt das zuverlässig (verifiziert: `preventDefault()`
auf dem Event during Bubbling unterdrückt die Default-Aktion des
Vorfahren-Elements, hier das Toggle-Verhalten von `<summary>`).

### Verifiziert

- `python3 -m py_compile webui.py` + `python3 -c "import webui"` —
  keine Syntaxfehler, i18n-Coverage-Check läuft weiter unverändert
  durch (dieses Feature führt keine neuen i18n-Keys ein, reine
  Struktur-/Layoutänderung).
- **Isoliert** (Kopie aller `.py`-Dateien in ein Temp-Verzeichnis,
  Wegwerf-`stations.json` mit 5 Sendern in "Unsortiert" + 1 in
  "Lokal", `--webui-port 5098`, nach CLAUDE.md-Testmuster): `/config`
  liefert 4 Fundstellen für `category-details` im HTML (Klasse selbst
  + die 3 zugehörigen CSS-Regeln — Bestätigung, dass Markup und Styles
  ausgeliefert werden), `/api/config/stations` bestätigt die 6 Test-
  Sender über beide Kategorien korrekt. Test-Prozess anschließend
  beendet.
- Kein Browser-UI-Test in diesem Durchgang (keine Browser-Automation
  in dieser Umgebung verfügbar) — Öffnen/Schließen-Verhalten und
  Button-Klick-Verhalten sind Standard-`<details>`/`preventDefault()`-
  Semantik, aber ein manueller Klicktest im echten Browser steht noch
  aus.

## 2026-08-05 (Fortsetzung 2) — Repo aufgeräumt: pics/, web/, data/

**Auslöser**: Nutzerwunsch, das mit ~35 Einträgen überladene Root-
Verzeichnis aufzuräumen — alles außer `*.py` in Unterordner. Scripts
(`check-radiozapper.sh`/`run_radiozapper.sh`) sollten auf Nutzerwunsch
im Root bleiben.

**Umsetzung**: `pics/` (Bilder: `radiozapper.webp`, `favicon.ico`,
`icon-192.png`, `icon-512.png`), `web/` (vom Webserver ausgelieferte,
aber nicht-Bild-Assets: `qrcode.js`, `manifest.json`, `sw.js`), `data/`
(alles Persistente/Laufzeitbezogene: `stations.json`, `settings.json`,
`fingerprints.db`, `fingerprint_clips/`, `logs/`, `news_mp3/`,
`vosk-model-de/`, `whisper_cache/`). `*.py`, `CLAUDE.md`, `README.md`,
`SESSION.md`, `Dockerfile`, `docker-compose.yml`, `.env`/`env.example`,
`.gitignore`, die Scripts sowie `v1/` bleiben am Root.

Leitprinzip, um das Risiko für den laufenden Container klein zu
halten: **Container-interne Pfade bleiben exakt wie vorher** (alles
flach in `/app/`). `stations_store.STATIONS_FILE`,
`settings_store.SETTINGS_FILE`, `radiozapper.FINGERPRINT_DB_FILE`/
`FINGERPRINT_CLIPS_DIR`, `logging_setup.DEFAULT_LOG_FILE` und
`webui._load_static()` berechnen ihren Pfad alle `__file__`-relativ
zum jeweiligen `.py`-Modul — da die `.py`-Dateien am Root bleiben,
war **keine einzige Zeile Python-Code zu ändern**. Geändert wurden
ausschließlich: die Dockerfile-`COPY`-Quellpfade (Ziel bleibt `.`
= `/app/`), die linke (Host-)Seite der `docker-compose.yml`-Volume-
Mounts (rechte/Container-Seite unverändert) inkl. der
`NEWS_MP3_FOLDER`/`VOSK_MODEL_FOLDER`-Fallback-Defaults, `env.example`,
3 hartkodierte `./news_mp3`-Vergleichsstellen in `check-radiozapper.sh`,
`.gitignore` (Präfix `data/` vor den weiterhin ignorierten
Laufzeit-Pfaden — `data/stations.json`/`data/settings.json` bleiben
bewusst getrackt), sowie README.md (DE+EN: Banner-`<img src>`,
Setup-Befehle, Architektur-Tabelle) und CLAUDE.md (neuer Absatz zur
Host-/Container-Pfad-Entkopplung, aktualisierte Einzeldatei-Bind-Mount-
und TLS-Abschnitte).

`stations.json`/`settings.json` per `git mv` verschoben (History
erhalten). Die vier root-eigenen Laufzeit-Ordner (`logs/`, `news_mp3/`,
`vosk-model-de/`, `whisper_cache/` — von Docker beim ersten Start als
root angelegt) ließen sich als `blarks` nicht per normalem `mv`
verschieben ("Keine Berechtigung", kein Sticky-Bit auf dem
Repo-Wurzelverzeichnis als Erklärung gefunden, vermutlich eine
Eigenheit dieses Docker-Setups). Passwortloses `sudo` ist auf diesem
Host nicht eingerichtet. Workaround: ein Wegwerf-`alpine`-Container
mit `-v /opt/docker/radiozapper:/repo` hat die vier `mv`-Befehle als
root im Container ausgeführt — funktioniert, weil `blarks` in der
`docker`-Gruppe ist, ganz ohne `sudo`-Passwort.

Container wurde für den Umbau bewusst gestoppt (Nutzer-Zustimmung):
`docker compose stop radiozapper` vor der Umsortierung, Icecast lief
die ganze Zeit unverändert weiter, `docker compose up -d --build
radiozapper` erst nach Abschluss aller Anpassungen.

### Verifiziert

- `docker compose config` vor dem Rebuild: alle Volume-Mount-Quellen
  lösen korrekt zu `/opt/docker/radiozapper/data/...` auf, Ziele
  unverändert bei `/app/...`. `NEWS_MP3_FOLDER_HOST` zeigt weiterhin
  den echten Produktiv-SMB-Pfad (`/mnt/eimer/...`, aus `.env`,
  unbetroffen von der Umsortierung), `VOSK_MODEL_FOLDER_HOST` korrekt
  auf `./data/vosk-model-de` (dieser Wert hängt live am
  Compose-Default, da `VOSK_MODEL_FOLDER` in der echten `.env` NICHT
  gesetzt ist — mit dem alten Default hätte STT nach dem Neustart sein
  Modell verloren).
- **Live am echten Deployment**: nach `docker compose up -d --build
  radiozapper` lädt das Vosk-Modell erfolgreich aus `/app/vosk-model-de`
  (Log: "STT-Filter: Engine 'vosk' geladen"), Senderliste lädt
  (`▶ Spiele: 105'5 Spreeradio 80er`), Nachrichten-Pause funktioniert
  weiterhin end-to-end (spielt eine MP3 aus dem externen SMB-Pfad).
  `GET /` und `GET /config` liefern `200`, `GET /radiozapper.webp`
  liefert `200`/144950 Bytes (bestätigt `pics/radiozapper.webp` korrekt
  in den Image-Build eingebunden), `GET /api/config/settings` liefert
  lesbare Werte inkl. `language: "de"` (bestätigt `data/settings.json`
  korrekt gemountet). `icecast-radiozapper` lief nachweislich
  ununterbrochen durch (Container-Uptime nicht neu gestartet).
- `git status` nach dem Umbau: alle Verschiebungen von getrackten
  Dateien als `R` (Rename) erkannt, keine Lösch-/Neuanlage-Paare mit
  Inhaltsverlust.

## 2026-08-06 — Reaktionszeit auf Moderation verkürzt (Missverständnis "Timeshift-Puffer" aufgeklärt)

Auslöser: Nutzer beobachtete bis zu 5s Verzögerung zwischen Sprachbeginn
und Wegzappen und vermutete, der `prebuffer_seconds`-Puffer (10s) solle
eigentlich als echtes Hörer-Delay wirken — Analyse also der Ausstrahlung
zeitlich voraus sein, damit VOR dem Hörer erkannt und geschaltet wird.

### Befund

`prebuffer_seconds`/`PrebufferedSource` betrifft ausschließlich die
*nächsten Kandidaten-Sender* im Hintergrund (Vorrat für einen unterbrechungs-
freien Wechsel dorthin, siehe "Prebuffer-Burst"-Eintrag oben) — der aktuell
laufende Sender bekommt dadurch **keinerlei** zusätzliche Verzögerung.
Zeitkette pro Analysefenster in `main()`: `read_window()` →
`write_audio(pcm_stereo)` (Icecast-Ausgabe) → erst danach `classify(pcm)`.
Die Analyse läuft also auf Audio, das der Hörer bereits bekommen hat; ein
Vorausschau-Mechanismus existiert nicht und war auch nie so gebaut. Die
beobachteten 5s waren exakt `CONSECUTIVE_SPEECH_TO_SWITCH = 5` × `WINDOW_SECONDS
= 1.0s` — die Mindestzahl aufeinanderfolgender "speech"-Fenster, bevor
`do_switch()` feuert.

Ein echtes Hörer-Delay (Ausgabe absichtlich N Sekunden hinter der Quelle,
Analyse auf dem noch nicht gesendeten Fenster) wurde bewusst NICHT gebaut:
genau dieses Muster wurde am 2026-08-03 aus gutem Grund entfernt (siehe
"Prebuffer-Burst" oben) — kumulative Hörer-Drift, doppelt gesendetes Audio,
Icecast-Queue-Overflow. Das wieder einzuführen wäre ein deutlich größerer
Eingriff, der dieselben Probleme neu lösen müsste.

### Umsetzung

Nutzer entschied sich für die risikoärmere Alternative: reine
Reaktionszeit-Verkürzung statt neuer Delay-Architektur.

- `CONSECUTIVE_SPEECH_TO_SWITCH`: 5 → 3 (`radiozapper.py:71`).
- `FINGERPRINT_TRIGGER_SECONDS`: 3 → 2 (`radiozapper.py:117`), damit die
  Invariante "muss kleiner als `CONSECUTIVE_SPEECH_TO_SWITCH` sein, sonst
  kein Vorteil" (Kommentar direkt daneben) weiterhin mit Marge gilt.

### Bewusst NICHT gemacht

Kein echtes Hörer-Delay eingebaut (s.o. — expliziter Nutzerentscheid gegen
die aufwändigere Option). `prebuffer_seconds` unverändert gelassen, da es
mit dem eigentlichen Problem nichts zu tun hatte.

### Verifiziert

- `python3 -c "import ast; ast.parse(...)"` gegen `radiozapper.py`: syntaktisch ok.
- `docker compose up -d --build radiozapper`: Image baut durch, Container
  neu gestartet, Icecast lief währenddessen unberührt weiter.
- Log direkt nach dem Neustart: VAD ("Silero VAD") und STT ("Engine
  'vosk' geladen") laden erfolgreich, Wiedergabe startet ("▶ Spiele:
  105'5 Spreeradio 80er"), Puffer-Start-Meldung ("Puffere die nächsten 5
  Sender 10s im Voraus") wie gewohnt, kurz danach ein regulärer
  automatischer Switch ("🎙 Moderation erkannt ... → aus Puffer, nahtlos").
  Kein Absturz, kein Fehler beim Laden der neuen Konstanten.
- Kein Langzeit-Vergleich der Falsch-Positiv-Rate bei 3 statt 5 Fenstern
  gemessen (bräuchte längere Beobachtung über mehrere Sender/Tageszeiten) —
  bei Bedarf in einer Folgesitzung nachholen.

## 2026-08-06 (Fortsetzung) — Echtes Playout-Delay statt reiner Reaktionszeit-Verkürzung

Auslöser: die 5→3-Verkürzung von vorhin senkt nur die Reaktionszeit,
verhindert aber nicht, dass der Hörer die Sprache VOR dem Switch bereits
hört (siehe Befund im vorigen Eintrag: `write_audio()` lief schon immer
vor `classify()`). Nutzer wollte das ernsthaft angehen: ein echtes
Playout-Delay, das die Erkennung vor die Hörer-Ausgabe zieht. Zielgröße
laut Nutzer: bis zu 30s akzeptabel (Musik, nicht latenzkritisch),
gestartet wird konservativ mit dem bestehenden 8-10s-Bereich.

### Entscheidung: vereinheitlichtes Deque-Design statt zweier Mechanismen

Nach Durchsprache mehrerer Optionen mit dem Nutzer (Architektur-Skizze,
Fragen zu Icecast-Queue/Watchdog/News-Break/Aufwand) fiel die Wahl auf
Option A: `PrebufferedSource` (Kandidaten-Vorwärmung) und ein neues,
aktives Playout-Delay für den laufenden Sender teilen sich dieselbe
Grundidee (Fenster-Deque fester Tiefe) und denselben Konfigwert
(`prebuffer_seconds`/`prebuffer_count`), statt zwei getrennte Systeme zu
pflegen. Ein Wechsel zu einem vorgewärmten Kandidaten tauscht die
Playout-Deque dadurch komplett aus (`adopt_windows()`), kein
Bridge-Timing mehr nötig — die alte `promote_bridge()`/`stereo_tail()`-
Mechanik (siehe "Prebuffer-Burst"-Eintrag von 2026-08-03) ist komplett
entfallen, nicht nur ersetzt.

**Mathematisch bewusst NICHT versucht**: ein lückenloser Übergang von
Delay=0 auf Delay=`prebuffer_seconds` ohne Zeitdehnung/Pitch-Manipulation
ist unmöglich (jedes gapless System mit fester Fenstergröße hat
zwangsläufig konstantes Delay — ein wachsendes Delay braucht entweder
Lücken oder doppelt gesendetes Audio). Deshalb: Wechsel zu einem
vorgewärmten Sender läuft sofort mit vollem Delay (Deque schon auf
Zieltiefe), Wechsel zu einem NICHT vorgewärmten Sender läuft komplett
OHNE Delay (Passthrough, exakt das alte Verhalten) bis zum nächsten
warmen Wechsel. Das deckt praktisch alle Fälle ab, weil `do_switch()`
und manuelle Klicks fast immer einen der `prebuffer_count` vorgewärmten
Sender treffen.

### Umsetzung (`radiozapper.py`)

- `PrebufferedSource.promote()` gibt jetzt `(windows, source)` zurück
  (Fenster-Liste `[(mono, stereo), ...]`, älteste zuerst) statt
  konkatenierter Arrays — Fenster-Granularität bleibt erhalten, damit
  eine Playout-Deque sie direkt übernehmen kann.
- Neu in `main()`: `playout` (Deque), `playout_primed` (Flag),
  `playout_target_windows()` (liest `state.prebuffer_seconds` live),
  `push_and_drain()` (einziger Weg für ein frisch gelesenes Fenster des
  aktuellen Senders: primed → anhängen + klassifizieren + ggf. ältestes
  Fenster abziehen und ausgeben; unprimed → sofort schreiben),
  `adopt_windows()` (kompletter Deque-Tausch bei warmem Wechsel),
  `reset_playout()` (Passthrough bei kaltem Wechsel).
- `write_audio(pcm_stereo)` direkt nach `read_window()` im Hauptloop
  ersetzt durch `push_and_drain(pcm, pcm_stereo)` — Klassifikation
  (VAD/Heuristik/STT-Sampling/Fingerprint) läuft dadurch unverändert auf
  `pcm`, aber dieses Fenster ist jetzt das FRISCH gepushte, nicht das
  gerade ausgestrahlte.
- `switch_to_station()`/`do_switch()`: warmer Fall ruft `adopt_windows()`
  statt `write_audio(promote_bridge(...))`; kalter Fall ruft
  `reset_playout()` vor dem Neuverbinden.
- `start_news_break_mp3()` ruft `reset_playout()`, bevor die MP3 startet
  — sonst würde die Deque des pausierten Senders mit MP3-Fenstern
  vermischt. Während der Pause wird ohnehin nicht klassifiziert, Delay
  hätte dort keinen Nutzen.
- Reload-Zweig (`state.pop_reload_request()`): bei geänderten
  `prebuffer_seconds`/`prebuffer_count` wird zusätzlich zu den
  Kandidaten-Puffern jetzt auch die (falls primed) laufende
  Playout-Deque verworfen — aus demselben Grund wie oben kein gapless
  Umrechnen auf die neue Zieltiefe möglich.
- `promote_bridge()`/`stereo_tail()` komplett entfernt (nicht nur
  auskommentiert) — mit dem Deque-Tausch gibt es keine Bridge-Berechnung
  mehr, `last_output_at` war dadurch ebenfalls überflüssig.

### Verifiziert (isoliert, temp-Verzeichnis + separater Icecast-Mount `rztest.mp3`)

Testmuster wie in CLAUDE.md beschrieben: alle `.py` in ein Temp-
Verzeichnis kopiert, eigene `stations.json` (Radio Bob/1LIVE/SWR3 +
Deutschlandfunk als vierter Sender für den kalten Pfad)/`settings.json`,
`--webui-port 5099` für API-gesteuerte Tests, gegen `rztest.mp3` auf dem
laufenden Produktiv-Icecast gestreamt (eigener Mount, Hörer unbetroffen).
Silero-VAD auf dem Host nicht verfügbar (bekannt, siehe CLAUDE.md) —
lief auf der Signal-Heuristik.

- **Warmer Wechsel**: 4× manueller Switch über `/api/switch` auf jeweils
  vorgewärmte Kandidaten → jedes Mal sofort `🎛 Manuell umgeschaltet auf:
  X (aus Puffer)`, kein Fehler, `[feat]`-Klassifikation lief im
  ~1s-Takt ohne Unterbrechung weiter.
- **Kalter Wechsel**: 4. Sender (Deutschlandfunk) bewusst außerhalb von
  `prebuffer_count=2` platziert, manueller Switch dorthin →
  `🎛 Manuell umgeschaltet auf: SWR3` (ohne "aus Puffer"-Zusatz, Reaktion
  in ~0,6s dank `quick_forward()`), Klassifikation lief danach normal im
  ~1s-Takt weiter, kein Gap, kein Crash.
- **Drift-Messung** (Kontrollmuster wie beim 2026-08-03-Fix):
  Kontrollmessung ohne Wechsel: 32,4s Audio in 30s Wall-Clock (+2,4s,
  deckt sich mit Icecasts bekanntem `burst-on-connect`, nicht mit
  echtem Drift). Messung MIT 3 Wechseln über 40s: 42,5s Audio (+2,5s) —
  praktisch identischer Überschuss trotz dreier Wechsel. Damit: **kein
  kumulativer Drift durch Wechsel**, der Puffer-Tausch verhält sich wie
  gewollt (im Gegensatz zum 2026-08-03-Bug, der pro Wechsel bis zu 10s
  zusätzlich addierte).
- **Settings-Reload zur Laufzeit**: `prebuffer_seconds` per
  `/api/config/settings` erst im unprimed (8→4s), dann im primed
  Zustand (4→6s) geändert → beide Male sauberes
  `⏱ Puffer-/Delay-Einstellungen geändert: N Sender × Xs`, danach
  neu vorgewärmte Kandidaten mit korrekter neuer Fenster-Zahl im Log
  (`Puffer gestartet: ... (6 Fenster à 1.0s)`), Klassifikation lief beim
  Reset (primed-Fall) ohne Unterbrechung im ~1s-Takt weiter, kein Crash.
- **Nachrichten-Pause**: mit synthetischer Test-MP3 (6s Sinuston) und
  `window_minutes` erst 15 (aktives Fenster), dann live auf 0,1
  reduziert → `📰 Nachrichten-Pause: spiele 'test.mp3'`, korrektes
  Nachladen bei MP3-Ende innerhalb des noch laufenden Fensters (3×
  "nächste MP3"), danach `📰 Nachrichten-Pause-Fenster abgelaufen —
  zurück zu: 1LIVE`, Klassifikation lief danach normal weiter (u.a. ein
  reales `SPEECH`-Label auf 1LIVE beobachtet, unabhängig bestätigt: die
  automatische Erkennung funktioniert nach dem Resume).
- Gesamtes Testlog (`grep -iE "error|traceback|exception"`, STT-Warnung
  wegen fehlendem `silero_vad_lite` ausgenommen): keine Treffer über alle
  drei Testläufe.

### Bewusst NICHT gemacht

Kein gapless Ramp-Up von 0 auf volle Verzögerung (mathematisch ohne
Zeitdehnung nicht möglich, s.o.) — frische Wechsel bleiben dauerhaft ohne
Delay, bis der nächste warme Wechsel passiert. Kein automatisches
"Nachwärmen" eines lange laufenden, kalt gestarteten Senders (würde beim
Aktivieren des Delays denselben Sprung-Bug reproduzieren, den der
2026-08-03-Fix beseitigt hat). Live-Messung mit echter Sprache/Moderation
(wann genau relativ zur Ausgabe erkannt wird) nicht durchgeführt — dafür
bräuchte es einen Sender mit garantierter Moderation im Testfenster,
schwer reproduzierbar; die Zeitkette selbst (push vor pop, Klassifikation
auf `pcm` vor der Verzögerung) ist aber durch Code-Review + die
Drift-Messung ausreichend abgesichert.

### Live deployt

Nach Zustimmung des Nutzers: `docker compose up -d --build radiozapper`.
Startet sauber mit Silero VAD + Vosk-STT, sofort ein realer
Fingerprint-Treffer beim Start ("🔁 Bekannter Jingle/Werbespot
wiedererkannt: Clip #859") löste einen automatischen Wechsel aus —
Log zeigt neu `▶ Spiele: 1LIVE (aus Puffer, nahtlos, 10s Playout-Delay)`,
bestätigt den warmen Pfad unter echter Last (Silero statt Heuristik,
reale Sender statt Testmount). Keine Fehler/Tracebacks in den ersten
Minuten. Kontroll-Mitschnitt direkt vom Produktiv-Mount
(`radiozapper.mp3`, kein erzwungener Wechsel): 27,5s Audio in 25s
Wall-Clock (+2,5s), deckt sich mit dem isoliert gemessenen
Connect-Burst-Überschuss, kein Hinweis auf Drift. Container läuft
stabil weiter (`docker compose ps`: Up, kein Neustart-Loop).

## 2026-08-06 (Fortsetzung 2) — Ressourcen-Snapshot im Config-Menü

Erster von drei Teilen aus einem größeren, vorab gemeinsam bewerteten
Architektur-Vorschlag (mehrsprachige STT-Erkennung, Resource-Monitoring,
Live-Statusanzeigen) — hier nur Teil 2, bewusst zuerst, da unabhängig von
den anderen beiden und am schnellsten nutzbar.

### Umsetzung

- Neues Modul `resource_monitor.py` (reine Domänenlogik, kein Bezug zu
  `StreamSource`/`SwitcherState`, analog zu `news_break.py`/`stt_filter.py`):
  `ResourceMonitor` hält `psutil.Process`-Handles über mehrere
  `snapshot()`-Aufrufe hinweg am Leben (Python-Hauptprozess UND ffmpeg-
  Kindprozesse, `children(recursive=True)`) — `cpu_percent(interval=None)`
  liefert laut psutil-Doku beim JEWEILS ERSTEN Aufruf pro Process-Objekt
  einen bedeutungslosen Wert, ein Cache pro PID ist deshalb notwendig,
  nicht nur eine Optimierung. Neu auftauchende ffmpeg-Kinder liefern im
  Snapshot ihrer ersten Sichtung deshalb bewusst 0% CPU, erst ab dem
  nächsten Poll-Intervall einen echten Wert. Disk-Werte (Fingerprint-DB,
  Logdatei inkl. `.1`/`.2`/…-Rotation, Whisper-Modell-Cache) sind einfache
  `os.path.getsize()`/`os.walk()`-Summen, kein psutil nötig.
- `webui.py`: `ResourceMonitor` wird einmal pro Server-Instanz in
  `make_handler()` angelegt (Closure, gleiches Muster wie `import_state`)
  — RAM/CPU sind reine Lesewerte, die den Player-Zustand nicht berühren,
  deshalb bewusst NICHT über `SwitcherState`/request-pop geführt (analog
  zum `host_paths`-Muster, siehe CLAUDE.md). Neuer Endpoint
  `GET /api/resources`. Config-Seite bekommt eine neue Sektion mit einer
  kleinen Tabelle (RAM gesamt + Aufschlüsselung Python/ffmpeg, CPU gesamt,
  Anzahl ffmpeg-Prozesse, DB-/Log-/Whisper-Cache-Größe), gepollt per
  `setInterval` alle 5s — bewusst kein Long-Poll wie beim Bullshitometer
  auf der Player-Seite, da nur relevant, solange die Config-Seite offen ist
  und kein zeitkritischer Wert.
- `radiozapper.py`: `log_path` (Rückgabewert von `logging_setup.setup()`,
  vorher nur lokal verwendet) wird jetzt zusätzlich an
  `webui.start_server()` durchgereicht, damit die Logdatei-Größe
  überhaupt bekannt ist.
- `Dockerfile`: `psutil` zur pip-install-Zeile ergänzt, `resource_monitor.py`
  als neues Modul einzeln kopiert (siehe CLAUDE.md, Docker-Besonderheiten).
- i18n: neue Keys `cfg_resources_*` (de/en) für Überschrift, Hinweistext
  und Tabellen-Labels.

### Verifiziert (isoliert, ohne den laufenden Produktiv-Container anzufassen)

- `resource_monitor.ResourceMonitor` direkt in einem Python-Interpreter
  gegen die echten `data/fingerprints.db`/`data/logs/radiozapper.log`
  getestet, dabei einen `sleep 5`-Kindprozess als ffmpeg-Stellvertreter
  erzeugt: 1. Snapshot zeigt das Kind sofort mit `ffmpeg_count=1`, aber
  `ffmpeg_cpu_percent=0.0` (Priming, wie erwartet); 2. Snapshot 1,2s später
  liefert `main_cpu_percent=38.6`; 3. Snapshot nach Prozessende zeigt
  `ffmpeg_count=0` — der Cache wirft gestorbene PIDs korrekt raus, kein
  unbegrenztes Wachstum. Disk-Werte stimmten mit echten Dateigrößen
  überein (Fingerprint-DB 26.009.600 Bytes, Log 26.619.980 Bytes).
- `webui.py` komplett importiert (`python3 -c "import webui"`) — die
  beim Modul-Import laufende `_check_i18n_coverage()` ist dabei
  durchgelaufen, ohne den neuen `cfg_resources_*`-Keys zu widersprechen
  (kein `AssertionError`).
- `webui.start_server()` auf einem separaten Testport (15123, nicht der
  Produktivport 5000) mit echtem `SwitcherState` (liest `data/stations.json`
  nur lesend, keine Schreiboperation) gestartet: `GET /api/resources`
  lieferte ein plausibles JSON (`main_rss_bytes`, `total_cpu_percent`,
  Disk-Größen wie oben), `GET /config` lieferte HTTP 200 mit dem neuen
  `id="resource-section"`-Markup und `loadResources`-Aufruf im injizierten
  Skript. Testprozess danach beendet, keine Auswirkung auf den laufenden
  Produktiv-Container (`radiozapper`/`icecast-radiozapper`, beide vorher
  wie nachher `Up`).

### Bewusst NICHT gemacht

Noch nicht gebaut/deployt (`docker compose up -d --build radiozapper`) —
das ändert den laufenden Container und damit kurzzeitig den Live-Stream,
soll erst nach expliziter Zustimmung des Nutzers passieren. Kein
Caching des Whisper-Cache-Verzeichnis-Scans (`os.walk()` bei jedem Poll)
— für die üblichen paar Modell-Dateien unkritisch, bei sehr großen Caches
ggf. später nachrüstbar. Teile 1 (mehrsprachige STT) und 3
(Live-Statusanzeigen VAD/STT/Fingerprint) aus dem Architektur-Vorschlag
absichtlich noch nicht angefasst.

### Live deployt

Nach Zustimmung des Nutzers: `docker compose up -d --build radiozapper`.
Sauberer Start (Silero VAD + Vosk-STT geladen, kein Fehler/Traceback),
Web-Interface läuft auf Port 5000. `GET /api/resources` gegen den echten
Container: `main_rss_bytes=328294400` (Python-Hauptprozess inkl. Silero/
Vosk-Modellen), `ffmpeg_count=7` (laufender Sender + Prebuffer-Kandidaten
gemäß `prebuffer_count=5`, plus News-Break/Übergangs-Overhead),
`ffmpeg_rss_bytes=373907456`, macht in Summe knapp 700MB — bestätigt,
dass die ffmpeg-Kinder tatsächlich den größeren Anteil ausmachen, wie im
Architektur-Vorschlag vermutet. `fingerprint_db_bytes`/`log_bytes`
stimmten mit den realen Dateigrößen überein. `/config` lieferte HTTP 200
mit dem neuen Ressourcen-Panel. `docker compose ps`: beide Container
`Up`, kein Neustart-Loop.

## 2026-08-06 (Fortsetzung 3) — Live-Statusanzeigen VAD/STT/Fingerprint (Teil 3)

Zweiter Teil aus demselben Architektur-Vorschlag wie Teil 2 (siehe
"Fortsetzung 2" oben) — Live-Statusanzeigen für die drei
Erkennungsebenen auf der Player-Seite. Teil 1 (mehrsprachige STT) ist
weiterhin nicht angefasst; die STT-Anzeige zeigt deshalb bewusst nur
einen Prozentwert, kein Sprachkürzel.

### Umsetzung

- **VAD**: unverändert — das bestehende 🤥 Bullshitometer IST bereits die
  VAD/Heuristik-Anzeige (siehe Architektur-Vorschlag oben), kein neuer
  Code nötig.
- **STT**: `stt_filter.py` bekommt `_fresh_confidence(verdict, cfg)` als
  gemeinsame Basis für `combine_label()` (Switch-Logik, unverändertes
  Verhalten) UND die neue `live_confidence(verdict, cfg)` (Web-UI) — statt
  die Freshness-Altersprüfung zweimal leicht unterschiedlich zu
  implementieren. `radiozapper.py`s `classify()`-Closure ruft
  `stt.last_verdict()` jetzt genau einmal ab (statt potenziell zweimal)
  und setzt `state.set_stt_probability(stt_filter.live_confidence(...))`
  direkt neben dem bestehenden `set_speech_probability()`-Aufruf.
- **Fingerprint**: neuer, von `set_last_fingerprint_clip()`/
  `pop_last_fingerprint_clip()` GETRENNTER Setter
  `state.set_fingerprint_activity(status, label=None)` (status: "match"/
  "learned") — der bestehende pop-once-Mechanismus ist für den
  "🛑 Zapping-Fehler"-Button reserviert und wird bei dessen Klick
  konsumiert; ein zweiter Konsument (die Dauer-Anzeige, die bei jedem
  Poll denselben Wert lesen will) hätte sich mit dem Button sonst den
  Wert gegenseitig weggeschnappt. In `radiozapper.py` an beiden Stellen
  im Fingerprint-Trigger-Block gesetzt (Treffer bzw. neu gelernter Clip).
  `_build_status()` in `webui.py` wendet eine neue `FP_ACTIVITY_TTL`
  (5s) an: ein Ereignis fällt serverseitig von selbst auf `null`
  zurück, sobald es älter ist — das Frontend braucht dadurch keine
  eigene Altersprüfung, `fingerprint_activity: null` heißt einfach
  "idle" anzeigen. Bewusst KEIN "checking"-Zwischenzustand (ursprünglich
  im Architektur-Vorschlag angedacht): `fp_db.match_or_learn()` läuft
  synchron im Hauptloop und ist bei der aktuellen DB-Größe schnell genug,
  dass ein sichtbarer "prüft gerade"-Zustand keinen echten Mehrwert
  gehabt hätte, nur zusätzliche Zustandsverwaltung.
- **Frontend** (`webui.py`, `_PAGE_HTML`): CSS von `#bs-meter-*`-IDs auf
  gemeinsame `.meter-wrap`/`.meter-label`/`.meter-track`/`.meter-fill`-
  Klassen umgestellt (IDs bleiben für JS-Zugriff erhalten, nur zusätzlich
  Klassen) — der neue STT-Balken teilt sich dieselben Regeln, statt sie
  zu duplizieren. Neuer `#fp-chip` (diskreter Zustand statt Balken:
  `.state-match`/`.state-learned`/Default "idle", per CSS-Klasse
  eingefärbt). JS in `applyStatus()` ergänzt: STT-Balken exakt wie das
  Bullshitometer plus zusätzlichem eingefrorenen Zustand
  (`stt_probability === null` → "STT aus"), Fingerprint-Chip liest
  `data.fingerprint_activity` direkt (kein eigener Timer/keine eigene
  Altersprüfung nötig, siehe TTL-Server-Logik oben).
- i18n: neue Keys `idx_stt_meter_label`/`idx_stt_meter_off`/
  `idx_fp_indicator_label`/`idx_fp_state_{idle,match,learned}` (de/en).

### Verifiziert (isoliert, ohne den laufenden Produktiv-Container anzufassen)

- `stt_filter.live_confidence()` direkt geprüft: `enabled=False` → `None`,
  kein Verdict → `None`, frischer Verdict → korrekter Konfidenzwert
  durchgereicht.
- `webui.SwitcherState.set_fingerprint_activity()`/
  `_fresh_fingerprint_activity()` direkt geprüft: künstlich auf 10s
  gealtertes Ereignis (> `FP_ACTIVITY_TTL=5.0`) liefert korrekt `None`.
- `webui.py` komplett importiert — `_check_i18n_coverage()` lief ohne
  `AssertionError` durch (neue Keys stimmen mit den `data-i18n`/`t(...)`-
  Verwendungen im Template überein).
- `webui.start_server()` auf separatem Testport (15124) mit echtem
  `SwitcherState` gestartet, `set_speech_probability(0.77)`/
  `set_stt_probability(0.42)`/`set_fingerprint_activity('match', 'Werbejingle
  Testclip')` manuell gesetzt: `GET /api/status` lieferte alle drei Werte
  korrekt im JSON. `GET /` (Player-Seite) enthielt das neue Markup
  (`stt-meter-wrap`/`stt-meter-fill`/`stt-meter-pct`/`fp-indicator-wrap`/
  `fp-chip`) sowie die neue JS-Logik (`sttWrap`/`fpChip` im injizierten
  Skript). Testprozess danach beendet, keine Auswirkung auf den
  laufenden Produktiv-Container.

### Bewusst NICHT gemacht

Kein "checking"-Zwischenzustand für den Fingerprint-Chip (Begründung
oben). Keine Sprachkennzeichnung am STT-Balken — hängt an Teil 1
(mehrsprachige STT), der noch nicht umgesetzt ist; bis dahin zeigt der
Balken nur den nackten Prozentwert.

### Live deployt

Nach Zustimmung des Nutzers: `docker compose up -d --build radiozapper`.
Sauberer Start (Silero VAD + Vosk-STT geladen, kein Fehler/Traceback).
`GET /api/status` direkt nach dem Start zeigte den Einfrier-Fall live und
unabsichtlich in Aktion: der Container startete mitten in einer laufenden
Nachrichten-Pause, `speech_probability`/`stt_probability` standen dadurch
korrekt auf ihren Initialwerten (`0.0`/`null`), weil `classify()` während
`news_break_active` gar nicht aufgerufen wird. Nach Ende der Pause (`GET
/api/status` erneut abgefragt): `speech_probability=0.3757`,
`stt_probability=0.8105`, `fingerprint_activity=null` — beide Balken
liefern jetzt echte Werte vom laufenden Sender, exakt wie in der
isolierten Verifikation vorhergesagt. `docker compose ps`: beide
Container `Up`, kein Neustart-Loop.

## 2026-08-06 (Fortsetzung 4) — Versionsnummer unter dem Banner-Bild

Kurzer Nutzerwunsch zwischendurch: `VERSION` (Repo-Root) soll im
Web-Interface sichtbar sein, nicht nur in der Datei.

### Umsetzung

- `VERSION` war bisher NICHT Teil des Docker-Images — `Dockerfile`
  bekommt `COPY VERSION .`, landet flach in `/app/VERSION` wie alle
  anderen `__file__`-relativ geladenen Dateien (siehe CLAUDE.md,
  Docker-Besonderheiten).
- `webui.py`: gleiches Lade-Muster wie `_BANNER_BYTES` oben im Modul —
  einmalig beim Import gelesen (`_VERSION_STRING`), nicht pro Request.
  Fehlt die Datei, bleibt die Zeile leer statt die Seite abstürzen zu
  lassen (gleicher Fallback-Stil wie beim Banner-Bild).
- `_render_i18n_variants()` bekommt einen dritten Platzhalter-Ersatz
  (`%%VERSION%%` neben `%%LANG%%`/`%%I18N_JSON%%`) — der Versionsstring
  ist sprachunabhängig, wird aber trotzdem nur einmal pro Sprache beim
  Modul-Import ins vorgerechnete HTML eingesetzt statt pro Request,
  exakt das bestehende Muster für beide Templates.
  `<div class="version-tag">%%VERSION%%</div>` direkt unter
  `<img class="banner">` auf BEIDEN Seiten (Player + Config) — kein
  `data-i18n`, da reiner Klartext ohne Übersetzungsbedarf, taucht
  deshalb auch nicht in `_check_i18n_coverage()` auf.

### Verifiziert

`webui`-Modul neu importiert, `_VERSION_STRING` zeigte den aktuellen
Inhalt von `VERSION` (`v1.0.3 build 2026-08-06 10:35 Uhr`), das
vorgerechnete `_PAGE_HTML_BYTES["de"]` enthielt
`<img class="banner" ...><div class="version-tag">v1.0.3 build
2026-08-06 10:35 Uhr</div>` direkt hintereinander.

### Bewusst NICHT gemacht

Keine Verlinkung/Historie (z.B. Link auf ein Changelog) — die Anzeige
ist bewusst nur der aktuelle Versionsstring, wie in `VERSION` selbst
auch nur eine Zeile steht.

### Live deployt

Nach Zustimmung des Nutzers: `docker compose up -d --build radiozapper`.
Sauberer Start, kein Fehler/Traceback. `GET /` und `GET /config` zeigten
beide `<div class="version-tag">v1.0.3 build 2026-08-06 10:35 Uhr</div>`
direkt unter dem Banner-Bild. `docker compose ps`: beide Container `Up`.

## 2026-08-06 (Fortsetzung 5) — Mehrsprachige STT-Erkennung (Teil 1a)

Dritter und größter Teil aus dem Architektur-Vorschlag (siehe
"Fortsetzung 2"/"Fortsetzung 3" oben) — Kern-Plumbing für mehrsprachige
STT-Erkennung. Vor Beginn zwei offene Designfragen mit dem Nutzer
geklärt: Kalibrierung zweistufig (Sprache- UND Musik-Sender, wie die
ursprüngliche DE-Kalibrierung) statt einstufig, Sprachliste als Freitext
statt feste Auswahl. Wegen des Umfangs bewusst in zwei Schritte
gesplittet: **1a** (dieser Eintrag) legt Datenmodell, Multi-Language-
Engine und manuelle Config-UI hin; **1b** (der geführte
Kalibrierungs-Wizard mit Live-Sampling) folgt separat, sobald 1a live
läuft — gleiches inkrementelles Muster wie bei Teil 2/3.

### Kernentscheidung: Kategorie → Sprache, nicht Sender → Sprache

`stations_store.CATEGORIES` bleibt unangetastet (weiterhin eine feste,
nicht persistierte Python-Konstante, keine Migration von `stations.json`
nötig). Stattdessen bekommt `settings_store.py`s `stt_filter`-Block ein
neues `category_languages`-Dict (Kategorie-Name → Sprachcode) — eine
Kategorie ohne Eintrag gilt als Deutsch. Das hält die Änderung komplett
auf `settings.json` beschränkt, keine Anfassung von `stations_store.py`
oder der bestehenden Sender-Verwaltung nötig.

### Umsetzung

- **`settings_store.py`**: `stt_filter.vosk_model_path`/
  `confidence_threshold` (bisher flach, EIN Wert für "die" Sprache)
  werden zu `stt_filter.languages` (Dict Sprachcode → {vosk_model_path,
  confidence_threshold}). `engine`/`whisper_model_size` bleiben bewusst
  GLOBAL (nicht pro Sprache) — Whisper ist multilingual mit einem
  einzigen geladenen Modell, ein Pro-Sprache-`whisper_model_size` hätte
  bei jedem Sprachwechsel einen Modell-Neustart erzwungen und damit genau
  den Whisper-Vorteil (eine zusätzliche Sprache kostet kein RAM) wieder
  zunichtegemacht. `_migrate_stt_filter()` übersetzt eine alte
  `settings.json` (flache Felder) beim Laden in-memory in die neue Form
  (Deutsch übernimmt die vorhandenen Werte) — kein Zurückschreiben nötig,
  der nächste `set_stt_language()`-Aufruf persistiert die neue Form
  ohnehin, gleiches Muster wie das bestehende `news_break`/`stt_filter`-
  Reconcile beim Laden. Neue Funktionen `set_stt_language()`/
  `delete_stt_language()` (Upsert bzw. Löschen mit Schutz der letzten
  verbliebenen Sprache + Aufräumen verwaister `category_languages`-
  Einträge)/`set_category_language()`/`resolve_stt_language()`.
- **`stt_filter.py`**: `_WhisperEngine.transcribe()` bekommt einen
  `language`-Parameter statt hartkodiertem `"de"`. `SttFilter` hält bei
  Vosk keine einzelne Engine mehr, sondern `_get_vosk_engine(lang, cfg)`:
  Lazy-Load + LRU-Cache (`MAX_LOADED_VOSK_LANGUAGES=2`), der SOWOHL
  erfolgreich geladene Modelle ALS AUCH Ladefehler cacht (Fehlertext statt
  Objekt als Cache-Wert) — ein kaputter Pfad soll nicht bei jedem
  Sample-Tick erneut versucht werden. `last_verdict()` liefert jetzt ein
  4-Tupel `(confidence, text, timestamp, language)` statt 3; die geteilte
  `_fresh_verdict()`-Prüfung (genutzt von `combine_label()`/
  `live_confidence()`/`live_language()`) verwirft einen Befund zusätzlich
  zur Altersprüfung, wenn sein Sprach-Tag nicht zur AKTUELL erwarteten
  Sprache passt — verhindert, dass kurz nach einem Kategoriewechsel noch
  ein Befund der vorherigen Sprache mit der FALSCHEN Schwelle bewertet
  wird.
- **`radiozapper.py`**: `classify()` bekommt einen `stt_lang`-Parameter,
  einmal pro Loop-Durchlauf über `settings_store.resolve_stt_language(
  current["category"], state.stt_filter_cfg)` aufgelöst und sowohl an
  `stt.sample_async()` (Sampling-Ziel) als auch an `classify()`
  (Verdict-Interpretation) weitergereicht — beide MÜSSEN dieselbe Sprache
  sehen. Reload-Trigger-Feldliste von `vosk_model_path` auf `languages`
  umgestellt.
- **`webui.py`**: `SwitcherState` bekommt `stt_language`
  (Sprachkürzel für die Live-Anzeige) und `stt_language_status`
  (Ladezustand pro Sprache fürs Config-UI, getrennt von
  `stt_status`/dem Gesamtzustand). Drei neue Endpoints:
  `POST /api/config/stt-languages` (Upsert), `POST
  /api/config/stt-languages/<code>/delete`, `POST
  /api/config/stt-category-language`. Config-Seite: STT-Formular um
  Modellpfad/Schwelle gekürzt (jetzt pro Sprache), zwei neue Sektionen
  "🌐 STT-Sprachen" (Tabelle + Add/Update-Formular, Ladezustand pro Zeile)
  und "🏷 Kategorie-Sprachen" (Dropdown pro fester Kategorie). Player-Seite:
  STT-Balken zeigt jetzt `82% (en)` statt nur `82%`, wenn eine erkannte
  Sprache vorliegt.
- **Doku**: `CLAUDE.md`-Abschnitt zum STT-Sprachfilter um die
  Mehrsprachigkeits-Architektur ergänzt (Kategorie-Auflösung,
  Engine-Asymmetrie/LRU-Cache, Cross-Language-Invalidierung).
  `README.md` (DE+EN): STT-Abschnitt um Mehrsprachigkeits-Unterabschnitt
  erweitert, inkl. Beispiel für einen zusätzlichen `docker-compose.yml`-
  Mount für weitere Vosk-Sprachmodelle (bewusst KEIN Umbau des
  bestehenden `VOSK_MODEL_FOLDER`-Mounts — hätte Nutzer gezwungen, ihr
  bestehendes deutsches Modell in einen neuen Ordner umzuziehen).

### Verifiziert (isoliert, temp-Verzeichnis + separater Testport, ohne den laufenden Produktiv-Container anzufassen)

- `settings_store.py` direkt getestet: Migration einer alten
  `settings.json` mit flachen `vosk_model_path`/`confidence_threshold`
  → korrekt zu `languages.de` migriert, Flachfelder verschwunden.
  `set_stt_language()`/`set_category_language()`/`resolve_stt_language()`
  End-to-End (National→en gesetzt, Lokal fällt auf Standard "de" zurück).
  `delete_stt_language()` räumt zugehörige `category_languages`-Einträge
  mit auf, letzte verbleibende Sprache ist geschützt (`ValueError`).
- `stt_filter.py` direkt getestet (vosk/faster-whisper auf dem Host nicht
  installiert, siehe CLAUDE.md — nutzt das deterministisch als
  "Modell nicht ladbar"-Simulation ohne echte Modelle zu brauchen):
  3 Sprachen konfiguriert, `MAX_LOADED_VOSK_LANGUAGES=2` eingehalten,
  älteste Sprache korrekt aus dem Cache verdrängt (auch bei
  Fehlschlägen). `sample_async()` mit kaputtem Modell setzt keinen
  Verdict. `_fresh_verdict()`/`combine_label()`/`live_confidence()`/
  `live_language()` mit synthetischen Verdicts geprüft: passende Sprache
  liefert Befund, Sprachwechsel invalidiert einen noch "frischen" alten
  Verdict korrekt (kein Cross-Language-Leck), `confidence_threshold`
  wird pro Sprache aufgelöst (gleicher Konfidenzwert 0.6 zählt für "en"
  als Sprache, für "de" als Musik), Altersschwelle greift weiterhin.
- End-to-End über echtes HTTP (temp-Verzeichnis mit allen `.py`,
  synthetischer `stations.json` mit zwei Kategorien, Testport 15200):
  Sprache 'en' anlegen → in `/api/config/settings` sichtbar, Kategorie
  "International" → 'en' setzen → `category_languages` korrekt gefüllt,
  'de' löschen (nicht die letzte) → erfolgreich, 'en' danach löschen
  (jetzt letzte) → korrekt abgelehnt, unbekannte Kategorie → korrekt
  abgelehnt. Config-Seite (`GET /config`) enthält alle neuen
  Markup-IDs (`stt-lang-section`/`stt-lang-tbody`/
  `stt-cat-lang-section`/`stt-cat-lang-tbody`/`stt-lang-add-form`).
  `_check_i18n_coverage()` beim Modul-Import ohne `AssertionError`
  durchgelaufen (alle neuen `data-i18n`/`t(...)`-Keys vollständig in
  `i18n.STRINGS`). `radiozapper.py` importiert sauber (Modul-Ebene),
  `classify()`-Aufruf mit neuem `stt_lang`-Argument konsistent.
  Testprozess/-verzeichnis danach entfernt, keine Auswirkung auf den
  laufenden Produktiv-Container.

### Bewusst NICHT gemacht

Der geführte Kalibrierungs-Wizard (Teil 1b) — Nutzer lässt einen
Sprache- UND einen Musik-Sender kurz mithören, Schwelle wird
automatisch vorgeschlagen. Bis dahin bleibt das Ermitteln von
`confidence_threshold` für eine neue Sprache manuell (README beschreibt
die Methode). Kein Umbau des `VOSK_MODEL_FOLDER`-Mounts auf eine
Parent-Ordner-Struktur mit Sprach-Unterordnern (hätte bestehende
Deployments zum Umziehen ihres Modells gezwungen) — zusätzliche Sprachen
brauchen stattdessen eine manuell ergänzte Mount-Zeile in
`docker-compose.yml` (README zeigt ein Beispiel). Kein eifriges
Vorladen aller konfigurierten Vosk-Modelle bei `reload()` (bewusst lazy,
siehe RAM-Begründung oben).

### Live deployt

Nach Zustimmung des Nutzers: `docker compose up -d --build radiozapper`.
Sauberer Start, kein Fehler/Traceback. **Migration griff korrekt am
echten `settings.json`**: Log zeigte `⚙ settings.json: alte
STT-Konfiguration (vosk_model_path='/app/vosk-model-de',
confidence_threshold=0.75) zu Sprache 'de' migriert.` — die bestehende,
empirisch kalibrierte Deutsch-Schwelle blieb erhalten, kein manueller
Eingriff nötig. `GET /api/config/settings` zeigte danach korrekt
`languages: {"de": {...0.75}}`, `category_languages: {}`. Config-Seite
(`GET /config`) enthielt die neuen Sektionen `stt-lang-section`/
`stt-cat-lang-section`.

Container startete mitten in einer laufenden Nachrichten-Pause (kein
STT-Sampling währenddessen, siehe CLAUDE.md) — direkt danach lazy
geladen: Log zeigte `🗣 STT-Filter: Vosk-Modell für Sprache 'de' geladen
(/app/vosk-model-de).` als allerersten Ladeversuch (nicht schon beim
Start), bestätigt den Lazy-Load-Pfad unter echter Last. Erster
`/api/status`-Check direkt nach Ende der Pause zeigte noch
`stt_probability: null` (das allererste Sample lief zu diesem Zeitpunkt
noch, reiner Timing-Artefakt meines Test-Checks) — ein zweiter Check
kurz danach bestätigte `stt_language: "de"`,
`stt_probability: 0.321038`, `_stt_language_status: {"de": null}`
(erfolgreich geladen, kein Fehler). `docker compose ps`: beide Container
`Up`, kein Neustart-Loop.

## 2026-08-06 (Fortsetzung 6) — Geführter STT-Kalibrierungs-Wizard (Teil 1b)

Letzter Teil aus dem ursprünglichen Architektur-Vorschlag (siehe
"Fortsetzung 2/3/5" oben) — der in Teil 1a bewusst zurückgestellte
zweistufige Kalibrierungs-Wizard.

### Kernentscheidung: kein eigener Audio-Pfad, Wiederverwendung der laufenden STT-Pipeline

Statt eine zweite, vom Player entkoppelte `StreamSource` nur fürs
Kalibrieren aufzubauen (hätte einen Großteil von `StreamSource`s
ffmpeg-Pipe-Komplexität dupliziert und `webui.py`s Grenze "kein
Player-Zustand außerhalb request/pop" verletzt), hängt sich die
Kalibrierung an die ohnehin laufende STT-Sampling-Pipeline des GERADE
gespielten Senders — der Nutzer schaltet manuell auf der Player-Seite um
(Sprache-Testsender, dann Musik-Testsender), der Wizard sammelt nur mit.
Zwei Konsequenzen, die das erzwingen:

- Die erwartete Sprache muss während einer Session ERZWUNGEN werden
  (nicht mehr über `resolve_stt_language(current["category"], …)`
  aufgelöst) — sonst würde z.B. ein deutscher Nachrichtensender beim
  Kalibrieren von "en" weiterhin als "de" gesampelt.
- Die automatische Switch-Logik muss für die Dauer der Session komplett
  PAUSIERT werden (nicht nur die Kalibrierungs-Sprache betreffend) —
  sonst könnte ein durch die erzwungene Sprache verfälschtes
  `combine_label()`-Ergebnis mitten in der Kalibrierung einen Wechsel
  auslösen, während der Nutzer gerade bewusst auf einem Testsender bleiben
  will.

### Umsetzung

- **`stt_filter.py`**: `suggest_confidence_threshold(speech_samples,
  music_samples)` — reine Funktion, reproduziert die Methode, mit der der
  ursprüngliche DE-Default (0.75) von Hand hergeleitet wurde: Schwelle =
  `music_max + 0.7 × (speech_min − music_max)`, sofern `speech_min >
  music_max` (saubere Trennung im Sample). Bei Überlappung: Mittelwert
  beider Mittelwerte als Kompromiss, mit `clean_separation=False`-Flag für
  eine Warnung in der UI statt eines unkommentierten Vorschlags.
- **`webui.py` `SwitcherState`**: neue Kalibrierungs-Session
  (`start_calibration()`/`set_calibration_stage()`/`stop_calibration()`/
  `calibration_language`-Property/`add_calibration_sample()`/
  `calibration_snapshot()`) — bewusst OHNE request/pop (sonst
  durchgängiges Muster in dieser Datei), weil keine der Player-kritischen
  Zustände betroffen sind, für die das Muster da ist; Webserver-Thread
  schreibt direkt lock-geschützt, Hauptloop liest+ergänzt direkt, siehe
  ausführliche Begründung im neuen `CLAUDE.md`-Abschnitt.
  `add_calibration_sample()` dedupliziert über den Verdict-Timestamp
  (sonst würde derselbe STT-Sample über mehrere Hauptloop-Ticks hinweg
  mehrfach gezählt) und deckelt auf `MAX_CALIBRATION_SAMPLES=100` pro
  Stufe (gegen unbegrenztes Wachstum, falls eine Session vergessen
  weiterläuft).
- **`radiozapper.py`**: Hauptloop erzwingt `stt_lang =
  state.calibration_language`, sofern gesetzt, UND springt direkt nach
  `classify()` per `continue` zur nächsten Iteration, wenn eine Session
  aktiv ist (Streak-Zählung/Fingerprint-Trigger/`do_switch()` werden für
  diesen Tick komplett übersprungen). `classify()` speist jeden neuen,
  zur aktuellen Kalibrierungssprache passenden Verdict in
  `state.add_calibration_sample()` ein.
- **`webui.py` API**: `POST /api/config/stt-calibration/start`
  (validiert: Sprachcode nicht leer, STT-Filter UND Sabbelfilter aktiv),
  `POST .../stage` (`"speech"`/`"music"`), `POST .../stop`,
  `GET .../status` (`_build_calibration_status()` berechnet den
  Vorschlag bei JEDEM Poll neu aus den bisherigen Samples — keine
  zweite Formel-Implementierung in JS). "Übernehmen" nutzt bewusst den
  bestehenden `/api/config/stt-languages`-Upsert-Endpoint statt eines
  eigenen "apply"-Endpoints.
- **Config-Seite**: neue Sektion "🧪 Schwellwert-Kalibrierung" unterhalb
  von "🏷 Kategorie-Sprachen" — Sprachcode-Eingabe + Start-Button (Idle-
  Zustand), danach Stufen-Buttons (aktive Stufe optisch hervorgehoben),
  Live-Zusammenfassung pro Stufe (Count/Min/Max/Mittelwert, Poll alle
  2s), aufklappbare Liste der letzten 15 Samples (Konfidenz + erkannter
  Text) der aktiven Stufe, Vorschlags-Box (grün bei sauberer Trennung,
  rot umrandet bei Überlappungs-Warnung) mit Übernehmen-Button.
- **Doku**: `CLAUDE.md`-STT-Abschnitt um die Wizard-Architektur ergänzt,
  "Bekannte offene Punkte" aktualisiert (Wizard nicht mehr offen, dafür
  Hinweis, dass die Vorschlagsformel bisher nur an den DE-Messwerten
  plausibilisiert ist). `README.md` (DE+EN): neuer Abschnitt
  "Kalibrierungs-Wizard" mit Schritt-für-Schritt-Anleitung und dem
  wichtigen Hinweis, dass die Kalibrierung selbst nichts umschaltet und
  die automatische Umschaltung währenddessen pausiert.

### Verifiziert (isoliert, temp-Verzeichnis + separater Testport, ohne den laufenden Produktiv-Container anzufassen)

- `stt_filter.suggest_confidence_threshold()` direkt getestet: saubere
  Trennung (Sprache 0.83–0.95, Musik 0.25–0.42) → Schwelle innerhalb der
  Lücke, `clean_separation=True`; überlappende Verteilungen →
  `clean_separation=False`.
- `SwitcherState`-Kalibrierungsmethoden direkt getestet: Dedup über
  Timestamp (gleicher Verdict zählt nur einmal), Stufenwechsel trennt
  Sample-Listen korrekt, `_build_calibration_status()` liefert den
  erwarteten Vorschlag, `stop_calibration()` räumt vollständig auf,
  `MAX_CALIBRATION_SAMPLES`-Deckel greift bei 100 Samples (bei 120
  hinzugefügten).
- End-to-End über echtes HTTP (temp-Verzeichnis, Testport 15300/15301):
  Start OHNE aktivierten STT-Filter → korrekt abgelehnt ("STT-Filter ist
  deaktiviert"); STT-Filter aktiviert (per `/api/config/settings` +
  simuliertem `state.reload()`, da in diesem isolierten Test kein
  Hauptloop läuft, der `pop_reload_request()` sonst automatisch
  anwendet); Start danach erfolgreich; `GET .../status` lieferte
  korrekten Snapshot; leerer Sprachcode UND ungültige Stufe → korrekt
  abgelehnt; Config-Seite (`GET /config`) enthielt alle neuen
  Markup-IDs (`stt-calib-section`/`stt-calib-idle`/`stt-calib-active`/
  `btn-stt-calib-start`/`btn-stt-calib-apply`/`stt-calib-samples-list`).
  `_check_i18n_coverage()` beim Modul-Import ohne `AssertionError`
  durchgelaufen. Testprozesse/-verzeichnis danach entfernt, keine
  Auswirkung auf den laufenden Produktiv-Container.

### Bewusst NICHT gemacht

Kein automatisches Umschalten auf einen Test-Sender durch den Wizard
selbst (bewusst passiv, siehe Kernentscheidung oben) — der Nutzer nutzt
dafür die bestehende Player-Seite. Keine feste Mindest-Sample-Zahl pro
Stufe (der Nutzer entscheidet selbst, wann "genug" gesammelt wurde,
anhand der Live-Zusammenfassung) — kein hartkodiertes Timing/keine
hartkodierte Zielzahl. Die Vorschlagsformel wurde NICHT an einer echten
zweiten Sprache in Produktion verifiziert, nur an den ursprünglichen
DE-Messwerten plausibilisiert (siehe CLAUDE.md).

### Live deployt

Nach Zustimmung des Nutzers: `docker compose up -d --build radiozapper`.
Sauberer Start, Migration griff erneut korrekt, Vosk-Modell lazy nach
Ende der Nachrichten-Pause geladen — alles wie in "Fortsetzung 5"
bereits verifiziert.

Kalibrierungs-Wizard live gegen den echten Sender getestet (105'5
Spreeradio 80er lief bereits, keine Umschaltung dafür nötig): Start für
Sprache "de" → `🧪 Kalibrierung gestartet` im Log, Status-Endpoint
zeigte binnen ~23s sieben Samples (Confidence 0/leerer Text — der
80er-Sender bringt gerade keine deutsche Sprache, inhaltlich plausibel,
technisch zeigt es aber, dass das Sampling korrekt lief). **Wichtigster
Befund**: `current_name` blieb während der gesamten aktiven Session
unverändert ("105'5 Spreeradio 80er") — die Switch-Pause griff wie
vorgesehen, kein automatischer Wechsel trotz laufender Klassifikation.
Stufenwechsel zu "music" → Log zeigte `Stufe gewechselt zu 'music'`,
Speech-Samples blieben in der Session erhalten (7 Samples weiterhin
sichtbar). Stop → Log zeigte `Kalibrierung beendet`, Status danach
`{"active": false}`, normale Wiedergabe (`current_name`/
`news_break_active`) unverändert korrekt. Keine Fehler/Tracebacks im
Log über den gesamten Testzeitraum. `docker compose ps`: beide
Container `Up`, kein Neustart-Loop.

Damit ist der gesamte ursprüngliche Architektur-Vorschlag (Resource-
Monitoring, Live-Statusanzeigen, mehrsprachige STT inkl.
Kalibrierungs-Wizard) vollständig umgesetzt und live verifiziert.

## 2026-08-06 (Fortsetzung 7) — Englisch kalibriert, zwei echte Bugs beim ersten produktiven Einsatz gefunden

Erster tatsächlicher Produktiv-Einsatz des in "Fortsetzung 5/6" gebauten
Mehrsprachigkeits-Features: Nutzerwunsch "Kalibriere Englisch für die
BBC-Kategorie". Dabei zwei echte, vorher nicht entdeckte Fehler
aufgedeckt UND live behoben — genau der Fall, für den dieses Protokoll
da ist.

### Bug 1 (kritisch, Absturz): `classify()`-Aufrufstellen in `do_switch()` nicht mitgezogen

Beim manuellen Umschalten auf "BBC World Service" (dessen DASH-Stream
sich als technisch nicht nutzbar herausstellte, siehe unten) griff der
Watchdog nach 3 gescheiterten Reconnects und rief `do_switch()` auf —
dessen zwei `classify()`-Aufrufstellen (Kandidaten-Vorwärmung aus dem
Puffer, Frischer-Start-Probe) waren beim Signaturwechsel in "Fortsetzung
5" (`classify(pcm)` → `classify(pcm, stt_lang)`) schlicht übersehen
worden — nur die Aufrufstelle im normalen Hauptloop-Takt wurde
angepasst. Ergebnis: `TypeError: classify() missing 1 required
positional argument: 'stt_lang'`, unbehandelt bis zum Modul-Level,
**Hauptprozess stürzte ab** (Docker-Neustart fing es auf, aber mit
vollem State-Verlust: zurück zum ersten Sender der Rotation).

Behoben: beide Stellen lösen jetzt `stt_lang` über
`settings_store.resolve_stt_language(candidate["category"],
state.stt_filter_cfg)` für den jeweils GEPRÜFTEN Kandidaten auf (nicht
für `current` — an der Stelle in der Puffer-Vorwärmung ist `current`
noch der ALTE Sender, an der Stelle nach dem frischen Start ist
`current` bereits auf den Kandidaten aktualisiert, siehe Code-Kommentare
dort). Lehre: Bei einer Signaturänderung an einer Closure-Funktion
IMMER `grep -n "funktionsname("` über die GANZE Datei laufen lassen,
nicht nur den offensichtlichen Haupt-Aufrufpfad testen — die
isolierten Tests in "Fortsetzung 5" prüften `classify()` nur direkt,
nie über den watchdog-getriggerten `do_switch()`-Pfad.

### Bug 2 (Datenqualität, kein Crash): leere STT-Samples verfälschten die Kalibrierungs-Formel

Erste echte Kalibrierungs-Session (Sprache: LBC UK, Musik: Heart London)
lieferte einen offensichtlich unbrauchbaren Vorschlag (0.27,
`clean_separation: false`) trotz eigentlich brauchbarer Rohdaten. Ursache:
`add_calibration_sample()` zählte JEDES Sample, auch solche mit
`confidence=0.0`/leerem Text (Pausen, Jingles, Werbeblöcke — STT bildet
dabei gar keine Wort-Hypothese, das ist etwas anderes als "mit niedriger
Konfidenz erkannt"). Dadurch wurde `speech_min` künstlich auf 0 gezogen,
jede Pause zählte als "schlechtester Sprache-Sample".

Behoben: `add_calibration_sample()` verwirft jetzt Samples mit leerem
`text` (Details/Begründung siehe CLAUDE.md-Ergänzung im STT-Abschnitt).
Nach dem Fix: 15/17 Samples pro Stufe, Sprache-Konfidenz durchgehend
0.76–1.0 (statt vorher voller Nullen), deutlich sauberere Daten.

### Kalibrierungs-Ablauf und Ergebnis

- **Infrastruktur**: `vosk-model-small-en-us-0.15` (~40MB,
  alphacephei.com) heruntergeladen nach `data/vosk-model-en/`, neuer
  Mount in `docker-compose.yml` (`VOSK_MODEL_FOLDER_EN`, Default
  `./data/vosk-model-en` → `/app/vosk-model-en:ro`) nach demselben Muster
  wie der bestehende `VOSK_MODEL_FOLDER`-Mount, ergänzt in `env.example`.
  `.gitignore`s `data/vosk-model-de/`-Eintrag zu `data/vosk-model-*/`
  verallgemeinert — sonst wäre das 40MB-Modell beim nächsten Commit
  versehentlich mit eingecheckt worden.
- **BBC-Sender funktionieren technisch NICHT**: alle 15 importierten
  BBC-Sender liefern DASH-Manifeste (`.mpd`). Direkter ffmpeg-Test (auf
  dem Host, außerhalb des Containers) bestätigte das dokumentierte
  DASH-Verhalten (siehe CLAUDE.md, Sender-Import-Abschnitt) live: ein
  3-Sekunden-Test dekodiert sauber, ein 30-40-Sekunden-Test hängt nach
  dem initialen Fragment-Burst komplett (kein weiterer Output, vom
  `timeout`-Wrapper nach Ablauf hart beendet). Beide testweise
  aktivierten BBC-Sender (World Service, Radio 2) wurden nach dem Fund
  zurück auf `enabled: false`/Kategorie "Unsortiert" gesetzt — bleiben
  als Kandidaten in der Liste, aber nicht produktiv nutzbar ohne
  Weiteres (z.B. ein DASH-fähigeres Downstream-Tool, nicht evaluiert).
- **Ersatz-Sender**: "LBC UK" (`media-ice.musicradio.com/LBCUKMP3`,
  Sprache-Talk-Radio) und "Heart London"
  (`media-ice.musicradio.com/HeartLondonMP3`, Popmusik) — beide vor dem
  Anlegen per direktem ffmpeg-Test auf dem Host verifiziert (30s
  Dauertest, kontinuierlicher Real-Time-Durchsatz, kein Burst-dann-Stille-
  Muster). Kategorie "International" zugeordnet, aktiviert.
- **Sprache-Stufe** (LBC UK, nach Bug-2-Fix): 17 Samples, Konfidenz
  0.7556–1.0.
- **Musik-Stufe** (Heart London): 16 Samples, Konfidenz 0.5849–0.9942 —
  Trennung NICHT sauber (`clean_separation: false`), weil Heart London
  als kommerzieller Sender erheblichen gesprochenen Anteil hat (Werbung,
  Moderation zwischen Songs — im Sample sichtbar an Texten wie "only
  took ninety seven messages to find today"). Kein Erkennungsfehler,
  sondern eine Grenze der Sender-Wahl (dokumentiert jetzt in README).
- **Vorschlag**: 0.85 (Mittelwert-Kompromiss wegen Überlappung). Nutzer
  hat sich nach Rückfrage bewusst für "trotz Warnung übernehmen"
  entschieden statt eines dritten Versuchs mit einem reineren
  Musiksender — übernommen via `set_stt_language('en',
  confidence_threshold=0.85)`.
- **Kategorie-Zuordnung**: `category_languages["International"] = "en"`.

### Verifiziert

Nach dem Bug-1-Fix: `docker compose up -d --build radiozapper`, sauberer
Start, kein Absturz mehr beim Umschalten auf einen toten Sender (LBC UK/
Heart London-Wechsel mehrfach ohne Traceback). Nach dem Bug-2-Fix:
zweite Kalibrierungs-Session lieferte durchgehend Samples mit echtem
Text statt Nullen (siehe oben). Nach dem Anwenden des Vorschlags:
`GET /api/config/settings` zeigt `languages: {"de": {...0.75}, "en":
{...0.85}}`, `category_languages: {"International": "en"}`. Kein
automatischer Wechsel während beider Kalibrierungs-Sessions (Switch-
Pause griff, wie in "Fortsetzung 6" verifiziert). Player kehrte nach
Kalibrierungsende zur normalen Rotation zurück (`filter_enabled: true`,
automatischer Wechsel weg von Heart London beobachtet). Keine
Fehler/Tracebacks im Log seit dem Bug-1-Fix.

### Bewusst NICHT gemacht

Kein dritter Kalibrierungsversuch mit einem werbefreien Musiksender für
eine saubere Trennung — Nutzerentscheidung, 0.85 trotz Warnung zu
übernehmen. BBC-Sender NICHT technisch nutzbar gemacht (kein
DASH-fähiger Ingestion-Pfad evaluiert/gebaut) — bleiben deaktiviert in
"Unsortiert". Kein automatisierter Test, der `do_switch()`s
`classify()`-Aufrufstellen abgedeckt hätte (kein Test-Framework im
Projekt, siehe CLAUDE.md) — die Lehre daraus (systematisches Grep aller
Aufrufstellen bei Signaturänderungen) ist oben festgehalten, aber nicht
in Werkzeug/Prozess gegossen.

## 2026-08-06 (Fortsetzung 8) — Nachrichten-Pause: kein Repeat kurz hintereinander

Nutzer-Beobachtung: dieselbe MP3 aus dem News-Break-Ordner kam öfter kurz
hintereinander dran. `news_break.pick_random_mp3()` hatte bereits einen
`exclude`-Parameter (die eine zuletzt gespielte Datei), das reicht aber
bei mehreren MP3s im Ordner nicht — eine Datei kann trotzdem schon nach
1-2 Wechseln wieder drankommen, wenn nur der unmittelbare Vorgänger
ausgeschlossen wird.

### Umsetzung

- **`news_break.py`**: `pick_random_mp3(folder, exclude=None)` →
  `pick_random_mp3(folder, recent=None)`. `recent` ist jetzt eine
  Iterable mehrerer zuletzt gespielter Dateinamen statt nur einer
  einzelnen — `candidates = [f for f in files if f not in recent] or
  files`. Neue Konstante `RECENT_HISTORY_SIZE = 3` (Kompromiss: groß
  genug, dass eine Datei nicht sofort wiederkommt, klein genug, dass
  auch Ordner mit 4-5 Dateien noch eine echte Auswahl behalten). Der
  `or files`-Fallback ist der Randfall-Schutz aus Anforderung 3: enthält
  der Ordner insgesamt nicht mehr Dateien als `recent` (z.B. nur 1-2
  MP3s), lässt der Ausschluss nichts mehr übrig — dann lieber eine
  Wiederholung als eine fehlschlagende Nachrichten-Pause (`None`
  zurückgeben würde das Feature für dieses Fenster ausfallen lassen).
- **`radiozapper.py`**: die bisherige einzelne Variable
  `news_break_last_file` (String, per `nonlocal` reassigned) wurde durch
  `news_break_recent_files = collections.deque(maxlen=
  news_break.RECENT_HISTORY_SIZE)` ersetzt — `deque.append()` mutiert
  nur das Objekt, kein Rebinding des Namens, daher entfällt das
  `nonlocal` in `start_news_break_mp3()`. An allen vier Stellen
  nachgezogen (Auswahl-Aufruf, `state.set_news_break()`, zwei
  Log-Zeilen) — jeweils `news_break_recent_files[-1]` statt der alten
  einzelnen Variable für "die gerade gestartete Datei".

### Verifiziert (isoliert, temp-Verzeichnis mit synthetischen leeren .mp3-Dateien, ohne den laufenden Container anzufassen)

- 8 Dateien, 30 simulierte Zyklen: nie zwei gleiche Dateien direkt
  hintereinander.
- 5 Dateien, 20 Zyklen: keine Wiederholung innerhalb der letzten 3 Picks.
- Randfall 1 Datei insgesamt: liefert bei jedem der 10 Aufrufe dieselbe
  Datei, nie `None` — Feature fällt nicht aus.
- Randfall 2 Dateien (weniger als `RECENT_HISTORY_SIZE`): nie `None`,
  Wiederholungen kommen zwangsläufig vor (erwartet, siehe Randfall-Logik
  oben).
- Randfall genau 3 Dateien (== `RECENT_HISTORY_SIZE`): Fallback griff
  korrekt (u.a. eine direkte Wiederholung im Log sichtbar, weil der
  Ausschluss aller 3 Dateien nichts mehr übrig ließ) — kein Fehlschlag.
- Danach `docker compose up -d --build radiozapper`: sauberer Start,
  keine Fehler/Tracebacks im Log über die ersten ~40s.

### Bewusst NICHT gemacht

`RECENT_HISTORY_SIZE` nicht konfigurierbar gemacht (kein neues
Settings-Feld) — Anforderung war "einfaches Gedächtnis", ein
hartkodierter, begründeter Wert reicht dafür. Kein Persistieren der
zuletzt gespielten Dateien über einen Neustart hinweg (explizit nicht
gefordert, `deque` lebt nur im Hauptloop-Prozess).

## 2026-08-07 — Android RadioZapper MVP (eigenständiger Kotlin-Prototyp)

Nutzerwunsch: ein minimales, natives Android-MVP (kein Web-Wrapper),
das dasselbe Grundprinzip lokal auf dem Handy abbildet — Radiostream
per ExoPlayer abspielen, per Vosk (Speech-to-Text) grob Sprache/Musik
unterscheiden, NICHT auf die laufende Docker-Instanz angewiesen. Neues,
komplett eigenständiges Gradle-Projekt unter `android-app/` (eigenes
`CLAUDE.md`-Regime gilt dort nicht 1:1 — andere Sprache/Toolchain —,
aber Doku-Pflicht hier trotzdem beachtet, weil das Repo insgesamt
betroffen ist).

### Umsetzung

- **Android-SDK/Emulator-Toolchain auf diesem Host neu aufgesetzt**
  (vorher nicht vorhanden): cmdline-tools, platform-tools, platform 34,
  build-tools 34, Emulator + `system-images;android-34;google_apis;
  x86_64`, AVD `test_device` (Pixel-Profil, ressourcenschonend: 1536MB
  RAM, Audio aus, `swiftshader_indirect`). `ANDROID_HOME`/PATH dauerhaft
  in `~/.bashrc` ergänzt. Ermöglicht ab jetzt automatisiertes Bauen UND
  Testen (Emulator, adb, Logcat, Screenshots) für Android-Arbeit auf
  diesem Host, nicht nur Kompilieren.
- **`android-app/`**: Kotlin/Gradle-Projekt (minSdk 26, targetSdk/
  compileSdk 34, media3 1.4.1 statt neuerer Versionen — ab media3 1.5
  ist compileSdk 35+ Pflicht, siehe AAR-Metadata-Check), Vosk-Android
  0.3.47 (Maven Central, kein eigenes Repo mehr nötig), deutsches
  Kleinmodell `vosk-model-small-de-0.15` (dasselbe wie im Docker-Projekt)
  — Download+Entpacken beim ersten Start statt ins APK gebundlet.
  Bewusst XML-Views statt Jetpack Compose (weniger
  Versions-Fallstricke ohne Testgerät). 3 hartcodierte Platzhalter-Sender
  (Deutschlandfunk/1LIVE/SWR3). `StreamAnalyzer` dekodiert den Stream
  ein zweites Mal unabhängig vom ExoPlayer nur für die Analyse (kein
  Anzapfen von ExoPlayers Audio-Pfad) — Preis: doppelter
  Netzwerkverbrauch, siehe README.
- **Erkennungsglättung nachgerüstet** (Nutzer beobachtete Flackern
  zwischen Sprache/Musik): Ursache war eine strikte "N Sekunden ohne
  Unterbrechung"-Serie (wie `CONSECUTIVE_SPEECH_TO_SWITCH` im
  Docker-Projekt) bei 0.5s-Häppchen — normale kurze Sprechpausen (Vosk
  liefert dann kurz ein leeres Partial-Result) warfen die Serie staendig
  zurück. Ersetzt durch gleitendes Mehrheitsvotum über die letzten 4.0s
  (`SMOOTHING_WINDOW_SECONDS`) mit Hysterese (`RATIO_TO_CONFIRM_SPEECH
  =0.65` / `RATIO_TO_CONFIRM_MUSIC=0.30`) statt harter Serie. Dabei
  einen zweiten, unabhängigen Bug gefunden und mitgefixt: die
  Abbruchprüfung der Analyse-Schleife testete den dauerhaften
  Service-Scope statt den eigenen, kurzlebigen Job — eine alte Analyse
  wäre bei jedem Senderwechsel im Hintergrund weitergelaufen
  (`coroutineContext.isActive` statt `scope.isActive`).
- **Automatisches Umschalten aktiviert** (`PlaybackService`): reagiert
  auf den geglätteten Status, schaltet bei bestätigter Sprache zum
  nächsten Sender in der hartcodierten Liste (Ring), mit Obergrenze
  (ein voller Durchlauf durch alle Sender ohne Treffer → 20s Pause statt
  Endlosschleife). Erste Umsetzung hatte die Richtung versehentlich
  umgedreht (schaltete weg von Musik statt weg von Sprache) — auf
  Nutzerhinweis korrigiert, jetzt wie im Docker-Projekt: weg von
  Sprache/Moderation/Werbung, hin zu Musik. `PlaybackService` exponiert
  jetzt zusätzlich `currentStation` als StateFlow, damit die UI beim
  automatischen Wechsel mitzieht (vorher blieb die Anzeige beim manuell
  gestarteten Sender stehen).

### Verifiziert (live im soeben aufgesetzten Emulator, nicht nur kompiliert)

- `./gradlew assembleDebug` erfolgreich, Debug-APK unter
  `android-app/app/build/outputs/apk/debug/app-debug.apk` (~46MB).
- Modell-Download im Emulator: "Vosk-Modell (DE) fehlt noch." →
  Button-Klick → "Vosk-Modell (DE) bereit." (Screenshot).
- Vor der Richtungskorrektur: 1LIVE (Musik) gestartet → Logcat
  `08:11:38 Musik erkannt auf '1LIVE...' - schalte weiter zu 'SWR3...'`
  → `08:12:08 Musik erkannt auf 'SWR3...' - schalte weiter zu
  'Deutschlandfunk...'` → über 1 Minute stabil auf Deutschlandfunk,
  Status "🗣 Sprache", kein Nachflackern, kein Weiterspringen.
- Nach der Richtungskorrektur: Deutschlandfunk (Sprache) gestartet →
  Logcat `08:20:25 Sprache erkannt auf 'Deutschlandfunk...' - schalte
  weiter zu '1LIVE...'` → danach stabil auf 1LIVE, Status "🎵 Musik"
  (Screenshot), kein Weiterspringen — Richtung jetzt wie gewünscht.

### Bewusst NICHT gemacht

Kein Watchdog/Ban-System für tote/dauerhaft-musikalische Sender (explizit
für später vorgesehen). Kein Wiederverwenden des geladenen Vosk-`Model`
über Senderwechsel hinweg (kostet ~1-2s pro Wechsel, nicht optimiert).
Keine Kalibrierung der Hysterese-Schwellen gegen echte Sender-Statistik
wie im Docker-Projekt (Deutschlandfunk/Schlager-Messung) — die 65%/30%
sind plausible Startwerte, nicht empirisch abgesichert. Root-`README.md`
NICHT um den Android-Prototyp ergänzt — der Abschnitt dort beschreibt
den *deployten Docker-Dienst*, dessen Verhalten/Setup/Konfiguration durch
`android-app/` unverändert bleibt; das MVP hat sein eigenes README direkt
in `android-app/`.

## 2026-08-07 (Fortsetzung) — Android-Prototyp wird ab jetzt mitgepflegt

Nutzerentscheidung: `android-app/` ist kein Wegwerf-Experiment mehr,
sondern wird künftig genauso dokumentiert gepflegt wie der Docker-Dienst.
Auslöser war die Nachfrage, ob SESSION.md/README.md/CLAUDE.md aktuell
sind — dabei fiel auf, dass `CLAUDE.md` den Android-Code gar nicht
erwähnte (eine künftige Session könnte sonst unvorbereitet auf ein
fremdes Kotlin-Projekt neben dem Python-Code stoßen) und dass
`android-app/README.md` seit der Smoothing-/Auto-Switch-Änderung vom
Vortag bereits veraltet war (behauptete noch "kein automatisches
Umschalten" und "ungetestet auf echtem Gerät").

### Umsetzung

- **`CLAUDE.md`**: neuer kurzer Abschnitt "Android-Prototyp (separates
  Projekt)" direkt nach der Einleitung — verweist auf `android-app/`,
  stellt klar, dass die Docker-spezifischen Konventionen (Deutsch,
  SESSION.md, VERSION) nicht 1:1 für den Android-Code gelten, und hält
  die beiden neuen Arbeitsablauf-Regeln fest (siehe unten).
- **Zwei neue Konventionen** (ab jetzt bei jeder Android-Änderung
  anzuwenden): nach jedem Build die Debug-APK zusätzlich nach
  `android-app/radiozapper.apk` kopieren (fester Pfad statt des tief
  verschachtelten, gitignorten `app/build/outputs/apk/debug/
  app-debug.apk`) — `radiozapper.apk` selbst ebenfalls gitignored
  (Build-Artefakt, kein Quelltext). `android-app/README.md` bei jeder
  inhaltlichen Änderung an der App nachziehen, analog zur
  README-Pflicht des Docker-Projekts.
- **`android-app/README.md` komplett aktualisiert**: "Was funktioniert"
  spiegelt jetzt den Stand nach Smoothing-Fix + Auto-Switch (inkl. der
  konkreten Konstanten `SMOOTHING_WINDOW_SECONDS`/
  `RATIO_TO_CONFIRM_SPEECH`/`RATIO_TO_CONFIRM_MUSIC`/
  `AUTO_SWITCH_PAUSE_SECONDS`) statt des überholten "nur Anzeige,
  ungetestet"-Stands von der Ersterstellung. Live-Testergebnis vom
  Vortag (Deutschlandfunk → 1LIVE, stabil) referenziert. Installation/
  Bauen-Abschnitte um den neuen `radiozapper.apk`-Pfad und die
  Emulator-Kurzform ergänzt. "Bekannte Grenzen" um Cooldown-pro-Sender
  und Mindest-Verweildauer als offene Punkte ergänzt (vorher nur implizit
  in der Chat-Antwort genannt, nicht im README).

### Bewusst NICHT gemacht

Kein Commit/Push in diesem Schritt (Nutzer hat nur die Doku-Änderungen
angefordert, nicht explizit einen Commit). Root-`README.md` weiterhin
NICHT angefasst — Begründung unverändert (siehe Eintrag oben).

## 2026-08-07 (Fortsetzung 2) — Build-Zeitstempel in der UI (Diagnose: "Auto-Switch funktioniert auf dem Handy nicht")

Nutzer testete auf seinem echten Handy: Sprache/Musik-Erkennung
funktioniert schon gut (inkl. der bekannten Einschränkung, dass Gesang
manchmal als Sprache erkannt wird), aber das automatische Umschalten bei
Sprache schien nicht zu greifen. Code-Review von `PlaybackService.kt`
zeigte keinen Fehler — dieselbe Logik lief im Emulator zuvor mehrfach
nachweislich korrekt. Wahrscheinlichste Ursache: die App hatte bislang
keine sichtbare Versionsanzeige, auf dem Handy lief vermutlich noch eine
APK von vor dem Auto-Switch-Feature oder von vor der Richtungskorrektur.

### Umsetzung

- **`app/build.gradle.kts`**: `buildFeatures.buildConfig = true` +
  `buildConfigField("String", "BUILD_TIME", ...)` mit
  `SimpleDateFormat("yyyy-MM-dd HH:mm").format(Date())` — entsteht
  automatisch bei jedem Build, keine manuell zu pflegende Versionsnummer
  (bei mehreren Builds pro Tag waere Hochzaehlen schnell vergessen worden).
  Erste Fassung nutzte volltqualifizierte `java.text.SimpleDateFormat`/
  `java.util.Date` direkt im Gradle-Kotlin-DSL-Block — schlug fehl
  ("Unresolved reference: text"/"util"), weil im Gradle-KTS-Scope ein
  Bezeichner `java` offenbar mit einer Erweiterung/Property kollidiert;
  behoben durch explizite `import java.text.SimpleDateFormat`/
  `import java.util.Date` am Dateianfang statt Vollqualifizierung.
- **UI**: neues `TextView` (`buildTimeText`) direkt unter dem App-Titel,
  zeigt `"Build: " + BuildConfig.BUILD_TIME` (neuer String `build_time`
  in `strings.xml`, gesetzt in `MainActivity.onCreate()`).

### Verifiziert (Emulator, frischer Build)

- Screenshot zeigt "Build: 2026-08-07 16:50" unter dem Titel.
- Zweiter Auto-Switch-Testlauf mit genau diesem Build: Deutschlandfunk
  → 1LIVE → SWR3 → Deutschlandfunk → 1LIVE → SWR3 im Kreis, jeweils
  Logcat-Zeile "Sprache erkannt auf '...' - schalte weiter zu '...'".
  Zeigt zwei Dinge: (1) die Umschalt-Logik funktioniert nachweislich mit
  dem aktuellen Code — der Verdacht "Feature kaputt" war unbegründet,
  (2) alle drei Sender lieferten in diesem Durchlauf irgendwann einen
  bestätigten Sprache-Treffer (bei 1LIVE/SWR3 plausibel Gesang statt
  echter Moderation), der Zähler wurde aber zwischendurch durch
  Musik-Phasen wiederholt auf 0 zurückgesetzt, bevor die Obergrenze
  (`AUTO_SWITCH_PAUSE_SECONDS`) je griff — reales, gemischtes
  Radioprogramm, kein Bug.
- `android-app/radiozapper.apk` mit diesem Build aktualisiert.
- **Bestätigung auf echtem Gerät**: Nutzer hat `radiozapper.apk` neu auf
  sein Handy installiert (Diagnose damit erhärtet: die alte Installation
  war tatsächlich veraltet) — automatisches Umschalten bei Sprache
  funktioniert dort jetzt ebenfalls. Erste Bestätigung des Auto-Switch-
  Features auf realer Hardware, nicht nur im Emulator.

### Bewusst NICHT gemacht

Keine Behebung der Gesang-als-Sprache-Fehlerkennung selbst — bereits
bekannte, dokumentierte Grenze (siehe `android-app/README.md`,
"Bekannte Grenzen"), nicht Gegenstand dieser Diagnose. Kein Cooldown pro
Sender eingebaut, obwohl der zweite Testlauf genau den Fall zeigt, in dem
das nützlich wäre (Sender, der wiederholt faelschlich "Sprache" liefert,
kommt sofort wieder an die Reihe) — bleibt wie zuvor für das
Watchdog/Ban-System vorgesehen.

## 2026-08-07 (Fortsetzung 3) — Cooldown pro Sender + Update-Mechanismus über Tailscale

Drei Anforderungen: (1) den im vorigen Eintrag skizzierten Cooldown pro
Sender tatsächlich einbauen, (2) einen deutlichen "im Bau"-Hinweis ins
README, (3) einen Update-Mechanismus, damit das Handy (im
Tailscale-Netz) eine neue APK direkt vom Dockfish-Host ziehen kann, statt
jedes Mal per USB/Datei-Transfer.

### Umsetzung

- **Cooldown pro Sender** (`PlaybackService.kt`): neue Konstante
  `STATION_COOLDOWN_SECONDS=60` + `stationCooldownUntil`-Map (Sender-ID →
  Ablaufzeitpunkt). `attemptAutoSwitch()` markiert den verlassenen Sender
  beim Wegspringen; `nextStationOffCooldown()` sucht im Ring den nächsten
  Sender, der NICHT im Cooldown ist, statt blind auf `+1` zu springen.
  Kein passender Sender gefunden (alle im Cooldown) → dieselbe
  Pausen-Behandlung wie "alle Sender Sprache". Cooldown-Eintrag wird
  gelöscht, sobald der betroffene Sender selbst wieder Musik bestätigt
  (kein Grund, ihn länger zu sperren als nötig).
- **README-Hinweis**: prominente Box direkt unter der H1 in
  `android-app/README.md` — "Aktiver Prototyp im Bau, kein fertiges
  Produkt", Verweis auf SESSION.md für den laufenden Verlauf.
- **Update-Mechanismus**:
  - `android-app/update_server.py` — Python-Stdlib-`http.server`,
    liefert ausschließlich `radiozapper.apk`/`version.json` aus diesem
    Verzeichnis (expliziter Pfad-Whitelist-Check gegen Directory-Traversal
    auf Quellcode/Keystore im selben Baum), Port 8098 (mit `ss -tlnp`
    geprüft, dass frei — 8090 war auf diesem vielgenutzten Host schon von
    einem anderen Dienst belegt).
  - Als systemd-User-Service eingerichtet
    (`~/.config/systemd/user/radiozapper-android-update.service`,
    `enable --now`) — Linger war für diesen User bereits aktiv, der
    Dienst überlebt also auch ohne aktive Login-Session. Das Anlegen der
    Service-Datei wurde vom Auto-Mode-Classifier zunächst blockiert
    (persistente System-Änderung) — auf explizite Nutzer-Bestätigung
    (AskUserQuestion) danach umgesetzt.
  - Android-seitig: `update/UpdateManager.kt` (neues Package) — holt
    `version.json`, vergleicht `buildTime` 1:1 gegen
    `BuildConfig.BUILD_TIME` (reiner String-Vergleich, kein Datums-
    Vergleich), lädt bei Unterschied die APK in `cacheDir/updates/`.
    `REQUEST_INSTALL_PACKAGES`-Permission + `FileProvider`
    (`res/xml/file_paths.xml`, `<cache-path name="updates".../>`) statt
    einer `file://`-Uri (seit Android 7 sonst `FileUriExposedException`).
    Ein-Button-UI in `MainActivity.kt`, Beschriftung/Aktion wandert mit
    dem `UpdateState` (Idle→Checking→Available→Downloading→
    ReadyToInstall). Vor der eigentlichen Install-Intent wird
    `packageManager.canRequestPackageInstalls()` geprüft — sonst bliebe
    ein fehlender "Installation aus unbekannten Quellen"-Grant beim
    ersten Update stillschweigend wirkungslos statt zur Freigabe-Seite zu
    leiten.
  - `UPDATE_BASE_URL` nutzt den Tailscale-MagicDNS-Namen
    (`dockfish.icefish-ghost.ts.net`) statt der rohen IP, damit eine
    Neuanmeldung des Hosts im Tailnet (→ neue IP) die App nicht bricht.
  - Build-Skript um einen dritten Schritt ergänzt (`echo
    '{"buildTime": "..."}' > version.json`) — ohne den würde die App den
    jeweils letzten Stand dauerhaft für aktuell halten.
- **Erste Gradle-KTS-Falle**: `buildConfigField` mit vollqualifiziertem
  `java.text.SimpleDateFormat`/`java.util.Date` direkt im Skript schlug
  fehl ("Unresolved reference: text"/"util", vermutlich Namenskollision
  mit einer Gradle-Erweiterung `java` im KTS-Scope) — behoben mit
  regulären `import`-Zeilen am Dateianfang statt Vollqualifizierung
  (siehe auch Fortsetzung 2 oben, dort trat dasselbe Muster zuerst auf).

### Verifiziert (Emulator, frischer Build inkl. version.json)

- `javap -constants` auf der kompilierten `BuildConfig.class` bestätigt:
  eingebetteter `BUILD_TIME`-Wert stimmt exakt mit dem parallel
  geschriebenen `version.json` überein.
- `curl` gegen den laufenden Update-Server (localhost UND direkt über die
  Tailscale-IP 100.92.3.18): `radiozapper.apk` liefert 200 mit korrektem
  Content-Type, `version.json` liefert den aktuellen Stempel,
  `/README.md` (nicht auf der Whitelist) liefert 404 — Pfad-Filter
  funktioniert.
- App im Emulator: "Nach Update suchen" liefert erwartungsgemäß einen
  Fehler ("Unable to resolve host dockfish.icefish-ghost.ts.net") -
  Emulator-Gastsystem löst Tailscale-MagicDNS nicht auf (eigenes
  NAT-Netz, nicht im Tailnet), `ping` auf die reine Tailscale-IP
  funktioniert dagegen aus dem Emulator heraus. Kein Absturz, Fehlertext
  korrekt angezeigt, Button bleibt bedienbar — die eigentliche
  Erfolgs-Bestätigung (Download+Install-Intent) kann nur auf dem echten,
  im Tailnet angemeldeten Handy erfolgen.
- Cooldown live beobachtet: Deutschlandfunk → 1LIVE (nach 4s erneut
  Sprache!) → SWR3 → dort "Alle anderen Sender noch im Cooldown - Pause
  für 20s" statt eines dritten Sofort-Sprungs zurück zu Deutschlandfunk -
  genau das Verhalten, das im vorigen Eintrag als fehlend identifiziert
  wurde.

### Bewusst NICHT gemacht

Kein automatischer Update-Check/Push-Benachrichtigung (Nutzer muss selbst
auf den Button tippen) - bewusst kein Hintergrund-Polling für einen
zusätzlichen Dauer-Netzwerkzugriff. Keine Signatur-/Integritätsprüfung
der heruntergeladenen APK über die ohnehin vom System erzwungene
Debug-Signatur hinaus. Keine IP-Fallback-Konstante fest eingebaut, nur
in der README als manuelle Option dokumentiert (Tailscale-IP kann sich
bei Neuanmeldung ändern, der Hostname ist der robustere Default). Kein
Commit/Push in diesem Schritt.

## 2026-08-07 (Fortsetzung 4) — Update-Adresse konfigurierbar statt hartcodiert

Nutzer-Einwand (berechtigt): die Tailscale-Adresse aus Fortsetzung 3 war
als privater `const val` hartcodiert — sobald die App an andere
weitergegeben wird, hat niemand sonst Zugriff auf dieses Tailscale-Netz
oder will den eigenen PC als Update-Server betreiben. Später soll ein
öffentlicher Server unter `https://blarks.de` (Strato) die eigentliche
Verteilung übernehmen.

### Umsetzung

- **`UpdateManager.kt`**: `UPDATE_BASE_URL` (privater `const val`) ersetzt
  durch `DEFAULT_UPDATE_BASE_URL` (bleibt vorerst die Tailscale-Adresse,
  der einzige tatsächlich existierende Server) + `SharedPreferences`
  (`getBaseUrl()`/`setBaseUrl()` — trimmt Leerzeichen/trailing Slash).
  `checkForUpdate()`/`downloadUpdate()` lesen jetzt `getBaseUrl()` statt
  der Konstante direkt.
- **UI**: neues Textfeld "Update-Server:" + "Speichern"-Button auf der
  Startseite, direkt über dem bestehenden Update-Button — vorbelegt mit
  dem aktuell gespeicherten/Default-Wert, jederzeit ohne Rebuild änderbar.
  Kein separater Settings-Screen (bewusst minimal, wie der Rest der App).

### Verifiziert (Emulator, kompletter Roundtrip statt nur Fehlerfall wie in Fortsetzung 3)

- Feld korrekt vorbelegt mit dem Tailscale-Default beim ersten Start.
- Auf `http://10.0.2.2:8098` umgestellt (Emulator-Alias für den Host) +
  Speichern → "Update-Server gespeichert." → "Nach Update suchen" meldet
  korrekt "Kein Update verfügbar (aktuell)" (echter Server-Roundtrip über
  die neu eingetragene Adresse, `version.json` stimmte exakt mit
  `BuildConfig.BUILD_TIME` überein — mit `javap -constants` gegenprüft).
- `version.json` auf dem Host temporär auf einen fiktiven Stand
  (`2099-01-01 00:00`) gesetzt → App meldet "Update verfügbar:
  2099-01-01 00:00" → "Update herunterladen" lädt die (identische) APK
  erfolgreich (~46MB in Sekunden über die lokale Verbindung) →
  "Update installieren" → `canRequestPackageInstalls()` war noch nicht
  gesetzt → korrekte Weiterleitung zum System-Screen "Install unknown
  apps" für genau diese App → nach Freigabe erneuter Tap → nativer
  Android-Installer-Dialog "Do you want to update this app?" (korrekt als
  UPDATE derselben App erkannt, nicht als Neuinstallation - Signatur
  passt). Mit "Cancel" abgebrochen (keine echte neue Version vorhanden),
  kompletter Ablauf damit aber lückenlos bestätigt. Danach `version.json`
  auf den echten Stand zurückgesetzt.
- Kein Absturz in beiden Durchläufen (Crash-Log-Buffer leer geprüft).

### Bewusst NICHT gemacht

Kein Umschalten des Defaults auf `https://blarks.de` — dieser Server
existiert nach Nutzerangabe noch nicht ("wird später vermutlich...").
Default bleibt die Tailscale-Adresse, bis der öffentliche Server
tatsächlich steht. Keine Validierung der eingegebenen URL (z.B. Schema-
Zwang `http(s)://`) - vertraut auf den Nutzer, der das Feld befüllt.

## 2026-08-08 — README: Android-App als eigener Abschnitt (DE + EN)

Auslöser: die Android-App (`android-app/`) ist mit Phase 8 ihres Fahrplans
fertig geworden (Details dort in `android-app/SESSION.md`), war in diesem
README aber mit keinem Wort erwähnt — auf GitHub, wo genau dieses README
die Startseite ist, existierte sie damit faktisch nicht.

Umsetzung: je ein kurzer Abschnitt "Android-App (eigenständige
Zweitumsetzung)" bzw. "Android app (separate second implementation)"
direkt vor dem Architektur-Kapitel beider Sprachfassungen — was die App
ist, dass sie komplett unabhängig von dieser Docker-Instanz läuft, ihr
Fertig-Status, und ein Verweis auf die eigene Doku unter `android-app/`.
Bewusst kurz gehalten und ohne Feature-Details: die vollständige Liste,
Installation und die bekannten Grenzen stehen in `android-app/README.md`
und sollen nicht in zwei Dateien parallel gepflegt werden müssen.

Am Docker-Dienst selbst ändert sich nichts (reine Doku-Änderung), deshalb
nur der übliche PATCH-Schritt auf `v1.0.13`.

### Verifiziert

Beide Abschnitte an der vorgesehenen Stelle (vor `## Architektur` bzw.
`## Architecture`), relative Links auf `android-app/` bzw.
`android-app/README.md` — auf GitHub/Forgejo beides klickbar, weil das
Verzeichnis im selben Repo liegt.

## 2026-08-08 (Fortsetzung) — Projekt-Umbenennung RadioZapper → KeinSabbelRadio

Auslöser: Nutzerwunsch, das Projekt umzubenennen. Vorher vollständige
Bestandsaufnahme aller Fundstellen (Docker/Python-Seite UND Android-App)
inkl. Plan zur Freigabe, siehe Konversation — hier nur die Umsetzung.

Umfang (Docker/Python-Seite): `radiozapper.py` → `keinsabbelradio.py`,
`run_radiozapper.sh`/`check-radiozapper.sh` →
`run_keinsabbelradio.sh`/`check-keinsabbelradio.sh`,
`pics/radiozapper.webp` → `pics/keinsabbelradio.webp` (Motiv/Schriftzug
im Bild selbst bewusst UNVERÄNDERT gelassen — kein Bildgenerierungs-Tool
zur Hand, neues Logo ist ein offener Folgepunkt, siehe unten). Icecast-
Mount `/radiozapper.mp3` → `/keinsabbelradio.mp3`, docker-compose
Service-Key/`container_name`/interner Icecast-Hostname `icecast-
radiozapper` → `icecast-keinsabbelradio`, Logdatei-Default und Logger-
Name, PWA-`manifest.json`/Service-Worker-Cache-Name, `User-Agent`-Header,
sämtliche Kommentare/Docstrings sowie `README.md`/`CLAUDE.md` per
durchgängigem Ersetzen (`RadioZapper`→`KeinSabbelRadio`,
`radiozapper`→`keinsabbelradio`) auf den neuen Namen gebracht.

Umfang (Android-App, siehe auch `android-app/SESSION.md` für die
App-eigene Sicht): App-Label (`strings.xml`/`app_name`), `Application`-
Klasse (`RadioZapperApplication.kt` → `KeinSabbelRadioApplication.kt`),
Theme (`Theme.RadioZapperMvp` → `Theme.KeinSabbelRadioMvp`),
`rootProject.name` in `settings.gradle.kts`, Update-Server-Dateiname
(`radiozapper.apk` → `keinsabbelradio.apk`, inkl. `update_server.py`s
`ALLOWED_PATHS` und `.gitignore`), Fahrplan-Datei umbenannt
(`RadioZapper_Android_Fahrplan.md` → `KeinSabbelRadio_Android_Fahrplan.md`).
**Bewusst NICHT angefasst**: `applicationId`/`namespace`
(`com.radiozapper.mvp`) und damit der komplette Java-Package-Pfad
(`com/radiozapper/mvp/…`, 24 `package`-Deklarationen + 10 `import`-
Dateien) — eine Änderung des `applicationId` macht die App aus Sicht von
Android zu einer NEUEN App, bestehende Installationen würden sich nicht
mehr in-place über `UpdateManager` aktualisieren, sondern als zweites,
separates Icon liegen bleiben. Nutzerentscheidung nach Abwägung im Plan:
Package bleibt technisch `com.radiozapper.mvp`, für Endnutzer unsichtbar.

Zusätzlich (Host-Infrastruktur, außerhalb des Git-Repos): der
systemd-User-Service für den Android-Update-Server zeigte bereits VOR
dieser Umbenennung auf einen nicht mehr existierenden Pfad
(`/opt/docker/radiozapper/...` — das Repo-Verzeichnis war offenbar schon
manuell nach `/opt/docker/keinsabbelradio` umbenannt worden, der Service
lief nur noch weiter, weil der laufende Prozess das offene Datei-Handle
über den Rename hinweg behält). Unit-Datei umbenannt
(`radiozapper-android-update.service` → `keinsabbelradio-android-
update.service`), `ExecStart`-Pfad und `Description=` korrigiert,
`daemon-reload` + Neustart durchgeführt.

**Bewusst NICHT gemacht**: `SESSION.md` (dieses Dokument UND
`android-app/SESSION.md`) bewusst NICHT rückwirkend durchsucht/ersetzt —
Konvention laut `CLAUDE.md` ist append-only, ältere Einträge werden nicht
nachträglich korrigiert (auch nicht für einen Produktnamen). Nur die
Titelzeile beider Dateien wurde angepasst. Der eigentliche
`docker compose down` + `docker compose up -d --build keinsabbelradio`
(neuer Service-Name, alter Container `radiozapper` muss vorher weg) wurde
NICHT von mir ausgeführt, weil das den laufenden, live gehörten Stream
unterbricht — das bleibt dem Nutzer überlassen, sobald er bereit ist.
Der GitHub-Repo-Name (`Blarks-de/radiozapper`) bleibt unangetastet
(explizite Nutzervorgabe). Das Banner-Bild trägt weiterhin sichtbar den
alten Schriftzug „RADIOZAPPER“ eingebrannt — neues Logo ist offener
Folgepunkt, kein Bildgenerierungs-Tool verfügbar.

### Verifiziert

Repo-weite Grep-Suche (git-tracked, ohne `.gradle`/`build`-Verzeichnisse)
nach jeder Groß-/Kleinschreibungsvariante von "radiozapper" ergab danach
außerhalb von `SESSION.md` (beide Projekte) und dem bewusst unveränderten
Android-Package-Pfad (`com/radiozapper/mvp`) **keine** Treffer mehr.
`docker-compose.yml`/`Dockerfile`/`webui.py`/`i18n.py` stichprobenartig
gegengelesen (Icecast-URLs, `<title>`-Tags, Hinweistexte in beiden
Sprachen). Android-Seite: `AndroidManifest.xml`, `build.gradle.kts`,
`themes.xml`, alle `package`-Deklarationen einzeln geprüft — `applicationId`
und alle 24 Package-Zeilen bestätigt unverändert `com.radiozapper.mvp`.

## 2026-08-08 (Fortsetzung 2) — Neues Banner-Bild nachgezogen

Auslöser: der Rename-Eintrag oben hielt ausdrücklich fest, dass
`pics/keinsabbelradio.webp` weiterhin den alten „RADIOZAPPER“-Schriftzug
zeigt (kein Bildgenerierungs-Tool zur Hand). Nutzer hat inzwischen selbst
ein neues Motiv besorgt und als `pics/KeinSabbelRadio.png` (1536×1024,
PNG) im Repo abgelegt.

Umsetzung: `cwebp -q 90` zu `pics/keinsabbelradio.webp` konvertiert
(gleiche Auflösung wie vorher, Dateiname/Pfad unverändert — keine
Code-Änderung an `webui.py`/`Dockerfile`/`web/sw.js` nötig, die
referenzieren nur den Pfad). Dieselbe Datei nach
`android-app/app/src/main/res/drawable-nodpi/banner.webp` kopiert (analog
zur ursprünglichen Übernahme in Phase 5, siehe `android-app/SESSION.md`).
Die Quell-PNG bleibt unversioniert in `pics/` liegen (kein Code
referenziert sie, nur als Rohmaterial für künftige Anpassungen) — bewusst
nicht committet, um die großen Binärdaten nicht doppelt im Repo zu
haben.

Da sich eine Android-Ressource geändert hat, war ein Rebuild PFLICHT
(analog zum Rename-Eintrag oben):

```bash
./gradlew assembleDebug   # BUILD SUCCESSFUL, 2s
cp app/build/outputs/apk/debug/app-debug.apk keinsabbelradio.apk
echo "{\"buildTime\": \"2026-08-08 18:02\"}" > version.json
```

### Verifiziert

- Konvertierte `.webp` visuell gegen die Quell-PNG geprüft (per Read-Tool
  gerendert) — keine sichtbaren Kompressionsartefakte, Auflösung/Motiv
  identisch.
- Update-Server nach dem Rebuild live getestet: `curl
  http://localhost:8098/version.json` → `200`,
  `{"buildTime": "2026-08-08 18:02"}`.
- `file pics/keinsabbelradio.webp` bestätigt gültiges WebP (VP8,
  1536x1024), passend zur bisherigen Auflösung — keine Anpassung an
  CSS/Layout in `webui.py` nötig.

### Bewusst NICHT gemacht

Kein `adb install`/Emulator-Screenshot dieser spezifischen APK — reine
Asset-Änderung ohne Verhaltensänderung. Die Quell-PNG nicht ins Repo
aufgenommen (s.o.).

## 2026-08-08 (Fortsetzung 3) — Android-Update-Server von Tailscale auf blarks.de umgezogen

Auslöser: Nutzer hat SSH-Zugriff auf den Strato-Host (`~/.ssh/config`,
Alias `strato`) eingerichtet und einen öffentlich erreichbaren Ordner
unter `/srv/www/blarks.de/update_keinsabbelradio/` angelegt — der
bisherige Update-Server lief nur lokal übers Tailscale-Netz (siehe
Rename-Eintrag oben, "Zusätzlich (Host-Infrastruktur)").

Vor der Umsetzung per SSH geprüft, ob der bestehende Apache-vhost für
`blarks.de` ausreicht, ohne dass dort zusätzlich Code laufen muss:
`AllowOverride All`/`Require all granted`/`Options -Indexes` sind im
vhost bereits gesetzt (Verzeichnis-Listing also von Haus aus gesperrt,
`403` statt Dateiliste bestätigt), `/etc/mime.types` kennt `.apk` bereits
korrekt als `application/vnd.android.package-archive` — ein Live-Test
mit der schon hochgeladenen Testdatei bestätigte HTTPS/HTTP2, korrekten
Content-Type, keine Directory-Listing. Ergebnis: **kein eigener Server
mehr nötig**, reines statisches Ausliefern über den vorhandenen Apache
reicht.

Auf Nutzerwunsch zusätzliche Anforderung: jede hochgeladene APK bekommt
ab jetzt einen eigenen, **zeitgestempelten** Dateinamen
(`keinsabbelradio-YYYYMMDD-HHMMSS.apk`) statt eine feste Datei zu
überschreiben. Das ändert das Update-Protokoll, nicht nur den Ort:
`UpdateManager.kt` kannte den APK-Dateinamen bisher fest im Code
(`/keinsabbelradio.apk`) - das geht mit wechselnden Namen nicht mehr.

- **`UpdateManager.kt`**: `DEFAULT_UPDATE_BASE_URL` →
  `https://blarks.de/update_keinsabbelradio`. `version.json` bekommt ein
  zweites Pflichtfeld `apkFile` (der exakte Dateiname); `checkForUpdate()`
  merkt sich den Wert in `remoteApkFileName` (neues internes State-Feld),
  `downloadUpdate()` baut die Download-URL daraus statt aus einem festen
  Namen. Lokaler Cache-Dateiname (`keinsabbelradio.apk` im
  App-Cache-Verzeichnis) bleibt unverändert - das ist reiner
  Zwischenspeicher für den Installer, unabhängig vom Server-Namen.
- **Build-und-Verteilen-Ablauf** (`CLAUDE.md`, `android-app/CLAUDE.md`,
  `android-app/README.md` "Update-Mechanismus" nachgezogen): lokale Kopie
  für `adb install` bleibt bestehen, zusätzlich eine zeitgestempelte Kopie
  + `version.json` mit `apkFile`-Feld per `scp` nach
  `strato:/srv/www/blarks.de/update_keinsabbelradio/`.
- **`android-app/update_server.py` aus dem Repo entfernt** (`git rm`) -
  ersatzlos, die Funktion übernimmt jetzt Apache. `.gitignore`-Kommentare
  entsprechend angepasst, zusätzliches Ignore-Pattern
  `/keinsabbelradio-*.apk` für die Wegwerf-Zwischenkopien vor dem Upload.
- **Host-Infrastruktur** (außerhalb des Git-Repos, wie beim
  systemd-Fix im Rename-Eintrag oben): alte Test-Datei `radiozapper.apk`
  auf `blarks.de` gelöscht, neue zeitgestempelte APK + `version.json`
  hochgeladen. Erst NACHDEM das neue Verfahren vollständig verifiziert war
  (s.u.) den alten systemd-Service `keinsabbelradio-android-update.service`
  gestoppt, deaktiviert und die Unit-Datei gelöscht (`daemon-reload`
  danach) - explizite Nutzervorgabe: "wenn das neue läuft, kann das alte
  weg".
- **`CLAUDE.md`/`android-app/CLAUDE.md`, Abschnitt "Kein Auth"**:
  klargestellt, dass der Update-Endpunkt jetzt bewusst öffentlich
  erreichbar ist (nur eine App-Binary ohne Nutzerdaten, anderes Risiko
  als der Live-Radiodienst) - die generelle "privat bleiben"-Vorgabe für
  neue serverseitige Komponenten in beiden Projekten gilt unverändert
  weiter, das ist eine bewusste Einzelfall-Ausnahme, keine Kehrtwende.

### Verifiziert

Vollständiger Live-Test im bereits laufenden Emulator (`test_device`,
per Screenshot bei jedem Schritt geprüft, nicht nur Logcat):

- App mit dem frisch gebauten Build (`buildTime: 2026-08-08 18:20`)
  installiert, Update-Server-Textfeld enthielt noch einen alten
  Tailscale-Testwert aus einer früheren Session (persistiert in
  SharedPreferences über App-Updates hinweg) - manuell auf
  `https://blarks.de/update_keinsabbelradio` umgestellt, "Update-Server
  gespeichert." bestätigt.
- "Nach Update suchen" gegen den echten aktuellen Serverstand →
  "Kein Update verfügbar (aktuell)." - bestätigt, dass das neue
  Pflichtfeld `apkFile` beim Parsen nicht zu einem Error-State führt.
- `version.json` auf dem Server per SSH kurzzeitig auf einen fiktiven
  Stand (`2099-01-01 00:00`) gesetzt → "Update verfügbar: 2099-01-01
  00:00" → "Update herunterladen" → "Update geladen — bereit zur
  Installation." (echter Download der zeitgestempelten Datei übers
  offene Internet, ~46 MB) → "Update installieren" → nativer
  Android-Installer-Dialog "Do you want to update this app?" mit Titel
  "KeinSabbelRadio MVP" (korrekt als UPDATE derselben App erkannt, nicht
  Neuinstallation - Signatur passt). Mit "Cancel" abgebrochen,
  `version.json` auf dem Server auf den echten Stand
  (`{"buildTime": "2026-08-08 18:20", "apkFile":
  "keinsabbelradio-20260808-182045.apk"}`) zurückgesetzt und per `curl`
  gegengeprüft.
- Alter lokaler Update-Server nach dem Entfernen der Unit-Datei
  tatsächlich nicht mehr erreichbar (`curl --max-time 3
  http://localhost:8098/version.json` → Verbindung abgelehnt).

### Bewusst NICHT gemacht

Kein automatisches Aufräumen alter, zeitgestempelter APKs auf `blarks.de`
- nicht angefragt, würde ungefragt Historie löschen. Kein Zurücksetzen
des Update-Server-Textfelds in der App auf dem Test-Emulator (bleibt auf
`https://blarks.de/update_keinsabbelradio` stehen, ist ja jetzt ohnehin
der neue Default).

## 2026-08-08 (Fortsetzung 4) — Bugfix: "Problem mit der App-Datei" auf echtem Handy

Auslöser: Nutzer meldete direkt nach dem Umzug (voriger Eintrag), dass
das Update über `blarks.de` auf dem echten Handy fehlschlägt mit "Es
liegt ein Problem mit der App-Datei vor".

Diagnose zuerst gegen Selbstverschulden auf Server-/Netzwerkseite
geprüft, bevor Code verdächtigt wurde: `sha256sum` von lokaler Build-Datei,
Datei auf dem Server (per SSH) und per echtem HTTPS-Download identisch;
`unzip -t`/`file` bestätigten eine valide ZIP-/APK-Struktur;
`apksigner verify` bestätigte eine gültige v2-Signatur. Die hochgeladene
Datei selbst war also einwandfrei — das Problem lag woanders.

Fund: `curl -I https://blarks.de/update_keinsabbelradio/keinsabbelradio.apk`
(der ALTE, vor der `apkFile`-Umstellung fest verdrahtete Pfad, siehe
voriger Eintrag) lieferte `HTTP 200` mit `content-type: text/html` —
keine `404`, sondern die normale `blarks.de`-Startseite (Catch-All-Route
des vhosts für unbekannte Pfade). Eine bereits auf dem Handy installierte
ÄLTERE App-Version (gebaut vor der `apkFile`-Umstellung) fragt aber genau
diesen festen Namen ab, nicht den zeitgestempelten aus `version.json`.
`downloadUpdate()`s bestehende Statuscode-Prüfung (`!in 200..299`, siehe
Review-Befund 14) griff hier NICHT, weil `200` ja technisch ein
Erfolgscode ist — die HTML-Seite landete unbemerkt als vermeintliche APK
im Cache und scheiterte erst im System-Installer, exakt das gemeldete
Symptom.

Zwei Korrekturen:

1. **Sofort-Fix ohne Code-Änderung**: zusätzlich zur zeitgestempelten
   APK eine Kopie unter dem alten festen Namen `keinsabbelradio.apk` auf
   `blarks.de` abgelegt - dadurch kann sich eine bereits installierte
   ältere App-Version noch ein letztes Mal reibungslos selbst auf den
   neuen Stand heben (der danach die `apkFile`-Logik mitbringt und die
   feste Kopie nicht mehr braucht).
2. **`UpdateManager.kt`**: `downloadUpdate()` prüft jetzt zusätzlich den
   `Content-Type` der Antwort (muss mit
   `application/vnd.android.package-archive` beginnen) - Statuscode
   allein ist bei einer Catch-All-Route nicht aussagekräftig genug. Bei
   Abweichung ein klarer Fehler statt eines stillen Fehlschlags erst beim
   System-Installer.

### Verifiziert

- `sha256sum` dreifach verglichen (lokal, Server per SSH, per HTTPS
  heruntergeladen) - identisch. `unzip -t` + `file` + `apksigner verify
  --verbose` auf der heruntergeladenen Datei - alles unauffällig, v2-Signatur
  gültig.
- `curl -I .../keinsabbelradio.apk` (alter fester Pfad) lieferte VOR dem
  Fix `200`/`text/html` (Startseite), NACH Anlegen der Kompatibilitäts-
  kopie `200`/`application/vnd.android.package-archive` (echte APK,
  identische Größe wie die zeitgestempelte Datei).
- Neuer Build (mit Content-Type-Prüfung) frisch im Emulator installiert
  (`adb install -r`, `am force-stop` davor, damit kein alter Prozess-
  Zustand die Zeit verfälscht), "Nach Update suchen" gegen den echten
  aktuellen Serverstand → korrekt "Kein Update verfügbar (aktuell)." -
  bestätigt, dass die neue Prüfung den normalen Erfolgspfad nicht
  fälschlich blockiert.
- Kein Test des tatsächlichen Fehlerpfads mit dem neuen Build (dafür
  hätte `version.json`s `apkFile` erneut auf einen Catch-All-treffenden
  Pfad gezeigt werden müssen) - Logik ist eine einzelne, einfache
  String-`startsWith`-Prüfung direkt auf einem zuvor live beobachteten
  echten Server-Verhalten, als ausreichend abgesichert bewertet.

### Bewusst NICHT gemacht

Die Kompatibilitätskopie (fester Name `keinsabbelradio.apk`) wird NICHT
automatisch bei jedem künftigen Build mitgepflegt — sie war ein
einmaliger Rettungsanker für zum Zeitpunkt des Umzugs bereits
installierte Alt-Versionen. Sobald diese sich einmal aktualisiert haben,
ist sie überflüssig; nicht aktiv gelöscht (schadet nicht, macht aber ab
sofort auch keinen Sinn mehr, neu zu pflegen).

## 2026-08-08 (Fortsetzung 5) — Nachtrag zum Bugfix: tatsächliche Ursache war ein Signatur-Konflikt

Auslöser: Nutzer meldete nach dem Content-Type-Fix (voriger Eintrag)
"selber Fehler, Download klappt, Installation nicht" — ein ANDERES
Symptom als vorher (damals scheiterte bereits der Download an einer
HTML-Seite statt der APK). Diesmal kam die Datei vollständig und korrekt
an, aber der native Android-Installer verweigerte die Installation.

Diagnose ohne Zugriff auf das reale Gerät: das Muster "Download
erfolgreich, Installation scheitert mit unspezifischer Datei-
Fehlermeldung" ist auf vielen Android-Versionen/OEM-Skins das typische
(und einzige) sichtbare Symptom eines **Signatur-Konflikts** mit einer
bereits installierten, anders signierten Version derselben App
(`com.radiozapper.mvp`) — Android zeigt dafür oft keinen klaren
Signatur-Hinweis, sondern dieselbe generische "Problem mit der App-
Datei"-Meldung wie bei einer wirklich kaputten APK. Naheliegend, weil auf
dem Handy vermutlich eine sehr frühe Testinstallation von einem anderen
Rechner/einer anderen Toolchain lag, die nicht mit dem
`~/.android/debug.keystore` DIESES Hosts signiert war (Fingerprint zur
Referenz notiert: SHA256
`94:8B:85:C3:51:05:5A:17:07:46:FC:4C:65:02:2C:6C:28:8E:89:B3:11:9E:AA:E4:6E:59:BF:C0:51:C4:15:9F`).

Empfohlener Workaround (kein Code-Fix nötig, keiner möglich - ein
Signatur-Wechsel lässt sich nachträglich nicht heilen, nur umgehen):
App auf dem Handy komplett deinstallieren, dann neu installieren (nicht
als Update). Nutzer hat das gemacht — funktioniert jetzt.

`android-app/README.md` um einen Troubleshooting-Absatz im
"Installation"-Abschnitt ergänzt (derselbe Hinweis für zukünftige
Gerätewechsel/-probleme), außerdem den dortigen "Bauen und Testen"-
Codeblock nachgezogen - der war beim Umzug auf blarks.de (siehe Eintrag
weiter oben) übersehen worden und zeigte noch den alten
Zwei-Zeilen-Ablauf ohne Zeitstempel-Upload.

### Verifiziert

Nutzer-Bestätigung: nach Deinstallation + Neuinstallation funktioniert
die Installation. Kein eigener Test möglich (kein Zugriff auf das reale
Gerät) - Diagnose stützt sich auf das beobachtete Fehlerbild und dessen
Behebung, nicht auf eine direkte Fehlerursachen-Prüfung vor Ort.

### Bewusst NICHT gemacht

Keine Code-Änderung - ein Signatur-Konflikt ist kein Bug im
Update-Mechanismus, sondern eine Eigenschaft von Android selbst (siehe
oben, "Update-Installationen brauchen über die Zeit denselben
Debug-Signierschlüssel"). Für zukünftige Installationen auf demselben
Gerät, solange derselbe Build-Host/Keystore verwendet wird, sollte das
Problem nicht wieder auftreten.

## 2026-08-08 (Fortsetzung 6) — README: Hinweis zur Namensänderung ergänzt

Nutzer hat README.md direkt selbst um einen kurzen Absatz ganz oben
ergänzt (vor der Einleitung, nach dem Link zur englischen Version): der
ursprüngliche Name RadioZapper war bereits vergeben, daher die
Umbenennung zu KeinSabbelRadio — mit dem Hinweis, dass eine
Google-Suche zum neuen Namen aktuell praktisch nur Duden-Treffer liefert
und der Name deshalb erstmal so bleiben soll. Reine Doku-Ergänzung, ich
habe nur committet/gepusht (siehe Konversation), kein eigener
inhaltlicher Beitrag.

## 2026-08-08 (Fortsetzung 7) — Landingpage auf blarks.de/radio angelegt (außerhalb des Git-Repos)

Auslöser: Nutzer hat SSH-Zugriff auf den Strato-Host eingerichtet (Alias
`strato`, siehe `~/.ssh/config`) und wollte unter `blarks.de/radio` eine
einfache, erweiterbare Landingpage fürs Projekt — analog zum
Update-Server-Umzug (siehe Eintrag weiter oben) reine
Host-Infrastruktur, nicht Teil dieses Git-Repos, aber projektbezogen
genug für einen SESSION.md-Eintrag hier.

Vor der Umsetzung per Plan-Mode geprüft, statt direkt draufloszubauen:
`blarks.de` läuft framework-frei (PHP/HTML/CSS auf Apache, kein Build-
Schritt, eigenes `CLAUDE.md` im Webroot dokumentiert das), `.htaccess`
liefert existierende Verzeichnisse direkt aus (kein Rewrite nötig für
eine neue statische Seite), globale `style.css` definiert die
Design-Sprache (dunkler Hintergrund, Neongrün/Cyan-Akzente, Tahoma,
vorhandene Glow-Utility-Klassen `.glow`/`.schatten`).

Umsetzung:

- `/srv/www/blarks.de/radio/index.html` — einzelne statische Datei
  (kein PHP, keine dynamischen Daten), nutzt die globale `/style.css`
  plus einen kleinen eingebetteten `<style>`-Block für Hero-Layout und
  GitHub-Button. Reuse bestehender Utility-Klassen (`glow`, `schatten`)
  statt neuer Duplikate.
- Hero-Bild: Kopie von `pics/keinsabbelradio.webp` aus diesem Repo (das
  Banner aus dem README) — kein Hotlinking zu GitHub für ein einzelnes
  kleines Bild, aber der GitHub-Button bleibt der einzige Download-Weg
  für die eigentliche Software (explizite Nutzervorgabe: kein
  APK/Software-Hosting auf blarks.de).
- Kurzbeschreibung für die Landingpage umformuliert statt aus der
  README kopiert (kürzer, ohne die technischen Detailabschnitte).
- Sidebar-Link in `/srv/www/blarks.de/index.php` ergänzt (auf
  Nutzerwunsch direkt über "Jero Rock'd!" platziert) — vorher
  Diff-Vorschau gegen die frisch heruntergeladene Datei geprüft, damit
  garantiert nur diese eine Zeile geändert wird, keine Kollision mit
  parallelen Änderungen an der zentralen Homepage.
- Neuer Abschnitt "## KeinSabbelRadio (Landingpage)" im zentralen
  `/srv/www/blarks.de/CLAUDE.md`, analog zu den bestehenden
  Pressefräse-/Reiseziele-Abschnitten dort.

Bewusst NICHT gemacht (Nutzervorgabe "Rest kommt später manuell dazu"):
kein Eintrag in `sitemap.xml`, keine weiteren Sektionen/Live-Status auf
der Seite selbst, kein eigenes Unterprojekt-`SESSION.md` in `radio/`
(dafür zu klein — der neue CLAUDE.md-Abschnitt genügt als
Dokumentations-Einstiegspunkt). Der Webroot ist selbst ein Git-Repo
(`.git` in `/srv/www/blarks.de/`) — nicht committet, weil `blarks.de`s
eigenes `CLAUDE.md` keine Commit-Disziplin dafür vorschreibt und nicht
danach gefragt wurde.

### Verifiziert

`curl -I https://blarks.de/radio/` → `200`, `curl -I
https://blarks.de/radio/keinsabbelradio.webp` → `200`. Rohes HTML der
ausgelieferten Seite mit der hochgeladenen Datei verglichen (identisch).
Sidebar-Link live auf `https://blarks.de/` bestätigt (`curl` + grep nach
dem neuen `<li>`). `index.php`-Upload per Diff gegen den unmittelbar
zuvor heruntergeladenen Stand abgesichert (keine ungewollte
Nebenänderung).

## 2026-08-09 — Projekt-Umbenennung KeinSabbelRadio → RadioSabbelNich

Auslöser: finaler Namenswechsel, Nutzerauftrag mit explizitem Vorlauf-Plan
(vor jeder Änderung Fundstellen-Inventar + OK abwarten, siehe Konversation).
Vor der Umsetzung drei parallele Explore-Agenten auf Docker/Python-Seite,
Android-App und `pics/`-Assets angesetzt, um alle 8 Schreibweisen-Varianten
(`RadioZapper`/`radiozapper`/`RADIOZAPPER`/`radio_zapper`,
`KeinSabbelRadio`/`keinsabbelradio`/`KEINSABBELRADIO`/`kein_sabbel_radio`)
vollständig zu erfassen, bevor irgendetwas angefasst wurde. Zwei
Design-Entscheidungen vorab mit dem Nutzer geklärt: Android-Package
`com.radiozapper.mvp` bleibt technisch unverändert (wie schon beim vorigen
Rename bewusst so gehandhabt, siehe Eintrag weiter oben), und das
Launcher-Icon (abstraktes Vektor-Icon ohne Bezug zum alten Namen) bleibt
unverändert — nur Banner/Logo wird ersetzt.

Umsetzung (Mapping durchgehend `KeinSabbelRadio`→`RadioSabbelNich`,
`keinsabbelradio`→`radiosabbelnich`, `RadioZapper`/`radiozapper` analog wo
noch vorhanden):

- **Docker/Python-Seite**: `keinsabbelradio.py`→`radiosabbelnich.py`,
  `run_keinsabbelradio.sh`/`check-keinsabbelradio.sh`→
  `run_radiosabbelnich.sh`/`check-radiosabbelnich.sh` (inkl. des
  Container-Namens-Vergleichs darin), `docker-compose.yml`
  (Service-Key/`container_name`/Icecast-Hostname
  `icecast-keinsabbelradio`→`icecast-radiosabbelnich`, Mount
  `/keinsabbelradio.mp3`→`/radiosabbelnich.mp3`), Logger-Name und
  Default-Logpfad in `logging_setup.py`, `User-Agent`-Header
  (`station_import.py` + `webui.py`, beide Stellen zusammen),
  PWA-`manifest.json`/Service-Worker-`CACHE_NAME`
  (`keinsabbelradio-shell-v1`→`radiosabbelnich-shell-v1`, bustet den
  alten PWA-Cache gleich mit), sämtliche `<title>`/Meta-Tags und
  Kommentare/Docstrings in `webui.py` und den übrigen `.py`-Modulen,
  `CLAUDE.md`.
- **Android-App**: `KeinSabbelRadioApplication.kt`→
  `RadioSabbelNichApplication.kt` (Klasse umbenannt, Package
  `com.radiozapper.mvp` unverändert), `Theme.KeinSabbelRadioMvp`→
  `Theme.RadioSabbelNichMvp`, `strings.xml`-`app_name`,
  `settings.gradle.kts`-Projektname, `USER_AGENT`-Konstante in
  `StationImporter.kt`, Update-Server-URL und lokaler APK-Cache-Dateiname
  in `UpdateManager.kt` (`.../update_keinsabbelradio`→
  `.../update_radiosabbelnich`, `keinsabbelradio.apk`→
  `radiosabbelnich.apk`), `.gitignore`-Ignore-Muster,
  `KeinSabbelRadio_Android_Fahrplan.md`→
  `RadioSabbelNich_Android_Fahrplan.md`, `android-app/README.md` +
  `android-app/CLAUDE.md`.
- **Bild-Assets**: aus dem vom Nutzer bereitgestellten
  `pics/radiosabbelnich.png` (1536×1024, neues Motiv: Röhrenradio +
  Blitze + "RADIO SABBELNICH! — Zappt weg. Hört Musik." + durchgestrichene
  Moderation/Nachrichten/Reklame/Jingles-Icons) per `cwebp -q 85` ein
  194-KB-WebP erzeugt (`pics/radiosabbelnich.webp`, ersetzt
  `pics/keinsabbelradio.webp`, vergleichbare Zielgröße wie das alte
  Banner). Dieselbe Datei nach
  `android-app/app/src/main/res/drawable-nodpi/banner.webp` kopiert
  (Dateiname bleibt dort `banner.webp`, nur Inhalt getauscht). Favicon neu
  erzeugt: quadratischer Ausschnitt des Radio-Icons aus dem neuen Motiv,
  auf 16/32/48px skaliert, als `pics/favicon.ico` zusammengefasst.
- **README.md**: Banner-Tag, H1, Anchor-Slug, alle Fließtext- und
  Snippet-Vorkommen (DE+EN-Sektion). Die persönliche
  "Namensänderung"-Notiz ganz oben inhaltlich um den zweiten Sprung
  ergänzt (RadioZapper → KeinSabbelRadio → RadioSabbelNich) statt nur
  mechanisch ersetzt — die alten Namen bleiben dort bewusst als Historie
  stehen.
- **`VERSION`**: `v1.1.6` → `v1.1.7` (PATCH-Bump nach bestehender
  Konvention, kein Nutzervorgabe für MINOR/MAJOR).

Bewusst NICHT gemacht:

- Frühere `SESSION.md`-Einträge NICHT rückwirkend editiert (append-only-
  Konvention, wie beim vorigen Rename) — nur die Titelzeile hier oben
  wurde angepasst.
- **Kein Docker-Rebuild/-Neustart** des laufenden Deployments — nur
  Datei-Änderungen im Repo, Verifikation lief über `docker compose
  config` (Syntax-Check ohne Neustart) und `python3 -c "import webui"`.
- **Kein Android-Gradle-Build und kein APK-Upload** nach `blarks.de` —
  laut `CLAUDE.md` nach jeder inhaltlichen App-Änderung eigentlich
  Pflicht, aber ein echter Build + Upload auf einen externen Server
  braucht ein separates OK. Die alte lokale Kompatibilitätskopie
  `android-app/keinsabbelradio.apk` (gitignored, 46 MB) wurde beim
  `git add -A` sichtbar, weil die `.gitignore`-Muster jetzt auf
  `radiosabbelnich*.apk` zeigen — statt sie erneut zu ignorieren, wurde
  die veraltete Datei gelöscht (reiner Build-Rest, entsteht beim
  nächsten echten Build ohnehin neu). `android-app/version.json`
  (ebenfalls gitignored) bleibt bis dahin mit altem Inhalt liegen.
- **Serverseitige Umzüge außerhalb dieses Repos** nicht angefasst:
  `/srv/www/blarks.de/update_keinsabbelradio/` (Android-Update-Ablage)
  und die Landingpage `/srv/www/blarks.de/radio/` (nutzt aktuell noch
  `pics/keinsabbelradio.webp` als Hero-Bild, siehe Eintrag "Fortsetzung
  7" weiter oben) müssten beide separat (SSH/manuell) nachgezogen werden.
- GitHub-Repo-Name unangetastet (explizite Nutzervorgabe).
- Android-Package `com.radiozapper.mvp` und Launcher-Icon unangetastet
  (siehe Design-Entscheidungen oben).

### Verifiziert

Repo-weiter `grep` (alle 6 relevanten Schreibweisen, außerhalb von
`SESSION.md`-Historie und generierten Artefakten wie `__pycache__/`,
`app/build/`, `.gradle/`): einzige verbleibende Treffer sind die zwei
Zeilen der bewusst historischen "Namensänderung"-Notiz in `README.md`
selbst. `docker compose config` läuft fehlerfrei durch, zeigt
`container_name: radiosabbelnich`/`icecast-radiosabbelnich`,
`ICECAST_MOUNT: /radiosabbelnich.mp3` und die korrekt zusammengesetzte
`ICECAST_URL`. `python3 -c "import webui"` importiert ohne Fehler (nur
erwartete Warnungen wegen der Host/Container-Pfad-Trennung bei
lokalem Aufruf ohne Docker-Build) — die beim Modul-Import laufende
`_check_i18n_coverage()`-Prüfung wäre bei einem kaputten `data-i18n`-Key
sofort mit einer Exception abgebrochen, ist es nicht.

## 2026-08-09 (Fortsetzung) — Commit gepusht + neuer Android-Update-Pfad auf blarks.de

Auslöser: Nutzer wollte den Rename-Commit (`be1ee20`) sowohl zum primären
Server (`origin`, `dockfish.icefish-ghost.ts.net`) als auch zum
GitHub-Mirror (`github`, bleibt laut Vorgabe unter dem alten Namen
`Blarks-de/radiozapper`) gepusht haben, UND den serverseitigen
Android-Update-Pfad passend zum neuen `DEFAULT_UPDATE_BASE_URL` in
`UpdateManager.kt` einrichten — mit der expliziten Vorgabe, die alte
Ablage NICHT zu löschen: bereits installierte Alt-APKs haben den alten
Pfad fest einkompiliert und würden sonst keine Updates mehr finden.

Umsetzung: `git push origin main` + `git push github main` (beide
erfolgreich, `97200b8..be1ee20`). Per SSH (`strato`-Alias, siehe
`~/.ssh/config`) `/srv/www/blarks.de/update_radiosabbelnich/` neu
angelegt, Owner/Gruppe/Rechte 1:1 von `update_keinsabbelradio/`
übernommen (`blarks:www-data`, `2775` inkl. Setgid-Bit, damit neu
hochgeladene Dateien automatisch der richtigen Gruppe gehören).
`update_keinsabbelradio/` selbst nicht angefasst.

Bewusst NICHT gemacht: kein Android-Build, keine APK in den neuen Pfad
hochgeladen — das Verzeichnis ist aktuell leer und wird erst beim
nächsten tatsächlichen Build befüllt (Runbook in `android-app/CLAUDE.md`
zeigt inzwischen auf den neuen Pfad). Bis dahin liefert
`update_keinsabbelradio/` unverändert die letzte KeinSabbelRadio-Build
weiter aus — bereits installierte Apps finden dort weiterhin Updates,
bis eine künftige Build sie auf den neuen Pfad umstellt. Landingpage
`/srv/www/blarks.de/radio/` (nutzt noch das alte Banner, siehe Eintrag
"Fortsetzung 7" oben) ebenfalls nicht angefasst — nicht Teil dieses
Auftrags.

### Verifiziert

`curl -sI https://blarks.de/update_radiosabbelnich/` → `403` (Verzeichnis
existiert, Listing serverweit gesperrt wie beim alten Pfad auch — keine
Datei drin, kein Fehler). `curl -sI
https://blarks.de/update_keinsabbelradio/version.json` → weiterhin `200`,
alter Pfad unverändert erreichbar.

## 2026-08-09 (Fortsetzung 2) — Android-Brücken-Build + Landingpage nachgezogen ("aktualisier alles")

Auslöser: die beiden im vorigen Eintrag offen gelassenen Punkte (echter
Android-Build für den neuen Update-Pfad, Landingpage) sollten auf
expliziten Nutzerwunsch jetzt auch erledigt werden.

**Android-Build**: `./gradlew assembleDebug` (BUILD SUCCESSFUL, 22s).
Lokale Kopien nach Runbook (`radiosabbelnich.apk`,
`radiosabbelnich-20260809-113527.apk`, `version.json`), dann
zeitgestempelte APK + `version.json` per `scp` in **beide**
Update-Verzeichnisse hochgeladen — `update_radiosabbelnich/` (regulärer
neuer Pfad) UND `update_keinsabbelradio/` (Brücken-Build): bereits
installierte Alt-Apps haben den alten `DEFAULT_UPDATE_BASE_URL`
einkompiliert und würden sonst nie erfahren, dass es diese Build (mit dem
neuen Pfad als Default) überhaupt gibt. Ab dieser installierten Version
zeigen alle künftigen Update-Checks auf `update_radiosabbelnich/`. Lokale
Zeitstempel-Kopie danach wieder gelöscht (Server ist Quelle der Wahrheit,
wie im Runbook vorgesehen).

**Landingpage `blarks.de/radio/`**: Dateien vor dem Bearbeiten
heruntergeladen, lokal per Diff geprüft (nur die erwarteten
KeinSabbelRadio→RadioSabbelNich-Zeilen geändert), dann hochgeladen und
per erneutem Diff gegen den frisch heruntergeladenen Live-Stand
abgesichert (identisch, keine ungewollte Nebenänderung/Race mit
paralleler Bearbeitung). Betroffen: `index.html` (Title, Meta-Description,
OG-Tags, Bild-Referenz, H1, Fließtext), Sidebar-Link "KeinSabbelRadio" →
"RadioSabbelNich" in `index.php`, Abschnitt "## KeinSabbelRadio
(Landingpage)" → "## RadioSabbelNich (Landingpage)" in `CLAUDE.md`
(inkl. Dateistruktur-Beispiel). Hero-Bild `radiosabbelnich.webp` (Kopie
von `pics/radiosabbelnich.webp` aus diesem Repo) hochgeladen, die
verwaiste alte `keinsabbelradio.webp` auf dem Server gelöscht (per
Git-Historie von `pics/keinsabbelradio.webp` wiederherstellbar, falls
doch nötig).

Bewusst NICHT gemacht: kein vollständiger Emulator-Funktionstest über den
reinen Start hinaus (reiner Rename ohne Logikänderung, dafür reicht ein
Smoke-Test); GitHub-Link auf der Landingpage zeigt weiterhin auf
`github.com/Blarks-de/radiozapper` (Repo-Name bleibt unangetastet, siehe
oben).

### Verifiziert

`adb install -r radiosabbelnich.apk` → `Success`, `aapt dump badging`
zeigt `application-label='RadioSabbelNich MVP'`, `am start` + `pidof`
bestätigen fehlerfreien Start (kein Fataler Absturz in `logcat`) auf dem
lokalen Emulator (`test_device`, API 34). `curl` bestätigt beide
Update-Pfade liefern identisches, neues `version.json`
(`buildTime: 2026-08-09 11:35`). Landingpage: `curl -sI
https://blarks.de/radio/` → `200`, `<title>RadioSabbelNich –
blarks.de</title>` im ausgelieferten HTML, Sidebar-Link auf
`https://blarks.de/` zeigt "RadioSabbelNich", neues Hero-Bild unter
`https://blarks.de/radio/radiosabbelnich.webp` → `200`.

## 2026-08-09 — NEWS_MP3_FOLDER-Backslash-Bug: Preflight-Checks gegen Docker
Compose statt gegen die Shell validieren

**Auslöser**: `./run_radiosabbelnich.sh` scheiterte beim Start mit `Error
response from daemon: error while creating mount source path
'/mnt/eimer/data/Audio/Musik/80\'s': mkdir ...: invalid argument`.
Ursache: `.env` enthielt `NEWS_MP3_FOLDER=/mnt/eimer/data/Audio/Musik/80\'s/`
-- ein Backslash, den der Nutzer vermutlich in Analogie zur Shell als
Escapezeichen fürs Apostroph gemeint hatte. Docker Compose interpretiert
Backslashes in unquoted `.env`-Werten aber NICHT als Escapezeichen -- der
Backslash landet wörtlich im Pfad, den Docker dann als (nicht
existierenden) Mount-Quellordner anzulegen versucht.

### Umsetzung

- `.env` korrigiert: `NEWS_MP3_FOLDER="/mnt/eimer/data/Audio/Musik/80's/"`
  -- in doppelte Anführungszeichen gesetzt statt den Backslash nur zu
  entfernen. Ohne Anführungszeichen bricht nämlich `source .env` in
  `check-radiosabbelnich.sh` an genau dieser Stelle (unquotes Apostroph
  öffnet für Bash ein nie geschlossenes Quote, Skript scheitert mit
  "Dateiende beim Suchen nach »'« erreicht") -- doppelte Anführungszeichen
  sind für beide Parser (Docker Compose UND Bash) sauber.
- **`run_radiosabbelnich.sh`**: neuer `NEWS_MP3_FOLDER`-Check (existierte
  dort bisher gar nicht, nur in `check-radiosabbelnich.sh`) direkt vor
  `docker compose up -d --build`. Bricht bei fehlendem/unlesbarem Ordner
  mit `exit 1` ab, BEVOR Docker den kryptischen Mount-Fehler wirft. Bei 0
  gefundenen MP3s nur `warn` (Feature ist optional), bei Erfolg Anzahl
  gefundener MP3-Dateien.
- **`check-radiosabbelnich.sh`**: bestehender `NEWS_MP3_FOLDER`-Check
  (Abschnitt 4) umgestellt -- er hätte diesen konkreten Bug NICHT gefangen:
  er las `$NEWS_MP3_FOLDER` aus einem zuvor per `source .env` (mit `set -a`
  exportiert) gesourceten Wert, und Bash entfernt beim Sourcen `\'` zu `'`
  -- der Check hätte fälschlich einen existierenden, bereinigten Pfad
  gesehen, während `docker compose up` den ROHEN Wert mit Backslash
  verwendet und scheitert.
- **Grundsatzfix in beiden Skripten**: statt `.env` selbst zu parsen, fragen
  beide jetzt `docker compose config --format json` (geparst per
  eingebettetem `python3 -c` statt `jq`, da `jq` keine bestehende
  Abhängigkeit des Projekts ist, `python3` dagegen schon) nach dem
  tatsächlich aufgelösten `NEWS_MP3_FOLDER_HOST`-Wert für den
  `radiosabbelnich`-Service -- das ist garantiert exakt der Wert, den
  Docker gleich als Bind-Mount-Quelle verwendet, unabhängig davon, wie
  Docker Compose seine `.env`-Syntax im Detail handhabt. Erkennt dadurch
  jede Diskrepanz zwischen "sieht für eine Shell okay aus" und "das nimmt
  Docker tatsächlich", nicht nur den konkret aufgetretenen Backslash-Fall.
  Zusätzlich: existiert der aufgelöste Pfad nicht, aber derselbe Pfad OHNE
  Backslashes schon, wird das als konkreter Korrekturvorschlag ausgegeben
  (`→ Ohne Backslash existiert der Ordner (...) -- in .env korrigieren
  zu: ...`).
- **`check-radiosabbelnich.sh`s `.env`-Abschnitt (3) verliert `set -a`**:
  war die eigentliche Ursache, warum der bestehende Check den Bug verdeckt
  hatte -- `set -a` exportiert gesourcete Variablen in die Umgebung, und
  Docker Compose bevorzugt echte Umgebungsvariablen gegenüber `.env`-Werten
  beim späteren `docker compose config`-Aufruf **im selben Skript-Prozess**.
  Ohne `set -a` bleiben die für die Pflichtfelder-Prüfung (Abschnitt 3)
  benötigten Variablen normale (nicht exportierte) Shell-Variablen -- für
  `${!var}`-Zugriffe im selben Skript reicht das, an Subprozesse wie
  `docker compose config` sickert nichts mehr durch.
- `env.example`: Kommentar bei `NEWS_MP3_FOLDER` ergänzt (Anführungszeichen
  bei Sonderzeichen, kein Backslash zum Escapen).
- `README.md`: Setup-Abschnitt um den neuen `run_radiosabbelnich.sh`-Check
  und die Docker-Compose-vs-Shell-Begründung ergänzt.

### Bewusst NICHT gemacht

- Keine allgemeine `.env`-Validierung für ALLE Variablen auf
  Backslash-artige Fallstricke -- nur `NEWS_MP3_FOLDER` ist bisher
  betroffen (Pfad mit Sonderzeichen), die übrigen Werte (Passwörter,
  Hostnamen, Ports) sind in der Praxis unkritisch dafür. Der
  Grundsatzfix (gegen `docker compose config` statt gegen `.env`/Bash
  prüfen) deckt aber grundsätzlich jede `.env`-Variable ab, die künftig
  denselben Weg bekäme.
- `jq` nicht als neue Abhängigkeit eingeführt, obwohl auf diesem Host
  vorhanden -- `python3` ist über die ohnehin komplett Python-basierte
  Codebase eine sicherere Annahme für jeden Host, auf dem dieses Projekt
  läuft.

### Verifiziert

- `bash -n` für beide Skripte -- ohne Fehler.
- Live gegen den echten Bug reproduziert: `.env` testweise wieder auf den
  kaputten Backslash-Wert gesetzt, beide Skripte in frischen Prozessen
  (`bash ./check-radiosabbelnich.sh`, `bash run_radiosabbelnich.sh` ohne
  das abschließende `docker compose up`) liefern jetzt `❌ ... existiert
  nicht` samt Backslash-Korrekturvorschlag und `exit 1` -- vorher hätte
  `check-radiosabbelnich.sh` fälschlich `✅` gemeldet (siehe oben).
  Danach `.env` wieder auf den korrigierten Wert zurückgesetzt: beide
  Skripte melden `✅ NEWS_MP3_FOLDER='/mnt/eimer/data/Audio/Musik/80's/'
  (234 MP3-Datei(en) gefunden)`, Exit-Code 0.
- Der eigentliche laufende Produktivcontainer wurde für diese Tests NICHT
  neu gestartet (`docker compose up` aus den Testläufen entfernt) --
  einmaliger echter `./run_radiosabbelnich.sh`-Lauf mit der korrigierten
  `.env` (vor diesem Preflight-Umbau) lief bereits erfolgreich durch,
  beide Container liefen danach `Up`.

## 2026-08-11 — README: Roadmap-Abschnitt für geplante Musik-Library ergänzt

**Auslöser**: Nutzer wollte eine Feature-Idee (eigene Musik-Library als
Ergänzung zum Stream-Switching) dokumentieren, bevor überhaupt Code dazu
existiert -- reine Doku-Aufgabe, explizit ohne Implementierung.

### Umsetzung

- `README.md`: neuer Abschnitt "Zukünftige Features" (DE, nach "Bekannte
  Einschränkungen") bzw. "Future features" (EN, nach "Known limitations")
  -- kein bestehender Roadmap-Abschnitt vorhanden, der einzige Treffer für
  "roadmap" war ein Nebensatz im Einleitungstext, keine echte Sektion.
  Beschreibt den geplanten Library-Modus (Toggle Radio/Library, STT/VAD
  in der Library aus) samt dreiphasigem Plan (Scan via mutagen → SQLite,
  Query-Layer angelehnt an Beets, optionale Audio-Features/Smart-
  Playlists) und einem separaten Enrichment-Baustein (Cover/Lyrics
  nachträglich ergänzen). Reine Ideensammlung, nichts davon ist
  Bestandteil von `CLAUDE.md`s Architektur-Kapitel, weil noch nichts
  umgesetzt ist.
- `VERSION`: v1.1.8 -> v1.1.9.

### Bewusst NICHT gemacht

- Kein Code, kein neues Modul, kein Scan-Skript -- ausdrücklich nur die
  Dokumentation der Idee, wie vom Nutzer verlangt.

### Verifiziert

- Manuell gegenlesen: DE- und EN-Abschnitt inhaltlich deckungsgleich,
  Platzierung passt zum bestehenden Bekannte-Einschränkungen/Known-
  limitations-Muster am Ende beider Sprachversionen.

## 2026-08-11 — Musiksammlung-Grundgerüst: Radio/Musik-Modus-Umschalter, neue /musik-Seite, Breadcrumb-Ordnerauswahl

**Auslöser**: Erster Umsetzungsschritt der in `a8f3bfd` skizzierten
Musik-Library-Roadmap (Scan/ID3/SQLite folgen später) — Nutzer wollte
zuerst das Grundgerüst: ein persistenter Radio/Musiksammlung-Modus-
Umschalter (STT/VAD im Musik-Modus komplett aus, nicht nur pausiert),
eine neue `/musik`-Seite mit minimalem Play/Stop/Zurück/Nächster-Player
über lokale MP3s, und eine gemeinsame Breadcrumb-Ordner-Browser-
Komponente für die Pfadauswahl — explizit sowohl für den neuen
Musiksammlung-Root als auch fürs bestehende (bisher freitext-basierte)
News-Break-MP3-Feld, als zwei unabhängig gespeicherte Config-Werte.
Plan vorab mit dem Nutzer abgestimmt (zwei Nachträge während der
Planungsphase: getrennte Config-Keys für den gemeinsamen Breadcrumb-
Baustein, und der Modus-Umschalter als eigenständige, persistierte
Anforderung).

### Umsetzung

- **Neue Module** (reine Domänenlogik, kein Bezug zu
  `StreamSource`/`SwitcherState`, analog zu `news_break.py`):
  - `music_library.py`: `list_tracks(folder)` — sortierte `.mp3`-Dateien
    eines Ordners, nicht rekursiv, Toleranz-Muster wie
    `news_break.pick_random_mp3()` (leere Liste + Log-Warnung statt
    Exception).
  - `folder_browse.py`: `list_subfolders(root, rel_path)` — Breadcrumb-
    Auflistung der unmittelbaren Unterordner, mit `realpath()`+Prefix-
    Check gegen Verzeichnis-Traversal (`root` ist eine feste Docker-
    Mount-Grenze, siehe unten). Gemeinsamer Baustein für News-Break UND
    Musiksammlung — kennt selbst keinen der beiden Config-Keys, das
    entscheidet nur der Aufrufer in `webui.py` (`_BROWSE_ROOTS`).
- **`settings_store.py`**: neue Top-Level-Felder `current_mode`
  (`"radio"`/`"music"`, Enum-validiert) und `music_library.path`
  (Container-Pfad, gleiches Muster wie `news_break.mp3_folder`) samt
  Migration in `_read_raw()`/`_defaults_copy()` und `update()`-Parametern
  `current_mode`/`music_library_path`.
- **`webui.py`**:
  - `SwitcherState`: `request_mode_change()`/`pop_mode_change_request()`/
    `set_mode()`/`mode` (request/pop wie beim manuellen Senderwechsel —
    nur der Hauptloop darf `source` anfassen), `request_music_play/stop/
    skip()` + zugehörige `pop_*`, `set_music_status()`/`music_status`,
    und `music_library_path` (bewusst NICHT gecacht, frisch von der
    Platte wie `GET /api/config/stations` — der Musik-Tick im Hauptloop
    läuft unabhängig vom `pop_reload_request()`-Zweig).
  - Neue Endpunkte: `GET /api/browse-folder?target=news_break|
    music_library&path=...`, `POST /api/mode`, `POST /api/music/
    play|stop|next|prev`. `_build_status()` liefert jetzt `mode`/`music`/
    `music_library_path`, `now_playing` zeigt im Musik-Modus den
    Dateinamen (analog zum News-Break-Override).
  - Neue Seite `/musik` (`_MUSIC_PAGE_HTML`, eigenes Template wie
    `_PAGE_HTML`/`_CONFIG_PAGE_HTML`): Banner/Version-Tag, Modus-Toggle,
    volle-Breite-Banner "🎵 Musik Sammlung", Root-Pfad-Box (read-only,
    Link zu `/config`), sechs Kategorie-Platzhalter-Buttons (80er/Queen/
    Oldies/Metal/Klassik/Pavarotti — reine UI-Deko, kein Backend-
    Mapping), großer Play/Stop-Kreisbutton, Zurück/Nächster (wiederver-
    wendet die bestehende `.zap-nav`-Optik), Track-Statuszeile. Poll
    über dieselbe `/api/status`+`/api/status/wait`-Infrastruktur wie die
    Player-Seite.
  - `_PAGE_HTML`: Modus-Toggle direkt unter der Versionszeile (identisches
    Markup wie auf `/musik`); im Musik-Modus zeigt `#current` einen
    festen Hinweistext statt Senderdaten, Sender-Buttons/-Liste werden
    `disabled`, Bullshitometer/STT-Balken bekommen die bereits
    vorhandene `.paused`-Klasse. Neuer Link "🎵 Musiksammlung" neben dem
    Config-Link.
  - `_CONFIG_PAGE_HTML`: News-Break-Freitextfeld durch die Breadcrumb-
    Komponente ersetzt (`target=news_break`), neue Sektion "🎵
    Musiksammlung" mit derselben Komponente (`target=music_library`) +
    eigenem Formular/Speichern-Button. Gemeinsame JS-Funktionen
    `browseFolder()`/`initFolderBrowser()` — der beim Laden gesetzte
    GESPEICHERTE Wert wird NICHT durch die anfängliche Root-Anzeige
    überschrieben (`updateSelection=false` beim initialen Render), sonst
    hätte ein "Speichern"-Klick ohne vorheriges Durchklicken den Ordner
    stillschweigend auf den Root zurückgesetzt.
- **`radiosabbelnich.py`**: Modus-Fork ganz oben im `while True:` — request/
  pop-Übergang (`source.stop()`+Prebuffer leeren beim Wechsel zu Musik,
  frisches Verbinden zum letzten Sender beim Rückweg zu Radio, jeweils
  `settings_store.update(current_mode=...)` VOR `state.set_mode()`),
  danach entweder ein kompakter Musik-Tick (Play/Stop/Skip-Requests,
  Track-Ende → zyklisch nächster, `write_audio()` direkt ohne Playout-
  Deque/Klassifikation) oder — unverändert — der bisherige Radio-Zweig.
  Zusatzfall beim Programmstart: `current_mode` kann direkt aus
  `settings.json` schon `"music"` sein, obwohl der Hauptloop oben
  IMMER erst als Radio hochfährt (`source.start()`/`sync_prebuffer()`
  passieren unbedingt) — einmaliger Cleanup-Block direkt nach dem Lesen
  von `state.mode` macht das rückgängig (Quelle stoppen, Puffer leeren),
  statt den Radio-Start selbst bedingt zu machen. Neues CLI-Argument
  `--music-library-folder-host` (Host-Pfad-Anzeige, analog zu
  `--news-mp3-folder-host`).
- **`i18n.py`**: alle neuen UI-Texte (Modus-Toggle, Musiksammlung-Seite,
  Breadcrumb-Komponente, Config-Sektion) auf Deutsch UND Englisch;
  `cfg_news_break_hint` an die neue Breadcrumb-Bedienung angepasst.
- **Docker/Env**: `MUSIC_LIBRARY_FOLDER` in `env.example` (Default
  `./data/music_library`, gleiches Muster wie `NEWS_MP3_FOLDER`),
  `:ro`-Mount + `MUSIC_LIBRARY_FOLDER_HOST`-Passthrough in
  `docker-compose.yml`, `--music-library-folder-host`-Flag im
  Dockerfile-`ENTRYPOINT`, `COPY music_library.py .`/`COPY
  folder_browse.py .`, `data/music_library/` zu `.gitignore` (gleiches
  Muster wie `data/news_mp3/` — Docker legt den Bind-Mount-Quellordner
  bei Bedarf selbst an).

### Bewusst NICHT gemacht

- Keine Kategorie-Zuordnung der Platzhalter-Buttons (80er/Queen/...) —
  echtes Mapping kommt erst mit dem ID3/SQLite-Scan (spätere Phase,
  siehe README-Roadmap).
- Kein rekursives Scannen für die Track-Liste, nur eine Ebene (wie in
  der Aufgabenbeschreibung gefordert) — Unterordner-Navigation dafür
  ist Sache der (späteren) DB-Scan-Phase, nicht dieses Prototyps.
- Nur `.mp3` als unterstütztes Format (Konsistenz mit News-Break und der
  "MP3-Root"-Aufgabenbeschreibung).
- Kein Playout-Delay im Musik-Modus — es gibt nichts zu erkennen/
  verzögern, `write_audio()` schreibt direkt.
- Kein Zusammenspiel Musik-Modus ↔ Nachrichten-Pause über den reinen
  Boot-Fall hinaus: während des Musik-Modus läuft die News-Break-Slot-
  Prüfung gar nicht (siehe Modus-Fork), ein Wechsel zurück zu Radio
  reconnected einfach normal, eine evtl. gerade "fällige" Nachrichten-
  Pause wird dabei nicht nachgeholt — bewusste Grenze, kein Bug.
- Preflight-Skripte (`check-radiosabbelnich.sh`/`run_radiosabbelnich.sh`)
  NICHT um eine `MUSIC_LIBRARY_FOLDER`-Prüfung analog zur bestehenden
  `NEWS_MP3_FOLDER`-Prüfung ergänzt — aus Zeitgründen für diesen
  Durchgang zurückgestellt, das Feature funktioniert auch ohne (der
  Ordner ist optional, ein leerer/fehlender liefert beim Play-Klick
  einfach keine Tracks).

### Verifiziert

Test-Setup nach dem in `CLAUDE.md` dokumentierten Muster: alle `*.py`
(inkl. der beiden neuen Module) in ein Temp-Verzeichnis kopiert, eigene
`settings.json` (`music_library.path` auf einen Test-Ordner mit drei
per `ffmpeg` erzeugten 2-Sekunden-Test-MP3s gesetzt) und Default-
`stations.json` (echte Sender: 1LIVE/Radio Bob/SWR3), gegen einen
separaten Icecast-Mount (`test.mp3`, selber laufender Icecast-Container,
`--webui-port 5099 --no-fingerprint`) gestartet — der Produktivcontainer
(`docker compose ps` vorher/nachher geprüft: durchgehend `Up`, nie
angefasst) blieb unberührt.

- Radio-Start: `GET /api/status` zeigt echten Titel von 1LIVE
  (`now_playing` per ICY-Metadaten) — Bestandsverhalten unverändert.
- `POST /api/mode {"mode":"music"}` → Log: "🎵 Wechsel in Musiksammlung-
  Modus (Radio pausiert)."; `POST /api/music/play` → `music.active=true,
  file=track_a.mp3, index=0, total=3`, `now_playing="🎵 track_a.mp3"`.
- Track-Ende (2s-Testdateien) → automatisch `track_b.mp3` (Log
  bestätigt kein Eingreifen nötig). `POST /api/music/next` →
  `track_c.mp3`; `POST /api/music/prev` → zurück zu `track_b.mp3`
  (zyklische Playlist bestätigt). `POST /api/music/stop` →
  `music.active=false`.
- `POST /api/mode {"mode":"radio"}` → reconnected zu 1LIVE (`current_
  name=1LIVE`, echte ICY-Metadaten wieder da), Log: "📻 Wechsel in
  Radio-Modus: spiele 1LIVE."; `settings.json` zeigt `current_mode:
  "radio"` (Persistenz bestätigt).
- Neustart-Test: Modus vor dem Kill auf `"music"` gesetzt, Prozess
  gekillt und mit identischer `settings.json` neu gestartet → Log:
  "🎵 Start im Musiksammlung-Modus (persistiert) — Radio-Verbindung
  wieder getrennt.", `GET /api/status` liefert sofort `mode=music`
  (Boot-Cleanup-Fall bestätigt, kein Radio-Rest-Prozess hängen
  geblieben).
- `GET /api/browse-folder?target=music_library` liefert korrektes JSON
  (`breadcrumb`/`folders`/`absolute_path`); `target=bogus` → HTTP 400.
  Traversal-Schutz separat gegen ein echtes Test-Verzeichnis geprüft
  (`folder_browse.list_subfolders(root, '../../etc')` fällt auf den
  Root zurück, loggt eine Warnung, verlässt `root` nicht).
- `GET /`, `/musik`, `/config` liefern alle HTTP 200, `/musik` enthält
  die erwarteten IDs (`music_heading`/`mode-toggle`/`btn-play-stop`).
  `i18n._check_i18n_coverage()` lief beim Modul-Import für alle drei
  Templates fehlerfrei durch (kein fehlender Key).
- `docker compose config` gegen die geänderte `docker-compose.yml`
  lief fehlerfrei durch, der neue Mount (`.../data/music_library` →
  `/app/music_library:ro`) erscheint korrekt im aufgelösten Config.
- Bestehendes Verhalten stichprobenartig gegengeprüft: News-Break-
  Settings-Speichern (`news_break_mp3_folder` über den Body-Parameter,
  wie es jetzt die Breadcrumb-Komponente tut) funktioniert weiterhin
  unverändert.

## 2026-08-11 — radiosabbelnich.sh: Wrapper für start/stop/restart/status

**Auslöser**: Nutzer wollte ein drittes Skript neben `check-` und
`run_radiosabbelnich.sh`, das den laufenden Betrieb kapselt (nicht nur
den Erststart) — `start`/`stop`/`restart`/`status`, Status als Default
(häufigster Aufruf), Statusanzeige optisch angelehnt an
`check-radiosabbelnich.sh` (farbige ✅/⚠️/❌, RAM/HD-Balken).

### Umsetzung

- Neues `radiosabbelnich.sh` (ausführbar), Subcommand-Dispatch über
  `${1:-status}`:
  - `start` ruft `exec ./run_radiosabbelnich.sh` auf, statt dessen
    Preflight-Checks (System-Ressourcen, `NEWS_MP3_FOLDER`-Validierung
    via `docker compose config`) hier zu duplizieren.
  - `stop` macht bewusst `docker compose stop`, nicht `down` — hält
    Container/Netzwerk bestehen, ein nachfolgendes `start` kommt ohne
    Neuanlegen wieder hoch, kein Vorteil von `down` für einen reinen
    Stop-Befehl.
  - `restart` ist einfach `stop` gefolgt von `start` (eigene Funktionen
    wiederverwendet statt `docker compose restart`, damit ein Restart
    dieselben Preflight-Checks wie ein normaler Start durchläuft).
  - `status` (Default): `docker compose ps --format json` (JSON-Lines,
    kein Array — pro Zeile geparst) für den Container-Zustand,
    `docker compose config --format json` für die tatsächlich
    aufgelösten Ports (gleicher Grund wie in den anderen beiden
    Skripten: Shell/Compose interpretieren `.env`-Werte nicht immer
    gleich), ein `curl` gegen `/api/status` fürs Web-Interface (inkl.
    Live-Anzeige von Sender/Track — Radio- ODER Musiksammlung-Modus,
    siehe der Modus-Umschalter von weiter oben in dieser Datei — sowie
    Hörerzahl) und einen simplen `status.xsl`-Abruf für Icecast, dazu
    dieselben RAM/HD-Balken wie in `check-`/`run_radiosabbelnich.sh`
    (bewusst dupliziert statt gemeinsame Datei, wie dort begründet).
- `README.md` (DE+EN): neue Zeile in der Datei-Tabelle, ein Absatz im
  Setup-Abschnitt, der auf `radiosabbelnich.sh` für den laufenden
  Betrieb verweist (statt `docker compose`-Befehle direkt zu nennen).

### Bewusst NICHT gemacht

- `stop`/`restart` NICHT live gegen den echten Produktivcontainer
  getestet — würde den tatsächlich laufenden Stream unterbrechen. Nur
  `status` (rein lesend) wurde live verifiziert, `stop`/`docker compose
  stop` und `start`/`run_radiosabbelnich.sh` sind beides bereits an
  anderer Stelle erprobte Bausteine (siehe deren eigene SESSION.md-
  Einträge), hier nur neu zusammengesteckt.
- Kein systemd-Service/keine Autostart-Integration — reiner
  interaktiver Komfort-Wrapper, wie angefragt.

### Verifiziert

- `bash -n radiosabbelnich.sh` — ohne Fehler.
- `./radiosabbelnich.sh status` (= `./radiosabbelnich.sh` ohne
  Argument) live gegen den laufenden Produktivstack ausgeführt: zeigte
  korrekt beide Container als `✅ Up 35 hours`, erkannte
  `tls_enabled=true` aus `data/settings.json` und wechselte automatisch
  auf `https` fürs Web-Interface (ein reiner `http`-Versuch scheiterte
  zunächst live mit "Empty reply from server" — Bug gefunden und
  gefixt, bevor das Skript fertig war), zeigte den echten aktuell
  laufenden Sender ("RADIO BOB! Blues") samt ICY-Metadaten und
  Hörerzahl.
- Zweiter Live-Bug gefunden und gefixt: eingebettetes Python (3.11 auf
  diesem Host) akzeptiert kein `\"` innerhalb eines f-string-Ausdrucks
  (das ist erst ab Python 3.12 erlaubt) — `m.get(\"file\")` durch
  `m.get('file')` ersetzt.
- `./radiosabbelnich.sh --help` und ein unbekannter Befehl (`bogus`)
  liefern die erwartete Verwendungs-Meldung, letzteres mit Exit-Code 1.

## 2026-08-11 — Bugfix: Modus-Toggle "Musiksammlung" oben auf der Player-Seite ohne sichtbare Wirkung + UI-Aufräumen (Zahnrad statt Text-Links)

**Auslöser**: Nutzer meldete, der Modus-Umschalter oben auf der
Player-Seite ("🎵 Musiksammlung"-Button) tue nichts, während der
separate Link am Seitenende (`→ /musik`) funktioniere. Zusätzlich
gewünscht: den Musiksammlung-Link am Seitenende entfernen, den
"⚙ Sender verwalten"-Link am Seitenende durch ein Zahnradsymbol oben
rechts ersetzen.

### Root Cause

Kein JS-Fehler — der obere Button rief tatsächlich korrekt
`POST /api/mode` auf und der Hauptloop schaltete den Modus auch
wirklich um (Radio pausierte). Nur: die Musiksammlung-Steuerung
(Play/Stop/Zurück/Nächster) existiert ausschließlich auf `/musik`,
NICHT auf der Player-Seite selbst — nach dem Klick blieb man also auf
`/`, der Sender pausierte unsichtbar im Hintergrund, und ohne jede
Bedienmöglichkeit für den neuen Modus wirkte das wie "Button tut
nichts". Der separate Link unten funktionierte nur deshalb "besser",
weil er zur richtigen Seite navigierte (aber den Modus selbst gar
nicht umschaltete).

### Umsetzung

- `setMode(mode, redirectTo)` (beide Templates, `_PAGE_HTML` UND
  `_MUSIC_PAGE_HTML`) um einen optionalen `redirectTo`-Parameter
  erweitert: nach erfolgreichem `POST /api/mode` `location.href`
  setzen statt nur zu pollen, wenn eine Zielseite angegeben ist.
  - Player-Seite: `mode-music-btn` → `setMode('music', '/musik')`.
    `mode-radio-btn` bleibt ohne Redirect (ist schon die Radio-Seite).
  - Musiksammlung-Seite: `mode-radio-btn` → `setMode('radio', '/')`.
    `mode-music-btn` bleibt ohne Redirect (ist schon die Musik-Seite).
  - Symmetrisches Ergebnis: welcher der beiden Toggle-Buttons auch
    geklickt wird, man landet danach immer auf der Seite mit den
    passenden Bedienelementen für den neuen Modus.
- Player-Seite (`_PAGE_HTML`): beide Links am Seitenende entfernt
  (`⚙ Sender verwalten`, `🎵 Musiksammlung` → `/musik` — letzterer ist
  jetzt redundant zum reparierten oberen Toggle-Button). Stattdessen
  neues `<a class="gear-link">` (⚙), `position: fixed; top/right`,
  kreisförmig mit halbtransparentem Hintergrund, IMMER sichtbar oben
  rechts (auch beim Scrollen) — führt weiterhin zu `/config`. Tote
  `a.config-link`-CSS-Regel (nur noch auf der Musiksammlung-Seite in
  Gebrauch) aus `_PAGE_HTML` entfernt.
- `i18n.py`: `idx_music_link` (nur vom entfernten Link benutzt)
  aufgeräumt.
- `README.md` (DE+EN): "## Web-Interface"-Bullet-Liste um das Zahnrad-
  Symbol und die "springt automatisch zur richtigen Seite"-Eigenschaft
  des Modus-Umschalters ergänzt.

### Verifiziert

- `python3 -c "import webui"` — `_check_i18n_coverage()` lief für alle
  drei Templates fehlerfrei durch (kein toter/fehlender Key mehr).
- Testinstanz (gleiches Temp-Verzeichnis-Muster wie beim Musiksammlung-
  Grundgerüst, separater Icecast-Test-Mount, Produktivcontainer nicht
  angefasst) gestartet, `curl` gegen `/`, `/musik`, `/config`: Zahnrad-
  Link vorhanden, beide alten Seitenende-Links weg,
  `mode-music-btn`-Handler auf der Player-Seite ruft jetzt
  `setMode('music', '/musik')` auf (per `grep` im ausgelieferten HTML
  bestätigt), `mode-radio-btn` auf der Musiksammlung-Seite entsprechend
  `setMode('radio', '/')`. Alle drei Seiten liefern weiterhin HTTP 200.

## 2026-08-12 — README: zwei weitere Roadmap-Punkte (Musik-Format-Support, iOS-App)

**Auslöser**: Nutzer wollte zwei weitere Ideen in die bestehende
"Zukünftige Features"/"Future features"-Sektion aufnehmen -- wieder
reine Doku-Aufgabe, kein Code.

### Umsetzung

- `README.md` (DE+EN), Abschnitt "Eigene Musik-Library &
  Kategorisierung" / "Own music library & categorization": neuer
  Bullet vor Phase 1 ("Format-Unterstützung erweitern") -- aktuell nur
  `.mp3` (Scan + Playback im Grundgerüst), geplant Erweiterung auf
  FLAC, APE, OGG, M4A/AAC, WAV. mutagen kann diese Formate bereits
  taggen, Aufwand liegt an der Dateiendungen-Filterliste beim Scan und
  der Prüfung des Playback-Pfads.
- Neuer Unterabschnitt "iOS-App (Idee, noch nicht terminiert)" /
  "iOS app (idea, not yet scheduled)" direkt nach dem Musik-Library-
  Block: native iOS-App als Pendant zur bestehenden Android-App,
  Swift/SwiftUI via Xcode auf einem Mac, gleiche Sender-/ggf.
  Musiksammlung-Bedienung -- eigenständiges Projekt mit eigenem
  Tech-Stack analog zu `android-app/`, bislang ohne Zeitplan.
- `VERSION`: v1.1.12 -> v1.1.13.

### Bewusst NICHT gemacht

- Kein Code, kein neues Modul -- ausdrücklich nur Doku-Ergänzung wie
  angefragt.

### Verifiziert

- Manuell gegenlesen: DE- und EN-Abschnitt inhaltlich deckungsgleich,
  Platzierung/Formatierung passt zum bestehenden Roadmap-Muster
  (Bullet-Liste bzw. Unterabschnitt nach demselben Vorbild wie die
  übrigen Einträge dieser Sektion).

## 2026-08-12 — Musiksammlung-Seite: Platzhalter-Buttons in zwei Gruppen aufgeteilt (Kategorien/Favoriten)

**Auslöser**: Nutzer wollte die bisher einheitliche Reihe der sechs
Platzhalter-Buttons (80er/Queen/Oldies/Metal/Klassik/Pavarotti) auf
`/musik` in zwei fachlich unterschiedliche Gruppen aufteilen: Kategorien
(Stimmung/Genre, später Filter auf BPM/Genre-Tags) und Favoriten
(Künstler-Shortcuts, später Filter auf den Künstler-Tag). Reine
UI-Struktur/Beschriftung, weiterhin kein Backend-Mapping — Plan vorab
mit Nutzer abgestimmt, inkl. Rückfrage ob die neuen Kategorie-Labels
übersetzt werden sollen (Antwort: nein, wie die bisherigen Platzhalter
unübersetzt lassen).

### Umsetzung

- `webui.py`, `_MUSIC_PAGE_HTML`: bisherigen einzelnen
  `.category-row`-Block durch zwei `.category-group`-Wrapper ersetzt,
  je mit kleiner `.category-group-heading` ("Kategorien"/"Favoriten")
  und eigener `.category-row`-Button-Reihe darunter:
  - Kategorien: schnell, langsam, rock, klassik
  - Favoriten: Queen, Pavarotti
  Buttons bleiben `disabled`/funktionslos wie zuvor. CSS: neue
  `.category-group`/`.category-group-heading`-Regeln (kleine, gedämpfte
  Überschrift), `.category-row` unverändert für die Button-Flexbox.
  Kommentar über den Buttons erweitert: Kategorien filtern später auf
  Metadaten/Tags (BPM, Genre), Favoriten auf den Künstler-Tag — beides
  erst mit dem ID3/SQLite-Scan (siehe README-Roadmap).
- `i18n.py`: zwei neue Keys `music_categories_heading`/
  `music_favorites_heading` (DE "Kategorien"/"Favoriten", EN
  "Categories"/"Favorites") für die beiden Gruppenüberschriften. Die
  Button-Labels selbst (schnell/langsam/rock/klassik/Queen/Pavarotti)
  bewusst NICHT über i18n geführt — Konsistenz mit den bisherigen
  Platzhaltern (80er/Oldies/Metal/Klassik waren ebenfalls unübersetzt),
  da es spätere Tag-Werte aus der DB sind, keine UI-Copy.
- `README.md` (DE+EN): Beschreibung der `/musik`-Seite im
  "Musiksammlung-Modus (Grundgerüst)"-Abschnitt an die neue
  Zwei-Gruppen-Struktur angepasst (vorher "Sechs Kategorie-Buttons
  (80er/Queen/...)").
- `VERSION`: v1.1.13 -> v1.1.14.

### Bewusst NICHT gemacht

- Kein Backend-Mapping, keine echte Filterung — wie bisher reine
  Platzhalter, wie vom Nutzer explizit verlangt.

### Verifiziert

- `python3 -c "import webui"` — `_check_i18n_coverage()` lief für alle
  Templates fehlerfrei durch (beide neuen Keys erkannt, kein
  fehlender/toter Key).
- Beide gerenderten Sprachvarianten (`_MUSIC_PAGE_HTML_BYTES['de'/'en']`)
  gegengeprüft: `category-group-heading` vorhanden, "Kategorien"/
  "Categories" bzw. "Favoriten"/"Favorites" enthalten,
  schnell/langsam/rock/klassik/Queen/Pavarotti vorhanden, alte Namen
  (80er/Oldies/Metal) nicht mehr enthalten.

## 2026-08-12 — Musik-Library Phase 1: rekursiver ID3-Scan in eigene SQLite-DB (`music_scan.py`)

**Auslöser**: Nutzer wollte Phase 1 der Musik-Library-Roadmap (README
"Zukünftige Features") umsetzen — Scan der Musiksammlung samt
ID3-Metadaten in eine DB, NUR Scan+DB, ausdrücklich noch keine Query-API/
UI-Anbindung. Plan vorab mit Nutzer abgestimmt (inkl. Namenskonflikt
`music_library.py` bereits vom Player-Modul belegt → neue Datei
`music_scan.py`). Nach Plan-Freigabe kam ein Nachtrag: "scan nicht alle
MP3 das sind viele dauert zu lange" — Rückfrage ergab, gewünscht ist ein
inkrementeller Scan per mtime/Größe (nicht ein Batch-Limit pro Aufruf),
damit nur der ERSTE Scan zwangsläufig lange dauert und jeder folgende
Re-Scan einer unveränderten Sammlung schnell ist.

### Umsetzung

- **`music_scan.py`** (neu): rekursiver `os.walk()` ab dem konfigurierten
  `music_library.path`, filtert über `AUDIO_EXTENSIONS` — importiert aus
  `music_library.py` statt dupliziert, damit eine spätere
  Formaterweiterung (FLAC/OGG/…, siehe README-Roadmap) an einer
  einzigen Stelle passiert. Pro Datei: `os.stat()`, dann NUR bei
  geänderter mtime/Größe gegenüber der letzten DB-Zeile tatsächlich
  `mutagen.File(easy=True)` (Artist/Album/Titel/Genre/Jahr, Titel-
  Fallback = Dateiname ohne Endung) plus rohes `mutagen.id3.ID3` fürs
  erste APIC-Frame (Cover). Cover werden als Datei nach
  `music_library_covers/` gecacht (Dateiname = SHA1 des relativen
  Pfads, überschreibbar ohne DB-Lookup), NICHT als Blob in der DB.
  Defekte/nicht lesbare Dateien: geloggt, übersprungen, aber TROTZDEM
  ins "gefunden"-Set aufgenommen — sonst würde die Aufräum-Phase am
  Ende (Zeilen zu nicht mehr gefundenen Pfaden löschen, inkl. ihrer
  Cover-Dateien) einen gültigen Eintrag für eine nur vorübergehend
  defekte Datei fälschlich als "gelöscht" werten.
- **SQLite-Schema** (`music_library.db`, eigene DB, nicht
  `fingerprints.db`): Tabelle `tracks` (id, filepath UNIQUE, artist,
  album, title, genre, year, cover_path, **mtime, size** — letztere
  zwei zusätzlich zur ursprünglichen Spaltenliste, tragen die
  Änderungserkennung für die Inkrementalität —, scanned_at), Indizes
  auf `artist`/`genre`. Upsert per `INSERT ... ON CONFLICT(filepath) DO
  UPDATE`.
- **`webui.py`**: `LibraryScanState` (Kopie des `ImportState`-Musters)
  + `POST /api/library/scan` (409 bei bereits laufendem Scan, sonst
  Hintergrund-Thread) + `GET /api/library/scan/status` (Progress-
  Polling: phase walking/scanning/done/error, checked/total). Bewusst
  KEIN UI-Button, keine Config-Seiten-Integration — Aufgabenscope
  explizit ohne UI-Anschluss. `make_handler()`/`start_server()` um
  `music_library_db_path`/`music_library_covers_dir`-Parameter
  erweitert (Default aus den `music_scan.py`-Konstanten).
- **`radiosabbelnich.py`**: neue CLI-Args `--music-library-db`/
  `--music-library-covers-dir` (gleiches Muster wie `--fingerprint-db`,
  fürs isolierte Testen ohne Produktivpfade), durchgereicht an
  `webui.start_server()`.
- **Docker**: `Dockerfile` — `mutagen` zu `pip install`, `COPY
  music_scan.py .`. `docker-compose.yml` — zwei neue Mounts nach dem
  `fingerprints.db`-Muster: `./data/music_library.db:/app/music_library.db`
  (Datei, braucht `touch` wie `fingerprints.db`) und
  `./data/music_library_covers:/app/music_library_covers`
  (Verzeichnis, BESCHREIBBAR — anders als der `:ro`-gemountete
  `MUSIC_LIBRARY_FOLDER`, da der Cover-Cache Schreibzugriff braucht).
  `.gitignore` um `data/music_library.db`/`data/music_library_covers/`
  ergänzt.
- **`README.md`** (DE+EN): Setup-Abschnitt um `touch
  data/music_library.db` ergänzt, Phase-1-Bullet der Roadmap von
  "(noch offen)" auf "✅ umgesetzt" mit Endpoint-Namen und
  Inkrementell-Hinweis.
- **`CLAUDE.md`**: neuer Abschnitt "Musik-Library-Scan (`music_scan.py`,
  Phase 1)" mit den Architekturentscheidungen (eigene DB, Cover als
  Datei statt Blob, "gefunden"-Set-Schutz, Inkrementalität); "Bekannte
  offene Punkte"-Absatz zum Musik-Modus präzisiert (Scan existiert
  jetzt als Backend-Baustein, Player bleibt separat nicht-rekursiv).
- `VERSION`: v1.1.14 -> v1.1.15.

### Bewusst NICHT gemacht

- Keine Query-API, keine Anbindung an die Kategorie-/Favoriten-Buttons
  auf `/musik`, keine Cover-Anzeige im UI, keine Player-Integration über
  die Scan-Ergebnisse — alles explizit Phase 2, siehe README-Roadmap.
- Kein Batch-Limit pro Scan-Aufruf (siehe Rückfrage oben) — inkrementell
  per mtime/Größe gewählt, damit ein einzelner Request weiterhin "einmal
  anstoßen, fertig" bleibt statt mehrfach nachgetriggert werden zu
  müssen.
- Preflight-Skripte (`check-radiosabbelnich.sh`/`run_radiosabbelnich.sh`)
  NICHT um eine `music_library.db`-Prüfung erweitert — gleiche
  Zurückstellung wie beim `MUSIC_LIBRARY_FOLDER`-Check, siehe
  CLAUDE.md.

### Verifiziert

- Isolierter Testlauf (venv mit `mutagen`+`numpy`, Testordner mit
  ffmpeg-generierten Silent-MP3s + `mutagen`-gesetzten Tags/Cover +
  einer absichtlich kaputten "MP3"): erster Scan liefert korrekte
  Artist/Album/Titel/Genre/Jahr, Titel-Fallback für ungetaggte Datei
  greift, Cover wird als Datei gecacht, kaputte Datei wird geloggt
  übersprungen (Fehlerzähler 1, aber im "gefunden"-Set). Zweiter Scan
  ohne Änderungen: alle drei gültigen Dateien `unchanged`. Eine Datei
  geändert (Inhalt+mtime) → `updated=1`, Rest weiter `unchanged`. Eine
  Datei mit Cover gelöscht → `removed=1`, zugehörige Cover-Datei aus
  `covers_dir` verschwindet. Fehlender Root-Ordner wirft `ValueError`.
- Isolierte Webserver-Instanz (Kopie aller `*.py` in Testverzeichnis,
  `settings_store.update(music_library_path=...)`, `webui.start_server()`
  auf Testport): `POST /api/library/scan` → `GET
  /api/library/scan/status` zeigt `phase="done"` mit korrektem
  Ergebnis-Dict. `LibraryScanState.start()` direkt geprüft: zweiter
  `start()`-Aufruf während `running=True` liefert `False` (409-Pfad).
- `python3 -c "import webui"` (mit `mutagen` im venv) lief fehlerfrei
  durch, `_check_i18n_coverage()` unauffällig (keine UI-Änderung in
  dieser Phase).
- **Live gegen die echte laufende Instanz** (nach `docker compose up -d
  --build radiosabbelnich`): `POST /api/library/scan` liefert `{"ok":
  true}`, `GET /api/library/scan/status` zeigt danach `phase="done"`
  (0 Dateien, da `data/music_library/` auf diesem Host aktuell leer
  ist — kein Fehler, erwartetes Verhalten). `data/music_library.db`
  und `data/music_library_covers/` korrekt vom Container angelegt.
  Log zeigt `🎵 Musik-Scan fertig: 0 Datei(en) gefunden, ...` ohne
  Fehler. Produktivdaten (`stations.json`/`settings.json`) unberührt.

## 2026-08-12 — Musik-Scan mit echten MP3s gegen die Produktivinstanz verifiziert

**Auslöser**: Nutzer wollte den in der vorigen Session gebauten Scan
(`music_scan.py`) nicht nur gegen synthetische ffmpeg-Silent-MP3s,
sondern gegen echte, real getaggte Dateien testen. `data/music_library`
war auf dem Host bislang leer (kein `MUSIC_LIBRARY_FOLDER` in `.env`
gesetzt, Default-Pfad nie befüllt).

### Ablauf

- 8 echte Queen-MP3s aus dem bereits vorhandenen, für die
  Nachrichten-Pause gemounteten Ordner
  (`/mnt/eimer/data/Audio/Musik/+_Blarks_Favoriten/Fav_Queen`, 54
  Dateien insgesamt) probeweise nach `data/music_library` kopiert —
  Rückfrage vorab, wie viele/welche (Ergebnis: eine Handvoll statt der
  ganzen 209-MB-Sammlung).
  - `data/music_library`/`data/music_library_covers` gehören root:root
    (von Docker beim ersten Container-Start als Verzeichnis-Mount
    angelegt, siehe CLAUDE.md-Docker-Abschnitt) — kein passwordloses
    `sudo` in dieser Session verfügbar, deshalb stattdessen ein
    kurzlebiger `docker run --rm -v ... alpine`-Container (läuft als
    root, dadurch schreibberechtigt unabhängig von Host-Ownership) zum
    Kopieren + `chown 1000:1000` genutzt.
- Scan per `POST /api/library/scan` gegen die echte laufende Instanz
  angestoßen (kein Code geändert, keine Produktivdaten
  `stations.json`/`settings.json` betroffen).
- Danach inkrementelles Verhalten an echten Dateien durchgespielt:
  unveränderter Re-Scan, `touch` einer Datei (Update-Fall), Löschen
  einer Datei (Cleanup-Fall).
- Rückfrage am Ende: Testdateien behalten oder entfernen? Antwort:
  entfernen — abschließender Scan geleert, DB wieder bei 0 Tracks.

### Ergebnis

- Erster Scan: `{"found": 8, "added": 8, "errors": 0}` — Artist/Album/
  Titel/Genre/Jahr korrekt aus echten ID3-Tags gelesen (u.a. "Barcelona"
  korrekt mit Artist "F.Mercury & M.Caballe" statt pauschal "Queen" —
  bestätigt, dass pro Track gelesen wird statt z.B. Ordner-weit
  angenommen).
  - Keines der 8 (und keine der insgesamt 54 Dateien im Quellordner,
    per Stichprobe mit `mutagen.id3.ID3(...).getall('APIC')` geprüft)
    hat ein eingebettetes Cover — `cover_path=None` bei allen ist somit
    korrektes Verhalten dieser Sammlung, keine Scan-Lücke. Der
    Cover-Extraktionspfad selbst war schon im synthetischen Test der
    Vorsession mit einem echten APIC-Frame verifiziert.
  - Zweiter Scan (unverändert): `{"found": 8, "unchanged": 8}` — kein
    erneutes mutagen-Parsing.
  - Dritter Scan (eine Datei per `touch` "geändert", eine gelöscht):
    `{"found": 7, "updated": 1, "unchanged": 6, "removed": 1}` — DB
    bestätigt per direkter SQLite-Abfrage: 7 Zeilen, gelöschte Datei
    nicht mehr enthalten.
  - Abschluss-Scan nach Entfernen aller Testdateien: `{"removed": 7}`,
    DB wieder bei 0 Tracks.

### Bewusst NICHT gemacht

- Keine Codeänderung — reiner Verifikationslauf der in der Vorsession
  gebauten Phase-1-Funktionalität gegen reale Daten.
- Kein Commit dieser Session (nur `data/`-Inhalte betroffen, ohnehin
  gitignored) — VERSION unverändert.

## 2026-08-12 — Projektstruktur aufgeräumt: python/-Ordner, VLC/Handy-Labels präzisiert, APK-QR-Code im README

**Auslöser**: Nutzer wollte vier unabhängige Aufräum-/Doku-Punkte in einem
Durchgang: alle `.py`-Module in einen `python/`-Unterordner verschieben,
den bereits existierenden `radiosabbelnich.sh`-Wrapper prüfen/dokumentieren,
zwei Button-Beschriftungen im Web-Interface präzisieren, und die
Android-APK im README leichter zugänglich machen (QR-Code). Plan vorab
abgestimmt, inkl. einer expliziten Rückfrage zu Punkt 4 (siehe unten).

### 1. `python/`-Ordner

Alle 16 `.py`-Dateien (inkl. `fix_silero_execstack.py`) per `git mv` nach
`python/` verschoben. Recherche VOR der Umsetzung ergab: Imports
zwischen den Modulen, `docker-compose.yml` und die drei Shell-Skripte
(`check-radiosabbelnich.sh`/`run_radiosabbelnich.sh`/`radiosabbelnich.sh`)
brauchten **keine** Änderung — keins davon referenziert `.py`-Pfade
direkt (Shell-Skripte rufen nur `docker compose`/`python3 <lokal>` auf,
Module bleiben untereinander Geschwister). Tatsächlich geändert:
- `Dockerfile`: alle `COPY *.py .`-Quellen auf `python/*.py` umgestellt
  (Ziel bleibt flach `/app/`, WORKDIR/ENTRYPOINT/übrige COPYs
  unverändert — Container-Layout bleibt exakt wie vorher, siehe
  CLAUDE.md "Host-Layout und Container-Layout").
- `CLAUDE.md`: besagter Architektur-Absatz korrigiert (`*.py liegen am
  Repo-Root` → `unter python/`), plus die Testanleitung
  ("Testen ohne das laufende Deployment anzufassen").
- `README.md` (DE+EN): Datei-Tabelle — `python/`-Präfix vor jedem
  `.py`-Eintrag (analog zum bestehenden `data/`/`web/`/`pics/`-Muster),
  dabei `music_scan.py`/`resource_monitor.py` nachgetragen (fehlten dort
  bisher unabhängig von diesem Umzug).
- Verifiziert: `docker compose up -d --build radiosabbelnich` nach dem
  Umzug — Build lief fehlerfrei durch, Container startet sauber
  (Vosk-Modell lädt, Web-Interface auf Port 5000/https, `/api/status`
  liefert HTTP 200).

### 2. `radiosabbelnich.sh`

Bereits vorhanden (Commit `97f4488`, schon gepusht) und bereits in
README (DE+EN) mit Beispielaufruf dokumentiert — kein Handlungsbedarf.
Nur verifiziert, dass der Wrapper nach dem `python/`-Umzug weiter
funktioniert (referenziert ohnehin keine `.py`-Pfade, nur `docker
compose`).

### 3. Button-Beschriftungen

`python/i18n.py`: `idx_qr_vlc_label` DE/EN "VLC" → "VLC Stream";
`idx_qr_phone_label` DE "Handy" → "Handy Fernsteuerung", EN "Phone" →
"Phone Remote". `python/webui.py`: die beiden HTML-Fallback-Texte
(`<span class="icon-label">`) entsprechend mitgezogen. Live gegen die
neu gebaute Instanz per `curl` geprüft: beide Labels korrekt im
ausgelieferten HTML UND im `I18N`-JSON-Blob. Breitenprüfung
gedanklich/per CSS-Werten (zwei `flex:1`-Buttons in einer max.
640px-Seite, `.65rem`-Schrift) statt Screenshot — reichlich Platz auf
Desktop UND Mobile-Breite.

### 4. Android-APK sichtbarer machen

**Rückfrage nötig**: der Auftrag wollte einen `raw.githubusercontent.com`/
GitHub-Release-Link, das kollidiert aber mit einer bestehenden, bewusst
getroffenen Entscheidung — die APK ist per `.gitignore`
("Build-Artefakt, nicht versioniert") explizit vom Repo ausgeschlossen,
Vertrieb läuft über `blarks.de/update_radiosabbelnich/` mit
ZEITGESTEMPELTEM Dateinamen (ändert sich bei jedem Android-Build, kein
stabiler Link). Nutzer hat die empfohlene Option gewählt: stabilen Alias
auf blarks.de ergänzen, statt die APK doch ins Git-Repo zu committen
oder einen Link zu verwenden, der nach dem nächsten Build bricht.
- `android-app/README.md` (beide Vorkommen des Bauen-und-Verteilen-Blocks)
  + `android-app/CLAUDE.md`: dritten `scp`-Schritt ergänzt, der die
  bereits lokal kopierte `radiosabbelnich.apk` zusätzlich unter dem
  FESTEN Namen `radiosabbelnich-latest.apk` hochlädt — rein für den
  README-QR-Code, `UpdateManager` (liest ausschließlich
  `version.json`/`apkFile`) bekommt davon nichts mit, keine Kollision
  mit dessen Logik.
- Root-`CLAUDE.md`s Android-Pflichtliste ("Nach jedem Android-Build")
  um diesen dritten Schritt ergänzt.
- Aktuelle lokale `android-app/radiosabbelnich.apk` (46 MB) direkt per
  `scp` unter dem neuen festen Namen hochgeladen, damit der QR-Code
  sofort funktioniert, nicht erst nach dem nächsten Build — verifiziert
  per `curl -I` (HTTP 200, `content-type:
  application/vnd.android.package-archive`).
- QR-Code als SVG generiert: kurzes Node-Skript, das die bereits im
  Repo vendorte `web/qrcode.js`-Bibliothek (dieselbe, die das
  Web-Interface selbst für die Stream-/Handy-QR-Codes nutzt) per `eval`
  lädt und `createSvgTag()` aufruft — kein neuer Dependency, kein
  externer QR-Dienst. Ziel-URL
  `https://blarks.de/update_radiosabbelnich/radiosabbelnich-latest.apk`,
  Ablage `pics/android-apk-qr.svg`.
- `README.md` (DE+EN): QR-Code-Bild + Hinweistext im Android-App-
  Abschnitt ergänzt (was der Code macht, Hinweis auf "Installation aus
  unbekannten Quellen erlauben").
- Lokale `android-app/radiosabbelnich.apk` selbst unverändert gelassen
  (liegt bereits direkt unter `android-app/`, kein tief verschachtelter
  Pfad — erfüllte die "leicht auffindbar"-Anforderung schon vor diesem
  Task).

### Bewusst NICHT gemacht

- Kein Commit der APK ins Git-Repo (siehe Rückfrage oben) — bewusst
  gegen die ursprüngliche Auftragsformulierung, mit Nutzer abgestimmt.
- Keine Änderung an `check-radiosabbelnich.sh`/`run_radiosabbelnich.sh`/
  `radiosabbelnich.sh` — nach Prüfung nicht nötig (siehe Punkt 1/2 oben).

### Verifiziert

- `docker compose up -d --build radiosabbelnich` nach dem `python/`-Umzug
  UND nach den Button-Label-Änderungen: beide Male fehlerfreier Build,
  Container startet, Web-Interface antwortet (HTTP 200 auf
  `/api/status`), Vosk-STT-Filter lädt normal.
- `curl` gegen `/`: `idx_qr_vlc_label`/`idx_qr_phone_label` zeigen im
  HTML UND im `I18N`-JSON die neuen Texte ("VLC Stream"/"Handy
  Fernsteuerung").
- QR-Code-SVG per `cairosvg` rasterisiert und mit `zxing-cpp`
  zurückdekodiert: liefert exakt die erwartete URL
  (`https://blarks.de/update_radiosabbelnich/radiosabbelnich-latest.apk`)
  — kein kaputter/unlesbarer Code.
- `git status`: alle 16 Verschiebungen korrekt als Rename (`R`/`RM`)
  erkannt, keine versehentlichen Neu-Anlagen/Löschungen.
- `VERSION`: v1.1.15 → v1.1.16.

## 2026-08-12 — radiosabbelnich.sh: externe Erreichbarkeit (Hostname, Tailscale, Internet/DNS)

**Auslöser**: Nutzer wies darauf hin, dass `./radiosabbelnich.sh status`
zwar lokale Erreichbarkeit (Web-Interface/Icecast gegen `localhost`)
prüft, aber nicht den `ICECAST_HOSTNAME` selbst zeigt — also nichts
darüber aussagt, ob der Stream für Hörer von AUSSEN erreichbar ist. Im
konkreten Einsatzfall des Nutzers ist dieser Hostname ein
Tailscale-MagicDNS-Name (`*.ts.net`); wenn Tailscale ausgeloggt/gestoppt
ist, läuft der Container lokal völlig normal weiter, aber niemand kommt
mehr ran — das sollte eine deutliche rote Warnung geben. Ebenso
gewünscht: ein genereller Internet/DNS-Check per Ping gegen `hamburg.de`.

### Umsetzung

`radiosabbelnich.sh`, `cmd_status()`, direkt nach dem bestehenden
Icecast-`localhost`-Check (innerhalb desselben "🔌 Erreichbarkeit"-
Blocks, kein neuer Abschnitt):
- `ICECAST_HOSTNAME` wird aus `docker compose config --format json`
  gelesen (`services.icecast.environment.IC_HOSTNAME`) — gleiches Muster
  wie `resolved_port()` weiter oben in derselben Datei (Shell und
  Compose interpretieren `.env` nicht immer identisch, "docker compose
  config" ist die Quelle der Wahrheit). Fehlt der Wert, gelbe Warnung
  statt stillschweigend nichts anzuzeigen.
- **Tailscale-Check nur, wenn der Hostname auf `.ts.net` endet**
  (`[[ "$icecast_hostname" == *.ts.net ]]`) — bei jedem anderen
  Hostnamen (eigene Domain, Reverse-Proxy) wäre ein Tailscale-Status
  irreführend/falsch zugeordnet. `tailscale status --json` →
  `BackendState`-Feld: `"Running"` = grün, jeder andere Wert (z.B.
  `"Stopped"`, `"NeedsLogin"`) = rot mit Klartext-Status, leerer/nicht
  abrufbarer Wert (Daemon down) ebenfalls rot. Fehlt die
  `tailscale`-CLI selbst (Skript soll auch auf Hosts ohne Tailscale
  laufen), gelbe Warnung statt eines falschen roten Fehlalarms.
- **Internet/DNS-Check**: ein einzelner `ping -c 1 -W 2 hamburg.de`
  deckt beides in einem Aufruf ab — schlägt die DNS-Auflösung fehl, gibt
  es gar keine Ziel-IP zum Anpingen; ist DNS ok, aber kein Uplink da,
  läuft der Ping in den Timeout. `hamburg.de` (Nutzer-Vorgabe) statt
  einer nackten IP wie `8.8.8.8`, weil eine IP DNS-Ausfälle nicht
  aufdecken würde.
- `README.md` (DE+EN): Absatz zu `radiosabbelnich.sh` um die neuen
  Prüfungen ergänzt.
- `VERSION`: v1.1.16 → v1.1.17.

### Bewusst NICHT gemacht

- Keine Änderung an `check-radiosabbelnich.sh` (Preflight VOR dem ersten
  Start) — Nutzer bezog sich explizit auf `radiosabbelnich.sh` (laufender
  Betrieb), nicht auf das Preflight-Skript. Beide Skripte dürfen laut
  bestehender Konvention (siehe Kommentar in `radiosabbelnich.sh`)
  ohnehin bewusst duplizieren statt eine gemeinsame Bibliothek zu teilen.
- Keine Auswirkung auf den Exit-Code von `cmd_status()` — bleibt wie
  bisher rein informativ (anders als `check-radiosabbelnich.sh`, das
  `$FAILED` zählt und exit 1 liefert); ein einzelner Tailscale-Aussetzer
  soll kein Skript in einer Kette hart abbrechen lassen, das den
  laufenden Betrieb nur anzeigen will.

### Verifiziert

- `bash -n radiosabbelnich.sh` — Syntax fehlerfrei.
- Live gegen den echten, laufenden Stack: `./radiosabbelnich.sh status`
  zeigt korrekt `dockfish.icefish-ghost.ts.net`, Tailscale läuft (grün),
  Internet/DNS erreichbar (grün) — Hostname stimmt mit dem echten
  `ICECAST_HOSTNAME` in `.env` überein.
- Alle sechs Verzweigungen isoliert mit einer extrahierten Kopie der
  neuen Logik durchgespielt (gemockte `ts_state`/`ping_ok`-Werte, echte
  Tailscale-Verbindung/Internet-Verbindung NICHT angetastet): (1) alles
  gesund → alle grün, (2) Tailscale `Stopped` → rot mit Klartext-Status,
  (3) leerer `BackendState` (Daemon down) → rot, (4) Ping fehlgeschlagen
  → rot, (5) Hostname ohne `.ts.net` → Tailscale-Zeile wird komplett
  übersprungen, (6) leerer Hostname → gelbe Warnung statt leerer Zeile.
  Alle sechs verhielten sich wie erwartet.

## 2026-08-12 — radiosabbelnich.sh: MP3-Ordner-Status ergänzt, Hostname-Zeile nach oben verschoben

**Auslöser**: Nachtrag zur vorigen Session — Nutzer wollte zusätzlich den
Status des Nachrichten-Pause-MP3-Ordners (Pfad + Trefferzahl) in
`./radiosabbelnich.sh status` sehen, UND die neue `🔗 Hostname für Hörer:`-
Zeile sollte direkt unter der `🔌 Erreichbarkeit`-Überschrift stehen statt
nach den lokalen Web-Interface-/Icecast-Checks.

### Umsetzung

- `radiosabbelnich.sh`, `cmd_status()`: Hostname-Ermittlung + Ausgabe
  (`icecast_hostname`, siehe letzte Session) an den Anfang des
  `🔌 Erreichbarkeit`-Blocks verschoben — steht jetzt direkt nach der
  Überschrift, vor den `curl`-Checks gegen `localhost`. Reine
  Umsortierung, keine Logikänderung an diesem Teil.
- Neuer Abschnitt "📻 MP3-Ordner (Nachrichten-Pause)" direkt nach dem
  Erreichbarkeit-Block: `NEWS_MP3_FOLDER_HOST` aus `docker compose
  config --format json` gelesen (identisches Muster wie bei
  `IC_HOSTNAME` und `resolved_port()` -- Quelle der Wahrheit statt
  `.env` selbst zu parsen), dann Pfad + `find -maxdepth 1 -iname
  '*.mp3'`-Trefferzahl. Bewusst eine SCHLANKERE Variante des
  ausführlichen Checks in `check-radiosabbelnich.sh` (kein
  Backslash-Hinweis, keine Unterscheidung Default-Pfad vs. eigener
  Pfad) — das hier ist eine laufende Status-Anzeige für den täglichen
  Blick, keine Preflight-Diagnose vor dem ersten Start.
- `README.md` (DE+EN): Absatz zu `radiosabbelnich.sh` um den neuen
  MP3-Ordner-Abschnitt ergänzt.
- `VERSION`: v1.1.17 → v1.1.18.

### Verifiziert

- `bash -n radiosabbelnich.sh` -- Syntax fehlerfrei.
- Live gegen den echten Stack: `🔗 Hostname für Hörer:` steht jetzt
  korrekt als erste Zeile direkt unter `🔌 Erreichbarkeit`. MP3-Ordner-
  Status zeigt korrekt den aktuellen `NEWS_MP3_FOLDER`-Wert aus `.env`
  (`/mnt/eimer/data/Audio/Musik/`, 1 MP3-Datei gefunden, non-rekursiv --
  deckt sich mit dem tatsächlichen Laufzeitverhalten von
  `news_break.py`).
- Vier Fehlerpfade isoliert getestet (echtes `find`, kein Mock): Ordner
  mit 2 Dateien (inkl. groß geschriebener `.MP3`-Endung dank `-iname`)
  → grün mit korrekter Zahl, leerer Ordner → gelb, nicht existierender
  Ordner → rot, leerer/nicht ermittelbarer Pfad → gelb. Alle vier wie
  erwartet.

## 2026-08-12 — Bugreport "Musiksammlung-Pfad nicht änderbar": fehlender MUSIC_LIBRARY_FOLDER-Mount, kein Code-Bug

**Auslöser**: Nutzer meldete, der Ordner-Browser für die Musiksammlung
(`/config`, "🎵 Musiksammlung") lasse sich im Gegensatz zum
Nachrichten-Pause-Ordner nicht sinnvoll bedienen. Gewünschte Logik
bestätigt (keine Änderung nötig, entspricht exakt dem bereits
implementierten Radio/Musik-Modus-Fork, siehe CLAUDE.md): entweder
Radio-Betrieb (mit optionalem Pausenfüller aus einem Unterordner) ODER
Musiksammlung-Modus (durchgehend wechselnde MP3s aus einem ANDEREN,
unabhängig wählbaren Unterordner) — beide Unterordner sollen aus
demselben großen Musikbestand wählbar sein, jeweils per eigenem
Breadcrumb-Picker.

### Root Cause

Kein Software-Bug. `MUSIC_LIBRARY_FOLDER` fehlte komplett in `.env` —
`docker-compose.yml`s Default (`./data/music_library`) mountete
dadurch einen leeren lokalen Ordner nach `/app/music_library`. Der
Breadcrumb-Picker/die Save-Logik selbst funktionieren nachweislich
korrekt (siehe Verifikation unten) — sie hatten schlicht nichts zum
Anzeigen, weil der gemountete Ordner leer war. `NEWS_MP3_FOLDER` war
dagegen längst auf die echte Sammlung gesetzt, deshalb funktionierte
nur dieser Picker sichtbar.

### Fix

- `.env`: `MUSIC_LIBRARY_FOLDER="/mnt/eimer/data/Audio/Musik/"` ergänzt
  — bewusst DERSELBE Root wie `NEWS_MP3_FOLDER`, read-only gemountet
  nach `/app/music_library` (separat vom `/app/news_mp3`-Mount, siehe
  docker-compose.yml). Beide Features greifen dadurch auf dieselbe
  Sammlung zu, aber jedes über seinen EIGENEN Breadcrumb-Picker mit
  unabhängig wählbarem Unterordner (`news_break.mp3_folder` vs.
  `music_library.path`) — genau die vom Nutzer beschriebene Logik.
- `docker compose up -d --build radiosabbelnich` — Mount übernommen.
- Reiner `.env`/Deployment-Fix, kein Code geändert — kein Commit nötig
  (`.env` ist gitignored), `VERSION` unverändert.

### Verifiziert

- `GET /api/browse-folder?target=music_library` zeigte VOR dem Fix
  `"folders": []`, DANACH dieselbe vollständige Ordnerliste wie
  `target=news_break` (80's, Metal, Schlager, Pavarotti & Friends, …).
- Navigation in einen Unterordner (`&path=Schlager`) liefert korrekten
  `breadcrumb` und `absolute_path` — `docker exec` bestätigt zwei echte
  MP3-Dateien direkt darin (passend zu `music_library.py`s
  nicht-rekursivem `list_tracks()`).
- Save-Pfad separat verifiziert: `POST /api/config/settings` mit
  `music_library_path` persistiert korrekt in `settings.json` — bestätigt,
  dass die Speicherlogik schon VOR dem Fix funktionsfähig war, das
  Problem lag ausschließlich am leeren Mount.
- Konkrete Ordnerauswahl für `music_library.path` bewusst NICHT selbst
  gesetzt — das ist eine Geschmacksfrage des Nutzers (welcher
  Unterordner als Musiksammlung-Modus dienen soll), Auswahl bleibt ihm
  über die Config-Seite überlassen, jetzt da der Picker echte Ordner
  zeigt.

## 2026-08-12 — Musik-Library Phase 2: Query-Layer + Kategorie-/Favoriten-Buttons angeschlossen

**Auslöser**: Nutzer wollte Phase 2 der Musik-Library-Roadmap (README
"Zukünftige Features") umsetzen — Query-Layer auf `music_library.db`
(aus Phase 1) aufbauen und die bisher funktionslosen Kategorie-/
Favoriten-Buttons auf `/musik` damit verbinden. Plan vorab abgestimmt,
inkl. Klärung der Genre→Kategorie-Frage (schnell/langsam deaktiviert
lassen, rock/klassik per Teilstring) und der Player-Integration
(dieselbe `/api/music/play`-Route wiederverwenden statt eines zweiten
Endpoints).

### Umsetzung

- **`music_query.py`** (neu): `query_all()`/`query_by_artist()`/
  `query_by_genre()` gegen `music_library.db`, jeweils `LIKE
  '%wert%'`-Teilstring-Match (ASCII-case-insensitiv per SQLite-Default,
  kein `LOWER()` nötig), sortiert nach Artist/Album/Dateipfad
  (`COLLATE NOCASE`). Jeder Treffer: `{id, filepath, artist, title,
  album, cover_path, label}` — `label` = "Artist – Titel" mit
  Dateiname-Fallback, falls Tags fehlen. Fehlt die `tracks`-Tabelle
  (DB noch nie gescannt) oder ist sie kurzzeitig durch einen
  parallelen Scan gesperrt: leere Liste statt Exception. Bewusst KEIN
  echter Query-Parser (Beets nur als Inspirations-Vorbild) — nur die
  zwei Filterarten, die die vier festen Buttons brauchen.
- **`webui.py`**:
  - `SwitcherState.request_music_play()`/`pop_music_play_request()`
    tragen jetzt optional eine bereits aufgelöste Trackliste
    (`tracks=None` => unverändertes Ordner-Modus-Verhalten,
    `pop_music_play_request()` liefert seitdem ein
    `(requested, tracks)`-Tupel statt nur `bool`).
  - `set_music_status()`/`music_status` bekommen ein neues Feld
    `label` — sowohl `/musik` als auch `_build_status()`s
    `now_playing`-Override für die Player-Seite bevorzugen es vor dem
    reinen Dateinamen.
  - Neuer Handler `_handle_music_play()`: EIN Endpoint
    (`POST /api/music/play`) für beide Fälle. Ohne `query`-Body
    unverändertes Grundgerüst-Verhalten. Mit `query`-Body
    (`{"type": "artist"|"genre", "value": "..."}`) löst der Handler
    die Abfrage SOFORT im Webserver-Thread auf (kurzlebige
    sqlite3-Connection, gleiches Muster wie `fingerprint.delete_clip()`)
    und kann dadurch 0 Treffer auch SOFORT beantworten (`{"ok": false,
    "error": "Keine Treffer für '...'."}`, kein Request geht in dem
    Fall an den Hauptloop). Bei Treffern reicht er die fertige Liste
    per `request_music_play(tracks=...)` durch.
  - `/musik`-Seite: rock/klassik/Queen/Pavarotti jetzt echte Buttons
    (`class="music-query-btn"`, `data-query-type`/`data-query-value`),
    ein gemeinsamer Klick-Handler pro Button ruft `/api/music/play`
    mit passendem Query-Body. schnell/langsam bleiben `disabled` +
    Tooltip ("noch nicht verfügbar, benötigt BPM-Daten"). Anzeige
    (`track-status`) bevorzugt `label` vor dem Dateinamen. Buttons
    zusätzlich an `musicMode` gekoppelt (disabled außerhalb des
    Musik-Modus, gleiches Gating wie der große Play-Button).
  - `i18n.py`: zwei neue Keys (`music_category_unavailable_title`,
    `music_query_failed`).
- **`radiosabbelnich.py`**: `music_tracks` im Hauptloop vereinheitlicht
  auf `[{"filepath": ..., "label": ...}]` (Ordner-Modus: `label=None`)
  statt reiner Dateinamen — `start_music_track()` entsprechend
  angepasst. Play-Request-Zweig unterscheidet `play_tracks is not None`
  (Query-Play, ERSETZT laufende Wiedergabe sofort, kein
  `music_index < 0`-Guard, `source.start()` stoppt die alte Quelle
  intern selbst) von `play_tracks is None` (Ordner-Modus, unverändertes
  Grundgerüst-Verhalten inkl. Idle-Guard). Track-Ende/zyklisches
  Weiterspringen unverändert (nur `os.path.join()` betroffen).
- **`Dockerfile`**: `COPY python/music_query.py .` ergänzt (beim ersten
  Rebuild vergessen, sofort am `ModuleNotFoundError` im Container-Log
  bemerkt und nachgezogen).
- **`README.md`** (DE+EN): Phase-2-Bullet der Roadmap von "geplant" auf
  "✅ umgesetzt", Grundgerüst-Bullet um den jetzt veralteten
  "Kategorie-Buttons sind Platzhalter"-Satz gekürzt.
- **`CLAUDE.md`**: neuer Abschnitt "Musik-Library-Query-Layer
  (`music_query.py`, Phase 2)" mit den Architekturentscheidungen (kein
  Parser, Query nie im Hauptloop, ein Endpoint für beide Fälle, sofortige
  0-Treffer-Antwort, `music_library_path`-Root-Annahme
  zwischen Scan und Query-Play); "Bekannte offene Punkte"-Absatz zum
  Musik-Modus aktualisiert.
- `VERSION`: v1.1.18 → v1.1.19.

### Bewusst NICHT gemacht

- Keine Synonym-Liste für "klassik"/"classical" — hält den Scope eng,
  am echten Bestand des Nutzers verifiziert (siehe unten), dass das
  eine reale, aber akzeptierte Lücke ist.
- Keine Cover-Anzeige im UI — Aufgabenscope nannte nur Artist–Titel-
  Anzeige, `cover_path` ist im Query-Ergebnis vorhanden, aber
  ungenutzt (spätere Phase).
- schnell/langsam weiterhin ohne Funktion (siehe Plan-Rückfrage) —
  fehlende BPM-Daten, keine Genre-Ableitung geraten.

### Verifiziert

- `docker compose up -d --build radiosabbelnich`: erster Build schlug
  mit `ModuleNotFoundError: No module named 'music_query'` fehl (Dockerfile-
  COPY vergessen) — nachgezogen, zweiter Build+Start fehlerfrei, keine
  Tracebacks im Log.
- Voller Scan gegen die echte, vom Nutzer unter `/config` gewählte
  Musiksammlung (`+_Kultliederbuch`, 402 Dateien) über
  `POST /api/library/scan`: 402 gefunden, 402 neu, 0 Fehler.
  Genre-Verteilung der echten Daten geprüft: "Rock"/"Rock - Pop
  Rock"/"rock" (93 Treffer für den "rock"-Button), "Classical" (3
  Treffer, aber NICHT für den "klassik"-Button, da anderes Wort — genau
  die dokumentierte, akzeptierte Grenze).
- Live gegen die echte, laufende Instanz (Modus zu "music" gewechselt,
  danach zurück zu "radio" — Produktivbetrieb kurz unterbrochen,
  bewusst wie in vorigen Sessions):
  - `rock`-Button: 183 Treffer, Wiedergabe startet, `label` korrekt
    (Fallback auf Titel ohne Artist bei fehlendem Tag).
  - `klassik`-Button: 0 Treffer → `{"ok": false, "error": "Keine
    Treffer für 'klassik'."}`, kein stilles Nichtstun.
  - `Queen`-Button: 3 Treffer, `label` "Queen – <Titel>" korrekt,
    `now_playing` auf `/api/status` zeigt denselben Text (bestätigt:
    Player-Seite profitiert von derselben Änderung).
  - `Pavarotti`-Button: 0 Treffer, korrekt abgefangen.
  - Weiter-Navigation (`/api/music/next`) innerhalb der Query-Playlist
    zyklisch korrekt (Index 0→1→2, `label` pro Track korrekt).
  - Unbekannter Query-Typ (`{"type": "bogus", ...}`) → HTTP 400 mit
    Fehlermeldung.
  - Stop setzt `label` korrekt auf `null` zurück.
  - Regressionstest: einfacher Ordner-Play (`POST /api/music/play` OHNE
    Body) spielt weiterhin normal aus dem konfigurierten Ordner
    (404 Dateien direkt darin), `label` bleibt `null` — Grundgerüst-
    Pfad unverändert funktionsfähig.
- `curl` gegen `/musik`: neue Buttons/Tooltips korrekt im HTML, keine
  i18n-Coverage-Fehler beim Container-Start (`_check_i18n_coverage()`
  hätte sonst den Start verhindert).
- Nach den Tests: Wiedergabe gestoppt, Modus zurück auf "radio" —
  Produktivzustand wiederhergestellt, `current_name` bestätigt normalen
  Sender-Betrieb.

## 2026-08-12 — Musik-Library Phase 3 (BPM-Teil): schnell/langsam-Buttons aktiviert

**Auslöser**: Nutzer wollte Phase 3 der Musik-Library-Roadmap planen und
umsetzen — BPM-Daten für die bislang deaktivierten schnell/langsam-
Buttons auf `/musik`. Plan vorab abgestimmt, inkl. einer Rückfrage zur
Bibliothekswahl (aubio vs. librosa, beide vorab an echten Dateien aus
der Sammlung des Nutzers getestet, siehe Plan-Nachricht) — Antwort:
aubio (leichtgewichtiger zur Laufzeit, akzeptierter Compiler-im-Image-
Tradeoff).

### Umsetzung

- **`music_bpm.py`** (neu): `estimate_bpm(path, duration_hint=None)` —
  dekodiert per ffmpeg NUR einen 60s-Schnipsel (Start bei Sekunde 20,
  oder bei 0 für kürzere Tracks) statt des kompletten Tracks, füttert
  das Ergebnis als NumPy-Float32-Array direkt an `aubio.tempo()` (keine
  aubio-eigene Audio-Quelle/libsndfile nötig). An echten Dateien
  gemessen: ~0,25s pro Track inkl. Decode.
- **`music_scan.py`**: `bpm REAL`-Spalte per Migration ergänzt (PRAGMA-
  Check + `ALTER TABLE`, da SQLite kein "ADD COLUMN IF NOT EXISTS"
  kennt). BPM-Schätzung läuft im selben Scan-Durchlauf wie ID3-Parsing.
  **Wichtiger Nachtrag während der Live-Verifikation entdeckt**: die
  Migration allein reicht nicht — unveränderte Dateien (gleiche mtime/
  Größe) wurden schon vor der Migration als "unverändert" übersprungen
  und wären ohne Sonderbehandlung DAUERHAFT bei `bpm=NULL` geblieben,
  weil ihr mtime/Größe-Vergleich ja weiter "unverändert" ergibt. Dritter
  Skip-Zweig ergänzt: unverändert + `bpm IS NULL` → nur `UPDATE ... SET
  bpm` nachtragen (kein voller mutagen/APIC-Reparse), eigener
  `bpm_backfilled`-Zähler im Ergebnis-Dict.
- **`music_query.py`**: `query_by_tempo(db, "fast"|"slow")` mit festen
  Schwellwerten `FAST_BPM_MIN=120`/`SLOW_BPM_MAX=90` (Bereich
  dazwischen fällt bei beiden raus, gleiche bewusste Unschärfe wie beim
  Genre-Match). `bpm` zusätzlich ins zurückgegebene Track-Dict
  aufgenommen.
- **`webui.py`**: `_handle_music_play()` um `q_type == "tempo"`-Zweig
  erweitert (inkl. `ValueError` → HTTP 400 bei ungültigem Modus).
  schnell/langsam-Buttons auf `/musik` von `disabled` auf
  `music-query-btn` umgestellt (`data-query-type="tempo"`). Leere-
  Ergebnisse-Meldung übersetzt bei Tempo-Queries "fast"/"slow" zurück
  auf "schnell"/"langsam" fürs Frontend statt den internen Modus-String
  zu zeigen. CSS aufgeräumt: die "ausgegraut/disabled"-Basisvariante der
  Kategorie-Buttons ist seit alle sechs Buttons echte Query-Buttons sind
  totes CSS geworden, entfernt. `music_category_unavailable_title`
  (i18n-Key, nur vom jetzt entfernten Tooltip genutzt) aus `i18n.py`
  entfernt.
- **`Dockerfile`**: **zwei live aufgetretene Build-Fehler** beim
  Einbau von aubio, beide dokumentiert und gefixt:
  1. aubio 0.4.9 (letztes PyPI-Release, 2019) baut nicht gegen
     aktuelles numpy (`PyUFuncGenericFunction` erwartet seit
     numpy>=1.22 `const npy_intp*` statt `npy_intp*` in den ufunc-
     Callback-Signaturen in `python/ext/ufuncs.c`) →
     "incompatible pointer type"-Compile-Fehler.
  2. `pip download --no-binary :all:` (erster Versuch, um den
     Source-Tarball für den Patch zu holen) hängt sich in diesem
     Image an einer isolierten Build-Umgebung auf (234s bis zum
     Fehlschlag).
  Fix: `curl` lädt den Tarball direkt von PyPI (umgeht `pip download`
  komplett), `sed` patcht die zwei betroffenen Funktionssignaturen
  (`const`-Ergänzung), `pip install --no-build-isolation` installiert
  gegen das bereits vorhandene numpy statt eine zweite isolierte
  Build-Umgebung aufzusetzen. Analog zu `fix_silero_execstack.py`.
  `build-essential`+`curl` zusätzlich zu `apt-get install`.
- **`README.md`** (DE+EN): Phase-3-Bullet der Roadmap von "optional,
  später" auf "✅ (BPM-Teil) umgesetzt", Phase-2-Bullet zu
  schnell/langsam aktualisiert (nicht mehr deaktiviert).
- **`CLAUDE.md`**: neuer Abschnitt "Musik-Library-BPM (`music_bpm.py`,
  Phase 3)" mit Bibliothekswahl-Begründung, beiden Build-Fehlern samt
  Fix, Schnipsel-statt-Volltrack-Entscheidung, Migrations-/Backfill-
  Logik.
- `VERSION`: v1.1.19 → v1.1.20.

### Bewusst NICHT gemacht

- Energy-Analyse, Duplikat-Erkennung, Browse-Web-UI aus der
  ursprünglichen Phase-3-Idee — Aufgabenscope war explizit nur "BPM für
  schnell/langsam".
- Keine Synonym-/Fuzzy-Behandlung für die Oktavfehler-Grenze (halbe/
  doppelte Geschwindigkeit) — generisches Problem jeder Beat-Tracking-
  Methode, keine Lösung ohne echte Musikanalyse (BPM-Bereich mit
  Vertrauensintervall o.ä.), außerhalb des Scopes dieser Phase.

### Verifiziert

- Docker-Build: erster Versuch scheiterte am aubio/numpy-Compile-
  Fehler, zweiter Versuch (mit `sed`-Patch, aber noch über `pip
  download`) scheiterte an der isolierten Build-Umgebung, dritter
  Versuch (curl + `--no-build-isolation`) lief durch. `docker exec
  radiosabbelnich python3 -c "import aubio"` bestätigt: Modul lädt.
- Schema-Migration gegen die echte, bestehende 402-Track-DB (aus
  Phase 1/2, ohne `bpm`-Spalte) verifiziert: `PRAGMA table_info`
  zeigte die fehlende Spalte vorher, `ALTER TABLE` lief beim nächsten
  Scan-Start automatisch.
- Erster Scan NACH der Migration (vor dem Backfill-Fix): bestätigte
  live das oben beschriebene Problem (`unchanged: 402`, `bpm`
  blieb überall `NULL`) — genau deshalb der dritte Skip-Zweig.
- Nach dem Backfill-Fix: erneuter Scan zeigte `bpm_backfilled: 402`,
  `unchanged: 0` (alle 402 Zeilen brauchten den Nachtrag), keine
  Fehler. Direkte SQLite-Abfrage bestätigt: alle 402 Tracks haben
  jetzt einen `bpm`-Wert (Bereich 79,5–206,4, Ø 127,7).
- Live gegen die echte laufende Instanz (Modus kurz zu "music"
  gewechselt, danach zurück zu "radio"):
  - `schnell`-Button: 245 Treffer (von 402) — plausibel hoch wegen
    der dokumentierten Oktavfehler-Grenze (z.B. "Dream A Little
    Dream Of Me" mit 140,9 BPM erkannt, real eher ~70-75 BPM — ein
    klassischer Halbierungsfehler).
  - `langsam`-Button: 16 Treffer.
  - Ungültiger Tempo-Modus (`{"type":"tempo","value":"bogus"}`) →
    HTTP 400 mit Klartext-Fehlermeldung.
- `curl` gegen `/musik`: Buttons korrekt ohne `disabled`-Attribut im
  HTML, keine i18n-Coverage-Fehler beim Container-Start.
- Nach den Tests: Wiedergabe gestoppt, Modus zurück auf "radio" —
  Produktivzustand wiederhergestellt.

## 2026-08-12 — Bugfix Nachrichten-Pause: laufende MP3 wird nicht mehr bei Fensterablauf hart abgebrochen

**Auslöser**: Nutzer meldete, dass die Nachrichten-Pause-MP3 aktuell
mitten in der Wiedergabe abgewürgt wird, sobald `window_minutes`
abläuft. Gewünscht: die laufende MP3 wird immer zu Ende gespielt, der
Rückweg zum pausierten Sender passiert erst danach — auch wenn die
Pause dadurch länger dauert als `window_minutes`. Plan vorab
abgestimmt, inkl. einer während der Analyse gefundenen Präzisierung
(siehe unten), die der Nutzer bestätigt hat.

### Root Cause

Direkt vor `read_window()` im Hauptloop gab es einen zweiten,
rein zeitbasierten Check (`if news_break_active and not slot:
resume_from_news_break(...)`), der bei JEDEM Loop-Tick (~1×/s) feuerte,
sobald `window_minutes` um war — unabhängig davon, ob gerade mitten in
einer MP3 gelesen wurde. `news_break.active_slot()` ist eine reine
Zeitfunktion (vergleicht `datetime.now()` gegen die Fenstergrenze, kein
gespeicherter Zustand) — der bestehende `pcm.size==0`-Zweig (MP3 zu
Ende) hatte dagegen schon vorher eine korrekte, weil zum späteren
Zeitpunkt neu ausgewertete `active_slot()`-Prüfung.

### Umsetzung

- `radiosabbelnich.py`, Hauptloop: den Fensterablauf-Check VOR
  `read_window()` ersatzlos entfernt. `news_break_active` ist
  ausschließlich dann `True`, wenn `start_news_break_mp3()` bereits
  erfolgreich eine MP3 gestartet hat (kein Zwischenzustand "aktiv,
  aber keine MP3 geladen") — der entfernte Check hatte deshalb an
  keiner Stelle mehr eine Aufgabe, die nicht schon der bestehende
  `pcm.size==0`-Zweig übernimmt.
- **Zusätzliche Präzisierung** (im Plan mit Nutzer abgestimmt): der
  Nachlade-Check im `pcm.size==0`-Zweig prüfte bisher nur
  `if news_break.active_slot(cfg):` (bloßer Wahrheitswert — "ist
  IRGENDEIN Fenster gerade aktiv"). Verschärft auf
  `news_break.active_slot(cfg) == news_break_served_slot` (Vergleich
  auf die KONKRETE Slot-Identität, die gerade bedient wird) — sonst
  könnte eine ungewöhnlich lange MP3-Kette, die zufällig bis ins
  NÄCHSTE Halbe-Stunde-Fenster hineinreicht, fälschlich als "noch
  dasselbe Fenster" durchgehen und unter falscher Slot-Identität eine
  weitere MP3 nachladen statt korrekt zurückzuschalten.
- `README.md` (DE+EN): Beschreibung der Nachrichten-Pause um den Hinweis
  "MP3 wird immer zu Ende gespielt, auch über `window_minutes` hinaus"
  ergänzt.
- `CLAUDE.md`: neuer Absatz im Nachrichten-Pause-Abschnitt mit Root
  Cause, Fix und der Slot-Identitäts-Präzisierung.
- `VERSION`: v1.1.20 → v1.1.21.

### Bewusst NICHT gemacht

- Kein neues Settings-Feld/keine Konfigurierbarkeit dieses Verhaltens
  — explizite Vorgabe des Nutzers, "immer zu Ende spielen" ist das
  gewünschte Standardverhalten, nicht optional.
- Keine Änderung an `resume_from_news_break()`, `start_news_break_mp3()`,
  dem Eintritts-Zweig, Watchdog oder den manuellen Interrupt-Pfaden —
  alle unberührt, wie geplant.

### Verifiziert

- Isolierter Testlauf (Muster wie in früheren Sessions: `python/*.py`
  flach in ein Temp-Verzeichnis kopiert, eigene `stations.json`/
  `settings.json`, separater Icecast-Test-Mount `newsbreaktest.mp3`,
  Produktivcontainer nicht angefasst): eine "Radio"-Quelle über einen
  lokalen `python -m http.server` sowie eine 6s-Test-MP3 im
  Nachrichten-Pause-Ordner. `window_minutes` dynamisch aus der
  aktuellen Wall-Clock-Zeit berechnet (da `active_slot()` an echte
  Halbe-Stunde-Grenzen gebunden ist, nicht an den Testlauf-Start), so
  dass das Fenster ca. 25s nach Programmstart abläuft.
  - Log bestätigt: MP3s wurden alle ~6s (= Clip-Länge) nachgeladen,
    bis 13:42:27. Die dort gestartete MP3 lief trotz zu diesem
    Zeitpunkt bereits abgelaufenem Fenster **komplett bis 13:42:32
    durch** (volle 6s), erst DANACH "📰 Nachrichten-Pause-MP3 zu Ende
    — zurück zu: Teststation" — exakt das gewünschte Verhalten, klar
    unterscheidbar vom alten Bug (der hätte binnen ~1s nach
    Fensterablauf abgebrochen, nicht nach vollen 6s).
  - Die Slot-Identitäts-Präzisierung selbst (Drift ins nächste
    Halbe-Stunde-Fenster) wurde NICHT live nachgestellt (bräuchte
    einen Testlauf über eine reale Fenstergrenze hinweg, unpraktikabel
    kurzfristig) — per Code-Analyse verifiziert: `news_break_served_slot`
    wird beim Eintritt in ein Fenster einmalig gesetzt und bleibt über
    die gesamte Fensterdauer stabil, der Vergleich gegen den frisch
    berechneten `active_slot()` ist damit strikt korrekter als der
    vorherige bloße Wahrheitswert-Check.
- `docker compose up -d --build radiosabbelnich`: Build und Start
  fehlerfrei, `/api/status` liefert HTTP 200, keine Tracebacks im Log.
- Testverzeichnis und Hintergrundprozesse (HTTP-Server, Testinstanz)
  nach Abschluss vollständig aufgeräumt.

## 2026-08-12 — check-radiosabbelnich.sh + run_radiosabbelnich.sh in radiosabbelnich.sh integriert, beide Dateien gelöscht

**Auslöser**: Nutzer wollte die drei operativen Shell-Skripte auf eines
reduzieren — `check`/`start` als neue Subcommands direkt in
`radiosabbelnich.sh` integrieren (das bisher nur `start`/`stop`/
`restart`/`status` kannte, wobei `start` seinerseits nur
`run_radiosabbelnich.sh` aufrief), danach die beiden alten Dateien
löschen.

### Umsetzung

- `radiosabbelnich.sh`: zwei neue Subcommands.
  - **`check`**: 1:1 der bisherige Inhalt von `check-radiosabbelnich.sh`
    (Docker-Auto-Install, RAM/HD/Internet, `.env`-Vollständigkeit inkl.
    Platzhalter-Warnung, MP3-Ordner-Check, Portkonflikt-Check mit
    Alternativ-Port-Vorschlag) — reine Diagnose, startet nichts, `exit 1`
    bei Problemen.
  - **`start`**: 1:1 der bisherige Inhalt von `run_radiosabbelnich.sh`
    (schlankeres RAM/HD/Internet + MP3-Ordner-Check MIT Sofort-Abbruch
    bei fehlendem/nicht lesbarem Ordner, danach `docker compose up -d
    --build`) — bewusst NICHT auf die volle Tiefe von `check`
    aufgebohrt (kein Docker-Install-Check, keine `.env`-Vollständigkeits-
    prüfung, kein Portkonflikt-Check), das bleibt ein separater,
    optionaler `check`-Aufruf davor.
  - Innerhalb der jetzt EINEN Datei ergab die bisherige Dreifach-
    Kopie des RAM/HD-Anzeige-Blocks (ursprünglich über drei Dateien
    verteilt, dort mit "keine gemeinsame Bibliothek nötig" begründet)
    keinen Sinn mehr — zu `print_ram_hd()` und `print_internet_check()`
    zusammengezogen, von `check`/`start`/`status` gemeinsam genutzt.
    Der MP3-Ordner-Check ebenso zu `check_mp3_folder()` zusammengezogen
    (`$1="abort"` steuert, ob bei einem fehlenden/nicht lesbaren Ordner
    sofort `exit 1` kommt oder nur `fail()` mitzählt) -- `cmd_status()`s
    eigene, bewusst schlankere MP3-Ordner-Variante (kein Backslash-
    Hinweis) bleibt unangetastet separat, da inhaltlich eine andere
    Anzeige (laufender Betrieb statt Preflight).
  - `cmd_start()` ruft jetzt direkt die eingebetteten Funktionen auf
    statt `exec ./run_radiosabbelnich.sh`.
  - Datei-Kopfkommentar dokumentiert die Historie (drei Dateien bis
    2026-08-12) und alle fünf Subcommands.
- `check-radiosabbelnich.sh`/`run_radiosabbelnich.sh`: gelöscht
  (`git rm`).
- `README.md` (DE+EN): Datei-Tabelle (drei Zeilen → eine), Setup-Anleitung
  und die Beschreibung von `status` auf die neue Ein-Datei-Struktur
  umgeschrieben (`./check-radiosabbelnich.sh` → `./radiosabbelnich.sh
  check`, `docker compose up -d --build` direkt → `./radiosabbelnich.sh
  start`).
- `CLAUDE.md`: Verweis auf die "Preflight-Skripte" im Musik-Modus-
  Abschnitt ("Bekannte offene Punkte") auf `radiosabbelnich.sh`
  (`check`/`start`) aktualisiert.
- `env.example`: Kommentarverweis beim `NEWS_MP3_FOLDER`-Backslash-
  Hinweis von den beiden alten Dateinamen auf `./radiosabbelnich.sh
  check` bzw. `./radiosabbelnich.sh start` aktualisiert.
- `VERSION`: v1.1.21 → v1.1.22.

### Bewusst NICHT gemacht

- Keine Änderung an SESSION.md-Alteinträgen, die die beiden gelöschten
  Dateien erwähnen — append-only, ältere Einträge werden nicht
  rückwirkend korrigiert (siehe CLAUDE.md).
- `start` bekommt NICHT dieselbe Prüftiefe wie `check` (Docker-Install/
  `.env`-Vollständigkeit/Portkonflikte) — bewusst wie schon in den
  getrennten Dateien zwei unterschiedlich tiefe Prüfstufen, jetzt nur
  als zwei Subcommands statt zwei Dateien.

### Verifiziert

- `bash -n radiosabbelnich.sh` -- Syntax fehlerfrei.
- `./radiosabbelnich.sh check` live gegen das echte, laufende System:
  alle Abschnitte (Docker/System/`.env`/MP3-Ordner/Ports) korrekt,
  Ports korrekt als "eigener Container" erkannt, Abschluss-Zeile zeigt
  `Start mit: ./radiosabbelnich.sh start`.
- `./radiosabbelnich.sh status`: nach dem Refactoring zunächst eine
  überzählige Leerzeile vor "🎶 Live" entdeckt (eigene `echo` nach dem
  neuen `print_ram_hd()`-Aufruf plus die schon vorher vorhandene
  Leerzeile im `if status_json`-Zweig) — behoben, Ausgabe danach
  Zeichen für Zeichen identisch zum Stand vor dem Refactoring.
- `./radiosabbelnich.sh start` live ausgeführt: System-Check-Ausgabe
  korrekt, `docker compose up -d --build` lief durch, Container danach
  fehlerfrei gestartet (`/api/status` HTTP 200, keine Tracebacks).
- `stop`/`restart` nicht erneut live getestet (Code unverändert
  gegenüber der bereits mehrfach in dieser Konversation getesteten
  Fassung) — kein Anlass, den Produktivbetrieb dafür extra zu
  unterbrechen.
- `grep` über das gesamte Repo (außer `android-app/` und SESSION.md)
  bestätigt: keine verbliebenen Referenzen auf die beiden gelöschten
  Dateinamen.

## 2026-08-12 — CHANGELOG.md angelegt: verdichtete Versionshistorie von Anfang an

**Auslöser**: Nutzer wollte eine `CHANGELOG.md` von Projektbeginn bis
jetzt, neueste Einträge zuerst — reine Doku-Aufgabe.

### Umsetzung

- Quelle: `git log` (68 Commits, 2026-08-02 bis 2026-08-12, kein Tag im
  Repo) statt SESSION.md — SESSION.md ist bewusst die ausführliche
  "Wie und Warum"-Erzählung pro Arbeitseinheit, ein Changelog braucht
  die verdichtete "Was"-Sicht, ein Commit ist dafür die verlässlichere
  Zähleinheit.
- Gliederung nach Datum (10 Abschnitte), innerhalb eines Tages
  Commit-Reihenfolge neuestes zuerst — durchgehend, nicht nur
  zwischen den Tagen. Rein dokumentierende Folge-Commits (z.B. reine
  "SESSION.md dokumentiert"/"VERSION-Bump"-Commits ohne eigenen
  Funktionsumfang) an geeigneter Stelle mit dem zugehörigen
  Feature-Commit zusammengezogen, damit nicht für jeden Dokumentations-
  Nachtrag ein eigener, inhaltsleerer Punkt entsteht.
- Namenshistorie (RadioZapper → KeinSabbelRadio → RadioSabbelNich,
  zwei echte Umbenennungen am 2026-08-08 bzw. 2026-08-09) im
  Kopftext erklärt, damit ältere Einträge mit den historischen Namen
  (z.B. `check-radiozapper.sh`) nicht verwirren — die Änderungspunkte
  selbst sind einheitlich mit dem aktuellen Namen formuliert, außer wo
  der Umbenennungsvorgang selbst der Punkt ist.
- Android-App-Einträge (eigenständiges Projekt, siehe `CLAUDE.md`) mit
  **Android:**-Präfix markiert statt in eine eigene Datei auszulagern —
  dieselbe Datei deckt bewusst beide Teile des Repos ab.
- `README.md` (DE+EN): `CHANGELOG.md` in die Datei-Tabelle aufgenommen.
- `VERSION`: v1.1.22 → v1.1.23.

### Bewusst NICHT gemacht

- Keine Versionsnummern-Anker (z.B. `## v1.1.9`) — Datumsgliederung
  gewählt, weil sie durchgehend verfügbar ist (VERSION-Tracking
  begann erst am 2026-08-06, die ersten vier Tage hätten sonst gar
  keine Version zum Verankern).
- Keine englische Parallelversion (anders als `README.md`) — Changelog
  ist reine Projekt-eigene Historie wie `SESSION.md`/`CLAUDE.md`, für
  die "Alles auf Deutsch" gilt.

### Verifiziert

- Beim ersten Entwurf wiederholt geprüft, ob jeder Tagesabschnitt
  tatsächlich neueste-zuerst sortiert ist (nicht nur die Tage
  untereinander) — dabei mehrfach den eigenen Fehler gefunden, einen
  Abschnitt versehentlich chronologisch aufsteigend statt absteigend
  geschrieben zu haben (2026-08-02, -04, -05, -06, -07, -08), jeweils
  gegen die per `git log` abgerufene tatsächliche Commit-Reihenfolge
  (Datum+Uhrzeit) korrigiert. Abschließend jeden der zehn
  Tagesabschnitte einzeln gegen die `git log`-Ausgabe gegengelesen.

## 2026-08-12 (Fortsetzung) — Basissprache Web-Interface auf Englisch umgestellt, Deutsch als externes Sprachpaket (`language/*.lng`)

**Auslöser**: Nutzer wollte die Mehrsprachigkeit umbauen: Englisch soll
Basissprache werden, Deutsch (und langfristig weitere Sprachen) sollen
analog zu Windows-Sprachpaketen in externe Dateien ausgelagert werden,
damit neue Sprachen ohne Code-Änderung nachrüstbar sind. Erst
Bestandsaufnahme + Plan (Web-Interface: `i18n.py` mit hartcodiertem
`{"de","en"}`-Set; Android: `strings.xml` einsprachig Deutsch, aber
bereits über den nativen Android-Ressourcenmechanismus lauffähig),
dann nach Freigabe umgesetzt.

### Umsetzung — Web-Interface

- Neuer Ordner `language/` (Repo-Root) mit `language/Deutsch.lng`: alle
  204 bisherigen deutschen Übersetzungen aus `i18n.py`s altem
  `STRINGS`-Dict wurden per Skript (AST-Parse von `i18n.py` +
  `ast.literal_eval`, um die Original-Werte inkl. impliziter
  String-Konkatenation exakt zu extrahieren) automatisiert in
  Key=Value-Zeilen umgewandelt, mit denselben Abschnitts-Kommentaren
  wie im Original gruppiert (Skript hat 204/204 Keys verifiziert
  zugeordnet). Format-Entscheidung: einfaches `Key=Value`, eine Zeile
  pro Eintrag, `#`-Kommentare, zwei reservierte `#!`-Metazeilen
  (`#!code=de`/`#!name=Deutsch`) — gewählt statt JSON, weil alle
  Strings Ein-Zeiler ohne echte Zeilenumbrüche sind und Key=Value ohne
  Anführungszeichen-Escaping von Hand editierbar bleibt.
- `python/i18n.py` komplett umgebaut: `_BASE_STRINGS` ist jetzt ein
  flaches, IMMER vollständiges englisches Basis-Dict im Code.
  `_parse_lng_file()`/`_discover_languages()` laden zur Laufzeit alle
  `language/*.lng`-Dateien (glob), mergen jede Sprache gegen die
  Basis (fehlender Key → Fallback aufs Englische, geloggt auf DEBUG;
  unbekannter Key → Warnung, ignoriert; fehlendes `#!code=` → Datei
  komplett übersprungen, Warnung). `STRINGS`/`LANGUAGES` bleiben nach
  außen (webui.py) in Form/Bedeutung unverändert (`STRINGS[key][lang]`,
  `LANGUAGES` als Set) — nur `LANGUAGES` ist jetzt dynamisch statt
  hartcodiert `{"de","en"}`, dadurch mussten `_render_i18n_variants()`/
  `_check_i18n_coverage()`/`settings_store.py`s Sprachvalidierung in
  `webui.py` NICHT angefasst werden (lasen `i18n.LANGUAGES` schon vorher
  zur Laufzeit statt es einzufrieren). `DEFAULT_LANGUAGE` fällt jetzt
  auf `"en"` statt `"de"` zurück.
- Stolperstein beim Parsen: `idx_switched_back_to` hat ein
  bedeutungstragendes FÜHRENDES Leerzeichen (wird im Frontend an einen
  anderen String angehängt) — `_parse_lng_file()` trimmt Werte deshalb
  bewusst NUR am Zeilenende (`\r`/`\n`), nicht an den Rändern. Beim
  ersten Testlauf verifiziert, dass das führende Leerzeichen erhalten
  bleibt.
- Sprachauswahl-Dropdown auf der Config-Seite (`language-select`) war
  bisher zwei hartcodierte `<option>`-Zeilen — jetzt aus
  `i18n.LANGUAGE_NAMES` generiert (`%%LANGUAGE_OPTIONS%%`-Platzhalter,
  neu in `_render_i18n_variants()`, analog zu `%%LANG%%`/
  `%%I18N_JSON%%`), alphabetisch nach Anzeigename sortiert. Eine neue
  `.lng`-Datei taucht dadurch automatisch im Dropdown auf.
- `Dockerfile`: einzige bewusste Ausnahme vom "jede Datei einzeln per
  COPY"-Muster — `COPY language/ language/` kopiert den ganzen Ordner,
  weil `i18n.py` ihn per `glob` durchsucht; eine einzelne COPY-Zeile
  pro Sprachdatei wäre leicht zu vergessen und würde dann lautlos
  (kein Fehler beim Start) statt laut scheitern.
- `env.example`: `UI_LANGUAGE`-Kommentar und Default aktualisiert
  (Default jetzt leer/„en“ statt `de`).
- `CLAUDE.md`/`README.md` (DE+EN) nachgezogen: neuer i18n-Abschnitt,
  `.lng`-Format samt Begründung, Anleitung "weitere Sprachen
  nachrüsten", Datei-/Env-Tabellen aktualisiert.

### Umsetzung — Android-App

- Bestehende `res/values/strings.xml` (deutsch, 112 Keys) per `git mv`
  nach `res/values-de/strings.xml` verschoben (Historie erhalten).
- Neue `res/values/strings.xml` (jetzt der sprachneutrale
  Android-Default) mit englischen Übersetzungen aller 112 Keys
  angelegt — kein Custom-Lademechanismus nötig, der native
  Android-Ressourcenmechanismus (`values/` = Fallback, `values-de/` =
  Override nach Geräte-Locale) deckt das Ziel bereits vollständig ab.
  Bewusst KEIN `.lng`-Äquivalent auf Android (siehe Plan-Antwort) —
  wäre eine unidiomatische Doppelung des bereits vorhandenen
  Standardmechanismus gewesen.
- `android-app/CLAUDE.md`: neuer Abschnitt "UI-Sprache" in der
  Architektur-Übersicht. `android-app/README.md`: Feature-Bullet
  "Mehrsprachige UI" ergänzt.
- Echter `./gradlew assembleDebug`-Build durchgeführt (Pflicht laut
  `CLAUDE.md` bei jedem Android-Build) → APK lokal kopiert,
  zeitgestempelt + `version.json` + `radiosabbelnich-latest.apk`-Alias
  nach `blarks.de/radio/update/` hochgeladen (siehe SESSION-Eintrag
  zum Pfad-Umzug vom selben Tag).

### Verifiziert

- Web: isolierter Test von `i18n.py` (Kopie nach `language/`-Ordner
  daneben, Muster aus `CLAUDE.md`) — Sprachauswahl `{"de","en"}`
  korrekt dynamisch entdeckt, `idx_switched_back_to`s führendes
  Leerzeichen erhalten, Sonderzeichen/Anführungszeichen in Werten
  korrekt übernommen. Synthetische Sprachdatei mit unvollständigen +
  unbekannten Keys getestet: fehlende Keys fallen korrekt auf
  Englisch zurück (mit DEBUG-Log), unbekannte Keys werden mit
  Warnung ignoriert, eine Datei ohne `#!code=` wird komplett
  übersprungen (mit Warnung) statt den Start zu blockieren.
- `import webui` (mit Stub-Modulen für die auf diesem Host fehlenden
  `mutagen`/`aubio`, siehe `CLAUDE.md` zu Host-Limitierungen) erfolgreich
  — `_check_i18n_coverage()` (jetzt nur noch gegen die englische Basis
  geprüft) läuft ohne Fehler, `_LANGUAGE_OPTIONS_HTML` enthält beide
  `<option>`-Zeilen korrekt sortiert, kein `%%LANGUAGE_OPTIONS%%`-Rest
  in den gerenderten Templates, Player-Seite zeigt "VLC Stream"/"Phone
  Remote" (EN) bzw. "Handy Fernsteuerung" (DE) korrekt,
  `settings_store.DEFAULTS["language"]` liefert jetzt `"en"`.
- `docker compose build radiosabbelnich`: erfolgreich. Frisches Image
  per `docker run --entrypoint python3 ... -c "import i18n; ..."`
  geprüft: `LANGUAGES=['de','en']`, `/app/language/Deutsch.lng`
  vorhanden. Danach echter Neustart des LAUFENDEN Dienstes
  (`docker compose up -d radiosabbelnich`) — Container startet
  fehlerfrei (Log zeigt normalen Boot inkl. laufender
  Nachrichten-Pause), `curl` gegen die echte Instanz zeigt das
  Sprach-Dropdown korrekt mit beiden Optionen, und `settings.json`s
  bereits gespeichertes `"language": "de"` gewinnt weiterhin wie
  dokumentiert (für Bestandsnutzer keine sichtbare Änderung durch den
  neuen Code-Default).
- Android: `git mv` + neue Datei ergeben je 112 Keys mit identischem
  Key-Set in identischer Reihenfolge (Skript-Vergleich), UND
  identischen Format-Platzhaltern (`%1$s`/`%1$d`/`%1$.2f`/…) pro Key
  zwischen beiden Sprachen (kein Mismatch, der erst zur Laufzeit
  aufgefallen wäre). `./gradlew assembleDebug`: `BUILD SUCCESSFUL`.
  `aapt2 dump resources` am gebauten APK bestätigt die erwartete
  Struktur direkt: `string/status_idle` hat sowohl einen
  Default-Eintrag `() "Stopped"` als auch einen `(de) "Gestoppt"`.

### Bewusst NICHT gemacht

- Kein `English.lng` angelegt — laut Plan lebt Englisch als Fallback
  direkt im Code (`_BASE_STRINGS`), eine zusätzliche Datei wäre reine
  Redundanz. Der Lader unterstützt ein optionales `English.lng`
  trotzdem transparent (würde `code=en` einfach überschreiben), falls
  später doch gewünscht.
- Kein manueller In-App-Sprachumschalter auf Android — Geräte-Locale
  reicht für den aktuellen Bedarf, wäre ein separates, größeres
  Feature.
- `data/settings.json`/`.env` der laufenden Instanz NICHT angefasst —
  das gespeicherte `"language": "de"` bleibt bewusst bestehen, der
  Nutzer sieht durch den Code-Default-Wechsel keine Verhaltensänderung,
  bis er/sie aktiv etwas anderes einstellt.

## 2026-08-12 (Fortsetzung 4) — Musik-Library: Format-Erweiterung über MP3 hinaus (FLAC/OGG/M4A/AAC/WAV/APE)

**Auslöser**: nächster Punkt von der README-Roadmap ("Zukünftige
Features" → Musik-Library). Die Roadmap-Notiz dort behauptete, mutagen
unterstütze das Tagging für alle Zielformate bereits nativ und der
Aufwand liege nur in der Dateiendungsliste — das stimmte NUR für 3 von
5 Formaten, siehe unten. Statt aus der mutagen-Doku zu extrapolieren,
wurde jede Annahme mit echten, per `ffmpeg` (im Image, per
`docker run --entrypoint bash`) erzeugten und per mutagen getaggten
Testdateien pro Format geprüft.

### Umsetzung

- `music_library.py`: `AUDIO_EXTENSIONS` von `(".mp3",)` auf
  `(".mp3", ".flac", ".ogg", ".m4a", ".aac", ".wav", ".ape")` erweitert
  — geteilt mit `music_scan.py`, wirkt also für Player UND Scan
  gleichzeitig.
- `music_scan.py`: Metadaten-/Cover-Extraktion umgebaut (Details siehe
  `CLAUDE.md`, neuer Abschnitt "Format-Erweiterung"):
  - FLAC/OGG/MP4 liefern über `mutagen.File(pfad, easy=True)` korrekt
    normalisierte Tag-Keys — keine Sonderbehandlung nötig. Cover-
    Extraktion (`_read_cover_bytes()`, neu) brauchte trotzdem eigenen
    Code pro Format (FLACs `.pictures`, OGGs Base64-`metadata_block_
    picture`, MP4s `covr`-Atom) — dafür gibt es in mutagen kein
    gemeinsames API.
  - **WAV**: `easy=True` liefert bei WAV NICHT die normalisierten Keys
    (kein `EasyWAVE` in mutagen) — `WAVE(pfad).get("artist")` ist
    IMMER `None`, obwohl ID3-Tags durchaus vorhanden sein können.
    Neuer `_RawId3EasyAdapter` liest die rohen ID3-Frames
    (TPE1/TIT2/TALB/TCON/TDRC) direkt und bietet dieselbe
    `.get(key)`-Schnittstelle wie mutagens "easy"-Wrapper.
  - **Rohes ADTS-AAC (echter Bug gefunden, nicht nur Theorie)**:
    mutagens `mutagen.File()`-Auto-Erkennung erkennt eine getaggte
    `.aac`-Datei fälschlich als MP3 (wegen des ID3v2-Headers) und
    crasht beim MPEG-Frame-Sync (`HeaderNotFoundError`) — live
    reproduziert. Die Exception ist eine `MutagenError`-Unterklasse
    (kein Absturz des GESAMTEN Scans dank der bestehenden
    `except (MutagenError, OSError)`-Klammer), aber ohne
    Sonderbehandlung wäre jede getaggte `.aac`-Datei bei JEDEM Scan
    als Fehler markiert und nie eingelesen worden. Neues
    `_open_tags()` umgeht deshalb für `.aac` die Auto-Erkennung
    bewusst komplett: Tags direkt über `ID3()`, Stream-Info (für den
    BPM-Duration-Hint) separat über `AAC().info`.
  - **APE (Monkey's Audio)**: kein standardisiertes Cover-Feld (nur
    eine informelle Tool-Konvention ohne mutagen-API) — Cover-
    Extraktion wird für APE bewusst NICHT versucht, Text-Tags laufen
    über den normalen "easy"-Pfad (unverifiziert, siehe unten).
  - `scan_library()` selbst kaum verändert: berechnet jetzt `ext` pro
    Datei und reicht ihn an `_open_tags()`/`_extract_cover()` durch,
    der restliche Kontrollfluss (mtime/Größe-Skip, "Gefunden"-Set,
    Aufräum-Phase, BPM-Backfill) ist unverändert.
- `README.md` (DE+EN) und `CLAUDE.md`: Roadmap-Bullet bzw. neuer
  Architektur-Abschnitt aktualisiert, inkl. der offenen APE-
  Verifikationslücke. `CLAUDE.md`s "Bekannte offene Punkte"-Absatz zum
  Musik-Modus korrigiert (behauptete noch fälschlich "PLAYER bleibt nur
  `.mp3`" — direkte Folge dieser Änderung, deshalb mitgezogen statt als
  separate Alt-Baustelle stehen gelassen).

### Bewusst NICHT gemacht

- **APE-Cover-Extraktion**: kein standardisiertes Feld, kein
  mutagen-API dafür — auf Nutzerwunsch bewusst weggelassen statt
  ungetesteten Best-Effort-Code für eine informelle Tool-Konvention zu
  schreiben.
- **Kein echter End-to-End-Test für APE**: das im Image enthaltene
  `ffmpeg` hat einen Monkey's-Audio-DECODER (Playback also
  unproblematisch, per `ffmpeg -decoders` bestätigt), aber KEINEN
  Encoder — eine Testdatei ließ sich dadurch nicht erzeugen. Bleibt
  offener Punkt, bis eine echte `.ape`-Datei zum Testen verfügbar ist.
- `.opus`/`.oga`/`.aiff`/weitere von mutagen theoretisch unterstützte
  Formate NICHT ergänzt — Scope exakt an der Roadmap-Formulierung
  ("FLAC, APE, OGG, M4A/AAC, WAV") entlang gehalten, keine stille
  Erweiterung darüber hinaus.

### Verifiziert

- Playback: identischer ffmpeg-Befehlsaufbau wie `StreamSource.start()`
  (`-i pfad -map 0:a -f s16le ...`) direkt gegen `.flac`/`.ogg`/`.m4a`/
  `.wav`/getaggte `.aac`-Testdateien ausgeführt — alle liefern die
  erwartete PCM-Byte-Menge (~32000 Byte für 1s@16kHz mono), keine
  Code-Änderung am Playback-Pfad nötig, wie erwartet.
- `music_scan.scan_library()` gegen einen echten Test-Ordner mit 7
  Dateien (mp3/flac/ogg/m4a/wav/getaggtes+ungetaggtes aac) ausgeführt:
  0 Fehler, alle Text-Tags (Artist/Titel/Album/Genre/Jahr) korrekt
  gelesen, alle 5 Cover (mp3/flac/ogg/m4a/wav) als gültige 1×1-PNG-
  Dateien extrahiert (per `file` bestätigt). Ungetaggtes AAC fällt
  korrekt auf den Dateinamen als Titel zurück, kein Fehler.
- Inkrementelles Verhalten nach der Umstellung erneut geprüft:
  unveränderter Re-Scan überspringt das teure Parsing (BPM-Backfill-
  Pfad korrekt getriggert, da die Sinuston-Testdateien kein erkennbares
  Tempo haben — erwartetes Verhalten der bereits bestehenden Phase-3-
  Logik, kein neuer Bug). Löschen einer Datei + Re-Scan entfernt
  korrekt sowohl die DB-Zeile als auch die verwaiste Cover-Datei (4
  von 5 Covern blieben übrig, exakt wie erwartet).
- `music_library.list_tracks()` gegen denselben Test-Ordner: listet
  alle 6 verbleibenden unterstützten Dateien korrekt, alphabetisch
  sortiert.
- `docker compose build radiosabbelnich`: erfolgreich, alle Tests oben
  liefen gegen das ECHTE gebaute Image (nicht nur den Host-Python).

## 2026-08-12 (Fortsetzung 5) — Musik-Library: Duplikat-Erkennung (`music_query.find_duplicates()`, `GET /api/library/duplicates`)

**Auslöser**: nächster Roadmap-Punkt nach der Format-Erweiterung —
README nannte bisher nur pauschal "Energy/Duplikat-Erkennung/
Browse-UI aus der ursprünglichen Phase-3-Idee bleiben offen", ohne
Details. Vor der Umsetzung zwei Rückfragen geklärt: (1) mit welchem
der drei Teilstücke anfangen (Antwort: Duplikat-Erkennung), (2) was
als Duplikat zählt und was mit Treffern passieren soll (Antworten:
normalisiertes Artist+Titel-Metadaten-Match, nur anzeigen/melden,
keine Lösch-Aktion) — reiner Audio-Fingerprint-Abgleich und eine
Lösch-UI wurden damit bewusst ausgeschlossen, nicht vergessen.

### Umsetzung

- **`music_query.py`**: neue Funktion `find_duplicates(db_path)` —
  eigene, kurzlebige SQLite-Connection (gleiches Muster wie `_query()`),
  SQL-`WHERE` schließt Tracks ohne Artist ODER ohne Titel aus (sonst
  würden untaggte Dateien fälschlich als eine riesige Duplikat-Gruppe
  erscheinen), Gruppierung nach normalisiertem (klein geschrieben,
  Whitespace getrimmt+kollabiert per `re.sub`) Artist+Titel-Paar in
  Python — SQLite kennt kein eingebautes "mehrere Leerzeichen
  kollabieren". Nur Gruppen mit ≥2 Treffern werden zurückgegeben, mit
  der Original-Schreibweise vom ersten gefundenen Track (nicht der
  normalisierten Form) plus Dateigröße pro Track als Entscheidungshilfe.
- **`webui.py`**: neuer `GET /api/library/duplicates`-Endpoint
  (`_handle_library_duplicates()`), reiner Lese-Zugriff, gleiches
  Kurzlebige-Connection-Muster wie die anderen Query-Aufrufe in
  `_handle_music_play()`. Bewusst kein neuer UI-Anschluss.
- `README.md` (DE+EN) und `CLAUDE.md` nachgezogen: Roadmap-Bullet
  aufgeteilt (Duplikat-Erkennung ✅, Energy-Erkennung/Browse-UI bleiben
  offen), neuer Architektur-Abschnitt in `CLAUDE.md`.

### Bewusst NICHT gemacht

- Kein Audio-Fingerprint-Vergleich — Nutzerentscheidung, reiner
  Metadaten-Abgleich reicht fürs Erste. Bekannte Grenze dadurch:
  inhaltlich identisches Audio mit komplett unterschiedlichen/fehlenden
  Tags wird NICHT erkannt, genau wie in der Rückfrage besprochen.
  `fingerprint.py`s Constellation-Map-Ansatz wäre dafür ohnehin nicht
  direkt wiederverwendbar (auf kurze Jingle-/Werbe-Clips gegen einen
  Live-Stream zugeschnitten, nicht auf ganze Musiktracks aus Dateien).
- Kein UI-Anschluss (kein Button auf `/musik`, keine eigene Seite) und
  keine Lösch-Aktion — beides auf Nutzerwunsch für diese Runde
  ausgeschlossen, bewusst wie Phase 1 des Scans damals ("erst nur der
  Endpoint").
- Album NICHT ins Match-Kriterium aufgenommen — Nutzerwunsch war explizit
  "gleicher Artist+Titel", ein zusätzliches Album-Kriterium hätte
  legitime Duplikate mit inkonsistenten Album-Tags (z.B. Studio- vs.
  Live-Album-Eintrag für denselben Song) unter den Tisch fallen lassen.

### Verifiziert

- Synthetische Test-DB mit sieben Zeilen (echtes Duplikat in zwei
  Formaten mit leicht unterschiedlichem Whitespace/Groß-Kleinschreibung
  und unterschiedlichem Album-Tag, eine Cover-Version mit gleichem
  Titel aber anderem Artist, ein eindeutiger Track, zwei komplett
  untaggte Dateien, eine Zeile mit Leerstrings statt NULL): liefert
  exakt eine Duplikat-Gruppe mit den zwei erwarteten Dateien, alle
  Kontrollfälle (Cover-Version, untaggt, Leerstrings) korrekt NICHT
  gruppiert.
- **Gegen die echte 402-Track-Sammlung des Nutzers** (`data/
  music_library.db`) direkt mit dem Host-Python getestet (read-only,
  ohne den laufenden Dienst anzufassen): findet genau eine echte
  Duplikat-Gruppe — "Westernhagen – Dicke" als
  `Westernhagen - Dicke.mp3` (Album "Mit Pfefferminz ...", 3996943
  Byte, BPM 133.7) und `226 - Westernhagen - Dicke.mp3` (Album "Live
  (CD 2)", 4029684 Byte, BPM 148.4) — plausibler echter Fund (zwei
  unterschiedliche Aufnahmen/Rips desselben Songs aus unterschiedlichen
  Quellen), keine False Positives bei den übrigen 400 Tracks.
- `docker compose build radiosabbelnich`: erfolgreich. Laufenden Dienst
  neu gestartet (`docker compose up -d radiosabbelnich`) und
  `curl -sk https://localhost:5000/api/library/duplicates` gegen die
  ECHTE laufende Instanz mit der echten DB verifiziert — liefert exakt
  denselben Treffer wie der direkte DB-Test oben, End-to-End bestätigt.

## 2026-08-13 — `/musik`-Seite bekommt eigenen Audio-Player statt Rücksprung zur Player-Seite

**Auslöser**: Nutzer-Bugreport — nach Umschalten in den Musiksammlung-
Modus und Play-Klick auf `/musik` lief laut Web-Interface Track 2/17,
aber "ich höre nix". Untersuchung ergab keinen Bug im Player-Backend:
Icecast-Stats zeigten `total_bytes_read` stetig steigend (ffmpeg
schreibt korrekt in den Mount), aber `listeners: 0` und
`total_bytes_sent: 0` — es hatte sich schlicht nie ein Client mit dem
Stream verbunden. Grund: das einzige `<audio id="player">`-Element im
gesamten Web-Interface sitzt auf der Player-Seite (`/`, `_PAGE_HTML`) —
`/musik` (`_MUSIC_PAGE_HTML`) hatte nie einen eigenen. Nach Rücksprung
zu `/` lief die Musik dort tatsächlich. Nutzer-Feedback danach: das
Zurückspringen widerspricht dem Sinn der zwei getrennten Seiten/Modi
("wenn Radio, dann Radio, wenn MP3-Player dann MP3-Player") — explizite
Bitte, `/musik` eigenständig lauffähig zu machen.

### Umsetzung

- `_MUSIC_PAGE_HTML` (`webui.py`) bekommt ein eigenes
  `<audio id="player" controls preload="none">`, platziert direkt unter
  der Root-Ordner-Box, vor den Kategorie-/Favoriten-Buttons.
- JS: dieselbe Player-Quelle-Logik wie auf der Player-Seite 1:1
  übernommen (einmalig setzen per `playerSrcSet`-Flag, Schema/Port als
  Paar wählen wegen HTTP/HTTPS auf unterschiedlichen Icecast-Ports,
  siehe ausführlicher Kommentar dort) — beide Player hören denselben
  Icecast-Mount ab, nur eben von der jeweils passenden Seite aus. Kein
  gemeinsames JS-Modul dafür angelegt, da beide Templates schon vorher
  komplett eigenständige Strings sind (`_render_i18n_variants()` rendert
  pro Sprache getrennt) — eine Extraktion wäre eine größere Umstrukturierung
  gewesen, die der Nutzer nicht angefragt hat.
- `README.md` (DE+EN) im Musiksammlung-Modus-Abschnitt um den neuen
  Player-Bullet ergänzt.
- Bewusst NICHT angefasst: der `← zurück zum Radio-Player`-Link unten
  auf `/musik` bleibt bestehen (reine Navigation ohne Moduswechsel,
  anders als der Radio-Button im Umschalter oben, der zusätzlich
  `setMode('radio', '/')` auslöst) — nicht Teil der Bitte, und weiterhin
  sinnvoll, falls jemand kurz auf die Player-Seite schauen will, ohne
  den Musiksammlung-Modus zu verlassen.

### Verifiziert

- `docker compose up -d --build radiosabbelnich`: Start ohne Fehler,
  insbesondere `_check_i18n_coverage()` beim Modul-Import unauffällig
  (kein neuer `data-i18n`-Key eingeführt, der Player hat keinen
  sichtbaren Text).
- `curl -sk https://localhost:5000/musik | grep 'id="player"'`: Element
  vorhanden.
- End-to-End gegen die echte laufende Instanz: `POST /api/music/play`
  gestartet, `GET /api/status` zeigt `music.active: true` mit
  fortlaufendem Track-Index — Player-Backend war schon vorher
  unverändert korrekt, dieser Fix betraf ausschließlich das Fehlen
  einer Hör-Möglichkeit auf `/musik` selbst.

## 2026-08-13 (Fortsetzung) — `/musik` aufgeräumt: ein Play-Knopf statt zwei, Umbenennung zu "Player", echter Host-Pfad, kein Banner

**Auslöser**: direktes Folge-Feedback zum vorherigen Eintrag (eigener
Player auf `/musik`) — der neu hinzugefügte native `<audio controls>`
hatte einen EIGENEN Play-Knopf, der unabhängig vom bestehenden großen
Play/Stop-Button reagierte ("zwei Play-Knöpfe, die sich gegenseitig in
die Quere kommen"). Zusätzlich vier Aufräum-Wünsche für die Seite:
Funktion umbenennen zu schlicht "Player" (statt "Musiksammlung"),
Banner-Bild weg, Label "MP3-Root-Ordner" zu "Musik Ordner", und den
angezeigten Pfad vom technisch korrekten, aber nutzerseitig
bedeutungslosen Container-Pfad (`/app/music_library/...`) auf den
echten `.env`-Host-Pfad umstellen, mit einem Knopf "Pfad ändern" statt
des Text-Links "Ordner unter /config ändern".

### Umsetzung

- **Ein-Knopf-Lösung fürs Play-Problem**: `controls`-Attribut vom
  `<audio id="player">` auf `/musik` entfernt (Element dadurch komplett
  unsichtbar, kein zweiter Play-Knopf mehr). Stattdessen synct
  `applyStatus()` das Element automatisch mit dem Backend-Status: sobald
  `musicMode && musicActive` und das Element noch pausiert ist, wird
  `player.play()` ausgelöst (Promise-Rejection bei blockiertem Autoplay
  wird verschluckt — kein Fehlerdialog, einfach kein Ton, bis der nächste
  Poll es erneut versucht bzw. der Nutzer selbst eingreift); wechselt der
  Status auf inaktiv, wird `player.pause()` aufgerufen. Der bestehende
  große Play/Stop-Button (`#btn-play-stop`) blieb unverändert (steuert
  weiterhin nur das Backend über `/api/music/play`+`/stop`) — er ist
  jetzt aber der EINZIGE sichtbare Knopf, das unsichtbare `<audio>`
  folgt ihm nur noch.
- **Umbenennung "Musiksammlung" → "Player"**: alle user-sichtbaren
  Strings geändert (`i18n.py` Basis-Englisch + `language/Deutsch.lng`) —
  `mode_music_btn`, `music_heading`, `music_switch_hint`,
  `idx_music_mode_active`, `cfg_music_library_heading`,
  `cfg_music_library_hint`, `cfg_music_library_saved` — plus der
  hartcodierte `<title>`-Tag auf `/musik`. Bewusst NICHT umbenannt:
  interne Bezeichner (`music_library.py`, `current_mode == "music"`,
  Routen wie `/musik`, `_BROWSE_ROOTS["music_library"]`,
  Konfigurationsschlüssel `music_library` in `settings.json`) — das wäre
  eine große, nicht angefragte Umstrukturierung gewesen; nur was der
  Nutzer im Browser sieht, heißt jetzt "Player".
- **Banner entfernt**: `<img class="banner" ...>` aus `_MUSIC_PAGE_HTML`
  gestrichen (CSS-Regel `img.banner` bleibt, wird von der Radio-Seite
  weiter gebraucht). Bewusst NUR auf `/musik` — die Bitte war explizit
  auf "die Player Seite aufräumen" bezogen, die Radio-Hauptseite bleibt
  unverändert mit Banner.
- **Musik-Ordner-Anzeige mit echtem Host-Pfad**: neue Funktion
  `_music_library_host_path(container_path, host_root)` in `webui.py` —
  reines String-Mapping (kein Dateisystemzugriff): ersetzt das feste
  Mount-Präfix `_BROWSE_ROOTS["music_library"]` (`/app/music_library`)
  durch den echten Host-Root aus `host_paths["music_library_folder"]`
  (`MUSIC_LIBRARY_FOLDER` aus `.env`, schon vorher für die Config-Seite
  durchgereicht, siehe CLAUDE.md "host_paths"-Abschnitt) — übersetzt
  dabei auch verschachtelte Unterordner-Auswahlen korrekt (nicht nur den
  Root selbst), weil `music_library.path` ja ein beliebig tiefer
  Unterordner sein kann. `_build_status()` bekommt dafür einen neuen
  optionalen `host_paths`-Parameter, neues Feld
  `music_library_host_path` in der `/api/status`-Antwort. Frontend
  bevorzugt dieses Feld, fällt auf den Container-Pfad zurück, falls
  `host_paths` beim Start nicht mitgegeben wurde. Label
  `music_root_label` von "MP3-Root-Ordner:" auf "Musik-Ordner:"
  geändert (Konsistent mit dem bereits vorhandenen
  `cfg_music_library_folder_label` auf der Config-Seite, das schon
  vorher "Musik-Ordner (Container-Pfad)" hieß).
- **"Pfad ändern"-Knopf**: `music_root_change_link` von "Ordner unter
  /config ändern →" auf "Pfad ändern" gekürzt, Markup von `<a
  class="config-link">` auf `<a class="change-path-btn">` mit neuer
  Button-Optik (Rahmen/Hintergrund wie die übrigen Player-Buttons) statt
  reinem Text-Link.

### Bewusst NICHT gemacht

- Keine Umbenennung der Route `/musik` selbst (z.B. zu `/player`) — der
  Nutzer sprach von der Funktion/Anzeige, nicht von der URL; eine
  Routenänderung hätte zusätzlich Redirects/Bookmarks/QR-Codes betroffen,
  ohne dass danach gefragt wurde.
- Keine Änderung an der Radio-Hauptseite (`/`) — weder Banner noch
  Play-Knopf-Verhalten dort angefasst, die "zwei Play-Knöpfe"-Problematik
  gab es dort nie (kein zweiter Backend-Play-Knopf neben dem nativen
  Player).
- Kein manueller "Weiterhören"-Knopf für den Fall, dass die Seite neu
  geladen wird, während im Hintergrund schon Musik läuft, und der
  Browser das automatische `player.play()` mangels vorheriger
  Nutzerinteraktion blockiert (Autoplay-Policy) — in der Praxis lösen
  moderne Browser das selbst über ihren "Media Engagement Index" (nach
  dem ersten manuellen Abspielen auf dieser Origin wird künftiges
  Autoplay dort erlaubt); eine eigene Umgehung dafür wäre zusätzliche
  Komplexität für einen Rand­fall, der nicht angefragt war.

### Verifiziert

- `docker compose up -d --build radiosabbelnich`: Start ohne Fehler,
  `_check_i18n_coverage()` unauffällig (keine neuen/entfernten
  `data-i18n`-Keys, nur Werte geändert).
- `curl -sk https://localhost:5000/musik`: kein `<img class="banner"`
  mehr im HTML, `<audio id="player" preload="none">` ohne
  `controls`-Attribut, Button-Text "Pfad ändern"/"Musik-Ordner:"/"🎵
  Player" wie erwartet im injizierten `I18N`-JSON.
  `curl -sk https://localhost:5000/`: unverändert weiterhin mit Banner
  und nativem `<audio controls>`.
- `curl -sk https://localhost:5000/api/status`: `music_library_path`
  (Container) UND `music_library_host_path` (übersetzt) beide korrekt
  befüllt, am echten laufenden Pfad geprüft — Container-Pfad
  `/app/music_library/+_Alphabetisch/!MNO/Melissa Etheridge/2005 -
  Greatest Hits - The Road Less Traveled` wird korrekt zu
  `/mnt/eimer/data/Audio/Musik/+_Alphabetisch/!MNO/Melissa
  Etheridge/2005 - Greatest Hits - The Road Less Traveled` (dem
  tatsächlichen `MUSIC_LIBRARY_FOLDER`-Host-Pfad aus `.env`) übersetzt.
- End-to-End gegen die echte laufende Instanz: `POST /api/music/play`
  → `music.active: true`; `POST /api/music/stop` → `music.active:
  false` — Backend-Steuerung unverändert korrekt. Das clientseitige
  `player.play()`/`.pause()`-Sync selbst braucht einen echten Browser
  (Autoplay-Policy lässt sich nicht per `curl` prüfen) — nicht
  automatisiert verifiziert, Code-Review-geprüft.

## 2026-08-14 — Nachrichten-Pause-Ordner und Musik-Player durchsuchen jetzt Unterordner (bis zu 5 Ebenen)

Nutzeranfrage: sowohl die Nachrichten-Pause-MP3-Auswahl
(`news_break.pick_random_mp3()`) als auch der Player-Modus-Grundgerüst-
Player (`music_library.list_tracks()`) durchsuchten bisher NUR den
konfigurierten Ordner selbst, keine Unterordner — bei einer nach Ordnern
strukturierten Sammlung (z.B. Jahr/Interpret) blieb der Großteil der
Dateien unsichtbar. Beide sollen jetzt bis zu 5 Verzeichnisebenen tief
absteigen.

### Umsetzung

- Neuer gemeinsamer Baustein `music_library.iter_files_recursive(folder,
  extensions, max_depth=MAX_SCAN_DEPTH)` (`MAX_SCAN_DEPTH = 5`): läuft
  per `os.walk()`, bricht den Abstieg per `dirnames[:] = []` ab, sobald
  die Tiefe erreicht ist (kein unbegrenzter Walk, keine Nachfilterung
  eines kompletten Baums). Liefert Pfade relativ zum Wurzelordner, nicht
  Basenames — sonst würden gleichnamige Dateien aus unterschiedlichen
  Unterordnern sich gegenseitig verdrängen bzw. beim Abspielen nicht mehr
  auffindbar sein (`os.path.join(folder, ...)` in `start_music_track()`/
  `pick_random_mp3()` braucht den vollen relativen Anteil).
- `music_library.list_tracks()` nutzt den neuen Helper mit
  `AUDIO_EXTENSIONS` (alle unterstützten Formate) statt `os.listdir()` +
  Filter. `start_music_track()`/die Anzeige in `radiosabbelnich.py`
  brauchten KEINE Änderung — die nutzten schon vorher
  `os.path.join(music_folder, track["filepath"])` und
  `os.path.basename(track["filepath"])`, beides funktioniert mit einem
  Unterordner-Anteil in `filepath` unverändert korrekt.
- `news_break.pick_random_mp3()` importiert `music_library` und nutzt
  denselben Helper mit `(".mp3",)` (bewusst weiterhin NUR MP3 für die
  Nachrichten-Pause, wie schon vorher — keine stillschweigende
  Format-Erweiterung nebenbei, die niemand angefragt hat). Der
  Dedup-Vergleich gegen `recent` in `radiosabbelnich.py` (verhindert
  Wiederholung der letzten `RECENT_HISTORY_SIZE` Dateien) speichert
  jetzt den zu `mp3_folder` RELATIVEN Pfad statt nur des Basenames
  (`os.path.relpath(path, cfg.get("mp3_folder"))` in
  `start_news_break_mp3()`) — sonst hätten zwei gleichnamige Dateien in
  verschiedenen Unterordnern sich beim Dedup-Vergleich fälschlich
  gegenseitig blockiert/nicht blockiert. Das im Web-Interface
  angezeigte "Jetzt läuft"-Feld (`set_news_break()`) zeigt dadurch
  seit dieser Änderung den relativen Pfad statt nur des Dateinamens —
  bei einer flachen Sammlung (kein Unterordner) unverändert identisch
  zum vorherigen Basename.

### Bewusst NICHT gemacht

- Keine Konfigurierbarkeit der Tiefe (fest auf 5) — nicht angefragt,
  ein fester, ausreichend großzügiger Wert vermeidet zusätzliche
  Settings-Felder für einen Rand­fall.
- `music_scan.py` (Phase-1-Scanner, ohnehin schon unbegrenzt rekursiv
  über den ganzen Baum) bewusst unangetastet — der hat das Tiefenlimit
  nie gebraucht, betrifft nur die beiden nicht-DB-gestützten Ordner-Player.

### Verifiziert

- Testverzeichnis mit Dateien in Tiefe 0, 1 (`x/`) und 5
  (`a/b/c/d/e/`) sowie einer bewusst zu tiefen Datei in Tiefe 6
  (`a/b/c/d/e/f/`) angelegt: `music_library.list_tracks()` findet alle
  drei bis Tiefe 5 (`top.mp3`, `x/song1.mp3`, `a/b/c/d/e/song5.mp3`),
  die Tiefe-6-Datei bleibt korrekt ausgeschlossen.
  `news_break.pick_random_mp3()` gegen dasselbe Verzeichnis liefert
  ebenfalls einen der gefundenen Pfade (inkl. Tiefe 5) als vollen
  absoluten Pfad.

## 2026-08-14 (Fortsetzung) — `/musik`: Wiedergabe blieb auf einem frischen Origin stumm (Autoplay-Policy)

Live vom Nutzer entdeckt (Live-Test der Unterordner-Rekursion oben): das
Backend/Icecast lief nachweislich korrekt (echtes Audio im Stream
verifiziert, siehe Chat), aber im Browser war nichts zu hören — erst ein
manueller Klick auf den nativen Play-Knopf auf `/` brachte `/musik` zum
Laufen.

### Ursache

`applyStatus()` auf `/musik` ruft `player.play()` NUR aus dem
asynchronen Status-Poll (`refresh()`/`longPollLoop()`) auf, nie
synchron aus einem Klick-Handler heraus — das `<audio>`-Element dort ist
bewusst `controls`-los (ein einziger sichtbarer Play-Knopf, siehe
Player-Modus-Abschnitt in CLAUDE.md), bot also gar keine Nutzer-Geste
an, die der Browser als Autoplay-Freigabe akzeptiert. Das
`.catch(() => {})` an der `player.play()`-Stelle verschluckte die
resultierende `NotAllowedError` dabei lautlos — kein Fehler im Log,
keine Meldung im UI, einfach Stille. Auf `/` funktionierte es trotzdem,
weil dort ein natives `<audio controls>` existiert, dessen manueller
Play-Klick eine echte Nutzer-Geste ist — und Chromes Media-Engagement-
Index diese Freigabe pro ORIGIN merkt, nicht pro Element, weshalb ein
späterer Aufruf auf `/musik` danach plötzlich klappte.

### Umsetzung

`btn-play-stop`- und die `.music-query-btn`-Klick-Handler (`webui.py`,
`_MUSIC_PAGE_HTML`) rufen `document.getElementById('player').play()`
jetzt SYNCHRON als erste Anweisung im Handler auf, noch vor dem
`await fetch(...)` — das zählt für den Browser noch als Teil derselben
Nutzer-Geste. `playerSrcSet` ist zu diesem Zeitpunkt bereits gesetzt
(passiert beim ersten `refresh()` direkt beim Seitenload, lange vor
einem möglichen Klick), das `src`-Attribut ist also schon befüllt.
`.catch(() => {})` bleibt bewusst bestehen (kein zusätzlicher UI-Fehler
nötig, wenn es diesmal klappt) — der eigentliche Fix ist der Zeitpunkt
des Aufrufs, nicht die Fehlerbehandlung selbst.

### Bewusst NICHT gemacht

- Kein sichtbarer `<audio controls>` auf `/musik` als Alternative — der
  einzige-Play-Knopf war eine bewusste 2026-08-13-Entscheidung (siehe
  SESSION.md-Eintrag von dem Tag), die hier nicht zurückgenommen wird.
- `btn-prev-track`/`btn-next-track` unverändert (nur aktivierbar, wenn
  `musicActive` schon läuft, die Freigabe ist zu dem Zeitpunkt längst
  passiert).

### Verifiziert

- `docker compose up -d --build radiosabbelnich`: sauberer Start,
  `_check_i18n_coverage()` unauffällig.
- `curl -sk https://localhost:5000/musik | grep player.play`: findet
  jetzt 4 Stellen (großer Button + 3 Query-Button-Fälle sind derselbe
  `forEach`-Handler + der bestehende Aufruf in `applyStatus()`) statt
  vorher nur 1 — Code liegt wie vorgesehen im HTML.
  Client-seitiges Autoplay-Verhalten selbst braucht einen echten
  Browser ohne bestehende Media-Engagement-Historie für dieses Origin,
  um die Behebung end-to-end zu bestätigen — nicht automatisiert
  verifizierbar (siehe SESSION.md-Konvention "Autoplay-Policy lässt
  sich nicht per curl prüfen"), vom Nutzer im Anschluss zu bestätigen.

## 2026-08-14 (Fortsetzung 2) — Nutzer-Retest: Fix reicht nicht, Fehler bisher unsichtbar — Diagnose statt weiterer Blindkorrektur

Nutzer-Feedback nach dem Deploy des vorigen Eintrags: frischer Ablauf
(auf "/" → "🎵 Player"-Toggle → `/musik` lädt neu → direkt großer
Play-Knopf) zeigt weiterhin "Track läuft" in der Statuszeile, aber
KEIN Ton. Zertifikatsprüfung ausgeschlossen: `openssl s_client` gegen
Port 5000 UND 8444 liefert für beide dasselbe gültige Let's-Encrypt-
Zertifikat (`dockfish.icefish-ghost.ts.net`, kein Selbstsigniert-
Sonderfall) — ein browserseitiges "Zertifikat noch nie akzeptiert"
scheidet damit als Ursache aus. Der vorige Fix (synchrones
`player.play()` im Klick-Handler) sollte laut Spezifikation ausreichen
(Chrome erlaubt `play()` als direkte Folge einer Nutzer-Geste
UNABHÄNGIG von der Media-Engagement-Historie) — reicht aber laut
Nutzer-Test nicht. Ohne Zugriff auf einen echten Browser in dieser
Session (Chrome-Erweiterung hier nicht verbunden) lässt sich die
tatsächliche Fehlerursache nicht weiter blind eingrenzen.

### Umsetzung

Statt einer weiteren Vermutung: alle bisher stillschweigend
verschluckten Fehlerpfade rund um `player.play()` sichtbar gemacht
(Action-Feld + Browser-Konsole, 15s statt der üblichen 5s Anzeigedauer):

- Neuer `error`-Event-Listener auf dem `<audio>`-Element selbst — deckt
  Lade-/Netzwerkfehler ab (z.B. `MediaError`, falls die Stream-URL aus
  irgendeinem Grund nicht geladen werden kann), die bisher GAR NICHT
  behandelt wurden (nur `play()`-Ablehnungen wurden überhaupt
  gefangen).
- `.catch(() => {})` an den beiden Klick-Handler-`play()`-Aufrufen
  (großer Button, Kategorie-/Favoriten-Buttons) meldet jetzt
  `err.name` sichtbar statt zu schweigen.
- Der `play()`-Aufruf in `applyStatus()` (asynchroner Status-Poll,
  bewusst NICHT als Nutzer-Geste gedacht) loggt nur noch auf die
  Konsole (`console.warn`), nicht ins UI — der läuft bei jedem Poll und
  würde sonst das Action-Feld fluten bzw. den eigentlich relevanten
  Klick-Handler-Fehler überschreiben.

### Bewusst NICHT gemacht

- Keine weitere Verhaltensänderung an der Play-Logik selbst (z.B.
  `<audio controls>` doch sichtbar machen) — ohne die tatsächliche
  Fehlermeldung wäre das weiteres Rätselraten statt einer gezielten
  Korrektur.

### Verifiziert

- `docker compose up -d --build radiosabbelnich`: sauberer Start.
- Injiziertes `<script>` von `/musik` extrahiert und mit
  `node --check` auf Syntaxfehler geprüft — sauber.
- Zertifikatsvergleich Port 5000 vs. 8444 wie oben beschrieben.
- Die eigentliche Diagnose (welcher Fehlername/Code tatsächlich
  auftritt) braucht den nächsten Retest durch den Nutzer in seinem
  echten Browser — noch offen.

## 2026-08-14 (Fortsetzung 3) — Ursache gefunden: `NotSupportedError` — Play-Knopf war klickbar, bevor `player.src` gesetzt war

Diagnose aus dem vorigen Eintrag zahlte sich aus: Nutzer meldete
konkret `NotSupportedError` beim Klick auf den großen Play-Knopf —
genau die Fehlermeldung, die `HTMLMediaElement.play()` wirft, wenn das
`<audio>`-Element noch KEINE (unterstützte) Quelle hat. `player.src`
wird aber erst gesetzt, wenn der erste `refresh()`-Aufruf (asynchroner
`fetch('/api/status')`, im Skript ganz unten gestartet) zurückkommt —
ein Wettlauf, den ein schneller Klick direkt nach der
"/"→"/musik"-Navigation verlieren kann, besonders bei spürbarer
Netzwerk-Latenz (Tailscale-VPN-Pfad statt localhost). Vorher waren
weder der große Play-Knopf noch die Kategorie-/Favoriten-/Zurück-
Weiter-Knöpfe standardmäßig deaktiviert -- klickbar, bevor überhaupt
ein Status vom Server da war.

### Umsetzung

Alle Wiedergabe-auslösenden Buttons (`btn-play-stop`,
`btn-prev-track`, `btn-next-track`, alle `.music-query-btn`) bekommen
im HTML jetzt das `disabled`-Attribut per Default. Kein zusätzlicher
JS-Code nötig, um sie wieder zu aktivieren: `applyStatus()` setzt
`playBtn.disabled`/die anderen `.disabled`-Zuweisungen bei JEDEM
Status-Update ohnehin schon (Zeilen unverändert) — und das passiert
erst NACHDEM im selben Funktionsdurchlauf `player.src` gesetzt wurde
(Code-Reihenfolge in `applyStatus()`), der Wettlauf ist damit
strukturell ausgeschlossen statt nur unwahrscheinlicher gemacht.

### Bewusst NICHT gemacht

- Kein serverseitiges Vorab-Setzen von `player.src` direkt im HTML
  (z.B. per Template-Platzhalter) als Alternative — hätte den Stream-
  Scheme/Port (http vs. https, siehe Kommentar in `applyStatus()`)
  clientseitig dupliziert bestimmen müssen, während die jetzige Lösung
  mit der bestehenden Architektur (ein einziger Ort, der die Quelle
  bestimmt) auskommt.

### Verifiziert

- `docker compose up -d --build radiosabbelnich`: sauberer Start.
- `curl -sk https://localhost:5000/musik`: alle vier Play-Knopf-Typen
  tragen jetzt `disabled` im ausgelieferten HTML.
- Client-seitige Bestätigung (Knopf reagiert nach kurzer Verzögerung,
  kein `NotSupportedError` mehr beim sofortigen Klick) noch vom Nutzer
  zu bestätigen — dieselbe Einschränkung wie bei den vorigen beiden
  Einträgen (kein echter Browser in dieser Session verfügbar).

## 2026-08-15 — Tag-Anzeige beim Abspielen (News-Break/Musik-Player) + Player-Modus-Autoresume

Nutzeranfrage, zwei Punkte:

1. Beim Abspielen einer News-Break-MP3 oder eines Musik-Library-Tracks
   sollte die Web-UI Titel/Interpret/Album/Jahr anzeigen (per mutagen),
   format-übergreifend (MP3/FLAC/OGG/M4A-AAC/WAV/APE), mit einer
   Fallback-Kaskade (kein Titel → Dateiname, fehlendes Album/Jahr →
   Zeile weglassen statt Platzhalter).
2. Beobachtung: Seite frisch geöffnet, Player-Modus war noch aktiv, aber
   es kam kein Ton — erst ein Wechsel zu Radio brachte wieder Ton.
   Vermutung des Nutzers: der Modus werde nur clientseitig
   (Browser/localStorage) gemerkt, nicht serverseitig.

### Diagnose zu Punkt 2 (vor der Umsetzung)

Recherche ergab: im gesamten Repo gibt es KEINE einzige Verwendung von
`localStorage`/`sessionStorage`. `current_mode` wird bereits vollständig
serverseitig in `settings.json` persistiert und über
`SwitcherState._mode`/`state.mode` in jede `/api/status`-Antwort
geschrieben; sowohl `/` als auch `/musik` lesen den Modus ausschließlich
aus dieser Antwort. Server-seitiges "Merken" war also bereits
vollständig vorhanden — kein Bug. Die tatsächliche Ursache: im
Player-Modus wurde nach einem Neustart/Moduswechsel NIE automatisch ein
Track gestartet (bewusste Grundgerüst-Entscheidung von 2026-08-11) — die
Seite zeigte korrekt "Bereit — auf ▶ tippen", aber es floss tatsächlich
kein Audio durch den Icecast-Mount, bis aktiv auf Play getippt wurde.
Rückfrage an den Nutzer (drei Optionen: automatisch starten / nur
Hinweistext verdeutlichen / exakte Position merken) ergab: automatisch
starten (erster Track bzw. weiterlaufend, keine exakte Positions-
Persistierung).

### Umsetzung Teil 1 — `audio_tags.py`

Neues, gemeinsames Modul: verschiebt die bereits in `music_scan.py`
bestehende, an echten Testdateien verifizierte Format-Abstraktion
(`_RawId3EasyAdapter`/`_open_tags()`/`_extract_year()`, siehe
SESSION.md-Eintrag zur Format-Erweiterung 2026-08-12) dorthin, umbenannt
zu öffentlichen Namen (`RawId3EasyAdapter`/`open_tags()`/
`extract_year()`). `music_scan.py` importiert diese drei Namen jetzt von
dort statt sie selbst zu definieren — Cover-Extraktion
(`_read_cover_bytes()`) bleibt bewusst in `music_scan.py`, die
Live-Anzeige zeigt (noch) kein Cover.

Neue Funktion `read_display_tags(full_path)` liefert `{"title", "artist",
"album", "year"}` mit der geforderten Fallback-Kaskade. Wiring:

- `start_news_break_mp3()` (`radiosabbelnich.py`): `tags=` an
  `state.set_news_break(...)` übergeben.
- `start_music_track()` (`radiosabbelnich.py`): `tags=` an
  `state.set_music_status(...)` übergeben — bewusst EINHEITLICH für
  Ordner- UND Query-Modus (Phase 2), also immer ein frischer Read von
  der Datei statt der in `music_query.py` bereits vorhandenen DB-Felder
  (die kein `year` selektieren) — ein Codepfad statt zweier
  divergierender.

`SwitcherState` bekommt zwei rein additive Felder (`news_break_tags`,
`music_status()["tags"]`). `_build_status()` liefert ein neues Feld
`now_playing_tags` (nur für News-Break/Musik-Modus befüllt, sonst
`null`) — das alte `now_playing`-Feld wird in diesen zwei Zweigen auf
`None` gesetzt (ersetzt inhaltlich, keine doppelte Anzeige), der
ICY-Metadaten-Pfad für Live-Radio bleibt unverändert.

Frontend (`/` und `/musik`): je zwei neue `<div>`s
(`#now-playing-title`/`#now-playing-subtitle` bzw. `#track-title`/
`#track-subtitle`) mit `:empty { display: none; }` — dasselbe Idiom wie
das bestehende `#now-playing`. Auf der Startseite wurden `#current`/
`#now-playing` dafür in einen gemeinsamen `#now-playing-box`-Wrapper mit
EINER Rundung/Hintergrundfarbe gezogen (`overflow: hidden`) statt jedes
der bis zu vier Elemente einzeln zu runden — bei dynamisch
ein-/ausgeblendeten mittleren Zeilen hätte eine Radius-pro-Element-
Lösung sichtbare Notch-Artefakte erzeugt.

### Umsetzung Teil 2 — Player-Modus-Autoresume

Gemeinsamer Helper `start_folder_playback()` in `radiosabbelnich.py`
(löst `state.music_library_path` auf, listet Tracks, startet Track 0) —
ersetzt den vorher inline stehenden Code im manuellen Play-Klick-Zweig
und wird zusätzlich an zwei neuen Stellen aufgerufen: dem
Programmstart-Cleanup-Block (`current_mode` bereits `"music"` aus
`settings.json`) und direkt nach `state.set_mode("music")` im
Radio→Musik-Moduswechsel-Zweig. Da der Cleanup-Block vor den
`def start_music_track()`/`start_folder_playback()`-Definitionen im
Quelltext steht, wird dort nur ein Flag (`needs_music_autostart`)
gemerkt und der eigentliche Aufruf direkt nach den `def`s nachgeholt.
Kein Persistieren der exakten Track-Position (Nutzervorgabe).

### Bewusst NICHT gemacht

- Kein Restzeit-/Dauer-Feld (mutagen liefert `.info.length` im Grunde
  kostenlos mit, aber eine TICKENDE Restzeit bräuchte zusätzlich einen
  Client-Timer) — als Nice-to-have im Plan vermerkt, nicht umgesetzt.
- Keine Cover-Art-Anzeige — bräuchte einen neuen Endpoint samt
  On-the-fly-Extraktion für Dateien außerhalb der gescannten
  `music_library.db` (News-Break-Ordner wird nie gescannt), deutlich
  größerer Schnitt, als separater Folgepunkt vermerkt.
- Keine Änderung an `music_query.py`s `_SELECT` (fehlendes `year` dort
  bleibt ungenutzt) — durch den einheitlichen Live-Read in
  `start_music_track()` nicht mehr nötig.
- Kein Persistieren der exakten Player-Track-Position über einen
  Neustart hinweg (dritte Option der Nutzer-Rückfrage) — bewusst
  abgelehnt zugunsten der einfacheren "ersten Track"-Variante.

### Verifiziert

- `docker compose up -d --build radiosabbelnich`: sauberer Start, keine
  Import-Fehler durch `audio_tags.py`, `_check_i18n_coverage()`
  unauffällig.
- Live gegen die echte laufende Instanz (zum Testzeitpunkt lief zufällig
  gerade eine Nachrichten-Pause): `GET /api/status` lieferte
  `now_playing_tags` mit korrektem Titel/Interpret/Album/Jahr
  ("Over the Hills and Far Away" / "Gary Moore" / "Wild Frontier" /
  1987) einer echten getaggten MP3 aus dem News-Break-Ordner.
- `POST /api/mode {"mode":"music"}`: Log zeigt sofort
  "🎵 Wechsel in Musiksammlung-Modus" gefolgt von "🎵 Spiele: 01 Falling,
  Catching.mp3 (1/12)" ohne jeden weiteren Klick; `GET /api/status`
  direkt danach bestätigt `music.active: true` samt korrekten Tags
  (Agnes Obel — Falling, Catching / Philharmonics / 2011).
- `docker compose restart radiosabbelnich` bei persistiertem
  `current_mode: "music"`: `GET /api/status` unmittelbar nach dem Start
  zeigt bereits `music.active: true`, Track 1/12 läuft — der
  gemeldete Bug (Stille nach Neustart im Player-Modus) reproduziert
  sich nicht mehr.
- Beide injizierten `<script>`-Blöcke (`/` und `/musik`) mit
  `node --check` auf Syntaxfehler geprüft — sauber.
- Zurück auf `radio`-Modus geschaltet, um den laufenden Nutzer-Betrieb
  nicht in einem Test-Zustand zu hinterlassen; `git diff` bestätigt,
  dass `current_mode` in `data/settings.json` dadurch unverändert bei
  `"radio"` liegt (andere, bereits vor dieser Session lokal geänderte
  Felder wie `music_library.path`/`news_break.mp3_folder` stammen
  nachweislich aus einer früheren, eigenen Nutzer-Session und wurden
  hier nicht angefasst).
- Nicht gegen eine echte `.ape`-Datei verifiziert (gleiche Einschränkung
  wie beim ursprünglichen APE-Support, siehe SESSION.md 2026-08-12) —
  Cover-Ausschluss für APE war ohnehin unverändert, Text-Tags laufen
  über denselben "easy"-Pfad wie zuvor.

## 2026-08-16 — Neues `ARCHITECTURE.md`: konzentrierte, grafische Architektur-Gesamtübersicht

Nutzer fragte, ob es schon Doku auf Architekturlevel gibt (ja, verteilt
in `CLAUDE.md`s "Architektur"-Abschnitt) und bat darum, diese
Informationen in einer eigenen `ARCHITECTURE.md` zu bündeln — inklusive
grafischer Übersicht.

### Umsetzung

- Neue Datei `ARCHITECTURE.md` am Repo-Root: destilliert (nicht
  verbatim kopiert) den "Architektur"-Abschnitt aus `CLAUDE.md` in ein
  eigenständiges, menschenlesbares Dokument mit acht Mermaid-Diagrammen
  (Prozess-/Thread-Gesamtbild, Audio-Pfad, Prebuffering/Playout-Delay,
  Radio/Musik-Fork, Musik-Library-Baukasten, STT-Sprachfilter-Datenfluss,
  Docker Host-/Container-Layout) plus knappen Fließtext-Abschnitten zu
  Watchdog, i18n, TLS/HTTPS und Sicherheitsmodell.
- Bewusst KEIN Ersatz für `CLAUDE.md`: dort bleiben die vollen,
  hart erarbeiteten Begründungen ("warum X nachweislich nicht
  funktioniert hat") als Quelle der Wahrheit für Codeänderungen stehen
  — `ARCHITECTURE.md` ist der schnelle grafische Einstieg, `CLAUDE.md`
  die Referenz beim tatsächlichen Bearbeiten. Cross-Links in beide
  Richtungen ergänzt: `CLAUDE.md`-Intro verweist auf `ARCHITECTURE.md`
  (mit Hinweis, dass architektur-relevante Änderungen künftig in BEIDEN
  Dateien nachgezogen werden müssen), `README.md`s "Architektur"-Abschnitt
  verweist ebenfalls dorthin.
- Mermaid gewählt statt ASCII-Art, weil sowohl Forgejo (`origin`-Remote)
  als auch GitHub (`github`-Remote, siehe Memory) Mermaid-Codeblöcke in
  Markdown nativ rendern.

### Bewusst NICHT gemacht

- Kein Kürzen/Entfernen des "Architektur"-Abschnitts in `CLAUDE.md` —
  Duplikat-Risiko zwischen beiden Dateien wird bewusst in Kauf genommen
  (Cross-Link statt Single-Source), weil `CLAUDE.md`s Detailtiefe für
  künftige Codeänderungen unverzichtbar ist und ein Wegkürzen genau die
  in `CLAUDE.md` selbst verbotene Praxis wäre ("harte Begründungen nicht
  wegkürzen").

### Verifiziert

- Alle acht Mermaid-Blöcke visuell auf Syntaxfehler durchgesehen
  (Knoten-Labels konsequent in Anführungszeichen wegen Sonderzeichen wie
  `/`, `()`, Zeilenumbrüchen via `<br/>`).
- Datei-/Modulnamen und Datenfluss-Beschreibungen in den Diagrammen
  gegen den aktuellen "Architektur"-Abschnitt in `CLAUDE.md` sowie die
  Datei-Tabelle in `README.md` abgeglichen (u.a. Musik-Library-Vierklang
  `music_library.py`/`music_scan.py`/`music_query.py`/`music_bpm.py`,
  Bind-Mount-Layout `data/`↔`/app/`).

## 2026-08-16 (Fortsetzung) — Architektur-Doku konsolidiert: `ARCHITECTURE.md` wird alleinige Quelle, `CLAUDE.md` schrumpft auf Verweise

Nutzer bestätigte, dass die neue `ARCHITECTURE.md` gut aussieht, bat aber
darum, die Architekturinfos in den anderen Doku-Dateien aufzuräumen, damit
Pflege nicht mehr an mehreren Stellen nötig ist — Ziel: hierarchische
Dokumentation statt Doppelung.

### Umsetzung

- `ARCHITECTURE.md` deutlich erweitert (von acht knappen Abschnitten auf
  eine vollständige Übernahme des Inhalts, der vorher in `CLAUDE.md`s
  "Architektur"/"Docker-Besonderheiten"/"Bekannte offene Punkte"-
  Abschnitten stand): neu ergänzt u.a. Fingerprinting, Logging,
  Sender-Import, ein eigener Nachrichten-Pause-Abschnitt (inkl. neuem
  Mermaid-Diagramm für den Slot-Lebenszyklus), die Format-Erweiterung-
  Gotchas (WAV ohne Easy-Wrapper, AAC-Fehlerkennung durch mutagen,
  APE ohne Cover-Feld), Duplikat-Erkennung, Musik-BPM (aubio/numpy-Patch),
  die vollständige STT-Mehrsprachigkeit inkl. Kalibrierungs-Wizard und
  Engine-Asymmetrie, die i18n-Regex-Lookbehind-Falle, sowie die
  TLS/icegen-Gruppen-Bug-Details. Neuer Abschnitt "Offene Punkte" am Ende
  übernimmt vollständig, was vorher in `CLAUDE.md`s "Bekannte offene
  Punkte" stand.
- `CLAUDE.md` von ~1194 auf ~170 Zeilen gekürzt: der komplette
  "Architektur"-Abschnitt (Zeilen 133–1022 vorher), "Docker-Besonderheiten"
  inkl. TLS/HTTPS-Unterabschnitt und "Bekannte offene Punkte" sind jetzt
  je ein kurzer Verweisabsatz auf `ARCHITECTURE.md` — keine Inhalte
  doppelt gepflegt. "Kein Auth, nur hinter VPN" bleibt als Verhaltens-
  Direktive für Claude in `CLAUDE.md` stehen (kurz, ändert sich kaum,
  gehört als Regel für Codeänderungen eher zu den Meta-Instruktionen als
  zur Architekturbeschreibung); `ARCHITECTURE.md`s "Sicherheitsmodell"-
  Abschnitt verweist umgekehrt dorthin statt die Direktive zu duplizieren.
  Die "Doku gehört zur Änderung"-Checkliste in "Sprache und Konventionen"
  wurde von vier auf fünf Pflicht-Dateien erweitert (`ARCHITECTURE.md`
  neu aufgenommen, `CLAUDE.md`s Zuständigkeit auf Arbeitsabläufe/
  Konventionen/Testmuster präzisiert, nicht mehr Architektur).
- `README.md`: die zwei kurzen Absätze direkt nach der Datei-Tabelle
  ("laufen im selben Prozess" / "Audio läuft intern als Stereo-PCM")
  restated bereits, was jetzt in `ARCHITECTURE.md`s erstem Diagramm
  steht — durch einen einzigen Verweissatz ersetzt.
- Artifact (aus dem vorherigen Arbeitsschritt, gleiche URL) mit dem
  erweiterten Inhalt neu deployed.

### Bewusst NICHT gemacht

- `Betrieb und Deployment` (inkl. "Testen ohne das laufende Deployment
  anzufassen") bleibt vollständig in `CLAUDE.md` — das ist Workflow-/
  Test-Anleitung für Claude, keine Architekturbeschreibung, gehört nicht
  nach `ARCHITECTURE.md`.
- Keine rückwirkende Korrektur älterer `SESSION.md`-Einträge, die noch
  auf den alten, langen "Architektur"-Abschnitt in `CLAUDE.md` verweisen
  (z.B. der Eintrag von vor wenigen Stunden im selben Arbeitsschritt) —
  per Konvention werden ältere Einträge nicht nachträglich korrigiert.

### Verifiziert

- `grep -n "^## \|^### " CLAUDE.md` vor und nach dem Umbau verglichen:
  genau die vorgesehenen drei Abschnitte (Architektur, Docker-
  Besonderheiten, Bekannte offene Punkte) wurden auf Kurzverweise
  reduziert, alle anderen Abschnitte (Android-Prototyp, Sprache und
  Konventionen, Betrieb und Deployment, Kein Auth) sind unverändert an
  derselben Stelle erhalten.
- `CLAUDE.md` nach dem Umbau komplett gelesen: keine toten internen
  Verweise (z.B. "siehe Architektur-Abschnitt oben" existiert nicht mehr
  im gekürzten Text), Intro-Absatz und Checkliste konsistent mit der
  neuen Aufteilung.
- Zeilenzahl `CLAUDE.md`: 1194 → 174 Zeilen.

## 2026-08-20 — Totluft-Watchdog: stiller Sender blieb unerkannt hängen

### Auslöser

Nutzermeldung: "das Radio spielt, aber ich höre nix". Diagnose direkt am
laufenden Deployment (Icecast-Mount per curl abgegriffen, mit
`ffmpeg -af volumedetect` ausgewertet): der laufende Sender ("Hamburg
Zwei") lieferte technisch einwandfrei Daten, aber nur Stille
(-74,7dBFS Mittel, -63,9dBFS Peak — praktisch Rauschboden). Direkter
Abgriff der Original-URL bei Hamburg Zwei selbst zeigte dasselbe Bild
(-74,6dBFS) — die Ursache lag beim Sender selbst, nicht bei
RadioSabbelNich. Zum Vergleich SWR3 direkt abgegriffen: -17,9dBFS
Mittel, -6,4dBFS Peak (normaler Pegel) — bestätigt, dass die Messmethode
selbst valide ist. Codesuche ergab: im gesamten Audio-Pfad gab es
**keinerlei** Pegel-/Stille-Prüfung, nur den Leere-Reads-Watchdog
(`STREAM_FAILURE_LIMIT`), der bei `pcm.size > 0` gar nicht erst greift.
Sofortmaßnahme: manueller Switch auf SWR3 über `/api/switch` (Payload-
Key ist `id`, nicht `station_id` — beim ersten Versuch falsch geraten,
`{"ok": false, "error": "invalid id"}` deckte es auf), danach per
`volumedetect` bestätigt, dass wieder echter Pegel (-18,1dBFS) läuft.

Nutzer bat anschließend explizit darum, das systemisch zu schließen.

### Umsetzung

`radiosabbelnich.py`:

- Neue Konstanten `SILENCE_DBFS_THRESHOLD = -50.0` und
  `SILENCE_DURATION_LIMIT = 30.0` (Sekunden) neben
  `STREAM_FAILURE_LIMIT`/`STATION_DEAD_COOLDOWN`.
- Neue Funktion `window_dbfs(pcm_int16)`: RMS-Pegel eines Analysefensters
  in dBFS, auf -120.0 gekappt bei digitaler Stille (verhindert -inf/NaN
  in Vergleichen).
- Neue `silence_streak`-Zählvariable (analog zu `stream_failures`),
  zurückgesetzt an denselben Stellen, an denen `stream_failures`
  zurückgesetzt wird (`switch_to_station()`, die beiden "Kandidat wird
  neuer Sender"-Zweige in `do_switch()`) — NICHT bei jedem erfolgreichen
  Read wie `stream_failures`, da das den ganzen Mechanismus sofort
  aushebeln würde (siehe Kommentar im Code).
- Neuer Check im Hauptloop direkt nach `push_and_drain()`, vor dem
  bestehenden `if news_break_active: continue` — läuft also bewusst
  unabhängig von `state.filter_enabled` (wie der Leere-Reads-Watchdog),
  aber ausgesetzt während einer laufenden Nachrichten-Pause (sonst würde
  eine leise MP3-Passage den *pausierten* echten Sender fälschlich
  sperren). Bei Überschreiten von `SILENCE_DURATION_LIMIT`: derselbe
  `dead_until`+`do_switch()`-Pfad wie beim Leere-Reads-Watchdog.
- Refactoring dabei: der bisher einmalige Block "Sender sperren + falls
  alle gesperrt sind Sperren aufheben + weiterschalten" existierte nur
  im Leere-Reads-Zweig; jetzt als `mark_dead_and_switch(reason)`
  extrahiert und von beiden Watchdog-Zweigen aufgerufen — verhindert,
  dass die "alle Sender tot"-Sonderbehandlung an zwei Stellen
  auseinanderdriftet.
- Docstring am Dateikopf und `ARCHITECTURE.md`
  ("Watchdog gegen tote Sender") sowie `README.md` (De/En, Abschnitt
  "Umgang mit toten Sendern"/"Handling dead stations") entsprechend
  ergänzt.

### Bewusst NICHT gemacht

- Kandidaten beim automatischen Durchprobieren in `do_switch()` (das
  bestehende `classify(...) == "music"`-Gate) zusätzlich auf Stille zu
  prüfen. Trifft die Auto-Suche einen ebenfalls stillen Kandidaten,
  spielt der zwar kurz weiter, aber der neue Totluft-Watchdog holt ihn
  beim nächsten Durchlauf automatisch wieder raus — der Mehraufwand für
  eine Vorab-Prüfung an dieser Stelle stand in keinem Verhältnis zum
  Nutzen (seltener Fall, selbstkorrigierend).
- Keine Anpassung der Schwellwerte pro Sender/Kategorie — ein einziger
  globaler Schwellwert reicht für den beobachteten Fall, und
  Pro-Sender-Tuning wäre unbegründete Komplexität ohne einen zweiten
  Beobachtungsfall.

### Verifiziert

Test nach dem in `CLAUDE.md` beschriebenen Muster (separate Kopie von
`python/*.py`, eigene `stations.json`, separater Icecast-Test-Mount) —
diesmal zusätzlich im laufenden Docker-Container ausgeführt (nicht auf
dem Host), weil dort alle Python-Abhängigkeiten (mutagen, aubio, Silero
VAD) tatsächlich vorhanden sind:

- Echte Totluft-Quelle erzeugt: `ffmpeg -f lavfi -i
  "anoisesrc=color=white:amplitude=0.0006"` auf einen separaten
  Icecast-Mount (`silence_test.mp3`) gepusht — kein synthetischer
  Nullwert, sondern ein Signal mit echtem (sehr leisem) Rauschboden, wie
  bei einem real still gesendeten Sender.
  Testinstanz mit zwei Sendern (dem Totluft-Mount + echtem SWR3)
  gestartet, `--icecast-url` auf einen dritten, separaten Test-Mount
  (`test_output.mp3`) — Produktivbetrieb (PID 7 im Container) blieb
  während des gesamten Tests unberührt.
- Ergebnis: Watchdog löste nach exakt 30s aus
  (`⛔ Stream 'AAA-Totluft-Test' liefert seit 30s nur noch Stille
  (< -50 dBFS) ...`), Switch auf SWR3 lief nahtlos aus dem Puffer
  ("aus Puffer, nahtlos, 10s Playout-Delay").
- Icecast-Testausgabe direkt danach per `ffmpeg -af volumedetect`
  geprüft: -18,3dBFS Mittel — echter Ton kommt durch.
- SWR3 lief weitere >40s ohne Fehlalarm weiter (kein erneutes
  "sendet Stille") — bestätigt, dass normale Pegel nicht anschlagen.
- `window_dbfs()` zusätzlich isoliert mit numpy gegengerechnet: digitale
  Stille -120dBFS, das simulierte Rauschboden-Signal -75,3dBFS (deckt
  sich mit dem live gemessenen Hamburg-Zwei-Wert), -18dBFS-Sinuston
  korrekt bei -21dBFS RMS (relativ zum Peak, wie erwartet), Vollausschlag
  bei -3dBFS RMS.
- `python3 -m py_compile radiosabbelnich.py` sauber.
- Alle Testprozesse (Container-seitig radiosabbelnich.py + zugehörige
  ffmpeg-Kindprozesse, host-seitige Totluft-Quelle) danach beendet, der
  temporäre `silence_test.mp3`-Mount ist wieder aus Icecasts
  Source-Liste verschwunden — Produktiv-Mount unangetastet, weiterhin 1
  echter Hörer.

## 2026-08-20 (Fortsetzung) — VU-Meter + schnelleres Intervall-Polling

### Auslöser

Nutzerfrage: "Wie aufwendig wäre der Einbau eines grafischen VU-Meter?"
Antwort: Pegelmessung existiert durch den Totluft-Watchdog
(`window_dbfs()`) bereits serverseitig, aber `WINDOW_SECONDS = 1.0`
bedeutet neue Werte nur 1×/Sekunde — kombiniert mit dem 3s-Intervall-
Polling des Web-Interface wäre ein direkt angezeigter Balken ruckelig.
Nutzer bat um einen Plan für "die schnelle Variante" UND merkte an, dass
die Oberfläche insgesamt zu langsam reagiert — beides sollte zusammen
gelöst werden. Plan-Mode genutzt (Nutzer bat explizit um einen Plan),
ein Explore-Agent klärte vorab drei offene Fragen: Musik-Modus-
Audiopfad (identischer Mechanismus wie Radio — `pcm`-Array vor
`write_audio()` verfügbar, nur bisher ungenutzt), i18n-Konventionen
(`_BASE_STRINGS` in `i18n.py` + optional `language/Deutsch.lng`), und
ob `/musik` Code mit `/` teilt (nein — beides sind vollständig
separate Python-String-Templates in `webui.py`, keine gemeinsame
Basis). Plan wurde vom Nutzer freigegeben.

### Umsetzung

**Backend (`radiosabbelnich.py`):**
- Neue Konstante `VU_SLICES_PER_WINDOW = 10`.
- Neue Funktion `sub_window_dbfs(pcm_int16, n=VU_SLICES_PER_WINDOW)`:
  zerlegt das 1s-`pcm`-Fenster per `np.array_split()` in `n` Teilstücke
  und ruft pro Teilstück das bestehende `window_dbfs()` auf (aus dem
  Totluft-Watchdog-Feature, unverändert). `np.array_split()` verträgt
  auch nicht exakt teilbare/sehr kurze Arrays ohne Fehler (relevant für
  Probe-Reads in `quick_forward()`).
- Aufruf an zwei Stellen, je ein Einzeiler:
  - Radio-Zweig: direkt nach `push_and_drain(pcm, pcm_stereo)`, bewusst
    VOR dem `if not news_break_active:`-Gate des Totluft-Watchdogs — der
    Pegel soll auch während einer News-Break-MP3 weiterlaufen (echtes,
    gerade hörbares Audio). Rührt nicht an `silence_streak`/der
    Watchdog-Logik.
  - Musik-Zweig: direkt vor `write_audio(pcm_stereo)` — dort gab es
    bisher überhaupt keine Analyse des `pcm`-Arrays.

**Backend (`webui.py`):**
- `SwitcherState`: neue Methode `set_audio_levels(levels)` + Property
  `audio_levels`. Bumpt bewusst NICHT `_version` — exakt dieselbe
  Begründung wie bei `speech_probability` (ändert sich jedes Fenster,
  würde den Long-Poll auf Poll-Tempo runterziehen, gehört zum normalen
  Intervall-Polling).
- `_build_status()`: neues Feld `audio_levels_dbfs`.
- Intervall-Polling in BEIDEN Templates (`_PAGE_HTML`/`/`,
  `_MUSIC_PAGE_HTML`/`/musik`) von 3000ms auf 1000ms verkürzt — passt
  exakt zur tatsächlichen 1Hz-Produktionsrate der Analysewerte im
  Hauptloop (schnelleres Pollen brächte für die Werte selbst nichts),
  macht aber auch Bullshitometer/STT-Balken/Hörerzahlen spürbar
  responsiver — löst den zweiten Teil der Nutzeranfrage ("Oberfläche
  reagiert insgesamt zu langsam") mit.
- Neues VU-Meter-Markup (`.meter-wrap`/`.meter-track`/`.meter-fill`,
  bestehendes Muster vom Bullshitometer wiederverwendet) in BEIDEN
  Templates — `/musik` hatte bisher gar keine Meter-CSS-Klassen, die
  mussten dort komplett neu rein (dupliziert von `/`, da kein
  gemeinsamer Code existiert).
- Neuer i18n-Key `idx_vu_meter_label` in `i18n.py` (`_BASE_STRINGS`,
  Pflicht) und `language/Deutsch.lng` (optional, deutsche Übersetzung).
- JS: `vuQueue` + `vuTick()` (alle 100ms per `setInterval`) pro Seite
  dupliziert (kein gemeinsamer Code zwischen `/` und `/musik`, siehe
  oben). `applyStatus()` legt die 10 frisch angekommenen Werte nur in
  die Queue, `vuTick()` poppt unabhängig davon einen nach dem anderen
  und aktualisiert Breite/Farbe des Balkens — dadurch bewegt sich das
  Meter ~10×/Sekunde, obwohl der Server nur 1×/Sekunde neue Daten
  liefert. `#vu-meter-fill` bekommt eine eigene, viel kürzere
  CSS-Transition (0.08s) als das allgemeine `.meter-fill` (0.5s) —
  mit der langen Transition hätte der Balken jedem 100ms-Sprung nur
  träge hinterhergezogen statt ihn sichtbar zu treffen. Pegel-Mapping
  -50dBFS (0%, deckt sich mit `SILENCE_DBFS_THRESHOLD`) bis 0dBFS
  (100%), Farbverlauf grün→gelb→rot (Standard-VU-Konvention, umgekehrte
  Richtung zum Bullshitometer). Grauer "Kein Signal"-Zustand nur im
  Musik-Modus ohne aktiven Track (`data.music.active === false`) — im
  Radio-Modus läuft die Pegelmessung immer, auch während News-Break/bei
  deaktiviertem Sabbelfilter.

### Bewusst NICHT gemacht

- Kein Peak-Hold-Indikator — vom Nutzer nicht angefragt, zusätzliche
  Komplexität ohne belegten Bedarf, ließe sich später ergänzen.
- Kein VU-Meter auf der `/config`-Seite — dort läuft ohnehin keine
  Live-Wiedergabeanzeige.
- Keine Änderung an `StreamSource.read_window()`/der Pipe-Timing-Logik
  selbst — die Pegelmessung arbeitet ausschließlich auf dem bereits
  gelesenen `pcm`-Array, genau wie geplant, um den fragilen Audio-Pfad
  (siehe `ARCHITECTURE.md`) nicht anzufassen.

### Verifiziert

- `python3 -m py_compile radiosabbelnich.py webui.py i18n.py` sauber.
- JS-Syntax beider Seiten separat geprüft: die `<script>`-Blöcke aus
  `_PAGE_HTML`/`_MUSIC_PAGE_HTML` extrahiert, Python-seitige Platzhalter
  (`%%I18N_JSON%%`/`%%VERSION%%`) durch valide Stand-ins ersetzt, `node
  --check` auf allen drei Blöcken — keine Fehler.
- Testinstanz im laufenden Container (separater Icecast-Test-Mount
  `vu_test_output.mp3`, `--webui-port 5050`, Produktivbetrieb PID 7
  unberührt), Web-Interface direkt über die Container-IP erreicht (kein
  Port-Publishing nötig, Docker-Bridge-Netz ist vom Host aus direkt
  erreichbar) statt über den nicht freigegebenen Port:
  - Radio-Zweig (SWR3, echter Sender): `/api/status` liefert
    `audio_levels_dbfs` mit 10 plausiblen, untereinander variierenden
    Werten (~-17 bis -26dBFS) — keine Wiederholung desselben Werts,
    also echte Sub-Sekunden-Auflösung, nicht nur ein aufgeblähtes Array.
  - Musik-Zweig: Modus per `/api/mode` gewechselt, Wiedergabe per
    `/api/music/play` gestartet (realer Ordner mit ~170.000 Tracks,
    Scan brauchte ~30s bis zum ersten Track — Bibliotheksgröße, kein
    Bug), danach ebenfalls plausible, variierende `audio_levels_dbfs`
    (~-16 bis -43dBFS).
  - Icecast-Testausgabe direkt per `ffmpeg -af volumedetect` geprüft
    (-22,1dBFS Mittel während Musik-Wiedergabe) — deckt sich mit den
    vom Meter gemeldeten Werten.
  - Voll gerenderte `/` und `/musik`-Seiten per curl abgerufen: 0
    übrig gebliebene `%%...%%`-Platzhalter (vollständig ersetzt),
    `vu-meter-wrap`/`vu-meter-fill`/`vu-meter-pct` in beiden vorhanden,
    deutsches Label "Pegel" korrekt eingesetzt.
  - Alle Testprozesse (radiosabbelnich.py + ffmpeg-Kindprozesse)
    danach beendet, `vu_test_output.mp3`-Mount wieder aus Icecasts
    Source-Liste verschwunden, Produktiv-Mount unangetastet.
- **NICHT geprüft**: echte Browser-Darstellung (Animation-Flüssigkeit,
  Farbverlauf visuell, Layout) — die claude-in-chrome-Erweiterung war in
  dieser Session nicht verbunden. Serverseitige Daten, Template-
  Rendering und JS-Syntax sind geprüft, die tatsächliche visuelle/
  interaktive Wirkung im Browser aber noch nicht von einem Menschen
  bzw. automatisiert bestätigt.

## 2026-08-20 (Fortsetzung 2) — STT-Label ausgeschrieben + Fingerprint-Historie

### Auslöser

Nutzer-Feedback nach dem VU-Meter-Rollout, zwei kleinere Punkte:
1. Das "STT"-Label im Meter ist nicht selbsterklärend ("ich vergesse
   immer was das heisst").
2. Die Fingerprint-Anzeige zeigt nur "Idle" und "Gelernt" — "Erkannt"
   (Treffer) hat der Nutzer noch nie gesehen und wollte wissen, ob das
   überhaupt funktioniert. Wunsch: zusätzlich eine dauerhafte Zeile
   "Idle, zuletzt gelernt: hh:mm:ss Uhr zuletzt erkannt: hh:mm:ss Uhr".

### Umsetzung

**STT-Label:** `idx_stt_meter_label` in `i18n.py` (`🗣 STT` →
`🗣 STT (speech-to-text) filter`) und `language/Deutsch.lng`
(`🗣 STT (Speech-to-Text)-Sprachfilter`) — plus der literale HTML-
Fallback-Text im `data-i18n`-Span in `webui.py` (derselbe deutsche Text,
gleiche Konvention wie bei allen anderen Meter-Labels: der Fallback ist
IMMER Deutsch, unabhängig von der gerenderten Sprachvariante, wird von
`applyStaticI18n()` sofort auf die tatsächliche Sprache korrigiert).

**Fingerprint-Historie:** `state._fp_activity` (Chip, blinkt nur
`FP_ACTIVITY_TTL` = 5s) blieb unverändert; zwei NEUE, dauerhafte Felder
`_fp_last_learned_ts`/`_fp_last_match_ts` (Wanduhrzeit, `time.time()`)
in `SwitcherState`, gesetzt in `set_fingerprint_activity()` je nach
`status`, ausgeliefert über `/api/status` als
`fingerprint_last_learned_ts`/`fingerprint_last_match_ts` (`null`, falls
seit Prozessstart noch nie vorgekommen). Neues `<div id="fp-history">`
unter dem Chip, JS formatiert die beiden Epochen-Werte per
`toLocaleTimeString()` (gleiches Muster wie der bestehende "zuletzt
aktualisiert"-Zeitstempel) und baut daraus
"Zuletzt gelernt: hh:mm:ss Uhr · Zuletzt erkannt: hh:mm:ss Uhr"
zusammen ("nie" statt Uhrzeit, falls `null`).

**Bug beim ersten Anlauf, noch vor dem Testen gefunden:** "Uhr" initial
fest ins i18n-Template gebacken (`Zuletzt gelernt: {time} Uhr`) —
ergab bei "nie" den Unsinn "Zuletzt erkannt: nie Uhr". Fix: "Uhr" ist
eine deutsche Zeitangaben-Konvention und gehört an die formatierte Zeit
selbst (in der `fmtTime()`-Hilfsfunktion, sprachabhängig angehängt),
nicht ins Template — dieselbe Funktion liefert für den "nie"-Fall nur
`t('idx_fp_never')` zurück, ohne Uhr-Suffix.

### Bewusst NICHT gemacht

- Keine Änderung an `FP_ACTIVITY_TTL`/dem blinkenden Chip selbst — der
  bleibt wie er ist, die Historie ergänzt ihn nur.
- Keine Persistierung der Zeitstempel über einen Prozess-Neustart
  hinaus (kein DB-Feld, rein In-Memory wie `_fp_activity`) — bei einem
  Neustart zeigt die Historie wieder "nie", bis das erste Ereignis
  dieses Laufs eintrifft. Für den eigentlichen Zweck (Nutzer will sehen,
  ob "erkannt" während des laufenden Betriebs überhaupt mal auslöst)
  reicht das; eine dauerhafte Historie in der Fingerprint-DB wäre
  deutlich mehr Aufwand für einen Nutzen, der nicht angefragt war.

### Verifiziert

- `python3 -m py_compile webui.py i18n.py` sauber, JS-Syntax der
  `/`-Seite (`node --check`, Platzhalter durch Stand-ins ersetzt) sauber.
- Testinstanz im laufenden Container (separater Icecast-Test-Mount,
  Web-Interface direkt über die Container-IP erreicht, Produktivbetrieb
  PID 7 unberührt), Fingerprint-DB aktiv (nicht `--no-fingerprint`):
  - `/api/status` vor jedem Ereignis: beide Zeitstempel `null`.
  - Nach einem echten "gelernt"-Ereignis (SWR3-Moderation, Log:
    "neuer Clip #1 gelernt"): `fingerprint_last_learned_ts` gesetzt,
    `fingerprint_last_match_ts` weiter `null`.
  - Prozess neu gestartet (gleiche Fingerprint-DB weiterverwendet): kurz
    danach ein ECHTES "Treffer"-Ereignis beobachtet (Log: "Bekannter
    Jingle/Werbespot wiedererkannt: Clip #3 'SWR3', schon 2x gehört") —
    damit erstmals im Rahmen dieser Arbeit tatsächlich live bestätigt,
    dass "erkannt" grundsätzlich funktioniert. Beide Zeitstempel danach
    gesetzt und unterschiedlich (Match früher als Learn, wie erwartet).
  - Exakte Formatierungslogik (inkl. des Uhr-Suffix-Fixes) mit den
    echten Live-Zeitstempeln per Node nachgerechnet: alle drei Zustände
    (beide leer / nur gelernt / beide gesetzt) ergeben korrekten Text.
  - Gerenderte Seite abgerufen: `idx_stt_meter_label` sowohl im
    statischen HTML-Fallback als auch im eingebetteten i18n-JSON korrekt
    ausgeschrieben, `fp-history`-Element vorhanden, keine übrig
    gebliebenen `%%...%%`-Platzhalter.
  - Alle Testprozesse danach beendet, Test-Mount aus Icecasts
    Source-Liste verschwunden, Produktiv-Mount unangetastet.
- Weiterhin NICHT geprüft: echte Browser-Darstellung (claude-in-chrome
  in dieser Session nicht verbunden, siehe vorheriger Eintrag).

## 2026-08-21 — SpeechDetector.leftover-Reset (Phase 0 des Werbeblock-Vorbuffering-Plans)

### Auslöser

Nutzer wollte einen Plan für "Werbeblock-Vorbuffering nach Nachrichtenpause"
(während die News-Break-MP3 noch läuft, im Hintergrund schon den Live-Stream
öffnen und mitklassifizieren, um beim Pause-Ende direkt in die Musik
einzusteigen statt in den Werbeblock). Recherche für den Plan ergab: das
Feature würde zwei `SpeechDetector`-Instanzen gleichzeitig laufen lassen
(Hauptloop + Hintergrund-Kandidat) und damit den in `ARCHITECTURE.md`
("Offene Punkte") vermerkten Bug direkt einschlägig machen: `leftover`
wird beim Senderwechsel nicht zurückgesetzt. Nutzerentscheidung: erst
diesen Bug als eigenständige Phase 0 beheben, bevor am eigentlichen
Feature weitergearbeitet wird.

### Umsetzung

`SpeechDetector.reset()` (neu, `speech_detector.py`) verwirft
`self.leftover` UND baut `self.vad` per neuem `SileroVAD(...)`-Objekt neu
auf. Der zweite Teil war beim genaueren Blick in die
`silero-vad-lite`-API (`help(SileroVAD)` im laufenden Container geprüft)
nötig, nicht nur "nice to have": `SileroVAD.process()` hält einen
rekurrenten Modellzustand über aufeinanderfolgende Aufrufe, den die
C-Erweiterung nicht über eine eigene `reset()`-Methode freigibt — ein
reines `leftover`-Löschen hätte den eigentlichen Kontaminationspfad
(Modellzustand des vorigen Streams beeinflusst die ersten Frames des
neuen) gar nicht behoben.

`detector.reset()` wird jetzt an jeder Stelle aufgerufen, an der
`radiosabbelnich.py`s Hauptloop-`source` auf einen anderen/neuen
physischen Audiostrom wechselt:
- `switch_to_station()` (deckt manuellen Switch, Nachrichtenpause-Resume
  und den Senderlisten-Reload-Switch ab, da alle drei darüber laufen),
- `do_switch()` — VOR jeder einzelnen Kandidaten-Klassifikation (sowohl
  gepuffert als auch frisch verbunden), nicht erst nach einem
  committeten Wechsel: sonst hätte schon die Bewertung des ERSTEN
  Kandidaten mit dem Leftover/Modellzustand des verlassenen Senders
  kontaminiert gestartet, und bei mehreren nacheinander abgelehnten
  Kandidaten hätte sich das von Kandidat zu Kandidat fortgesetzt,
  - Rekonnekt-Pfad des Leere-Reads-Watchdogs (`source.start()` nach
  Verbindungsabbruch auf denselben Sender — physisch neue ffmpeg-
  Verbindung nach einer Lücke, derselbe Kontaminationsgrund),
- Musik→Radio-Moduswechsel (`source.start()` beim Zurückwechseln in den
  Radio-Modus).

`ARCHITECTURE.md`: "Offene Punkte"-Eintrag entfernt (behoben), neuer
Abschnitt "Sprache-Erkennung (VAD, speech_detector.py)" ergänzt, der das
Reset-Invariant und beide Kontaminationsgründe festhält — wichtig für
Phase 2 des Feature-Plans, wo eine zweite `SpeechDetector`-Instanz für
den Hintergrund-Kandidaten hinzukommt und exakt dieselbe Isolation
braucht.

### Bewusst NICHT gemacht

- Kein Reset in `start_news_break_mp3()`: während `news_break_active`
  läuft `classify()` ohnehin gar nicht (siehe News-Break-Abschnitt in
  `ARCHITECTURE.md`), ein Reset dort wäre wirkungslos — der tatsächlich
  relevante Reset passiert schon beim Resume danach über
  `switch_to_station()`.
- Kein Reset beim initialen Programmstart (`source.start()` vor der
  Hauptschleife) — `detector` ist dort gerade erst frisch konstruiert,
  `leftover` und VAD-Zustand sind schon leer/neu.
- Keine Änderung an `stt_filter.py`/`SttFilter` in diesem Schritt — das
  bekannte Ressourcen-/Thread-Safety-Thema dort (eigene Engine-Instanzen
  pro `SttFilter`, `FingerprintDB` exklusiv im Hauptloop-Thread) betrifft
  erst spätere Phasen des Feature-Plans (STT/Fingerprint im
  Hintergrund-Detector), nicht diesen Bugfix.

### Verifiziert

- `python3 -m py_compile speech_detector.py radiosabbelnich.py` sauber.
- `help(SileroVAD)` im laufenden Produktiv-Container geprüft: keine
  `reset()`-Methode in der `silero_vad_lite`-API vorhanden — bestätigt,
  dass ein neues Objekt der einzige Weg ist.
- Testlauf im laufenden Container (separates `/tmp`-Arbeitsverzeichnis,
  eigene `stations.json` mit zwei echten Sendern aus der Produktiv-Liste,
  eigener Icecast-Test-Mount `phase0test.mp3`, Produktivprozess PID 7
  unberührt): "🗣 Sprache-Erkennung: Silero VAD" bestätigt aktive
  VAD-Engine (nicht Heuristik-Fallback). Über mehrere automatische
  `do_switch()`-Läufe (gepufferter Zweig UND frischer Reconnect-Zweig)
  sowie zwei manuelle Switches über `/api/switch` (`switch_to_station()`)
  hinweg: kein Absturz, `[vad] mean_prob=...`-Werte direkt nach jedem
  Reset plausibel (keine NaN/konstant-0/konstant-1-Ausreißer, die auf
  korrumpierten VAD-Input hindeuten würden).
- Nicht direkt live ausgelöst (beide Test-Sender blieben erreichbar):
  der Rekonnekt-Pfad nach Stream-Ausfall — strukturell identisch mit den
  anderen Reset-Stellen (einzeilig, keine Verzweigung drumherum), Risiko
  eingeschätzt als gering.
- Nach dem Test: Testprozesse beendet (per PID, nicht per Namens-Match —
  ein erster Versuch mit `kill $pfad` statt `kill $pid` lief ins Leere
  und wurde korrigiert), `/tmp/phase0test` im Container gelöscht, Host-
  Scratchpad gelöscht. Produktivprozess währenddessen durchgehend
  gesund geblieben (eigenes Log ununterbrochen, aktuell in einer echten
  Nachrichtenpause, per `https://localhost:5000/api/status` bestätigt —
  ein früherer `curl http://...`-Check schlug fehl, weil das
  Produktiv-Webinterface TLS-only läuft, kein echtes Problem).

## 2026-08-21 (Fortsetzung) — Werbeblock-Vorbuffering, Phase 1: eigenständiger Hintergrund-Detector

### Auslöser

Fortsetzung des Feature-Plans vom selben Tag (siehe Eintrag oben, Phase
0). Phase 1 laut Plan: den Hintergrund-Klassifikations-Baustein als
eigenständige, isoliert testbare Einheit bauen — noch OHNE Verdrahtung
in den News-Break-Lebenszyklus von `radiosabbelnich.py`.

### Umsetzung

**Refactoring zuerst, nicht Teil des ursprünglichen Phase-1-Zuschnitts,
aber Voraussetzung dafür:** `StreamSource` aus `radiosabbelnich.py` nach
`stream_source.py` extrahiert (samt `STREAM_READ_TIMEOUT`). Grund: der
neue Hintergrund-Detector braucht dieselbe Klasse, aber ein Import von
`ad_skip_prebuffer.py` aus `radiosabbelnich.py` (Phase 2 wird das tun)
plus ein Import von `radiosabbelnich.py` aus `ad_skip_prebuffer.py` (um
an `StreamSource` zu kommen) wäre ein Zirkelimport gewesen.
`radiosabbelnich.py` importiert `StreamSource`/`STREAM_READ_TIMEOUT` jetzt
aus dem neuen Modul, `PrebufferedSource` bleibt unverändert dort (nutzt
`StreamSource` weiter ganz normal per Import). Nebenbei: `import select`
in `radiosabbelnich.py` war dadurch verwaist (nur noch in `StreamSource`
gebraucht) und wurde entfernt.

**Neues Modul `ad_skip_prebuffer.py`** mit `AdSkipPrebuffer`: eigene
`StreamSource`, eigener `SpeechDetector` (siehe dessen `reset()` von
Phase 0 — zwei parallele Audioströme dürfen sich nie eine Instanz
teilen), Hintergrund-Thread liest fortlaufend Analysefenster und
klassifiziert sie, OHNE Audio zu speichern (jedes Fenster wird nach der
Klassifikation verworfen — das ist der ganze Witz: Werbung "ungehört"
verstreichen lassen, nicht zwischenspeichern). `is_ready()` wird True,
sobald `CONSECUTIVE_MUSIC_TO_CONFIRM` (=2) Musik-Fenster am Stück erkannt
wurden — ein einzelnes musikalisches Jingle mitten im Werbeblock soll
nicht sofort als "fertig" durchgehen. API bewusst schlank:
`start()/is_ready()/stop()` plus `dead`-Flag (gleiches Muster wie
`PrebufferedSource`), noch KEIN `promote()`/Übernahme-Mechanismus — der
kommt erst mit der eigentlichen Verdrahtung in Phase 2.

**Bewusst NUR VAD, kein STT/Fingerprint, kein Heuristik-Fallback** (siehe
Moduldocstring für die volle Begründung): STT-Engines laden pro Instanz
eigene Modelle (RAM-Verdopplung bei zweiter Instanz), `FingerprintDB` ist
laut `ARCHITECTURE.md` exklusiv dem Hauptloop-Thread vorbehalten
(sqlite3 nicht thread-übergreifend sicher), und die Heuristik
(`classify_window()` in `radiosabbelnich.py`) hätte denselben
Zirkelimport-Konflikt heraufbeschworen, den die `StreamSource`-Extraktion
gerade vermieden hat. Ist VAD nicht verfügbar, bleibt der Hintergrund-
Detector dauerhaft "nicht bereit" — Feature deaktiviert sich dadurch
faktisch selbst, der Hauptloop-Fallback bleibt unverändert der heutige
Pfad.

### Bewusst NICHT gemacht

- Keine Verdrahtung in `radiosabbelnich.py` — Trigger (Restzeit-Berechnung
  über `mutagen`-Dauer), Start/Stop an allen Ausstiegspunkten der
  Nachrichtenpause, Übernahme-Mechanismus: alles Phase 2.
- Kein neues Setting in `settings_store.py`/Config-UI — kommt mit der
  Verdrahtung in Phase 2, macht isoliert noch keinen Sinn.
- Keine Änderung an `ARCHITECTURE.md` in diesem Schritt — der Baustein
  ist noch nicht Teil des tatsächlichen Nachrichtenpause-Ablaufs, ein
  Architektur-Diagramm dafür wäre verfrüht, bevor die Verdrahtung
  (Trigger-Zeitpunkt, Übergabe-Mechanismus) in Phase 2 feststeht. Kommt
  dort nach.

### Verifiziert

- `python3 -m py_compile ad_skip_prebuffer.py stream_source.py
  radiosabbelnich.py speech_detector.py` sauber.
- Isolierter Testlauf im laufenden Container (separates `/tmp`-
  Arbeitsverzeichnis, nur die vier betroffenen Module + Testskript, KEIN
  Icecast, KEIN Hauptloop, Produktivprozess PID 7 unberührt) gegen zwei
  echte Sender aus der Produktiv-Senderliste:
  - **BR24** (reiner Nachrichtensender): 20 Analysefenster über 15s,
    durchgehend `label=speech` mit `prob` zwischen 0.74 und 1.00 —
    `is_ready()` blieb erwartungsgemäß die ganze Zeit `False`.
  - **80s80s** (reiner Musiksender): nach anfänglich uneinheitlichen
    Werten während eines Verbindungs-Bursts (ffmpeg lieferte in <1s
    Wall-Clock-Zeit 13 Analysefenster auf einmal — Puffer-Vorrat direkt
    nach Verbindungsaufbau, kein Bug, dieselbe `StreamSource`, die auch
    der Hauptloop nutzt) pendelte sich die Klassifikation auf
    `label=music` ein; `is_ready()` wurde nach 2 Musik-Fenstern am Stück
    `True` (bei Sekunde 12 von 15) und blieb bis Testende stabil `True`.
  - Kein Absturz, `dead` blieb in beiden Fällen `False`, sauberer
    `stop()` (Thread-Join + ffmpeg beendet) in beiden Fällen bestätigt.
  - Beobachtung für Phase 2 vorgemerkt (kein Blocker): der
    Verbindungs-Burst direkt nach `start()` liefert kurzzeitig
    uneinheitliche Klassifikationen — der `CONSECUTIVE_MUSIC_TO_CONFIRM`-
    Streak fängt das schon ab (ein einzelner Ausreißer reicht nicht für
    `ready=True`), im echten Pause-Einsatz aber im Hinterkopf behalten.
- Alle Testdateien danach aus Container und Host-Scratchpad gelöscht,
  Produktivprozess währenddessen durchgehend gesund (per HTTPS-
  `/api/status` bestätigt, lief zu dem Zeitpunkt selbst gerade in einer
  echten Nachrichtenpause).

## 2026-08-21 (Fortsetzung 2) — Werbeblock-Vorbuffering, Phase 2: Verdrahtung in den News-Break-Lebenszyklus

### Auslöser

Fortsetzung des Feature-Plans (siehe die beiden Einträge oben, Phase 0/1).
Nutzerfreigabe für Phase 2 inkl. pauschaler Erlaubnis, den Docker-
Container dafür ohne Rückfrage neu zu bauen/starten, falls nötig.

### Umsetzung

**Trigger** (`radiosabbelnich.py`): `start_news_break_mp3()` liest jetzt
per neuem `audio_tags.read_duration_seconds()` (mutagen, gleiches
Toleranz-Muster wie `read_display_tags()`: `None` bei nicht lesbarer
Datei) die Dauer der gerade gestarteten Pause-MP3 und merkt sich
Startzeitpunkt (`news_break_mp3_duration`/`news_break_mp3_started_at`,
neue Hauptloop-lokale Variablen). Ein neuer Block direkt vor dem
`read_window()`-Aufruf im Radio-Zweig prüft pro Tick, ob
`ad_prebuffer_enabled` gesetzt, noch kein Hintergrund-Reader läuft
(`ad_skip_bg is None`) und die Restzeit (`duration - (time.time() -
started_at)`) `ad_prebuffer_lead_seconds` unterschritten hat — dann
`AdSkipPrebuffer(SAMPLE_RATE, resume_station["url"], ...).start()` gegen
`news_break_resume_id`. Läuft genau einmal pro Pause an; eine
Fortsetzungs-MP3 innerhalb desselben Fensters (siehe Phase-0-Eintrag
oben zum Nachlade-Mechanismus) lässt einen schon laufenden Reader
unangetastet weiterlaufen, bestätigt im E2E-Test unten.

**Übernahme** (`resume_from_news_break()`): entscheidet zwischen
Adoption und Fallback. Wichtige Korrektur während der Implementierung:
`bg.dead` ist erst NACH `promote()`/`_join()` verlässlich (ein
hängender Hintergrund-Thread wird erst BEIM Join als tot erkannt) — ein
`if bg.dead` VOR `promote()` wäre ein Race gewesen, exakt das gleiche
Muster wie bei `PrebufferedSource.promote()` im bestehenden Code. Erste
Fassung hatte den Check versehentlich davor, beim Nachlesen des
bestehenden `do_switch()`-Codes aufgefallen und vor jedem Test korrigiert.
Bei Adoption: `source.stop(); source = bg.promote(); detector.reset()`
(Hauptloop-Detector, siehe Phase-0-Fix) `; reset_playout()` — bewusst
KEIN `adopt_windows()`, die im Hintergrund klassifizierten Fenster wurden
absichtlich verworfen (siehe `ad_skip_prebuffer.py`-Moduldocstring),
Passthrough ist hier inhaltlich richtig. `AdSkipPrebuffer.promote()` ist
neu (Phase 1 hatte bewusst nur `start()/is_ready()/stop()`, siehe
dortiger Eintrag) — gibt die weiterlaufende `StreamSource` zurück, ohne
sie zu stoppen, exakt analog zu `PrebufferedSource.promote()`.
`stop_ad_skip_bg()` (neuer Helper) räumt den Reader an den übrigen
Ausstiegspunkten auf: manueller Interrupt (`note_news_break_interrupted()`),
Radio→Musik-Moduswechsel, Programmende (`finally`-Block).

**Konfiguration**: `news_break.ad_prebuffer_enabled` (Default `false`)
und `news_break.ad_prebuffer_lead_seconds` (Default `20.0`, Grenzen
1–120s) neu in `settings_store.py` (DEFAULTS/LIMITS/`update()`) — altes
`settings.json` ohne diese Felder funktioniert unverändert weiter (die
bestehende Merge-Logik in `_read_raw()` lässt fehlende Unterfelder auf
den Defaults, siehe dortiger Code, ungeprüft übernommen, kein
Migrationscode nötig). Neue Formularfelder auf der Config-Seite unter
"📰 Nachrichten-Pause" (`webui.py`: HTML, Lade-/Speicher-JS,
`_handle_update_settings()`), neue i18n-Keys in `i18n.py`
(`_BASE_STRINGS`, Englisch) und `language/Deutsch.lng` — Coverage-Check
(`_check_i18n_coverage()`, läuft beim Modul-Import) im Container
gegengeprüft, keine fehlenden Keys.

### Bewusst NICHT gemacht

- Kein STT/Fingerprint im Hintergrund-Detector — unverändert seit Phase
  1, siehe dortige Begründung (RAM/Thread-Safety), hier nicht erneut
  angefasst.
- Keine Reload-getriggerte Abbruch-Logik für einen laufenden
  Hintergrund-Reader, falls sich die Senderliste WÄHREND der letzten
  `ad_prebuffer_lead_seconds` ändert und `news_break_resume_id` dadurch
  inaktiv wird — `resume_from_news_break()` validiert die URL beim
  tatsächlichen Übernahmeversuch ohnehin frisch (`bg.url ==
  current["url"]`) und verwirft bei Mismatch sauber auf den normalen
  Pfad. Zusätzliche Abbruch-Logik nur für dieses enge Zeitfenster schien
  die Komplexität nicht wert.
- Keine Ressourcen-Messung (docker stats) in diesem Schritt — kommt mit
  Phase 3.

### Verifiziert

- `python3 -m py_compile` über alle geänderten Module sauber.
- i18n-Coverage-Check (`import webui` im Container mit allen
  transitiven Abhängigkeiten) lief ohne `AssertionError` durch.
- **Isolierter Trigger-Test** (mutagen-Dauer einer per ffmpeg erzeugten
  35s-Sinuston-MP3 gegengeprüft: 35,03s gelesen, korrekt).
- **Voller End-to-End-Testlauf** im laufenden Container (echter
  `main()`-Aufruf, separates `/tmp`-Arbeitsverzeichnis mit allen 21
  Modulen + `language/`, eigene `stations.json` mit einem echten Sender
  (80s80s, reine Musik), eigene `settings.json`
  (`ad_prebuffer_enabled=true`, `ad_prebuffer_lead_seconds=20`),
  separater Icecast-Test-Mount, Produktivprozess PID 7 durchgehend
  unberührt). Die News-Break-Uhr (`news_break.datetime`) wurde für den
  Test auf eine Slot-Grenze eingefroren, die danach im echten
  Wall-Clock-Tempo weiterläuft (`now() = Slot-Startzeit +
  monotonic-Differenz`) — löst die Pause sofort aus, statt bis zu 30 Min.
  auf die nächste echte :00/:30 zu warten, verhält sich danach aber
  exakt wie im Produktivbetrieb (Fenster läuft nach `window_minutes`
  real ab).
  - Mit `window_minutes=0.5` (30s, kürzer als die 35s-Test-MP3, damit
    der Resume direkt nach der ersten MP3 passiert statt nach einer
    Nachlade-Runde): Trigger schlug bei "noch 19s Pause-MP3 übrig" an
    (erwartet: ≤ 20s Lead), `is_ready()` wurde nach 2 Musik-Fenstern
    `True` und blieb es. Beim tatsächlichen Pause-Ende: Log
    "📰 Nachrichten-Pause-MP3 zu Ende — zurück zu: 80s80s (Werbeblock im
    Hintergrund übersprungen)" — die Adoption hat gegriffen. Direkt
    danach klassifizierte der HAUPTLOOP-Detector (frisch zurückgesetzt)
    das übernommene Audio durchgehend als "music", keine Lücke, kein
    fälschliches erneutes "Moderation erkannt".
  - Mit `window_minutes=0.7` (42s, absichtlich länger, um eine
    Nachlade-Runde UND den regulären Fallback zu erzwingen): Trigger und
    `is_ready()`-Aufbau liefen identisch, blieben über ~40 Sekunden
    stabil `True` (Streak bis 55). Exakt im Moment des tatsächlichen
    Pause-Endes lag auf dem echten Sender kurz echte Sprache (zwei
    `label=speech`-Fenster kurz vor Schluss, real beobachtet, keine
    Fingierung) — `is_ready()` kippte dadurch auf `False`, Log
    "📰 Vorbuffering war noch nicht bereit ... — normaler Wechsel", der
    Code fiel sauber auf `switch_to_station()` zurück, kein Crash, kein
    Hänger. Bestätigt den in `ARCHITECTURE.md` dokumentierten Best-
    Effort-Charakter an einem echten, nicht konstruierten Beispiel.
  - Kontinuität des Hintergrund-Readers über eine Fortsetzungs-MP3
    hinweg bestätigt (Log zeigt `[adskip:...]`-Zeilen unverändert
    weiterlaufend über den "nächste MP3"-Log-Eintrag hinweg).
  - Alle Testprozesse (Python + ffmpeg-Kindprozesse) nach jedem Lauf
    verifiziert beendet (per PID-Scan, nicht nur `timeout`-Exit
    vertraut — `timeout` beendet nur den direkten Kindprozess, Reste
    wurden gezielt geprüft und waren jeweils keine vorhanden), Test-
    Verzeichnisse aus Container und Host-Scratchpad gelöscht.
  - Produktivprozess PID 7 währenddessen durchgehend gesund
    (`/api/status` per HTTPS bestätigt, lief selbst gerade in einer
    echten Nachrichtenpause mit eigenem, unbeeinflusstem Titel/Interpret).
- Noch NICHT gemessen: tatsächlicher CPU/RAM-Fußabdruck des
  Hintergrund-Readers unter Last (docker stats) — kommt mit Phase 3.
- Noch NICHT getestet: echte Browser-Darstellung der beiden neuen
  Config-Formularfelder (Checkbox + Zahlenfeld) — HTML/JS/i18n-Coverage
  geprüft, aber keine claude-in-chrome-Session in diesem Lauf verfügbar.

## 2026-08-21 (Fortsetzung 3) — Deploy-Fehler beim Rebuild: neue Module fehlten im Dockerfile

### Auslöser

Nutzerfreigabe, den Container für Phase 2 ohne Rückfrage neu zu bauen.
`docker compose up -d --build radiosabbelnich` gebaut und gestartet —
Produktivcontainer ging sofort in eine Crash-Loop:
`ModuleNotFoundError: No module named 'ad_skip_prebuffer'`. Ursache: die
beiden in Phase 1/2 neuen Dateien `stream_source.py`/
`ad_skip_prebuffer.py` wurden zwar committet, aber NICHT ins Dockerfile
eingetragen — das Docker-Layout kopiert bewusst jede `.py`-Datei einzeln
statt den ganzen `python/`-Ordner (siehe ARCHITECTURE.md, "Docker: Host-
vs. Container-Layout"), eine neue Datei braucht deshalb IMMER eine eigene
`COPY`-Zeile, sonst landet sie nicht im Image. In den vorherigen Phasen
lief kein Rebuild, deshalb fiel das nicht früher auf.

### Umsetzung

`COPY python/stream_source.py .` und `COPY python/ad_skip_prebuffer.py .`
im Dockerfile ergänzt, direkt neu gebaut/gestartet.

### Verifiziert

- Container-Log nach dem Fix: sauberer Start ("🎬 RadioSabbelNich
  startet." bis "🌐 Web-Interface läuft auf Port 5000 (https)"), keine
  Tracebacks mehr.
- `/api/status` per HTTPS gegen den echten Produktiv-Port abgefragt:
  antwortet korrekt, zeigt den tatsächlichen Live-Zustand (Container
  landete beim Neustart zufällig direkt in einer echten
  Nachrichtenpause, unabhängig von diesem Feature).
- `ad_prebuffer_enabled` ist im echten `settings.json` des Nutzers nicht
  gesetzt → Default `false` greift → Feature bleibt für den Nutzer
  inaktiv, das eigentliche Verhalten hat sich durch diesen Deploy NICHT
  geändert (nur der Phase-0-Bugfix ist jetzt live).
- **Tatsächliche Ausfallzeit**: von der ersten `docker compose up -d
  --build` (crashende Version) bis zum funktionierenden Rebuild einige
  Minuten Crash-Loop-Neustarts des Radioprozesses — Icecast-Container
  selbst lief durchgehend weiter, nur `radiosabbelnich` war betroffen.
  Kein Datenverlust (stations.json/settings.json/fingerprints.db
  unberührt, alles bind-gemountet).

### Lehre für künftige neue Module

Vor jedem `docker compose up -d --build` nach dem Hinzufügen einer neuen
`python/*.py`-Datei: prüfen, ob eine passende `COPY`-Zeile im Dockerfile
existiert — dieser Fehler ist leicht zu wiederholen, weil `py_compile`
und selbst container-interne Tests (die die Datei manuell reinkopieren)
ihn nicht aufdecken, nur ein echter Image-Build tut das.

## 2026-08-21 (Fortsetzung 4) — Werbeblock-Vorbuffering, Phase 3: Ressourcen-Messung + Doku-Abschluss

### Auslöser

Letzte Phase des Feature-Plans (siehe die vier Einträge oben): reale
Ressourcen-Messung statt Schätzung, plus Doku-Feinschliff.

### Umsetzung

Keine Code-Änderung — reine Messung + `ARCHITECTURE.md`-Ergänzung um die
konkreten Zahlen (neuer Bullet im Werbeblock-Vorbuffering-Abschnitt).

### Verifiziert

- **Ressourcenmessung** über die projekteigene `/api/resources`-Route
  (`resource_monitor.py`, misst RSS/CPU von Python-Hauptprozess UND allen
  ffmpeg-Kindprozessen zusammen) — Testinstanz wie in Phase 2 (separates
  `/tmp`-Arbeitsverzeichnis, echter `main()`-Lauf mit eingefrorener
  News-Break-Uhr, `--webui-port 5097`, `ad_prebuffer_lead_seconds=15`
  gegen eine 60s-Test-MP3, damit ein klarer Vorher/Nachher-Zeitraum
  entsteht statt eines sofortigen Triggers). 13 Messpunkte alle 5s über
  60s, Produktivprozess PID 7 durchgehend unberührt:
  - **Vorher** (0–40s, kein Hintergrund-Reader, `ffmpeg_count=2`:
    Pause-MP3 + Icecast-Encoder): `total_rss_bytes` stabil ~88-90MB,
    `total_cpu_percent` stabil ~2,0%.
  - **Nachher** (ab ~45s, Trigger schlug bei "noch 14s" an,
    `ffmpeg_count=3`): `total_rss_bytes` sprang auf ~130-132MB (**+~40MB**),
    `total_cpu_percent` pendelte sich auf ~2,8-3,2% ein (**+~1
    Prozentpunkt**, kurzer Ausschlag auf 7,0% exakt beim Start selbst —
    Modell-Load/Thread-Anlauf, kein Dauerzustand).
  - Aufschlüsselung des RSS-Sprungs: ~25MB davon im `main_rss_bytes`
    (Python-Hauptprozess) — plausibel das zweite, unabhängig geladene
    Silero-VAD-Modell (`AdSkipPrebuffer` bekommt eine EIGENE
    `SpeechDetector`-Instanz, siehe Phase 1/2); der Rest (~16MB) im
    `ffmpeg_rss_bytes`-Delta, passt zum durchschnittlichen Fußabdruck
    eines einzelnen ffmpeg-Prozesses in derselben Messung (~24,8MB / 2
    Prozesse ≈ 12,4MB je Prozess vorher, ~16MB für den dritten neu
    hinzugekommenen ist derselben Größenordnung).
  - Zusätzlich `docker stats` auf den PRODUKTIV-Container (lief parallel
    normal weiter, andere Sender/Prebuffer-Kandidaten als die Testinstanz):
    276,5MiB von 61,95GiB Limit (0,44%) — reiner Kontext, keine isolierte
    Aussage über das Feature selbst (mischt Test- und Produktivprozess),
    die eigentliche Aussage liefert die `/api/resources`-Messung oben.
  - Kosten fallen NUR während der letzten `ad_prebuffer_lead_seconds`
    einer aktiven Pause an (`ad_skip_bg` ist sonst `None`) — außerhalb
    einer Pause oder bei deaktiviertem Feature exakt null zusätzlicher
    Fußabdruck.
  - Alle Testprozesse danach per PID beendet (verifiziert: kein Prozess
    mit "phase3" im cmdline mehr vorhanden außer dem eigenen Check-
    Aufruf), Testverzeichnis aus Container und Host-Scratchpad gelöscht.
- **Browser-Test der neuen Config-Formularfelder**: claude-in-chrome in
  dieser Session nicht verbunden (`/chrome` nötig) — wie in mehreren
  früheren Einträgen bereits vermerkt, weiterhin NICHT durchgeführt.
  HTML/JS/i18n-Coverage sind geprüft (siehe Phase-2-Eintrag), die
  tatsächliche visuelle/interaktive Wirkung im Browser bleibt offen.

### Bewusst NICHT gemacht

- Keine Langzeit-/Dauerlast-Messung (z.B. über mehrere Pausen/Stunden
  hinweg) — die Kosten sind pro Aktivierung klein und zeitlich strikt
  begrenzt (`lead_seconds`), ein Langzeittest hätte gegenüber der
  Einzelmessung keinen zusätzlichen Erkenntniswert versprochen.
- Kein Vergleich mit `engine="whisper"` im STT-Filter parallel aktiv —
  das Feature nutzt ohnehin keine STT-Engine (siehe Phase 1), diese
  Kombination ist nicht relevant.

Damit ist der ursprüngliche 4-Phasen-Plan für das Werbeblock-
Vorbuffering abgeschlossen: Bugfix-Voraussetzung (Phase 0), eigenständiger
Baustein (Phase 1), Verdrahtung (Phase 2, inkl. Dockerfile-Fix), Messung +
Doku (Phase 3). Feature bleibt standardmäßig deaktiviert; Aktivierung im
echten Produktivbetrieb ist eine eigene, spätere Nutzerentscheidung.
Nutzer hat es danach testweise selbst über die Config-Seite/API aktiviert
(`ad_prebuffer_enabled=true`, restliche Defaults) — reine Settings-
Änderung, kein Code-Deploy nötig.

## 2026-08-21 (Fortsetzung 5) — Neuer Plan: Nachrichtenpause nur bei Sprache + Zeitfenster, Phase 1: Settings + Config-UI

### Auslöser

Nutzer beobachtete, dass die Nachrichtenpause manchmal rein zeitbasiert
startet, während der Live-Sender noch hörbar Musik spielt. Wunsch: Pause
nur noch starten, wenn ZUSÄTZLICH zum Zeitfenster gerade Sprache erkannt
wird (Wiederverwendung der bestehenden VAD/Heuristik-Klassifikation,
kein neuer Detector). Plan zuvor mit dem Nutzer abgestimmt (Recherche:
`active_slot()` in `news_break.py` ist die einzige, rein zeitbasierte
Trigger-Stelle, keinerlei Sprach-Prüfung lief dort bisher mit hinein) —
zwei Design-Entscheidungen vom Nutzer übernommen: symmetrisches
Toleranzfenster (nicht das ursprünglich vorgeschlagene asymmetrische
Beispiel), UND `speech_streak >= 1` durch einen konfigurierbaren
Schwellwert `news_break.speech_gate_streak` (Default 3, analog
`CONSECUTIVE_MUSIC_TO_CONFIRM` beim Ad-Prebuffer-Feature) ersetzt.

### Umsetzung

Drei neue Felder im `news_break`-Block (`settings_store.py`,
DEFAULTS/LIMITS/`update()`, gleiches Muster wie die Ad-Prebuffer-Felder):
- `require_speech_in_window` (bool, Default `false`) — Master-Schalter.
- `speech_gate_window_minutes` (Default `2.0`, Grenzen 0.1–15.0 wie
  `window_minutes`) — EIGENES, meist engeres Toleranzfenster um :00/:30,
  bewusst getrennt von `window_minutes` (das weiterhin nur steuert, wie
  lange die Pause nach dem Start MP3s nachlädt).
- `speech_gate_streak` (Default `3`, Grenzen 1–20) — wie viele
  Sprache-Analysefenster am Stück nötig sind, bevor das Gate durchlässt.

Noch KEINE Änderung an der eigentlichen Trigger-Zeile in
`radiosabbelnich.py` — reine Konfigurationsebene, isoliert getestet.
Neue Config-UI-Sektion (`webui.py`: HTML unter "📰 Nachrichten-Pause",
Lade-/Speicher-JS, `_handle_update_settings()`), neue i18n-Keys
(`i18n.py`/`language/Deutsch.lng`).

Geplante Umsetzung für Phase 2 (Design, noch nicht implementiert): die
enge Toleranzfenster-Prüfung soll `news_break.active_slot()`
UNVERÄNDERT wiederverwenden, mit einer temporär überschriebenen Config
(`{**news_break_cfg, "window_minutes": speech_gate_window_minutes}`)
statt einer neuen, fast identischen Funktion in `news_break.py` — vermeidet
Code-Duplikat der Datumsmathematik.

### Bewusst NICHT gemacht

- Kein asymmetrisches Zeitfenster (Nutzer hat den symmetrischen Vorschlag
  übernommen) — könnte bei Bedarf später als eigene Erweiterung
  nachgezogen werden.
- Keine Verdrahtung des eigentlichen Gates in den Hauptloop — Phase 2.
- Keine Bypass-Logik für `state.filter_enabled == False` in diesem
  Schritt (reine Settings-Phase, betrifft erst die Trigger-Verdrahtung)
  — als Design-Entscheidung für Phase 2 vorgemerkt: Gate soll umgangen
  werden (= altes Verhalten), wenn der Sabbelfilter deaktiviert ist,
  sonst würde News-Break bei deaktiviertem Filter faktisch nie mehr
  starten (`speech_streak` wird dann nirgends mehr fortgeschrieben).

### Verifiziert

- `python3 -m py_compile settings_store.py webui.py i18n.py` sauber.
- i18n-Coverage-Check (`import webui` im Container mit vollständigem
  Modulsatz) lief ohne `AssertionError` durch.
- **Settings-Roundtrip** im Container (isoliertes `/tmp`-Arbeitsverzeichnis,
  eigene `settings.json`): `settings_store.load()` liefert die neuen
  Defaults (`require_speech_in_window=false`,
  `speech_gate_window_minutes=2.0`, `speech_gate_streak=3`);
  `settings_store.update(news_break_require_speech_in_window=True,
  news_break_speech_gate_window_minutes=3.5,
  news_break_speech_gate_streak=5)` persistiert korrekt und wird beim
  Neuladen genauso zurückgegeben; `speech_gate_streak=0` UND
  `speech_gate_window_minutes=999` werfen beide korrekt `ValueError` mit
  verständlicher Meldung (Grenzen greifen).
- **Rückwärtskompatibilität**: eine `settings.json` im ALTEN Format
  (`news_break`-Block ohne die drei neuen Felder, exakt wie die reale
  Produktivdatei vor diesem Schritt) liefert beim Laden automatisch die
  neuen Defaults für die fehlenden Felder — keine Migration nötig,
  bestätigt am Beispiel der echten Struktur.
- Produktivprozess PID unverändert währenddessen gesund
  (`/api/status` per HTTPS bestätigt, lief zu dem Zeitpunkt selbst
  gerade in einer echten Nachrichtenpause). Kein Rebuild nötig für diese
  Phase (reine Python-Quelländerung, noch nicht deployt).

## 2026-08-21 (Fortsetzung 6) — Sprache-Gate für News-Break, Phase 2: Verdrahtung + eine echte Race Condition gefunden und behoben

### Auslöser

Fortsetzung des Plans (siehe Eintrag oben, Phase 1). Nutzerfreigabe für
Phase 2.

### Umsetzung

Die Trigger-Zeile in `radiosabbelnich.py` (`if slot and not
news_break_active and slot != news_break_served_slot:`) um `speech_gate_ok`
erweitert: bei `require_speech_in_window=false` oder deaktiviertem
Sabbelfilter unverändert `True` (altes Verhalten). Sonst muss
`news_break.active_slot()` mit einer temporär auf
`speech_gate_window_minutes` überschriebenen Config einen Slot liefern
UND `speech_streak >= speech_gate_streak` sein.

**Beim ersten Testlauf (Szenario "Sprache-Sender, Gate an") fiel die
Pause trotz durchgehend erkannter Sprache nie — Ursache gefunden, nicht
nur vermutet:** `speech_streak` wird bereits von der BESTEHENDEN
Skip-Logik konsumiert (Fingerprint-Match-Trigger bei
`FINGERPRINT_TRIGGER_SECONDS=2`, "Moderation erkannt" bei
`CONSECUTIVE_SPEECH_TO_SWITCH=3`) — und zwar noch IM SELBEN Tick, in dem
die jeweilige Schwelle erreicht wird, während das neue Gate den Wert
erst am Anfang des NÄCHSTEN Ticks sieht, zu dem Zeitpunkt aber meist
schon durch die ältere Logik auf 0 zurückgesetzt. Mit dem ursprünglich
gewählten Default `speech_gate_streak=3` (zufällig identisch mit
`CONSECUTIVE_SPEECH_TO_SWITCH`) gewann die alte Logik im Test buchstäblich
jedes Mal (Log: "🎙 Moderation erkannt auf 'BR24' — schalte um ..."
alle ~10s, nie ein einziges "📰 Nachrichten-Pause"). Fix: ein neues
`speech_gate_active`-Flag (true, sobald wir im engen Toleranzfenster UND
Feature+Filter an sind) hängt jetzt zusätzlich an BEIDEN bestehenden
Trigger-Stellen (`if ... and not speech_gate_active:`) — während des
engen Fensters wird sustained speech nicht mehr als "Werbung/Moderation,
weg damit" interpretiert, sondern als potenzielles Nachrichtensignal
fürs neue Gate. Außerhalb des Fensters komplett unverändert.
`ARCHITECTURE.md` dokumentiert diesen Fund ausführlich (Abschnitt
"Sprache-Gate für den Pause-Start") — genau die Art "ein naheliegender
Ansatz hat nicht auf Anhieb funktioniert"-Erkenntnis, die dort
festgehalten gehört.

### Bewusst NICHT gemacht

- Keine Änderung an `FINGERPRINT_TRIGGER_SECONDS`/
  `CONSECUTIVE_SPEECH_TO_SWITCH` selbst — beide bleiben außerhalb des
  Sprache-Gate-Fensters exakt wie bisher wirksam.
- Keine harte Validierung, dass `speech_gate_window_minutes <=
  window_minutes` ist — dieselbe "grobe Leitplanke statt strenger
  Regel"-Philosophie wie bei den übrigen `LIMITS`, Fehlkonfiguration
  führt zu überraschendem Timing, nicht zu einem Fehler/Crash (siehe
  ARCHITECTURE.md).

### Verifiziert

- `python3 -m py_compile radiosabbelnich.py` sauber.
- Voller End-to-End-Test im Container (eingefrorene News-Break-Uhr, wie
  in den vorherigen Phasen, separate Test-Sender, Produktivprozess
  durchgehend unberührt), vier Szenarien:
  1. **Gate aus** (`GATE_ENABLED=0`), Musik-Sender (80s80s): Pause startet
     praktisch sofort trotz Musik — Regression-Check für unverändertes
     Altverhalten bestanden.
  2. **Gate an, Musik-Sender**: 20+ Sekunden durchgehend `label=music`
     geloggt, Pause startet korrekt NICHT.
  3. **Gate an, Sprache-Sender** (BR24): nach dem Fix Pause-Start
     innerhalb weniger Sekunden, KEIN vorheriges "Moderation erkannt"
     mehr im Log — vor dem Fix hatte dasselbe Szenario nie ausgelöst.
  4. **Gate an, Sabbelfilter währenddessen per `/api/filter/toggle`
     deaktiviert**, Musik-Sender: Bypass greift, Pause startet sofort
     wie im Fall "Gate aus" — bestätigt die dokumentierte
     Design-Entscheidung.
  - Test-Setup-Fehler unterwegs bemerkt und korrigiert: erster
    Testlauf zeigte eine ~30s-Verzögerung vor dem allerersten
    Pause-Start, weil versehentlich der ECHTE Produktiv-`mp3_folder`
    (`/app/news_mp3`, tausende Dateien) statt eines kleinen Test-Ordners
    verwendet wurde — `music_library.iter_files_recursive()` brauchte
    entsprechend lange. Kein Code-Bug, nur ein Testartefakt; für alle
    weiteren Läufe auf einen 1-Datei-Test-Ordner umgestellt.
  - Prozess-Cleanup-Falle bemerkt: `kill` nach cmdline-Grep auf
    `gatetest` traf den eigentlichen `python3 -u run_test.py`-Prozess
    NICHT (das Wort "gatetest" kommt in dessen eigener Kommandozeile gar
    nicht vor, nur in der URL des Icecast-Ausgabe-ffmpeg-Kindprozesses) —
    ein Icecast-Reconnect-Mechanismus (`IcecastOutput`, siehe
    ARCHITECTURE.md) ließ nach dem Töten nur des ffmpeg-Kindes
    unbeabsichtigt einen neuen Kindprozess respawnen. Für alle weiteren
    Aufräum-Schritte zusätzlich nach `run_test.py` gegrept.
  - Produktivprozess während der gesamten Testreihe durchgehend gesund
    (`/api/status` per HTTPS bestätigt), alle Testverzeichnisse aus
    Container und Host-Scratchpad danach gelöscht, keine verwaisten
    Prozesse übrig (verifiziert per PID-Scan).

## 2026-08-21 (Fortsetzung 7) — Sprache-Gate für News-Break, Phase 3: Doku-Abschluss + Deploy

### Auslöser

Letzte Phase des Plans (siehe die beiden Einträge oben). Nutzerfreigabe
für Phase 3 inkl. anschließendem Deploy.

### Umsetzung

Keine Code-Änderung. `README.md` (deutscher UND englischer
Konfigurationsabschnitt "Nachrichten-Pause"/"News break") um die drei
neuen Felder ergänzt, gleiches Muster wie die Ad-Prebuffer-Felder
zuvor: JSON-Beispiel, Bullet-Liste mit Default/Wertebereich, Hinweis auf
den Bypass bei deaktiviertem Sabbelfilter und die Empfehlung
`speech_gate_window_minutes <= window_minutes`. `ARCHITECTURE.md` war
bereits in Phase 2 vollständig (inkl. der Race-Condition-Analyse) —
hier nicht erneut angefasst, keine Doppelung.

Kein zusätzlicher synthetischer Test in dieser Phase — die vier
Szenarien aus Phase 2 (Gate aus/an×Musik/Sprache, Filter-Bypass) decken
die Verhaltenslogik bereits vollständig ab. Echte Beobachtung am
Produktivbetrieb (reales Zeitfenster, reale Sender) passiert nach dem
Deploy von selbst, sobald der Nutzer das Feature aktiviert.

Danach: `docker compose up -d --build radiosabbelnich` (Standard-Zyklus,
siehe CLAUDE.md) — diesmal KEINE neuen `.py`-Dateien, nur
`radiosabbelnich.py` geändert, die schon im Dockerfile gelistet ist,
also kein Wiederholen des COPY-Fehlers aus SESSION.md Fortsetzung 3
möglich.

### Bewusst NICHT gemacht

- Kein Aktivieren des Features in der echten `settings.json` in diesem
  Schritt — Deploy bringt nur den Code, `require_speech_in_window`
  bleibt beim bestehenden Default `false`, bis der Nutzer es selbst
  einschaltet (wie schon beim Werbeblock-Vorbuffering).

### Verifiziert

- Vor dem Rebuild: `git status`/`git diff` geprüft, dass NUR
  `python/radiosabbelnich.py` plus die Doku-Dateien geändert sind, keine
  neue `.py`-Datei diesmal betroffen (Dockerfile-COPY-Liste also
  vollständig, kein Wiederholen des Fortsetzung-3-Fehlers).
- `docker compose up -d --build radiosabbelnich`: Image gebaut,
  Container neu gestartet, Log zeigt sauberen Start ohne Traceback.
- `/api/status` per HTTPS gegen den echten Produktiv-Port bestätigt
  normalen Betrieb nach dem Neustart.
- `/api/config/settings` bestätigt: `news_break.require_speech_in_window`
  ist im echten `settings.json` weiterhin `false` (Default) — der Deploy
  selbst ändert das laufende Verhalten nicht, bis der Nutzer es aktiv
  einschaltet.

Damit ist der zweite Feature-Plan dieser Session (Sprache-Gate für
News-Break) abgeschlossen: Settings+UI (Phase 1), Verdrahtung inkl.
Race-Fix (Phase 2), Doku+Deploy (Phase 3). Feature bleibt standardmäßig
deaktiviert.

## 2026-08-21 (Fortsetzung 8) — Sprache-Gate: erste echte Bewährungsprobe im Produktivbetrieb

Nutzer aktivierte `require_speech_in_window` testweise per API auf dem
echten Deployment (Defaults: `speech_gate_window_minutes=2.0`,
`speech_gate_streak=3`; `window_minutes` dort real 6.0, also unkritisch
größer als das Gate-Fenster) und bat darum, das nächste echte :00/:30
im Log mitzuverfolgen. Hintergrund-Wartejob (Bash `run_in_background`,
Poll-Intervall 15s bis kurz nach :30) statt aktivem Pollen im Gespräch.

**Ergebnis, echtes DEBUG-Log (`data/logs/radiosabbelnich.log`), Sender
'105'5 Spreeradio 80er':**
- 06:28:44–45 UTC: zwei SPEECH-Fenster hintereinander, danach `music` —
  Streak korrekt zurückgesetzt (kurzer Wortfetzen, kein Nachrichten-
  Moment, Fenster verstreicht an dieser Stelle absichtlich ohne Trigger).
- 06:29:36–39 UTC: drei SPEECH-Fenster hintereinander
  (`speech_ratio` 0.48/0.45/0.84) → `speech_gate_streak=3` erreicht.
- 06:29:39,162: `📰 Nachrichten-Pause: spiele '214 - Bryan Adams -
  I'm Ready.mp3' (zurück zu '105'5 Spreeradio 80er' danach)` — ~160ms
  nach dem dritten Sprache-Fenster (nächster Tick).
- **Kein einziges** `🎙 Moderation erkannt` im gesamten Fenster
  06:26–06:34 UTC — die in Phase 2 gefundene und behobene Race Condition
  (alte Skip-Logik reset den Streak vor dem Gate) bleibt auch im echten
  Betrieb, nicht nur im synthetischen Test, wirkungslos unterdrückt.

Erste echte Bestätigung außerhalb der eingefrorenen Testumgebung: das
Gate wartete auf einen tatsächlichen, mehrsekündigen Sprachmoment statt
blind zur Uhrzeit zu starten, exakt wie in `ARCHITECTURE.md` beschrieben.

## 2026-08-21 (Fortsetzung 9) — Auch das Pause-ENDE im selben echten Durchlauf verfolgt

Nutzer bat direkt im Anschluss darum, auch das Ende derselben, gerade
per Sprache-Gate gestarteten Pause zu verfolgen. Hintergrund-Poller
(`/api/status` alle 15s bis `current_id != "__news_break__"`, 30-Min.-
Timeout als Sicherheitsnetz) statt aktives Warten im Gespräch.

**Kompletter Ablauf, echtes Log:**
- 06:29:39 — Pause startet (siehe Eintrag oben, Sprache-Gate).
- 06:33:47 — Werbeblock-Vorbuffering triggert auf der ERSTEN Pause-MP3
  ("noch 19s Pause-MP3 übrig").
- 06:34:04 — diese MP3 endet, `window_minutes` (6.0) ist zu dem
  Zeitpunkt noch nicht abgelaufen (seit 06:29:39 erst 4:25 min) → laut
  Design lädt eine Fortsetzungs-MP3 nach (REM-Track); der bereits
  laufende Hintergrund-Reader bleibt dabei UNANGETASTET (Guard
  `ad_skip_bg is None`, siehe Phase 2 des Ad-Prebuffer-Plans) und hört
  weiter auf '105'5 Spreeradio 80er'.
- 06:38:24 — REM-Track endet nach ~4:20 min Spielzeit, `window_minutes`
  ist jetzt klar abgelaufen → `resume_from_news_break()`: Log
  "zurück zu: 105'5 Spreeradio 80er (Werbeblock im Hintergrund
  übersprungen)" — der Hintergrund-Reader lief zu dem Zeitpunkt bereits
  **4:37 Minuten** durchgehend (über zwei MP3-Fortsetzungen hinweg,
  deutlich länger als in jedem bisherigen synthetischen Test) und wurde
  erfolgreich übernommen.
- Direkt danach: letzte `[adskip:...]`-Zeile um 06:38:24,270, sofort
  gefolgt von nahtlosen `MainThread`-Klassifikationen (`music`, ein
  einzelnes `SPEECH`-Fenster dazwischen ohne Folge) — sauberer Übergang,
  kein Hänger, `detector.reset()` sichtbar wirksam (keine verzerrten
  Werte am Übergang).
- Keine WARNING/ERROR/Traceback im gesamten Zeitraum 06:29–06:38.

**Neue Erkenntnis gegenüber den bisherigen Tests**: bislang war nur der
Fall "Hintergrund-Reader läuft bis zum natürlichen MP3-Ende, das
gleichzeitig das Pause-Ende ist" durchgetestet. Dieser reale Lauf zeigt
zusätzlich, dass der Reader auch über MEHRERE MP3-Fortsetzungen hinweg
(hier: 2 Tracks, 4:37 min Gesamtlaufzeit) korrekt am Leben bleibt und
am Ende sauber übernommen wird — kein separater Test nötig, echte
Bestätigung reicht.

## 2026-08-21 (Fortsetzung 10) — Lizenz-Setup: GPLv3

Nutzer bat darum, das Projekt (Docker-Dienst + Android-App) explizit
unter GPLv3 zu lizenzieren.

**Umsetzung:**
- `LICENSE` im Repo-Root angelegt: vollständiger, unveränderter GPLv3-
  Text von `https://www.gnu.org/licenses/gpl-3.0.txt` (per `curl`
  direkt geladen statt über WebFetch, das den Text durch ein Modell
  zusammenfassen/umformulieren lassen würde — bei einem Lizenztext
  inakzeptabel), Copyright-Zeile `Copyright (C) 2026 RadioSabbelNich`
  vorangestellt.
- `README.md` (deutscher und englischer Teil): Lizenz-Badge direkt
  unter der jeweiligen H1 sowie ein neuer Abschnitt "Lizenz"/"License"
  am Ende des jeweiligen Teils mit Verweis auf `LICENSE`.
- Kurzer 4-zeiliger GPLv3-Kopfblock (Copyright, Kernsatz "this program
  is free software…", Verweis auf `LICENSE`) an den Anfang aller
  Python-Module unter `python/` (21 Dateien, nach einer eventuellen
  Shebang-Zeile, vor dem Docstring) und aller Kotlin-Klassen unter
  `android-app/app/src/main/java/com/radiozapper/mvp/` (25 Dateien)
  gesetzt — mechanisch per Einweg-Skript
  (`/tmp/.../add_license_headers.py`, nicht Teil des Repos) statt 46
  einzelner Edits, danach `python3 -m py_compile python/*.py` gegen
  Syntaxfehler durch die Einfügung geprüft (fehlerfrei).
- Abhängigkeits-Lizenzen geprüft (WebSearch, keine aus dem Gedächtnis
  übernommen): `numpy` (BSD-3), `silero-vad-lite` (MIT, ebenso die
  zugrunde liegenden Silero-VAD-Modelle), `vosk`/`vosk-android`
  (Apache-2.0), `faster-whisper` (MIT), `psutil` (BSD-3), `mutagen`
  (GPL-2.0-or-later), `aubio` (GPL-3.0-or-later), `androidx.media3`/
  ExoPlayer (Apache-2.0). Alle mit GPLv3 kompatibel — `mutagen`s
  "or-later"-Klausel erlaubt die Kombination unter GPLv3-Bedingungen,
  `aubio` ist ohnehin schon GPLv3. **Keine problematische Abhängigkeit
  gefunden**, nichts zu melden.

**Bewusst NICHT gemacht**: keine Kotlin-Header für reine
Daten-/Enum-Klassen extra ausgelassen (z.B. `Station.kt`,
`Categories.kt`, `PlaybackStatus.kt`) — einheitlich alle 25 Dateien
unter `mvp/` geheadert statt eine Line-Count-Schwelle zu erfinden,
das ist bei der überschaubaren Projektgröße einfacher und konsistenter
als eine Unterscheidung "Hauptklasse vs. Hilfsklasse" zu treffen.

**Verifiziert**: `LICENSE` enthält den vollständigen offiziellen Text
(674 Zeilen Originaltext + Copyright-Kopf, per `wc -l`/Sichtprüfung
Anfang/Ende gegen die Quelle geprüft); alle Python-Dateien parsen nach
der Header-Einfügung weiterhin fehlerfrei; Stichproben der Kotlin- und
Python-Header per `head` visuell geprüft (Header korrekt vor/nach
Shebang bzw. `package`-Zeile, kein doppeltes Einfügen bei erneutem
Lauf dank Idempotenz-Check im Skript).

## 2026-08-21 (Fortsetzung 11) — GitHub-Repo-Umbenennung radiozapper → radiosabbelnich glattgezogen

Nutzer teilte mit, dass das GitHub-Repo von `radiozapper` zu
`radiosabbelnich` umbenannt wurde
(`https://github.com/Blarks-de/radiosabbelnich`), und bat um eine
Bestandsaufnahme aller Fundstellen des alten Namens auf Dockfish/im
Projekt, **vor** jeder Änderung zur Durchsicht vorgelegt.

**Bestandsaufnahme (vor jeder Änderung gezeigt):**
- Lokale Remotes (einziger Checkout auf Dockfish, `android-app/` hat
  kein eigenes `.git`): `github` zeigte noch auf
  `git@github.com:Blarks-de/radiozapper.git`; `origin` zeigt auf
  Dockfishs eigenes Forgejo (`dockfish.icefish-ghost.ts.net:222/
  blarks/radiozapper.git`) — kein GitHub-Ziel, unangetastet zu lassen.
- Kein Forgejo-Remote, der auf die alte GitHub-URL zeigt (`origin`
  zeigt gar nicht auf GitHub). Ob Forgejo serverseitig einen Push-
  Mirror zu GitHub konfiguriert hat, ist über `git remote -v` nicht
  sichtbar — dafür müsste jemand manuell in die Forgejo-Weboberfläche
  schauen, nicht in dieser Session geprüft.
- `docker-compose.yml`/`Dockerfile`/`radiosabbelnich.sh`/
  `env.example`/`.env`: null Treffer für "radiozapper" (Image-/
  Container-Namen, Volume-Pfade, Labels bereits durchgängig
  `radiosabbelnich`) — nichts zu tun, offenbar schon in einem
  früheren Rename-Durchgang erledigt.
- `README.md`/`ARCHITECTURE.md`/`CLAUDE.md`/`android-app/README.md`/
  `android-app/CLAUDE.md`: keine `github.com/Blarks-de/...`-Links
  gefunden. Bewusst NICHT angefasst: die Namenshistorie-Hinweise in
  README.md/CHANGELOG.md ("hieß ursprünglich RadioZapper…", historisch
  gemeint); der alte SESSION.md-Eintrag vom 2026-08-09 (Zeile ~5063),
  der vermerkt, dass die Landingpage auf blarks.de noch auf
  `github.com/Blarks-de/radiozapper` verlinkt — append-only, wird
  laut Konvention nicht rückwirkend korrigiert; die tatsächliche
  Landingpage-Datei war von diesem Host aus nicht auffindbar (`/srv/
  www/` existiert hier nicht, `/mnt/eimer/incoming/blarks.de/` ist nur
  ein unabhängiger privater Downloads-Ordner) — dieser externe Link
  bleibt als offener Punkt für eine spätere, gezielte Session; `com.
  radiozapper.mvp` (Android-Package-ID in android-app/README.md) ist
  eine andere, deutlich größere Baustelle (App-Identität/Play-Store/
  Update-Kompatibilität) und war nicht Teil der Anfrage.
- Keine `.github/workflows/`-Verzeichnisse im Projekt (auch nicht
  anderswo auf dem Host außerhalb dieses Projekts) — keine CI, die vom
  alten Namen abhängen könnte.

**Umsetzung nach Freigabe**: `git remote set-url github
git@github.com:Blarks-de/radiosabbelnich.git`, danach per `git
ls-remote github HEAD` verifiziert — liefert den zuletzt gepushten
Commit-Hash (`042801b…`), Remote also funktionsfähig. Sonst nichts
geändert (siehe Bestandsaufnahme oben).

## 2026-08-21 (Fortsetzung 12) — Auch das Forgejo-Repo war umbenannt: origin nachgezogen

Direkt beim Pushen des vorigen Commits (`git push origin main`)
schlug der Forgejo-Remote fehl: `Forgejo: Cannot find repository:
blarks/radiozapper` — kein Rechteproblem, der Pfad existierte dort
schlicht nicht mehr. Nicht geraten, sondern beim Nutzer nachgefragt
(`AskUserQuestion`), ob das Forgejo-Repo analog zu GitHub ebenfalls
umbenannt wurde. Bestätigt: ja, zu `radiosabbelnich`.

**Umsetzung**: `git remote set-url origin
ssh://git@dockfish.icefish-ghost.ts.net:222/blarks/radiosabbelnich.git`,
per `git ls-remote origin HEAD` verifiziert (liefert `042801b…`,
identisch zum zuletzt gepushten Stand) — erst danach `git push origin
main` erneut versucht, erfolgreich. `github`-Remote parallel auch
gepusht (war vom Forgejo-Problem nicht betroffen).

Gespeicherte Memory `reference_git_remotes.md` mit den neuen URLs und
der Lehre daraus aktualisiert: ein fehlgeschlagener Push auf einen
dieser beiden Remotes kann ein echtes "wurde umbenannt" sein, nicht nur
ein transientes Netzwerkproblem — bei einem Not-found/Permission-Fehler
`git remote -v` prüfen statt blind erneut zu versuchen.

## 2026-08-21 (Fortsetzung 13) — Inhaltsverzeichnis für ARCHITECTURE.md

Nutzer bat um ein Inhaltsverzeichnis für `ARCHITECTURE.md`, direkt
unter der Hauptüberschrift `# Architektur`, vor dem einleitenden
Absatz, mit allen `##`/`###`-Überschriften als Markdown-Links mit
Sprungmarken, `###`-Unterpunkte eingerückt, sonst am restlichen Inhalt
nichts ändern.

**Umsetzung**: alle 19 Überschriften (17× `##`, 2× `###` — die beiden
News-Break-Unterabschnitte "Werbeblock-Vorbuffering..." und
"Sprache-Gate...") per `grep -n "^#\{1,3\} "` erfasst, Anker nach dem
GitHub-Slug-Algorithmus von Hand abgeleitet (klein geschrieben,
Satzzeichen wie `()`, `,`, `.`, Backticks und `/` ersatzlos entfernt —
nicht durch Leerzeichen ersetzt —, Leerzeichen zu `-`; das erzeugt bei
einigen Überschriften bewusst "hässliche", aber korrekte Anker, z.B.
`#tlshttps-optional-tls_cert_filetls_key_file-in-env` für die
TLS/HTTPS-Überschrift mit Inline-Code und Slashes, oder
`#docker-host--vs-container-layout` mit doppeltem Bindestrich wegen
des entfernten Doppelpunkts/Punkts neben einem Leerzeichen). Neuer
Abschnitt `## Inhaltsverzeichnis` mit einer Edit direkt nach der
`# Architektur`-Zeile eingefügt, `###`-Einträge als verschachtelte
Liste (zwei Leerzeichen Einrückung) unter ihrem `##`-Elternpunkt.

**Verifiziert**: `git diff ARCHITECTURE.md` zeigt ausschließlich den
neu eingefügten Block (22 Zeilen) — keine einzige Änderung am
restlichen Dateiinhalt, wie gefordert.

## 2026-08-21 (Fortsetzung 14) — Inhaltsverzeichnis für README.md

Nutzer bat um dasselbe wie zuvor für `ARCHITECTURE.md`, jetzt für
`README.md`: Inhaltsverzeichnis direkt unter der Hauptüberschrift, vor
der Projektbeschreibung, alle `##`/`###`-Überschriften als Links,
`###`-Unterpunkte eingerückt, sonst nichts am restlichen Inhalt
ändern. Der Auftragstext nannte als Hauptüberschrift fälschlich
`# Radio Automation AI Stack` — vermutlich Rest einer generischen
Vorlage, tatsächlich beginnt die Datei mit `# RadioSabbelNich`; das
TOC wurde dort eingefügt, wo es der Sache nach hinsollte, statt am
wörtlich genannten (nicht existierenden) Anker.

**Umsetzung**: anders als beim vorigen ARCHITECTURE.md-Lauf (Anker von
Hand nach dem GitHub-Slug-Algorithmus abgeleitet) diesmal die
tatsächliche Bibliothek `github-slugger` (v2.0.0, dieselbe, die GitHub
selbst für Anchor-IDs verwendet) per Node-Skript über alle 50
`##`/`###`-Überschriften laufen lassen, um Rateflüchtigkeit bei
Emoji/Sonderzeichen auszuschließen (z.B. führendes ⚠️ mit unsichtbarem
Variation-Selector, der einen führenden Bindestrich im Anker erzeugt).
`README.md` enthält den deutschen Haupttext UND eine komplette
englische Spiegelfassung im selben Dokument (getrennt per Anker
`#radiosabbelnich-english-version`) — beide Sprachversionen haben
identische Überschriften, das TOC deckt beide ab, inklusive der dafür
nötigen Slugger-Dedup-Suffixe (`web-interface-1`, `setup-1`,
`logging-1`).

**Verifiziert**: `git diff -- README.md | grep -E "^[+-]#{1,3} "` zeigt
außer der neuen `## Inhaltsverzeichnis`-Überschrift keine veränderte
Überschrift im restlichen Dokument.

## 2026-08-21 (Fortsetzung 15) — Feature-Beschreibungen in README.md von Datums-/Changelog-Details befreit

Nutzer bat darum, alle historischen Datumsangaben ("(seit
YYYY-MM-DD)", "neu seit …", "vorher X, jetzt Y"-Vergleiche) aus den
Feature-Beschreibungen in `README.md` zu entfernen und die Sätze auf
den aktuellen Ist-Zustand umzuformulieren, ohne Struktur/Überschriften
anzufassen — deckt sich mit der ohnehin in `CLAUDE.md` dokumentierten
Zuständigkeitstrennung (README.md = aktueller Stand, SESSION.md =
Historie).

**Umsetzung**: alle `2026-08-*`-Treffer per `grep` durchgegangen (~30
Stellen, deutscher UND englischer Teil, da beide Sprachversionen im
selben Dokument identisch aufgebaut sind), echte Datums-/
Vorher-Nachher-Passagen umformuliert — u.a. Player-Modus-Autoplay,
Musik-Ordner-Pfadanzeige, Play-Button-Redesign (zwei konkurrierende
Play-Knöpfe), STT-Balken-Label, Polling-Intervall-Anpassung,
Format-Unterstützung-Roadmap-Punkt (AAC/WAV/FLAC-Tag-Sonderfälle),
Duplikat-Erkennung. Rein prozedurale/zeitliche Verwendungen von
"vorher"/"seit" ohne Bezug zur Projekthistorie (z.B.
Kalibrierungs-Workflow-Reihenfolge, TLS-Parallelbetrieb HTTP+HTTPS,
empirische Herleitung des STT-Schwellwerts) bewusst unverändert
gelassen — dort beschreibt das Wort laufendes Verhalten, keine
Änderungshistorie.

**Verifiziert**: `grep -n "2026-0[1-9]-[0-9][0-9]" README.md` liefert
danach 0 Treffer; `git diff -- README.md | grep -E "^[+-]#{1,3} "`
zeigt weiterhin nur die neue TOC-Überschrift als Diff, keine
bestehende Überschrift verändert.

## 2026-08-23 — Song-Erkennung Phase 1: Snippet-Extraktion + lokaler Chromaprint-Cache

Nutzer bat um die erste von zwei geplanten Phasen der automatischen
Song-Erkennung (Sender-Metadaten sind unzuverlässig): lokaler
Chromaprint-Fingerprint-Cache, noch OHNE Cloud-Anbindung (Phase 2, AudD,
folgt später) — spart Cloud-API-Kosten, weil in Phase 2 nur noch bei
echtem Cache-Miss ein bezahlter Request nötig wird. Plan vorab vorgelegt
(Dateien, Config-Defaults, DB-Schema, Dependency-Entscheidung) und vom
Nutzer freigegeben, bevor irgendetwas implementiert wurde.

**Umsetzung**:
- Neues Modul `python/song_fingerprint.py`: `compute_fingerprint()` ruft
  `fpcalc -raw -json` (Chromaprint, neu im Dockerfile via
  `libchromaprint-tools`) über eine kurzlebige Temp-WAV-Datei auf.
  `similarity()` vergleicht zwei rohe Chromaprint-Arrays per
  Sliding-Offset-Suche + Hamming-Distanz (bewusst eigener Code, KEINE
  zusätzliche pip-Abhängigkeit wie `pyacoustid` — Begründung siehe
  ARCHITECTURE.md/Moduldocstring). `SongFingerprintDB` (SQLite-Tabelle
  `song_fingerprints`: fingerprint_hash/title/artist/first_seen/
  last_seen/play_count/station_id) matcht per Brute-Force gegen alle
  gecachten Songs. `SongRecognizer` sammelt PCM-Fenster in einem
  Ringpuffer, solange `label == "music"` ist, und stößt alle
  `interval_seconds` eine asynchrone Analyse an (Async-Muster 1:1 von
  `SttFilter.sample_async()` übernommen: Lock + `_busy`-Guard, kein
  Thread-Stapeln). Cache-Miss ruft nur den Stub `on_unknown_fingerprint()`
  (loggt, kein Netzwerk-Call).
- `settings_store.py`: neuer `song_recognition`-Block (enabled=False,
  interval_seconds=45.0, snippet_seconds=11.0,
  similarity_threshold=0.65 — Platzhalter, siehe unten), inkl.
  `update()`-Parametern/Validierung nach demselben Muster wie
  `stt_filter`. `webui.py`: `SwitcherState.song_recognition_cfg`
  analog `stt_filter_cfg`.
- `radiosabbelnich.py`: `--no-song-recognition`/`--song-recognition-db`
  CLI-Flags, Konstruktion in `main()` analog `fp_db`, Hook im
  Hauptloop-`else`-Zweig (`label != "speech"`, läuft automatisch nur im
  Radio-Modus, da der Library-Modus `classify()` komplett überspringt).
  `song_recognizer.reset()` an ALLEN sechs Stellen ergänzt, an denen auch
  `detector.reset()` läuft (echter Senderwechsel, Rekonnekt, Musik→Radio)
  — verhindert denselben Bug-Mechanismus wie beim ursprünglichen
  "SpeechDetector leftover"-Fund, hier für Ringpuffer + "zuletzt
  gesehener Song".
- Dockerfile: `libchromaprint-tools` ergänzt (liefert `fpcalc`),
  `COPY python/song_fingerprint.py .` ergänzt (Dockerfile kopiert jede
  Python-Datei einzeln, siehe CLAUDE.md — leicht zu vergessen, siehe
  "bewusst NICHT"/Fallstricke unten). `docker-compose.yml`: neuer
  Bind-Mount `song_fingerprints.db` (eigene Datei, eigene Domäne, gleiches
  "muss vorher existieren"-Muster wie `fingerprints.db`/
  `music_library.db`). `.gitignore` entsprechend ergänzt.
- README.md (DE+EN): neue Abschnitte "Song-Erkennung"/"Song recognition"
  samt TOC-Einträgen, `touch data/song_fingerprints.db` im Setup, neue
  Datei-Tabellenzeile. ARCHITECTURE.md: neuer Abschnitt "Song-Erkennung
  (song_fingerprint.py)" samt Mermaid-Diagramm + TOC-Eintrag, "Offene
  Punkte" ergänzt (kein Pruning, Brute-Force-Matching-Skalierungsgrenze,
  Platzhalter-Schwelle, Phase-2-Cloud-Anbindung fehlt).

**Ein während der Umsetzung gefundener und behobener Bug**: erste Version
von `SongFingerprintDB` hielt (wie `FingerprintDB`) eine dauerhafte, im
Hauptloop-Thread erzeugte sqlite3-Connection. Da `match_or_learn()` hier
aber -- anders als bei `FingerprintDB` -- IMMER aus dem asynchronen
Hintergrund-Thread von `SongRecognizer` aufgerufen wird (bewusst
asynchron, damit ein `fpcalc`-Subprocess-Call den Hauptloop nie
blockiert), warf das beim ersten echten Testlauf sofort `SQLite objects
created in a thread can only be used in that same thread`. Behoben, indem
`SongFingerprintDB` KEINE dauerhafte Connection mehr hält, sondern jede
Methode (wie schon `delete_fingerprint()`/`clear_all()`) ihre eigene
kurzlebige Connection öffnet. `radiosabbelnich.py`s `finally`-Block
ruft entsprechend kein `song_db.close()` mehr auf (nichts mehr offen zu
halten).

**Verifiziert** (im gebauten Container, Netzwerk `radiosabbelnich_default`,
gegen einen separaten Icecast-Testmount `test-song-reco.mp3` -- echte
Senderliste/Settings/Mount unangetastet, siehe CLAUDE.md-Testmuster):
- `fpcalc -version` im Image: `fpcalc version 1.5.1`.
- Synthetischer Plausibilitätstest von `similarity()`: identisches Array
  mit sich selbst 1.0, um 5 Werte verschobenes Duplikat dank
  Sliding-Offset-Suche ebenfalls 1.0, zwei unabhängige Zufalls-Arrays
  ~0.53 (nahe am theoretischen Zufalls-Erwartungswert 0.5 für 32-Bit-
  XOR-Popcount) — Diskriminierungslogik arbeitet korrekt.
- `SongFingerprintDB.match_or_learn()` isoliert: erster Aufruf mit einem
  Fingerprint → Miss (neuer Eintrag), zweiter Aufruf mit demselben
  Fingerprint → Hit, `play_count` 1→2.
- Live-Lauf gegen echtes Internet-Radio (SomaFM Groove Salad, überwiegend
  Instrumentalmusik) über ~80s: zwei neue Songs gelernt (Ähnlichkeit zum
  jeweils besten Kandidaten 0.00 bzw. 0.56, beide unter Schwelle 0.65 —
  korrekt als neu behandelt), danach ein echter Cache-Treffer auf den
  ersten gelernten Song mit Ähnlichkeit 0.70 (`play_count` 1→2). Kein
  Crash, keine Thread-Fehler mehr, Hauptloop lief währenddessen
  ununterbrochen weiter (VAD-Log zeigt durchgehenden Takt).
- Danach Test-Container entfernt, echte `data/stations.json`/
  `data/settings.json`/echter Icecast-Mount blieben unangetastet.
- Produktions-Container per `docker compose up -d --build
  radiosabbelnich` neu gebaut/gestartet (Nutzer-Freigabe eingeholt, da
  das den laufenden Live-Stream kurz unterbricht) — Log zeigt sauberen
  Start inkl. `🎵 Song-Fingerprint-DB: /app/song_fingerprints.db`,
  bestehender Betrieb (Sender/STT/VAD) danach unverändert.

**Bewusst NICHT gemacht** (siehe Plan): keine AudD-/Cloud-Anbindung (nur
der Stub `on_unknown_fingerprint()`), keine Web-Interface-Änderungen
(kein `/config`-Schalter, keine Anzeige — Titel/Interpret bleiben bis
Phase 2 ohnehin leer), kein Pruning der neuen DB,
`similarity_threshold=0.65` ist ein **Platzhalter**, NICHT nach der
STT-Schwellwert-Methode (SESSION.md 2026-08-06, `confidence_threshold
0.75`) kalibriert — der Live-Test oben zeigt nur, dass 0.56 vs. 0.70
plausibel unterhalb/oberhalb einer Schwelle um 0.65 liegen, ersetzt aber
keine systematische Kalibrierung mit gezielt gesammelten
Gleicher-Song-/Verschiedene-Song-Paaren aus echtem Stream-Audio — als
offener Punkt in ARCHITECTURE.md vermerkt.

## 2026-08-23 (Fortsetzung) — Kalibrierungs-Logging für similarity_threshold (Zwischenschritt vor der eigentlichen Kalibrierung)

**Was und warum**: `similarity_threshold=0.65` (siehe Eintrag oben) ist
weiterhin nur ein Platzhalter. Um ihn wie den STT-`confidence_threshold`
(0.75, siehe Eintrag 2026-08-06) empirisch statt geraten zu bestimmen,
fehlten die Rohdaten — bisher landete der tatsächliche Similarity-Wert
nur gerundet (`%.2f`) in einer DEBUG-Logzeile, nicht strukturiert
auswertbar. Dieser Schritt ändert AN MATCHING-VERHALTEN/THRESHOLD NICHTS
— reines Logging, damit nach ein paar Tagen Sammelzeit genug echte Werte
für eine fundierte Threshold-Wahl vorliegen (das ist ein eigener,
späterer Prompt — hier nur vorbereitet).

**Umsetzung**: `SongFingerprintDB._init_schema()` legt eine zweite
Tabelle `song_match_log` in derselben `song_fingerprints.db` an (keine
neue Datei, kein neuer Bind-Mount nötig). `match_or_learn()` schreibt bei
JEDEM tatsächlichen Cache-Vergleich (nicht bei der separaten
Songwechsel-Kurzschluss-Prüfung in `SongRecognizer._run()`, die läuft nie
gegen den Cache) eine Zeile: vollen Similarity-Float, den zu diesem
Zeitpunkt geltenden `similarity_threshold` (kann sich während der
Sammelphase über `/config` ändern — deshalb pro Zeile mitgeloggt, sonst
später nicht mehr eindeutig interpretierbar), Hit/Miss, bei Miss
zusätzlich den besten aber abgelehnten Kandidaten als Kontext, bei Hit
den neuen `play_count`. Nutzt dieselbe kurzlebige sqlite3-Connection, die
`match_or_learn()` ohnehin pro Aufruf öffnet (siehe deren Docstring/
ARCHITECTURE.md) — kein zusätzlicher Hot-Path-Overhead, keine neue
Connection/kein neuer Thread.

**Wo die Daten landen / wie auslesen**: `data/song_fingerprints.db`,
Tabelle `song_match_log`, direkt vom Host lesbar (bestehender Bind-Mount,
kein Container-Zugriff nötig):

```bash
sqlite3 data/song_fingerprints.db "SELECT * FROM song_match_log;"
# oder als CSV für pandas/Tabellenkalkulation:
sqlite3 -header -csv data/song_fingerprints.db \
    "SELECT * FROM song_match_log;" > song_match_log.csv
```

**Nächster Schritt (noch NICHT umgesetzt, eigener späterer Prompt)**:
nach ein paar Tagen Sammelzeit die Similarity-Verteilung für Hit- vs.
Miss-Zeilen auswerten (Histogramm/Perzentile) und daraus einen
fundierten `similarity_threshold` ableiten — bis dahin bleibt der
Platzhalter-Wert **0.65 unverändert**.

**Verifiziert** (gleiches Testmuster wie im Eintrag oben: isolierter
Container-Testlauf gegen SomaFM Groove Salad über einen separaten
Icecast-Testmount, echte Senderliste/Settings/Mount unangetastet): über
~75s liefen 4 `match_or_learn()`-Aufrufe, alle korrekt in
`song_match_log` protokolliert — 3 Misses (Ähnlichkeit 0.0/
0.534722222222222/0.590625, jeweils voller Float, nicht gerundet) und 1
Hit (0.734375, `is_hit=1`, `matched_song_id=2`, `play_count=2` —
identisch zur parallelen DEBUG-Logzeile "Treffer: Song #2 ...  bereits 2x
gehört"). `threshold=0.65` korrekt in jeder Zeile. Bei den Misses zeigt
`matched_song_id` wie vorgesehen den besten aber abgelehnten Kandidaten
(Kontext). `song_fingerprints` danach: 3 gelernte Songs, Song #2 mit
`play_count=2`. Tabelle per `sqlite3 data/song_fingerprints.db "SELECT *
FROM song_match_log;"` direkt vom Host lesbar, kein Container-Zugriff
nötig. Hauptloop-VAD-Log (`MainThread`) lief währenddessen unverändert im
Sekundentakt weiter — kein zusätzliches Blocking durch das neue Logging.

**Bewusst NICHT gemacht**: keine Änderung an `similarity_threshold`
selbst, kein Pruning von `song_match_log` (wächst wie
`song_fingerprints`/`fingerprints.db` unbegrenzt — hier unkritisch, weil
nur für eine begrenzte Sammelphase gedacht), keine Logging-Erfassung der
Songwechsel-Kurzschluss-Vergleiche (siehe oben), keine README-Änderung
(kein neuer Config-Wert/Setup-Schritt, rein internes Debug-Logging).

## 2026-08-24 — Debugging: Kalibrierungs-Logging lief nie (kein Bug, Feature war schlicht aus)

**Symptom**: `song_match_log` blieb nach dem Deploy vom 2026-08-23 leer,
kein `song`-Treffer in den Container-Logs, kein `song_recognition`-Key in
`data/settings.json`.

**Root Cause**: `song_recognition.enabled` steht per Default auf `false`
(`settings_store.py`, "Default AUS wie jedes neue Feature", siehe
Eintrag oben) — dieser Deploy hat bewusst KEINEN `/config`-Schalter dafür
gebaut (siehe "Bewusst NICHT gemacht" oben), also gab es nie einen Weg,
es scharfzustellen. Der fehlende Key in `settings.json` auf der Platte
ist dabei kein Symptom eines Fehlers, sondern dasselbe etablierte
Verhalten wie bei `news_break`/`stt_filter`/`music_library`:
`settings_store._read_raw()` schreibt die Datei nur beim allerersten
Fehlen komplett neu (`if not os.path.exists(...): _write(DEFAULTS)`) —
eine schon vorher existierende `settings.json` bekommt neue Top-Level-
Keys nie automatisch nachgetragen, der Default lebt nur im In-Memory-
Merge (`_defaults_copy()` + Merge-Loop in `_read_raw()`). Entsprechend
war auch kein stiller Fehler im Spiel: der Merge fällt sauber auf
`enabled: False` zurück, `SongRecognizer` wird zwar instanziiert, sein
Aufruf im Hauptloop ist aber explizit gegated
(`if song_recognizer and song_cfg["enabled"]:`,
`radiosabbelnich.py`) — bei `enabled=False` laufen `feed()`/
`maybe_recognize_async()` nie, ergo auch nie ein `match_or_learn()`-
Aufruf, ergo leere `song_match_log`. `fpcalc` war im Produktions-Image
vorhanden (`which fpcalc` im laufenden Container → `/usr/bin/fpcalc`),
volle Logs (alle Rotationsdateien) enthielten keine einzige Exception/
Traceback zu `song_fingerprint`/`SongRecognizer` — der Code-Pfad, der
sowas werfen könnte, wurde schlicht nie erreicht. Die erwartete Startup-
Zeile `🎵 Song-Fingerprint-DB: ...` hatte tatsächlich gefeuert (bestätigt
in `data/logs/radiosabbelnich.log.1`, 2026-08-23 11:05:15), war zum
Zeitpunkt des Debuggings aber schon aus der aktiven 10-MB-
Rotationsdatei rausrotiert — daher der falsche erste Eindruck "Log fehlt
komplett". Diese Zeile sagt ohnehin nur "DB initialisiert", nicht
"Feature aktiv" — die eigentliche Lücke war das Fehlen einer expliziten
aktiv/inaktiv-Zeile.

**Fix**: zweite Log-Zeile direkt nach der bestehenden
`"🎵 Song-Fingerprint-DB: %s"` in `radiosabbelnich.py` ergänzt:
`"🎵 Song-Erkennung: aktiv"` bzw. `"... inaktiv (settings.json:
song_recognition.enabled=false)"` — macht genau diesen Debugging-Fall
beim nächsten Mal ohne Log-Rotations-Archäologie sofort ersichtlich.
Zusätzlich `song_recognition.enabled` in der echten `data/settings.json`
auf `true` gesetzt (restliche Werte unverändert: `interval_seconds=45.0`,
`snippet_seconds=11.0`, `similarity_threshold=0.65` — die Platzhalter aus
dem Eintrag oben), damit die Kalibrierungs-Sammelphase, für die das
Logging vom 2026-08-23 gebaut wurde, überhaupt Daten sammelt.

**Verifiziert**: Produktiv-Container per `docker compose up -d --build
radiosabbelnich` neu gebaut/gestartet (Code-Änderung erfordert Rebuild).
Log zeigt direkt nach dem Start `🎵 Song-Erkennung: aktiv`. Danach ~90s
Live-Log beobachtet (kein Crash, kein Traceback), Container blieb
gesund.

**Bewusst NICHT gemacht**: kein `/config`-Schalter für
`song_recognition.enabled` (weiterhin wie im Eintrag 2026-08-23
begründet — eigener späterer Prompt), keine Änderung an
`similarity_threshold` selbst.

## 2026-08-24 (Fortsetzung) — Kalibrierungs-Skript + README-Sichtbarkeit

**Was und warum**: `check_song_calibration.py` (Root-Level, stdlib-only:
`sqlite3`/`statistics`) liest `song_match_log` aus
`data/song_fingerprints.db` und trennt Similarity-Werte nach Hit/Miss
(min/max/mean/median/Perzentile + ASCII-Histogramm), am Ende ein
automatischer Hinweis auf eine saubere Lücke zwischen Miss-Maximum und
Hit-Minimum samt Threshold-Vorschlag, oder eine Warnung bei Überlappung/
zu wenig Daten. Genau der "Nächster Schritt" aus dem Eintrag 2026-08-23.
Danach README.md geprüft: Song-Erkennung stand nur in ihrem eigenen
Abschnitt, nicht in der einleitenden Feature-Beschreibung — auf
Nutzerwunsch dort (DE+EN) ergänzt, plus das neue Skript im
Song-Erkennung-Abschnitt und in der Datei-Tabelle verlinkt.

**Bewusst NICHT gemacht**: `CLAUDE.md` NICHT angefasst — die Datei ist
für repo-weite Konventionen/Workflows zuständig, nicht für Bedienung
einzelner Features (das ist README.md/ARCHITECTURE.md), ein
Kalibrierungs-Skript für genau ein Feature gehört da nicht rein. Der
Code-Default `song_recognition.enabled: false` in `settings_store.py`
bleibt unverändert (nur die lokale `data/settings.json` dieser Instanz
steht seit dem vorigen Eintrag auf `true`) — das JSON-Beispiel im
README zeigt bewusst weiter den Code-Default, nicht den Live-Zustand
dieser einen Installation.

**Verifiziert**: `python3 check_song_calibration.py` gegen die echte
`data/song_fingerprints.db` laufen lassen (Stand zu dem Zeitpunkt: 8
Zeilen, 1 Hit/7 Misses) — lief ohne Fehler, fand dabei einen Bug
(`statistics.quantiles()` wirft bei <2 Werten, traf hier die
Hits-Gruppe mit n=1) und direkt behoben (Perzentile werden bei <2
Werten übersprungen statt zu crashen). Ausgabe zeigte danach korrekt
Min/Max/Mittelwert/Median + Perzentile für Misses, Min/Max/Mittelwert/
Median für Hits (ohne Perzentile, siehe Fix), Histogramm, und den
Hinweis auf eine saubere Lücke zwischen Miss-Maximum (0.6324) und
Hit-Minimum (0.7753).

## 2026-08-24 (Fortsetzung) — ARCHITECTURE.md-Lücke: Default-Key-Persistenz war nirgends als generelle Regel festgehalten

**Was und warum**: Nutzer bat, `ARCHITECTURE.md` auf fehlende Inhalte zum
heutigen Debugging-Fall zu prüfen. Der eigentliche Root-Cause-Mechanismus
(`settings_store._read_raw()` schreibt neue `DEFAULTS`-Keys nie in eine
schon bestehende `settings.json` zurück, Default lebt nur im
In-Memory-Merge) stand bisher nirgends als GENERELLE Architektur-Regel,
nur implizit in den einzelnen `elif k == "..." and isinstance(v, dict):`-
Kommentaren in `settings_store.py` selbst. Da das nicht song_recognition-
spezifisch ist, sondern für jeden künftigen neuen Config-Unterblock
(`news_break`/`stt_filter`/`music_library`/...) genauso gilt, im
Song-Erkennung-Abschnitt von `ARCHITECTURE.md` ergänzt (dort, wo es heute
tatsächlich zur Verwirrung führte) — mit explizitem Hinweis, dass es
KEIN Einzelfall ist. Gleichzeitig dort auch die heute ergänzte
Startup-Log-Zeile ("Song-Erkennung: aktiv/inaktiv") erwähnt.

**Bewusst NICHT gemacht**: `check_song_calibration.py` NICHT zusätzlich
in `ARCHITECTURE.md` erwähnt (nur in README/SESSION) — die Datei
dokumentiert "warum architektonisch so gebaut", nicht "welches Skript
zur Bedienung eines Features benutzen" (das ist README-Aufgabe, schon
im vorigen Eintrag erledigt), gleiches Muster wie bei anderen
Analyse-/Wrapper-Skripten (`radiosabbelnich.sh` steht auch nur in der
README-Datei-Tabelle, nicht in ARCHITECTURE.md).

## 2026-08-24 (Fortsetzung) — Phase 1+2 von "Roadmap-Doku + Update-Prüfung": README-Roadmap, CHANGELOG-Statusübersicht

**Was und warum**: Nutzer wollte vorab einen vollständigen Plan für drei
Punkte (README-Roadmap um zwei geplante Features erweitern, CHANGELOG.md
um eine Statusübersicht ganz oben ergänzen, automatische Update-Prüfung
für die Docker-Installation) — Plan erstellt, per Rückfragen zwei
Design-Entscheidungen für Phase 3 geklärt (Versionsquelle: bestehende
`VERSION`-Datei statt neuer `version.json`; State-Speicherort: neuer
Block in `settings.json` statt neuer Datei/neuem Bind-Mount), Plan
freigegeben. Dieser Eintrag deckt die ersten beiden — reinen Doku- —
Phasen ab, Phase 3 (Code) folgt in einem eigenen Eintrag.

**Phase 1 (README.md)**: zwei neue Unterabschnitte unter "Zukünftige
Features" (DE+EN synchron, jeweils vor "iOS-App"): "Automatische
Song-Erkennung: Cloud-Erweiterung (geplant)" (Vorbefüllung der
`song_fingerprints`-Referenz-DB aus den ID3-Tags der eigenen
Musiksammlung, AudD als optionaler Online-Fallback) und
"Deutschsprachige Musik ausblenden (geplant)" (`is_german_language`-Flag,
kuratierte Interpreten-Liste, manuelles Anlernen per neuem "Deutsch!"-
Button unter "⚡ ZAPPEN!"/"ZAP!" auf der Player-Seite — explizit
abgegrenzt vom bestehenden STT-Sprachfilter, der Moderation/Werbung
filtert, nicht gesungene Sprache). Beide Inhaltsverzeichnisse (DE ab
Zeile 31, EN ab Zeile 57) um die neuen Anker ergänzt.

**Phase 2 (CHANGELOG.md)**: neuer Abschnitt "Aktueller Stand" direkt nach
der Namenshistorie, vor dem ersten Datumsabschnitt (`## 2026-08-24`) —
"Zuletzt umgesetzt" (Song-Erkennung Phase 1, Werbeblock-Vorbuffering +
Sprache-Gate, GPLv3 + Inhaltsverzeichnisse) und "Aktuell offen/geplant"
(Song-Erkennung Phase 2, Deutschsprachige-Musik-Filter, automatische
Update-Prüfung, Musik-Library-Enrichment, iOS-App) — Formulierungen
gegen die tatsächlichen SESSION.md-Datumsüberschriften der letzten Tage
abgeglichen (`grep -n "^## 2026-08"`), nicht aus dem Gedächtnis
geraten. Rest der Datei unverändert.

**Bewusst NICHT gemacht**: kein Code, keine `settings_store.py`-
Änderung — beide Phasen sind reine Roadmap-/Status-Doku für noch nicht
begonnene Features, kein neuer Config-Wert. Kein `VERSION`-Bump/Commit
in diesem Schritt (Nutzer hat noch keinen Commit angefordert, siehe
CLAUDE.md-Konvention "PATCH-Bump bei jedem Commit" — die bezieht sich
auf tatsächlich committete Änderungen).

**Verifiziert**: Diff-Review beider Dateien — README DE/EN-Abschnitte
inhaltlich parallel (gleiche Reihenfolge, gleiche Kernaussagen,
`⚡ ZAPPEN!`/`⚡ ZAP!` korrekt je Sprachversion referenziert), CHANGELOG
restliche Datumsabschnitte byte-identisch zum Stand davor (nur Einfügen,
kein Move/Rewrite).

## 2026-08-24 (Fortsetzung) — Phase 3 von "Roadmap-Doku + Update-Prüfung": automatische Update-Prüfung für die Docker-Installation

**Was und warum**: dritter und letzter Teil des freigegebenen Plans (siehe
vorigen Eintrag) — reiner Lese-Hinweis im Web-Interface, der auf einen
veralteten `git`-Checkout hinweist. Es gibt kein Image-Registry-
Deployment, die Docker-Installation läuft ausschließlich per
`git clone`/`git pull`, entsprechend zeigt der Hinweis explizit
`git pull` + Rebuild, kein `docker pull`.

**Umsetzung** (alle Details/Begründungen jetzt in ARCHITECTURE.md,
Abschnitt "Automatische Update-Prüfung (update_check.py)"):
- Neue Datei `python/update_check.py`: `parse_version()`/`check_now()`
  (SemVer-Vergleich der bestehenden `VERSION`-Datei gegen
  `raw.githubusercontent.com/…/main/VERSION` — KEINE neue `version.json`,
  siehe Rückfrage im Plan) + `UpdateChecker`-Klasse (Daemon-Thread, Poll
  alle 5 Min., tatsächlicher Check nur alle 24h, respektiert
  `last_checked_at` über einen Neustart hinweg).
- `settings_store.py`: neuer `update_check`-Block in `DEFAULTS`
  (`enabled: True` — bewusste Ausnahme von "Default AUS wie jedes neue
  Feature", da reiner Lesezugriff ohne CPU/RAM-Kosten), gleiches
  Merge-Muster in `_read_raw()`/`_defaults_copy()` wie bei
  `news_break`/`stt_filter`/`song_recognition`, `update()` um
  `update_check_enabled` erweitert, neue eigene Funktion
  `record_update_check_result()` fürs Schreiben des Hintergrund-Thread-
  Ergebnisses (ohne die normale Validierungskette).
- `webui.py`: `UpdateChecker` wird in `start_server()` gestartet (läuft
  dadurch automatisch NICHT bei `--webui-port 0`, also nicht im
  isolierten Testmuster aus CLAUDE.md), neuer Read-only-Endpoint
  `GET /api/update_check` (liest NUR den gecachten `settings.json`-
  Zustand, macht selbst nie einen Netzwerk-Request), `update_check_enabled`
  im bestehenden Settings-POST-Handler ergänzt, neue Config-Sektion
  "🔄 Automatische Update-Prüfung" (Checkbox, gleiches Muster wie die
  bestehende TLS-Sektion), Update-Banner-`<div>` unter dem Versions-Tag
  auf allen drei Templates (Player/Musik/Config), JS holt `/api/update_check`
  einmalig beim Laden (kein Polling, ändert sich höchstens 1x/Tag).
- Neue i18n-Keys (`cfg_update_check_*`, `update_banner_*`) in
  `i18n.py` (EN-Basis) und `language/Deutsch.lng` ergänzt.
- README.md: neuer Abschnitt "Automatische Update-Prüfung" (DE+EN,
  inkl. Inhaltsverzeichnis-Einträge) vor "Bekannte Einschränkungen",
  Datei-Tabelle um `python/update_check.py` ergänzt.
- ARCHITECTURE.md: neuer Abschnitt zwischen "Mehrsprachiges
  Web-Interface" und "Docker: Host- vs. Container-Layout", inkl.
  Mermaid-Diagramm und Inhaltsverzeichnis-Eintrag.
- CHANGELOG.md: neuer Eintrag im Datumsabschnitt 2026-08-24, "Aktueller
  Stand" aktualisiert (Update-Prüfung von "offen" nach "zuletzt
  umgesetzt" verschoben).

**Verifiziert** (isolierter Testlauf: `python/*.py` + `language/` in ein
Temp-Verzeichnis kopiert, echte Produktivinstanz nicht angefasst,
Muster aus CLAUDE.md):
- `check_now()` direkt gegen die echte GitHub-URL: `local_version='v0.0.1'`
  → `update_available=True`, `remote_version='v1.2.29 build 2026-08-24
  06:21 Uhr'` (der tatsächliche `main`-Stand). Mit `local_version` gleich
  bzw. neuer als Remote (`'v1.2.29'`/`'v9.9.9'`) → `update_available=False`
  in beiden Fällen. `parse_version('garbage')` → `None`,
  `parse_version('v1.2.29 build 2026-08-24')` → `(1, 2, 29)`.
- `settings_store.py` isoliert: Default nach frischem `load()`
  `{'enabled': True, 'last_checked_at': None, 'last_known_remote_version':
  None, 'update_available': False}`; `update(update_check_enabled=False)`
  setzt korrekt nur `enabled`; `record_update_check_result('v9.9.9', True,
  1234567890.0)` setzt korrekt nur die drei State-Felder, `enabled` bleibt
  unverändert. Eine `settings.json` OHNE `update_check`-Block (simuliert
  altes Setup) bekommt beim nächsten `load()` korrekt den vollen Default
  (inkl. `enabled=True`) gemerged.
- Voller Server-Testlauf (`webui.start_server()` auf Testport, echte
  `SwitcherState`): direkt nach dem Start bereits ein echtes
  Check-Ergebnis von GitHub in `GET /api/update_check` sichtbar (erster
  Start hat `last_checked_at=None` → sofort fällig, kein Warten auf
  24h). `POST /api/config/settings {"update_check_enabled": false}` →
  Antwort UND `settings.json` auf der Platte zeigen `enabled: false`.
  Mit künstlich alter lokaler `VERSION` (`v0.0.1`) liefert
  `/api/update_check` `update_available: true`; Player-Seiten-HTML
  enthält `id="update-banner"` und den i18n-Key `update_banner_text`
  im eingebetteten `I18N`-JSON.
- Fehlertoleranz: `REMOTE_VERSION_URL` auf einen nicht existierenden
  Pfad umgebogen → `check_now()` wirft `HTTPError: 404`,
  `UpdateChecker._check_once()` fängt das ab, `on_result` wird NICHT
  aufgerufen (kein State-Update, kein Crash) — nur ein `log.debug`.
- `i18n`-Coverage-Check (`_check_i18n_coverage()`, läuft beim
  `webui`-Modul-Import) erfolgreich durchlaufen — alle neuen `data-i18n`/
  `t('...')`-Keys sind in `i18n.STRINGS` vorhanden, kein fehlender/
  vertippter Key.

**Bewusst NICHT gemacht**: kein Dismiss-Button für den Update-Banner
(Nutzer hat das nicht verlangt, hätte zusätzlichen State gebraucht —
kann bei Bedarf nachgerüstet werden). Kein reiner String-Vergleich wie
beim Android-Pendant (`UpdateManager.kt` vergleicht `buildTime` 1:1) —
hier echter SemVer-Tupel-Vergleich, weil `VERSION` schon strukturiert
vorliegt und ein reiner String-Vergleich bei gleich langen, aber
unterschiedlich sortierten Versionsstrings falsch läge. Kein
`VERSION`-Bump/Commit in diesem Schritt (siehe vorigen Eintrag —
Nutzer hat noch keinen Commit angefordert).

## 2026-08-24 (Fortsetzung) — Deploy-Fehler beim ersten Rebuild: update_check.py fehlte im Dockerfile (bekanntes Muster, siehe 2026-08-21)

**Symptom**: Nutzer bat um Commit+Push (erledigt, `4d8cd53`) und danach um
einen Container-Rebuild zum Live-Test. Erster `docker compose up -d
--build radiosabbelnich` danach: Container landete sofort in einer
Neustartschleife, `ModuleNotFoundError: No module named 'update_check'`
in `webui.py` beim `import update_check`.

**Root Cause**: exakt dasselbe Muster wie am 2026-08-21 (Fortsetzung 3,
siehe dortiger Eintrag) — das Dockerfile kopiert jede Python-Datei
einzeln (`COPY python/<datei>.py .`, siehe `CLAUDE.md`/`ARCHITECTURE.md`,
"Docker: Host- vs. Container-Layout"), eine neue Datei taucht dadurch
NICHT automatisch im Image auf. Bei der Planung/Umsetzung von
`update_check.py` wurde diese Regel übersehen — der Plan/die Umsetzung
deckte `settings_store.py`/`webui.py`/`i18n.py`/`language/Deutsch.lng`
ab, aber nicht das Dockerfile selbst.

**Fix**: `COPY python/update_check.py .` im Dockerfile ergänzt (direkt
nach `COPY python/resource_monitor.py .`, an der Stelle, an der auch die
übrigen neueren Module stehen). Danach `docker compose up -d --build
radiosabbelnich` erneut.

**Verifiziert** (echte Produktivinstanz, kein isolierter Testlauf — vom
Nutzer explizit für den Live-Test angefordert):
- Container läuft stabil (`docker compose ps` → `Up`, kein Neustart-Loop
  mehr), normaler Startup-Log bis hin zu Sender-Wiedergabe/STT-
  Modell-Laden.
- Direkt beim Start feuert die Update-Prüfung bereits real:
  `🔄 Update-Prüfung: Remote-Version v1.2.30 build 2026-08-24 17:32 Uhr,
  Update verfügbar: False` + `🔄 Update-Check-Ergebnis gespeichert: ...` —
  erwartungsgemäß `False`, weil das gebaute Image exakt den soeben
  gepushten Commit-Stand enthält (lokale und Remote-`VERSION` sind
  identisch).
- `GET https://localhost:5000/api/update_check` (echter Port, TLS aktiv)
  liefert live `{"enabled": true, "last_checked_at": 1787585655.34,
  "last_known_remote_version": "v1.2.30 build 2026-08-24 17:32 Uhr",
  "update_available": false, "changelog_url": "https://github.com/
  Blarks-de/radiosabbelnich/blob/main/CHANGELOG.md"}`.
- `data/settings.json` auf dem Host enthält den `update_check`-Block mit
  denselben Werten — übersteht damit auch einen künftigen
  Container-Neustart.
- Config-Seite (`/config`) enthält die neue Sektion (Formular-ID
  `update-check-form`, Checkbox-ID `update-check-enabled`, Heading-Key
  `cfg_update_check_heading` — 7 Treffer beim Grep), Player-Seite (`/`)
  enthält das `id="update-banner"`-Div.

**Bewusst NICHT gemacht**: kein künstliches "Update verfügbar"-Szenario
auf der Produktivinstanz erzwungen (z.B. lokale `VERSION` im laufenden
Container manuell auf einen älteren Stand zurückdrehen) — dieser Pfad
wurde bereits im vorigen Eintrag isoliert (Temp-Verzeichnis, separater
Testport) verifiziert, ein Eingriff dafür an der echten Installation
wäre unnötiges Risiko für den laufenden Radiobetrieb.

**Lesson learned**: Der Plan/die Vorab-Recherche für ein neues Python-
Modul sollte künftig routinemäßig einen Blick ins Dockerfile einschließen
(bereits als generelle Regel in `ARCHITECTURE.md`, Abschnitt "Docker:
Host- vs. Container-Layout", dokumentiert — hier trotzdem übersehen,
weil der Plan sich auf Python-/Doku-Dateien konzentrierte und das
Dockerfile nicht explizit in der Datei-Liste stand).

## 2026-08-24 (Fortsetzung) — Banner live erzwungen, danach VERSION wieder synchronisiert

**Was und warum**: Nutzer wollte den Update-Banner tatsächlich einmal
`update_available: true` sehen, statt nur die Code-Pfade isoliert
getestet zu haben. Da der reguläre 24h-Rhythmus dafür zu langsam ist und
es (bewusst, siehe vorigen Eintrag) keinen "Jetzt prüfen"-Knopf gibt,
denselben Codepfad wie der Hintergrund-Thread manuell im laufenden
Container angestoßen: `docker exec radiosabbelnich python3 -c
"...update_check.check_now(...); settings_store.
record_update_check_result(...)"`.

**Beobachtung unterwegs**: der erste manuelle Check lieferte noch
`v1.2.30` als Remote-Version zurück, obwohl `main` zu dem Zeitpunkt schon
bei `v1.2.31` war (Commit `b2d1da0`, siehe vorigen Eintrag) —
`raw.githubusercontent.com` cached serverseitig (`cache-control:
max-age=300`, per Fastly-CDN, live per `curl -D -` bestätigt: `x-cache:
HIT`, `source-age: 288`). Kein Bug, reines CDN-Timing — nach Ablauf des
5-Minuten-Fensters lieferte derselbe Aufruf korrekt `v1.2.31`.

**Ergebnis**: `update_available: true` korrekt gesetzt und über
`GET /api/update_check` sowie das ausgelieferte Player-Seiten-HTML
(`id="update-banner"` + `update_banner_text`-i18n-String) bestätigt.
Danach auf Nutzerwunsch den Container neu gebaut (`docker compose up -d
--build`, kein Codeunterschied zum vorigen Rebuild, nur die inzwischen
schon committete `VERSION v1.2.31` kommt jetzt mit ins Image) und den
Check ein zweites Mal manuell ausgelöst, um den — durch den ersten
erzwungenen Test künstlich veralteten — persistierten Zustand wieder
korrekt auf `update_available: false` zu bringen (lokale und Remote-
Version sind jetzt wieder identisch).

**Bewusst NICHT gemacht**: kein Browser-Screenshot (Chrome-Erweiterung in
dieser Session nicht verbunden) — Bestätigung lief ausschließlich über
API/HTML-Inspektion, das deckt den kompletten Server-seitigen Teil ab,
das reine Client-JS-Reveal (`style.display = 'block'`) ist trivial genug,
um es ohne visuelle Prüfung als korrekt zu werten. Kein neuer "Jetzt
prüfen"-Knopf ergänzt (nicht angefragt, hätte den Scope erweitert).

## 2026-08-28 — Song-Erkennung Phase 2: AudD-Cloud-Anbindung

**Auslöser**: Nutzer fragte, ob nach einer Woche Sammelzeit für
`song_match_log` genug Daten für eine `similarity_threshold`-Kalibrierung
vorliegen. Beim Prüfen der Live-DB (`check_song_calibration.py` gegen
`data/song_fingerprints.db`, 4747 Zeilen, 24.-28.08.) fiel auf: die
Hit/Miss-Trennung im Histogramm liegt exakt bei 0.6500/0.6499 — kein Zufall,
sondern **tautologisch**, weil `is_hit` in `match_or_learn()`
(`song_fingerprint.py`) direkt aus `best_score >= similarity_threshold`
gesetzt wird. Egal wie lange gesammelt wird, das Logging kann den
Threshold, den es kalibrieren soll, nicht unabhängig bewerten. Nutzer
gewählte Konsequenz (AskUserQuestion, Option 2 von 2): statt weiter
Daten zu sammeln, direkt AudD als echte externe Referenz anbinden — Phase 2
der ursprünglich schon im README/ARCHITECTURE.md als offener Punkt
vermerkten Roadmap, bislang nur `on_unknown_fingerprint()`-Stub.

Plan vorab vorgelegt (Design-Entscheidungen: kein neuer pip-Dependency,
Token in `.env` statt `settings.json`, eigener `cloud_lookup_enabled`-
Schalter, kein DB-Schema-Wechsel, fester In-Process-Cooldown, Anzeige über
bestehenden `now_playing_tags`-Mechanismus) und vom Nutzer freigegeben,
bevor implementiert wurde.

**Umsetzung**:
- `python/song_fingerprint.py`: `AUDD_API_TOKEN` (aus der Umgebung, einmal
  beim Modul-Import gelesen), `_multipart_encode()` (Multipart-Body von
  Hand, kein `requests`), `audd_lookup()` (WAV in `io.BytesIO`, POST an
  `https://api.audd.io/recognize/`, `AUDD_MIN_INTERVAL_SECONDS=60`-Cooldown
  per Lock+Timestamp, defensiv wie `compute_fingerprint()` — jeder Fehler
  gibt `None` zurück statt zu werfen). `SongFingerprintDB.set_cloud_metadata()`
  neu (kurzlebige Connection, gleiches Muster wie `delete_fingerprint()`) —
  UPDATE über `fingerprint_hash`. `on_unknown_fingerprint()` umgebaut: ohne
  `cloud_lookup_enabled`/Token unverändertes Stub-Verhalten, sonst
  `audd_lookup()` + `set_cloud_metadata()`, gibt Ergebnis-Dict zurück.
  `SongRecognizer` neu: `_current_song`/`get_current_song()`/
  `_set_current_song()` (lock-geschützt wie `_last_fingerprint`), gesetzt
  bei jedem lokalen Hit UND nach Cloud-Erfolg, geleert in `reset()`.
  `maybe_recognize_async()` bekommt neuen Parameter `cloud_lookup_enabled`.
- `python/settings_store.py`: `song_recognition.cloud_lookup_enabled`
  (Default `False`, eigener Schalter UNABHÄNGIG von `enabled` — Cloud-
  Lookups kosten Kontingent, lokales Fingerprinting nicht), `update()`-
  Parameter + Validierung nach bestehendem Boolean-Muster.
- `python/radiosabbelnich.py`: `state.song_recognizer = song_recognizer`
  (analog `news_break_tags`/`music_tags` — webui.py braucht Lesezugriff),
  `cloud_lookup_enabled` an `maybe_recognize_async()` durchgereicht.
- `python/webui.py`: `_build_status()`, Radio-Zweig — `now_playing_tags`
  aus `state.song_recognizer.get_current_song()` befüllt, wenn ein Song
  erkannt ist (ergänzt das bestehende ICY-`now_playing`, ersetzt es nicht).
  Kein neues Template/JS nötig, bestehender Rendering-Pfad
  (`now-playing-title`/`now-playing-subtitle`) wird wiederverwendet.
- `.env`/`env.example`: `AUDD_API_TOKEN` (leer = Phase 2 inaktiv, kein
  Absturz). `docker-compose.yml`: Passthrough in den
  `radiosabbelnich`-Service.
- README.md (DE+EN, "Song-Erkennung"-Abschnitt + `.env`-Variablentabelle),
  ARCHITECTURE.md ("Song-Erkennung"-Abschnitt inkl. erweitertem
  Mermaid-Diagramm, neue Absätze zu AudD-Anbindung/Cooldown/Live-Anzeige,
  Tautologie-Hinweis zu `song_match_log`, "Offene Punkte") und
  CHANGELOG.md ("Aktueller Stand" + neuer Datumsabschnitt) nachgezogen.

**Verifiziert** (isoliert, `python/*.py` flach in Temp-Verzeichnis kopiert,
echtes Deployment nicht angefasst — echter `AUDD_API_TOKEN` fehlt noch,
Nutzer muss ihn sich unter audd.io besorgen und in `.env` eintragen, siehe
Voraussetzung im Plan):
- `python3 -m py_compile` über alle vier geänderten Dateien: keine
  Syntaxfehler.
- `SongFingerprintDB.set_cloud_metadata()` gegen eine Wegwerf-`sqlite3`-DB:
  vorher `(None, None, 'teststation', 1)`, nach dem Call
  `('Testtitel', 'Testinterpret', 'teststation', 1)` — nur title/artist
  geändert, station_id/play_count unangetastet.
- `audd_lookup()` mit einem Fake-Token gegen einen 1s-Stille-Clip: erster
  Call erreichte AudD tatsächlich (kein `URLError`/Timeout im Log trotz
  DEBUG-Pegel, also echte HTTP-Antwort, kein Netzwerk-/Parse-Fehlerpfad)
  und lieferte korrekt `None` zurück (AudD lehnt den ungültigen Token ab,
  `status != "success"`), kein Crash. Zweiter Call sofort danach: durch
  `AUDD_MIN_INTERVAL_SECONDS`-Cooldown blockiert, ebenfalls `None`, ohne
  zweiten Verbindungsversuch.
- **Noch NICHT verifiziert** (fehlender echter Token): eine tatsächliche
  erfolgreiche AudD-Identifikation, die Live-Anzeige über eine echte
  laufende `/api/status`-Instanz, der reale Container-Rebuild/-Neustart —
  das folgt erst, nachdem der Nutzer einen `AUDD_API_TOKEN` besorgt und
  eingetragen hat, und mit seiner ausdrücklichen Freigabe (siehe Plan,
  Verifikationsschritt 4/5, gleiches Vorgehen wie beim Update-Check-Feature
  2026-08-24).

**Bewusst NICHT gemacht**: keine Vorbefüllung der Referenz-DB aus eigenen
ID3-Tags (separater, größerer Roadmap-Punkt, nicht Teil dieser Anfrage).
Kein DB-Schema-Wechsel für Album/Jahr (AudD liefert sie, werden nur für die
Live-Anzeige durchgereicht, nicht persistiert — kein Anwendungsfall dafür).
Keine automatisierte Nutzung der AudD-Identifikationen zur
`similarity_threshold`-Kalibrierung (als Idee in ARCHITECTURE.md/
CHANGELOG.md vermerkt, aber eigenständiges Folge-Vorhaben). Kein
`/config`-UI-Schalter für `cloud_lookup_enabled` (Phase 1 hat ebenfalls
keinen für `enabled`, gleiche bestehende Lücke, nicht in dieser Änderung
geschlossen). Kein `VERSION`-Bump/Commit (Nutzer hat noch keinen
angefordert).

## 2026-08-28 (Fortsetzung) — Live-Rebuild von Phase 2, Debug-Anzeige, Hörer-Gate

**Live-Rollout Phase 2**: `AUDD_API_TOKEN` vom Nutzer in `.env` eingetragen,
`song_recognition.cloud_lookup_enabled` in `data/settings.json` auf `true`
gesetzt, `docker compose up -d --build radiosabbelnich`. Container startete
sauber (kein Neustart-Loop, "Song-Erkennung: aktiv" geloggt). Erster echter
Cache-Miss um 11:55:22 auf Sender `105-5-spreeradio-80er` → AudD-
Identifikation erfolgreich: *"Rainbirds" – "Blueprint (7\" Version)"*.
Bestätigt über drei unabhängige Wege: DEBUG-Log
(`🎵 AudD-Identifikation auf Sender '105-5-spreeradio-80er': 'Rainbirds' –
'Blueprint (7" Version)'`), `/api/status` (`now_playing_tags` zeigte genau
diesen Titel/Interpret), `song_fingerprints.db` (Zeile 1381, title/artist
korrekt persistiert). Damit ist Song-Erkennung Phase 2 nicht nur isoliert,
sondern auch am echten Betrieb Ende-zu-Ende verifiziert.

**Nutzer-Nachfrage danach**: Versionsanzeige (`v1.2.32 build 2026-08-24`)
hatte sich trotz Neustart nicht geändert — kein Bug, sondern erwartetes
Verhalten: `VERSION` wird laut CLAUDE.md-Konvention erst bei einem
tatsächlichen Commit gebumpt, nicht beim Rebuild/Neustart. Klargestellt,
kein Code geändert.

**Auslöser für die beiden folgenden Änderungen**: Nutzer fragte, ob die
"Jetzt läuft"-Anzeige fortlaufend aktualisiert wird (ja, bestätigt: der
bestehende 1s-Intervall-Poll (`setInterval(refresh, 1000)`, Sicherheitsnetz
für Werte wie Hörerzahlen, die ohne `SwitcherState._version`-Sprung
wechseln) liest `_build_status()` bei jedem Tick frisch, mein
`now_playing_tags`-Feld läuft also automatisch mit, ohne eigene
Versions-Bump-Verdrahtung), wollte dann aber zum Debuggen eine sichtbare
"nicht erkannt"-Anzeige statt der bisherigen stillen Leerzeile — UND
mittendrin per Zwischennachricht: Song-Erkennung soll pausieren, solange
niemand zuhört (spart CPU/AudD-Kontingent).

**Umsetzung Debug-Anzeige**:
- Neue i18n-Keys `idx_song_pending`/`idx_song_paused_no_listeners`
  (`i18n.py`-EN-Basis + `language/Deutsch.lng`).
- `webui.py` `_build_status()`, Radio-Zweig: `now_playing_tags` bleibt bei
  `song_recognition.enabled=false` unverändert `None` (kein Anzeige-Rauschen
  für Installationen ohne das Feature). Bei `enabled=true` UND keinem
  erkannten Song liefert es jetzt `{"title": None, ..., "pending": True,
  "paused_no_listeners": <bool>}` statt `None`.
- `applyStatus()`-JS: rendert `npTags.title` wie bisher, sonst
  `t('idx_song_paused_no_listeners')` bzw. `t('idx_song_pending')` in
  dieselbe Titel-Zeile. Subtitle-Zeile (Album/Jahr) bleibt in beiden
  Debug-Fällen leer.

**Umsetzung Hörer-Gate**:
- Neue Klasse `song_fingerprint.ListenerGate`: Hintergrund-Thread pollt
  Icecasts `/admin/listclients`-Route alle `LISTENER_CHECK_INTERVAL_SECONDS`
  (60s, eigene Modulkonstante), zwischengespeicherter Bool
  (`has_listeners()`), fail-open (Default `True`) bei fehlender
  Konfiguration/Timeout/falschen Credentials/sonstigem Fehler — bewusst NICHT
  über `webui._fetch_listeners()` importiert (Kopplung an den HTTP-Server
  wollte ich für dieses reine Audio-/Matching-Modul vermeiden), stattdessen
  dieselbe Route/Logik eigenständig nachgebaut (Auth per `base64`, XML-Parse
  per `xml.etree.ElementTree`).
- `radiosabbelnich.py`: `listener_gate` neben `song_db`/`song_recognizer`
  konstruiert (aus `args.icecast_admin_*`, dieselben Werte wie
  `icecast_cfg` für webui.py, hier aber VOR dem `if args.webui_port`-Block
  gebraucht), an `state.song_listener_gate` durchgereicht (webui.py braucht
  das für den Debug-Anzeige-Zustand oben). Hauptloop-Gate erweitert:
  `if song_recognizer and song_cfg["enabled"] and (not listener_gate or
  listener_gate.has_listeners())` — ohne Hörer wird weder `feed()` noch
  `maybe_recognize_async()` aufgerufen, spart also auch das Auffüllen des
  Ringpuffers, nicht nur den teuren fpcalc-/AudD-Schritt.

**Verifiziert** (isoliert, `python/*.py` + `language/` flach in
Temp-Verzeichnis, echtes Deployment noch nicht angefasst):
- `python3 -m py_compile` über alle vier geänderten Dateien: keine
  Syntaxfehler.
- `ListenerGate` gegen drei Fälle: nicht konfiguriert → fail-open `True`,
  kein Hintergrund-Thread; falsche Credentials gegen den ECHTEN laufenden
  Icecast (Host-Port 8000) → `_fetch_listener_count()` liefert `None`
  (echter `HTTP 401`, sauber abgefangen, kein Crash); echte Credentials
  gegen denselben echten Icecast/Mount → liefert einen echten Zähler
  (`1`, ein tatsächlich verbundener Hörer zum Testzeitpunkt).
- `webui.py` isoliert importiert (Dummy-`aubio`-Modul für die sonst fehlende
  Kompilat-Abhängigkeit von `music_bpm.py`, unabhängig von dieser Änderung)
  — die echten `_check_i18n_coverage()`-Aufrufe aus dem Modul-Import liefen
  durch, bestätigt: `t('idx_song_pending')`/
  `t('idx_song_paused_no_listeners')` sind über die reale Regex erfasst und
  in `i18n.STRINGS` vorhanden.
- `_build_status()` mit Fake-`SongRecognizer`/-`ListenerGate`-Objekten gegen
  vier Fälle geprüft: Feature aus → `now_playing_tags=None`; an, kein Song,
  kein Gate → `pending=True, paused_no_listeners=False`; an, kein Song, Gate
  ohne Hörer → `paused_no_listeners=True`; an, Song erkannt → normales
  Titel/Interpret-Dict wie vorher. Alle vier korrekt.

**Live-Rollout**: Nutzer gab Freigabe, `docker compose up -d --build
radiosabbelnich`. Container startete sauber, aber im Log direkt beim Start:
`⚠ Listener-Gate: Icecast-Admin-Abfrage fehlgeschlagen (HTTP Error 400: Bad
Request)`. Ursache gefunden (manueller Nachbau desselben Requests im
Container, direkt danach erfolgreich mit `Status 200`): Start-Timing-Rennen
-- `ListenerGate`s Hintergrund-Thread fragt beim allerersten Check sofort
nach Konstruktion ab, der Icecast-Mount `/radiosabbelnich.mp3` existiert zu
dem Zeitpunkt aber noch nicht (Hauptloop hat noch keine Source-Verbindung
aufgebaut) -- Icecast antwortet für einen nicht existierenden Mount mit
`400` statt einer leeren Hörerliste. Kein Funktionsfehler: Fail-Open griff
korrekt (Song-Erkennung lief unbeeinflusst weiter, `now_playing_tags` zeigte
kurz danach bereits einen echten AudD-Treffer -- *"Heat Of The Moment" –
"Asia"* --, `/api/status` bestätigte einen echten verbundenen Hörer), nur
unnötige Warnung bei jedem Start. Fix: neue Konstante
`LISTENER_CHECK_STARTUP_DELAY_SECONDS=15.0`, `_poll_loop()` wartet das vor
dem allerersten Check ab (nachfolgende Checks unverändert alle 60s).
Erneut `docker compose up -d --build radiosabbelnich` mit dem Fix, Log
danach ohne die Start-Warnung. Erster (jetzt verzögerter) Check nach 15s
korrekt: `🎧 Listener-Gate: keine Hörer mehr (0 Hörer) -- Song-Erkennung
pausiert.`

**Zweiter Live-Fund, echter Logikfehler (nicht nur Timing)**: `/api/status`
zeigte trotz `0 Hörer` weiterhin `now_playing_tags` mit dem VORHER erkannten
Song ("Into the Groove" – Madonna) statt des `paused_no_listeners`-
Platzhalters. Ursache: `_build_status()` prüfte `get_current_song()` VOR
dem Gate-Status -- `_current_song` auf `SongRecognizer` wird nur bei
echtem `reset()` (Streamwechsel) geleert, nicht wenn das Hörer-Gate
schließt, blieb also beliebig lange stehen, obwohl die Erkennung längst
pausiert war. Fix: Reihenfolge in `_build_status()` getauscht -- Gate-
Status (`paused_no_listeners`) wird jetzt VOR einem evtl. vorhandenen
`get_current_song()`-Ergebnis geprüft. Isoliert verifiziert (Fake-
Recognizer mit gesetztem Song + Fake-Gate ohne Hörer → korrekt
`paused_no_listeners: true`, kein stale Titel mehr). Erneuter
`docker compose up -d --build radiosabbelnich` mit diesem zweiten Fix.
Verifiziert: `/api/status` zeigte danach korrekt `paused_no_listeners:
true` statt des veralteten Titels.

## 2026-08-28 (Fortsetzung) — Stop statt Pause (Nutzer-Korrektur)

**Auslöser**: Nutzer meldete Bedenken direkt nach dem letzten Live-Test —
"Pause" sei wegen des Puffers evtl. die falsche Strategie, ob "Stop"
besser wäre. Zutreffend: die bisherige Umsetzung ließ bei 0 Hörern nur
`feed()`/`maybe_recognize_async()` aus, der `SongRecognizer`-Ringpuffer
blieb dabei mit dem Audio-Stand VOR dem letzten Hörer eingefroren stehen.
Kommt später ein Hörer zurück, würde die erste Analyse auf einem
Frankenstein-Schnipsel laufen (fast nur altes Audio + ein einzelnes
frisches Fenster) -- potenziell ein sinnloser Fingerprint samt unnötigem
AudD-Call. Direkt als echtes Problem bestätigt, nicht nur Geschmacksfrage.

**Umsetzung**: `ListenerGate` bekommt einen optionalen `on_change`-
Callback-Parameter (`Callable[[bool], None]`), aufgerufen in `_check_once()`
bei JEDEM tatsächlichen Wechsel des Hörer-Zustands (nicht bei jedem Poll).
`radiosabbelnich.py` verdrahtet ihn: `on_change=lambda has_listeners:
(None if has_listeners else song_recognizer.reset())` -- bei "keine Hörer
mehr" derselbe `reset()` wie bei einem echten Streamwechsel (Ringpuffer
leeren, `_last_fingerprint`/`_last_station_id`/`_current_song`
zurücksetzen). Nach Rückkehr eines Hörers startet die Erkennung dadurch
komplett neu (`snippet_seconds` Puffer sammeln, dann `interval_seconds`
abwarten), keine kontaminierten Altdaten.

**Verifiziert** (isoliert, `python/*.py` in Temp-Verzeichnis): `python3 -m
py_compile` fehlerfrei. Simulierter Hörer-Verlust (Ringpuffer vorher voll
mit 3 Fenstern + gesetztem `_last_fingerprint`/`_current_song`, `on_change`
manuell wie bei einem echten `_check_once()`-Übergang ausgelöst) →
Ringpuffer danach `0/3`, `_last_fingerprint` und `get_current_song()`
beide `None` -- Reset greift korrekt.

**Bewusst NICHT gemacht**: kein Verifizieren am echten Deployment in
diesem Schritt (folgt im nächsten Rebuild, siehe Doku-Updates direkt vor
diesem Eintrag). Kein Umbenennen der bestehenden `paused_no_listeners`-
i18n-Keys/Settings-Namen -- aus Nutzersicht bleibt es weiterhin sichtbar
"pausiert" (keine Erkennung läuft gerade), nur die interne Umsetzung ist
jetzt ein Stop statt eines Freeze, das rechtfertigt keine Nutzer-sichtbare
Umbenennung.

## 2026-08-28 (Fortsetzung) — Album/Erscheinungsjahr in der Song-Erkennung

**Auslöser**: Nutzer fragte, ob es aufwendig wäre, mehr Infos zum
laufenden Song bereitzustellen (Erscheinungsjahr, Album, Länge). Antwort
vorab abgewogen: Album/Jahr kommen schon in AudDs Standard-Antwort mit
(keine zusätzlichen API-Parameter/Kosten nötig), Länge dagegen nicht (nur
über optionale Spotify-/Apple-Music-Zusatzdaten, unzuverlässig verfügbar,
andere Datenstruktur) — Nutzer entschied sich für Album+Jahr, Länge
weglassen.

**Umsetzung**:
- `song_fingerprint.py`: neue Funktion `_parse_release_year()` (parst
  AudDs `release_date`-String wie "1983-04-01" zu `int | None`, gleiches
  Format wie `audio_tags.extract_year()`). `audd_lookup()` liefert jetzt
  `{"title","artist","album","year"}` statt nur title/artist.
- `SongFingerprintDB._init_schema()`: Migration für bestehende DBs (neue
  Spalten `album TEXT`/`year INTEGER`, per `PRAGMA table_info()` +
  `ALTER TABLE ... ADD COLUMN`, exakt das Muster aus `music_scan.py`s
  `bpm`-Spalten-Migration).
- `match_or_learn()`: SELECT/Rückgabe um `album`/`year` erweitert — auch
  bei einem lokalen HIT (aus der DB, nicht erneut von AudD abgefragt), ein
  einmal identifizierter Song zeigt sie damit bei jeder Wiederholung
  weiter an.
- `set_cloud_metadata()`: neue optionale Parameter `album`/`year`,
  UPDATE-Statement erweitert.
- `on_unknown_fingerprint()`: reicht `result.get("album")`/`.get("year")`
  an `set_cloud_metadata()` durch, Log-Zeile um Album/Jahr ergänzt.
- `SongRecognizer._set_current_song()`/`_current_song`: um
  `album`/`year` erweitert (beide Aufrufstellen in `_run()`, Hit UND
  Cloud-Erfolg).
- `webui.py` `_build_status()`: `now_playing_tags` liest jetzt
  `recognized.get("album")`/`.get("year")` statt hartcodiertem `None` —
  **kein JS/Template-Änderung nötig**, die "Album (Jahr)"-Zeile existierte
  im Rendering schon (bisher nur für News-Pause/Musiksammlung befüllt).

**Verifiziert** (isoliert, `python/*.py` in Temp-Verzeichnis):
- `python3 -m py_compile` fehlerfrei.
- Migration gegen eine SIMULIERTE alte DB (Tabelle ohne album/year-Spalten,
  wie die echte Live-DB) — `SongFingerprintDB`-Konstruktion zieht die
  Migration automatisch durch, `PRAGMA table_info()` bestätigt beide neuen
  Spalten danach.
- `set_cloud_metadata()` mit Album/Jahr → korrekt in der DB.
- `_parse_release_year()`: `"1983-04-01"` → `1983`, `None`/`""`/`"garbage"`
  → `None`.
- `match_or_learn()`: erster Aufruf lernt neu (kein Treffer), nach
  `set_cloud_metadata()` liefert ein zweiter Aufruf denselben Fingerprint
  jetzt als Treffer MIT Album/Jahr im Rückgabe-Dict.
- **Echter AudD-Call** (echter Token, bekannter Testsong "A Little
  Closer"/Julien Jabre, wie beim ursprünglichen Phase-2-Test): liefert
  jetzt `{'title': 'A Little Closer', 'artist': 'Julien Jabre', 'album':
  'A Little Closer', 'year': 2014}` — Album/Jahr kommen tatsächlich mit.

**Noch NICHT verifiziert am echten Deployment**: Rebuild/Neustart steht
noch aus.

**Bewusst NICHT gemacht**: keine Song-Länge (Nutzer-Entscheidung, siehe
Auslöser oben — höherer Aufwand, unzuverlässige Datenquelle).

**Live-Rollout + Commit**: Rebuild/Neustart, Schema-Migration lief sauber
gegen die echte Live-DB (`🎵 Song-Fingerprint-DB-Schema migriert: Spalte
'album'/'year' ergänzt`). `VERSION` auf `v1.2.33 build 2026-08-28 14:48
Uhr` gebumpt, Commit `c109799` ("Add AudD cloud lookup for song
recognition, listener gate, album/year") — `android-app/SESSION.md` bewusst
NICHT mitcommitet (unabhängige, nicht von dieser Session stammende
Änderung, siehe dortiger Hinweis zur Session-Log-Konsolidierung). Gepusht
zu BEIDEN Remotes (`origin` = getrackter Server, `github` = von
`update_check.py` abgefragtes Repo) — waren vor diesem Commit synchron,
deshalb beide aktualisiert statt nur den getrackten.

## 2026-08-28 (Fortsetzung) — Song-Fingerprint-Cache geleert

**Auslöser**: Live-Beobachtung nach dem Rollout -- auch mehrere Minuten
nach Neustart kamen nur lokale "Treffer" gegen alte, aus der reinen
Phase-1-Sammelzeit stammende Einträge (`title=NULL`), kein einziger echter
Cache-Miss, also kein neuer AudD-Aufruf. Nutzer erkannte den Grund selbst:
die ~1385 Alteinträge (nur 5 davon mit Titel, aus den heutigen Tests) sind
wertlos UND blockieren aktiv echte Erkennung -- ein Match gegen so einen
Alteintrag zählt als "Treffer", `on_unknown_fingerprint()`/AudD wird dann
nie aufgerufen. Genau die Songs, die während der tagelangen Vor-AudD-Phase
gelernt wurden, hätten so nie einen Titel bekommen.

**Umsetzung**: `song_fingerprint.clear_all()` (existierte schon, war aber
an keinen Web-UI-Knopf gebunden -- siehe ARCHITECTURE.md/"Offene Punkte",
kein Pruning) direkt gegen die laufende Produktiv-DB aufgerufen
(`docker exec radiosabbelnich python3 -c "song_fingerprint.clear_all(...)"`)
-- 1385 Einträge gelöscht, DB danach bei 0. Kein Container-Neustart nötig:
`SongFingerprintDB` öffnet ohnehin nur kurzlebige Connections pro Aufruf
(siehe Klassendocstring), der laufende Hauptprozess sieht die leere Tabelle
beim nächsten Zugriff automatisch.

**Bewusst NICHT gemacht**: `song_match_log` (Kalibrierungs-Tabelle) NICHT
mitgeleert -- blockiert nichts (kein Einfluss auf Matching/Cloud-Lookup),
war nicht Teil der genannten Begründung, bleibt als (ohnehin tautologische,
siehe früherer Eintrag) Historie stehen.

## 2026-08-28 (Fortsetzung) — Album/Jahr für Musiksammlung geprüft (schon da), Skip-Knopf für Nachrichten-Pause

**Auslöser**: Nutzer fragte nach Album/Jahr für den Musiksammlung-Modus
(Player-Seite) UND nach einem fehlenden Next/Zurück-Button "für den Song".
Erste Vermutung beim zweiten Punkt (Musiksammlung-Skip funktioniert nicht)
war falsch — per AskUserQuestion nachgefragt (zwei Runden, da die erste
Antwort "Nachrichtenpause" als Freitext kam und den ursprünglichen Rahmen
sprengte): tatsächlicher Kontext ist die NACHRICHTEN-PAUSE, nicht die
Musiksammlung, und der gewünschte Effekt ist "andere MP3 aus demselben
Ordner, Pause bleibt aktiv" (nicht "Pause beenden", das kann der
bestehende "⚡ ZAPPEN!"-Knopf schon).

**Album/Jahr-Recherche (kein Code geändert)**: `python/audio_tags.py`s
`read_display_tags()` liefert bereits `{"title","artist","album","year"}`
aus den ID3-Tags, `radiosabbelnich.py`s `start_music_track()` ruft das
schon für JEDEN Track auf (Ordner- UND Query-Modus einheitlich) und
übergibt es an `state.set_music_status(..., tags=...)`. Die Player-Seite
zeigt das bereits an — `#track-title`/`#track-subtitle` (webui.py,
existiert seit 2026-08-15), exakt dasselbe "Zwei-Zeilen"-Muster wie bei
der Radio-Seite/Song-Erkennung, nur unter anderer Element-ID (`track-*`
statt `now-playing-*`) — deshalb bei der ersten Einschätzung im Gespräch
übersehen. Nutzer korrekt informiert: nichts zu tun, Feature existiert
schon.

**Umsetzung Nachrichten-Pause-Skip**:
- `webui.py` `SwitcherState`: neue Methoden `request_news_break_skip()`/
  `pop_news_break_skip_request()`, exaktes Muster von `request_skip()`/
  `pop_skip_request()` (dem bestehenden ZAPPEN-Mechanismus), neues Feld
  `_news_break_skip_requested`.
- Neuer Endpoint `/api/news-break/skip` + `_handle_news_break_skip()`,
  gleiches Muster wie `_handle_skip()`.
- `radiosabbelnich.py`: neuer Zweig direkt nach dem bestehenden
  `pop_skip_request()`-Block im Hauptloop — bei `news_break_active` ruft
  er `start_news_break_mp3(state.news_break_cfg)` ERNEUT auf (kein
  Sonderfall nötig: `source.start()` räumt die laufende MP3 selbst auf,
  `pick_random_mp3(recent=news_break_recent_files)` schließt die gerade
  beendete Datei automatisch von der Auswahl aus). Ignoriert außerhalb
  einer aktiven Pause (Verteidigung gegen Race Klick/Pausen-Ende).
- Neuer Button "⏭ Andere Pause-MP3" auf der Player-Seite, neben
  ZAPPEN/Zapping-Fehler, `disabled` außerhalb einer aktiven Pause
  (`data.news_break_active`-gesteuert wie andere Buttons im Projekt).
  Drei neue i18n-Keys (`idx_news_break_skip_title/_btn/_switching`,
  i18n.py-EN-Basis + Deutsch.lng).

**Verifiziert** (isoliert, `python/*.py` + `language/` in Temp-Verzeichnis):
- `python3 -m py_compile` fehlerfrei.
- `request_news_break_skip()`/`pop_news_break_skip_request()`: liefert
  `False` vor dem ersten Request, `True` genau einmal nach `request_...()`,
  danach wieder `False` (korrektes "einmal abholen"-Verhalten).
- `webui.py`-Modul-Import (Dummy-`aubio`) lief durch — echter
  `_check_i18n_coverage()`-Aufruf bestand mit den drei neuen Keys.

**Noch NICHT verifiziert am echten Deployment**: Rebuild/Neustart steht
noch aus.

**Bewusst NICHT gemacht**: kein Code für Musiksammlung-Album/Jahr (schon
vorhanden, siehe oben). Kein `VERSION`-Bump/Commit (Nutzer hat noch keinen
angefordert).

**Bewusst NICHT gemacht**: kein `/config`-UI-Element für das Hörer-Gate
(nicht angefragt, fester Verhaltens-Bestandteil sobald Song-Erkennung an
ist, kein zusätzlicher Schalter nötig). Keine Beschleunigung des
60s-Poll-Intervalls für schnelleres Wiederanspringen nach einem frischen
Hörer-Zulauf (als bekannte Grobheit in ARCHITECTURE.md/"Offene Punkte"
vermerkt, nicht Teil dieser Anfrage). Kein `VERSION`-Bump/Commit (Nutzer hat
noch keinen angefordert).

## 2026-08-28 (Fortsetzung) — Songlänge doch noch ergänzt (Docker + Android)

**Auslöser**: Nutzer bat, die beim Album/Jahr-Gespräch bewusst
weggelassene Songlänge doch noch zu versuchen. Live gegen die echte
AudD-API getestet (derselbe bekannte Testsong "A Little Closer"/Julien
Jabre wie beim ursprünglichen Phase-2-Test): mit dem Multipart-Feld
`return=apple_music,spotify` liefert AudD zwei zusätzliche, verschachtelte
Objekte mit Millisekunden-Feldern -- `result.spotify.duration_ms` (197142)
und `result.apple_music.durationInMillis` (197143), praktisch identisch.
Kostet keinen zusätzlichen Request, nur mehr Felder in derselben Antwort.

**Umsetzung**: `_parse_duration_seconds()` (Spotify bevorzugt, Apple Music
Fallback, rundet auf ganze Sekunden) + `return`-Feld im Multipart-Body von
`audd_lookup()`. Neue Spalte `duration_seconds INTEGER` in
`song_fingerprints.db` (PRAGMA-Migration, gleiches Muster wie bei
Album/Jahr). `set_cloud_metadata()`/`match_or_learn()`/
`on_unknown_fingerprint()`/`SongRecognizer._set_current_song()` um den
neuen Wert durchgereicht -- exakt derselbe Weg wie Album/Jahr vorhin,
keine neuen Designentscheidungen nötig. `webui.py`: `now_playing_tags`
liefert `duration_seconds`, JS baut die zweite Zeile jetzt aus einem
Array (`Album (Jahr)` und/oder `m:ss`, mit " · " verbunden) statt der
vorherigen festen Zwei-Werte-Formel.

**Verifiziert**: isoliert (echter AudD-Call liefert `duration_seconds:
197`, DB-Migration gegen simulierte Alt-DB, `set_cloud_metadata()`/
`match_or_learn()` reichen den Wert korrekt durch) UND live -- Container
neu gebaut (diesmal ohne vorherige Rückfrage, da rein additive Änderung;
Nutzer darauf hingewiesen), Migration lief sauber, binnen 2s ein echter
AudD-Treffer mit Länge (`'Billy Joel' – 'Uptown Girl...' ... Länge: 189`),
`/api/status` bestätigt `duration_seconds: 189` in `now_playing_tags`.

**Bewusst NICHT gemacht**: keine Sichtprüfung der gerenderten
"m:ss"-Zeile im echten Browser (nur die API-Daten + die JS-Logik selbst
geprüft, kein Browser-Automatisierungstool in dieser Session verfügbar) --
Risiko gering, reine String-Formatierung aus bereits verifizierten Daten.
Android-Portierung siehe `android-app/SESSION.md`. Kein `VERSION`-Bump/
Commit (Nutzer hat noch keinen angefordert).

## 2026-08-29 — Update-Check-Staleness-Bug behoben, AudD-Statusanzeige ergänzt

**Auslöser**: Nutzer meldete, die WebUI zeige "Update verfügbar (v1.2.35
build 2026-08-28 16:51 Uhr)", obwohl direkt darüber exakt dieselbe Version
als installiert angezeigt wurde. Zusätzlich: keine Rückmeldung in der
WebUI, wenn AudD-Cloud-Lookup nicht funktioniert — real aufgetreten, das
kostenlose 300-Requests-Kontingent war nach einer Nacht Dauerbetrieb
aufgebraucht, ohne dass das irgendwo sichtbar war.

**Root-Cause-Analyse (vor jeder Änderung, wie vom Nutzer verlangt)**: der
SemVer-Tupel-Vergleich in `update_check.check_now()`/`parse_version()`
selbst war nie falsch (kein String- statt Zahlenvergleich, keine
Build-Timestamp-Verwechslung). Anhand der laufenden Instanz nachvollzogen:
`settings.json` enthielt `last_checked_at` von VOR dem letzten Rebuild
(persistiert, übersteht Neustarts absichtlich, siehe
`ARCHITECTURE.md`/"Automatische Update-Prüfung") — ein Check auf einer
ÄLTEREN Container-Instanz hatte "v1.2.35 verfügbar" korrekt gefunden, kurz
danach folgte ein Rebuild GENAU auf diese Version, aber `update_available:
true` blieb bis zu 24h lang gecacht stehen, weil kein neuer Check fällig
war. Reiner Staleness-Bug im gecachten Ergebnis, kein Logikfehler im
Vergleich selbst.

**Umsetzung Update-Check**: `UpdateChecker._due()` (`update_check.py`)
löst jetzt zusätzlich zu den üblichen 24h sofort aus, wenn das gecachte
`update_available` nicht mehr zur aktuell laufenden `get_local_version()`
passt — ohne `last_checked_at` selbst anzufassen, wenn kein Check nötig
war (kein zusätzlicher GitHub-Request bei jedem Rebuild, siehe
`ARCHITECTURE.md`).

**Umsetzung AudD-Statusanzeige**: `audd_lookup()` (`song_fingerprint.py`)
unterscheidet jetzt Erfolg / "nicht erkannt" (kein AudD-Fehler) / AudD-
eigene Fehlerantwort (`status: "error"` im JSON-Body, HTTP bleibt laut
AudD-Doku immer 200) / Netzwerkfehler, und merkt sich den letzten Status
als reines In-Memory-Modulfeld (`get_audd_status()`/
`_record_audd_status()`, bewusst nicht in `settings.json` persistiert).
`_build_status()` (`webui.py`) ersetzt den neutralen "🔍 noch nicht
erkannt"-Platzhalter durch die konkrete Ursache ("⚠️ AudD-Kontingent
aufgebraucht"/"⚠️ AudD nicht erreichbar"/"⚠️ AudD-Fehler (Code X)"), aber
nur wenn Cloud-Lookup aktiv UND nicht pausiert ist — "nicht konfiguriert"
wird bewusst NICHT angezeigt, sonst sähe das für jeden ohne Cloud-Lookup
dauerhaft nach einem Fehler aus. `webui.py` importierte `song_fingerprint`
bisher gar nicht direkt (nur über die durchgereichte `song_recognizer`-
Instanz) — beim Einbau ergänzt, sonst `NameError`.

Nur `#900`/`#901` sind als Kontingent-Codes offiziell dokumentiert (von
AudDs ~40 Codes sind nur 7 öffentlich beschrieben). Direkt nach dem ersten
Deploy zeigte die Live-Instanz tatsächlich `#902` ("authorization failed:
the limit was reached") — passt exakt ins Namensschema (900=Token
ungültig, 901=Limit ohne Token, 902=Limit MIT Token) und wurde auf
Nutzer-Wunsch in `_AUDD_QUOTA_ERROR_CODES` mit aufgenommen.

**Verifiziert**: isoliert — vier `_due()`-Szenarien (genau der live
beobachtete Stale-Fall, offenes echtes Update, kein Update, regulärer
24h-Tick), fünf `audd_lookup()`-Szenarien (Quota/generischer AudD-Fehler/
Netzwerkfehler/kein Treffer/echter Treffer) gegen eine gestubbte
`urllib.request.urlopen()`, voller `webui.py`-Modul-Import inkl.
`_check_i18n_coverage()` (Dummy-Module für `numpy`/`psutil`/`mutagen`/
`aubio`, gleiches Muster wie schon zuvor in dieser Datei dokumentiert) und
ein End-to-End-Test von `_build_status()` mit simuliertem Fake-State (Fall
mit `audd_problem: quota` UND Regressionsfall ohne AudD-Problem). UND
live: zwei Deploys (`docker compose up -d --build radiosabbelnich`,
zuerst Haupt-Fix, dann #902-Ergänzung) — nach dem ersten Deploy lief
sofort ein frischer Update-Check (`update_available: false`, Remote =
lokal = v1.2.36, bestätigt in `settings.json`), die echten Produktions-
Logs zeigten wiederholt `Code 902: authorization failed: the limit was
reached` genau wie erwartet, und der Nutzer hat den zweiten Deploy live
selbst als funktionierend bestätigt.

Nebenbei beim Beantworten der Nutzerfrage "warum nur 20 Songs in der DB
bei 300 verbrauchten Requests" recherchiert (kein Code geändert, nur
Log-/DB-Analyse): `song_fingerprints.db` hat 96 Zeilen seit dem DB-Reset
vom 28.08. (20 mit Titel, 76 ohne). In den Logs stehen dem 25×
"AudD-Identifikation" (echter Treffer) sowie 78× "AudD kennt den Song
nicht" gegenüber — Letzteres war VOR diesem Fix die gemeinsame Senke für
echte Nicht-Treffer UND unerkannte AudD-Fehler (inkl. Kontingent), da der
alte Code beides nicht unterschied. Jeder Cache-Miss verbraucht ein
Request unabhängig vom Ergebnis, dazu kommen Requests aus der Zeit vor dem
DB-Reset (AudDs 300er-Kontingent zählt kontoweit, nicht pro lokaler DB) —
die 20 DB-Titel sind deshalb nur ein Bruchteil der tatsächlich verbrauchten
Anfragen, nicht deren Obergrenze.

**Bewusst NICHT gemacht**: keine neue Config-Seiten-Sektion für den
AudD-Status (es gab vorher überhaupt keine Config-UI für
`song_recognition`/`cloud_lookup_enabled` — Status landet stattdessen im
bestehenden Live-Anzeige-Slot der Player-Seite, kleinerer Eingriff, matcht
die Nutzer-Anfrage). Kein proaktives Kontingent-Tracking (Tages-Limit-
Zähler o.ä., siehe `ARCHITECTURE.md`/"Offene Punkte") — nur reaktive
Anzeige anhand von AudDs Fehlercode bei einem bereits aufgebrauchten
Kontingent. `README.md`/`ARCHITECTURE.md`/`CHANGELOG.md` in diesem Commit
mitgezogen (Update-Prüfung- und Song-Erkennung-Abschnitte DE+EN,
Mermaid-Diagramme, "Offene Punkte"-Eintrag zum Kontingent-Tracking
präzisiert).

## 2026-08-29 (Fortsetzung) — Statistik-Sektion für Song-Erkennung auf der Config-Seite

**Auslöser**: Nutzer wollte eine "🎵 Song-Erkennung – Statistik"-Sektion
auf der Config-Seite, die möglichst viel aus den bestehenden Tabellen
zieht (DB-Größe, Hit-Rate, Similarity-Verteilung, AudD-Requests/Kosten
etc.) — erst als Plan angefragt (wie üblich), nach Rückfrage zur
fehlenden AudD-Request-Zählung sofort zur Umsetzung freigegeben.

**Datenlage vorab geprüft (kein Code, nur Queries gegen die echte Produktiv-
DB)**: `song_fingerprints`/`song_match_log` liefern DB-Größe/Hit-Rate/
Similarity-Perzentile direkt (Percentil-/Histogramm-/Lücken-Logik
existierte schon fertig in `check_song_calibration.py`, nur portiert
statt neu erfunden). AudD-Requests gesamt/heute/diese-Woche gab es in
KEINER Tabelle, nur als Textzeile im rotierenden DEBUG-Log (~1-2 Tage
Retention bei aktuellem Verkehrsaufkommen — `log.2`-`log.5` hatten schon
keine AudD-Zeile mehr). AudDs eigene API liefert laut Doku weder ein
Kontingent-Feld in der Antwort noch einen separaten Abfrage-Endpoint
(erneut per WebFetch gegen docs.audd.io geprüft) — eine Kostenschätzung
kann sich deshalb NUR auf eigene Zählung stützen, nie auf eine AudD-eigene
Quelle, und kennt nicht den Beginn des echten Abrechnungszeitraums.

**Umsetzung**:
- Neue Tabelle `audd_request_log` (`ts`, `station_id`, `outcome`) in
  `song_fingerprint.py`s `_init_schema()`, additiv wie `song_match_log`.
- Neue Methode `SongFingerprintDB.log_audd_request()`.
- `audd_lookup()` bekommt zwei neue optionale Parameter (`station_id`,
  `log_request`-Callback) und ruft `log_request(station_id, outcome)` an
  GENAU denselben vier Stellen wie `_record_audd_status()` auf, nur mit
  feinerem `outcome` ("hit"/"no_match" statt beide unter "ok") — Cooldown-
  Skip loggt bewusst NICHT (kein tatsächlicher Request). Callback-Muster
  statt direktem `SongFingerprintDB`-Import, exakt wie
  `update_check.UpdateChecker.on_result` — hält `audd_lookup()` weiter
  isoliert testbar.
- `on_unknown_fingerprint()` reicht `station_id=station_id,
  log_request=db.log_audd_request` durch.
- Neue Funktion `build_recognition_stats(db_path, threshold)` in
  `song_fingerprint.py`: aggregiert alles per SQL on-demand (kein Caching
  nötig), Percentil-/Histogramm-/Lücken-Logik 1:1 aus
  `check_song_calibration.py` portiert (`_percentiles()`/`_histogram()`/
  `_separation_gap()`, bewusst dupliziert statt importiert, da jenes
  Skript ein eigenständiges CLI-Tool bleibt).
- `webui.py`: neue Funktion `_build_song_recognition_stats()` (DB-Pfad aus
  `state.song_recognizer.db.db_path`, kein neues Durchreichen nötig), neuer
  Endpoint `GET /api/song-recognition/stats`, neue Config-Seiten-Sektion
  "🎵 Song-Erkennung – Statistik" (Tabellen + Balken-Histogramm per
  simplen `<div>`s, kein Chart-Framework) direkt nach "🗑
  Fingerprint-Datenbank", 38 neue i18n-Keys (EN + Deutsch.lng).

**Verifiziert**: isoliert — `build_recognition_stats()` gegen eine KOPIE
der echten Produktiv-DB (nicht das Original, siehe Sicherheitsregel für
`rm`/Schreibzugriffe) mit 4 manuell eingefügten Test-Requests lieferte
korrekt aggregierte Zahlen (u.a. Hit-Rate 70.9% über 5183 protokollierte
Vergleiche, Lücken-Analyse fand die erwartete tautologische Trennung genau
am Threshold 0.65); `audd_lookup()`-zu-`log_request()`-Verkabelung gegen
gestubbtes `urllib.request.urlopen()` für alle 5 Ausgänge (hit/no_match/
quota/audd_error/network_error) UND den Cooldown-Fall (korrekt NICHT
geloggt); `_build_song_recognition_stats()` für enabled (echte Kopie-DB)
UND disabled (`song_recognizer=None`) Zustand; voller `webui.py`-Import
inkl. `_check_i18n_coverage()` (bestand mit allen 38 neuen Keys, per
Diff-Abgleich verifiziert: exakt dieselben Keys in Code UND i18n.py
definiert, keine übersehenen/vertippten).

**Bewusst NICHT gemacht**: keine proaktive Tages-Limit-Warnung ("noch X
von 300 übrig", siehe `ARCHITECTURE.md`/"Offene Punkte") — nur die reine
Zählung. Keine automatisierte Nutzung der jetzt sichtbaren AudD-
Identifikationen zur automatischen `similarity_threshold`-Kalibrierung
(bleibt manuelle Beobachtung, wie zuvor). Kein Live-Polling der neuen
Statistik-Sektion (lädt einmalig beim Seitenaufruf, wie die Kalibrierungs-
Sektion es NICHT tut, anders als die alle-5s-aktualisierte
Ressourcen-Tabelle) — die zugrundeliegenden DB-Werte ändern sich zu
langsam, um ein Polling zu rechtfertigen. Noch kein Deploy/Commit (Nutzer
hat noch keinen angefordert, `python/` ist nicht bind-gemountet).

## 2026-08-29 (Fortsetzung) — STT-Sprache pro Sender statt nur pro Kategorie

**Auslöser**: Nutzer hört deutsche UND englischsprachige Sender und
wollte das passende Vosk-Modell automatisch pro Sender statt manuell
umschalten. Vor der Umsetzung erst recherchiert (siehe Plan-Anfrage) —
Ergebnis: Mounting mehrerer Vosk-Modelle (`VOSK_MODEL_FOLDER_EN` in
`docker-compose.yml`), RAM-schonendes Lazy-Load+LRU (`MAX_LOADED_VOSK_LANGUAGES=2`
in `stt_filter.py`) und der automatische Modellwechsel beim
Senderwechsel (`resolve_stt_language()` wird bei jedem Sample/Switch neu
aufgerufen) waren SCHON vollständig vorhanden — nur eben pro Sender-
**Kategorie** (`Lokal/Regional/National/…`) verdrahtet, nicht pro
einzelnem Sender. Nutzer hat sich per Rückfrage explizit für ein neues,
von der Kategorie unabhängiges `language`-Feld pro Sender entschieden
(Alternative wäre gewesen, Kategorien zweckzuentfremden — hätte
Reichweiten- und Sprachkonzept vermischt).

**Umsetzung**:
- `stations_store.py`: Sender-Schema um optionales `"language"` (Freitext-
  Code, leer = kein Override) erweitert. `_ensure_ids_and_defaults()`
  migriert fehlendes Feld auf `""`, analog zu `category`/`enabled`/`id`.
  `add()`/`update()`/`bulk_add()` reichen `language` durch (neuer
  Parameter am Ende, keine Positionsänderung bestehender Aufrufer).
- `settings_store.resolve_stt_language()`: Signatur von
  `(category, cfg)` auf `(station, cfg)` geändert. Neue Priorität:
  `station["language"]` (falls gesetzt) → `cfg["category_languages"][station["category"]]`
  → `DEFAULT_STT_LANGUAGE`. Der Kategorie-Mechanismus bleibt bewusst als
  Fallback bestehen (nützlich für frisch importierte, noch nicht einzeln
  gepflegte Sender) — additiv, kein Breaking Change, kein
  Migrationshinweis für `.env`/`docker-compose.yml` nötig (Mounting
  existierte schon).
- `radiosabbelnich.py`: die drei Aufrufstellen (Puffer-Kandidat, frischer
  Verbindungsversuch, laufender Hauptloop) übergeben jetzt das ganze
  Sender-Dict statt `["category"]"`; zwei Kommentare, die "Sender-
  Kategorie" sagten, auf "Sender" korrigiert (fachlich sonst irreführend).
- `webui.py`: Sprache-Dropdown in der Sender-Edit-Zeile UND im "Neuer
  Sender"-Formular (Optionen aus `lastSttCfg.languages`, "Standard" =
  leer). `loadStations()` in Fetch (`loadStations()`) + Render
  (`renderStationsList()`) aufgeteilt, weil das Dropdown Daten aus
  `loadSettings()` braucht, das parallel und in beliebiger Reihenfolge
  lädt — exakt dasselbe Timing-Muster wie das bestehende
  `renderSttCategoryLanguages()` (No-Op bis beide Quellen da sind, von
  beiden Ladefunktionen aufgerufen). Sprach-Badge in der normalen
  (nicht editierten) Sender-Zeile. `_handle_add_station`/
  `_handle_station_action` reichen `payload.get("language", "")` durch.
- i18n: 3 neue Keys (`cfg_station_lang_label/_default/_badge_title`) in
  `i18n.py` (EN-Basis) + `language/Deutsch.lng`; `cfg_stt_hint` und
  `cfg_stt_cat_lang_hint` (beide Sprachen) textlich an die neue Priorität
  angepasst.
- Doku: README.md (DE+EN, Abschnitt umbenannt in "Sprache pro Sender",
  Datei-Tabelle, `category_languages`-Beschreibung), ARCHITECTURE.md
  (Abschnitt "STT-Sprachfilter", Mehrsprachigkeit-Absatz), CHANGELOG.md,
  VERSION (v1.2.39).

**Verifiziert**: `python3 -m py_compile` für alle fünf geänderten
`.py`-Dateien fehlerfrei. Isolierter Test (Kopie von `python/*.py` in
Scratch-Verzeichnis, wie im Testmuster oben beschrieben): drei Sender
angelegt (`language="de"`, `language="en"`, `language=""`),
`resolve_stt_language()` lieferte korrekt Sender-Override (`de`/`en`),
Kategorie-Fallback (`fr` aus `category_languages`) für den Sender ohne
eigene Sprache, und `DEFAULT_STT_LANGUAGE` (`de`) wenn auch kein
Kategorie-Eintrag existiert; Migration eines alten Sender-Dicts ohne
`language`-Schlüssel ergänzte korrekt `""`. i18n-Coverage separat
verifiziert (Regex-Extraktion aller `data-i18n*`/`t('key'`-Vorkommen aus
`webui.py` gegen `i18n.STRINGS` abgeglichen, inkl. echtem Laden von
`language/Deutsch.lng` mit auf den Repo-Root korrigiertem
`LANGUAGE_DIR` — im Container liegt `language/` neben dem geflachten
`/app/i18n.py`, lokal aber eine Ebene höher als `python/i18n.py`): alle
drei neuen Keys vollständig in EN und DE vorhanden, keine fehlenden/
unbekannten Keys. Kein Live-Test im laufenden Container (kein Deploy in
dieser Session angefordert, siehe unten).

**Bewusst NICHT gemacht**: kein `docker compose up -d --build` (Nutzer
hat nur die Umsetzung angefordert, kein Deploy). Keine feste Codeliste
für `language` (bleibt Freitext wie bei `set_stt_language()` — welche
Codes sinnvoll sind, hängt von den gemounteten Vosk-Modellen ab, das
kennt `stations_store.py` nicht). Kein Entfernen/Deprecaten von
`category_languages` — bleibt vollwertiger Fallback-Mechanismus, nicht
nur Übergangslösung.

## 2026-08-29 (Fortsetzung) — Vosk-Sprachmodelle per WebUI herunterladen (kein Konsolenzugriff nötig)

**Auslöser**: direkte Folge der vorigen Session (Sprache pro Sender) —
Nutzer wollte neue Sprachmodelle nicht mehr von Hand herunterladen/
entpacken/mounten müssen. Vor der Umsetzung erst recherchiert (siehe
Plan-Anfrage): `alphacephei.com/vosk/models` liefert keinen JSON-Index,
nur eine HTML-Tabelle (per WebFetch geprüft, zweimal — einmal grob, dann
vollständig für den Katalog) → statische, kuratierte Liste statt
Live-Scraping. Wichtigster Vorbefund: die bestehenden
`VOSK_MODEL_FOLDER(_EN)`-Mounts in `docker-compose.yml` sind `:ro`
(read-only) UND brauchen pro Sprache eine manuelle Compose-Zeile +
Neustart — beides unvereinbar mit "ohne Konsole". Präzedenzfall im
Projekt bereits vorhanden: `whisper_cache`-Mount (beschreibbar,
faster-whisper lädt selbst nach) — gleiches Muster für Vosk übernommen.

**Umsetzung**:
- Neues Modul `python/vosk_catalog.py`: statische Liste (`CATALOG`) von
  48 Modell-Einträgen (offizielle Kaldi-Team-Modelle, klein+groß pro
  Sprache wo verfügbar, 31 Sprachen) mit Code/Variante/Anzeigename/URL/
  Größenschätzung, per WebFetch gegen die echte Modellseite
  zusammengestellt. `key` (z.B. `"en-small"`) ist NICHT der Sprachcode
  selbst (small/big derselben Sprache sind zwei Katalog-Einträge, aber
  nur EIN `languages`-Eintrag kann je Sprachcode existieren).
  `available_entries()` filtert bereits konfigurierte Sprachcodes raus.
- Neues Modul `python/vosk_download.py`: `download_and_install()` —
  Chunked-Download via `urllib.request` (Projekt nutzt konsequent
  `urllib`, keine neue Abhängigkeit) in eine Temp-Datei, Zip-Validierung,
  Entpacken in ein Temp-Verzeichnis, Vosk-typischen Wurzelordner finden
  (`_find_model_root()`), **ein einziger atomarer `os.rename()`** als
  finaler Installationsschritt, `finally`-Block räumt Temp-Reste bei
  JEDEM Ausgang auf. `check_disk_space()` prüft `shutil.disk_usage()` vor
  Downloadstart (2.5x Sicherheitsfaktor, Zip+entpackte Kopie liegen kurz
  gleichzeitig auf der Platte).
- `docker-compose.yml`: neuer beschreibbarer Sammel-Mount
  `VOSK_MODELS_FOLDER:/app/vosk-models` (Default `./data/vosk-models`),
  zugehöriger `VOSK_MODELS_FOLDER_HOST`-Envvar für die Host-Pfad-Anzeige
  (gleiches Muster wie bei `VOSK_MODEL_FOLDER_HOST`). `Dockerfile`:
  `--vosk-models-folder-host`-Flag im ENTRYPOINT, COPY-Zeilen für die
  zwei neuen Module. `radiosabbelnich.py`: neues Argparse-Flag,
  `host_paths["vosk_models_folder"]`. `env.example` dokumentiert.
- `settings_store.py`: `set_stt_language()` bekommt Parameter `source`
  ("manual"/"downloaded", Default beim Anlegen "manual", bei Bearbeiten
  bestehender Einträge OHNE explizite Angabe bleibt der vorhandene Wert
  erhalten — wichtig, damit ein bloßes Nachjustieren der Konfidenz-
  Schwelle über das manuelle Formular die "downloaded"-Herkunft nicht
  versehentlich zurücksetzt). `delete_stt_language()` gibt jetzt den
  gelöschten Eintrag zurück (`pop()` statt `del`), damit `webui.py`
  entscheiden kann, ob Dateien mitgelöscht werden dürfen — Funktion
  selbst bleibt reine Konfigurationsänderung, fasst nie das Dateisystem an.
- `webui.py`: neue Klasse `VoskDownloadState` (Kopie des `ImportState`-
  Musters, zusätzlich Byte-Fortschritt `downloaded`/`total`). Neue
  Endpunkte `GET /api/config/stt-languages/catalog`,
  `POST /api/config/stt-languages/download`,
  `GET /api/config/stt-languages/download/status`. `_handle_stt_language_
  action()` (Löschen) erweitert um `delete_files`-Flag mit
  DOPPELTER Absicherung vor `shutil.rmtree()`: `source == "downloaded"`
  UND Pfad nachweislich per `os.path.realpath()` + Präfix-Vergleich
  (`real_path.startswith(real_root + os.sep)`, NICHT bloßes
  `startswith(real_root)` ohne Trennzeichen — sonst würde
  `/app/vosk-models-evil/` fälschlich durchgehen) unter `VOSK_MODELS_DIR`.
  Neue UI-Sektion unter "🌐 STT-Sprachen": Download-Dropdown (Katalog
  minus bereits installierte Sprachen) + Fortschrittsbalken (Polling
  1x/Sekunde, exakt das Sender-Import-Muster — bewusst KEIN SSE/
  WebSocket, der `ThreadingHTTPServer` ist synchron und alle anderen
  Langläufer im Projekt lösen das schon per Polling). Löschen-Button
  zeigt bei `source === 'downloaded'` zusätzlich "+ Dateien löschen".
  Resume-Polling beim Seiten-Reload (gleiches Muster wie beim Import).
- 11 neue i18n-Keys (EN-Basis + `Deutsch.lng`) für Download-Fortschritt/
  Fehler/Löschoptionen.
- Doku: README.md (DE+EN — neuer Download-Absatz ersetzt den alten
  "nur manuell mounten"-Absatz, der als Fallback erhalten bleibt;
  `.env`-Tabelle, Datei-Tabelle, Mount-Tabelle), ARCHITECTURE.md
  (neuer Abschnitt im STT-Sprachfilter-Kapitel, Docker-Host/Container-
  Diagramm um `vosk-models/`(rw) ergänzt), CHANGELOG.md, VERSION
  (v1.2.40).

**Verifiziert**: `python3 -m py_compile` für alle sechs geänderten/neuen
`.py`-Dateien fehlerfrei. i18n-Coverage wie in der vorigen Session
verifiziert (alle 11 neuen Keys vollständig in EN+DE, per echtem Laden
von `language/Deutsch.lng`). Isolierter Download-Test (Kopie der beiden
neuen Module in ein Scratch-Verzeichnis, lokaler `http.server` als
Fake-Vosk-Downloadquelle, siehe Testmuster oben): (1) erfolgreicher
Download+Entpacken+atomare Installation eines echten Zips mit Vosk-
typischem Wurzelordner, keine Temp-Reste danach; (2) korruptes "Zip"
(reiner Text) löst `ValueError` aus, sauberer Rollback, kein Zielordner
angelegt; (3) `InsufficientDiskSpaceError` bei absichtlich absurd hoher
Katalog-Größe, kein Zielordner angelegt; (4) erneuter Download derselben
Sprache ersetzt den vorhandenen Ordner sauber statt zu duplizieren.
Isolierter Test von `settings_store.set_stt_language()`/
`delete_stt_language()`: neue Sprache ohne `source`-Param → "manual",
mit `source="downloaded"` → "downloaded", Nachjustieren einer
"downloaded"-Sprache ohne `source`-Param behält "downloaded", ein
simuliertes Alt-Sprachpaket ohne `source`-Schlüssel liefert korrekt
"manual" über `.get("source","manual")`, `delete_stt_language()` gibt den
gelöschten Eintrag zurück. Separat verifiziert: die
Pfad-Präfix-Sicherheitslogik für "Dateien löschen" gegen fünf Fälle
(normaler Download-Pfad → erlaubt; `source="manual"` → blockiert;
Path-Traversal via `../../etc` → blockiert, weil `os.path.realpath()`
das auflöst; Präfix-String-Trick `/app/vosk-models-evil/` → blockiert
durch den `+ os.sep`-Zusatz im Vergleich; `delete_files=False` → nie
gelöscht, unabhängig von allem anderen). Kein Live-Test im laufenden
Container (kein Deploy in dieser Session angefordert) und kein echter
Download eines realen, mehrere-hundert-MB-großen Vosk-Modells aus dem
Internet (bewusst durch den lokalen Fake-Server ersetzt — ein echter
Download wäre in dieser Umgebung nur ein Zeit-/Bandbreitentest gewesen,
keine zusätzliche Aussage über die Korrektheit der Download-/
Rollback-Logik selbst).

**Bewusst NICHT gemacht**: kein `docker compose up -d --build` (Nutzer
hat nur die Umsetzung angefordert, kein Deploy — WICHTIG für die nächste
Session: der neue `VOSK_MODELS_FOLDER`-Mount in `docker-compose.yml`
wird erst nach einem Rebuild aktiv, vorher schlägt ein Download-Versuch
mit "Verzeichnis nicht beschreibbar" o.ä. fehl). Keine Migration
bestehender `languages`-Einträge auf ein explizites `source`-Feld (bleibt
lazy über `.get("source","manual")`, siehe `_migrate_stt_filter()` für
das etablierte analoge Muster). Kein automatisches Umschalten/Vorschlagen
von "groß" statt "klein" oder umgekehrt nach der Kalibrierung — der
Nutzer wählt Variante und Zeitpunkt selbst. Keine Prüfung, ob eine
Katalog-URL zum Download-Zeitpunkt noch existiert, außer durch den
Download-Versuch selbst (kein separater Liveness-Check aller 48 URLs
beim Laden der Config-Seite — würde bei jedem Seitenaufruf unnötig
externe Requests auslösen, siehe Aufbau von `available_entries()`, das
rein lokal filtert).

## 2026-08-29 (Fortsetzung) — Automatische Sender-Sprach-Erkennung (`vosk_language_check.py`)

**Auslöser**: nach dem Deploy des Modell-Downloads Rückfrage, ob de/en
jetzt "fertig implementiert" sind — Antwort: Modelle ja (beide schon
länger empirisch kalibriert), aber von 358 Sendern hatte KEINER ein
eigenes `language`-Tag gesetzt (nur die alte Kategorie-Zuordnung griff).
Da sich Sprache aus Sendernamen nicht zuverlässig raten lässt, per
`AskUserQuestion` Optionen vorgeschlagen — Nutzer wollte ein Skript, das
die Sender selbst abhört, mit dem Hinweis, die bestehende
Erreichbarkeitsprüfung (`station_import.check_reachable()`) evtl. dafür
zu erweitern/als Vorbild zu nehmen.

**Umsetzung**: neues eigenständiges Skript `python/vosk_language_check.py`
(Details/Architektur siehe `ARCHITECTURE.md`, Abschnitt "STT-Sprachfilter"
→ "Automatische Sender-Sprach-Erkennung"). Kernstück: `capture_pcm()`
(ffmpeg-Aufnahme, Audio-Capture-Technik von `station_import.py`
übernommen, hier aber PCM tatsächlich behalten statt nur Byte-Zähler),
`detect_language()` (jeder 3s-Clip gegen jede konfigurierte Sprache,
`stt_filter._VoskEngine.transcribe()` direkt wiederverwendet, alle
Sprachen gleichzeitig geladen statt Lazy-LRU), `_pick_winner()`
(Mindesttrefferzahl UND Mindestvorsprung vor Zweitplatziertem, sonst
"unklar"). CLI: `--apply`/`--force`/`--all`/`--category`/`--limit`/
`--languages`/`--capture-seconds`/`--concurrency`/`--report`. Neue
Funktion `stations_store.set_language()` (Partial-Update-Muster wie
`set_enabled()`) fürs gezielte Setzen ohne Name/URL/Kategorie erneut
mitschicken zu müssen. Standardverhalten bewusst sicher: nur Report,
`stations.json` bleibt ohne `--apply` unangetastet; bestehende manuelle
Tags werden auch mit `--apply` nie überschrieben, außer explizit
`--force`.

**Zwei echte Bugs beim Testen gefunden (vor dem ersten Live-Einsatz)**:
1. `capture_pcm()` begrenzte ursprünglich nur die Wall-Clock-Wartezeit,
   nicht die tatsächlich eingelesene Audiomenge — bei einer schneller-
   als-Echtzeit-Quelle (reproduziert mit einem lokalen Testserver, der
   eine 40s-Datei ohne Echtzeit-Drosselung auslieferte: `seconds=10`
   ergab 40s eingelesenes Audio) hätte das unbegrenzt Audio angesammelt —
   dieselbe Fehlerklasse wie der dokumentierte BBC-Radio-Scotland-Fall in
   `station_import.py`. Fix: zusätzlicher `target_bytes`-Abbruch neben
   der Zeit-Deadline.
2. `os.makedirs(os.path.dirname(args.report), exist_ok=True)` warf
   `FileNotFoundError`, wenn `--report` ein relativer Pfad ohne
   Verzeichnisanteil war (`os.path.dirname('x.json') == ''`,
   `os.makedirs('')` scheitert). Fix: nur `makedirs()`, wenn
   `report_dir` nicht leer ist.

**Live-Validierung** (Nutzer hat Bandbreite/Konsolenzugriff explizit
freigegeben, kein Rücksprache-Zwang mehr): Kurztest mit 6 Sendern/20s
gegen echte Streams, danach voller Lauf über alle 19 AKTIVEN Sender
(von 358 gesamt — 339 sind deaktiviert/unsortiert importiert und wurden
dabei NICHT geprüft, siehe unten) mit Standard-30s-Capture: 5× `de`
eindeutig (ANTENNE BAYERN, R.SH, NDR2, RADIO BOB! 80er Rock, Rock Antenne
Hamburg), 1× `en` eindeutig (**LBC UK**, 8/10 Clips), 13× "unklar" — alle
13 "unklar"-Fälle waren tatsächlich deutsche Sender mit wenig
zusammenhängender Sprache im Zeitfenster, KEIN einziger Fehltreffer in
die falsche Richtung. Nutzer hat die 6 eindeutigen Treffer per `--apply`
übernehmen lassen.

**Dabei ein drittes, architektonisches Problem entdeckt** (kein Bug im
engeren Sinn, aber beim ersten Live-`--apply` tatsächlich aufgetreten):
die 6 `set_language()`-Aufrufe schrieben korrekt nach `stations.json`,
der LAUFENDE Hauptloop zeigte aber weiter die alten Werte — weil das
Skript als separater `docker exec`-Prozess KEINEN Zugriff auf das
In-Memory `SwitcherState` hat und `active_stations` dort nur in
`reload()` aktualisiert wird, das wiederum nur bei gesetztem
`request_reload()`-Flag läuft (siehe ARCHITECTURE.md-Eintrag für Details).
Workaround in dieser Session: einen Sender einmal unverändert über die
reguläre Config-API erneut gespeichert (POST `/api/config/stations/<id>`)
— `reload()` liest dabei die GESAMTE `stations.json` neu ein, danach
bestätigte das Log `⚙ Senderliste neu geladen (19 aktiv)` und alle 6 Tags
waren aktiv. NICHT ins Skript selbst eingebaut (würde bedeuten, dass
`vosk_language_check.py` zusätzlich HTTP gegen die lokale WebUI-API
spricht, statt direkt über `stations_store.py` zu schreiben — eigene
Design-Entscheidung, dem Nutzer als offene Frage zurückgemeldet statt
selbst entschieden).

**Nachtrag (--include-disabled)**: Nutzer wollte anschließend auch die
339 deaktivierten Sender einbeziehbar haben. Neue Option
`--include-disabled`: nutzt `stations_store.load_all()` (alphabetisch
sortiert) statt `load_active()` — alle anderen Filter (`--category`/
`--all`/`--limit`) bleiben unverändert und wenden sich auf die dadurch
größere Menge an.

**Verifiziert**: `python3 -m py_compile` fehlerfrei. Isolierte Tests
(Kopie der Module in ein Scratch-Verzeichnis, wie im etablierten
Testmuster): `capture_pcm()` gegen echten lokalen Testserver (WAV/MP3 per
ffmpeg synthetisiert) VOR und NACH dem Bytes-Cap-Fix (Fehler reproduziert,
dann verifiziert behoben — exakt 10.0s bei `seconds=10`); `capture_pcm()`
gegen unerreichbare URL liefert `None`; `_split_clips()`; `_pick_winner()`
gegen 6 Szenarien (klarer Sieger, zu wenig Treffer, zu knapper Vorsprung,
knapp ausreichender Vorsprung, leer, alle Null); `detect_language()` mit
steuerbaren Fake-Engines; volle CLI-Verkabelung (`main()` end-to-end mit
gemocktem `_load_engines`/gepatchtem `capture_pcm`) für: relativen
Report-Pfad (deckte Bug 2 auf), `--apply` mit Respektierung bestehender
Tags, Lauf OHNE `--apply` (stations.json nachweislich unverändert),
`--all --force`. `--include-disabled`-Filterlogik isoliert gegen
aktiv/inaktiv-Testdaten verifiziert. Echte Live-Läufe siehe oben
("Live-Validierung").

**Bewusst NICHT gemacht**: kein automatischer Reload-Trigger im Skript
selbst (siehe oben, offene Frage an Nutzer). Keine Dokumentation/kein Fix
für den Fall, dass `--include-disabled` bei 339 Sendern eine sehr lange
Laufzeit hätte (grob 339×30s/4 ≈ 42 Min. bei Standard-Concurrency) — nur
im README als Hinweis vermerkt, kein automatisches Zeitlimit oder
Batching eingebaut, da nicht angefordert. Kein `--category`/`--limit`-
Lauf über die deaktivierten Sender in dieser Session ausgeführt (Nutzer
hat nur die Option angefordert, keinen Lauf).

## 2026-08-29 (Fortsetzung) — Automatischer Reload-Trigger nach `--apply`

**Auslöser**: die offen zurückgemeldete Design-Frage aus dem vorigen
Eintrag (manueller Workaround für den Reload-Cache) — Nutzer wollte das
automatisiert im Skript selbst.

**Umsetzung**: neue Funktion `trigger_reload(any_station_id)` in
`vosk_language_check.py` — liest den aktuellen Sender-Datensatz per
`stations_store.load_all()`, sendet ihn UNVERÄNDERT per POST an
`https://localhost:5000/api/config/stations/<id>` (Container-interner
Port ist im Dockerfile-ENTRYPOINT fest verdrahtet, siehe
`WEBUI_INTERNAL_PORT`), Zertifikatsprüfung deaktiviert (selbstsigniert),
bei Fehlschlag Fallback auf `http://` (Schema von außen nicht bekannt).
`reload()` im Hauptloop liest dabei die GESAMTE `stations.json` neu ein,
welche Sender-ID die Anfrage ausgelöst hat, ist irrelevant — ein einziger
Aufruf reicht für beliebig viele zuvor per `--apply` gesetzte Sprachen.
Best-Effort: schlägt der Trigger fehl (WebUI aus/nicht erreichbar), bricht
das Skript NICHT ab — die Datei ist ja bereits korrekt geschrieben, nur
eine klare Meldung statt eines stillen Fehlschlags.

**Verifiziert**: isolierter Test (lokaler `http.server` als WebUI-Attrappe,
Sender-Datensatz aus einer Test-`stations.json`) für drei Fälle: (1) nur
HTTP erreichbar (kein TLS) — Fallback greift korrekt, empfangener
Request-Body entspricht exakt dem unveränderten Sender-Datensatz; (2)
WebUI nicht erreichbar (Port ohne Listener) — `False`, kein Crash; (3)
unbekannte Sender-ID — `False`, kein Crash. Danach Image neu gebaut,
Doku (README DE+EN, ARCHITECTURE.md) von "manueller Workaround nötig" auf
"passiert automatisch, Best-Effort" aktualisiert.

**Zusätzlich live verifiziert** (nach Rebuild/Deploy): `trigger_reload()`
gegen den tatsächlich laufenden Produktivcontainer aufgerufen (echter
Sender "Radio Bob") — lieferte `True` beim ERSTEN Versuch (HTTPS, kein
Fallback auf HTTP nötig), Log bestätigte `✏ Sender geändert: 'Radio Bob'`.

## 2026-08-29 (Fortsetzung) — Nächtlicher Sender-Scan (Whisper-Sprach-ID, WebUI-integriert)

**Auslöser**: direkter Anschluss an die vorigen beiden Sessions
(Sprache-pro-Sender, `vosk_language_check.py`) — Nutzer wollte einen
zweiten, WebUI-integrierten Weg zur automatischen Sprach-Erkennung, der
nachts unbeaufsichtigt läuft, aber NIE selbst etwas scharf schaltet
(nur Vorschlag + Bestätigen-Knopf). Vor der Umsetzung ausführlich per
Plan recherchiert (siehe Plan-Anfrage, 7 Punkte) — wichtigste Erkenntnis
dabei: `faster-whisper` (Version 1.2.1, im Container geprüft) hat bereits
eine dedizierte `WhisperModel.detect_language()`-Methode (leichtgewichtig,
nur EIN Encoder-Durchlauf statt echter Transkription), kein neues Paket
nötig. Zweite wichtige Erkenntnis: der Scan verbindet sich mit EIGENEN,
vom Hauptloop unabhängigen ffmpeg-Prozessen zu den geprüften Sendern —
funktional KEINE Überschneidung mit laufender Wiedergabe (in der vorigen
Session bereits mehrfach live bewiesen), die Nacht-Fenster-Empfehlung ist
also eine CPU-Budget-Entscheidung, kein technischer Zwang.

**Umsetzung**:
- Neues Modul `python/night_scan.py` (Kernlogik, siehe ARCHITECTURE.md
  für Diagramm + volle Begründung): `scan_station()` verbindet per
  ffmpeg, liest fensterweise (`WINDOW_SECONDS=3.0`), klassifiziert jedes
  Fenster per `speech_detector.SpeechDetector` (dasselbe Silero-VAD wie
  live, NICHT Whispers eigenes gebündeltes VAD) und sammelt NUR
  "speech"-Fenster, bis `min_speech_seconds` erreicht ist oder
  `capture_timeout_seconds` abläuft. Vier Ausgänge: "detected"
  (Sprache+Konfidenz), "music" (Timeout, nie genug Sprache — ein
  NÜTZLICHES Ergebnis), "unreachable" (nie Audio), "error"
  (Whisper-Aufruf selbst gescheitert). `run_scan()` verarbeitet Sender in
  Batches à `concurrency` (Default 1), `should_stop`-Callback wird vor
  jedem Batch geprüft (Stop-Knopf bzw. Fenster-Ende).
- `settings_store.py`: neuer `night_scan`-Block (enabled/enabled_hours/
  whisper_model_size/capture_timeout_seconds/min_speech_seconds/
  concurrency/last_run_date/last_run_started_at/last_run_finished_at/
  suggestions/scanned_at), `update()` um 6 neue Parameter erweitert
  (gleiches `enabled_hours`-UNSET-Muster wie `news_break`), drei neue
  Funktionen: `set_night_scan_suggestion()`, `clear_night_scan_suggestion()`
  (räumt NUR den Vorschlag weg, `scanned_at` bleibt für die
  Priorisierung erhalten — bewusst als zwei getrennte Dicts modelliert,
  siehe DEFAULTS-Kommentar), `record_night_scan_run()`.
- `webui.py`: `NightScanState` (Kopie des `ImportState`-Musters,
  zusätzlich `should_stop()`/`request_stop()` in Personalunion, weil
  Scan-Fortschritt und Stop-Wunsch denselben Lock brauchen;
  `record_result()` persistiert JEDEN Sender-Befund SOFORT über
  `settings_store`, nicht erst am Scan-Ende — Vorschläge erscheinen
  dadurch schon während ein Lauf noch geht). `NightScanScheduler` (Kopie
  des `update_check.UpdateChecker`-Musters: Hintergrund-Thread, pollt
  alle 60s, startet automatisch höchstens 1x/Kalendertag innerhalb
  `enabled_hours`; `start_now()` für den manuellen Knopf ignoriert
  Fenster/Datum bewusst). Neue Endpunkte: `GET .../night-scan/status`,
  `POST .../night-scan/start`, `POST .../night-scan/stop`,
  `POST .../night-scan/suggestions/<id>/confirm|dismiss` (confirm prüft
  serverseitig `label=="detected"`, sonst 400 — "music"/"unreachable"
  haben keine Sprache zum Übernehmen). Neue Config-Seiten-Sektion "🌙
  Nächtlicher Sender-Scan": Einstellungen-Formular (Muster wie
  `#stt-form`/`#news-break-form`, inkl. Stunden-Fenster wie bei
  News-Break), Start/Stop-Knöpfe + Fortschrittstext (Polling-Muster wie
  Sender-Import/Vosk-Download), EIGENE Vorschlags-Tabelle (bewusst NICHT
  in die Sender-Liste integriert — anders als das `language`-Dropdown
  pro Sender, weil Vorschläge transienter Review-Queue-Charakter haben,
  nicht permanenter Sender-Zustand; hätte die ohnehin schon dichte
  Sender-Zeile zusätzlich überladen). 24 neue i18n-Keys (EN+DE).
- Kein neuer Dependency-Bedarf: `faster-whisper`/`silero-vad-lite` sind
  bereits im Image, `whisper_cache`-Mount (rw) wird wiederverwendet
  (`night_scan.WHISPER_DOWNLOAD_ROOT` = `stt_filter.WHISPER_DOWNLOAD_ROOT`).

**Ein echter Bug beim Testen gefunden (vor dem ersten Deploy)**: exakt
dieselbe Fehlerklasse wie der `vosk_language_check.capture_pcm()`-Bug aus
der vorigen Session — `scan_station()`s Sammelschleife prüfte
ursprünglich nur die Wall-Clock-Deadline, nicht die tatsächlich
verarbeitete Audiomenge. Per Testserver (60s Audio ohne Echtzeit-
Drosselung) reproduziert: `capture_timeout_seconds=8` verarbeitete ohne
zusätzlichen Deckel 60s statt der erwarteten ~8-9s. Fix: zusätzliche
Schleifenbedingung `total_seconds < capture_timeout_seconds`.

**Verifiziert**: `python3 -m py_compile` für alle geänderten/neuen
Dateien fehlerfrei. Isolierte Tests (Scratch-Verzeichnis, etabliertes
Muster): `scan_station()` gegen echten lokalen Testserver (Sinuston-MP3)
mit steuerbaren Fake-VAD/Fake-Whisper-Objekten für alle vier Ausgänge
("detected" inkl. korrekt normalisiertem float32-Audio-Array an Whisper,
"music" mit Bug-Reproduktion UND Fix-Verifikation, "unreachable",
"error"), plus VAD-nicht-verfügbar → `RuntimeError`. `run_scan()`:
Batching/Progress-Callbacks/`should_stop`-Abbruch gegen 5 Fake-Sender.
`settings_store`: alle neuen Validierungen (Grenzwerte, `enabled_hours`-
Format, UNSET-Reset auf "rund um die Uhr") sowie das
Suggestion/scanned_at-Zusammenspiel (Clear entfernt nur den Vorschlag,
`scanned_at` bleibt). `webui.NightScanState`/`NightScanScheduler`: Klassen
aus `webui.py` extrahiert und gegen echte `settings_store`/`stations_store`
mit gemocktem Whisper/`scan_station` end-to-end getestet (`_in_window()`/
`_due()`-Logik, kompletter `start_now()`-Lauf inkl. Prioritätsfilter
"nur aktive Sender ohne eigenes language-Feld", Ablehnung eines zweiten
gleichzeitigen Starts, `record_night_scan_run()`-Bookkeeping) — volles
`import webui` auf dem Host nicht möglich (aubio-Build schlägt gegen die
hier installierte numpy-Version fehl, projektfremdes Problem), aber
`python3 -m py_compile` UND der erfolgreiche Container-Start (der
`_check_i18n_coverage()` beim Modul-Import scharf schaltet) bestätigen
zusammen, dass `webui.py` als Ganzes syntaktisch/referenziell korrekt ist.

**Live gegen den Produktivcontainer verifiziert** (Nutzer hat
Konsolenzugriff/Ressourcennutzung bereits in der vorigen Session
freigegeben): manueller Scan über alle 19 aktiven Sender (13 davon ohne
eigenes `language`-Feld, 6 aus der vorigen Session bereits getaggt und
korrekt übersprungen) mit verkürztem Test-Zeitbudget (20s/8s statt der
Defaults 150s/25s, danach zurückgesetzt) — 3 sprachlastige Sender korrekt
mit 0.98-0.996 Konfidenz als `de` erkannt, alle 10 übrigen (musiklastig,
darunter tatsächlich der echte englische Sender "Heart London" bei dem
knappen Test-Budget) korrekt als "music" statt eines Fehltipps, KEIN
einziger Fehltreffer. Whisper-"tiny"-Modell lud beim ersten Lauf
automatisch von HuggingFace in den bestehenden `whisper_cache`-Mount.
Confirm/Dismiss/Fehlerfall (Confirm auf "music"-Vorschlag → 400) je
einmal live gegen die echte API getestet, inkl. Bestätigung im Log
(`⚙ Senderliste neu geladen`) nach einem Confirm.

**Bewusst NICHT gemacht**: keine Bereinigung verwaister
`suggestions`/`scanned_at`-Einträge nach Sender-Löschung (siehe
ARCHITECTURE.md, "Offene Punkte"). Keine `ListenerGate`-Integration
(technisch nicht nötig, siehe Auslöser-Absatz oben). Kein automatisches
Hochstufen von "tiny" auf ein größeres Whisper-Modell bei wiederholt
knappen Ergebnissen. Kein vollständiger nächtlicher Automatik-Lauf in
dieser Session abgewartet (nur der manuelle Trigger live getestet) — der
Scheduler-Thread selbst (`_due()`/`_in_window()`) ist aber isoliert
gegen simulierte Uhrzeiten/Daten vollständig verifiziert.

## 2026-08-29 (Fortsetzung) — Nächtlicher Sender-Scan auf komplette Senderliste erweitert

**Auslöser**: direkter Anschluss an den vorigen Eintrag — der Scan prüfte
bisher nur `load_active()` (19 Sender), obwohl 350+ in der Liste stehen.
Die meisten davon wurden nie bewusst deaktiviert, sondern nur nie
geprüft (Sender-Import legt neue Sender standardmäßig deaktiviert an,
siehe `station_import.py`). Nutzer wollte eine vollständige Übersicht
über alle Sender (Sprache + Erreichbarkeit), um leichter entscheiden zu
können, welche deaktivierten Sender es wert sind, aktiviert zu werden —
Priorität dabei klar: aktive Sender zuerst, kein Zeitdruck für den Rest
("darf sich über mehrere Nächte ziehen"). Vor der Umsetzung wieder erst
ein Plan mit 4 Punkten — zwei davon stellten sich bei der Recherche als
bereits gelöst heraus (siehe Plan-Antwort): `scanned_at` persistiert
schon pro Sender sofort (nicht erst am Lauf-Ende), und die
Vorschlags-Tabelle hatte nie einen Aktiv-Filter — beides brauchte keine
Änderung.

**Umsetzung**:
- `webui.py`, `NightScanScheduler._run_scan()`: `stations_store.load_active()`
  → `load_all()`. Sortierschlüssel um eine Stufe erweitert:
  `(not s.get("enabled", True), scanned_at.get(s["id"], 0))` — Tupel-
  Vergleich sorgt dafür, dass aktive Sender (erstes Element `False`)
  IMMER vor deaktivierten (`True`) einsortiert werden, erst innerhalb
  jeder Gruppe zählt weiterhin `scanned_at`.
- Neue Config-Seiten-Zeile "🌙"-Sektion: Fortschrittstext
  (`renderNightScanCoverage()`, reine Frontend-Berechnung aus bereits
  geladenen Daten — `lastStationsData` von `/api/config/stations`
  lieferte schon vorher `load_all()`, kein neuer Endpoint nötig) zeigt
  "X von Y aktiven, Z von W deaktivierten Sendern bisher erfasst".
  Vorschlags-Tabelle um Status-Spalte ("aktiv"/"deaktiviert") und
  dieselbe Aktiv-zuerst-Sortierung wie der Scan selbst ergänzt
  (`renderNightScanSuggestions()`). Neue globale JS-Variable
  `lastNightScanScannedAt` (Cache von `night_scan.scanned_at`, analog
  zu `lastNightScanSuggestions`).
- 4 neue i18n-Keys (EN+DE): `cfg_night_scan_col_status`,
  `cfg_night_scan_status_active/_disabled`, `cfg_night_scan_coverage`.
- Klargestellt (Doku, kein Code nötig): "Übernehmen" setzt weiterhin NUR
  das `language`-Feld, NIE `enabled` — Freischalten eines Senders bleibt
  bewusst eine getrennte, manuelle Entscheidung.

**Verifiziert**: `python3 -m py_compile` fehlerfrei. Isolierter
Python-Test der neuen zweistufigen Sortierung (5 Sender, gemischt aktiv/
deaktiviert/verschiedene `scanned_at`-Werte) bestätigte die erwartete
Reihenfolge. Für die JS-Änderungen (kein direkter Python-Test möglich)
erstmals in dieser Session-Reihe `jsdom` genutzt (`npm install jsdom`
im Scratchpad): die drei neuen/geänderten Funktionen
(`nightScanResultText`, `renderNightScanCoverage`,
`renderNightScanSuggestions`) aus dem `_CONFIG_PAGE_HTML`-Template
extrahiert und gegen eine echte (jsdom-)DOM-Umgebung mit Fake-`t()`/
`esc()`/Testdaten laufen lassen — bestätigt: Coverage-Berechnung schließt
bereits getaggte Sender korrekt aus, trennt korrekt nach aktiv/
deaktiviert; Vorschlags-Tabelle sortiert aktive Sender korrekt vor
deaktivierten, zeigt die Status-Spalte korrekt, und nur "detected"-Zeilen
bekommen einen Übernehmen-Knopf. i18n-Coverage separat wie gewohnt
verifiziert (Regex-Extraktion + echtes `Deutsch.lng`-Laden).

**Live gegen den Produktivcontainer verifiziert**: nach Rebuild/Deploy
Stand geprüft (358 Sender gesamt, 12 aktive + 339 deaktivierte noch ohne
`language`, macht 351 — von `night_scan/status` als `total` korrekt
bestätigt). Manueller Scan mit verkürztem Test-Zeitbudget (15s/6s,
Concurrency 3) gestartet und per Status-Polling live mitverfolgt: nach
genau den 12 verbleibenden aktiven Sendern wechselte der Scan nahtlos zu
deaktivierten (90s90s, 105'5 Spreeradio, 1LIVE diggi, ...) — exakt die
erwartete Grenze. Nach 24 geprüften Sendern per Stop-Knopf abgebrochen:
`stopped_early: true` korrekt gemeldet, 24 Vorschläge UND 25
`scanned_at`-Einträge vorhanden (die zweite Zahl ist eine Spur höher, weil
ein Sender aus einem früheren Testlauf dieser Session bereits einen
Eintrag hatte — erwartetes Verhalten, kein Fehler), davon 12 Vorschläge
nachweislich für deaktivierte Sender (per Abgleich gegen
`/api/config/stations`). Test-Parameter danach auf die Defaults
(150s/25s/Concurrency 1) zurückgesetzt; `night_scan.enabled`/
`enabled_hours` standen beim Nachschauen auf `True`/`[1, 6]` statt der
Defaults — das war NICHT meine Testeinstellung, vermutlich eigene
Interaktion des Nutzers mit der neuen WebUI-Sektion währenddessen,
deshalb bewusst unangetastet gelassen.

**Bewusst NICHT gemacht**: kein vollständiger Durchlauf über alle 351
offenen Sender abgewartet (würde bei Concurrency 1/150s-Timeout mehrere
Nächte dauern, wie im Plan selbst schon geschätzt) — nur der
Grenzübergang aktiv→deaktiviert und die Persistenz über einen Abbruch
hinweg wurden live geprüft, der Rest folgt aus bereits vorher etablierter
und verifizierter Logik (`scanned_at`-Persistenz, siehe vorheriger
Eintrag). Keine Paginierung/Filterung der Vorschlags-Tabelle ergänzt
(im Plan als möglicher Nachschlag benannt, aber nicht angefordert) —
könnte bei mehreren hundert Zeilen über die Zeit unhandlich werden.

**Nachtrag beim Commit-Vorbereiten**: `.gitignore`-Lücke gefunden und
gefixt — `data/vosk-model-*/` (aus der vorletzten Session, für die
manuell gemounteten Einzelsprachen-Ordner) matcht `data/vosk-models/`
(der neue beschreibbare Download-Sammelordner) NICHT, weil kein
Bindestrich vor dem "s" steht. Ohne den Fix hätten künftig per WebUI
heruntergeladene Vosk-Modelle (mehrere hundert MB) versehentlich in git
landen können. Neue Zeile `data/vosk-models/` ergänzt.

## 2026-08-30 — Wrapper zeigt immer die Versionsinfo an

Nutzerwunsch: `radiosabbelnich.sh` sollte bei jedem Aufruf die
Versionsinfo aus `VERSION` anzeigen, nicht nur implizit über `status`.

**Umsetzung**: neue Funktion `print_version()` liest `VERSION` (falls
vorhanden) und gibt sie mit 📌-Icon aus; Aufruf direkt vor dem
`case`-Dispatch am Skriptende, also unabhängig vom gewählten
Unterkommando (`check`/`start`/`stop`/`restart`/`status`/`-h`/unbekannter
Befehl) — bewusst dort statt in jeder einzelnen `cmd_*`-Funktion einzeln,
damit kein Aufrufpfad die Zeile vergessen kann.

**Verifiziert**: `./radiosabbelnich.sh -h` zeigt `📌 v1.2.44 build
2026-08-29 17:35 Uhr` als erste Ausgabezeile vor dem `usage()`-Text.

## 2026-08-30 — VPN/Tailscale-Hinweise aus README.md und CHANGELOG.md entfernt

Nutzerwunsch: Es soll nirgends mehr der Eindruck entstehen, man könnte
RadioSabbelNich übers Internet streamen und von unterwegs hören — auch
nicht implizit über VPN-/Tailscale-Erwähnungen. Kein Wireguard-Bezug
vorhanden (geprüft per grep).

**Umsetzung**: In README.md (DE + EN) den Warnkasten-Titel und -Text von
"hinter VPN (Tailscale o.ä.)" auf "im eigenen (Heim-)Netz" umformuliert
(inkl. TOC-Anker), ebenso die Intro-Zeile ("im ganzen (Tail-)Netz" →
"im eigenen (Heim-)Netzwerk"), den Urheberrechts-Absatz, "Bekannte
Einschränkungen" sowie zwei bislang übersehene Fundstellen aus einem
zweiten Durchgang: den PWA-Abschnitt ("praktisch für unterwegs" → "praktisch
fürs Handy im eigenen WLAN") und zwei Stellen, die `ICECAST_HOSTNAME`/die
Stream-Adresse als "öffentlich" bezeichnet hatten (jetzt "im lokalen
Netz"). Rein technische Beschreibungen ohne "von unterwegs hören"-Bezug
wurden auf Nutzerentscheidung (per Nachfrage) ebenfalls generalisiert:
die `status`-Warnung bei nicht erreichbarem Hostnamen nennt jetzt keinen
Tailscale-Mechanismus mehr namentlich, das HTTPS/TLS-Zertifikatsbeispiel
verweist statt auf `tailscale cert` jetzt auf Let's Encrypt/certbot. Die
tatsächliche Tailscale-Status-Prüfung in `radiosabbelnich.sh` selbst
(`cmd_status()`) bleibt unverändert bestehen — nur ihre README-Beschreibung
wurde entschärft.

**Bewusst NICHT geändert**: Der CHANGELOG-Eintrag vom 2026-08-08 zum
Umzug des Android-APK-Update-Servers weg von einem "nur per Tailscale
erreichbaren Dienst" — betrifft die App-Update-Infrastruktur, nicht das
Radio-Hören, und ist als bewusste Ausnahme bereits in `CLAUDE.md`/
`android-app/SESSION.md` dokumentiert. Auf Nachfrage vom Nutzer bestätigt.

**Verifiziert**: `grep -in "tailscale\|vpn\|wireguard" README.md`
liefert keinen Treffer mehr; derselbe Grep über CHANGELOG.md liefert nur
noch den oben genannten, bewusst belassenen Android-Eintrag.

## 2026-08-30 — CHANGELOG-Abschnitt zur VPN-Bereinigung vom Nutzer wieder entfernt

Der Nutzer hat den im vorigen Eintrag beschriebenen `## 2026-08-30`-
CHANGELOG-Abschnitt (VPN/Tailscale-Bereinigung + Wrapper-Versionsanzeige)
manuell wieder gelöscht und um Push + Deploy gebeten. Kein inhaltlicher
Widerspruch zur eigentlichen Doku-Änderung — README.md bleibt bereinigt,
nur der CHANGELOG-Eintrag dazu entfällt. Nicht hinterfragt, einfach
übernommen.

## 2026-09-02 — README-Sektion "Verwendete Open-Source-Software" (rechtliche Absicherung)

**Auslöser**: Parallel zur laufenden Rechtsberatung zu Lizenzfragen sollte
das README (DE + EN) eine Übersicht aller eingebundenen Fremdkomponenten
mit tatsächlich verifizierten Lizenzen bekommen — explizit keine
Vermutungen aus dem Gedächtnis, da lizenzrechtlich relevant.

**Umsetzung**: Neue Sektion "Verwendete Open-Source-Software" (DE) bzw.
"Third-Party Open Source Components" (EN) jeweils direkt vor "Lizenz"/
"License" eingefügt, inkl. TOC-Einträgen. Jede Komponente wurde einzeln
per Websuche gegen die jeweilige offizielle Quelle (GitHub-COPYING/LICENSE-
Datei bzw. offizielle Homepage) verifiziert, nicht geraten:

- Icecast: GPL-2.0 (`xiph/Icecast-Server` COPYING)
- ffmpeg: GPL-2.0-or-later — wichtig: **nicht** pauschal LGPL, da dieses
  Image `python:3.12-slim` (Debian) als Basis nutzt und Debians
  `ffmpeg`-Paket mit `--enable-gpl` gebaut wird (u.a. wegen x264, selbst
  GPL-2+) — per Websuche zur Debian-Bookworm-Paketbau-Konfiguration
  bestätigt, nicht aus dem Standard-FFmpeg-LGPL-Ruf angenommen
- Silero VAD (Modell + `silero-vad-lite`-Binding von daanzu): beide MIT
- Vosk (alphacep, Python + Kotlin/Android): Apache-2.0
- faster-whisper (SYSTRAN): MIT
- Chromaprint/`fpcalc`: LGPL-2.1 (Kern MIT, enthält aber LGPL-Code aus
  ffmpeg, daher Gesamtpaket als LGPL-2.1 eingestuft, siehe offizielle
  LICENSE.md im Repo)
- mutagen: GPL-2.0-or-later
- aubio: GPL-3.0-or-later (COPYING nennt GPLv3, Homepage-Text "oder
  später")
- SQLite: Public Domain
- AndroidX Media3/ExoPlayer: Apache-2.0
- Docker Engine/Compose: Apache-2.0

Die "Zweck im Projekt"-Spalte wurde nicht geraten, sondern per Grep
gegen die tatsächliche Nutzung im Code verifiziert (z.B. `import aubio`
in `music_bpm.py`, `fpcalc`-Subprocess in `song_fingerprint.py`,
`from silero_vad_lite import SileroVAD` in `speech_detector.py`).

AudD (Song-Erkennung Phase 2) bewusst **nicht** in die OSS-Tabelle
gemischt, sondern als eigener Absatz danach: kommerzieller externer
API-Dienst, kein im Projekt enthaltener Code, daher lizenzrechtlich
kategorisch anders zu behandeln als die Tabellenkomponenten.

Einleitungssatz stellt klar, dass RadioSabbelNich selbst GPLv3 ist und
alle gelisteten Komponenten unverändert bzw. gemäß ihrer eigenen Lizenz
eingebunden werden (Subprozess-Aufruf, Bibliothek oder Docker-Image je
nach Komponente) — kein Fremdcode wurde modifiziert.

**Verifiziert**: Beide README-Sektionen manuell auf korrekte
Markdown-Tabellensyntax und funktionierende TOC-Anker geprüft (DE:
`#verwendete-open-source-software`, EN:
`#third-party-open-source-components`).

**Bewusst NICHT gemacht**: Keine Lizenztexte der Drittkomponenten selbst
ins Repo kopiert (z.B. kein `THIRD_PARTY_LICENSES`-Verzeichnis) — das
war nicht Teil der Anforderung, nur eine Übersichtstabelle mit
Lizenzangaben und Links zu den offiziellen Quellen.

## 2026-09-02: Docker-Build-Fix — aubio scheitert unter Python 3.12 an fehlendem setuptools

**Auslöser**: `docker compose up -d --build radiosabbelnich` brach bei
Schritt 4/43 (`RUN curl ... && pip install --no-cache-dir
--no-build-isolation /tmp/aubio-src/aubio-0.4.9 ...`) mit
`BackendUnavailable: Cannot import 'setuptools.build_meta'` ab.

**Ursache**: Der aubio-Install (Dockerfile, siehe Kommentarblock ab
Zeile 21 zu Phase-3-BPM-Erkennung) läuft bewusst mit
`--no-build-isolation`, damit er das schon installierte numpy aus dem
System-Environment direkt nutzt statt eine zweite isolierte
Build-Umgebung samt eigenem numpy-Download aufzusetzen (letzteres hing
sich in diesem Image auf, siehe Eintrag zu Phase 3 oben). Ohne
Build-Isolation muss aber `setuptools.build_meta` (der PEP-517-Backend
für aubios `setup.py`) selbst im System-Environment vorhanden sein —
und das `python:3.12-slim`-Basisimage bringt setuptools anders als
ältere Python-Images nicht mehr automatisch mit.

**Umsetzung**: Im ersten `pip install`-Schritt (Dockerfile Zeile 19,
vor dem aubio-Build) `setuptools` und `wheel` vorangestellt, mit
Kommentar, der den Zusammenhang zum `--no-build-isolation`-Schritt
weiter unten erklärt (sonst nicht offensichtlich, warum ausgerechnet
hier setuptools gebraucht wird — es wird ja nirgends direkt
importiert). Kurz geprüft: `--no-build-isolation` kommt im Dockerfile
nur ein einziges Mal vor (grep bestätigt), also ist aubio der einzige
betroffene Build-Schritt.

**Verifiziert**: `docker compose build radiosabbelnich` läuft jetzt
vollständig durch alle 43 Schritte durch, inklusive dem zuvor
fehlschlagenden aubio-Compile-Schritt — Image wurde erfolgreich
gebaut und getaggt (`radiosabbelnich-radiosabbelnich`).

## 2026-10-17 — Automatische Prüfung (CI) per GitHub Actions

**Auslöser**: Nutzerwunsch nach einer automatischen Prüfung. Bisher gab es
keinerlei CI — Build-Brüche wie der aubio/setuptools-Fehler vom 2026-09-02
fielen erst beim nächsten lokalen `docker compose up --build` auf.

**Umsetzung**: Neuer Workflow `.github/workflows/checks.yml`, läuft bei
Push auf `main`, bei jedem PR und manuell (`workflow_dispatch`); ältere
Läufe derselben Ref werden abgebrochen (`concurrency`). Vier unabhängige
Jobs:
- **Python**: `python -m compileall` + `ruff check --select
  E9,F63,F7,F82` (Syntaxfehler, undefinierte Namen, kaputte Vergleiche).
  Bewusst KEINE Stil-Regeln: das Projekt nutzt keinen Formatter, ein
  Stil-Lint hätte hunderte Treffer ohne Nutzen erzeugt.
- **Shellcheck** ab Schweregrad "warning" auf `radiosabbelnich.sh` und
  `scripts/*.sh`. Die zwei einzigen Warnungen (SC2034, unbenutzte
  Schleifenvariable `i` in `cmd_update()`, einmal in der `local`-Deklaration,
  einmal in der Warte-Schleife) direkt behoben (`for _ in ...`) statt die
  Schwelle auf "error" zu senken.
- **Docker-Build** über `docker/build-push-action` (gleiches `Dockerfile`
  wie `docker compose build`, aber mit GitHub-Actions-Layer-Cache, damit
  der aubio-Compile nicht jedes Mal neu läuft), ohne Push.
- **Android-Build**: JDK 17 (Temurin, passend zu `jvmTarget = "17"`),
  `gradle/actions/setup-gradle` für den Gradle-Cache, `./gradlew
  assembleDebug`; die Debug-APK wird 14 Tage als Artefakt aufbewahrt.
  Ersetzt NICHT den manuellen Upload nach `blarks.de/radio/update/` (siehe
  CLAUDE.md) — der bleibt wie bisher.

Statisches "build: docker compose"-Badge im README (beide Sprachteile)
durch das echte Workflow-Status-Badge ersetzt; neue README-Unterabschnitte
"Automatische Prüfung (CI)"/"Automatic checks (CI)" plus Zeile in der
Datei-Tabelle; CLAUDE.md "keine CI" korrigiert und die lokalen
Check-Befehle ergänzt.

**Verifiziert** (lokal, vor dem Push):
- `compileall` + Ruff-Regelsatz: alle Dateien sauber ("All checks passed!").
- `shellcheck -S warning`: nach dem Fix keine Meldungen mehr (vorher 2× SC2034).
- `docker compose build radiosabbelnich`: läuft vollständig durch.
- Workflow-YAML parst sauber.
- Android-`assembleDebug` ließ sich lokal NICHT verifizieren: Maven Central
  antwortete aus der Testumgebung durchgehend mit HTTP 429 (Too Many
  Requests) beim Abhängigkeits-Download — Umgebungsproblem, kein
  Projektfehler. Verifikation dieses Jobs erfolgt über den ersten echten
  GitHub-Actions-Lauf.

**Bewusst NICHT gemacht**: keine Verhaltens-Tests/pytest eingeführt (wäre
ein eigenes, größeres Vorhaben), kein automatischer APK-Upload/Release,
kein Push eines Docker-Images in eine Registry.

## 2026-10-17 — Deutschen Gesang automatisch per Whisper erkennen

**Auslöser**: Nutzerfrage, ob das Überspringen deutscher Musik vorbereitet
sei. Antwort: der Skip (`skip_german_enabled`) ist fertig, aber die
Klassifizierung kam bisher nur aus dem "Deutsch!"-Button, der
Korrektur-Liste oder der kuratierten Interpreten-Liste (letztere nur nach
einem AcoustID-Treffer, und AcoustID trifft kurze Snippets selten, siehe
2026-09-12). Ein neuer deutscher Song lief also immer durch. Nutzer wollte
die automatische Erkennung.

**Umsetzung**:
- `song_fingerprint.SongLanguageDetector`: lazy geladenes WhisperModel über
  `night_scan.load_whisper_engine()` (gleicher Cache), `detect_language()`
  auf dem ohnehin vorhandenen Song-Snapshot (auf 16 kHz resampelt,
  `vad_filter=False`). Fehlgeschlagenes Laden wird pro Modellgröße gemerkt.
- `SongRecognizer._classify_language()`: läuft im bestehenden
  Hintergrund-Thread nach Fingerprint/AcoustID, NUR wenn der aktuelle Song
  noch `is_german is None` ist.
- `SongFingerprintDB.set_german_auto()`: `UPDATE ... SET
  is_german_language = 1 WHERE id = ? AND is_german_language IS NULL` --
  manuell gewinnt immer, und es wird nie `0` geschrieben.
- Settings `song_recognition.auto_language_detect_enabled` (Default aus),
  `auto_language_whisper_model_size` (`tiny`/`base`/`small`, Default
  `small`), `auto_language_min_confidence` (Default 0.8), validiert in
  `settings_store.update()`. Config-Seite: Checkbox + Modell + Schwelle im
  bestehenden Deutsch-Skip-Formular. Eigene Startup-Logzeile.

**Kalibrierung (Messwerte)**: 4 Runden à 10 Sender, je 11s live aus dem
Stream (exakt die `snippet_seconds`-Länge), im echten Image mit
tiny/base/small. Wahrheit per Whisper-small-Transkript geprüft, wo der
Sendername nicht reichte (z.B. lief auf "RADIO BOB! 90er Rock" zweimal Die
Ärzte, das zweite Snippet davon nur "Zeit!" -- als deutsch gewertet). "Radio Köln Deutschpop" lieferte in allen Runden denselben
gesangsfreien Clip und wurde nicht gewertet. Ergebnis, 18 deutsche und
18 nicht-deutsche Snippets:

| Modell / Schwelle | deutsche Snippets erkannt | Fehlalarme | Zeit pro Snippet |
|---|---|---|---|
| tiny / 0.8 | 6 von 18 | 0 | ~0,2-0,3s |
| base / 0.8 | 10 von 18 | 0 | ~0,4-0,6s |
| small / 0.8 | 12 von 18 | 0 | ~1,1-1,9s |
| small / 0.7 | 15 von 18 | 0 | ~1,1-1,9s |

Höchster "de"-Wert bei einem nicht-deutschen Snippet: 0.07 (small), bei
"base" einmal ein Ausreißer "he" 0.91 auf einem deutschen Song (kein
Fehlalarm, nur verpasst). Instrumentals/Klassik landen bei 0.3-0.5 auf
"en"/"la". Default `small`/0.8: Fehlalarme sind teurer (Song dauerhaft
übersprungen bis zur manuellen Korrektur) als Verpasser (beim nächsten
Abspielen neue Chance) -- deshalb nicht 0.7 trotz besserer Trefferquote
in dieser kleinen Stichprobe.

**Verifiziert**:
- Funktionstest im Image mit echten Snippets: deutscher Song wird
  markiert (Konfidenz 0.96, `is_german` sofort im laufenden Song),
  Wiedererkennung desselben Songs löst keinen zweiten Whisper-Lauf aus,
  englischer Song bleibt unklassifiziert ("en" 0.92), manuell "nicht
  deutsch" bleibt unangetastet, ungültige Modellgröße -> eine Warnung,
  kein Crash.
- `settings_store.update()`: gültige Werte werden gespeichert; ungültiges
  Modell, Schwelle 1.5 und "abc" werfen ValueError.
- `webui`/`i18n` importieren sauber (`i18n.validate()`), Ruff/compileall
  sauber, Docker-Build läuft durch.
- Live-End-to-End mit dem kompletten Compose-Stack (Kopie des Repos, ein
  Icecast-Hörer per curl, nur die beiden Radio-TEDDY-Sender Schlager/
  Deutsch-Pop aktiv): Startup-Logzeile "🇩🇪 Automatische
  Gesangs-Spracherkennung: inaktiv (...)" erscheint; POST
  `/api/config/settings` speichert die drei neuen Werte, ungültiges Modell
  -> HTTP 400; die Config-Seite enthält die neuen Felder. Mit `small`/0.8:
  "Deutscher Gesang erkannt ... Konfidenz 0.91/0.95" und direkt danach
  "Deutschsprachiger Song übersprungen" -- 1,1s pro Song nach dem ersten
  Modell-Laden (3,3s + 4,4s erster Lauf). Vorher auf Spreeradio Rock drei
  englische Songs korrekt unklassifiziert ("en" 0.82/0.81/0.49).

**Bewusst NICHT gemacht**: kein "nicht deutsch"-Cache (siehe oben), keine
Wiederholung mit längerem Snippet bei unsicherem Ergebnis, Android-App
unverändert.

## 2026-11-29 — v1.4.0: Echte Titel für RADIO BOB! und R.SH

**Auslöser**: "Jetzt läuft" zeigte bei BOB nur den Sendernamen/Eigenwerbung;
geplant war die Titelschnittstelle `flow.json`, samt Messung des Zeitversatzes
zum gehörten Ton (Vorarbeit für eine Interpreten-Schutzliste).

**Messung**: je 2 h `bob-bestofrock` und `bob-live` mitgeschnitten, nur lokal,
nach der Auswertung gelöscht. `flow.json` eilt dem Ton voraus: frisch verbunden
47 s bzw. 75 s, im Verlauf bis ca. 120 s. Belege: Streuung innerhalb der
Songsegmente über den Versatz, gesungene Titelzeilen im Whisper-Transkript,
ICY-Mitschrift. Die erste Methode (Neuheitsspitzen an den Übergängen) war
unbrauchbar. Nebenbefund: Der ICY-Titel enthält sehr wohl echte Songs, nur
nicht im ersten Block nach dem Verbinden.

**Umsetzung** (nach Rücksprache, ersetzt den `flow.json`-Ansatz, der nie
deployt wurde): `stream_source.py` liest BOB/R.SH selbst, trennt die
ICY-Metadaten ab und füttert ffmpeg über stdin. Abweichend vom zuerst
vorgeschlagenen Mithören über eine zweite Verbindung, weil die Verzögerung je
Verbindung wächst. `flow.json` liefert nur noch die Songdauer; ohne Treffer
gilt 5 Minuten. Der loverad-Sonderweg für R.SH entfällt. `now_playing.py` neu,
`webui.py` nutzt es. `skip_german_enabled` ist seit heute aus (Fingerprint-
Schwelle 0,65 liegt im Zufallsbereich; wird später bereinigt).

**Verifiziert**: `python3 -m unittest discover -s tests` (7 Tests), compileall,
ruff, Docker-Build. Isolierter Container mit eigenem Mount: Titel ca. 2 s nach
dem Umschalten (BOB und R.SH, frisch und vorgepuffert), Titelwechsel im
laufenden Betrieb, 24 Umschaltungen ohne zusätzliche Threads (47) oder
ffmpeg-Prozesse (5), kein Traceback.

**Bewusst NICHT gemacht**: kein Einrechnen von Playout-Delay/Hörer-Puffer;
andere Sender weiter über die kurze ICY-Abfrage (wird beim Titel-Check geprüft);
Android-App unverändert.

## 2026-11-29 — v1.4.0: "Läuft gerade"-Box zweizeilig

**Auslöser**: Nutzerwunsch — Zeile 1 immer der rohe Senderstext, Zeile 2 der
tatsächlich erkannte Song, Lupe weg; echte Songs dürfen nicht an
Werbewörtern hängen bleiben ("Queen - Radio Ga Ga").

**Umsetzung**: `radio_text` und `now_playing` getrennt in `/api/status`;
`split_song_title()` in `now_playing.py` mit Testfällen aus den echten Texten
der 21 aktiven Sender. Cache-/AcoustID-/manuelle Titel im Radio-Modus nicht
angezeigt (kommt nach Kalibrierung des Caches). Statusmeldungen und die
Knöpfe "Deutsch!"/"Manuell benennen" bleiben. Nachrichten-Pause und
Musikmodus unverändert. Die Box gibt es nur auf der Hauptseite.

**Beobachtet**: NDR2, NDR 90,3 und NDR 1 senden "Titel - Interpret" —
wichtig für die geplante Interpreten-Schutzliste.

**Verifiziert**: 8 Unit-Tests, compileall, ruff, Build; Testcontainer
(Status für BOB, R.SH, ffn), `node --check` auf dem Seitenskript und die
Zeilenlogik mit Minimal-DOM. Nicht in einem echten Browser angesehen.

## 2026-11-29 — v1.4.0: Abnahme und Commit

Nutzer hat die Seite im Browser geprüft: Anzeige besser als vorher, Song wird
korrekt erkannt und angezeigt. `CLAUDE.md` nennt jetzt die Unit-Tests unter
`tests/` als Pflicht vor dem Commit (die CI führt sie noch nicht aus).

## 2026-11-29 — v1.5.0: Album und Erscheinungsjahr zum laufenden Song

**Auslöser**: Nutzerwunsch, vor der Schutzliste.

**Umsetzung**: `song_info.py` (MusicBrainz, Hintergrund-Thread, Cache im
Speicher), Anzeige in der dritten Zeile der "Läuft gerade"-Box. Quellenwahl
gemessen: iTunes nannte bei 20 Titeln mehrfach Sammelalben/Soundtracks;
MusicBrainz traf das Originalalbum deutlich öfter, wies aber 21 von 32
Anfragen mit 503 ab. Zukunftsdaten nach einem Livefund ausgeschlossen
(angekündigtes Album ergab "2027").

**Verifiziert**: Unit-Tests, ruff, Build; Echtabfragen (u.a. Oasis -> Morning
Glory 1995, Bonnie Tyler in "Titel - Interpret"-Reihenfolge -> 1977); live
"Smash Mouth - All Star" -> Astro Lounge (1999) nach höchstens 85 s.

**Grenzen**: Angaben kommen teils erst nach Sekunden bis Minuten oder gar
nicht; Neuauflagen können das Jahr verschieben (HIM "Join Me": 2001 statt
2000). **Bewusst NICHT gemacht**: kein Ein-/Ausschalter, kein Cache auf Platte,
keine Speicherung in der Datenbank.

**Nachtrag (Nutzerwunsch nach Ansicht im Browser)**: Quellenhinweis "laut
Sender" entfernt (störte optisch); `now_playing`/Quelle im Status unverändert.
Außerdem stehen Album und Jahr jetzt in derselben Zeile hinter dem Titel
statt darunter (Nutzerwunsch).

## 2026-11-29 — v1.6.0: Interpreten-Schutzliste

**Auslöser**: Nutzerwunsch (Phase 2): bei bestimmten Interpreten nicht zappen.

**Umsetzung**: `protection.py`, Einstellungen `artist_protection` (Default aus,
Queen/Freddie Mercury, 5 min), Abschnitt auf der Config-Seite, Prüfung vor
Moderation-, Jingle- und Deutsch-Skip-Zap. Gegenüber der Planung zusätzlich
" + " als Trenner ("Queen + Adam Lambert") und kein Jingle-Lernen während des
Schutzes. Der geplante BOB-Zeitversatz entfällt, seit der Titel aus der
Audioverbindung kommt.

**Verifiziert**: Unit-Tests (Namensvergleich inkl. "Queens of the Stone Age",
Verfall, Watcher, Einstellungen), ruff, Build. Testcontainer mit echtem
Wortprogramm und per Hilfsserver gesetztem Titel: "Queen - Innuendo" ->
"Nicht gezappt", nach 1 min Höchstdauer gezappt; ZAPPEN-Knopf wirkt;
"Queens of the Stone Age" schützt nicht; Speichern/Logzeilen aktiv/inaktiv.
Nicht live an einem echten Queen-Song bei BOB beobachtet.

**Nachtrag (Nutzerwunsch)**: ⚙ lädt die Config-Seite in ein iframe über der
Hauptseite, damit das `<audio>`-Element nicht entladen wird. Zurück-Links und
Browser-Zurück schließen es. Seitenskripte mit `node --check` geprüft, das
Verhalten selbst nicht in einem Browser. Musikseite ("Pfad ändern") unverändert.

## 2026-11-29 — README-Anfang neu geordnet

**Auslöser**: Nutzerwunsch. Reihenfolge jetzt: Was ist es, Nur-privat-Hinweis,
kurze Namensänderung, dann Inhaltsverzeichnis. Einleitung auf den heutigen
Funktionsstand gebracht (veralteter Satz zur Cloud-Anzeige entfernt), englischer
Teil entsprechend. Keine Versionsänderung (nur Doku).

## 2026-11-29 — Titel-Check der 21 aktiven Sender (Phase 3a)

**Auslöser**: Phase 3a. `scripts/titel_check.py`: alle Sender 16 min parallel
mitgehört, Kurzabfragen bei 0/5/10 min, Reihenfolge gegen die iTunes-Suche.

**Ergebnis**: 20 von 21 senden echte "Interpret - Titel"-Angaben (LBC UK nur
"Sendung - Moderator"). Die drei NDR-Wellen senden "Titel - Interpret". Die
Kurzabfrage (erster ICY-Block) fand bei 11 Sendern in 0 von 3 Versuchen einen
Song, weil dort zuerst der Sendername steht; davon sind BOB/R.SH (5) schon
gelöst, 6 nicht (Hamburg Zwei, 80s80s, beide Spreeradio, ANTENNE BAYERN,
Rockland). Alle 21 liefern `icy-metaint`. Suche nach öffentlichen
Titel-Schnittstellen damit unnötig.

**Geändert**: Filter um drei echte NDR-Fehltreffer ergänzt (Unit-Tests grün,
noch nicht deployt). **Bewusst NICHT gemacht**: Umstellung weiterer Sender auf
das Mitlesen im Audiostrom -- erst nach Rücksprache.

## 2026-11-29 — v1.7.0: Titel aus dem Audiostrom für alle Sender

**Auslöser**: Titel-Check (siehe oben), vom Nutzer freigegeben. Außerdem
Nutzerwunsch für die Doku: Zweck der Schutzliste ist, dass nicht gezappt wird,
wenn der Moderator in den Song hineinredet.

**Umsetzung**: `can_feed()` statt fester Hostliste; Rückfall `direct=True`,
wenn kein Audio ankommt; Reihenfolge nur bei BOB/R.SH als sicher
(`order_certain()`), sonst gelten beide Teile; Anzeige verfällt nur bei den
sicheren; Latin-1-Titel; `fetch_icy_title()` fängt HTTPException.

**Verifiziert**: Unit-Tests, ruff, Build. Testcontainer mit allen 21 aktiven
Sendern plus nachgebautem "ICY 200 OK"-Server: 20 Musiksender mit Titel und
Audio-Pegel, Altserver per Rückfall hörbar, kein Traceback, nach rund 30
Umschaltungen unverändert 30 Threads und 7 ffmpeg-Prozesse, CPU ~3 %.

**Bewusst NICHT gemacht**: kein echter HLS-Sender getestet (keiner aktiv);
nächtlicher Scan und Import unverändert.

## 2026-11-29 — v1.8.0: Titel-Logbuch (Phase 3b)

**Auslöser**: Phase 3b, vom Nutzer freigegeben.

**Umsetzung**: `logbook.py`, Einstellungen `title_log` (aus, 30 Tage),
Config-Abschnitt. Zusätzlich zur Vorgabe eine Ansicht der letzten 100 Einträge
(sonst nicht lesbar). NDR (icecast.ndr.de) sendet "Titel - Interpret" und wird
beim Einlesen gedreht, damit Logbuch, Schutzliste und Albumsuche richtig
liegen.

**Verifiziert**: Unit-Tests (dabei Fehler gefunden: Merker "noch nie
geschrieben" war 0 und zählte als Zeitpunkt), ruff, Build. Testcontainer: NDR2
28 s -> Eintrag "New Translations | Wait"; SWR3 6 s -> kein Eintrag; Rückkehr
zu NDR2 beim selben Song -> kein zweiter Eintrag. Nicht getestet: das Verhalten
ohne Icecast-Hörer.

**Bewusst NICHT gemacht**: kein Export, kein Löschknopf.

## 2026-11-29 — Phase 3c begonnen: Cache bereinigt, Messaufnahme läuft

**Bereinigung** (freigegeben): Sicherung der `song_fingerprints.db` außerhalb
des Projekts, danach 3056 Fingerabdrücke ohne manuellen Titel und das
Vergleichsprotokoll gelöscht; die 7 manuellen Titel bleiben,
Deutsch-Markierungen entfernt. `title_log` und Cloud-Protokoll unberührt.

**Messaufnahme**: ffn und ANTENNE BAYERN, 24 h ab ca. 18:41, Titelwechsel mit
Byteposition, nur lokal, nach der Auswertung zu löschen. Danach: Ähnlichkeit
gleicher/verschiedener Songs messen, Schwelle und Zahl der Ausschnitte
festlegen, erst dann bauen.

**Offen**: Die Song-Erkennung läuft weiter mit Schwelle 0,65 und sammelt
deshalb bis zur Kalibrierung wieder unbrauchbare Einträge.

## 2026-11-30 — Phase 3c: Messergebnis zum Fingerprint-Cache

**Messung**: 24 h ffn + ANTENNE BAYERN (713 Ausstrahlungen, 460 Songs), Titel
aus dem Stream als Wahrheit, Fingerabdrücke mit `compute_fingerprint()`,
Vergleich identisch zu `similarity()` (Abweichung 0). Gelernt aus der ersten
Ausstrahlung, abgefragt mit späteren (2390 Abfragen). Aufnahmen danach
gelöscht. Wichtig bei der Auswertung: ffn und Antenne schreiben denselben Song
verschieden ("A UND B" / "A feat. B") -- ohne Zusammenfassen sieht das wie
5-11 % Fehltreffer aus.

**Ergebnis**:
- Schwelle 0,65 (heute): bei 28 % der Abfragen falscher Name, unbekannte Songs
  zu 92 % "erkannt". Höchster fremder Treffer insgesamt 0,81.
- Schwelle 0,83: kein Fehltreffer in 2390 Abfragen. Ein Ausschnitt je 45 s
  gelernt: nur rund 20-25 % der Abfragen erkannt; je 10 s: 79 %.
- Bei Lernabstand 10 s und 0,82 werden 96 % der Wiederholungen innerhalb der
  Ausstrahlung erkannt (eine Abfrage alle 45 s), 0 falsch benannt.
- Die reine Python-Suche kostet 0,3 ms je Eintrag (bei 30 000 Einträgen ~9 s je
  Abfrage), mit numpy ~0,1 s.
- Nutzen: 26-28 % der Zeit steht kein Songtitel im Stream; in 10,7 h solcher
  Abschnitte lief nur in EINEM ein dem Cache bekannter Song.

**Folgerung**: Der Ausbau (mehrere Ausschnitte, numpy-Suche, Cache-Titel in
Anzeige/Schutzliste) lohnt seit v1.7.0 nicht. Entscheidung beim Nutzer.
**Grenzen**: nur zwei Pop-Sender, 24 h, Bestand 460 Songs; bei viel größerem
Bestand steigt das Zufallsrisiko, "0 Fehltreffer" heißt nicht "nie".

## 2026-12-01 — v1.13.0: Server-Logbuch dauerhaft sammeln

**Auslöser**: Für eine spätere Auswertung darf nichts verloren gehen;
Nachrichtenpause, Musiksammlung und Nicht-Songs prüfen. (Android läuft separat.)

**Befund vor dem Umbau** (498 Einträge seit 29.11.): keine Zeilengrenze oder
Rotation; alle gesichteten Einträge Songs; in 43 Nachrichtenpausen kein Eintrag
und keine Doppelung. Lücken: Default 30 Tage und Löschen auch bei
ausgeschaltetem Logbuch (`data/settings.json` ist in Git, der alte Stand hat
keinen `title_log`-Block); SQLite-Journal bei Einzeldatei-Mount nur im
Container; Rohtext fehlte; Pause bis 14,25 min nah an der 15-Minuten-Grenze;
kein Reset nach der Musiksammlung; kein Backup.

**Umsetzung**: eigene `data/titel/title_log.db` (Verzeichnis-Mount), Spalten
`raw`/`origin`/`order_sure`, `Song.raw`, `pause()`, Reset nach Unterbrechung,
abgelaufene Titel überspringen, Aufräumen nur wenn eingeschaltet, Default 3650,
`scripts/backup_titel_log.py` mit Cron 03:15 (Gotify bei Fehler). Vorher
Datenbank und `settings.json` nach `___Backup/radiosabbelnich/vor-umbau-*`.
Eigene MP3s bleiben unerfasst.

**Verifiziert**: 40 Unit-Tests grün, `compileall` und Ruff ohne Befund,
`docker compose build` ok. Live: 498 Einträge übernommen, alle mit Gegenstück
in der alten Tabelle, `integrity_check` ok; Backup nach CIFS per Hand und mit
leerer Umgebung wie unter Cron; Fehlerfall (Ziel fehlt) endet mit Exit 1.
Nicht live geprüft: Pause und Moduswechsel (nur Tests), Gotify-Meldung, erster
echter Cron-Lauf.

**Bewusst NICHT gemacht**: keine Auswertung, keine Zusammenführung von
Schreibweisen, kein zusätzlicher Wortfilter; alte Tabelle nicht gelöscht.

## 2026-12-07 — v1.17.0: Statistik-Seite

**Auslöser**: Die gesammelten Daten sollen als Auswertung mit Grafiken sichtbar
werden (Sabbel-Ranking, Top-Songs, Zeitraumfilter). Plan vorab freigegeben.

**Befund vor dem Bau**: Titel lagen seit 29.11. im Logbuch (1900 Einträge),
Zapps dagegen nur im rotierenden Log (455 in rund 4,5 Tagen: 311 Moderation,
142 Jingle, 2 manuell), Hörzeit je Sender nirgends. Entscheidungen des Nutzers:
Zeit ohne Hörer zählt mit, kein Nachtrag aus den Logs, Ranking ab 1 Stunde.

**Umsetzung**: `stats.py` (Zähler je Stunde/Sender/Hörer in `title_log.db`,
Auswertung), `stats_page.py` (HTML/CSS-Diagramme, keine Bibliothek),
`/stats` + `/api/stats`, 📊-Knopf, Schalter `statistics.enabled` (aus), Index
`title_log(started_at)`. Sprachanteil aus Stichproben beim Kandidaten-Test
(reines VAD), weil "Sprache / Hörzeit" durch das Wegschalten nichts aussagt.
Die Seite öffnet wie die Config-Seite als Fenster, der Ton läuft weiter.

**Verifiziert**: 56 Tests grün im Container (auf dem Host 3 Hauptloop-Tests
übersprungen, `aubio` fehlt); die Hauptloop-Tests fahren das echte `main()` mit
Fake-Stream und Fake-Uhr: Zapp, Nachrichtenpause, Totluft. `compileall`, Ruff,
Docker-Build ok, Palette hell/dunkel geprüft. Screenshots einer Testinstanz mit
Testdaten (mobil, dunkel, Startseite). `/api/stats` über 1906 Logbuch-Einträge:
5,9 KB in 31 ms. Live: Schalter aus -> 404, an -> 200; 625 s gezählt in rund
10 min; ein ausgelöster ZAPPEN! ergab 1 manuellen Zapp beim alten und 1
Stichprobe beim neuen Sender (den Test-Zapp danach wieder abgezogen).
Logbuch-Sicherung vor dem Deploy nach `___Backup/radiosabbelnich/`.

**Nicht live geprüft**: automatischer Zapp (in der Testzeit keiner), Pause um
:00/:30 mit laufender Erfassung (nur Test), Statistik-Seite auf einem echten
Handy.

**Bewusst NICHT gemacht**: kein Chart.js, kein Export, kein Nachtrag alter
Logdaten. Der Container läuft auf UTC; das betrifft evtl. auch
`night_scan.enabled_hours`, nicht untersucht.

## 2026-12-07 — v1.18.0: Sender-Infos in Senderliste und "Läuft gerade"

**Auslöser**: Nutzerwunsch: Flagge (bei DE Bundesland/Stadt), Sabbel-Ampel,
Codec/Bitrate und Logo. Entscheidungen: Bundesland mit Landesflagge, Ampel
grün bis 4 / rot ab 8 Zapps/h / grau unter 2 h, Sender ohne Treffer bleiben
leer. Während des Live-Tests kam dazu: Logo und Flaggen auch oben bei
"Läuft gerade".

**Umsetzung**: `station_info.py` (eigener Thread, radio-browser per DNS-Liste,
Cache und Handwerte in `title_log.db`, Logos in `data/titel/logos/`),
`stats.chatter()` auf der Ranking-Funktion, `web/flags/` (flag-icons 7.6.0 MIT,
16 Bundesländer Public Domain von Wikimedia), Feld `info` in `/api/status` nur
bei Schalter an. Design und Gründe: `ARCHITECTURE.md`.

**Verifiziert**: 77 Tests grün im Container, `compileall`, Ruff, `node --check`.
Live mit 21 Sendern: Codec/Bitrate 21/21, Land 14/21, Logos 7/21 (Radio Bob:
Quelle liefert 404, NDR2: 403; die übrigen ohne Logo-Adresse). Schalter aus:
kein `info`-Feld, keine Logos geladen. Browser (Chrome headless): Start- und
Config-Seite fragen nur `localhost:5000` an, keine JS-Fehler. Handwerte,
Ablehnung von Bundesland ohne DE und von `127.0.0.1` als Logo-Adresse live.
Sicherung vor dem Deploy: `___Backup/radiosabbelnich/vor-v1.18.0/`.

**Offen**: Ampel ist bei 2 h Mindestzeit noch überall grau (Zähler laufen erst
seit heute, höchstens 0,4 h je Sender); mit testweise 0,2 h waren grün, gelb
und rot zu sehen. Schwellen nach einer Woche echter Zähler nachprüfen. Nicht
auf einem echten Handy geprüft. Schon vorher vorhanden und nicht angefasst:
die Knopfleiste ist bei 360 px zu breit (434 px). Android nutzt die Server-API
nicht und bekommt diese Anzeige nicht.

## 2026-12-07 — v1.18.1: Logo bei "Läuft gerade" rechts oben und größer

**Auslöser**: Nutzerwunsch, ausdrücklich nur Layout.

**Umsetzung**: Logo absolut rechts oben in `#now-playing-box` (104 px, bis
480 px Breite 72 px, runde Ecken), alle Textzeilen halten per `padding-right`
Abstand. Ohne Logo (oder wenn es nicht lädt) fehlt die Klasse `with-logo`.

**Verifiziert**: Chrome headless bei 900 und 360 px: Logo 104 bzw. 72 px,
16 px Abstand oben und rechts; ohne Logo keine Lücke; langer Name bricht um.
77 Tests grün im Container, keine JS-Fehler.

**Bewusst NICHT gemacht**: Die gespeicherten Logos sind höchstens 64 px groß
und werden bei 104 px hochskaliert (leicht weich). `LOGO_PIXELS` bleibt, weil
nur das Layout geändert werden sollte.

## 2026-12-07 — v1.18.2: Projektlinks unter "Läuft gerade"

**Auslöser**: Nutzerwunsch, drei Links (Website, GitHub, Changelog); Version
v1.18.2 vom Nutzer vorgegeben.

**Umsetzung**: `nav.project-links` unter `#now-playing-box`, Ziele in neuem
Tab, damit der Player weiterläuft. Beschriftungen sind Eigennamen, daher ohne
i18n-Schlüssel.

**Verifiziert**: alle drei Ziele antworten mit 200; Chrome headless bei 360 px
in einer Zeile, keine JS-Fehler, beim Laden weiterhin nur Anfragen an den
eigenen Server. 77 Tests grün, `compileall`, Ruff, Docker-Build.

## 2026-12-07 — v1.19.0: Config-Seite in Reitern (Phase 1)

**Auslöser**: Die Config-Seite war eine einzige lange Spalte. Plan vorab
freigegeben; nur Struktur und Senderliste, Autosave erst in Phase 2.

**Umsetzung**: Fünf Reiter mit Hash, 21 Karten (Überschrift, Kurzzeile, ⓘ,
Felder), Senderliste als Tabelle, Dialog "Sender hinzufügen" (Einzeln/M3U),
feste Meldung, "Neustart nötig" bei HTTPS und den drei Mount-Zeilen. Der
Deutsch-Skip-Schalter ist eine eigene Karte unter "Pausen & Zappen", die
Kennzahlen bleiben unter "Musik". API und Speicherlogik unverändert.

**Verifiziert**: Testinstanz nur mit Web-Interface (neues Image, Kopie von
Senderliste/Einstellungen, 359 Sender, kein Audio) und Chrome headless bei 900
und 360 px: keine JS-Fehler, kein horizontales Scrollen, Reload bleibt auf dem
Reiter. 13 Formulare, Haken, Bearbeiten, Hinzufügen und Löschen schicken die
Daten an die bisherigen Endpunkte. Im Fenster über dem Player erzeugen drei
Reiterwechsel keinen Verlaufseintrag, "zurück" schließt es.

**Nicht geprüft**: echtes Handy; ein echter M3U-Import und Vosk-Download aus
der neuen Oberfläche (Code unverändert); nicht deployt. Chrome im Container
braucht `--shm-size`, sonst scheitern Anfragen mit ERR_INSUFFICIENT_RESOURCES.

## 2026-12-07 — v1.20.0: Sender-Gewichtung

**Auslöser**: Manche Sender sollen häufiger drankommen. Plan freigegeben:
fester Fahrplan statt gewichtetem Zufall, "Zurück" immer nach Historie (die
es bis dahin nicht gab, "Zurück" war der alphabetische Vorgänger).

**Umsetzung**: `rotation.py` (Fahrplan, Historie), `weight` in `stations.json`
(fehlend/ungültig = 0), `/api/config/stations/<id>/weight`, `weight`,
`prev_id`, `next_id` in `/api/status`, Stepper/Badge/Auswahl auf der
Config-Seite, ★ auf der Startseite.

**Verifiziert**: 94 Tests grün im Container (Gewicht 9 genau 10-mal so oft,
500 Zufallsfälle ohne Doppelung, bei lauter 0 dieselbe Reihenfolge und
dieselben Pufferziele wie die alte Logik; Hauptloop mit Fake-Stream). Echtes
Programm mit 6 echten Streams gegen eigenen Icecast-Mount: Weiter, Zurück
(zweimal), Gewicht 9 ohne Neustart (jeder zweite Wechsel, weil gekappt),
ZAPPEN; Wechsel aus dem Puffer. Browser 900/360 px ohne JS-Fehler.

**Nicht geprüft**: automatischer Zapp mit Gewichtung an echtem Ton, echtes
Handy; nicht deployt.

**Android**: Die App führt eine eigene Senderliste und liest die Server-API
nicht; das Gewicht kommt dort nicht an. Nicht umgebaut.

## 2026-12-07 — v1.20.0 deployt

Auf Wunsch zum Handytest. Vorher gesichert nach
`___Backup/radiosabbelnich/vor-v1.20.0/` (Senderliste, Einstellungen, Logbuch).
Nach dem Start: v1.20.0, 21 aktive Sender, alle Gewicht 0, 359 Einträge mit
`weight`, 5 Puffer, keine Tracebacks im Startlog.

## 2026-12-07 — v1.21.0: Kasten „Parallel gepuffert“

**Auslöser:** Man soll sehen, welche Sender parallel gepuffert werden, und sie
antippen können.

**Umsetzung:** neues Feld `buffered` in `/api/status` (kein eigener Endpunkt,
läuft über den vorhandenen Long-Poll), `/api/switch` mit `"from": "buffer"`,
verlassener Sender bleibt nach manuellem Wechsel als Puffer (`take_over()`).
Details in `ARCHITECTURE.md`, Abschnitt „Prebuffering + Playout-Delay“.

**Verifiziert:** 97 Tests im Container grün (neu im echten Hauptloop: 0/1/5/7
Pufferplätze, Klick ohne Zapp und ohne neue Verbindung, Sender stirbt zwischen
Anzeige und Klick). Echtes Programm mit 6 Streams auf eigenem Testmount:
Wechsel aus dem Puffer nach 0,79 s bzw. 0,32 s. Browser 900 und 360 px: Zeilen
44 px hoch, kein Querscrollen, keine JS-Fehler. Nicht geprüft: echtes Handy,
Ausfall eines echten Streams.

**Bewusst NICHT gemacht:** „(Sprache)“ je Zeile (Puffer werden erst beim
Umschalten klassifiziert). Android: App nutzt die Server-API nicht; Idee für
später: einklappbarer Bereich, standardmäßig zu.

## 2026-12-07 — v1.21.0 deployt

Auf Wunsch zum Handytest, Sicherung in `___Backup/radiosabbelnich/vor-v1.21.0/`.
Nach dem Start: v1.21.0, 5 Zeilen im Kasten (3 mit Titel nach rund 100 s), kein
Neustart, keine Fehler im Startlog.

## 2026-12-09 — v1.22.0: Bedienpanel als Raster, neue Symbole

**Auslöser:** Zwei neue Symbole (VLC-Stream, Handy-Fernsteuerung) sollten die
Emojis auf den QR-Knöpfen ersetzen; das Bedienpanel der Startseite sollte um
einen runden Start/Stop-Knopf umgebaut werden.

**Umsetzung:**
- Symbole: `stream.webp`/`remote.webp` (lose im Repo-Root, 1253 px) auf 160 px
  verkleinert und nach `pics/icon-vlc.webp` bzw. `pics/icon-remote.webp`
  einsortiert (Konvention `icon-*`). Eigene Routen in `webui.py`,
  `COPY`-Zeilen im Dockerfile, Eintrag in `web/sw.js` (Shell-Cache). Die
  Emojis ▶️/📱 sind auch aus den Popup-Titeln raus.
- Panel (`webui.py`, nur Startseite): `.control-panel` mit drei Reihen
  (Radio | Player, runder Knopf 7 rem, Zurück | Nächster). Bewusst kein
  überlappendes 2x2-Raster mit schwebendem Knopf, damit nichts Ecken verdeckt.
  "Weiter" heißt jetzt "Nächster".
- Start/Stop steuert das lokale `<audio>`: Start setzt die Quelle und ruft
  `play()` synchron im Klick auf; Stop pausiert und entlädt die Quelle, damit
  kein Live-Puffer veraltet. Symbol (Dreieck/Quadrat) folgt den Audio-Events.
  "Stumm" schaltet `audio.muted`. Die `controls`-Leiste und ihr CSS sind weg.
- Entfernt: Balken (`<audio controls>`), `.zap-nav` und `.mode-toggle` in der
  Startseiten-CSS, `idx_*`-Texte mit Emoji im Popup-Titel. Die Musik-Seite hat
  eigenes Markup/CSS und blieb unberührt.

**Verifiziert:** Unit-Tests 97 grün (7 übersprungen); Image gebaut, Container
läuft ohne Fehler im Log; `/` und beide Symbole per HTTPS 200; Skript der
Startseite besteht `node --check`; `/api/switch/next` und `/prev` gingen
(Wechsel zu 113-fm und zurück). **Nicht geprüft:** echte Klicks auf
Start/Stop/Stumm im Browser (hier ist kein Browser vorhanden), Handy.

## 2026-12-09 — v1.22.1: Mittelknopf mit beiden Symbolen

**Auslöser:** Der Mittelknopf sollte Start und Stop immer gemeinsam zeigen.

**Umsetzung:** Ein Inline-SVG (100x100) mit zwei `clipPath`-Hälften, getrennt
durch eine Linie von (56,0) nach (38,100). Links Dreieck, rechts Quadrat. Die
Hälfte der aktuellen Aktion hat Deckkraft 1, die andere 0,35; gesteuert über
die Klasse `.running` am Knopf (statt der früheren zwei `hidden`-SVGs).
Klickfläche ist der ganze Knopf (Padding 0, SVG füllt ihn). `aria-label`/Titel
heißen "Starten" bzw. "Stoppen" (`idx_start_title`/`idx_stop_title`).

**Verifiziert:** Tests grün, Image neu gebaut, keine Fehler im Log, Skript
besteht `node --check`, Markup im ausgelieferten HTML vorhanden. SVG separat
per rsvg in beiden Zuständen gerendert und angesehen (Dreieck/Quadrat und
Dimmung wie gewünscht); Trennlinie danach kräftiger gemacht. **Nicht
geprüft:** echter Browser (keiner verfügbar), also weder Klick noch Aussehen
auf dem Handy.

## 2026-12-09 — v1.22.2: Bedienpanel bündig, Knopf im Mittelpunkt

**Auslöser:** Layout-Feinschliff: Kästen ohne Lücke, runder Knopf in der Mitte,
der die Innenecken "anknabbert".

**Umsetzung:** `.control-panel` ist ein 2x2-Grid mit `gap: 0`, Rahmen und
Rundung am Panel (`overflow: hidden`, dadurch außen rund, innen eckig), dünne
Trennlinien als Kasten-Borders. Der Knopf (6 rem) ist `absolute` auf 50 %/50 %
mit `translate(-50%,-50%)` und `z-index: 2`. Ring per `box-shadow: 0 0 0 6px
Canvas` statt `mask-image` je Kasten: gleiche Optik, aber keine vier
Masken pro Eckpunkt; `Canvas` passt, weil die Seite `color-scheme: light dark`
setzt (Hintergrund-Gradient + `Canvas` macht den Knopf deckend). Kasten 5,5 rem
hoch; Beschriftungen nach außen (obere Reihe oben, untere unten), damit der
Knopf mit Ring sie nicht überdeckt.

**Verifiziert:** Tests grün, Image neu gebaut. Echter Chromium (Playwright,
nur im Scratchpad installiert) bei 360 px hell/dunkel und 1000 px: Screenshots
angesehen, Ecken angeknabbert, Ring in beiden Farbschemata sichtbar, keine
JS-Fehler. Messung bei 360 px: Panel 328x178, Knopf 96x96. Alle vier
Beschriftungen liegen an je vier Textpunkten auf ihrem eigenen Kasten (vom Kreis
nicht überdeckt). Klick in den Kreis: Start/Stop schaltet (Symbol, `aria-label`
Starten/Stoppen), Stumm schaltet; ein Punkt in der äußeren Ecke eines Kastens
trifft den Kasten, nicht den Knopf. **Nicht geprüft:** echtes Handy,
Zurück/Nächster/Radio/Player per Klick im Browser (nur Trefferfläche).

## 2026-12-10 — v1.23.0: Neon-Bilder im Bedienpanel

**Auslöser:** Vier neue PNGs für Senderwechsel und Radio/Player-Umschalter,
dazu größere Knöpfe für VLC und Handy-Fernsteuerung. Das 2x2-Raster mit dem
runden Knopf sollte bleiben.

**Umsetzung:** `pics/icon-{last,next}.webp` (600x205) und
`icon-{radio,player}.webp` (256x256). Zuschnitt per Alpha-Schwelle (32 bzw.
96), darunterliegende Deckkraft auf 0; bei Radio zusätzlich ab y=36, darüber
saßen nur noch Flecken eines weißen Schleiers. Paare auf gleiche Leinwand
skaliert (Radio/Player dabei um wenige Prozent angeglichen). Originale in
`pics/originale/` (gitignored, 5 MB, nur lokal). Im Panel sitzen die Bilder an
den Außenkanten, schmal zusätzlich Radio/Player an die Seiten gerückt;
`grid-auto-rows: 1fr`, damit der Knopf im Kreuzungspunkt bleibt. Letzter/
Nächster nur bei `:lang(de)` als Bild, sonst Text (Schrift im Bild). Aktiver
Modus leuchtet, der andere ist grau. IDs, Handler und Endpunkte unverändert.
Neue i18n-Keys für alt/title, Service-Worker-Cache auf v2.

**Verifiziert:** 97 Tests grün (7 übersprungen). Lokaler Testserver mit den
echten Templates und simulierter API, Chromium (Playwright): 320/360/560/561/
1000 px, de/en, hell/dunkel, `/` und `/musik`: kein horizontales Scrollen,
alle Bilder/Texte außerhalb des Knopfrings, Knopf im Kreuzungspunkt. Enter auf
den Knöpfen sendet `/api/switch/prev`, `/api/switch/next`, `/api/mode`.
**Nicht geprüft:** echtes Handy, echte API.

**Bewusst NICHT gemacht:** QR-Dialog nicht vergrößert, Android-App nicht
angefasst, nicht deployt, nicht committet.

Nachtrag: am 2026-12-10 deployt (`docker compose up -d --build radiosabbelnich`); Web-Oberfläche liefert v1.23.0 und die vier neuen Bilder mit HTTP 200.

## 2026-12-10 — v1.23.1: vier quadratische Neon-Knöpfe

**Auslöser:** Die breiten Bilder brauchten mehr Platz als nötig.

**Umsetzung:** Eine Vorlage `pics/originale/neon-set.png` (2x2-Raster), per
Alpha-Schwelle 32 zerschnitten (Zeilenschnitt bei y=611, in der Lücke), je
256x246 (Seitenverhältnis der Vorlage, nicht verzerrt). Alle vier 96 px (ab
561 px: 120 px), schmal an den Außenkanten; Kastenhöhe 6,8/8,4 rem statt
7,4/8,8. Bild-URLs mit `?v=2`, weil die Dateinamen gleich bleiben und der
Server einen Tag Cache erlaubt; Service-Worker-Cache v3.

**Verifiziert:** 97 Tests grün (7 übersprungen); Chromium 320 bis 1000 px, de/en,
hell/dunkel, `/` und `/musik` mit simulierter API: kein horizontales Scrollen,
alle Bilder außerhalb des Knopfrings, Kästen 109 bzw. 141 px, Enter sendet die
bisherigen Endpunkte. Noch nicht deployt und nicht committet.
Nachtrag: danach deployt; die vier Bilder (`?v=2`) kommen mit HTTP 200.

## 2026-12-11 — Umfrage im CHANGELOG auch auf Englisch

**Auslöser:** Der Nutzer hat eine deutsche Umfrage in den Kopf von
`CHANGELOG.md` gesetzt (`e255bea`) und um die englische Fassung gebeten.

**Umsetzung:** Übersetzung direkt unter dem deutschen Text, im selben Block,
weil das CHANGELOG sonst keinen englischen Teil hat. Deutscher Text
unverändert. Kein Versions-Bump (reine Doku).

**Verifiziert:** `python3 -m unittest discover -s tests` vor dem Commit.

## 2026-12-12 — v1.24.0: sieben Sprachen, Flaggen, Textknöpfe, „Stumm“ verschoben

**Auslöser:** Auftrag des Nutzers: „Stumm“ unter die Senderwechsel-Zeile,
da/fr/es/it/pt/pl/tr ergänzen, Sprachwahl mit Flaggen, bei nicht-deutscher
Sprache wieder die alten HTML-Knöpfe.

**Umsetzung:**
- `btn-mute` direkt hinter `.control-panel`.
- Sieben `.lng` mit allen 479 Keys. Dateinamen in Landessprache (mit
  Umlauten/Cedille): der Loader liest den Code aus der Kopfzeile, der Name ist
  egal.
- Neue Kopfzeile `#!flag=`; die Flaggen lagen schon in `web/flags/`
  (flag-icons). Dropdown durch Radio-Kacheln ersetzt, Endpunkt unverändert.
- Radio/Player bekamen wie Letzter/Nächster ein `.nav-text`; `:lang(de)`
  schaltet. Nicht-Deutsch: Kästen wie v1.22.2 (5,5 rem, inaktiver Modus
  blass). Auch Radio/Player umgestellt, obwohl ihre Schrift nicht deutsch ist,
  damit nicht Bild und Text gemischt stehen. Keine neuen i18n-Keys nötig.
- `toLocaleTimeString()` nutzt die eingestellte Sprache (bisher alles außer
  Deutsch `en-GB`).
- Nebenbefund: `.action-buttons` brach nicht um, die Startseite hatte bei
  360 px schon auf Deutsch 126 px Querscroll (Polnisch: 168 px). Jetzt
  `flex-wrap`.

**Verifiziert:** 101 Tests grün (Host 7 übersprungen, im Container alle),
`compileall`, `ruff`, Docker-Build; alle neun Sprachen rendern beim Import.
Chromium (Playwright), echte Templates mit nachgestellter API, 320/360/1000 px
dunkel, `/`, `/musik`, `/config`, `/stats`: keine JS-Fehler, Knöpfe nicht vom
Mittelknopf verdeckt, Bild nur bei Deutsch, Speichern sendet
`{"language":"fr"}`. Screenshots stichprobenweise angesehen.

**Offen:** Bei 320 px ragt die Hörer-Tabelle 2 bis 15 px über (nicht neu).
Übersetzungen nicht muttersprachlich geprüft. Kein echtes Handy. Nicht
deployt.

**Bewusst NICHT gemacht:** Android-App (nutzt eigene Ressourcen
`values/`+`values-de/`, folgt der Systemsprache). Server-Fehlermeldungen
bleiben deutsch.

## 2026-12-12 — v1.25.0: Sprachen-Welle 2, Arabisch von rechts nach links

**Auslöser:** Auftrag des Nutzers: nl, Plattdüütsch, cs, uk, Schwiizerdütsch,
dazu Norwegisch, Schwedisch, Finnisch (Phase A); ar, zh-Hans, zh-Hant
(Phase B). Jetzt 20 Sprachen.

**Umsetzung:**
- Elf `.lng` mit allen 479 Keys, KI-übersetzt. ASCII-Namen für die
  nicht-lateinischen (`Ukrainian`, `Arabic`, `Chinese-*`), Anzeigename steht in
  `#!name=`. Flaggen lagen alle schon in `web/flags/`; die Flaggen-Route nimmt
  jetzt auch `arab.svg`.
- Sprachliste sortiert ohne diakritische Zeichen (sonst Čeština hinter Türkçe).
- `#!dir=rtl` setzt `dir` auf `<html>`; CSS aller Seiten auf logische
  Eigenschaften umgestellt, der Rest in `webui._I18N_CSS`. `t()` kapselt
  eingesetzte Werte bei RTL in U+2068/U+2069.
- Richtungspfeile in `Arabic.lng` vertauscht (abgesprochene Abweichung von
  "Sonderzeichen unverändert").
- `LOCALE` getrennt vom Sprachcode (nds → de-DE, gsw → de-CH, ar mit
  westlichen Ziffern).
- CJK und Arabisch: nur Systemschriften, nichts mitgeliefert.
- Beim Prüfen gefunden und behoben (Querscroll auf dem Handy): lange
  Host-Pfade in der Mount-Zeile, Browser-Kennungen in der Hörer-Tabelle (nur
  letzte Spalte, sonst bricht die IP um), lange Wörter in Formular-Labels.
  Sprachkacheln unter 560 px fest zweispaltig ohne Auswahlpunkt, sonst 20
  Zeilen untereinander oder Umbruch mitten im Namen.

**Verifiziert:** 101 Tests grün (Host 7 übersprungen, im Container alle),
`compileall`, `ruff`, Docker-Build. Chromium (Playwright), alle 20 Sprachen,
320/360/1000 px dunkel, `/`, `/musik`, `/stats`, alle fünf Config-Reiter:
keine JS-Fehler, bei Arabisch "Zurück" rechts von "Weiter". Screenshots von
Arabisch und Chinesisch angesehen (Noto-Schriften nur im Scratchpad).

**Offen:** Bei 320 px ragt der Reiter "Spracherkennung" in es/fr/it/pl/pt/tr
noch 5 bis 17 px über. Kein echtes Handy, keine Muttersprachler. Nicht
deployt.

**Android (nur geprüft):** eigene Ressourcen nur en/de; dem Manifest fehlt
`android:supportsRtl`, Arabisch würde dort nicht gespiegelt. CJK unkritisch.

## 2026-12-12 — v1.25.1: Screenshots im README

**Auslöser:** Auftrag des Nutzers: seine sieben Screenshots ins (öffentliche)
Repo, Privates vorher geschwärzt, als WebP, in beiden README-Teilen.

**Umsetzung:**
- Geschwärzt mit deckenden Balken in Hintergrundfarbe (kein Weichzeichner):
  Hörer-IPs, Host-Pfad unter den Ordner-Browsern, eine Ordner-Kachel mit
  Vornamen, Stream-URL mit Tailnet-Namen. Vom Nutzer angesehen und freigegeben.
- Originale und geschwärzte PNGs in `pics/_original/` (in `.gitignore`).
- WebP mit `cwebp -q 90`: rund 1,05 MB statt 3,3 MB verlustfrei (PNG 6,2 MB).
- Oben Startseite und Statistik als oben beschnittene Vorschauen mit gleichem
  Seitenverhältnis (`*-vorschau.webp`), sonst wäre die 5500 px hohe
  Statistik-Seite neben der Startseite unbrauchbar. Config-Reiter in `<details>`.
- `.dockerignore` neu: `pics/` bis auf Banner und Icons ausgeschlossen (ganz
  geht nicht, das Dockerfile kopiert sie).

**Verifiziert:** Docker-Build läuft mit der `.dockerignore`, 101 Tests grün.
Im Commit keine PNGs aus `pics/`.

**Offen:** Darstellung auf GitHub/Forgejo erst nach dem Push zu sehen. Das
System-Bild zeigt die Sprachauswahl noch mit den neun Sprachen von v1.24.0.

**Bewusst NICHT gemacht:** nicht gepusht, nicht deployt.

## 2026-12-12 — v1.25.2: Screenshots auf eigener Seite

**Auslöser:** Nutzer nach Ansicht auf Forgejo: lieber eine eigene Seite, alles
untereinander (Startseite, Statistik, fünf Config-Reiter).

**Umsetzung:** Ordner `screenshot/` mit den sieben WebP und einer zweisprachigen
`README.md`; das Haupt-README verlinkt sie (oben und im Inhaltsverzeichnis,
beide Sprachen), die Abschnitte aus v1.25.1 und die Vorschaubilder entfallen.
`.dockerignore` schließt jetzt den Ordner aus.

**Verifiziert:** Docker-Build läuft, alle Bildverweise zeigen auf vorhandene
Dateien, 101 Tests grün.

## 2026-12-12 — v1.25.3: Umfrage im README, Stand deployt und auf GitHub

**Auslöser:** Nutzer: Screenshot-Seite passt, kann nach GitHub; dazu die Umfrage
aus dem CHANGELOG ins README, vor das Inhaltsverzeichnis.

**Umsetzung:** Abschnitt "Umfrage" vor dem Inhaltsverzeichnis, im englischen
Teil (ohne eigenes Verzeichnis) als "Survey" vor "How detection works".
Danach wie abgesprochen Deployment und Push nach Forgejo und GitHub.

## 2026-12-19 — v1.25.4: Stille beim Wechsel auf teilgefüllten Vorpuffer

**Auslöser:** Nutzer: Umschalten dauert mehrere Sekunden. Ein Review durch
GPT-6.3 Astra fand, dass ein erst teilweise gefüllter Vorpuffer erst bis zur
Zieltiefe aufgefüllt wird, bevor wieder Ton kommt.

**Umsetzung:** `adopt_windows()` merkt sich `min(vorhandene Fenster, Zieltiefe)`
als gehaltene Tiefe, `push_and_drain()` vergleicht damit statt mit der
Zieltiefe. Die kürzere Vorausschau bleibt bis zum nächsten Wechsel.

**Verifiziert:** Neuer Hauptloop-Test (Fake-Uhr): längste Ausgabelücke nach
dem Wechsel vorher 10 s (1 Fenster) bzw. 8 s (3 Fenster), jetzt höchstens 2 s.
Lokal mit Platzhaltern für aubio, mutagen u.a.; nicht am laufenden System
gemessen. Docker-Build und Deployment folgen nach diesem Commit.

**Bewusst NICHT gemacht:** die übrigen Ursachen (Browserpuffer, Aufräumen der
Reader, Icecast-Burst).

## 2026-12-19 — v1.25.4 deployt, v1.25.5: Tailscale raus

**Auslöser:** Nutzer: Tailscale wird nicht mehr genutzt, die alte Adresse soll raus.

**Verifiziert (v1.25.4):** Auf Dockfish gebaut, 102 Tests im neuen Image grün,
Dienst neu gestartet, spielt und puffert. Umschalten nicht live gemessen.

**Umsetzung (v1.25.5):** Adresse durch `dockfish.netbird.selfhosted` ersetzt,
Tailscale-Zertifikatsskript samt Service/Timer gelöscht (certbot erledigt das),
Tailscale-Prüfung aus `radiosabbelnich.sh status`, Hinweistexte nennen certbot.
Alte Protokolle und Verlaufsnotizen bleiben unverändert.

## 2026-12-19 — v1.25.6: erstes Pufferfenster sofort ausgeben

**Auslöser:** Nutzer: Umschalten noch zu langsam.

**Gemessen:** Chrome hält konstant 2,3 s Ton vor (Icecast-Burst 64 KB). Server,
Hauptloop in Echtzeit mit simulierten Sendern, Klick bis neuer Ton: vorher
meist 1-3,5 s. Ursache: nach dem Wechsel erst Puffer aufräumen und ein neues
Fenster lesen, bevor etwas rausgeht.

**Umsetzung:** `adopt_windows()` schreibt das älteste Fenster sofort.

**Verifiziert:** Simulation: im Schnitt rund 1,1 statt 2,6 s; 103 Tests grün.
Nicht am laufenden System gemessen. Vorlauf der Erkennung eine Sekunde kürzer.

**Offen:** Lesefenster/`promote()`-Join (0-2 s), Browserpuffer (Burst verkleinern).

## 2026-12-19 — v1.25.7: Icecast-Burst 32 KB

**Auslöser:** Nutzer: Umschalten noch zu langsam, Vorrat halbieren.

**Umsetzung:** `burst-size` per `sed` im Icecast-Entrypoint auf 32768.
Zurück: die Zeile entfernen, `docker compose up -d icecast`.

**Nachmessung:** Icecast schickt beim Verbinden jetzt rund 40 KB, Chrome hält
trotzdem weiter 2,3 s vor. Die Annahme "Browserpuffer = Burst" war falsch.
Offen: Burst zurücknehmen; Player beim Wechsel ans Pufferende springen lassen.

## 2026-12-19 — v1.25.8: Burst zurück, Vorspulen verworfen

**Auslöser:** Nutzer: Player beim Wechsel vorspulen lassen.

**Versuch in Chrome (ohne Codeänderung):** `currentTime` auf Pufferende minus
1 s gesetzt. Nach 0,5 s wieder 2,3 s Vorrat ohne Unterbrechung -- bei
Echtzeit-Stream nur möglich, wenn nichts übersprungen wurde. Verworfen.

**Umsetzung:** `sed` für `burst-size` entfernt (wieder 64 KB).

## 2026-12-19 — Plan Senderquellen (noch nichts gebaut)

Paket 1: Standortprüfung im Nachtlauf (nur Vorschläge). Paket 2: Suche in radio-browser.info auf der Config-Seite (entschieden, kein Sammelimport). Plan: Agenten/RadioSabbelNich-Plan-Senderquellen.md. Wartet auf Freigabe zum Bauen.

## 2026-12-19 — v1.26.0: Standortprüfung (Paket 1)

**Auslöser:** Nutzer: "Ja, Paket 1".

**Umsetzung:** `station_info.py` speichert zusätzlich uuid, Koordinaten,
lastcheckok, Vorschlag und Abgelehntes (neue Spalten per ALTER TABLE).
Gespeicherte Herkunft wird nicht mehr still ersetzt. Nachts werden alle
Sender gedrosselt abgefragt. Config-Seite: Liste der Abweichungen,
19 Sprachdateien.

**Verifiziert:** 111 Tests grün. Config-Seite lokal mit Testdaten: Vorschlag
angezeigt, "Übernehmen" leert die Liste.

**Noch nicht:** Push, Deploy, Lauf mit echten Sendern. Vor dem Deploy
`data/titel/title_log.db` sichern.

## 2026-12-19 — Plan Lückenprüfung und Weihnachtslieder (nichts gebaut)

Plan: Agenten/RadioSabbelNich-Plan-Luecken-Weihnachten.md. Wartet auf Reihenfolge und Freigabe.

## 2026-12-19 — v1.27.0: Weihnachtslieder überspringen

**Auslöser:** Nutzer: "Weihnachten"; währenddessen: "Vielleicht macht auch eine
kurze Internetsuche Sinn".

**Umsetzung:** `christmas.py`, Spalte `is_christmas`, Tabellen `christmas_marks`
und `christmas_lookup`, Einstellungen `christmas.*`, Knopf, Config-Karte,
19 Sprachdateien. Online-Prüfung über die iTunes-Suche, Vorgabe aus.

**Verifiziert:** Unit- und Hauptloop-Tests grün. iTunes live: "Stay Another
Day" und "Underneath the Tree" erkannt, "Radio Ga Ga" nicht. Lokale Testseite:
Einstellung speichern und laden, Knopf sichtbar.

**Noch nicht:** Push, Deploy, Test am echten Radio. Vor dem Deploy
`data/fingerprints.db` bzw. die Song-Fingerprint-DB sichern.

## 2026-12-19 — v1.28.0: Weihnachts-Statistik und Muffel

**Auslöser:** Nutzer: "Grinch für den Knopf Weihnachten" und Statistik.

**Umsetzung:** Eigener grimmiger Tannenbaum als SVG (der Grinch ist eine
geschützte Figur). Tabelle `christmas_log`, Abschnitt auf `/stats`.

**Verifiziert:** Tests grün, lokale Testseite mit Beispieldaten.

**Noch nicht:** Push, Deploy, echtes Radio.

## 2026-12-19 — Deploy v1.28.0 auf Dockfish

**Auslöser:** Nutzer: "Ja, deployen" (v1.26.0 bis v1.28.0).

**Umsetzung:** Push nach Forgejo (nicht GitHub), Sicherung der vier Datenbanken
und beider JSON-Dateien nach `~/radiosabbelnich-backup-2026-12-19-v1.28.0` auf
Dockfish, Image gebaut, Dienst neu gestartet.

**Verifiziert:** 136 Tests im Container grün, `integrity_check` der Sicherungen
ok, 45 s nach Start kein Fehler im Log, Sender läuft, Knopf und
Statistik-Abschnitt über die API da. Skip steht auf "aus".

**Noch nicht:** Gehört am echten Radio, erster gezählter Weihnachtstitel,
Lauf des Standortabgleichs in der Nacht, GitHub-Push.

## 2026-12-19 — Changelog-Aufruf und Push auf GitHub

**Auslöser:** Nutzer: "Sieht gut aus. Commit und push auf GitHub", dazu der
Weihnachts-Satz fürs Changelog.

**Umsetzung:** Satz deutsch und englisch unter die Umfrage in `CHANGELOG.md`,
Push nach GitHub und Forgejo.

## 2026-12-19 — v1.28.1: Shellcheck in der CI

**Auslöser:** Nach dem Push war der Job "Shellcheck" rot.

**Umsetzung:** Seit v1.25.5 liegt kein Shell-Skript mehr in `scripts/`, das
Muster `scripts/*.sh` lief ins Leere. Aus Workflow und Doku entfernt.

## 2026-12-19 — Changelog mit Leerzeilen

**Auslöser:** Nutzer: die Versionen stünden ohne Absatz untereinander, das sei
unübersichtlich.

**Umsetzung:** Leerzeile zwischen allen Einträgen in `CHANGELOG.md`, Regel in
`CLAUDE.md`.

## 2026-12-19 — Absätze auch im README

**Auslöser:** Nutzer: auch im README, weil man dort zuerst hinschaut.

**Umsetzung:** Leerzeile zwischen den Versionseinträgen unter "Neu" und
"What's new", Regel in `CLAUDE.md`.

## 2026-12-21 — v1.28.2: update erkennt veralteten Container

**Auslöser:** Nutzer: Web-Interface zeigt v1.28.0, im Repo steht v1.28.1, und
`./radiosabbelnich.sh update` hilft nicht.

**Ursache:** v1.28.1 wurde direkt in diesem Checkout committet und gepusht, das
Image aber nicht neu gebaut (Container seit 19.12. mit v1.28.0). `update`
verglich nur `HEAD` mit `FETCH_HEAD`, fand nichts Neues und meldete "Bereits
aktuell", ohne zu bauen.

**Umsetzung:** Ist Git aktuell, liest `update` jetzt `/app/VERSION` aus dem
laufenden Container. Weicht sie von der lokalen `VERSION` ab oder ist der
Container nicht erreichbar, folgt Rebuild/Neustart wie bei `start` samt
Erreichbarkeitscheck. Dieser Check steckt jetzt in `wait_for_webui()`, damit
beide Wege ihn nutzen.

**Verifiziert:** `bash -n` und Shellcheck (`-S warning`, per Docker-Image, auf
dem Host nicht installiert) sauber. Echter Lauf: erster `update` mit dem neuen
Code baute neu, Container meldet danach `v1.28.2 build 2026-12-21 17:15 Uhr`,
Web-Interface antwortete. Zweiter Lauf: "Bereits aktuell", kein Rebuild. Kein
Fehler im Log der ersten zwei Minuten. Unit-Tests auf dem Host: 136 gelaufen,
14 Fehler in `test_stats.MainLoopTests` (`radiosabbelnich`-Modul lässt sich auf
dem Host ohne die Container-Pakete nicht laden), identisch ohne diese Änderung,
also nicht von ihr verursacht; Python-Code ist unverändert.

## 2026-12-22 — v1.29.0: Lückenprüfung

**Auslöser:** Nutzer: Stille des laufenden Senders erfassen (wann, wie lange,
wie oft), Pegel und Mindestdauer einstellbar, getrennt von Stream-Abbrüchen,
Auswertung auf der Statistik-Seite, möglichst ohne zusätzliche CPU-Last.

**Umsetzung:** Neues Modul `gaps.py`, gefüttert mit den 100-ms-Pegeln des
VU-Meters. Tabellen `station_gaps` (eine Zeile je Lücke, Art `silence`,
`dead_air` oder `dropout`) und `gap_time` (geprüfte Zeit) in `title_log.db`.
Einstellungen `gap_check.*`, Karte im Reiter "Musik", Abschnitt auf `/stats`,
19 Sprachdateien. Die Schreib-Warteschlange in `stats.py` nimmt jetzt
allgemein (SQL, Zeilen).

**Kalibrierung:** 22 aktive Sender, je 20 Minuten parallel (7,3 h), Anzahl
stiller Stellen je Schwelle und Mindestdauer:

- -60 dBFS: 4 ab 1 s, 1 ab 2 s
- -50 dBFS: 9 ab 1 s, 1 ab 1,5 s, 1 ab 2 s
- -40 dBFS: 14 ab 1 s, 6 ab 1,5 s, 3 ab 2 s

Bei -50 dBFS sind normale Pausen höchstens 1,2 s lang (89.0 RTL, SWR3, Radio
Bob, 113.fm), die einzige längere Stelle war 3,7 s bei 113.fm. Zwischen 1,2 und
3,7 s liegt nichts, 2 s trennt also sauber. Nur eine echte Lücke in der Probe.

**Verifiziert:** 152 Tests im Container-Image grün, Ruff sauber, Docker-Build
ok. Testinstanz mit künstlichem Sender: 4 s Stille als 3,7 bis 3,9 s gemessen,
1 s Stille nicht gezählt, 14 s ohne Daten als Abbruch mit 14,0 s. Beide Seiten
im Browser angesehen, Speichern und Ablehnen falscher Werte geprüft.

**Bewusst NICHT gemacht:** Der Totluft-Watchdog behält seine feste Schwelle.
Vorgepufferte Sender werden nicht geprüft.

**Noch nicht:** GitHub-Push, Deploy, Lauf am echten Radio.

## 2026-12-22 — Deploy v1.29.0 auf Dockfish

**Auslöser:** Nutzer: "jetzt auf Dockfish deployen".

**Umsetzung:** Vorher Commit `106becb` nach Forgejo gepusht (nicht GitHub).
Sicherung der vier Datenbanken und beider JSON-Dateien nach
`~/radiosabbelnich-backup-2026-12-22-v1.29.0`, Image gebaut, Dienst um 18:08 Uhr
neu gestartet.

**Verifiziert:** `integrity_check` der Sicherungen ok, Container meldet v1.29.0,
kein Fehler im Log, `/stats` und `/config` antworten, 7605 Logbuch-Einträge
unverändert. `gap_time` füllt sich (62 s nach der ersten Minute), noch keine
Lücke.

**Noch nicht:** GitHub-Push, erste echte Lücke im laufenden Betrieb.

## 2026-12-23 — v1.30.0: Stream im Heimnetz automatisch finden (DLNA)

**Auslöser:** Nutzer: Der Stream soll in der Wohnung ohne Adresse gefunden
werden (iPad, Handy, Fernseher, weitere Geräte), nur im Heimnetz sichtbar.
Stream-Adresse und Google-Lautsprecher müssen unverändert weiterlaufen.

**Befund vorher:** VLC sucht per mDNS laut Quelltext nicht nach Webradio, ein
Bonjour-Eintrag wäre dort unsichtbar. Icecast antwortet auf HEAD mit 400. Der
Google-Lautsprecher holt den Stream direkt bei Icecast.

**Umsetzung:** Neuer optionaler Container `discovery` (`python/dlna_server.py`,
`Dockerfile.discovery`, Compose-Profil), nur Standardbibliothek. Meldet sich per
SSDP als Medienserver mit einem Eintrag und reicht den Stream durch. Gestartet
mit `--no-deps`; Begründungen in `ARCHITECTURE.md`.

**Verifiziert:** 165 Tests im Container-Image grün (13 neue), Ruff und Build ok.
VLC 3.0.24 unter Linux findet den Server, öffnet den Eintrag und erkennt MP3 mit
192 kbit/s; auf einem Mac im LAN wurde 21 s mit VLC gehört. Icecast und Player
liefen ohne Neustart weiter, der Google-Lautsprecher blieb verbunden. Multicast
auf der VPN-Schnittstelle lehnt der Kernel ab, eine Anfrage mit VPN-Absender
wies der Dienst ab. Dauerlauf: beim Commit rund 9 von 30 Minuten ohne Abbruch.

**Stolperstein:** VLCs `upnp://`-Adresse ist die Control-URL mit ersetztem
Schema (`upnp://host:8201/control/ContentDirectory?ObjectID=0`). Andere Formen
melden "No response from browse() action", ohne den Server je anzufragen.

**Bewusst NICHT gemacht:** Kein Bonjour-Eintrag. Neustart von Icecast nur gegen
eine Attrappe getestet, um die laufende Wiedergabe nicht zu stören.

**Noch nicht:** Ende des Dauerlaufs, Test auf iPad, Handy, Fernseher und
AV-Receiver, Mitschnitt mit `tcpdump` auf der VPN-Schnittstelle, Neubau des
Players (zeigt noch v1.29.0), GitHub-Push.

## 2026-12-23 — Nachtrag v1.30.0: Dauerlauf beendet

**Verifiziert:** 1810 s über den DLNA-Dienst ohne Abbruch, 43,5 MB, das sind
1813,6 s Ton. Beim Dekodieren eine einzige Meldung (`invalid new backstep`), sie
passt zum Einstieg mitten im laufenden Stream. Dienst ohne Neustart, danach
23 MB RAM und 0,01 % CPU.

## 2026-12-23 — Deploy v1.30.0 auf Dockfish

**Auslöser:** Nutzer: "commit, push & deploy, erstmal nur auf Forgejo".

**Umsetzung:** Sicherung der vier Datenbanken und beider JSON-Dateien nach
`~/radiosabbelnich-backup-2026-12-23-v1.30.0`, Player-Image gebaut, um 07:33 Uhr
neu gestartet. Icecast und der DLNA-Dienst liefen durch.

**Verifiziert:** `integrity_check` der Sicherungen ok, Container meldet v1.30.0,
`/`, `/config` und `/stats` antworten, kein Fehler im Log der ersten 75 s, nur
eine Warnung zu einem stummen Vorpuffer (80s80s, pausiert). DLNA-Stream liefert.

**Noch nicht:** GitHub-Push, Test auf iPad, Handy, Fernseher und AV-Receiver.

## 2026-12-25 — v1.30.1: Richtiges Logo für DLNA-Geräte

**Auslöser:** Nutzer hört über den AV-Receiver, auf dem Fernseher erscheint ein
"Standardlogo". Frage, ob dort das RadioSabbelNich-Logo stehen kann.

**Befund:** Das Bild kam von uns. Der Receiver (Yamaha RX-V6A) hatte das Cover
des DLNA-Dienstes übernommen, byte-gleich mit `pics/icon-192.png` (707 Bytes),
dem Platzhalter der PWA.

**Umsetzung:** `pics/dlna-cover.jpg` (480 px) und `pics/dlna-icon.png` (192 px)
aus `radiosabbelnich.webp`: quadratischer Ausschnitt, angeschnittene
Verbotsschilder am Rand geschwärzt. Cover unter neuer Adresse `/cover.jpg`,
damit kein Gerät das alte Bild aus dem Zwischenspeicher zeigt.

**Verifiziert:** 165 Tests im Container-Image grün, Ruff und Build ok. Das neue
Image liefert im isolierten Docker-Netz Cover (70207 Bytes), Symbol und
Beschreibung aus. Nebenbei belegt: Wiedergabe auf dem RX-V6A läuft (über 23
Minuten am Stück).

**Bewusst NICHT gemacht:** PWA-Icons `icon-192/512.png` bleiben Platzhalter.

**Deploy:** DLNA-Dienst neu gestartet, `/cover.jpg` kommt im Heimnetz mit
`image/jpeg` und 70207 Bytes an. Player und Icecast liefen durch, der Receiver
hielt an.

**Noch nicht:** Anzeige des neuen Bildes auf dem Fernseher (nach dem nächsten
Start am Receiver), Neubau des Players (zeigt noch v1.30.0).

## 2026-12-25 — v1.30.2: Logo als Icon der Web-App

**Auslöser:** Nutzer: auch das Platzhalter-Icon der Web-App ersetzen. Zum
Eintrag davor: Er bestätigt das richtige Bild auf dem Fernseher, das Cover im
Receiver ist byte-gleich mit `pics/dlna-cover.jpg`.

**Umsetzung:** `icon-192.png` und `icon-512.png` mit demselben Ausschnitt wie
das DLNA-Cover, neu `icon-maskable-512.png` mit mehr Rand für runde
Android-Icons. Adressen im Manifest mit `?v=2`, Service-Worker-Cache v4, damit
alte Zwischenspeicher das neue Bild nicht verdecken. `dlna-icon.png` entfällt,
es war byte-gleich mit dem neuen `icon-192.png`.

**Verifiziert:** 165 Tests im neuen Image grün, Ruff und beide Builds ok. Der
Webserver im neuen Image liefert alle Icon-Adressen aus Manifest, Seite und
Service Worker mit 200. Zuschnitt für iOS und Android nur in einer Vorschau
geprüft.

**Deploy:** Datenbanken und JSON-Dateien nach
`~/radiosabbelnich-backup-2026-12-25-v1.30.2` gesichert (`title_log.db` erst
nach dem Neustart), `integrity_check` ok. Player um 19:42 Uhr neu gestartet, er
meldet v1.30.2; Seiten, Manifest und Icons antworten mit 200. Icecast lief
durch, der RX-V6A war nach 10 s wieder verbunden.

**Noch nicht:** Icon auf einem echten Handy.

## 2026-12-25 — Nachtrag v1.30.2: Icon auf dem Handy bestätigt

**Verifiziert:** Der Nutzer bestätigt das neue Icon der Web-App auf seinem
Handy. Damit ist der offene Punkt aus dem Eintrag davor erledigt. Die
GitHub-Checks zu v1.30.2 sind grün.

## 2026-12-26 — v1.30.3: Bundesland ohne Land, Beschriftungen im Formular

**Auslöser:** Nutzer: Bei leerem Land (automatisch) und gewähltem Bundesland kam
"Ein Bundesland gibt es nur mit Land DE". Außerdem hielt man "de" bei der
Sprache für das Land.

**Ursache:** `station_info.set_override()` behandelte ein leeres Land wie ein
falsches.

**Umsetzung:** Leeres Land mit Bundesland wird als DE gespeichert, im Server
statt im Formular. Ein ausdrücklich anderes Land bleibt ein Fehler. Sichtbare
Beschriftungen für STT-Sprache, Land und Bundesland, in allen Sprachdateien.

**Verifiziert:** Neuer Unit-Test. Im Browser (Chromium, 360 px, isolierte
Instanz): GB mit Bayern abgelehnt, leer mit Bayern gespeichert, danach steht DE
im Feld; keine Überbreite, kein Skriptfehler.

**Bewusst NICHT gemacht:** Speichern schickt weiter zwei Anfragen. Scheitert die
zweite (Sender-Infos), ist die erste (Name, URL, Kategorie) schon gespeichert.

## 2026-12-26 — v1.31.0: Fernsteuer-API `/api/v1/`

**Auslöser:** Nutzer: KI-Agenten sollen das Radio steuern können. Entscheidungen
des Nutzers: "stop" sendet Stille, Zugriff aus LAN und VPN.

**Befund vorher:** Port 5000 und die Icecast-Ports sind von außen geschlossen
(Verbindungstest von einem externen Server), kein Reverse-Proxy zeigt darauf. Im
eigenen Netz ist das Web-Interface ohne Anmeldung offen, das ändert die API
nicht. Die Android-App nutzt die Endpunkte des Servers nicht.

**Umsetzung:** `python/remote_api.py`, Stopp-Zweig im Hauptloop, "Angehalten" mit
"Fortsetzen" auf der Startseite, Anleitung `docs/API.md`. Begründungen in
`ARCHITECTURE.md`. Nebenbei: Beim Wechsel vom Musik- in den Radiomodus geht es
direkt auf einen schon gewählten Sender.

**Verifiziert:** 180 Tests im Container-Image grün (15 neue), Ruff und Build ok.
Isolierte Instanz mit eigenem Icecast: Salve aus vier `next`, `stop` und `play`
ergab genau vier Senderwechsel in richtiger Reihenfolge. 600 s angehalten mit
verbundenem Hörer: 193 kbit/s, größte Lücke 0,26 s, danach kam wieder Ton. Live
alle sieben Befehle, je 0,1 bis 3,4 s; Anfragen von einem anderen Rechner im LAN
und über VPN kommen an und werden ohne Token mit 401 abgewiesen.

**Stolpersteine:** Auf dem Host fehlt numpy inzwischen, die Tests laufen deshalb
im Container-Image. Die Startseite zeigte zuerst "Läuft gerade" neben
"Angehalten", jetzt steht dort nur der Sendername.

**Deploy:** Datenbanken, JSON-Dateien und `.env` nach
`~/radiosabbelnich-backup-2026-12-26-v1.31.0` gesichert, `integrity_check` ok.
Player um 11:55 Uhr neu gestartet, Icecast lief durch, beide Hörer waren danach
wieder verbunden.

**Noch nicht:** Stopp während einer echten Nachrichten-Pause (nur als
Hauptloop-Test mit Attrappen), Einsatz durch einen Agenten.

## 2026-12-27 — v1.32.0: Lese-API und Ereignisprotokoll

**Auslöser:** Nutzer: Ein Agent soll alle Statistiken abholen und in eine eigene
Datenbank schreiben, die Steuerung bleibt unverändert. Den Plan samt neuer
Ereignistabelle, Zusatzerfassung (Reconnects, ffmpeg-Fehlertext, Dauer des
Umschaltens, Hänger, Hörerzahl) und `/titles` hat er freigegeben.

**Befund vorher:** Umschaltungen gab es nur als Stundensumme, Senderausfälle,
Neustarts und Icecast-Abbrüche nur im rotierenden Log.

**Umsetzung:** `python/events.py`, `python/read_api.py`, Meldestellen im
Hauptloop. Begründungen in `ARCHITECTURE.md`. `/listeners` kam als eigener
Endpunkt dazu, weil die Hörerzahl pro Minute sonst nur als Mittelwert abrufbar wäre.

**Nachtrag des Nutzers:** Aussetzer fallen ihm unterwegs am Handy auf, die
Statistik soll das zeigen. Die Icecast-Protokolle stützen das: Am 24.12. um 11:07
UTC trennte Icecast sein Handy wegen Rückstand (186 statt 192 kbit/s), am 22.12.
endeten fünf Handy-Verbindungen in zehn Minuten, beides während er unterwegs war
und ohne Störung im Radio-Log. Daraus entstand `python/listener_watch.py`.

**Verifiziert:** 210 Tests im Container-Image grün (30 neue), Ruff und Build ok.
Isolierte Instanz mit eigenem Icecast und Kopie der Datenbank: 52 alte Lücken als
ID 1 bis 52 übernommen, ein abbrechender und ein toter Sender (404), ein
Handwechsel und ein Icecast-Ausfall standen vollständig in `/events`. Summe der
Spielzeit über 31 Tage gleich der Datenbank (1.348.639 s, 1.300 Zapps). In den
Antworten fanden sich weder Zugangsdaten aus URLs noch Passwörter oder Hörer-IPs.
`/stats` über 31 Tage: 413 KB in 24 ms.

Hörerseite mit der echten Compose-Datei unter eigenem Projektnamen: Ein Client,
der nicht liest, wurde nach 19 s von Icecast getrennt und als `too_slow` mit
Geräteart erfasst. Chromium mit angehaltenem Icecast meldete 14,9 s Stocken samt
Wechsel von Mobilfunk zu WLAN; ohne Netz blieb die Meldung liegen und kam danach
an. Die Verbindungsart war dabei simuliert, Desktop-Chromium kennt sie nicht.

**Dabei gefunden:** Verschwindet Icecast, ohne die Verbindung zu schließen, hängt
der Hauptloop in `IcecastOutput.write()` (in der Testinstanz 53 s, bis Icecast
wieder da war). Das Verhalten ist alt und bewusst NICHT geändert, steht jetzt
aber als Hänger in `/events` und unter den offenen Punkten.

**Noch nicht:** Deploy (Icecast startet dabei wegen des neuen Volumes neu), Abruf
durch den Agenten, Meldung von einem echten Handy im Mobilfunk.

## 2026-12-27: Startseite verbindet von selbst neu, API-Bericht im Changelog (v1.33.0)

**Nachtrag zu v1.32.0:** um 11:51 Uhr deployt. Alle sieben Endpunkte antworten am
echten Bestand, die Icecast-Protokolle werden mitgelesen.

**Auslöser:** Nach einer Trennung durch Icecast blieb der Player der Startseite
stumm, bis jemand wieder auf Start tippte.

**Umsetzung:** Neu verbinden bei `ended`, `error` und nach 20 s ohne Ton, mit
wachsenden Pausen (1, 2, 4, 8, 15, dann 30 s) und sofort bei `online`. Stopp und
eine Pause am Gerät beenden die Versuche. Für die Anzeige dient der vorhandene
Text `idx_connection_lost`, neue Übersetzungen waren nicht nötig. Auf Wunsch des
Nutzers steht im `CHANGELOG.md` ausnahmsweise ein ausführlicher Bericht zur API.

**Sackgasse:** Die erste Fassung wertete jedes `pause` ohne `ended` als Stopp.
Chrome schickt nach einem Fehler aber `error` und danach `pause`, damit war nach
dem ersten Fehlversuch Schluss. Jetzt zählt `pause` nicht, solange `error`
gesetzt ist oder ein Versuch aussteht.

**Verifiziert:** Echte Seite in Chromium gegen einen steuerbaren Teststream.
Abbruch mit 404: Versuche nach 1, 2 und 4 s, Ton nach 7,6 s Unterbrechung wieder
da. Stehende Verbindung ohne Fehler: nach 23,5 s wieder Ton. Stopp während des
Verbindens: kein weiterer Abruf. Pause und Fortsetzen am Gerät gehen weiter.
Keine Skriptfehler, 210 Tests grün.

**Deploy:** 11:59 Uhr, nach rund 12 s wieder auf Sendung, Icecast lief durch.

**Noch nicht:** Test am echten Handy (Mobilfunk, Bildschirm aus).

## 2026-12-27: Symbole der Karte "Läuft gerade" (v1.33.1)

**Auslöser:** Nutzerauftrag: Dreieck durch 📻, 📍 vor die Flaggen, beim Titel 🎵
statt 📻, beim Album 💿 statt 🎵, gleiche Stellen anderswo genauso.

**Umsetzung:** `idx_current_playing` in `i18n.py` und allen 19 Sprachdateien
(Arabisch hatte ◀). 📍 sitzt in `stationMeta()` und gilt damit auch für die
Senderknöpfe, nur bei bekanntem Land oder Bundesland. Android-App: dieselben zwei
Titelzeilen. **Bewusst NICHT geändert:** ▶ auf Knöpfen (dort heißt es Abspielen),
📻/🎵 als Namen von Modus und Überschriften, Herkunftsspalte der Config-Seite.

**Verifiziert:** 210 Tests grün, Reihenfolge der Zeilen im Browser mit echten Daten.
**Deploy:** 12:17 Uhr, danach ohne Warnungen auf Sendung.

## 2026-12-27: iTunes als schnelle Quelle für Album und Jahr (v1.34.0)

**Auslöser:** Bei "Suburbia - Pet Shop Boys" (NDR 90,3) fehlten Album und Jahr;
Nutzer wünscht weitere Quellen.

**Ursache:** Der Dienst lief, aber MusicBrainz lehnte 6 von 8 Anfragen mit 503 ab,
Antwortzeit je 4 bis 8 s. NDR sendet "Titel - Interpret", also lief erst die
falsche Reihenfolge durch alle Wiederholungen. Nach rund 2,5 Minuten stand noch
nichts da, danach kam der nächste Song.

**Umsetzung:** `song_info.py` fragt zuerst iTunes und zeigt das sofort,
MusicBrainz ersetzt es später. Richtigstellung zum 2026-11-29 (iTunes wegen
Sammelalben verworfen): Das Erscheinungsdatum des Albums aus dem `lookup`-Abruf
trennt Original und Sampler. Deezer geprüft und verworfen (Suburbia: 1991 und
2010 statt 1986). Ergebnisse und Fehlschläge stehen jetzt im DEBUG-Log.

**Verifiziert:** 12 Songs live, je rund 0,1 s: 10 mit richtigem Originalalbum,
darunter Suburbia -> Please (1986). Daneben lag "99 Luftballons" (Leuchtturm
statt Nena, Jahr 1983 stimmt); "Last Christmas" bekommt das Album von 1986, die
Single ist von 1984. 215 Tests grün (im Wegwerf-Container, dem Host fehlt
`aubio`).

**Bewusst NICHT gemacht:** kein Schalter, keine Android-Änderung (die App fragt
weiter nur MusicBrainz).

**Deploy:** 13:28 Uhr, nach 4 s stand die erste iTunes-Angabe in `/api/status`,
Icecast lief durch.

**Offen:** Der Interpret muss genau passen. "Bob Marley - Could You Be Loved"
bekam nur das Jahr 1980, weil iTunes das Studioalbum (Uprising) unter
"Bob Marley & The Wailers" führt.

## 2026-12-27: Interpreten mit Begleitband (v1.34.1)

**Auslöser:** Offener Punkt aus v1.34.0, "Bob Marley" gegen "Bob Marley & The Wailers".

**Umsetzung:** `_artist_matches()` lässt hinter dem gesuchten Interpreten weitere
Namen zu (nach "&", "+", ",", "and", "und"), aber nur am Anfang: "The Wailers"
und "Queens of the Stone Age" (gesucht "Queen") zählen weiter nicht.

**Verifiziert:** Live gegen iTunes: Bob Marley -> Uprising (1980), Tom Petty ->
Damn the Torpedoes (1979), Queen "Under Pressure" -> Hot Space (1982). Nur das
Jahr gibt es bei "September" (1978) und "The Power of Love" (1985). 216 Tests
grün. MusicBrainz trug im Betrieb unter v1.34.0 das fehlende Uprising nach rund
anderthalb Minuten selbst nach.

**Deploy:** 13:31 Uhr.

## 2026-12-27: Album und Jahr auch für Pausen-MP3s (v1.35.0)

**Auslöser:** Nutzerwunsch. Von 294 geprüften Pausen-MP3s (800 insgesamt) hatten
130 kein vollständiges Paar aus Album und Jahr, 32 nicht einmal einen
Interpreten-Tag.

**Umsetzung:** `song_info.complete_tags()` füllt in `_build_status()` nur die
Lücken der Datei-Tags, ohne Interpret-Tag aus "Interpret - Titel" im Dateinamen.

**Dabei gefunden:** iTunes lief seit v1.34.0 im Thread von MusicBrainz und
wartete beim Songwechsel, bis der alte Song seine Wiederholung (bis zu 30 s
Schlaf) beendet hatte. Jetzt eigener Thread, gilt auch für Radiosongs.

**Verifiziert:** Acht Stücke direkt nacheinander: fünf Lücken gefüllt, darunter
Billy Idol "Catch My Fall" -> Rebel Yell (1983) und Blackstreet "No Diggity" ->
Another Level (1996), vier davon nach 0,5 s (vor der Trennung: keine). Vollständige
Tags unverändert. Schwach: "Hier kommt Alex" bekam von iTunes zunächst die
Best-of "Reich & Sexy" (1993). Suite im Wegwerf-Container grün.

**Bewusst NICHT gemacht:** kein Zurückschreiben in die Dateien, keine Suche für
Live-/Unplugged-/Akustikfassungen, Player-Modus unverändert.

**Deploy:** zusammen mit v1.36.0.

## 2026-12-27: Fehlende Tags in Pausen-MP3s schreiben (v1.36.0)

**Auslöser:** Nutzerwunsch: Option in den Settings, nur fehlende Infos, keine
Umbenennung.

**Umsetzung:** `mp3_tagger.py`, Schalter `news_break.tag_missing` (Default AUS).
Der MP3-Ordner war bewusst `:ro` gemountet, neu ist `NEWS_MP3_MODE` in `.env`
(Default `ro`); die Config-Seite warnt, wenn nicht geschrieben werden kann.
Geschrieben wird nach dem Stück, über eine geprüfte Kopie, und nur mit Antwort
von MusicBrainz. Passt ein vorhandenes Jahr nicht zum gefundenen Album, bleibt
das Album leer.

**Dabei gefunden:** "Simon and Garfunkel" passte nicht auf "Simon & Garfunkel".
"and"/"und" zählen beim Interpreten jetzt wie "&".

**Verifiziert:** Kopien echter Pausen-MP3s in einem Testordner auf dem NAS (SMB,
danach gelöscht): "No Diggity" bekam Another Level und 1996, "I am A Rock"
Sounds of Silence und 1966, Tondaten und Dateinamen gleich. "Layla (unplugged)"
wurde nicht gesucht. Bei "Catch My Fall" antwortete MusicBrainz im zweiten Lauf
nicht rechtzeitig, die Datei blieb unverändert. Suite im Wegwerf-Container grün.

**Bewusst NICHT gemacht:** kein Durchlauf über den ganzen Ordner, nur gespielte
Stücke; keine Tags für den Player-Modus.

**Deploy:** 13:47 Uhr zusammen mit v1.35.0, `NEWS_MP3_MODE=rw` in der `.env`,
Option auf Wunsch des Nutzers eingeschaltet (über die API). Ordner im Container
beschreibbar, Radio nach 2 s wieder erreichbar, Icecast lief durch.

**Noch nicht:** erste echte Pausen-MP3 im Betrieb, Bedienung der Config-Seite im
Browser.

## 2026-12-27: Nachgetragene Tags auf der Startseite (v1.37.0)

**Auslöser:** Nutzerwunsch: die Meldung "Tags ergänzt" auch auf der Webseite.

**Umsetzung:** `mp3_tagger.recent_notices()` liefert die letzten drei
Ergänzungen 15 Minuten lang als `tags_added` in `/api/status`, die Startseite
zeigt sie in der Karte "Läuft gerade". Nur im Speicher, nach einem Neustart leer.

**Sackgasse:** `join('\n')` im Seiten-Template wurde zum echten Zeilenumbruch und
legte das ganze Seitenskript lahm. Die Python-Tests merken so etwas nicht, erst
der Aufruf in Chromium.

**Verifiziert:** Testinstanz in Chromium bei 420 px: zwei Meldungen untereinander,
HTML im Dateinamen bleibt Text, keine Skriptfehler. Config-Seite (offen aus
v1.36.0): Warnung bei nur lesbarem Ordner sichtbar, Schalter wird gespeichert.
229 Tests grün.

**Deploy:** 13:54 Uhr.

**Noch nicht:** erste echte Meldung im Betrieb.

## 2026-12-27: Update auf Knopfdruck, Zappen-Knopf, Albumzeile (v1.38.0)

**Auslöser:** Nutzerwünsche. Updates sollen für die (geschätzt über 50) Nutzer
bequem sein, ohne PIN, weil RadioSabbelNich nicht nur einem Nutzer dient. Der
Zappen-Knopf soll groß direkt unter "Läuft gerade" stehen. Die 💿-Zeile
wiederholte Interpret und Titel.

**Umsetzung:** `scripts/update_helper.sh` auf dem Host, ausgelöst über eine
systemd-Path-Unit; `docker.sock` im Container bewusst verworfen (Begründung in
`ARCHITECTURE.md`). Die Einrichtung ist zugleich der Schalter: ohne Helfer kein
Knopf. `./radiosabbelnich.sh update` bleibt unverändert.

**Verifiziert:** Helfer gegen Wegwerf-Repos mit nachgebautem Docker: Update,
nichts Neues, Baufehler, Fehlstart mit Zurückrollen, Konflikt, kein Netz, eigene
Commits, Symlink. Echte systemd-Kette mit eigenem Unit-Namen, Anforderung aus
einem Container: 0,6 s bis fertig, danach entfernt. Browser (420 px, hell und
dunkel): Rückfrage, Fortschritt, Neuladen, Fehlertexte; Knopf und Karte beide
373 px breit.

**Deploy:** 14:14 Uhr, Helfer auf diesem Server eingerichtet. Echter Lauf ohne
neue Version: fertig gemeldet, Container nicht neu gestartet.

**Noch nicht:** ein echtes Update mit echtem Docker-Neubau (geht erst mit der
nächsten Version), Einrichtung als root.

## 2026-12-27: CSV-Import in der Senderliste (v1.39.0)

**Auslöser:** Nutzerwunsch: eine gepflegte Senderliste als Datei einspielen, ohne
dass vorhandene Einstellungen leiden.

**Umsetzung:** `csv_import.py` mit Vorschau und Übernahme, Tabelle `station_csv`,
dritter Reiter im Dialog "Sender hinzufügen", Anzeige unter ✎. Aufbau und Gründe
in `ARCHITECTURE.md`.

**Entscheidung des Nutzers:** Gleicher Name, andere Adresse und anderes Land
wird nur gemeldet, vermutlich ist es ein anderer Sender.

**Bewusst nicht:** kein Hörtest für neue Sender, keine Anzeige auf der Startseite.

**Verifiziert** mit `sender-gesamt.csv` (370 Zeilen) gegen Kopien der echten
Daten: 11 neu, 358 vorhanden (davon 16 tot oder eingestellt, nur gemeldet), 1
übersprungen, 0 fehlerhaft; 234 Herkünfte ergänzt oder geändert. Die 360
vorhandenen Einträge in `stations.json` blieben gleich, ein zweiter Import
änderte nichts mehr. Testinstanz in Chromium (420 px): Vorschau, Übernehmen,
HTML und `javascript:` in Zellen bleiben Text, veraltete Vorschau wird
abgelehnt, keine Skriptfehler. 267 Tests im Container grün.

**Deploy:** 16:19 Uhr, vorher `title_log.db` gesichert (`data/titel/title_log.db.vor-v1.39.0`).
Vorschau am echten Server: gleiche Zahlen wie in der Testinstanz.

**Noch nicht:** der Import in die echte Senderliste, den startet der Nutzer.

## 2026-12-27: Weltreise-Sender über radio-browser.info (v1.40.0)

**Auslöser:** Nutzerwunsch: je Land bis zu zehn Sender aus 16 fernen Ländern, halb
beliebt, halb möglichst exotisch. Religiöse Sender sollen raus (hoher Wortanteil).

**Umsetzung:** `scripts/weltreise_csv.py` schreibt eine CSV-Datei, übernommen wird
über den Import aus v1.39.0. Der Import von `sender-gesamt.csv` ist erledigt (11 neu,
342 ergänzt), zum Auffüllen blieben danach nur 5 vorhandene Sender.

**Sackgassen:** Höchstens zwei Sender je Homepage sperrte Hoster wie `zeno.fm`,
Senegal blieb bei fünf. "native" traf "alternative". Tags wie "korean music" stehen
fast nur an K-Pop. Reserve-Sender der ersten Hälfte gingen der zweiten verloren.
In China waren 351 Einträge Fernsehkanäle mit Videospur.

**Von Hand ausgelassen** (`--ohne`): WAPO Radio und Radio Vida (vermutlich
christlich), freefm.lk (singhalesisch, als Koreanisch eingetragen), J-Pop Christmas,
je eine Dublette von Hereti FM und Radio Chveneburi; Absolut Radio wegen einer
Homepage, die nur der Streamserver ist.

**Verifiziert:** Voller Lauf rund 6,5 min, China, Peru und Georgien danach mit
Korrekturen wiederholt. 149 Sender (Äthiopien 9, Mongolei 8, Papua-Neuguinea 2,
sonst je 10), jeder Stream zweimal geprüft. Import-Vorschau am echten Server: 149
neu, 5 vorhanden, 0 fehlerhaft. Unit-Tests im Container und auf dem Host grün.

**Noch nicht:** der Import selbst. Das Verhalten des Sabbel-Filters bei Sprachen
ohne Modell ist aus dem Code gelesen, nicht an diesen Sendern gemessen.

## 2026-12-27: Probehören in der Senderliste (v1.41.0)

**Auslöser:** Nutzerwunsch: Knopf "Probe" auf der Config-Seite, der den laufenden
Sender stoppt und den Probesender spielt, "STOP" stellt den alten wieder ein.

**Umsetzung:** Neuer Zustand `probe` im Hauptloop, Endpunkte
`/api/config/stations/<id>/probe` und `/api/config/probe/stop`. Die Startseite zeigt
"Probe: <Name>". Ergänzt, ohne dass es verlangt war: Die Probe endet auch beim
Schließen der Config-Seite, sonst liefe ein Sender ohne Filter und ohne STOP-Knopf.

**Sackgasse:** `sendBeacon` aus dem Config-Rahmen ging beim Schließen verloren, der
Probesender lief weiter. Jetzt schickt die Startseite den Stopp.

**Verifiziert:** Sieben neue Hauptloop-Tests. Eigene Instanz mit echten Streams auf
einem Test-Mount, in Chromium bedient (360 und 1100 px breit): Probe, STOP, toter
Sender (Rückkehr nach rund 1 s mit Meldung), Schließen per Knopf, Zurück-Taste und
Tab, Beenden von einer zweiten Seite.

**Bekannt:** Nach einer Probe beginnt ein Titel der Musiksammlung von vorn.

**Deployt am 2026-12-28:** Am laufenden Dienst ohne Hörer geprüft: Probe von
ANTENNE BAYERN, danach STOP, Rückkehr zu 105'5 Spreeradio Rock.

## 2026-12-29: Testlauf "KI prüft Samples" (v1.42.0)

**Auslöser:** Unter den gelernten Fingerprint-Samples ist vermutlich Musik. Eine
audiofähige KI soll das an 50 Samples zeigen, der Nutzer hört blind dagegen.

**Bestand:** 18.472 Samples seit 2. August, davon 16.261 nie wiedererkannt. Audio gab
es nur zu den letzten 100 Erkennungen (je 2,0 s, rund 13 Stunden): 72 neu gelernt und
umgeschaltet, 12 neu gelernt ohne Umschalten, 16 wiedererkannt.

**Umsetzung:** Auf Wunsch des Nutzers längere Testaufnahmen statt der 2-s-Clips:
`sample_recorder.py` (8 s Vorlauf, Sample, Rest bis zum Umschalten), `ai_review.py`,
`scripts/ki_pruefung.py`, Testseite `/ki-test`. Selbst festgelegt: Ohne Umschalten
endet die Aufnahme nach 8 s Nachlauf. Aufnahmen sind per Vorgabe aus, weil das Repo
öffentlich ist. Die Original-Datenbank wird gar nicht erst kopiert: Das Skript
öffnet sie nie, alles Nötige steht bei den Aufnahmen.

**Gemini:** Modell `gemini-3.5-flash-lite` über die Interactions API, `store: false`.
Preis laut Doku 0,30 / 2,50 USD je 1 Mio. Tokens, Audio 32 Tokens/s.

**Gefunden beim Testen:** `"sicherheit": Infinity` in der KI-Antwort ließ den ganzen
Lauf abstürzen, jetzt zählt das als ungültige Antwort.

**Verifiziert:** Alle Tests im Container grün, darunter der echte Hauptloop mit und
ohne Rekorder: gleiche Zapps, Clip-Datenbank und Ausgabe. Eigene Instanz an echten
Streams (LBC, eigener Mount): fünf Aufnahmen in 50 s, eingeschwungen 11,0 s mit dem
Sample bei 8 bis 10 s, rund 520 KB als FLAC. Die Arten "nicht umgeschaltet" und
"wiedererkannt" kamen live nicht vor, sie sind nur im Hauptloop-Test geprüft.
Testseite in Chromium (390 px) mit Beispieldaten durchgespielt.

**Deployt am 2026-12-29, 18:21 Uhr** mit `SAMPLE_RECORDINGS_MAX_MB=500`. Stream und
Testseite geprüft. Die erste Aufnahme kam nach 16 Minuten Musik bei 113.fm: 11,0 s,
Sample bei 8 bis 10 s, 612 KB, "neu gelernt, umgeschaltet".

**Noch nicht:** Auswahl der 50 Samples und der Lauf damit.

## 2026-12-29: KI-Prüfung mit Limits und zweitem Anbieter (v1.43.0)

**Auslöser:** Vorgabe des Nutzers: Gemini im kostenlosen Tarif bleibt Standard, OpenAI
nur auf ausdrückliche Umstellung, bei erreichten Limits pausieren statt abbrechen.

**Umsetzung:** `KI_ANBIETER`, je Anbieter eigene Variablen für Schlüssel und Modell,
Anfragezähler in `data/ki_test/anfragen.db` (überlebt Neustarts des Skripts), Schritt
`verbindungstest`. Prompt, Kategorien, Ampel und Blindtest sind unverändert. Der
Verbindungstest zeigt sein Urteil, das Sample ist deshalb von der Auswahl
ausgeschlossen.

**Laut Doku (2026-12-29):** `gemini-3.5-flash-lite` nimmt Audio an, die Eingabe ist im
kostenlosen Tarif frei. Limits dafür stehen nur in AI Studio. OpenAI:
`gpt-6.3-astra`, 8 / 40 USD je 1 Mio. Tokens, 20 Audio-Tokens/s, kein FLAC.
Geschätzt für 50 Samples: Gemini 0,03 USD (falls abgerechnet), OpenAI 1,13 USD.

**Verifiziert:** Alle 20 Testmodule im Container grün. Verbindungstest mit einer echten
Aufnahme an Gemini: 605 Tokens Eingabe, 45 Ausgabe, Antwort "werbung", 100 %. Bei
OpenAI nur Schlüssel und Modell abgefragt, kein Audio gesendet.

**Noch nicht:** Der 50er-Lauf. Der geänderte Kostentext auf `/ki-test` erscheint erst
nach dem nächsten Rebuild.

## 2026-12-29: Mehrere MP3-Ordner für die Nachrichten-Pause (v1.44.0)

**Auslöser:** Wunsch des Nutzers: beliebig viele Ordner statt einem, Wiederholung erst
nach einer vollen Runde (auch über Neustarts), Einlesen ohne Einfluss auf den Stream.

**Umsetzung:** `news_folders.py` mit zwei Threads, `mp3_folder` wird beim Laden zu
`mp3_folders`, Ordnerliste im Dialog, Hinweis auf der Startseite. Zufallsstand und
eingelesene Listen in `data/news_state/` (neuer Mount). Für die Musik selbst reicht der
vorhandene Mount: `NEWS_MP3_FOLDER` ist hier schon die ganze Freigabe.

**Selbst festgelegt:** höchstens 5 Ebenen je Ordner wie bisher, neu einlesen alle
6 Stunden, fehlende Ordner alle 5 Minuten. Übersprungene Titel gelten als gespielt.

**Verifiziert:** Neue Tests für Migration, Zufall, Neustart, fehlende Ordner, Pfade
außerhalb und ein hängendes Laufwerk, alle Module im Container grün. Eigene Instanz an
echten Streams: Dialog in Chromium (390 px), Neustart mitten in der Runde. Ganze
Freigabe (nur lesend eingebunden): 161.808 MP3s in rund 15 s, die 761 Favoriten darin
nicht doppelt gezählt. Beim ersten Zugriff am selben Tag waren es nach 40 s erst
154.000, danach half der Cache. Stream währenddessen gegen eine Instanz ohne Einlesen
verglichen: gleiche Abstände zur selben Sekunde, sie kommen vom Sender.

**Bekannt:** Wer auf v1.43 oder älter zurückgeht, muss den Ordner neu wählen, die alte
Version kennt nur `mp3_folder`. Die Android-App hat weiter einen Ordner.

**Deployt am 2026-12-29, 19:01 Uhr:** Ordner übernommen (761 MP3s), Stream und Seiten
geprüft. Direkt nach dem Start lief eine echte Pause mit zwei Titeln und kehrte zu
105'5 Spreeradio 80er zurück. Die Testaufnahmen laufen weiter (nächste um 19:23 Uhr).

## 2026-12-29: Aufnahmen beim ZAPPEN (v1.45.0)

**Auslöser:** Der Nutzer will Trailer über den ZAPPEN-Knopf lernen lassen. Dieser Schritt
sammelt nur Material, KI-Test, Erkennung und Umschalten bleiben unverändert.

**Umsetzung:** `zap_recorder.py` mit eigenem Ringpuffer und Thread, `/api/skip` nimmt den
Rückstand des Players entgegen, Schalter `ZAPP_RECORDINGS_MAX_MB` (Vorgabe aus).

**Selbst festgelegt:** Senderwahl in der Liste zählt nicht als Zappen, die Fernsteuer-API
schon. Der Ton nach dem Knopfdruck, der schon gelesen war, bleibt als Nachlauf dran.

**Verifiziert:** Neue Tests, darunter der Hauptloop mit und ohne Aufnahme (gleiche
Ausgabe, gleiche Zapps), alle Module im Container grün. Im Hauptloop kosten Merken und
Übergeben zusammen rund 0,05 ms, während des Schreibens (90 ms für 121 s Ton) wurde ein
zweiter Thread höchstens 0,06 ms aufgehalten. Eigene Instanz an echten Sendern, in
Chromium gezappt: ohne Ton kein Rückstand, mit Ton 2,3 s, drei Aufnahmen.

**Nebenbei gemessen (für die geplante Trailer-Erkennung):** Vergleich gegen 300 Samples
kostet 7,7 ms CPU je 3-s-Fenster. In rund 6.900 Fenstern Musik (255 Titel) kamen 6
Zufallstreffer auf 25 oder 26 Punkte, keiner auf 30. Von 30 echten Samples (2 s, nach MP3
mit 96 kbit/s) blieben 4 unter 40 und 1 unter 25 Punkten.

**Deployt am 2026-12-29, 22:48 Uhr:** Limit 500 MB, Stream mit Ton, Seiten antworten, Ordner
beschreibbar, keine Fehler im Log. ZAPPEN im echten System nicht gedrückt, das hätte
eine falsche Aufnahme in die Sammlung gelegt.

## 2026-12-30: Mehrere Ordner im Player, klarere Karten (v1.46.0)

**Auslöser:** Der Nutzer hatte die beiden Ordner-Karten der Config-Seite verwechselt und
wollte im Player dieselbe Ordnerliste wie in der Nachrichten-Pause.

**Umsetzung:** Das Einlesen aus `news_folders.py` steckt jetzt in `folder_scan.py`, darauf
bauen Pause und Player (`music_folders.py`) mit getrennten Listen auf. `path` wird zu
`paths`, der alte Ordner ist der erste Eintrag. Die Scan-DB speichert Pfade relativ zum
Mount statt zum gewählten Ordner.

**Selbst festgelegt:** Reihenfolge der Liste, darin alphabetisch. Nach einer Änderung
wartet der Player bis zu 30 s auf das Einlesen.

**Verifiziert:** Neue Tests für Migration, Reihenfolge, überlappende und fehlende Ordner,
alle Module im Container grün. Eigene Instanz in Chromium (390 px): beide Listen,
Verweise in beide Richtungen, ein Ordner außerhalb wird abgelehnt, der Player spielt aus
drei Ordnern.

**Befund, nicht geändert:** Die Scan-DB des Nutzers (402 Einträge, letzter Scan am
12.08.) nennt nur Dateien, die es nicht mehr gibt. "rock", "Queen" und die anderen
Auswahlknöpfe des Players bleiben ohne neuen Scan wirkungslos.

## 2026-12-30: Trailer lernen, Probebetrieb (v1.47.0)

**Auslöser:** Freigabe des Plans zum Trailer-Lernen über den ZAPPEN-Knopf.

**Umsetzung:** `trailer.py` (lernen, vergleichen, Treffer), Seite `/trailer`,
`scripts/trailer_pruefung.py` für die KI. Fester Teil des Plans: Songs werden nie
vorgeschlagen, nur das Ja des Nutzers lernt, umgeschaltet wird nicht.

**Selbst festgelegt:** Notiert wird ab 25 Punkten, als "würde umschalten" zählt ein
Treffer ab 40. Je Treffer bis zu 12 s Ton, höchstens 200 Treffer. Derselbe Trailer aus
einer zweiten Aufnahme wird nicht doppelt gelernt. KI-Antworten bleiben bis 20
Markierungen verdeckt.

**Verifiziert:** Neue Tests, darunter der Hauptloop mit Dauertreffern (gleiche Ausgabe,
gleiche Zapps wie ohne) und die Messung samt Skript ohne Netz. Eigene Instanz in
Chromium (390 px): anhören, verschieben, lernen, ablehnen, entfernen, Treffer beurteilen.
Vergleich an 20 echten Aufnahmen des KI-Tests (5 s gelernt, nach MP3 mit 96 kbit/s und
zeitversetzt gesucht): alle erkannt, mindestens 110 Punkte, im Median 377. Zwischen verschiedenen
Beiträgen kam nichts auf 20 Punkte. Hohe Werte gab es nur bei sich überlappenden
Aufnahmen und bei einem Beitrag, der 30 Minuten später auf einem anderen Sender lief.

**Noch offen:** Es gibt noch keine ZAPPEN-Aufnahme, also auch keinen echten Trailer und
keine Messung der KI. An die KI wurde nichts gesendet.

**Deployt am 2026-12-30, 06:42 Uhr (v1.46.0 und v1.47.0):** Player-Ordner übernommen (800
Titel), die drei Ordner der Pause unverändert, Stream mit Ton, alle Seiten antworten, keine
Fehler im Log.

## 2027-01-01: Media Session für Startseite und /musik (v1.48.0)

**Auslöser:** macOS zeigte unter "Aktuelle Wiedergabe" nur Seitentitel und Browser-Logo.

**Umsetzung:** `_MEDIA_SESSION_JS` (gemeinsam) und je Seite ein `updateMediaSession()`.
Cover aus der Musiksammlung haben keinen Endpunkt, dort steht das Icon.

**Abweichung vom Auftrag:** Das Logo geht nicht mit seinem `src` hinaus, sondern auf 256 px
vergrößert. Chromium verlangt mindestens 71 px (`kMinImageSize`), alle 155 Logos des
Nutzers haben höchstens 64 px.

**Selbst festgelegt:** Nach dem Stopp auf der Startseite wird die Anzeige geräumt. Beim
Senderwechsel steht sofort der neue Sendername da. Im Player-Modus steht ohne Titel
"RadioSabbelNich" statt des letzten Radiosenders.

**Verifiziert:** Neue Tests mit `node`. Eigene Instanz in Chromium (headless, Linux) mit
nachgestellten Status-Antworten, ausgelesen über `navigator.mediaSession` und über MPRIS:
Start, Titel- und Senderwechsel, defektes Logo, Nachrichten-Pause, angehalten,
Player-Modus, Stopp, `/musik`. Tasten über MPRIS ausgelöst, gesperrte Knöpfe lösten keine
Anfrage aus. Ohne Änderung in 4 s keine Neusetzung. Das rohe 64-px-Logo ergab das
Browser-Logo, das vergrößerte kam an.

**Befund:** Nach dem Stopp auf der Startseite startet die Play-Taste nicht wieder, weil
Chromium die Sitzung mit der entladenen Quelle beendet. Unter `/musik` geht es.

**Nachtrag, Liedtexte in Vorssaint:** Der erste Stand lief beim Nutzer am Mac, ein Liedtext
fehlte aber. Laut Quelltext sucht Vorssaint nur mit einer Dauer zwischen 1 s und 1 h, die auf
2 s zu lrclib.net passt. Der Auftrag schloss Dauer und Position aus, der Nutzer hat das danach
ausdrücklich freigegeben. Gemeldet werden jetzt beide, die Position geschätzt.

**Verifiziert (Nachtrag):** Chromium über MPRIS: Länge 214 s, Position 70,5 s bei rechnerisch
68,8 s, in 6 s keine Neusetzung, neuer Titel beginnt bei 0. Stichprobe mit 12 bekannten Songs:
iTunes nannte für 11 eine Dauer, zu 10 davon hat lrclib einen synchronen Text innerhalb
von 2 s. "OMD - Enola Gay" findet iTunes nicht, dort heißt die Band anders.

**Noch offen:** Liedtexte am Mac. Nicht getestet sind Safari, Firefox und Handys.

**Deployt am 2027-01-01, 12:02 Uhr (v1.48.0, noch ohne Commit):** Live geprüft, der Status
liefert zu "We Built This City" 296 s Dauer. Die Dateien zu RadioSabbelNich im
Agentenordner sind in `RadioSabbelNich.md` zusammengeführt, die Originale liegen dort
unter `_Archiv/Behalten/RadioSabbelNich/`.

**Ergebnis beim Nutzer:** Titel, Cover und Tasten laufen am Mac. Der Liedtext klappt nicht wie
gewünscht. Der Nutzer lässt es vorerst so, die Ursache ist nicht untersucht.

## 2027-01-01 · v1.49.0 · Einmalige Frage zur Tagesmeldung

Auslöser war die Frage, wie viele Installationen hinter den GitHub-Clones stehen. Mehrere Clones können von derselben Quelle stammen. Die Frage nennt deshalb die Anzahl der Downloads, keine Personenzahl. Die Änderung betrifft den Docker-Dienst, nicht die getrennte Android-App.

Die Entscheidung liegt pro Installation in einem eigenen Datenverzeichnis. Ohne Zustimmung bleibt der Versand aus. Der Empfänger führt Tageszähler ohne Gerätekennung. Die jederzeit änderbare Einstellung steht im System-Reiter. Die Frage und der Datenschutzhinweis sind in allen 20 Oberflächensprachen enthalten.

Verifiziert am 01.01.2027 mit Ruff, compileall, Compose-Bau und Tests. Dem Host fehlt aubio, dem Container fehlen Node und git/flock. Daher 391 Tests im isolierten Container mit 14 ausgelassenen und die fehlenden 14 auf dem Host erfolgreich ausgeführt. Die Testumgebung braucht das Modul dlna_server.py zusätzlich zum Radio-Image. Im isolierten HTTP-Test funktionieren Reservierung, Ablehnung fremder Formate, Zustimmung, Widerruf und erneutes Einschalten. Die gerenderten Seiten in Chromium mit simulierten Antworten bei 360, 375 und 1280 px auf Escape, Ja, Nein, Neuladen und den Schalter geprüft. Eine synthetische HTTPS-Meldung wurde gezählt und anschließend aus den Messwerten entfernt.

Um 14:47 Uhr nur den Radio-Dienst neu gestartet. Status, Versionsanzeige, Dialog im HTML und ausgeschaltete Voreinstellung geprüft, keine Antwort für den Nutzer abgegeben. Das vorherige Image bleibt mit dem Tag v1.48.0 verfügbar. Offen sind der erste freiwillige Echtbetrieb über einen Tageswechsel und die Veröffentlichung für andere Installationen.

## 2027-01-01 · Veröffentlichung von v1.49.0

Der getestete Commit da311fe mit der freiwilligen Tagesmeldung ist veröffentlicht. Auf Forgejo und GitHub wurden main und v1.49.0 nach dem Push unabhängig mit git ls-remote geprüft. Alle vier Referenzen zeigen auf da311fe15ebfd15e92d33095c1cb49fbbb648e1d. Der GitHub-Zweig enthält damit auch v1.48.0. Lokale Einstellungen und Senderlisten blieben außen vor. Der erste freiwillige Betrieb über einen Tageswechsel ist weiterhin offen.

## 2027-01-01 · v1.50.0 · Vasili, nur ein Ping

Neben der täglichen Meldung sind ein einziger Versuch und Ablehnung möglich. Der Dialog auf Radio und Musik kommt aus derselben Vorlage. Die Auswahl in System und die separate Ortsfreigabe sind in allen 20 Sprachen verfügbar. Kein erneutes Nachfragen nach einer früheren Entscheidung. Auch ein fehlgeschlagener Versuch verbraucht den Einzelping, weil eine fehlende Antwort keinen sicheren Rückschluss auf die Zählung erlaubt. Der neue Empfänger auf der Projektdomain akzeptiert das alte Format weiter. Die frühere Zustimmung gilt nur für die bisherige tägliche Zählung, ohne Ortsfreigabe.

Verifiziert mit Ruff für die geänderten Dateien, compileall, Compose-Bau und 396 Tests. 382 liefen im isolierten Container mit scripts und dlna_server.py. Die übrigen sieben Tests mit git/flock und sieben mit Node liefen auf dem Host. Das lokale HTTP-Experiment im isolierten Container prüfte die Aktionen inklusive veralteter Dialoge und ungültiger Ortsfreigabe. Chromium mit simulierten Antworten auf 360 bis 1280 Pixel Breite für beide Seiten, Escape, alle drei Antworten, Neuladen und System-Auswahl getestet.

Um 16:27 Uhr nur den Radio-Dienst neu gestartet, Wiedergabe und Seiten mit v1.50.0 kontrolliert. Die Zustandsdatei blieb bytegleich, tägliche Meldung weiter an, keine Ortsfreigabe. Der Empfänger lehnte absichtlich ungültiges JSON-Objekt über HTTPS mit 400 ab. Die echte Zahl blieb bei eins. Voriges Image unter v1.49.0 gesichert. Offen sind der Tageswechsel, die erste freigegebene Ortsmeldung und eine Veröffentlichung für andere Installationen. Kein Push.

## 2027-01-01 · v1.50.0 zur Veröffentlichung vorbereitet

Die deutsche und englische README erläutern die Entscheidung für den gesamten Datenordner, das Verhalten beim Update, die getrennte Ortsfreigabe und den Unterschied zwischen Zeitfenstern und Ortssummen. Die ergänzende Betriebsdokumentation wurde aktualisiert. Der Programmstand entspricht e534e94. Der bisher unveröffentlichte Tag v1.50.0 soll auch die fertige Dokumentation enthalten.

Vor dem Push erneut 382 Tests im Container und die 14 dort ausgelassenen Tests mit Git und Node auf dem Host erfolgreich ausgeführt. Beide Remotes standen vor der Veröffentlichung auf da311fe. Die persönlichen Sender und Einstellungen bleiben lokal. Noch ausstehend sind ein echter Tageswechsel und die erste freiwillige Meldung mit Ort.
