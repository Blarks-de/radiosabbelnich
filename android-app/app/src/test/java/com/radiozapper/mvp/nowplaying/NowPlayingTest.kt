package com.radiozapper.mvp.nowplaying

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

private const val BOB_URL = "https://streams.radiobob.de/bob-live/mp3-192/mediaplayer"
private const val FFN_URL = "https://stream.ffn.de/ffn/mp3-192"
private const val NDR_URL = "https://icecast.ndr.de/ndr/ndr2/hamburg/mp3/128/stream.mp3"

/** Gleiche Fälle wie tests/test_now_playing.py im Docker-Projekt. */
class NowPlayingTest {

    @Test
    fun songsPass() {
        listOf(
            "Queen - Radio Ga Ga", "The Buggles - Video Killed the Radio Star", "Live - I Alone",
            "The Hits - Nowhere", "Tommy Tutone - 867-5309/Jenny", "will.i.am - Scream & Shout",
            "Oasis - Don't Look Back In Anger", "Heart - Barracuda",
            "Bruce Springsteen - Merry Christmas Baby (Live)",
        ).forEach { assertNotNull(it, splitSongTitle(it, listOf("Heart London"))) }
    }

    @Test
    fun stationTextsAndAdsAreNoSongs() {
        val cases = listOf(
            "RADIO BOB - Best of Rock" to null, "RADIO BOB - Blues" to null,
            "RADIO BOB - 80er Rock RWI Test B" to null, "R.SH Live" to null,
            "ROCK ANTENNE - Hamburg" to "ROCK ANTENNE Hamburg",
            "Rockland Radio - Mainz" to "Rockland Radio",
            "Leading Britain's Conversation - James Hanson" to "LBC UK",
            "OLDIE ANTENNE Hamburg" to null, "Spreeradio 80er" to null, "80s80s Digital Web" to null,
            "Hören - www.sender.example" to null, "Studio - 0800 1234567" to null,
            "Post - studio@sender.example" to null, "ffn - Jetzt einschalten" to null,
            "Antenne - Die besten Hits" to null, "" to null, null to null, " - Titel" to null,
            "Interpret - " to null, "BuLi - Regiotrailer" to null,
            "WOE Image TR05.1 REGIO (Purple Disco Machine - Hypnotized) OHNE" to null,
            "NDR 1 Welle Nord - Mein Radio. Mein Schleswig-Holstein." to null,
        )
        cases.forEach { (raw, name) -> assertNull(raw, splitSongTitle(raw, listOf(name))) }
    }

    @Test
    fun orderPerHost() {
        assertEquals(StreamOrder.NORMAL, streamOrder(BOB_URL))
        assertEquals(StreamOrder.NORMAL, streamOrder("http://streams.rsh.de/rsh-live/mp3-192/x"))
        assertEquals(StreamOrder.REVERSED, streamOrder(NDR_URL))
        assertEquals(StreamOrder.UNKNOWN, streamOrder(FFN_URL))
        assertEquals(StreamOrder.UNKNOWN, streamOrder("kein url"))
    }

    @Test
    fun ndrTitleIsSwapped() {
        val song = songFromStreamTitle("Wait - New Translations", NDR_URL, emptyList(), 1000L)!!
        assertEquals("New Translations - Wait", song.text)
        assertTrue(song.orderCertain)
        assertNull(song.endsAtMs)
    }

    @Test
    fun expiryOnlyForCertainNormalOrder() {
        val bob = songFromStreamTitle("Queen - Innuendo", BOB_URL, emptyList(), 1000L)!!
        assertTrue(bob.isRunning(1000L + MAX_TITLE_MS - 1))
        assertFalse(bob.isRunning(1000L + MAX_TITLE_MS + 1))
        val ffn = songFromStreamTitle("Snowman - Sia", FFN_URL, emptyList(), 1000L)!!
        assertFalse(ffn.orderCertain)
        assertNull(ffn.endsAtMs)
    }
}

class TitleMemoryTest {
    @Test
    fun firstSeenSurvivesSwitchingBackButNotALongBreak() {
        val memory = TitleMemory()
        assertEquals(100L, memory.firstSeen("a", "X - Y", 100L))
        memory.leave("a", 200L)
        assertEquals(100L, memory.firstSeen("a", "X - Y", 300L))
        assertEquals(400L, memory.firstSeen("a", "B - C", 400L))
        memory.leave("a", 500L)
        val later = 500L + 16 * 60_000L
        assertEquals(later, memory.firstSeen("a", "B - C", later))
    }
}
