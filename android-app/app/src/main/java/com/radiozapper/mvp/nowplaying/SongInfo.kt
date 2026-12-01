// Copyright (C) 2026 RadioSabbelNich
// This program is free software: you can redistribute it and/or modify
// it under the terms of the GNU General Public License version 3 (or
// later), as published by the Free Software Foundation. See LICENSE.

package com.radiozapper.mvp.nowplaying

import java.io.IOException

/**
 * Album und Erscheinungsjahr zum laufenden Song (MusicBrainz) - Pendant zu
 * `song_info.py` im Docker-Projekt, Auswahlregeln gemeinsam pflegen. Ohne
 * Android-Bezug (siehe Unit-Tests), HTTP und JSON stehen in SongInfoClient.kt.
 *
 * MusicBrainz weist unter Last viele Suchanfragen mit 503 ab (am Server
 * gemessen 21 von 32), deshalb die geduldigen Wiederholungen.
 */

data class ReleaseInfo(val album: String?, val year: Int)

data class Recording(val title: String, val firstReleaseDate: String?, val releases: List<Release>)

data class Release(
    val date: String?,
    val status: String?,
    val album: String?,
    val primaryType: String?,
    val secondaryTypes: List<String>,
)

private val RETRY_DELAYS_MS = listOf(2_000L, 5_000, 5_000, 10_000, 10_000, 20_000, 30_000)
private const val FAILED_COOLDOWN_MS = 300_000L
private const val MAX_CACHE = 500
// Liegt das früheste passende Album so viel später als die erste
// Veröffentlichung, ist es nicht das Originalalbum -> nur das Jahr zeigen.
private const val MAX_ALBUM_GAP_YEARS = 8

private val BRACKETS = Regex("\\s*[(\\[][^)\\]]*[)\\]]")
private val FEAT = Regex("\\s+(?:feat\\.?|ft\\.|featuring)\\s.*$", RegexOption.IGNORE_CASE)

/** Ohne Klammerzusätze und "feat. ..." - die stehen so nicht in der Datenbank. */
fun cleanName(text: String): String =
    FEAT.replace(BRACKETS.replace(text, ""), "").trim().ifEmpty { text.trim() }

private fun key(text: String) = cleanName(text).lowercase().filter { it.isLetterOrDigit() }

private fun year(date: String?): Int? =
    date?.take(4)?.takeIf { it.length == 4 && it.all(Char::isDigit) }?.toInt()

/**
 * Album = frühestes offizielles Studioalbum (keine Compilation, kein
 * Soundtrack/Live - die tragen bei MusicBrainz einen "secondary type").
 * Daten nach `today` (JJJJ-MM-TT) zählen nicht: angekündigte Alben, deren Song
 * schon als Single läuft.
 */
fun pickReleaseInfo(recordings: List<Recording>, title: String, today: String): ReleaseInfo? {
    val matching = recordings.filter { key(it.title) == key(title) }
    val first = matching.mapNotNull { r -> year(r.firstReleaseDate?.takeIf { it <= today }) }.minOrNull()
    val album = matching.flatMap { it.releases }
        .filter {
            it.status == "Official" && it.primaryType == "Album" && it.secondaryTypes.isEmpty() &&
                year(it.date) != null && it.date!! <= today
        }
        .minByOrNull { it.date!! }
    if (album != null) {
        val albumYear = year(album.date)!!
        if (first == null || albumYear - first <= MAX_ALBUM_GAP_YEARS) return ReleaseInfo(album.album, albumYear)
    }
    return first?.let { ReleaseInfo(null, it) }
}

/**
 * Cache und Wiederholungen. Nur von einem Dispatcher aus benutzen (Main); ein
 * Songwechsel bricht die alte Abfrage ab, indem der Aufrufer seinen Job beendet.
 */
class SongInfoLookup(
    private val search: suspend (artist: String, title: String) -> List<Recording>,
    private val pause: suspend (Long) -> Unit,
    private val nowMs: () -> Long,
    private val today: () -> String,
) {
    private data class Key(val artist: String, val title: String, val orderUncertain: Boolean)

    private val cache = mutableMapOf<Key, ReleaseInfo?>() // auch null = nichts gefunden
    private val failed = mutableMapOf<Key, Long>()

    /** `orderUncertain`: Sender, die auch "Titel - Interpret" senden. */
    suspend fun get(artist: String, title: String, orderUncertain: Boolean): ReleaseInfo? {
        val wanted = Key(artist, title, orderUncertain)
        if (wanted in cache) return cache[wanted]
        failed[wanted]?.let { if (nowMs() - it < FAILED_COOLDOWN_MS) return null }
        pause(1_000) // schnelles Zappen soll nicht je Sender eine Anfrage auslösen

        val pairs = listOf(artist to title) + if (orderUncertain) listOf(title to artist) else emptyList()
        var result: ReleaseInfo? = null
        for ((index, pair) in pairs.withIndex()) {
            if (index > 0) pause(2_000)
            val found = searchPatiently(pair.first, pair.second)
            if (found == null) {
                failed[wanted] = nowMs()
                return null
            }
            result = pickReleaseInfo(found, pair.second, today())
            if (result != null) break
        }
        if (cache.size >= MAX_CACHE) cache.clear()
        cache[wanted] = result
        return result
    }

    /** null: nach allen Versuchen keine Antwort. */
    private suspend fun searchPatiently(artist: String, title: String): List<Recording>? {
        for (delayMs in listOf(0L) + RETRY_DELAYS_MS) {
            if (delayMs > 0) pause(delayMs)
            try {
                return search(artist, title)
            } catch (e: IOException) {
                // nächster Versuch
            }
        }
        return null
    }
}
