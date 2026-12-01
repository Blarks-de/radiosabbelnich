// Copyright (C) 2026 RadioSabbelNich
// This program is free software: you can redistribute it and/or modify
// it under the terms of the GNU General Public License version 3 (or
// later), as published by the Free Software Foundation. See LICENSE.

package com.radiozapper.mvp.nowplaying

import java.net.URI

/**
 * "Was läuft gerade?" laut Sender-Metadaten - Pendant zu `now_playing.py` im
 * Docker-Projekt, bewusst ohne Android-Bezug (siehe Unit-Tests).
 *
 * Anders als dort braucht es keinen eigenen Stream-Leser: ExoPlayer fordert
 * die ICY-Titel selbst an und liefert sie passend zur Wiedergabeposition, Ton
 * und Titel stammen also aus derselben Verbindung. Die BOB-Titelschnittstelle
 * (dort nur noch für die Songdauer) fragt die App nicht ab.
 *
 * Filter und Listen gleich wie im Docker-Projekt halten: sie stammen aus
 * echten Texten der gehörten Sender.
 */

enum class StreamOrder { NORMAL, REVERSED, UNKNOWN }

data class Song(
    val artist: String,
    val title: String,
    /** false: welcher Teil der Interpret ist, steht nicht fest. */
    val orderCertain: Boolean,
    val startsAtMs: Long,
    /** null: bleibt stehen, bis der Sender den Titel ersetzt. */
    val endsAtMs: Long?,
) {
    val text: String get() = "$artist - $title"
    fun isRunning(nowMs: Long): Boolean = endsAtMs == null || nowMs < endsAtMs
}

const val MAX_TITLE_MS = 300_000L

// Server, bei denen "Interpret - Titel" verlässlich ist.
private val ORDER_CERTAIN_HOSTS = setOf("streams.radiobob.de", "streams.rsh.de")
// Server, die verlässlich "Titel - Interpret" senden (alle NDR-Wellen).
private val REVERSED_ORDER_HOSTS = setOf("icecast.ndr.de")

private val STATION_NAMES = listOf("radio bob", "r.sh")
private val SLOGANS = listOf("leading britain's conversation", "regiotrailer", "ndr 1 welle nord")
private val AD_PHRASES = listOf(
    "jetzt einschalten", "jetzt reinhören", "die besten hits", "die beste musik",
    "hol dir die app", "jetzt app laden",
)
private val CONTACT = Regex(
    "https?://|\\bwww\\.|\\b[\\w-]+\\.(?:de|com|net|org|fm|uk|at|ch)\\b" + // Webadresse
        "|\\S@\\S+\\.\\w" + // E-Mail
        "|(?:\\+|\\b0)\\d[\\d /-]{5,}\\d", // Telefon ("867-5309" bleibt)
    RegexOption.IGNORE_CASE,
)

fun streamOrder(url: String): StreamOrder {
    val host = runCatching { URI(url).host }.getOrNull()?.lowercase()
    return when (host) {
        in ORDER_CERTAIN_HOSTS -> StreamOrder.NORMAL
        in REVERSED_ORDER_HOSTS -> StreamOrder.REVERSED
        else -> StreamOrder.UNKNOWN
    }
}

private fun norm(text: String?): String = (text ?: "").lowercase().filter { it.isLetterOrDigit() }

/**
 * Beide Teile von "A - B", wenn das nach einem Song aussieht, sonst null.
 * Verworfen wird nur bei eindeutigen Zeichen: Wörter wie "Radio" oder "Live"
 * kommen in echten Titeln vor. `names`: Namen dieses Senders.
 */
fun splitSongTitle(raw: String?, names: List<String?> = emptyList()): Pair<String, String>? {
    if (raw == null) return null
    val separator = raw.indexOf(" - ")
    if (separator < 0) return null
    val first = raw.substring(0, separator).trim()
    val second = raw.substring(separator + 3).trim()
    if (first.isEmpty() || second.isEmpty()) return null
    val lower = raw.lowercase()
    if (CONTACT.containsMatchIn(raw) || AD_PHRASES.any { it in lower }) return null
    // Trennstrich mitten in einer Klammer: interne Kennung, kein Song (NDR).
    if (listOf(first, second).any { part -> part.count { it == '(' } != part.count { it == ')' } }) return null
    val blocked = (names + STATION_NAMES + SLOGANS).map(::norm).filter { it.isNotEmpty() }.toSet()
    if (listOf(first, second, raw).any { norm(it) in blocked }) return null
    return first to second
}

/**
 * Song aus einem Titel der Wiedergabe-Verbindung. Nur bei BOB/R.SH verfällt die
 * Anzeige nach MAX_TITLE_MS: die anderen Sender ersetzen den Titel selbst durch
 * Sendertexte, und lange Stücke sollen stehen bleiben.
 */
fun songFromStreamTitle(raw: String?, url: String, names: List<String?>, nowMs: Long): Song? {
    val (first, second) = splitSongTitle(raw, names) ?: return null
    val order = streamOrder(url)
    val reversed = order == StreamOrder.REVERSED
    return Song(
        artist = if (reversed) second else first,
        title = if (reversed) first else second,
        orderCertain = order != StreamOrder.UNKNOWN,
        startsAtMs = nowMs,
        endsAtMs = if (order == StreamOrder.NORMAL) nowMs + MAX_TITLE_MS else null,
    )
}
