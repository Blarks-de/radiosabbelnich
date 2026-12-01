// Copyright (C) 2026 RadioSabbelNich
// This program is free software: you can redistribute it and/or modify
// it under the terms of the GNU General Public License version 3 (or
// later), as published by the Free Software Foundation. See LICENSE.

package com.radiozapper.mvp.marks

import com.radiozapper.mvp.nowplaying.Song
import com.radiozapper.mvp.nowplaying.cleanName
import com.radiozapper.mvp.protection.matchedArtist

/**
 * Deutsch-Skip und manuelles Benennen, ohne Android-Bezug (siehe Unit-Tests).
 * Anders als im Docker-Projekt hängt beides am Stream-Titel: die App hat keinen
 * Song-Cache.
 */

data class ManualTitle(val artist: String, val title: String, val year: Int?)

// Liste wie `_GERMAN_ARTIST_HINTS` in song_fingerprint.py. Verglichen wird hier
// aber der ganze Name: als Teilstring träfe "cro" auch "Sheryl Crow".
private val GERMAN_ARTISTS = listOf(
    "herbert grönemeyer", "grönemeyer", "peter fox", "seeed", "wir sind helden",
    "die ärzte", "die toten hosen", "tote hosen", "silbermond", "juli",
    "ich + ich", "ich und ich", "andreas bourani", "mark forster", "revolverheld",
    "rosenstolz", "unheilig", "in extremo", "rammstein", "oomph!",
    "eisbrecher", "megaherz", "andrea berg", "helene fischer", "roland kaiser",
    "howard carpendale", "matthias reim", "wolfgang petry", "udo lindenberg",
    "peter maffay", "cro", "sido", "bushido", "kollegah",
    "capital bra", "apache 207", "shirin david", "casper", "clueso",
    "max herre", "kraftklub", "beginner", "fettes brot", "deichkind",
    "fanta 4", "die fantastischen vier", "nena", "extrabreit", "trio",
    "spider murphy gang", "ideal", "element of crime", "sportfreunde stiller",
    "the bosshoss", "philipp poisel", "max giesinger", "namika", "lea",
    "loredana", "sarah connor", "xavier naidoo", "adel tawil", "glasperlenspiel",
    "madsen", "kettcar", "tocotronic", "einstürzende neubauten", "nina hagen",
    "falco", "dj ötzi", "voxxclub", "vanessa mai", "beatrice egli",
)

private fun part(text: String) = cleanName(text).lowercase().filter { it.isLetterOrDigit() }

/** Schlüssel eines Songs; "(Remastered)" und "feat. ..." zählen nicht. */
fun songKey(artist: String, title: String): String = part(artist) + "|" + part(title)

/**
 * `mark` liefert die eigene Markierung zu einem Schlüssel (null = keine). Sie
 * gewinnt immer gegen die Interpreten-Liste.
 */
fun isGerman(song: Song, mark: (String) -> Boolean?): Boolean {
    val own = mark(songKey(song.artist, song.title))
        ?: if (song.orderCertain) null else mark(songKey(song.title, song.artist))
    return own ?: (matchedArtist(song, GERMAN_ARTISTS) != null)
}

/** null, wenn Interpret oder Titel fehlen oder das Jahr nicht leer und nicht vierstellig ist. */
fun parseManualTitle(artist: String, title: String, year: String): ManualTitle? {
    val a = artist.trim().replace('\n', ' ')
    val t = title.trim().replace('\n', ' ')
    val y = year.trim()
    if (a.isEmpty() || t.isEmpty()) return null
    val number = if (y.isEmpty()) null else y.toIntOrNull()?.takeIf { it in 1000..9999 } ?: return null
    return ManualTitle(a, t, number)
}
