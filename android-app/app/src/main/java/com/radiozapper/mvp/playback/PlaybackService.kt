// Copyright (C) 2026 RadioSabbelNich
// This program is free software: you can redistribute it and/or modify
// it under the terms of the GNU General Public License version 3 (or
// later), as published by the Free Software Foundation. See LICENSE.

package com.radiozapper.mvp.playback

import android.app.NotificationChannel
import android.app.NotificationManager
import android.content.Intent
import android.content.pm.ServiceInfo
import android.os.Binder
import android.os.IBinder
import android.os.SystemClock
import android.util.Log
import androidx.core.app.NotificationCompat
import androidx.core.app.ServiceCompat
import androidx.lifecycle.LifecycleService
import androidx.lifecycle.lifecycleScope
import androidx.media3.common.C
import androidx.media3.common.MediaItem
import androidx.media3.common.MediaMetadata
import androidx.media3.common.PlaybackException
import androidx.media3.common.Player
import androidx.media3.exoplayer.ExoPlayer
import com.radiozapper.mvp.R
import com.radiozapper.mvp.logbook.Heard
import com.radiozapper.mvp.logbook.LogTracker
import com.radiozapper.mvp.logbook.LogbookSettings
import com.radiozapper.mvp.logbook.TitleLogDb
import com.radiozapper.mvp.marks.MarkSettings
import com.radiozapper.mvp.marks.isGerman
import com.radiozapper.mvp.analysis.StreamAnalyzer
import com.radiozapper.mvp.fingerprint.FingerprintDb
import com.radiozapper.mvp.fingerprint.FingerprintOutcome
import com.radiozapper.mvp.model.Station
import com.radiozapper.mvp.model.StationRepository
import com.radiozapper.mvp.newsbreak.NewsBreak
import com.radiozapper.mvp.newsbreak.NewsBreakConfig
import com.radiozapper.mvp.newsbreak.NewsBreakSettings
import com.radiozapper.mvp.newsbreak.trackLabel
import com.radiozapper.mvp.nowplaying.StreamOrder
import com.radiozapper.mvp.nowplaying.streamOrder
import com.radiozapper.mvp.nowplaying.MAX_TITLE_MS
import com.radiozapper.mvp.nowplaying.Song
import com.radiozapper.mvp.nowplaying.TitleMemory
import com.radiozapper.mvp.nowplaying.songFromStreamTitle
import com.radiozapper.mvp.protection.ProtectionSettings
import com.radiozapper.mvp.protection.protectedArtist
import com.radiozapper.mvp.stt.CalibrationLevel
import com.radiozapper.mvp.stt.CalibrationSuggestion
import com.radiozapper.mvp.stt.SttSettings
import com.radiozapper.mvp.stt.suggestRatios
import com.radiozapper.mvp.vosk.VoskModelCache
import com.radiozapper.mvp.vosk.VoskModelManager
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

private const val TAG = "PlaybackService"
private const val NOTIFICATION_CHANNEL_ID = "playback"
private const val NOTIFICATION_ID = 1

// Automatisches Umschalten: nach einem vollen Durchlauf durch die Senderliste
// (jeder Sender einmal probiert, jeder davon Sprache) kurze Pause statt endlos
// weiterzuspringen - siehe Klassen-Doc unten fuer die Begruendung.
private const val AUTO_SWITCH_PAUSE_SECONDS = 20L

// Cooldown pro Sender: ein Sender, der gerade wegen Sprache verlassen wurde,
// wird fuer diese Zeit beim Weiterspringen uebersprungen - sonst kommt er beim
// naechsten Ringdurchlauf sofort wieder dran, obwohl die Moderation/der
// Gesang (siehe README, "Bekannte Grenzen") vermutlich noch nicht vorbei ist.
private const val STATION_COOLDOWN_SECONDS = 60L

// Watchdog gegen tote/nicht antwortende Sender (analog zum Docker-Projekt,
// dessen dead_until/alive_stations() - siehe dessen CLAUDE.md). Eigene Map,
// eigene Konstante, bewusst getrennt von stationCooldownUntil (der ist fuer
// "gerade als Sprache erkannt", hier geht's um "technisch kaputt") - beide
// Gruende sollen unterscheidbar bleiben, siehe StationLockReason.
private const val STATION_DEAD_LOCK_SECONDS = 300L

// Wie lange Player.STATE_BUFFERING ununterbrochen anhalten darf, bevor der
// Sender als tot gilt - deckt sowohl "verbindet nie" (Anfangsphase) als
// auch "haengt mitten im Stream fest" ab, kein Sonderfall fuer die
// Anfangsverbindung noetig, weil beides einfach "seit wann buffert es schon".
private const val BUFFERING_TIMEOUT_SECONDS = 15L

// Neustart der ANALYSE (nicht der Wiedergabe) nach einem Analyse-Fehler,
// siehe handleAnalyzerError(). Begrenzte Anzahl, damit eine dauerhaft
// unanalysierbare Quelle (Container, den MediaExtractor nicht versteht) nicht
// alle paar Sekunden einen neuen Decoder hochfaehrt - der Sender laeuft dann
// eben ohne Sprach-/Musik-Erkennung weiter, statt faelschlich als tot zu
// gelten (Review-Befund 2, siehe SESSION.md).
private const val ANALYZER_RETRY_SECONDS = 15L
private const val ANALYZER_MAX_RETRIES = 3

// Alter, ab dem der vorgewaermte Kandidat neu verbunden wird (siehe
// renewPreload()). Begrenzt den Verzug nach der Uebernahme, kostet dafuer pro
// Verbindung den Vorlauf des Servers (bei 128 kbit/s etwa 80 KB) zusaetzlich.
private const val PRELOAD_RENEW_SECONDS = 15L

private const val GERMAN_SKIP_TICK_MS = 2_000L
private const val LOGBOOK_TICK_MS = 5_000L
private const val LOGBOOK_PRUNE_MS = 3_600_000L

/** Roher Sendertext (reine Anzeige) und der daraus geprüfte Song - nur `song` darf Verhalten steuern. */
data class NowPlaying(
    val radioText: String? = null,
    val song: Song? = null,
    /** Selbst eingetragenes Erscheinungsjahr (siehe marks/). */
    val manualYear: Int? = null,
)

/**
 * Foreground Service: haelt den ExoPlayer fuer die eigentliche Wiedergabe UND
 * den StreamAnalyzer fuer die parallele Vosk-Analyse (siehe StreamAnalyzer-
 * Kommentar: zweite, unabhaengige Dekodierung desselben Streams). Beides muss
 * im selben Service leben, sonst stoppt Android die Analyse, sobald die
 * Activity nicht mehr im Vordergrund ist.
 *
 * Kommunikation mit der Activity laeuft ueber einen simplen Binder + die
 * StateFlows von StreamAnalyzer/PlaybackService - kein request/pop-Muster wie
 * im Docker-Projekt, weil es hier nur einen einzigen Akteur gibt, der den
 * Player anfasst (die Activity ruft direkt play()/stopPlayback() auf dem
 * Binder auf, das automatische Umschalten unten laeuft im selben Service).
 *
 * Automatisches Umschalten (seit dieser Version aktiv): wie im Docker-Projekt
 * (schaltet WEG von Sprache, siehe dessen README/CLAUDE.md - "schaltet bei
 * Sprache automatisch weiter") schaltet dieses MVP WEG von Sprache (Moderation/
 * Werbung/Jingles) - wer auf "Sprache" steht, ist per Definition (noch) kein
 * Treffer. Die Ringlogik liest die Senderliste bei jedem Versuch frisch aus
 * `StationRepository.activeStations()` (persistent, per Verwaltungs-Activity
 * editierbar, siehe model/StationRepository.kt) statt einer hartcodierten
 * Liste - kein Request/Pop-Mechanismus wie im Docker-Projekt noetig, weil
 * hier alles im selben Prozess laeuft und der aktuelle StateFlow-Wert nie
 * veraltet sein kann. Ein Cooldown pro Sender (`STATION_COOLDOWN_SECONDS`,
 * siehe `nextAvailableStation()` - ein wegen Sprache verlassener Sender
 * kommt fuer diese Zeit beim Ringdurchlauf nicht sofort wieder an die Reihe)
 * und eine Obergrenze gegen die Endlosschleife, falls zufaellig ALLE Sender
 * gerade Sprache spielen oder gesperrt sind.
 *
 * Watchdog gegen tote/nicht antwortende Sender (analog zum Docker-Projekt,
 * dessen `dead_until`/`alive_stations()`): ein `Player.Listener` an ExoPlayer
 * erkennt zwei Faelle - `onPlayerError()` (haretes Signal) und ein Sender,
 * der laenger als `BUFFERING_TIMEOUT_SECONDS` ununterbrochen buffert (deckt
 * "verbindet, liefert aber nie Daten" ab, das nie einen Error ausloest -
 * siehe `handlePlaybackFailure()`). **Nur der ExoPlayer entscheidet ueber
 * "Sender tot"** - ein Fehler des parallelen `StreamAnalyzer` tut das seit
 * dem Phase-8-Review NICHT mehr (Review-Befund 2, siehe SESSION.md): dessen
 * Fehler ("Vosk-Modell nicht ladbar", Container, den `MediaExtractor` nicht
 * versteht, kein Audio-Track) sagen ueber die abgespielte Quelle nichts aus.
 * Frueher sperrten sie den Sender trotzdem fuer 5 Minuten - bei einem
 * kaputten Modell traf das jeden Sender der Kategorie in Sekunden, bis alle
 * gesperrt waren und die Eskalation in eine Dauer-Schnellrotation lief.
 * Stattdessen: `handleAnalyzerError()` startet die Analyse begrenzt oft neu
 * und macht die Ursache ueber `analyzerError` in der UI sichtbar.
 *
 * Eigene Sperr-Map (`deadUntil`), bewusst
 * getrennt von `stationCooldownUntil` (siehe `StationLockReason`), aber
 * dieselbe Auswahl-Logik (`nextAvailableStation()`/`findNextOrEscalate()`)
 * behandelt beide Sperrgruende einheitlich - inkl. der "alle Sender
 * gesperrt"-Eskalation (beide Maps leeren statt haengenzubleiben, wie
 * `dead_until.clear()` im Docker-Projekt). Manuelle Sender-Wahl
 * (`manualPlay()`) hebt beide Sperren fuer den gewaehlten Sender auf -
 * expliziter Nutzerwunsch schlaegt Automatik.
 *
 * Vorwaermung fuer luecken lose Wechsel (Phase 3 aus dem Fahrplan): ein
 * zweiter, paralleler ExoPlayer (`preloadedPlayer`) haelt immer GENAU den
 * Sender vorbereitet, den `nextAvailableStation()` gerade als naechsten
 * waehlen wuerde (`refreshPreload()`, aufgerufen bei jeder Aenderung von
 * aktuellem Sender/Sperren/Senderliste - alle drei Einfluesse auf das
 * Ergebnis). Da `attemptAutoSwitch()` (automatisch UND der ZAPPEN!-Button)
 * sowie `handlePlaybackFailure()` (Watchdog) exakt dieselbe Auswahl-Logik
 * verwenden, trifft `play()` in der ueberwiegenden Mehrheit der Faelle genau
 * diesen vorgewaermten Kandidaten und uebernimmt ihn statt eines Kaltstarts.
 * Bewusst nur EIN Kandidat, kein Pool wie `PrebufferedSource`/
 * `prebuffer_count` im Docker-Projekt (siehe dessen `CLAUDE.md`) - der
 * Ressourcenverbrauch mehrerer gleichzeitiger Dauerstreams stuende fuer die
 * auf dem Handy erwartete Sendermenge in keinem Verhaeltnis zum
 * Zusatznutzen. Der Kandidat wird alle `PRELOAD_RENEW_SECONDS` neu verbunden,
 * sonst waere sein Ton so alt wie die Vorwaermung. `manualPlay()` (Sender in der Liste antippen) profitiert nur
 * zufaellig, wenn der angetippte Sender der vorhergesagte ist.
 *
 * Nachrichten-Pause (Phase 6, siehe newsbreak/NewsBreak.kt fuer die reine
 * Zeitfenster-/Auswahl-Logik): `_currentStation` bleibt waehrend einer Pause
 * bewusst UNVERAENDERT der pausierte Sender (analog `current` im
 * Docker-Projekt) - Ring-Berechnung, Cooldown/Dead-Maps und die Vorwaermung
 * oben laufen dadurch mit korrekten Daten weiter, nur `player` zeigt
 * voruebergehend auf eine lokale MP3. Ein periodischer Tick
 * (`startNewsBreakTicker()`, alle 15s waehrend der Wiedergabe) prueft
 * `NewsBreak.activeSlot()` und startet die Pause; beendet wird sie erst am Ende einer MP3. Der
 * `playerListener` muss dabei zwischen "MP3 hat ein Problem" (naechste Datei
 * laden bzw. Pause beenden) und "Sender hat ein Problem" (regulaerer
 * Watchdog oben) unterscheiden - sonst wuerde ein MP3-Fehler faelschlich den
 * gesunden, nur pausierten Sender als tot markieren.
 *
 * Sprache-Gate für den Pause-Start (Android-Pendant zu Dockers
 * `require_speech_in_window`, siehe dessen `ARCHITECTURE.md`): optional
 * (`NewsBreakConfig.requireSpeechInWindow`, Default AUS) startet die Pause
 * nicht mehr rein zeitbasiert, sondern erst, wenn zusätzlich zum normalen
 * Zeitfenster ein engeres Toleranzfenster (`speechGateWindowMinutes`)
 * erreicht UND `speechGateStreakSeconds` Sekunden Sprache am Stück erkannt
 * wurden (`speechGateActive()`/`checkNewsBreak()`, Streak aus
 * `StreamAnalyzer.rawSpeechStreakSeconds`). Solange das Gate aktiv ist,
 * unterdrücken `handleStatusForAutoSwitch()`/`handleFingerprintOutcome()`
 * bewusst den normalen `attemptAutoSwitch()` — sonst würde die bestehende
 * Skip-Logik den Sender fast immer schon wegschalten, bevor das Gate
 * überhaupt einen Streak sehen kann (dieselbe Race wie im Docker-Vorbild,
 * dort live gefunden).
 *
 * Werbeblock-Vorbuffering (Android-Pendant zu Dockers
 * `ad_prebuffer_enabled`/`AdSkipPrebuffer`): optional
 * (`NewsBreakConfig.adPrebufferEnabled`, Default AUS), siehe
 * `playback/AdSkipPrebuffer.kt` für die Klasse selbst. In den letzten
 * `adPrebufferLeadSeconds` einer laufenden Pause-MP3 (eigener 3s-Ticker,
 * `startNewsBreakAdSkipTicker()`/`checkAdSkipPrebuffer()`) wird ein
 * zweiter, stummer `ExoPlayer` + `StreamAnalyzer` auf den Resume-Sender
 * verbunden. Ist er beim Pause-Ende schon wieder bei Musik
 * (`readyForPromotion`), übernimmt `resumeFromNewsBreak()` diesen bereits
 * verbundenen Player direkt statt kalt neu zu verbinden — dieselbe
 * Warm-Übernahme wie bei `preloadedPlayer`, nur für den PAUSIERTEN statt
 * den nächsten Ring-Sender. Anders als im Docker-Vorbild (dort bewusst NUR
 * VAD) nutzt das hier Vosk/`StreamAnalyzer`, weil Android kein VAD hat —
 * kostet eine dritte parallele Dekodierung, aber nur für die kurze Lead-Zeit
 * kurz vor Pause-Ende.
 *
 * Audio-Fingerprinting (Phase 4, siehe fingerprint/Fingerprint.kt fuer die
 * reine Erkennungs-Logik und fingerprint/FingerprintDb.kt fuer die
 * SQLite-Persistenz): eine einzige, langlebige `FingerprintDb`-Instanz
 * gehoert diesem Service (analog "die FingerprintDB-Connection gehoert dem
 * Hauptloop" im Docker-Projekt), wird aber an `StreamAnalyzer` durchgereicht -
 * dort liegt bereits die Pro-Chunk-Klassifikation, aus der ein roher
 * Sprache-Streak fuers Fingerprint-Timing mitgezaehlt wird (unabhaengig von
 * der Hysterese oben, siehe StreamAnalyzer-Klassen-Doc). Ein Treffer kommt
 * als einmaliges `FingerprintOutcome`-Ereignis zurueck und loest hier
 * denselben `attemptAutoSwitch()` aus wie ein Sprache-Treffer - kein
 * eigener Ring-Logik-Pfad. Waehrend einer Nachrichten-Pause pausiert das
 * implizit mit (siehe oben, `analyzer.stop()` bei Eintritt).
 *
 * STT-Kalibrierung (Phase 7, Schritt 2, siehe stt/Calibration.kt fuer die
 * reine Vorschlagsformel): waehrend `calibrationLanguage` gesetzt ist,
 * ERZWINGT `refreshAnalyzer()` diese Sprache fuer den GERADE laufenden
 * Sender statt der ueber `SttSettings.resolveLanguage()` aufgeloesten
 * Kategorie-Sprache - Wechsel zwischen Sendern (auch waehrend einer
 * aktiven Kalibrierung) bleiben dadurch normal moeglich, jeder trifft
 * automatisch dieselbe erzwungene Sprache. `analyzer.speechRatio` wird
 * durchgehend beobachtet und, solange ein Level (`CalibrationLevel.SPEECH`/
 * `.MUSIC`) markiert ist, in die passende Sample-Liste einsortiert -
 * derselbe Rohwert, der auch dem "Bullshitometer" zugrunde liegt. Automatisches
 * Umschalten (Sprache-Treffer, Fingerprint-Match) bleibt waehrend einer
 * aktiven Kalibrierung bewusst AUS (siehe `handleStatusForAutoSwitch()`/
 * `handleFingerprintOutcome()`) - ein durch die erzwungene Sprache
 * verfaelschtes Ergebnis darf keinen automatischen Wechsel ausloesen,
 * genau wie beim Docker-Wizard. Manuelle Wechsel (Sendertipp, ZAPPEN!)
 * bleiben unangetastet moeglich - der Wizard schaltet selbst NIEMALS
 * einen Sender um.
 */
class PlaybackService : LifecycleService() {

    inner class LocalBinder : Binder() {
        val service: PlaybackService get() = this@PlaybackService
    }

    private val binder = LocalBinder()

    private var player: ExoPlayer? = null
    private lateinit var analyzer: StreamAnalyzer

    private val _currentStation = MutableStateFlow<Station?>(null)
    val currentStation: StateFlow<Station?> = _currentStation

    private var autoSwitchAttempts = 0
    private var autoSwitchPausedUntil = 0L
    private val stationCooldownUntil = mutableMapOf<String, Long>()
    private val deadUntil = mutableMapOf<String, Long>()
    private var bufferingTimeoutJob: Job? = null

    // Neustart-Buchhaltung fuer die ANALYSE (siehe handleAnalyzerError()) -
    // pro Sender zurueckgesetzt, nicht global.
    private var analyzerRetryJob: Job? = null
    private var analyzerRetries = 0

    private val _lockedStations = MutableStateFlow<Map<String, StationLockReason>>(emptyMap())
    /** Momentaufnahme, neu berechnet bei jeder Aenderung einer der beiden Sperr-Maps - siehe refreshLockedStationsSnapshot(). */
    val lockedStations: StateFlow<Map<String, StationLockReason>> = _lockedStations

    // Vorwaermung (Phase 3 aus dem Fahrplan, siehe Klassen-Doc oben): ein
    // zweiter ExoPlayer haelt den laut Ringlogik wahrscheinlichsten naechsten
    // Sender bereits vorbereitet, damit ein Wechsel dorthin ohne Kaltstart
    // ablaeuft.
    private var preloadedPlayer: ExoPlayer? = null
    private var preloadedStationId: String? = null
    // Nachfolger, der noch puffert, siehe renewPreload().
    private var freshPreloadPlayer: ExoPlayer? = null
    private var preloadRenewJob: Job? = null

    // Nachrichten-Pause (siehe Klassen-Doc oben + newsbreak/NewsBreak.kt).
    private val _newsBreakActive = MutableStateFlow(false)
    val newsBreakActive: StateFlow<Boolean> = _newsBreakActive
    private val _newsBreakLabel = MutableStateFlow<String?>(null)
    val newsBreakLabel: StateFlow<String?> = _newsBreakLabel
    private var newsBreakFile: String? = null // Dateiname der laufenden Pausen-MP3
    private val newsBreakRecentFiles = ArrayDeque<String>() // maxsize NewsBreak.RECENT_HISTORY_SIZE, aeltestes zuerst
    private var newsBreakServedSlot: String? = null
    private var newsBreakTickerJob: Job? = null

    // Werbeblock-Vorbuffering (siehe playback/AdSkipPrebuffer.kt): Dauer/
    // Startzeit der AKTUELLEN Pause-MP3 (gesetzt in playNextNewsBreakFile()/
    // dem STATE_READY-Zweig unten) sind die Grundlage fuer den
    // Restzeit-Trigger in checkAdSkipPrebuffer(). adSkipPrebuffer ist nur
    // gesetzt, waehrend innerhalb einer laufenden Pause bereits ein
    // Hintergrund-Reader auf den Resume-Sender laeuft - bleibt ueber
    // mehrere Pause-MP3s im selben Fenster hinweg bestehen (kein Reset in
    // playNextNewsBreakFile()), analog zu ad_skip_bg im Docker-Projekt.
    private var adSkipPrebuffer: AdSkipPrebuffer? = null
    private var newsBreakMp3DurationMs: Long? = null
    private var newsBreakMp3StartedAtMs: Long = 0L
    private var newsBreakAdSkipTickerJob: Job? = null

    private fun stopAdSkipPrebuffer() {
        adSkipPrebuffer?.stop()
        adSkipPrebuffer = null
        newsBreakAdSkipTickerJob?.cancel()
        newsBreakAdSkipTickerJob = null
    }

    // Fingerprinting (siehe Klassen-Doc oben).
    private lateinit var fingerprintDb: FingerprintDb
    private val _lastFingerprintOutcome = MutableStateFlow<FingerprintOutcome?>(null)
    /** Fuers UI ("🔎 Fingerprint"-Chip) - letztes Ereignis (Match ODER Learned), null solange nichts passiert ist. */
    val lastFingerprintOutcome: StateFlow<FingerprintOutcome?> = _lastFingerprintOutcome
    private val _lastFingerprintMatch = MutableStateFlow<FingerprintOutcome.Match?>(null)
    /** Fuer den "🛑 Zapping-Fehler"-Knopf - nur bei Match gesetzt (Learned kann nicht "falsch" sein, da kein Wechsel ausgeloest wurde). */
    val lastFingerprintMatch: StateFlow<FingerprintOutcome.Match?> = _lastFingerprintMatch

    // Titel aus der Wiedergabe-Verbindung (ICY), siehe nowplaying/NowPlaying.kt.
    private val _nowPlaying = MutableStateFlow(NowPlaying())
    val nowPlaying: StateFlow<NowPlaying> = _nowPlaying
    private var titleExpiryJob: Job? = null
    private val titleMemory = TitleMemory()

    // Schutzliste (protection/Protection.kt). zapBlocked: eine Sprache-Erkennung
    // wurde unterdrückt - der Status meldet nur WECHSEL, ohne Nachprüfen bliebe
    // die App nach Ablauf des Schutzes auf der Moderation stehen.
    private var zapBlocked = false
    private var lastProtectionLog: String? = null

    private fun currentProtectedArtist(): String? =
        protectedArtist(_nowPlaying.value.song, ProtectionSettings.get(this), System.currentTimeMillis())

    private fun blockedByProtection(reason: String): Boolean {
        val artist = currentProtectedArtist() ?: return false
        val entry = "$reason|${_currentStation.value?.id}|${_nowPlaying.value.song?.text}"
        if (entry != lastProtectionLog) {
            lastProtectionLog = entry
            Log.i(TAG, "🛡 Nicht gezappt ($reason): geschützter Interpret '$artist' auf " +
                "'${_currentStation.value?.name}' (${_nowPlaying.value.song?.text}).")
        }
        return true
    }

    private fun retryBlockedZap() {
        if (!zapBlocked || analyzer.status.value != PlaybackStatus.SPEECH || currentProtectedArtist() != null) return
        zapBlocked = false
        handleStatusForAutoSwitch(PlaybackStatus.SPEECH)
    }

    /** Beim Verlassen des laufenden Senders (Wechsel, Pause, Stopp). */
    private fun leaveCurrentTitle() {
        _currentStation.value?.let { titleMemory.leave(it.id, System.currentTimeMillis()) }
        zapBlocked = false
    }

    private fun clearNowPlaying() {
        titleExpiryJob?.cancel()
        titleExpiryJob = null
        _nowPlaying.value = NowPlaying()
    }

    /**
     * Tags der Pausen-MP3 liest der ExoPlayer selbst. MediaMetadataRetriever
     * lieferte das Jahr aus ID3v2.4 nicht.
     */
    private fun showPauseTags(metadata: MediaMetadata) {
        val file = newsBreakFile ?: return
        _newsBreakLabel.value = trackLabel(
            file,
            metadata.title?.toString(),
            metadata.artist?.toString(),
            metadata.albumTitle?.toString(),
            (metadata.recordingYear ?: metadata.releaseYear)?.toString(),
        )
    }

    private fun updateNowPlaying(metadata: MediaMetadata) {
        if (_newsBreakActive.value) return // dann sind es die Tags der Pausen-MP3
        val station = _currentStation.value ?: return
        val raw = metadata.title?.toString()?.trim()?.takeIf { it.isNotEmpty() }
        if (raw == _nowPlaying.value.radioText) return // sonst zählte die Titeldauer neu
        clearNowPlaying()
        if (raw == null) return
        val now = System.currentTimeMillis()
        val since = titleMemory.firstSeen(station.id, raw, now)
        // Eigene Angaben zu diesem Sendertext ersetzen, was die Filter erkennen.
        val manual = MarkSettings.manualTitle(this, raw)
        val song = if (manual != null) {
            val endsAt = if (streamOrder(station.url) == StreamOrder.NORMAL) since + MAX_TITLE_MS else null
            Song(manual.artist, manual.title, true, since, endsAt)
        } else {
            songFromStreamTitle(raw, station.url, listOf(station.name, metadata.station?.toString()), since)
        }
        _nowPlaying.value = NowPlaying(raw, song, manual?.year)
        Log.d(TAG, "📻 '$raw' (${station.name}) -> ${song?.text ?: "kein Song"}")
        val endsAt = song?.endsAtMs ?: return
        titleExpiryJob = lifecycleScope.launch {
            delay(endsAt - now)
            _nowPlaying.value = NowPlaying(raw)
        }
    }

    /** Nach einer Änderung der eigenen Angaben: Titel neu auswerten. */
    fun refreshTitle() {
        clearNowPlaying()
        player?.let { updateNowPlaying(it.mediaMetadata) }
    }

    /**
     * Deutsch-Skip: gesungene Sprache erkennt die Analyse nicht, hier zählen
     * eigene Markierung und Interpreten-Liste zum Titel laut Sender. Regelmäßig
     * statt beim Titelwechsel, weil der mitten in play() ankommt und eine
     * Markierung oder das Ende einer Pause auch ohne neuen Titel greifen muss.
     */
    private suspend fun runGermanSkip() {
        while (true) {
            delay(GERMAN_SKIP_TICK_MS)
            skipGermanIfDue()
        }
    }

    private fun skipGermanIfDue() {
        if (!MarkSettings.isSkipGerman(this) || _newsBreakActive.value || _calibrationLanguage.value != null) return
        if (player?.playWhenReady != true || speechGateActive(NewsBreakSettings.getConfig(this))) return
        val song = _nowPlaying.value.song?.takeIf { it.isRunning(System.currentTimeMillis()) } ?: return
        if (!isGerman(song) { MarkSettings.germanMark(this, it) }) return
        // Mit nur einem Sender würde derselbe nur neu gestartet.
        if (StationRepository.activeStations().size < 2 || SystemClock.elapsedRealtime() < autoSwitchPausedUntil) return
        if (blockedByProtection("Deutsch-Skip")) return
        Log.i(TAG, "🇩🇪 Deutschsprachiger Song übersprungen: ${song.text}")
        attemptAutoSwitch()
    }

    // Mehrsprachiges STT (Phase 7, siehe stt/SttSettings.kt): eine einzige,
    // langlebige VoskModelCache-Instanz gehoert diesem Service (analog
    // fingerprintDb) - LRU-verwaltet, mehrere Sprachen koennen sich so ueber
    // Senderwechsel hinweg im RAM halten, ohne bei jedem Wechsel neu geladen
    // zu werden.
    private val voskModelCache = VoskModelCache()
    private val _sttModelMissing = MutableStateFlow<String?>(null)
    /** Sprachcode, falls fuer die aktuelle Senderkategorie kein Vosk-Modell heruntergeladen ist (Analyse pausiert dafuer), sonst null. */
    val sttModelMissing: StateFlow<String?> = _sttModelMissing

    // STT-Kalibrierung (Phase 7, Schritt 2, siehe Klassen-Doc oben). Bewusst
    // reine In-Memory-Felder (kein Persistieren der Rohsamples noetig, nur
    // das Ergebnis landet ueber applyCalibrationSuggestion() in
    // SttSettings) - eine Session ueberlebt keinen Service-Neustart.
    private val _calibrationLanguage = MutableStateFlow<String?>(null)
    /**
     * Sprache der laufenden Kalibrierungs-Session, sonst null. Als StateFlow,
     * damit auch die Startseite anzeigen kann, dass gerade kalibriert wird -
     * eine Session ueberlebt das Verlassen des Wizard-Bildschirms (erst dessen
     * onDestroy() beendet sie), und ohne Hinweis wirkte die dabei bewusst
     * abgeschaltete Automatik wie ein Defekt (Review-Befund 9, siehe
     * SESSION.md).
     */
    val calibrationLanguage: StateFlow<String?> = _calibrationLanguage
    /** Fuer CalibrationActivity, um beim erneuten Binden (z.B. nach onStop/onStart) zu erkennen, ob fuer dieselbe Sprache schon eine Session laeuft (nicht per startCalibration() zuruecksetzen). */
    val activeCalibrationLanguage: String? get() = _calibrationLanguage.value
    private val calibrationSpeechSamples = mutableListOf<Double>()
    private val calibrationMusicSamples = mutableListOf<Double>()
    private val _calibrationLevel = MutableStateFlow<CalibrationLevel?>(null)
    val calibrationLevel: StateFlow<CalibrationLevel?> = _calibrationLevel
    private val _calibrationSampleCounts = MutableStateFlow(0 to 0)
    /** (Sprache-Samples, Musik-Samples) - reiner Zaehler-Trigger fuer die UI, um den Vorschlag neu zu berechnen, siehe calibrationSuggestion(). */
    val calibrationSampleCounts: StateFlow<Pair<Int, Int>> = _calibrationSampleCounts

    private val playerListener = object : Player.Listener {
        override fun onMediaMetadataChanged(mediaMetadata: MediaMetadata) {
            if (_newsBreakActive.value) showPauseTags(mediaMetadata) else updateNowPlaying(mediaMetadata)
        }

        override fun onPlayerError(error: PlaybackException) {
            if (_newsBreakActive.value) {
                Log.w(TAG, "Nachrichten-Pause-Datei '${_newsBreakLabel.value?.replace("\n", " · ")}' fehlgeschlagen", error)
                advanceNewsBreak()
            } else {
                Log.w(TAG, "ExoPlayer-Fehler bei '${_currentStation.value?.name}'", error)
                handlePlaybackFailure()
            }
        }

        override fun onPlaybackStateChanged(playbackState: Int) {
            when (playbackState) {
                Player.STATE_BUFFERING -> armBufferingWatchdog()
                Player.STATE_ENDED -> {
                    // Radiostreams enden nie - dieser Fall tritt nur bei einer
                    // zu Ende gespielten Nachrichten-Pause-MP3 auf.
                    bufferingTimeoutJob?.cancel()
                    bufferingTimeoutJob = null
                    if (_newsBreakActive.value) advanceNewsBreak()
                }
                Player.STATE_READY -> {
                    bufferingTimeoutJob?.cancel()
                    bufferingTimeoutJob = null
                    if (!_newsBreakActive.value) {
                        // Laeuft wieder - kein Grund, eine eventuelle Tot-Markierung
                        // laenger zu halten als noetig (analog "jeder erfolgreiche
                        // Read setzt den Zaehler zurueck" im Docker-Projekt). Waehrend
                        // einer Pause zeigt _currentStation auf den PAUSIERTEN Sender -
                        // dessen Sperre hat mit der MP3-Bereitschaft nichts zu tun.
                        _currentStation.value?.let { deadUntil.remove(it.id) }
                        refreshLockedStationsSnapshot()
                    } else {
                        // Grundlage fuer checkAdSkipPrebuffer(): ExoPlayer kennt die
                        // Dauer erst ab STATE_READY (anders als Dockers mutagen-
                        // Vorablesen vor dem Start), daher hier statt in
                        // playNextNewsBreakFile() abgegriffen.
                        player?.duration?.takeIf { it != C.TIME_UNSET }?.let { newsBreakMp3DurationMs = it }
                    }
                }
                else -> {
                    bufferingTimeoutJob?.cancel()
                    bufferingTimeoutJob = null
                }
            }
        }
    }

    /**
     * Verwirft einen fehlgeschlagenen Vorwaerm-Kandidaten wieder - bewusst OHNE
     * den deadUntil/Watchdog-Mechanismus auszuloesen: der Sender ist noch nicht
     * `current`, ein Fehler hier bedeutet nur "war kein guter Kandidat", nicht
     * zwingend "ist tot" (siehe Klassen-Doc oben). Wird er tatsaechlich
     * ausgewaehlt, faengt ihn der normale Watchdog ganz regulaer ueber den
     * Kaltstart-Pfad ab.
     */
    private val preloadFailureListener = object : Player.Listener {
        override fun onPlayerError(error: PlaybackException) {
            Log.d(TAG, "Vorgewaermter Kandidat '$preloadedStationId' fehlgeschlagen - verwerfe")
            clearPreload()
        }
    }

    val status get() = analyzer.status
    val speechRatio get() = analyzer.speechRatio

    /** Klartext-Ursache, falls die Analyse gerade nicht laeuft (siehe StreamAnalyzer) - fuer den Hinweis auf der Startseite, loest KEINE Sendersperre aus. */
    val analyzerError get() = analyzer.analyzerError

    override fun onCreate() {
        super.onCreate()
        analyzer = StreamAnalyzer(lifecycleScope)
        analyzer.skipFingerprint = { currentProtectedArtist() != null }
        fingerprintDb = FingerprintDb(this)
        player = newRadioPlayer(this).apply {
            // Nutzt die im Manifest laengst deklarierte WAKE_LOCK-Berechtigung
            // (Review-Befund 7): ohne Wake-Mode kann die CPU bei
            // ausgeschaltetem Display schlafen und Wiedergabe/Analyse stocken -
            // im dauerwachen Emulator nie aufgefallen.
            setWakeMode(C.WAKE_MODE_NETWORK)
            addListener(playerListener)
        }
        createNotificationChannel()

        lifecycleScope.launch {
            analyzer.status.collect { status -> handleStatusForAutoSwitch(status) }
        }

        lifecycleScope.launch {
            analyzer.fingerprintOutcomes.collect { outcome -> handleFingerprintOutcome(outcome) }
        }

        // Analyse-Fehler (NICHT Sender-Fehler, siehe Klassen-Doc).
        lifecycleScope.launch {
            analyzer.analyzerError.collect { message -> handleAnalyzerError(message) }
        }

        // Fuettert eine laufende STT-Kalibrierung mit dem Rohwert - No-Op,
        // solange keine Session aktiv ist (siehe handleCalibrationSample()).
        // Bewusst speechRatioSamples (Ereignis pro Haeppchen) statt
        // speechRatio (StateFlow, verschluckt identische Folgewerte) - siehe
        // Review-Befund 4 in SESSION.md.
        lifecycleScope.launch {
            analyzer.speechRatioSamples.collect { ratio ->
                handleCalibrationSample(ratio)
                retryBlockedZap()
            }
        }

        lifecycleScope.launch { runLogbook() }
        lifecycleScope.launch { runGermanSkip() }

        // Reagiert auf Aenderungen der persistenten Senderliste (z.B. aus der
        // Verwaltungs-Activity) - siehe handleStationListChanged().
        lifecycleScope.launch {
            StationRepository.stations.collect { stations -> handleStationListChanged(stations) }
        }
    }

    /**
     * Titel-Logbuch: nur der gehörte Sender. Während der Nachrichten-Pause und
     * ohne Wiedergabe wird nichts notiert; kurzes Puffern zählt nicht als Ende.
     */
    private suspend fun runLogbook() {
        val db = TitleLogDb.get(this)
        val tracker = LogTracker()
        var prunedAtMs: Long? = null
        while (true) {
            val now = System.currentTimeMillis()
            val enabled = LogbookSettings.isEnabled(this)
            // Bei ausgeschaltetem Logbuch wird auch nichts gelöscht.
            if (enabled && (prunedAtMs == null || now - prunedAtMs >= LOGBOOK_PRUNE_MS)) {
                prunedAtMs = now
                db.prune(LogbookSettings.retentionDays(this), now)
            }
            val station = _currentStation.value
            val playing = _nowPlaying.value
            val song = playing.song?.takeIf { it.isRunning(now) }
            val raw = playing.radioText
            if (_newsBreakActive.value) {
                tracker.pause(now)
            } else if (!enabled || station == null || song == null || raw == null || player?.playWhenReady != true) {
                tracker.reset()
            } else if (player?.isPlaying == true) {
                val origin = if (MarkSettings.manualTitle(this, raw) != null) "manual" else "sender"
                val heard = Heard(station.id, station.name, song.artist, song.title, raw, origin, song.orderCertain)
                tracker.observe(heard, now)?.let(db::record)
            }
            delay(LOGBOOK_TICK_MS)
        }
    }

    override fun onBind(intent: Intent): IBinder {
        super.onBind(intent)
        return binder
    }

    /**
     * Fuer manuelle Sender-Wahl (Activity-Klick): explizite Nutzerwahl schlaegt
     * jede Automatik, deshalb werden BEIDE Sperr-Gruende fuer diesen Sender
     * aufgehoben, bevor ueberhaupt versucht wird - der Sender kann laengst
     * wieder da sein. Automatische Aufrufe (attemptAutoSwitch/
     * handlePlaybackFailure) rufen weiterhin direkt play() auf.
     */
    fun manualPlay(station: Station) {
        // Expliziter Nutzerwunsch beendet eine laufende Nachrichten-Pause sofort -
        // eigene Entscheidung schlaegt Automatik, wie ueberall sonst in dieser
        // Klasse auch (siehe Klassen-Doc, Abschnitt Nachrichten-Pause).
        interruptNewsBreak()
        stationCooldownUntil.remove(station.id)
        deadUntil.remove(station.id)
        refreshLockedStationsSnapshot()
        play(station)
    }

    /**
     * Fuer den "⚡ ZAPPEN!"-Button (analog zum Web-Interface): sofort weiterschalten,
     * weil hier gerade geredet wird - inhaltlich exakt dieselbe Aktion wie ein
     * automatisch erkannter Sprache-Treffer, nur manuell ausgeloest statt ueber
     * handleStatusForAutoSwitch(). Reine Weiterleitung, kein Duplikat der Ring-Logik.
     */
    fun manualSkip() {
        interruptNewsBreak()
        attemptAutoSwitch()
    }

    /**
     * Eigener Skip-Knopf NUR für eine laufende Nachrichten-Pause (Nutzer-
     * Wunsch, siehe SESSION.md): ANDERS als manualSkip() oben (das
     * "ZAP!", beendet die Pause komplett) wählt dieser nur eine ANDERE
     * MP3 aus demselben Ordner, die Pause selbst läuft weiter. Ignoriert
     * außerhalb einer aktiven Pause (Button ist dann in der UI ohnehin
     * deaktiviert, dieser Guard ist nur Verteidigung gegen einen Race).
     * Wiederverwendet playNextNewsBreakFile() unverändert - dieselbe
     * Funktion, die auch advanceNewsBreak() beim natürlichen Dateiende
     * aufruft, inkl. der dort schon eingebauten Dedup-Logik
     * (newsBreakRecentFiles).
     */
    fun manualNewsBreakSkip() {
        if (!_newsBreakActive.value) return
        lifecycleScope.launch {
            if (playNextNewsBreakFile()) {
                Log.i(TAG, "📰 Nachrichten-Pause: andere MP3 gewählt (Skip-Knopf): '${_newsBreakLabel.value?.replace("\n", " · ")}'")
            } else {
                Log.w(TAG, "⚠ Nachrichten-Pause-Skip: keine (weitere) MP3 verfügbar, aktuelle läuft weiter.")
            }
        }
    }

    /**
     * Uebernimmt den vorgewaermten Player, falls `station` genau der laut
     * `refreshPreload()` vorbereitete Kandidat ist (der Normalfall bei
     * automatischem Umschalten, ZAPPEN! und dem Watchdog - alle drei waehlen
     * ueber dieselbe `nextAvailableStation()`-Logik) - praktisch luecken loser
     * Wechsel statt Kaltstart. Trifft `station` NICHT den vorgewaermten
     * Kandidaten (z.B. `manualPlay()` auf einen beliebigen Sender in der
     * Liste), bleibt es beim bisherigen Kaltstart.
     *
     * Sprache/Modell fuer die STT-Analyse werden HIER, bei JEDEM Aufruf,
     * frisch ueber `SttSettings.resolveLanguage(station.category)` aufgeloest
     * - bewusst kein durchgereichter Parameter mehr (frueher `modelPath`,
     * ueber ein `activeModelPath`-Feld an vier interne Aufrufstellen verteilt).
     * Genau dieses Durchreichen war im Docker-Projekt die Ursache eines
     * Absturz-Bugs (vergessene Aufrufstelle bei einer Signaturaenderung,
     * siehe dessen SESSION.md "Fortsetzung 7") - die interne Aufloesung
     * macht diese Bugklasse strukturell unmoeglich, jeder Aufrufer bekommt
     * automatisch den aktuellen Stand.
     */
    fun play(station: Station) {
        leaveCurrentTitle()
        _currentStation.value = station
        clearNowPlaying()
        // Neuer Sender = neue Analyse-Ausgangslage (siehe handleAnalyzerError()).
        analyzerRetryJob?.cancel()
        analyzerRetryJob = null
        analyzerRetries = 0

        val warm = preloadedPlayer
        if (warm != null && preloadedStationId == station.id) {
            Log.d(TAG, "Uebernehme vorgewaermten Kandidaten '${station.name}' - kein Kaltstart")
            player?.apply {
                removeListener(playerListener)
                release()
            }
            player = warm.apply {
                removeListener(preloadFailureListener)
                addListener(playerListener)
                playWhenReady = true
            }
            preloadedPlayer = null
            preloadedStationId = null
            stopPreloadRenewal()
            // Randfall siehe armBufferingWatchdog()-Doc: war der Kandidat beim
            // Uebernehmen noch nicht STATE_READY, muss der Timer manuell
            // angestossen werden.
            if (warm.playbackState == Player.STATE_BUFFERING) armBufferingWatchdog()
            // Beim Vorwaermen schon gemeldete Titel loesen kein Ereignis mehr aus.
            updateNowPlaying(warm.mediaMetadata)
        } else {
            clearPreload() // falscher Kandidat stand bereit - verworfen statt uebernommen
            player?.apply {
                stop()
                setMediaItem(MediaItem.fromUri(station.url))
                prepare()
                playWhenReady = true
            }
        }

        startForegroundNotification(station.name)
        refreshAnalyzer(station)
        refreshPreload()
        startNewsBreakTicker()
    }

    /**
     * Loest Sprache/Modellpfad fuer `station` auf und (neu-)startet die
     * STT-Analyse entsprechend - ausgelagert aus `play()`, damit eine
     * laufende Kalibrierung (`calibrationLanguage`) den ERZWUNGENEN
     * Sprachwechsel fuer den GERADE laufenden Sender ausloesen kann, ohne
     * einen kompletten `play()`-Durchlauf (inkl. ExoPlayer-Neustart) zu
     * brauchen (siehe Klassen-Doc, Abschnitt STT-Kalibrierung).
     * `calibrationLanguage` schlaegt dabei die normale
     * Kategorie-Aufloesung - genau dafuer ist die Kalibrierung da.
     */
    private fun refreshAnalyzer(station: Station) {
        val language = _calibrationLanguage.value ?: SttSettings.resolveLanguage(this, station.category)
        val cfg = SttSettings.getLanguages(this)[language]
        val modelPath = cfg?.let { VoskModelManager.modelPathOrNull(this, language, it.modelUrl) }
        if (cfg != null && modelPath != null) {
            _sttModelMissing.value = null
            analyzer.start(
                station.url,
                modelPath,
                language,
                voskModelCache,
                cfg.ratioToConfirmSpeech,
                cfg.ratioToConfirmMusic,
                station.name,
                fingerprintDb,
            )
        } else {
            _sttModelMissing.value = language
            analyzer.stop()
        }
    }

    /**
     * Startet eine Kalibrierungs-Session fuer `language` (siehe Klassen-Doc,
     * Abschnitt STT-Kalibrierung) - erzwingt diese Sprache fuer den GERADE
     * laufenden Sender (falls einer laeuft; ohne laufenden Sender sammelt
     * die Session erst ab dem naechsten `play()` Samples). Alte Samples
     * einer eventuell vorherigen Session werden verworfen.
     */
    fun startCalibration(language: String) {
        _calibrationLanguage.value = language
        calibrationSpeechSamples.clear()
        calibrationMusicSamples.clear()
        _calibrationLevel.value = null
        _calibrationSampleCounts.value = 0 to 0
        _currentStation.value?.let { refreshAnalyzer(it) }
    }

    /** Markiert, dass die aktuell einlaufenden speechRatio-Werte gerade Sprache/Musik sind - null pausiert das Sammeln (siehe handleCalibrationSample()). */
    fun setCalibrationLevel(level: CalibrationLevel?) {
        _calibrationLevel.value = level
    }

    /** Beendet die Session - der gerade laufende Sender wechselt zurueck auf die normale Kategorie-Sprachaufloesung. */
    fun stopCalibration() {
        _calibrationLanguage.value = null
        _calibrationLevel.value = null
        _currentStation.value?.let { refreshAnalyzer(it) }
    }

    /** Live-Vorschlag aus den bisher gesammelten Samples - null, solange eine der beiden Seiten zu wenige Samples hat (siehe stt/Calibration.kt). Wird bei jeder Aenderung von calibrationSampleCounts neu berechnet, nicht zwischengespeichert. */
    fun calibrationSuggestion(): CalibrationSuggestion? =
        suggestRatios(calibrationSpeechSamples.toList(), calibrationMusicSamples.toList())

    /**
     * Speichert den aktuellen Vorschlag fuer die kalibrierte Sprache in
     * SttSettings und wendet ihn sofort an (falls der gerade laufende
     * Sender dieselbe Sprache verwendet - `refreshAnalyzer()` liest die
     * neuen Werte direkt aus SttSettings). Kein automatisches Beenden der
     * Session - der Nutzer kann weiter sammeln/erneut uebernehmen.
     */
    fun applyCalibrationSuggestion(): Boolean {
        val language = _calibrationLanguage.value ?: return false
        val suggestion = calibrationSuggestion() ?: return false
        if (suggestion.overlapping) return false
        val existing = SttSettings.getLanguages(this)[language] ?: return false
        SttSettings.addOrUpdateLanguage(
            this,
            language,
            existing.copy(
                ratioToConfirmSpeech = suggestion.ratioToConfirmSpeech,
                ratioToConfirmMusic = suggestion.ratioToConfirmMusic,
            ),
        )
        _currentStation.value?.let { refreshAnalyzer(it) }
        return true
    }

    /** No-Op, solange keine Session aktiv ODER kein Level markiert ist - siehe Klassen-Doc, Abschnitt STT-Kalibrierung. */
    private fun handleCalibrationSample(ratio: Double) {
        if (_calibrationLanguage.value == null) return
        when (_calibrationLevel.value) {
            CalibrationLevel.SPEECH -> calibrationSpeechSamples.add(ratio)
            CalibrationLevel.MUSIC -> calibrationMusicSamples.add(ratio)
            null -> return
        }
        _calibrationSampleCounts.value = calibrationSpeechSamples.size to calibrationMusicSamples.size
    }

    /**
     * Bereitet den laut Ringlogik naechsten Sender im Hintergrund vor (siehe
     * Klassen-Doc oben, Abschnitt Vorwaermung) - aufgerufen an jeder Stelle, an der
     * sich einer der drei Einflussfaktoren aendert: aktueller Sender (Ende von
     * `play()`), Sperren (Ende von `refreshLockedStationsSnapshot()`) oder
     * Senderliste (Ende von `handleStationListChanged()`). Idempotent: steht
     * der richtige Kandidat schon bereit, passiert nichts.
     */
    private fun refreshPreload() {
        val current = _currentStation.value ?: run { clearPreload(); return }
        val stations = StationRepository.activeStations()
        val currentIndex = stations.indexOfFirst { it.id == current.id }
        val candidate = if (currentIndex >= 0) {
            nextAvailableStation(stations, currentIndex, SystemClock.elapsedRealtime())
        } else {
            null
        }

        if (candidate == null || candidate.id == current.id) {
            // Kein sinnvoller Kandidat (alles gesperrt) oder nur der aktuelle
            // Sender selbst (z.B. genau 1 aktiver Sender) - nichts vorwaermen.
            clearPreload()
            return
        }
        if (candidate.id == preloadedStationId) return // schon der richtige

        clearPreload()
        preloadedStationId = candidate.id
        Log.d(TAG, "Waerme '${candidate.name}' als naechsten Kandidaten vor")
        preloadedPlayer = newPreloadPlayer(candidate).apply { addListener(preloadFailureListener) }
        preloadRenewJob = lifecycleScope.launch {
            while (isActive) {
                delay(PRELOAD_RENEW_SECONDS * 1000)
                renewPreload(candidate)
            }
        }
    }

    private fun newPreloadPlayer(station: Station): ExoPlayer = newRadioPlayer(this).apply {
        setWakeMode(C.WAKE_MODE_NETWORK) // siehe player-Erzeugung in onCreate()
        setMediaItem(MediaItem.fromUri(station.url))
        prepare()
        playWhenReady = false // puffert trotzdem im Hintergrund, spielt nur nicht hoerbar
    }

    /**
     * Verbindet den Kandidaten neu. Ein pausierter Player behaelt den Ton vom
     * Zeitpunkt des Verbindens: nach 60 s Vorwaermen lag er rund 50 s hinter der
     * live hoerenden Analyse, Schutzliste und Zappen griffen dann im falschen
     * Moment. Der alte wird erst freigegeben, wenn der neue spielbereit ist,
     * sonst gaebe es bei jeder Erneuerung ein Fenster ohne warmen Kandidaten.
     */
    private fun renewPreload(station: Station) {
        freshPreloadPlayer?.release() // in einem ganzen Intervall nicht bereit geworden
        val fresh = newPreloadPlayer(station)
        freshPreloadPlayer = fresh
        fresh.addListener(object : Player.Listener {
            override fun onPlaybackStateChanged(playbackState: Int) {
                if (playbackState != Player.STATE_READY || freshPreloadPlayer !== fresh) return
                freshPreloadPlayer = null
                fresh.removeListener(this)
                fresh.addListener(preloadFailureListener)
                preloadedPlayer?.release()
                preloadedPlayer = fresh
            }

            // Fehlgeschlagene Erneuerung laesst den bisherigen Kandidaten stehen.
            override fun onPlayerError(error: PlaybackException) {
                if (freshPreloadPlayer !== fresh) return
                Log.d(TAG, "Erneuern des Kandidaten '${station.name}' fehlgeschlagen")
                freshPreloadPlayer = null
                fresh.release()
            }
        })
    }

    private fun stopPreloadRenewal() {
        preloadRenewJob?.cancel()
        preloadRenewJob = null
        freshPreloadPlayer?.release()
        freshPreloadPlayer = null
    }

    private fun clearPreload() {
        stopPreloadRenewal()
        preloadedPlayer?.release()
        preloadedPlayer = null
        preloadedStationId = null
    }

    /** Alle 15s waehrend der Wiedergabe - die Fenstergranularitaet ist Minuten, das reicht. Laeuft ueber play()/resumeFromNewsBreak() hinweg durch, bis stopPlayback()/onDestroy(). */
    private fun startNewsBreakTicker() {
        if (newsBreakTickerJob?.isActive == true) return
        newsBreakTickerJob = lifecycleScope.launch {
            while (isActive) {
                checkNewsBreak()
                delay(15_000)
            }
        }
    }

    /**
     * Prueft, ob gerade ein Nachrichten-Pause-Fenster laeuft (siehe
     * NewsBreak.activeSlot()) und startet dann die Pause. `newsBreakServedSlot`
     * wird SOFORT beim Eintreten gesetzt, nicht erst bei Erfolg - sonst wuerde
     * ein leerer/ungueltiger Ordner bei jedem Tick erneut versucht, bis das
     * Fenster von selbst vorbei ist (analog zum Docker-Projekt).
     */
    private suspend fun checkNewsBreak() {
        val cfg = NewsBreakSettings.getConfig(this)
        val slot = NewsBreak.activeSlot(cfg)
        val gateOk = !cfg.requireSpeechInWindow ||
            (speechGateActive(cfg) && analyzer.rawSpeechStreakSeconds.value >= cfg.speechGateStreakSeconds)
        if (slot != null && !_newsBreakActive.value && slot != newsBreakServedSlot && gateOk) {
            newsBreakServedSlot = slot
            enterNewsBreak()
        }
        // Beim Ablauf des Fensters wird bewusst nichts abgebrochen: die laufende
        // MP3 spielt zu Ende, erst advanceNewsBreak() schaltet zurück.
    }

    /**
     * Sprache-Gate fuer den Pause-Start (Android-Pendant zu Dockers
     * `speech_gate_active`, siehe `ARCHITECTURE.md`, Abschnitt "Sprache-Gate
     * für den Pause-Start"): true, waehrend zusaetzlich zum normalen
     * Zeitfenster (`windowMinutes`) auch das engere Toleranzfenster
     * (`speechGateWindowMinutes`) erreicht ist. Ruft `NewsBreak.activeSlot()`
     * UNVERAENDERT mit einer per `copy()` ueberschriebenen `windowMinutes`
     * auf - dieselbe Slot-/Datumsmathematik, kein Duplikat.
     */
    private fun speechGateActive(cfg: NewsBreakConfig): Boolean =
        cfg.requireSpeechInWindow &&
            NewsBreak.activeSlot(cfg.copy(windowMinutes = cfg.speechGateWindowMinutes)) != null

    /**
     * Waehlt eine zufaellige, zuletzt nicht gespielte MP3 (siehe
     * NewsBreak.pickRandom()/RECENT_HISTORY_SIZE) und startet sie auf dem
     * bestehenden `player` - dieselbe Instanz, die sonst Radiosender abspielt
     * (kein eigener MP3-Player noetig). True bei Erfolg, false wenn der
     * Ordner leer/ungueltig ist (der Aufrufer entscheidet dann, was
     * stattdessen passiert - Eintritt: gar nichts, laufender Sender bleibt
     * unangetastet; laufende Pause: beenden).
     *
     * Das Auflisten des SAF-Ordners ist eine ContentResolver-Abfrage und laeuft
     * deshalb auf Dispatchers.IO (Review-Befund 6): bei einem grossen oder
     * langsamen Ordner-Provider blockierte es vorher den Main-Thread. Die
     * ExoPlayer-Aufrufe darunter muessen dagegen auf dem Main-Thread bleiben.
     */
    private suspend fun playNextNewsBreakFile(): Boolean {
        val files = withContext(Dispatchers.IO) { NewsBreakSettings.listMp3s(this@PlaybackService) }
        // Über die URI verglichen: gleiche Namen in verschiedenen Unterordnern sind verschiedene Dateien.
        val chosen = NewsBreak.pickRandom(files, newsBreakRecentFiles.toList()) { it.uri.toString() } ?: return false

        if (newsBreakRecentFiles.size >= NewsBreak.RECENT_HISTORY_SIZE) newsBreakRecentFiles.removeFirst()
        newsBreakRecentFiles.addLast(chosen.uri.toString())

        // Dauer erst wieder ab STATE_READY der NEUEN Datei bekannt (siehe
        // playerListener) - Restzeit-Trigger von checkAdSkipPrebuffer() bleibt
        // bis dahin inaktiv, exakt wie bei einer unlesbaren Datei im
        // Docker-Vorbild.
        newsBreakMp3DurationMs = null
        newsBreakMp3StartedAtMs = SystemClock.elapsedRealtime()
        // Bis die Tags gelesen sind (showPauseTags()), steht der Dateiname da.
        newsBreakFile = chosen.name
        _newsBreakLabel.value = trackLabel(chosen.name, null, null, null, null)
        player?.apply {
            stop()
            setMediaItem(MediaItem.fromUri(chosen.uri))
            prepare()
            playWhenReady = true
        }
        return true
    }

    private suspend fun enterNewsBreak() {
        if (!playNextNewsBreakFile()) {
            Log.w(TAG, "📰 Nachrichten-Pause-Fenster erreicht, aber keine MP3 verfuegbar - uebersprungen")
            return
        }
        // Keine Klassifikation waehrend der Pause noetig - die MP3 enthaelt
        // u.U. selbst Sprache, das soll nicht als "Moderation auf dem echten
        // Sender" fehlgedeutet werden (siehe handleStatusForAutoSwitch()).
        analyzer.stop()
        _newsBreakActive.value = true
        leaveCurrentTitle()
        clearNowPlaying()
        startNewsBreakAdSkipTicker()
        Log.i(
            TAG,
            "📰 Nachrichten-Pause: spiele '${_newsBreakLabel.value?.replace("\n", " · ")}' " +
                "(zurueck zu '${_currentStation.value?.name}' danach)"
        )
    }

    /** Alle 3s waehrend einer laufenden Pause - feiner als der 15s-News-Break-Ticker, weil `adPrebufferLeadSeconds` typischerweise kurz genug ist, dass 15s-Granularitaet das Fenster verpassen koennte. */
    private fun startNewsBreakAdSkipTicker() {
        if (newsBreakAdSkipTickerJob?.isActive == true) return
        newsBreakAdSkipTickerJob = lifecycleScope.launch {
            while (isActive) {
                checkAdSkipPrebuffer()
                delay(3_000)
            }
        }
    }

    /**
     * Startet das Werbeblock-Vorbuffering genau einmal pro Pause (siehe
     * adSkipPrebuffer-Feld-Doc), sobald die Restzeit der laufenden Pause-MP3
     * unter `adPrebufferLeadSeconds` faellt - Android-Pendant zum
     * Restzeit-Trigger im Docker-Hauptloop (siehe ARCHITECTURE.md,
     * "Werbeblock-Vorbuffering").
     */
    private fun checkAdSkipPrebuffer() {
        if (!_newsBreakActive.value || adSkipPrebuffer != null) return
        val cfg = NewsBreakSettings.getConfig(this)
        if (!cfg.adPrebufferEnabled) return
        val durationMs = newsBreakMp3DurationMs ?: return
        val remainingMs = durationMs - (SystemClock.elapsedRealtime() - newsBreakMp3StartedAtMs)
        if (remainingMs > cfg.adPrebufferLeadSeconds * 1000) return
        val resumeStation = _currentStation.value ?: return
        adSkipPrebuffer = AdSkipPrebuffer(this, lifecycleScope, resumeStation, voskModelCache).also { it.start() }
        Log.i(
            TAG,
            "🎧 Werbeblock-Vorbuffering: höre '${resumeStation.name}' im Hintergrund mit " +
                "(noch ${remainingMs / 1000}s Pause-MP3 übrig)."
        )
    }

    /**
     * MP3 zu Ende ODER fehlgeschlagen: laeuft das Fenster noch, naechste Datei
     * laden - sonst Pause beenden. Ohne das endete die Pause nach genau einer
     * Datei (siehe Klassen-Doc/SESSION.md). Startet eine Coroutine, weil die
     * Aufrufer (Player.Listener-Callbacks, Buffering-Watchdog) keine
     * suspend-Kontexte sind, playNextNewsBreakFile() aber inzwischen einer ist.
     */
    private fun advanceNewsBreak() {
        lifecycleScope.launch {
            val stillActive = NewsBreak.activeSlot(NewsBreakSettings.getConfig(this@PlaybackService)) != null
            if (stillActive && playNextNewsBreakFile()) {
                Log.i(TAG, "📰 Nachrichten-Pause: naechste Datei '${_newsBreakLabel.value?.replace("\n", " · ")}'")
                return@launch
            }
            resumeFromNewsBreak("Nachrichten-Pause-MP3 zu Ende")
        }
    }

    /**
     * Beendet die Pause und schaltet zurueck zum vorher laufenden Sender.
     *
     * Werbeblock-Vorbuffering (siehe playback/AdSkipPrebuffer.kt): war ein
     * Hintergrund-Reader fuer GENAU das tatsaechliche Resume-Ziel aktiv und
     * dort schon `readyForPromotion` (Musik erkannt), wird sein bereits
     * verbundener Player direkt uebernommen (dieselbe Warm-Uebernahme wie
     * bei `preloadedPlayer` in `play()`) statt kalt neu zu verbinden. In
     * jedem anderen Fall (kein Hintergrund-Reader, falsches Ziel weil sich
     * der Resume-Sender waehrend der Pause geaendert hat, oder der
     * Werbeblock lief laenger als die Restzeit) laeuft der normale
     * `play()`-Pfad unveraendert weiter.
     */
    private fun resumeFromNewsBreak(reason: String) {
        _newsBreakActive.value = false
        _newsBreakLabel.value = null
        newsBreakAdSkipTickerJob?.cancel()
        newsBreakAdSkipTickerJob = null
        newsBreakMp3DurationMs = null

        val bg = adSkipPrebuffer
        adSkipPrebuffer = null
        val station = _currentStation.value
        if (station == null) {
            bg?.stop() // keine aktiven Sender mehr - Hintergrund-Reader darf nicht haengen bleiben
            return
        }

        val warmPlayer = if (bg != null && bg.station.id == station.id && bg.readyForPromotion) {
            bg.takePlayer()
        } else {
            null
        }
        bg?.stop() // bereits uebernommener Player/Analyzer ist an dieser Stelle schon entkoppelt (siehe takePlayer()), harmlos

        if (warmPlayer == null) {
            Log.i(TAG, "📰 $reason - zurueck zu '${station.name}'")
            play(station)
            return
        }

        Log.i(TAG, "📰 $reason - zurueck zu '${station.name}' (Werbeblock im Hintergrund übersprungen)")
        analyzerRetryJob?.cancel()
        analyzerRetryJob = null
        analyzerRetries = 0
        player?.apply {
            removeListener(playerListener)
            release()
        }
        player = warmPlayer.apply {
            volume = 1f
            addListener(playerListener)
            playWhenReady = true
        }
        clearNowPlaying()
        updateNowPlaying(warmPlayer.mediaMetadata)
        startForegroundNotification(station.name)
        refreshAnalyzer(station)
        refreshPreload()
        startNewsBreakTicker()
    }

    /**
     * Eine explizite Nutzer-Aktion (manueller Switch, ZAPPEN!) waehrend einer
     * laufenden Nachrichten-Pause beendet die Pause sofort. Markiert den Slot
     * als bedient, damit die Pause nicht im selben Zeitfenster gleich wieder
     * anspringt und den gerade erst gewaehlten Sender sofort wieder verdraengt.
     * Loest selbst KEINEN Wechsel aus - das macht der Aufrufer (play() folgt
     * unmittelbar in manualPlay()/attemptAutoSwitch()).
     */
    private fun interruptNewsBreak() {
        if (!_newsBreakActive.value) return
        newsBreakServedSlot = NewsBreak.activeSlot(NewsBreakSettings.getConfig(this))
        _newsBreakActive.value = false
        _newsBreakLabel.value = null
        newsBreakMp3DurationMs = null
        stopAdSkipPrebuffer()
    }

    fun stopPlayback() {
        leaveCurrentTitle()
        _currentStation.value = null
        clearNowPlaying()
        autoSwitchAttempts = 0
        autoSwitchPausedUntil = 0L
        stationCooldownUntil.clear()
        deadUntil.clear()
        refreshLockedStationsSnapshot()
        bufferingTimeoutJob?.cancel()
        bufferingTimeoutJob = null
        analyzerRetryJob?.cancel()
        analyzerRetryJob = null
        analyzerRetries = 0
        newsBreakTickerJob?.cancel()
        newsBreakTickerJob = null
        _newsBreakActive.value = false
        _newsBreakLabel.value = null
        newsBreakRecentFiles.clear()
        newsBreakServedSlot = null
        newsBreakMp3DurationMs = null
        stopAdSkipPrebuffer()
        player?.stop()
        analyzer.stop()
        _sttModelMissing.value = null
        ServiceCompat.stopForeground(this, ServiceCompat.STOP_FOREGROUND_REMOVE)
        stopSelf()
    }

    /**
     * Reagiert auf den GEGLAETTETEN Status aus StreamAnalyzer (siehe dessen
     * Klassen-Doc) - nicht auf jeden Roh-Frame, sonst wuerde hier genauso
     * geflackert werden wie vorher in der Anzeige.
     */
    private fun handleStatusForAutoSwitch(status: PlaybackStatus) {
        if (_newsBreakActive.value) return // keine automatische Umschaltung, ausgeloest von einer MP3
        if (_calibrationLanguage.value != null) return // Kalibrierung erzwingt die Sprache, ein verfaelschtes Ergebnis darf nicht automatisch umschalten (siehe Klassen-Doc)
        when (status) {
            PlaybackStatus.MUSIC -> {
                zapBlocked = false
                autoSwitchAttempts = 0 // Treffer - Zaehler fuer die naechste Sprache-Serie zuruecksetzen
                // Kein Grund, einen Sender laenger gesperrt zu halten, der sich
                // inzwischen selbst als Musik bestaetigt hat - egal aus welchem
                // der beiden Gruende.
                _currentStation.value?.let {
                    stationCooldownUntil.remove(it.id)
                    deadUntil.remove(it.id)
                }
                refreshLockedStationsSnapshot()
            }
            PlaybackStatus.SPEECH -> {
                // Waehrend des engen Sprache-Gate-Fensters (siehe
                // speechGateActive()/checkNewsBreak()) soll sustained speech
                // NICHT zum Wegschalten fuehren, sondern rawSpeechStreakSeconds
                // fuer das News-Break-Gate unangetastet weiterlaufen - sonst
                // wuerde diese normale Skip-Logik den Sender fast immer schon
                // wegschalten, bevor das Gate je greifen kann (dieselbe Race,
                // live im Docker-Projekt gefunden, siehe ARCHITECTURE.md).
                if (!speechGateActive(NewsBreakSettings.getConfig(this))) {
                    if (blockedByProtection("Moderation")) zapBlocked = true else attemptAutoSwitch()
                }
            }
            // PlaybackStatus.ERROR loest hier BEWUSST nichts mehr aus (frueher:
            // handlePlaybackFailure()). Ein Fehler der zweiten, unabhaengigen
            // Dekodierung heisst "die Analyse konnte nicht laufen", nicht "der
            // Sender ist kaputt" - siehe Klassen-Doc und handleAnalyzerError().
            else -> Unit
        }
    }

    /**
     * Ein Analyse-Fehler (siehe StreamAnalyzer.analyzerError) beendet NICHT die
     * Wiedergabe und sperrt keinen Sender - er startet die Analyse fuer den
     * laufenden Sender begrenzt oft neu. Danach laeuft der Sender bewusst ohne
     * Sprach-/Musik-Erkennung weiter (der Nutzer sieht die Ursache auf der
     * Startseite), statt dass ein Modell-/Decoder-Problem die komplette
     * Rotation lahmlegt (Review-Befund 2, siehe SESSION.md).
     */
    private fun handleAnalyzerError(message: String?) {
        if (message == null) return
        if (_newsBreakActive.value) return // waehrend der Pause laeuft absichtlich keine Analyse
        val station = _currentStation.value ?: return

        if (analyzerRetries >= ANALYZER_MAX_RETRIES) {
            Log.w(TAG, "Analyse fuer '${station.name}' bleibt aus ($message) - Wiedergabe laeuft weiter")
            return
        }
        analyzerRetries++
        Log.w(
            TAG,
            "Analyse-Fehler bei '${station.name}': $message - Neuversuch " +
                "$analyzerRetries/$ANALYZER_MAX_RETRIES in ${ANALYZER_RETRY_SECONDS}s"
        )
        analyzerRetryJob?.cancel()
        analyzerRetryJob = lifecycleScope.launch {
            delay(ANALYZER_RETRY_SECONDS * 1000)
            val current = _currentStation.value ?: return@launch
            // Sender kann zwischenzeitlich gewechselt haben - dann hat play()
            // die Analyse ohnehin frisch aufgesetzt.
            if (current.id != station.id || _newsBreakActive.value) return@launch
            refreshAnalyzer(current)
        }
    }

    /**
     * Reagiert auf ein Fingerprint-Ereignis aus StreamAnalyzer (siehe dessen
     * Klassen-Doc). `Match` loest sofort denselben `attemptAutoSwitch()` wie
     * ein Sprache-Treffer aus - inhaltlich identisch zu
     * `do_switch("Bekannte Werbung/Jingle erkannt")` im Docker-Projekt,
     * inklusive des dort geerbten Cooldowns (`autoSwitchPausedUntil`-Check
     * ganz oben in `attemptAutoSwitch()`). `Learned` aktualisiert nur die
     * UI-Anzeige, loest keinen Wechsel aus.
     */
    private fun handleFingerprintOutcome(outcome: FingerprintOutcome) {
        _lastFingerprintOutcome.value = outcome
        when (outcome) {
            is FingerprintOutcome.Match -> {
                _lastFingerprintMatch.value = outcome
                Log.i(
                    TAG,
                    "🔁 Bekannter Jingle/Werbespot wiedererkannt: '${outcome.label}' " +
                        "(Clip #${outcome.clipId}, ${outcome.timesSeen}x gesehen, Staerke ${outcome.matchStrength})"
                )
                // siehe Klassen-Doc (STT-Kalibrierung) + speechGateActive()-Kommentar in handleStatusForAutoSwitch()
                if (_calibrationLanguage.value == null && !speechGateActive(NewsBreakSettings.getConfig(this)) &&
                    !blockedByProtection("Jingle")
                ) {
                    attemptAutoSwitch()
                }
            }
            is FingerprintOutcome.Learned -> Unit
        }
    }

    /**
     * Fuer den "🛑 Zapping-Fehler"-Knopf: falls ein Fingerprint-Treffer
     * faelschlich einen Wechsel ausgeloest hat, wirft das den zugrunde
     * liegenden Clip wieder aus der DB - ohne das wuerde er dauerhaft weiter
     * fehlklassifiziert. Kein Rueckgaengigmachen des Wechsels selbst (der
     * Nutzer kann bei Bedarf manuell zurueckschalten) - reine
     * Datenbank-Korrektur, analog zum Docker-Projekt.
     */
    fun undoLastFingerprintMatch() {
        val match = _lastFingerprintMatch.value ?: return
        lifecycleScope.launch(Dispatchers.IO) {
            fingerprintDb.deleteClip(match.clipId)
        }
        _lastFingerprintMatch.value = null
        if (_lastFingerprintOutcome.value == match) _lastFingerprintOutcome.value = null
    }

    /**
     * Leert die gelernten Fingerprint-Clips (Knopf "🗑 Fingerprint-DB leeren").
     * Die DB begrenzt sich seit dem Phase-8-Review zwar selbst (MAX_CLIPS in
     * FingerprintDb), ein bewusster Neuanfang war aber ueberhaupt nicht
     * moeglich - `clearAll()` hatte bis dahin keinen einzigen Aufrufer
     * (Review-Befund 16, siehe SESSION.md).
     */
    suspend fun clearFingerprints(): Int {
        val deleted = withContext(Dispatchers.IO) { fingerprintDb.clearAll() }
        _lastFingerprintMatch.value = null
        _lastFingerprintOutcome.value = null
        return deleted
    }

    private fun attemptAutoSwitch() {
        val now = SystemClock.elapsedRealtime()
        if (now < autoSwitchPausedUntil) {
            Log.d(TAG, "Auto-Umschalten pausiert noch ${(autoSwitchPausedUntil - now) / 1000}s")
            return
        }

        val station = _currentStation.value ?: return
        val stations = StationRepository.activeStations()
        val currentIndex = stations.indexOfFirst { it.id == station.id }
        if (currentIndex < 0) return

        stationCooldownUntil[station.id] = now + STATION_COOLDOWN_SECONDS * 1000
        refreshLockedStationsSnapshot()

        autoSwitchAttempts++
        if (autoSwitchAttempts > stations.size) {
            Log.i(
                TAG,
                "Alle ${stations.size} Sender einmal durchprobiert, ueberall Sprache - " +
                    "Pause fuer ${AUTO_SWITCH_PAUSE_SECONDS}s statt weiter im Kreis zu springen"
            )
            autoSwitchAttempts = 0
            autoSwitchPausedUntil = now + AUTO_SWITCH_PAUSE_SECONDS * 1000
            return
        }

        val next = findNextOrEscalate(stations, currentIndex, now)
        if (next == null) {
            // Alle anderen Sender noch gesperrt (Cooldown oder tot) - dieselbe
            // Sackgasse wie "alle Sender Sprache", also dieselbe Behandlung:
            // kurze Pause. findNextOrEscalate() hat die "alle gesperrt"-
            // Eskalation (beide Maps leeren) bereits selbst einmal versucht.
            Log.i(TAG, "Alle anderen Sender noch gesperrt - Pause fuer ${AUTO_SWITCH_PAUSE_SECONDS}s")
            autoSwitchAttempts = 0
            autoSwitchPausedUntil = now + AUTO_SWITCH_PAUSE_SECONDS * 1000
            return
        }

        Log.i(TAG, "Schalte von '${station.name}' weiter zu '${next.name}'")
        play(next)
    }

    /**
     * Startet den Buffering-Timeout-Timer (neu). Aufgerufen sowohl vom
     * `playerListener` bei jedem Eintritt in `STATE_BUFFERING`, als auch
     * explizit direkt nach einer Vorwaerm-Uebernahme in `play()`, falls der
     * uebernommene Player zu dem Zeitpunkt noch buffert - ein `Player.Listener`
     * feuert `onPlaybackStateChanged` nur bei KUENFTIGEN Zustandswechseln, ein
     * bereits bestehender Zustand zum Zeitpunkt des `addListener()`-Aufrufs
     * loest ihn nicht rueckwirkend aus (siehe `play()`-Kommentar).
     */
    private fun armBufferingWatchdog() {
        // Timer neu starten statt nur einmal zu pruefen - jeder erneute
        // Eintritt in BUFFERING (auch ein Wiederanlauf mitten im Stream)
        // bekommt seine volle Frist, kein Zusammenzaehlen ueber mehrere
        // kurze Aussetzer hinweg.
        bufferingTimeoutJob?.cancel()
        bufferingTimeoutJob = lifecycleScope.launch {
            delay(BUFFERING_TIMEOUT_SECONDS * 1000)
            if (_newsBreakActive.value) {
                Log.w(TAG, "Kein Fortschritt seit ${BUFFERING_TIMEOUT_SECONDS}s - Nachrichten-Pause-Datei antwortet nicht")
                advanceNewsBreak()
            } else {
                Log.w(
                    TAG,
                    "Kein Fortschritt seit ${BUFFERING_TIMEOUT_SECONDS}s - " +
                        "'${_currentStation.value?.name}' antwortet nicht"
                )
                handlePlaybackFailure()
            }
        }
    }

    /**
     * Reagiert auf einen ExoPlayer-Fehler, einen Buffering-Timeout ODER einen
     * StreamAnalyzer-Fehler (siehe handleStatusForAutoSwitch) - der Sender
     * antwortet technisch nicht, unabhaengig vom Sprache/Musik-Inhalt. Sperrt
     * ihn fuer STATION_DEAD_LOCK_SECONDS und schaltet weiter, analog zu
     * attemptAutoSwitch(), aber mit dem eigenen Sperrgrund.
     */
    private fun handlePlaybackFailure() {
        val station = _currentStation.value ?: return
        val now = SystemClock.elapsedRealtime()

        deadUntil[station.id] = now + STATION_DEAD_LOCK_SECONDS * 1000
        refreshLockedStationsSnapshot()
        Log.w(TAG, "Sender '${station.name}' antwortet nicht - fuer ${STATION_DEAD_LOCK_SECONDS / 60} Min. aus der Rotation")

        val stations = StationRepository.activeStations()
        val currentIndex = stations.indexOfFirst { it.id == station.id }
        if (currentIndex < 0) {
            // Sender ist zwischenzeitlich deaktiviert/geloescht worden -
            // handleStationListChanged() kuemmert sich bereits darum.
            return
        }

        val next = findNextOrEscalate(stations, currentIndex, now)
        if (next != null) {
            Log.i(TAG, "Schalte weiter zu '${next.name}'")
            play(next)
        } else {
            Log.i(TAG, "Keine verfuegbaren Sender mehr - stoppe Wiedergabe")
            stopPlayback()
        }
    }

    /**
     * Prueft bei jeder Aenderung der persistenten Senderliste, ob der GERADE
     * LAUFENDE Sender noch vorhanden UND aktiviert ist - z.B. weil er gerade
     * aus der Verwaltungs-Activity heraus deaktiviert/geloescht wurde.
     * Fruehes Return bei null: sonst wuerde jede Bearbeitung eines voellig
     * UNBETEILIGTEN Senders faelschlich die Wiedergabe neu starten, waehrend
     * gerade eigentlich gestoppt ist (siehe stopPlayback()).
     */
    private fun handleStationListChanged(stations: List<Station>) {
        val current = _currentStation.value ?: return
        val stillActive = stations.any { it.id == current.id && it.enabled }
        if (stillActive) {
            // Der laufende Sender bleibt zwar aktiv, aber Reihenfolge/
            // Mitgliedschaft der Liste kann sich trotzdem geaendert haben -
            // der vorgewaermte Kandidat muss dann neu berechnet werden (play()/
            // stopPlayback() unten decken diesen Fall sonst nicht ab).
            refreshPreload()
            return
        }

        val fallback = StationRepository.activeStations().firstOrNull()
        if (fallback != null) {
            Log.i(TAG, "Senderliste geaendert, '${current.name}' nicht mehr aktiv - schalte auf '${fallback.name}'")
            play(fallback)
        } else {
            Log.i(TAG, "Senderliste geaendert, keine aktiven Sender mehr - stoppe Wiedergabe")
            stopPlayback()
        }
    }

    private fun isLocked(stationId: String, now: Long): Boolean {
        val cooldownUntil = stationCooldownUntil[stationId] ?: 0L
        val deadLockUntil = deadUntil[stationId] ?: 0L
        return now < cooldownUntil || now < deadLockUntil
    }

    /** Naechster Sender im Ring ab currentIndex (exklusiv), der aktuell durch KEINEN der beiden Gruende gesperrt ist. */
    private fun nextAvailableStation(stations: List<Station>, currentIndex: Int, now: Long): Station? {
        for (offset in 1..stations.size) {
            val candidate = stations[(currentIndex + offset) % stations.size]
            if (!isLocked(candidate.id, now)) return candidate
        }
        return null
    }

    /**
     * Wie nextAvailableStation(), aber mit der "alle gesperrt"-Eskalation:
     * findet sich kein verfuegbarer Sender, WEIL wirklich jeder aktive Sender
     * gerade durch Cooldown ODER Tot-Sperre ausgeschlossen ist, werden BEIDE
     * Sperrlisten geleert und einmal neu versucht - wie dead_until.clear()
     * im Docker-Projekt, statt in einer Runde aus lauter uebersprungenen
     * Kandidaten haengenzubleiben.
     */
    private fun findNextOrEscalate(stations: List<Station>, currentIndex: Int, now: Long): Station? {
        nextAvailableStation(stations, currentIndex, now)?.let { return it }

        val allLocked = stations.isNotEmpty() && stations.all { isLocked(it.id, now) }
        if (!allLocked) return null

        Log.w(TAG, "Alle ${stations.size} aktiven Sender gesperrt - hebe beide Sperrlisten auf und probiere erneut")
        stationCooldownUntil.clear()
        deadUntil.clear()
        refreshLockedStationsSnapshot()
        return nextAvailableStation(stations, currentIndex, now)
    }

    private fun refreshLockedStationsSnapshot() {
        val now = SystemClock.elapsedRealtime()
        val snapshot = mutableMapOf<String, StationLockReason>()
        // DEAD zuerst eingetragen, damit es im (seltenen) Fall einer
        // Doppel-Sperre denselben Sender-Eintrag gewinnt - dringlicher als
        // ein Sprache-Cooldown.
        deadUntil.forEach { (id, until) -> if (now < until) snapshot[id] = StationLockReason.DEAD }
        stationCooldownUntil.forEach { (id, until) ->
            if (now < until) snapshot.putIfAbsent(id, StationLockReason.SPEECH_COOLDOWN)
        }
        _lockedStations.value = snapshot
        // Deckt ALLE Aufrufer dieser Funktion ab (manualPlay, attemptAutoSwitch,
        // handlePlaybackFailure, die MUSIC-Freigabe, die Eskalation oben, das
        // Aufraeumen in stopPlayback()) - der vorgewaermte Kandidat haengt von
        // genau diesen Sperren ab, siehe refreshPreload().
        refreshPreload()
    }

    private fun startForegroundNotification(stationName: String) {
        val notification = NotificationCompat.Builder(this, NOTIFICATION_CHANNEL_ID)
            .setContentTitle(getString(R.string.app_name))
            .setContentText(getString(R.string.notification_playing, stationName))
            .setSmallIcon(R.drawable.ic_notification)
            .setOngoing(true)
            .build()

        // ServiceCompat.startForeground kapselt die Versionsunterschiede selbst
        // (foregroundServiceType wird vor API 29 intern ignoriert).
        ServiceCompat.startForeground(
            this,
            NOTIFICATION_ID,
            notification,
            ServiceInfo.FOREGROUND_SERVICE_TYPE_MEDIA_PLAYBACK
        )
    }

    private fun createNotificationChannel() {
        val manager = getSystemService(NotificationManager::class.java)
        val channel = NotificationChannel(
            NOTIFICATION_CHANNEL_ID,
            getString(R.string.notification_channel_name),
            NotificationManager.IMPORTANCE_LOW
        )
        manager.createNotificationChannel(channel)
    }

    override fun onDestroy() {
        bufferingTimeoutJob?.cancel()
        newsBreakTickerJob?.cancel()
        analyzerRetryJob?.cancel()
        stopAdSkipPrebuffer()
        analyzer.stop()
        player?.release()
        player = null
        clearPreload()
        fingerprintDb.close()
        voskModelCache.clear()
        super.onDestroy()
    }
}
