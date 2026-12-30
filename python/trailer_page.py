# Copyright (C) 2026 RadioSabbelNich
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License version 3 (or
# later), as published by the Free Software Foundation. See LICENSE.

"""
trailer_page.py — HTML der Seite /trailer: Aufnahmen vom ZAPPEN anhören, den
Anfang des Trailers markieren und bestätigen, Treffer des Probebetriebs beurteilen.

Abgespielt wird wie auf /ki-test über Web Audio, nur so beginnt der Ton genau an
der Markierung. Sendernamen und KI-Texte gehen nur über textContent in die Seite.
"""

TRAILER_PAGE_HTML = """<!doctype html>
<html lang="%%LANG%%" dir="%%DIR%%">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>RadioSabbelNich — 🎬</title>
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
  .buttons { display: flex; flex-wrap: wrap; gap: .5rem; margin: .5rem 0; }
  button {
    padding: .6rem .8rem; font-size: .95rem; border-radius: .5rem; cursor: pointer;
    border: 1px solid #999; background: none; color: inherit;
  }
  .rate button { flex: 1 1 8rem; }
  .mark { display: flex; align-items: center; gap: .5rem; }
  .mark input { flex: 1; min-width: 0; height: 2rem; accent-color: #1abc9c; }
  button.main, button[aria-pressed="true"] { border-color: #1abc9c; background: #1abc9c1a; font-weight: 600; }
  button:disabled { opacity: .45; cursor: default; }
  .reason { overflow-wrap: anywhere; }
  .error { color: var(--red); font-weight: 600; }
  details { margin: 1rem 0; } summary { cursor: pointer; }
  a.back { display: inline-block; margin-bottom: 1rem; }
  p { margin: .4rem 0; }
</style>
</head>
<body>
<a class="back" href="/" data-i18n="cfg_back_link">← zurück zum Player</a>
<h1 data-i18n="trl_heading">🎬 Trailer lernen</h1>
<p class="hint" data-i18n="trl_intro"></p>
<p class="hint" id="blind"></p>
<p id="error" class="error" role="alert" hidden></p>
<h2 id="open-title"></h2>
<div id="open"></div>
<details id="skipped-box" hidden><summary id="skipped-title"></summary><div id="skipped"></div></details>
<h2 id="learned-title"></h2>
<div id="learned"></div>
<h2 id="hits-title"></h2>
<p class="hint" data-i18n="trl_trial"></p>
<p id="hits-summary"></p>
<div id="hits"></div>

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
const CATEGORY_TEXT = {trailer: 'trl_cat_trailer', werbung: 'ait_cat_ad', gesabbel: 'ait_cat_talk',
                       jingle: 'ait_cat_jingle', musik: 'ait_rate_music', unsicher: 'ait_cat_unsure'};
const ERROR_TEXT = {quiet: 'trl_err_quiet', gone: 'trl_err_gone', invalid: 'trl_err_invalid'};
const PER_PAGE = 5;  // jede Aufnahme ist mehrere MB groß, niemand prüft 100 auf einmal
const when = (ts) => new Date(ts * 1000).toLocaleString(LOCALE, {dateStyle: 'short', timeStyle: 'short'});
const secs = (v) => v.toLocaleString(LOCALE, {minimumFractionDigits: 1, maximumFractionDigits: 1});
const marks = {};  // Aufnahme -> gewählte Sekunde, überlebt das Neuzeichnen
let data = null;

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
  const msg = e && (e.message || String(e));
  box.hidden = !e;
  box.textContent = e ? (ERROR_TEXT[msg] ? t(ERROR_TEXT[msg]) : t('common_error', {msg})) : '';
  if (e) box.scrollIntoView({block: 'nearest'});
}
async function send(path, body, buttons) {
  buttons.forEach((b) => { b.disabled = true; });
  stopAudio();
  try {
    const res = await fetch(path, {method: 'POST', headers: {'Content-Type': 'application/json'},
                                   body: JSON.stringify(body)});
    const answer = await res.json();
    if (!res.ok) throw new Error(answer.error || res.status);
    data = answer;
    showError(null);
    render();
  } catch (e) {
    showError(e);
    buttons.forEach((b) => { b.disabled = false; });
  }
}

// -- Abspielen ---------------------------------------------------------
let ctx = null, playing = null, wanted = 0;
function stopAudio() {
  wanted++;  // auch einen noch ladenden Ton verwerfen
  if (!playing) return;
  const node = playing;
  playing = null;
  node.stop();
}
async function play(kind, id, from) {
  stopAudio();
  const mine = wanted;
  showError(null);
  try {
    // Vor dem ersten await: iOS erlaubt Ton nur direkt im Klick.
    ctx = ctx || new (window.AudioContext || window.webkitAudioContext)();
    ctx.resume();
    const res = await fetch('/api/trailer/' + kind + '/' + id);
    if (!res.ok) throw new Error(res.status);
    const buffer = await ctx.decodeAudioData(await res.arrayBuffer());
    if (mine !== wanted) return;
    const node = ctx.createBufferSource();
    node.buffer = buffer;
    node.connect(ctx.destination);
    node.start(0, from || 0);
    playing = node;
  } catch (e) { showError(e); }
}
const stopButton = () => button('■ ' + t('ait_stop'), stopAudio);

// -- Anzeige -----------------------------------------------------------
function recordingBox(r) {
  const box = el('div', 'sample'), answer = r.answer;
  box.append(el('div', 'name', r.station_name),
             el('div', 'hint', when(r.ts) + ' · ' + t('trl_pressed', {sec: secs(r.pressed_at)})));
  if (answer) {
    const range = answer.start === null ? '' : ', ' + secs(answer.start) + '–' + secs(answer.end) + ' s';
    box.append(el('p', '', t('trl_ai', {category: t(CATEGORY_TEXT[answer.category]) + range})),
               el('p', 'reason hint', answer.reason));
  }
  if (marks[r.name] === undefined) {
    marks[r.name] = answer && answer.start !== null ? answer.start : Math.max(0, r.pressed_at - 5);
  }
  const label = el('p'), slider = el('input'), row = el('div', 'mark');
  slider.type = 'range'; slider.min = 0; slider.max = (Math.floor(r.duration * 10) - 1) / 10; slider.step = 0.1;
  slider.value = marks[r.name];
  slider.setAttribute('aria-label', t('trl_start_label'));
  const update = () => {
    marks[r.name] = Number(slider.value);
    label.textContent = t('trl_start', {sec: secs(marks[r.name])});
  };
  const nudge = (by) => button((by > 0 ? '+' : '−') + secs(Math.abs(by)), () => {
    slider.value = Number(slider.value) + by;
    update();
    play('recording', r.name, marks[r.name]);
  });
  slider.addEventListener('input', update);
  update();
  row.append(nudge(-0.5), slider, nudge(0.5));
  const listen = el('div', 'buttons'), decide = el('div', 'buttons rate');
  listen.append(button('▶ ' + t('trl_play_mark'), () => play('recording', r.name, marks[r.name]), 'main'),
                button('▶ ' + t('ait_play_all'), () => play('recording', r.name, 0)), stopButton());
  const yes = button(t('trl_yes'), () => {
    if (answer && !r.suggested && !confirm(t('trl_yes_sure', {category: t(CATEGORY_TEXT[answer.category])}))) return;
    send('/api/trailer/mark', {name: r.name + '.flac', start: marks[r.name]}, [yes, no]);
  }, 'main');
  const no = button(t('trl_no'), () => send('/api/trailer/mark', {name: r.name + '.flac', start: null}, [yes, no]));
  decide.append(yes, no);
  box.append(label, row, listen, decide);
  return box;
}
function trailerBox(x) {
  const box = el('div', 'sample'), row = el('div', 'buttons');
  const hits = data.hits.filter((h) => h.trailer_id === x.id).length;
  box.append(el('div', 'name', '#' + x.id + ' ' + x.station_name),
             el('div', 'hint', when(x.ts) + ' · ' + t('trl_hit_count', {n: hits})));
  const remove = button(t('trl_remove'), () => {
    if (confirm(t('trl_remove_sure'))) send('/api/trailer/remove', {id: x.id}, [remove]);
  });
  row.append(button('▶ #' + x.id, () => play('trailer', x.id)), stopButton(), remove);
  box.append(row);
  return box;
}
function hitBox(h) {
  const box = el('div', 'sample'), row = el('div', 'buttons');
  box.append(el('div', 'name', h.station_name),
             el('div', 'hint', when(h.ts) + ' · ' + t('trl_hit', {id: h.trailer_id, score: h.score}) + ' · '
                               + (h.score >= data.threshold ? t('trl_would') : t('trl_would_not'))));
  row.append(button('▶ ' + t('trl_play_hit'), () => play('hit', h.id)),
             button('▶ #' + h.trailer_id, () => play('trailer', h.trailer_id)), stopButton());
  const rate = [true, false].map((correct) => {
    const b = button(correct ? t('trl_right') : t('trl_wrong'), () => send('/api/trailer/hit', {id: h.id, correct}, rate));
    b.setAttribute('aria-pressed', String(h.correct === correct));
    return b;
  });
  row.append(...rate);
  box.append(row);
  return box;
}
function render() {
  const open = data.recordings.filter((r) => r.suggested), skipped = data.recordings.filter((r) => !r.suggested);
  const text = (id, s) => { document.getElementById(id).textContent = s; };
  const fill = (id, nodes) => document.getElementById(id).replaceChildren(...nodes);
  text('blind', data.blind ? t('trl_blind', {done: data.marked, total: data.blind_marks}) : '');
  text('open-title', t('trl_open', {n: open.length}));
  fill('open', open.length ? open.slice(0, PER_PAGE).map(recordingBox) : [el('p', '', t('trl_empty'))]);
  document.getElementById('skipped-box').hidden = !skipped.length;
  text('skipped-title', t('trl_skipped', {n: skipped.length}));
  fill('skipped', skipped.slice(0, PER_PAGE).map(recordingBox));
  text('learned-title', t('trl_learned', {n: data.trailers.length}));
  fill('learned', data.trailers.map(trailerBox));
  text('hits-title', t('trl_hits', {n: data.hits.length}));
  const counted = data.hits.filter((h) => h.score >= data.threshold && h.correct !== null);
  text('hits-summary', t('trl_summary', {threshold: data.threshold, right: counted.filter((h) => h.correct).length,
                                         wrong: counted.filter((h) => !h.correct).length}));
  fill('hits', data.hits.map(hitBox));
}
fetch('/api/trailer').then(async (res) => {
  const answer = await res.json();
  if (!res.ok) throw new Error(answer.error || res.status);
  data = answer;
  render();
}).catch(showError);
</script>
</body>
</html>
"""
