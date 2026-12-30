#!/usr/bin/env python3
# Copyright (C) 2026 RadioSabbelNich
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License version 3 (or
# later), as published by the Free Software Foundation. See LICENSE.

"""
music_library.py — was als Musikdatei zählt und wie tief gesucht wird. Gilt für
den Player (music_folders.py), den Scan (music_scan.py) und, bei der Tiefe, für
die Nachrichten-Pause.
"""


# Seit 2026-08-12 (Format-Erweiterung, siehe README-Roadmap) über MP3
# hinaus: FLAC, OGG (Vorbis), M4A/AAC (MP4-Container UND rohes ADTS),
# WAV, APE (Monkey's Audio). Playback ist dank ffmpeg format-agnostisch
# (keine Änderung hier nötig), die eigentliche Format-Arbeit steckt im
# Metadaten-/Cover-Extraktions-Code in music_scan.py -- siehe dessen
# Moduldoc für die Details (mehrere Formate brauchen dort Sonderfälle,
# "einfach mutagen.File(..., easy=True) aufrufen" reicht NICHT überall).
AUDIO_EXTENSIONS = (".mp3", ".flac", ".ogg", ".m4a", ".aac", ".wav", ".ape")

# Fester Wert statt unbegrenzter Suche (Nutzervorgabe 2026-08-14), damit ein
# versehentlich zu hoch gewählter Ordner (Wurzel des Netzlaufwerks) nicht endlos
# eingelesen wird.
MAX_SCAN_DEPTH = 5
