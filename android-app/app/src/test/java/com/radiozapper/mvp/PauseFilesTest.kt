package com.radiozapper.mvp

import com.radiozapper.mvp.newsbreak.FolderEntry
import com.radiozapper.mvp.newsbreak.findMp3s
import com.radiozapper.mvp.newsbreak.trackLabel
import org.junit.Assert.assertEquals
import org.junit.Test

class PauseFilesTest {
    @Test
    fun findetBisFuenfUnterordnerTief() {
        // Jeder Ordner "n" enthält eine MP3, eine Textdatei und den Ordner "n+1".
        val found = findMp3s("0") { id ->
            val next = id.toInt() + 1
            listOf(
                FolderEntry("f$id", "$id.MP3", false),
                FolderEntry("t$id", "$id.txt", false),
                FolderEntry("$next", "tiefer", true),
            ).takeIf { id.toInt() < 8 }.orEmpty()
        }
        assertEquals(listOf("0.MP3", "1.MP3", "2.MP3", "3.MP3", "4.MP3", "5.MP3"), found.map { it.name })
    }

    @Test
    fun anzeigeMitUndOhneTags() {
        assertEquals("Lied - Band\nPlatte (1984)", trackLabel("x.mp3", "Lied", "Band", "Platte", "1984-05-01"))
        assertEquals("mein.stück", trackLabel("mein.stück.mp3", null, " ", null, null))
        assertEquals("Lied\n1999", trackLabel("x.mp3", "Lied", null, null, "1999"))
        assertEquals("Lied\nPlatte", trackLabel("x.mp3", "Lied", null, "Platte", "0000"))
    }
}
