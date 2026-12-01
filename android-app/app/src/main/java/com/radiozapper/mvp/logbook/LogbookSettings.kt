// Copyright (C) 2026 RadioSabbelNich
// This program is free software: you can redistribute it and/or modify
// it under the terms of the GNU General Public License version 3 (or
// later), as published by the Free Software Foundation. See LICENSE.

package com.radiozapper.mvp.logbook

import android.content.Context

val RETENTION_DAYS_RANGE = 1..3650

/** Standard aus, 3650 Tage - wie im Docker-Projekt. */
object LogbookSettings {
    private fun prefs(context: Context) = context.getSharedPreferences("logbook_prefs", Context.MODE_PRIVATE)

    fun isEnabled(context: Context): Boolean = prefs(context).getBoolean("enabled", false)

    fun setEnabled(context: Context, enabled: Boolean) {
        prefs(context).edit().putBoolean("enabled", enabled).apply()
    }

    fun retentionDays(context: Context): Int = prefs(context).getInt("retention_days", 3650)

    fun setRetentionDays(context: Context, days: Int) {
        prefs(context).edit().putInt("retention_days", days).apply()
    }
}
