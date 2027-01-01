# Changelog

Alle nennenswerten Änderungen an RadioSabbelNich, neueste zuerst. Deckt
sowohl den Docker-Dienst als auch die native Android-App (`android-app/`,
eigenständiges Projekt, siehe `CLAUDE.md`) ab — Android-Einträge sind mit
**Android:** markiert. Ausführliche Begründungen, Design-Entscheidungen
und Messwerte hinter den einzelnen Punkten stehen in `SESSION.md`
(Docker) bzw. `android-app/SESSION.md` (Android); dies hier ist die
verdichtete Übersicht.

==========================================================================

Umfrage:

Benutzt sonst noch jemand außer mir RadioSabbelNich?
-----------------------------------------------------

Unter „System“ kannst du dich einmalig oder täglich melden. Über persönliche Rückmeldungen freue ich mich weiterhin.

[github.com/Blarks-de/radiosabbelnich/discussions/1](https://github.com/Blarks-de/radiosabbelnich/discussions/1)

Gruß
Jens aus Hamburg

--------------------------------------------------------------------------

Survey (English version):

Is anyone besides me using RadioSabbelNich?
-----------------------------------------------------

Under System you can choose a single ping or daily reports. I still appreciate personal feedback.

[github.com/Blarks-de/radiosabbelnich/discussions/1](https://github.com/Blarks-de/radiosabbelnich/discussions/1)

Cheers
Jens from Hamburg

==========================================================================

Ist noch jemand hier, der Weihnachten nicht leiden kann?
-----------------------------------------------------

Jetzt haben wir eine Funktion, die Weihnachtslieder überspringen kann,
ähnlich wie bei den deutschen Liedern.

Is anyone else here who can't stand Christmas?
-----------------------------------------------------

Now there is a feature that skips Christmas songs, much like the one for
German songs.

==========================================================================

**Namenshistorie**: das Projekt hieß ursprünglich *RadioZapper*, wurde am
2026-08-08 zu *KeinSabbelRadio* und am 2026-08-09 zu *RadioSabbelNich*
umbenannt. Ältere Commit-Nachrichten/Dateinamen (z.B. `radio_switch`,
`check-radiozapper.sh`) spiegeln den jeweils zur Zeit gültigen Namen
wider — hier einheitlich mit dem aktuellen Namen beschrieben, sofern
nicht der Umbenennungsvorgang selbst der Inhalt eines Eintrags ist.

## Aktueller Stand

**Zuletzt umgesetzt** (siehe Datumsabschnitte unten für Details):

- v1.25.8: Icecast-Burst wieder auf Standard.

- v1.25.7: Icecast-Burst 32 KB.

- v1.25.6: schnellerer Wechsel auf gepufferte Sender.

- v1.25.5: Reste von Tailscale entfernt.

- v1.25.4: keine Stille mehr beim Wechsel auf einen erst teilweise gefüllten Vorpuffer.

- v1.25.0: elf weitere Sprachen, Arabisch von rechts nach links.

- v1.24.0: sieben neue Sprachen, Sprachwahl mit Flaggen, Textknöpfe außerhalb von Deutsch.

- v1.23.1: vier quadratische Neon-Knöpfe, Bedienpanel flacher.

- v1.23.0: Neon-Bilder für Senderwechsel und Radio/Player; VLC- und Handy-Knopf größer.

- v1.21.0: „Parallel gepuffert“ auf der Startseite, antippbar; verlassener Sender bleibt gepuffert.

- v1.20.0: Sender-Gewichtung 0–9; „Zurück“ nach Wiedergabe-Historie.

- v1.19.0: Config-Seite in Reitern, Senderliste als kompakte Tabelle.

- v1.18.2: Projektlinks unter „Läuft gerade“.

- v1.18.1: Senderlogo bei „Läuft gerade“ größer, rechts oben.

- v1.18.0: Sender-Infos in der Senderliste (Flagge, Logo, Codec/Bitrate, Ampel; Standard aus).

- v1.17.0: Statistik-Seite (Sabbel-Ranking, Top-Songs; Standard aus).

- **Android:** v1.16.0: Titel-Logbuch wie auf dem Server (3650 Tage, Rohtext, Herkunft, kein Doppelzählen über die Nachrichten-Pause).

- **Android:** v1.15.0: Pausen-MP3 aus Unterordnern (5 Ebenen), spielt über das Fensterende hinaus zu Ende, zeigt Tags.

- **Android:** v1.14.0: Deutsch-Skip und manuelles Benennen am Stream-Titel (Standard aus).

- v1.13.0: Titel-Logbuch in eigener Datenbank, mit Rohtext und Backup.

- v1.8.0: Titel-Logbuch (SQLite, Standard aus).

- v1.7.0: echte Songtitel für alle Sender (Mitlesen im Audiostrom).

- v1.6.0: Interpreten-Schutzliste "Hier wird nicht gezappt".

- v1.5.0: Album und Erscheinungsjahr zum laufenden Song.

- v1.4.0: echte Titel für RADIO BOB! und R.SH in "Jetzt läuft".

- Erneuerung des TLS-Zertifikats umgestellt

- Deutschen Gesang automatisch per Whisper erkennen (füttert den Deutsch-Skip)

- Automatische Prüfung per GitHub Actions (Python, Shellcheck, Docker-Build, Android-Build)

- Manuelle Song-Kennzeichnung ("✏️ Manuell benennen"-Button, gewinnt dauerhaft gegen AcoustID)

- Deutschsprachige Musik ausblenden (kuratierte Liste + "Deutsch!"-Button + Skip-Filter,
  jetzt mit eigener Checkbox auf der Config-Seite)

- Nächtlicher Sender-Scan (Whisper-Sprach-ID, WebUI-integriert, Vorschlag statt Automatik)

- Automatische Sender-Sprach-Erkennung (`vosk_language_check.py`)

- Vosk-Sprachmodelle per WebUI herunterladen (kein Konsolenzugriff mehr nötig)

- STT-Sprache pro Sender überschreibbar (statt nur pro Kategorie)

- Song-Erkennung Phase 2: AcoustID-Cloud-Lookup für unbekannte Songs
  (`song_recognition.acoustid_lookup_enabled` + `ACOUSTID_API_KEY`,
  ursprünglich AudD, seit 2026-09 ersetzt), Live-Anzeige von Titel/Interpret
  im Radio-Modus

- Automatische Update-Prüfung für die Docker-Installation
  (`update_check.py`, git-pull-Hinweis im Web-Interface, Default AN)

- Song-Erkennung Phase 1 (lokaler Chromaprint-Cache) + Kalibrierungs-
  Logging/-Skript (`check_song_calibration.py`)

- Werbeblock-Vorbuffering + Sprache-Gate für die Nachrichten-Pause

- GPLv3-Lizenzierung, Inhaltsverzeichnisse für README.md/ARCHITECTURE.md

## 2027-01-01

- v1.50.0 · Die README erklärt auf Deutsch und Englisch, wie ein Ping in die Zeitfenster und die Ortsstatistik eingeht.

- v1.50.0 · Einmaliger Ping als Alternative zur Tagesmeldung. Beide gehen an radiosabbelnich.de, mit gesonderter Freigabe für Land und ungefähren Ort.

- v1.49.0 · Einmalige Frage zur freiwilligen anonymen Tagesmeldung, jederzeit unter System änderbar.

- v1.48.0: Startseite und `/musik` melden Titel, Interpret, Album und Cover über die Media Session API ans Betriebssystem, Medientasten steuern Sender bzw. Titel. Songdauer (iTunes, BOB oder Datei) und geschätzte Position gehen mit, Liedtexte in Vorssaint klappen damit noch nicht zuverlässig.

## 2026-12-30

- v1.47.0: Trailer lernen im Probebetrieb. Seite `/trailer` zum Bestätigen der ZAPPEN-Aufnahmen, laufender Vergleich notiert Treffer, umgeschaltet wird nicht. `scripts/trailer_pruefung.py` lässt eine KI Kategorie und Anfang bestimmen und misst ihre Genauigkeit.

- v1.46.0: Player mit beliebig vielen Ordnern (`music_library.paths`, der bisherige wird übernommen), eingelesen im Hintergrund. Die Karten der Config-Seite heißen "Musiksammlung (Player)" und "Musik in der Nachrichtenpause" und verweisen aufeinander.

## 2026-12-29

- v1.45.0: Druck auf ZAPPEN speichert auf Wunsch die letzten 90 s des Senders als FLAC (`ZAPP_RECORDINGS_MAX_MB`, Vorgabe aus), mit der Stelle des Knopfdrucks und dem Rückstand des Players.

- v1.44.0: Nachrichten-Pause mit beliebig vielen MP3-Ordnern (`mp3_folders`, der bisherige Ordner wird übernommen). Wiederholung erst, wenn alle Titel liefen, auch nach einem Neustart. Eingelesen wird im Hintergrund, fehlende Ordner werden übersprungen und markiert.

- v1.43.0: KI-Prüfung mit Verbindungstest, Pause bei erreichten Limits und OpenAI als einstellbarer Alternative (`KI_ANBIETER`). Vorgabe bleibt Gemini im kostenlosen Tarif, ein automatischer Wechsel findet nie statt.

- v1.42.0: Testlauf "KI prüft Samples": längere Testaufnahmen zu jeder Fingerprint-Erkennung (`SAMPLE_RECORDINGS_MAX_MB`, Vorgabe aus), `scripts/ki_pruefung.py` für Auswahl und Prüfung mit Gemini, Blindtest mit Ampel und Auswertung unter `/ki-test`.

## 2026-12-28

- v1.41.0: Knopf "Probe" in der Senderliste spielt einen Sender zur Probe, auch einen deaktivierten. "STOP" schaltet zum vorherigen zurück.

## 2026-12-27

### RadioSabbelNich hat jetzt eine API für Agenten

RadioSabbelNich lässt sich seit v1.31.0 per API fernsteuern und seit v1.32.0
auch auslesen. Gedacht ist die Schnittstelle für KI-Agenten, eigene Skripte
gehen genauso. Alle Antworten sind JSON. Die Anleitung mit Beispielaufrufen
steht in [`docs/API.md`](docs/API.md) und ist so geschrieben, dass man sie einem
Agenten direkt geben kann.

**Fernsteuern** (`/api/v1/`, Token `REMOTE_API_TOKEN`)

- nächster oder letzter Sender, im Musikmodus nächster oder vorheriger Titel

- `zap`: weg vom Gerede, sucht den nächsten Sender mit Musik

- bestimmten Sender einschalten, per ID, Name oder eindeutigem Teil des Namens

- zwischen Radio und eigener Musiksammlung wechseln

- anhalten und fortsetzen

- abfragen, was gerade läuft und welche Sender aktiv sind

Ein Befehl gilt für alle Hörer, denn alle hören denselben Stream. Die Antwort
enthält gleich den neuen Status.

**Daten ablesen** (`/api/read/v1/`, Token `READ_API_TOKEN`)

| Endpunkt | Liefert |
|---|---|
| `status` | Läuft der Stream, Sender, Titel, Hörerzahl, letzter Fehler, Laufzeit |
| `events` | Umschaltungen, Ausfälle, Stille, Abbrüche, Hänger, Neustarts, Aussetzer beim Hörer |
| `stations` | Alle Sender mit Gewichtung, Spielzeit, Ausfällen und letztem Erfolg |
| `stats` | Summen pro Stunde oder Tag, gesamt und je Sender |
| `titles` | Gehörte Titel |
| `listeners` | Hörerzahl pro Minute nach Geräteart und Netz |
| `schema` | Beschreibung aller Endpunkte, Felder und Ereignistypen |

Ereignisse, Titel und Hörerzahlen haben feste, fortlaufende IDs. Ein Agent kann
sie regelmäßig abholen und in eine eigene Datenbank schreiben, ohne dass etwas
doppelt ankommt oder fehlt. Zeiten sind ISO 8601 in UTC.

**Zugriff und Datenschutz**

- Beide Teile sind ab Werk aus. Eingeschaltet werden sie mit einem Token in der
  `.env`.

- Lesen und Steuern haben getrennte Token. Ein Agent, der nur Statistik abholt,
  kann also nichts umschalten.

- Erreichbar nur aus dem Heimnetz oder über ein VPN, Zugriffe über einen
  Reverse-Proxy werden abgewiesen.

- Passwörter, API-Keys und Adressen von Hörern gibt die API nicht aus.

### Änderungen

- v1.40.0: `scripts/weltreise_csv.py` sucht über radio-browser.info Sender aus 16 fernen Ländern, testet jeden Stream zweimal und schreibt eine Datei für den CSV-Import. Religiöse Sender und Fernsehkanäle bleiben draußen.

- v1.39.0: Senderliste per CSV-Datei importieren, mit Vorschau. Neue Sender kommen deaktiviert dazu, vorhandene bekommen Herkunft und Zusatzangaben.

- v1.38.0: Update auf Knopfdruck: nach einmaligem `./radiosabbelnich.sh install-updater` installiert ein Knopf auf der Webseite neue Versionen, zeigt den Fortschritt und kehrt bei einem Fehlstart zur alten Version zurück. Neu ist auch "Jetzt nach Updates suchen" auf der Config-Seite.

- "⚡ ZAPPEN!" sitzt groß und in voller Breite direkt unter "Läuft gerade".

- Die 💿-Zeile zeigt nur noch Album und Jahr, wenn Interpret und Titel schon darüber stehen.

- v1.37.0: Die Startseite zeigt 15 Minuten lang, welche Tags in welche Pausen-MP3 geschrieben wurden.

- v1.36.0: Neue Option der Nachrichten-Pause: fehlende Tags (Interpret, Titel, Album, Jahr) nach dem Abspielen in die MP3 schreiben. Vorgabe aus, vorhandene Angaben und Dateinamen bleiben. Braucht `NEWS_MP3_MODE=rw` in `.env`.

- v1.35.0: Fehlen einer MP3 in der Nachrichten-Pause Album oder Jahr, sucht der Dienst sie wie bei Radiosongs online. Vollständige Tags bleiben unverändert.

- v1.34.1: Album und Jahr werden auch gefunden, wenn der Sender die Begleitband weglässt ("Bob Marley" statt "Bob Marley & The Wailers").

- v1.34.0: Album und Jahr zum laufenden Song kommen zuerst von iTunes (meist sofort), MusicBrainz ergänzt oder korrigiert sie danach. Bisher blieb die Angabe oft leer, weil MusicBrainz überlastet war.

- v1.33.1: Karte "Läuft gerade" mit neuen Symbolen: 📻 vor dem Sender (statt ▶), 📍 vor den Flaggen (auch auf den Senderknöpfen), 🎵 vor dem Titeltext, 💿 vor der Zeile mit erkanntem Titel und Album.

- **Android:** Dieselben Symbole in den beiden Titelzeilen (🎵 Sendertext, 💿 erkannter Song).

- v1.33.0: Reißt die Verbindung beim Hören über die Startseite ab oder kommt 20 s lang kein Ton, verbindet die Seite von selbst neu (nach 1, 2, 4, 8, 15, dann alle 30 s, und sofort, wenn das Netz zurück ist). Stopp beendet auch das.

- v1.32.0: Lese-API unter `/api/read/v1/` (Status, Ereignisse, Sender, Stunden- und Tagessummen, Titel, Hörerzahl, Schema) mit eigenem Token, standardmäßig aus; Anleitung in `docs/API.md`. Umschaltungen, Senderausfälle, Reconnects, Icecast-Abbrüche, Hänger und Neustarts werden einzeln aufgezeichnet.

- v1.32.0: Aussetzer beim Hörer werden erfasst: Geräteart, Trennung wegen Rückstand (aus den Icecast-Protokollen) und stockende Wiedergabe auf der Startseite samt WLAN/Mobilfunk.

## 2026-12-26

- v1.31.0: Fernsteuer-API unter `/api/v1/` (Sender wechseln, zappen, Radio/Musiksammlung, anhalten, fortsetzen, Status) mit Token, standardmäßig aus; Anleitung in `docs/API.md`. Die Startseite zeigt "Angehalten" mit Knopf "Fortsetzen".

- v1.30.3: Ein Bundesland ohne eingetragenes Land wird mit Land DE gespeichert statt abgelehnt; Sprache, Land und Bundesland haben im Bearbeiten-Formular sichtbare Beschriftungen.

## 2026-12-25

- v1.30.2: Web-App mit RadioSabbelNich-Logo als Icon statt des Platzhalters, dazu eine Variante für runde Android-Icons.

- v1.30.1: DLNA-Dienst liefert das RadioSabbelNich-Logo als Cover und Server-Symbol statt des Platzhalter-Icons.

## 2026-12-23

- v1.30.0: Neuer optionaler Dienst `discovery`: VLC, Fernseher und AV-Receiver finden den Stream im Heimnetz per DLNA von selbst. Icecast und Player unverändert.

## 2026-12-22

- v1.29.0: Lückenprüfung: Stille des laufenden Senders wird erfasst und auf der Statistik-Seite ausgewertet, Totluft und Netzabbrüche getrennt.

## 2026-12-21

- v1.28.2: `radiosabbelnich.sh update` baut auch dann neu, wenn Git aktuell ist, der Container aber noch eine ältere Version fährt.

## 2026-12-19

- v1.28.1: Shellcheck in der CI sucht nicht mehr nach den gelöschten Shell-Skripten.

- v1.28.0: Statistik für Weihnachtslieder, Muffel-Tannenbaum auf dem Knopf.

- v1.27.0: Weihnachtslieder überspringen, Knopf "Weihnachten!", optionale Online-Prüfung.

- v1.26.0: Standortprüfung für alle Sender im Nachtfenster, Abweichungen als Vorschlag.

- v1.25.8: Icecast-Burst wieder 64 KB.

- v1.25.7: Icecast-Burst auf 32 KB halbiert. Gemessen ohne Gewinn in Chrome.

- v1.25.6: Wechsel auf gepufferte Sender schneller, das erste Fenster geht sofort raus.

- v1.25.5: Reste von Tailscale entfernt (alte Adresse, Zertifikats-Skript und -Timer, Statusprüfung).

- v1.25.4: Senderwechsel auf einen erst teilweise gefüllten Vorpuffer bleibt nicht mehr sekundenlang stumm.

## 2026-12-12

- v1.25.3: Umfrage zusätzlich im README (DE/EN).

- v1.25.2: Screenshots auf eigener Seite (`screenshot/`) statt mitten im README.

- v1.25.1: Screenshots im README (DE/EN), neue `.dockerignore` hält sie
  aus dem Build-Kontext.

- v1.25.0: Elf weitere Sprachen (nl, Plattdüütsch, cs, uk, Schwiizerdütsch, Norsk, sv, fi, ar, zh-Hans, zh-Hant).

- Arabisch spiegelt die Oberfläche (`#!dir=rtl`); Schriftreihen für Chinesisch und Arabisch.

- Sprachliste sortiert ohne diakritische Zeichen; Datum/Zahlen mit passender Ländereinstellung.

- v1.24.0: Sieben neue Sprachen fürs Web-Interface (da, fr, es, it, pt, pl, tr).

- Sprachauswahl mit SVG-Flaggen statt Dropdown.

- Radio/Player und Letzter/Nächster Sender sind in allen nicht-deutschen Sprachen Textknöpfe.

- "Stumm" steht direkt unter dem Bedienpanel; untere Knopfreihe bricht auf dem Handy um.

- Uhrzeiten werden in der eingestellten Sprache formatiert.

## 2026-12-11

- Umfrage „Wer nutzt RadioSabbelNich?“ am Kopf des CHANGELOG, deutsch und englisch.

## 2026-12-10

- v1.23.1: neue Neon-Knöpfe, alle vier quadratisch; Bedienpanel flacher.

- v1.23.0: Neon-Bilder für Radio/Player (auch auf `/musik`) und Letzter/Nächster Sender (nur Deutsch).

- Tooltip „Vorheriger Sender“ heißt jetzt „Letzter Sender“; Knöpfe „VLC Stream“ und „Handy Fernsteuerung“ größer.

## 2026-12-09

- **v1.22.2** Bedienpanel: vier bündige Kästen (2x2, keine Lücke, dünne Trennlinien, äußere
  Ecken rund), runder Knopf absolut im Mittelpunkt mit Ring in Seitenhintergrundfarbe.

- **v1.22.1** Mittelknopf: ein Kreis, schräg geteilt, links Start (Dreieck), rechts Stop
  (Quadrat); die zur aktuellen Aktion passende Hälfte hell, die andere auf 35 %.
  Ganzer Kreis klickbar, `aria-label` nennt den Zustand ("Starten"/"Stoppen").

- **v1.22.0** Startseite: neues Bedienpanel als Raster um einen runden Start/Stop-Knopf
  (Radio | Player / Start-Stop / Zurück | Nächster). Die native Audio-Leiste und der
  Play/Pause-Knopf entfallen, unten bleibt "Stumm". Eigene Symbole für "VLC Stream"
  und "Handy Fernsteuerung" statt Emojis.

## 2026-12-07

- v1.21.0: Kasten „Parallel gepuffert“ auf der Startseite (Sender und Titel, Tipp schaltet um); nach manuellem Wechsel bleibt der verlassene Sender gepuffert.

- v1.20.0: Sender-Gewichtung 0–9 (Senderliste: − / +, Bearbeiten; ★ auf der Startseite), fester Fahrplan statt
  alphabetischer Rotation; bei lauter 0 unverändert.

- v1.20.0: „Zurück“ führt zum zuletzt gehörten Sender statt zum alphabetischen Vorgänger.

- v1.19.0: Config-Seite in fünf Reiter und einheitliche Karten aufgeteilt; Senderliste als Tabelle;
  Hinzufügen und M3U-Import in einem Fenster.

- v1.18.2: Links zu radiosabbelnich.de, GitHub und Changelog unter „Läuft gerade“.

- v1.18.1: Senderlogo bei „Läuft gerade“ rechts oben und größer (104 px, auf dem Handy 72 px).

- v1.18.0: Sender-Infos in der Senderliste und bei „Läuft gerade“ (Standard aus): Flagge, bei DE Bundesland mit Flagge, Logo, Codec/Bitrate, Sabbel-Ampel.

- v1.18.0: Daten von radio-browser.info, je Sender zwischengespeichert; Land, Bundesland und Logo-URL pro Sender von Hand überschreibbar.

- v1.17.0: Statistik-Seite `/stats` mit 📊-Knopf (Standard aus): Sabbel-Ranking, Stichproben-Sprachanteil, Tageszeit-Heatmap, Top-Songs/Interpreten, Songs pro Sender; Zeitraum 7/30 Tage/alles.

- v1.17.0: Zapps, gemessene Zeit und Stichproben je Stunde und Sender werden erfasst (Tabelle `station_stats` in `title_log.db`).

## 2026-12-01

- v1.13.0: Titel-Logbuch in eigener Datenbank (`data/titel/`) mit Rohtext und Herkunft, Schutz vor Datenverlust und Doppelzählung, Backup-Skript.

- **Android:** v1.12.0: Titel-Logbuch mit eigener Ansicht (Standard aus).

- **Android:** v1.11.0: Album und Erscheinungsjahr zum Song (MusicBrainz, Standard aus).

- **Android:** v1.10.1: vorgewärmter Sender wird alle 15 s neu verbunden, nach dem Wechsel kein altes Audio mehr.

- **Android:** v1.10.0: Interpreten-Schutzliste "Hier wird nicht gezappt" (Standard aus).

- **Android:** v1.9.0: Songtitel aus dem Stream, zweizeilige Anzeige (Standard aus); eigene Abrufkennung, damit BOB Titel liefert; erste Unit-Tests.

- **Android:** v1.8.2: AudD-Lookup, Song-Cache und Song-Anzeige entfernt; gespeicherter Token und Cache werden beim Start gelöscht.

- **Android:** v1.8.1: neues App-Icon (komplettes Titelbild auf Schwarz, maskensicher); die Benachrichtigung hat ein eigenes einfarbiges Symbol.

## 2026-11-29

- v1.8.0: Titel-Logbuch (Standard aus, Aufbewahrung einstellbar, Ansicht auf der Config-Seite); neues Modul `logbook.py`. NDR-Titel werden beim Einlesen gedreht.

- v1.7.0: Alle Sender werden selbst gelesen (Titel aus derselben Verbindung), mit Rückfall auf ffmpeg direkt; Fehler bei "ICY 200 OK"-Servern in der Kurzabfrage behoben. Schutzfunktion in Doku/Config erklärt.

- Neues Prüfskript `scripts/titel_check.py`; ICY-Filter lehnt NDR-Trailer, -Kennungen und den Welle-Nord-Slogan ab.

- README: Einleitung, Nutzungshinweis und Namensänderung stehen jetzt vor dem Inhaltsverzeichnis.

- v1.6.0: Config-Seite öffnet als Fenster über der Hauptseite, der Stream im Browser läuft dabei weiter.

- v1.6.0: Interpreten-Schutzliste ("Hier wird nicht gezappt"), pflegbar auf der Config-Seite, Standard aus; neues Modul `protection.py`.

- v1.5.0: Quellenhinweis "laut Sender" in der "Läuft gerade"-Box entfernt.

- v1.5.0: Hinter dem laufenden Song stehen Originalalbum und Erscheinungsjahr, soweit bei MusicBrainz auffindbar (neues Modul `song_info.py`).

- v1.4.0: "Jetzt läuft" zeigt bei RADIO BOB! und R.SH echte, zum Ton passende Titel (aus derselben Verbindung gelesen); Vorrang vor AcoustID/Cache. Neues Modul `now_playing.py`, erste Unit-Tests unter `tests/`.

- v1.4.0: "Läuft gerade"-Box zweizeilig (📻 roher Radiotext, 🎵 erkannter Song mit Quellenhinweis); Lupe entfällt; Filter gegen Sendernamen/Werbung; Cache-/manuelle Titel dort vorerst ausgeblendet.

- Betrieb: "Deutschsprachige Songs überspringen" abgeschaltet (Fingerprint-Cache liefert Fehltreffer).

## 2026-10-27

- Erneuerung des TLS-Zertifikats umgestellt

## 2026-10-17

- Deutscher Gesang wird optional automatisch erkannt: Whisper prüft jeden
  noch unklassifizierten Song auf dem vorhandenen Song-Snippet und markiert
  ihn ab `auto_language_min_confidence` (Default 0.8, Modell `small`) als
  deutsch, damit greift der Deutsch-Skip auch ohne vorheriges manuelles
  Markieren. Neue Checkbox + Modell/Schwelle auf der Config-Seite, Default
  aus.

- Automatische Prüfung (CI) per GitHub Actions (`.github/workflows/checks.yml`)
  bei jedem Push auf `main` und jedem PR: Python-Syntax + Ruff (nur echte
  Fehler), Shellcheck, Docker-Build, Android-Debug-Build (APK als Artefakt).
  Statisches "build"-Badge im README durch das echte Workflow-Badge ersetzt.
  Zwei Shellcheck-Warnungen (unbenutzte Variable `i`) in
  `radiosabbelnich.sh` behoben.

## 2026-10-12

- `radiosabbelnich.sh update`: neues Kommando holt den neuen Stand per
  `git fetch`/`pull --ff-only`, zeigt die neuen Commits, baut neu und prüft
  danach, ob das Web-Interface antwortet. Bricht ohne Änderung ab, wenn
  lokale Änderungen mit dem Update kollidieren (Remote per
  `RSN_UPDATE_REMOTE` wählbar, Default `origin`).

## 2026-10-08

- README: Badge-Zeile am Kopf (Release mit Datum/Uhrzeit aus `VERSION`, Build,
  Downloads, Lizenz, Docker, Windows/Linux/macOS), in beiden Sprachteilen.
  Das Release-Badge ist statisch und wird bei jedem Versions-Bump mitgezogen
  (Regel in `CLAUDE.md`).

## 2026-09-17

- Manuelle Song-Kennzeichnung: neuer "✏️ Manuell benennen"-Button auf der
  Player-Seite (neben "🇩🇪 Deutsch!"), öffnet ein Modal für Titel/Interpret/
  Erscheinungsjahr. Neue `source`-Spalte auf `song_fingerprints`
  (`NULL`/`'acoustid'`/`'manual'`) — eine manuelle Eingabe gewinnt danach
  dauerhaft gegen jeden späteren AcoustID-Treffer für denselben Song.

- Deutsch-Skip-Schalter (`song_recognition.skip_german_enabled`) bekommt
  eine eigene Checkbox in der Song-Erkennung-Statistik-Sektion auf der
  Config-Seite sowie eine eigene Startup-Logzeile — Backend/Skip-Logik
  selbst existierten schon seit dem 2026-09-09-Eintrag unten.

## 2026-09-12

- AudD-Cloud-Fallback (Song-Erkennung Phase 2) durch den dauerhaft
  kostenlosen AcoustID-Lookup ersetzt (AudD-Kontingent verbraucht, kein
  Abo mehr) — Settings-Key `cloud_lookup_enabled` → `acoustid_lookup_enabled`,
  ENV-Variable `AUDD_API_TOKEN` → `ACOUSTID_API_KEY`, `audd_request_log`
  zu `song_cloud_request_log` migriert (historische Zeilen bleiben als
  `audd_legacy` erhalten), keine Kostenschätzung mehr in der Statistik-
  Sektion.

## 2026-09-09

- Deutschsprachige Musik ausblenden: `is_german_language`-Flag auf
  `song_fingerprints` (kuratierte Interpreten-Liste + manueller
  "Deutsch!"-Button neben "⚡ ZAPPEN!" + Korrektur-Liste auf der
  Config-Seite), Skip-Filter über `song_recognition.skip_german_enabled`.

- Abgelaufenes TLS-Zertifikat behoben (Web-Interface + Icecast-Stream waren dadurch unerreichbar/stumm); automatische tägliche Erneuerung per `scripts/renew-tls-cert.sh` + systemd-Timer eingerichtet, startet bei Erneuerung beide Container neu.

## 2026-09-02

- Fix: Docker-Build brach bei aubio (Schritt 4/43) mit
  `BackendUnavailable: Cannot import 'setuptools.build_meta'` ab, weil
  `--no-build-isolation` das System-Environment nutzt und Python 3.12
  dort kein setuptools mehr automatisch mitbringt — `setuptools`/`wheel`
  jetzt vorab im ersten `pip install` ergänzt.

- Neu: README.md (DE + EN) um Sektion "Verwendete Open-Source-Software" /
  "Third-Party Open Source Components" ergänzt — Tabelle mit allen
  eingebundenen Fremdkomponenten (Backend + Android) und ihren verifizierten
  Lizenzen, AudD explizit als kommerzieller externer Dienst abgegrenzt.

- **Android:** Pendant-Sektion "Verwendete Open-Source-Software" in
  `android-app/README.md` ergänzt — alle sechs Gradle-Abhängigkeitsgruppen
  einzeln mit verifizierter Lizenz (durchweg Apache-2.0).

## 2026-08-29

- Neu: **Nächtlicher Sender-Scan** ("🌙"-Sektion auf der Config-Seite,
  `night_scan.py`) — erkennt automatisch per Whisper (kein
  sprachspezifisches Modell nötig) die gesprochene Sprache je Sender via
  VAD-gesteuertem Sammeln von Sprach-Fenstern, schlägt sie als
  Ergänzung zur manuellen Sprach-Zuordnung vor (Übernehmen/Verwerfen-
  Tabelle) — NIE automatisch scharf geschaltet. Konfigurierbares
  Nacht-Zeitfenster (Default 02–05 Uhr, max. 1 automatischer Lauf/Tag)
  + jederzeit nutzbarer manueller "Jetzt scannen"-Knopf. Default AUS.
  Deckt seit demselben Tag die komplette Senderliste ab (nicht nur
  aktive Sender) — aktive Sender werden dabei immer zuerst geprüft, erst
  danach deaktivierte; eine Fortschrittszeile zeigt den Stand getrennt
  nach aktiv/deaktiviert, ein erster Durchlauf über alle 350+ Sender darf
  sich über mehrere Nächte ziehen.

- Neu: `vosk_language_check.py` (eigenständiges CLI-Skript, `docker exec`)
  erkennt automatisch die gesprochene Sprache je Sender per Vosk-STT und
  taggt `stations.json` entsprechend — Alternative zum manuellen Setzen
  in der Senderliste. Standardmäßig nur ein Report, `--apply` übernimmt
  eindeutige Treffer und stößt danach automatisch einen Reload im
  laufenden Hauptloop an, `--include-disabled` bezieht auch deaktivierte
  Sender mit ein. Reagiert bewusst konservativ (lieber "unklar" als ein
  falscher Tag).

- Neu: Vosk-Sprachmodelle lassen sich jetzt direkt über die "🌐
  STT-Sprachen"-Tabelle **herunterladen** (Dropdown mit kuratiertem
  Modell-Katalog + Fortschrittsbalken) — kein manuelles Herunterladen/
  Entpacken/Mounten über die Konsole mehr nötig. Neuer beschreibbarer
  Sammel-Mount `VOSK_MODELS_FOLDER` in `docker-compose.yml` (einmalig
  einzurichten, danach für jede weitere Sprache ausreichend). Löschen
  bietet zusätzlich "+ Dateien löschen", um Plattenplatz wirklich
  freizugeben (nur für so heruntergeladene Sprachen, alte manuell
  gemountete Pfade bleiben unangetastet).

- Neu: STT-Sprache jetzt zusätzlich **pro Sender** überschreibbar
  (Sprache-Dropdown/Badge in der Sender-Liste) — greift vor der
  bisherigen Kategorie-Zuordnung, die als Fallback für Sender ohne
  eigenen Override erhalten bleibt.

- Neu: Statistik-Sektion auf der Config-Seite ("🎵 Song-Erkennung –
  Statistik") — DB-Größe, Sammelzeitraum, Hit-Rate, Similarity-Perzentile/
  Histogramm (Hits vs. Misses), Trennschärfe-Analyse, Top-Sender und
  meistgespielte erkannte Songs für das lokale Fingerprinting; für den
  AudD-Cloud-Fallback zusätzlich Requests heute/letzte 7 Tage/gesamt,
  Erfolgsquote und eine grobe Kostenschätzung. Neue Tabelle
  `audd_request_log` protokolliert dafür jeden tatsächlich versuchten
  AudD-Aufruf.

- Fix: Update-Prüfung zeigte nach einem Rebuild kurz nach einem gefundenen
  Update bis zu 24h lang fälschlich "Update verfügbar" für eine bereits
  installierte Version — der gecachte Zustand korrigiert sich jetzt sofort
  selbst, sobald die laufende Version aufgeholt hat.

- Neu: Live-Statusanzeige für AudD-Cloud-Lookup — die "Jetzt
  läuft"-Anzeige zeigt jetzt "⚠️ AudD-Kontingent aufgebraucht"/"⚠️ AudD
  nicht erreichbar"/"⚠️ AudD-Fehler (Code X)" anstelle des neutralen "🔍
  noch nicht erkannt", wenn Cloud-Lookup gerade nicht funktioniert. AudDs
  Fehlercodes #900/#901/#902 gelten dabei als Kontingent-Fall.

## 2026-08-28

- Neu: Song-Erkennung liefert jetzt auch die Songlänge (Album/Jahr waren
  schon da), wenn AudD sie mitliefert — erscheint in der "Jetzt
  läuft"-Anzeige als "Album (Jahr) · m:ss". Kommt aus zusätzlich
  angeforderten Spotify-/Apple-Music-Daten (`return=apple_music,spotify`),
  da AudDs Kernantwort keine Länge liefert. Neue Spalte `duration_seconds`
  in `song_fingerprints.db` (Migration für bestehende DBs).

- Neu: "⏭ Andere Pause-MP3"-Knopf auf der Player-Seite — wählt während
  einer laufenden Nachrichten-Pause eine andere zufällige MP3 aus
  demselben Ordner, ohne die Pause (anders als "⚡ ZAPPEN!") komplett zu
  beenden. Neuer Endpoint `/api/news-break/skip`, nur klickbar während
  einer aktiven Pause.

- Neu: Song-Erkennung liefert jetzt auch Album/Erscheinungsjahr (nicht nur
  Titel/Interpret), wenn AudD sie mitliefert — erscheinen in der zweiten
  Zeile der "Jetzt läuft"-Anzeige. Neue Spalten `album`/`year` in
  `song_fingerprints.db` (Migration für bestehende DBs, gleiches Muster wie
  die `bpm`-Spalte in `music_scan.py`); ein einmal per Cloud identifizierter
  Song zeigt Album/Jahr danach auch bei jeder lokalen Wiedererkennung, ohne
  erneuten AudD-Call.

- Neu: Hörer-Gate für Song-Erkennung (`song_fingerprint.ListenerGate`) —
  stoppt lokales Fingerprinting UND AudD-Cloud-Lookup automatisch, sobald
  niemand mehr den Restream hört (60s-Polling gegen Icecasts Admin-API,
  fail-open bei Fehlern/fehlender Konfiguration, 15s Start-Verzögerung
  gegen einen Timing-Fehler beim allerersten Check). Bewusst ein Stop, kein
  Pause: der `SongRecognizer`-Ringpuffer wird beim Verschwinden der letzten
  Hörer per `reset()` geleert statt eingefroren, sonst würde er nach der
  Rückkehr eines Hörers eine Weile veraltetes Vor-Pause-Audio enthalten.

- Neu: Live-Debug-Anzeige für Song-Erkennung — "🔍 noch nicht erkannt"/
  "⏸ Song-Erkennung pausiert (keine Hörer)" statt stillschweigend leerer
  "Jetzt läuft"-Zeile, solange das Feature aktiv ist, aber (noch) kein
  Song identifiziert wurde. Zwei neue i18n-Keys
  (`idx_song_pending`/`idx_song_paused_no_listeners`).

- Neu: Song-Erkennung Phase 2 — AudD-Cloud-Lookup (`song_fingerprint.py`,
  `audd_lookup()`) identifiziert einen bei Phase 1 unbekannten Song, wenn
  `song_recognition.cloud_lookup_enabled` UND `AUDD_API_TOKEN` (`.env`)
  gesetzt sind. Kein neuer pip-Dependency (nur `urllib`/`wave`, Multipart-
  Upload von Hand gebaut). Fester 60s-Mindestabstand zwischen Cloud-Calls
  (`AUDD_MIN_INTERVAL_SECONDS`) als Sicherheitsnetz gegen Kontingent-
  Verbrauch bei noch unkalibriertem `similarity_threshold`.

- Titel/Interpret erscheinen bei Erfolg live in der "Jetzt läuft"-Anzeige
  im Radio-Modus (`webui.py` `/api/status`, bestehender
  `now_playing_tags`-Mechanismus, keine neuen Templates/JS).

- `SongFingerprintDB.set_cloud_metadata()` neu: schreibt Titel/Interpret
  nachträglich in die von `match_or_learn()` angelegte Zeile (kein
  Schema-Wechsel, Spalten existierten bereits).

- Vorab geklärt: das bisherige `song_match_log`-Kalibrierungs-Logging
  (2026-08-23) ist für eine echte `similarity_threshold`-Kalibrierung
  ungeeignet (Hit/Miss wird tautologisch aus dem Vergleich mit dem
  aktuellen Threshold selbst abgeleitet) — AudD-Identifikationen sind die
  bessere Referenz, siehe ARCHITECTURE.md/README.md.

## 2026-08-24

- Fix: `update_check.py` fehlte im Dockerfile (`COPY`-pro-Datei-Muster
  übersehen) — Container landete beim ersten Rebuild in einer
  Neustartschleife, live beim vom Nutzer angeforderten Rebuild gefunden
  und sofort behoben.

- Neu (Default AN, Ausnahme von "Default AUS"): automatische
  Update-Prüfung für die Docker-Installation (`update_check.py`) — prüft
  alle 24h per Lesezugriff gegen die `VERSION`-Datei im GitHub-
  `main`-Branch, zeigt bei Rückstand einen Hinweis-Banner auf Player-
  UND Config-Seite mit Anleitung zum manuellen `git pull` (kein
  Image-Registry-Deployment, kein Auto-Update). Neuer `update_check`-
  Block in `settings.json`, neue Config-Sektion "🔄 Automatische
  Update-Prüfung".

- README.md: neue Roadmap-Unterabschnitte "Automatische Song-Erkennung:
  Cloud-Erweiterung (geplant)" und "Deutschsprachige Musik ausblenden
  (geplant)" unter "Zukünftige Features".

- CHANGELOG.md: neuer Abschnitt "Aktueller Stand" ganz oben (kompakte
  Zusammenfassung zuletzt umgesetzter + offener Punkte).

- ARCHITECTURE.md: dokumentiert, dass ein neuer `settings_store`-
  Default-Key (wie `song_recognition`) nie automatisch in eine
  bestehende `settings.json` nachgetragen wird — betrifft künftig jeden
  neuen Config-Unterblock, nicht nur diesen Fall.

- README.md: Song-Erkennung prominent in der Einleitung erwähnt (bisher
  nur im eigenen Abschnitt), Datei-Tabelle und Song-Erkennung-Abschnitt
  um `check_song_calibration.py` ergänzt.

- Song-Erkennung: fehlende Startup-Log-Zeile ergänzt ("aktiv"/"inaktiv"),
  Root Cause für leere `song_match_log` war kein Bug — `enabled=false`
  per Default, kein `/config`-Schalter zum Umschalten. In `data/
  settings.json` jetzt scharfgestellt, damit die Kalibrierungs-
  Sammelphase Daten sammelt.

## 2026-08-23

- Song-Erkennung: Kalibrierungs-Logging für `similarity_threshold`
  (neue Tabelle `song_match_log` in `song_fingerprints.db`, protokolliert
  jeden Cache-Vergleich mit vollem Similarity-Wert) — Vorbereitung für
  eine spätere empirische Threshold-Bestimmung, ändert kein Verhalten.

- Song-Erkennung Phase 1: lokaler Chromaprint-Fingerprint-Cache
  (`python/song_fingerprint.py`, `fpcalc` im Docker-Image) erkennt
  Songwiederholungen im laufenden Musik-Betrieb, noch ohne Cloud-Lookup
  (Stub `on_unknown_fingerprint()`). Default deaktiviert
  (`song_recognition.enabled`).

## 2026-08-21

- Doku: Feature-Beschreibungen in README.md von historischen
  Datums-/Changelog-Details befreit, beschreiben jetzt durchgängig den
  aktuellen Ist-Zustand (deutscher + englischer Teil).

- Doku: Inhaltsverzeichnis für README.md ergänzt (analog zu
  ARCHITECTURE.md), Anker per `github-slugger` erzeugt.

- Doku: Inhaltsverzeichnis für ARCHITECTURE.md ergänzt.

- Doku: GitHub- und Forgejo-Repo-Umbenennung radiozapper →
  radiosabbelnich nachgezogen (lokaler `github`-Remote sowie
  `origin`/Forgejo-Remote-URL).

- Lizenz: Projekt unter GPLv3 lizenziert — `LICENSE` (voller Originaltext)
  im Repo-Root, Lizenz-Badge/-Abschnitt in README.md, GPLv3-Kurzheader
  in allen `python/`-Modulen sowie **Android:** allen Kotlin-Klassen
  unter `mvp/`. Abhängigkeiten auf Kompatibilität geprüft, keine
  problematische gefunden.

- Doku: erste echte Bestätigung des Sprache-Gates im Produktivbetrieb
  (echtes :00/:30-Fenster, kein synthetischer Test) — Details in
  SESSION.md.

- Doku: dasselbe Pause-Ende real verfolgt — Werbeblock-Vorbuffering blieb
  über zwei MP3-Fortsetzungen und 4:37 Min. korrekt am Leben und wurde
  sauber übernommen, keine Fehler.

- Fix: `SpeechDetector` setzt Resample-Rest UND internen VAD-Modellzustand
  jetzt bei jedem echten Streamwechsel zurück (`reset()`, neu) — vorher
  konnte Audio des vorigen Senders/Kandidaten die Klassifikation des
  neuen leicht verfälschen.

- Intern: `StreamSource` aus `radiosabbelnich.py` nach `stream_source.py`
  extrahiert, neues (noch nicht verdrahtetes) `ad_skip_prebuffer.py` für
  das geplante Werbeblock-Vorbuffering nach der Nachrichtenpause — kein
  Verhaltensunterschied für Nutzer in diesem Schritt.

- Neu (experimentell, standardmäßig AUS): Werbeblock-Vorbuffering nach
  der Nachrichten-Pause — hört den pausierten Sender in den letzten
  Sekunden der Pause-MP3 schon im Hintergrund mit und steigt beim
  Pause-Ende direkt in die Musik ein, falls die Werbung dort rechtzeitig
  vorbei ist. Einstellbar auf der Config-Seite unter "📰
  Nachrichten-Pause" (`ad_prebuffer_enabled`/`ad_prebuffer_lead_seconds`).

- Fix: Dockerfile kopierte die beiden neuen Module `stream_source.py`/
  `ad_skip_prebuffer.py` nicht ins Image — verursachte kurzzeitig eine
  Crash-Loop nach dem Deploy, bevor die fehlenden `COPY`-Zeilen ergänzt
  wurden.

- Doku: Werbeblock-Vorbuffering-Abschnitt in `ARCHITECTURE.md` um real
  gemessene Ressourcenwerte ergänzt (~40MB RSS/~1 Prozentpunkt CPU
  zusätzlich, nur während der Vorlaufzeit einer aktiven Pause).

- Intern: neue Settings `news_break.require_speech_in_window`/
  `speech_gate_window_minutes`/`speech_gate_streak` (alle noch
  wirkungslos, Trigger-Verdrahtung folgt) — Vorbereitung für "Pause nur
  bei erkannter Sprache starten".

- Neu (experimentell, standardmäßig AUS): News-Break startet optional
  nur noch, wenn zusätzlich zum Zeitfenster gerade Sprache auf dem
  Live-Sender erkannt wird — verhindert rein zeitbasiertes Starten
  während noch Musik läuft. Einstellbar unter "📰 Nachrichten-Pause"
  (`require_speech_in_window`/`speech_gate_window_minutes`/
  `speech_gate_streak`).

- Fix: die bestehende "Moderation erkannt"/Fingerprint-Match-Skip-Logik
  hätte den neuen Sprache-Gate-Zähler fast immer vor dessen eigener
  Prüfung zurückgesetzt (beide nutzen denselben Zähler) — während des
  engen Sprache-Gate-Fensters jetzt ausgesetzt.

- Doku: README-Konfigurationstabelle (DE/EN) um die drei neuen
  Sprache-Gate-Felder ergänzt.

## 2026-08-20

- Web-Interface: "STT"-Meter-Label ausgeschrieben (🗣 STT
  (Speech-to-Text)-Sprachfilter) statt der bloßen Abkürzung.

- Web-Interface: Fingerprint-Anzeige zeigt jetzt dauerhaft "Zuletzt
  gelernt"/"Zuletzt erkannt" mit Uhrzeit unter dem blinkenden Chip, statt
  nur den 5s lang sichtbaren Event.

- Neu: 🔊 VU-Meter im Web-Interface (`/` und `/musik`) — zeigt den
  aktuellen Lautstärkepegel von Radio- und Musik-Wiedergabe, 10
  Pegelwerte/Sekunde vom Server, lokal im Browser animiert für einen
  flüssigen statt ruckeligen Balken.

- Web-Interface: Intervall-Polling von 3s auf 1s verkürzt (passt zur
  tatsächlichen 1Hz-Update-Rate des Hauptloops) — Bullshitometer/
  STT-Balken/Hörerzahlen/Senderstatus fühlen sich insgesamt
  reaktionsschneller an.

- Neu: Totluft-Watchdog — ein Sender, der weiter technisch einwandfrei
  Daten liefert, aber 30s am Stück nur noch Stille/Rauschen sendet
  (senderseitiges Problem, real beobachtet), wird jetzt genau wie ein
  hart toter Stream automatisch aus der Rotation genommen und
  weitergeschaltet (`SILENCE_DBFS_THRESHOLD`/`SILENCE_DURATION_LIMIT` in
  `radiosabbelnich.py`). Vorher blieb der Player stumm auf so einem
  Sender hängen, weil der bestehende Watchdog nur leere Reads erkennt.

## 2026-08-16

- Doku: Architekturwissen konsolidiert — `ARCHITECTURE.md` ist jetzt die
  alleinige, vollständige Quelle (Diagramme + Begründungen), `CLAUDE.md`s
  vorherige "Architektur"/"Docker-Besonderheiten"/"Bekannte offene
  Punkte"-Abschnitte sind auf Kurzverweise dorthin geschrumpft (1194 →
  174 Zeilen), keine Doppelpflege mehr nötig.

- Neu: `ARCHITECTURE.md` — grafische Architektur-Gesamtübersicht mit
  Mermaid-Diagrammen, verlinkt aus `CLAUDE.md`/`README.md`.

## 2026-08-15

- Neu: Tag-Anzeige (Titel & Interpret / Album & Jahr) beim Abspielen
  einer News-Break-MP3 oder eines Musik-Player-Tracks, format-
  übergreifend via mutagen (MP3, FLAC, OGG, M4A/AAC, WAV, APE) —
  gemeinsamer Baustein `audio_tags.py`, kein Titel-Tag → Dateiname als
  Fallback, fehlendes Album/Jahr → Zeile entfällt statt Platzhalter.

- Fix: Player-Modus startete nach einem Container-Neustart mit
  gespeichertem Modus (bzw. nach einem manuellen Wechsel Radio→Player)
  keine Wiedergabe automatisch — Modus war zwar korrekt gemerkt, aber es
  kam kein Ton, bis manuell auf ▶ getippt wurde. Startet jetzt
  automatisch den ersten Track des konfigurierten Ordners.

## 2026-08-14

- Fix: `/musik`-Play-Knopf warf `NotSupportedError`, wenn er geklickt
  wurde, bevor der erste Status vom Server geladen war (Wettlauf mit
  `player.src`) — alle Wiedergabe-Buttons sind jetzt bis dahin
  deaktiviert.

- `/musik`: bisher stillschweigend verschluckte Audio-Wiedergabefehler
  (Ladefehler, abgelehntes `play()`) werden jetzt im Action-Feld und in
  der Browser-Konsole angezeigt statt lautlos zu verschwinden — Fix aus
  dem vorigen Punkt reichte laut Nutzer-Test allein nicht, Ursache noch
  offen.

- Fix: `/musik` blieb auf einem frischen Browser-Origin stumm — der
  Play-Knopf startet `player.play()` jetzt synchron als Teil der
  Klick-Geste statt erst später aus dem Status-Poll (Autoplay-Policy).

- Nachrichten-Pause-MP3-Ordner und Musik-Player durchsuchen jetzt auch
  Unterordner, bis zu 5 Ebenen tief (vorher nur der Ordner selbst).

## 2026-08-13

- `/musik` aufgeräumt: nur noch ein Play-Knopf (der native Browser-
  Play-Knopf kam vorher dem großen Play/Stop-Button in die Quere), die
  Funktion heißt jetzt schlicht "Player" statt "Musiksammlung", kein
  Banner-Bild mehr auf der Seite, angezeigter Musik-Ordner ist jetzt der
  echte Host-Pfad aus `.env` statt des Container-Pfads, neuer
  "Pfad ändern"-Knopf statt Text-Link.

- Musiksammlung-Seite (`/musik`) bekommt einen eigenen eingebetteten
  Audio-Player — man muss zum Zuhören nicht mehr zur Player-Seite
  zurückspringen.

## 2026-08-12

- Musik-Library: Duplikat-Erkennung (`music_query.find_duplicates()`,
  normalisiertes Artist+Titel-Metadaten-Match) über neuen
  `GET /api/library/duplicates`-Endpoint, bewusst ohne UI-Anschluss.

- Musik-Library: Format-Unterstützung über MP3 hinaus auf FLAC, OGG,
  M4A, AAC, WAV und APE erweitert (Scan + Playback).

- Web-Interface: Basissprache auf Englisch umgestellt, Deutsch als
  externes Sprachpaket (`language/*.lng`, Windows-Sprachpaket-Analogie)
  ausgelagert.

- **Android:** UI-Basissprache ebenfalls auf Englisch umgestellt
  (`values/` = Englisch, `values-de/` = Deutsch, nativer Android-
  Ressourcenmechanismus); Update-Server-Pfad auf
  `blarks.de/radio/update` verschoben.

- Die drei Betriebs-Skripte auf eines reduziert: `check-radiosabbelnich.sh`
  und `run_radiosabbelnich.sh` als neue Subcommands `check`/`start` in
  `radiosabbelnich.sh` integriert, beide alten Dateien gelöscht.

- Musik-Library Phase 3: BPM-Schätzung (`music_bpm.py`, aubio) im
  Scan-Pass ergänzt, `schnell`/`langsam`-Buttons auf `/musik` aktiviert.

- Bugfix Nachrichten-Pause: eine laufende MP3 wird nicht mehr hart
  abgebrochen, wenn `window_minutes` mittendrin abläuft — sie spielt
  jetzt immer bis zum Ende, der Rückweg zum Sender passiert danach.

- Musik-Library Phase 2: Query-Layer (`music_query.py`, Artist-/
  Genre-Teilstring-Filter) an die `rock`/`klassik`/Queen/Pavarotti-
  Buttons angebunden; "Jetzt läuft" zeigt bei Query-Wiedergabe
  Artist – Titel statt nur den Dateinamen.

- `radiosabbelnich.sh status`: warnt jetzt rot bei nicht erreichbarem
  konfigurierten Hostnamen oder fehlendem Internet/DNS (Ping gegen
  `hamburg.de`), zeigt den konfigurierten `ICECAST_HOSTNAME` und den
  MP3-Ordner-Status der Nachrichten-Pause.

- Alle `.py`-Module von Repo-Root nach `python/` verschoben (reines
  Aufräumen); Web-Interface-Button-Labels präzisiert ("VLC" → "VLC
  Stream", "Handy" → "Handy Fernsteuerung"); QR-Code zum Download der
  Android-APK im README ergänzt (fester Alias `radiosabbelnich-latest.apk`
  auf blarks.de, überlebt künftige Android-Builds).

- Musik-Library Phase 1: rekursiver ID3-Scan (`music_scan.py`, mutagen)
  der Musiksammlung in eine eigene SQLite-DB (`music_library.db`,
  inkrementell per mtime/Größe), Kategorie-/Favoriten-Buttons auf
  `/musik` von einer Reihe in zwei benannte Gruppen aufgeteilt.

## 2026-08-11

- Musiksammlung-Modus, Grundgerüst: Umschalter Radio ⇄ Musiksammlung
  (STT/VAD im Musik-Modus komplett aus), minimaler Player (Play/Stop/
  Zurück/Nächster über einen konfigurierbaren, nicht-rekursiven Ordner),
  neue Seite `/musik`, gemeinsame Breadcrumb-Ordnerauswahl
  (`folder_browse.py`) für Nachrichten-Pause- und Musiksammlung-Pfad.
  Dazu `radiosabbelnich.sh` als erster Betriebs-Wrapper (`start`/`stop`/
  `restart`/`status`).

- README-Serverpfade aktualisiert.

- Musik-Library-Feature als Idee in die Roadmap aufgenommen (reine
  Doku, noch ohne Code).

## 2026-08-09

- Preflight-Checks lesen `NEWS_MP3_FOLDER` jetzt über `docker compose
  config` statt `.env`/Shell selbst zu parsen — behebt einen Bug, bei
  dem ein wörtlicher Backslash im Pfad (z.B. `80\'s`) von der Shell
  "korrigiert" wurde, aber nicht von Docker Compose, wodurch der Check
  fälschlich grün war und der eigentliche Mount trotzdem scheiterte.

- **Android:** Brücken-Build- und Landingpage-Update dokumentiert; neuer
  Server-Update-Pfad (blarks.de) dokumentiert.

- Projekt umbenannt: *KeinSabbelRadio* → *RadioSabbelNich*.

## 2026-08-08

- Namensänderung dokumentiert (README-Hinweis, VERSION-Bump).

- **Android:** Update-Server von einem separaten, nur per Tailscale
  erreichbaren Dienst auf den ganz normalen, öffentlich erreichbaren
  Webserver von blarks.de umgezogen (bewusste Ausnahme von "kein
  öffentlicher Betrieb" — verteilt nur eine App-Binary ohne
  Nutzerdaten, siehe `android-app/CLAUDE.md`) + Bugfixes.

- Projekt umbenannt: *RadioZapper* → *KeinSabbelRadio* (neues Banner-
  Bild passend zum neuen Namen).

- **Android:** Feature-Parität mit dem Docker-Dienst als fertig
  dokumentiert (README-Abschnitt ergänzt).

- **Android:** Review-Befunde aus Phase 8 (Code-Review) umgesetzt.

- **Android:** Mehrsprachiges STT samt geführtem Kalibrierungs-Wizard
  (Phase 7, in zwei Schritten: Grundgerüst, dann Wizard).

- **Android:** Audio-Fingerprinting gegen Jingles/Werbung (Phase 4).

- **Android:** Nachrichten-Pause / News-Break (Phase 6).

- **Android:** Prebuffering für lückenlosere Senderwechsel (Phase 3).

- **Android:** Optik-Angleichung (Phase 5) + Kodi-/M3U-Sender-Import.

## 2026-08-07

- **Android:** Watchdog für tote/nicht erreichbare Sender ergänzt.

- **Android:** 8-Phasen-Fahrplan für Feature-Parität mit dem
  Docker-Dienst aufgestellt.

- **Android:** feste Senderliste durch persistente Senderverwaltung
  ersetzt.

- **Android:** Cooldown pro Sender nach einem Wechsel + konfigurierbarer
  OTA-Update-Mechanismus.

- **Android:** Build-Zeitstempel in der App-UI angezeigt.

- **Android:** komplett neues, natives Kotlin/Android-Prototyp-Projekt
  gestartet (`android-app/`, media3 + Vosk-Android) — bildet dasselbe
  Grundprinzip (mehrere Sender, Sprache/Musik-Erkennung, Auto-Switch)
  lokal auf dem Handy nach; MVP mit geglätteter Sprache/Musik-Erkennung
  und Auto-Switch, danach als eigenständiges Projekt neben dem
  Docker-Dienst weitergepflegt (siehe `CLAUDE.md`).

## 2026-08-06

- Nachrichten-Pause: wiederholt zuletzt gespielte MP3s vermeiden statt
  rein zufällig neu zu wählen.

- Zwei Bugs aus der Englisch-Kalibrierung behoben, zusätzlicher
  englischer Vosk-Modell-Mount.

- Mehrsprachiges STT: Grundgerüst (Kategorie → Sprache statt einer
  einzigen globalen Sprache) und geführter Kalibrierungs-Wizard zur
  Ermittlung der Konfidenz-Schwelle pro Sprache.

- Live-Statusanzeigen (Bullshitometer, STT-Balken, Fingerprint-Chip)
  und Versionsanzeige im Web-Interface.

- Ressourcen-Verbrauch (RAM/CPU/DB-Größe) auf der Config-Seite.

- Playout-Delay: echte Vorausschau für die Sprache-Erkennung (Audio
  wird verzögert ausgegeben, damit die Klassifikation VOR der Ausgabe
  passiert, nicht danach) — vorgewärmte Sender wechseln dadurch ohne
  hörbaren Ruck.

## 2026-08-05

- Repo aufgeräumt: Nicht-`.py`-Dateien nach `pics/`, `web/`, `data/`
  sortiert statt alles am Root.

- Zweisprachiges Web-Interface (Deutsch/Englisch), "Unsortiert"-
  Kategorie auf der Config-Seite einklappbar.

- Nachrichten-Pause: lädt innerhalb eines Zeitfensters so lange weitere
  MP3s nach, bis `window_minutes` abgelaufen ist, statt nach der ersten
  Datei sofort zurückzuschalten.

## 2026-08-04

- `install_radiozapper.sh` zu `check-radiozapper.sh` umbenannt, volle
  Preflight-Diagnose ergänzt (Vorläufer der heutigen
  `radiosabbelnich.sh check`).

- PWA-Unterstützung: Web-Interface als installierbare App
  (Zurück/Weiter-Steuerung ergänzt).

## 2026-08-03

- QR-Code für die Stream-Adresse, STT-Sprachfilter (erste Version),
  TLS-Unterstützung fürs Web-Interface, diverse UI-Verbesserungen.

- Nachrichten-Pause-Feature: zur vollen/halben Stunde eine lokale MP3
  statt eines Senders.

- `CLAUDE.md` mit Architektur-Notizen und Konventionen angelegt.

- Sender-Import: neue Sender werden deaktiviert übernommen, Prüfung auf
  dauerhaften (nicht nur anfänglichen) Audiofluss.

- Watchdog gegen tote Sender, Logging überarbeitet.

## 2026-08-02

- "Alle deaktivieren"-Knopf pro Sender-Kategorie.

- Sender-Import aus M3U-Playlist (Kodinerds-Kodi-Radioliste), Knopf zum
  Leeren der Fingerprint-Clip-DB.

- Fingerprint-Algorithmus überarbeitet: echte 2D-Landmarken
  (Constellation-Map) statt des schlicht lautesten Frequenz-Bins pro
  Frame — deutlich weniger Fehltreffer auf echtem Broadcast-Radio.

- Puffer-Einstellungen konfigurierbar, "Zapping-Fehler" schaltet direkt
  zurück, README-Warnung (privater Betrieb, Urheberrecht).

- Vorausschauendes Puffern der nächsten 5 Sender für flüssigere
  Wechsel.

- "Sabbelfilter deaktivieren"-Knopf: automatische Erkennung komplett
  pausierbar.

- "Zapping-Fehler"/"Gesabbel"-Knöpfe, Hero-Bild, README ersetzt die
  bisherige HANDOVER-Datei.

- Fingerprint-Fehlalarm behoben: "Zapping-Fehler"-Knopf zum Löschen
  eines falsch gelernten Clips, Audio-Mitschnitt für künftige Treffer.

- Now-Playing-Fallback über Sender-eigene Webseiten (z.B. R.SH), wenn
  keine ICY-Metadaten kommen.

- Umschalt-Latenz reduziert, Now-Playing-Anzeige über ICY-Metadaten.

- Config-Seite für Sender-Verwaltung (aktivieren/deaktivieren/CRUD,
  Kategorien).

- Player ins Web-Interface eingebettet (alles auf einer Seite).

- Silero-VAD-Ladefehler behoben, Umschalt-Zuverlässigkeit verbessert.

- Icecast-Konfiguration gefixt (Location/Admin-Kontakt, Neustart-
  Absturzschleife im Basis-Image behoben).

- Initial Commit: Umstellung auf Stereo-Ausgabe, Web-Interface, erste
  Session-Doku.
