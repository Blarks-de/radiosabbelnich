// Copyright (C) 2026 RadioSabbelNich
// This program is free software: you can redistribute it and/or modify
// it under the terms of the GNU General Public License version 3 (or
// later), as published by the Free Software Foundation. See LICENSE.

package com.radiozapper.mvp.playback

import android.content.Context
import androidx.media3.datasource.DefaultDataSource
import androidx.media3.datasource.DefaultHttpDataSource
import androidx.media3.exoplayer.ExoPlayer
import androidx.media3.exoplayer.source.DefaultMediaSourceFactory

// Eigene Kennung statt Androids "Dalvik/...": darauf antworten die
// Regiocast-Server (RADIO BOB!) ohne icy-metaint, es kämen also nie Titel an
// (gemessen am 2026-12-01).
private const val USER_AGENT = "RadioSabbelNich/1.0"

/** Jeder Player der App entsteht hier, damit keiner die Kennung vergisst. */
fun newRadioPlayer(context: Context): ExoPlayer {
    val http = DefaultHttpDataSource.Factory().setUserAgent(USER_AGENT)
    // DefaultDataSource: die Pausen-MP3s (content://) laufen über denselben Player.
    val sources = DefaultMediaSourceFactory(context).setDataSourceFactory(DefaultDataSource.Factory(context, http))
    return ExoPlayer.Builder(context).setMediaSourceFactory(sources).build()
}
