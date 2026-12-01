// Copyright (C) 2026 RadioSabbelNich
// This program is free software: you can redistribute it and/or modify
// it under the terms of the GNU General Public License version 3 (or
// later), as published by the Free Software Foundation. See LICENSE.

package com.radiozapper.mvp.logbook

/**
 * Wann ein laufender Titel ins Logbuch gehört - Pendant zu `logbook.py` im
 * Docker-Projekt, ohne Android-Bezug (siehe Unit-Tests). Schreiben übernimmt
 * TitleLogDb.
 */

// Erst wer so lange am Stück läuft, zählt - sonst stünde jeder Sender im Buch,
// den der Zapper nur kurz gestreift hat.
const val MIN_MS = 20_000L
// Derselbe Song auf demselben Sender ist eine neue Ausstrahlung, wenn er so
// lange nicht mehr gesehen wurde (Wegzappen und Zurückkommen zählt nicht neu).
const val AIRING_GAP_MS = 15 * 60_000L
private const val TOUCH_MS = 60_000L
// Blieb observe() länger aus (toter Stream, langes Puffern), wurde in der Zeit
// nichts gehört: neu anfangen zu zählen.
private const val INTERRUPT_MS = 30_000L
// So lange nach einer Nachrichten-Pause zählt der erste Song noch als der erste
// "nach der Pause" (manche Sender liefern den Titel erst nach 20-30 s).
private const val AFTER_PAUSE_MS = 5 * 60_000L

/** Was gerade läuft. `raw` ist der unveränderte Sendertext. */
data class Heard(
    val stationId: String,
    val stationName: String,
    val artist: String,
    val title: String,
    val raw: String,
    /** "sender" oder "manual" (selbst benannt). */
    val origin: String,
    /** false: Interpret und Titel könnten vertauscht sein. */
    val orderSure: Boolean,
)

/**
 * `referenceMs`: ab hier rückwärts zählt AIRING_GAP_MS - nach einer Pause deren
 * Beginn, sonst der Beginn des Songs.
 */
data class Sighting(val heard: Heard, val sinceMs: Long, val nowMs: Long, val referenceMs: Long)

class LogTracker {
    private var current: Triple<String, String, String>? = null
    private var sinceMs = 0L
    private var referenceMs = 0L
    private var writtenMs: Long? = null
    private var observedMs: Long? = null
    private var pause: Pair<Long, Long>? = null // Beginn, letzter Aufruf

    /** Regelmäßig aufrufen, solange das Logbuch aktiv ist; null = jetzt nichts zu schreiben. */
    fun observe(heard: Heard, nowMs: Long): Sighting? {
        val last = observedMs
        if (last == null || nowMs - last > INTERRUPT_MS) current = null
        observedMs = nowMs
        val key = Triple(heard.stationId, heard.artist, heard.title)
        if (key != current) {
            current = key
            sinceMs = nowMs
            writtenMs = null
            // Läuft noch der Song von vor der Pause, zählt die Pause nicht als
            // Abstand - egal wie lange sie gedauert hat.
            referenceMs = pause?.takeIf { nowMs - it.second <= AFTER_PAUSE_MS }?.first ?: nowMs
        }
        val written = writtenMs
        if (nowMs - sinceMs < MIN_MS || (written != null && nowMs - written < TOUCH_MS)) return null
        writtenMs = nowMs
        pause = null
        return Sighting(heard, sinceMs, nowMs, referenceMs)
    }

    /** Regelmäßig während der Nachrichten-Pause: nichts erfassen. */
    fun pause(nowMs: Long) {
        val running = pause?.takeIf { nowMs - it.second <= INTERRUPT_MS }
        pause = (running?.first ?: nowMs) to nowMs
        reset()
    }

    fun reset() {
        current = null
    }
}
