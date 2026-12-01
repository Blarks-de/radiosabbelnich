package com.radiozapper.mvp.logbook

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Test

/** Merkregeln wie tests/test_logbook.py; das Zusammenfassen in SQLite prüft nur der Live-Test. */
class LogTrackerTest {
    private val tracker = LogTracker()
    private fun observe(second: Int, title: String = "Innuendo", station: String = "s1") =
        tracker.observe(station, "Sender Eins", "Queen", title, second * 1000L)

    @Test
    fun kurzeBesucheZaehlenNicht() {
        for (t in 0..19) assertNull(observe(t))
        assertNull(observe(25, title = "Breakthru"))
    }

    @Test
    fun schreibtNachZwanzigSekundenUndDannMinuetlich() {
        val written = (0..150).mapNotNull { observe(it) }
        assertEquals(listOf(20_000L, 80_000L, 140_000L), written.map { it.nowMs })
        assertEquals(listOf(0L), written.map { it.sinceMs }.distinct())
    }

    @Test
    fun andererSenderOderSongUndResetFangenNeuAn() {
        observe(0)
        assertNotNull(observe(20))
        assertNull(observe(25, station = "s2"))
        assertNotNull(observe(45, station = "s2"))
        tracker.reset()
        assertNull(observe(50, station = "s2"))
        assertEquals(50_000L, observe(70, station = "s2")!!.sinceMs)
    }
}
