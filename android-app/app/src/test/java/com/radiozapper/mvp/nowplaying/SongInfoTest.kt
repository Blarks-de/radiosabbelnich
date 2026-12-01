package com.radiozapper.mvp.nowplaying

import java.io.IOException
import kotlinx.coroutines.runBlocking
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

/** Dieselben Fälle wie tests/test_song_info.py im Docker-Projekt. */
class SongInfoTest {
    private fun release(date: String, album: String, vararg secondary: String) =
        Release(date, "Official", album, "Album", secondary.toList())

    private fun answer(title: String, first: String, vararg releases: Release) =
        listOf(Recording(title, first, releases.toList()))

    private val today = "2026-11-29"

    @Test
    fun fruehestesStudioalbumSchlaegtCompilations() {
        val data = answer(
            "Don’t Look Back in Anger", "1995-10-02",
            release("1995-01-01", "Stop the Clocks", "Compilation"),
            release("1995-10-02", "Morning Glory?"), release("2014", "Morning Glory?"),
        )
        assertEquals(
            ReleaseInfo("Morning Glory?", 1995),
            pickReleaseInfo(data, "Don't Look Back In Anger (Remastered)", today),
        )
    }

    @Test
    fun spaetesAlbumGibtNurDasJahr() {
        val data = answer("Burning Heart", "1985", release("2011", "When Seconds Count"))
        assertEquals(ReleaseInfo(null, 1985), pickReleaseInfo(data, "Burning Heart", today))
    }

    @Test
    fun angekuendigtesAlbumZaehltNicht() {
        val data = answer("Flying Blind", "2026-10-02", release("2027-02-26", "Flying Blind"))
        assertEquals(ReleaseInfo(null, 2026), pickReleaseInfo(data, "Flying Blind", today))
    }

    @Test
    fun andereTitelUndLeereAntworten() {
        assertNull(pickReleaseInfo(answer("Other Song", "1990", release("1990", "X")), "Alive", today))
        assertNull(pickReleaseInfo(emptyList(), "Alive", today))
    }

    @Test
    fun klammernUndFeatEntfallen() {
        assertEquals("Flying Blind", cleanName("Flying Blind (feat. Myles Kennedy & The Conspirators)"))
        assertEquals("Slash", cleanName("Slash feat. Someone"))
        assertEquals("The Dock of the Bay", cleanName("(Sittin' On) The Dock of the Bay"))
    }

    @Test
    fun wiederholtTauschtDieReihenfolgeUndMerktSichDasErgebnis() = runBlocking {
        val calls = mutableListOf<Pair<String, String>>()
        val lookup = SongInfoLookup(
            search = { artist, title ->
                calls += artist to title
                if (calls.size == 1) throw IOException("503")
                if (title == "Snowman") answer("Snowman", "2017", release("2017", "Christmas")) else emptyList()
            },
            pause = {}, nowMs = { 0 }, today = { today },
        )
        val expected = ReleaseInfo("Christmas", 2017)
        assertEquals(expected, lookup.get("Snowman", "Sia", true)) // "Titel - Interpret"
        assertEquals(listOf("Snowman" to "Sia", "Snowman" to "Sia", "Sia" to "Snowman"), calls)
        assertEquals(expected, lookup.get("Snowman", "Sia", true))
        assertEquals(3, calls.size)
    }

    @Test
    fun gibtAufOhneZuSpeichernUndSperrtFuenfMinuten() = runBlocking {
        var calls = 0
        var now = 0L
        val lookup = SongInfoLookup(
            search = { _, _ -> calls++; throw IOException("503") },
            pause = {}, nowMs = { now }, today = { today },
        )
        assertNull(lookup.get("A", "B", false))
        assertEquals(8, calls)
        assertNull(lookup.get("A", "B", false))
        assertEquals(8, calls)
        now = 300_000
        assertNull(lookup.get("A", "B", false))
        assertEquals(16, calls)
    }
}
