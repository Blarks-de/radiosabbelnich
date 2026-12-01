package com.radiozapper.mvp.marks

import com.radiozapper.mvp.nowplaying.Song
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class TitleMarksTest {
    private fun song(artist: String, title: String = "X", certain: Boolean = true) = Song(artist, title, certain, 0, null)

    private val none: (String) -> Boolean? = { null }

    @Test
    fun listeVergleichtGanzeNamen() {
        assertTrue(isGerman(song("Die Ärzte"), none))
        assertTrue(isGerman(song("Cro feat. Someone"), none))
        assertTrue(isGerman(song("Ich + Ich"), none))
        assertFalse(isGerman(song("Sheryl Crow"), none))
        assertFalse(isGerman(song("Julian Lennon"), none))
    }

    @Test
    fun eigeneMarkierungGewinnt() {
        val marks = mapOf(songKey("Nena", "99 Red Balloons") to false, songKey("Wanda", "Bologna") to true)
        assertFalse(isGerman(song("Nena", "99 Red Balloons (Remastered)"), marks::get))
        assertTrue(isGerman(song("Wanda", "Bologna"), marks::get))
        // Reihenfolge offen: auch vertauscht gefunden
        assertTrue(isGerman(song("Bologna", "Wanda", certain = false), marks::get))
        assertFalse(isGerman(song("Bologna", "Wanda"), marks::get))
    }

    @Test
    fun pruefungDerEingabe() {
        assertEquals(ManualTitle("A", "B", 1985), parseManualTitle(" A ", "B", "1985"))
        assertEquals(ManualTitle("A", "B", null), parseManualTitle("A", "B", ""))
        assertNull(parseManualTitle("", "B", ""))
        assertNull(parseManualTitle("A", " ", ""))
        assertNull(parseManualTitle("A", "B", "85"))
        assertNull(parseManualTitle("A", "B", "x"))
    }
}
