<p align="center">
  <img src="pics/radiosabbelnich.webp" alt="RadioSabbelNich" width="700">
</p>

# RadioSabbelNich

<p align="center">
  <a href="VERSION"><img src="https://img.shields.io/static/v1?label=release&message=v1.50.0%20%C2%B7%202027-01-01%2016:22%20Uhr&color=blue" alt="Release"></a>
  <img src="https://img.shields.io/badge/docker-ready-2496ED?logo=docker&logoColor=white" alt="Docker">
  <a href="https://github.com/Blarks-de/radiosabbelnich/actions/workflows/checks.yml"><img src="https://github.com/Blarks-de/radiosabbelnich/actions/workflows/checks.yml/badge.svg" alt="Checks"></a>
  <a href="https://github.com/Blarks-de/radiosabbelnich/releases"><img src="https://img.shields.io/github/downloads/Blarks-de/radiosabbelnich/total?label=downloads" alt="Downloads"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-GPLv3-blue.svg" alt="License"></a>
  <img src="https://img.shields.io/badge/Windows-Docker%20Desktop-0078D6?logo=windows&logoColor=white" alt="Windows">
  <img src="https://img.shields.io/badge/Linux-supported-FCC624?logo=linux&logoColor=black" alt="Linux">
  <img src="https://img.shields.io/badge/macOS-Docker%20Desktop-000000?logo=apple&logoColor=white" alt="macOS">
</p>

*[🇬🇧 English version further below](#radiosabbelnich-english-version)*

**📸 [Screenshots ansehen](screenshot/README.md)**

## Neu

**v1.50.0 (01.01.2027)** „Vasili, nur ein Ping.“ Du kannst dich einmalig oder täglich melden. Land und ungefährer Ort sind freiwillig.

**v1.49.0 (01.01.2027)** Das Radio fragt einmal, ob es sich freiwillig anonym melden darf. Die Entscheidung lässt sich unter „System“ ändern.

**v1.48.0 (01.01.2027):** Titel, Interpret und Senderlogo stehen jetzt auch in "Aktuelle Wiedergabe" auf dem Mac, auf dem Sperrbildschirm und bei den Medientasten, Sender wechseln inklusive ([Anleitung](#medientasten-und-sperrbildschirm)).

**v1.47.0 (30.12.2026):** Trailer lernen, zunächst im Probebetrieb: Unter `/trailer` bestätigst du Aufnahmen vom ZAPPEN, danach notiert RadioSabbelNich, wo sie wieder laufen ([Anleitung](#trailer-lernen-probebetrieb)). Umgeschaltet wird noch nicht.

**v1.46.0 (30.12.2026):** Auch der Player spielt aus beliebig vielen Ordnern. Auf der Config-Seite heißen die beiden Karten jetzt "Musiksammlung (Player)" und "Musik in der Nachrichtenpause" und verweisen aufeinander.

**v1.45.0 (29.12.2026):** Auf Wunsch speichert jeder Druck auf ZAPPEN die letzten 90 Sekunden des Senders, als Material für eine spätere Trailer-Erkennung ([Anleitung](#beim-zappen-den-ton-aufheben)). Standardmäßig aus.

**v1.44.0 (29.12.2026):** Die Nachrichten-Pause spielt aus beliebig vielen MP3-Ordnern. Ein Titel kommt erst wieder dran, wenn alle einmal liefen, auch über einen Neustart hinweg.

**v1.43.0 (29.12.2026):** Die KI-Prüfung hält die Limits des kostenlosen Gemini-Tarifs ein und macht nach einer Pause von selbst weiter. OpenAI ist als Alternative einstellbar.

**v1.42.0 (29.12.2026):** Testlauf: Eine KI prüft, ob gelernte Werbe-Samples in Wirklichkeit Musik sind, mit Blindtest unter `/ki-test` ([Anleitung](#samples-von-einer-ki-prüfen-lassen-test)). Standardmäßig aus.

**v1.41.0 (28.12.2026):** Sender lassen sich in der Senderliste probehören: "Probe" spielt ihn, "STOP" holt den vorherigen zurück.

**v1.40.0 (27.12.2026):** `scripts/weltreise_csv.py` sucht Sender aus 16 fernen Ländern, testet sie und schreibt eine Datei für den CSV-Import.

**v1.39.0 (27.12.2026):** Senderlisten lassen sich als CSV-Datei importieren ("＋ Sender hinzufügen" → "CSV-Datei"), mit Vorschau vor dem Übernehmen. Vorhandene Sender bekommen dabei Land, Bundesland und Zusatzangaben.

**v1.38.0 (27.12.2026):** Updates per Knopfdruck auf der Webseite. Dafür einmal `./radiosabbelnich.sh update` und danach `./radiosabbelnich.sh install-updater` ausführen, ab dann reicht der Knopf. Außerdem sitzt "⚡ ZAPPEN!" groß direkt unter "Läuft gerade".

**v1.37.0 (27.12.2026):** In Pausen-MP3s nachgetragene Tags stehen 15 Minuten lang auf der Startseite.

**v1.36.0 (27.12.2026):** Auf Wunsch werden fehlende Tags in die MP3s der Nachrichten-Pause geschrieben (Vorgabe aus, braucht `NEWS_MP3_MODE=rw` in `.env`).

**v1.35.0 (27.12.2026):** Fehlen einer MP3 in der Nachrichten-Pause Album oder Jahr, werden sie wie bei Radiosongs online gesucht.

**v1.34.1 (27.12.2026):** Album und Jahr werden auch gefunden, wenn der Sender die Begleitband weglässt ("Bob Marley" statt "Bob Marley & The Wailers").

**v1.34.0 (27.12.2026):** Album und Jahr zum laufenden Song kommen jetzt zuerst von iTunes und stehen meist sofort da, MusicBrainz korrigiert sie bei Bedarf.

**v1.33.1 (27.12.2026):** Neue Symbole in der Karte "Läuft gerade": 📻 Sender, 📍 Standort, 🎵 Titel, 💿 Album.

**v1.33.0 (27.12.2026):** Reißt beim Hören über die Startseite die Verbindung ab, etwa unterwegs im Mobilfunk, verbindet sie sich von selbst neu.

**v1.32.0 (27.12.2026):** Lese-API für Statistik und Ereignisse ([Anleitung](docs/API.md#statistik-und-ereignisse-abholen-lese-api-v1)), mit eigenem Token und standardmäßig aus. Umschaltungen, Ausfälle, Neustarts und Hänger werden dafür einzeln aufgezeichnet, ebenso Aussetzer beim Hörer samt Geräteart und WLAN/Mobilfunk.

**v1.31.0 (26.12.2026):** Fernsteuer-API für Skripte und KI-Agenten ([Anleitung](docs/API.md)), standardmäßig aus. Das Radio lässt sich damit auch anhalten und fortsetzen.

**v1.30.3 (26.12.2026):** Bundesland ohne eingetragenes Land wird gespeichert (Land = DE). Sprache, Land und Bundesland haben beim Bearbeiten sichtbare Beschriftungen.

**v1.30.2 (25.12.2026):** Die installierte Web-App hat das RadioSabbelNich-Logo als Icon.

**v1.30.1 (25.12.2026):** DLNA-Geräte bekommen das RadioSabbelNich-Logo statt eines Platzhalters.

**v1.30.0 (23.12.2026):** Auf Wunsch finden VLC, Fernseher und AV-Receiver das Radio im Heimnetz von selbst ([DLNA](#im-heimnetz-automatisch-finden-dlna)).

**v1.29.0 (22.12.2026):** Lückenprüfung: die Statistik-Seite zeigt, welche Sender wie oft und wie lange still waren.

**v1.28.2 (21.12.2026):** `./radiosabbelnich.sh update` baut neu, wenn der Container älter ist als das Repo.

**v1.28.1 (19.12.2026):** Shellcheck-Prüfung auf GitHub läuft wieder.

**v1.28.0 (19.12.2026):** Statistik für Weihnachtslieder und ein grimmiger Tannenbaum auf dem Knopf "Weihnachten!".

**v1.27.0 (19.12.2026):** Weihnachtslieder überspringen (aus, im Zeitraum oder immer), Knopf "Weihnachten!", auf Wunsch Online-Prüfung bei Apple/iTunes.

**v1.26.0 (19.12.2026):** Standortprüfung: nachts werden alle Sender bei radio-browser.info nachgesehen, Abweichungen bei Land/Bundesland erscheinen als Vorschlag.

**v1.25.8 (19.12.2026):** Icecast-Vorrat wieder auf Standard (64 KB), der kleinere brachte in Chrome nichts.

**v1.25.7 (19.12.2026):** Kleinerer Icecast-Vorrat (32 KB): Senderwechsel sind früher zu hören.

**v1.25.6 (19.12.2026):** Schnellerer Wechsel auf gepufferte Sender: der erste Ton kommt sofort aus dem Puffer.

**v1.25.5 (19.12.2026):** Reste von Tailscale entfernt, Beispiele nennen jetzt die Netbird-Adresse.

**v1.25.4 (19.12.2026):** Senderwechsel auf einen erst teilweise gefüllten Vorpuffer bleibt nicht mehr sekundenlang stumm.

**v1.25.3 (12.12.2026):** [Umfrage](#umfrage): Wer nutzt RadioSabbelNich?

**v1.25.2 (12.12.2026):** [Screenshots](screenshot/README.md) der Oberfläche auf einer eigenen Seite.

**v1.25.0 (12.12.2026):** Elf weitere Sprachen (Nederlands, Plattdüütsch,
Čeština, Українська, Schwiizerdütsch, Norsk, Svenska, Suomi, العربية, 简体中文,
繁體中文), Arabisch mit gespiegelter Oberfläche.

**v1.24.0 (12.12.2026):** Sieben neue Sprachen (Dansk, Français, Español,
Italiano, Português, Polski, Türkçe), Sprachwahl mit Flaggen, Textknöpfe in
allen nicht-deutschen Sprachen, "Stumm" direkt unter dem Bedienpanel.

**v1.23.1 (10.12.2026):** Vier gleich große quadratische Neon-Knöpfe, Bedienpanel flacher.
Seit v1.23.0: Neon-Bilder für Radio/Player und Letzter/Nächster Sender
(letztere nur auf Deutsch), größere Knöpfe für VLC und Handy.
Seit v1.22.2: Bedienpanel bündig: vier Kästen ohne Lücke, der runde Knopf
sitzt im Mittelpunkt und knabbert die Innenecken an.
Seit v1.22.1: Der runde Mittelknopf zeigt Start (Dreieck) und Stop (Quadrat)
immer zusammen, die aktive Aktion hell.
Seit v1.22.0: Neues Bedienpanel auf der Startseite: Raster um einen runden
Start/Stop-Knopf, eigene Symbole für VLC und Handy.
Seit v1.21.0: "Parallel gepuffert" auf der Startseite: zeigt, was auf den
vorgepufferten Sendern läuft, ein Tipp schaltet direkt dorthin.
Seit v1.20.0: Sender-Gewichtung, "Zurück" nimmt den zuletzt gehörten Sender.
Seit v1.19.0: Config-Seite in fünf Reitern.
Seit v1.18.0: Sender-Infos in der Senderliste (Config-Seite, Standard: aus).
Seit v1.17.0 außerdem die Statistik-Seite 📊. Alle Änderungen: [CHANGELOG.md](CHANGELOG.md)

## Was ist RadioSabbelNich?

Ein kleiner Dienst für Leute, die Radio hören wollen, aber kein Gerede:
RadioSabbelNich hört mehrere Internetradio-Sender gleichzeitig für dich mit
und schaltet automatisch weiter, sobald irgendwo gesprochen wird — bei
Moderation, Nachrichten, Werbung und Jingles. Übrig bleibt (möglichst) nur
Musik.

**Was es macht:**

- erkennt Sprache laufend im Audio und zappt zum nächsten Sender, auf dem
  Musik läuft; wiederkehrende Werbespots und Jingles erkennt es am
  Audio-Fingerabdruck sofort wieder
- strahlt das Ergebnis per Icecast neu aus, hörbar im Heimnetz mit VLC, im
  Browser oder jedem anderen Streaming-Client
- zeigt im Web-Interface, was gerade läuft, wenn möglich mit Album und
  Erscheinungsjahr
- lässt auf Wunsch bestimmte Interpreten in Ruhe ("Hier wird nicht gezappt")
- kann während der Nachrichten eigene MP3s spielen und deine Musiksammlung
  als Player wiedergeben

## ⚠️ Nur privat, nur im eigenen Netz — kein öffentlicher Betrieb

**RadioSabbelNich ist ausdrücklich nicht für den öffentlichen Betrieb
gedacht.** Icecast-Port (8000) und Web-Interface-Port (5000) gehören
niemals direkt ins offene Internet (kein Port-Forwarding, kein
öffentlicher Reverse-Proxy) — RadioSabbelNich läuft immer nur im eigenen
vertrauten Heimnetz, erreichbar ausschließlich für Geräte in diesem
lokalen Netz. Zwei konkrete Gründe:

- **Ressourcen**: Ein offen erreichbarer Icecast-Mountpoint wird früher
  oder später gefunden (Scanner, Streaming-Aggregatoren, Hotlinking) —
  und dann zieht potenziell das halbe Internet unkontrolliert Bandbreite
  und Rechenzeit, ohne dass man das je wieder eingefangen bekommt.
- **Urheberrecht**: RadioSabbelNich streamt fremde, lizenzierte
  Radioprogramme neu aus. Für den privaten Eigenbedarf im eigenen
  lokalen Netz ist das eine Sache — öffentlich zugänglich gemacht, ist es
  eine unlizenzierte öffentliche Wiedergabe urheberrechtlich geschützter
  Inhalte. Es gibt reichlich Kanzleien, für die genau das ein
  Geschäftsmodell ist.

Web-Interface und Config-Seite haben zudem keinerlei Authentifizierung
(siehe unten) — ein weiterer Grund, warum "kurz mal öffentlich
erreichbar machen" keine gute Idee ist.

**Namensänderung:** Das Projekt hieß erst *RadioZapper*, dann kurz
*KeinSabbelRadio* und heißt jetzt *RadioSabbelNich* — dabei bleibt es.

## Umfrage

**Benutzt sonst noch jemand außer mir RadioSabbelNich?**

Beim ersten sichtbaren Besuch der Radio- oder Musikseite fragt das Radio einmal pro Installation, ob es sich melden darf. Unter **Konfiguration → System → Freiwillige Meldung** kannst du deine Wahl ändern und speichern. Die Wahl gilt für alle Browser, die dasselbe Radio bedienen. Sie bleibt in `data/usage/state.json` über Neustarts und Updates erhalten. Die eigenständige Android-App ist von dieser Umfrage ausgenommen.

- **Nein, danke** schaltet die Meldung aus. Auch ohne Antwort passiert nichts.
- **Nur einmal** bedeutet genau einen Sendeversuch. Danach kommt kein weiterer Ping, auch bei einem Verbindungsfehler. Hat das Radio schon einmal eine Meldung versucht, endet der tägliche Versand ohne zusätzlichen Ping.
- **Ja, täglich** erlaubt höchstens eine Meldung pro UTC-Tag, solange der Docker-Dienst läuft.

Das Radio meldet sich per HTTPS bei `radiosabbelnich.de/radio/aktiv`. Es sendet Meldeart, Ortsfreigabe, Programmversion, Tage seit der letzten bestätigten Meldung (höchstens 30, null bei der ersten) und ob die erste bestätigte Meldung mindestens 90 Tage zurückliegt. Keine Kennung, Sender, Titel oder Hördauer. Auch ein Radio ohne Zuhörer kann mitgezählt werden.

Nur mit einem zusätzlichen Häkchen schätzt der Server aus der Verbindungs-IP das Land und, soweit möglich, die Stadt oder Region. Wenn du bisher täglich gemeldet hast, läuft das nach dem Update ohne Ortsfreigabe weiter. Für einen einmaligen Ping musst du das Häkchen vor dem Senden setzen. Frühere Meldungen lassen sich keinem Ort mehr zuordnen. Die Schätzung kann den Internetanbieter oder das VPN treffen. Der Server verwendet dafür eine lokale Datenbank und speichert nur Tagessummen. Die IP wird nicht gespeichert, das Zugriffsprotokoll für diesen Pfad ist aus.

**Wie wird gezählt?** Für heute, die letzten 7 und die letzten 30 Tage soll jedes Radio pro Zeitraum nur einmal zählen. Dafür merkt es sich den Tag der letzten bestätigten Meldung. Ein einzelner Ping zählt nur so lange mit, wie sein Sendetag im Zeitraum liegt. Die Zahl der aktiven Radios ist eine Schätzung.

Die Ortsstatistik zählt dagegen jeden Ping. Ein täglich meldendes Radio kann dort in 30 Tagen bis zu 30-mal erscheinen. Der Server zählt Orte, Meldearten und Versionen getrennt. Bei kleinen Zahlen kann eine einzelne Meldung trotzdem auffallen.

Wenn du mir direkt etwas erzählen möchtest, freue ich mich auch über einen Kommentar in der Diskussion.

[github.com/Blarks-de/radiosabbelnich/discussions/1](https://github.com/Blarks-de/radiosabbelnich/discussions/1)

Gruß\
Jens aus Hamburg

## Inhaltsverzeichnis

- [Screenshots](screenshot/README.md)
- [Wie die Erkennung funktioniert](#wie-die-erkennung-funktioniert)
- [Umgang mit toten Sendern (Watchdog)](#umgang-mit-toten-sendern-watchdog)
- [Vorausschauendes Puffern & Playout-Delay](#vorausschauendes-puffern--playout-delay)
- [Nachrichten-Pause](#nachrichten-pause)
- [Player-Modus (Grundgerüst)](#player-modus-grundgerüst)
- [STT-Sprachfilter](#stt-sprachfilter)
  - [Mehrsprachigkeit: Sprache pro Sender](#mehrsprachigkeit-sprache-pro-sender)
  - [Automatische Sender-Sprach-Erkennung (`vosk_language_check.py`)](#automatische-sender-sprach-erkennung-vosk_language_checkpy)
  - [Nächtlicher Sender-Scan (WebUI-Feature)](#nächtlicher-sender-scan-webui-feature)
  - [Kalibrierungs-Wizard](#kalibrierungs-wizard)
  - [Konfiguration im Detail](#konfiguration-im-detail)
- [Song-Erkennung](#song-erkennung)
  - [Deutschsprachige Musik ausblenden](#deutschsprachige-musik-ausblenden)
  - [Manuelle Song-Kennzeichnung](#manuelle-song-kennzeichnung)
- [Sprache des Web-Interfaces](#sprache-des-web-interfaces)
- [Web-Interface](#web-interface)
  - [Beim Zappen den Ton aufheben](#beim-zappen-den-ton-aufheben)
  - [Trailer lernen (Probebetrieb)](#trailer-lernen-probebetrieb)
  - [Samples von einer KI prüfen lassen (Test)](#samples-von-einer-ki-prüfen-lassen-test)
  - [Im Heimnetz automatisch finden (DLNA)](#im-heimnetz-automatisch-finden-dlna)
  - [Fernsteuern per API](#fernsteuern-per-api)
  - [Statistik und Ereignisse per API abholen](#statistik-und-ereignisse-per-api-abholen)
  - [Medientasten und Sperrbildschirm](#medientasten-und-sperrbildschirm)
  - [Als App installieren (PWA)](#als-app-installieren-pwa)
- [Android-App (eigenständige Zweitumsetzung)](#android-app-eigenständige-zweitumsetzung)
- [Architektur](#architektur)
- [Setup](#setup)
  - [Wichtige `.env`-Variablen](#wichtige-env-variablen)
  - [HTTPS/TLS (optional)](#httpstls-optional)
- [Deploy-Befehle](#deploy-befehle)
  - [Logging](#logging)
  - [Automatische Prüfung (CI)](#automatische-prüfung-ci)
- [Automatische Update-Prüfung](#automatische-update-prüfung)
- [Bekannte Einschränkungen](#bekannte-einschränkungen)
- [Zukünftige Features](#zukünftige-features)
  - [Eigene Musik-Library & Kategorisierung (geplant)](#eigene-musik-library--kategorisierung-geplant)
  - [iOS-App (Idee, noch nicht terminiert)](#ios-app-idee-noch-nicht-terminiert)
- [Verwendete Open-Source-Software](#verwendete-open-source-software)
- [Lizenz](#lizenz)
- [⚠️ Private use only, local network only — no public deployment](#️-private-use-only-local-network-only--no-public-deployment)
- [Screenshots](screenshot/README.md)
- [How detection works](#how-detection-works)
- [Handling dead stations (watchdog)](#handling-dead-stations-watchdog)
- [Look-ahead buffering & playout delay](#look-ahead-buffering--playout-delay)
- [News break](#news-break)
- [Player mode (foundation)](#player-mode-foundation)
- [STT speech filter](#stt-speech-filter)
  - [Multi-language: language per station](#multi-language-language-per-station)
  - [Automatic station language detection (`vosk_language_check.py`)](#automatic-station-language-detection-vosk_language_checkpy)
  - [Nightly station scan (WebUI feature)](#nightly-station-scan-webui-feature)
  - [Calibration wizard](#calibration-wizard)
  - [Configuration in detail](#configuration-in-detail)
- [Song recognition](#song-recognition)
  - [Hiding German-language music](#hiding-german-language-music)
  - [Manual song tagging](#manual-song-tagging)
- [Web interface language](#web-interface-language)
- [Web interface](#web-interface-1)
  - [Keeping the audio when you zap](#keeping-the-audio-when-you-zap)
  - [Learning trailers (trial mode)](#learning-trailers-trial-mode)
  - [Having an AI check the samples (test)](#having-an-ai-check-the-samples-test)
  - [Automatic discovery on the home network (DLNA)](#automatic-discovery-on-the-home-network-dlna)
  - [Remote control API](#remote-control-api)
  - [Fetching statistics and events via API](#fetching-statistics-and-events-via-api)
  - [Media keys and lock screen](#media-keys-and-lock-screen)
  - [Installing as an app (PWA)](#installing-as-an-app-pwa)
- [Android app (separate second implementation)](#android-app-separate-second-implementation)
- [Architecture](#architecture)
- [Setup](#setup-1)
  - [Important `.env` variables](#important-env-variables)
  - [HTTPS/TLS (optional)](#httpstls-optional-1)
- [Deploy commands](#deploy-commands)
  - [Logging](#logging-1)
  - [Automatic checks (CI)](#automatic-checks-ci)
- [Automatic update check](#automatic-update-check)
- [Known limitations](#known-limitations)
- [Future features](#future-features)
  - [Own music library & categorization (planned)](#own-music-library--categorization-planned)
  - [iOS app (idea, not yet scheduled)](#ios-app-idea-not-yet-scheduled)
- [Third-Party Open Source Components](#third-party-open-source-components)
- [License](#license)

## Wie die Erkennung funktioniert

1. **Silero VAD** (neuronales Netz, spezialisiert auf Sprache-Erkennung)
   klassifiziert laufend ~1-Sekunden-Fenster des aktuellen Senders als
   Sprache oder Musik. Fällt VAD mal nicht (z.B. aus Umgebungsgründen),
   springt automatisch eine einfachere Signal-Heuristik ein
   (Zero-Crossing-Rate/Spektrale Flachheit/Energie-Modulation).
2. Hält die Sprache-Erkennung einige Sekunden am Stück durch, schaltet
   RadioSabbelNich reihum zum nächsten aktivierten Sender, bis wieder Musik
   läuft.
3. Parallel dazu läuft ein **Audio-Fingerprinting** (Shazam-artiges
   Constellation-Map-Verfahren): erkannte Sprache-Clips werden
   gehasht und mit einer SQLite-Datenbank bereits gehörter Clips
   verglichen. Ist ein Clip schon bekannt (z.B. ein wiederkehrender
   Werbespot oder Sender-Jingle), wird sofort umgeschaltet, ohne erst
   die volle Sprache-Erkennungszeit abzuwarten.

Beide Mechanismen sind nicht perfekt — dafür gibt's im Web-Interface
Korrektur-Knöpfe (siehe unten).

## Umgang mit toten Sendern (Watchdog)

Nicht jede Sender-URL bleibt dauerhaft abspielbar — importierte Listen
enthalten Karteileichen, und auch ein funktionierender Sender kann mal
minutenlang nichts liefern. Damit das nicht die ganze Wiedergabe anhält:

- Liefert der **aktuelle** Sender drei Analysefenster in Folge gar nichts,
  fliegt er für 5 Minuten aus der Rotation und RadioSabbelNich schaltet
  automatisch weiter (`STREAM_FAILURE_LIMIT`/`STATION_DEAD_COOLDOWN` in
  `radiosabbelnich.py`).
- Sendet der **aktuelle** Sender zwar weiter technisch einwandfrei Daten,
  aber 30 Sekunden am Stück nur noch Stille/Rauschen ("tote Luft" —
  senderseitiges Problem, real beobachtet), gilt das genauso als tot:
  gleiche Sperre, gleiches automatisches Weiterschalten
  (`SILENCE_DBFS_THRESHOLD`/`SILENCE_DURATION_LIMIT`).
- Stirbt ein **Hintergrund-Puffer**, wandert der Sender sofort auf dieselbe
  Sperrliste, statt im Sekundentakt neu verbunden zu werden.
- Gesperrte Sender werden beim automatischen Weiterschalten übersprungen
  und nicht gepuffert. Nach Ablauf der 5 Minuten bekommen sie automatisch
  wieder eine Chance — ein manueller Klick im Web-Interface hebt die
  Sperre sofort auf.

Ohne diesen Watchdog konnte ein einziger toter Sender den kompletten
Player anhalten: real passiert mit einer importierten DASH-URL, die
ffprobe beim Import korrekt als "hat Audio" durchwinkte, die ffmpeg aber
nicht dauerhaft abspielen kann — 3569 Reconnect-Versuche über 8,5
Stunden, Icecast-Mount die ganze Zeit weg.

## Sender-Gewichtung

Jeder Sender hat ein Gewicht von 0 bis 9 (Standard 0), einstellbar in der
Senderliste mit − / + oder unter "Bearbeiten" (`weight` in `stations.json`).
Ein Sender mit Gewicht w steht w+1-mal im Fahrplan: 0 = normal,
9 = zehnmal so häufig.

- Der Fahrplan ist eine feste Runde, kein Zufall. Die Plätze eines Senders
  sind gleichmäßig verteilt, er kommt nie zweimal direkt hintereinander.
- Haben alle Sender 0, geht es wie gewohnt alphabetisch reihum.
- Hielte ein Sender mehr als die Hälfte aller Plätze (bei wenigen aktiven
  Sendern möglich), kommt er nur jedes zweite Mal.
- Das Gewicht bestimmt, wie oft ein Sender drankommt, nicht wie lange: wird
  dort viel geredet, wird er trotzdem verlassen.
- Auf der Startseite steht neben gewichteten Sendern ein ★ mit der Zahl.

## Vorausschauendes Puffern & Playout-Delay

RadioSabbelNich hält die nächsten Sender des Fahrplans im
Hintergrund bereits am Laufen und puffert von jedem die letzten
`prebuffer_seconds` Sekunden vor (Default 10s, unter `/config`
einstellbar, wirkt sofort ohne Neustart). Das dient zwei Zwecken
gleichzeitig:

1. **Nahtloser Wechsel**: ein Wechsel zu einem vorgepufferten Sender
   (automatisch oder manuell) übernimmt die schon laufende Quelle sofort,
   statt neu zu verbinden — kein Reconnect-Ruckler.
2. **Hörer-Delay für die Sprache-Erkennung**: derselbe Puffer verzögert
   auch die Ausstrahlung des GERADE laufenden Senders um exakt
   `prebuffer_seconds`. Die Sprache-Erkennung (VAD/Heuristik/STT/
   Fingerprint) läuft dabei auf frisch eingetroffenem Audio, das der
   Hörer erst nach dieser Verzögerung bekommt — Moderation/Werbung kann
   dadurch VOR der Hörer-Ausgabe erkannt und weggeschaltet werden, statt
   erst danach. Kostet zusätzliche Bandbreite/CPU (ein zusätzlicher
   ffmpeg-Prozess pro gepuffertem Sender, parallel zum aktuellen; Default
   5 Sender × 10s ist auf haushaltsüblicher Hardware unkritisch).

Ein Wechsel übernimmt dabei die komplette Fenster-Reihe des Ziel-Puffers
auf einen Schlag — die Ausgabe läuft danach im selben Sekundentakt weiter
wie vorher, keine Lücke, kein doppelt gesendetes Audio, keine kumulative
Drift gegenüber der echten Zeit (verifiziert: das Delay ist konstant, es
wächst nicht mit jedem Zap).

**Einschränkung**: Trifft ein Wechsel einen Sender, der gerade NICHT
vorgepuffert ist (z.B. manueller Klick außerhalb der nächsten
`prebuffer_count` Sender in der Rotation, oder ein Notfall-Wechsel, weil
alle Puffer-Kandidaten selbst tot sind), läuft dieser Sender ohne Delay
weiter — sofortige Reaktion auf den Klick, aber ohne den
Vorausschau-Vorteil, bis der nächste Wechsel wieder einen vorgepufferten
Sender trifft. Ein lückenloser Übergang von 0 auf volle Verzögerung ist
ohne Zeitdehnung/Pitch-Manipulation nicht möglich, deshalb bewusst nicht
versucht.

**Nachrichten-Pause verschiebt sich entsprechend**: läuft der aktuelle
Sender gerade mit vollem Delay, kommt die Nachrichten-MP3 bis zu
`prebuffer_seconds` später beim Hörer an als die tatsächliche :00/:30 —
die Fensterlänge selbst (`window_minutes`) bleibt davon unberührt.

## Nachrichten-Pause

Zur vollen und halben Stunde verlesen praktisch alle Radiosender
Nachrichten. Statt dessen kann RadioSabbelNich für ein kurzes Zeitfenster
eine zufällige MP3 aus einem lokalen Ordner abspielen (z.B. eigene
Jingles/Musikstücke von einem SMB-Mount) — danach geht's automatisch
mit dem pausierten Sender weiter, ganz normal.

Konfiguriert wird das über den `news_break`-Block in `settings.json`,
einstellbar über die Karte "Musik in der Nachrichtenpause" im Reiter
"Pausen & Zappen" der Config-Seite (`/config`) oder direkt per API. Die Ordner
des Players sind davon getrennt (Karte "Musiksammlung (Player)"):

```json
"news_break": {
  "enabled": false,
  "mp3_folders": ["/app/news_mp3"],
  "window_minutes": 2.0,
  "enabled_hours": null,
  "ad_prebuffer_enabled": false,
  "ad_prebuffer_lead_seconds": 20.0,
  "require_speech_in_window": false,
  "speech_gate_window_minutes": 2.0,
  "speech_gate_streak": 3,
  "tag_missing": false
}
```

- **`enabled`** — Feature an/aus.
- **`mp3_folders`** — beliebig viele Container-interne Pfade (nicht die
  Host-Pfade!). Auf der Config-Seite im Ordner-Browser auswählen, "Ordner
  hinzufügen", speichern. ✕ entfernt nur den Eintrag, nie Dateien. Erlaubt ist
  alles unter `/app/news_mp3`, das ist der Host-Ordner `NEWS_MP3_FOLDER` aus
  `.env` (Änderung braucht einen Container-Neustart). Musik außerhalb davon
  geht nur, wenn dieser Ordner weiter oben ansetzt.
  - Unterordner zählen mit, bis zu 5 Ebenen tief. Überlappen sich Ordner, zählt
    jede Datei einmal.
  - Gespielt wird zufällig über alle Titel, eine Wiederholung gibt es erst,
    wenn alle einmal liefen. Der Stand liegt in `data/news_state/` und übersteht
    Neustarts.
  - Eingelesen wird im Hintergrund: beim Start, nach Änderungen und alle sechs
    Stunden.
  - Fehlende oder leere Ordner werden übersprungen, in der Liste markiert, im
    Log gemeldet und alle fünf Minuten neu geprüft. Ist keiner nutzbar, läuft
    das Radio weiter, und die Startseite weist darauf hin.
  - Der einzelne Ordner `mp3_folder` aus Versionen bis v1.43 wird automatisch
    der erste Eintrag.
- **`window_minutes`** — wie viele Minuten vor/nach :00 und :30 aktiv.
- **`enabled_hours`** — optional `[start, end]`, z.B. `[6, 22]` für "nur
  6–22 Uhr"; `null` = rund um die Uhr. Kein Übernacht-Wraparound (22–6
  wird nicht unterstützt).
- **`ad_prebuffer_enabled`** (standardmäßig AUS) —
  "Werbeblock nach der Pause überspringen (experimentell)" auf der
  Config-Seite. In den letzten `ad_prebuffer_lead_seconds` der laufenden
  Pause-MP3 verbindet sich RadioSabbelNich schon im Hintergrund mit dem
  pausierten Sender und hört mit, ohne es hörbar abzuspielen — läuft dort
  rechtzeitig wieder Musik statt eines Werbeblocks, steigt die Wiedergabe
  beim Pause-Ende direkt dort ein. Best-Effort, kein hartes Versprechen:
  ein Live-Radiostream lässt sich nicht vorspulen, läuft der Werbeblock
  länger als die Restzeit (oder liegt der Erkennungszeitpunkt zufällig
  genau auf einer kurzen Wortmeldung/einem Jingle), spielt er wie bisher
  live weiter.
- **`ad_prebuffer_lead_seconds`** — wie viele Sekunden vor dem
  (voraussichtlichen) Ende der Pause-MP3 das Hintergrund-Mithören
  beginnt (Default 20s, Bereich 1–120s). Die MP3-Dauer wird dafür beim
  Start jeder Pause-MP3 per `mutagen` gelesen — ist die Datei damit nicht
  lesbar, bleibt der Trigger für diese MP3 einfach inaktiv.
- **`require_speech_in_window`** (standardmäßig AUS) —
  "Pause nur bei erkannter Sprache starten (experimentell)" auf der
  Config-Seite. Ohne dieses Feature startet die Pause rein zeitbasiert,
  auch wenn der Live-Sender gerade noch Musik spielt. Mit aktiviertem
  Feature muss zusätzlich zum normalen Zeitfenster ein eigenes, meist
  engeres Toleranzfenster (`speech_gate_window_minutes`) erreicht UND
  `speech_gate_streak` Analysefenster am Stück als Sprache erkannt
  worden sein — sonst verstreicht das Zeitfenster einfach, die Pause
  fällt für diesen Termin aus. Wird automatisch umgangen (= altes
  Verhalten), wenn der Sabbelfilter deaktiviert ist.
- **`speech_gate_window_minutes`** — eigenes Toleranzfenster um :00/:30
  fürs Sprache-Gate (Default 2 Min., Bereich 0,1–15 Min.), unabhängig
  von `window_minutes` (das weiterhin nur steuert, wie lange die Pause
  nach dem Start MP3s nachlädt). Sollte nicht größer als `window_minutes`
  sein, sonst kann der Trigger überraschend spät greifen.
- **`speech_gate_streak`** — wie viele Analysefenster am Stück als
  Sprache erkannt werden müssen, bevor das Gate durchlässt (Default 3,
  Bereich 1–20).
- **`tag_missing`** (standardmäßig AUS) — trägt fehlende Angaben
  (Interpret, Titel, Album, Jahr) in die Pausen-MP3 ein, sobald sie zu Ende
  gespielt ist. Vorhandene Angaben werden nie geändert, Dateien nie
  umbenannt. Geschrieben wird nur, was MusicBrainz beantwortet hat, und nicht
  bei Live-, Unplugged- oder Akustikfassungen. Der Ordner ist ab Werk nur
  lesend eingebunden: `NEWS_MP3_MODE=rw` in `.env` eintragen, dann
  `docker compose up -d radiosabbelnich`. Was ergänzt wurde, steht 15 Minuten
  lang auf der Startseite (höchstens die letzten drei Dateien) und im Log.

Alternativ direkt per API setzen (z.B. für Skripte):
```bash
curl -X POST http://<host>:5000/api/config/settings \
     -H 'Content-Type: application/json' \
     -d '{"news_break_enabled": true, "news_break_window_minutes": 2}'
```

Ein Zeitfenster wird höchstens einmal betreten — läuft eine MP3 kürzer als
das restliche Fenster, wird automatisch eine weitere zufällige MP3
nachgeladen (kein Repeat direkt hintereinander, sofern der Ordner mehr als
eine Datei enthält), bis `window_minutes` abgelaufen ist. Die gerade
laufende MP3 wird dabei **immer bis zu ihrem Ende gespielt**, auch wenn
`window_minutes` währenddessen abläuft — die Pause dauert dadurch im
Zweifel etwas länger als eingestellt, statt eine MP3 mittendrin
abzuwürgen. Erst danach geht's automatisch zurück zum pausierten Sender.
Ein manueller Sender-Wechsel
während der Pause bricht sie sofort ab (eigene Entscheidung schlägt
Automatik, wie überall sonst in RadioSabbelNich auch). Während der Pause
pausiert auch die automatische Sprache-Erkennung (VAD/Heuristik/
Fingerprint) — die MP3 selbst enthält u.U. Sprache, das soll nicht als
"Moderation" auf dem eigentlichen Sender fehlgedeutet werden. Auf der
Radio-Startseite zeigt eine Tag-Anzeige (per mutagen,
format-übergreifend) währenddessen Titel/Interpret/Album/Jahr der
laufenden MP3 statt nur des Dateinamens — Details siehe "Player-Modus"
unten (dieselbe Anzeige, gleiches Fallback-Verhalten).

## Player-Modus (Grundgerüst)

Erster Umsetzungsschritt der unten unter "Zukünftige Features"
beschriebenen Musik-Library-Idee: ein **eigenständiger, persistierter
Modus** neben dem normalen Radio-Betrieb — oben auf der Radio- UND der
Player-Seite per gut sichtbarem Umschalter ("📻 Radio" / "🎵 Player")
wechselbar (intern, in `settings.json`/Code, heißt der Modus `music`).
Im Player-Modus ist die
komplette automatische Erkennung (VAD/Heuristik/STT/Fingerprint) aus,
nicht nur pausiert — es läuft ausschließlich lokale Musik, nichts wird
analysiert. Der Modus übersteht einen Container-Neustart (in
`settings.json` gespeichert) und startet dabei außerdem
**automatisch die Wiedergabe** (erster Track des ersten Ordners),
sowohl nach einem Neustart mit bereits gespeichertem Player-Modus als
auch bei einem manuellen Wechsel Radio→Player.

Auf der eigenständigen Seite `/musik` ("🎵 Player"):

- Die ausgewählten Musik-Ordner werden angezeigt, und zwar als **echte
  Host-Pfade** (serverseitig aus dem Container-Pfad zurückübersetzt, per
  `MUSIC_LIBRARY_FOLDER` aus `.env`). Ein Knopf "Pfad ändern" führt zur
  Ordnerliste auf der Config-Seite (siehe unten).
- Zwei Gruppen von Buttons, "Kategorien" (schnell/langsam/rock/klassik)
  und "Favoriten" (Queen/Pavarotti) — aktuell reine Platzhalter ohne
  Funktion, echte Filterung (Kategorien auf Metadaten/Tags wie BPM/Genre,
  Favoriten auf den Künstler-Tag) kommt erst mit dem Musik-Scan (Phase 1
  der Roadmap unten).
- Ein großer Play/Stop-Button und Zurück/Nächster — spielt die Musikdateien
  aller Ordner samt Unterordnern (bis zu 5 Ebenen tief): die Ordner in der
  Reihenfolge der Liste, darin alphabetisch, endlos im Kreis, bis Stop
  gedrückt wird. Überlappen sich Ordner, zählt jede Datei einmal.
  Dieser eine Button ist
  auch der einzige sichtbare Knopf fürs tatsächliche Zuhören: ein
  unsichtbares `<audio>`-Element (ohne eigene Bedienleiste) folgt
  automatisch dem Wiedergabestatus.
- Kein Banner-Bild auf dieser Seite — aufgeräumtere
  eigenständige Optik statt der Radio-Seiten-Elemente.
- **Tag-Anzeige**: unter dem Dateinamen/Fortschritt
  ("Track (i/total)") zeigt eine zweite/dritte Zeile die per mutagen
  ausgelesenen Metadaten — "Interpret – Titel" und "Album (Jahr)",
  format-übergreifend (MP3, FLAC, OGG, M4A/AAC, WAV, APE). Kein Titel-Tag
  vorhanden → Dateiname als Fallback; fehlt Album/Jahr, entfällt die
  zweite Zeile komplett statt Platzhaltern wie "Album: –". Dieselbe
  Anzeige läuft auf der Radio-Startseite mit, sobald eine
  Nachrichten-Pause-MP3 läuft (siehe "Nachrichten-Pause" oben).

Die Ordner stehen auf der Config-Seite in der Karte "Musiksammlung (Player)"
(`music_library.paths` in `settings.json`): im Ordner-Browser auswählen, "Ordner
hinzufügen", speichern. ✕ entfernt nur den Eintrag, nie Dateien. Erlaubt ist alles
unter `/app/music_library`, das ist der Host-Ordner `MUSIC_LIBRARY_FOLDER` aus
`.env`. Der einzelne Ordner aus Versionen bis v1.45 wird automatisch der erste
Eintrag.

Eingelesen wird im Hintergrund, wie bei der Nachrichten-Pause. Direkt nach einer
Änderung wartet der Player bis zu 30 Sekunden darauf. Fehlende oder leere Ordner
werden übersprungen und in der Liste markiert.

Die Liste der Nachrichten-Pause ist davon unabhängig, auch wenn beide auf dieselbe
Sammlung zeigen.

## STT-Sprachfilter

Silero VAD/die Signal-Heuristik erkennen "ist hier eine menschliche
Stimme" — auch gesungene Musik zählt da oft fälschlich mit. Der
STT-Sprachfilter (`stt_filter.py`) hört stattdessen per Speech-to-Text
mit, ob gerade *zusammenhängender Text in der erwarteten Sprache* zu
erkennen ist, und liefert das als zusätzliches Signal für die
Switch-Entscheidung.

Zwei austauschbare Engines, nie gleichzeitig geladen:

- **Vosk** — kleines Kaldi-Modell, leichtgewichtig und auch auf einem
  Raspberry Pi gut nutzbar. Braucht ein eigenes Modell **pro Sprache**.
- **Whisper** (über `faster-whisper`) — genauer, aber deutlich
  ressourcenhungriger, selbst als "tiny"-Modell. Ein einziges geladenes
  Modell deckt beliebig viele Sprachen ab (der Sprachcode wird nur pro
  Analyse mitgegeben) — bei Whisper kostet eine zusätzliche Sprache also
  kein zusätzliches RAM.

### Mehrsprachigkeit: Sprache pro Sender

Welche Sprache für einen Sender geprüft wird, lässt sich **direkt am
Sender** in der Senderliste auf der Config-Seite festlegen (Dropdown
"Sprache" beim Bearbeiten/Anlegen, Sprach-Badge in der normalen
Sender-Zeile) — seit 2026-08-29, davor ging das nur über die Sender-
**Kategorie**. Ohne eigene Auswahl ("Standard") fällt ein Sender weiter
auf die Kategorie-Zuordnung zurück (siehe "🏷 Kategorie-Sprachen" unten)
und danach auf Deutsch — bestehende, rein über Kategorien konfigurierte
Installationen laufen dadurch unverändert weiter. Auf der Config-Seite
gibt es dafür zwei Abschnitte unterhalb von "🗣 STT-Sprachfilter":

- **🌐 STT-Sprachen** — legt an, welche Sprachen überhaupt zur Verfügung
  stehen: Sprachcode (Freitext, z.B. `en`, `fr` — keine feste Liste, da
  Vosk-Modelle ohnehin selbst besorgt werden müssen), bei Engine "Vosk"
  ein Modellpfad, plus eine (empirisch zu ermittelnde, siehe unten)
  Konfidenz-Schwelle. Ein bereits vorhandener Sprachcode wird beim
  erneuten Eintragen aktualisiert statt doppelt angelegt. Jede Zeile
  zeigt zusätzlich den Ladezustand (✅ geladen / ⚠ Fehlermeldung / noch
  nicht geladen) — bei Vosk wird jedes Sprachmodell erst **lazy** beim
  ersten tatsächlichen Sample geladen, nicht schon beim Speichern. Nur
  hier angelegte Sprachcodes stehen im Sender-Dropdown und in der
  Kategorie-Sprachen-Tabelle zur Auswahl.
- **🏷 Kategorie-Sprachen** — ordnet jeder der festen Kategorien eine der
  oben angelegten Sprachen zu, als Fallback für Sender ohne eigene
  Sprachauswahl. Kategorien ohne Auswahl gelten als Deutsch (`de`).

Bei Vosk sind aus RAM-Gründen (siehe schwache Hardware/Pi) nie mehr als
**2 Sprachmodelle gleichzeitig** geladen — bei mehr konfigurierten
Sprachen wird das am längsten ungenutzte automatisch verdrängt (LRU) und
beim nächsten Bedarf neu geladen. Wechselt ein Sender die erwartete
Sprache (z.B. durch einen Senderwechsel), wird ein noch nicht
abgelaufener STT-Befund der VORHERIGEN Sprache verworfen statt
fälschlich weiterverwendet.

**Neue Sprachen per Knopfdruck herunterladen (seit 2026-08-29)**: unter
"🌐 STT-Sprachen" gibt es einen Dropdown mit bekannten Vosk-Modellen
(kuratierte Liste in `python/vosk_catalog.py`, klein/groß pro Sprache,
Original-Quelle [alphacephei.com/vosk/models](https://alphacephei.com/vosk/models))
plus einen "⬇️ Herunterladen"-Knopf — Download, Entpacken und Eintragen
laufen komplett automatisch, **kein Konsolenzugriff nötig**. Ein
Fortschrittsbalken zeigt MB/Prozent während des Downloads. Die
Konfidenz-Schwelle wird dabei zunächst mit einem Platzhalter (0.6)
angelegt — siehe Kalibrierungs-Wizard unten, um sie wie bei de/en
empirisch einzumessen. Landet unter dem beschreibbaren Sammel-Mount
`VOSK_MODELS_FOLDER` (Default `./data/vosk-models`, siehe
`docker-compose.yml`) — anders als bei `VOSK_MODEL_FOLDER`/`_EN` unten
braucht eine weitere Sprache hier **keine** zusätzliche
`docker-compose.yml`-Zeile oder einen Neustart mehr. Beim Löschen einer
so heruntergeladenen Sprache steht zusätzlich zu "Nur Eintrag entfernen"
die Option "+ Dateien löschen" zur Verfügung, um den Plattenplatz
wirklich freizugeben.

**Manuell mounten** (Fallback für Modelle außerhalb des Katalogs, oder
für den ursprünglichen, weiterhin unterstützten Weg): der mitgelieferte
`VOSK_MODEL_FOLDER`-Mount in `docker-compose.yml` deckt genau EIN Modell
ab (Default: Deutsch, `/app/vosk-model-de`). Für eine weitere Sprache
selbst eine zusätzliche Zeile in `docker-compose.yml` ergänzen, z.B.:

```yaml
      - ${VOSK_MODEL_FOLDER_EN:-./data/vosk-model-en}:/app/vosk-model-en:ro
```

und den resultierenden Container-Pfad (`/app/vosk-model-en`) als
Modellpfad bei "🌐 STT-Sprachen" eintragen — danach `docker compose up -d
--build radiosabbelnich`, damit der neue Mount aktiv wird. Diese Route
mountet read-only, ein "Dateien löschen"-Knopf gibt es für so eingetragene
Sprachen deshalb bewusst nicht (siehe oben).

### Automatische Sender-Sprach-Erkennung (`vosk_language_check.py`)

Statt jeden Sender von Hand in der Senderliste zu taggen (siehe
"Mehrsprachigkeit: Sprache pro Sender" oben), lässt sich das per Skript
automatisch ermitteln: `vosk_language_check.py` hört bei jedem Sender kurz
mit (Standard 30s, per ffmpeg wie beim Sender-Import) und prüft die
Aufnahme gegen alle unter "🌐 STT-Sprachen" konfigurierten Sprachen. Nur
bei einem klaren Sieger (deutlich mehr Treffer als jede andere Sprache)
wird der Sender getaggt — bei zu wenig Sprachanteil im Zeitfenster oder
knappem Ergebnis bleibt er unangetastet ("unklar"), statt falsch zu raten.

```bash
docker exec radiosabbelnich python3 vosk_language_check.py              # nur Report, ändert nichts
docker exec radiosabbelnich python3 vosk_language_check.py --apply      # übernimmt eindeutige Treffer
```

Wichtigste Optionen: `--apply` schreibt tatsächlich (ohne dieses Flag nur
ein JSON-Report unter `/app/logs/vosk_language_check_report.json`, landet
über den `logs/`-Mount unter `data/logs/` auf dem Host); `--all` prüft
auch bereits getaggte Sender erneut (ohne zusätzliches `--force` werden
bestehende Tags dabei trotzdem nie überschrieben — eine manuelle
Zuordnung gilt als bewusste Entscheidung); `--include-disabled` bezieht
auch deaktivierte Sender mit ein (Default: nur die, die gerade in der
Rotation sind — bei vielen unsortiert importierten Sendern kann das die
Laufzeit deutlich verlängern); `--category`/`--limit`/`--languages`
grenzen weiter ein; `--capture-seconds`/`--concurrency` steuern
Aufnahmedauer bzw. wie viele Sender gleichzeitig geprüft werden (niedriger
als beim Sender-Import, weil hier zusätzlich STT-Rechenlast anfällt, die
sich den Container mit dem laufenden Hauptloop teilt).

**Reload nach `--apply`**: das Skript schreibt direkt in `stations.json`,
läuft aber als SEPARATER Prozess ohne Zugriff auf den In-Memory-Zustand
des Hauptloops (`SwitcherState`) — nach erfolgreich übernommenen Sprachen
stößt es deshalb automatisch einen Reload über die lokale Config-API an
(intern, `localhost:5000`, funktioniert unabhängig davon, ob HTTPS aktiv
ist). Best-Effort: ist die WebUI gerade nicht erreichbar (z.B.
`--webui-port 0` oder mitten in einem Neustart), bleiben die bereits
geschriebenen Änderungen bis zum nächsten ohnehin fälligen Reload liegen —
kein Datenverlust, nur verzögerte Wirkung, das Skript meldet das am Ende
deutlich.

### Nächtlicher Sender-Scan (WebUI-Feature)

Alternative zu `vosk_language_check.py` oben, direkt in die WebUI
integriert statt per `docker exec`: der Abschnitt "🌙 Nächtlicher
Sender-Scan" auf der Config-Seite erkennt automatisch die gesprochene
Sprache je Sender per **Whisper** (`faster-whisper`, bereits im Image
enthalten) — im Unterschied zu Vosk braucht das **kein
sprachspezifisches Modell**, jede Sprache, die Whisper kennt, wird ohne
zusätzlichen Download erkannt. Standardmäßig **deaktiviert** wie jedes
neue Feature hier.

Ablauf pro Sender: per ffmpeg verbinden, mit dem bestehenden Silero-VAD
(`speech_detector.py`, dasselbe wie im Live-Betrieb) nur die tatsächlich
sprachhaltigen Fenster sammeln, bis genug zusammenhängende Sprache
zusammengekommen ist (Default 25s) oder eine Kappungszeit erreicht wird
(Default 150s) — danach schätzt Whisper die Sprache samt Konfidenz. Drei
mögliche Ergebnisse, keines davon ein Fehlschlag:

- **Sprache erkannt** (z.B. "Englisch (87%)")
- **Vorwiegend Musik, keine Sprache erkannt** — der Sender liefert Audio,
  aber im Zeitfenster kam nicht genug zusammenhängende Sprache zusammen
  (typisch für musiklastige Sender)
- **Nicht erreichbar** — der Stream lieferte in der gesamten Wartezeit
  überhaupt kein Audio

**Nichts wird automatisch scharf geschaltet.** Jeder Fund landet als
Vorschlag in einer eigenen Tabelle unterhalb der Einstellungen ("Sender",
"Ergebnis", Übernehmen/Verwerfen) — erst ein bewusster Klick auf
"Übernehmen" setzt das `language`-Feld des Senders (siehe
"Mehrsprachigkeit: Sprache pro Sender" oben) und löst denselben
Reload-Mechanismus wie beim manuellen Setzen aus.

**Konfiguration**: Zeitfenster (Default 02–05 Uhr — ein automatischer
Lauf startet höchstens einmal pro Kalendertag, sobald das Fenster
erreicht ist), Whisper-Modellgröße, Kappungszeit/Mindest-Sprachanteil pro
Sender, Anzahl gleichzeitig geprüfter Sender (Default **1**, bewusst
strikt sequenziell — dieser Job läuft unbeaufsichtigt und teilt sich den
Host mit dem laufenden Hauptloop, siehe ARCHITECTURE.md für die
Ressourcen-Abwägung). Der "🌙 Jetzt scannen"-Knopf funktioniert jederzeit,
unabhängig vom Zeitfenster.

**Deckt seit 2026-08-29 die komplette Senderliste ab** (vorher nur
aktive Sender) — geprüft werden alle Sender ohne eigenes `language`-Feld,
**aktive immer zuerst**, erst danach deaktivierte (die meisten davon nie
bewusst deaktiviert, sondern nur nie geprüft, z.B. nach einem
Sender-Import). Innerhalb dieser beiden Gruppen gilt weiterhin "am
längsten nicht/nie gescannt zuerst". Bei mehreren hundert Sendern zieht
sich ein erster kompletter Durchlauf über mehrere Nächte — der
Fortschritt (`night_scan.scanned_at`) übersteht das problemlos, ein
Nacht-Fenster macht beim nächsten Mal einfach dort weiter, wo das
vorherige aufgehört hat. Eine Fortschrittszeile über der
Vorschlags-Tabelle zeigt "X von Y aktiven, Z von W deaktivierten Sendern
bisher erfasst". Bereits zugeordnete Sender werden nie erneut geprüft.
Vorschläge für deaktivierte Sender erscheinen in derselben Tabelle wie
die für aktive (mit Status-Spalte "aktiv"/"deaktiviert") — Übernehmen
setzt dabei **nur** die Sprache, das Freischalten eines Senders bleibt
eine bewusst getrennte, manuelle Entscheidung über die normale
Sender-Liste.

### Kalibrierungs-Wizard

Statt `confidence_threshold` blind zu raten, gibt es auf der Config-Seite
unterhalb von "🏷 Kategorie-Sprachen" den Abschnitt "🧪
Schwellwert-Kalibrierung" — er reproduziert dieselbe Methode, mit der
ursprünglich der Deutsch-Default (0.75) hergeleitet wurde (siehe oben),
nur geführt statt manuell aus den Logs abgelesen:

1. Sprachcode eintragen (bei Vosk muss die Sprache vorher mit Modellpfad
   unter "🌐 STT-Sprachen" angelegt sein, bei Whisper nicht nötig) und
   "🧪 Kalibrierung starten" klicken. Voraussetzung: STT-Filter und
   Sabbelfilter sind aktiv (sonst sampelt STT gar nicht, siehe oben).
2. Manuell auf der Player-Seite einen Sender mit garantiert echtem
   Sprachtext dieser Sprache anschalten (z.B. eine Nachrichtenwelle) und
   ein paar Minuten laufen lassen — die Wizard-Seite zeigt die Sample-Zahl
   sowie Konfidenz-Minimum/Maximum/Mittelwert live (Poll alle 2s).
3. Auf "🎵 Musik-Stufe" umschalten und manuell auf einen Musiksender
   derselben Sprache wechseln, erneut ein paar Minuten sammeln lassen.
4. Sobald beide Stufen Samples haben, erscheint ein Vorschlag (Grenze
   zwischen dem höchsten gemessenen Musik-Wert und dem niedrigsten
   gemessenen Sprache-Wert, mit Sicherheitsmarge Richtung Sprache-Seite)
   — "Übernehmen" speichert ihn direkt als `confidence_threshold` der
   Sprache. Trennen sich Sprache und Musik im gemessenen Sample NICHT
   sauber (Überlappung), zeigt der Vorschlag eine Warnung statt ihn
   unkommentiert zu übernehmen — dann helfen meist mehr Samples oder ein
   anderer Test-Sender.

Samples, bei denen STT gar keinen Text erkannt hat (Pause/Jingle/
Werbeblock während der Sprache-Stufe, reine Instrumentalpassage während
der Musik-Stufe), zählen NICHT in die Statistik — leerer Text bedeutet
"kein Urteil gebildet", nicht "mit niedriger Konfidenz erkannt". Wichtig
bei der Senderwahl für die Musik-Stufe: viele kommerzielle Radiosender
haben erheblichen gesprochenen Anteil (Werbung, Moderation zwischen
Songs) — das kann trotzdem zu einer unsauberen Trennung führen, auch
ganz ohne Erkennungsfehler. Ein Sender mit möglichst wenig Wortanteil
liefert bessere Ergebnisse.

**Wichtig**: Die Kalibrierung schaltet selbst NICHTS um — welcher Sender
gerade läuft, entscheidet ausschließlich die Player-Seite. Während einer
laufenden Kalibrierung ist außerdem die automatische Sender-Umschaltung
komplett pausiert (nicht nur für die Kalibrierungs-Sprache), damit ein
durch die erzwungene Test-Sprache verfälschtes STT-Ergebnis nicht mitten
in der Kalibrierung einen Wechsel auslöst — der laufende Sender bleibt
also stehen, bis die Kalibrierung beendet wird.

### Konfiguration im Detail

Konfiguriert wird das über den `stt_filter`-Block in `settings.json`
(Sprachen selbst über `set_stt_language()`/`delete_stt_language()`
verwaltet, nicht direkt im Block editieren):

```json
"stt_filter": {
  "enabled": false,
  "engine": "vosk",
  "whisper_model_size": "tiny",
  "sample_interval_seconds": 8.0,
  "combine_mode": "and",
  "languages": {
    "de": {"vosk_model_path": "/app/vosk-model-de", "confidence_threshold": 0.75}
  },
  "category_languages": {}
}
```

- **`enabled`** — Feature an/aus.
- **`engine`** — `"vosk"` oder `"whisper"`, gilt GLOBAL für alle
  konfigurierten Sprachen gleichzeitig (siehe oben, warum nie beide
  gemischt werden).
- **`whisper_model_size`** — z.B. `"tiny"`, `"base"` (siehe
  faster-whisper-Dokumentation für weitere Größen), ebenfalls global.
  Modelle werden beim ersten Gebrauch automatisch von HuggingFace geladen
  und in einem dauerhaften Volume zwischengespeichert (kein manueller
  Download nötig, braucht aber beim ersten Aktivieren Internetzugriff und
  etwas Zeit).
- **`sample_interval_seconds`** — wie oft ein kurzer Clip (ca. 3s) zur
  Analyse genommen wird. Läuft kontinuierlich im Hintergrund, unabhängig
  vom aktuellen VAD-Ergebnis (blockiert den Hauptloop nie).
- **`languages.<code>.vosk_model_path`** — Container-interner Pfad (nicht
  der Host-Pfad!) zu einem entpackten Vosk-Modell dieser Sprache, siehe
  oben. Für Deutsch gibt es passende Modelle unter
  [alphacephei.com/vosk/models](https://alphacephei.com/vosk/models) —
  `vosk-model-small-de-0.15` (~45 MB) für schwache Hardware/Pi,
  `vosk-model-de-0.21` (~1 GB) für mehr Genauigkeit; für andere Sprachen
  auf derselben Seite nach dem passenden Modell suchen.
- **`languages.<code>.confidence_threshold`** — ab welcher
  (Best-Effort-)Konfidenz ein Sample als "zusammenhängender Text in
  dieser Sprache" gilt. Der de-Default (0.75) ist **empirisch gemessen**,
  nicht geraten: 10 Live-Clips von Deutschlandfunk (Sprache) lagen nie
  unter 0.83 Konfidenz, 30 Live-Clips von drei Schlager-Sendern (gesungene
  deutsche Musik) im Schnitt bei 0.38 — 0.75 liegt mit Sicherheitsabstand
  unter dem Sprache-Minimum. Für jede weitere Sprache gilt dieselbe
  Methode: ein paar Minuten gegen einen bekannten Sprache- UND einen
  bekannten Musik-Sender dieser Sprache mithören, erkannte
  Texte/Konfidenzwerte landen dafür in `logs/radiosabbelnich.log`.
- **`category_languages`** — Kategorie → Sprachcode (siehe oben), über
  die Tabelle "🏷 Kategorie-Sprachen" gepflegt. Nur Fallback für Sender
  ohne eigene Sprache — siehe `language`-Feld pro Sender in
  `stations.json`, gepflegt über das Sprache-Dropdown in der Senderliste.
- **`combine_mode`** — wie das STT-Ergebnis mit VAD/Heuristik verknüpft
  wird: `"and"` (Default) verlangt, dass beide "Sprache" sagen — das
  lässt einen Großteil in dieser Sprache gesungener Musik (VAD ja, STT
  erkennt meist keinen zusammenhängenden Text) korrekt als Musik
  durchgehen. **Kein Allheilmittel**: bei klar/langsam gesungenem
  deutschem Schlager erkennt Vosk gelegentlich kurze, grammatisch
  plausible Wortfetzen mit hoher Konfidenz (bei obigem Test ~20% der
  Schlager-Clips trotz Schwelle 0.75) — UND reduziert Fehl-Switches auf
  gesungene Musik deutlich, verhindert sie aber nicht zu 100%. `"or"`
  reicht, wenn eines der beiden Signale "Sprache" sagt — fängt mehr echte
  Moderation, aber wieder anfälliger für denselben Gesangs-Fall.

Modell nicht gefunden oder Ladefehler → nur die betroffene Sprache bleibt
wirkungslos (Log-Meldung, Ladezustand auch auf der Config-Seite pro
Sprache sichtbar), RadioSabbelNich läuft mit den übrigen Sprachen/Sendern
normal weiter. Ein Absturz der Engine bei einem einzelnen Sample
überspringt nur diesen einen Sample, nicht den Hauptprozess.

## Song-Erkennung

Erkennt laufende Musik per lokalem Chromaprint-Fingerprint-Cache (Phase 1)
und identifiziert unbekannte Songs optional per AcoustID-Cloud-Lookup
(Phase 2, [acoustid.org](https://acoustid.org), dauerhaft kostenlos —
ersetzt seit 2026-09 das frühere AudD, dessen Kontingent verbraucht war und
für das es kein Abo mehr gab). Default AUS wie jedes neue Feature, nur über
`settings.json`/die `/api/config`-API aktivierbar (kein Schalter auf der
Config-Seite) — Ausnahmen sind `skip_german_enabled` und die
`auto_language_*`-Werte, siehe unten.

Läuft nur im Radio-Modus, während gerade Musik erkannt wird: alle
`interval_seconds` wird ein `snippet_seconds` langes Sample per `fpcalc`
(Chromaprint, siehe Dockerfile) gefingerprintet und gegen den lokalen Cache
geprüft — Songwechsel-Erkennung vergleicht zuerst gegen den zuletzt
gesehenen Song desselben Senders, ein DB-Abgleich läuft nur bei
tatsächlichem Wechsel. Kennt der lokale Cache den Song noch nicht UND ist
`acoustid_lookup_enabled` (siehe unten) aktiv, identifiziert AcoustID ihn
anhand desselben Chromaprint-Fingerprints (in dem für AcoustID nötigen
Format); bei Erfolg landen Titel/Interpret UND — falls von AcoustID
mitgeliefert — Album/Erscheinungsjahr/Länge sowohl im lokalen Cache als
auch — solange der Song weiterläuft — in der "Jetzt läuft"-Anzeige auf der
Player-Seite (zweite Zeile, "Album (Jahr) · m:ss", gleiches Anzeigeformat
wie bei News-Pause/Musiksammlung, dort ohne die Längenangabe). Album/Jahr/
Länge sind optional — nicht jeder AcoustID-Treffer liefert alle drei, die
Anzeige zeigt dann nur, was vorhanden ist.

```json
"song_recognition": {
  "enabled": false,
  "interval_seconds": 45.0,
  "snippet_seconds": 11.0,
  "similarity_threshold": 0.65,
  "acoustid_lookup_enabled": false,
  "skip_german_enabled": false,
  "auto_language_detect_enabled": false,
  "auto_language_whisper_model_size": "small",
  "auto_language_min_confidence": 0.8
}
```

- **`enabled`** — Feature an/aus (lokales Fingerprinting, Phase 1).
- **`interval_seconds`** — wie oft (in Sekunden Musikwiedergabe) ein neues
  Sample genommen wird.
- **`snippet_seconds`** — Länge des Samples. Nur beim Prozessstart wirksam
  (ändert die Größe eines internen Ringpuffers) — eine Änderung über
  `/config` braucht einen Container-Neustart, anders als die übrigen Werte
  hier.
- **`similarity_threshold`** — ab welcher Chromaprint-Ähnlichkeit (0.0-1.0)
  zwei Samples als derselbe Song gelten. Der Default (0.65) ist ein
  **Platzhalter**, noch nicht gegen echtes Stream-Audio kalibriert (siehe
  `SESSION.md`) — vor produktivem Verlass darauf empfiehlt sich dieselbe
  Methode wie beim STT-Schwellwert oben: einige Samples desselben Songs
  UND verschiedener Songs sammeln, den beobachteten Abstand in den Logs
  prüfen.
- **`acoustid_lookup_enabled`** — AcoustID-Cloud-Lookup bei Cache-Miss
  an/aus (Phase 2). Eigener Schalter, UNABHÄNGIG von `enabled` oben — auch
  wenn AcoustID kostenlos ist, sollen Cloud-Requests nicht überraschend
  starten, nur weil Phase 1 schon läuft. Greift nur, zusätzlich zu
  `enabled=true`, wenn auch `ACOUSTID_API_KEY` in `.env` gesetzt ist
  (kostenloser Key unter [acoustid.org/new-application](https://acoustid.org/new-application))
  — fehlt der Key, bleibt es bei Phase 1 (kein Absturz). Ein fester
  interner Mindestabstand zwischen Cloud-Anfragen (60s) hält zusätzlich
  Distanz zu AcoustIDs Fair-Use-Limit (3 Anfragen/Sekunde), falls
  `similarity_threshold` in der Praxis zu locker/streng greift.
- **`skip_german_enabled`** — überspringt automatisch als deutschsprachig
  markierte Songs (siehe "Deutschsprachige Musik ausblenden" unten).
  Eigener Schalter, UNABHÄNGIG von `enabled`/`acoustid_lookup_enabled` oben
  — wer nur die Wiedererkennung/Anzeige nutzen will, soll nicht überraschend
  Sender übersprungen bekommen. Eigene Karte "🇩🇪 Deutsche Songs überspringen"
  auf der Config-Seite, Reiter "Pausen & Zappen".
  Aktueller Status steht außerdem als eigene Zeile im Startup-Log
  ("🇩🇪 Deutsch-Skip: aktiv/inaktiv").
- **`auto_language_detect_enabled`** — erkennt deutschen Gesang automatisch
  per Whisper (siehe "Deutschsprachige Musik ausblenden" unten). Eigener
  Schalter, Default aus; Checkbox direkt unter `skip_german_enabled` auf der
  Config-Seite, ebenso Modell und Schwelle.
- **`auto_language_whisper_model_size`** — `tiny`, `base` oder `small`
  (Default). Größer = treffsicherer, aber mehr CPU pro Song.
- **`auto_language_min_confidence`** — ab welcher Whisper-Konfidenz für
  Deutsch (0.0–1.0, Default 0.8) ein Song als deutsch markiert wird.

Jeder Vergleich landet zusätzlich in `song_match_log`
(`data/song_fingerprints.db`) — `python3 check_song_calibration.py`
wertet das aus (Similarity-Verteilung für Treffer/Nicht-Treffer). **Achtung**:
diese Auswertung ist rein tautologisch (Hit/Miss wird direkt aus dem
Vergleich mit dem aktuellen `similarity_threshold` abgeleitet, keine
unabhängige Ground Truth) — für eine echte Kalibrierung eignen sich die
AcoustID-Identifikationen aus Phase 2 besser, da AcoustID eine externe, vom
Threshold unabhängige Referenz liefert.

**Hörer-Gate**: Song-Erkennung (lokales Fingerprinting UND Cloud-Lookup)
stoppt automatisch, solange niemand den Restream hört — kostet sonst CPU
bzw. unnötige AcoustID-Anfragen für ein Publikum, das nicht existiert. Prüft alle 60s
über Icecasts Admin-API (`ICECAST_ADMIN_URL`/`_USER`/`_PASSWORD`/`_MOUNT`,
dieselben Werte wie für die Hörerzahl-Anzeige) die aktuelle Hörerzahl auf
dem Restream-Mount; ohne konfigurierte Admin-API oder bei einem Abfrage-
Fehler bleibt die Erkennung fail-open aktiv (kein stiller Ausfall). Bewusst
ein **Stop statt Pause**: sobald die letzten Hörer weg sind, wird der
interne Ringpuffer geleert statt eingefroren — sonst würde er bei der
Rückkehr des ersten Hörers noch überwiegend veraltetes Audio von vor der
Pause enthalten, was zu einem sinnlosen/falschen ersten Erkennungsversuch
führen könnte. Nach der Rückkehr braucht der Puffer deshalb erst wieder
`snippet_seconds`, bevor die nächste Analyse starten kann — genau wie nach
einem echten Senderwechsel.

**Live-Statusanzeige zum Debuggen**: solange Song-Erkennung aktiv ist, zeigt
die "Jetzt läuft"-Zeile auf der Player-Seite auch ohne erkannten Song einen
Platzhalter statt leer zu bleiben — "🔍 noch nicht erkannt" (aktiv, wartet
auf den nächsten Treffer) oder "⏸ Song-Erkennung pausiert (keine Hörer)"
(Hörer-Gate greift gerade). Ohne aktiviertes Feature bleibt die Zeile wie
bisher komplett leer.

Funktioniert Cloud-Lookup gerade nicht, ersetzt genau diese Zeile den
neutralen "🔍 noch nicht erkannt"-Platzhalter durch den konkreten Grund,
statt für den Betreiber ununterscheidbar auszusehen von "läuft normal, hat
den Song nur noch nicht gefunden": "⚠️ AcoustID-Rate-Limit erreicht",
"⚠️ AcoustID nicht erreichbar" (Netzwerk/Timeout) oder "⚠️ AcoustID-Fehler
(Code X)" (jeder andere AcoustID-Fehlercode — AcoustID dokumentiert kein
festes Fehlercode-Schema). Fehlt nur der API-Key oder ist
`acoustid_lookup_enabled` aus, bleibt es beim neutralen "🔍 noch nicht
erkannt" — das ist kein Fehlerzustand.

**Statistik-Sektion auf der Config-Seite** ("🎵 Song-Erkennung –
Statistik", Reiter "Musik"): zeigt Kennzahlen
aus den bestehenden Tabellen, rein informativ zum Beobachten/Kalibrieren —
Einträge in der lokalen DB, Sammelzeitraum, Hit-Rate samt Similarity-
Perzentilen/Histogramm für Hits vs. Misses (dieselbe Auswertung wie
`check_song_calibration.py`, jetzt zusätzlich hier), Top-Sender und
meistgespielte erkannte Songs. Für den AcoustID-Cloud-Fallback zusätzlich:
API-Key konfiguriert ja/nein, letzter Status (siehe oben), sowie Requests
heute/letzte 7 Tage/gesamt samt Erfolgsquote — AcoustID ist dauerhaft
kostenlos (nur ein Fair-Use-Limit von 3 Anfragen/Sekunde), es gibt hier
also anders als früher bei AudD keine Kostenschätzung. Historische Requests
von vor der Umstellung von AudD auf AcoustID bleiben in der Datenbank
erhalten, fließen aber nicht mehr in diese Zahlen ein. Erscheint nur,
solange `song_recognition.enabled` an ist.

### Deutschsprachige Musik ausblenden

Eigenständig vom [STT-Sprachfilter](#stt-sprachfilter): der filtert
gesprochene Sprache (Moderation/Werbung), nicht gesungene Sprache innerhalb
eines Songs — dafür ist dieses Feature gedacht. Jede Zeile in
`song_fingerprints` bekommt ein `is_german_language`-Flag
(unklassifiziert/deutsch/nicht deutsch), auf drei Wegen befüllt:

- **Kuratierte Interpreten-Liste**: eine kleine, nicht vollständige
  Handliste bekannter deutschsprachiger Interpreten wird automatisch
  angewendet, sobald AcoustID (Phase 2) Titel/Interpret liefert — reiner
  Kaltstart-Vorteil, keine externe Datenquelle, kein zusätzliches Caching.
- **Manuell per "Deutsch!"-Button**: direkt neben "⚡ ZAPPEN!" auf der
  Player-Seite, markiert den gerade laufenden Song — schon bedienbar,
  bevor (oder ganz ohne dass) AcoustID ihn identifiziert hat. Ein manueller
  Klick gewinnt immer gegen die kuratierte Liste.
- **Korrektur-Liste auf der Config-Seite**: in der Song-Statistik
  ("Meistgespielte erkannte Songs") lässt sich jeder der Top-10-Songs
  nachträglich als deutsch/nicht deutsch markieren bzw. korrigieren.
- **Automatisch per Whisper** (`auto_language_detect_enabled`, Default aus):
  jeder noch unklassifizierte Song bekommt auf dem ohnehin aufgenommenen
  Song-Snippet eine Whisper-Spracherkennung. Ist das Ergebnis Deutsch mit
  mindestens `auto_language_min_confidence`, wird der Song als deutsch
  markiert — damit greift der Skip auch bei Songs, die noch nie jemand
  markiert hat und die AcoustID nicht kennt. Andere Ergebnisse werden NICHT
  als "nicht deutsch" gespeichert, der Song wird beim nächsten Abspielen
  einfach erneut geprüft. Manuelle Markierungen gewinnen immer. Das Modell
  (Default `small`, ~460 MB) wird beim ersten Gebrauch nach
  `data/whisper_cache/` heruntergeladen. Treffsicherheit an echten
  Radio-Snippets: etwa zwei Drittel der deutschen Songs werden beim ersten
  Abspielen erkannt, Fehlalarme gab es im Test keine (Details in
  `SESSION.md`) — Instrumentalpassagen oder sehr leiser Gesang im
  Snippet bleiben unklassifiziert.

Der eigentliche Skip-Filter ist über `song_recognition.skip_german_enabled`
(siehe oben) an-/abschaltbar — steht die DB noch leer/unklassifiziert da,
tut der Filter nichts, er wächst mit der Zeit (Button-Nutzung + kuratierte
Liste) mit.

### Manuelle Song-Kennzeichnung

Automatische Erkennung (lokaler Fingerprint-Cache + AcoustID) liegt
manchmal daneben oder bleibt ganz stumm — dafür gibt es "✏️ Manuell
benennen" direkt neben dem "🇩🇪 Deutsch!"-Button auf der Player-Seite.
Gleiches Sichtbarkeits-Gating wie dieser: erscheint, sobald der laufende
Song überhaupt eine `song_id` hat (lokaler Fingerprint-Treffer reicht,
Titel/Interpret müssen noch nicht bekannt sein).

Ein Klick öffnet eine kleine Eingabemaske mit drei Feldern — Titel und
Interpret sind Pflicht, Erscheinungsjahr optional (falls gesetzt: vierstellige
Zahl). Beim Speichern wird die per Fingerprint bereits identifizierte
`song_fingerprints`-Zeile mit den eingetragenen Werten überschrieben und als
`source = 'manual'` markiert. Dieses Flag gewinnt danach **dauerhaft** gegen
einen (auch später eintreffenden) AcoustID-Treffer — eine manuelle Korrektur
wird also nie von einer nachfolgenden automatischen Fehlerkennung wieder
überschrieben. Schon benannte Songs zeigen den Button stattdessen als
"✏️ Bearbeiten" an (Werte lassen sich jederzeit erneut korrigieren).

## Sprache des Web-Interfaces

Player- und Config-Seite gibt es auf Englisch (im Code eingebaute
Basissprache) sowie als externe "Sprachpakete" (siehe unten) auf Deutsch,
Dänisch, Niederländisch, Plattdeutsch (Hamburger Platt), Französisch,
Spanisch, Italienisch, Portugiesisch, Polnisch, Tschechisch, Ukrainisch,
Schweizerdeutsch, Norwegisch, Schwedisch, Finnisch, Türkisch, Arabisch und
Chinesisch (vereinfacht und traditionell). Umschaltbar unter `/config` → "🌐 Sprache", jede Sprache mit
Landesflagge (wirkt spätestens eine
Sekunde später, kein Neustart nötig — die Seite lädt nach dem
Speichern automatisch neu). Startwert für eine frische Installation
kommt aus `UI_LANGUAGE` in `.env` (Default `en`, leer lassen reicht
ebenfalls) — sobald einmal über die Config-Seite gespeichert, gewinnt
danach immer diese Einstellung, auch nach einem Neustart des
Containers.

Übersetzt sind alle Texte, die im Browser sichtbar sind (Labels,
Buttons, Meldungen). Log-Datei und Server-seitige Fehlermeldungen
(z.B. bei einer ungültigen Einstellung) bleiben unabhängig von dieser
Einstellung deutsch.

**Weitere Sprachen nachrüsten**: eine Sprache außer Englisch kommt aus
einer eigenen Datei im Ordner `language/` (z.B. `language/Deutsch.lng`
für Deutsch) — analog zu einem Windows-Sprachpaket. Format: einfaches
`Key=Value`, eine Zeile pro Text, `#` leitet einen Kommentar ein. Zwei
Zeilen am Dateianfang sind Pflicht, die dritte bestimmt die Flagge:

```
#!code=de
#!name=Deutsch
#!flag=de
```

Rechts-nach-links-Sprachen ergänzen `#!dir=rtl`.

`code` ist der Maschinencode (taucht in `UI_LANGUAGE`/der gespeicherten
Einstellung auf), `name` der Anzeigename in der Sprachauswahl, `flag` der
Dateiname der Flagge in `web/flags/` ohne `.svg` (fehlt sie dort, die SVG
dazulegen; ohne Zeile erscheint die Sprache ohne Flagge). Die
Datei muss nicht vollständig sein — ein fehlender Text fällt automatisch
auf die englische Basis zurück, kein Absturz. Eine neue `.lng`-Datei
wirkt nach `docker compose up -d --build radiosabbelnich` (Sprachdateien
werden wie der übrige Code beim Bauen ins Image übernommen, kein
Bind-Mount).

Die Bilder für Radio/Player und Letzter/Nächster Sender tragen deutsche
bzw. fest eingezeichnete Schrift. Sie erscheinen deshalb nur bei Deutsch;
jede andere Sprache bekommt Textknöpfe.

**Die Übersetzungen (außer Deutsch) stammen von einer KI** und sind nicht von
Muttersprachlern geprüft. Korrekturen sind willkommen, besonders für
Plattdeutsch und Schweizerdeutsch: eine Zeile in der passenden Datei unter
`language/` genügt.

Bei Arabisch (`#!dir=rtl` in der Sprachdatei) ist die Oberfläche von rechts
nach links gespiegelt; die Abspieltasten der Musikseite bleiben wie auf jedem
Gerät links nach rechts. Für Chinesisch und Arabisch werden keine Schriften
mitgeliefert, es gelten die des Geräts.

## Web-Interface

Erreichbar unter `http://<host>:5000/`:

- Unter dem Banner-Bild steht klein die aktuell laufende Version
  (`VERSION` im Repo-Root, siehe Versionspflege in `CLAUDE.md`) — auf der
  Player- und der Config-Seite.
- **⚙ oben rechts** (fest positioniert, bleibt beim Scrollen sichtbar) —
  führt zur Config-Seite (`/config`).
- **📻 Radio / 🎵 Player** — Modus-Umschalter oben auf der Radio- und der
  Player-Seite (siehe eigener Abschnitt weiter oben). Ein Klick auf den
  jeweils anderen Modus schaltet um UND springt auf die passende Seite
  (dort liegen die zugehörigen Bedienelemente).
- **Aktueller Sender + "Läuft gerade"** — zwei Zeilen: 🎵 der rohe Text,
  den der Sender gerade mitschickt (auch Eigenwerbung oder Moderationsname),
  und 💿 der erkannte Song bzw. "noch nicht erkannt".
  Sendernamen, Werbewendungen, Webadressen und Telefonnummern gelten nicht
  als Song. Text und Titel stammen aus derselben Verbindung wie der Ton,
  passen also zum Gehörten. Bei RADIO BOB! und R.SH verschwindet der Titel
  nach Songende (BOB) bzw. spätestens nach 5 Minuten, sonst bleibt er, bis der
  Sender ihn ersetzt. Lässt sich ein Stream nicht selbst lesen (Playlist, HLS,
  alter Server), spielt ffmpeg ihn direkt und die App fragt die Titel kurz
  separat ab. Titel aus dem Fingerprint-Cache, von AcoustID
  oder manuell vergebene werden in dieser Box vorerst nicht angezeigt.
- **Config ohne Unterbrechung** — ⚙ öffnet die Config-Seite als Fenster
  über der Hauptseite, das Radio spielt weiter; "zurück" (Link oder
  Browser-Taste) schließt das Fenster.
- **Statistik** — Knopf 📊 neben dem Zahnrad (Config-Seite, Standard: aus).
  Wie die Config-Seite als Fenster über dem Player, umschaltbar zwischen
  7 Tagen, 30 Tagen und allem:
  - **Sabbel-Ranking**: Zapps pro Stunde je Sender, getrennt nach
    Moderation, Jingle/Werbung und ZAPPEN!-Knopf; der Sender mit den
    wenigsten ist als "Am wenigsten Gesabbel" markiert. Ranking erst ab
    1 Stunde gemessener Zeit.
  - **Sprache in Stichproben**: wie oft der Sender gerade redete, als er
    als Wechselziel geprüft wurde (ab 10 Stichproben).
  - **Tageszeit**: Zapps pro Stunde je Sender und Uhrzeit.
  - **Top-Songs, Top-Interpreten, Songs pro Sender** aus dem Titel-Logbuch
    (muss eingeschaltet sein). Schreibweisen werden zusammengefasst
    (Groß/klein, "feat.", Apostrophe, vertauschte Reihenfolge).
  - **Lücken**: Stille beim laufenden Sender, je Sender Anzahl, Lücken pro
    Stunde, Gesamtdauer und längste, dazu eine Liste der letzten 50 mit
    Uhrzeit. Totluft (30 s still, das Radio schaltet weiter) und
    Netzabbrüche stehen getrennt daneben. Pegel (Standard -50 dBFS) und
    Mindestdauer (Standard 2 s) unter "Lückenprüfung" auf der Config-Seite,
    Reiter "Musik". Gemessen wird auch bei abgeschaltetem Sabbelfilter, nicht
    in der Nachrichtenpause und nicht im Musik-Modus.

  Nicht gezählt werden Nachrichtenpausen (samt dem Sprache-Fenster davor),
  ausgefallene oder stumme Sender, abgeschalteter Sabbelfilter,
  Kalibrierung und Musik-Modus. Die Zähler laufen immer, auch bei
  ausgeschalteter Seite und ohne Hörer; sie liegen in
  `data/titel/title_log.db` und werden mit dem Logbuch gesichert. Das
  Ranking beginnt mit v1.17.0, ältere Zapps gibt es nicht.
- **Projektlinks** — unter "Läuft gerade" führen drei Links zu
  [radiosabbelnich.de](https://radiosabbelnich.de), GitHub und zum Changelog
  (in neuem Tab, die Wiedergabe läuft weiter).
- **Sender-Infos** (Config-Seite, Standard: aus) — zeigt in der Senderliste
  und oben bei "Läuft gerade"
  Logo, Landesflagge (bei deutschen Sendern zusätzlich Flagge und Name des
  Bundeslands), Codec/Bitrate und die **Sabbel-Ampel**: grün bis 4 Zapps pro
  Stunde, gelb darüber, rot ab 8, grau bei weniger als 2 Stunden Daten in den
  letzten 30 Tagen (alle drei Werte einstellbar). Auf dem Handy steht das in
  einer zweiten Zeile.
  - Land, Bundesland und Logo kommen von
    [radio-browser.info](https://www.radio-browser.info/), Codec und Bitrate
    aus dem Stream selbst. Je Sender einmal, danach höchstens alle 30 Tage;
    unter "Bearbeiten" gibt es "Infos neu holen".
  - Gezeigt wird nur, was sicher zur Stream-Adresse passt. Ohne Treffer
    bleiben die Felder leer. Beim Test mit 21 Sendern waren es 14 Treffer
    und 7 Logos.
  - Land, Bundesland und Logo-Adresse lassen sich pro Sender von Hand
    eintragen. Das hat Vorrang und wird nie überschrieben. Ein Bundesland ohne
    Land setzt das Land auf DE.
  - **Standortprüfung:** Im Zeitfenster des Nacht-Scans (nur wenn Nacht-Scan
    und Sender-Infos an sind) werden auch die deaktivierten Sender
    nachgesehen, etwa einer alle 10 Sekunden. Weicht Land oder Bundesland vom
    gespeicherten Wert ab, steht das auf der Config-Seite unter
    "Spracherkennung → Nacht-Scan" zum Übernehmen oder Verwerfen. Von selbst
    wird nichts geändert. Bei nicht erreichbaren Sendern zeigt die
    Ergebnisliste zusätzlich, was radio-browser dazu meldet.
  - Nach außen fragt nur der Server, und nur bei eingeschaltetem Schalter:
    radio-browser.info, die Stream-Adressen und die Logo-Adressen. Der Browser
    lädt alles vom eigenen Server.
- **Weihnachtslieder überspringen** — auf der Config-Seite unter
  "Spracherkennung": aus (Vorgabe), nur im Zeitraum (Vorgabe 01.11. bis
  31.01.) oder immer.
  - Erkannt wird am Titel aus dem Stream (Stichwörter und eine kurze
    Titelliste) und am Song der Liederkennung. Auf Wunsch (Haken, Vorgabe aus)
    wird jeder unbekannte Titel einmal bei der iTunes-Suche nachgefragt und
    die Antwort gemerkt; dann gehen Interpret und Titel an Apple.
  - Der Knopf "Weihnachten!" auf der Player-Seite merkt den laufenden Titel und
    schaltet weiter. In der Songliste lässt sich ein Song auch als
    "kein Weihnachtslied" markieren; Handmarkierungen gewinnen immer.
  - Geschützte Interpreten werden nicht übersprungen. Nach 5 Skips innerhalb
    von 10 Minuten ist 10 Minuten Pause, damit das Radio im Advent nicht im
    Kreis zappt.
  - Die Statistik-Seite zeigt, wie oft Weihnachtslieder liefen, wie viele
    davon übersprungen wurden, auf welchen Sendern und welche Titel am
    häufigsten. Gezählt wird auch bei ausgeschaltetem Skip (dann ohne
    Online-Nachfrage), nur auf dem laufenden Sender.
- **Titel-Logbuch** — merkt sich auf Wunsch (Config-Seite, Standard: aus),
  welche Songs auf dem gerade gehörten Sender liefen: Zeit, Sender,
  Interpret, Titel, unveränderter Radiotext und Quelle in
  `data/titel/title_log.db`. Jede Ausstrahlung einmal, auch über Neustart
  und Nachrichten-Pause hinweg; erst ab 20 Sekunden am Stück, nicht ohne
  Icecast-Hörer, nicht während der Nachrichten-Pause und nicht in der
  Musiksammlung. Aufbewahrung einstellbar (Vorgabe 3650 Tage); gelöscht
  wird nur bei eingeschaltetem Logbuch. Die letzten 100 Einträge stehen auf
  der Config-Seite. Sicherung:
  `python3 scripts/backup_titel_log.py ZIELORDNER` (z.B. täglich per Cron,
  behält 30 Tages- und 12 Monatsstände).
- **Hier wird nicht gezappt** — die Schutzfunktion sorgt dafür, dass nicht
  weggezappt wird, wenn der Moderator meint, in den Song sabbeln zu müssen.
  Schutzliste für Interpreten (Config-Seite, Standard: aus, vorbelegt mit
  Queen und Freddie Mercury, einer pro Zeile).
  Läuft laut Sender einer davon, wird bei Moderation, bekanntem Jingle und
  Deutsch-Skip nicht weitergeschaltet; der ZAPPEN!-Knopf und die
  Watchdogs für tote Sender wirken weiter. Verglichen wird der ganze Name
  ohne Groß-/Kleinschreibung, auch einzeln bei "&", "feat.", "ft.", ",",
  "/", ";" und " + " ("Queens of the Stone Age" ist nicht "Queen"). Ein
  Titel schützt bis zum Songende, bei unbekannter Länge höchstens so lange
  wie eingestellt (1–30 Minuten, Vorgabe 5). Ohne Sender-Daten wird normal
  gezappt.
- **Album und Jahr** — hinter dem Titel stehen, sofern auffindbar,
  Originalalbum und Erscheinungsjahr (oder nur das Jahr). Dafür gehen Interpret und Titel an
  Apple/iTunes (antwortet sofort) und [MusicBrainz](https://musicbrainz.org/)
  (genauer, aber oft überlastet; ersetzt die iTunes-Angabe); abgefragt wird nur, solange jemand
  die Seite offen hat. Dasselbe gilt für MP3s der Nachrichten-Pause, denen
  Album oder Jahr in den Tags fehlt; ohne Interpret-Tag zählt der Dateiname
  ("Interpret - Titel"). Vollständige Tags bleiben unverändert. In die
  Dateien geschrieben wird nur mit der Option `tag_missing` der
  Nachrichten-Pause. Die Angaben können fehlen, verspätet kommen oder bei
  Neuauflagen um ein Jahr danebenliegen.
- **Eingebetteter Player** — direkt im Browser mithören, ohne extra
  App/Client. Bedient wird er über das Panel unter der "Läuft gerade"-Box:
  oben Radio/Player, in der Mitte der runde Start/Stop-Knopf (links Dreieck =
  Start, rechts Quadrat = Stop, die aktive Hälfte hell; Stop trennt die Verbindung, Start steigt wieder live
  ein), darunter Zurück/Nächster; "Stumm" liegt direkt unter dem Panel
- **VLC / Handy** — zwei Symbole unter der "Läuft gerade"-Box öffnen
  jeweils ein QR-Code-Popup: **VLC** für die Stream-URL zum Eintragen
  in einen externen Player (Standardmäßig automatisch aus der Adresse
  gebildet, über die die Seite gerade aufgerufen wird; auf der
  Config-Seite unter "🔗 Streaming-Adresse" fest hinterlegbar, falls die
  tatsächliche Adresse im lokalen Netz davon abweicht), **Handy** für die
  Adresse dieses Web-Interfaces selbst (praktisch, um die Seite auf einem
  zweiten Gerät zu öffnen oder als PWA zu installieren, siehe unten).
  Jedes Popup zeigt zusätzlich die Adresse als Klartext samt
  "📋 Adresse kopieren"-Knopf. QR-Codes werden rein clientseitig erzeugt
  (kein zusätzlicher Request, keine externe Bibliothek — läuft komplett
  offline im Browser).
- **Sender-Liste** zum manuellen Umschalten
- **⚡ ZAPPEN!** — hast du selbst erkannt, dass gerade geredet wird
  (die Automatik aber noch nicht reagiert hat)? Schaltet sofort weiter.
  Während einer laufenden Nachrichten-Pause beendet dieser Knopf die
  Pause komplett und schaltet zurück zum vorher laufenden Sender.
- **⏭ Andere Pause-MP3** — nur während einer laufenden Nachrichten-Pause
  aktiv (sonst ausgegraut): wählt eine ANDERE zufällige MP3 aus demselben
  Ordner, die Pause selbst läuft weiter. Anders als "⚡ ZAPPEN!" oben, das
  die Pause komplett beendet.
- **🛑 Zapping-Fehler** — hat die Fingerprint-Erkennung fälschlich
  umgeschaltet (z.B. ein kurzer Sender-übergreifender Sting über einem
  Musikbett)? Wirft den zugrundeliegenden Clip aus der Datenbank, damit
  er nicht weiter fälschlich erkannt wird, UND schaltet zurück zu dem
  Sender, der vor dem Fehl-Switch lief.
- **Sabbelfilter deaktivieren/aktivieren** — schaltet die komplette
  automatische Erkennung für eine Weile aus (z.B. für ein Hörspiel/
  Feature auf einem sonst Musik-Sender), ohne dass RadioSabbelNich
  dazwischenfunkt. Aktueller Zustand direkt am Button erkennbar.
- **🔊 Pegel (VU-Meter)** — grün-gelb-roter Balken, zeigt den aktuellen
  Lautstärkepegel (dBFS) von Radio- **und** Musik-Wiedergabe. Läuft mit
  10 Werten pro Sekunde vom Server (siehe `ARCHITECTURE.md`, Abschnitt
  "Audio-Pfad") und animiert dazwischen lokal im Browser, damit sich der
  Balken flüssig statt ruckelig bewegt. Friert grau ein, wenn im
  Musik-Modus gerade kein Track läuft.
- **🤥 Bullshitometer** — grüner-zu-roter Balken, zeigt den aktuell
  gemessenen Sprache-Wert (VAD-Wahrscheinlichkeit bzw. Heuristik-Votum)
  live in Prozent, aktualisiert alle 1s. Rein informativ (nicht klickbar)
  — friert grau ein, während Nachrichten-Pause läuft oder der
  Sabbelfilter aus ist, weil dann gar nicht klassifiziert wird.
- **🗣 STT (Speech-to-Text)-Sprachfilter-Balken** — gleiche Optik wie das
  Bullshitometer, zeigt aber die rohe Konfidenz des STT-Sprachfilters
  (siehe eigener Abschnitt oben), nicht die von VAD/Heuristik. Das Label
  steht ausgeschrieben da statt nur als "STT", damit die Abkürzung nicht
  unerklärt bleibt. Friert zusätzlich
  grau ein ("STT aus"), wenn der STT-Filter selbst deaktiviert ist oder
  noch kein frischer Befund vorliegt — unabhängig vom Sabbelfilter-
  Zustand, da der STT-Filter eine eigene An/Aus-Einstellung hat.
- **🔎 Fingerprint-Anzeige** — anders als die beiden Balken oben kein
  Dauerwert, sondern ein kurz aufblitzendes Ereignis: 🔴 "Treffer:
  &lt;Name&gt;" bei einer erkannten Werbung/Jingle (löst den automatischen
  Wechsel aus), 🟢 "Gelernt" bei einem neuen, noch unbekannten Clip.
  Fällt 5s nach dem letzten Ereignis von selbst auf ⚪ "Idle" zurück.
  Darunter eine dauerhafte Historien-Zeile "Zuletzt
  gelernt: hh:mm:ss Uhr · Zuletzt erkannt: hh:mm:ss Uhr" ("nie", falls
  seit Prozessstart noch nicht vorgekommen) — anders als der Chip selbst
  verschwindet die nicht nach 5s, damit auch seltene "Treffer"-Ereignisse
  nachvollziehbar bleiben.

Aktueller Sender, News-Break-Status und Sabbelfilter-Zustand kommen nicht
nur per Intervall-Polling (alle 1s, passend zur tatsächlichen
1Hz-Produktionsrate der Analysewerte im Hauptloop),
sondern zusätzlich über einen Long-Poll (`GET /api/status/wait`) an — ein
Senderwechsel oder News-Break-Übergang erscheint dadurch binnen
Millisekunden statt erst beim nächsten Poll-Tick.
- **Hörer-Übersicht** — wer gerade zuhört (IP/Client/Verbindungsdauer)
- **⚙ Sender verwalten** (`/config`) — fünf Reiter: Sender, Pausen &
  Zappen, Spracherkennung, Musik, System. Der Reiter steht in der Adresse
  (`#sender`, `#pausen`, `#sprache`, `#musik`, `#system`) und bleibt beim
  Neuladen erhalten. Jeder Abschnitt ist eine Karte; die ausführliche
  Erklärung klappt über ⓘ auf.
- **Probehören** (Knopf "Probe" in der Senderliste): spielt den Sender sofort,
  auch einen deaktivierten. Aus dem Knopf wird "STOP", ein Klick darauf holt den
  vorherigen Sender zurück (oder Musiksammlung bzw. Stille). Es läuft über den
  normalen Stream, also hören alle mit. Währenddessen wird nicht gezappt, auch
  Nachrichten-Pausen starten nicht. Die Probe endet auch, wenn die Config-Seite
  geschlossen, auf der Startseite ein Sender gewählt oder gezappt wird, und von
  selbst nach einigen Sekunden, wenn der Sender keinen Ton liefert.
- **Senderliste** (Reiter "Sender") — eine Tabelle je Kategorie mit Haken,
  Name, Herkunft, Codec/Bitrate und Sprache. Ein Klick auf die Zeile zeigt
  die Stream-URL, ✎ bearbeitet, 🗑 löscht (mit Rückfrage). Herkunft und
  Codec gibt es nur für aktive Sender bei eingeschalteten Sender-Infos
  (ein von Hand gesetztes Land auch sonst). Leere Kategorien stehen
  gesammelt darunter, "Unsortiert" ist eingeklappt und zeigt die Anzahl.
  Jede Kategorie hat einen "Alle deaktivieren"-Knopf. Änderungen wirken
  sofort, ohne Neustart. "＋ Sender hinzufügen" öffnet ein Fenster mit
  "Einzeln", "M3U-Import" und "CSV-Datei".
- **📄 CSV-Import** ("＋ Sender hinzufügen" → "CSV-Datei") — vergleicht eine
  hochgeladene Datei mit der Senderliste und zeigt zuerst eine Vorschau (neu,
  schon vorhanden, übersprungen, fehlerhaft). Erst "Übernehmen" speichert.
  - Format: UTF-8, Komma, höchstens 2 MB und 5.000 Zeilen. Erste Zeile mit den
    Spaltennamen: `name,url,homepage,country,state,city,language,jahrzehnt,genre,programm,wortanteil,werbung,quelle,sicherheit,geprueft_am,status,bemerkung`.
    Pflicht sind nur `name` und `url` (http/https).
  - Vorhandene Sender werden an Adresse oder Name erkannt. Name, URL, Kategorie,
    Gewicht, Sprache und Haken bleiben, wie sie sind; gelöscht wird nie.
  - Neue Sender landen **deaktiviert** in "Unsortiert", ohne Hörtest. Die Sprache
    wird nur bei genau einem Code übernommen (`de`, nicht `de,en`).
  - `status` `verdacht_tot` oder `eingestellt`: neue werden übersprungen,
    vorhandene nur gemeldet.
  - `country`/`state` ersetzen automatisch gefundene Werte, von Hand gesetzte
    nicht. Gleicher Name mit anderer Adresse und anderem Land wird nur gemeldet.
  - Alle Spalten bleiben gespeichert und stehen unter ✎ als "Angaben aus dem
    CSV-Import".
- **🌍 Weltreise-Sender** (Kommandozeile, auf dem Host, braucht Python und ffmpeg):
  `python3 scripts/weltreise_csv.py weltreise.csv` sucht über radio-browser.info
  je Land bis zu fünf beliebte und fünf möglichst landestypische Sender und
  schreibt sie in eine Datei für den CSV-Import. Länder: Kenia, Tansania, Senegal,
  Äthiopien, China, Taiwan, Japan, Südkorea, Mongolei, Indien, Brasilien, Peru,
  Island, Georgien, Neuseeland, Papua-Neuguinea (`--laender KE,TZ` für eine
  Auswahl). Dauert einige Minuten.
  - Jeder Stream muss zweimal durchgehend Audio liefern. Religiöse Sender bleiben
    draußen, soweit Name, Tags oder Homepage sie erkennen lassen; einzelne lassen
    sich mit `--ohne "NAME"` auslassen.
  - Bei vorhandenen Sendern werden nur leere Angaben ergänzt.
  - Sabbel-Filter mit Vosk: Gibt es für die Sprache eines Senders kein Modell,
    entscheidet allein die Stimmerkennung, Gesang löst dann öfter einen Zapp aus.
    Ist keine Sprache gesetzt, wird auf Deutsch geprüft und fremdsprachige
    Moderation kaum erkannt.
- **📻 Sender-Import** ("＋ Sender hinzufügen" → "M3U-Import") — lädt eine M3U-Playlist
  (Default: die Kodinerds-Kodi-Radioliste) und hört bei jedem Sender ein
  paar Sekunden mit (parallel, mit Fortschrittsanzeige). Übernommen wird
  nur, wer dabei *durchgehend* Audio liefert — inklusive der letzten
  Sekunden des Prüffensters. Das ist bewusst strenger als ein
  ffprobe-Blick beim Verbinden: DASH-/HLS-Quellen schütten gerne einen
  Fragment-Vorrat auf einen Schlag aus und verstummen danach für immer
  (siehe "Umgang mit toten Sendern"). Neue Sender landen
  **deaktiviert** in der Kategorie "Unsortiert" — was tatsächlich in die
  Rotation kommt, entscheidet der Haken auf der Config-Seite. Manueller
  Trigger, kein Auto-Import.
- **🗑 Clip-DB leeren** (auf der Config-Seite) — löscht alle gelernten
  Fingerprint-Clips (nicht die Senderliste), mit Sicherheitsabfrage.
- **💾 Ressourcen-Verbrauch** (auf der Config-Seite) — RAM (Python-Prozess
  + alle ffmpeg-Kindprozesse zusammen sowie einzeln aufgeschlüsselt), CPU,
  Anzahl laufender ffmpeg-Prozesse sowie Festplattenverbrauch von
  Fingerprint-DB, Logdatei (inkl. rotierter Backups) und Whisper-Modell-
  Cache — jeweils nur RadioSabbelNich selbst, nicht der ganze Host. Alle 5s
  aktualisiert.
- **Musik in der Nachrichtenpause** (Config-Seite, Reiter "Pausen & Zappen")
  — siehe eigener Abschnitt oben.
- **🗣 STT-Sprachfilter** (auf der Config-Seite) — siehe eigener Abschnitt
  oben.

Der rohe Icecast-Stream bleibt parallel unter `http://<host>:8000/radiosabbelnich.mp3`
erreichbar (z.B. für VLC).

### Beim Zappen den Ton aufheben

Sammelt Material für die Trailer-Erkennung (nächster Abschnitt). Am Zappen ändert
es nichts.

1. In `.env` `ZAPP_RECORDINGS_MAX_MB=500` setzen, dann
   `docker compose up -d --build radiosabbelnich`.
2. Jeder Druck auf ⚡ ZAPPEN! (auch über die Fernsteuer-API) legt eine FLAC-Datei
   in `data/zapp_aufnahmen/`. Automatisches Umschalten, die Senderwahl in der
   Liste, Nachrichten-Pause und Probehören nehmen nichts auf.
3. Lief der Sender erst kurz, ist die Aufnahme kürzer als 90 Sekunden. Unter 3
   Sekunden entsteht keine. Ist das Limit erreicht, fallen die ältesten weg.

`zapp_aufnahmen.db` im selben Ordner nennt zu jeder Datei Sender, Zeit und zwei
Stellen in Sekunden: `sent_at` ging beim Drücken gerade an die Hörer, `heard_at`
war im Player der Startseite zu hören. Bei VLC und anderen Playern ist der
Rückstand unbekannt, `heard_at` bleibt dann leer. Nach `sent_at` folgt noch Ton, den
RadioSabbelNich schon gelesen, aber nicht mehr gesendet hat.

### Trailer lernen (Probebetrieb)

Erkennt Trailer, Werbung und Jingles wieder, die du einmal weggezappt und bestätigt
hast, auch wenn darin niemand spricht. **Noch wird nichts umgeschaltet**, Treffer
werden nur notiert.

1. Aufnahmen beim Zappen einschalten (Abschnitt oben) und ganz normal zappen.
2. `http://<rechner>:5000/trailer` öffnen, die Markierung auf den ersten Ton des
   Trailers schieben, "Ab Markierung" anhören, "Trailer lernen" drücken. Alles andere
   mit "Kein Trailer" abhaken. Erst dein Ja legt einen Fingerprint an, gelernt werden
   die ersten 5 Sekunden.
3. Läuft ein gelernter Trailer wieder, erscheint er unter "Treffer" samt Ton. Mit
   "Richtig" oder "Falsch" beurteilen: Danach richtet sich, ab wie vielen Punkten
   später umgeschaltet werden darf. Die jetzige Schwelle von 40 ist vorläufig.

Eine KI kann dir das Suchen abnehmen, wenn sie den Anfang genau genug trifft. Das
wird zuerst gemessen. Gesendet wird nur auf dem Host von Hand, nach Kostenanzeige und
"ja". Anbieter, Schlüssel und Limits sind dieselben wie im nächsten Abschnitt.

```bash
python3 scripts/trailer_pruefung.py status       # was fehlt noch?
python3 scripts/trailer_pruefung.py genauigkeit  # braucht 20 markierte Trailer
python3 scripts/trailer_pruefung.py pruefen      # neue Aufnahmen beurteilen lassen
```

Bis 20 Trailer markiert sind, zeigt die Seite keine KI-Antworten, damit deine
Markierungen unbeeinflusst bleiben. Danach ist der Vorschlag der KI voreingestellt.
Was sie für Musik, Moderation oder unklar hält, wird nicht vorgeschlagen.

Gespeichert wird in `data/trailer/`, getrennt von den automatisch gelernten Samples.

### Samples von einer KI prüfen lassen (Test)

Gelernte Samples sind nur rund 2 Sekunden lang, und manches davon ist
vermutlich Musik. Ein Testlauf mit 50 Samples zeigt, ob eine audiofähige KI
(Vorgabe: Gemini) das zuverlässig erkennt. Am Zappen ändert er nichts.

1. In `.env` `SAMPLE_RECORDINGS_MAX_MB=500` setzen, dann
   `docker compose up -d --build radiosabbelnich`. Ab jetzt entsteht zu jeder
   Erkennung eine Aufnahme in `data/ki_test/aufnahmen/` (FLAC): bis zu 8 s Vorlauf,
   das Sample und was bis zum Umschalten noch kommt, höchstens 8 s. Ist das Limit
   erreicht, werden die ältesten gelöscht. Leer oder 0 schaltet das wieder ab.
2. `GEMINI_API_KEY` in `.env` eintragen, dazu am besten die eigenen Limits aus
   [AI Studio](https://aistudio.google.com/rate-limit) (`GEMINI_LIMIT_PRO_MINUTE`,
   `GEMINI_LIMIT_PRO_TAG`). `python3 scripts/ki_pruefung.py verbindungstest` sendet
   zur Probe eine einzige Aufnahme und zeigt die Antwort. Dieses Sample kommt dafür
   nicht mehr in die Auswahl.
3. `… status` zeigt, wie viele Aufnahmen es gibt, `… auswahl` wählt 50 gemischt aus,
   `… pruefen` sendet sie. Vorher stehen Anbieter, Modell, Anzahl und Kosten da,
   gesendet wird erst nach "ja". Ist ein Limit erreicht, wartet das Skript und macht
   dann weiter. Nach einem Abbruch einfach wiederholen, Geprüftes wird nicht erneut
   gesendet.
4. Unter `http://<rechner>:5000/ki-test` jedes Sample selbst anhören und
   beurteilen. Erst danach erscheint das KI-Urteil mit Ampel: grün (Werbung,
   Gesabbel, Jingle ab 85 %), rot (Musik ab 85 %), sonst gelb. Darunter stehen
   Trefferquote, Fehlurteile und Kosten. Die Schwelle ist dort einstellbar.

Gesendet werden nur die Tonausschnitte, kein Sendername. Im kostenlosen Tarif
nutzt Google Eingaben zur Produktverbesserung, für Nutzer im EWR, in der Schweiz und
in Großbritannien gelten laut Nutzungsbedingungen aber die Datenregeln des bezahlten.

**OpenAI statt Gemini:** `KI_ANBIETER=openai` und `OPENAI_API_KEY` in `.env`. Das
kostet Geld, für 50 Samples geschätzt gut 1 USD. Von selbst wechselt das Skript nie,
auch nicht bei Fehlern. Für den Versand wird dabei in WAV umgewandelt.

Andere Modelle: `GEMINI_MODEL` und `OPENAI_MODEL` in `.env` oder `--modell`, dazu
`--preis EIN AUS` (USD je 1 Mio. Tokens).

### Im Heimnetz automatisch finden (DLNA)

Ein kleiner Zusatzdienst meldet das Radio als Medienserver "Radio SabbelNich"
an. Geräte im selben Netz finden es dann ohne Adresse:

- **VLC auf iPad/iPhone:** "Netzwerk", unter "Lokales Netzwerk" antippen. Beim
  ersten Mal den Zugriff aufs lokale Netzwerk erlauben.
- **VLC auf Android:** "Durchsuchen", "Lokales Netzwerk".
- **VLC am Rechner:** Wiedergabeliste, "Lokales Netzwerk", "Universal Plug'n'Play".
- **Fernseher:** in der Quellenauswahl. Ob ein endloser Radiostream dort auch
  spielt, hängt vom Modell ab.
- **AV-Receiver:** Eingang "Server" oder "Medienserver".

Einschalten in `.env` (nur Linux, der Dienst braucht das Netz des Hosts):

```bash
COMPOSE_PROFILES=discovery
DISCOVERY_IP=192.168.1.10   # feste LAN-Adresse dieses Rechners
```

Danach `docker compose up -d --build --no-deps discovery`, das laufende Radio
wird dabei nicht unterbrochen. Belegt werden UDP 1900 und TCP 8201; mit
Firewall beide für das Heimnetz freigeben. Gesucht und geantwortet wird nur auf
der Schnittstelle mit `DISCOVERY_IP` und nur für Adressen aus dem Heimnetz,
nicht über ein VPN. Ausschalten: `docker compose rm -sf discovery` und
`COMPOSE_PROFILES` wieder entfernen.

### Fernsteuern per API

Skripte und KI-Agenten können das Radio unter `/api/v1/` steuern: Sender
wechseln, zappen, zwischen Radio und Musiksammlung umschalten, anhalten,
fortsetzen, Status lesen. Befehle und curl-Beispiele: [docs/API.md](docs/API.md).

Standardmäßig ist die API aus. Eingeschaltet wird sie mit einem Token in `.env`
(`REMOTE_API_TOKEN`, mindestens 32 Zeichen), danach
`docker compose up -d radiosabbelnich`. Angenommen werden nur Anfragen aus
privaten Netzen. Der Token schützt nur `/api/v1/`, das Web-Interface selbst
bleibt ohne Anmeldung.

"Anhalten" heißt: Der Stream läuft mit Stille weiter, damit kein Gerät die
Verbindung verliert. Die Startseite zeigt dann "Angehalten" mit einem Knopf
"Fortsetzen". Auch ein Klick auf einen Sender setzt fort.

### Statistik und Ereignisse per API abholen

Unter `/api/read/v1/` holen Skripte und KI-Agenten Status, Ereignisse (Ausfälle,
Stille, Umschaltungen, Abbrüche, Neustarts), Sender, Stunden- und Tagessummen,
Titel und Hörerzahlen als JSON ab. Schalten geht damit nicht. Endpunkte und
Beispiele: [docs/API.md](docs/API.md#statistik-und-ereignisse-abholen-lese-api-v1).

Eingeschaltet wird sie mit `READ_API_TOKEN` in `.env` (mindestens 32 Zeichen,
nicht derselbe wie `REMOTE_API_TOKEN`), danach
`docker compose up -d radiosabbelnich`. Hörer erscheinen nur als Anzahl und
Geräteart. Die Ereignisse werden auch bei ausgeschalteter API aufgezeichnet.

Stockt die Wiedergabe auf der Startseite, meldet der Browser das ans Radio, mit
Dauer und bei Chrome auf Android auch, ob WLAN oder Mobilfunk aktiv war. So lässt
sich ein Funkloch von einem Fehler des Radios unterscheiden.

### Medientasten und Sperrbildschirm

Läuft der Ton im Browser, meldet die Seite dem Betriebssystem, was gerade
spielt: auf dem Mac unter "Aktuelle Wiedergabe", sonst auf dem
Sperrbildschirm oder in der Medienanzeige. Vor und Zurück wechseln auf der
Startseite den Sender, unter `/musik` den Titel.

Play und Pause wirken wie der Start/Stopp-Knopf der Seite. Auf der Startseite
trennt Pause die Verbindung ganz, danach verschwindet die Anzeige je nach
Browser. Dann startet nur der Knopf auf der Seite wieder.

Kennt RadioSabbelNich die Länge des Songs (meist von iTunes), meldet es sie mit.
Programme wie Vorssaint brauchen sie für die Suche nach Liedtexten, zuverlässig
klappt das bisher nicht. Die Stelle im Song ist geschätzt: Beim Einschalten
mitten im Lied stimmt sie nicht, spulen geht nicht.

### Als App installieren (PWA)

Die Player-Seite ist als Progressive Web App installierbar — praktisch fürs
Handy im eigenen WLAN, damit "Zappen" nicht erst einen Browser-Tab braucht. Unter
Chrome/Android: Seite öffnen → Menü (⋮) → "Zum Startbildschirm hinzufügen"
(bzw. Chrome zeigt das oft von selbst als Vorschlag an). Die installierte
App läuft dann im eigenen Fenster ohne Adressleiste (`display: standalone`).

Unter "Läuft gerade" und den Projektlinks steht der Kasten **"Parallel
gepuffert"**: bis zu fünf Zeilen "Sender: Interpret - Titel" für die Sender,
die gerade vorgepuffert werden (Anzahl siehe `/config`; bei 0 fehlt der
Kasten). "–" heißt, dass der Sender gerade keinen Titel meldet. Ein Tipp auf
eine Zeile schaltet direkt dorthin, aus dem Puffer und damit ohne
Neuverbinden; wie bei jedem Wechsel aus dem Puffer liegt der Ton um die
Pufferlänge hinter live. Nach jedem manuellen Wechsel bleibt der verlassene
Sender als erste Zeile (↩) auf einem der Pufferplätze, bis zum nächsten
Wechsel. Liefert der angetippte Sender nichts mehr, bleibt der laufende und
es erscheint eine Meldung.

Im Bedienpanel (große Touch-Flächen, die Mitte am größten) gibt es unten
"⏮ Zurück"/"Nächster ⏭": "Zurück" führt zum zuletzt gehörten Sender
(direkt nach dem Start zum alphabetischen Vorgänger), "Nächster" zum
nächsten im Fahrplan (siehe "Sender-Gewichtung") — ohne erst durch die ganze Liste scrollen zu müssen. Ein
Klick zeigt den Ziel-Sender **sofort** an (optimistisches UI-Update), die
Bestätigung vom Server kommt normalerweise binnen Millisekunden über
denselben Long-Poll nach, der auch die normale Sender-Liste aktuell hält.

Ein Service Worker (`sw.js`) cached die statische Oberflächen-Hülle
(HTML-Shell, Icons, QR-Bibliothek) fürs Offline-Öffnen — reine Live-Daten
(`/api/*`, der Audio-Stream selbst) sind davon ausdrücklich ausgenommen,
ohne Netzwerkverbindung zeigt die App also weiterhin ehrlich "Verbindung
zum Server verloren" statt einen eingefrorenen alten Zustand. Icons unter
`icon-192.png`/`icon-512.png` zeigen das Logo, `icon-maskable-512.png` hat
mehr Rand für Android, das App-Icons rund zuschneidet.

## Android-App (eigenständige Zweitumsetzung)

Im Unterverzeichnis [`android-app/`](android-app/) liegt eine **native
Android-App**, die dasselbe Grundprinzip komplett lokal auf dem Handy
umsetzt — Kotlin/ExoPlayer/Vosk statt Python/ffmpeg/Silero, ohne
Web-Wrapper und **ohne jede Abhängigkeit von dieser Docker-Instanz**. Sie
ist im Sinne ihres Fahrplans fertig: Senderverwaltung
mit Kategorien, Watchdog gegen tote Sender, Vorwärmung des nächsten
Senders, M3U-/Kodi-Import, Nachrichten-Pause, Audio-Fingerprinting und
mehrsprachiges STT samt Kalibrierungs-Wizard sind umgesetzt und im
Emulator getestet.

Eigene Doku dort: [`android-app/README.md`](android-app/README.md)
(Funktionsumfang, Installation, bekannte Grenzen — u.a. doppelter
Netzwerkverbrauch durch zwei Dekodierungen, kein HLS/DASH, Verteilung per
eigenem Update-Server statt Play Store).

<img src="pics/android-apk-qr.svg" width="160" alt="QR-Code zum APK-Download">

**Direkt-Download per QR-Code**: mit dem Handy scannen, um die aktuelle
Debug-APK (`radiosabbelnich-latest.apk`) direkt herunterzuladen — der Link
wird bei jedem Android-Build automatisch aktualisiert (siehe
`android-app/README.md`, Abschnitt "Bauen und Testen"). Vor der
Installation muss Android **"Installation aus unbekannten Quellen" für den
verwendeten Browser/Dateimanager erlauben** — kein Play Store, keine
Signaturprüfung über die Debug-Signierung hinaus (siehe oben).

## Architektur

Grafische Gesamtübersicht mit Diagrammen pro Subsystem: `ARCHITECTURE.md`.

| Datei | Zweck |
|---|---|
| `python/radiosabbelnich.py` | Hauptprozess: Stream holen, klassifizieren, umschalten, Icecast-Output |
| `python/stream_source.py` | ffmpeg-Wrapper (Mono-Analyse- + Stereo-Playback-Pipe aus einer Quelle) |
| `python/now_playing.py` | Sender-Titel: liest BOB/R.SH-Streams selbst mit, kurze ICY-Abfrage für alle anderen |
| `python/song_info.py` | Album und Erscheinungsjahr zum laufenden Song (iTunes, MusicBrainz) |
| `python/protection.py` | Interpreten-Schutzliste: Namensvergleich, Verfall, Titelabfrage im Hintergrund |
| `python/logbook.py` | Titel-Logbuch (SQLite): einmal pro Ausstrahlung, Aufbewahrung |
| `python/stats.py` | Statistik: Zähler je Stunde und Sender, Auswertung für `/api/stats` |
| `python/stats_page.py` | HTML der Statistik-Seite (Diagramme ohne Bibliothek) |
| `python/gaps.py` | Lückenprüfung: Stille und Aussetzer des laufenden Senders |
| `python/zap_recorder.py` | Ton zu jedem Druck auf ZAPPEN (FLAC, Speicherlimit) |
| `python/trailer.py`, `python/trailer_page.py` | Trailer lernen und wiedererkennen (Probebetrieb), Seite `/trailer` |
| `python/sample_recorder.py` | Testaufnahmen zu Fingerprint-Samples (FLAC, Speicherlimit) |
| `python/ai_review.py`, `python/ai_review_page.py` | KI-Prüfung der Samples: Auswahl, Ampel, Auswertung und Testseite `/ki-test` |
| `scripts/ki_pruefung.py` | KI-Prüfung: Auswahl treffen, Kosten zeigen, Samples an die KI senden |
| `scripts/trailer_pruefung.py` | KI sucht Trailer in den ZAPPEN-Aufnahmen, Messung ihrer Zeitangaben |
| `python/christmas.py` | Weihnachtslieder: Erkennung, Markierungen, Zeitraum, Bremse, iTunes-Nachfrage |
| `python/station_info.py` | Sender-Infos: radio-browser.info, Codec/Bitrate, Logos, Handwerte, Ampel |
| `web/flags/` | Lokale Flaggen: Länder (flag-icons) und 16 Bundesländer (Wikimedia Commons), Lizenzen liegen dabei |
| `scripts/backup_titel_log.py` | Sichert das Titel-Logbuch (geprüft, gepackt, 30 Tages-/12 Monatsstände) |
| `scripts/titel_check.py` | Prüft, welche aktiven Sender brauchbare Titelangaben senden |
| `python/speech_detector.py` | Silero-VAD-Wrapper mit Signal-Heuristik-Fallback |
| `python/ad_skip_prebuffer.py` | Hintergrund-VAD-Detector fürs Werbeblock-Vorbuffering nach der Nachrichten-Pause |
| `python/fingerprint.py` | Audio-Fingerprinting (Constellation-Map-Hashing) in SQLite |
| `python/rotation.py` | Fahrplan mit Sender-Gewichtung und Historie für "Zurück" |
| `python/stations_store.py` | Laden/Speichern/CRUD der Senderliste (`stations.json`) |
| `python/settings_store.py` | Laufzeit-Einstellungen (Puffer-Parameter, Import-URL, `settings.json`) |
| `python/station_import.py` | M3U-Import: laden, parsen, parallel auf dauerhaften Audiofluss prüfen |
| `python/csv_import.py` | CSV-Import: Datei prüfen, mit der Senderliste abgleichen, Vorschau, übernehmen |
| `python/webui.py` | Eingebettetes Web-Interface (Player-Seite + Config-Seite) |
| `python/remote_api.py` | Fernsteuer-API `/api/v1/`: Token, erlaubte Netze, Befehle nacheinander |
| `python/read_api.py` | Lese-API `/api/read/v1/`: Status, Ereignisse, Statistik, Schema |
| `python/events.py` | Ereignisprotokoll: Umschaltungen, Ausfälle, Abbrüche, Hänger, Neustarts, Hörerzahl |
| `python/listener_watch.py` | Aussetzer beim Hörer: Geräteart, Trennungen aus den Icecast-Protokollen, Meldungen der Startseite |
| `docs/API.md` | Anleitung zu Fernsteuer- und Lese-API mit curl-Beispielen |
| `python/logging_setup.py` | Zentrale Logging-Konfiguration (Konsole + rotierende Logdatei) |
| `python/news_break.py` | Nachrichten-Pause: Zeitfenster-Logik |
| `python/folder_scan.py` | Musikordner im Hintergrund einlesen (Grundlage für Pause und Player) |
| `python/news_folders.py` | Nachrichten-Pause: Zufall ohne Wiederholung |
| `python/audio_tags.py` | Format-übergreifende Tag-Anzeige (Titel/Interpret/Album/Jahr) via mutagen, geteilt zwischen News-Break/Musik-Player-Live-Anzeige und dem Musik-Scan |
| `python/mp3_tagger.py` | Fehlende Tags in Pausen-MP3s nachtragen (Option) |
| `python/music_folders.py` | Player: alle Ordner als eine Playlist |
| `python/music_library.py` | Gemeinsame Grenzen: abspielbare Formate, Ordnertiefe |
| `python/music_scan.py` | Musik-Library-Scan (Phase 1): rekursiver ID3-Scan in eigene SQLite-DB |
| `python/folder_browse.py` | Gemeinsame Breadcrumb-Ordnerauswahl (Nachrichten-Pause und Player) |
| `python/stt_filter.py` | STT-Sprachfilter: Vosk/Whisper-Engines, austauschbar, Zusatzsignal für die Switch-Entscheidung |
| `python/vosk_catalog.py` | Kuratierte Liste bekannter Vosk-Modelle (Sprachcode/URL/Größe) fürs Download-Dropdown |
| `python/vosk_download.py` | Download/Entpacken/atomare Installation eines Vosk-Modells aus dem Katalog, ohne Konsolenzugriff |
| `python/vosk_language_check.py` | Eigenständiges Skript: erkennt per Vosk-STT automatisch die gesprochene Sprache je Sender, taggt `stations.json` (`docker exec`, siehe eigener Abschnitt) |
| `python/night_scan.py` | Kernlogik des nächtlichen Sender-Scans: VAD-gesteuertes Sammeln von Sprach-Fenstern + Whisper-Sprach-ID (WebUI-Feature, siehe eigener Abschnitt) |
| `python/i18n.py` | Basissprache Englisch fürs Web-Interface + Lader für `language/*.lng`-Sprachpakete (siehe "Sprache des Web-Interfaces") |
| `language/*.lng` | Externe Sprachpakete (z.B. `Deutsch.lng`, `Français.lng`), Key=Value-Format |
| `python/resource_monitor.py` | Ressourcen-Verbrauch (RAM/CPU/DB-Größe) fürs "💾 Ressourcen-Verbrauch" auf der Config-Seite |
| `python/usage_report.py` | Einmalige oder tägliche Meldung, lokaler Zustand in `data/usage/state.json` |
| `python/update_check.py` | Automatische Update-Prüfung: Hintergrund-Thread, prüft alle 24h `VERSION` gegen GitHub main (siehe "Automatische Update-Prüfung") |
| `scripts/weltreise_csv.py` | Sucht Sender ferner Länder bei radio-browser.info, testet sie und schreibt eine CSV-Datei für den Import |
| `scripts/update_helper.sh`, `data/update/` | Update auf Knopfdruck: Helfer auf dem Host und sein Austauschordner |
| `web/qrcode.js` | Vendorte QR-Code-Bibliothek (MIT, kazuhikoarase/qrcode-generator) fürs "📱 QR-Code"-Popup |
| `web/manifest.json` | PWA-Manifest (Name, Icons, `display: standalone`) fürs "Zum Startbildschirm hinzufügen" |
| `web/sw.js` | Service Worker: cached die statische Oberflächen-Hülle fürs Offline-Öffnen, kein Audio/API-Caching |
| `pics/icon-192.png`, `pics/icon-512.png`, `pics/icon-maskable-512.png` | Logo als PWA-Icon fürs Installieren als App; `icon-192.png` ist auch das Symbol des DLNA-Servers |
| `pics/dlna-cover.jpg` | Logo als Cover beim Abspielen über DLNA (480 px) |
| `pics/favicon.ico` | Browser-Tab-Icon, quadratische Miniatur von `radiosabbelnich.webp` |
| `pics/icon-last.webp`, `icon-next.webp`, `icon-radio.webp`, `icon-player.webp` | Neon-Bilder im Bedienpanel (Senderwechsel nur bei deutscher Oberfläche) und im Umschalter der Player-Seite |
| `pics/icon-vlc.webp`, `pics/icon-remote.webp` | Symbole der QR-Knöpfe "VLC Stream" und "Handy Fernsteuerung" auf der Startseite |
| `pics/radiosabbelnich.webp` | Banner-Grafik auf Player-/Config-Seite und in diesem README |
| `data/stations.json` | Senderliste (Name, URL, Kategorie, aktiv/inaktiv, optionale STT-Sprache) |
| `data/settings.json` | Laufzeit-Einstellungen, siehe `settings_store.py` |
| `data/fingerprints.db`, `data/fingerprint_clips/` | Fingerprint-Datenbank + gelernte Clip-Mitschnitte |
| `data/song_fingerprints.db` | Song-Erkennung Phase 1: lokaler Chromaprint-Fingerprint-Cache (siehe `python/song_fingerprint.py`) |
| `check_song_calibration.py` | Wertet `song_match_log` aus `data/song_fingerprints.db` aus, für die `similarity_threshold`-Kalibrierung (siehe "Song-Erkennung") |
| `data/ki_test/` | KI-Prüfung: Aufnahmen, Auswahl, Urteile (nicht im Git) |
| `data/zapp_aufnahmen/` | Aufnahmen beim Druck auf ZAPPEN (nicht im Git) |
| `data/trailer/` | Gelernte Trailer, Treffer, KI-Antworten (nicht im Git) |
| `data/news_state/` | Gespielte Titel der Nachrichten-Pause, Ordnerlisten von Pause und Player; wird beim Start angelegt |
| `data/titel/` | Titel-Logbuch (`title_log.db`); wird beim Start angelegt |
| `data/logs/` | Rotierende Logdatei (siehe "Logging" unten) |
| `data/news_mp3/`, `data/vosk-model-de/`, `data/vosk-models/`, `data/whisper_cache/` | Standard-Mountziele für `NEWS_MP3_FOLDER`/`VOSK_MODEL_FOLDER`/`VOSK_MODELS_FOLDER`/faster-whisper-Cache (überschreibbar in `.env`) |
| `data/music_library/` | Standard-Mountziel für `MUSIC_LIBRARY_FOLDER` (überschreibbar in `.env`) |
| `docker-compose.yml` | Icecast + RadioSabbelNich als zwei Services, dazu optional `discovery` (DLNA) |
| `Dockerfile.discovery` | Kleines Image für den DLNA-Dienst |
| `python/dlna_server.py` | DLNA-Dienst: meldet den Stream im Heimnetz an und reicht ihn durch (eigener Container) |
| `radiosabbelnich.sh` | Alles-in-einem-Wrapper: `check`/`start`/`stop`/`restart`/`update`/`status` (Default) |
| `.github/workflows/checks.yml` | Automatische Prüfung (GitHub Actions) bei jedem Push/PR, siehe "Automatische Prüfung (CI)" |
| `CHANGELOG.md` | Verdichtete Versionshistorie, neueste zuerst (Details in `SESSION.md`) |

Wie Prozess-Modell, Audio-Pfad und die einzelnen Module zusammenspielen
(inklusive Diagrammen): siehe `ARCHITECTURE.md`.

## Setup

```bash
git clone <repo-url> RadioSabbelNich
cd RadioSabbelNich
cp env.example .env      # Passwörter/Hostname eintragen
touch data/fingerprints.db    # muss als Datei existieren, siehe unten
touch data/music_library.db   # dito, für den Musik-Library-Scan (siehe unten)
touch data/song_fingerprints.db   # dito, für die Song-Erkennung (siehe unten)
./radiosabbelnich.sh check   # optional: prüft Docker/.env/MP3-Ordner/Ports vorab
./radiosabbelnich.sh start
```

`./radiosabbelnich.sh check` installiert bei Bedarf Docker, zeigt RAM/HD/
Internet-Status, prüft ob `.env` vollständig ausgefüllt ist (inkl.
Warnung vor unveränderten `env.example`-Platzhaltern), ob der in
`NEWS_MP3_FOLDER` eingetragene Ordner existiert/lesbar ist/MP3s enthält,
und ob `WEBUI_PORT`/`ICECAST_PORT`/`ICECAST_SSL_PORT` frei sind — läuft
bereits RadioSabbelNich selbst auf diesen Ports, gilt das als ok; blockiert
stattdessen ein anderer Docker-Container den Port, schlägt das Skript
eine freie Alternative zum Eintragen in `.env` vor. Reine Diagnose (Exit-
Code 1 bei Problemen), startet selbst nichts. `./radiosabbelnich.sh start`
für den eigentlichen Start prüft schlanker (RAM/HD/Internet, `NEWS_MP3_FOLDER`)
und bricht bei einem kaputten/fehlenden Pfad **vor** `docker compose up`
mit einer klaren Diagnose ab, statt Docker den rohen, oft kryptischen
Mount-Fehler werfen zu lassen — danach `docker compose up -d --build`.

Für den `NEWS_MP3_FOLDER`-Check fragt `radiosabbelnich.sh` bewusst
`docker compose config` statt `.env` selbst zu parsen: eine Shell und
Docker Compose interpretieren z.B. Backslashes in `.env`-Werten
unterschiedlich (siehe `NEWS_MP3_FOLDER` in `env.example`) — ein per Shell
"korrekt" gelesener Pfad kann also genau der kaputte Pfad sein, den Docker
gleich als Mount-Quelle verwendet. `docker compose config` liefert
garantiert den Wert, den Docker tatsächlich benutzt.

Das `touch` ist Pflicht, nicht Kosmetik: `fingerprints.db` (und ebenso
`song_fingerprints.db`) hängt in `docker-compose.yml` als einzelne Datei im
Container. Fehlt sie auf dem Host, legt Docker an der Stelle ein
*Verzeichnis* an — SQLite kann sie dann nicht öffnen und der Container
landet in einer Neustartschleife. (Die DBs selbst sind gitignored, ein
frischer Clone hat sie also nie.)

Danach `stations.json` nach Belieben anpassen — entweder direkt in der
Datei oder bequemer über `http://<host>:5000/config`.

Für den laufenden Betrieb danach reicht `./radiosabbelnich.sh` (ohne
Argument = `status`, sonst `check`/`start`/`stop`/`restart`/`update`) statt sich
`docker compose`-Befehle zu merken — bei jedem Aufruf, egal welches
Unterkommando, zeigt der Wrapper als Erstes den Inhalt von `VERSION`
(aktueller Build). `status` zeigt zusätzlich Container-Zustand,
lokale Port-Erreichbarkeit, RAM/HD sowie den aktuell laufenden Sender/
Track und die Hörerzahl, sofern das Web-Interface erreichbar ist.
Zusätzlich zeigt `status` den konfigurierten `ICECAST_HOSTNAME` (die
Adresse für Hörer im lokalen Netz, nicht nur `localhost`) und warnt rot,
falls dieser Hostname nicht erreichbar ist oder gar kein Internet/DNS
erreichbar ist (per Ping gegen `hamburg.de` geprüft) — beides Fälle, in
denen der Stream lokal noch normal läuft, aber die konfigurierte Adresse
nicht mehr stimmt. Ein weiterer
Abschnitt zeigt den `NEWS_MP3_FOLDER`-Pfad der Nachrichten-Pause samt
Trefferzahl (schlankere Variante desselben Checks aus `check`).

### Wichtige `.env`-Variablen

| Variable | Bedeutung |
|---|---|
| `ICECAST_ADMIN_USER`/`_PASSWORD` | Icecast-Admin-Login (auch für die Hörer-Abfrage im Web-Interface) |
| `ICECAST_SOURCE_PASSWORD` | Passwort, mit dem RadioSabbelNich selbst auf Icecast pusht |
| `ICECAST_HOSTNAME` | Hostname für den Icecast-Stream im lokalen Netz |
| `ICECAST_PORT` | Host-Port für den rohen Icecast-Stream (Default 8000) |
| `ICECAST_LOCATION`/`ICECAST_ADMIN_EMAIL` | Server-Info-Felder in Icecasts `icecast.xml` |
| `WEBUI_PORT` | Host-Port für das Web-Interface (Default 5000) |
| `TLS_CERT_FILE`/`TLS_KEY_FILE` | Host-Pfade zu PEM-Dateien für HTTPS (optional, siehe unten) |
| `ICECAST_SSL_PORT` | Host-Port für den Icecast-Stream per HTTPS (Default 8443) |
| `COMPOSE_PROFILES`/`DISCOVERY_IP` | `discovery` und die LAN-Adresse des Rechners schalten die Auffindbarkeit im Heimnetz ein (optional, siehe "Im Heimnetz automatisch finden"; dazu `DISCOVERY_NET`, `DISCOVERY_PORT`, `DISCOVERY_NAME`) |
| `VOSK_MODEL_FOLDER` | Host-Ordner mit einem entpackten deutschen Vosk-Modell für den STT-Sprachfilter (optional, siehe eigener Abschnitt) |
| `VOSK_MODELS_FOLDER` | Beschreibbarer Sammel-Ordner für per WebUI heruntergeladene Vosk-Modelle (optional, Default `./data/vosk-models`, siehe "STT-Sprachfilter") |
| `UI_LANGUAGE` | Startsprache des Web-Interfaces: `en` (Basissprache) oder der Code eines Sprachpakets unter `language/` wie `de` (optional, Default `en` — siehe "Sprache des Web-Interfaces") |
| `ACOUSTID_API_KEY` | Persönlicher API-Key für AcoustID, aktiviert Song-Erkennung Phase 2 (optional, dauerhaft kostenlos unter [acoustid.org/new-application](https://acoustid.org/new-application) — siehe "Song-Erkennung") |
| `REMOTE_API_TOKEN`/`REMOTE_API_ALLOWED_NETS` | Token (schaltet die Fernsteuer-API ein) und erlaubte Netze (optional, siehe "Fernsteuern per API") |
| `READ_API_TOKEN`/`READ_API_ALLOWED_NETS` | Token (schaltet die Lese-API ein) und erlaubte Netze (optional, siehe "Statistik und Ereignisse per API abholen") |

### HTTPS/TLS (optional)

Ohne `TLS_CERT_FILE`/`TLS_KEY_FILE` laufen Web-Interface und Icecast-Stream
wie bisher nur über HTTP — kein Pflichtschritt.

Mit einem Zertifikat (z.B. per Let's Encrypt/certbot erzeugt, ein
`.crt`+`.key`-Paar):

1. Beide Host-Pfade in `.env` eintragen (`TLS_CERT_FILE`/`TLS_KEY_FILE`).
2. `docker compose up -d --build` — der **Icecast-Stream** bekommt dann
   automatisch einen zusätzlichen HTTPS-Port (`ICECAST_SSL_PORT`, Default
   8443) *neben* dem bisherigen HTTP-Port 8000, der unverändert
   weiterläuft — bestehende Hörerverbindungen sind also nie betroffen.
3. Fürs **Web-Interface** zusätzlich unter `/config` → "🔒 HTTPS" den Haken
   setzen (oder `tls_enabled` in `settings.json`) und den Container einmal
   neu starten. **Wichtig:** anders als beim Stream gibt es hier keinen
   Parallelbetrieb — sobald aktiv, ist das Web-Interface nur noch über
   `https://` erreichbar, alte `http://`-Lesezeichen auf Port 5000 laufen
   dann ins Leere.

Icecast selbst muss dafür kurz mit Root-Rechten starten (um die
0600-Zertifikatsdatei lesen zu können) und gibt sie danach intern wieder
ab — Details dazu in `ARCHITECTURE.md`.

**Erneuerung:** Die Erneuerung richtet der Aussteller ein (z.B.
`certbot.timer`). Danach müssen **beide** Container neu starten
(`radiosabbelnich` + `icecast` — beide lesen ihr Zertifikat nur beim eigenen
Start, siehe `ARCHITECTURE.md`), am einfachsten über einen Deploy-Hook.
Ohne das läuft der alte Stand irgendwann kommentarlos ab: Web-Interface
meldet dann "Verbindung zum Server verloren", der Stream bleibt stumm.

## Deploy-Befehle

```bash
# Neu bauen + starten
docker compose up -d --build radiosabbelnich

# Konsole mitlesen (nur die wichtigen Ereignisse)
docker compose logs -f radiosabbelnich

# Vollständiges Debug-Log (VAD-Werte, Fingerprint-Details, HTTP-Requests)
tail -f data/logs/radiosabbelnich.log

# Fingerprint-Mitschnitte anhören (nach einem "Zapping-Fehler"-Verdacht)
ls data/fingerprint_clips/
```

### Logging

Zwei Ziele mit unterschiedlichem Detailgrad:

- **Konsole** (`docker compose logs`): nur Ereignisse, die man im Alltag
  sehen will — Senderwechsel, Fingerprint-Treffer, Warnungen, Fehler.
- **`data/logs/radiosabbelnich.log`**: *immer* auf DEBUG, unabhängig von der
  Konsole. Pro Analysefenster die VAD-Wahrscheinlichkeit bzw. die
  Heuristik-Features, jeder Fingerprint-Vergleich mit Match-Stärke und
  Abstand zur Schwelle, jeder HTTP-Request des Web-Interfaces, jeder
  gestartete/gestorbene Hintergrund-Puffer. Rotierend (5 × 10 MB), auf
  dem Host unter `data/logs/` gemountet — überlebt also Container-Neustarts.

Der Sinn der Trennung: wenn nachts etwas schiefgeht, will man die Details
hinterher lesen können, ohne den Container vorher zufällig im richtigen
Modus gestartet zu haben. `--verbose` schiebt die DEBUG-Zeilen zusätzlich
auf die Konsole, `--log-file ""` schaltet die Datei ab.

### Automatische Prüfung (CI)

Bei jedem Push auf `main` und bei jedem Pull Request läuft per GitHub
Actions (`.github/workflows/checks.yml`) eine automatische Prüfung, Status
siehe Badge oben. Vier unabhängige Jobs:

| Job | Prüft |
|---|---|
| Python | `compileall` + Ruff, nur Regeln für echte Fehler (Syntax, undefinierte Namen), keine Stil-Regeln |
| Shellcheck | `radiosabbelnich.sh` (ab Schweregrad "warning") |
| Docker-Build | Images aus `Dockerfile` und `Dockerfile.discovery` bauen vollständig durch (mit Layer-Cache) |
| Android-Build | `./gradlew assembleDebug` in `android-app/`, die Debug-APK hängt 14 Tage als Artefakt am Lauf |

Das sind reine Build-/Lint-Checks — Verhaltens-Tests gibt es weiterhin
nicht, die Verifikation neuer Funktionen bleibt manuell.

## Automatische Update-Prüfung

Die Docker-Installation läuft ausschließlich per `git clone`/`git pull` vom
GitHub-Repo — es gibt (Stand jetzt) **kein Image-Registry-Deployment**,
also kein `docker pull`/`docker compose pull`. Damit ein veralteter
Checkout nicht unbemerkt bleibt, prüft RadioSabbelNich alle 24h per reinem
Lesezugriff gegen `raw.githubusercontent.com`, ob die `VERSION`-Datei im
`main`-Branch weiter ist als die im Container gebackene lokale Version
(dieselbe `VERSION`-Datei, die auch unter dem Banner-Bild angezeigt wird,
siehe "Web-Interface" unten — keine zweite Versionsdatei). Bei
Verfügbarkeit erscheint ein kleiner Hinweis-Banner auf der Player- UND der
Config-Seite mit einem Link auf den GitHub-CHANGELOG.

**Installiert wird nie von selbst**, sondern per Knopf (nächster Abschnitt)
oder auf der Konsole mit `./radiosabbelnich.sh update`
(oder von Hand `git pull` im Repo-Verzeichnis, danach
`docker compose up -d --build radiosabbelnich`).

`./radiosabbelnich.sh update` macht diesen Schritt in einem Kommando:
`git fetch` gegen `origin` (anderen Remote per `RSN_UPDATE_REMOTE=github
./radiosabbelnich.sh update` wählen), Versionsvergleich, Anzeige der neuen
Commits, `git pull --ff-only --autostash`, dann Rebuild/Neustart wie bei
`start` und ein Erreichbarkeitscheck des Web-Interfaces. Ist Git schon
aktuell, vergleicht der Befehl noch die Version im laufenden Container mit
der `VERSION` im Repo: weicht sie ab (z.B. nach einem Commit direkt in
diesem Checkout ohne Rebuild), wird neu gebaut und neu gestartet, sonst
passiert nichts. Bricht ab (ohne etwas zu verändern), wenn eine
lokal geänderte Datei auch im Update vorkommt; Änderungen an anderen
Dateien (z.B. die vom Dienst selbst umgeschriebene `data/settings.json`)
stören nicht.

Konfiguriert wird das über den `update_check`-Block in `settings.json`,
einstellbar über die Formular-Sektion "🔄 Automatische Update-Prüfung" auf
der Config-Seite (`/config`, Reiter "System"):

```json
"update_check": {
  "enabled": true,
  "last_checked_at": null,
  "last_known_remote_version": null,
  "update_available": false
}
```

- **`enabled`** — Feature an/aus. **Abweichend von der sonstigen
  Konvention** ("Default AUS wie jedes neue Feature", siehe z.B.
  Song-Erkennung oben) startet dieses Feature **standardmäßig AN**: es
  kostet, anders als STT/Fingerprinting/Song-Erkennung, keine laufende
  CPU/RAM, nur alle 24h einen einzelnen HTTP-GET gegen GitHub — reiner
  Lesezugriff ohne jeden Eingriff in den Radiobetrieb. Über die
  Config-Seite jederzeit abschaltbar.
- **`last_checked_at`**/**`last_known_remote_version`**/
  **`update_available`** — vom Hintergrund-Check geschriebener Zustand,
  nicht von Hand editieren; übersteht einen Container-Neustart.

Fehlertoleranz: kein Internet, GitHub down, Rate-Limit oder ein
unerwartetes `VERSION`-Format führen zu einem einzelnen leisen
Log-Eintrag (`log.debug`), nicht zu einem Fehler — der nächste Versuch
kommt regulär beim nächsten fälligen 24h-Check, kein Retry-Spam. Der
eigentliche GitHub-Check läuft ausschließlich in einem Hintergrund-Thread;
ein Seitenaufruf des Web-Interfaces wartet nie auf GitHub, er liest nur
den zuletzt gecachten Zustand.

Der gecachte Zustand korrigiert sich zusätzlich SOFORT selbst (statt erst
beim nächsten fälligen 24h-Check), sobald die aktuell laufende lokale
Version die zuletzt als "verfügbar" gemeldete bereits erreicht hat — z.B.
nach einem `git pull` + Rebuild kurz nachdem der letzte Check ein Update
gefunden hatte. Ohne das könnte der Banner ein längst installiertes Update
bis zu 24h lang fälschlich weiter als "verfügbar" anzeigen.

### Update auf Knopfdruck

Einmal auf dem Server einrichten (braucht systemd, sonst kein sudo, sofern der
Benutzer in der Gruppe `docker` ist und ihm der Ordner gehört):

```bash
./radiosabbelnich.sh install-updater     # rückgängig: uninstall-updater
```

Danach zeigt der Update-Hinweis den Knopf "Jetzt aktualisieren". Sofort nach
neuen Versionen sucht der Knopf unter Config → System.

- Das Radio läuft weiter, während die neue Version gebaut wird, und ist nur
  beim Neustart kurz weg.
- Startet die neue Version nicht innerhalb von zwei Minuten richtig, läuft
  automatisch wieder die alte.
- Stehen auf dem Server geänderte Dateien im Weg oder ist kein Netz da,
  passiert nichts, die Seite nennt den Grund. Details:
  `journalctl --user -u radiosabbelnich-update` (als root eingerichtet ohne
  `--user`).
- **Jeder, der die Webseite erreicht, kann den Knopf drücken** — eine Anmeldung
  gibt es bewusst nicht. Auslösen lässt sich nur genau dieses Update aus dem
  eingerichteten Git-Remote, nichts anderes. Nach einem Fehlschlag ist der Knopf
  5 Minuten gesperrt.
- Anderer Remote als `origin`:
  `RSN_UPDATE_REMOTE=github ./radiosabbelnich.sh install-updater`.

## Bekannte Einschränkungen

- Kein Auth auf dem Web-Interface/Config-Seite — siehe Warnung oben,
  unbedingt nur im eigenen lokalen Netz betreiben.
- Nicht jeder Sender liefert brauchbare "Jetzt läuft"-Metadaten; das
  entscheidet der jeweilige Sender-Betreiber.
- Fingerprint-Erkennung ist ein Best-Effort-Mechanismus (Constellation-
  Map-Hashing mit 2D-Landmarken-Peaks, siehe `fingerprint.py`) — an 26
  echten Mitschnitten aus dem Live-Betrieb verifiziert (0 Fehltreffer
  bei klarer Trennung zu echten Wiederholungen), gelegentliche
  Fehlalarme sind trotzdem nie ganz ausgeschlossen. Dafür gibt's den
  "Zapping-Fehler"-Knopf.
- "⏮ Zurück"/"Nächster ⏭" während einer laufenden Nachrichten-Pause: die
  Pause kennt (bewusst, siehe `CLAUDE.md`) nur den pausierten Sender als
  virtuelle ID, nicht dessen Position im Fahrplan — "Nächster" schaltet
  während der Pause deshalb zum ersten Sender des Fahrplans, "Zurück" zum
  zuletzt gehörten.

## Zukünftige Features

### Eigene Musik-Library & Kategorisierung (geplant)

Optionaler Modus als Ergänzung zum Stream-Switching: lokale Musiksammlung
scannen, taggen und nach Kategorien abspielbar machen.

- ✅ **Umschaltbar per Toggle** (Radio-Modus vs. Player-Modus, STT/VAD im
  Musik-Modus komplett aus) **und ein minimaler Player** (Play/Stop/
  Zurück/Nächster über beliebig viele Ordner,
  rekursiv bis zu 5 Unterordner-Ebenen tief, keine Kategorisierung) sind
  umgesetzt — siehe "Player-Modus (Grundgerüst)" weiter oben.
- ✅ **Format-Unterstützung**: Scan UND
  Playback laufen über MP3 hinaus auch für FLAC, OGG (Vorbis),
  M4A (MP4-Container), rohes ADTS-AAC, WAV und APE (Monkey's Audio,
  nur Text-Tags — siehe unten). Playback braucht dafür keine Sonderbehandlung
  (ffmpeg ist format-agnostisch), Metadaten/Cover-Extraktion
  in `music_scan.py` dagegen schon: FLAC/OGG/MP4 legen Cover-Bilder an
  komplett unterschiedlichen Stellen ab (kein gemeinsames mutagen-API
  wie bei den Text-Tags), WAV wird von mutagen nicht "easy"-gewrappt
  (Tags werden über die rohen ID3-Frames gelesen), und
  getaggtes rohes AAC wird von mutagens Auto-Erkennung sonst fälschlich als
  MP3 erkannt (eigene Sonderbehandlung dafür in `music_scan.py`,
  siehe SESSION.md für Details). **APE-Cover
  werden bewusst nicht extrahiert** (kein standardisiertes Feld dafür,
  kein mutagen-API) und die APE-Unterstützung selbst ist mangels
  Encoder im Image **nicht gegen eine echte `.ape`-Datei verifiziert**
  — Text-Tags sollten laut mutagen-Doku funktionieren, das steht aber
  noch aus.
- ✅ **Phase 1 umgesetzt**: rekursiver Scan der Musiksammlung (`music_scan.py`,
  getrennt vom Player-Modul `music_folders.py`) über ID3-Metadaten
  (mutagen) → eigene SQLite-DB `music_library.db` (Artist, Album, Titel,
  Genre, Jahr, Dateipfad, eingebettetes Cover als gecachte Datei falls
  vorhanden). Manueller Trigger per `POST /api/library/scan`
  (`GET /api/library/scan/status` fürs Polling, kein Cronjob) —
  **bewusst noch ohne UI-Anschluss** in dieser Phase, siehe SESSION.md.
  Unveränderte Dateien (mtime+Größe wie beim letzten Scan) werden beim
  erneuten Scan übersprungen, damit ein Re-Scan einer großen Sammlung
  nicht jedes Mal wieder alle Dateien komplett neu einliest.
  - Quelle: Fileserver 192.168.1.10, per SMB auf SERVER gemountet
    unter `/mnt/server/data`
- ✅ **Phase 2 umgesetzt**: schlanker Query-Layer (`music_query.py`, an
  Beets' Query-Syntax angelehnt, aber ohne echten Parser — nur feste
  Artist-/Genre-Teilstring-Filter) direkt an den Musik-Player angebunden.
  Die Kategorie-/Favoriten-Buttons auf `/musik` sind damit größtenteils
  funktionsfähig: **Queen/Pavarotti** filtern per Artist-Teilstring,
  **rock/klassik** per Genre-Teilstring (`LIKE '%rock%'` — reine
  Freitext-Ähnlichkeit, kein exaktes Genre-Mapping, deckt sich nicht mit
  jeder Schreibweise). **schnell/langsam** seit Phase 3 ebenfalls aktiv
  (BPM-Teilstring bzw. -Bereich, siehe unten). Ein Klick löst dieselbe
  `POST /api/music/play`-Route wie der normale Play-Knopf aus
  (optionaler `query`-Body statt eines zweiten Endpoints), ersetzt eine
  laufende Wiedergabe sofort durch die Query-Ergebnisliste und zeigt bei
  0 Treffern eine klare Meldung statt nichts zu tun. Läuft Artist/Titel
  bekannt (aus der DB), zeigt "Jetzt läuft" **Artist – Titel** statt nur
  des Dateinamens — auf `/musik` UND auf der Player-Seite.
- ✅ **Phase 3 (BPM-Teil) umgesetzt**: BPM-Schätzung (`music_bpm.py`,
  aubio statt librosa — deutlich leichtgewichtiger zur Laufzeit, siehe
  CLAUDE.md für den Grund und einen nötigen Build-Patch) läuft im selben
  Scan-Durchlauf wie das ID3-Parsing (gleiche mtime/Größe-Skip-Logik,
  nur ein 60s-Schnipsel statt des kompletten Tracks wird dekodiert:
  ~0,25s/Track gemessen). `schnell` (≥120 BPM) / `langsam` (≤90 BPM)
  sind feste Schwellwerte, dazwischen fällt bei beiden raus — bekannte
  Grenze: Oktavfehler (halbe/doppelte Geschwindigkeit) sind ein
  generisches Problem jeder Beat-Tracking-Methode, an einer echten
  402-Track-Sammlung gemessen fielen dadurch spürbar mehr Tracks unter
  "schnell" als musikalisch stimmen dürfte. Energy-Erkennung/Browse-UI
  aus der ursprünglichen Phase-3-Idee bleiben offen.
- ✅ **Duplikat-Erkennung**: `music_query.
  find_duplicates()` gruppiert Tracks mit demselben normalisierten
  Artist+Titel-Paar (klein geschrieben, Whitespace getrimmt) — bewusst
  reiner Metadaten-Abgleich, kein Audio-Fingerprint-Vergleich (der
  bräuchte eigenen Analyse-Code wie `music_bpm.py`, auf Nutzerwunsch
  nicht Teil dieser Runde). Erkennt z.B. denselben Song als MP3 UND
  FLAC, aber nicht inhaltlich identisches Audio mit abweichenden Tags.
  Tracks ohne Artist/Titel werden ausgeschlossen (sonst würden untaggte
  Dateien fälschlich als eine riesige Duplikat-Gruppe erscheinen). Über
  `GET /api/library/duplicates` abrufbar (JSON, inkl. Dateigröße pro
  Treffer als Entscheidungshilfe) — **bewusst noch ohne UI-Anschluss**
  und ohne Lösch-Aktion in dieser Phase (Nutzerentscheidung: erst nur
  anzeigen/melden), siehe SESSION.md. An der echten 402-Track-Sammlung
  des Nutzers verifiziert: genau eine echte Duplikat-Gruppe gefunden.
- Enrichment (späterer Baustein, getrennt vom Scan): fehlende
  Cover/Lyrics nachträglich über externe Quellen (z.B.
  MusicBrainz/Cover Art Archive, lrclib.net) ergänzen, langfristiges
  Ziel: alle Tracks mit Cover + Lyrics + Kategorie-Markierung
- Ideenliste (ganz langfristig, unklar ob umgesetzt): eigener
  KI-"Moderator" für Zwischenansagen zu externen Ereignissen (z.B.
  Termine, eingetroffene Mails, Klingel-Events)

Tech-Stack: Python, mutagen, SQLite, ggf. FastAPI für Query-API.
Referenz: Beets (Library-Manager) als Inspiration für
Datenmodell/Query-Sprache, kein 1:1-Einsatz.

### Automatische Song-Erkennung: Vorbefüllung aus der Musiksammlung (geplant)

Phase 1 (lokaler Chromaprint-Fingerprint-Cache, erkennt Songwiederholungen
ohne Online-Dienst) und Phase 2 (optionaler AcoustID-Cloud-Fallback bei
Cache-Miss) sind bereits umgesetzt, siehe eigener Abschnitt
[Song-Erkennung](#song-erkennung) weiter oben. Weiterhin nur eine Idee:

- **Vorbefüllung aus der eigenen Musiksammlung**: die `song_fingerprints`-
  Referenz-DB wird aus den beim Musik-Scan (`music_scan.py`) bereits
  ausgelesenen ID3-Tags (Titel/Interpret) vorbefüllt — kein zweiter
  Scan-Mechanismus, keine Online-Anbindung nötig, um Songs der eigenen
  Sammlung im Radio wiederzuerkennen.

### iOS-App (Idee, noch nicht terminiert)

Native iOS-App als Pendant zur bestehenden Android-App (siehe
"Android-App" weiter oben): würde dieselbe Sender-Steuerung und ggf.
Musiksammlung-Bedienung bieten wie die Android-Version, aber mit
Swift/SwiftUI gebaut und über Xcode auf einem Mac kompiliert — ein
eigenständiges Projekt mit eigenem Tech-Stack, analog zu
`android-app/`. Bislang nur Idee, kein Zeitplan.

## Verwendete Open-Source-Software

RadioSabbelNich selbst steht unter der GPLv3 (siehe [Lizenz](#lizenz)
unten). Die folgenden Fremdkomponenten werden unverändert eingebunden —
je nach Art per Subprozess-Aufruf (`ffmpeg`, `fpcalc`), als Python-/
Kotlin-Bibliothek oder als Docker-Image — und jeweils gemäß ihrer
eigenen Lizenz genutzt, nicht modifiziert:

| Komponente | Zweck im Projekt | Lizenz |
|---|---|---|
| [Icecast](https://icecast.org/) | Streaming-Server, strahlt den gemischten Audio-Ausgang aus (`docker-compose.yml`, Image `perl19/icecast2`) | GPL-2.0 |
| [ffmpeg](https://ffmpeg.org/) | Decodiert die Quell-Streams und encodiert den Ausgangs-Stream (`stream_source.py`, per Subprozess) | GPL-2.0-or-later (im Debian-Paketbuild dieses Images mit `--enable-gpl`, u.a. wegen x264) |
| [Silero VAD](https://github.com/snakers4/silero-vad) (via [`silero-vad-lite`](https://github.com/daanzu/py-silero-vad-lite)) | Sprach-/Musik-Erkennung auf Signalebene (`speech_detector.py`) | MIT |
| [Vosk](https://github.com/alphacep/vosk-api) (alphacep) | Offline-Spracherkennung für den STT-Sprachfilter (`stt_filter.py`, `vosk_language_check.py`) | Apache-2.0 |
| [faster-whisper](https://github.com/SYSTRAN/faster-whisper) (SYSTRAN) | Alternative STT-Engine sowie Sprach-Erkennung beim nächtlichen Sender-Scan (`stt_filter.py`, `night_scan.py`) | MIT |
| [Chromaprint](https://github.com/acoustid/chromaprint) / `fpcalc` | Extrahiert die Audio-Fingerprint-Rohdaten für die Song-Erkennung Phase 1 (`song_fingerprint.py`, per Subprozess) | LGPL-2.1 |
| [flag-icons](https://github.com/lipis/flag-icons) 7.6.0 | Länderflaggen in der Senderliste und der Sprachauswahl, einschließlich der Flagge der Arabischen Liga (`web/flags/`, Lizenztext in `web/flags/LICENSE-flag-icons`) | MIT |
| Länderflaggen von [Wikimedia Commons](https://commons.wikimedia.org/) | Flaggen der 16 deutschen Bundesländer (`web/flags/de-*.svg`, Quellen in `web/flags/README.md`); Hoheitszeichen unterliegen unabhängig vom Urheberrecht amtlichen Verwendungsregeln | Public Domain |
| [mutagen](https://github.com/quodlibet/mutagen) | Liest Audio-Tags aus Musikdateien (`audio_tags.py`) | GPL-2.0-or-later |
| [aubio](https://aubio.org/) | BPM-Erkennung in der Musik-Library (`music_bpm.py`) | GPL-3.0-or-later |
| [SQLite](https://sqlite.org/) | Speichert Fingerprint- und Musik-Library-Daten (`fingerprint.py`, über Pythons `sqlite3`) | Public Domain |
| [Docker](https://github.com/moby/moby) / [Docker Compose](https://github.com/docker/compose) | Container-Laufzeit und Orchestrierung des Deployments | Apache-2.0 |
| Kotlin/[ExoPlayer](https://github.com/androidx/media) (AndroidX Media3) | Audio-Wiedergabe in der eigenständigen Android-App (`android-app/`) | Apache-2.0 |
| [Vosk Android-Bindings](https://github.com/alphacep/vosk-api) (alphacep, Kotlin) | Offline-Spracherkennung in der Android-App (`android-app/`) | Apache-2.0 |

**AcoustID ist keine Open-Source-Komponente:** Die optionale Song-Erkennung
Phase 2 (siehe [Song-Erkennung](#song-erkennung)) nutzt bei aktivierter
Konfiguration den externen Cloud-Dienst
[AcoustID](https://acoustid.org/) — dauerhaft kostenlos (anders als das
zuvor genutzte, kostenpflichtige AudD), aber weiterhin ein externer Dienst,
kein im Projekt enthaltener oder eingebundener Open-Source-Code, und daher
bewusst nicht Teil obiger Tabelle.

## Lizenz

Lizenziert unter der GNU General Public License v3.0 (GPLv3), siehe
[LICENSE](LICENSE).

---

<a id="radiosabbelnich-english-version"></a>

*[🇩🇪 Deutsche Version weiter oben](#radiosabbelnich)*

# RadioSabbelNich (English version)

<p align="center">
  <a href="VERSION"><img src="https://img.shields.io/static/v1?label=release&message=v1.50.0%20%C2%B7%202027-01-01%2016:22%20Uhr&color=blue" alt="Release"></a>
  <img src="https://img.shields.io/badge/docker-ready-2496ED?logo=docker&logoColor=white" alt="Docker">
  <a href="https://github.com/Blarks-de/radiosabbelnich/actions/workflows/checks.yml"><img src="https://github.com/Blarks-de/radiosabbelnich/actions/workflows/checks.yml/badge.svg" alt="Checks"></a>
  <a href="https://github.com/Blarks-de/radiosabbelnich/releases"><img src="https://img.shields.io/github/downloads/Blarks-de/radiosabbelnich/total?label=downloads" alt="Downloads"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-GPLv3-blue.svg" alt="License"></a>
  <img src="https://img.shields.io/badge/Windows-Docker%20Desktop-0078D6?logo=windows&logoColor=white" alt="Windows">
  <img src="https://img.shields.io/badge/Linux-supported-FCC624?logo=linux&logoColor=black" alt="Linux">
  <img src="https://img.shields.io/badge/macOS-Docker%20Desktop-000000?logo=apple&logoColor=white" alt="macOS">
</p>

**📸 [View screenshots](screenshot/README.md)**

## What's new

**v1.50.0 (2027-01-01)** Choose a single ping or daily reports. Sharing an approximate location is optional.

**v1.49.0 (2027-01-01)** The radio asks once whether it may report anonymously. You can change your choice under System.

**v1.48.0 (2027-01-01):** Title, artist and station logo now also show up in "Now Playing" on the Mac and on lock screens, and media keys work, including switching stations ([instructions](#media-keys-and-lock-screen)).

**v1.47.0 (2026-12-30):** Learning trailers, in trial mode for now: confirm recordings made with ZAP at `/trailer`, and RadioSabbelNich notes where they run again ([instructions](#learning-trailers-trial-mode)). Nothing is switched yet.

**v1.46.0 (2026-12-30):** The player also plays from any number of folders. The two cards on the config page now carry clearer names and point to each other.

**v1.45.0 (2026-12-29):** On request, every press of ZAP saves the station's last 90 seconds, as material for detecting trailers later ([instructions](#keeping-the-audio-when-you-zap)). Off by default.

**v1.44.0 (2026-12-29):** The news break plays from any number of MP3 folders. A title only repeats once all have played, even across a restart.

**v1.43.0 (2026-12-29):** The AI check respects the limits of the free Gemini tier and carries on by itself after a pause. OpenAI can be configured as an alternative.

**v1.42.0 (2026-12-29):** Test run: an AI checks whether learned ad samples are actually music, with a blind test at `/ki-test` ([instructions](#having-an-ai-check-the-samples-test)). Off by default.

**v1.41.0 (2026-12-28):** Try out stations in the station list: "Try" plays one, "STOP" brings back the previous one.

**v1.40.0 (2026-12-27):** `scripts/weltreise_csv.py` finds stations from 16 distant countries, tests them and writes a file for the CSV import.

**v1.39.0 (2026-12-27):** Station lists can be imported from a CSV file ("＋ Add station" → "CSV file"), with a preview before anything is saved. Existing stations get country, German state and extra details.

**v1.38.0 (2026-12-27):** Updates at the press of a button on the web page. Run `./radiosabbelnich.sh update` and then `./radiosabbelnich.sh install-updater` once; after that the button is all you need. "⚡ ZAP!" now sits large right below "Now playing".

**v1.37.0 (2026-12-27):** Tags added to news break MP3s are shown on the start page for 15 minutes.

**v1.36.0 (2026-12-27):** Missing tags can be written to the news break MP3s (off by default, needs `NEWS_MP3_MODE=rw` in `.env`).

**v1.35.0 (2026-12-27):** If an MP3 played during the news break lacks album or year, they are looked up online, as for radio songs.

**v1.34.1 (2026-12-27):** Album and year are also found when the station omits the backing band ("Bob Marley" instead of "Bob Marley & The Wailers").

**v1.34.0 (2026-12-27):** Album and year for the current song now come from iTunes first and usually appear at once; MusicBrainz corrects them if needed.

**v1.33.1 (2026-12-27):** New symbols in the "Now playing" card: 📻 station, 📍 location, 🎵 title, 💿 album.

**v1.33.0 (2026-12-27):** If the connection drops while listening on the start page, for example on mobile data, it reconnects on its own.

**v1.32.0 (2026-12-27):** Read-only API for statistics and events ([guide, in German](docs/API.md#statistik-und-ereignisse-abholen-lese-api-v1)), with its own token and off by default. Station switches, outages, restarts and stalls are now recorded individually, as are interruptions on the listener side, with device type and Wi-Fi/mobile data.

**v1.31.0 (2026-12-26):** Remote control API for scripts and AI agents ([guide, in German](docs/API.md)), off by default. It can also stop and resume the radio.

**v1.30.3 (2026-12-26):** A German state without a country is now saved (country = DE). Language, country and state have visible labels in the station editor.

**v1.30.2 (2026-12-25):** The installed web app uses the RadioSabbelNich logo as its icon.

**v1.30.1 (2026-12-25):** DLNA devices get the RadioSabbelNich logo instead of a placeholder.

**v1.30.0 (2026-12-23):** Optionally VLC, TVs and AV receivers find the radio on the home network by themselves ([DLNA](#automatic-discovery-on-the-home-network-dlna)).

**v1.29.0 (2026-12-22):** Gap check: the statistics page shows which stations went silent, how often and for how long.

**v1.28.2 (2026-12-21):** `./radiosabbelnich.sh update` rebuilds when the container is older than the repository.

**v1.28.1 (2026-12-19):** The Shellcheck run on GitHub works again.

**v1.28.0 (2026-12-19):** Christmas song statistics and a grumpy fir tree on the "Christmas!" button.

**v1.27.0 (2026-12-19):** Skip Christmas songs (off, during a period or always), a "Christmas!" button, optional online check with Apple/iTunes.

**v1.26.0 (2026-12-19):** Origin check: at night all stations are looked up on radio-browser.info, deviations in country/state show up as suggestions.

**v1.25.8 (2026-12-19):** Icecast burst back to the default (64 KB), the smaller one did not help in Chrome.

**v1.25.7 (2026-12-19):** Smaller Icecast burst (32 KB): station switches are audible sooner.

**v1.25.6 (2026-12-19):** Faster switching to buffered stations: the first audio comes straight from the buffer.

**v1.25.5 (2026-12-19):** Removed Tailscale leftovers, examples now use the Netbird address.

**v1.25.4 (2026-12-19):** Switching to a partly filled pre-buffer no longer stays silent for seconds.

**v1.25.3 (2026-12-12):** [Survey](#survey): who is using RadioSabbelNich?

**v1.25.2 (2026-12-12):** [Screenshots](screenshot/README.md) of the interface on a page of their own.

**v1.25.0 (2026-12-12):** Eleven more languages (Nederlands, Plattdüütsch,
Čeština, Українська, Schwiizerdütsch, Norsk, Svenska, Suomi, العربية, 简体中文,
繁體中文), Arabic with a mirrored interface.

**v1.24.0 (2026-12-12):** Seven new languages (Dansk, Français, Español,
Italiano, Português, Polski, Türkçe), language choice with flags, text buttons
in every non-German language, "Mute" right below the control panel.

**v1.23.1 (2026-12-10):** Four equally sized square neon buttons, flatter control panel.
Since v1.23.0: Neon images for Radio/Player and previous/next station
(the latter in German only), larger VLC and phone buttons.
Since v1.22.2: Flush control panel: four boxes without gaps, the round button sits
at the centre and bites the inner corners.
Since v1.22.1: The round centre button always shows start (triangle) and stop
(square) together, the active action highlighted.
Since v1.22.0: New control panel on the start page: grid around a round
Start/Stop button, own icons for VLC and phone.
Since v1.21.0: "Buffering in parallel" on the start page: shows what is playing
on the prebuffered stations, one tap switches there.
Since v1.20.0: station weighting, "Back" returns to the station heard last.
Since v1.19.0: config page in five tabs.
Since v1.18.0: station info in the station list (config page, default: off).
Since v1.17.0 also the statistics page 📊. All changes: [CHANGELOG.md](CHANGELOG.md) (German)

## What is RadioSabbelNich?

A small service for people who want radio without the chatter:
RadioSabbelNich listens to several internet radio stations at once and
switches away as soon as someone starts talking — presenting, news, ads and
jingles. What's left (ideally) is just music.

**What it does:**

- continuously detects speech in the audio and zaps to the next station that
  is playing music; recurring ads and jingles are recognized right away by
  their audio fingerprint
- re-streams the result via Icecast, to be heard on your home network with
  VLC, in the browser or any other streaming client
- shows what is playing in the web interface, with album and release year
  where possible
- optionally leaves chosen artists alone ("No zapping here")
- can play your own MP3s during the news and your music collection as a
  player

## ⚠️ Private use only, local network only — no public deployment

**RadioSabbelNich is explicitly not meant for public deployment.** The
Icecast port (8000) and the web interface port (5000) must never be
exposed directly to the open internet (no port forwarding, no public
reverse proxy) — RadioSabbelNich always runs only on your own trusted
home network, reachable exclusively from devices on that local network.
Two concrete reasons:

- **Resources**: an openly reachable Icecast mount point will sooner
  or later be found (scanners, streaming aggregators, hotlinking) —
  and then potentially half the internet starts pulling bandwidth and
  CPU time uncontrolled, in a way you can never fully rein back in.
- **Copyright**: RadioSabbelNich re-streams other people's licensed radio
  programs. For private personal use inside your own local network
  that's one thing — made publicly accessible, it's an unlicensed public
  performance of copyrighted content. There is no shortage of law
  firms for whom that's exactly a business model.

The web interface and config page also have no authentication
whatsoever (see below) — another reason "briefly making it publicly
reachable" is a bad idea.

**Name change:** the project started as *RadioZapper*, was briefly called
*KeinSabbelRadio* and is now *RadioSabbelNich* — and that's what it stays.

## Survey

**Is anyone besides me using RadioSabbelNich?**

The radio or music page asks once per installation. Change your choice under **Configuration → System → Optional report** and save it. The choice applies to every browser using the same radio and persists in `data/usage/state.json` across updates and restarts. The standalone Android app does not take part in this survey.

- **No, thanks** disables reporting. Closing the prompt without answering also leaves it off.
- **Just once** allows one attempt with no retries, even on failure. If the radio has previously attempted a report, this stops daily reporting without another ping.
- **Yes, daily** allows at most one report per UTC day while the Docker service is running.

The radio sends the report type, location permission, software version, days since the previous confirmed report (up to 30, zero for the first) and whether the first confirmed report was at least 90 days ago to `radiosabbelnich.de/radio/aktiv` over HTTPS. No identifier, stations, tracks or listening duration. This includes running radios without listeners.

A separate checkbox allows the server to estimate the country and, when available, the city or region from the connection IP using a local database. If you previously enabled daily reports, they continue without location permission after the update. For a single ping, check the box before sending. Past reports cannot be assigned a location retroactively. The estimate may reflect an ISP or VPN. Only daily totals are stored. The IP is never saved and access logging is disabled for this route.

**How are radios counted?** The estimate aims to count each radio once per period for today, the last 7 days and the last 30 days. The radio keeps track of the date of its last confirmed report. A single ping counts only while its date falls within the period.

Location totals count every ping. A radio reporting daily can appear up to 30 times in 30 days. The server keeps separate totals for locations, report types and versions. Individual contributions can still stand out in small groups.

Feel free to leave a comment in the discussion too.

[github.com/Blarks-de/radiosabbelnich/discussions/1](https://github.com/Blarks-de/radiosabbelnich/discussions/1)

Cheers\
Jens from Hamburg

## How detection works

1. **Silero VAD** (a neural network specialized in speech detection)
   continuously classifies ~1-second windows of the current station as
   speech or music. If VAD isn't available (e.g. for environment
   reasons), a simpler signal heuristic automatically takes over
   (zero-crossing rate/spectral flatness/energy modulation).
2. Once speech detection holds up for a few seconds in a row,
   RadioSabbelNich cycles to the next enabled station until music is
   playing again.
3. In parallel, **audio fingerprinting** runs (a Shazam-style
   constellation-map approach): detected speech clips are hashed and
   compared against a SQLite database of clips already heard. If a
   clip is already known (e.g. a recurring ad spot or station jingle),
   RadioSabbelNich switches immediately instead of waiting out the full
   speech-detection time.

Neither mechanism is perfect — that's what the correction buttons in
the web interface are for (see below).

## Handling dead stations (watchdog)

Not every station URL stays playable forever — imported lists contain
stale entries, and even a working station can go silent for minutes at
a time. So this doesn't stall playback entirely:

- If the **current** station delivers nothing for three analysis
  windows in a row, it's pulled from rotation for 5 minutes and
  RadioSabbelNich automatically switches on (`STREAM_FAILURE_LIMIT`/
  `STATION_DEAD_COOLDOWN` in `radiosabbelnich.py`).
- If the **current** station keeps delivering technically valid data but
  only silence/noise for 30 seconds straight ("dead air" — a problem on
  the station's own end, actually observed in the wild), it's treated
  exactly the same: same block, same automatic switch
  (`SILENCE_DBFS_THRESHOLD`/`SILENCE_DURATION_LIMIT`).
- If a **background buffer** dies, its station is immediately put on
  the same block list instead of being reconnected every second.
- Blocked stations are skipped during automatic switching and aren't
  buffered. After the 5 minutes are up they automatically get another
  chance — a manual click in the web interface lifts the block right
  away.

Without this watchdog, a single dead station could stall the entire
player: this actually happened with an imported DASH URL that ffprobe
correctly flagged as "has audio" during import, but that ffmpeg can't
play continuously — 3569 reconnect attempts over 8.5 hours, Icecast
mount silent the whole time.

## Station weighting

Every station has a weight from 0 to 9 (default 0), set in the station list
with − / + or under "Edit" (`weight` in `stations.json`). A station with
weight w appears w+1 times in the schedule: 0 = normal, 9 = ten times as
often.

- The schedule is a fixed round, not random. A station's slots are spread
  evenly and it never comes twice in a row.
- With all stations at 0 it goes round alphabetically as before.
- If one station would hold more than half of all slots (possible with few
  active stations), it only comes every second time.
- The weight decides how often a station comes up, not for how long: if
  there is a lot of talk, it is still left.
- On the start page weighted stations show a ★ with the number.

## Look-ahead buffering & playout delay

RadioSabbelNich keeps the next stations of the schedule running in the
background and buffers the last `prebuffer_seconds` seconds of each
(default 10s, configurable under `/config`, takes effect immediately, no
restart needed). That buffer serves two purposes at once:

1. **Seamless switching**: switching to a buffered station (automatically
   or manually) takes over the already-running source immediately instead
   of reconnecting — no reconnect stutter.
2. **Listener delay for speech detection**: the same buffer also delays
   the broadcast of the CURRENTLY playing station by exactly
   `prebuffer_seconds`. Speech detection (VAD/heuristic/STT/fingerprint)
   runs on freshly arrived audio that the listener only gets after this
   delay — talk/ads can therefore be detected and switched away from
   BEFORE it reaches the listener, not just after.  Costs extra
   bandwidth/CPU (one extra ffmpeg process per buffered station, running
   alongside the current one; the default of 5 stations × 10s is
   uncritical on typical home hardware).

A switch takes over the target buffer's entire window sequence in one
go — output continues afterwards in the same one-second cadence as
before: no gap, no duplicated audio, no cumulative drift from real time
(verified: the delay stays constant, it doesn't grow with every zap).

**Limitation**: if a switch lands on a station that is NOT currently
buffered (e.g. a manual click outside the next `prebuffer_count` stations
in rotation, or an emergency switch because all buffered candidates are
themselves dead), that station plays without delay — instant reaction to
the click, but without the look-ahead benefit until the next switch hits
a buffered station again. A gapless transition from 0 to full delay isn't
possible without time-stretching/pitch manipulation, so it's deliberately
not attempted.

**News break timing shifts accordingly**: if the current station is
running with full delay, the news-break MP3 reaches the listener up to
`prebuffer_seconds` later than the actual top/bottom of the hour — the
window length itself (`window_minutes`) is unaffected.

## News break

Practically every radio station reads the news on the hour and half
hour. Instead, RadioSabbelNich can play a random MP3 from a local folder
for a short time window (e.g. your own jingles/music from an SMB
mount) — afterwards it automatically resumes the paused station, as
normal.

Configured via the `news_break` block in `settings.json`, adjustable
through the news break music card in the "Breaks & zapping" tab of the
config page (`/config`), or directly via the API. The player's folders are
separate and have their own card:

```json
"news_break": {
  "enabled": false,
  "mp3_folders": ["/app/news_mp3"],
  "window_minutes": 2.0,
  "enabled_hours": null,
  "ad_prebuffer_enabled": false,
  "ad_prebuffer_lead_seconds": 20.0,
  "require_speech_in_window": false,
  "speech_gate_window_minutes": 2.0,
  "speech_gate_streak": 3,
  "tag_missing": false
}
```

- **`enabled`** — feature on/off.
- **`mp3_folders`** — any number of container-internal paths (not the host
  paths!). On the config page, pick one in the folder browser, "Add folder",
  save. ✕ removes only the entry, never files. Anything below `/app/news_mp3`
  is allowed, which is the host folder `NEWS_MP3_FOLDER` from `.env` (changing
  it needs a container restart). Music outside of it only works if that folder
  starts further up.
  - Subfolders are included, up to 5 levels deep. If folders overlap, each file
    counts once.
  - Titles are picked at random across all folders and only repeat once all
    have played. The progress lives in `data/news_state/` and survives restarts.
  - Reading happens in the background: on start, after changes and every six
    hours.
  - Missing or empty folders are skipped, marked in the list, logged and checked
    again every five minutes. If none is usable, the radio keeps playing and the
    start page says so.
  - The single `mp3_folder` from versions up to v1.43 automatically becomes the
    first entry.
- **`window_minutes`** — how many minutes before/after :00 and :30 the
  feature is active.
- **`enabled_hours`** — optional `[start, end]`, e.g. `[6, 22]` for
  "only 6am–10pm"; `null` = around the clock. No overnight wraparound
  (22–6 is not supported).
- **`ad_prebuffer_enabled`** (off by default) — "skip
  the ad block after the break (experimental)" on the config page. In
  the last `ad_prebuffer_lead_seconds` of the running break MP3,
  RadioSabbelNich already connects to the paused station in the
  background and listens along without playing it audibly — if music is
  already playing there in time instead of an ad block, playback jumps
  straight into it once the break ends. Best-effort, not a hard
  guarantee: a live radio stream can't be fast-forwarded, so a longer ad
  block (or the check landing exactly on a short voice-over/jingle)
  still plays live like today.
- **`ad_prebuffer_lead_seconds`** — how many seconds before the
  (expected) end of the break MP3 the background listening starts
  (default 20s, range 1–120s). The MP3's duration is read via `mutagen`
  each time a break MP3 starts — if the file isn't readable that way,
  the trigger simply stays inactive for that MP3.
- **`require_speech_in_window`** (off by default) —
  "only start the break when speech is detected (experimental)" on the
  config page. Without it, the break starts purely on a timer, even if
  the live station is still playing music. With it enabled, in addition
  to the normal time window a separate, usually narrower tolerance
  window (`speech_gate_window_minutes`) must be reached AND
  `speech_gate_streak` consecutive analysis windows must have been
  classified as speech — otherwise the time window simply passes and
  the break is skipped for that occasion. Automatically bypassed (= old
  behavior) when the Sabbelfilter is disabled.
- **`speech_gate_window_minutes`** — its own tolerance window around
  :00/:30 for the speech gate (default 2 min, range 0.1–15 min),
  independent of `window_minutes` (which still only controls how long
  the break keeps reloading MP3s after it starts). Should not be larger
  than `window_minutes`, or the trigger can fire surprisingly late.
- **`speech_gate_streak`** — how many consecutive analysis windows must
  be classified as speech before the gate lets the break start (default
  3, range 1–20).
- **`tag_missing`** (off by default) — adds missing details (artist, title,
  album, year) to the break MP3 once it has finished playing. Existing details
  are never changed, files are never renamed. Only answers confirmed by a
  MusicBrainz reply are written, and never for live, unplugged or acoustic
  versions. The folder is mounted read-only by default: set
  `NEWS_MP3_MODE=rw` in `.env`, then run `docker compose up -d radiosabbelnich`.
  What was added is shown on the start page for 15 minutes (at most the last
  three files) and in the log.

Alternatively, set it directly via the API (e.g. for scripts):
```bash
curl -X POST http://<host>:5000/api/config/settings \
     -H 'Content-Type: application/json' \
     -d '{"news_break_enabled": true, "news_break_window_minutes": 2}'
```

A time window is served at most once — if an MP3 finishes before the
remaining window is over, another random MP3 is automatically loaded
(no immediate repeat, as long as the folder has more than one file)
until `window_minutes` has elapsed. The MP3 currently playing is
**always played to the end**, even if `window_minutes` runs out while
it's playing — the break may end up running a bit longer than
configured rather than cutting a track off mid-playback. Only after
that does it automatically return to the paused station. A manual
station switch during the break
cancels it immediately (a manual decision beats automation, as
everywhere else in RadioSabbelNich). During the break, automatic speech
detection (VAD/heuristic/fingerprint) is also paused — the MP3 itself
may well contain speech, and that shouldn't be misread as "presenting"
on the actual station. On the radio home page, a tag display (via
mutagen, format-agnostic) shows the playing MP3's
title/artist/album/year instead of just the filename — see "Player
mode" below for details (same display, same fallback behavior).

## Player mode (foundation)

First implementation step of the music library idea described further
below under "Future features": a **standalone, persisted mode**
alongside normal radio operation — switchable on both the radio and the
player page via a clearly visible toggle ("📻 Radio" / "🎵 Player")
(internally, in `settings.json`/code, the mode is named `music`).
In player mode, all automatic
detection (VAD/heuristic/STT/fingerprint) is off, not just paused —
only local music plays, nothing gets analyzed. The mode survives a
container restart (stored in `settings.json`) and also
**automatically starts playback** (first track of the first
folder), both after a restart with the player mode already saved and on
a manual switch from radio to player.

On the standalone `/musik` page ("🎵 Player"):

- The selected music folders are displayed as **real host paths**
  (translated server-side from the container path, via
  `MUSIC_LIBRARY_FOLDER` from `.env`). A "Change path" button leads to the
  folder list on the config page (see below).
- Two button groups, "Categories" (schnell/langsam/rock/klassik) and
  "Favorites" (Queen/Pavarotti) — currently pure placeholders with no
  function; real filtering (categories on metadata/tags like BPM/genre,
  favorites on the artist tag) arrives with the music scan (roadmap
  phase 1 below).
- A big play/stop button plus back/next — plays the music files in the
  all folders including subfolders (up to 5 levels deep): folders in list
  order, alphabetically within each, looping forever until stop is pressed.
  If folders overlap, each file counts once.
  This single button is
  also the only visible control for actually listening: a hidden
  `<audio>` element (no control bar of its own) automatically follows
  the playback state.
- No banner image on this page — a tidier,
  standalone look instead of the radio page's elements.
- **Tag display**: below the filename/progress line
  ("Track (i/total)"), a second/third line shows the metadata read via
  mutagen — "Artist – Title" and "Album (Year)", format-agnostic (MP3,
  FLAC, OGG, M4A/AAC, WAV, APE). No title tag → falls back to the
  filename; missing album/year → that second line is omitted entirely
  instead of a placeholder like "Album: –". The same display runs on the
  radio home page whenever a news-break MP3 is playing (see "News break"
  above).

The folders are listed on the config page in the music collection card
(`music_library.paths` in `settings.json`): pick one in the folder browser, "Add
folder", save. ✕ removes only the entry, never files. Anything below
`/app/music_library` is allowed, which is the host folder `MUSIC_LIBRARY_FOLDER`
from `.env`. The single folder from versions up to v1.45 automatically becomes the
first entry.

Folders are read in the background, as for the news break. Right after a change the
player waits up to 30 seconds for that. Missing or empty folders are skipped and
marked in the list.

The news break's list is independent, even if both point to the same collection.

## STT speech filter

Silero VAD/the signal heuristic detect "is there a human voice here" —
sung music often counts as a false positive there too. The STT speech
filter (`stt_filter.py`) instead listens via speech-to-text for whether
*coherent text in the expected language* is currently audible, and
feeds that in as an additional signal for the switch decision.

Two interchangeable engines, never loaded at the same time:

- **Vosk** — a small Kaldi model, lightweight and usable on a Raspberry
  Pi. Needs its own model **per language**.
- **Whisper** (via `faster-whisper`) — more accurate, but noticeably
  more resource-hungry, even as the "tiny" model. A single loaded model
  covers any number of languages (the language code is just passed per
  analysis) — with Whisper, an extra language costs no extra RAM.

### Multi-language: language per station

Which language is checked for a station can be set **directly on the
station** in the station list on the config page (a "Language" dropdown
when editing/adding, a language badge in the normal station row) — since
2026-08-29, before that it only worked via the station **category**.
Without its own selection ("default"), a station still falls back to the
category assignment (see "🏷 Kategorie-Sprachen" below) and then to
German — existing installations that only used the category mapping keep
working unchanged. The config page has two sections for this below
"🗣 STT-Sprachfilter":

- **🌐 STT-Sprachen** — sets up which languages are available at all:
  language code (free text, e.g. `en`, `fr` — no fixed list, since Vosk
  models have to be sourced manually anyway), a model path for engine
  "Vosk", plus an (empirically determined, see below) confidence
  threshold. Entering an existing language code again updates it instead
  of duplicating it. Each row also shows the load state (✅ loaded / ⚠
  error message / not loaded yet) — with Vosk, each language model is
  loaded **lazily** on its first actual sample, not already when saved.
  Only language codes set up here appear in the station dropdown and in
  the category-language table.
- **🏷 Kategorie-Sprachen** — assigns one of the languages configured
  above to each of the fixed categories, as a fallback for stations
  without their own language selection. Categories without a selection
  default to German (`de`).

With Vosk, never more than **2 language models are loaded at once** (for
RAM reasons, see weak hardware/Pi) — with more configured languages, the
least recently used one is evicted automatically (LRU) and reloaded on
next demand. If a station's expected language changes (e.g. through a
station switch), a not-yet-expired STT reading from the PREVIOUS
language is discarded instead of being reused incorrectly.

**Downloading new languages with one click (since 2026-08-29)**: under
"🌐 STT-Sprachen" there's a dropdown of known Vosk models (curated list in
`python/vosk_catalog.py`, small/large per language, original source
[alphacephei.com/vosk/models](https://alphacephei.com/vosk/models)) plus
a "⬇️ Download" button — download, unpacking and adding the entry all
happen automatically, **no console access needed**. A progress bar shows
MB/percent during the download. The confidence threshold is set to a
placeholder (0.6) initially — use the calibration wizard below to measure
it empirically, same as for de/en. Lands under the writable shared mount
`VOSK_MODELS_FOLDER` (default `./data/vosk-models`, see
`docker-compose.yml`) — unlike `VOSK_MODEL_FOLDER`/`_EN` below, adding
another language here needs **no** extra `docker-compose.yml` line or
restart. Deleting a language downloaded this way offers a "+ Delete
files" option in addition to "Remove entry only", to actually free the
disk space.

**Mounting manually** (fallback for models outside the catalog, or the
original, still-supported route): the bundled `VOSK_MODEL_FOLDER` mount
in `docker-compose.yml` covers exactly ONE model (default: German,
`/app/vosk-model-de`). For another language, add your own extra line to
`docker-compose.yml`, e.g.:

```yaml
      - ${VOSK_MODEL_FOLDER_EN:-./data/vosk-model-en}:/app/vosk-model-en:ro
```

and enter the resulting container path (`/app/vosk-model-en`) as the
model path under "🌐 STT-Sprachen" — then `docker compose up -d --build
radiosabbelnich` so the new mount takes effect. This route mounts
read-only, so there's deliberately no "delete files" option for languages
entered this way (see above).

### Automatic station language detection (`vosk_language_check.py`)

Instead of tagging every station by hand in the station list (see
"Multi-language: language per station" above), a script can figure it out
automatically: `vosk_language_check.py` listens in on each station briefly
(30s by default, via ffmpeg like the station import) and checks the
recording against every language configured under "🌐 STT-Sprachen". Only
a clear winner (noticeably more hits than any other language) gets
tagged — with too little speech in the window or a close result, the
station is left alone ("unclear") instead of guessing wrong.

```bash
docker exec radiosabbelnich python3 vosk_language_check.py              # report only, changes nothing
docker exec radiosabbelnich python3 vosk_language_check.py --apply      # applies clear hits
```

Key options: `--apply` actually writes (without it, only a JSON report
under `/app/logs/vosk_language_check_report.json`, lands under
`data/logs/` on the host via the `logs/` mount); `--all` re-checks
already-tagged stations too (existing tags are still never overwritten
without an additional `--force` — a manual assignment counts as a
deliberate decision); `--include-disabled` also covers disabled stations
(default: only ones currently in rotation — with many unsorted imported
stations this can noticeably extend the runtime); `--category`/`--limit`/
`--languages` narrow things down further; `--capture-seconds`/
`--concurrency` control the recording length and how many stations are
checked at once (lower than for station import, since this additionally
carries STT compute load that shares the container with the running main
loop).

**Reload after `--apply`**: the script writes directly to `stations.json`,
but runs as a SEPARATE process without access to the main loop's
in-memory state (`SwitcherState`) — after successfully applying
languages it therefore automatically triggers a reload via the local
config API (internal, `localhost:5000`, works regardless of whether
HTTPS is enabled). Best-effort: if the WebUI isn't reachable right then
(e.g. `--webui-port 0`, or mid-restart), the already-written changes just
wait for the next reload that happens anyway — no data loss, only a
delayed effect, and the script reports this clearly at the end.

### Nightly station scan (WebUI feature)

An alternative to `vosk_language_check.py` above, built directly into the
WebUI instead of running via `docker exec`: the "🌙 Nightly station scan"
section on the config page automatically detects each station's spoken
language using **Whisper** (`faster-whisper`, already bundled in the
image) — unlike Vosk this needs **no language-specific model**, any
language Whisper knows is detected without an extra download.
**Disabled** by default like every new feature here.

Per-station flow: connect via ffmpeg, use the existing Silero VAD
(`speech_detector.py`, the same one used live) to collect only the
windows that actually contain speech, until enough continuous speech has
accumulated (default 25s) or a cutoff time is reached (default 150s) —
then Whisper estimates the language plus confidence. Three possible
outcomes, none of them a failure:

- **Language detected** (e.g. "English (87%)")
- **Mostly music, no speech detected** — the station delivers audio, but
  not enough continuous speech showed up in the window (typical for
  music-heavy stations)
- **Not reachable** — the stream delivered no audio at all during the
  entire wait time

**Nothing gets applied automatically.** Every finding lands as a
suggestion in its own table below the settings ("Station", "Result",
Apply/Discard) — only a deliberate click on "Apply" sets the station's
`language` field (see "Multi-language: language per station" above) and
triggers the same reload mechanism as setting it manually.

**Configuration**: time window (default 02–05, an automatic run starts
at most once per calendar day once the window is reached), Whisper model
size, cutoff time/minimum speech amount per station, number of stations
checked at once (default **1**, deliberately strictly sequential — this
job runs unattended and shares the host with the running main loop, see
ARCHITECTURE.md for the resource trade-off). The "🌙 Scan now" button
works anytime, regardless of the time window.

**Covers the whole station list since 2026-08-29** (previously active
stations only) — every station without its own `language` field is
checked, **active ones always first**, disabled ones only afterwards
(most of those were never deliberately disabled, just never checked yet,
e.g. after a station import). Within each of these two groups, "longest
since last scanned / never scanned" still applies. With several hundred
stations, a first full pass spans multiple nights — the progress
(`night_scan.scanned_at`) survives that without issue, a night window
simply picks up where the previous one left off. A progress line above
the suggestions table shows "X of Y active, Z of W disabled stations
scanned so far". Stations that already have a language assigned are
never re-checked. Suggestions for disabled stations show up in the same
table as active ones (with a "active"/"disabled" status column) —
applying one only sets the language, enabling the station stays a
deliberately separate, manual decision on the regular station list.

### Calibration wizard

Instead of guessing `confidence_threshold`, the config page has a "🧪
Schwellwert-Kalibrierung" section below "🏷 Kategorie-Sprachen" — it
reproduces the same method originally used to derive the German default
(0.75, see above), just guided instead of reading it off the logs by
hand:

1. Enter a language code (for Vosk, the language must already be set up
   with a model path under "🌐 STT-Sprachen" first; not needed for
   Whisper) and click "🧪 Start calibration". Requirement: the STT filter
   and chatter filter must be active (otherwise STT doesn't sample at
   all, see above).
2. Manually switch to a station with guaranteed real speech in that
   language on the player page (e.g. a news channel) and let it run for
   a few minutes — the wizard page shows the sample count as well as
   confidence min/max/average live (polled every 2s).
3. Switch to the "🎵 Musik-Stufe" and manually switch to a music station
   in the same language, again let it collect for a few minutes.
4. Once both stages have samples, a suggestion appears (the boundary
   between the highest measured music value and the lowest measured
   speech value, with a safety margin toward the speech side) — "Apply"
   saves it directly as that language's `confidence_threshold`. If speech
   and music don't separate cleanly in the measured sample (overlap), the
   suggestion shows a warning instead of being applied silently — usually
   more samples or a different test station help.

Samples where STT recognized no text at all (pause/jingle/ad break
during the speech stage, a purely instrumental passage during the music
stage) do NOT count toward the statistics — empty text means "no
judgment formed", not "recognized with low confidence". Important when
picking the music-stage station: many commercial radio stations have a
substantial spoken share (ads, DJ links between songs) — that alone can
cause an unclean separation, with no recognition error involved. A
station with as little talk as possible gives better results.

**Important**: calibration itself never switches anything — which
station is playing is decided exclusively on the player page. While a
calibration is running, automatic station switching is also completely
paused (not just for the calibration language), so that an STT result
distorted by the forced test language can't trigger a switch mid-
calibration — the running station stays put until calibration ends.

### Configuration in detail

Configured via the `stt_filter` block in `settings.json` (languages
themselves managed via `set_stt_language()`/`delete_stt_language()`,
don't edit the block directly):

```json
"stt_filter": {
  "enabled": false,
  "engine": "vosk",
  "whisper_model_size": "tiny",
  "sample_interval_seconds": 8.0,
  "combine_mode": "and",
  "languages": {
    "de": {"vosk_model_path": "/app/vosk-model-de", "confidence_threshold": 0.75}
  },
  "category_languages": {}
}
```

- **`enabled`** — feature on/off.
- **`engine`** — `"vosk"` or `"whisper"`, GLOBAL for all configured
  languages at once (see above for why the two are never mixed).
- **`whisper_model_size`** — e.g. `"tiny"`, `"base"` (see the
  faster-whisper docs for further sizes), also global. Models are
  automatically downloaded from HuggingFace on first use and cached in a
  persistent volume (no manual download needed, but first activation
  needs internet access and some time).
- **`sample_interval_seconds`** — how often a short clip (~3s) is
  taken for analysis. Runs continuously in the background, independent
  of the current VAD result (never blocks the main loop).
- **`languages.<code>.vosk_model_path`** — a container-internal path
  (not the host path!) to an unpacked Vosk model for that language, see
  above. German models are available at
  [alphacephei.com/vosk/models](https://alphacephei.com/vosk/models) —
  `vosk-model-small-de-0.15` (~45 MB) for weaker hardware/Pi,
  `vosk-model-de-0.21` (~1 GB) for more accuracy; for other languages,
  look for the matching model on the same site.
- **`languages.<code>.confidence_threshold`** — the (best-effort)
  confidence above which a sample counts as "coherent text in that
  language". The de default (0.75) is **empirically measured**, not
  guessed: 10 live clips from Deutschlandfunk (speech) never dropped
  below 0.83 confidence, 30 live clips from three Schlager stations
  (sung German music) averaged 0.38 — 0.75 sits safely below the speech
  minimum. The same method applies to any further language: listen in
  for a few minutes against a known speech AND a known music station in
  that language; detected text/confidence values are logged to
  `logs/radiosabbelnich.log` for this.
- **`category_languages`** — category → language code (see above),
  managed via the "🏷 Kategorie-Sprachen" table. Only a fallback for
  stations without their own language — see the per-station `language`
  field in `stations.json`, managed via the language dropdown in the
  station list.
- **`combine_mode`** — how the STT result is combined with VAD/
  heuristic: `"and"` (default) requires both to say "speech" — this
  lets a large share of music sung in that language (VAD says yes, STT
  usually detects no coherent text) correctly pass through as music.
  **Not a silver bullet**: with clearly/slowly sung German Schlager,
  Vosk occasionally detects short, grammatically plausible word
  fragments with high confidence (~20% of Schlager clips in the test
  above despite the 0.75 threshold) — `"and"` noticeably reduces false
  switches on sung music, but doesn't eliminate them 100%. `"or"` is
  enough if either signal says "speech" — catches more actual
  presenting, but is again more prone to that same singing case.

Model not found or load error → only that language stays ineffective
(log entry, load state also visible per language on the config page),
RadioSabbelNich keeps running normally with the remaining languages/
stations. A crash of the engine on a single sample only skips that one
sample, not the main process.

## Song recognition

Recognizes playing music via a local Chromaprint fingerprint cache (phase 1)
and optionally identifies unknown songs via an AcoustID cloud lookup
(phase 2, [acoustid.org](https://acoustid.org), permanently free — replaces
the previous AudD as of 2026-09, whose quota was exhausted and which had no
subscription option anymore). Off by default like every new feature, only
enable it via `settings.json`/the `/api/config` API (no toggle on the
config page) — the exceptions are `skip_german_enabled` and the
`auto_language_*` values, see below.

Only runs in radio mode while music is currently detected: every
`interval_seconds`, a `snippet_seconds`-long sample is fingerprinted via
`fpcalc` (Chromaprint, see the Dockerfile) and checked against the local
cache — song-change detection first compares against the last song seen on
the same station, a full cache lookup only runs on an actual change. If the
local cache doesn't know the song yet AND `acoustid_lookup_enabled` (see
below) is on, AcoustID identifies it from the same Chromaprint fingerprint
(in the format AcoustID requires); on success, title/artist AND — if
AcoustID supplies them — album/release year/duration are written back into
the local cache and — while that song keeps playing — shown in the "now
playing" display on the player page (second line, "Album (Year) · m:ss",
same display format as news break/music library, minus the duration
there). Album/year/duration are optional — not every AcoustID match returns
all three, the display then just shows whatever is available.

```json
"song_recognition": {
  "enabled": false,
  "interval_seconds": 45.0,
  "snippet_seconds": 11.0,
  "similarity_threshold": 0.65,
  "acoustid_lookup_enabled": false,
  "skip_german_enabled": false,
  "auto_language_detect_enabled": false,
  "auto_language_whisper_model_size": "small",
  "auto_language_min_confidence": 0.8
}
```

- **`enabled`** — feature on/off (local fingerprinting, phase 1).
- **`interval_seconds`** — how often (in seconds of music playback) a new
  sample is taken.
- **`snippet_seconds`** — sample length. Only effective at process start
  (sizes an internal ring buffer) — changing it via `/config` needs a
  container restart, unlike the other values here.
- **`similarity_threshold`** — the Chromaprint similarity (0.0-1.0) above
  which two samples count as the same song. The default (0.65) is a
  **placeholder**, not yet calibrated against real stream audio (see
  `SESSION.md`) — before relying on it in production, the same method as
  for the STT threshold above is recommended: collect a few samples of the
  same song AND of different songs, check the observed gap in the logs.
- **`acoustid_lookup_enabled`** — AcoustID cloud lookup on cache miss,
  on/off (phase 2). Own switch, INDEPENDENT of `enabled` above — even
  though AcoustID is free, cloud requests shouldn't start unexpectedly just
  because phase 1 is already running. Only takes effect, in addition to
  `enabled=true`, when `ACOUSTID_API_KEY` is also set in `.env` (free key
  at [acoustid.org/new-application](https://acoustid.org/new-application))
  — without a key, it stays at phase 1 (no crash). A fixed internal minimum
  interval between cloud calls (60s) additionally keeps distance from
  AcoustID's fair-use limit (3 requests/second) in case
  `similarity_threshold` is too loose/strict in practice.
- **`skip_german_enabled`** — automatically skips songs marked as
  German-language (see "Hiding German-language music" below). Own switch,
  INDEPENDENT of `enabled`/`acoustid_lookup_enabled` above — anyone who
  only wants recognition/display shouldn't get surprise station skips. Own card
  "🇩🇪 Skip German songs" on the config page, "Breaks & zapping" tab. Current status is also shown as its
  own line in the startup log ("🇩🇪 Deutsch-Skip: aktiv/inaktiv").
- **`auto_language_detect_enabled`** — detects German vocals automatically
  via Whisper (see "Hiding German-language music" below). Own switch, off
  by default; checkbox right below `skip_german_enabled` on the config
  page, along with model and threshold.
- **`auto_language_whisper_model_size`** — `tiny`, `base` or `small`
  (default). Bigger = more accurate, but more CPU per song.
- **`auto_language_min_confidence`** — Whisper confidence for German
  (0.0–1.0, default 0.8) from which a song is marked as German.

Every comparison is also logged to `song_match_log`
(`data/song_fingerprints.db`) — `python3 check_song_calibration.py`
analyzes it (similarity distribution for hits/misses). **Note**: this
analysis is purely tautological (hit/miss is derived directly from the
comparison against the current `similarity_threshold`, not an independent
ground truth) — for real calibration, the AcoustID identifications from
phase 2 are more useful, since AcoustID provides an external reference
independent of the threshold.

**Listener gate**: song recognition (local fingerprinting AND cloud lookup)
automatically stops whenever nobody is listening to the restream — it would
otherwise cost CPU/unnecessary AcoustID requests for an audience that
doesn't exist. Checks the
current listener count on the restream mount every 60s via Icecast's admin
API (`ICECAST_ADMIN_URL`/`_USER`/`_PASSWORD`/`_MOUNT`, the same values used
for the listener count display); without a configured admin API or on a
lookup error, recognition stays fail-open/active (no silent outage).
Deliberately a **stop, not a pause**: as soon as the last listener leaves,
the internal ring buffer is cleared instead of frozen — otherwise, once the
first listener returns, it would still contain mostly stale pre-pause audio,
which could trigger a pointless/wrong first recognition attempt. After a
listener returns, the buffer needs `snippet_seconds` to refill before the
next analysis can start — the same as after a real station switch.

**Live status display for debugging**: whenever song recognition is active,
the "now playing" line on the player page shows a placeholder even without a
recognized song instead of staying empty — "🔍 not recognized yet" (active,
waiting for the next match) or "⏸ song recognition paused (no listeners)"
(listener gate is currently in effect). With the feature off, the line stays
completely empty as before.

If cloud lookup currently isn't working, this same line replaces the neutral
"🔍 not recognized yet" placeholder with the concrete reason instead of
looking indistinguishable from "running fine, just hasn't found the song
yet": "⚠️ AcoustID rate limit reached", "⚠️ AcoustID unreachable"
(network/timeout), or "⚠️ AcoustID error (code X)" (any other AcoustID
error code — AcoustID doesn't document a fixed error code scheme). If only
the API key is missing or `acoustid_lookup_enabled` is off, it stays at the
neutral "🔍 not recognized yet" — that's not an error state.

**Statistics section on the config page** ("🎵 Song recognition –
statistics", "Music" tab): shows metrics from
the existing tables, purely informational for observing/calibrating —
entries in the local DB, collection period, hit rate with similarity
percentiles/histogram for hits vs. misses (the same analysis as
`check_song_calibration.py`, now also here), top stations, and most-played
recognized songs. For the AcoustID cloud fallback, additionally: API key
configured yes/no, last status (see above), and requests today/last 7
days/total with a success rate — AcoustID is permanently free (only a
fair-use limit of 3 requests/second), so unlike the earlier AudD there's
no cost estimate here. Historical requests from before the switch from
AudD to AcoustID remain in the database but no longer count toward these
numbers. Only shown while `song_recognition.enabled` is on.

### Hiding German-language music

Independent of the [STT speech filter](#stt-speech-filter): that one
filters spoken language (presenting/ads), not sung language within a
song — this feature is for the latter. Every row in `song_fingerprints`
gets an `is_german_language` flag (unclassified/German/not German), filled
three ways:

- **Curated artist list**: a small, non-exhaustive hand list of known
  German-language artists is applied automatically as soon as AcoustID
  (phase 2) supplies title/artist — a pure cold-start convenience, no
  external data source, no extra caching.
- **Manually via the "German!" button**: right next to "⚡ ZAP!" on the
  player page, marks the currently playing song — usable before (or
  entirely without) AcoustID ever identifying it. A manual click always
  wins over the curated list.
- **Correction list on the config page**: in the song statistics
  ("Most-played recognized songs"), each of the top-10 songs can be
  marked/corrected as German/not German afterwards.

- **Automatically via Whisper** (`auto_language_detect_enabled`, off by
  default): every still-unclassified song gets a Whisper language
  detection on the song snippet that is recorded anyway. If the result is
  German with at least `auto_language_min_confidence`, the song is marked
  as German — so the skip also works for songs nobody has ever marked and
  AcoustID doesn't know. Other results are NOT stored as "not German", the
  song is simply checked again the next time it plays. Manual markings
  always win. The model (default `small`, ~460 MB) is downloaded to
  `data/whisper_cache/` on first use. Accuracy on real radio snippets:
  roughly two thirds of German songs are detected the first time they
  play, with no false alarms in the test (details in `SESSION.md`) —
  instrumental passages or very quiet vocals in the snippet stay
  unclassified.

The actual skip filter is toggled via `song_recognition.skip_german_enabled`
(see above) — while the DB is still empty/unclassified, the filter does
nothing; it grows over time (button use + curated list).

### Manual song tagging

Automatic recognition (local fingerprint cache + AcoustID) sometimes gets
it wrong or stays silent entirely — for that there's "✏️ Name manually"
right next to the "🇩🇪 German!" button on the player page. Same visibility
gating as that button: appears as soon as the currently playing song has a
`song_id` at all (a local fingerprint match is enough, title/artist don't
need to be known yet).

Clicking it opens a small input form with three fields — title and artist
are required, release year is optional (if set: a four-digit number). On
save, the `song_fingerprints` row already identified via fingerprint is
overwritten with the entered values and flagged `source = 'manual'`. That
flag then **permanently** wins against a (even later-arriving) AcoustID
match — a manual correction is therefore never overwritten again by a
subsequent automatic misidentification. Already-tagged songs show the
button as "✏️ Edit" instead (values can be corrected again at any time).

## Web interface language

The player and config pages are available in English (the base
language, built into the code) and, as external "language packs" (see
below), in German, Danish, Dutch, Low German (Hamburg), French, Spanish,
Italian, Portuguese, Polish, Czech, Ukrainian, Swiss German, Norwegian,
Swedish, Finnish, Turkish, Arabic and Chinese (simplified and traditional).
Switch it under `/config` → "🌐 Language", each language shown
with its flag (takes
effect within about a second, no restart needed — the page reloads
automatically after saving). The starting value for a fresh install
comes from `UI_LANGUAGE` in `.env` (default `en`, leaving it empty
works too) — once saved via the config page, that setting always wins
afterwards, even after restarting the container.

Everything visible in the browser is translated (labels, buttons,
messages). The log file and server-side error messages (e.g. for an
invalid setting) stay German regardless of this setting.

**Adding more languages**: any language besides English lives in its
own file under the `language/` folder (e.g. `language/Deutsch.lng` for
German) — similar to a Windows language pack. Format: simple
`Key=Value`, one line per text, `#` starts a comment. Two lines are
required at the top of the file, a third one picks the flag:

```
#!code=de
#!name=Deutsch
#!flag=de
```

Right-to-left languages add `#!dir=rtl`.

`code` is the machine code (shows up in `UI_LANGUAGE`/the saved
setting), `name` is the display name in the language choice, `flag` is the
flag's file name in `web/flags/` without `.svg` (add the SVG there if it is
missing; without the line the language has no flag). The
file doesn't need to be complete — a missing text automatically falls
back to the English base instead of crashing. A new `.lng` file takes
effect after `docker compose up -d --build radiosabbelnich` (language
files are baked into the image at build time like the rest of the
code, no bind mount).

The images for Radio/Player and previous/next station carry German or
fixed lettering. They therefore only appear in German; every other language
gets text buttons.

**All translations except German were made by an AI** and have not been
checked by native speakers. Corrections are welcome, especially for Low German
and Swiss German: one line in the matching file under `language/` is enough.

For Arabic (`#!dir=rtl` in the language file) the interface is mirrored right
to left; the playback buttons on the music page stay left to right, as on any
device. No fonts are shipped for Chinese and Arabic, the device's fonts are
used.

## Web interface

Reachable at `http://<host>:5000/`:

- The currently deployed version is shown in small text below the
  banner image (`VERSION` at the repo root, see version tracking in
  `CLAUDE.md`) — on both the player and config page.
- **⚙ top right** (fixed position, stays visible while scrolling) —
  leads to the config page (`/config`).
- **📻 Radio / 🎵 Player** — mode toggle at the top of the radio and the
  player page (see the dedicated section further up). Clicking the
  other mode switches to it AND jumps to the matching page (that's
  where the corresponding controls live).
- **Current station + "now playing"** — two lines: 🎵 the raw text the
  station currently sends (including self-promotion or show names), and 💿
  the recognized song, or "not recognized yet". Station
  names, ad phrases, web addresses and phone numbers do not count as songs.
  Text and title come from the same connection as the audio, so they match
  what you hear. For RADIO BOB! and R.SH the title disappears after the song
  ends (BOB) or after 5 minutes at the latest, otherwise it stays until the
  station replaces it. If a stream cannot be read directly (playlist, HLS, old
  server), ffmpeg plays it itself and the titles are queried separately.
  Titles from the fingerprint cache, AcoustID or
  manual naming are not shown in this box for now.
- **Config without interruption** — ⚙ opens the config page as an overlay on
  the main page, the radio keeps playing; "back" (link or browser button)
  closes it.
- **Statistics** — 📊 button next to the gear (config page, default: off).
  Opens over the player like the config page, switchable between 7 days,
  30 days and everything:
  - **Chatter ranking**: zaps per hour per station, split into presenter
    talk, jingle/ad and ZAP! button; the station with the fewest is marked
    "Least chatter". Ranked from 1 hour of measured time.
  - **Talk in spot checks**: how often the station was talking when it was
    checked as a switch target (from 10 samples).
  - **Time of day**: zaps per hour by station and hour.
  - **Top songs, top artists, songs per station** from the title logbook
    (has to be switched on). Spellings are merged (case, "feat.",
    apostrophes, swapped order).
  - **Gaps**: silence on the playing station, per station the number, gaps
    per hour, total and longest, plus a list of the latest 50 with their
    time. Dead air (30 s of silence, the radio moves on) and network dropouts
    are listed separately. Level (default -50 dBFS) and minimum length
    (default 2 s) are set under "Gap check" on the config page, "Music" tab.
    It also measures with the chatter filter off, but not during news breaks
    or in music mode.

  Not counted: news breaks (including the speech window before them), dead
  or silent stations, disabled chatter filter, calibration and music mode.
  Counting always runs, even with the page off and without listeners; the
  counters live in `data/titel/title_log.db` and are backed up with the
  logbook. The ranking starts with v1.17.0, older zaps were not recorded.
- **Project links** — three links below the "now playing" box lead to
  [radiosabbelnich.de](https://radiosabbelnich.de), GitHub and the changelog
  (new tab, playback keeps running).
- **Station info** (config page, default: off) — adds to the station list and
  the "now playing" box a logo, the country flag (German stations also get the flag and name of the
  state), codec/bitrate and the **chatter light**: green up to 4 zaps per hour,
  yellow above, red from 8, grey with less than 2 hours of data in the last
  30 days (all three values are configurable). On phones this goes on a second
  line.
  - Country, state and logo come from
    [radio-browser.info](https://www.radio-browser.info/), codec and bitrate
    from the stream itself. Once per station, then at most every 30 days;
    "Edit" has a "Fetch info again" button.
  - Only what safely matches the stream address is shown. Without a match the
    fields stay empty. In a test with 21 stations there were 14 matches and
    7 logos.
  - Country, state and logo URL can be entered by hand per station. These win
    and are never overwritten. A German
    state without a country sets the country to DE.
  - Only the server talks to the outside, and only while switched on:
    radio-browser.info, the stream addresses and the logo addresses. The
    browser loads everything from this server.
- **Title logbook** — optionally (config page, default: off) records which
  songs played on the station you are listening to: time, station, artist,
  title, unchanged radio text and source in `data/titel/title_log.db`. Once
  per airing, also across restarts and the news break; only after 20 seconds in
  a row, not without Icecast listeners, not during the news break and not in
  music collection mode. Retention is configurable (default 3650 days); entries
  are only deleted while the logbook is switched on. The last 100 entries are
  shown on the config page. Backup:
  `python3 scripts/backup_titel_log.py TARGET_FOLDER` (e.g. daily via cron,
  keeps 30 daily and 12 monthly copies).
- **No zapping here** — the protection keeps the station on when the presenter
  feels the need to talk over the song. Protection list for artists (config
  page, default: off, pre-filled with Queen and Freddie Mercury, one per
  line). If the
  station reports one of them, there is no switching on moderation, known
  jingles or the German-song skip; the ZAP! button and the dead-station
  watchdogs still work. The whole name is compared case-insensitively, also
  per artist around "&", "feat.", "ft.", ",", "/", ";" and " + " ("Queens of
  the Stone Age" is not "Queen"). A title protects until the song ends, or,
  if its length is unknown, for the configured maximum (1–30 minutes,
  default 5). Without station data, zapping works as usual.
- **Album and year** — appended to the title, if found: original album and release year
  (or the year only). For this, artist and title are sent to
  Apple/iTunes (answers at once) and [MusicBrainz](https://musicbrainz.org/)
  (more accurate but often overloaded; replaces the iTunes data); queries only happen while someone
  has the page open. The same applies to news break MP3s whose tags lack album
  or year; without an artist tag, the file name counts ("artist - title").
  Complete tags stay as they are. Files are only written to with the news
  break option `tag_missing`. Data may be missing, arrive late or be off by a year for
  reissues.
- **Embedded player** — listen right in the browser, no extra
  app/client needed. It is operated from the panel below the "now playing"
  box: Radio/Player on top, the round Start/Stop button in the middle
  (left triangle = start, right square = stop, the active half highlighted; stop closes the connection, start
  rejoins live), Back/Next below it; "Mute" sits right below the panel
- **VLC / Phone** — two icons below the "now playing" box each
  open a QR code popup: **VLC** for the stream URL to enter into an
  external player (by default derived automatically from the address
  the page is currently being accessed with; can be pinned on the
  config page under "🔗 Streaming-Adresse" if the actual local network
  address differs), **Phone** for the address of this web interface itself
  (handy for opening the page on a second device or installing it as a
  PWA, see below). Each popup also shows the address as plain text
  with a "📋 Copy address" button. QR codes are generated entirely
  client-side (no extra request, no external library — works fully
  offline in the browser).
- **Station list** for manual switching
- **⚡ ZAP!** — noticed someone talking yourself (before automation
  reacted)? Switches immediately. During a running news break, this
  button ends the break entirely and switches back to the station that
  was playing before.
- **⏭ Different break clip** — only active during a running news break
  (grayed out otherwise): picks a DIFFERENT random MP3 from the same
  folder, the break itself keeps running. Unlike "⚡ ZAP!" above, which
  ends the break entirely.
- **🛑 Zap error** — did fingerprint detection switch away incorrectly
  (e.g. a short cross-station sting over a music bed)? Throws the
  underlying clip out of the database so it won't be misdetected
  again, AND switches back to the station that was playing before the
  false switch.
- **Disable/enable chatter filter** — turns off all automatic
  detection for a while (e.g. for a radio drama/feature on an
  otherwise music station) without RadioSabbelNich interfering. Current
  state is visible directly on the button.
- **🔊 Level (VU meter)** — a green-yellow-red bar showing the current
  volume level (dBFS) of both radio and music playback. Gets 10 values
  per second from the server (see `ARCHITECTURE.md`, "Audio-Pfad"
  section) and animates between them client-side, so the bar moves
  smoothly instead of jumping once a second. Freezes gray when nothing
  is playing in music mode.
- **🤥 Bullshit-o-meter** — a green-to-red bar showing the currently
  measured speech value (VAD probability or heuristic vote) live in
  percent, updated every 1s. Purely informational (not clickable) —
  freezes gray while a news break is running or the chatter filter is
  off, because nothing is being classified then.
- **🗣 STT (speech-to-text) filter bar** — same look as the
  bullshit-o-meter, but shows the raw confidence of the STT speech
  filter (see its own section above) instead of VAD/heuristic. The label
  is spelled out instead of just "STT", so the abbreviation doesn't stand
  unexplained. Also freezes gray ("STT
  off") when the STT filter itself is disabled or no fresh reading is
  available yet — independent of the chatter filter state, since the
  STT filter has its own on/off setting.
- **🔎 Fingerprint indicator** — unlike the two bars above, not a
  continuous value but a briefly flashing event: 🔴 "Match: &lt;name&gt;"
  on a recognized ad/jingle (triggers the automatic switch), 🟢 "Learned"
  on a new, previously unknown clip. Falls back to ⚪ "Idle" on its own
  5s after the last event. Below it, a persistent
  history line "Last learned: hh:mm:ss · Last recognized: hh:mm:ss"
  ("never" if it hasn't happened yet this process run) — unlike the chip
  itself this doesn't disappear after 5s, so rare "match" events stay
  visible.

Current station, news-break status and chatter-filter state arrive not
just via interval polling (every 1s, matching the main loop's actual
1Hz production rate for analysis values)
but additionally via long polling (`GET /api/status/wait`) — a station
switch or news-break transition appears within milliseconds instead of
waiting for the next poll tick.
- **Listener overview** — who's currently listening (IP/client/
  connection duration)
- **⚙ Manage stations** (`/config`) — five tabs: stations, breaks &
  zapping, speech detection, music, system. The tab is part of the address
  (`#sender`, `#pausen`, `#sprache`, `#musik`, `#system`) and survives a
  reload. Each section is a card; ⓘ expands the detailed explanation.
- **Trying out a station** ("Try" button in the station list): plays the station
  right away, even a disabled one. The button turns into "STOP"; clicking it
  brings back the previous station (or the music library or silence). It uses the
  normal stream, so everyone hears it. Nothing is zapped meanwhile and no news
  break starts. It also ends when the config page is closed, when a station is
  chosen or zapped on the start page, and by itself after a few seconds if the
  station delivers no sound.
- **Station list** ("Stations" tab) — one table per category with
  checkbox, name, origin, codec/bitrate and language. Clicking a row shows
  the stream URL, ✎ edits, 🗑 deletes (after confirmation). Origin and
  codec only exist for active stations with station info switched on (a
  manually set country also otherwise). Empty categories are listed in one
  line below, "Unsorted" is collapsed and shows its count. Each category
  has a "disable all" button. Changes take effect immediately, no restart
  needed. "＋ Add station" opens a dialog with "Single", "M3U import" and "CSV file".
- **📄 CSV import** ("＋ Add station" → "CSV file") — compares an uploaded file
  with the station list and shows a preview first (new, already in the list,
  skipped, faulty). Nothing is saved until you press "Import".
  - Format: UTF-8, comma, at most 2 MB and 5,000 rows. First row with the column
    names: `name,url,homepage,country,state,city,language,jahrzehnt,genre,programm,wortanteil,werbung,quelle,sicherheit,geprueft_am,status,bemerkung`.
    Only `name` and `url` (http/https) are required.
  - Existing stations are recognised by address or name. Name, URL, category,
    weight, language and checkbox stay as they are; nothing is ever deleted.
  - New stations land **disabled** in "Unsortiert", without a listening test. The
    language is only taken if it is exactly one code (`de`, not `de,en`).
  - `status` `verdacht_tot` (probably dead) or `eingestellt` (discontinued): new
    ones are skipped, existing ones only reported.
  - `country`/`state` replace automatically found values, not manually set ones.
    The same name with a different address and country is only reported.
  - All columns are kept and shown under ✎ as "Details from the CSV import".
- **🌍 World tour stations** (command line, on the host, needs Python and ffmpeg):
  `python3 scripts/weltreise_csv.py weltreise.csv` searches radio-browser.info for
  up to five popular and five typically local stations per country and writes them
  to a file for the CSV import. Countries: Kenya, Tanzania, Senegal, Ethiopia,
  China, Taiwan, Japan, South Korea, Mongolia, India, Brazil, Peru, Iceland,
  Georgia, New Zealand, Papua New Guinea (`--laender KE,TZ` for a selection).
  Takes a few minutes.
  - Every stream has to deliver continuous audio twice. Religious stations are left
    out as far as name, tags or website reveal them; single ones can be skipped with
    `--ohne "NAME"`.
  - For existing stations only empty details are filled in.
  - Chatter filter with Vosk: if there is no model for a station's language, voice
    detection alone decides, so singing triggers a zap more often. If no language is
    set, the filter checks for German and hardly recognises foreign-language talk.
- **📻 Station import** ("＋ Add station" → "M3U import") — downloads an M3U
  playlist (default: the Kodinerds Kodi radio list) and listens to
  each station for a few seconds (in parallel, with a progress
  indicator). Only stations that deliver audio *continuously* —
  including the last seconds of the check window — are kept. This is
  deliberately stricter than an ffprobe glance on connect: DASH/HLS
  sources like to dump a fragment supply all at once and then go
  silent forever (see "Handling dead stations"). New stations land
  **disabled** in the "Unsorted" category — what actually joins the
  rotation is decided via the checkbox on the config page. Manual
  trigger, no auto-import.
- **🗑 Clear clip DB** (on the config page) — deletes all learned
  fingerprint clips (not the station list), with a confirmation
  prompt.
- **💾 Resource usage** (on the config page) — RAM (Python process +
  all ffmpeg child processes combined, plus a breakdown), CPU, number
  of running ffmpeg processes, and disk usage of the fingerprint DB,
  log file (including rotated backups), and Whisper model cache — all
  for RadioSabbelNich itself, not the whole host. Refreshed every 5s.
- **News break music** (config page, "Breaks & zapping" tab) — see
  its own section above.
- **🗣 STT speech filter** (on the config page) — see its own section
  above.

The raw Icecast stream also remains reachable in parallel at
`http://<host>:8000/radiosabbelnich.mp3` (e.g. for VLC).

### Keeping the audio when you zap

Collects material for detecting trailers (next section). It does not change the
zapping.

1. Set `ZAPP_RECORDINGS_MAX_MB=500` in `.env`, then run
   `docker compose up -d --build radiosabbelnich`.
2. Every press of ⚡ ZAP! (also through the remote control API) leaves a FLAC file
   in `data/zapp_aufnahmen/`. Automatic switching, picking a station from the
   list, the news break and trying out stations record nothing.
3. If the station had only just started, the recording is shorter than 90 seconds.
   Below 3 seconds there is none. At the limit, the oldest ones are removed.

`zapp_aufnahmen.db` in the same folder lists station, time and two positions in
seconds for each file: `sent_at` was just going out to listeners when you pressed,
`heard_at` was audible in the start page's player. For VLC and other players the
lag is unknown and `heard_at` stays empty. After `sent_at` there is some audio that
RadioSabbelNich had read but no longer sent.

### Learning trailers (trial mode)

Recognizes trailers, ads and jingles that you zapped away and confirmed once, even
if nobody speaks in them. **Nothing is switched yet**, hits are only noted.

1. Turn on recording when zapping (section above) and zap as usual.
2. Open `http://<host>:5000/trailer`, move the marker to the first sound of the
   trailer, listen with "From marker", press "Learn trailer". Dismiss everything else
   with "No trailer". Only your yes creates a fingerprint, from the first 5 seconds.
3. When a learned trailer runs again, it appears under "Hits" with its audio. Judge
   it with "Right" or "Wrong": that decides from how many points switching may happen
   later. The current threshold of 40 is provisional.

An AI can do the searching for you if it finds the start precisely enough. That is
measured first. Audio is only sent by hand on the host, after showing the cost and
asking for "ja". Provider, key and limits are the same as in the next section.

```bash
python3 scripts/trailer_pruefung.py status       # what is still missing?
python3 scripts/trailer_pruefung.py genauigkeit  # needs 20 marked trailers
python3 scripts/trailer_pruefung.py pruefen      # have new recordings judged
```

Until 20 trailers are marked, the page shows no AI answers, so your markers stay
unbiased. After that the AI's suggestion is preset. What it takes for music, talk or
unclear is not suggested.

Everything is stored in `data/trailer/`, separate from the automatically learned
samples.

### Having an AI check the samples (test)

Learned samples are only about 2 seconds long, and some of them are probably
music. A test run with 50 samples shows whether an audio-capable AI (default:
Gemini) detects that reliably. It does not change the zapping.

1. Set `SAMPLE_RECORDINGS_MAX_MB=500` in `.env`, then run
   `docker compose up -d --build radiosabbelnich`. From now on every detection
   leaves a recording in `data/ki_test/aufnahmen/` (FLAC): up to 8 s before, the
   sample itself and whatever follows until the switch, at most 8 s. Once the limit
   is reached, the oldest are deleted. Empty or 0 turns this off again.
2. Put `GEMINI_API_KEY` into `.env`, ideally along with your own limits from
   [AI Studio](https://aistudio.google.com/rate-limit) (`GEMINI_LIMIT_PRO_MINUTE`,
   `GEMINI_LIMIT_PRO_TAG`). `python3 scripts/ki_pruefung.py verbindungstest` sends a
   single recording as a trial and shows the answer. That sample is then left out of
   the selection.
3. `… status` shows how many recordings there are, `… auswahl` picks a mix of 50,
   `… pruefen` sends them. It first shows provider, model, number and cost and only
   sends after you type "ja". When a limit is reached, the script waits and then
   carries on. If it was interrupted, just repeat it, checked samples are not sent
   again.
4. Open `http://<host>:5000/ki-test`, listen to each sample and judge it yourself.
   Only then does the AI verdict appear with its light: green (ad, chatter, jingle
   from 85 %), red (music from 85 %), otherwise yellow. Below you find hit rate,
   wrong verdicts and cost. The threshold can be changed there.

Only the audio excerpts are sent, no station name. On the free tier Google uses
input to improve its products; for users in the EEA, Switzerland and the UK, however,
the terms apply the data rules of the paid tier.

**OpenAI instead of Gemini:** `KI_ANBIETER=openai` and `OPENAI_API_KEY` in `.env`.
This costs money, an estimated 1 USD or a little more for 50 samples. The script
never switches by itself, not even on errors. Audio is converted to WAV for sending.

Other models: `GEMINI_MODEL` and `OPENAI_MODEL` in `.env` or `--modell`, plus
`--preis IN OUT` (USD per 1M tokens).

### Automatic discovery on the home network (DLNA)

A small extra service announces the radio as a media server called "Radio
SabbelNich". Devices on the same network then find it without an address:

- **VLC on iPad/iPhone:** "Network", tap it under "Local Network". Allow access
  to the local network the first time.
- **VLC on Android:** "Browse", "Local Network".
- **VLC on a computer:** playlist, "Local Network", "Universal Plug'n'Play".
- **TV:** in the source list. Whether an endless radio stream actually plays
  there depends on the model.
- **AV receiver:** input "Server" or "Media Server".

Enable it in `.env` (Linux only, the service needs the host's network):

```bash
COMPOSE_PROFILES=discovery
DISCOVERY_IP=192.168.1.10   # fixed LAN address of this machine
```

Then run `docker compose up -d --build --no-deps discovery`; the running radio
is not interrupted. It uses UDP 1900 and TCP 8201; with a firewall, open both
for the home network. It only searches and answers on the interface holding
`DISCOVERY_IP` and only for home network addresses, not over a VPN. To disable:
`docker compose rm -sf discovery` and remove `COMPOSE_PROFILES`.

### Remote control API

Scripts and AI agents can control the radio under `/api/v1/`: change station,
zap, switch between radio and music library, stop, resume, read the status.
Commands and curl examples: [docs/API.md](docs/API.md) (in German).

The API is off by default. Enable it with a token in `.env`
(`REMOTE_API_TOKEN`, at least 32 characters), then run
`docker compose up -d radiosabbelnich`. Only requests from private networks are
accepted. The token protects `/api/v1/` only; the web interface itself still has
no login.

"Stopped" means the stream continues with silence, so no device loses its
connection. The start page then shows "Stopped" with a "Resume" button. Clicking
a station also resumes playback.

### Fetching statistics and events via API

Under `/api/read/v1/`, scripts and AI agents can fetch the status, events
(outages, silence, switches, dropouts, restarts), stations, hourly and daily
totals, titles and listener counts as JSON. It cannot control anything.
Endpoints and examples:
[docs/API.md](docs/API.md#statistik-und-ereignisse-abholen-lese-api-v1) (in German).

Enable it with `READ_API_TOKEN` in `.env` (at least 32 characters, different from
`REMOTE_API_TOKEN`), then run `docker compose up -d radiosabbelnich`. Listeners
only appear as a number and device type. Events are recorded even while the API
is off.

If playback stalls on the start page, the browser reports it to the radio with
its duration and, in Chrome on Android, whether Wi-Fi or mobile data was in use.
That helps tell a dead spot from a fault in the radio.

### Media keys and lock screen

While audio plays in the browser, the page tells the operating system what is
on: under "Now Playing" on the Mac, elsewhere on the lock screen or in the
media display. Next and previous switch the station on the start page and the
track on `/musik`.

Play and pause act like the page's start/stop button. On the start page, pause
closes the connection completely, and depending on the browser the display then
disappears. After that only the button on the page starts it again.

If RadioSabbelNich knows the length of the song (mostly from iTunes), it reports
that too. Tools like Vorssaint need it to look up lyrics, but that does not work
reliably yet. The position in the song is an estimate: it is wrong when you tune
in halfway, and you cannot seek.

### Installing as an app (PWA)

The player page can be installed as a Progressive Web App — handy for
your phone on your own Wi-Fi, so "zapping" doesn't need a browser tab first. On Chrome/
Android: open the page → menu (⋮) → "Add to home screen" (Chrome often
suggests this on its own). The installed app then runs in its own
window without an address bar (`display: standalone`).

Below "now playing" and the project links is the **"Buffering in parallel"**
box: up to five lines "station: artist - title" for the stations currently
prebuffered (number set on `/config`; with 0 there is no box). "–" means the
station reports no title right now. Tapping a line switches straight there,
from the buffer and therefore without reconnecting; as with every switch from
the buffer, the audio lags live by the buffer length. After every manual
switch the station you left stays as the first line (↩) in one of the buffer
slots until the next switch. If the tapped station no longer delivers, the
current one keeps playing and a message appears.

The control panel (large touch targets, the middle one biggest) has the buttons "⏮ Back"/
"Next ⏭" at the bottom: "Back" returns to the station heard last (right after start
to the alphabetical predecessor), "Next" goes to the next one in the
schedule (see "Station weighting") — without having to
scroll through the whole list. A tap shows the target station
**immediately** (optimistic UI update); server confirmation normally
follows within milliseconds via the same long poll that also keeps the
regular station list current.

A service worker (`sw.js`) caches the static UI shell (HTML shell,
icons, QR library) for offline opening — actual live data (`/api/*`,
the audio stream itself) is explicitly excluded, so without a network
connection the app still honestly shows "connection to server lost"
instead of a frozen stale state. The icons at `icon-192.png`/
`icon-512.png` show the logo; `icon-maskable-512.png` has more margin for
Android, which crops app icons to a circle.

## Android app (separate second implementation)

The [`android-app/`](android-app/) subdirectory contains a **native Android
app** that implements the same idea entirely on the phone — Kotlin/ExoPlayer/
Vosk instead of Python/ffmpeg/Silero, no web wrapper and **no dependency on
this Docker instance whatsoever**. It is complete with
respect to its own roadmap: station management with categories, a watchdog
for dead stations, pre-warming of the next station, M3U/Kodi import, the
news break, audio fingerprinting and multilingual STT including a
calibration wizard are all implemented and tested in the emulator.

It has its own documentation (in German):
[`android-app/README.md`](android-app/README.md) — feature list,
installation and known limitations (among them doubled network usage from
two independent decodes, no HLS/DASH, and distribution via a self-hosted
update server rather than the Play Store).

<img src="pics/android-apk-qr.svg" width="160" alt="QR code for the APK download">

**Direct download via QR code**: scan with your phone to download the
current debug APK (`radiosabbelnich-latest.apk`) directly — the link is
updated automatically with every Android build (see
`android-app/README.md`, "Bauen und Testen" section). Android must be
allowed to **"install from unknown sources" for whichever browser/file
manager you use** before installing — no Play Store, no signature check
beyond the debug signing (see above).

## Architecture

| File | Purpose |
|---|---|
| `python/radiosabbelnich.py` | Main process: fetch stream, classify, switch, Icecast output |
| `python/stream_source.py` | ffmpeg wrapper (mono analysis + stereo playback pipe from one source) |
| `python/now_playing.py` | Station titles: reads BOB/R.SH streams itself, short ICY query for all others |
| `python/song_info.py` | Album and release year for the current song (iTunes, MusicBrainz) |
| `python/protection.py` | Artist protection list: name matching, expiry, background title polling |
| `python/logbook.py` | Title logbook (SQLite): once per airing, retention |
| `python/stats.py` | Statistics: counters per hour and station, evaluation for `/api/stats` |
| `python/stats_page.py` | HTML of the statistics page (charts without a library) |
| `python/gaps.py` | Gap check: silence and dropouts of the playing station |
| `python/zap_recorder.py` | Audio for every press of ZAP (FLAC, storage limit) |
| `python/trailer.py`, `python/trailer_page.py` | Learning and recognizing trailers (trial mode), page `/trailer` |
| `python/sample_recorder.py` | Test recordings for fingerprint samples (FLAC, storage limit) |
| `python/ai_review.py`, `python/ai_review_page.py` | AI check of the samples: selection, light, evaluation and test page `/ki-test` |
| `scripts/ki_pruefung.py` | AI check: make the selection, show the cost, send samples to the AI |
| `scripts/trailer_pruefung.py` | AI looks for trailers in the ZAP recordings, measures its time marks |
| `python/station_info.py` | Station info: radio-browser.info, codec/bitrate, logos, manual values, chatter light |
| `web/flags/` | Local flags: countries (flag-icons) and the 16 German states (Wikimedia Commons), with licences |
| `scripts/backup_titel_log.py` | Backs up the title logbook (verified, gzipped, 30 daily/12 monthly copies) |
| `scripts/titel_check.py` | Checks which active stations send usable title data |
| `python/speech_detector.py` | Silero VAD wrapper with signal-heuristic fallback |
| `python/ad_skip_prebuffer.py` | Background VAD detector for the post-news-break ad-skip prebuffer |
| `python/fingerprint.py` | Audio fingerprinting (constellation-map hashing) in SQLite |
| `python/rotation.py` | Schedule with station weighting and history for "Back" |
| `python/stations_store.py` | Load/save/CRUD for the station list (`stations.json`) |
| `python/settings_store.py` | Runtime settings (buffer parameters, import URL, `settings.json`) |
| `python/station_import.py` | M3U import: download, parse, check for continuous audio in parallel |
| `python/csv_import.py` | CSV import: validate the file, match it against the station list, preview, apply |
| `python/webui.py` | Embedded web interface (player page + config page) |
| `python/remote_api.py` | Remote control API `/api/v1/`: token, allowed networks, commands one at a time |
| `python/read_api.py` | Read-only API `/api/read/v1/`: status, events, statistics, schema |
| `python/events.py` | Event log: switches, outages, dropouts, stalls, restarts, listener count |
| `python/listener_watch.py` | Listener-side interruptions: device type, disconnects from the Icecast logs, reports from the start page |
| `docs/API.md` | Guide to the remote control and read-only APIs with curl examples (in German) |
| `python/logging_setup.py` | Central logging config (console + rotating log file) |
| `python/news_break.py` | News break: time-window logic |
| `python/folder_scan.py` | Reads music folders in the background (shared by break and player) |
| `python/news_folders.py` | News break: random without repeats |
| `python/audio_tags.py` | Format-agnostic tag display (title/artist/album/year) via mutagen, shared between the news-break/music-player live display and the music scan |
| `python/mp3_tagger.py` | Adds missing tags to news break MP3s (option) |
| `python/music_folders.py` | Player: all folders as one playlist |
| `python/music_library.py` | Shared limits: playable formats, folder depth |
| `python/music_scan.py` | Music library scan (phase 1): recursive ID3 scan into its own SQLite DB |
| `python/folder_browse.py` | Shared breadcrumb folder picker (news break and player) |
| `python/stt_filter.py` | STT speech filter: interchangeable Vosk/Whisper engines, additional signal for the switch decision |
| `python/vosk_catalog.py` | Curated list of known Vosk models (language code/URL/size) for the download dropdown |
| `python/vosk_download.py` | Download/unpack/atomic install of a Vosk model from the catalog, no console access needed |
| `python/vosk_language_check.py` | Standalone script: auto-detects each station's spoken language via Vosk STT, tags `stations.json` (`docker exec`, see its own section) |
| `python/night_scan.py` | Core logic of the nightly station scan: VAD-gated collection of speech windows + Whisper language ID (WebUI feature, see its own section) |
| `python/i18n.py` | English base language for the web interface + loader for `language/*.lng` language packs (see "Web interface language") |
| `language/*.lng` | External language packs (e.g. `Deutsch.lng`, `Français.lng`), Key=Value format |
| `python/resource_monitor.py` | Resource usage (RAM/CPU/DB size) for the "💾 Resource usage" section on the config page |
| `python/usage_report.py` | Optional single or daily report, local state in `data/usage/state.json` |
| `python/update_check.py` | Automatic update check: background thread, checks `VERSION` against GitHub main every 24h (see "Automatic update check") |
| `scripts/weltreise_csv.py` | Searches radio-browser.info for stations from distant countries, tests them and writes a CSV file for the import |
| `scripts/update_helper.sh`, `data/update/` | Update at the press of a button: helper on the host and its exchange folder |
| `web/qrcode.js` | Vendored QR code library (MIT, kazuhikoarase/qrcode-generator) for the "📱 QR code" popup |
| `web/manifest.json` | PWA manifest (name, icons, `display: standalone`) for "Add to home screen" |
| `web/sw.js` | Service worker: caches the static UI shell for offline opening, no audio/API caching |
| `pics/icon-192.png`, `pics/icon-512.png`, `pics/icon-maskable-512.png` | Logo as PWA icon for installing as an app; `icon-192.png` is also the DLNA server icon |
| `pics/dlna-cover.jpg` | Logo as cover during DLNA playback (480 px) |
| `pics/favicon.ico` | Browser tab icon, a square thumbnail of `radiosabbelnich.webp` |
| `pics/icon-last.webp`, `icon-next.webp`, `icon-radio.webp`, `icon-player.webp` | Neon images in the control panel (station buttons only with the German UI) and in the player page toggle |
| `pics/icon-vlc.webp`, `pics/icon-remote.webp` | Icons of the "VLC Stream" and "Phone Remote" QR buttons on the start page |
| `pics/radiosabbelnich.webp` | Banner graphic on the player/config page and in this README |
| `data/stations.json` | Station list (name, URL, category, active/inactive, optional STT language) |
| `data/settings.json` | Runtime settings, see `settings_store.py` |
| `data/fingerprints.db`, `data/fingerprint_clips/` | Fingerprint database + learned clip recordings |
| `data/song_fingerprints.db` | Song recognition phase 1: local Chromaprint fingerprint cache (see `python/song_fingerprint.py`) |
| `check_song_calibration.py` | Analyzes `song_match_log` from `data/song_fingerprints.db`, for `similarity_threshold` calibration (see "Song recognition") |
| `data/ki_test/` | AI check: recordings, selection, verdicts (not in Git) |
| `data/zapp_aufnahmen/` | Recordings made when pressing ZAP (not in Git) |
| `data/trailer/` | Learned trailers, hits, AI answers (not in Git) |
| `data/news_state/` | Titles played in news breaks, folder lists of break and player; created on start |
| `data/titel/` | Title logbook (`title_log.db`); created on start |
| `data/logs/` | Rotating log file (see "Logging" below) |
| `data/news_mp3/`, `data/vosk-model-de/`, `data/vosk-models/`, `data/whisper_cache/` | Default mount targets for `NEWS_MP3_FOLDER`/`VOSK_MODEL_FOLDER`/`VOSK_MODELS_FOLDER`/the faster-whisper cache (overridable in `.env`) |
| `data/music_library/` | Default mount target for `MUSIC_LIBRARY_FOLDER` (overridable in `.env`) |
| `docker-compose.yml` | Icecast + RadioSabbelNich as two services, plus optional `discovery` (DLNA) |
| `Dockerfile.discovery` | Small image for the DLNA service |
| `python/dlna_server.py` | DLNA service: announces the stream on the home network and passes it through (own container) |
| `radiosabbelnich.sh` | All-in-one wrapper: `check`/`start`/`stop`/`restart`/`update`/`status` (default) |
| `.github/workflows/checks.yml` | Automatic checks (GitHub Actions) on every push/PR, see "Automatic checks (CI)" |
| `CHANGELOG.md` | Condensed version history, newest first (details in `SESSION.md`) |

RadioSabbelNich and the web interface run in the same process (web server
as a background thread) — no separate service, no IPC needed, just
shared in-memory state.

Audio flows internally as stereo PCM (Icecast output); the analysis
pipeline (VAD/heuristic/fingerprint) deliberately only computes on a
mono downmix to save CPU time.

## Setup

```bash
git clone <repo-url> RadioSabbelNich
cd RadioSabbelNich
cp env.example .env      # enter passwords/hostname
touch data/fingerprints.db    # must exist as a file, see below
touch data/music_library.db   # same, for the music library scan (see below)
touch data/song_fingerprints.db   # same, for song recognition (see below)
./radiosabbelnich.sh check   # optional: pre-checks Docker/.env/MP3 folder/ports
./radiosabbelnich.sh start
```

`./radiosabbelnich.sh check` installs Docker if needed, shows RAM/disk/
internet status, checks whether `.env` is fully filled in (including a
warning about unchanged `env.example` placeholders), whether the
folder set in `NEWS_MP3_FOLDER` exists/is readable/contains MP3s, and
whether `WEBUI_PORT`/`ICECAST_PORT`/`ICECAST_SSL_PORT` are free — if
RadioSabbelNich itself is already running on those ports, that counts as
fine; if a different Docker container is blocking the port instead,
the script suggests a free alternative to enter in `.env`. Pure
diagnostics (exit code 1 on problems), starts nothing itself.
`./radiosabbelnich.sh start` does the actual start with a leaner check
(RAM/disk/internet, `NEWS_MP3_FOLDER`), then `docker compose up -d
--build`.

The `touch` is mandatory, not cosmetic: `fingerprints.db` (and likewise
`song_fingerprints.db`) is mounted in `docker-compose.yml` as a single file
inside the container. If it's missing on the host, Docker creates a
*directory* there instead — SQLite then can't open it and the container
ends up in a restart loop. (The DBs themselves are gitignored, so a fresh
clone never has them.)

Afterwards, adjust `stations.json` as you like — either directly in
the file or more conveniently via `http://<host>:5000/config`.

For day-to-day operation afterwards, `./radiosabbelnich.sh` (no
argument = `status`, otherwise `check`/`start`/`stop`/`restart`/`update`) saves
you from remembering `docker compose` commands — every invocation,
regardless of the subcommand, prints the `VERSION` file contents
(current build) first. `status` also shows
container state, local port reachability, RAM/disk, plus the currently
playing station/track and listener count, if the web interface is
reachable. It also shows the configured `ICECAST_HOSTNAME` (the address
listeners on the local network use, not just `localhost`) and prints a
red warning if that hostname isn't reachable or if there's no
internet/DNS at all (checked via a ping to `hamburg.de`) — both cases
where the stream still runs fine locally but the configured address is
no longer valid. Another section shows
the news break's `NEWS_MP3_FOLDER` path along with a file count (a
leaner version of the same check from `check`).

### Important `.env` variables

| Variable | Meaning |
|---|---|
| `ICECAST_ADMIN_USER`/`_PASSWORD` | Icecast admin login (also used for the listener query in the web interface) |
| `ICECAST_SOURCE_PASSWORD` | Password RadioSabbelNich itself uses to push to Icecast |
| `ICECAST_HOSTNAME` | Hostname for the Icecast stream on the local network |
| `ICECAST_PORT` | Host port for the raw Icecast stream (default 8000) |
| `ICECAST_LOCATION`/`ICECAST_ADMIN_EMAIL` | Server info fields in Icecast's `icecast.xml` |
| `WEBUI_PORT` | Host port for the web interface (default 5000) |
| `TLS_CERT_FILE`/`TLS_KEY_FILE` | Host paths to PEM files for HTTPS (optional, see below) |
| `ICECAST_SSL_PORT` | Host port for the Icecast stream over HTTPS (default 8443) |
| `COMPOSE_PROFILES`/`DISCOVERY_IP` | `discovery` and the machine's LAN address enable discovery on the home network (optional, see "Automatic discovery on the home network"; also `DISCOVERY_NET`, `DISCOVERY_PORT`, `DISCOVERY_NAME`) |
| `VOSK_MODEL_FOLDER` | Host folder with an unpacked German Vosk model for the STT speech filter (optional, see its own section) |
| `VOSK_MODELS_FOLDER` | Writable shared folder for Vosk models downloaded via the WebUI (optional, default `./data/vosk-models`, see "STT speech filter") |
| `UI_LANGUAGE` | Starting language of the web interface: `en` (base language) or the code of a language pack under `language/` such as `de` (optional, default `en` — see "Web interface language") |
| `ACOUSTID_API_KEY` | Personal API key for AcoustID, enables song recognition phase 2 (optional, permanently free at [acoustid.org/new-application](https://acoustid.org/new-application) — see "Song recognition") |
| `REMOTE_API_TOKEN`/`REMOTE_API_ALLOWED_NETS` | Token (enables the remote control API) and allowed networks (optional, see "Remote control API") |
| `READ_API_TOKEN`/`READ_API_ALLOWED_NETS` | Token (enables the read-only API) and allowed networks (optional, see "Fetching statistics and events via API") |

### HTTPS/TLS (optional)

Without `TLS_CERT_FILE`/`TLS_KEY_FILE`, the web interface and Icecast
stream keep running over plain HTTP as before — not a required step.

With a certificate (e.g. generated via Let's Encrypt/certbot, a
`.crt`+`.key` pair):

1. Enter both host paths in `.env` (`TLS_CERT_FILE`/`TLS_KEY_FILE`).
2. `docker compose up -d --build` — the **Icecast stream** then
   automatically gets an additional HTTPS port (`ICECAST_SSL_PORT`,
   default 8443) *alongside* the existing HTTP port 8000, which keeps
   running unchanged — existing listener connections are never
   affected.
3. For the **web interface**, additionally check the box under
   `/config` → "🔒 HTTPS" (or set `tls_enabled` in `settings.json`) and
   restart the container once. **Important:** unlike the stream, there
   is no parallel operation here — once enabled, the web interface is
   only reachable via `https://`, old `http://` bookmarks on port 5000
   then lead nowhere.

Icecast itself has to briefly start with root privileges for this (to
be able to read the 0600 certificate file) and drops them again
internally afterwards — details on that are in `CLAUDE.md`.

## Deploy commands

```bash
# Rebuild + restart
docker compose up -d --build radiosabbelnich

# Follow the console (only the important events)
docker compose logs -f radiosabbelnich

# Full debug log (VAD values, fingerprint details, HTTP requests)
tail -f data/logs/radiosabbelnich.log

# Listen to fingerprint recordings (after a suspected "zap error")
ls data/fingerprint_clips/
```

### Logging

Two destinations with different levels of detail:

- **Console** (`docker compose logs`): only the events you want to see
  day-to-day — station switches, fingerprint matches, warnings,
  errors.
- **`data/logs/radiosabbelnich.log`**: *always* at DEBUG, independent of the
  console. Per analysis window, the VAD probability or heuristic
  features, every fingerprint comparison with match strength and
  distance to the threshold, every HTTP request to the web interface,
  every background buffer started/died. Rotating (5 × 10 MB), mounted
  on the host under `data/logs/` — so it survives container restarts.

The point of the split: if something goes wrong overnight, you want to
be able to read the details afterwards, without having had to
accidentally start the container in the right mode beforehand.
`--verbose` additionally pushes the DEBUG lines to the console,
`--log-file ""` turns the file off.

### Automatic checks (CI)

Every push to `main` and every pull request triggers an automatic check via
GitHub Actions (`.github/workflows/checks.yml`), status see the badge at the
top. Four independent jobs:

| Job | Checks |
|---|---|
| Python | `compileall` + Ruff, only rules for real errors (syntax, undefined names), no style rules |
| Shellcheck | `radiosabbelnich.sh` (severity "warning" and up) |
| Docker build | the images from `Dockerfile` and `Dockerfile.discovery` build completely (with layer cache) |
| Android build | `./gradlew assembleDebug` in `android-app/`, the debug APK is attached to the run as an artifact for 14 days |

These are pure build/lint checks — there are still no behavioral tests,
verifying new features remains manual.

## Automatic update check

The Docker installation runs exclusively via `git clone`/`git pull` from
the GitHub repo — there is (as of now) **no image registry deployment**,
so no `docker pull`/`docker compose pull`. To keep an outdated checkout
from going unnoticed, RadioSabbelNich checks every 24h via pure read
access against `raw.githubusercontent.com` whether the `VERSION` file on
the `main` branch is ahead of the local version baked into the container
(the same `VERSION` file shown under the banner image, see "Web
interface" below — no second version file). If available, a small hint
banner appears on both the player page AND the config page, with a link
to the GitHub changelog.

**Nothing is installed by itself**, only via the button (next section) or
on the console with `./radiosabbelnich.sh update` (or manually `git pull` in
the repository directory, then
`docker compose up -d --build radiosabbelnich`).

`./radiosabbelnich.sh update` does this in one command: `git fetch`
against `origin` (pick another remote with `RSN_UPDATE_REMOTE=github
./radiosabbelnich.sh update`), version comparison, list of the new
commits, `git pull --ff-only --autostash`, then rebuild/restart as with
`start` and a reachability check of the web interface. If git is already
up to date, the command still compares the version in the running
container with `VERSION` in the repository: if they differ (e.g. after a
commit made directly in this checkout without a rebuild), it rebuilds and
restarts, otherwise nothing happens. It aborts (changing nothing) if a locally
modified file also appears in the update; changes to other files (e.g.
`data/settings.json`, which the service rewrites itself) do not interfere.

Configured via the `update_check` block in `settings.json`, adjustable
via the "🔄 Automatic update check" form section on the config page
(`/config`, "System" tab):

```json
"update_check": {
  "enabled": true,
  "last_checked_at": null,
  "last_known_remote_version": null,
  "update_available": false
}
```

- **`enabled`** — feature on/off. **Deviating from the usual convention**
  ("off by default like every new feature", see e.g. song recognition
  above), this feature starts **on by default**: unlike STT/fingerprinting/
  song recognition, it costs no ongoing CPU/RAM, only a single HTTP GET
  against GitHub every 24h — pure read access with zero impact on radio
  playback. Can be switched off any time via the config page.
- **`last_checked_at`**/**`last_known_remote_version`**/
  **`update_available`** — state written by the background check, do not
  edit by hand; survives a container restart.

Fault tolerance: no internet, GitHub down, rate limits, or an unexpected
`VERSION` format lead to a single quiet log entry (`log.debug`), not an
error — the next attempt happens at the regular next-due 24h check, no
retry spam. The actual GitHub check runs exclusively in a background
thread; loading the web interface never waits on GitHub, it only reads
the last cached state.

The cached state also corrects itself IMMEDIATELY (instead of waiting for
the next-due 24h check) as soon as the currently running local version has
already caught up with the one last reported as "available" — e.g. after a
`git pull` + rebuild shortly after the last check found an update. Without
this, the banner could keep falsely showing an already-installed update as
"available" for up to 24h.

### Update at the press of a button

Set up once on the server (needs systemd; no sudo if the user is in the
`docker` group and owns the folder):

```bash
./radiosabbelnich.sh install-updater     # undo: uninstall-updater
```

The update hint then shows an "Update now" button. The button under
Config → System checks for new versions immediately.

- The radio keeps playing while the new version is built and only drops out
  briefly at the restart.
- If the new version does not start properly within two minutes, the old one
  is restored automatically.
- If files changed on the server get in the way or there is no network, nothing
  happens and the page names the reason. Details:
  `journalctl --user -u radiosabbelnich-update` (without `--user` if set up as
  root).
- **Anyone who can reach the web page can press the button** — there is
  deliberately no login. It can only trigger this one update from the
  configured git remote, nothing else. After a failure the button is locked for
  5 minutes.
- A remote other than `origin`:
  `RSN_UPDATE_REMOTE=github ./radiosabbelnich.sh install-updater`.

## Known limitations

- No auth on the web interface/config page — see the warning above,
  make sure to only run it on your own local network.
- Not every station delivers usable "now playing" metadata; that's up
  to the respective station operator.
- Fingerprint detection is a best-effort mechanism (constellation-map
  hashing with 2D landmark peaks, see `fingerprint.py`) — verified
  against 26 real recordings from live operation (0 false positives
  with clear separation from actual repeats), but occasional false
  positives are still never fully ruled out. That's what the "zap
  error" button is for.
- "⏮ Back"/"Next ⏭" during an ongoing news break: the break
  (deliberately, see `CLAUDE.md`) only knows the paused station as a
  virtual ID, not its position in the schedule — during the break "Next"
  therefore switches to the first station of the schedule, "Back" to the
  one heard last.

## Future features

### Own music library & categorization (planned)

Optional mode alongside stream switching: scan a local music collection,
tag it, and make it playable by category.

- ✅ **Switchable via toggle** (radio mode vs. player mode, STT/VAD fully
  off in music mode) **and a minimal player** (play/stop/back/next over
  any number of folders, recursive up to 5 subfolder levels,
  no categorization) are implemented — see "Player mode
  (foundation)" further up.
- ✅ **Expanded format support**: scan AND playback
  go beyond MP3 to FLAC, OGG (Vorbis), M4A (MP4 container), raw
  ADTS AAC, WAV, and APE (Monkey's Audio, text tags only — see below).
  Playback needs no special handling (ffmpeg is format-agnostic), but
  metadata/cover extraction in `music_scan.py` does: FLAC/OGG/MP4 store
  cover art in completely different places (no shared mutagen API like
  for the text tags), WAV isn't "easy"-wrapped by mutagen (tags are
  read via the raw ID3 frames instead), and tagged raw AAC would
  otherwise be misdetected as MP3 by mutagen's auto-detection (dedicated
  handling for that in `music_scan.py`, see SESSION.md for details). **APE
  cover art is deliberately not extracted** (no standardized field, no
  mutagen API for it), and APE support itself is **not verified
  against a real `.ape` file** since the image's ffmpeg has no encoder
  to create one — text tags should work per the mutagen docs, but
  that's still unconfirmed.
- ✅ **Phase 1 implemented**: recursive scan of the music collection
  (`music_scan.py`, separate from the player module `music_folders.py`)
  via ID3 metadata (mutagen) → its own SQLite DB `music_library.db`
  (artist, album, title, genre, year, file path, embedded cover cached
  as a file if present). Manually triggered via `POST /api/library/scan`
  (`GET /api/library/scan/status` for polling, no cron job) —
  **deliberately without UI hookup yet** in this phase, see SESSION.md.
  Unchanged files (same mtime+size as the last scan) are skipped on a
  re-scan, so re-scanning a large collection doesn't re-read every file
  from scratch each time.
  - Source: file server 192.168.5.101, SMB-mounted on Dockfish under
    `/mnt/eimer/data`
- ✅ **Phase 2 implemented**: a lean query layer (`music_query.py`,
  modeled on Beets' query syntax but without a real parser — just a
  handful of fixed artist/genre substring filters) hooked directly into
  the music player. The category/favorite buttons on `/musik` are now
  mostly functional: **Queen/Pavarotti** filter by artist substring,
  **rock/klassik** by genre substring (`LIKE '%rock%'` — plain text
  similarity, not an exact genre mapping, so it won't catch every
  spelling). **schnell/langsam** ("fast"/"slow") are active too since
  phase 3 (BPM substring/range, see below). A click reuses the same
  `POST /api/music/play` route as the regular play button (an optional
  `query` body instead of a second endpoint), replaces any running
  playback immediately with the query results, and shows a clear
  message on 0 hits instead of doing nothing. Once artist/title are
  known (from the DB), "now playing" shows **artist – title** instead
  of just the filename — on `/musik` AND on the player page.
- ✅ **Phase 3 (BPM part) implemented**: BPM estimation (`music_bpm.py`,
  aubio instead of librosa — much lighter at runtime, see CLAUDE.md for
  why and for a required build patch) runs in the same scan pass as the
  ID3 parsing (same mtime/size skip logic, only a 60s snippet gets
  decoded instead of the whole track: ~0.25s/track measured). `schnell`
  (≥120 BPM) / `langsam` (≤90 BPM) are fixed thresholds, anything in
  between falls under neither — known limitation: octave errors (half/
  double tempo) are a generic problem of any beat-tracking method;
  measured against a real 402-track collection, noticeably more tracks
  ended up under "fast" than would musically make sense. Energy
  detection/browse UI from the original phase 3 idea remain open.
- ✅ **Duplicate detection implemented**:
  `music_query.find_duplicates()` groups tracks with the same
  normalized artist+title pair (lowercased, whitespace trimmed) —
  deliberately metadata-only, no audio fingerprint comparison (that
  would need its own analysis code like `music_bpm.py`, out of scope
  for this round by user request). Catches e.g. the same song as MP3
  AND FLAC, but not audio content that's identical despite differing
  tags. Tracks without artist/title are excluded (otherwise untagged
  files would falsely show up as one giant duplicate group). Available
  via `GET /api/library/duplicates` (JSON, includes file size per hit
  as a decision aid) — **deliberately without a UI hookup** and without
  a delete action in this phase (user's choice: report only for now),
  see SESSION.md. Verified against the user's real 402-track
  collection: found exactly one genuine duplicate group.
- Enrichment (later building block, separate from the scan): fill in
  missing covers/lyrics afterwards from external sources (e.g.
  MusicBrainz/Cover Art Archive, lrclib.net), long-term goal: every
  track with cover + lyrics + category tag
- Idea list (very long-term, unclear if it'll ever be built): a custom
  AI "moderator" for announcements about external events (e.g.
  appointments, incoming mail, doorbell events)

Tech stack: Python, mutagen, SQLite, possibly FastAPI for the query API.
Reference: Beets (library manager) as inspiration for the data
model/query language, not a 1:1 adoption.

### Automatic song recognition: pre-population from the music library (planned)

Phase 1 (local Chromaprint fingerprint cache, detects song repeats without
an online service) and phase 2 (optional AcoustID cloud fallback on cache
miss) are already implemented, see the
[Song recognition](#song-recognition) section further above. Still just an
idea:

- **Pre-population from the user's own music library**: the
  `song_fingerprints` reference DB gets pre-populated from the ID3 tags
  (title/artist) already read during the music scan (`music_scan.py`) —
  no second scan mechanism, no online connection needed to recognize songs
  from the user's own collection on the radio.

### iOS app (idea, not yet scheduled)

Native iOS app as a counterpart to the existing Android app (see
"Android app" further up): would offer the same station control and
possibly music library operation as the Android version, but built
with Swift/SwiftUI and compiled via Xcode on a Mac — a standalone
project with its own tech stack, analogous to `android-app/`. Idea
only so far, no timeline.

## Third-Party Open Source Components

RadioSabbelNich itself is licensed under the GPLv3 (see
[License](#license) below). The following third-party components are
included unmodified — depending on the component, via subprocess call
(`ffmpeg`, `fpcalc`), as a Python/Kotlin library, or as a Docker image
— and each is used strictly under its own license, not modified:

| Component | Purpose in this project | License |
|---|---|---|
| [Icecast](https://icecast.org/) | Streaming server that broadcasts the mixed audio output (`docker-compose.yml`, image `perl19/icecast2`) | GPL-2.0 |
| [ffmpeg](https://ffmpeg.org/) | Decodes the source streams and encodes the output stream (`stream_source.py`, via subprocess) | GPL-2.0-or-later (this image's Debian package build uses `--enable-gpl`, e.g. for x264) |
| [Silero VAD](https://github.com/snakers4/silero-vad) (via [`silero-vad-lite`](https://github.com/daanzu/py-silero-vad-lite)) | Signal-level speech/music detection (`speech_detector.py`) | MIT |
| [Vosk](https://github.com/alphacep/vosk-api) (alphacep) | Offline speech recognition for the STT speech filter (`stt_filter.py`, `vosk_language_check.py`) | Apache-2.0 |
| [faster-whisper](https://github.com/SYSTRAN/faster-whisper) (SYSTRAN) | Alternative STT engine and language detection during the nightly station scan (`stt_filter.py`, `night_scan.py`) | MIT |
| [Chromaprint](https://github.com/acoustid/chromaprint) / `fpcalc` | Extracts raw audio fingerprint data for song recognition phase 1 (`song_fingerprint.py`, via subprocess) | LGPL-2.1 |
| [flag-icons](https://github.com/lipis/flag-icons) 7.6.0 | Country flags in the station list and the language choice, including the Arab League flag (`web/flags/`, licence text in `web/flags/LICENSE-flag-icons`) | MIT |
| State flags from [Wikimedia Commons](https://commons.wikimedia.org/) | Flags of the 16 German states (`web/flags/de-*.svg`, sources in `web/flags/README.md`); official insignia are subject to rules on use independent of copyright | Public Domain |
| [mutagen](https://github.com/quodlibet/mutagen) | Reads audio tags from music files (`audio_tags.py`) | GPL-2.0-or-later |
| [aubio](https://aubio.org/) | BPM detection in the music library (`music_bpm.py`) | GPL-3.0-or-later |
| [SQLite](https://sqlite.org/) | Stores fingerprint and music library data (`fingerprint.py`, via Python's `sqlite3`) | Public Domain |
| [Docker](https://github.com/moby/moby) / [Docker Compose](https://github.com/docker/compose) | Container runtime and orchestration of the deployment | Apache-2.0 |
| Kotlin/[ExoPlayer](https://github.com/androidx/media) (AndroidX Media3) | Audio playback in the standalone Android app (`android-app/`) | Apache-2.0 |
| [Vosk Android bindings](https://github.com/alphacep/vosk-api) (alphacep, Kotlin) | Offline speech recognition in the Android app (`android-app/`) | Apache-2.0 |

**AcoustID is not an open-source component:** the optional song
recognition phase 2 (see [Song recognition](#song-recognition)) uses the
external cloud service [AcoustID](https://acoustid.org/) when enabled —
permanently free (unlike the previously used, paid AudD), but still an
external service, not open-source code included or bundled in this
project, and therefore deliberately excluded from the
table above.

## License

Licensed under the GNU General Public License v3.0 (GPLv3), see
[LICENSE](LICENSE).
