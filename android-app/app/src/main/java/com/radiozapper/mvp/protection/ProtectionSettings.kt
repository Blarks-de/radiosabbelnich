// Copyright (C) 2026 RadioSabbelNich
// This program is free software: you can redistribute it and/or modify
// it under the terms of the GNU General Public License version 3 (or
// later), as published by the Free Software Foundation. See LICENSE.

package com.radiozapper.mvp.protection

import android.content.Context

object ProtectionSettings {
    private fun prefs(context: Context) = context.getSharedPreferences("protection_prefs", Context.MODE_PRIVATE)

    fun get(context: Context): ProtectionConfig {
        val p = prefs(context)
        val defaults = ProtectionConfig()
        return ProtectionConfig(
            enabled = p.getBoolean("enabled", defaults.enabled),
            artists = p.getString("artists", null)?.let(::parseArtists) ?: defaults.artists,
            maxMinutes = p.getInt("max_minutes", defaults.maxMinutes),
        )
    }

    fun setEnabled(context: Context, enabled: Boolean) {
        prefs(context).edit().putBoolean("enabled", enabled).apply()
    }

    fun setList(context: Context, artists: List<String>, maxMinutes: Int) {
        prefs(context).edit().putString("artists", artists.joinToString("\n")).putInt("max_minutes", maxMinutes).apply()
    }
}
