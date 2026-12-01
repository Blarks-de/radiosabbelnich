// Copyright (C) 2026 RadioSabbelNich
// This program is free software: you can redistribute it and/or modify
// it under the terms of the GNU General Public License version 3 (or
// later), as published by the Free Software Foundation. See LICENSE.

package com.radiozapper.mvp.logbook

import android.os.Bundle
import android.text.format.DateFormat
import android.view.View
import android.view.ViewGroup
import android.widget.ArrayAdapter
import android.widget.TextView
import android.widget.Toast
import androidx.appcompat.app.AppCompatActivity
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.lifecycleScope
import androidx.lifecycle.repeatOnLifecycle
import com.radiozapper.mvp.R
import com.radiozapper.mvp.databinding.ActivityLogbookBinding
import com.radiozapper.mvp.databinding.HeaderLogbookBinding
import java.util.Date
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch

/** Schalter, Aufbewahrung und die letzten 100 Einträge. */
class LogbookActivity : AppCompatActivity() {

    private lateinit var header: HeaderLogbookBinding
    private val entries = mutableListOf<LogEntry>()

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val binding = ActivityLogbookBinding.inflate(layoutInflater)
        setContentView(binding.root)
        // Einstellungen als Kopf der Liste, damit alles gemeinsam rollt.
        header = HeaderLogbookBinding.inflate(layoutInflater, binding.logList, false)
        binding.logList.addHeaderView(header.root, null, false)
        val adapter = object : ArrayAdapter<LogEntry>(this, android.R.layout.simple_list_item_2, android.R.id.text1, entries) {
            override fun getView(position: Int, convertView: View?, parent: ViewGroup): View {
                val view = super.getView(position, convertView, parent)
                val entry = entries[position]
                val time = DateFormat.getDateFormat(context).format(Date(entry.startedAtMs)) + " " +
                    DateFormat.getTimeFormat(context).format(Date(entry.startedAtMs))
                view.findViewById<TextView>(android.R.id.text1).text = "${entry.artist} - ${entry.title}"
                view.findViewById<TextView>(android.R.id.text2).text = "$time · ${entry.stationName}"
                return view
            }
        }
        binding.logList.adapter = adapter

        val db = TitleLogDb.get(this)
        // Bei ausgeschaltetem Logbuch wird auch nichts gelöscht.
        fun pruneIfEnabled() {
            if (LogbookSettings.isEnabled(this)) db.prune(LogbookSettings.retentionDays(this), System.currentTimeMillis())
        }
        pruneIfEnabled()

        header.logEnabledCheckbox.isChecked = LogbookSettings.isEnabled(this)
        header.logEnabledCheckbox.setOnCheckedChangeListener { _, checked -> LogbookSettings.setEnabled(this, checked) }
        header.retentionInput.setText(LogbookSettings.retentionDays(this).toString())
        header.saveRetentionButton.setOnClickListener {
            val days = header.retentionInput.text.toString().toIntOrNull()
            if (days == null || days !in RETENTION_DAYS_RANGE) {
                Toast.makeText(this, R.string.logbook_invalid_days, Toast.LENGTH_SHORT).show()
                return@setOnClickListener
            }
            LogbookSettings.setRetentionDays(this, days)
            pruneIfEnabled() // kürzere Aufbewahrung wirkt sofort
            Toast.makeText(this, R.string.logbook_saved, Toast.LENGTH_SHORT).show()
            lifecycleScope.launch { show(db.entries(), adapter) }
        }

        lifecycleScope.launch {
            repeatOnLifecycle(Lifecycle.State.STARTED) {
                while (true) {
                    show(db.entries(), adapter)
                    delay(10_000)
                }
            }
        }
    }

    private fun show(latest: List<LogEntry>, adapter: ArrayAdapter<LogEntry>) {
        header.emptyText.visibility = if (latest.isEmpty()) View.VISIBLE else View.GONE
        if (latest == entries) return
        entries.clear()
        entries.addAll(latest)
        adapter.notifyDataSetChanged()
    }
}
