// Copyright (C) 2026 RadioSabbelNich
// This program is free software: you can redistribute it and/or modify
// it under the terms of the GNU General Public License version 3 (or
// later), as published by the Free Software Foundation. See LICENSE.

package com.radiozapper.mvp

import android.Manifest
import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.content.ServiceConnection
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.os.IBinder
import android.provider.Settings
import android.widget.Toast
import androidx.activity.result.contract.ActivityResultContracts
import androidx.appcompat.app.AlertDialog
import androidx.appcompat.app.AppCompatActivity
import androidx.core.content.ContextCompat
import androidx.documentfile.provider.DocumentFile
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.lifecycleScope
import androidx.lifecycle.repeatOnLifecycle
import com.radiozapper.mvp.databinding.ActivityMainBinding
import com.radiozapper.mvp.databinding.ItemStationBinding
import com.radiozapper.mvp.fingerprint.FingerprintOutcome
import com.radiozapper.mvp.logbook.LogbookActivity
import com.radiozapper.mvp.databinding.DialogManualTitleBinding
import com.radiozapper.mvp.marks.MarkSettings
import com.radiozapper.mvp.marks.isGerman
import com.radiozapper.mvp.marks.parseManualTitle
import com.radiozapper.mvp.marks.songKey
import com.radiozapper.mvp.model.Station
import com.radiozapper.mvp.model.StationRepository
import com.radiozapper.mvp.nowplaying.ReleaseInfo
import com.radiozapper.mvp.nowplaying.TitleSettings
import com.radiozapper.mvp.nowplaying.songInfoLookup
import com.radiozapper.mvp.newsbreak.NewsBreakSettings
import com.radiozapper.mvp.playback.NowPlaying
import com.radiozapper.mvp.protection.MAX_MINUTES_RANGE
import com.radiozapper.mvp.protection.ProtectionSettings
import com.radiozapper.mvp.protection.parseArtists
import com.radiozapper.mvp.playback.PlaybackService
import com.radiozapper.mvp.playback.PlaybackStatus
import com.radiozapper.mvp.playback.StationLockReason
import com.radiozapper.mvp.station.StationManagementActivity
import com.radiozapper.mvp.stt.SttSettingsActivity
import com.radiozapper.mvp.update.UpdateManager
import com.radiozapper.mvp.update.UpdateState
import kotlinx.coroutines.Job
import kotlinx.coroutines.launch

class MainActivity : AppCompatActivity() {

    private lateinit var binding: ActivityMainBinding
    private lateinit var updateManager: UpdateManager

    private var playbackService: PlaybackService? = null
    private var serviceBound = false
    private var pendingStation: Station? = null
    private var statusJob: Job? = null
    private var currentStationJob: Job? = null
    private var lockedStationsJob: Job? = null
    private var speechRatioJob: Job? = null
    private var newsBreakActiveJob: Job? = null
    private var newsBreakFileNameJob: Job? = null
    private var fingerprintOutcomeJob: Job? = null
    private var fingerprintMatchJob: Job? = null
    private var nowPlayingJob: Job? = null

    // Album/Jahr zum angezeigten Song (siehe updateReleaseLine()).
    private var releaseKey: Triple<String, String, Boolean>? = null
    private var releaseInfo: ReleaseInfo? = null
    private var releaseJob: Job? = null
    private var latestNowPlaying = NowPlaying()
    private var sttModelMissingJob: Job? = null
    private var analyzerErrorJob: Job? = null
    private var calibrationJob: Job? = null
    private var lockedStations: Map<String, StationLockReason> = emptyMap()

    // Zwei Ursachen, ein Hinweisfeld (siehe renderAnalysisHint()).
    private var latestMissingModelLanguage: String? = null
    private var latestAnalyzerError: String? = null

    // Fuer die kombinierte "Läuft: ..."-Anzeige (siehe renderCurrentDisplay()) -
    // currentStation und newsBreakActive/newsBreakFileName sind drei getrennte
    // StateFlows des Service, aber am Ende ein einziges Textfeld.
    private var latestStation: Station? = null
    private var latestNewsBreakActive = false
    private var latestNewsBreakFileName: String? = null

    private val requestNotificationPermission =
        registerForActivityResult(ActivityResultContracts.RequestPermission()) { /* Ablehnung: Notification bleibt einfach aus */ }

    /** SAF-Ordnerauswahl fuer die Nachrichten-Pause (siehe newsbreak/NewsBreakSettings.kt). */
    private val openNewsBreakFolder = registerForActivityResult(ActivityResultContracts.OpenDocumentTree()) { uri ->
        if (uri != null) {
            NewsBreakSettings.setFolderUri(this, uri)
            renderNewsBreakFolderStatus()
        }
    }

    private val connection = object : ServiceConnection {
        override fun onServiceConnected(name: ComponentName?, binder: IBinder?) {
            val service = (binder as PlaybackService.LocalBinder).service
            playbackService = service
            serviceBound = true

            pendingStation?.let { station ->
                startPlayback(service, station)
                pendingStation = null
            }

            statusJob?.cancel()
            statusJob = lifecycleScope.launch {
                service.status.collect { status ->
                    renderStatus(status)
                }
            }

            // Beobachtet den Sender direkt vom Service statt ihn nur beim eigenen
            // Play-Klick lokal zu setzen - sonst wuerde die Anzeige beim
            // automatischen Umschalten (siehe PlaybackService) auf dem alten
            // Sendernamen stehenbleiben.
            currentStationJob?.cancel()
            currentStationJob = lifecycleScope.launch {
                service.currentStation.collect { station ->
                    latestStation = station
                    renderCurrentDisplay()
                }
            }

            // "current" bleibt waehrend einer Nachrichten-Pause bewusst der
            // pausierte Sender (siehe PlaybackService-Klassen-Doc) - die beiden
            // eigenen Flows hier ueberschreiben die Anzeige nur oberflaechlich.
            newsBreakActiveJob?.cancel()
            newsBreakActiveJob = lifecycleScope.launch {
                service.newsBreakActive.collect { active ->
                    latestNewsBreakActive = active
                    renderCurrentDisplay()
                    if (active) binding.statusText.text = "" // sonst stuende irrefuehrend "Gestoppt" da (analyzer.stop())
                    // Nur waehrend einer laufenden Pause sinnvoll - sonst
                    // gibt es keine "andere MP3", die dieser Knopf waehlen
                    // koennte (siehe PlaybackService.manualNewsBreakSkip()).
                    binding.newsBreakSkipButton.isEnabled = active
                }
            }
            newsBreakFileNameJob?.cancel()
            newsBreakFileNameJob = lifecycleScope.launch {
                service.newsBreakFileName.collect { fileName ->
                    latestNewsBreakFileName = fileName
                    renderCurrentDisplay()
                }
            }

            // Reiner Anstoss fuer einen Re-Render der bestehenden Play-Liste
            // (siehe renderStationRows()) - kein eigener Aufbau hier, sonst
            // gaebe es zwei Stellen, die dieselben Zeilen erzeugen.
            lockedStationsJob?.cancel()
            lockedStationsJob = lifecycleScope.launch {
                service.lockedStations.collect { locked ->
                    lockedStations = locked
                    renderStationRows(StationRepository.stations.value)
                }
            }

            speechRatioJob?.cancel()
            speechRatioJob = lifecycleScope.launch {
                service.speechRatio.collect { ratio -> renderBullshitometer(ratio) }
            }

            fingerprintOutcomeJob?.cancel()
            fingerprintOutcomeJob = lifecycleScope.launch {
                service.lastFingerprintOutcome.collect { outcome -> renderFingerprintChip(outcome) }
            }
            fingerprintMatchJob?.cancel()
            fingerprintMatchJob = lifecycleScope.launch {
                service.lastFingerprintMatch.collect { match ->
                    binding.zappingErrorButton.visibility = if (match != null) android.view.View.VISIBLE else android.view.View.GONE
                }
            }

            nowPlayingJob?.cancel()
            nowPlayingJob = lifecycleScope.launch {
                service.nowPlaying.collect { nowPlaying ->
                    latestNowPlaying = nowPlaying
                    renderTitleLines()
                }
            }

            // Sprache, fuer die kein Vosk-Modell heruntergeladen ist (siehe
            // PlaybackService.play() - loest dort einen Passthrough OHNE
            // Analyse aus, nicht sichtbar ohne diesen Hinweis).
            sttModelMissingJob?.cancel()
            sttModelMissingJob = lifecycleScope.launch {
                service.sttModelMissing.collect { language ->
                    latestMissingModelLanguage = language
                    renderAnalysisHint()
                }
            }

            // Analyse gestoppt, Wiedergabe laeuft weiter (siehe
            // PlaybackService.handleAnalyzerError()) - frueher sperrte genau
            // dieser Fall den Sender stillschweigend als "tot".
            analyzerErrorJob?.cancel()
            analyzerErrorJob = lifecycleScope.launch {
                service.analyzerError.collect { message ->
                    latestAnalyzerError = message
                    renderAnalysisHint()
                }
            }

            // Laufende Kalibrierung (siehe PlaybackService.calibrationLanguage).
            calibrationJob?.cancel()
            calibrationJob = lifecycleScope.launch {
                service.calibrationLanguage.collect { language ->
                    if (language != null) {
                        binding.calibrationActiveText.text = getString(R.string.calibration_active_hint, language)
                        binding.calibrationActiveText.visibility = android.view.View.VISIBLE
                    } else {
                        binding.calibrationActiveText.visibility = android.view.View.GONE
                    }
                }
            }
        }

        override fun onServiceDisconnected(name: ComponentName?) {
            playbackService = null
            serviceBound = false
            statusJob?.cancel()
            currentStationJob?.cancel()
            lockedStationsJob?.cancel()
            speechRatioJob?.cancel()
            newsBreakActiveJob?.cancel()
            newsBreakFileNameJob?.cancel()
            fingerprintOutcomeJob?.cancel()
            fingerprintMatchJob?.cancel()
            nowPlayingJob?.cancel()
            sttModelMissingJob?.cancel()
            analyzerErrorJob?.cancel()
            calibrationJob?.cancel()
            lockedStations = emptyMap()
        }
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        binding = ActivityMainBinding.inflate(layoutInflater)
        setContentView(binding.root)

        // Zeigt sichtbar, welcher Build installiert ist (siehe BuildConfig.BUILD_TIME-
        // Kommentar in app/build.gradle.kts) - sonst nicht von aussen unterscheidbar,
        // ob z.B. der Auto-Switch-Fix schon installiert ist oder nur noch eine
        // aeltere APK laeuft.
        binding.buildTimeText.text = getString(R.string.build_time, BuildConfig.BUILD_TIME)

        updateManager = UpdateManager(applicationContext)

        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            requestNotificationPermission.launch(Manifest.permission.POST_NOTIFICATIONS)
        }

        observeStations()
        observeUpdateState()

        binding.logbookButton.setOnClickListener {
            startActivity(Intent(this, LogbookActivity::class.java))
        }

        binding.manageStationsButton.setOnClickListener {
            startActivity(Intent(this, StationManagementActivity::class.java))
        }

        binding.manageSttLanguagesButton.setOnClickListener {
            startActivity(Intent(this, SttSettingsActivity::class.java))
        }

        // Update-Server-Adresse bewusst NICHT hartcodiert (siehe UpdateManager.kt) -
        // wer die APK weitergibt, hat vermutlich nicht denselben Tailscale-Zugriff
        // wie der Entwickler. Vorbelegt mit dem aktuellen Default/gespeicherten Wert,
        // per Textfeld jederzeit ohne Rebuild aenderbar.
        binding.updateServerUrlInput.setText(updateManager.getBaseUrl())
        binding.saveUpdateServerButton.setOnClickListener {
            updateManager.setBaseUrl(binding.updateServerUrlInput.text.toString())
            binding.updateServerUrlInput.setText(updateManager.getBaseUrl())
            binding.updateStatusText.text = getString(R.string.update_server_saved)
        }

        binding.showTitlesCheckbox.isChecked = TitleSettings.isShown(this)
        binding.showTitlesCheckbox.setOnCheckedChangeListener { _, isChecked ->
            TitleSettings.setShown(this, isChecked)
            renderTitleLines()
        }
        binding.showReleaseCheckbox.isChecked = TitleSettings.isReleaseInfoShown(this)
        binding.showReleaseCheckbox.setOnCheckedChangeListener { _, isChecked ->
            TitleSettings.setReleaseInfoShown(this, isChecked)
            renderTitleLines()
        }

        binding.skipGermanCheckbox.isChecked = MarkSettings.isSkipGerman(this)
        binding.skipGermanCheckbox.setOnCheckedChangeListener { _, isChecked ->
            MarkSettings.setSkipGerman(this, isChecked)
        }
        binding.germanButton.setOnClickListener {
            val song = latestNowPlaying.song ?: return@setOnClickListener
            val german = isGerman(song) { MarkSettings.germanMark(this, it) }
            MarkSettings.setGermanMark(this, songKey(song.artist, song.title), !german)
            renderTitleLines()
        }
        binding.manualTitleButton.setOnClickListener { showManualTitleDialog() }

        setupProtectionSection()

        binding.stopButton.setOnClickListener {
            // Sender-/Statusanzeige aktualisiert sich selbst ueber die
            // currentStation-/status-Flows des Service (siehe onServiceConnected).
            playbackService?.stopPlayback()
        }

        binding.zapButton.setOnClickListener {
            playbackService?.manualSkip()
        }

        binding.newsBreakSkipButton.setOnClickListener {
            playbackService?.manualNewsBreakSkip()
        }

        binding.zappingErrorButton.setOnClickListener {
            playbackService?.undoLastFingerprintMatch()
        }

        binding.clearFingerprintsButton.setOnClickListener { confirmClearFingerprints() }

        setupNewsBreakSection()
    }

    /**
     * Vorbelegt mit dem gespeicherten/Default-Zustand (siehe
     * NewsBreakSettings), jede Aenderung speichert sofort - gleiches Muster
     * wie die Update-Server-Sektion oben.
     */
    private fun setupNewsBreakSection() {
        val cfg = NewsBreakSettings.getConfig(this)
        binding.newsBreakEnabledCheckbox.isChecked = cfg.enabled
        binding.newsBreakEnabledCheckbox.setOnCheckedChangeListener { _, checked ->
            NewsBreakSettings.setEnabled(this, checked)
        }
        binding.newsBreakWindowMinutesInput.setText(cfg.windowMinutes.toString())
        renderNewsBreakFolderStatus()

        binding.newsBreakFolderButton.setOnClickListener {
            openNewsBreakFolder.launch(null)
        }

        binding.saveNewsBreakWindowButton.setOnClickListener {
            val minutes = binding.newsBreakWindowMinutesInput.text.toString().toDoubleOrNull()
            if (minutes == null || minutes <= 0) {
                Toast.makeText(this, R.string.news_break_window_invalid, Toast.LENGTH_SHORT).show()
                return@setOnClickListener
            }
            NewsBreakSettings.setWindowMinutes(this, minutes)
            Toast.makeText(this, getString(R.string.news_break_window_saved, minutes.toString()), Toast.LENGTH_SHORT).show()
        }

        // Sprache-Gate (siehe PlaybackService.speechGateActive()).
        binding.newsBreakSpeechGateCheckbox.isChecked = cfg.requireSpeechInWindow
        binding.newsBreakSpeechGateCheckbox.setOnCheckedChangeListener { _, checked ->
            NewsBreakSettings.setRequireSpeechInWindow(this, checked)
        }
        binding.newsBreakSpeechGateWindowMinutesInput.setText(cfg.speechGateWindowMinutes.toString())
        binding.newsBreakSpeechGateStreakSecondsInput.setText(cfg.speechGateStreakSeconds.toString())
        binding.saveNewsBreakSpeechGateButton.setOnClickListener {
            val minutes = binding.newsBreakSpeechGateWindowMinutesInput.text.toString().toDoubleOrNull()
            val streakSeconds = binding.newsBreakSpeechGateStreakSecondsInput.text.toString().toDoubleOrNull()
            if (minutes == null || minutes <= 0 || streakSeconds == null || streakSeconds <= 0) {
                Toast.makeText(this, R.string.news_break_speech_gate_invalid, Toast.LENGTH_SHORT).show()
                return@setOnClickListener
            }
            NewsBreakSettings.setSpeechGateWindowMinutes(this, minutes)
            NewsBreakSettings.setSpeechGateStreakSeconds(this, streakSeconds)
            Toast.makeText(
                this,
                getString(R.string.news_break_speech_gate_saved, minutes.toString(), streakSeconds.toString()),
                Toast.LENGTH_SHORT,
            ).show()
        }

        // Werbeblock-Vorbuffering (siehe playback/AdSkipPrebuffer.kt).
        binding.newsBreakAdSkipCheckbox.isChecked = cfg.adPrebufferEnabled
        binding.newsBreakAdSkipCheckbox.setOnCheckedChangeListener { _, checked ->
            NewsBreakSettings.setAdPrebufferEnabled(this, checked)
        }
        binding.newsBreakAdSkipLeadSecondsInput.setText(cfg.adPrebufferLeadSeconds.toString())
        binding.saveNewsBreakAdSkipButton.setOnClickListener {
            val leadSeconds = binding.newsBreakAdSkipLeadSecondsInput.text.toString().toDoubleOrNull()
            if (leadSeconds == null || leadSeconds <= 0) {
                Toast.makeText(this, R.string.news_break_ad_skip_invalid, Toast.LENGTH_SHORT).show()
                return@setOnClickListener
            }
            NewsBreakSettings.setAdPrebufferLeadSeconds(this, leadSeconds)
            Toast.makeText(this, getString(R.string.news_break_ad_skip_saved, leadSeconds.toString()), Toast.LENGTH_SHORT).show()
        }
    }

    private fun renderNewsBreakFolderStatus() {
        val uri = NewsBreakSettings.getFolderUri(this)
        binding.newsBreakFolderStatusText.text = if (uri != null) {
            val name = DocumentFile.fromTreeUri(this, uri)?.name ?: uri.lastPathSegment ?: uri.toString()
            getString(R.string.news_break_folder_selected, name)
        } else {
            getString(R.string.news_break_no_folder)
        }
    }

    /**
     * Ein Hinweisfeld fuer beide Gruende, aus denen gerade keine Analyse
     * laeuft: fehlendes Modell (Vorrang, weil konkret behebbar) oder ein
     * Analyse-Fehler. Beides betrifft NUR die Erkennung - die Wiedergabe
     * laeuft in beiden Faellen normal weiter (siehe PlaybackService).
     */
    private fun renderAnalysisHint() {
        val missing = latestMissingModelLanguage
        val error = latestAnalyzerError
        when {
            missing != null -> {
                binding.sttModelMissingText.text = getString(R.string.stt_model_missing, missing)
                binding.sttModelMissingText.visibility = android.view.View.VISIBLE
            }
            error != null -> {
                binding.sttModelMissingText.text = getString(R.string.analyzer_error, error)
                binding.sttModelMissingText.visibility = android.view.View.VISIBLE
            }
            else -> binding.sttModelMissingText.visibility = android.view.View.GONE
        }
    }

    /** "Läuft: ..."-Text: waehrend einer Nachrichten-Pause die MP3, sonst der normale Sendername. Kein Live-Countdown (reiner Kosmetik-Tick, siehe Bullshitometer-Begruendung). */
    private fun setupProtectionSection() {
        val config = ProtectionSettings.get(this)
        binding.protectionCheckbox.isChecked = config.enabled
        binding.protectionCheckbox.setOnCheckedChangeListener { _, isChecked ->
            ProtectionSettings.setEnabled(this, isChecked)
        }
        binding.protectionArtistsInput.setText(config.artists.joinToString("\n"))
        binding.protectionMinutesInput.setText(config.maxMinutes.toString())
        binding.saveProtectionButton.setOnClickListener {
            val minutes = binding.protectionMinutesInput.text.toString().toIntOrNull()
            if (minutes == null || minutes !in MAX_MINUTES_RANGE) {
                Toast.makeText(this, R.string.protection_invalid_minutes, Toast.LENGTH_SHORT).show()
                return@setOnClickListener
            }
            val artists = parseArtists(binding.protectionArtistsInput.text.toString())
            ProtectionSettings.setList(this, artists, minutes)
            binding.protectionArtistsInput.setText(artists.joinToString("\n"))
            Toast.makeText(this, R.string.protection_saved, Toast.LENGTH_SHORT).show()
        }
    }

    /** Zeile 1: roher Sendertext, Zeile 2: erkannter Song - wie im Web-Interface. */
    private fun renderTitleLines() {
        val shown = TitleSettings.isShown(this) && latestStation != null && !latestNewsBreakActive
        val visibility = if (shown) android.view.View.VISIBLE else android.view.View.GONE
        binding.radioTextLine.visibility = visibility
        binding.songLine.visibility = visibility
        binding.radioTextLine.text = getString(R.string.title_line_radio, latestNowPlaying.radioText ?: "–")
        binding.songLine.text = latestNowPlaying.song?.let { getString(R.string.title_line_song, it.text) }
            ?: getString(R.string.title_line_unknown)
        // Ohne Titelanzeige gibt es nichts, wozu Album und Jahr gehören könnten.
        binding.showReleaseCheckbox.isEnabled = TitleSettings.isShown(this)
        updateReleaseLine(shown)

        // Knöpfe nur, wenn es etwas zu benennen oder zu markieren gibt.
        val raw = latestNowPlaying.radioText
        val song = latestNowPlaying.song
        binding.titleButtons.visibility = if (shown && raw != null) android.view.View.VISIBLE else android.view.View.GONE
        binding.germanButton.visibility = if (song != null) android.view.View.VISIBLE else android.view.View.GONE
        if (song != null) {
            val german = isGerman(song) { MarkSettings.germanMark(this, it) }
            binding.germanButton.setText(if (german) R.string.btn_not_german else R.string.btn_german)
        }
        val named = raw != null && MarkSettings.manualTitle(this, raw) != null
        binding.manualTitleButton.setText(if (named) R.string.btn_edit_title else R.string.btn_name_title)
    }

    /** Die Angaben gelten für den Sendertext, der beim Öffnen lief. */
    private fun showManualTitleDialog() {
        val raw = latestNowPlaying.radioText ?: return
        val existing = MarkSettings.manualTitle(this, raw)
        val song = latestNowPlaying.song
        val view = DialogManualTitleBinding.inflate(layoutInflater)
        view.manualHint.text = getString(R.string.manual_hint, raw)
        view.manualArtistInput.setText(existing?.artist ?: song?.artist ?: "")
        view.manualTitleInput.setText(existing?.title ?: song?.title ?: "")
        view.manualYearInput.setText(existing?.year?.toString() ?: "")
        val builder = AlertDialog.Builder(this)
            .setView(view.root)
            .setPositiveButton(R.string.manual_save, null)
            .setNegativeButton(android.R.string.cancel, null)
        if (existing != null) {
            builder.setNeutralButton(R.string.manual_remove) { _, _ -> saveManualTitle(raw, null) }
        }
        val dialog = builder.show()
        // Eigener Listener, damit der Dialog bei falscher Eingabe offen bleibt.
        dialog.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener {
            val manual = parseManualTitle(
                view.manualArtistInput.text.toString(),
                view.manualTitleInput.text.toString(),
                view.manualYearInput.text.toString(),
            )
            if (manual == null) {
                Toast.makeText(this, R.string.manual_invalid, Toast.LENGTH_SHORT).show()
            } else {
                saveManualTitle(raw, manual)
                dialog.dismiss()
            }
        }
    }

    private fun saveManualTitle(raw: String, manual: com.radiozapper.mvp.marks.ManualTitle?) {
        MarkSettings.setManualTitle(this, raw, manual)
        playbackService?.refreshTitle()
        renderTitleLines()
    }

    /** Fragt nur bei einem neuen, sichtbaren Song nach; der alte Abruf wird abgebrochen. */
    private fun updateReleaseLine(titlesShown: Boolean) {
        val manualYear = latestNowPlaying.manualYear
        val song = latestNowPlaying.song?.takeIf {
            titlesShown && manualYear == null && TitleSettings.isReleaseInfoShown(this)
        }
        val key = song?.let { Triple(it.artist, it.title, !it.orderCertain) }
        if (key != releaseKey) {
            releaseKey = key
            releaseInfo = null
            releaseJob?.cancel()
            releaseJob = key?.let { (artist, title, orderUncertain) ->
                lifecycleScope.launch {
                    releaseInfo = songInfoLookup.get(artist, title, orderUncertain)
                    renderReleaseLine()
                }
            }
        }
        renderReleaseLine()
    }

    private fun renderReleaseLine() {
        val manualYear = latestNowPlaying.manualYear?.takeIf { binding.songLine.visibility == android.view.View.VISIBLE }
        val info = manualYear?.let { ReleaseInfo(null, it) } ?: releaseInfo
        binding.releaseLine.visibility = if (info != null) android.view.View.VISIBLE else android.view.View.GONE
        if (info == null) return
        binding.releaseLine.text = info.album?.let { getString(R.string.release_line_album, it, info.year) }
            ?: getString(R.string.release_line_year, info.year)
    }

    private fun renderCurrentDisplay() {
        renderTitleLines()
        binding.currentStationText.text = if (latestNewsBreakActive) {
            getString(R.string.news_break_now_playing, latestNewsBreakFileName ?: "")
        } else {
            latestStation?.name ?: getString(R.string.current_station_none)
        }
    }

    override fun onStart() {
        super.onStart()
        bindService(Intent(this, PlaybackService::class.java), connection, Context.BIND_AUTO_CREATE)
    }

    override fun onStop() {
        super.onStop()
        if (serviceBound) {
            unbindService(connection)
            serviceBound = false
        }
        statusJob?.cancel()
        currentStationJob?.cancel()
        lockedStationsJob?.cancel()
        speechRatioJob?.cancel()
        newsBreakActiveJob?.cancel()
        newsBreakFileNameJob?.cancel()
        fingerprintOutcomeJob?.cancel()
        fingerprintMatchJob?.cancel()
        sttModelMissingJob?.cancel()
        analyzerErrorJob?.cancel()
        calibrationJob?.cancel()
    }

    /**
     * Ersetzt das frueher einmalige setupStationRows() - die Senderliste ist
     * jetzt persistent und aus der Verwaltungs-Activity heraus aenderbar,
     * die Zeilen muessen sich also bei jeder Aenderung neu aufbauen. Volles
     * removeAllViews()+neu-Aufbauen statt RecyclerView/DiffUtil, weil die
     * Datenmenge klein bleibt (siehe android-app/README.md) - kein Grund fuer
     * eine neue Dependency. Zeigt nur aktivierte Sender (deaktivierte gehoeren
     * per Definition nicht in eine Play-Liste), Kategorien werden hier NICHT
     * gruppiert - das ist Aufgabe der Verwaltungs-Activity.
     */
    private fun observeStations() {
        lifecycleScope.launch {
            repeatOnLifecycle(Lifecycle.State.STARTED) {
                StationRepository.stations.collect { renderStationRows(it) }
            }
        }
    }

    private fun renderStationRows(stations: List<Station>) {
        binding.stationsContainer.removeAllViews()
        stations.filter { it.enabled }.sortedBy { it.name.lowercase() }.forEach { station ->
            val row = ItemStationBinding.inflate(layoutInflater, binding.stationsContainer, false)
            row.stationNameText.text = station.name
            when (lockedStations[station.id]) {
                StationLockReason.SPEECH_COOLDOWN -> {
                    row.lockReasonText.text = getString(R.string.lock_reason_speech)
                    row.lockReasonText.visibility = android.view.View.VISIBLE
                }
                StationLockReason.DEAD -> {
                    row.lockReasonText.text = getString(R.string.lock_reason_dead)
                    row.lockReasonText.visibility = android.view.View.VISIBLE
                }
                null -> row.lockReasonText.visibility = android.view.View.GONE
            }
            row.playButton.setOnClickListener { onPlayClicked(station) }
            binding.stationsContainer.addView(row.root)
        }
    }

    private fun onPlayClicked(station: Station) {
        ContextCompat.startForegroundService(this, Intent(this, PlaybackService::class.java))
        val service = playbackService
        if (service != null) {
            startPlayback(service, station)
        } else {
            // Bindung laeuft noch (App-Start) - onServiceConnected holt das nach.
            pendingStation = station
        }
    }

    private fun startPlayback(service: PlaybackService, station: Station) {
        // manualPlay() statt play(): explizite Nutzerwahl hebt eine eventuelle
        // Sperre (Sprache-Cooldown ODER Watchdog) fuer diesen Sender auf, siehe
        // PlaybackService-Klassen-Doc.
        service.manualPlay(station)
    }

    private fun renderStatus(status: PlaybackStatus) {
        binding.statusText.text = when (status) {
            PlaybackStatus.IDLE -> getString(R.string.status_idle)
            PlaybackStatus.CONNECTING -> getString(R.string.status_connecting)
            PlaybackStatus.SPEECH -> getString(R.string.status_speech)
            PlaybackStatus.MUSIC -> getString(R.string.status_music)
            PlaybackStatus.ERROR -> getString(R.string.status_error)
        }
    }

    /**
     * "🤥 Bullshitometer" analog zum Web-Interface (webui.py): Rohwert VOR der
     * Hysterese (StreamAnalyzer.speechRatio) als Balken gruen (Musik) -> rot
     * (Sprache), exakt derselbe Farbverlauf (hue 120 -> 0) wie dort. null
     * (idle/noch kein volles Fenster) zeigt einen leeren, eingefrorenen Balken.
     */
    private fun renderBullshitometer(ratio: Double?) {
        if (ratio == null) {
            binding.bsMeterBar.progress = 0
            binding.bsMeterPercentText.text = getString(R.string.bs_meter_off)
            return
        }
        val pct = (ratio * 100).toInt().coerceIn(0, 100)
        binding.bsMeterBar.progress = pct
        binding.bsMeterPercentText.text = getString(R.string.bs_meter_pct, pct)
        val hue = (120 - pct * 1.2).coerceAtLeast(0.0).toFloat()
        binding.bsMeterBar.progressTintList = android.content.res.ColorStateList.valueOf(hslToColor(hue, 0.70f, 0.45f))
    }

    /** Rueckfrage vor dem Leeren - die gelernten Clips sind Betriebsdaten mehrerer Stunden Laufzeit, kein Wegwerfzustand. */
    private fun confirmClearFingerprints() {
        val service = playbackService ?: return
        AlertDialog.Builder(this)
            .setTitle(R.string.fp_clear_confirm_title)
            .setMessage(R.string.fp_clear_confirm_message)
            .setPositiveButton(R.string.btn_clear_fingerprints) { _, _ ->
                lifecycleScope.launch {
                    val deleted = service.clearFingerprints()
                    Toast.makeText(this@MainActivity, getString(R.string.fp_cleared, deleted), Toast.LENGTH_SHORT).show()
                }
            }
            .setNegativeButton(R.string.btn_cancel, null)
            .show()
    }

    /** "🔎 Fingerprint"-Chip analog zum Web-Interface: letztes Ereignis (Match/Learned) oder "–", solange noch nichts passiert ist. */
    private fun renderFingerprintChip(outcome: FingerprintOutcome?) {
        binding.fingerprintChipText.text = when (outcome) {
            null -> getString(R.string.fp_chip_off)
            is FingerprintOutcome.Match -> getString(R.string.fp_chip_match, outcome.label, outcome.timesSeen)
            is FingerprintOutcome.Learned -> getString(R.string.fp_chip_learned)
        }
    }

    /** Android kennt nur HSV, keine HSL-Konvertierung - eigene Umrechnung fuer denselben Farbverlauf wie im Web. */
    private fun hslToColor(hue: Float, saturation: Float, lightness: Float): Int {
        val c = (1 - kotlin.math.abs(2 * lightness - 1)) * saturation
        val x = c * (1 - kotlin.math.abs((hue / 60f) % 2 - 1))
        val m = lightness - c / 2
        val (r1, g1, b1) = when {
            hue < 60 -> Triple(c, x, 0f)
            hue < 120 -> Triple(x, c, 0f)
            hue < 180 -> Triple(0f, c, x)
            hue < 240 -> Triple(0f, x, c)
            hue < 300 -> Triple(x, 0f, c)
            else -> Triple(c, 0f, x)
        }
        val r = ((r1 + m) * 255).toInt().coerceIn(0, 255)
        val g = ((g1 + m) * 255).toInt().coerceIn(0, 255)
        val b = ((b1 + m) * 255).toInt().coerceIn(0, 255)
        return android.graphics.Color.rgb(r, g, b)
    }

    /**
     * Ein einziger Button, dessen Beschriftung/Aktion sich mit dem
     * UpdateState mitdreht (suchen -> laden -> installieren) statt drei
     * getrennter Buttons - bewusst minimal, siehe restlicher UI-Ansatz.
     */
    private fun observeUpdateState() {
        lifecycleScope.launch {
            repeatOnLifecycle(Lifecycle.State.STARTED) {
                updateManager.state.collect { state -> renderUpdateState(state) }
            }
        }
    }

    private fun renderUpdateState(state: UpdateState) {
        when (state) {
            is UpdateState.Idle -> {
                binding.updateStatusText.text = ""
                binding.updateButton.text = getString(R.string.btn_check_update)
                binding.updateButton.isEnabled = true
                binding.updateButton.setOnClickListener { lifecycleScope.launch { updateManager.checkForUpdate() } }
            }

            is UpdateState.Checking -> {
                binding.updateStatusText.text = getString(R.string.update_checking)
                binding.updateButton.isEnabled = false
            }

            is UpdateState.UpToDate -> {
                binding.updateStatusText.text = getString(R.string.update_up_to_date)
                binding.updateButton.text = getString(R.string.btn_check_update)
                binding.updateButton.isEnabled = true
                binding.updateButton.setOnClickListener { lifecycleScope.launch { updateManager.checkForUpdate() } }
            }

            is UpdateState.Available -> {
                binding.updateStatusText.text = getString(R.string.update_available, state.buildTime)
                binding.updateButton.text = getString(R.string.btn_download_update)
                binding.updateButton.isEnabled = true
                binding.updateButton.setOnClickListener { lifecycleScope.launch { updateManager.downloadUpdate() } }
            }

            is UpdateState.Downloading -> {
                binding.updateStatusText.text = getString(R.string.update_downloading)
                binding.updateButton.isEnabled = false
            }

            is UpdateState.ReadyToInstall -> {
                binding.updateStatusText.text = getString(R.string.update_ready)
                binding.updateButton.text = getString(R.string.btn_install_update)
                binding.updateButton.isEnabled = true
                binding.updateButton.setOnClickListener { installUpdate(state.apkFile) }
            }

            is UpdateState.Error -> {
                binding.updateStatusText.text = getString(R.string.update_error, state.message)
                binding.updateButton.text = getString(R.string.btn_check_update)
                binding.updateButton.isEnabled = true
                binding.updateButton.setOnClickListener { lifecycleScope.launch { updateManager.checkForUpdate() } }
            }
        }
    }

    /**
     * Vor dem eigentlichen Install-Intent pruefen, ob diese App ueberhaupt
     * unbekannte Apps installieren darf (Android 8+, REQUEST_INSTALL_PACKAGES
     * allein reicht nicht) - sonst wuerde der Installer stillschweigend
     * nichts tun statt den Nutzer zur Freigabe zu leiten.
     */
    private fun installUpdate(apkFile: java.io.File) {
        if (!packageManager.canRequestPackageInstalls()) {
            startActivity(
                Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES, Uri.parse("package:$packageName"))
            )
            return
        }
        startActivity(updateManager.installIntentFor(apkFile))
    }
}
