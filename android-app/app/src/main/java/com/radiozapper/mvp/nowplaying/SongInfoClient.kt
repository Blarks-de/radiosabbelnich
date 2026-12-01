// Copyright (C) 2026 RadioSabbelNich
// This program is free software: you can redistribute it and/or modify
// it under the terms of the GNU General Public License version 3 (or
// later), as published by the Free Software Foundation. See LICENSE.

package com.radiozapper.mvp.nowplaying

import android.net.Uri
import android.os.SystemClock
import java.io.IOException
import java.net.HttpURLConnection
import java.net.URL
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.withContext
import org.json.JSONArray
import org.json.JSONException
import org.json.JSONObject

private const val SEARCH_URL = "https://musicbrainz.org/ws/2/recording"
// Bewusst ohne persönliche Angaben.
private const val USER_AGENT = "now-playing-lookup/1.0"

/** App-weit einer, damit der Cache das Neuerzeugen der Activity überlebt. */
val songInfoLookup = SongInfoLookup(
    search = ::searchMusicBrainz,
    pause = { delay(it) },
    nowMs = { SystemClock.elapsedRealtime() },
    today = { SimpleDateFormat("yyyy-MM-dd", Locale.US).format(Date()) },
)

private fun quote(text: String) = "\"" + text.replace("\\", "\\\\").replace("\"", "\\\"") + "\""

private suspend fun searchMusicBrainz(artist: String, title: String): List<Recording> = withContext(Dispatchers.IO) {
    val query = "recording:${quote(cleanName(title))} AND artist:${quote(cleanName(artist))}" +
        " AND status:official AND primarytype:album"
    val url = Uri.parse(SEARCH_URL).buildUpon()
        .appendQueryParameter("query", query)
        .appendQueryParameter("fmt", "json")
        .appendQueryParameter("limit", "100")
        .build().toString()
    val connection = URL(url).openConnection() as HttpURLConnection
    try {
        connection.setRequestProperty("User-Agent", USER_AGENT)
        connection.connectTimeout = 20_000
        connection.readTimeout = 20_000
        parseRecordings(connection.inputStream.bufferedReader().use { it.readText() })
    } catch (e: JSONException) {
        throw IOException(e)
    } finally {
        connection.disconnect()
    }
}

private fun JSONObject.text(name: String): String? = if (isNull(name)) null else optString(name).ifEmpty { null }

private fun JSONArray?.objects(): List<JSONObject> =
    if (this == null) emptyList() else (0 until length()).mapNotNull { optJSONObject(it) }

private fun parseRecordings(body: String): List<Recording> =
    JSONObject(body).optJSONArray("recordings").objects().map { recording ->
        Recording(
            title = recording.text("title") ?: "",
            firstReleaseDate = recording.text("first-release-date"),
            releases = recording.optJSONArray("releases").objects().map { release ->
                val group = release.optJSONObject("release-group")
                val secondary = group?.optJSONArray("secondary-types")
                Release(
                    date = release.text("date"),
                    status = release.text("status"),
                    album = group?.text("title"),
                    primaryType = group?.text("primary-type"),
                    secondaryTypes = (0 until (secondary?.length() ?: 0)).map { secondary!!.optString(it) },
                )
            },
        )
    }
