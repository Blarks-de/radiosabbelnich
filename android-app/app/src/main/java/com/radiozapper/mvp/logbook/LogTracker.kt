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

data class Sighting(
    val stationId: String,
    val stationName: String,
    val artist: String,
    val title: String,
    val sinceMs: Long,
    val nowMs: Long,
)

class LogTracker {
    private var current: Triple<String, String, String>? = null
    private var sinceMs = 0L
    private var writtenMs: Long? = null

    /** Regelmäßig aufrufen, solange das Logbuch aktiv ist; null = jetzt nichts zu schreiben. */
    fun observe(stationId: String, stationName: String, artist: String, title: String, nowMs: Long): Sighting? {
        val key = Triple(stationId, artist, title)
        if (key != current) {
            current = key
            sinceMs = nowMs
            writtenMs = null
        }
        val written = writtenMs
        if (nowMs - sinceMs < MIN_MS || (written != null && nowMs - written < TOUCH_MS)) return null
        writtenMs = nowMs
        return Sighting(stationId, stationName, artist, title, sinceMs, nowMs)
    }

    fun reset() {
        current = null
    }
}
