// Copyright (C) 2026 RadioSabbelNich
// This program is free software: you can redistribute it and/or modify
// it under the terms of the GNU General Public License version 3 (or
// later), as published by the Free Software Foundation. See LICENSE.

package com.radiozapper.mvp.newsbreak

/**
 * Welche MP3s zur Pause gehören und wie sie angezeigt werden - ohne
 * Android-Bezug (siehe Unit-Tests). Vorbilder: `iter_files_recursive()` und
 * `read_display_tags()` im Docker-Projekt.
 */

// Wie MAX_SCAN_DEPTH in music_library.py: begrenzt den Abstieg, falls jemand
// einen viel zu hohen Ordner wählt.
const val MAX_FOLDER_DEPTH = 5

data class FolderEntry(val id: String, val name: String, val isFolder: Boolean)

/** Alle .mp3 unter `rootId`, bis zu MAX_FOLDER_DEPTH Unterordner-Ebenen tief. */
fun findMp3s(rootId: String, childrenOf: (String) -> List<FolderEntry>): List<FolderEntry> {
    val found = mutableListOf<FolderEntry>()
    fun visit(folderId: String, depth: Int) {
        for (entry in childrenOf(folderId)) {
            if (entry.isFolder) {
                if (depth < MAX_FOLDER_DEPTH) visit(entry.id, depth + 1)
            } else if (entry.name.lowercase().endsWith(".mp3")) {
                found += entry
            }
        }
    }
    visit(rootId, 0)
    return found
}

/**
 * "Titel - Interpret", darunter "Album (Jahr)". Ohne Titel-Tag steht der
 * Dateiname ohne Endung da, ohne Album und Jahr entfällt die zweite Zeile.
 * `date` darf auch ein volles Datum sein.
 */
fun trackLabel(fileName: String, title: String?, artist: String?, album: String?, date: String?): String {
    fun String?.orNothing() = this?.trim()?.takeIf { it.isNotEmpty() }
    val first = listOfNotNull(title.orNothing() ?: fileName.substringBeforeLast('.'), artist.orNothing())
        .joinToString(" - ")
    val year = date.orNothing()?.take(4)?.takeIf { it.length == 4 && it.all(Char::isDigit) && it != "0000" }
    val name = album.orNothing()
    val second = when {
        name != null && year != null -> "$name ($year)"
        else -> name ?: year
    }
    return if (second == null) first else "$first\n$second"
}
