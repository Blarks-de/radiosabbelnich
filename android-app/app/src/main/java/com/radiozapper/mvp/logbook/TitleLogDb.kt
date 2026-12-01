// Copyright (C) 2026 RadioSabbelNich
// This program is free software: you can redistribute it and/or modify
// it under the terms of the GNU General Public License version 3 (or
// later), as published by the Free Software Foundation. See LICENSE.

package com.radiozapper.mvp.logbook

import android.content.ContentValues
import android.content.Context
import android.database.sqlite.SQLiteDatabase
import android.database.sqlite.SQLiteException
import android.database.sqlite.SQLiteOpenHelper
import android.util.Log
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

private const val TAG = "TitleLog"

data class LogEntry(val startedAtMs: Long, val stationName: String, val artist: String, val title: String)

/**
 * Eigene Datei, damit "Fingerprint-DB leeren" das Logbuch nicht anrührt. Alle
 * Zugriffe laufen nacheinander auf einem IO-Thread: die Reihenfolge zählt für
 * das Zusammenfassen von Ausstrahlungen.
 */
class TitleLogDb private constructor(context: Context) : SQLiteOpenHelper(context, "title_log.db", null, 1) {

    @OptIn(ExperimentalCoroutinesApi::class)
    private val io = Dispatchers.IO.limitedParallelism(1)
    private val scope = CoroutineScope(SupervisorJob() + io)

    override fun onCreate(db: SQLiteDatabase) {
        db.execSQL(
            "CREATE TABLE title_log (id INTEGER PRIMARY KEY, started_at INTEGER NOT NULL," +
                " last_seen INTEGER NOT NULL, station_id TEXT NOT NULL, station_name TEXT NOT NULL," +
                " artist TEXT NOT NULL, title TEXT NOT NULL)",
        )
        db.execSQL("CREATE INDEX title_log_song ON title_log (station_id, last_seen)")
    }

    // Noch keine zweite Fassung. Das Logbuch darf beim Update nicht verloren gehen.
    override fun onUpgrade(db: SQLiteDatabase, oldVersion: Int, newVersion: Int) = Unit

    private fun write(what: String, block: (SQLiteDatabase) -> Unit) {
        scope.launch {
            try {
                block(writableDatabase)
            } catch (e: SQLiteException) {
                Log.w(TAG, "Logbuch: $what fehlgeschlagen", e)
            }
        }
    }

    fun record(s: Sighting) = write("Eintrag") { db ->
        val id = db.rawQuery(
            "SELECT id FROM title_log WHERE station_id = ? AND last_seen >= ?" +
                " AND artist = ? COLLATE NOCASE AND title = ? COLLATE NOCASE ORDER BY last_seen DESC LIMIT 1",
            arrayOf(s.stationId, (s.sinceMs - AIRING_GAP_MS).toString(), s.artist, s.title),
        ).use { if (it.moveToFirst()) it.getLong(0) else null }
        if (id != null) {
            db.update("title_log", ContentValues().apply { put("last_seen", s.nowMs) }, "id = ?", arrayOf("$id"))
            return@write
        }
        db.insert(
            "title_log",
            null,
            ContentValues().apply {
                put("started_at", s.sinceMs)
                put("last_seen", s.nowMs)
                put("station_id", s.stationId)
                put("station_name", s.stationName)
                put("artist", s.artist)
                put("title", s.title)
            },
        )
        Log.d(TAG, "Logbuch: ${s.artist} - ${s.title} (${s.stationName})")
    }

    fun prune(retentionDays: Int, nowMs: Long) = write("Aufräumen") { db ->
        val deleted = db.delete("title_log", "started_at < ?", arrayOf("${nowMs - retentionDays * 86_400_000L}"))
        if (deleted > 0) Log.i(TAG, "Logbuch: $deleted Einträge älter als $retentionDays Tage gelöscht")
    }

    suspend fun entries(limit: Int = 100): List<LogEntry> = withContext(io) {
        readableDatabase.rawQuery(
            "SELECT started_at, station_name, artist, title FROM title_log ORDER BY started_at DESC LIMIT $limit",
            null,
        ).use { c ->
            buildList { while (c.moveToNext()) add(LogEntry(c.getLong(0), c.getString(1), c.getString(2), c.getString(3))) }
        }
    }

    companion object {
        @Volatile private var instance: TitleLogDb? = null

        fun get(context: Context): TitleLogDb = instance ?: synchronized(this) {
            instance ?: TitleLogDb(context.applicationContext).also { instance = it }
        }
    }
}
