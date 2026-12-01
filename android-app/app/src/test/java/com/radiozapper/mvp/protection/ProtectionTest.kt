package com.radiozapper.mvp.protection

import com.radiozapper.mvp.nowplaying.Song
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Test

private val CONFIG = ProtectionConfig(enabled = true, artists = listOf("Queen", "Freddie Mercury", "AC/DC"))

private fun song(artist: String, title: String = "Song", orderCertain: Boolean = true) =
    Song(artist, title, orderCertain, startsAtMs = 1_000L, endsAtMs = null)

/** Gleiche Fälle wie tests/test_protection.py im Docker-Projekt. */
class ProtectionTest {

    @Test
    fun hits() {
        listOf(
            "Queen", "QUEEN", "Queen & David Bowie", "David Bowie & Queen", "Queen feat. X", "X feat. Queen",
            "X ft. Freddie Mercury", "Queen + Adam Lambert", "X, Queen", "X / Queen", "X; Queen", "AC/DC",
            "X (feat. Queen)",
        ).forEach { assertNotNull(it, matchedArtist(song(it), CONFIG.artists)) }
        assertEquals("Freddie Mercury", matchedArtist(song("X", "Song (feat. Freddie Mercury)"), CONFIG.artists))
        assertEquals("Queen", matchedArtist(song("X", "Song feat. Queen"), CONFIG.artists))
    }

    @Test
    fun noHits() {
        listOf("Queens of the Stone Age", "Queensrÿche", "The Queen Extravaganza", "Dancing Queen")
            .forEach { assertNull(it, matchedArtist(song(it), CONFIG.artists)) }
        assertNull(matchedArtist(song("ABBA", "Dancing Queen"), CONFIG.artists))
        assertNull(matchedArtist(song("X", "Queen"), CONFIG.artists))
    }

    @Test
    fun uncertainOrderChecksBothParts() {
        assertEquals("Queen", matchedArtist(song("Innuendo", "Queen", orderCertain = false), CONFIG.artists))
        assertNull(matchedArtist(song("Dancing Queen", "ABBA", orderCertain = false), CONFIG.artists))
    }

    @Test
    fun offMissingAndStale() {
        assertNull(protectedArtist(song("Queen"), CONFIG.copy(enabled = false), 2_000L))
        assertNull(protectedArtist(null, CONFIG, 2_000L))
        assertEquals("Queen", protectedArtist(song("Queen"), CONFIG, 1_000L + 299_000L))
        assertNull(protectedArtist(song("Queen"), CONFIG, 1_000L + 301_000L))
    }

    @Test
    fun defaultsOffAndListParsing() {
        assertEquals(false, ProtectionConfig().enabled)
        assertEquals(listOf("Queen", "Freddie Mercury"), ProtectionConfig().artists)
        assertEquals(listOf("Queen", "AC/DC"), parseArtists("Queen\n\n queen \nAC/DC"))
    }
}
