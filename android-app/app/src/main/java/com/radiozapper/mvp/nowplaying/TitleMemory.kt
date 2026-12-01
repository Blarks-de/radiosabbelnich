// Copyright (C) 2026 RadioSabbelNich
// This program is free software: you can redistribute it and/or modify
// it under the terms of the GNU General Public License version 3 (or
// later), as published by the Free Software Foundation. See LICENSE.

package com.radiozapper.mvp.nowplaying

// So lange nicht mehr gehört -> derselbe Text gilt als neue Ausstrahlung.
private const val FORGET_AFTER_MS = 15 * 60_000L

/**
 * Merkt je Sender, wann ein Titel zuerst auftauchte: ein stehender Titel darf
 * durch Weg- und Zurückschalten nicht wieder "frisch" werden (sonst schützte
 * er ewig). Nur vom Main-Thread benutzt.
 */
class TitleMemory {
    private class Entry(val raw: String, val firstSeenMs: Long, var leftAtMs: Long? = null)

    private val entries = mutableMapOf<String, Entry>()

    fun firstSeen(stationId: String, raw: String, nowMs: Long): Long {
        val old = entries[stationId]
        val left = old?.leftAtMs
        if (old != null && old.raw == raw && (left == null || nowMs - left < FORGET_AFTER_MS)) {
            old.leftAtMs = null
            return old.firstSeenMs
        }
        entries[stationId] = Entry(raw, nowMs)
        return nowMs
    }

    /** Der Sender wird nicht mehr gehört. */
    fun leave(stationId: String, nowMs: Long) {
        val entry = entries[stationId] ?: return
        if (entry.leftAtMs == null) entry.leftAtMs = nowMs
    }
}
