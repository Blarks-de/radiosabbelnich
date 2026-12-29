# Copyright (C) 2026 RadioSabbelNich
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License version 3 (or
# later), as published by the Free Software Foundation. See LICENSE.

"""
ai_review_page.py — HTML der Testseite /ki-test (Blindtest der KI-Prüfung).

Abgespielt wird über Web Audio statt <audio>: nur so beginnt und endet der
markierte Abschnitt auf die Millisekunde genau. Sendernamen und KI-Texte
gehen nur über textContent in die Seite, nie als HTML.
"""

AI_REVIEW_PAGE_HTML = """<!doctype html>
<html lang="%%LANG%%" dir="%%DIR%%">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>RadioSabbelNich — 🧪</title>
<link rel="icon" href="/favicon.ico">
<style>
  :root {
    color-scheme: light dark;
    --surface: #ffffff; --ink: #191919; --muted: #666666; --line: #e7e7e7;
    --green: #0b7a4b; --yellow: #8a6100; --red: #c0271a;
  }
  @media (prefers-color-scheme: dark) {
    :root {
      --surface: #191919; --ink: #efefef; --muted: #9c9c9c; --line: #303030;
      --green: #3ecf8e; --yellow: #e5b53c; --red: #ff7b6e;
    }
  }
  body {
    font-family: system-ui, -apple-system, sans-serif; max-width: 720px;
    margin: 2rem auto; padding: 0 1rem; background: var(--surface); color: var(--ink);
  }
  h1 { font-size: 1.4rem; }
  h2 { font-size: 1.05rem; margin-top: 2rem; border-bottom: 1px solid var(--line); padding-bottom: .25rem; }
  .hint { color: var(--muted); font-size: .85rem; }
  .sample { border: 1px solid var(--line); border-radius: .5rem; padding: .8rem; margin: .6rem 0; }
  .name { font-weight: 600; overflow-wrap: anywhere; }
  .track { position: relative; height: 1.4rem; margin: .7rem 0; background: var(--line); border-radius: .3rem; overflow: hidden; }
  .section { position: absolute; top: 0; bottom: 0; background: #1abc9c; }
  .head { position: absolute; top: 0; bottom: 0; inset-inline-start: 0; width: 2px; background: var(--ink); }
  .buttons { display: flex; flex-wrap: wrap; gap: .5rem; margin: .5rem 0; }
  button {
    padding: .6rem .8rem; font-size: .95rem; border-radius: .5rem; cursor: pointer;
    border: 1px solid #999; background: none; color: inherit;
  }
  .rate button { flex: 1 1 8rem; }
  button.main, button[aria-pressed="true"] { border-color: #1abc9c; background: #1abc9c1a; font-weight: 600; }
  button:disabled { opacity: .45; cursor: default; }
  .light { font-weight: 600; }
  .light::before { content: "● "; }
  .light.green { color: var(--green); } .light.yellow { color: var(--yellow); } .light.red { color: var(--red); }
  .reason { overflow-wrap: anywhere; }
  input[type=number] { width: 4.5rem; padding: .3rem; font-size: 1rem; }
  ul { padding-inline-start: 1.2rem; }
  a.back { display: inline-block; margin-bottom: 1rem; }
  p { margin: .4rem 0; }
</style>
</head>
<body>
<a class="back" href="/" data-i18n="cfg_back_link">← zurück zum Player</a>
<h1 data-i18n="ait_heading">🧪 KI-Prüfung der Samples</h1>
<p class="hint" data-i18n="ait_intro"></p>
<p id="error" class="light red" role="alert" hidden></p>
<p id="progress"></p>
<div id="current"></div>

<div id="results" hidden>
  <h2 data-i18n="ait_summary">Ergebnis</h2>
  <div id="summary"></div>
  <p class="hint" data-i18n="ait_hit_hint"></p>
  <h2 data-i18n="ait_results">Bewertete Samples</h2>
  <p><label><span data-i18n="ait_threshold">Schwelle für Grün und Rot (%)</span>
    <input type="number" id="threshold" min="50" max="100" step="1"></label></p>
  <div class="buttons" id="filters" role="group"></div>
  <div id="list"></div>
</div>

<script>
const I18N = %%I18N_JSON%%;
function t(key, vars) {
  let s = (I18N && I18N[key]) || key;
  const rtl = document.documentElement.dir === 'rtl';
  // Ersetzung als Funktion: "$&" in einem Sendernamen bliebe sonst nicht stehen.
  for (const k in (vars || {})) s = s.replace('{' + k + '}', () => rtl ? '\\u2068' + vars[k] + '\\u2069' : vars[k]);
  return s;
}
document.querySelectorAll('[data-i18n]').forEach((el) => { el.textContent = t(el.getAttribute('data-i18n')); });

const LOCALE = "%%LOCALE%%";
const COLORS = ['red', 'yellow', 'green'];
const COLOR_TEXT = {red: 'ait_red', yellow: 'ait_yellow', green: 'ait_green'};
const RATING_TEXT = {speech: 'ait_rate_speech', music: 'ait_rate_music', unknown: 'ait_rate_unknown'};
const CATEGORY_TEXT = {werbung: 'ait_cat_ad', gesabbel: 'ait_cat_talk', jingle: 'ait_cat_jingle',
                       musik: 'ait_rate_music', unsicher: 'ait_cat_unsure'};
const KIND_TEXT = {match: 'ait_kind_match', new_switched: 'ait_kind_switched', new_kept: 'ait_kind_kept'};
const usd = (v, digits) => v.toLocaleString(LOCALE, {style: 'currency', currency: 'USD', maximumFractionDigits: digits});
const when = (ts) => new Date(ts * 1000).toLocaleString(LOCALE, {dateStyle: 'short', timeStyle: 'short'});

let data = null, currentId = null, filter = 'all';

function el(tag, cls, text) {
  const node = document.createElement(tag);
  if (cls) node.className = cls;
  if (text !== undefined) node.textContent = text;
  return node;
}
function button(text, onClick, cls) {
  const b = el('button', cls, text);
  b.type = 'button';
  b.addEventListener('click', onClick);
  return b;
}
function showError(e) {
  const box = document.getElementById('error');
  box.hidden = !e;
  box.textContent = e ? t('common_error', {msg: e.message || e}) : '';
}
async function api(path, body) {
  const res = await fetch(path, body && {method: 'POST', headers: {'Content-Type': 'application/json'},
                                         body: JSON.stringify(body)});
  const answer = await res.json();
  if (!res.ok) throw new Error(answer.error || res.status);
  return answer;
}

// -- Abspielen ---------------------------------------------------------
let ctx = null, playing = null, wanted = 0;
function stopAudio() {
  wanted++;  // auch einen noch ladenden Ton verwerfen
  if (!playing) return;
  const p = playing;
  playing = null;
  p.node.onended = null;
  p.node.stop();
  cancelAnimationFrame(p.frame);
  p.head.style.insetInlineStart = '0';
}
async function play(sample, head, from, to) {
  stopAudio();
  const mine = wanted;
  showError(null);
  try {
    // Vor dem ersten await: iOS erlaubt Ton nur direkt im Klick.
    ctx = ctx || new (window.AudioContext || window.webkitAudioContext)();
    ctx.resume();
    const res = await fetch('/api/ki-test/audio/' + sample.id, {cache: 'no-store'});
    if (!res.ok) throw new Error(res.status);
    const buffer = await ctx.decodeAudioData(await res.arrayBuffer());
    if (mine !== wanted) return;
    const node = ctx.createBufferSource();
    node.buffer = buffer;
    node.connect(ctx.destination);
    const begin = ctx.currentTime;
    playing = {node, head, frame: 0};
    node.onended = stopAudio;
    node.start(0, from, to - from);
    const move = () => {
      if (!playing || playing.node !== node) return;
      head.style.insetInlineStart = Math.min(100, (from + ctx.currentTime - begin) / sample.duration * 100) + '%';
      playing.frame = requestAnimationFrame(move);
    };
    move();
  } catch (e) { showError(e); }
}

function sampleBox(s) {
  const box = el('div', 'sample');
  box.append(el('div', 'name', s.station_name), el('div', 'hint', '#' + s.id + ' · ' + when(s.ts)));
  const track = el('div', 'track'), section = el('div', 'section'), head = el('div', 'head');
  section.style.insetInlineStart = (s.sample_start / s.duration * 100) + '%';
  section.style.width = ((s.sample_end - s.sample_start) / s.duration * 100) + '%';
  track.append(section, head);
  const row = el('div', 'buttons');
  row.append(button('▶ ' + t('ait_play_section'), () => play(s, head, s.sample_start, s.sample_end), 'main'),
             button('▶ ' + t('ait_play_all'), () => play(s, head, 0, s.duration)),
             button('■ ' + t('ait_stop'), stopAudio));
  box.append(track, row);
  if (s.rating) {
    box.append(el('p', '', t('ait_yours', {rating: t(RATING_TEXT[s.rating])})));
    if (s.ai) {
      box.append(el('p', 'light ' + s.ai.color, t(COLOR_TEXT[s.ai.color])),
                 el('p', '', t('ait_ai', {category: t(CATEGORY_TEXT[s.ai.category]), confidence: s.ai.confidence})),
                 el('p', 'reason', s.ai.reason));
    } else box.append(el('p', 'hint', t('ait_pending')));
    box.append(el('p', 'hint', t(KIND_TEXT[s.kind]) + (s.ai ? ' · ' + s.ai.model : '')));
  } else {
    const rate = el('div', 'buttons rate');
    for (const rating of ['speech', 'music', 'unknown']) {
      rate.append(button(t(RATING_TEXT[rating]), async () => {
        rate.querySelectorAll('button').forEach((b) => { b.disabled = true; });
        stopAudio();
        try {
          data = await api('/api/ki-test/rate', {id: s.id, rating});
          showError(null);
          render();
        } catch (e) {
          showError(e);
          rate.querySelectorAll('button').forEach((b) => { b.disabled = false; });
        }
      }));
    }
    box.append(rate);
  }
  return box;
}

// -- Anzeige -----------------------------------------------------------
function renderCurrent() {
  const box = document.getElementById('current');
  box.textContent = '';
  if (currentId === null) {
    const next = data.samples.find((s) => !s.rating);
    if (!next) { box.append(el('p', '', data.samples.length ? t('ait_all_done') : '')); return; }
    currentId = next.id;
  }
  const s = data.samples.find((x) => x.id === currentId);
  box.append(sampleBox(s));
  if (s.rating) box.append(button(t('ait_next'), () => { stopAudio(); currentId = null; renderCurrent(); }, 'main'));
}

function renderSummary() {
  const {summary, cost} = data;
  const box = document.getElementById('summary');
  box.textContent = '';
  const share = (h) => t('ait_hits', {hits: h.hits, n: h.n, percent: h.n ? Math.round(h.hits / h.n * 100) + ' %' : '–'});
  box.append(el('p', 'name', t('ait_hit_total') + ' – ' + share(summary.hits.total)));
  for (const color of COLORS) {
    const row = el('p');
    row.append(el('span', 'light ' + color, t(COLOR_TEXT[color])), ' – ' + share(summary.hits[color]));
    box.append(row);
  }
  for (const [ids, key] of [[summary.false_red, 'ait_false_red'], [summary.false_green, 'ait_false_green']]) {
    box.append(el('p', 'name', t(key, {n: ids.length})));
    if (!ids.length) continue;
    const list = el('ul');
    for (const id of ids) {
      const s = data.samples.find((x) => x.id === id);
      list.append(el('li', '', '#' + id + ' ' + s.station_name + ' · ' + when(s.ts)));
    }
    box.append(list);
  }
  box.append(el('p', '', t('ait_cost', {cost: usd(cost.usd, 4), n: cost.checked})));
  if (cost.projected_usd !== null) {
    box.append(el('p', '', t('ait_cost_all', {cost: usd(cost.projected_usd, 2), n: cost.stored.toLocaleString(LOCALE)})));
  }
}

function renderList() {
  const rated = data.samples.filter((s) => s.rating);
  const rank = (s) => s.ai ? COLORS.indexOf(s.ai.color) : COLORS.length;
  const filters = document.getElementById('filters');
  filters.textContent = '';
  for (const f of ['all', ...COLORS]) {
    const n = rated.filter((s) => f === 'all' || (s.ai && s.ai.color === f)).length;
    const b = button((f === 'all' ? t('ait_filter_all') : t(COLOR_TEXT[f])) + ' (' + n + ')',
                     () => { stopAudio(); filter = f; renderList(); });
    b.setAttribute('aria-pressed', String(f === filter));
    filters.append(b);
  }
  const list = document.getElementById('list');
  list.textContent = '';
  list.append(...rated.filter((s) => filter === 'all' || (s.ai && s.ai.color === filter))
                      .sort((a, b) => rank(a) - rank(b) || a.id - b.id).map(sampleBox));
}

function render() {
  const done = data.samples.filter((s) => s.rating).length;
  document.getElementById('progress').textContent = data.samples.length
    ? t('ait_progress', {done, total: data.samples.length}) : t('ait_empty');
  document.getElementById('threshold').value = data.threshold;
  document.getElementById('results').hidden = !done;
  renderCurrent();
  if (done) { renderSummary(); renderList(); }
}

document.getElementById('threshold').addEventListener('change', async (ev) => {
  stopAudio();
  try {
    data = await api('/api/ki-test/threshold', {threshold: Number(ev.target.value)});
    showError(null);
  } catch (e) { showError(e); }
  render();
});
api('/api/ki-test').then((d) => { data = d; render(); }).catch(showError);
</script>
</body>
</html>
"""
