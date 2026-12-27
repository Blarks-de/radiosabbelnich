> **Hinweis (2026-08-28):** Dieses Log wird nicht mehr aktiv fortgeschrieben. Neue Einträge stehen ab jetzt zentral in `/home/blarks/SESSION.md` (Abschnitt "Konsolidierte Projekt-Zusammenfassungen"). Diese Datei bleibt als historisches Archiv erhalten.

# RadioSabbelNich Android MVP — Session-Log

Laufendes Protokoll der Arbeit an `android-app/` (chronologisch, neueste
Einträge unten) — hier steht das *Wie und Warum* der einzelnen Schritte,
analog zum `../SESSION.md` des Docker-Projekts. Für den aktuellen
Funktionsstand siehe `README.md` (keine Historie, keine Doppelung dieser
Datei). Frühere Arbeit an dieser App (Erstellung, Smoothing/Auto-Switch,
Cooldown, Update-Mechanismus) ist bislang nur in `../SESSION.md`
protokolliert (diese Datei existierte noch nicht) — ab jetzt läuft alles
Android-Spezifische hier weiter.

## 2026-08-07 — Persistente Senderverwaltung (Plan-Mode, Vorbild stations_store.py)

Auslöser: die 3 Sender waren als `object Stations { val ALL = ... }`
compile-time-Konstanten in `model/Station.kt` - keine Möglichkeit, Sender
hinzuzufügen/zu bearbeiten/zu löschen ohne Rebuild. Nutzerwunsch: echte,
persistente Senderverwaltung, ausdrücklich nach dem Vorbild von
`stations_store.py`/der Config-Seite des Docker-Projekts (stabile IDs,
Kategorien, Enabled-Flag, alphabetische Rotation). Nutzer bat explizit um
Plan-Mode (kein Code vor Freigabe des Plans) - Ablauf: zwei Explore-Agents
(aktueller Android-Stand + Docker-Vorbild), ein Plan-Agent zur Validierung
einzelner Architekturentscheidungen, eine Nutzerfrage zur Kategorienliste,
dann Plan-Datei + `ExitPlanMode`, vom Nutzer freigegeben.

### Entscheidungen aus der Planungsphase

- **Kategorien reduziert** (Nutzerentscheidung statt 1:1-Uebernahme):
  `Lokal, National, International, Unsortiert` statt der 7 Kategorien des
  Docker-Projekts (inkl. "Interstellar") - auf dem Handy vermutlich nur
  eine Handvoll Sender, nicht Hunderte nach einem M3U-Import.
- **JSON-Datei statt Room** (Nutzer bat explizit um eine begruendete
  Empfehlung) - Vorbild `stations_store.py` ist selbst ein flacher
  JSON-Store, Datenmenge/Komplexitaet rechtfertigt keine Room-Dependency
  (Compiler/KSP, Entity/DAO, Migrations-Versionierung). Details siehe
  README, Abschnitt "Persistenz: JSON-Datei statt Room".
- **Singleton-Init ueber eine neue `Application`-Subklasse statt
  "wer zuerst dran ist, ruft init() auf"** - ein vom Plan-Agent
  vorgeschlagener Schutz gegen genau die Art Bug, die erst auffaellt,
  wenn ein neuer Einstiegspunkt (hier: die neue Verwaltungs-Activity) die
  Initialisierung vergisst.
- **Atomarer Schreibvorgang echt umgesetzt** (`Files.move(...,
  ATOMIC_MOVE, REPLACE_EXISTING)`) statt `File.renameTo()` - letzteres ist
  laut eigener Javadoc plattformabhaengig und liefert bei Fehlern nur
  `false` statt einer Exception. Anders als `stations_store.py` (dort
  wegen Docker-Bind-Mount unmoeglich) kann Android das tatsaechlich.
  Bewusste Verbesserung gegenueber dem Vorbild, keine blinde Kopie.
  Zweite Gradle-KTS-Falle in dieser App-Historie: kein direkter Bezug
  hier, aber `import java.nio.file.Files`/`StandardCopyOption` normal aus
  `java.nio.file` - keine Ueberraschung, im Gegensatz zu den fruehreren
  `java.text.SimpleDateFormat`-Vollqualifizierungs-Problemen im
  Gradle-KTS-Scope (siehe `../SESSION.md`, Fortsetzung 2/3 vom selben Tag).
- **Loeschsperre exakt wie im Vorbild**: mindestens 1 Sender TOTAL, nicht
  "mindestens 1 aktivierter" - `stations_store.delete()` prueft ebenfalls
  nur gegen die ungefilterte Liste.

### Umsetzung

- `model/Station.kt`: `category`/`enabled`-Felder ergaenzt, das alte
  `object Stations` entfernt.
- `model/Categories.kt` (neu): feste Kategorienliste + Default.
- `model/StationRepository.kt` (neu, Kern der Aenderung): Singleton-
  `object`, `StateFlow<List<Station>>`, CRUD (`addStation`/
  `updateStation`/`setEnabled`/`deleteStation`), `activeStations()` fuer
  die Rotation, Slugify+Kollisionssuffix fuer IDs (analog `_slugify`/
  `_unique_id`), Seed-Startbestand (dieselben 3 Sender/IDs/URLs wie vorher)
  nur wenn `stations.json` noch nicht existiert.
- `RadioZapperApplication.kt` (neu) + Manifest-Eintrag
  (`android:name=".RadioZapperApplication"`).
- `playback/PlaybackService.kt`: `attemptAutoSwitch()` liest jetzt
  `StationRepository.activeStations()` statt `Stations.ALL`. Neuer
  dritter Collector (`handleStationListChanged()`) neben dem bestehenden
  `analyzer.status`-Collector: prueft bei jeder Aenderung der Senderliste,
  ob der GERADE LAUFENDE Sender noch aktiv ist, sonst automatischer
  Wechsel zum ersten aktiven Sender oder sauberer Stopp. Fruehes
  `?: return` bei `_currentStation.value == null` (vom Plan-Agent als
  konkreter Bug im ersten Entwurf identifiziert - sonst haette jede
  Bearbeitung eines unbeteiligten Senders die Wiedergabe faelschlich neu
  gestartet).
- `MainActivity.kt`: `setupStationRows()` (einmalig) → `observeStations()`
  (reaktiver Collector auf `StationRepository.stations`, volles
  `removeAllViews()`+Neuaufbau je Aenderung - kein RecyclerView, Datenmenge
  klein). Neuer Button "Sender verwalten" startet die neue Activity.
- `station/StationManagementActivity.kt` (neu) + `activity_station_
  management.xml`/`item_station_manage.xml`/`dialog_edit_station.xml`:
  kategorie-gruppierte Liste (auch leere Kategorien sichtbar), Enabled-
  Checkbox, Bearbeiten/Loeschen pro Zeile, ein wiederverwendeter Add/Edit-
  `AlertDialog` mit `Spinner` fuer die Kategorie. Fehlermeldungen aus dem
  Repository (Validierung, Loeschsperre) werden 1:1 als Toast angezeigt.

### Verifiziert (Emulator, frischer Build)

- `./gradlew assembleDebug` erfolgreich beim ERSTEN Versuch (kein
  Kompilierfehler in dieser Runde, anders als bei fruaheren
  Gradle-KTS-Ueberraschungen).
- Frischer Install: 3 geseedete Sender identisch zu vorher, korrekt unter
  "National" in Hauptschirm UND Verwaltungs-Activity, alle 4 Kategorien
  (auch leere) sichtbar in fester Reihenfolge.
- Neuer Sender ("SWR3 Test", Kategorie "International") per Dialog
  angelegt → sofort in beiden Bildschirmen sichtbar. `adb shell run-as
  com.radiozapper.mvp cat files/stations.json` zeigt korrektes,
  menschenlesbares JSON mit generierter id `swr3-test` (Kollisionsfreiheit
  gegenueber dem bestehenden `swr3` bestaetigt).
- 1LIVE gestartet, waehrend laufender Wiedergabe in der Verwaltungs-
  Activity deaktiviert → Logcat: "Senderliste geaendert, '1LIVE (WDR, viel
  Musik)' nicht mehr aktiv - schalte auf 'Deutschlandfunk (viel
  Sprache)'" - der neue Collector funktioniert wie geplant, kein Absturz.
- Sender nacheinander geloescht bis auf einen einzigen → Loeschversuch auf
  dem letzten liefert Toast "Mindestens ein Sender muss konfiguriert
  bleiben." statt die Liste zu leeren.
- App per `am force-stop` beendet und neu gestartet → kompletter Stand
  (inkl. des angelegten Testsenders, inkl. der 1LIVE-Deaktivierung)
  persistiert korrekt.
- Crash-Log-Buffer (`adb logcat -d -b crash`) nach jedem einzelnen Schritt
  der Sequenz leer geprueft - keine Ausnahme in der gesamten Testreihe.

### Bewusst NICHT gemacht

Kein Live-Test von "Cooldown ueberlebt eine Umbenennung waehrend er noch
laeuft" (Plan-Punkt 8) - durch Code-Review abgesichert (ID aendert sich
bei `updateStation()` nachweislich nie), aber nicht durch einen echten
zeitgesteuerten Emulator-Durchlauf verifiziert (haette wegen der
Vosk-Erkennungszeiten mehrere Minuten zusaetzlich gebraucht, Risiko wurde
als gering genug fuer einen reinen Code-Beleg eingeschaetzt). Kein
Bulk-Import, keine Sender-Suche, keine Drag-Sortierung, keine
Reachability-Pruefung beim Anlegen - siehe README, "Bekannte Grenzen".
Root-`CLAUDE.md`/`SESSION.md`/`VERSION` nicht angefasst - betrifft
ausschliesslich `android-app/`, keine Aenderung am Docker-Dienst.

## 2026-08-07 (Fortsetzung) — Watchdog gegen tote/nicht antwortende Sender (Plan-Mode, Phase 2 aus dem Fahrplan)

Auslöser: `RadioZapper_Android_Fahrplan.md`, Phase 2 - seit der
Senderverwaltung (siehe Eintrag oben) kann die Liste beliebige, auch
kaputte URLs enthalten. Ohne Watchdog kann ein toter Stream die Rotation
lahmlegen, genau wie im Docker-Projekt vor dessen `dead_until`/
`alive_stations()` (siehe dessen `SESSION.md`, "Review-Befunde: Watchdog
gegen tote Sender", 8,5h Stillstand durch BBC Radio Scotland). Wieder per
Plan-Mode: zwei Explore-Agents (aktueller Android-Stand + Docker-Vorbild),
Plan geschrieben, vom Nutzer freigegeben, danach umgesetzt.

### Umsetzung

- **Erkennung**: `Player.Listener` an ExoPlayer (vorher komplett
  unbeobachtet) - `onPlayerError()` sperrt sofort (ExoPlayer versucht bei
  transienten Fehlern bereits intern zu reconnecten, bevor der Callback
  ueberhaupt feuert, ein weiterer eigener Retry waere doppelte Arbeit).
  Zusaetzlich ein Timeout auf ununterbrochenes `Player.STATE_BUFFERING`
  (`BUFFERING_TIMEOUT_SECONDS=15`) - deckt "verbindet, liefert aber nie
  Daten" ab, das nie einen Error ausloest (der eigentliche BBC-Radio-
  Scotland-Fall). Timer startet bei Eintritt in `STATE_BUFFERING`, wird
  bei jedem anderen Zustand abgebrochen - deckt automatisch auch die
  anfaengliche "Verbinde…"-Phase mit ab, kein Sonderfall noetig. Bonus:
  `StreamAnalyzer`s bisher ignoriertes `PlaybackStatus.ERROR` (eigene,
  unabhaengige Dekodierung, siehe deren Klassen-Doc) haengt jetzt ebenfalls
  am selben Mechanismus - zweite, praktisch kostenlose Bestaetigung.
- **Sperr-Mechanismus**: neue Map `deadUntil` (`STATION_DEAD_LOCK_SECONDS
  =300`, 5 Min. wie im Docker-Projekt), bewusst getrennt von der
  bestehenden `stationCooldownUntil` (Sprache-Cooldown) - neues Enum
  `StationLockReason { SPEECH_COOLDOWN, DEAD }` haelt beide Gruende
  unterscheidbar. `nextStationOffCooldown()` verallgemeinert zu
  `nextAvailableStation()` (prueft BEIDE Maps) + `findNextOrEscalate()`
  (neu: findet sich kein Kandidat, weil ALLE aktiven Sender durch
  irgendeinen der beiden Gruende gesperrt sind, werden beide Maps geleert
  und einmal neu versucht - wie `dead_until.clear()` im Docker-Projekt,
  statt haengenzubleiben). Neue `manualPlay()` (statt `play()` direkt) fuer
  jede Nutzer-Auswahl: hebt beide Sperren fuer den gewaehlten Sender auf -
  expliziter Nutzerwunsch schlaegt Automatik. `MainActivity.startPlayback()`
  nutzt jetzt `manualPlay()`.
- **UI**: neuer `PlaybackService`-StateFlow `lockedStations: Map<String,
  StationLockReason>`, in `MainActivity`s Play-Liste als kleiner
  Zusatztext ("⏸ Pause wegen Sprache" / "⚠ Antwortet nicht") unter dem
  Sendernamen. Bewusst kein Live-Countdown (keine zusaetzliche UI-Tick-
  Schleife nur fuer Kosmetik) - Text verschwindet einfach beim naechsten
  ohnehin eintretenden Re-Render. `PlaybackStatus`-Enum bewusst
  unangetastet - beschreibt weiterhin nur den Vosk-Inhalts-Befund, nicht
  die Sender-Verfuegbarkeit.

### Verifiziert (Emulator, ueber die Verwaltungs-Activity aus Phase 1 einen echten toten Sender angelegt)

- Sender mit nicht routbarer IP (`http://10.255.255.1:9999/...`) angelegt,
  abgespielt → nach exakt 15s Logcat: "Kein Fortschritt seit 15s -
  'TOT-Test' antwortet nicht" → "fuer 5 Min. aus der Rotation" →
  automatischer Wechsel zu SWR3. Play-Liste zeigt "⚠ Antwortet nicht"
  unter TOT-Test.
- TOT-Test manuell erneut angetippt → Badge verschwindet sofort, "Verbinde…"
  startet neu (Sperre korrekt aufgehoben) → nach weiteren 15s erneut
  korrekt gesperrt (Wiederholbarkeit bestaetigt).
- **Eskalationstest**: zusaetzlich SWR3 per Bearbeiten-Dialog auf eine
  zweite tote URL umgestellt (beide aktiven Sender jetzt tot) →
  abgespielt → Logcat: "Sender 'SWR3...' antwortet nicht..." → "Alle 2
  aktiven Sender gesperrt - hebe beide Sperrlisten auf und probiere
  erneut" → "Schalte weiter zu 'TOT-Test'". Weiterbeobachtet: stabiler
  ~15s-Zyklus zwischen beiden (weiterhin toten) Sendern, kein Haengen-
  bleiben, keine Exception - erwartetes Verhalten bei einem Zustand, in
  dem tatsaechlich ALLES tot ist (gleiche Grenze wie im Docker-Projekt:
  "alle Sperren aufheben" bedeutet nicht "alles ist jetzt reparierbar").
- **Regressionscheck**: SWR3-URL zurueck auf die echte Adresse gesetzt,
  abgespielt → 25s lang stabil "🎵 Musik", kein Watchdog-Fehlalarm auf
  einem gesunden Sender, kein Log-Eintrag.
- Crash-Log-Buffer nach jedem Schritt leer geprueft - keine Ausnahme in
  der gesamten, recht langen Testreihe (inkl. mehrfacher Dialog-
  Bedienfehler meinerseits beim Testen selbst, z.B. vergessenes Tippen
  auf "Speichern" - jeweils ohne App-Absturz, nur ohne Wirkung).

### Bewusst NICHT gemacht

Kein Reconnect-Zaehler vor dem Sperren bei `onPlayerError` (anders als das
Docker-Projekt mit seinem `STREAM_FAILURE_LIMIT`) - ExoPlayer haelt
bereits eigene interne Retries fuer transiente Fehler, ein zusaetzlicher
manueller Zaehler waere vermutlich redundant; falls sich das in der Praxis
als zu aggressiv herausstellt, waere das ein guter naechster Schritt.
Kein Sperr-Anzeige in der Verwaltungs-Activity (nur in der Play-Liste auf
dem Hauptschirm) - dort ist ein gesperrter Sender tatsaechlich relevant
(man will ihn abspielen), in der Verwaltung eher nicht. Kein Schutz gegen
die theoretische Race (spaet eintreffender `onPlayerError`-Callback der
ALTEN Quelle nach bereits erfolgtem `play()`-Wechsel auf eine neue) -
schmales Zeitfenster, dokumentiert als bekannte Grenze statt Generation-
Counter o.ae. einzubauen.

## 2026-08-08 — Optik-Angleichung (Phase 5 aus dem Fahrplan) + Kodi-/M3U-Sender-Import (Plan-Mode)

Auslöser: `RadioZapper_Android_Fahrplan.md`, Phase 5 ("Android und Web
fühlen sich wie ein Projekt an") plus expliziter Nutzerwunsch nach einem
Android-Pendant zu `station_import.py` ("Radioliste von Kodi importieren").
Plan-Mode mit zwei Rückfragen an den Nutzer zur Tiefe des
Erreichbarkeits-Checks (siehe unten), dann Umsetzung, dann Live-Test im
Emulator.

### Phase 5: Branding, Bullshitometer, ZAPPEN!

- **Banner + Türkis** (`#1ABC9C`, Web-Vorbild `webui.py`): `pics/radiozapper.webp`
  nach `drawable-nodpi/banner.webp` kopiert (dieselbe Datei wie im Web-
  Interface), `ShapeableImageView` (Material-Dependency war schon vorhanden)
  oben in `activity_main.xml`. `colors.xml` `primary`/`accent` auf Türkis -
  färbt über das bestehende `Theme.MaterialComponents`-Theme automatisch alle
  Buttons/EditTexts mit.
- **Bullshitometer**: `StreamAnalyzer` berechnete den rohen `speechRatio`
  (Anteil erkannter Text-Chunks im Glättungsfenster) bereits intern für die
  Hysterese, reichte ihn aber nicht nach außen. Neuer `_speechRatio:
  MutableStateFlow<Double?>` (null = idle/noch kein volles Fenster),
  durchgereicht über `PlaybackService.speechRatio` (gleiches Muster wie das
  bestehende `status`), gebunden in `MainActivity.renderBullshitometer()` -
  horizontale `ProgressBar` + Prozenttext, Farbverlauf grün→rot exakt wie im
  Web (`hue = max(0, 120 - pct*1.2)`, HSL 70%/45%). Android kennt nur
  HSV-Konvertierung, keine HSL - eigene `hslToColor()`-Hilfsfunktion, sonst
  hätte der Farbverlauf sichtbar anders ausgesehen als im Web-Vorbild.
  Bewusst KEIN separater "STT-Meter" (der Docker-Doppel-Detektor VAD+STT hat
  in Android keine Entsprechung - hier gibt es nur Vosk direkt) und KEIN
  "Fingerprint-Chip" (Phase 4/Fingerprinting ist noch nicht umgesetzt) - ein
  zweiter, inhaltlich identischer Balken wäre reine Doppelung gewesen.
- **"⚡ ZAPPEN!"-Button**: `PlaybackService.manualSkip()` ruft schlicht das
  bereits bestehende `attemptAutoSwitch()` auf - inhaltlich exakt dieselbe
  Aktion wie ein automatisch erkannter Sprache-Treffer (Cooldown setzen,
  Ring weiterschalten, Pause-Eskalation bei "alle gesperrt"), nur manuell
  statt automatisch ausgelöst. Kein Duplikat der Ring-Logik nötig.

### Kodi-/M3U-Sender-Import (`importer/StationImporter.kt`, `importer/StationReachabilityChecker.kt`)

Vorbild: `station_import.py` im Docker-Projekt. Zwei Rückfragen an den
Nutzer vor der Umsetzung, weil der 8s-Audiofluss-Check des Vorbilds
(ffmpeg, parallelisiert) auf dem Handy für eine mehrere-hundert-Sender-Liste
(Kodinerds-Liste) zu langsam/akkuintensiv wäre:

1. **Import selbst ohne Reachability-Check** (Nutzerentscheidung) - nur
   laden/parsen/deduplizieren, alle neuen Sender deaktiviert in "Unsortiert"
   übernehmen. Begründung: deaktivierte Sender sind ohnehin harmlos, bis der
   Nutzer sie bewusst aktiviert.
2. **Separater "🔍 Unsortierte Sender prüfen"-Knopf** (Nutzerentscheidung:
   nur Kategorie "Unsortiert", Ergebnis rein informativ, kein
   Auto-Löschen) trägt den echten Check nach, wer will.

Umsetzung:

- `StationImporter.parseM3u()` - 1:1 dieselbe `#EXTINF:...,Name`-Logik wie
  `station_import.parse_m3u`. Default-URL identisch zum Docker-Projekt
  (`http://bit.ly/kn-kodi-radio`, editierbar per Textfeld, SharedPreferences
  wie `UpdateManager.getBaseUrl()`/`setBaseUrl()`).
- **Live-Bug beim ersten echten Test entdeckt und gefixt**: `bit.ly`
  redirected `http://` → `https://` (301). `HttpURLConnection` folgt
  Redirects standardmäßig NUR innerhalb desselben Protokolls - bei einem
  Protokollwechsel bekommt man kommentarlos die Redirect-Antwortseite selbst
  statt der Playlist (erster Testlauf: "0 geprüft, 0 neu hinzugefügt" trotz
  Erfolg ohne Exception). Fix: `fetchM3u()` folgt `Location`-Headern jetzt
  von Hand, protokollübergreifend inklusive. Nach dem Fix: echter Import der
  Kodinerds-Liste im Emulator, 362 Einträge geparst, 361 neu (1 Duplikat -
  SWR3 war schon vorhanden - korrekt übersprungen).
- `StationRepository.bulkAdd()` neu: wie `addStation()`, aber EIN
  Schreibvorgang für die ganze Batch statt einem pro Sender (analog
  `stations_store.bulk_add`).
- `StationReachabilityChecker.checkReachable()` - eigenständige
  MediaExtractor/MediaCodec-Dekodierschleife (kein Vosk nötig), Wall-Clock-
  begrenzt auf `CHECK_WINDOW_MS=8000`/`CHECK_TAIL_MS=3000`/
  `CHECK_MIN_SECONDS=3.0`, konzeptionell identisch zu
  `station_import.check_reachable()` (siehe dessen Docstring/`../CLAUDE.md`
  Abschnitt "Sender-Import"). `withTimeoutOrNull()` zusätzlich als
  Sicherheitsnetz: `MediaExtractor.setDataSource()` kann bei einer nicht
  routbaren Adresse länger blockieren als das Prüffenster selbst (OS-
  Verbindungstimeout statt der eigenen 8s) - ohne die Grenze würde ein
  einziger toter Kandidat den ganzen Check-Lauf verzögern.
  `CHECK_CONCURRENCY=3` (Kotlin-`Semaphore`, deutlich weniger als die 10 im
  Python-Vorbild) - MediaCodec-Dekodierung ist auf dem Handy teurer als ein
  ffmpeg-Prozess auf dem Server, und nebenbei läuft im selben Prozess meist
  noch Wiedergabe + Vosk-Analyse des aktuellen Senders.
- UI: neue Sektion "📻 Sender-Import" + "🔍 Unsortierte Sender prüfen" in
  `StationManagementActivity`, Statuszeilen nach dem `renderUpdateState()`-
  Muster aus `MainActivity`. Neues `unreachableBadge` in
  `item_station_manage.xml` ("⚠ nicht erreichbar"), sichtbar wenn
  `station.id in StationReachabilityChecker.unreachableIds.value`.

### Verifiziert (Emulator, `test_device`)

- Optik: Banner + Türkis sichtbar auf beiden Bildschirmen, Bullshitometer
  bewegt sich live (SWR3 abgespielt, Balken bei 0% während "🎵 Musik").
  ZAPPEN! löst sofortigen Reconnect aus (Logcat: "Sprache erkannt auf
  'SWR3...' - schalte weiter zu 'SWR3...'" - bei nur 1 aktivem Sender via
  Eskalationspfad korrekt auf sich selbst zurück, kein Hängenbleiben).
- Import: `362 geprüft, 361 neu hinzugefügt` mit der echten Kodinerds-Liste
  über den Emulator (nach dem Redirect-Fix), `adb shell run-as
  com.radiozapper.mvp cat files/stations.json` bestätigt alle 361 neuen
  Einträge korrekt deaktiviert in Kategorie "Unsortiert", bestehender SWR3
  unverändert aktiviert in "National".
- Check-Knopf: Live-Lauf über alle 361 "Unsortiert"-Sender gestartet,
  Fortschrittsanzeige zählt korrekt hoch ("Prüfe 8 / 361 …" nach ~45s bei
  Concurrency 3), erster echter Treffer "⚠ nicht erreichbar" bei "100'5
  Alemannia" korrekt als Badge angezeigt, Sender blieb unverändert in der
  Liste (kein Auto-Löschen). Kompletten 361er-Lauf nicht bis zum Ende
  abgewartet (~15-25 Min. bei dieser Sender-Zahl) - Mechanismus
  (Concurrency, Fortschritt, Timeout-Sicherheitsnetz) damit aber am echten
  Datensatz verifiziert, nicht nur gegen eine kleine Testliste.
- Crash-Log-Buffer nach jedem Schritt leer geprüft (`adb logcat -d | grep
  -iE "FATAL|AndroidRuntime"`) - keine Exception über die gesamte
  Testreihe.

### Bewusst NICHT gemacht

Kein automatisches Löschen nicht erreichbarer Sender (Nutzerentscheidung -
ein falsch-negativer Check, z.B. durch eine kurze Netzwerkstörung während
des Checks, würde sonst einen echten Sender unwiderruflich entfernen).
Keine Persistenz der Check-Ergebnisse über einen App-Neustart hinweg (rein
informativ für die aktuelle Sitzung, `unreachableIds` lebt nur im
In-Memory-`StateFlow` von `StationReachabilityChecker`). Kein Reachability-
Check beim Import selbst (siehe oben) - bewusste Abweichung vom
Docker-Vorbild, dort verhindert der Check das Eindringen toter Sender in
die LAUFENDE Rotation, hier landen Importe ohnehin deaktiviert.

## 2026-08-08 (Fortsetzung) — Prebuffering für flüssigeres Umschalten (Phase 3 aus dem Fahrplan, Plan-Mode)

Auslöser: `RadioZapper_Android_Fahrplan.md`, Phase 3 - jeder Senderwechsel
machte bisher einen kompletten Kaltstart in `PlaybackService.play()`
(`player.stop()` → neue `MediaItem` → `prepare()` → Buffering), spürbare
Lücke von 1-3s. Plan-Mode mit 3 vorgestellten Optionen
(Aufwand/Nutzen: nur UI-Feedback / eine einzelne vorgewärmte Instanz für
den nächsten Sender / ein kleiner Pool analog `PrebufferedSource` im
Docker-Projekt) - Nutzer wählte die mittlere Option.

### Umsetzung (alles in `playback/PlaybackService.kt`)

- **`refreshPreload()`**: bereitet über die bereits bestehende
  `nextAvailableStation()`-Funktion den laut Ringlogik nächsten Sender im
  Hintergrund vor (`ExoPlayer.prepare()`, `playWhenReady=false`). Läuft rein
  reaktiv (kein Polling-Timer wie `sync_prebuffer()` im Docker-Projekt) -
  aufgerufen an den drei Stellen, an denen sich einer der Einflussfaktoren
  (aktueller Sender/Sperren/Senderliste) tatsächlich ändert: Ende von
  `play()`, Ende von `refreshLockedStationsSnapshot()` (deckt dadurch ALLE
  deren Aufrufer ab), Ende von `handleStationListChanged()`.
- **`play()`**: übernimmt den vorgewärmten Player statt eines Kaltstarts,
  wenn das Wechselziel mit dem vorbereiteten Kandidaten übereinstimmt - der
  Normalfall, weil `attemptAutoSwitch()` (automatisch UND der
  ZAPPEN!-Button) sowie `handlePlaybackFailure()` (Watchdog) über dieselbe
  `nextAvailableStation()`-Logik gehen wie `refreshPreload()`.
- **Wichtiger, beim Testen tatsächlich getroffener Randfall**: ein
  `Player.Listener` feuert `onPlaybackStateChanged` nur bei KÜNFTIGEN
  Zustandswechseln, nicht rückwirkend für den Zustand zum Zeitpunkt von
  `addListener()`. War der übernommene Vorwärm-Kandidat beim Wechsel noch
  nicht `STATE_READY`, hätte der `BUFFERING_TIMEOUT_SECONDS`-Watchdog nie
  angefangen zu laufen. Fix: die Timer-Start-Logik aus dem Listener in eine
  eigene `armBufferingWatchdog()`-Funktion extrahiert, die `play()` nach
  einer Übernahme explizit erneut aufruft, falls der übernommene Player noch
  buffert.
- Ein eigener, minimaler `preloadFailureListener` verwirft einen
  fehlgeschlagenen Kandidaten NUR aus der Vorwärmung (`clearPreload()`) -
  löst bewusst NICHT den `deadUntil`/Watchdog-Mechanismus aus, solange der
  Sender noch nicht `current` ist (ein Kandidat, der nie promoted wird, ist
  kein Fall für die 5-Minuten-Sperre).
- `stopPlayback()`/`onDestroy()` geben den Vorwärm-Player zusätzlich frei.

### Verifiziert (Emulator, 3 aktive Sender: Deutschlandfunk/SWR3/eine
absichtlich tote Test-URL "TOT-Test")

- Logcat zeigt den kompletten Normalfall zweimal hintereinander:
  `Waerme 'X' als naechsten Kandidaten vor` direkt nach jedem Wechsel, dann
  bei der nächsten Sprache-Erkennung `Uebernehme vorgewaermten Kandidaten
  'X' - kein Kaltstart` statt der bisherigen Kaltstart-Logs - der
  Kern-Mechanismus funktioniert wie geplant.
- **Der oben beschriebene Randfall trat live tatsächlich auf** und wurde
  korrekt behandelt: TOT-Test wurde als noch-buffernder Kandidat übernommen,
  exakt `BUFFERING_TIMEOUT_SECONDS` (15s) später feuerte
  `Kein Fortschritt seit 15s - 'TOT-Test' antwortet nicht` trotz des späten
  `addListener()` - ohne den `armBufferingWatchdog()`-Fix wäre das nicht
  passiert. Sender wurde korrekt für 5 Minuten gesperrt und der Service
  schaltete sauber (wieder per Warmstart) auf den nächsten Kandidaten
  weiter.
- Ein zweiter, unabhängiger Pfad ebenfalls beobachtet: ein noch gar nicht
  übernommener Vorwärm-Kandidat (TOT-Test, nur im Hintergrund am Puffern)
  schlug für sich fehl - Logcat: `Vorgewaermter Kandidat 'tot-test'
  fehlgeschlagen - verwerfe`, ohne die `deadUntil`-Sperre auszulösen (wie
  geplant - der Sender wurde ja nie `current`).
- Kein Absturz über mehrere komplette Wechsel-Zyklen (`adb logcat -d | grep
  FATAL` durchgehend leer).
- "Stopp" beendet die Wiedergabe weiterhin sauber.

### Bewusst NICHT gemacht

Kein Pool mehrerer vorgewärmter Kandidaten (Nutzerentscheidung, siehe oben)
- `manualPlay()` (Sender in der Liste antippen) profitiert deshalb nur
  zufällig vom Warmstart. Keine Persistenz/Debug-Anzeige des
  Vorwärm-Zustands in der UI - rein internes Implementierungsdetail, nur in
  Logcat sichtbar (`Log.d`).

### Nebenbeobachtung (kein Bug, bestehendes Verhalten aus Phase 2)

Bei nur 2-3 Sendern, die im Test alle sehr sprachlastig sind, greift die
"alle gesperrt"-Eskalation (`findNextOrEscalate()`) sehr häufig und leert
dabei BEIDE Sperrlisten - das hebt inzwischen auch eine erst Sekunden zuvor
gesetzte Watchdog-Sperre (`deadUntil`) wieder auf, ein toter Testsender kam
dadurch im Test mehrfach kurz hintereinander erneut dran. Exakt das
dokumentierte Verhalten von `dead_until.clear()`/der Eskalation aus Phase 2,
keine Regression durch die Vorwärmung - bei einer realistischeren
Sendermenge (mehr als 2-3 aktive Sender) tritt der Fall seltener auf.

## 2026-08-08 (Fortsetzung 2) — Nachrichten-Pause / News-Break (Phase 6 aus dem Fahrplan, Plan-Mode)

Auslöser: `RadioZapper_Android_Fahrplan.md`, Phase 6. Vorbild: `news_break.py`
+ dessen Einbindung in `radiozapper.py`s `main()` (Docker-Projekt). Plan-Mode
mit einer Rückfrage (`enabled_hours`-Ruhezeiten des Vorbilds weglassen -
Nutzerentscheidung: ja, kleinere UI, passt zum "bewusst minimal"-Ansatz),
danach Umsetzung, danach Live-Test im Emulator mit selbst erzeugten
Test-MP3s und manuell vorgestellter Systemzeit.

### Architektur

- **`newsbreak/NewsBreak.kt`**: reine Domänenlogik, direktes Pendant zu
  `news_break.py` - `activeSlot()` (nächstgelegene :00/:30-Grenze,
  Fensterprüfung über `LocalDateTime`/`ChronoUnit`) und `pickRandom()`
  (Zufallsauswahl mit `RECENT_HISTORY_SIZE=3`-Ausschluss, generisch über
  `keyOf: (T) -> String` statt konkret auf Dateipfade festgelegt). Kennt
  weder Android/SAF noch `PlaybackService` - exakt dieselbe Trennung wie im
  Docker-Projekt, aus demselben Grund (die Switch-Infrastruktur existiert
  bereits in `PlaybackService`, nicht duplizieren).
- **`newsbreak/NewsBreakSettings.kt`**: SAF-Ordnerzugriff
  (`ACTION_OPEN_DOCUMENT_TREE`, gestartet von `MainActivity`,
  `takePersistableUriPermission()` für Persistenz über App-Neustarts hinweg)
  + SharedPreferences (`enabled`/`windowMinutes`, Default identisch zum
  Docker-Projekt: `false`/`2.0`). Neue Dependency
  `androidx.documentfile:documentfile` fürs Auflisten der `.mp3`-Kind-Dateien
  einer Tree-Uri ohne rohes `DocumentsContract`-Cursor-Handling.
- **`PlaybackService.kt`** (Hauptarbeit): `_currentStation` bleibt während
  einer Pause bewusst der pausierte Sender (wie `current` im Docker-Projekt)
  - Ring-Berechnung, Cooldown/Dead-Maps und die Phase-3-Vorwärmung laufen
  dadurch unverändert weiter, ohne einen einzigen Sonderfall dafür zu
  brauchen. Neue `newsBreakActive`/`newsBreakFileName`-StateFlows fürs UI.
  Ein periodischer Tick (`startNewsBreakTicker()`, alle 15s während der
  Wiedergabe, gestartet in `play()`) ersetzt die "jeder Hauptloop-
  Durchlauf"-Prüfung des Docker-Projekts - Android hat keinen vergleichbaren
  Dauer-Takt (`StreamAnalyzer` liefert nur, solange ein echter Sender läuft).
  `playerListener` unterscheidet jetzt zwischen "MP3 hat ein Problem"
  (`advanceNewsBreak()`) und "Sender hat ein Problem" (regulärer Watchdog) -
  sonst hätte ein MP3-Fehler fälschlich den pausierten, aber gesunden
  Sender als tot markiert. Neuer `STATE_ENDED`-Zweig im Listener (Radiostreams
  enden nie, das war vorher kein behandelter Fall).
- **Kein `-re`/realtime-Sonderfall nötig** (anders als im Docker-Projekt,
  dessen ffmpeg-Pipe eine lokale Datei sonst in Sekundenbruchteilen
  durchreicht) - ExoPlayer spielt eine lokale Datei ohnehin in ihrem eigenen
  Tempo ab, unabhängig von der Quelle. Eine der Stellen, an denen die
  Android-Umsetzung einfacher ist als das Vorbild.
- `manualPlay()`/`manualSkip()` rufen `interruptNewsBreak()` zuerst auf
  (Pendant zu `note_news_break_interrupted()`, an genau den beiden
  Aufrufstellen wie im Docker-Projekt: manueller Switch UND ZAPPEN!).
  Android brauchte dafür KEINEN Sonderfall wie Pythons
  `manual_id != current["id"]`-Guard-Erweiterung - `manualPlay()` ruft
  ohnehin immer `play()` auf, unabhängig davon ob schon dieselbe Station
  läuft.

### UI (`MainActivity.kt`)

Neue Sektion "📰 Nachrichten-Pause" auf dem Hauptbildschirm (analog zur
bestehenden Update-Server-Sektion): Aktiviert-Checkbox (speichert sofort),
"📁 Ordner wählen"-Button (SAF-Picker, zeigt danach den gewählten
Ordnernamen), Fensterlänge-Feld + Speichern-Button. Die "Läuft: ..."-Anzeige
kombiniert jetzt drei Service-Flows (`currentStation`/`newsBreakActive`/
`newsBreakFileName`) über eine gemeinsame `renderCurrentDisplay()` -
während einer Pause "📰 Nachrichten-Pause: <Dateiname>" statt des
Sendernamens, Statuszeile wird geleert (sonst stünde irreführend "Gestoppt"
da, weil `analyzer.stop()` beim Eintritt in die Pause aufgerufen wird).

### Verifiziert (Emulator, `test_device`)

Drei selbst erzeugte 6s-Test-MP3s (`ffmpeg`, reine Sinustöne 440/660/880Hz)
in einen Ordner gepusht, per SAF-Picker ausgewählt. Da die Fensterlogik an
echte Uhrzeiten gebunden ist: Emulator-Systemzeit per `adb root` + `adb
shell date` mehrfach auf 30s vor eine :00/:30-Grenze gestellt (funktioniert
auf diesem AVD-Image ohne Weiteres).

- **Kompletter Normalfall**: Fenster erreicht → "📰 Nachrichten-Pause:
  spiele 'tone_c.mp3' (zurück zu 'Deutschlandfunk' danach)" → automatisch
  `tone_a.mp3` → `tone_b.mp3` → `tone_c.mp3` (je nach Ablauf der 6s-Datei,
  **der historische Kern-Bug "spielte nur eine MP3" tritt nicht auf** -
  mehrere Dateien liefen bis das Fenster um war) → nach Fensterende exakt
  "📰 Nachrichten-Pause-MP3 zu Ende - zurück zu 'Deutschlandfunk'", Sender
  lief normal weiter (inkl. sofort wieder korrekt greifender Auto-Switch-
  Logik, sobald Deutschlandfunk erneut Sprache lieferte).
- **Recent-Ausschluss verifiziert**: bei nur 3 Dateien im Ordner (=
  `RECENT_HISTORY_SIZE`) wich die Auswahl c→a→b→c - kein direktes
  Wiederholen, Fallback auf Wiederholung erst nachdem alle 3 einmal dran
  waren (genau das dokumentierte Verhalten bei kleinen Ordnern).
- **Manueller Interrupt (ZAPPEN!)**: während einer laufenden Pause
  angetippt → Pause endete sofort, normaler Ringwechsel lief korrekt weiter
  (sogar per Vorwärm-Übernahme, kein Kaltstart - Phase-3-Integration
  funktioniert nahtlos mit).
- Kein Absturz über die gesamte Testreihe (`adb logcat -d | grep -iE
  "FATAL|AndroidRuntime"` durchgehend leer).

### Bewusst NICHT gemacht

`enabled_hours`-Ruhezeiten des Docker-Vorbilds (Nutzerentscheidung, siehe
oben). Kein manueller Interrupt-Test über einen Sender-Tap in der Liste
(nur ZAPPEN! getestet) - beide Pfade rufen aber dieselbe
`interruptNewsBreak()`-Funktion auf, keine getrennte Logik, die getrennt
hätte verifiziert werden müssen. Keine Persistenz-Prüfung des SAF-Zugriffs
über einen echten Geräte-Neustart hinweg (nur App-intern via
`takePersistableUriPermission()` - laut Android-Doku über Neustarts
hinweg gültig, im Emulator nicht eigens neu gebootet, um das zu
verifizieren).

## 2026-08-08 (Fortsetzung 3) — Audio-Fingerprinting (Phase 4 aus dem Fahrplan, Plan-Mode)

Auslöser: `RadioZapper_Android_Fahrplan.md`, Phase 4 - der größte
verbleibende Brocken. Vorbild: `fingerprint.py` im Docker-Projekt, MIT der
ausdrücklichen Vorgabe, den dortigen 2D-Peak-Fix als Pflicht-Ausgangspunkt
zu übernehmen (der naive "lauteste Bins pro Frame"-Ansatz hatte dort 351
von 351 verschiedenen Sprache-Clips fälschlich als identisch erkannt, siehe
`../SESSION.md` "Fingerprint-Algorithmus überarbeitet" vom 2026-08-02).
Plan-Mode mit einer Rückfrage (den "🛑 Zapping-Fehler"-Korrekturknopf, im
Fahrplan als zweite Priorität markiert, gleich mitnehmen statt separat
nachzuziehen - Nutzerentscheidung: ja), danach Umsetzung, danach Live-Test
im Emulator gegen echte Sender.

### Architektur

- **Kein zweiter Decode-Pfad**: läuft auf dem bereits vorhandenen
  16kHz-Mono-Analysestrom aus `StreamAnalyzer.kt` (demselben, der an Vosk
  geht), nicht auf einer zusätzlichen 44.1kHz-Dekodierung wie im
  Docker-Projekt. Alle Frame-/Nachbarschafts-Konstanten wurden proportional
  für 16kHz neu hergeleitet (`FRAME_SIZE=512`/`HOP_SIZE=256` statt
  `1024`/`512`, `PEAK_NEIGHBORHOOD_FREQ=21` statt `15` usw. - volle
  Umrechnungstabelle in `android-app/README.md`), nicht 1:1 aus Python
  kopiert.
- **`fingerprint/Fingerprint.kt`**: reine Algorithmus-Logik (eigene
  Radix-2-Cooley-Tukey-FFT, 2D-lokale-Maxima-Peak-Erkennung, Hash-Bildung) -
  bewusst KEINE externe FFT-Bibliothek wie JTransforms, passt zum
  durchgehenden Minimal-Dependency-Stil (Docker-Projekt vermeidet aus
  demselben Grund `scipy`). Kennt weder Android-SQLite noch
  `PlaybackService` - direktes Pendant zu den freien Funktionen in
  `fingerprint.py`.
- **`fingerprint/FingerprintDb.kt`**: `SQLiteOpenHelper` (Android-Bordmittel)
  statt Room - direktes Pendant zu Pythons rohem `sqlite3`-Modul, dieselbe
  Begründung wie die JSON-Datei-statt-Room-Entscheidung bei der
  Senderliste, nur in die andere Richtung (hier rechtfertigt der indizierte
  Hash-Lookup echtes SQL, aber keine Room-Boilerplate für zwei simple
  Tabellen). `matchOrLearn()`/`deleteClip()`/`clearAll()` 1:1 nach
  `FingerprintDB`s Vorbild, inkl. desselben Voting-Mechanismus
  (`(clip_id, delta)`-Zählung für konsistenten Zeitversatz) und
  Chunk-Batching (500er-Chunks) gegen SQLites Parameterlimit.
- **Zwei parallele Trigger-Signale in `StreamAnalyzer`**: die bestehende
  Glättung/Hysterese (4s-Anlaufzeit) steuert weiterhin `status`
  unverändert. Für Fingerprinting zählt ein zusätzlicher ROHER,
  ungeglätteter Speech-Streak mit (`FINGERPRINT_TRIGGER_CHUNKS=4` = 2s,
  identisch zu Pythons `FINGERPRINT_TRIGGER_SECONDS=2`) - sonst wäre der
  erste Check erst nach der vollen Hysterese-Anlaufzeit dran gewesen statt
  nach den in Python gemessenen ~2s. Ergebnis kommt über ein
  `MutableSharedFlow<FingerprintOutcome>` zurück (bewusst SharedFlow statt
  StateFlow - ein Treffer ist ein einmaliges Ereignis, `StateFlow`s
  "letzter-Wert-bleibt-hängen"-Semantik hätte bei erneutem Sammeln
  denselben Treffer nochmal ausgelöst bzw. einen zweiten identischen
  Treffer maskiert).
- **`PlaybackService`** reagiert auf `Match` mit demselben
  `attemptAutoSwitch()` wie ein Sprache-Treffer (identische Semantik zu
  `do_switch("Bekannte Werbung/Jingle erkannt")`, erbt automatisch den
  bestehenden Cooldown). `Learned` aktualisiert nur die UI. Pausiert
  implizit während einer Nachrichten-Pause (Phase 6), weil `analyzer.stop()`
  dort bereits die komplette `runAnalysis()`-Coroutine (inkl. des neuen
  Fingerprint-Codes) abbricht - kein weiterer Sonderfall nötig.
- **"🛑 Zapping-Fehler"-Knopf**: `undoLastFingerprintMatch()` löscht den
  zuletzt gematchten Clip aus der DB (`Dispatchers.IO`), Knopf nur
  sichtbar/aktiv, solange ein rückgängig machbarer Match ansteht (eigene
  `lastFingerprintMatch`-StateFlow).

### Verifiziert (Emulator, echte Sender: Deutschlandfunk/SWR3)

- **Kern-Pipeline funktioniert**: erstes Deutschlandfunk-Segment fingerprinted
  nach ~2s Sprache, korrekt als neuer Clip gelernt (214 Hashes, Clip #1),
  Logcat bestätigt - deutlich VOR dem regulären, hysterese-basierten
  Auto-Switch (der ~2.5s später griff), wie geplant unabhängig/parallel.
- **Kein-Falsch-Treffer-Test (der historisch kritische Punkt dieser Phase)**:
  drei echte, unterschiedliche Sprache-Clips (Deutschlandfunk, SWR3,
  erneut Deutschlandfunk) paarweise gegeneinander geprüft - alle drei
  Vergleiche ergaben eine Match-Stärke von genau 1 (Schwelle 25), jeweils
  korrekt als neuer, eigener Clip gelernt statt fälschlich gematcht. Passt
  zur Verteilung aus dem Python-Referenztest (0-14 für unterschiedlichen
  Inhalt, 100+ für echte Wiederholungen).
- Fingerprint-Chip in der UI zeigte korrekt "Neuer Clip gelernt" nach dem
  Learned-Ereignis, "🛑 Zapping-Fehler"-Button blieb dabei korrekt
  versteckt (kein Match, also nichts rückgängig zu machen).
- `fingerprints.db` wurde korrekt unter dem App-Standardpfad
  (`databases/fingerprints.db`) angelegt und persistiert (`adb shell run-as
  ... ls databases/` bestätigt).
- Kein Absturz über die gesamte Testreihe (`adb logcat -d | grep -iE
  "FATAL|AndroidRuntime"` durchgehend leer).

### Bewusst NICHT verifiziert (ehrliche Lücke, kein übersprungener Test)

**Kein echter "Match"-Fall (Wiederholung erkannt + sofortiger Wechsel) live
beobachtet.** Dafür wäre ein Clip nötig, der GARANTIERT zweimal exakt
wiederkehrt - auf einem echten, fortlaufenden Live-Radiostream lässt sich
das nicht erzwingen (der Inhalt bewegt sich weiter), und auf diesem Host
stand weder ein TTS-Tool (`espeak-ng`/`flite` wären via `apt` verfügbar
gewesen, aber nur mit Root-Passwort installierbar, das hier nicht vorliegt)
noch ein vorhandener Sprach-Testkorpus zur Verfügung, um einen kontrolliert
wiederholten Clip zu erzeugen. Der Matching-/Voting-Mechanismus selbst ist
aber derselbe wie im Python-Original (dort mit echten Wiederholungen
gegengetestet: 651-702 von 722 Treffern) und wurde hier nur auf der
Kotlin-Seite (Hash-Generierung, DB-Lookup) neu geschrieben - das
Vertrauen in die Korrektheit stützt sich auf den bestandenen
Negativ-Test (keine Falsch-Treffer) plus Code-Review gegen das Vorbild,
nicht auf einen bestätigten Positiv-Fall. Nachholbedarf, sobald ein
geeigneter wiederkehrender Clip (echter Jingle im Live-Betrieb oder ein
per TTS erzeugter Testclip) verfügbar ist.

Ebenfalls nicht getestet: der "🛑 Zapping-Fehler"-Knopf selbst (setzt einen
Match voraus, der in dieser Sitzung nicht auftrat) und das Zusammenspiel
mit einer laufenden Nachrichten-Pause (strukturell durch `analyzer.stop()`
abgedeckt, siehe oben, aber nicht eigens mit einem echten Fingerprint-Treffer
während einer Pause gegengeprüft).

## 2026-08-08 (Fortsetzung 4) — Mehrsprachiges STT, Schritt 1: Grundgerüst (Phase 7 aus dem Fahrplan, Plan-Mode)

Auslöser: "Weiter mit Phase 7" - laut Fahrplan der größte verbleibende
Brocken, deshalb wie im Docker-Projekt (siehe dessen SESSION.md,
"Mehrsprachige STT-Erkennung (Teil 1a)"/"Geführter STT-Kalibrierungs-Wizard
(Teil 1b)") explizit in zwei Schritte gesplittet: dieser Durchgang deckt
nur das Grundgerüst ab (Mehrsprachigkeit, Modell-Verwaltung, Kategorie-
Zuordnung) - der Kalibrierungs-Wizard (Schritt 2) folgt erst nach
Rückmeldung, dass Schritt 1 live läuft. Plan vorab per Plan-Mode
festgelegt und vom Nutzer bestätigt.

Zwei echte Bugs aus dem ersten Produktiveinsatz der Docker-Mehrsprachigkeit
(dessen SESSION.md, "Fortsetzung 7") wurden hier gezielt vermieden - siehe
Architektur-Abschnitt unten für die konkrete Gegenmaßnahme.

### Architektur

- **Kategorie → Sprache, nicht Sender → Sprache** (identische
  Kernentscheidung wie im Docker-Projekt): neues `stt/SttSettings.kt` hält
  `categoryLanguages: Map<String, String>`, `Categories.kt` bleibt
  unangetastet. Sprachliste als Freitext (Code + Vosk-Modell-Download-URL),
  keine feste Auswahl - dieselbe Design-Entscheidung wie dort, nur mit
  Download-URL statt Host-Modellpfad (Android lädt selbst herunter, der
  Docker-Container ist auf einen Host-Mount angewiesen).
- **`VoskModelManager.kt`: Instanz-Klasse → Singleton (`object`)**, ein
  `StateFlow<ModelState>` pro Sprachcode statt einer einzelnen Variable -
  mehrere Activities (MainActivity, die neue SttSettingsActivity) müssen
  sich denselben Download-Fortschritt teilen. Modell-Ordnername wird aus
  dem Download-URL-Dateinamen abgeleitet statt sprachcode-basiert vergeben
  - für Deutsch mit der unveränderten Default-URL ergibt sich dadurch
  exakt derselbe Pfad wie vor dieser Änderung
  (`vosk-model-small-de-0.15`), bestehende Installationen mit bereits
  heruntergeladenem Modell brauchen **keinen Migrationsschritt** (live
  bestätigt, siehe Verifikation unten).
- **`vosk/VoskModelCache.kt` (neu)**: LRU-Cache geladener `org.vosk.Model`-
  Objekte pro Sprachcode (`LinkedHashMap` mit `accessOrder=true` +
  `removeEldestEntry()`), `MAX_LOADED_VOSK_LANGUAGES=2` - direktes Pendant
  zu `SttFilter._get_vosk_engine()` im Docker-Projekt. Instanzgebunden
  (gehört `PlaybackService`, analog `FingerprintDb`), cached sowohl Erfolg
  als auch Fehlschlag, damit ein kaputter Modellpfad nicht bei jedem
  Sample erneut das Dateisystem anfasst.
- **Gegenmaßnahme gegen Docker-Bug 1 (Signatur-Änderungs-Absturz durch
  vergessene Aufrufstelle)**: `modelPath`/`activeModelPath`-Parameter-
  Threading durch `PlaybackService.manualPlay()`/`play()` und vier interne
  Aufrufstellen komplett ENTFERNT statt nur sorgfältig durchgereicht.
  `play(station)` löst Sprache/Modellpfad jetzt INTERN bei JEDEM Aufruf
  frisch über `SttSettings.resolveLanguage(station.category)` auf -
  strukturell unmöglich, dass eine veraltete Kopie an einer vergessenen
  Stelle landet. Zusätzlich abgesichert durch `grep -n "\.play(\|
  manualPlay("` über `PlaybackService.kt`/`MainActivity.kt` nach der
  Umsetzung (alle Fundstellen einzeln gegen die neue, parameterlose
  Signatur geprüft - vollständig, keine vergessene Stelle).
- **`analysis/StreamAnalyzer.kt`**: `start()`/`runAnalysis()` bekommen
  `language`/`voskModelCache`/`ratioToConfirmSpeech`/`ratioToConfirmMusic`
  als Parameter statt der bisherigen globalen Top-Level-Konstanten
  `RATIO_TO_CONFIRM_SPEECH`/`RATIO_TO_CONFIRM_MUSIC` (deren bisherige Werte
  0.65/0.30 wandern als Defaults nach `LanguageConfig`). Modell kommt jetzt
  über `voskModelCache.get(modelPath, language)` statt direkter
  `Model(modelPath)`-Konstruktion - Ownership liegt beim Cache,
  `StreamAnalyzer` darf das Modell deshalb NICHT mehr selbst `close()`n
  (würde sonst ein von einem anderen Sender/einer anderen Sprache noch
  gecachtes Modell zerstören).
- **`stt/SttSettingsActivity.kt` (neu)**: eigener Bildschirm (analog
  `StationManagementActivity`), zwei Abschnitte - "🌐 STT-Sprachen"
  (Liste, Download-Status pro Sprache, Hinzufügen/Löschen, Löschsperre für
  die letzte verbleibende Sprache) und "🏷 Kategorie-Sprachen" (ein
  Spinner pro fester Kategorie). `MainActivity` verliert die alte
  Einzelmodell-UI (fest "DE") komplett, bekommt stattdessen einen Button
  zur neuen Activity plus eine nur bei Bedarf sichtbare Statuszeile
  (`sttModelMissing`-StateFlow: Sprache, für die kein Modell vorliegt -
  Analyse pausiert dann, kein automatischer Wechsel).
- `LanguageConfig` hält `ratioToConfirmSpeech`/`ratioToConfirmMusic` bereits
  PRO Sprache (Speicherstruktur für Schritt 2), auch wenn deren Bearbeitung
  in diesem Schritt noch nicht über die UI möglich ist - Nutzerentscheidung
  aus der Plan-Rückfrage: der künftige Kalibrierungs-Wizard soll genau
  diese beiden, bereits vorhandenen Verhältnis-Schwellen kalibrieren
  (Android hat kein Docker-artiges "VAD + STT-Konfidenz-Schwelle"-Duo,
  Vosk-Texterkennung ist hier bereits der einzige Detektor).

### Verifiziert (Emulator, API 34 x86_64)

- **Rückwärtskompatibilität**: bestehende Installation mit bereits
  heruntergeladenem deutschen Modell (aus früheren Phasen) - `de` wurde
  ohne erneuten Download über den identischen, URL-abgeleiteten Pfad
  gefunden (`VoskModelCache: Vosk-Modell fuer Sprache 'de' geladen
  (.../vosk-model-small-de-0.15)`), Deutschlandfunk → SWR3-Auto-Switch
  funktionierte wie vor dieser Änderung.
- **Neue Sprache**: Englisch (`vosk-model-small-en-us-0.15`, dieselbe
  Quelle wie im Docker-Projekt) über die neue "+ Neue Sprache"-UI
  hinzugefügt, Download über die App abgeschlossen ("Modell bereit."),
  Kategorie "International" auf "en" gesetzt (persistiert in
  `stt_settings_prefs.xml`, überlebt Activity-Neustart), Testsender in
  dieser Kategorie angelegt und abgespielt - Logcat bestätigt
  `VoskModelCache: Vosk-Modell fuer Sprache 'en' geladen`, kein Absturz.
- **Löschsperre**: Lösch-Button für die letzte verbleibende Sprache korrekt
  `enabled="false"` (UI-Dump geprüft), sobald eine zweite Sprache existiert
  wieder aktiv.
- **Fehlender-Modell-Fall**: Kategorie auf eine Sprache ohne heruntergeladenes
  Modell gesetzt, Sender dieser Kategorie abgespielt - kein Absturz,
  `⚠ Kein Modell für „en" – Analyse pausiert.`-Hinweis erschien korrekt auf
  der Startseite, kein automatischer Wechsel ausgelöst (Passthrough wie bei
  jedem fehlenden Modell schon bisher).
- `adb logcat -d --pid=<App-PID> | grep -iE "FATAL|Exception|Error"` über
  die gesamte Testreihe ohne app-eigene Fatals (die beiden aufgetretenen
  `NuCachedSource2`-Zeilen sind normale, transiente ExoPlayer-Netzwerk-
  Warnungen, kein Absturz - Prozess blieb durchgehend am Leben).
- `./gradlew assembleDebug` sauber, keine Compiler-Warnings mehr (der
  einzige verbliebene, `Parameter 'code' is never used" in
  `VoskModelManager.modelPathOrNull()`, per `@Suppress` explizit als
  bewusste API-Symmetrie markiert statt stillschweigend ignoriert).

### Bewusst NICHT gemacht (Nachholbedarf, kein übersprungener Test)

- **Kein Live-Test der LRU-Verdrängung mit einer dritten Sprache** - der
  Cache wurde nur mit zwei gleichzeitig geladenen Sprachen (de/en, exakt
  `MAX_LOADED_VOSK_LANGUAGES`) geprüft, nicht mit einer dritten, die das
  älteste Modell tatsächlich verdrängt. Die Verdrängungslogik selbst ist
  Standard-`LinkedHashMap`-Verhalten (`accessOrder=true` +
  `removeEldestEntry()`), aber noch nicht am eigenen Cache live beobachtet.
- **Kalibrierungs-Wizard (Schritt 2) nicht Teil dieses Durchgangs** - wie
  im Fahrplan gefordert und im Docker-Projekt vorgemacht: erst nach
  Rückmeldung, dass dieses Grundgerüst im echten Betrieb läuft.
- Kein Test mit tatsächlich englischsprachigem Audio (der Test-Sender
  spielte aus Zeitgründen einen deutschsprachigen Stream ab, nur um den
  Lade-/Cache-Pfad für eine zweite Sprache ohne Absturz zu bestätigen) -
  ob die STT-Erkennungsqualität für Englisch in der Praxis stimmt, ist
  damit noch nicht geprüft.

## 2026-08-08 (Fortsetzung 5) — Mehrsprachiges STT, Schritt 2: Kalibrierungs-Wizard (Phase 7 aus dem Fahrplan)

Auslöser: "Läuft, weiter zu Schritt 2" - Rückmeldung des Nutzers, dass das
in Fortsetzung 4 gebaute Grundgerüst produktiv lief, damit war die im
Fahrplan geforderte Voraussetzung für Schritt 2 erfüllt. Direkt umgesetzt
(kein erneuter Plan-Mode-Durchlauf, da die Architektur bereits in
Fortsetzung 4 als Nutzerentscheidung festgelegt wurde: der Wizard
kalibriert die bestehenden `ratioToConfirmSpeech`/`ratioToConfirmMusic`-
Schwellen anhand von `StreamAnalyzer.speechRatio`, NICHT einen neu
erfundenen `confidence_threshold` wie im Docker-Projekt - Android hat kein
VAD+STT-Konfidenz-Duo, Vosk-Texterkennung ist hier bereits der einzige
Detektor).

### Architektur

- **`stt/Calibration.kt` (neu)**: reine Domänenlogik (kennt weder
  `PlaybackService` noch `StreamAnalyzer`, analog `NewsBreak.kt`/
  `Fingerprint.kt`) - `CalibrationLevel`-Enum, `CalibrationSuggestion`-
  Datenklasse, `suggestRatios(speechSamples, musicSamples)`. Pendant zu
  `stt_filter.suggest_confidence_threshold()` im Docker-Projekt
  (`_THRESHOLD_MARGIN_RATIO=0.7`, hier `MARGIN_RATIO`, identischer Wert),
  aber auf ZWEI Schwellen statt einer angewandt: `musicMax`/`speechMin`
  trennen die Verteilungen, die Lücke dazwischen wird im Verhältnis
  `MARGIN_RATIO` aufgeteilt - `ratioToConfirmMusic` näher an `musicMax`,
  `ratioToConfirmSpeech` näher an `speechMin`. Überlappen sich die
  Verteilungen (`musicMax >= speechMin`), liefert die Funktion
  `overlapping=true` statt eines potenziell falschen Vorschlags - live
  bestätigt (siehe Verifikation unten).
- **`PlaybackService` haelt die Session direkt als Felder** (kein eigenes
  State-Objekt/Singleton) - dieselbe Entscheidung wie bei Fingerprint/
  News-Break: die Session ist service-lebensdauer-gebunden, hängt am
  gerade laufenden `analyzer`. `refreshAnalyzer(station)` wurde aus
  `play()` herausgezogen (reiner Refactor, identisches Verhalten) - genau
  dieser Baustein wird jetzt auch von `startCalibration()`/
  `stopCalibration()`/`applyCalibrationSuggestion()` wiederverwendet, um
  die STT-Analyse fuer den GERADE laufenden Sender neu aufzusetzen, OHNE
  den ExoPlayer anzufassen (kein Kaltstart/keine Hoerbarkeitsluecke nur
  wegen eines Sprachwechsels bei der Analyse).
- **`calibrationLanguage` schlägt `SttSettings.resolveLanguage()`**: ist
  eine Session aktiv, erzwingt `refreshAnalyzer()` diese Sprache fuer
  jeden Sender, zu dem gewechselt wird (auch waehrend der Kalibrierung
  bleibt Sender-Wechsel ueber die Startseite normal moeglich - der Wizard
  schaltet selbst NIEMALS um, exakt wie im Docker-Projekt). Automatisches
  Umschalten (Sprache-Treffer in `handleStatusForAutoSwitch()`,
  Fingerprint-Match in `handleFingerprintOutcome()`) ist waehrend einer
  aktiven Session bewusst ausgeschaltet - ein durch die erzwungene Sprache
  verfaelschtes Ergebnis darf keinen automatischen Wechsel ausloesen.
- **Sampling laeuft ueber denselben `analyzer.speechRatio`-Kollektor, der
  auch das "Bullshitometer" speist** (`handleCalibrationSample()`, neu in
  `onCreate()` angehaengt) - kein zweiter Analyse-Pfad. No-Op, solange
  keine Session aktiv ODER kein Level markiert ist, dieselbe
  Absicherung wie bei `combine_label()`s "kein Befund"-Fall im Docker-
  Projekt.
- **`stt/CalibrationActivity.kt` (neu)**: bindet sich wie `MainActivity`
  an `PlaybackService`, zeigt den laufenden Sender, den Live-Rohwert
  (dieselbe Balken-Darstellung wie das Bullshitometer), zwei Toggle-
  Buttons "🗣 Das ist Sprache"/"🎵 Das ist Musik" (erneutes Antippen pausiert
  das Sammeln), Sample-Zaehler und einen live neu berechneten Vorschlag
  (kein Zwischenspeichern - wird bei jeder Aenderung der Sample-Zaehler
  frisch aus `calibrationSuggestion()` gezogen, analog zum Docker-Wizard,
  der den Vorschlag bei jedem Status-Poll neu berechnet statt eine zweite
  JS-Implementierung zu pflegen). "Übernehmen" speichert die aktuellen
  Werte in `SttSettings` und wendet sie sofort an (`refreshAnalyzer()`
  erneut), ohne die Session zu beenden - weiter sammeln/erneut uebernehmen
  bleibt möglich. Deaktiviert, solange `overlapping=true` oder eine der
  beiden Listen leer ist.
- **`android:screenOrientation="portrait"` fuer `CalibrationActivity`
  bewusst gesetzt** (siehe deren Klassen-Doc): eine Rotation wuerde die
  Activity sonst zerstoeren und neu erstellen, `onDestroy()` beendet aber
  die Session (`stopCalibration()`) - ohne die Sperre wuerde eine simple
  Bildschirmdrehung mitten in der Kalibrierung bereits gesammelte Samples
  verwerfen. Zusaetzlich schuetzt `activeCalibrationLanguage != language`
  in `onServiceConnected()` davor, dass ein erneutes Binden (z.B. nach
  `onStop()`/`onStart()` bei kurzem Backgrounding) `startCalibration()`
  ein zweites Mal fuer dieselbe Sprache aufruft - das wuerde die
  Sample-Listen sonst explizit leeren.
- **`SttSettingsActivity`**: neuer "Kalibrieren"-Button pro Sprachzeile,
  nur sichtbar, wenn das Modell dieser Sprache `ModelState.Ready` ist
  (ohne geladenes Modell gaebe es ohnehin nichts zu sampeln - `play()`
  wuerde nur `sttModelMissing` setzen).

### Verifiziert (Emulator, API 34 x86_64)

- Kalibrieren-Button erscheint korrekt nur bei bereits heruntergeladenem
  Modell (fuer "de"/"en" sichtbar, fuer eine Sprache ohne Modell waere er
  `GONE` geblieben - aus dem Code ersichtlich, mangels dritter
  undownloaded Sprache in dieser Sitzung nicht separat nachgestellt).
- **Session-Start**: Kalibrieren fuer "de" geoeffnet, waehrend "Test-EN"
  lief (Kategorie "International" -> normalerweise "en") - `refreshAnalyzer()`
  erzwang korrekt "de" fuer den laufenden Sender, kein Kaltstart/keine
  Wiedergabeluecke.
- **Sampling**: "🗣 Das ist Sprache" markiert, nach einigen Sekunden
  Anlaufzeit (siehe unten) stieg der Sample-Zaehler zuverlaessig
  (`Sprache-Samples: 29`), Live-Rohwert-Balken aktualisierte sich
  synchron. Erneutes Antippen desselben Levels pausiert das Sammeln
  korrekt ("Markiert als: – (kein Sammeln)"), bestaetigt per UI-Dump.
- **Ueberlappungs-Warnung**: mit "🎵 Das ist Musik" auf demselben (real
  gemischten) Sender zusaetzlich Samples gesammelt - `suggestRatios()`
  erkannte die ueberlappenden Verteilungen korrekt
  (`Verteilungen überlappen sich noch...`), "Übernehmen"-Button dabei
  `enabled="false"` (UI-Dump bestaetigt) statt einen fragwuerdigen
  Vorschlag anwendbar zu machen.
- **Automatisches Umschalten blieb waehrend der gesamten Session aus** -
  kein einziger "Sprache erkannt... schalte weiter"-Log-Eintrag zwischen
  Session-Start und "Fertig", obwohl der Rohwert zeitweise deutlich ueber
  0.5 lag (waere ohne den Guard ein Auto-Switch-Kandidat gewesen).
- **Session-Ende**: "Fertig" beendete die Activity sauber, kein Absturz,
  `stopCalibration()` lief durch (Log-Analyse bestaetigt Rueckkehr in den
  Vordergrund-Bildschirm ohne Fehlermeldung).
- `adb logcat -d --pid=<App-PID> | grep -iE "FATAL|Exception"` (gefiltert
  um bekannte, harmlose ExoPlayer-Netzwerk-Fehler eines separat toten
  Test-Senders) ueber die gesamte Testreihe leer, Prozess durchgehend am
  Leben.
- `./gradlew assembleDebug` sauber, keine neuen Compiler-Warnings.

### Bewusst NICHT gemacht / offene Punkte

- **Kein Test mit zwei ECHT unterschiedlich klassifizierten Quellen**
  (Sprache-Sender vs. Instrumental-Sender) - aus Zeitgruenden wurde
  derselbe (gemischte) Test-Sender fuer beide Level markiert, weshalb die
  Ueberlappungs-Warnung erwartungsgemaess griff. Das bestaetigt den
  Warnpfad, aber NICHT den Erfolgspfad (einen tatsaechlich sauberen,
  anwendbaren Vorschlag mit `overlapping=false`) - dafuer waere ein Sender
  mit reinem Wortbeitrag UND ein zweiter mit reiner Instrumentalmusik
  noetig, beide in der zu kalibrierenden Sprache passend.
- **"Übernehmen" wurde nicht tatsaechlich angewendet** (deaktiviert wegen
  der Ueberlappung oben) - dass der gespeicherte Wert danach wirklich in
  `SttSettings` landet und `refreshAnalyzer()` ihn sofort uebernimmt, ist
  nur durch Code-Review abgesichert, nicht durch einen Live-Durchlauf.
- **Portrait-Sperre verhindert das Rotationsproblem nur fuer diesen einen
  Bildschirm** - nicht eigens gegengetestet (Emulator lief durchgehend im
  Hochformat), bleibt bei einer echten Drehung auf einem physischen Geraet
  zu bestaetigen.

## 2026-08-08 (Fortsetzung 6) — Review-Befunde: kompletter Durchgang durch android-app/ (Phase 8 aus dem Fahrplan)

Auslöser: `RadioZapper_Android_Fahrplan.md`, Phase 8 - nach den sieben
Feature-Phasen einmal komplett durch den Code, analog zum Review des
Docker-Projekts vom 2026-08-03, das dort den Watchdog-Bug aufdeckte.
Auftrag laut Fahrplan explizit: **nichts sofort ändern**, erst einen
Befund-Bericht liefern und gemeinsam priorisieren. Gelesen wurden alle 24
Kotlin-Dateien, Manifest, Gradle-Config und Ressourcen, plus Quervergleich
mit den Python-Vorbildern (`news_break.py`, `station_import.py`,
`fingerprint.py`) an allen Stellen, an denen README/CLAUDE.md Parität
behaupten. Dieser Eintrag hält den Bericht fest; die Umsetzung steht im
nächsten Eintrag.

### P1 - echte Fehlfunktionen

1. **`fingerprintBuffer` wächst unbegrenzt während eines Sprache-Streaks**
   (`analysis/StreamAnalyzer.kt`): nach dem einmaligen Fingerprint-Check
   (`fingerprintCheckedThisRun = true`) werden weiter 8.000 Samples pro
   Sprache-Chunk angehängt, ohne je wieder gelesen zu werden - geleert wird
   nur bei einem Nicht-Sprache-Chunk. Dazu `mutableListOf<Short>`, also ein
   geboxtes Objekt pro Sample (~16.000/s). Bei durchgehender Sprache
   (Nachrichtenblock, Wortbeitrag - besonders während einer Kalibrierung,
   wo Auto-Switch bewusst aus ist) nach wenigen Minuten dreistellige MB,
   OOM-Kandidat.
2. **Analyse-Fehler werden als "Sender ist tot" behandelt**
   (`StreamAnalyzer`s `catch` -> `PlaybackStatus.ERROR` ->
   `PlaybackService.handleStatusForAutoSwitch()` -> `handlePlaybackFailure()`):
   auch "Vosk-Modell nicht ladbar", "kein Audio-Track" und "Codec nicht
   unterstützt" landen so in der 5-Minuten-Tot-Sperre. Bei einem kaputten
   Modell trifft das JEDEN Sender der betroffenen Kategorie in Sekunden ->
   alle gesperrt -> `findNextOrEscalate()` leert beide Maps -> Endlos-
   Schnellrotation ohne je stabile Wiedergabe. Die "praktisch kostenlose
   zweite Bestätigung" aus Phase 2 ist nur korrekt, wenn der Fehler
   tatsächlich von der Quelle kommt.
3. **`VoskModelCache` schließt Modelle, die ein laufender `Recognizer` noch
   benutzt**: `Model.close()` gibt nativen Speicher frei, der `Recognizer`
   im Analyzer hält einen Zeiger darauf. Zwei Fenster - LRU-Verdrängung (ab
   der 3. genutzten Sprache, genau der Pfad, der laut Fortsetzung 4 noch nie
   live lief) und `clear()` in `PlaybackService.onDestroy()`, wo
   `analyzer.stop()` nur kooperativ abbricht und die Schleife noch in
   `acceptWaveForm()` stehen kann. Ergebnis wäre ein nativer Absturz ohne
   Java-Stacktrace.
4. **Die Kalibrierung verliert systematisch Samples, ein einzelner Ausreißer
   kippt den Vorschlag**: gesammelt wird über `analyzer.speechRatio`, einen
   `StateFlow` - identische Folgewerte werden verschluckt. Der Rohwert kennt
   nur 9 diskrete Stufen (0/8...8/8); bei stabiler Sprache steht er auf 1.0
   und es kommt KEIN weiteres Sample mehr an, gezählt werden vor allem
   Übergangswerte. `suggestRatios()` nutzt dann `min(speech)`/`max(music)`,
   also genau die Extreme - ein einziges Übergangssample reicht für
   `overlapping=true`. Sehr plausible Erklärung dafür, dass im Live-Test aus
   Fortsetzung 5 nur der Warnpfad und nie der Erfolgspfad zu sehen war.

### P2 - Robustheit und Ressourcen

5. **Blockierende Decoder-Aufrufe sind nicht abbrechbar**: `job.cancel()`
   bzw. `withTimeoutOrNull` beenden nur die Coroutine,
   `MediaExtractor.setDataSource()` läuft bis zum OS-Timeout weiter. Folgen:
   alte und neue Analyse dekodieren kurzzeitig parallel; im
   Erreichbarkeits-Check gibt `withPermit` das Semaphor frei, obwohl der
   Thread noch hängt (faktisch mehr als `CHECK_CONCURRENCY=3` offene
   Verbindungen); und wirft der ALTE Job im Abwind noch eine Exception,
   sperrt er über Befund 2 den bereits laufenden NEUEN Sender - dieselbe
   Klasse wie die dokumentierte `onPlayerError()`-Race, aber bisher nirgends
   erwähnt.
6. **Main-Thread-I/O**: `StationRepository.init()` parst `stations.json`
   synchron in `Application.onCreate()` (mit den real importierten 361
   Sendern spürbar), `NewsBreakSettings.listMp3s()` macht eine
   SAF-ContentResolver-Abfrage aus dem Main-Dispatcher-Ticker heraus
   (ANR-Risiko bei großem/langsamem Ordner).
7. **Kein Wakelock, obwohl deklariert**: `WAKE_LOCK` steht im Manifest, wird
   aber nirgends genutzt, ExoPlayer bekommt kein `setWakeMode()`. Bei
   ausgeschaltetem Display kann die CPU schlafen - im dauerwachen Emulator
   nie beobachtbar gewesen.
8. **Verwaltungs-Activity skaliert nicht mit dem eigenen Import**: jede
   Änderung baut alle Zeilen synchron neu auf, bei 361 Sendern hunderte
   `inflate()` im Main-Thread pro Checkbox-Klick.

### P3 - Zustands- und Konsistenzfehler

9. Eine **Kalibrierungs-Session läuft weiter, wenn man den Bildschirm nur
   verlässt** (Home/Task-Switch statt "Fertig") - erst `onDestroy()` ruft
   `stopCalibration()`. Auto-Switch bleibt aus, die Sprache bleibt
   erzwungen, ohne jeden Hinweis auf der Startseite.
10. **Sprachen sind nur anlegbar/löschbar, nicht editierbar**: erneutes
    Anlegen desselben Codes (die einzige Möglichkeit, die Modell-URL zu
    ändern) überschreibt stillschweigend die kalibrierten Schwellen mit den
    Defaults. Zusätzlich cached `VoskModelManager.state()` den StateFlow pro
    Code inkl. des aus der ALTEN URL abgeleiteten Pfads.
11. **Kein Cache-Invalidieren bei Konfigurationsänderung**: Modell gelöscht/
    neu heruntergeladen lässt das alte `Model` im `VoskModelCache` des
    laufenden Service (das Docker-Vorbild leert den Cache genau dafür beim
    Reload); ein einmal gecachter Fehlschlag wird nie erneut versucht.
12. **`resolveLanguage()` fällt hart auf "de" zurück** - wird "de" gelöscht,
    steht für jede nicht explizit gesetzte Kategorie dauerhaft "kein
    Modell", obwohl Sprachen konfiguriert sind.
13. **`StationRepository.readFromDisk()` überschreibt eine kaputte Datei
    endgültig**: Fallback auf den 3-Sender-Startbestand, der nächste
    Schreibvorgang macht den Verlust permanent. Kein Backup, keine
    Unterscheidung "Datei kaputt" vs. "Datei fehlt".
14. **`UpdateManager.downloadUpdate()` prüft keinen Response-Code** (eine
    404-HTML-Seite landet als `radiozapper.apk` im Cache);
    **`VoskModelManager.unzip()` hat keinen Zip-Slip-Schutz** bei frei
    eintragbarer Download-URL.
15. **`StationReachabilityChecker.checkCategory()` ohne Reentrancy-Schutz**
    (zwei parallele Läufe teilen sich `_unreachableIds`);
    `StationImporter._state` bleibt als Singleton auf `Done` stehen und
    zeigt beim nächsten Öffnen ein altes Ergebnis.
16. **Toter Code + fehlende Grenze**: `FingerprintDb.clearAll()` wird
    nirgends aufgerufen - es gibt keine Möglichkeit, die DB zu leeren,
    während `matchOrLearn()` jeden ungematchten 2s-Sprachclip mit hunderten
    Hash-Zeilen lernt (unbegrenztes Wachstum ohne Pruning; im Docker-Projekt
    als offener Punkt dokumentiert, hier gar nicht).
17. **Kein HLS/DASH**: nur `media3-exoplayer`/`media3-common`, kein
    `media3-exoplayer-hls`/`-dash`. `.m3u8`-Sender aus der Kodinerds-Liste
    können prinzipiell nicht laufen und erscheinen als "⚠ Antwortet nicht"
    bzw. "nicht erreichbar", ohne erkennbare Ursache (der Analysepfad kann
    es ebenso wenig, `MediaExtractor` parst keine m3u8).

### P4 - Doku vs. tatsächlicher Stand

18. README "Bekannte Grenzen": "Vosk-`Model` wird bei jedem Play-/
    Auto-Switch-Klick neu geladen ... ca. 1-2 Sekunden" - seit Phase 7
    (`VoskModelCache`) überholt.
19. README-Bullet "Geglätteter Status" nennt `RATIO_TO_CONFIRM_*` weiter als
    Konstanten in `StreamAnalyzer.kt`; seit Phase 7 sind es Pro-Sprache-
    Werte aus `LanguageConfig`. Der spätere Phase-7-Abschnitt widerspricht
    dem direkt.
20. README-Kopf verweist für den Verlauf auf `../SESSION.md`, obwohl es seit
    2026-08-07 diese Datei hier gibt.
21. **`android-app/CLAUDE.md` beschreibt architektonisch nur den Stand bis
    Phase 2**: Vorwärmung, M3U-Import/Reachability-Check, Fingerprinting,
    News-Break, Mehrsprachigkeit inkl. `VoskModelCache` und der
    Kalibrierungs-Wizard fehlen komplett, die dort genannten Hysterese-
    Konstanten sind ebenfalls überholt. Größter Doku-Rückstand.
22. Nicht dokumentierte Grenzen: unbegrenzt wachsende Fingerprint-DB
    (Befund 16), fehlendes HLS/DASH (Befund 17).

### Geprüft und in Ordnung

Watchdog-Eskalation inkl. Doppelsperr-Priorisierung; Übernahme des
vorgewärmten Players inkl. `armBufferingWatchdog()`-Randfall; News-Break-
Slot-Logik und `pickRandom()` semantisch identisch zu `news_break.py`
(inkl. ±Fenster um :00/:30); M3U-Parsing 1:1 wie
`station_import.parse_m3u`; atomarer Schreibvorgang und ID-Stabilität im
Repository; FFT/2D-Peak-Erkennung und das (clip_id, delta)-Voting
entsprechen `fingerprint.py`; alle Format-Strings passen zu ihren
Argumenten; außer `clearAll()` kein toter öffentlicher Code.

### Vereinbarte Reihenfolge

Nutzerentscheidung nach dem Bericht: **2 → 1 → 4 → 3**, danach die
Doku-Gruppe P4 in einem Rutsch, dann P2/P3 nach Bedarf. Umsetzung im
nächsten Eintrag.

## 2026-08-08 (Fortsetzung 7) — Umsetzung der Review-Befunde aus Phase 8

Auslöser: Freigabe des Berichts aus dem vorigen Eintrag mit der dort
vorgeschlagenen Reihenfolge (**2 → 1 → 4 → 3**, danach P4-Doku, dann P2/P3
nach Bedarf). Umgesetzt wurden alle vier P1-Befunde, die komplette
P4-Doku-Gruppe und die P2/P3-Punkte, die klein und eindeutig richtig waren -
was bewusst offen blieb, steht unten.

### P1: Analyse-Fehler sind keine Sender-Fehler mehr (Befund 2)

`StreamAnalyzer` hat jetzt ein eigenes `analyzerError: StateFlow<String?>`
(Klartext-Ursache). `PlaybackStatus.ERROR` löst in
`handleStatusForAutoSwitch()` NICHTS mehr aus - die Tot-Sperre gehört
ausschließlich dem ExoPlayer (Fehler-Callback/Buffering-Timeout).
Stattdessen `handleAnalyzerError()`: bis zu `ANALYZER_MAX_RETRIES=3`
Neustarts der Analyse im Abstand von `ANALYZER_RETRY_SECONDS=15` (ein
abgerissener Analyse-Stream fängt sich damit von selbst wieder), danach
läuft der Sender bewusst ohne Erkennung weiter und die Startseite zeigt
"⚠ Analyse gestoppt: … (Wiedergabe läuft weiter)". Zähler wird in `play()`
pro Sender zurückgesetzt.

Zusätzlich meldet der Analyzer jetzt auch ein reguläres Stream-Ende als
Fehler: vorher lief die Analyse nach einem Verbindungsabbruch
stillschweigend nie wieder an (die Schleife endete einfach), jetzt greift
derselbe begrenzte Neustart.

### P1: Fingerprint-Puffer und Boxing im Audio-Pfad (Befund 1)

`fingerprintBuffer` ist ein `ShortArray` fester Größe
(`CHUNK_SAMPLES * FINGERPRINT_TRIGGER_CHUNKS`, also genau die 2s, die der
Check braucht) und wird nach dem einmaligen Check pro Streak NICHT mehr
weitergefüllt. Gleiche Gelegenheit, gleiche Ursache: der Rest-Puffer
zwischen zwei Häppchen war eine `ArrayDeque<Short>` - beides zusammen
boxte dauerhaft ~16.000 `Short`-Objekte pro Sekunde. Jetzt `ShortArray` +
`copyOfRange`, unverändertes Verhalten, ohne Dauer-Allokation.

### P1: Kalibrierung sammelt wieder vollständig (Befund 4)

Neuer `speechRatioSamples: SharedFlow<Double>` (ein Ereignis pro
0.5s-Häppchen) neben dem bestehenden `speechRatio`-StateFlow: die UI
(Bullshitometer) nutzt weiter den StateFlow, die Sample-Sammlung den neuen
Flow. `suggestRatios()` arbeitet außerdem mit dem 90.-/10.-Perzentil statt
`max()`/`min()` und verlangt `MIN_SAMPLES_PER_LEVEL=20` Samples pro Seite -
vorher genügte ein einziger Übergangswert, um jeden Vorschlag als
"überlappend" zu verwerfen.

### P1: `VoskModelCache` schließt keine benutzten Modelle mehr (Befund 3)

`acquire()`/`release()` mit Belegzähler statt `get()`: `StreamAnalyzer`
hält das Modell für die Dauer seines Laufs und gibt es im `finally` NACH
`recognizer.close()` frei. Verdrängt/geschlossen wird nur, was niemand
benutzt; noch belegte Einträge werden vorgemerkt (`pendingClose`) und beim
`release()` geschlossen - das gilt auch für `clear()` aus
`PlaybackService.onDestroy()`, wo ein Analyse-Lauf noch auslaufen kann.
Cache-Schlüssel ist jetzt Sprachcode UND Modellpfad, und gecachte
Fehlschläge laufen nach `FAILURE_RETRY_MS=60_000` ab (vorher blieb eine
Sprache für die gesamte Service-Lebensdauer kaputt, auch nach erneutem
Download - Befund 11).

### P2/P3 mit erledigt

- **Befund 5 (Teil)**: `StreamAnalyzer` hat eine laufende Nummer
  (`generation`); ein abgelöster Lauf kann keine Status-/Fehler-/
  Fingerprint-Werte mehr veröffentlichen. Die blockierenden Aufrufe selbst
  bleiben unabbrechbar (siehe "bewusst NICHT").
- **Befund 6 (Teil)**: `NewsBreakSettings.listMp3s()` läuft über
  `Dispatchers.IO` statt im Main-Dispatcher-Ticker.
- **Befund 7**: `setWakeMode(C.WAKE_MODE_NETWORK)` für beide ExoPlayer -
  nutzt die längst deklarierte, bis dahin ungenutzte `WAKE_LOCK`-Berechtigung.
- **Befund 9**: `calibrationLanguage` ist ein StateFlow, die Startseite
  zeigt "🎚 Kalibrierung für „…" läuft – automatisches Zappen ist solange
  aus."
- **Befund 10**: erneutes Anlegen eines vorhandenen Sprachcodes (die einzige
  Möglichkeit, die Modell-URL zu ändern) behält die kalibrierten Schwellen;
  `VoskModelManager`-States sind nach Code+URL geschlüsselt.
- **Befund 12**: `resolveLanguage()` fällt auf die erste konfigurierte
  Sprache zurück, wenn "de" gelöscht wurde.
- **Befund 13**: eine unlesbare `stations.json` wird als
  `stations.json.corrupt` gesichert, bevor der Startbestand sie überschreibt.
- **Befund 14**: Response-Code-Prüfung beim APK-Download, Zip-Slip-Schutz
  beim Modell-Entpacken.
- **Befund 15**: Reentrancy-Schutz im Erreichbarkeits-Check.
- **Befund 16**: `FingerprintDb` begrenzt sich selbst (`MAX_CLIPS=500`,
  Verdrängung der nach `last_seen` ältesten in Batches) und `clearAll()` ist
  kein toter Code mehr - Knopf "🗑 Fingerprint-DB leeren" auf der Startseite
  (mit Rückfrage).
- **Neu beim Aufräumen des Testaufbaus gefunden**: zwei Sprachen mit
  derselben Modell-URL teilen sich den Ordner - das Löschen der einen nahm
  der anderen das Modell weg. `SttSettingsActivity` löscht die Dateien jetzt
  nur, wenn keine andere konfigurierte Sprache dieselbe URL nutzt.

### Verifiziert (Emulator, API 34 x86_64)

- `./gradlew clean assembleDebug` sauber, **keine** Compiler-Warnings.
- **Befund 2, der eigentliche Regressionstest**: deutsches Modell gezielt
  zerstört (`am/final.mdl` auf 7 Byte gekürzt, Datei existiert also weiter,
  `Model()` scheitert), Deutschlandfunk abgespielt. Logcat zeigt exakt
  "Neuversuch 1/3", "2/3", "3/3" im 15s-Takt, danach "Analyse für
  'Deutschlandfunk' bleibt aus (…) - Wiedergabe läuft weiter". **Null**
  Treffer für "antwortet nicht"/"aus der Rotation"/"schalte weiter" im
  gesamten Lauf (vorher hätte hier die Kaskade durch alle Sender begonnen),
  UI-Dump zeigt den Hinweistext, Wiedergabe lief durchgehend weiter.
- **Befund 4**: Kalibrierung für "de" gestartet, "🗣 Das ist Sprache"
  markiert - Zähler stieg auf 59 Samples nach 30s und 108 nach 50s (exakt
  2/s, ein Sample pro Häppchen), und zwar bei konstantem Rohwert 0%. Genau
  dieser Fall (Wert ändert sich nicht) hätte vorher nach EINEM Sample
  aufgehört zu zählen.
- **Befund 3, der bis dahin nie live gelaufene Pfad**: dritte Sprache "de2"
  angelegt (dieselbe Modell-URL wie "de", dadurch ohne zweiten 45MB-Download
  ein drittes gleichzeitig geladenes `Model`), über den Wizard nacheinander
  "en" und "de2" erzwungen - Logcat zeigt "Vosk-Modell fuer Sprache 'de2'
  geladen" und danach "… aus dem Cache verdraengt (LRU, max 2 gleichzeitig)",
  kein Absturz, Wiedergabe/Auto-Switch liefen normal weiter. Crash-Buffer
  (`adb logcat -b crash`) über die gesamte Testreihe leer.
- **Befund 16**: Knopf leerte eine real gewachsene DB mit **321** gelernten
  Clips ("🗑 Fingerprint-DB geleert: 321 Clip(s) gelöscht") - schöner Beleg
  dafür, dass das unbegrenzte Wachstum kein theoretisches Problem war.
- **Nebenbei bestätigt**: der neue Zip-Slip-Schutz bricht keinen normalen
  Modell-Download (deutsches Modell nach dem Test regulär über die App neu
  geladen, "Modell bereit."), und das Löschen einer Sprache mit geteilter
  Modell-URL lässt die andere intakt (Dateisystem nach dem Löschen von "de2"
  geprüft).
- Emulator danach wieder im Ausgangszustand (dieselben Sender, "de"/"en"
  bereit, "de2" entfernt).

### Bewusst NICHT gemacht

- **Befund 17 (kein HLS/DASH)**: nur dokumentiert. Das Nachziehen von
  `media3-exoplayer-hls`/`-dash` ist eine Funktionserweiterung (mehr
  spielbare Sender), keine Review-Korrektur - Entscheidung dafür gehört in
  eine eigene Runde, zumal der Analysepfad HLS weiterhin nicht lesen könnte
  (`MediaExtractor` parst keine m3u8) und solche Sender dann dauerhaft ohne
  Erkennung liefen.
- **Befund 8 (Verwaltungs-Activity mit hunderten Sendern)**: nur
  dokumentiert. Ein RecyclerView-Umbau samt Suche/Filter ist Feature-Arbeit.
- **Befund 5 (Rest)**: blockierende MediaExtractor-/MediaCodec-Aufrufe
  bleiben unabbrechbar - ein sauberer Fix bräuchte einen eigenen,
  interruptierbaren Thread pro Lauf. Entschärft ist nur die Folge
  (Nachzügler können nichts mehr veröffentlichen), nicht die Ursache.
- **Befund 6 (Rest)**: `StationRepository.init()` liest `stations.json`
  weiterhin synchron in `Application.onCreate()` - asynchron zu machen
  würde die dort bewusst hergestellte Invariante "Repository ist fertig,
  bevor irgendeine Komponente läuft" aufweichen; das ist die teurere
  Änderung von beiden.
- Kein Test des Wake-Mode bei ausgeschaltetem Display (Befund 7) - im
  headless-Emulator nicht sinnvoll nachstellbar, bleibt auf einem echten
  Gerät zu bestätigen.
- Kein Test des Erfolgspfads der Kalibrierung mit zwei echt
  unterschiedlichen Quellen (offen seit Fortsetzung 5) - die Sample-Sammlung
  ist jetzt verifiziert, ein sauberer `overlapping=false`-Vorschlag samt
  "Übernehmen" weiterhin nicht.

## 2026-08-08 (Fortsetzung 8) — Status "fertig" in der Doku nachgezogen

Auslöser: mit Phase 8 (siehe die beiden vorigen Einträge) ist der komplette
Fahrplan `RadioZapper_Android_Fahrplan.md` abgearbeitet - die Doku führte die
App aber weiter als "Aktiver Prototyp im Bau, kein fertiges Produkt".

- `README.md`: Warnbanner ersetzt durch einen Fertig-Hinweis (alle acht
  Phasen umgesetzt und live getestet, keine geplanten Ausbaustufen offen).
  Bewusst MIT dem Zusatz, dass das an den dokumentierten Grenzen nichts
  ändert (doppelter Netzwerkverbrauch, kein HLS/DASH, keine Play-Store-
  Reife) - "fertig laut Fahrplan" ist nicht "kann alles". Titel jetzt
  "RadioZapper (Android)" statt "RadioZapper MVP (Android)", und der
  Einleitungsabsatz zählt den heutigen Stand auf statt des Zwischenstands
  von Phase 3.
- `CLAUDE.md`: dieselbe Statuszeile ("Fertig im Sinne des Fahrplans …
  weiterhin Eigenbedarfs-Software mit dokumentierten Grenzen").
- `../README.md` (Docker-Projekt, zugleich die GitHub-Startseite): neuer
  kurzer Abschnitt zur App in BEIDEN Sprachfassungen - Details siehe
  `../SESSION.md`, Eintrag vom selben Tag.

Reine Doku-Änderung, kein Code angefasst, deshalb kein neuer Build und
keine neue `version.json` (die installierte APK bleibt der Stand von
15:57).

## 2026-08-08 (Fortsetzung 9) — Umbenennung RadioZapper → KeinSabbelRadio

Auslöser: Nutzerwunsch, das Gesamtprojekt umzubenennen (siehe `../SESSION.md`,
Eintrag vom selben Tag, für die Docker-Seite und die Gesamt-Abwägung).

- `strings.xml`/`app_name`: „RadioZapper MVP“ → „KeinSabbelRadio MVP“.
- `RadioZapperApplication.kt` → `KeinSabbelRadioApplication.kt` (Klasse +
  Datei), `AndroidManifest.xml`-Referenz mitgezogen.
- `themes.xml`: `Theme.RadioZapperMvp` → `Theme.KeinSabbelRadioMvp`
  (5 Referenzstellen im Manifest).
- `settings.gradle.kts`: `rootProject.name` → `"KeinSabbelRadioMvp"`.
- `RadioZapper_Android_Fahrplan.md` → `KeinSabbelRadio_Android_Fahrplan.md`
  (git mv), alle Verweise darauf in `CLAUDE.md`/Kommentaren nachgezogen.
- `UpdateManager.kt` + `update_server.py` (`ALLOWED_PATHS`) + `.gitignore`:
  Dateiname `radiozapper.apk` → `keinsabbelradio.apk`.
- `CLAUDE.md`/`README.md`: durchgängiges Ersetzen des Produktnamens in
  Prosa und Code-Beispielen.
- **Bewusst NICHT angefasst**: `applicationId`/`namespace`
  (`com.radiozapper.mvp`) im ganzen Java-Package-Baum — Abwägung und
  Begründung (In-Place-Update via `UpdateManager` würde sonst brechen,
  bestehende Installation bliebe als zweites Icon liegen) steht in
  `../SESSION.md`. `SESSION.md` (dieses Dokument) bewusst NICHT
  rückwirkend durchsucht — nur die Titelzeile angepasst, ältere Einträge
  bleiben wie sie waren (append-only-Konvention).

Da Klassen-/Theme-/Ressourcennamen sich geändert haben (nicht nur Doku),
war ein echter Rebuild PFLICHT, nicht optional:

```bash
./gradlew assembleDebug   # BUILD SUCCESSFUL, 9s
cp app/build/outputs/apk/debug/app-debug.apk keinsabbelradio.apk
echo "{\"buildTime\": \"2026-08-08 17:19\"}" > version.json
```

Zusätzlich (außerhalb dieses Gradle-Projekts, Host-Infrastruktur): der
systemd-User-Service zeigte schon VOR diesem Rename auf einen toten Pfad
(`/opt/docker/radiozapper/...` — das Repo-Verzeichnis war bereits manuell
umbenannt, der laufende Prozess hielt nur noch ein offenes Datei-Handle).
Unit-Datei umbenannt auf `keinsabbelradio-android-update.service`,
`ExecStart`-Pfad und `Description=` korrigiert, `daemon-reload` +
Neustart durchgeführt.

### Verifiziert

- `./gradlew assembleDebug` erfolgreich, keine Kompilierfehler durch die
  Umbenennung (Package-Pfad ja unverändert, nur Klassen-/Ressourcennamen).
- `applicationId`/`namespace` sowie alle `package`/`import`-Zeilen im
  Java-Baum stichprobenartig gegengeprüft: weiterhin durchgängig
  `com.radiozapper.mvp`.
- Update-Server nach dem systemd-Fix live getestet:
  `curl http://localhost:8098/version.json` → `200`, Inhalt
  `{"buildTime": "2026-08-08 17:19"}`; `curl .../keinsabbelradio.apk` →
  `200`, Größe passend zur frisch gebauten APK (~46 MB); `curl
  .../radiozapper.apk` (alter Name) → `404` wie erwartet, da nicht mehr
  in `ALLOWED_PATHS`.

### Bewusst NICHT gemacht

Kein `adb install`/Emulator-Test dieser spezifischen APK — reine
Umbenennung ohne Verhaltensänderung, das Laufzeitverhalten wurde in
früheren Einträgen bereits ausführlich verifiziert. Kein neues
App-Icon/Logo (Banner-Bild `pics/keinsabbelradio.webp` zeigt weiterhin
den alten „RADIOZAPPER“-Schriftzug) — kein Bildgenerierungs-Tool zur
Hand, offener Folgepunkt.

## 2026-08-08 (Fortsetzung 10) — Neues Banner-Bild übernommen

Auslöser: der offene Folgepunkt aus dem vorigen Eintrag — Nutzer hat ein
neues Motiv besorgt (Details/Konvertierung siehe `../SESSION.md`, Eintrag
vom selben Tag). Neue `drawable-nodpi/banner.webp` (1536×1024, identisch
zur Web-Variante `pics/keinsabbelradio.webp`) übernommen, `./gradlew
assembleDebug` neu gebaut (BUILD SUCCESSFUL, 2s), APK + `version.json`
aktualisiert (`buildTime: 2026-08-08 18:02`). Reine Asset-Änderung, sonst
nichts angefasst.

### Verifiziert

Update-Server liefert nach dem Rebuild die neue `version.json` (`curl
http://localhost:8098/version.json` → `200`, `buildTime` passend).

## 2026-08-08 (Fortsetzung 11) — Update-Mechanismus auf blarks.de umgezogen, alter Tailscale-Server entfernt

Auslöser + vollständige Umsetzung/Verifikation: siehe `../SESSION.md`,
Eintrag vom selben Tag ("Android-Update-Server von Tailscale auf
blarks.de umgezogen") - dort steht die App-uebergreifende Abwägung,
hier nur die App-spezifische Kurzfassung.

`UpdateManager.kt` lädt `version.json` jetzt von
`https://blarks.de/update_keinsabbelradio` (neuer
`DEFAULT_UPDATE_BASE_URL`), erwartet darin ein zusätzliches Feld
`apkFile` (der Server benennt jede APK ab jetzt zeitgestempelt statt
eine feste Datei zu überschreiben) und baut die Download-URL daraus statt
aus einem im Code fest verdrahteten Namen. `update_server.py` ist aus dem
Repo entfernt - ausgeliefert wird jetzt vom ganz normalen Apache-vhost
von `blarks.de`, kein eigener Server-Prozess mehr für dieses Projekt
nötig.

### Verifiziert

Kompletter Ablauf live im Emulator (Screenshots bei jedem Schritt, nicht
nur Logcat) - Details in `../SESSION.md`: Check gegen echten Serverstand
→ "Kein Update verfügbar", Check gegen kurzzeitig gefälschten
2099er-Stand → "Update verfügbar" → Download der zeitgestempelten Datei
→ "Update geladen" → nativer Installer-Dialog erkennt es korrekt als
Update von "KeinSabbelRadio MVP". Bestätigt: das neue Pflichtfeld
`apkFile` bricht den bestehenden UpToDate-Pfad nicht (kein Error-State
bei fehlendem/vorhandenem Feld).

## 2026-08-08 (Fortsetzung 12) — Bugfix: Content-Type-Prüfung in downloadUpdate()

Auslöser + vollständige Diagnose: siehe `../SESSION.md`, Eintrag vom
selben Tag ("Bugfix: 'Problem mit der App-Datei' auf echtem Handy") - der
alte, vor der `apkFile`-Umstellung fest verdrahtete APK-Pfad liefert auf
`blarks.de`s Catch-All-Route `HTTP 200` mit HTML statt `404`, wodurch die
bestehende Statuscode-Prüfung in `downloadUpdate()` (Review-Befund 14)
eine bereits installierte ältere App-Version nicht vor dem Herunterladen
einer HTML-Seite als vermeintliche APK schützte.

`downloadUpdate()` prüft jetzt zusätzlich `connection.contentType` (muss
mit `application/vnd.android.package-archive` beginnen) - bei Abweichung
klarer Fehler statt eines Downloads, der erst beim System-Installer
kommentarlos scheitert.

### Verifiziert

Frisch installierter Build im Emulator (`adb install -r` + `am
force-stop` gegen Verwechslung mit altem Prozess-Zustand) meldet gegen
den echten aktuellen Serverstand korrekt "Kein Update verfügbar
(aktuell)." - die neue Prüfung blockiert den normalen Erfolgspfad nicht.

## 2026-08-08 (Fortsetzung 13) — Nachtrag: Installationsfehler war ein Signatur-Konflikt, kein Code-Bug

Vollständige Diagnose in `../SESSION.md` (Eintrag vom selben Tag,
"Nachtrag zum Bugfix: tatsächliche Ursache war ein Signatur-Konflikt").
Kurzfassung: nach dem Content-Type-Fix kam die APK korrekt an, aber der
Installer verweigerte mit derselben unspezifischen Meldung wie zuvor -
Ursache war eine bereits auf dem Gerät vorhandene, anders signierte
Alt-Installation von `com.radiozapper.mvp`, kein Fehler im
Update-Mechanismus selbst. Deinstallieren + Neuinstallieren hat es
behoben (Nutzer-bestätigt). `README.md` bekam dafür einen
Troubleshooting-Absatz.

## 2026-08-09 — Projekt-Umbenennung KeinSabbelRadio → RadioSabbelNich

Teil des repo-weiten Renames, volle Begründung in `../SESSION.md`
(Eintrag vom selben Tag). Für diese App konkret: `KeinSabbelRadioApplication.kt`
→ `RadioSabbelNichApplication.kt` (nur Klasse umbenannt, Package
`com.radiozapper.mvp` bewusst unverändert — wie schon beim vorigen Rename,
siehe Eintrag "Nachtrag: Installationsfehler..." oben, wo genau dieser
Package-Name schon als Altlast auftauchte). `Theme.KeinSabbelRadioMvp` →
`Theme.RadioSabbelNichMvp`, `strings.xml`-`app_name`, `USER_AGENT` in
`StationImporter.kt`, `DEFAULT_UPDATE_BASE_URL` in `UpdateManager.kt`
(`.../update_keinsabbelradio` → `.../update_radiosabbelnich`) sowie der
lokale APK-Cache-Dateiname dort (`keinsabbelradio.apk` →
`radiosabbelnich.apk`), `.gitignore`, `settings.gradle.kts`-Projektname,
`KeinSabbelRadio_Android_Fahrplan.md` → `RadioSabbelNich_Android_Fahrplan.md`,
`README.md`, `CLAUDE.md`. Banner-Bild (`res/drawable-nodpi/banner.webp`)
mit dem neuen, vom Nutzer bereitgestellten Motiv ersetzt (Dateiname
unverändert, da über `@drawable/banner` referenziert) — Launcher-Icon
(abstraktes Vektor-Icon ohne Bezug zum alten Namen) bewusst unangetastet.

Bewusst NICHT gemacht: Android-Package `com.radiozapper.mvp` nicht
umbenannt (Nutzer-Entscheidung, siehe `../SESSION.md`-Eintrag — hätte
alle 24 `.kt`-Dateien plus Verzeichnisbaum betroffen und würde die
`applicationId` ändern, wodurch Android eine bestehende Installation
nicht mehr als Update erkennt, sondern als neue App behandelt). Kein
echter Gradle-Build und kein APK-Upload nach `blarks.de/update_radiosabbelnich`
in diesem Durchgang — braucht ein separates OK, da Upload auf einen
externen Server. Die alte lokale Kompatibilitätskopie
`keinsabbelradio.apk` (gitignored, 46 MB) wurde gelöscht statt liegen
gelassen, weil sie nach der `.gitignore`-Umstellung auf
`radiosabbelnich*.apk` nicht mehr erfasst war und sonst bei `git add -A`
versehentlich mitcommittet worden wäre — reiner Build-Rest, entsteht beim
nächsten echten Build ohnehin neu. `version.json` (ebenfalls gitignored)
bleibt bis dahin mit altem Inhalt liegen.

### Verifiziert

`grep` über `android-app/` (alle .kt/.xml/.kts/.md-Dateien außer
`SESSION.md`-Historie, außerhalb generierter `app/build/`-Artefakte):
keine Treffer mehr für `KeinSabbelRadio`/`keinsabbelradio` mehr; einzige
verbleibenden `radiozapper`-Treffer sind die bewusst unangetastete
Package-Deklaration/-Imports (`com.radiozapper.mvp`, 24 Dateien) und ein
`adb`-Befehl in `README.md`, der exakt diesen Package-Namen referenziert.

## 2026-08-09 (Fortsetzung) — Serverseitiger Update-Pfad update_radiosabbelnich angelegt

Volle Begründung in `../SESSION.md` (Eintrag "Commit gepusht + neuer
Android-Update-Pfad auf blarks.de"), hier nur die App-relevante
Kurzfassung: `/srv/www/blarks.de/update_radiosabbelnich/` existiert jetzt
serverseitig passend zum bereits umgestellten
`DEFAULT_UPDATE_BASE_URL` in `UpdateManager.kt`, aber noch leer — der
alte Pfad `update_keinsabbelradio/` bleibt auf Nutzerwunsch weiter
bestehen, damit schon installierte Alt-Builds (die den alten Pfad fest
einkompiliert haben) weiterhin Updates finden, bis sie über eine künftige
Build auf den neuen Pfad wechseln. Kein Build in diesem Schritt — der
neue Pfad wird erst beim nächsten tatsächlichen `./gradlew
assembleDebug` + Upload-Runbook (siehe `CLAUDE.md`) befüllt.

## 2026-08-09 (Fortsetzung 2) — Brücken-Build durchgeführt, beide Update-Pfade befüllt

Volle Begründung/Verifikation in `../SESSION.md` (Eintrag
"Android-Brücken-Build + Landingpage nachgezogen"), hier die
App-relevante Kurzfassung: `./gradlew assembleDebug` erfolgreich
(`versionName=0.1.0`, App-Label per `aapt dump badging` bestätigt als
"RadioSabbelNich MVP"), dieselbe zeitgestempelte APK +
`version.json` sowohl nach `update_radiosabbelnich/` als auch nach
`update_keinsabbelradio/` hochgeladen (Brücken-Build für bereits
installierte Alt-Versionen, siehe voriger Eintrag). Smoke-Test auf dem
lokalen Emulator (`test_device`): Install + Start ohne Absturz, `pidof`
bestätigt laufenden Prozess. Kein tiefergehender Funktionstest, da reiner
Namens-Rebrand ohne Logikänderung.

## 2026-08-12 (Fortsetzung 2) — Update-Server-Pfad auf blarks.de/radio/update umgestellt

**Auslöser**: Nutzer hat einen neuen Unterordner `blarks.de/radio/update`
angelegt, der bereits denselben Inhalt wie der alte
`blarks.de/update_radiosabbelnich` spiegelt (kein neues Server-Setup,
reiner Zielpfad-Wechsel für den App-seitigen Update-Check).

**Umsetzung**:
- `update/UpdateManager.kt`: `DEFAULT_UPDATE_BASE_URL` von
  `https://blarks.de/update_radiosabbelnich` auf
  `https://blarks.de/radio/update` geändert (Zeile 23), Begründungskommentar
  darüber entsprechend ergänzt. Einzige tatsächlich funktionale Fundstelle
  im gesamten Projekt — `getBaseUrl()`/`setBaseUrl()` bleiben unverändert,
  der neue Wert ist nur der Fallback für Installationen ohne eigenen
  gespeicherten Wert im "Update-Server:"-Textfeld.
- `pics/android-apk-qr.svg` (Haupt-README-QR-Code) neu generiert, jetzt
  kodiert auf `https://blarks.de/radio/update/radiosabbelnich-latest.apk`
  statt der alten `update_radiosabbelnich/...`-URL — gleiches Verfahren
  wie beim ursprünglichen Erzeugen (vendorte `web/qrcode.js`,
  `createSvgTag({cellSize: 5, margin: 4})`, siehe Eintrag
  "QR-Code für Android-APK-Download" weiter oben). Kleinere Pixelgröße
  als vorher (173px statt 193px), weil die neue URL schlicht kürzer ist
  (57 statt 67 Zeichen) und dadurch eine kleinere QR-Version reicht —
  kein Fehler.
- Alle textuellen Pfad-Nennungen in `CLAUDE.md` (hier UND im
  Docker-Projekt-Root-`CLAUDE.md`) sowie `README.md` nachgezogen: die
  `scp`-Zielpfade im Bauen-und-Verteilen-Runbook (zwei Codeblöcke, einer
  im "Bauen und Testen"-Abschnitt, einer im "Update-Mechanismus"-Abschnitt
  — beide enthielten dieselben drei Befehle redundant), die
  Default-Server-Beschreibung im Feature-Überblick sowie im
  "Update-Mechanismus"-Abschnitt selbst. `SESSION.md` (beide, dieser
  Eintrag ausgenommen) bewusst NICHT rückwirkend geändert — Konvention
  laut `CLAUDE.md`, ältere Einträge bleiben als historisches Protokoll
  stehen.
- Neuer Build zur Verifikation UND weil ein Build ohnehin fällig war,
  um den neuen Pfad serverseitig mit echten Daten zu befüllen (der
  Ordner war zwar schon gespiegelt, aber ein frischer Upload bestätigt
  den kompletten Pfad statt sich nur auf den vom Nutzer kopierten
  Altbestand zu verlassen): `./gradlew assembleDebug` erfolgreich, lokal
  nach `radiosabbelnich.apk` kopiert, zeitgestempelt
  (`radiosabbelnich-20260812-173242.apk`) + `version.json`
  (`buildTime: "2026-08-12 17:32"`) + `radiosabbelnich-latest.apk`-Alias
  nach `strato:/srv/www/blarks.de/radio/update/` hochgeladen (dritter
  `scp`-Schritt wie gehabt).

### Bewusst NICHT gemacht

- Kein Live-Test von `checkForUpdate()`/`downloadUpdate()` im Emulator
  (anders als beim ursprünglichen Umzug auf `blarks.de` am 2026-08-08) —
  der lokal gestartete `test_device`-Emulatorprozess lief zwar noch, gab
  aber über `adb devices` kein Gerät mehr her (vermutlich verwaist aus
  einer früheren Session), erneutes Hochfahren wäre für eine reine
  Pfadänderung ohne Logikwechsel unverhältnismäßig gewesen.
  Stattdessen serverseitig direkt per `curl -I` gegen die neuen
  Endpunkte geprüft (siehe Verifiziert unten) — deckt exakt das ab, was
  `UpdateManager.kt` bei `fetchRemoteVersion()`/`downloadUpdate()`
  tatsächlich auswertet (Statuscode, `Content-Type`).
- Alter Pfad `update_radiosabbelnich/` NICHT gelöscht — Nutzer sprach nur
  vom Umstellen des App-seitigen Ziels, nicht vom Aufräumen des alten
  Verzeichnisses; das bleibt eine bewusste, separate Entscheidung.
- Bereits gespeicherte "Update-Server:"-Werte auf Geräten, die das
  Textfeld schon einmal manuell befüllt haben, wechseln NICHT automatisch
  mit — nur der Code-Default für neue/unveränderte Installationen ändert
  sich. Betrifft laut Nutzer aktuell keine bekannten Geräte außer dem
  Test-Emulator.

### Verifiziert

- `./gradlew assembleDebug`: `BUILD SUCCESSFUL`.
- `curl -sI https://blarks.de/radio/update/version.json`: `HTTP/2 200`,
  `content-type: application/json`.
- `curl -sI https://blarks.de/radio/update/radiosabbelnich-latest.apk`:
  `HTTP/2 200`, `content-type: application/vnd.android.package-archive`
  (exakt der Content-Type, den `downloadUpdate()` zwingend prüft).
- `ssh strato ls /srv/www/blarks.de/radio/update/`: enthält jetzt
  `version.json`, `radiosabbelnich-latest.apk` und zwei zeitgestempelte
  APKs (die vom Nutzer gespiegelte alte + die frisch hochgeladene neue).
- QR-Code per `cairosvg` (in einer lokalen venv installiert, da
  `zxing-cpp` diesmal nicht verfügbar war) zu PNG gerendert und mit
  OpenCVs `QRCodeDetector` zurückdekodiert: liefert exakt
  `https://blarks.de/radio/update/radiosabbelnich-latest.apk` — kein
  kaputter/unlesbarer Code.
- `grep -rn "update_radiosabbelnich"` über `android-app/` (außer
  `SESSION.md`): nur noch die bewusst historischen Erwähnungen in den
  neu geschriebenen Kommentaren/Absätzen übrig, keine aktive
  Konfiguration mehr.

## 2026-08-12 (Fortsetzung 3) — UI-Basissprache auf Englisch umgestellt, Deutsch via values-de/

**Auslöser**: repo-weite Umstellung der Mehrsprachigkeit (siehe
`../SESSION.md`, Eintrag "Basissprache Web-Interface auf Englisch
umgestellt" vom selben Tag, dort die volle Begründung/den Plan) —
Englisch soll überall Basissprache werden, weitere Sprachen sollen
leicht nachrüstbar sein. Für Android war das vorab schon fast erledigt:
`res/values/strings.xml` existierte, wurde aber wie eine einsprachige
(deutsche) Datei benutzt statt als der sprachneutrale Android-Default.

### Umsetzung

- `res/values/strings.xml` (deutsch, 112 Keys) per `git mv` nach
  `res/values-de/strings.xml` verschoben — Historie bleibt erhalten,
  Inhalt unverändert.
- Neue `res/values/strings.xml` mit englischen Übersetzungen aller 112
  Keys angelegt (Format-Platzhalter `%1$s`/`%1$d`/`%1$.2f`/… 1:1 aus dem
  Original übernommen). Damit ist `values/` jetzt der tatsächliche
  Android-Sprachneutral-Default (Fallback für jede nicht explizit
  unterstützte Geräte-Locale), `values-de/` die Override-Schicht für
  deutschsprachige Geräte — der native Android-Ressourcenmechanismus,
  bisher nur nicht so genutzt.
- Bewusst KEIN eigener Lademechanismus (kein `.lng`-Äquivalent wie im
  Docker-Projekt) — Android löst "Basissprache + leicht nachrüstbare
  weitere Sprachen" bereits vollständig über `values-<lang>/`-Ordner,
  ein Custom-Mechanismus wäre unidiomatische Doppelung gewesen und
  hätte Android Studios Translation Editor nicht nutzen können.
- `CLAUDE.md`: neuer Architektur-Abschnitt "UI-Sprache". `README.md`:
  Feature-Bullet "Mehrsprachige UI" in "Was funktioniert" ergänzt.
- Echter Build durchgeführt (Pflicht bei jedem Android-Build laut
  `../CLAUDE.md`): APK lokal kopiert, zeitgestempelt + `version.json` +
  `radiosabbelnich-latest.apk`-Alias nach `blarks.de/radio/update/`
  hochgeladen.

### Bewusst NICHT gemacht

- Kein manueller In-App-Sprachumschalter — anders als das Web-Interface
  (dort per `/config`-Dropdown umschaltbar) wählt Android automatisch
  nach Geräte-Locale, das deckt den aktuellen Bedarf. Ein manueller
  Umschalter wäre ein separates, größeres Feature.
- Keine weiteren Sprachen über Deutsch/Englisch hinaus angelegt — reine
  Umstellung der Basissprache, kein neuer Sprachinhalt.

### Verifiziert

- Skriptgestützter Vergleich `values/strings.xml` ↔ `values-de/
  strings.xml`: identisches Key-Set (112/112) in identischer
  Reihenfolge, UND identische Format-Platzhalter pro Key zwischen
  beiden Sprachen (kein Mismatch, der sonst erst als Absturz/Leerstring
  zur Laufzeit aufgefallen wäre).
- `./gradlew assembleDebug`: `BUILD SUCCESSFUL`.
- `aapt2 dump resources` am gebauten APK: `string/status_idle` zeigt
  korrekt sowohl einen Default-Eintrag (`() "Stopped"`) als auch einen
  `(de)`-Override (`"Gestoppt"`) — der Android-Ressourcenmechanismus
  greift wie beabsichtigt.

## 2026-08-21 — Sprache-Gate + Werbeblock-Vorbuffering (Nachrichten-Pause, Plan-Mode, Vorbild dieselben Features im Docker-Projekt)

Auslöser: Nutzer bat, die Android-App auf den Stand der Docker-Version zu
bringen, nachdem dort dieselben zwei Nachrichten-Pause-Erweiterungen
(`require_speech_in_window`, `ad_prebuffer_enabled`) fertig implementiert
waren (siehe `../SESSION.md`, `../ARCHITECTURE.md`). Plan vorab erstellt
und freigegeben (siehe Konversation), dann umgesetzt.

### Umsetzung

- **Sprache-Gate** 1:1 vom Docker-Vorbild übernommen, inklusive des dort
  live gefundenen Race-Fixes: `NewsBreakConfig` (`newsbreak/NewsBreak.kt`)
  um `requireSpeechInWindow`/`speechGateWindowMinutes`/
  `speechGateStreakSeconds` erweitert (Defaults `false`/`2.0`/`3.0`,
  inhaltlich identisch zu den Docker-Defaults). `PlaybackService.
  speechGateActive()` ruft `NewsBreak.activeSlot()` unverändert mit
  `cfg.copy(windowMinutes = speechGateWindowMinutes)` auf — derselbe
  Trick wie im Vorbild, kein Duplikat der Datumsmathematik.
  `handleStatusForAutoSwitch()` (Zweig `SPEECH`) und
  `handleFingerprintOutcome()` (Zweig `Match`) unterdrücken zusätzlich
  `attemptAutoSwitch()`, solange das Gate aktiv ist — ohne das hätte die
  bestehende Skip-Logik den Sender fast immer schon weggeschaltet, bevor
  das Gate je einen Streak sehen konnte (exakt die Race, die im
  Docker-Projekt live gefunden und dokumentiert wurde).
- Streak-Quelle bewusst NICHT 1:1 wie im Vorbild: `StreamAnalyzer` hatte
  bereits einen rohen, ungeglätteten Chunk-Zähler fürs
  Fingerprint-Timing (`rawSpeechStreak`, 0.5s-Chunks) — als
  `rawSpeechStreakSeconds: StateFlow<Double>` veröffentlicht statt eines
  zweiten, diskreten Fenster-Zählers wie Dockers `speech_streak`
  (1s-Fenster). Kein neuer Analyse-Durchlauf nötig.
- **Werbeblock-Vorbuffering**: `NewsBreakConfig` zusätzlich um
  `adPrebufferEnabled`/`adPrebufferLeadSeconds` erweitert (Defaults
  `false`/`20.0`). Neue Datei `playback/AdSkipPrebuffer.kt`: kapselt
  einen zweiten, stummen (`volume = 0f`, aber `playWhenReady = true` —
  muss wirklich laufen, sonst bekommt die Analyse keine echten Daten)
  `ExoPlayer` + eine eigene `StreamAnalyzer`-Instanz (ohne
  `FingerprintDb`) auf den Resume-Sender. Bewusst NICHT wie im
  Docker-Vorbild 1:1 nachgebaut (dortiges `promote()` übernimmt eine
  bereits offene ffmpeg-Pipe — ExoPlayer erlaubt kein Andocken an eine
  fremde Decoder-Pipeline), sondern als Variante des bereits
  vorhandenen `preloadedPlayer`-Vorwärmungsmusters: ein zweiter Kandidat,
  diesmal für den PAUSIERTEN statt den Ring-Nachfolger-Sender.
  `PlaybackService`: neuer 3s-Ticker (`startNewsBreakAdSkipTicker()`/
  `checkAdSkipPrebuffer()`, feiner als der bestehende 15s-News-Break-
  Ticker, weil `adPrebufferLeadSeconds` typischerweise kürzer als 15s
  sein kann) startet den Hintergrund-Reader, sobald die MP3-Restzeit
  (`player.duration` erst ab `STATE_READY` bekannt, anders als Dockers
  `mutagen`-Vorablesen) unter die Lead-Zeit fällt. `resumeFromNewsBreak()`
  übernimmt den Player bei `readyForPromotion` direkt (Listener
  umhängen, Lautstaerke auf 1f), sonst normaler `play()`-Pfad.
  `interruptNewsBreak()`/`stopPlayback()`/`onDestroy()` räumen einen
  laufenden Hintergrund-Reader konsequent auf.
- Beim ersten Entwurf von `resumeFromNewsBreak()` einen Bug selbst vor
  dem Testen gefunden und korrigiert: der frühe `return` bei
  `_currentStation.value == null` (keine aktiven Sender mehr) lag VOR
  dem Aufräumen des Hintergrund-Readers — der wäre in diesem Randfall
  hängen geblieben (ExoPlayer/StreamAnalyzer liefen weiter, ohne dass
  irgendwer sie je stoppt). Fix: `bg`/`adSkipPrebuffer` VOR dem
  Null-Check auslesen und im Null-Fall trotzdem `bg?.stop()` aufrufen.
- UI: zwei neue Gruppen in der Nachrichten-Pause-Sektion
  (`activity_main.xml`, `MainActivity.setupNewsBreakSection()`) nach
  demselben Checkbox+Zahlenfeld(er)+Save-Button-Muster wie die
  bestehende Fensterlänge. `res/values/strings.xml` +
  `res/values-de/strings.xml` um je 10 neue `news_break_*`-Keys
  ergänzt (parallel, identische Platzhalter).
- `CLAUDE.md` (Abschnitt `PlaybackService.kt`) und `README.md` (neuer
  Feature-Bullet, zwei neue Architektur-Abschnitte, neuer Bullet in
  "Bekannte Grenzen") nachgezogen.

### Bewusst NICHT gemacht

- Kein 1:1-Nachbau von Dockers `promote()`/geteilter ffmpeg-Pipe für
  das Vorbuffering — architektonisch auf Android nicht sinnvoll
  nachbaubar (siehe oben), stattdessen die vorhandene
  Vorwärmungs-Infrastruktur wiederverwendet. Ergebnis ist funktional
  gleichwertig (bereits verbundener, vorklassifizierter Player wird bei
  Bereitschaft direkt übernommen), nur technisch anders umgesetzt.
- Kein Sekundentakt wie im Docker-Hauptloop — 15s- bzw. 3s-Ticker statt
  eines Dauerloops, siehe README "Bekannte Grenzen" für die
  Konsequenzen.
- Kein eigenes VAD eingeführt — Vosk/`StreamAnalyzer` bewusst für den
  Hintergrund-Reader wiederverwendet, siehe README-Begründung.

### Verifiziert

- `./gradlew assembleDebug`: `BUILD SUCCESSFUL` (erster Versuch, keine
  Compile-Fehler).
- Skriptgestützter Vergleich `values/strings.xml` ↔ `values-de/
  strings.xml`: identisches Key-Set (121/121), kein Diff.
- Install + Start auf dem lokalen Emulator (`test_device`): App startet
  ohne Absturz, neue Nachrichten-Pause-Sektion rendert mit den
  erwarteten Defaults (2.0 Min. / 3.0 s Sprache-Gate, 20.0 s
  Vorbuffering-Lead). Beide neuen Checkboxen + beide neuen
  Save-Buttons per `adb shell input tap` betätigt — keine
  `AndroidRuntime`/`FATAL EXCEPTION`-Zeilen in Logcat. Einstellungen
  überleben `am force-stop` + Neustart (SharedPreferences-Persistenz
  bestätigt per Screenshot-Vergleich).
- SWR3 abgespielt (`adb shell input tap` auf den Play-Button), ca. 65s
  laufen lassen (inkl. mindestens ein 15s- und mehrere 3s-Ticker-Durchläufe
  über den laufenden `newsBreakTickerJob`) — keine Exceptions in den neuen
  Codepfaden (`checkNewsBreak()`/`speechGateActive()`/
  `checkAdSkipPrebuffer()` liefen mit, ohne dass eine echte Pause aktiv
  war).
- **Nicht verifizierbar in dieser Session** (wie schon bei der
  Docker-Erstimplementierung, siehe dortiges SESSION.md): ein echter
  Live-Trigger beider Features (tatsächliches Erreichen des
  Sprache-Gates bzw. eine echte Werbeblock-Übernahme auf einem realen
  Sender zur vollen/halben Stunde) — das braucht laufenden Realbetrieb
  über Zeit. Offen für eine spätere Session mit echten Beobachtungen.
- Build + Upload nach `blarks.de/radio/update/` (Pflicht laut
  `CLAUDE.md`) im Anschluss an diesen Eintrag durchgeführt.

## 2026-08-28 — Song-Erkennung (lokaler Cache + AudD-Cloud-Lookup + UI), Vorbild song_fingerprint.py im Docker-Projekt

Auslöser: Nutzer bat, dieselbe Song-Erkennung, die am selben Tag im
Docker-Projekt fertiggestellt wurde (lokaler Fingerprint-Cache + AudD-
Cloud-Lookup, siehe `../SESSION.md`/`../ARCHITECTURE.md`), auch in die
Android-App zu bringen — auf Nachfrage (AskUserQuestion) explizit "volle
Song-Erkennung wie im Docker-Projekt" gewählt, nicht nur ICY-Metadaten
oder ein Abfragen des Docker-Servers. Plan vorab erstellt und
freigegeben (drei Phasen: lokaler Cache, Cloud-Lookup, UI), dann
umgesetzt und nach jeder Phase live im Emulator verifiziert, bevor die
nächste begann.

### Umsetzung

- **Kein Chromaprint-Port**: das Docker-Projekt nutzt dort bewusst
  `fpcalc` (fertiges Debian-Paket) statt eines eigenen Constellation-Map-
  Verfahrens, weil Letzteres laut dessen Moduldoc "eine deutlich größere
  Baustelle" gewesen wäre. Auf Android gibt es kein entsprechendes
  Kompilat ohne NDK/JNI-Aufwand — stattdessen wird das bereits
  vorhandene, funktionierende Constellation-Map-Verfahren aus
  `fingerprint/Fingerprint.kt` (bislang nur fürs Sprache-Fingerprinting)
  direkt wiederverwendet: `SongFingerprintDb.matchOrLearn()`
  (`songfingerprint/`, neues Package) ruft `Fingerprint.
  fingerprintClip()` unverändert mit identischen Peak-/Hash-Parametern
  auf. Kein eigener `SongFingerprint.kt`-Wrapper — eine erste Fassung
  davon war nur eine 1:1-Alias-Klasse auf `Fingerprint`s eigene
  Konstanten, direkt wieder verworfen. Einziger eigener Wert:
  `MIN_HASH_MATCHES=140` (statt `25`), proportional aus dem
  Sprache-Wert hergeleitet (`25 * 11.0s/2.0s ≈ 137.5`, aufgerundet) —
  Song-Schnipsel sind mit 11.0s (bewusst identisch zu Dockers
  `snippet_seconds`, unter AudDs 12s-Limit) deutlich länger als die
  2s-Sprache-Clips, für die der Original-Wert kalibriert wurde.
- `StreamAnalyzer.kt`: neuer Song-Puffer, gefüllt NUR solange der
  geglättete Status `MUSIC` ist (anders als der bestehende Sprache-
  Fingerprint-Trigger, der auf dem rohen Streak feuert). Fester
  Puffer + Cooldown-Chunks (`SONG_CHECK_INTERVAL_SECONDS=45.0`) statt
  eines echten Ringpuffers wie im Docker-Vorbild — bewusste
  Vereinfachung, der Cooldown zählt dabei nur während MUSIC-Chunks
  herunter (eine Moderation zwischen zwei Songs "pausiert" den
  Intervall-Countdown mit, statt real weiterzulaufen; unkritisch, da
  hier kein Icecast-Hörerpublikum wie beim Docker-Hörer-Gate dranhängt).
- **AudD-Cloud-Lookup** (`songfingerprint/AudDClient.kt`): reines
  `HttpURLConnection` (kein OkHttp/Retrofit, gleiches Muster wie
  `importer/StationImporter.kt`), Multipart-Body + WAV-Header von Hand
  gebaut (kein `javax.sound.sampled` auf Android), `org.json` für die
  Antwort. Eigener `AUDD_MIN_INTERVAL_MS=60_000`-Cooldown als zweite
  Sicherheitsebene gegen Kontingent-Verbrauch. Token + Cloud-Lookup-
  Schalter in `songfingerprint/SongRecognitionSettings.kt`
  (SharedPreferences, gleiches Muster wie die Update-Server-URL in
  `UpdateManager.kt`).
- **Wichtiger Fund während der Umsetzung**: der AudD-Netzwerk-Call MUSS
  in einer eigenen, vom laufenden `runAnalysis()`-Job LOSGELÖSTEN
  Coroutine laufen (`scope.launch(Dispatchers.IO) { ... }` an der
  Fundstelle selbst, nicht inline) — sonst blockiert er die laufende
  Audio-Dekodierung/Vosk-Verarbeitung für die Dauer des Requests (bis zu
  mehrere Sekunden), exakt das, was das Docker-Pendant per eigenem
  Hintergrund-Thread vermeidet. Der PCM-Schnipsel wird dafür VOR dem
  Zurücksetzen des Puffers per `.copyOf()` kopiert — der als Referenz
  übergebene, weiterhin lebende Puffer würde sonst vom nächsten Zyklus
  überschrieben, während der Cloud-Call noch läuft.
- `PlaybackService.currentSong` (StateFlow) wird bei JEDEM
  `refreshAnalyzer()`-Aufruf (echter Senderwechsel UND
  kalibrierungsbedingter Sprachwechsel auf demselben Sender) sofort auf
  `null` gesetzt, BEVOR der Analyzer neu startet — sonst würde ein
  inzwischen nicht mehr passender alter Song weiter angezeigt bleiben.
  Dieselbe "Stale-Anzeige"-Falle wurde am selben Tag zuerst beim
  Docker-Projekt-Hörer-Gate live gefunden (siehe `../SESSION.md`) und
  hier von vornherein vermieden.
- UI: Chip "🎵 Song" + Button "🗑 Song-DB leeren" (mit Rückfrage), analog
  zum bestehenden Fingerprint-Chip. Checkbox "Identify unknown songs via
  AudD" + Token-Textfeld auf der Startseite. `res/values/strings.xml` +
  `res/values-de/strings.xml` um je 11 neue Keys ergänzt (parallel,
  identische Platzhalter). `README.md` (neuer Feature-Bullet, neuer
  Architektur-Abschnitt "Song-Erkennung", neuer Bullet in "Bekannte
  Grenzen") nachgezogen.

### Bewusst NICHT gemacht

- Kein normiertes Ähnlichkeits-Verhältnis wie Dockers Chromaprint-
  `similarity()` (Bits geteilt durch tatsächliche Überlappungslänge) —
  roher Übereinstimmungs-Zähler stattdessen, gleiches Muster wie
  `FingerprintDb`. Kann bei nur teilweise überlappenden Song-Schnipseln
  (unterschiedlicher Einstiegspunkt im Song) zu niedrigeren Werten
  führen als eine normierte Metrik liefern würde — als offener Punkt in
  README.md vermerkt.
- Keine Vorbefüllung der Song-Referenz-DB aus eigenen ID3-Tags
  (separates, größeres Vorhaben, analog zur gleichnamigen offenen
  Docker-Roadmap-Notiz).
- Kein eigener Ringpuffer wie im Docker-Vorbild (siehe oben, Puffer +
  Cooldown-Chunks als Vereinfachung).

### Verifiziert

- `./gradlew assembleDebug` nach jeder der drei Phasen: `BUILD
  SUCCESSFUL`, keine Compile-Fehler (zwei kleinere Fehler unterwegs
  selbst gefunden und behoben: ein fehlender Parameter an einer zweiten
  `analyzer.start()`-Aufrufstelle in `AdSkipPrebuffer.kt`, die beim
  ersten Kompilieren dieser Session übersehen wurde, und ein doppeltes
  `--` in einem neuen XML-Kommentar, das der XML-Parser als ungültig
  ablehnte).
- Install + Start auf dem lokalen Emulator (`test_device`), SWR3 live
  abgespielt:
  - Phase 1 (nur lokal): erster Song gelernt (1002 Hashes), zweiter
    Song ~1 Min. später korrekt als ANDERER Song erkannt (nur 2 von
    1368 Hashes trafen zufällig, deutlich unter der Schwelle 140).
  - Phase 2 (AudD aktiviert, echter Token): nach einem Cache-Reset
    (Nutzer wollte kürzere Wartezeiten für den Test) echter Cache-Miss
    → `SongFingerprintDb`-Log zeigt `neuer Song #5 gelernt` →
    `AudDClient`/`PlaybackService`-Log zeigt `☁️ Song #5 per AudD
    identifiziert: 'Bebe Rexha' - 'I Got You (The White Panda Remix)'`
    binnen unter einer Sekunde, DB-Auszug bestätigt Titel/Interpret/
    Album/Jahr korrekt geschrieben, Hauptanalyse-Schleife lief
    währenddessen unbeeinflusst weiter (kein Blocking).
  - Phase 3 (UI): "🎵 Song"-Chip zeigt live "Clovis – Let Me Talk To
    You" nach einem weiteren echten AudD-Treffer (Screenshot-bestätigt).
    "🗑 Song-DB leeren"-Button öffnet den Rückfrage-Dialog korrekt
    (Text/Buttons wie erwartet, Dialog mit "Abbrechen" verlassen, um die
    Test-DB für eventuelle spätere Prüfung zu erhalten).
- Build + Upload nach `blarks.de/radio/update/` (Pflicht laut
  `CLAUDE.md`) im Anschluss an diesen Eintrag durchgeführt.

## 2026-08-28 (Fortsetzung) — Zwei verbliebene Docker-Lücken nachgezogen: Song-Debug-Anzeige + Nachrichten-Pause-Skip

Auslöser: Nutzer fragte nach verbliebenen Leistungsunterschieden zur
Docker-Version. Zwei genannt, beide auf Wunsch nachgezogen (drittes,
größeres Thema — fehlender Musik-Library-Modus — bewusst nicht
angefasst, nicht Teil dieser Anfrage).

### Umsetzung

- **Song-Chip-Debug-Zustand**: `MainActivity` kombiniert jetzt
  `service.status` und `service.currentSong` über zwei einfache Felder
  (`lastPlaybackStatus`/`lastSongMatch`) statt eines eigenen
  `combine()`-Flows — beide bestehenden Collectors rufen `renderSongChip()`
  gegenseitig mit auf. Neuer String `song_chip_pending` ("🔍 noch nicht
  erkannt"/"not recognized yet"), gezeigt sobald `status != IDLE` UND
  kein Titel bekannt ist. KEIN Pendant zum Docker-Zustand "pausiert
  (keine Hörer)" — Android hat kein Hörer-Gate-Konzept (kein
  Icecast-Publikum), das wäre vorgetäuscht gewesen.
- **Nachrichten-Pause-Skip**: neue `PlaybackService.
  manualNewsBreakSkip()`, ruft bei `_newsBreakActive == true`
  unverändert `playNextNewsBreakFile()` auf (dieselbe Funktion, die
  `advanceNewsBreak()` beim natürlichen Dateiende schon nutzt, inkl.
  deren `newsBreakRecentFiles`-Dedup) — Pause bleibt aktiv, nur die MP3
  wechselt. Neuer Button "⏭ Andere Pause-MP3" unter ZAP/STOP,
  `isEnabled` an den bestehenden `newsBreakActive`-Collector gehängt
  (gleiche Stelle, an der auch `latestNewsBreakActive` schon gepflegt
  wird).
- `README.md` (zwei neue Feature-Bullets, zwei Ergänzungen im
  Architektur-Abschnitt "Song-Erkennung", zwei neue Bullets in "Bekannte
  Grenzen") nachgezogen.

### Verifiziert

- `./gradlew assembleDebug`: `BUILD SUCCESSFUL`, keine Compile-Fehler.
- Live im Emulator (SWR3): Song-Chip zeigt "🔍 not recognized yet",
  solange ein Sender läuft, aber noch nichts erkannt wurde (per
  `uiautomator dump` bestätigt, nicht nur Screenshot) — reines "–" nur
  vor dem ersten Play-Klick. "⏭ Different break clip"-Button korrekt
  `disabled`, solange keine Nachrichten-Pause aktiv ist.
- **Nicht verifiziert**: ein echter Klick auf "⏭ Andere Pause-MP3"
  während einer tatsächlich laufenden Pause — die App-Konfiguration
  nutzt das reguläre volle/halbe-Stunden-Zeitfenster, kein kurzfristig
  erreichbares Testfenster in dieser Session. Risiko als gering
  eingeschätzt, da `manualNewsBreakSkip()` dieselbe, bereits
  nachweislich funktionierende `playNextNewsBreakFile()` unverändert
  aufruft.
- Build + Upload nach `blarks.de/radio/update/` (Pflicht laut
  `CLAUDE.md`) im Anschluss an diesen Eintrag durchgeführt.

## 2026-08-28 (Fortsetzung) — Songlänge doch noch ergänzt (Docker zuerst, dann hierher portiert)

Auslöser: Nutzer bat, die beim Album/Jahr-Gespräch bewusst weggelassene
Songlänge doch noch zu versuchen. Zuerst im Docker-Projekt umgesetzt und
live gegen die echte AudD-API verifiziert (siehe `../SESSION.md`), dann
1:1 hierher portiert.

### Umsetzung

- `AudDClient.kt`: neues Multipart-Feld `return=apple_music,spotify`
  neben `api_token`/`file`. Neue `parseDurationSeconds()`: liest
  `result.spotify.duration_ms` (Millisekunden), Fallback
  `result.apple_music.durationInMillis` — beide praktisch identisch
  (Rundungsdifferenz ~1ms, live gegen einen bekannten Testsong geprüft:
  197142 vs. 197143). `AudDResult` um `durationSeconds: Int?` erweitert.
- `SongFingerprintDb.kt`: neue Spalte `duration_seconds`, `DB_VERSION`
  1 → 2 (Drop+Recreate in `onUpgrade()`, kein ALTER-TABLE-Migrationspfad
  wie im Docker-Projekt nötig — reiner Testbestand auf dem Emulator).
  `SongFingerprintOutcome.Match` um `durationSeconds` erweitert,
  `matchOrLearn()`/`setCloudMetadata()` reichen den Wert durch.
- `StreamAnalyzer.kt`: `result.durationSeconds` an `setCloudMetadata()`
  und das synthetische `Match`-Ereignis weitergereicht — keine neue
  Logik nötig, exakt derselbe Pfad wie Album/Jahr vorhin.
- UI: `MainActivity.renderSongChip()` hängt bei bekannter Länge
  `" (m:ss)"` an den bestehenden "Artist – Titel"-Text (neue kleine
  `formatDuration()`-Hilfsfunktion). Keine neuen Strings nötig.

### Verifiziert

- `./gradlew assembleDebug`: `BUILD SUCCESSFUL`.
- Live im Emulator (SWR3, echter AudD-Token): DB-Schema-Migration lief
  beim ersten Start nach dem Update automatisch (Version 1 → 2).
  Song #1 gelernt → AudD identifiziert `'Måneskin' - 'Beggin''` →
  DB-Auszug bestätigt `duration_seconds=212`. Zweiter Durchlauf (Song
  #2, `'Chris de Sarandy' - 'Good Old Days'`): `songChipText` per
  `uiautomator dump` sofort nach dem AudD-Log-Treffer geprüft, zeigt
  korrekt `"Chris de Sarandy – Good Old Days (3:00)"`.
- Build + Upload nach `blarks.de/radio/update/` (Pflicht laut
  `CLAUDE.md`) im Anschluss an diesen Eintrag durchgeführt.

## 2026-09-02 — README-Sektion "Verwendete Open-Source-Software" ergänzt (Pendant zur Docker-README-Sektion)

**Auslöser**: Direkte Folge des entsprechenden Docker-README-Abschnitts
(siehe Haupt-`SESSION.md`, 2026-09-02) im Rahmen der laufenden
Rechtsberatung zu Lizenzfragen — die App hat mit `app/build.gradle.kts`
eigene Abhängigkeiten, die im Haupt-README nur zusammengefasst
("Kotlin/ExoPlayer", "Vosk Android-Bindings") auftauchen.

**Umsetzung**: Neue Sektion "Verwendete Open-Source-Software" in
`README.md`, platziert direkt vor "Bekannte Grenzen / offene Punkte" (die
App-README hat kein eigenes Inhaltsverzeichnis und keine eigene
Lizenz-Sektion, daher kein TOC-Eintrag nötig, Verweis stattdessen auf
`../README.md#lizenz`). Alle sechs tatsächlich in `app/build.gradle.kts`
deklarierten Abhängigkeitsgruppen aufgeführt, Lizenzen einzeln per
Websuche gegen die offiziellen GitHub-LICENSE-Dateien verifiziert, nicht
angenommen:

- Kotlin (JetBrains): Apache-2.0
- AndroidX Core-KTX/AppCompat/ConstraintLayout/Lifecycle/DocumentFile
  (Google/AOSP): Apache-2.0
- Material Components for Android (Google): Apache-2.0
- kotlinx.coroutines (JetBrains): Apache-2.0
- AndroidX Media3/ExoPlayer: Apache-2.0
- Vosk Android-Bindings (alphacep): Apache-2.0

Bemerkenswert gegenüber dem Docker-Projekt: hier ist tatsächlich jede
einzelne Abhängigkeit Apache-2.0, kein Lizenz-Mix.

**Verifiziert**: Reine Doku-Änderung, kein Code betroffen — daher bewusst
KEIN `./gradlew assembleDebug`/APK-Build/Upload nach `blarks.de` (siehe
`CLAUDE.md`: der Build-/Upload-Zwang gilt für inhaltliche App-Änderungen,
nicht für README-Ergänzungen ohne Code-Bezug).

## 2026-12-01 — Neues App-Icon (Phase 1 des Gleichziehens mit Server v1.8.0)

**Auslöser**: Nutzerauftrag: App funktional an den Server angleichen und das
Icon ersetzen. Vorab Abgleich und Phasenplan; Entscheidungen: Deutsch-Skip und
manuelles Benennen am Stream-Titel statt am Fingerprint-Cache, zusätzlich nur
die Pausen-MP3-Punkte (Unterordner, zu Ende spielen, Tags), neue Funktionen
standardmäßig aus, JUnit erlaubt.

**Umsetzung**: Titelbild als Foreground-PNG in fünf Dichten, Hintergrund
schwarz. Maßstab aus dem kleinsten Kreis um Schrift und Symbole (Mitte
798/562, Radius 760 px im 1536x1024-Original) = 66-dp-Sicherheitskreis,
Bildbreite 67 dp. Der Nutzer hat diese Variante nach Vorschau der kleineren
(ganzes Bild im Kreis, 55 dp) vorgezogen. Bisheriges Vektorbild heißt jetzt
`ic_notification.xml` und dient nur noch der Benachrichtigung.

**Verifiziert**: `assembleDebug` grün; Emulator API 34: Icon in der
App-Übersicht (runde Maske) und Benachrichtigung bei laufender Wiedergabe
angesehen, Crash-Log leer. Nicht geprüft: andere Maskenformen auf einem
Gerät (nur rechnerisch in der Vorschau), echtes Handy.

**Bewusst NICHT gemacht**: kein Themed-Icon (monochrome Ebene), kein Upload
nach blarks.de und kein Commit ohne OK.

**Nachtrag**: nach OK als v1.8.1 committet und APK hochgeladen (kein Push).

## 2026-12-01 — AudD und Song-Cache entfernt (Phase 2)

**Auslöser**: Nutzer nutzt AudD nicht mehr. Ohne AudD bekam der nie
kalibrierte Cache keine Titel mehr; Titel kommen ab Phase 3 aus dem Stream.
AcoustID bewusst nicht eingebaut.

**Umsetzung**: Paket `songfingerprint/` gelöscht, Song-Pfad aus
`StreamAnalyzer`/`PlaybackService`/`MainActivity`/Layout/Strings entfernt.
`RadioSabbelNichApplication` löscht `song_recognition_prefs` (Token) und
`song_fingerprints.db`, damit nichts auf dem Gerät liegen bleibt.

**Verifiziert**: `assembleDebug` grün. Emulator: Update über den alten Stand
mit vorher angelegtem Test-Token und DB-Datei -- beide danach weg, Sender,
Modelle und übrige Einstellungen erhalten; Deutschlandfunk -> Sprache ->
Wechsel zu SWR3, Fingerprint lernt weiter, Crash-Log leer. Kein echtes Handy.

## 2026-12-01 — Songtitel aus dem Stream, zweizeilige Anzeige (Phase 3)

**Auslöser**: Phase 3 des Gleichziehens mit dem Server.

**Umsetzung**: `nowplaying/NowPlaying.kt` portiert Filter, NDR-Drehung und
Verfall aus `now_playing.py`; Titel liefert ExoPlayer (ICY), kein eigener
Stream-Leser. Schalter "Songtitel anzeigen", Standard aus. JUnit ergänzt (nach
OK), Testfälle wie auf dem Server. **Bewusst NICHT**: keine Songdauer über
`flow.json` (verfeinert nur den Verfall bei BOB, braucht die ID-Tabelle und
eigene Abfragen), Benachrichtigung unverändert.

**Gefunden**: RADIO BOB lieferte im Player gar keine Metadaten. Ursache:
Regiocast schickt an `User-Agent: Dalvik/...` kein `icy-metaint` (per curl mit
vier Kennungen nachgestellt). Alle Player entstehen jetzt in
`newRadioPlayer()` mit `RadioSabbelNich/1.0` - das wirkt auch bei
ausgeschalteter Anzeige.

**Verifiziert**: 5 Unit-Tests, `assembleDebug`. Emulator: Anzeige anfangs aus;
BOB Sendertext nach ~10 s, "T. Rex - Get It On" nach ~50 s; ffn; NDR2 gedreht;
SWR3; Titel auch nach Vorwärm-Übernahme; Nachrichten-Pause mit lokalen MP3
(neue Datenquelle) lief, Zeilen ausgeblendet, danach NDR2 wieder mit Titel;
Crash-Log leer. Nicht geprüft: R.SH, die übrigen Sender, deutsches UI, echtes
Handy, Mobilfunknetz. Emulator-Zustand danach zurückgesetzt.

## 2026-12-01 — Interpreten-Schutzliste (Phase 4)

**Auslöser**: Phase 4; auf Nutzerentscheidung ohne BOB-Songdauer über
`flow.json`.

**Umsetzung**: `protection/` portiert aus `protection.py`, `TitleMemory`
ersetzt das "erstmals gesehen" des Server-Watchers (nach 15 Minuten
Nichthören vergessen - der Server vergisst nie). Android-eigen: Nachholen des
unterdrückten Zaps, weil der Status nur Wechsel meldet.

**Verifiziert**: 11 Unit-Tests, Build. Emulator mit lokalem Test-Stream
(Sprach-Aufnahme, Titel steuerbar; Aufnahme danach gelöscht): Schutz aus ->
Zap nach 8 s; an -> "Nicht gezappt", 40 s kein Zap und keine Jingle-Abfrage;
ZAPPEN wirkt; Titel auf anderen Interpreten -> Zap 2,5 s später; Höchstdauer
1 min -> Zap nach 61 s. Nicht geprüft: Jingle-Treffer während des Schutzes
einzeln, echter Sender mit geschütztem Interpreten, echtes Handy.

**Befunde, nicht behoben**: (1) Vorgewärmter Sender spielt gepuffertes Audio:
nach 60 s Vorwärmen kam der neue Titel erst 51 s nach dem Wechsel an. Die
Analyse hört dagegen live. Besteht seit der Vorwärmung, wird erst durch die
Titel sichtbar. (2) Einmal blieb ein nach 20 s übernommener Player ohne
Fortschritt und wurde nach 15 s als tot gesperrt (nur am Test-Stream gesehen,
Ursache nicht untersucht).

## 2026-12-01 — Vorgewärmten Sender alle 15 s erneuern (v1.10.1)

**Auslöser**: Befund 1 aus Phase 4; Nutzer hat die Erneuerung gewählt.

**Umsetzung**: `renewPreload()` verbindet den Kandidaten alle
`PRELOAD_RENEW_SECONDS=15` neu und tauscht erst bei `STATE_READY`; ein
Fehlversuch lässt den alten stehen.

**Verifiziert**: Unit-Tests, `assembleDebug`. Emulator, lokaler ICY-Server
(128 kbit/s, 5 s Vorlauf, Titel = Live-Zeitpunkt), ZAPPEN! nach 60/97 s:
Verzug alt 64/101 s, neu 19/11 s, jeweils Warm-Übernahme, kein Crash.
Serverseitig: alt eine Verbindung mit 2,88 MB in 175 s, neu 336 KB je 15 s
(etwa 59 -> 81 MB/h für den Kandidaten). Echte Sender (DLF, 1LIVE, SWR3) nur
per curl: 128 kbit/s, etwa 80 KB Vorlauf.

**Nicht geprüft**: Erneuerung an echten Sendern in der App, fehlgeschlagene
Erneuerung, Werbung beim Neuverbinden (Preroll), echtes Handy. Befund 2
(Player ohne Fortschritt) bleibt ungeklärt.

## 2026-12-01 — Album und Erscheinungsjahr (Phase 5, v1.11.0)

**Auslöser**: Phase 5; Nutzer hat den Start freigegeben.

**Umsetzung**: `SongInfo.kt` portiert Auswahl, Wiederholungen und Sperrzeit aus
`song_info.py`, `SongInfoClient.kt` macht HTTP/JSON (getrennt, damit die Tests
ohne `org.json` auskommen). Statt "nur eine Abfrage gleichzeitig" bricht die
Activity den alten Job ab, 1 s Vorlauf gegen Anfragen beim Zappen. Eigener
Schalter, weil Interpret und Titel an einen Dritten gehen.

**Verifiziert**: 7 neue Unit-Tests (Fälle wie auf dem Server), Build. Emulator
mit lokalem ICY-Server und echtem MusicBrainz: Schalter anfangs aus und ohne
Titelanzeige gesperrt; "Don't Look Back In Anger (Remastered)" -> (What's the
Story) Morning Glory? (1995); nach ZAPPEN! "Eye Of The Tiger" -> Eye of the
Tiger (1982); Titel aus/an; deutsche Oberfläche; kein Crash.

**Nicht geprüft**: echte Sender, 503-Verhalten live (nur Unit-Test), echtes
Handy. APK nicht hochgeladen (Nutzerentscheidung).

## 2026-12-01 — Titel-Logbuch (Phase 6, v1.12.0)

**Auslöser**: Phase 6 des Gleichziehens mit dem Server.

**Umsetzung**: `logbook/` mit `LogTracker` (Regeln aus `logbook.py`),
`TitleLogDb` (eigene SQLite-Datei) und eigener Ansicht. Der Service prüft alle
5 s (Server: je Analysefenster), ein Eintrag entsteht daher nach 20-25 s.
Aufbewahrung wie auf dem Server 30 Tage.

**Verifiziert**: 3 neue Unit-Tests (Merkregeln; das SQL nur live), Build.
Emulator mit lokalem ICY-Server: aus -> nichts; an -> Eintrag; 18 s auf dem
zweiten Sender -> nichts, zurück -> kein Doppel; 35 s -> Eintrag; Neustart
behält Einträge und Schalter; Eingabe 0 abgelehnt; 3 Tage alter Testeintrag
bei Aufbewahrung 1 Tag gelöscht; ausgeschaltet -> nichts Neues; deutsche
Oberfläche; kein Crash.

**Nicht geprüft**: Nachrichten-Pause, ausgeschaltetes Display, echte Sender,
echtes Handy. Kein Export, kein manuelles Leeren. Nicht hochgeladen.

## 2026-12-01 — Deutsch-Skip und manuelles Benennen (Phase 7, v1.14.0)

**Auslöser**: Phase 7; Nutzerentscheidung, beides am Stream-Titel festzumachen.

**Umsetzung**: `marks/` mit eigenen Markierungen und Namen in
SharedPreferences. Interpreten-Liste aus `song_fingerprint.py`, aber ganzer
Name statt Teilstring: der Server hält so z.B. "Sheryl Crow" ("cro") für
deutsch (dort nicht geändert). Kein Whisper-Pendant.

**Verifiziert**: 3 neue Unit-Tests, Build. Emulator mit drei lokalen
ICY-Sendern: Skip aus bleibt, an springt; Jahr "20" abgelehnt; benannt mit
Jahr -> Anzeige; "Deutsch!" springt; "Sheryl Crow" bleibt; Schutzliste
verhindert den Skip (Logzeile); "Nicht deutsch" bleibt; Angaben überleben den
Neustart; Entfernen; deutsche Oberfläche; kein Crash. Ein erster Lauf sprang
nicht, weil die Nachrichten-Pause des Test-Geräts mit Sprache-Gate gerade ihr
Fenster hatte - so gewollt.

**Nicht geprüft**: alle Sender deutschsprachig (Pausenlogik), echte Sender,
echtes Handy. Nicht hochgeladen.

## 2026-12-01 — Pausen-MP3 wie am PC (Phase 8, v1.15.0)

**Auslöser**: Phase 8, letzte Phase des Gleichziehens.

**Umsetzung**: Rekursive Suche über `DocumentsContract` statt `DocumentFile`
(eine Abfrage je Ordner), Tags vom ExoPlayer (`MediaMetadataRetriever`
lieferte im ersten Versuch das Jahr aus ID3v2.4 nicht), Abbruch am
Fensterende entfernt. Ohne eigenen Schalter, es ändert die vorhandene Pause.

**Verifiziert**: 2 neue Unit-Tests, Build. Emulator: getaggte Datei ->
"Testlied - Testband / Testplatte (1984)"; ungetaggte in Ebene 5 -> Dateiname; Datei
in Ebene 6 in 9 Wechseln nie gewählt; Fenster während einer 60-s-Datei
geschlossen -> lief 60 s, dann zurück zum Sender; Fenster offen -> nächste
Datei; kein Crash.

**Nicht geprüft**: großer Ordner (Dauer der Suche), Werbeblock-Vorbuffering
zusammen mit dem Weiterspielen, echtes Handy. Nicht hochgeladen.

**Nachtrag**: nach OK committet und APK (Build 2026-12-01 18:07) hochgeladen.

## 2026-12-01 — Logbuch an Server v1.13.0 angeglichen (v1.16.0)

**Auslöser**: Nutzerauftrag; das App-Logbuch (v1.12.0) entstand vor dem Umbau
auf dem Server.

**Umsetzung**: Vorgabe 3650 Tage, neue Spalten `raw`/`origin`/`order_sure`
(Datenbankfassung 2 per `ALTER TABLE`), Aufräumen nur bei eingeschaltetem
Logbuch, Neubeginn nach 30 s Unterbrechung, `pause()` für die
Nachrichten-Pause. `origin = manual` gibt es nur in der App. Kein Pendant zu
`source` (nur ein Weg) und zum Backup-Skript. README-Aussage "nur auf dem
Gerät" berichtigt (`allowBackup`).

**Verifiziert**: 6 Tracker-Tests, Build. Emulator: Datenbank im alten Format
mit 40 Tage altem Eintrag -> nach dem Update erhalten, Fassung 2; neuer
Eintrag mit Rohtext, `sender`, Reihenfolge unsicher; benannter Titel `manual`;
ausgeschaltet auf 30 Tage gespeichert -> nichts gelöscht; eingeschaltet ->
alter Eintrag gelöscht; kein Crash.

**Nicht geprüft**: Zusammenfassen über eine mehr als 15 Minuten lange
Nachrichten-Pause (nur Unit-Test der Merkregel), echtes Handy. Nicht
hochgeladen.

**Nachtrag**: nach OK committet und APK (Build 2026-12-01 18:34) hochgeladen.

## 2026-12-27 — Symbole der Titelzeilen wie auf dem Server (v1.33.1)

**Auslöser**: Nutzerauftrag für die Karte "Läuft gerade" des Servers, gleiche
Stellen genauso.

**Umsetzung**: Sendertext 🎵 statt 📻, erkannter Song 💿 statt 🎵, beide Sprachen.

**Verifiziert**: Ressourcen und Unit-Tests bauen. Keine neue APK hochgeladen.
