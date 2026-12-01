// Copyright (C) 2026 RadioSabbelNich
// This program is free software: you can redistribute it and/or modify
// it under the terms of the GNU General Public License version 3 (or
// later), as published by the Free Software Foundation. See LICENSE.

package com.radiozapper.mvp.nowplaying

import android.content.Context

/** Schalter für die Titelanzeige (Standard aus, wie jedes neue Feature). */
object TitleSettings {
    private fun prefs(context: Context) = context.getSharedPreferences("title_prefs", Context.MODE_PRIVATE)

    fun isShown(context: Context): Boolean = prefs(context).getBoolean("show_titles", false)

    fun setShown(context: Context, shown: Boolean) {
        prefs(context).edit().putBoolean("show_titles", shown).apply()
    }

    /** Eigener Schalter: dafür gehen Interpret und Titel an MusicBrainz. */
    fun isReleaseInfoShown(context: Context): Boolean = prefs(context).getBoolean("show_release_info", false)

    fun setReleaseInfoShown(context: Context, shown: Boolean) {
        prefs(context).edit().putBoolean("show_release_info", shown).apply()
    }
}
