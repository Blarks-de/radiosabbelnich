#!/usr/bin/env python3
# Copyright (C) 2026 RadioSabbelNich
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License version 3 (or
# later), as published by the Free Software Foundation. See LICENSE.

"""
i18n.py — Übersetzungstabelle für die Benutzerdialoge des Web-Interfaces
(_PAGE_HTML/_CONFIG_PAGE_HTML/_MUSIC_PAGE_HTML in webui.py). Reine
Domänenlogik ohne Bezug zu StreamSource/SwitcherState, analog zu
news_break.py/stt_filter.py.

Übersetzt wird NUR, was der Nutzer im Browser sieht (Labels, Buttons,
Überschriften, alert()/confirm()-Dialoge, dynamische Statuszeilen). Log-
Meldungen, Code-Kommentare und die vom Backend geworfenen ValueError-Texte
(settings_store.py/station_import.py/stations_store.py) bleiben bewusst
deutsch -- siehe CLAUDE.md ("Alles auf Deutsch" für Code/Logs) und SESSION.md
(Scope-Entscheidung beim Einbau dieses Features).

Seit 2026-08-12 (Umstellung Basissprache): Englisch ist die im Code
eingebettete Basis-/Fallback-Sprache (_BASE_STRINGS unten, IMMER vollständig
-- jeder in den Templates verwendete Key muss hier existieren, siehe
_check_i18n_coverage() in webui.py). Weitere Sprachen (z.B. Deutsch) kommen
als externe "Sprachpakete" aus language/*.lng (analog zu Windows-
Sprachpaketen: eine Datei pro Sprache, Klartext-Format, ohne Neubau des
Basis-Codes nachrüstbar -- Rebuild des Docker-Images reicht). Eine .lng-Datei
muss NICHT vollständig sein: fehlt ein Key, fällt genau dieser Key für diese
Sprache automatisch auf die englische Basis zurück (siehe _discover_languages()
unten) -- kein hartes Scheitern wie früher, als "de" UND "en" für jeden Key
zwingend vorhanden sein mussten.

STRINGS bleibt nach außen (webui.py) unverändert nach Key gruppiert
(STRINGS[key][lang_code]), damit _render_i18n_variants()/_check_i18n_coverage()
in webui.py ohne Änderung weiterlaufen -- nur wie STRINGS/LANGUAGES intern
zustande kommen, hat sich geändert (Code+Datei-Merge statt reinem
Code-Dict).
"""

import glob
import logging
import os

log = logging.getLogger("i18n")

# Wie bei web/qrcode.js & Co.: __file__-relativ, weil im Container alles
# unterhalb von /app/ landet (siehe CLAUDE.md, "Host-Layout und
# Container-Layout") -- language/ ist hier bewusst die EINE Ausnahme von
# "jede Datei einzeln per COPY", weil _discover_languages() unten den
# ganzen Ordner zur Laufzeit durchsucht (glob): eine neue .lng-Datei soll
# durch bloßes Ablegen + Rebuild wirken, ohne dass zusätzlich noch eine
# COPY-Zeile im Dockerfile ergänzt werden muss (dort deshalb ein einziges
# "COPY language/ language/" statt einer Zeile pro Datei, siehe Dockerfile).
LANGUAGE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "language")

# ---------------------------------------------------------------------------
# Englische Basis -- IMMER vollständig, das garantiert _check_i18n_coverage()
# in webui.py beim Modul-Import (prüft nur noch gegen diese eine Sprache,
# nicht mehr gegen alle). Reihenfolge/Gruppierung folgt den Seiten, auf denen
# die Keys verwendet werden (siehe Abschnittskommentare) -- rein zur
# Lesbarkeit, ohne Bedeutung fürs Programm.
# ---------------------------------------------------------------------------
_BASE_STRINGS = {
    'usage_intro': 'I originally had RadioSabbelNich built just for myself. But GitHub sometimes shows almost 100 downloads after an update.',
    'usage_question': 'May your radio anonymously report once a day that it’s running?',
    'usage_detail': 'The radio sends the report type, version, days since the last report (up to 30) and whether the first was at least 90 days ago to radiosabbelnich.de. No ID or listening history. Change this under System.',
    'usage_no': 'No, thanks',
    'usage_yes': 'Yes, daily',
    'usage_toggle': 'Optional report',
    'usage_quote': 'Or, Vasili, one ping only.',
    'usage_once': 'Just once',
    'usage_geo': 'Allow an estimate of my country and area from my IP. The IP is never stored.',
    'usage_done': 'The radio has already tried to send a report. No further reports will be sent.',
    # ---- Gemeinsame Texte (Player- und Config-Seite) ----
    'common_save': 'Save',
    'common_cancel': 'Cancel',
    'common_edit': 'Edit',
    'common_delete': 'Delete',
    'common_error': 'Error: {msg}',
    'common_loading': 'Loading …',
    'common_unknown': 'unknown',

    # ---- Config-Seite: Reiter, Karten, Senderliste ----
    'cfg_tab_stations': 'Stations',
    'cfg_tab_breaks': 'Breaks & zapping',
    'cfg_tab_speech': 'Speech detection',
    'cfg_tab_music': 'Music',
    'cfg_tab_system': 'System',
    'cfg_info_toggle': 'Show explanation',
    'cfg_close': 'Close',
    'cfg_restart_badge': 'Restart required',
    'cfg_restart_badge_title': 'Takes effect only after restarting the container.',
    'cfg_restart_mount_title': 'Mounting a different host folder (.env) requires a container restart; picking a subfolder works immediately.',
    'cfg_stations_heading': '📻 Station list',
    'cfg_add_open_btn': '＋ Add station',
    'cfg_add_dialog_heading': 'Add station',
    'cfg_add_tab_single': 'Single',
    'cfg_add_tab_import': 'M3U import',
    'cfg_add_tab_csv': 'CSV file',
    'cfg_csv_desc': 'Compares a CSV file with the station list. New stations are added, disabled, to "Unsortiert"; existing ones get their origin and extra details. Nothing is deleted.',
    'cfg_csv_file_label': 'CSV file (UTF-8, 2 MB at most)',
    'cfg_csv_preview_btn': 'Preview',
    'cfg_csv_apply_btn': 'Import',
    'cfg_csv_new': 'New: {n}',
    'cfg_csv_existing': 'Already in the list: {n}',
    'cfg_csv_skipped': 'Skipped: {n}',
    'cfg_csv_invalid': 'Faulty: {n}',
    'cfg_csv_line': 'Line {line}',
    'cfg_csv_r_status': 'status {status}, report only',
    'cfg_csv_r_duplicate': 'appears twice',
    'cfg_csv_r_row': 'wrong number of columns or text too long',
    'cfg_csv_r_name': 'name missing or invalid',
    'cfg_csv_r_url': 'not a valid http/https address',
    'cfg_csv_r_ambiguous': 'name matches several stations, nothing imported',
    'cfg_csv_r_other_country': 'same name but a different country, nothing imported',
    'cfg_csv_r_manual': 'origin set by hand is kept',
    'cfg_csv_r_origin': 'country or state not recognised',
    'cfg_csv_too_big': 'The file is larger than 2 MB.',
    'cfg_csv_result': '{added} new (disabled) in "Unsortiert", {updated} existing stations updated.',
    'cfg_csv_details': 'Details from the CSV import',
    'cfg_csv_f_homepage': 'Website',
    'cfg_csv_f_country': 'Country',
    'cfg_csv_f_state': 'State',
    'cfg_csv_f_city': 'City',
    'cfg_csv_f_language': 'Language',
    'cfg_csv_f_jahrzehnt': 'Decade',
    'cfg_csv_f_genre': 'Genre',
    'cfg_csv_f_programm': 'Programme',
    'cfg_csv_f_wortanteil': 'Talk share',
    'cfg_csv_f_werbung': 'Advertising',
    'cfg_csv_f_quelle': 'Source',
    'cfg_csv_f_sicherheit': 'Confidence',
    'cfg_csv_f_geprueft_am': 'Checked on',
    'cfg_csv_f_status': 'Status',
    'cfg_csv_f_bemerkung': 'Note',
    'cfg_col_name': 'Name',
    'cfg_col_origin': 'Origin',
    'cfg_col_format': 'Codec/bitrate',
    'cfg_col_lang': 'Lang.',
    'cfg_empty_categories': 'Empty: {list}',
    'cfg_german_heading': '🇩🇪 Skip German songs',
    'cfg_desc_stations': 'The checkbox puts a station into rotation. Click a row to see the stream URL.',
    'cfg_desc_import': 'Checks an M3U playlist and adds new stations, disabled, to "Unsortiert".',
    'cfg_desc_si': 'Flag, logo, codec/bitrate and chatter light in the station list.',
    'cfg_desc_news': 'Plays your own MP3 instead of radio on the hour and half hour.',
    'cfg_desc_protect': 'No automatic zapping while one of these artists is playing.',
    'cfg_desc_german': 'Switches away from songs sung in German.',
    'cfg_desc_buffer': 'How many stations are kept ready for smooth switching.',
    'cfg_desc_stt': 'Detects real presenter talk using speech-to-text.',
    'cfg_desc_stt_lang': 'Models and thresholds per language.',
    'cfg_desc_cat_lang': 'Which language is checked per category. Saves as you select.',
    'cfg_desc_calib': 'Finds a suitable confidence threshold for a language.',
    'cfg_desc_night': 'Suggests a language per station; you confirm each suggestion.',
    'cfg_desc_fingerprint': 'Learned jingles and ads.',
    'cfg_desc_player': 'Folders with your music collection.',
    'cfg_desc_log': 'Records which songs were played.',
    'cfg_desc_stats': 'Chatter ranking and top songs on the start page.',
    'cfg_desc_songstats': 'Figures for monitoring and calibration.',
    'cfg_desc_tls': 'Encrypted access to the web interface.',
    'cfg_desc_stream': 'Address for external players such as VLC.',
    'cfg_desc_update': 'Tells you about new versions and installs them at the press of a button.',
    'cfg_desc_language': 'Language of the web interface.',
    'cfg_desc_resources': 'Usage of RadioSabbelNich itself.',

    # ---- Sender-Gewichtung ----
    'cfg_col_weight': 'Weight',
    'cfg_weight_label': 'Weight (0–9)',
    'cfg_weight_hint': '0 = normal, 9 = ten times as often.',
    'cfg_weight_less': 'Less often',
    'cfg_weight_more': 'More often',
    'idx_weight_title': 'Weight {weight}: comes up more often',
    'idx_buffered_heading': 'Buffering in parallel',
    'idx_buffered_back_title': 'Previously played station',
    'idx_buffered_gone': '{name} is not delivering right now, keeping the current station.',

    # ---- Player-Seite (Startseite) ----
    'idx_prev_title': 'Previous station',
    'idx_prev_btn': '⏮ Back',
    'idx_next_title': 'Next station',
    'idx_next_btn': 'Next ⏭',
    'idx_prev_img_alt': 'Previous station',
    'idx_next_img_alt': 'Next station',
    'idx_start_title': 'Start',
    'idx_stop_title': 'Stop',
    'idx_mute_btn': '🔇 Mute',
    'idx_qr_vlc_title': 'QR code for the stream address (VLC & co.)',
    'idx_qr_vlc_label': 'VLC Stream',
    'idx_qr_phone_title': 'QR code for this web interface (to open on your phone)',
    'idx_qr_phone_label': 'Phone Remote',
    'idx_qr_modal_close_aria': 'Close',
    'idx_qr_modal_title': 'Address to scan',
    'idx_qr_modal_copy_btn': '📋 Copy address',
    'idx_zapping_error_title': 'Delete the last incorrectly detected ad clip from the database',
    'idx_zapping_error_btn': '🛑 Zap error',
    'idx_gesabbel_title': "Switch immediately because someone's talking right now",
    'idx_gesabbel_btn': '⚡ ZAP!',
    'idx_mark_german_title': 'Mark the currently recognized song as German-language (for future skipping)',
    'idx_mark_german_btn': '🇩🇪 German!',
    'idx_mark_german_done_btn': '✓ Marked as German',
    'idx_mark_german_saved': '🇩🇪 Marked as German.',
    'idx_manual_edit_title': 'Enter or correct the title/artist/year of the current song manually',
    'idx_manual_edit_btn': '✏️ Name manually',
    'idx_manual_edit_done_btn': '✏️ Edit',
    'idx_manual_edit_modal_close_aria': 'Close',
    'idx_manual_edit_modal_title': 'Name song manually',
    'idx_manual_edit_field_title': 'Title',
    'idx_manual_edit_field_artist': 'Artist',
    'idx_manual_edit_field_year': 'Release year (optional)',
    'idx_manual_edit_save_btn': '💾 Save',
    'idx_manual_edit_cancel_btn': 'Cancel',
    'idx_manual_edit_saved': '✏️ Song named manually.',
    'idx_manual_edit_required_error': 'Title and artist are required.',
    'idx_manual_edit_year_error': 'Year must be a four-digit number (or empty).',
    'idx_news_break_skip_title': 'Play a different clip during the news break (break stays active)',
    'idx_news_break_skip_btn': '⏭ Different break clip',
    'idx_filter_toggle_title': 'Pause/resume automatic speech detection entirely',
    'idx_filter_disable_btn': 'Disable chatter filter',
    'idx_filter_enable_btn': 'Enable chatter filter',
    'idx_bs_meter_label': '🤥 Bullshit-o-meter',
    'idx_vu_meter_label': '🔊 Level',
    'idx_stt_meter_label': '🗣 STT (speech-to-text) filter',
    'idx_stt_meter_off': 'STT off',
    'idx_fp_indicator_label': '🔎 Fingerprint',
    'idx_fp_state_idle': '⚪ Idle',
    'idx_fp_state_match': '🔴 Match: {label}',
    'idx_fp_state_learned': '🟢 Learned',
    'idx_fp_last_learned': 'Last learned: {time}',
    'idx_fp_last_match': 'Last recognized: {time}',
    'idx_fp_never': 'never',
    'idx_stations_heading': 'Stations',
    'idx_listeners_heading': 'Listeners',
    'idx_config_link': '⚙ Manage stations',
    'idx_connection_lost': 'Connection to server lost …',
    'idx_current_playing': '📻 Now playing: {name}',
    'idx_no_station_active': 'No station active',
    'idx_news_break': '📰 Break',
    'idx_filter_off': 'Filter off',
    'idx_listeners_unavailable': 'Listener info unavailable.',
    'idx_listeners_none': 'No listeners currently connected.',
    'idx_song_pending': 'not recognized yet',
    'idx_song_released': 'Released {year}',
    'idx_tags_added': 'Tags added to “{file}”: {tags}',
    'idx_stats_link': 'Statistics',
    'cfg_stats_heading': '📊 Statistics',
    'cfg_stats_hint': 'Shows the 📊 button on the start page with the chatter ranking and top songs. Counting always runs, even while the page is switched off.',
    'cfg_stats_checkbox': 'Show the statistics page',
    'cfg_stats_saved': 'Statistics setting saved.',
    'cfg_si_heading': '🏷 Station info',
    'cfg_si_hint': 'Shows flag, logo, codec/bitrate and the chatter light in the station list. When switched on, the server queries radio-browser.info and the logo addresses; the browser loads everything from this server only. Values can be set by hand per station under “Edit”.',
    'cfg_si_checkbox': 'Show station info',
    'cfg_si_green': 'Light green up to (zaps per hour)',
    'cfg_si_red': 'Light red from (zaps per hour)',
    'cfg_si_min_hours': 'Grey below (hours of data in 30 days)',
    'cfg_si_country_label': 'Country',
    'cfg_si_country_placeholder': '2 letters, empty = automatic',
    'cfg_si_state_label': 'German state',
    'cfg_si_state_auto': 'automatic',
    'cfg_si_logo_placeholder': 'Logo URL (empty = automatic)',
    'cfg_si_refresh_btn': 'Fetch info again',
    'cfg_si_refresh_started': 'Fetching station info.',
    'si_chatter_value': '{value} zaps per hour',
    'si_chatter_unknown': 'Not enough data yet',
    'si_state_bw': 'Baden-Württemberg',
    'si_state_by': 'Bavaria',
    'si_state_be': 'Berlin',
    'si_state_bb': 'Brandenburg',
    'si_state_hb': 'Bremen',
    'si_state_hh': 'Hamburg',
    'si_state_he': 'Hesse',
    'si_state_mv': 'Mecklenburg-Western Pomerania',
    'si_state_ni': 'Lower Saxony',
    'si_state_nw': 'North Rhine-Westphalia',
    'si_state_rp': 'Rhineland-Palatinate',
    'si_state_sl': 'Saarland',
    'si_state_sn': 'Saxony',
    'si_state_st': 'Saxony-Anhalt',
    'si_state_sh': 'Schleswig-Holstein',
    'si_state_th': 'Thuringia',
    'stats_heading': '📊 Statistics',
    'stats_range_7': '7 days',
    'stats_range_30': '30 days',
    'stats_range_all': 'All',
    'stats_ranking_heading': 'Chatter ranking',
    'stats_ranking_hint': 'Zaps per hour, chattiest first. News breaks and station outages are not counted. Counting since {date}.',
    'stats_ranking_nodata': 'Nothing counted yet. The ranking fills up while the radio is running.',
    'stats_zap_speech': 'Presenter talk',
    'stats_zap_jingle': 'Jingle/ad',
    'stats_zap_manual': 'ZAP! button',
    'stats_per_hour': '{n} /h',
    'stats_too_little': 'not enough data',
    'stats_best_badge': '🏆 Least chatter',
    'stats_probe_share': 'Talk in spot checks: {share}',
    'stats_german_skips': 'German-song skips: {n}',
    'stats_minutes': '{n} min measured',
    'stats_hours': '{n} h measured',
    'stats_few_summary': 'Stations with less than 1 hour of data ({n})',
    'stats_table_show': 'All numbers as a table',
    'stats_col_station': 'Station',
    'stats_col_time': 'Time',
    'stats_col_rate': 'Zaps/h',
    'stats_col_german': 'German skip',
    'stats_col_probe_share': 'Spot checks (count)',
    'stats_col_listen_share': 'Talk while playing',
    'stats_heatmap_heading': 'Zaps per hour by time of day',
    'stats_heatmap_hint': 'The stronger the colour, the more chatter. Empty cells: less than 10 minutes measured.',
    'stats_clock': '{h}:00',
    'stats_songs_heading': 'Top songs',
    'stats_artists_heading': 'Top artists',
    'stats_per_station_heading': 'Songs per station',
    'stats_songs_hint': 'From the title logbook: {n} plays you heard in this period. Logbook since {date}.',
    'stats_songs_nodata': 'The title logbook is empty. Switch it on in the settings.',
    'stats_distinct': '{n} different songs',
    'stats_empty': 'No data in this period.',
    'cfg_log_heading': '📒 Title logbook',
    'cfg_log_hint': 'Records which songs played on the station you are listening to. The data stays on your server.',
    'cfg_log_checkbox': 'Keep a logbook',
    'cfg_log_days_label': 'Keep for (days)',
    'cfg_log_show': 'Show the last 100 entries',
    'cfg_log_empty': 'No entries yet.',
    'cfg_log_saved': 'Logbook settings saved.',
    'cfg_protect_heading': '🛡 No zapping here',
    'cfg_protect_hint': 'So there is no zapping when the presenter feels the need to talk over the song: if the station reports that one of these artists is playing, there is no automatic switching. The ZAP! button always works.',
    'cfg_protect_checkbox': 'Protection list active',
    'cfg_protect_artists_label': 'Artists, one per line',
    'cfg_protect_minutes_label': 'Maximum minutes if the song length is unknown',
    'cfg_protect_saved': 'Protection list saved.',
    'idx_song_paused_no_listeners': '⏸ song recognition paused (no listeners)',
    'idx_song_acoustid_rate_limited': '⚠️ AcoustID rate limit reached',
    'idx_song_acoustid_network': '⚠️ AcoustID unreachable',
    'idx_song_acoustid_error': '⚠️ AcoustID error (code {code})',
    'idx_listeners_col_ip': 'IP',
    'idx_listeners_col_since': 'Connected since',
    'idx_listeners_col_client': 'Client',
    'idx_meta_updated': 'Updated: {time}',
    'idx_qr_vlc_modal_title': 'Stream address to scan (VLC & co.)',
    'idx_qr_phone_modal_title': 'Web interface address to scan',
    'idx_address_copied': '📋 Address copied.',
    'idx_copy_failed': 'Copy failed: {msg}',
    'idx_clip_deleted': '✓ Clip deleted',
    'idx_switched_back_to': ' — back to {name}',
    'idx_zap_switching': '🗣️ Switching …',
    'idx_news_break_skip_switching': '📰 Picking a different clip …',
    'idx_filter_switching': 'Toggling chatter filter …',
    'idx_music_mode_active': '🎵 Player active — radio paused',
    'idx_stopped': '⏸ Stopped',
    'idx_resume_btn': '▶ Resume',
    'idx_music_mode_short': '🎵 Music',

    # ---- Radio/Musiksammlung-Modus-Umschalter ----
    'mode_radio_btn': '📻 Radio',
    'mode_music_btn': '🎵 Player',
    'mode_radio_alt': 'Radio',
    'mode_music_alt': 'Player',
    'idx_mode_switching': 'Switching mode …',

    # ---- Musiksammlung-Seite (/musik) ----
    'music_heading': '🎵 Player',
    'music_root_label': 'Music folder:',
    'music_root_change_link': 'Change path',
    'music_categories_heading': 'Categories',
    'music_favorites_heading': 'Favorites',
    'music_query_failed': 'Query failed.',
    'music_play_title': 'Play',
    'music_stop_title': 'Stop',
    'music_prev_title': 'Previous track',
    'music_next_title': 'Next track',
    'music_now_playing': '🎵 {file} ({index}/{total})',
    'music_idle': 'Ready — tap ▶ to play.',
    'music_switch_hint': 'Switch to 🎵 Player above first.',
    'music_back_link': 'back to the radio player',

    # ---- Config-Seite (/config) ----
    'cfg_back_link': '← back to player',
    'cfg_heading': '⚙ Manage stations',
    'cfg_news_break_heading': '📰 Music in the news break',
    'cfg_news_break_hint': 'Plays a random local MP3 instead of a radio station on the hour/half hour. The folder below lives under a <strong>container-internal path</strong> — the actual host folder (e.g. an SMB mount) is mounted via <code>NEWS_MP3_FOLDER</code> in <code>.env</code> to <code>/app/news_mp3</code> and needs a restart of the container for that. Click in the folder browser to pick the subfolder you want.',
    'cfg_active_label': 'enabled',
    'cfg_nb_folder_label': 'MP3 folders (container paths)',
    'cfg_nb_folders_hint': 'Titles are picked at random from all folders and their subfolders. A title only repeats once all have played. ✕ removes just the entry, never any files. Changes apply after saving.',
    'cfg_nb_folder_add': 'Add folder',
    'cfg_nb_folder_choose': 'Choose a folder in the browser first.',
    'cfg_nb_folder_known': 'This folder is already in the list.',
    'cfg_nb_folder_unsaved': 'not saved yet',
    'cfg_nb_folder_count': 'MP3s: {n}',
    'cfg_nb_folder_empty': '⚠ contains no MP3s, is skipped',
    'cfg_nb_folder_missing': '⚠ missing or not readable, is skipped',
    'cfg_nb_folder_forbidden': '⚠ outside the allowed folder, is skipped',
    'cfg_nb_folder_pending': 'is being read …',
    'cfg_nb_folder_remove': 'Remove entry',
    'cfg_nb_folders_total': 'Total: {n} (each file counted once)',
    'news_break_unusable': '📰 News break: no usable MP3 folder, the radio simply keeps playing.',
    'cfg_nb_window_label': 'Time window (minutes)',
    'cfg_nb_hours_enabled_label': 'only active during certain hours',
    'cfg_nb_hour_start_label': 'from hour',
    'cfg_nb_hour_end_label': 'to hour',
    'cfg_nb_adskip_enabled_label': 'skip the ad block after the break (experimental)',
    'cfg_nb_adskip_hint': 'In the last few seconds of the break MP3, already connects to the station in the background and listens for music — if it finds it in time, playback resumes directly in the music instead of a live ad block. Best-effort: no live radio stream can be fast-forwarded, so a longer ad block still plays live like today.',
    'cfg_nb_adskip_lead_label': 'lead time before break end (seconds)',
    'cfg_nb_speechgate_hint': 'Only starts the break once speech is currently detected on the live station in addition to the time window — prevents a purely time-based trigger while music is still playing. Without detected speech, the time window simply passes and the break is skipped for that occasion.',
    'cfg_nb_speechgate_enabled_label': 'only start the break when speech is detected (experimental)',
    'cfg_nb_speechgate_window_label': 'tolerance window around :00/:30 (minutes)',
    'cfg_nb_speechgate_streak_label': 'required consecutive speech windows',
    'cfg_nb_tag_label': 'write missing tags to the MP3s',
    'cfg_nb_tag_hint': 'After playback, adds missing details (artist, title, album, year) to the file. Existing details are kept and nothing is renamed. For this, artist and title are sent to Apple/iTunes and MusicBrainz.',
    'cfg_nb_tag_readonly': '⚠ The MP3 folder is mounted read-only. To allow writing, add NEWS_MP3_MODE=rw to .env and recreate the container.',
    'cfg_music_library_heading': '🎵 Music collection (player)',
    'cfg_music_library_hint': 'The player goes through the folders in list order, alphabetically within each, every file only once. Subfolders are included. ✕ removes just the entry, never any files. Changes apply after saving, and to running playback from the next start.',
    'cfg_music_library_folder_label': 'Music folders (container paths)',
    'cfg_music_library_saved': '🎵 Player settings saved.',
    'cfg_nb_not_player': 'These folders only apply to the break. The player\'s folders are under',
    'cfg_ml_not_break': 'These folders only apply to the player. The folders for the break are under',
    'cfg_ml_folder_count': 'Tracks: {n}',
    'cfg_ml_folder_empty': '⚠ contains no playable tracks, is skipped',
    'cfg_ml_unusable': '⚠ No usable folder, the player stays silent.',
    'cfg_new_station_heading': 'New station',
    'cfg_add_name_placeholder': 'Name',
    'cfg_add_url_placeholder': 'Stream URL (https://...)',
    'cfg_enabled_label': 'enabled',
    'cfg_add_btn': 'Add',
    'cfg_import_heading': '📻 Station import',
    'cfg_import_hint': 'Downloads an M3U playlist and listens to each station for a few seconds: only stations that deliver audio continuously (not just when connecting) are kept. New stations land <strong>disabled</strong> in the "Unsorted" category — you decide via checkbox who joins the rotation. Can take a few minutes for a long list.',
    'cfg_import_url_label': 'Playlist URL',
    'cfg_import_btn': 'Import stations',
    'cfg_stream_heading': '🔗 Streaming address',
    'cfg_stream_hint': 'Address shown on the home page under "Streaming via VLC" (to enter into an external player). Leave empty to derive it automatically from the address the home page is currently being accessed with in the browser.',
    'cfg_stream_url_label': 'Stream URL',
    'cfg_tls_heading': '🔒 HTTPS',
    'cfg_tls_hint': 'Encrypts access to the web interface (player page and this config page) via TLS. Needs a certificate at <code>TLS_CERT_FILE</code>/<code>TLS_KEY_FILE</code> in <code>.env</code> (host paths to PEM files, e.g. generated via <code>certbot</code>) — without those, this checkbox has no effect and the web interface keeps running over HTTP. <strong>Only takes effect after restarting the container</strong> (<code>docker compose up -d --build radiosabbelnich</code>), not immediately like most other settings here. The Icecast stream itself independently gets an additional HTTPS port automatically as soon as the same certificates are set in <code>.env</code> — there is no separate switch for that.',
    'cfg_tls_checkbox_label': 'HTTPS for the web interface enabled',
    'cfg_update_check_heading': '🔄 Automatic update check',
    'cfg_update_check_hint': 'Checks every 24h via pure read access against GitHub whether the <code>main</code> branch is ahead of this installation. There is currently NO image registry deployment for the Docker installation — the way to update is <code>./radiosabbelnich.sh update</code> in the repository directory (git pull plus rebuild in one step). No auto-update, no automatic installation — if available, only a hint appears at the top of this page and the player page.',
    'cfg_update_check_checkbox': 'Automatically check for updates',
    'update_banner_text': '🔄 Update available ({version}) — run ./radiosabbelnich.sh update in the repository directory.',
    'update_banner_changelog_link': "What's new?",
    'update_btn': 'Update now',
    'update_confirm': 'Install {version}? The radio keeps playing while the update is built and drops out briefly at the restart.',
    'update_available': '🔄 Update available ({version})',
    'update_step_fetch': '🔄 Fetching the update …',
    'update_step_build': '🔄 Building the new version, the radio keeps playing. This can take several minutes …',
    'update_step_restart': '🔄 Restarting, back in a moment …',
    'update_done': '✅ Updated to {version}.',
    'update_failed': '⚠ Update not installed: {reason}',
    'update_rolled_back': '⚠ The new version did not start. The previous one is running again.',
    'update_reason_network': 'The server could not reach the download source.',
    'update_reason_local': 'Files changed on the server get in the way. Details: ./radiosabbelnich.sh update',
    'update_reason_build': 'Building the new version failed.',
    'update_reason_other': 'Unexpected error. Details: journalctl for radiosabbelnich-update',
    'update_helper_silent': '⚠ The update helper on the server does not respond.',
    'cfg_update_install_hint': 'To install updates at the press of a button, run this once on the server: <code>./radiosabbelnich.sh install-updater</code>',
    'cfg_update_check_now': 'Check for updates now',
    'cfg_update_none': 'No newer version available.',
    'cfg_buffer_heading': '⏱ Buffer settings',
    'cfg_buffer_hint': 'The next stations in rotation order run in the background and buffer audio so switches happen smoothly. More seconds/stations = smoother, but more bandwidth/CPU.',
    'cfg_buffer_seconds_label': 'Seconds per buffered station',
    'cfg_buffer_count_label': 'Number of pre-buffered stations',
    'cfg_stt_heading': '🗣 STT speech filter',
    'cfg_stt_hint': 'Additional signal via speech-to-text: detects whether coherent speech in the respectively expected language is currently audible (actual presenting) or not (music sung in that language also counts as "no speech" then) — complements VAD/heuristic, which often misjudges pure singing as speech. <strong>Vosk</strong> is lightweight and Pi-friendly, <strong>Whisper</strong> more accurate but noticeably more resource-hungry. Which language applies to which station is set per station below (falls back to the category default further down if not set per station).',
    'cfg_stt_status_loading': 'Loading status …',
    'cfg_stt_engine_label': 'Engine',
    'cfg_stt_engine_vosk_option': 'Vosk (lightweight, Pi-friendly)',
    'cfg_stt_engine_whisper_option': 'Whisper (more accurate, more resource-hungry)',
    'cfg_stt_whisper_size_label': 'Whisper model size',
    'cfg_stt_interval_label': 'Sample interval (seconds)',
    'cfg_stt_combine_label': 'Combination with VAD/heuristic',
    'cfg_stt_combine_and_option': 'AND — both must say "speech" (recommended)',
    'cfg_stt_combine_or_option': 'OR — either is enough',
    'cfg_stt_lang_heading': '🌐 STT languages',
    'cfg_stt_lang_hint': 'One Vosk model path per language (only relevant with engine "Vosk" — each language needs its own model) and an empirically determined confidence threshold (see README). Entering an existing language code again updates it instead of duplicating it.',
    'cfg_stt_lang_col_code': 'Language',
    'cfg_stt_lang_col_vosk_path': 'Vosk model path',
    'cfg_stt_lang_col_threshold': 'Threshold',
    'cfg_stt_lang_col_status': 'Status',
    'cfg_stt_lang_code_placeholder': 'e.g. en',
    'cfg_stt_lang_add_btn': '+ Add/update language',
    'cfg_stt_lang_status_unknown': 'not loaded yet',
    'cfg_stt_lang_status_ok': '✅ loaded',
    'cfg_stt_lang_status_error': '⚠ {error}',
    'cfg_stt_lang_saved': 'Language saved.',
    'cfg_stt_lang_deleted': 'Language deleted.',
    'cfg_stt_lang_delete_confirm': "Really delete language '{code}'? Categories assigned to it will fall back to German afterwards.",
    'cfg_stt_lang_delete_entry_only': 'Remove entry only',
    'cfg_stt_lang_delete_files_btn': '+ Delete files',
    'cfg_stt_lang_delete_files_confirm': "Really delete language '{code}' AND its downloaded model files from disk? This frees up space but cannot be undone — the model has to be downloaded again to use this language later. Categories assigned to it will fall back to German afterwards.",
    'cfg_stt_lang_download_btn': '⬇️ Download',
    'cfg_stt_lang_download_hint': 'Downloads a known Vosk model automatically, unpacks it and adds it above — no console access needed. The confidence threshold is set to a placeholder and should be calibrated afterwards using the wizard below.',
    'cfg_stt_lang_download_progress_bytes': '{done} MB of {total} MB ({pct}%)',
    'cfg_stt_lang_download_progress_unknown': '{done} MB downloaded …',
    'cfg_stt_lang_download_extracting': 'Extracting …',
    'cfg_stt_lang_download_installing': 'Installing …',
    'cfg_stt_lang_download_failed': 'Download failed: {error}',
    'cfg_stt_lang_download_done': "Language '{code}' downloaded and installed.",
    'cfg_stt_cat_lang_heading': '🏷 Category languages',
    'cfg_stt_cat_lang_hint': 'Sets which of the languages configured above is checked for stations of which category — only applies to stations without their own language set in the station list above. Categories without a selection default to German.',
    'cfg_stt_cat_lang_default': '(default: German)',
    'cfg_stt_cat_lang_saved': 'Category language saved.',
    'cfg_station_lang_label': 'STT language (overrides category)',
    'cfg_station_lang_default': '(default: category)',
    'cfg_station_lang_badge_title': 'STT language override for this station',
    'cfg_stt_calib_heading': '🧪 Threshold calibration',
    'cfg_stt_calib_hint': 'Determines a suggestion for a language\'s <code>confidence_threshold</code>, using the same method as the original German calibration (see README): first listen in on a station with guaranteed real speech in that language for a few minutes, then a music station in the same language. Select stations for this manually on the <a href="/">player page</a> — calibration itself never switches anything. Requirement: the STT filter and chatter filter above must be active. For Vosk, the language must already be set up with a model path under "🌐 STT-Sprachen" (not needed for Whisper).',
    'cfg_stt_calib_start_btn': '🧪 Start calibration',
    'cfg_stt_calib_active_label': 'Calibrating:',
    'cfg_stt_calib_stage_speech_btn': '🗣 Speech stage',
    'cfg_stt_calib_stage_music_btn': '🎵 Music stage',
    'cfg_stt_calib_stop_btn': 'Cancel',
    'cfg_stt_calib_col_speech': '🗣 Speech samples',
    'cfg_stt_calib_col_music': '🎵 Music samples',
    'cfg_stt_calib_no_samples': 'no samples yet',
    'cfg_stt_calib_summary': '{count} sample(s), confidence min {min} / max {max} / avg {mean}',
    'cfg_stt_calib_suggestion_clean': '✅ Suggestion: {threshold} (speech and music separate cleanly in the measured sample)',
    'cfg_stt_calib_suggestion_warn': '⚠ Suggestion: {threshold} — speech and music overlap in the measured sample, no clean separating value found. Collect more samples or check the stations.',
    'cfg_stt_calib_apply_btn': 'Apply',
    'cfg_stt_calib_applied': 'Threshold applied.',
    'cfg_stt_calib_samples_summary': 'Show recent samples',
    'cfg_stt_calib_no_text': '(no text detected)',
    'cfg_stt_calib_lang_required': 'Language code must not be empty.',
    'cfg_night_scan_heading': '🌙 Nightly station scan',
    'cfg_night_scan_hint': 'Automatically detects each station\'s spoken language via Whisper (no language-specific model needed, unlike Vosk above) and suggests it — NEVER applied automatically, every suggestion below must be confirmed. Most resource-friendly at night once the configured time window is reached; the "Scan now" button works anytime regardless.',
    'cfg_night_scan_hours_enabled_label': 'only active during certain hours (automatic run)',
    'cfg_night_scan_whisper_size_label': 'Whisper model size',
    'cfg_night_scan_timeout_label': 'Max. wait time per station (seconds)',
    'cfg_night_scan_min_speech_label': 'Minimum speech amount (seconds)',
    'cfg_night_scan_concurrency_label': 'Stations at once',
    'cfg_night_scan_saved': 'Nightly scan settings saved.',
    'cfg_night_scan_start_btn': '🌙 Scan now',
    'cfg_night_scan_stop_btn': 'Stop',
    'cfg_night_scan_starting': 'Starting …',
    'cfg_night_scan_progress': '{checked} of {total} checked ({current} …)',
    'cfg_night_scan_failed': 'Scan failed: {error}',
    'cfg_night_scan_done': 'Scan finished: {scanned} of {total} stations checked.',
    'cfg_night_scan_col_station': 'Station',
    'cfg_night_scan_col_result': 'Result',
    'cfg_night_scan_no_suggestions': 'No open suggestions.',
    'cfg_gaps_heading': '🔇 Gap check',
    'cfg_gaps_hint': 'Records silence on the playing station for the statistics page. Pauses shorter than the minimum length do not count, network dropouts are listed separately.',
    'cfg_gaps_checkbox': 'Record gaps',
    'cfg_gaps_threshold': 'Silence below (dBFS)',
    'cfg_gaps_min': 'Minimum length (seconds)',
    'cfg_gaps_saved': 'Gap check settings saved.',
    'stats_gaps_heading': '🔇 Gaps',
    'stats_gaps_hint': 'Silence of {sec} s or more below {db} dBFS on the playing station. Checked since {date}.',
    'stats_gaps_off': 'The gap check is switched off.',
    'stats_gaps_sub': 'Gaps: {n} · total: {total} · longest: {longest}',
    'stats_gaps_other': 'Dead air: {dead} · dropouts: {drops}',
    'stats_gaps_clean': 'Stations without a gap: {n}',
    'stats_gaps_recent': 'Latest gaps and dropouts',
    'stats_gaps_begin': 'Start',
    'stats_gaps_length': 'Length',
    'stats_gaps_kind': 'Type',
    'stats_gaps_silence': 'Silence',
    'stats_gaps_dead_air': 'Dead air',
    'stats_gaps_dropout': 'Dropout',
    'stats_xmas_heading': '🎄 Christmas songs',
    'stats_xmas_hint': 'Played {n} times, {skipped} of them skipped.',
    'stats_xmas_skipped': '{n} skipped',
    'stats_xmas_songs': 'Most played Christmas songs',
    'ait_heading': '🧪 AI check of the samples',
    'ait_intro': "Listen first, then judge only the marked section, the rest is context. The AI verdict appears after your click, and your judgement can't be changed afterwards.",
    'ait_empty': 'No test selection yet.',
    'ait_progress': '{done} of {total} judged',
    'ait_play_section': 'Section',
    'ait_play_all': 'Whole recording',
    'ait_stop': 'Stop',
    'ait_rate_speech': 'Ads/chatter',
    'ait_rate_music': 'Music',
    'ait_rate_unknown': "Don't know",
    'ait_next': 'Next sample',
    'ait_all_done': 'All samples judged.',
    'ait_yours': 'You: {rating}',
    'ait_ai': 'AI: {category}, {confidence} %',
    'ait_pending': 'AI verdict still pending',
    'ait_green': 'GREEN: sample is fine',
    'ait_yellow': 'YELLOW: please listen yourself',
    'ait_red': 'RED: probably a false detection',
    'ait_cat_ad': 'Ad',
    'ait_cat_talk': 'Chatter',
    'ait_cat_jingle': 'Jingle',
    'ait_cat_unsure': 'Unsure',
    'ait_kind_match': 'Known sample recognized',
    'ait_kind_switched': 'Newly learned, then switched',
    'ait_kind_kept': 'Newly learned, not switched',
    'ait_threshold': 'Threshold for green and red (%)',
    'ait_filter_all': 'All',
    'ait_results': 'Judged samples',
    'ait_summary': 'Result',
    'ait_hit_total': 'Overall',
    'ait_hits': '{hits} of {n} correct ({percent})',
    'ait_hit_hint': 'The AI category is compared with your judgement. "Unsure" counts as a miss, your "Don\'t know" is left out.',
    'ait_false_green': 'Music wrongly GREEN: {n}',
    'ait_false_red': 'Ads/chatter wrongly RED: {n}',
    'ait_cost': 'Cost at list price: {cost} for {n} samples (free tier: 0)',
    'ait_cost_all': 'Projected for all {n} stored samples: {cost}',
    'trl_heading': '🎬 Learn trailers',
    'trl_intro': 'Every press of ZAP leaves a recording here. Move the marker to the first sound of the trailer and confirm. Only then is it learned. Songs do not belong here.',
    'trl_blind': 'Measuring phase: {done} of {total} trailers marked. Until then the AI answer stays hidden so it does not influence you.',
    'trl_empty': 'No open recordings.',
    'trl_open': 'New recordings ({n})',
    'trl_pressed': 'pressed at {sec} s',
    'trl_ai': 'AI: {category}',
    'trl_start': 'Trailer starts at {sec} s',
    'trl_start_label': 'Start of the trailer',
    'trl_play_mark': 'From marker',
    'trl_yes': 'Learn trailer',
    'trl_yes_sure': 'The AI says: {category}. Learn it as a trailer anyway?',
    'trl_no': 'No trailer',
    'trl_skipped': 'Probably no trailer ({n})',
    'trl_learned': 'Learned trailers ({n})',
    'trl_hit_count': 'Hits: {n}',
    'trl_remove': 'Remove',
    'trl_remove_sure': 'Remove this trailer and its hits?',
    'trl_hits': 'Hits in trial mode ({n})',
    'trl_trial': 'For now, hits are only noted, nothing is switched. Please judge them, that is how the threshold gets set.',
    'trl_summary': 'From {threshold} points: {right} right, {wrong} wrong',
    'trl_hit': 'trailer #{id}, {score} points',
    'trl_would': 'would switch',
    'trl_would_not': 'would not switch',
    'trl_play_hit': 'What was on',
    'trl_right': 'Right',
    'trl_wrong': 'Wrong',
    'trl_cat_trailer': 'Trailer',
    'trl_err_quiet': 'Too quiet or too uniform here to learn anything. Please move the marker.',
    'trl_err_gone': 'This recording no longer exists.',
    'trl_err_invalid': 'Invalid input.',
    'idx_xmas_btn': 'Christmas!',
    'idx_xmas_title': 'Remember the current song as a Christmas song and switch on',
    'idx_xmas_saved': 'Remembered as a Christmas song, switching on',
    'cfg_xmas_heading': '🎄 Skip Christmas songs',
    'cfg_xmas_mode': 'Skip',
    'cfg_xmas_mode_off': 'off',
    'cfg_xmas_mode_period': 'only during the period',
    'cfg_xmas_mode_always': 'always',
    'cfg_xmas_start': 'From (day.month.)',
    'cfg_xmas_end': 'To (day.month.)',
    'cfg_xmas_online': 'Check unknown titles online (artist and title are sent to Apple/iTunes)',
    'cfg_xmas_saved': 'Christmas setting saved',
    'cfg_xmas_mark_btn': '🎄 Christmas',
    'cfg_xmas_unmark_btn': 'Not Christmas',
    'cfg_origin_heading': 'Origin: deviations (radio-browser.info)',
    'cfg_origin_col_stored': 'Stored',
    'cfg_origin_col_found': 'Found',
    'cfg_origin_rb_online': 'radio-browser: reachable',
    'cfg_origin_rb_offline': 'radio-browser: not reachable',
    'cfg_night_scan_result_detected': 'Detected: {language} ({pct}%)',
    'cfg_night_scan_result_music': 'Mostly music, no speech detected',
    'cfg_night_scan_result_unreachable': 'Not reachable',
    'cfg_night_scan_confirm_btn': 'Apply',
    'cfg_night_scan_dismiss_btn': 'Discard',
    'cfg_night_scan_confirmed': 'Language applied.',
    'cfg_night_scan_col_status': 'Status',
    'cfg_night_scan_status_active': 'active',
    'cfg_night_scan_status_disabled': 'disabled',
    'cfg_night_scan_coverage': '{activeScanned} of {activeTotal} active, {disabledScanned} of {disabledTotal} disabled stations scanned so far.',
    'cfg_fingerprint_heading': '🗑 Fingerprint database',
    'cfg_fingerprint_hint': 'Deletes all learned jingle/ad clips (not the station list). Detection then starts learning from scratch again.',
    'cfg_fingerprint_clear_btn': 'Clear clip DB',
    'cfg_songstats_heading': '🎵 Song recognition – statistics',
    'cfg_songstats_hint': 'Metrics from the existing song-recognition tables, for observing/calibrating -- purely informational.',
    'cfg_song_skip_german_label': 'Skip songs marked as German',
    'cfg_song_skip_german_saved': 'Saved.',
    'cfg_song_auto_language_label': 'Detect German vocals automatically (Whisper)',
    'cfg_song_auto_language_hint': 'Checks every not-yet-classified song with Whisper and marks it as German once the confidence threshold is reached. Costs some CPU per new song, the model is downloaded on first use. Manual markings always win.',
    'cfg_song_auto_language_model': 'Whisper model',
    'cfg_song_auto_language_confidence': 'Confidence threshold (0–1)',
    'cfg_songstats_disabled': 'Song recognition is disabled -- no statistics available.',
    'cfg_songstats_local_heading': 'Local fingerprinting (phase 1)',
    'cfg_songstats_entries': 'Entries in DB',
    'cfg_songstats_with_title': 'with title',
    'cfg_songstats_without_title': 'without title',
    'cfg_songstats_matchlog': 'Logged comparisons',
    'cfg_songstats_period': 'Collection period',
    'cfg_songstats_hitrate': 'Hit rate',
    'cfg_songstats_hitrate_hint': '(*) Tautological -- hit/miss is derived directly from the comparison against the current threshold, not an independent ground truth.',
    'cfg_songstats_threshold': 'Current threshold',
    'cfg_songstats_gap': 'Hit/miss separation',
    'cfg_songstats_gap_clean': 'Clean gap, e.g. {value} would separate all data seen so far',
    'cfg_songstats_gap_overlap': 'No clean gap -- miss max {miss}, hit min {hit}, overlapping',
    'cfg_songstats_gap_insufficient': 'Not enough data yet (need both hits and misses)',
    'cfg_songstats_percentiles_summary': 'Similarity percentiles & histogram',
    'cfg_songstats_hits': 'Hits',
    'cfg_songstats_misses': 'Misses',
    'cfg_songstats_stations_summary': 'Top stations',
    'cfg_songstats_songs_summary': 'Most-played recognized songs',
    'cfg_songstats_lang_german': '🇩🇪 German',
    'cfg_songstats_lang_not_german': '— not German',
    'cfg_songstats_lang_unknown': '❓ unclassified',
    'cfg_songstats_mark_german_btn': 'Mark German',
    'cfg_songstats_unmark_german_btn': 'Mark not German',
    'cfg_songstats_acoustid_heading': 'AcoustID cloud fallback (phase 2)',
    'cfg_songstats_acoustid_key': 'API key configured',
    'cfg_songstats_yes': 'yes',
    'cfg_songstats_no': 'no',
    'cfg_songstats_acoustid_laststatus': 'Last status',
    'cfg_songstats_acoustid_status_none': '– (no attempt yet)',
    'cfg_songstats_acoustid_status_ok': '✅ OK',
    'cfg_songstats_acoustid_status_rate_limited': '⚠️ Rate limit reached',
    'cfg_songstats_acoustid_status_network': '⚠️ Unreachable',
    'cfg_songstats_acoustid_status_error': '⚠️ Error (code {code})',
    'cfg_songstats_acoustid_today': 'Requests today',
    'cfg_songstats_acoustid_week': 'Requests last 7 days',
    'cfg_songstats_acoustid_total': 'Requests total',
    'cfg_songstats_acoustid_since': 'since',
    'cfg_songstats_acoustid_outcomes': 'Outcomes (hit/no match/rate limit/error/network)',
    'cfg_songstats_acoustid_successrate': 'Success rate',
    'cfg_songstats_acoustid_hint': 'AcoustID is free (fair-use limit of 3 requests/second).',
    'cfg_songstats_acoustid_hint_legacy': 'AcoustID is free (fair-use limit of 3 requests/second). {legacy} request(s) from before the switch from AudD to AcoustID are excluded from these numbers.',
    'cfg_resources_heading': '💾 Resource usage',
    'cfg_resources_hint': 'Current usage of RadioSabbelNich itself (not the host), refreshed every 5 seconds.',
    'cfg_resources_ram_total': 'Total RAM',
    'cfg_resources_ram_breakdown': 'of which Python / ffmpeg',
    'cfg_resources_cpu_total': 'Total CPU',
    'cfg_resources_ffmpeg_count': 'Running ffmpeg processes',
    'cfg_resources_fingerprint_db': 'Fingerprint DB',
    'cfg_resources_log': 'Log file (incl. rotation)',
    'cfg_resources_whisper_cache': 'Whisper model cache',
    'cfg_language_heading': '🌐 Language',
    'cfg_language_hint': 'Language of the web interface (player and config page). Takes effect immediately for new page loads; this page reloads automatically after saving. The initial value comes from <code>UI_LANGUAGE</code> in <code>.env</code>, after that the setting saved here always wins.',
    'cfg_language_label': 'Interface language',

    # ---- Breadcrumb-Ordner-Browser (News-Break und Musiksammlung) ----
    'cfg_folder_selected': 'Selected: {path}',
    'cfg_folder_error': '⚠ Not readable: {msg}',
    'cfg_folder_empty': '(no subfolders)',

    # ---- Config-Seite: dynamische Meldungen (JavaScript) ----
    'cfg_load_stations_failed': 'Could not load station list: {msg}',
    'cfg_no_stations_in_category': 'No stations in this category.',
    'cfg_disable_all_btn': 'Disable all',
    'cfg_disable_all_title': 'Disable all {count} enabled stations in "{cat}"',
    'cfg_disable_all_confirm': 'Really disable all {count} enabled stations in "{cat}"?',
    'cfg_disable_all_done': '{count} stations in "{cat}" disabled.',
    'cfg_saved': 'Saved.',
    'cfg_field_url_placeholder': 'Stream URL',
    'cfg_delete_confirm': 'Really delete "{name}"?',
    'cfg_deleted': 'Deleted.',
    'cfg_probe': 'Try',
    'cfg_probe_stop': 'STOP',
    'cfg_probe_title': 'Listen to this station; STOP returns to the previous one. All listeners hear it.',
    'idx_probe_playing': 'Trying out: {name}',
    'cfg_added': 'Added.',
    'cfg_load_settings_failed': 'Could not load settings: {msg}',
    'cfg_stt_status_disabled': 'Status: disabled.',
    'cfg_stt_status_active': 'Status: ✅ {engine} active.',
    'cfg_stt_status_error': 'Status: ⚠ disabled ({error}).',
    'cfg_stt_status_model_not_loadable': 'model not loadable',
    'cfg_buffer_saved': 'Buffer settings saved.',
    'cfg_stream_saved': 'Streaming address saved.',
    'cfg_tls_saved': 'HTTPS setting saved — takes effect only after restarting the container.',
    'cfg_update_check_saved': 'Update-check setting saved.',
    'cfg_news_break_saved': 'News break saved.',
    'cfg_stt_saved': 'STT speech filter saved.',
    'cfg_import_progress_error': 'Error querying progress: {msg}',
    'cfg_import_loading_playlist': 'Loading playlist …',
    'cfg_import_checking': 'Checking stations … {checked} of {total}',
    'cfg_import_failed': 'Import failed: {error}',
    'cfg_import_result': '{checked} stations checked, {working} deliver audio continuously, {added} new (disabled) in "Unsorted" — check the box to enable.',
    'cfg_import_starting': 'Starting import …',
    'cfg_fingerprint_clear_confirm': 'Really delete ALL learned fingerprint clips? This cannot be undone.',
    'cfg_fingerprint_cleared': '{cleared} clip(s) deleted from the fingerprint database.',
    'cfg_invalid_response': 'Invalid response from server',
    'cfg_host_path_mounted': '📁 Currently mounted from host path: {path} (change via {envVar} in .env + restart the container)',
    'cfg_host_path_unknown': "Host path unknown (container hasn't run with this display yet -- docker compose up -d --build radiosabbelnich will show it afterwards).",
    'cfg_language_saved': 'Language saved — reloading page …',
}


def _parse_lng_file(path: str):
    """Liest eine .lng-Datei: Key=Value, eine Zeile pro Eintrag, '#'-Zeilen
    sind Kommentare, '#!'-Zeilen sind reservierte Metadaten (code=.../
    name=.../flag=.../dir=rtl). Wert wird NUR am Zeilenende (\\r\\n) getrimmt, nicht an den
    Rändern -- mindestens ein Wert (idx_switched_back_to) hat ein
    bedeutungstragendes führendes Leerzeichen, weil er im Frontend direkt an
    einen anderen String angehängt wird. Split am ERSTEN '=', Werte dürfen
    also selbst '=' enthalten."""
    meta = {}
    translations = {}
    with open(path, encoding="utf-8") as f:
        for lineno, raw_line in enumerate(f, start=1):
            line = raw_line.rstrip("\r\n")
            if not line.strip():
                continue
            if line.startswith("#!"):
                key, sep, value = line[2:].partition("=")
                if sep:
                    meta[key.strip()] = value.strip()
                continue
            if line.lstrip().startswith("#"):
                continue
            if "=" not in line:
                log.warning("%s:%d: Zeile ohne '=' ignoriert: %r", path, lineno, line)
                continue
            key, _, value = line.partition("=")
            translations[key.strip()] = value
    return meta, translations


def _discover_languages():
    """Baut aus _BASE_STRINGS (immer vollständig) + allen language/*.lng-
    Dateien (dürfen unvollständig sein -- fehlende Keys fallen einzeln auf
    Englisch zurück) das komplette Sprachen-Set. 'en' ist IMMER vorhanden,
    auch ohne jede .lng-Datei (Basissprache direkt im Code, siehe
    Moduldoc) -- language/ fehlt z.B. in einem minimalen Testaufbau ohne
    Probleme."""
    lang_strings = {"en": dict(_BASE_STRINGS)}
    lang_names = {"en": "English"}
    # Flagge je Sprache: Dateiname (ohne .svg) unter web/flags/. Englisch hat
    # keine .lng-Datei, deshalb steht der Union Jack hier fest.
    lang_flags = {"en": "gb"}
    # Schreibrichtung, nur für Rechts-nach-links-Sprachen ("#!dir=rtl").
    lang_dirs = {}
    if not os.path.isdir(LANGUAGE_DIR):
        return lang_strings, lang_names, lang_flags, lang_dirs
    for path in sorted(glob.glob(os.path.join(LANGUAGE_DIR, "*.lng"))):
        try:
            meta, translations = _parse_lng_file(path)
        except OSError as exc:
            log.warning("⚠ Sprachdatei %s konnte nicht gelesen werden: %s", path, exc)
            continue
        code = meta.get("code", "").strip().lower()
        if not code:
            log.warning("⚠ Sprachdatei %s hat keine '#!code=...'-Zeile -- übersprungen.", path)
            continue
        unknown = sorted(set(translations) - set(_BASE_STRINGS))
        if unknown:
            log.warning(
                "⚠ Sprachdatei %s (%s): %d Key(s) ohne Entsprechung in der englischen Basis "
                "(vermutlich veraltet): %s", path, code, len(unknown), unknown,
            )
        missing = sorted(set(_BASE_STRINGS) - set(translations))
        if missing:
            log.debug(
                "Sprachdatei %s (%s): %d Key(s) fehlen, fallen auf Englisch zurück: %s",
                path, code, len(missing), missing,
            )
        merged = dict(_BASE_STRINGS)
        merged.update({k: v for k, v in translations.items() if k in _BASE_STRINGS})
        lang_strings[code] = merged
        lang_names[code] = meta.get("name", code)
        lang_flags[code] = meta.get("flag", "").strip().lower()
        if meta.get("dir", "").strip().lower() == "rtl":
            lang_dirs[code] = "rtl"
    return lang_strings, lang_names, lang_flags, lang_dirs


# _LANG_STRINGS: {code: {key: value}}, jede Sprache garantiert vollständig
# (fehlende Keys wurden beim Merge oben schon aufgefüllt) -- STRINGS/
# LANGUAGES/LANGUAGE_NAMES/LANGUAGE_FLAGS/LANGUAGE_DIRS sind die Namen, die webui.py von
# hier liest.
_LANG_STRINGS, LANGUAGE_NAMES, LANGUAGE_FLAGS, LANGUAGE_DIRS = _discover_languages()
LANGUAGES = set(_LANG_STRINGS)

# Wieder nach Key gruppiert (wie vor der .lng-Umstellung) -- _render_i18n_variants()/
# _check_i18n_coverage() in webui.py lesen STRINGS unverändert weiter.
STRINGS = {key: {lang: _LANG_STRINGS[lang][key] for lang in LANGUAGES} for key in _BASE_STRINGS}

_env_lang = os.environ.get("UI_LANGUAGE", "en").strip().lower()
if _env_lang not in LANGUAGES:
    if os.environ.get("UI_LANGUAGE"):
        log.warning(
            "⚠ UI_LANGUAGE=%r ungültig (verfügbar: %s) -- Fallback auf 'en'.",
            _env_lang, sorted(LANGUAGES),
        )
    _env_lang = "en"
DEFAULT_LANGUAGE = _env_lang


def validate():
    """Wirft AssertionError, wenn ein Key nicht in allen geladenen Sprachen
    vorkommt -- durch den Fallback-Merge in _discover_languages() eigentlich
    immer erfüllt, bleibt aber als billiges Sicherheitsnetz gegen
    Programmierfehler in dieser Datei selbst stehen. webui.py gleicht beim
    Modul-Import zusätzlich die tatsächlich in den Templates verwendeten
    Keys gegen STRINGS ab (siehe dortiger _check_i18n_coverage())."""
    for key, variants in STRINGS.items():
        missing = LANGUAGES - set(variants)
        assert not missing, f"i18n.STRINGS[{key!r}] fehlt Sprache(n) {missing}"


validate()
