# Copyright (C) 2026 RadioSabbelNich
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License version 3 (or
# later), as published by the Free Software Foundation. See LICENSE.

"""
stats_page.py — HTML der Statistik-Seite (/stats).

Diagramme sind reines HTML/CSS: keine Bibliothek, keine Anfrage nach außen.
Sendernamen und Songtitel kommen von fremden Servern und gehen deshalb nur
über textContent in die Seite, nie als HTML.
"""

STATS_PAGE_HTML = """<!doctype html>
<html lang="%%LANG%%" dir="%%DIR%%">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>RadioSabbelNich — 📊</title>
<link rel="icon" href="/favicon.ico">
<style>
  :root {
    color-scheme: light dark;
    --surface: #ffffff; --ink: #191919; --muted: #666666; --line: #e7e7e7;
    --s1: #257de0; --s2: #f47230; --s3: #00b894; --heat: 37,125,224;
  }
  @media (prefers-color-scheme: dark) {
    :root {
      --surface: #191919; --ink: #efefef; --muted: #9c9c9c; --line: #303030;
      --s1: #338ced; --s2: #e76624; --s3: #00a888; --heat: 51,140,237;
    }
  }
  body {
    font-family: system-ui, -apple-system, sans-serif; max-width: 720px;
    margin: 2rem auto; padding: 0 1rem; background: var(--surface); color: var(--ink);
  }
  h1 { font-size: 1.4rem; }
  h2 { font-size: 1.05rem; margin-top: 2rem; border-bottom: 1px solid var(--line); padding-bottom: .25rem; }
  .hint, .sub { color: var(--muted); font-size: .8rem; }
  .ranges { display: flex; gap: .5rem; }
  .ranges button {
    flex: 1; padding: .6rem; font-size: .95rem; border-radius: .5rem; cursor: pointer;
    border: 1px solid #999; background: none; color: inherit;
  }
  .ranges button[aria-pressed="true"] { border-color: #1abc9c; background: #1abc9c1a; font-weight: 600; }
  .legend { display: flex; flex-wrap: wrap; gap: .3rem 1rem; font-size: .8rem; color: var(--muted); }
  .key { display: inline-block; width: .7rem; height: .7rem; border-radius: 2px; margin-inline-end: .3rem; }
  .row { padding: .45rem 0; }
  .head { display: flex; justify-content: space-between; gap: .6rem; font-size: .9rem; }
  .head .name { min-width: 0; overflow-wrap: anywhere; }
  .head .value { white-space: nowrap; font-variant-numeric: tabular-nums; }
  .bar { display: flex; gap: 2px; height: 12px; margin: .2rem 0; }
  .bar span { display: block; min-width: 2px; background: var(--s1); }
  .bar span:last-child { border-radius: 0 4px 4px 0; }
  .badge {
    display: inline-block; margin-inline-start: .4rem; padding: .05rem .4rem; border-radius: 1rem;
    border: 1px solid #1abc9c; background: #1abc9c1a; font-size: .75rem; white-space: nowrap;
  }
  .best { background: #1abc9c12; border-radius: .4rem; margin: 0 -.4rem; padding-left: .4rem; padding-right: .4rem; }
  .few { opacity: .55; }
  .scroll { overflow-x: auto; }
  table { border-collapse: collapse; font-size: .8rem; width: 100%; }
  td, th { padding: .25rem .4rem; border-bottom: 1px solid var(--line); text-align: end; white-space: nowrap; }
  td:first-child, th:first-child { text-align: start; }
  #heatmap table { border-collapse: separate; border-spacing: 2px; width: auto; }
  #heatmap td, #heatmap th { border: 0; padding: 0; }
  #heatmap th:first-child {
    position: sticky; inset-inline-start: 0; background: var(--surface); padding-inline-end: .4rem;
    max-width: 9rem; overflow: hidden; text-overflow: ellipsis; font-weight: normal;
  }
  #heatmap thead th { color: var(--muted); font-weight: normal; text-align: center; }
  #heatmap td { width: 18px; min-width: 18px; height: 18px; border-radius: 3px; cursor: default; }
  #heatmap td.none { box-shadow: inset 0 0 0 1px var(--line); }
  #cell-info { min-height: 1.2em; }
  details { margin-top: .6rem; }
  summary { cursor: pointer; font-size: .85rem; color: var(--muted); }
  a.back { display: inline-block; margin-bottom: 1rem; }
</style>
</head>
<body>
<a class="back" href="/" data-i18n="cfg_back_link">← zurück zum Player</a>
<h1 data-i18n="stats_heading">📊 Statistik</h1>
<div class="ranges" role="group">
  <button type="button" data-range="7" data-i18n="stats_range_7">7 Tage</button>
  <button type="button" data-range="30" data-i18n="stats_range_30">30 Tage</button>
  <button type="button" data-range="all" data-i18n="stats_range_all">Alles</button>
</div>
<p id="error" class="hint"></p>

<h2 data-i18n="stats_ranking_heading">Sabbel-Ranking</h2>
<p class="hint" id="ranking-hint"></p>
<div class="legend">
  <span><i class="key" style="background:var(--s1)"></i><span data-i18n="stats_zap_speech">Moderation</span></span>
  <span><i class="key" style="background:var(--s2)"></i><span data-i18n="stats_zap_jingle">Jingle/Werbung</span></span>
  <span><i class="key" style="background:var(--s3)"></i><span data-i18n="stats_zap_manual">ZAPPEN!-Knopf</span></span>
</div>
<div id="ranking"></div>
<details id="few"><summary id="few-summary"></summary><div id="few-rows"></div></details>
<details>
  <summary data-i18n="stats_table_show">Alle Zahlen als Tabelle</summary>
  <div class="scroll"><table id="ranking-table"></table></div>
</details>

<h2 data-i18n="stats_heatmap_heading">Zapps pro Stunde nach Tageszeit</h2>
<p class="hint" data-i18n="stats_heatmap_hint">Je kräftiger, desto mehr Gesabbel. Leere Felder: unter 10 Minuten gemessen.</p>
<div class="scroll" id="heatmap"></div>
<p class="sub" id="cell-info"></p>

<h2 data-i18n="stats_gaps_heading">🔇 Lücken</h2>
<p class="hint" id="gaps-hint"></p>
<div id="gaps"></div>
<p class="sub" id="gaps-clean"></p>
<details id="gaps-recent">
  <summary data-i18n="stats_gaps_recent">Letzte Lücken und Abbrüche</summary>
  <div class="scroll"><table id="gaps-table"></table></div>
</details>

<h2 data-i18n="stats_songs_heading">Top-Songs</h2>
<p class="hint" id="songs-hint"></p>
<div id="songs"></div>
<h2 data-i18n="stats_artists_heading">Top-Interpreten</h2>
<div id="artists"></div>
<h2 data-i18n="stats_per_station_heading">Songs pro Sender</h2>
<div id="stations"></div>

<h2 data-i18n="stats_xmas_heading">🎄 Weihnachtslieder</h2>
<p class="hint" id="xmas-hint"></p>
<div id="xmas-stations"></div>
<h2 data-i18n="stats_xmas_songs">Meistgespielte Weihnachtslieder</h2>
<div id="xmas-songs"></div>

<script>
const I18N = %%I18N_JSON%%;
function t(key, vars) {
  let s = (I18N && I18N[key]) || key;
  // Rechts-nach-links: eingesetzte Werte als eigenen Textlauf kapseln.
  const rtl = document.documentElement.dir === 'rtl';
  for (const k in (vars || {})) s = s.replace('{' + k + '}', rtl ? '\\u2068' + vars[k] + '\\u2069' : vars[k]);
  return s;
}
document.querySelectorAll('[data-i18n]').forEach((el) => { el.textContent = t(el.getAttribute('data-i18n')); });

const LANG = document.documentElement.lang;
const LOCALE = "%%LOCALE%%";
const num = (v, digits = 1) => v.toLocaleString(LOCALE, {maximumFractionDigits: digits, minimumFractionDigits: digits});
const percent = (v) => v === null ? '–' : Math.round(v * 100) + ' %';
const hours = (s) => s < 3600 ? t('stats_minutes', {n: Math.round(s / 60)}) : t('stats_hours', {n: num(s / 3600)});
const day = (ts) => new Date(ts * 1000).toLocaleDateString(LOCALE);

function el(tag, cls, text) {
  const node = document.createElement(tag);
  if (cls) node.className = cls;
  if (text !== undefined) node.textContent = text;
  return node;
}

// segments: [[Anteil an der längsten Zeile, Farbe, Tooltip], ...]
function barRow(name, value, segments, sub) {
  const row = el('div', 'row');
  const head = el('div', 'head');
  const label = el('span', 'name', name);
  head.append(label, el('span', 'value', value));
  const bar = el('div', 'bar');
  for (const [share, color, tip] of segments) {
    if (share <= 0) continue;
    const part = el('span');
    part.style.width = (share * 100) + '%';
    if (color) part.style.background = color;
    if (tip) part.title = tip;
    bar.append(part);
  }
  row.append(head, bar);
  if (sub) row.append(el('div', 'sub', sub));
  return row;
}

function fill(id, rows) {
  const box = document.getElementById(id);
  box.textContent = '';
  if (rows.length) box.append(...rows);
  else box.append(el('p', 'hint', t('stats_empty')));
}

function stationRow(s, data, max) {
  const total = s.zaps_speech + s.zaps_jingle + s.zaps_manual;
  const segments = [];
  if (s.ranked && total) {
    const length = s.zaps_per_hour / max;
    for (const [count, color, key] of [[s.zaps_speech, 'var(--s1)', 'stats_zap_speech'],
                                       [s.zaps_jingle, 'var(--s2)', 'stats_zap_jingle'],
                                       [s.zaps_manual, 'var(--s3)', 'stats_zap_manual']]) {
      segments.push([length * count / total, color, t(key) + ': ' + count]);
    }
  }
  const sub = [t('stats_probe_share', {share: percent(s.probe_speech_share)}), hours(s.seconds)];
  if (s.zaps_german) sub.push(t('stats_german_skips', {n: s.zaps_german}));
  const value = s.ranked ? t('stats_per_hour', {n: num(s.zaps_per_hour)}) : t('stats_too_little');
  const row = barRow(s.name, value, segments, sub.join(' · '));
  if (!s.ranked) row.classList.add('few');
  if (s.id === data.best_station_id) {
    row.classList.add('best');
    row.querySelector('.name').append(el('span', 'badge', t('stats_best_badge')));
  }
  return row;
}

function rankingTable(ranking) {
  const table = document.getElementById('ranking-table');
  table.textContent = '';
  const head = table.createTHead().insertRow();
  for (const key of ['stats_col_station', 'stats_col_time', 'stats_col_rate', 'stats_zap_speech',
                     'stats_zap_jingle', 'stats_zap_manual', 'stats_col_german',
                     'stats_col_probe_share', 'stats_col_listen_share']) {
    head.append(el('th', '', t(key)));
  }
  const body = table.createTBody();
  for (const s of ranking) {
    const row = body.insertRow();
    for (const value of [s.name, hours(s.seconds), s.ranked ? num(s.zaps_per_hour) : '–',
                         s.zaps_speech, s.zaps_jingle, s.zaps_manual, s.zaps_german,
                         percent(s.probe_speech_share) + ' (' + s.probes + ')', percent(s.speech_share)]) {
      row.insertCell().textContent = value;
    }
  }
}

function heatmap(rows) {
  const box = document.getElementById('heatmap');
  const info = document.getElementById('cell-info');
  box.textContent = '';
  info.textContent = '';
  if (!rows.length) { box.append(el('p', 'hint', t('stats_empty'))); return; }
  const max = Math.max(0.1, ...rows.flatMap((r) => r.values.filter((v) => v !== null)));
  const table = el('table');
  const head = table.createTHead().insertRow();
  head.append(el('th'));
  for (let h = 0; h < 24; h++) head.append(el('th', '', h % 3 ? '' : String(h)));
  const body = table.createTBody();
  for (const station of rows) {
    const row = body.insertRow();
    const name = el('th', '', station.name);
    name.title = station.name;
    row.append(name);
    station.values.forEach((value, h) => {
      const cell = row.insertCell();
      const text = station.name + ', ' + t('stats_clock', {h}) + ': ' +
        (value === null ? t('stats_too_little') : t('stats_per_hour', {n: num(value)}));
      cell.title = text;
      if (value === null) cell.className = 'none';
      else cell.style.background = 'rgba(var(--heat),' + (0.1 + 0.9 * value / max) + ')';
      // Auf dem Handy gibt es kein Überfahren, nur das Antippen.
      for (const type of ['click', 'mouseenter']) cell.addEventListener(type, () => { info.textContent = text; });
    });
  }
  box.append(table);
}

const seconds = (s) => s < 60 ? num(s) + ' s'
  : Math.floor(Math.round(s) / 60) + ':' + String(Math.round(s) % 60).padStart(2, '0') + ' min';

function gaps(data) {
  const {stations, recent, clean} = data.gaps;
  const cfg = data.gap_check;
  const hint = document.getElementById('gaps-hint');
  hint.textContent = !cfg.enabled ? t('stats_gaps_off') : data.gaps_since
    ? t('stats_gaps_hint', {sec: num(cfg.min_seconds), db: num(cfg.threshold_dbfs, 0), date: day(data.gaps_since)}) : '';
  const max = Math.max(0.1, ...stations.map((s) => s.per_hour || 0));
  fill('gaps', stations.map((s) => {
    const sub = [t('stats_gaps_sub', {n: s.count, total: seconds(s.total), longest: seconds(s.longest)})];
    if (s.dead_air || s.dropouts) sub.push(t('stats_gaps_other', {dead: s.dead_air, drops: s.dropouts}));
    sub.push(hours(s.watched));
    const enough = s.per_hour !== null;
    const row = barRow(s.name, enough ? t('stats_per_hour', {n: num(s.per_hour)}) : t('stats_too_little'),
      [[(s.per_hour || 0) / max]], sub.join(' · '));
    if (!enough) row.classList.add('few');
    return row;
  }));
  document.getElementById('gaps-clean').textContent = clean ? t('stats_gaps_clean', {n: clean}) : '';

  document.getElementById('gaps-recent').hidden = !recent.length;
  const table = document.getElementById('gaps-table');
  table.textContent = '';
  const head = table.createTHead().insertRow();
  for (const key of ['stats_gaps_begin', 'stats_col_station', 'stats_gaps_length', 'stats_gaps_kind']) {
    head.append(el('th', '', t(key)));
  }
  const kinds = {silence: t('stats_gaps_silence'), dead_air: t('stats_gaps_dead_air'),
                 dropout: t('stats_gaps_dropout')};
  const body = table.createTBody();
  for (const gap of recent) {
    const row = body.insertRow();
    const when = new Date(gap.ts * 1000).toLocaleString(LOCALE, {dateStyle: 'short', timeStyle: 'medium'});
    for (const value of [when, gap.name, seconds(gap.seconds), kinds[gap.kind]]) {
      row.insertCell().textContent = value;
    }
  }
}

function render(data) {
  const ranked = data.ranking.filter((s) => s.ranked);
  const few = data.ranking.filter((s) => !s.ranked);
  const max = Math.max(0.1, ...ranked.map((s) => s.zaps_per_hour));
  document.getElementById('ranking-hint').textContent = data.stats_since
    ? t('stats_ranking_hint', {date: day(data.stats_since)}) : t('stats_ranking_nodata');
  fill('ranking', ranked.map((s) => stationRow(s, data, max)));
  document.getElementById('few').hidden = !few.length;
  document.getElementById('few-summary').textContent = t('stats_few_summary', {n: few.length});
  document.getElementById('few-rows').replaceChildren(...few.map((s) => stationRow(s, data, max)));
  rankingTable(data.ranking);
  heatmap(data.heatmap);
  gaps(data);

  document.getElementById('songs-hint').textContent = data.songs_since
    ? t('stats_songs_hint', {n: data.airings, date: day(data.songs_since)}) : t('stats_songs_nodata');
  const simple = (list, label, sub) => {
    const top = Math.max(1, ...list.map((x) => x.count ?? x.airings));
    return list.map((x) => barRow(label(x), String(x.count ?? x.airings),
      [[(x.count ?? x.airings) / top]], sub ? sub(x) : ''));
  };
  fill('songs', simple(data.songs, (s) => s.artist + ' – ' + s.title));
  fill('artists', simple(data.artists, (a) => a.artist));
  fill('stations', simple(data.stations, (s) => s.name, (s) => t('stats_distinct', {n: s.songs})));
  const xmas = data.christmas;
  document.getElementById('xmas-hint').textContent =
    t('stats_xmas_hint', {n: xmas.total, skipped: xmas.skipped});
  fill('xmas-stations', simple(xmas.stations, (s) => s.name,
    (s) => t('stats_xmas_skipped', {n: s.skipped})));
  fill('xmas-songs', simple(xmas.songs, (s) => (s.artist ? s.artist + ' – ' : '') + s.title));
}

let range = '30';
try { range = localStorage.getItem('statsRange') || range; } catch (e) { /* privater Modus */ }

async function load() {
  document.querySelectorAll('.ranges button').forEach((b) => b.setAttribute('aria-pressed', b.dataset.range === range));
  const error = document.getElementById('error');
  const wanted = range;
  const tz = Intl.DateTimeFormat().resolvedOptions().timeZone || '';
  try {
    const res = await fetch('/api/stats?range=' + wanted + '&tz=' + encodeURIComponent(tz));
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || res.status);
    if (wanted !== range) return;  // inzwischen umgeschaltet
    error.textContent = '';
    render(data);
  } catch (e) {
    error.textContent = t('common_error', {msg: e.message});
  }
}

document.querySelectorAll('.ranges button').forEach((button) => button.addEventListener('click', () => {
  range = button.dataset.range;
  try { localStorage.setItem('statsRange', range); } catch (e) { /* privater Modus */ }
  load();
}));
load();

// Als Fenster über dem Player (siehe dort): "zurück" schließt nur das Fenster.
if (window.parent !== window && window.parent.closeConfig) {
  document.addEventListener('click', (ev) => {
    if (!ev.target.closest('a[href="/"]')) return;
    ev.preventDefault();
    window.parent.closeConfig();
  });
}
</script>
</body>
</html>
"""
