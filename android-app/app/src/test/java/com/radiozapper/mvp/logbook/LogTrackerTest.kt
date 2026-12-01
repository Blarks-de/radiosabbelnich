package com.radiozapper.mvp.logbook

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Test

/** Merkregeln wie tests/test_logbook.py; das Zusammenfassen in SQLite prüft nur der Live-Test. */
class LogTrackerTest {
    private val tracker = LogTracker()

    private fun observe(second: Int, title: String = "Innuendo", station: String = "s1") = tracker.observe(
        Heard(station, "Sender Eins", "Queen", title, "Queen - $title", "sender", true), second * 1000L,
    )

    /** Alle 5 s wie im Service; liefert, was geschrieben würde. */
    private fun play(from: Int, to: Int) = (from..to step 5).mapNotNull { observe(it) }

    @Test
    fun kurzeBesucheZaehlenNicht() {
        assertEquals(emptyList<Sighting>(), play(0, 15))
        assertNull(observe(20, title = "Breakthru"))
    }

    @Test
    fun schreibtNachZwanzigSekundenUndDannMinuetlich() {
        val written = play(0, 150)
        assertEquals(listOf(20_000L, 80_000L, 140_000L), written.map { it.nowMs })
        assertEquals(listOf(0L to 0L), written.map { it.sinceMs to it.referenceMs }.distinct())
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

    @Test
    fun unterbrechungOhnePauseZaehltNeu() {
        play(1000, 1100)
        assertNull(observe(3000))
        val sighting = play(3005, 3020).single()
        assertEquals(3_000_000L to 3_000_000L, sighting.sinceMs to sighting.referenceMs)
    }

    @Test
    fun nachDerNachrichtenPauseGiltDerenBeginn() {
        play(1000, 1100)
        for (t in 1105..3000 step 5) tracker.pause(t * 1000L)
        val first = play(3025, 3045).single()
        assertEquals(3_025_000L to 1_105_000L, first.sinceMs to first.referenceMs)
        // Der nächste Song zählt wieder ab seinem eigenen Beginn.
        observe(3050, title = "Breakthru")
        assertEquals(3_050_000L, observe(3070, title = "Breakthru")!!.referenceMs)
    }

    @Test
    fun langeNachDerPauseZaehltSieNichtMehr() {
        tracker.pause(1_000_000)
        assertEquals(1_400_000L, play(1400, 1420).single().referenceMs)
    }
}
