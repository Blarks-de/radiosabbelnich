// Copyright (C) 2026 RadioSabbelNich
// This program is free software: you can redistribute it and/or modify
// it under the terms of the GNU General Public License version 3 (or
// later), as published by the Free Software Foundation. See LICENSE.

package com.radiozapper.mvp.marks

import android.content.Context

/** Eigene Angaben, nur auf dem Gerät. Der Deutsch-Skip ist anfangs aus. */
object MarkSettings {
    private fun prefs(context: Context, name: String) = context.getSharedPreferences(name, Context.MODE_PRIVATE)

    fun isSkipGerman(context: Context): Boolean = prefs(context, "mark_prefs").getBoolean("skip_german", false)

    fun setSkipGerman(context: Context, skip: Boolean) {
        prefs(context, "mark_prefs").edit().putBoolean("skip_german", skip).apply()
    }

    fun germanMark(context: Context, songKey: String): Boolean? {
        val marks = prefs(context, "german_marks")
        return if (marks.contains(songKey)) marks.getBoolean(songKey, false) else null
    }

    fun setGermanMark(context: Context, songKey: String, german: Boolean) {
        prefs(context, "german_marks").edit().putBoolean(songKey, german).apply()
    }

    /** `raw`: der Sendertext, zu dem die Angaben gehören. */
    fun manualTitle(context: Context, raw: String): ManualTitle? {
        val fields = prefs(context, "manual_titles").getString(raw.lowercase(), null)?.split('\n') ?: return null
        return if (fields.size == 3) parseManualTitle(fields[0], fields[1], fields[2]) else null
    }

    fun setManualTitle(context: Context, raw: String, manual: ManualTitle?) {
        val editor = prefs(context, "manual_titles").edit()
        if (manual == null) {
            editor.remove(raw.lowercase())
        } else {
            editor.putString(raw.lowercase(), "${manual.artist}\n${manual.title}\n${manual.year ?: ""}")
        }
        editor.apply()
    }
}
