// Copyright (C) 2026 RadioSabbelNich
// This program is free software: you can redistribute it and/or modify
// it under the terms of the GNU General Public License version 3 (or
// later), as published by the Free Software Foundation. See LICENSE.

package com.radiozapper.mvp.protection

import com.radiozapper.mvp.nowplaying.Song

/**
 * Interpreten-Schutzliste ("hier wird nicht gezappt"), Pendant zu
 * `protection.py` im Docker-Projekt: läuft laut Sender ein geschützter
 * Interpret, unterbleibt das AUTOMATISCHE Zappen. Gelesen wird nur der
 * geprüfte [Song], nie der rohe Sendertext.
 */
data class ProtectionConfig(
    val enabled: Boolean = false,
    val artists: List<String> = listOf("Queen", "Freddie Mercury"),
    /** So lange schützt ein Titel höchstens ab dem ersten Auftauchen. */
    val maxMinutes: Int = 5,
)

val MAX_MINUTES_RANGE = 1..30

// Trennt Gemeinschaftsproduktionen. Verglichen wird immer der GANZE Teil:
// "Queens of the Stone Age" ist nicht "Queen".
private val SPLIT = Regex(
    "\\s*(?:&|,|/|;|\\s\\+\\s|\\bfeat\\b\\.?|\\bft\\b\\.?|\\bfeaturing\\b)\\s*", RegexOption.IGNORE_CASE,
)
private val TITLE_FEAT = Regex("\\b(?:feat|ft|featuring)\\b\\.?\\s+([^)\\]]+)", RegexOption.IGNORE_CASE)
private val WHITESPACE = Regex("\\s+")

private fun norm(name: String): String =
    name.replace('’', '\'').lowercase().trim().replace(WHITESPACE, " ")

/** Der volle Name zählt zusätzlich zu den Teilen ("AC/DC", "Simon & Garfunkel"). */
private fun names(text: String): List<String> =
    listOf(norm(text)) + text.split(SPLIT).map { norm(it.trim(' ', '(', ')', '[', ']')) }

/** Der Eintrag der Schutzliste, der zu diesem Song passt, sonst null. */
fun matchedArtist(song: Song, protectedArtists: List<String>): String? {
    val wanted = protectedArtists.filter { it.isNotBlank() }.associateBy(::norm)
    val texts = mutableListOf(song.artist)
    // Reihenfolge offen (kann "Titel - Interpret" sein): beide Teile zählen.
    if (!song.orderCertain) texts += song.title
    TITLE_FEAT.findAll(song.title).forEach { texts += it.groupValues[1] }
    return texts.flatMap(::names).firstNotNullOfOrNull { wanted[it] }
}

/** Geschützter Interpret, falls dieser Song JETZT schützt. */
fun protectedArtist(song: Song?, config: ProtectionConfig, nowMs: Long): String? {
    if (!config.enabled || song == null) return null
    if (nowMs >= song.startsAtMs + config.maxMinutes * 60_000L) return null
    return matchedArtist(song, config.artists)
}

/** Ein Name pro Zeile; Leerzeilen und Doppelte (ohne Groß/Klein) fallen weg. */
fun parseArtists(text: String): List<String> =
    text.lines().map { it.trim() }.filter { it.isNotEmpty() }.distinctBy(::norm)
