'use strict';
const $ = s => document.querySelector(s), $$ = s => [...document.querySelectorAll(s)];

// ---- language: Russian on Russian phones, English otherwise (localStorage g8lang overrides, e.g. for screenshots)
const RU = /^ru/i.test(localStorage.getItem('g8lang') || navigator.language);
const L = (ru, en) => RU ? ru : en;
const HTML_EN = { // static texts of index.html
  'Нет геймпада': 'No controller', 'подключи G8+ MFi': 'connect a G8+ MFi', 'Разделы': 'Sections',
  'Режим': 'Mode', 'Замер': 'Measure', 'Настройка': 'Tuning', 'Прошивка': 'Firmware',
  'разделы': 'sections', 'нажать': 'press', 'стоп, назад': 'stop, back',
  'След': 'Trace', 'Сила': 'Strength', 'Длительность': 'Duration', 'Запрошено': 'Requested', 'Мотор': 'Motor',
  'задержка, мс': 'delay, ms', 'длилось, мс': 'lasted, ms', 'уровень': 'level', 'держит': 'holds', 'мс': 'ms',
  'Моторы': 'Motors', 'Оба': 'Both', 'Большой': 'Large', 'Малый': 'Small',
  'Проверить': 'Test', 'Прогнать силу': 'Strength sweep', 'Прогнать длительность': 'Duration sweep',
  'Режим геймпада': 'Controller mode', 'Настройка вибрации': 'Rumble tuning',
  'Сила мотора при запросе игры': 'Motor output per request',
  'Большой мотор': 'Large motor', 'Малый мотор': 'Small motor', 'Порог': 'Min', 'Предел': 'Max',
  'Применить': 'Apply', 'Замерить': 'Measure', 'Сбросить': 'Reset',
  'Скачать официальную 9011': 'Download the official 9011',
  'Файл берётся с сервера GameSir и проверяется по контрольной сумме.': 'From GameSir\'s own server, checked against its checksum.',
  'Скачать': 'Download', 'Прошить 9516': 'Flash 9516',
  'Правки добавляются к официальной прошивке прямо на телефоне и пишутся в пульт по USB. Пульт в режиме Android, около минуты.':
    'The patch is applied to the official firmware on the phone and written to the controller over USB. Controller in Android mode, about a minute.',
  'Вибрация в DualSense': 'Rumble in DualSense mode', 'сила 1:1, длится столько, сколько просит игра': 'strength 1:1, lasts as long as the game asks',
  'Режимы: M + Home + A / B / X': 'Modes: M + Home + A / B / X',
  'пока зажаты M и Home, кнопки не уходят в телефон; буква переключает сразу. Старые комбинации убраны':
    'while M and Home are held, no buttons reach the phone; a letter switches at once. Stock combos removed',
  'Настройка из приложения': 'Tuning from the app', 'сила, порог и предел моторов без перепрошивки': 'strength, min and max of each motor without reflashing',
  'Прошить': 'Flash', 'Файл для приложения GameSir': 'File for the GameSir app',
  'Если хочешь прошить через GameSir: zip ляжет в Загрузки/GameSir, номер должен быть больше установленного.':
    'To flash with the GameSir app instead: the zip goes to Downloads/GameSir; its number must be higher than the installed one.',
  'Номер': 'Number', 'Сохранить': 'Save', 'Выйти': 'Quit',
};
if (!RU) {
  document.documentElement.lang = 'en';
  const w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  for (let n; (n = w.nextNode());) { const k = n.nodeValue.trim(); if (HTML_EN[k]) n.nodeValue = n.nodeValue.replace(k, HTML_EN[k]); }
  $$('[aria-label]').forEach(e => { const k = e.getAttribute('aria-label'); if (HTML_EN[k]) e.setAttribute('aria-label', HTML_EN[k]); });
}
if (G8.lang) G8.lang(RU ? 'ru' : 'en');

// ---- native bridge (Main.Bridge): async calls answer through G8cb(id, json)
const pending = {};
let seq = 0;
function call(fn, ...args) {
  return new Promise(res => { const id = 'c' + ++seq; pending[id] = { res }; G8[fn](id, ...args); });
}
function callP(fn, onProgress, ...args) {
  return new Promise(res => { const id = 'c' + ++seq; pending[id] = { res, onProgress }; G8[fn](id, ...args); });
}
window.G8cb = (id, r) => {
  const p = pending[id];
  if (!p) return;
  if (r && r.progress !== undefined) return p.onProgress && p.onProgress(r);
  delete pending[id];
  p.res(r);
};
window.G8ev = (name, v) => {
  if (name === 'pads') setPads(v);
  else if (name === 'key') padKey(v);
  else if (name === 'usb') { gateCheck(); if ($('#tune').classList.contains('on')) tuneLead(); }
};

// ---- pad modes, recognised by USB id; c = the pad's LED color in that mode; combos of firmware 9516
const MODES = [
  { id: 'android', name: 'Android', usb: ['3537:0112'], c: '#5AA2FF', combo: 'A',
    note: L('Режим по умолчанию: в нём работают приложение GameSir, прошивка и настройка вибрации. Игры вибрацию не получают.',
      'The default mode: the GameSir app, flashing and rumble tuning work here. Games get no rumble.') },
  { id: 'ds', name: 'DualSense', usb: ['054c:0ce6'], c: '#EEF4FF', combo: 'B',
    note: L('Android видит DualSense: вибрация работает во всех играх.', 'Android sees a DualSense: rumble works in every game.') },
  { id: 'x360', name: 'Xbox 360', usb: ['3537:1135', '3537:1125', '045e:028e'], c: '#45CF8A', combo: 'X',
    note: L('Вибрация зависит от драйвера xpad в телефоне, чаще всего её нет: проверь на экране «Замер».',
      'Rumble depends on the phone\'s xpad driver, most phones have none: check on the Measure screen.') },
];
const hex4 = n => (n >>> 0).toString(16).padStart(4, '0');
const st = { pad: null, busy: false, stop: false, view: 'trace', motors: 'both', last: null,
  saved: JSON.parse(localStorage.getItem('g8') || '{"curves":{},"dur":{}}') };

function setPads(pads) {
  const pad = pads.find(p => ['054c', '3537', '045e'].includes(hex4(p.vid))) || pads[0] || null;
  st.pad = pad;
  const usb = pad && hex4(pad.vid) + ':' + hex4(pad.pid);
  const mode = pad && MODES.find(m => m.usb.includes(usb));
  document.body.classList.toggle('nopad', !pad);
  document.documentElement.style.setProperty('--mode', mode ? mode.c : '#98A2AE');
  $('#padMode').textContent = !pad ? L('Нет геймпада', 'No controller') : mode ? mode.name : L('Другой режим', 'Other mode');
  $('#padId').textContent = !pad ? L('подключи G8+ MFi', 'connect a G8+ MFi') : usb;
  renderModes(mode);
}

function renderModes(cur) {
  const keys = ks => ks.map(k => `<span class="key">${k}</span>`).join('<span>+</span>');
  $('#modeLead').textContent = (st.pad ? L('Подсвечен режим, в котором геймпад сейчас. ', 'The highlighted mode is the current one. ')
    : L('Подключи геймпад, и здесь будет видно, в каком он режиме. ', 'Connect the controller to see its mode here. '))
    + L('Прошивка 9516: зажми M, потом Home (геймпад вздрогнет, кнопки не уходят в телефон), нажми букву.',
      'Firmware 9516: hold M, then Home (the controller buzzes, buttons stop reaching the phone), tap a letter.');
  $('#modeList').innerHTML = MODES.map(m => `
    <div class="mode-row${m === cur ? ' on' : ''}" style="--c:${m.c}">
      <span class="dot" style="background:${m.c}"></span>
      <div><div class="mode-name">${m.name}</div><small>${m.usb[0]}</small></div>
      <div class="mode-note">${m.note}</div>
      <div class="combo">${keys(['M', 'Home', m.combo])}</div>
    </div>`).join('');
}

// ---- charts
const C = { trace: '#FFB23E', ask: '#6E7D90', rule: '#3A4350', dim: '#98A2AE', ink: '#E8EBEF' };
function canvas(el) {
  const r = el.getBoundingClientRect(), d = devicePixelRatio || 1;
  el.width = Math.round(r.width * d); el.height = Math.round(r.height * d);
  const g = el.getContext('2d');
  g.setTransform(d, 0, 0, d, 0, 0);
  g.font = '11px Tektur'; g.lineJoin = 'round';
  return { g, w: r.width, h: r.height };
}
// plot box with axes: x/y scale functions, grid lines and labels
function frame(cv, xs, ys, xfmt, yfmt) {
  const { g, w, h } = cv, L = 34, B = 18, T = 6, R = 14;
  const X = v => L + (xs.map(v) - xs.map(xs.min)) / (xs.map(xs.max) - xs.map(xs.min)) * (w - L - R);
  const Y = v => h - B - (v - ys.min) / (ys.max - ys.min) * (h - B - T);
  g.strokeStyle = C.rule; g.lineWidth = 1; g.fillStyle = C.dim;
  g.textAlign = 'center';
  for (const v of xs.ticks) { const x = Math.round(X(v)) + .5; g.beginPath(); g.moveTo(x, T); g.lineTo(x, h - B); g.stroke(); g.fillText(xfmt(v), x, h - 4); }
  g.textAlign = 'right';
  for (const v of ys.ticks) { const y = Math.round(Y(v)) + .5; g.beginPath(); g.moveTo(L, y); g.lineTo(w - R, y); g.stroke(); g.fillText(yfmt(v), L - 6, y + 4); }
  return { X, Y, L, R, T, B };
}
const lin = v => v, ticks = (max, step) => Array.from({ length: Math.floor(max / step) + 1 }, (_, i) => +(i * step).toFixed(2));

function empty(on, text) { const el = $('#chartEmpty'); el.hidden = !on; el.textContent = text; }
function drawTrace() {
  const cv = canvas($('#chart')), r = st.last;
  empty(!r, L('Нажми «Проверить»: геймпад завибрирует, а телефон измерит, как долго и как сильно.', 'Press Test: the controller rumbles and the phone measures how long and how strong.'));
  $('#legend').innerHTML = `<i class="sw ask"></i>${L('Запрошено', 'Requested')} <i class="sw trace"></i>${L('Мотор', 'Motor')}`;
  if (!r || !r.env) return;
  const { env, cmd } = r, ms = r.spec.ms, amp = r.spec.amp;
  const tEnd = (env.length - cmd) * 20, peak = Math.max(...env);
  const ymax = Math.max(3, Math.ceil(peak * 1.15 * 2) / 2), tstep = tEnd > 2500 ? 1000 : 500;
  const f = frame(cv, { min: -300, max: tEnd, map: lin, ticks: ticks(tEnd, tstep) },
    { min: 0, max: ymax, ticks: ticks(ymax, ymax > 4 ? 1 : 0.5) }, v => v ? v / 1000 + L(' с', ' s') : '0', v => v);
  const { g } = cv;
  // requested pulse: its height is the requested strength out of 255
  const y0 = f.Y(0), ya = y0 - (y0 - f.T) * amp / 255;
  g.fillStyle = 'rgba(110,125,144,.28)'; g.fillRect(f.X(0), ya, f.X(ms) - f.X(0), y0 - ya);
  g.strokeStyle = C.ask; g.lineWidth = 1.5; g.beginPath(); g.moveTo(f.X(0), y0); g.lineTo(f.X(0), ya); g.lineTo(f.X(ms), ya); g.lineTo(f.X(ms), y0); g.stroke();
  // measured envelope
  const pts = env.map((v, i) => [f.X((i - cmd) * 20 + 10), f.Y(v)]);
  g.beginPath(); g.moveTo(pts[0][0], y0); pts.forEach(p => g.lineTo(...p)); g.lineTo(pts[pts.length - 1][0], y0); g.closePath();
  g.fillStyle = 'rgba(255,178,62,.16)'; g.fill();
  g.beginPath(); pts.forEach((p, i) => i ? g.lineTo(...p) : g.moveTo(...p));
  g.strokeStyle = C.trace; g.lineWidth = 2; g.stroke();
}

const MOTOR_NAMES = { both: L('оба', 'both'), m0: L('большой', 'large'), m1: L('малый', 'small') };
function drawCurve(el = $('#chart')) {
  const cv = canvas(el), curves = st.saved.curves;
  const all = Object.values(curves).flat(), have = all.length > 0;
  if (el.id === 'chart') {
    empty(!have, L('Нажми «Прогнать силу»: 9 замеров от слабой до полной, около 30 секунд.', 'Press Strength sweep: 9 runs from weak to full, about 30 seconds.'));
    $('#legend').textContent = L('Уровень вибрации при каждой силе', 'Rumble level at each strength');
  }
  if (!have) return;
  const ymax = Math.max(1, Math.ceil(Math.max(...all.map(p => p[1])) * 1.15 * 2) / 2);
  const f = frame(cv, { min: 0, max: 255, map: lin, ticks: [0, 32, 64, 96, 128, 160, 192, 224, 255] },
    { min: 0, max: ymax, ticks: ticks(ymax, ymax > 4 ? 1 : 0.5) }, v => v, v => v);
  const { g } = cv;
  const order = Object.keys(curves).sort((a, b) => (a === st.motors) - (b === st.motors)); // current motors on top
  for (const k of order) {
    const pts = curves[k].map(([a, v]) => [f.X(a), f.Y(v)]), on = k === st.motors;
    g.strokeStyle = g.fillStyle = on ? C.trace : C.ask; g.lineWidth = on ? 2 : 1.5;
    g.beginPath(); pts.forEach((p, i) => i ? g.lineTo(...p) : g.moveTo(...p)); g.stroke();
    pts.forEach(p => { g.beginPath(); g.arc(p[0], p[1], on ? 3 : 2, 0, 7); g.fill(); });
    const lp = pts[pts.length - 1];
    g.textAlign = 'right'; g.font = '12px Golos'; g.fillText(MOTOR_NAMES[k], lp[0] - 6, lp[1] - 8);
  }
}

function drawDur() {
  const cv = canvas($('#chart')), pts = st.saved.dur[st.motors] || [];
  empty(!pts.length, L('Нажми «Прогнать длительность»: 7 замеров от 50 мс до 3 с.', 'Press Duration sweep: 7 runs from 50 ms to 3 s.'));
  $('#legend').innerHTML = `<i class="sw ask"></i>${L('Как просили', 'Requested')} <i class="sw trace"></i>${L('Сколько длилось', 'Lasted')}`;
  if (!pts.length) return;
  const T = [50, 100, 200, 500, 1000, 2000, 4000], lg = { map: Math.log10, min: 40, max: 4000 };
  const f = frame(cv, { ...lg, ticks: T.slice(0, -1) },
    { min: 0, max: 4000, ticks: [] }, v => v < 1000 ? v : v / 1000 + L(' с', ' s'), v => v);
  const { g } = cv, Y = v => f.Y(0) - (lg.map(Math.max(v, 40)) - lg.map(40)) / (lg.map(4000) - lg.map(40)) * (f.Y(0) - f.T);
  g.textAlign = 'right'; g.fillStyle = C.dim;
  for (const v of T.slice(0, -1)) { const y = Math.round(Y(v)) + .5; g.strokeStyle = C.rule; g.beginPath(); g.moveTo(f.L, y); g.lineTo(cv.w - f.R, y); g.stroke(); g.fillText(v < 1000 ? v : v / 1000 + L(' с', ' s'), f.L - 6, y + 4); }
  g.strokeStyle = C.ask; g.setLineDash([5, 4]); g.lineWidth = 1.5; g.beginPath(); g.moveTo(f.X(40), Y(40)); g.lineTo(f.X(4000), Y(4000)); g.stroke(); g.setLineDash([]);
  const xy = pts.map(([a, v]) => [f.X(a), Y(v)]);
  g.strokeStyle = g.fillStyle = C.trace; g.lineWidth = 2;
  g.beginPath(); xy.forEach((p, i) => i ? g.lineTo(...p) : g.moveTo(...p)); g.stroke();
  xy.forEach(p => { g.beginPath(); g.arc(p[0], p[1], 3, 0, 7); g.fill(); });
}

function redraw() {
  if ($('#measure').classList.contains('on')) ({ trace: drawTrace, curve: drawCurve, dur: drawDur })[st.view]();
  if ($('#tune').classList.contains('on')) drawTune();
}
addEventListener('resize', redraw);

// ---- measuring
const AMPS = [8, 16, 32, 64, 96, 128, 160, 208, 255], DURS = [50, 100, 200, 400, 800, 1500, 3000];
function spec(amp, ms) {
  const m = { amp, ms }, s = { ms, amp };
  if (st.motors !== 'm1') s.m0 = m;
  if (st.motors !== 'm0') s.m1 = m;
  return s;
}
function status(text, err) { const el = $('#mStatus'); el.textContent = text || ''; el.classList.toggle('err', !!err); }
function setBusy(b) {
  st.busy = b; st.stop = false;
  $('#go').textContent = b ? L('Стоп', 'Stop') : L('Проверить', 'Test');
  $('#sweepAmp').disabled = $('#sweepDur').disabled = b;
}
async function trial(s) {
  const r = await call('measure', JSON.stringify(s));
  if (r.error) throw new Error(r.error);
  r.spec = s;
  return r;
}
function showReadouts(r) {
  const set = (id, v, bad) => { const el = $(id); el.textContent = v; el.classList.toggle('bad', !!bad); };
  if (!r.on) { ['#rLat', '#rDur', '#rLvl', '#rHold'].forEach(id => set(id, '—')); return; }
  const hold = Math.min(100, Math.round(r.duration / r.spec.ms * 100)); // spin-down adds ~0.3 s
  set('#rLat', r.latency); set('#rDur', r.duration); set('#rLvl', r.level.toFixed(2)); set('#rHold', hold + '%', hold < 60);
}
const QUIET = L('Вибрация не обнаружена. Положи геймпад на стол или кровать и не держи в руках.', 'No rumble detected. Put the controller on a table or bed and don\'t hold it.');

async function runOne() {
  if (st.busy) return stop();
  setBusy(true); setView('trace'); status(L('Слушаю акселерометр…', 'Listening to the accelerometer…'));
  try {
    const r = await trial(spec(+$('#amp').value, +$('#ms').value));
    st.last = r; showReadouts(r); drawTrace();
    status(r.on ? L(`Шум ${r.noise.toFixed(2)}, датчик ${Math.round(r.hz)} Гц`, `Noise ${r.noise.toFixed(2)}, sensor ${Math.round(r.hz)} Hz`) : QUIET, !r.on);
  } catch (e) { status(e.message, true); }
  setBusy(false);
}

async function sweep(kind) {
  setBusy(true);
  const list = kind === 'amp' ? AMPS : DURS, out = [], key = st.motors;
  setView(kind === 'amp' ? 'curve' : 'dur');
  try {
    for (const [i, v] of list.entries()) {
      status(L(`${kind === 'amp' ? 'Сила ' + v : v + ' мс'}: ${i + 1} из ${list.length}. B — остановить.`,
        `${kind === 'amp' ? 'Strength ' + v : v + ' ms'}: ${i + 1} of ${list.length}. B stops.`));
      const r = await trial(kind === 'amp' ? spec(v, 1500) : spec(+$('#amp').value, v));
      if (st.stop) break;
      st.last = r; showReadouts(r);
      out.push([v, kind === 'amp' ? (r.steady || 0) : (r.on ? r.duration : 0)]);
      (kind === 'amp' ? st.saved.curves : st.saved.dur)[key] = out;
      localStorage.setItem('g8', JSON.stringify(st.saved));
      redraw();
    }
    status(st.stop ? L('Остановлено.', 'Stopped.') : L('Готово. Результат сохранён.', 'Done. Result saved.'));
  } catch (e) { status(e.message, true); }
  setBusy(false);
}
function stop() { st.stop = true; G8.cancel(); }

function setView(v) {
  st.view = v;
  $$('.view').forEach(b => b.classList.toggle('on', b.dataset.view === v));
  redraw();
}

// ---- tuning (firmware 9513, Android mode): GCM 0x25 sets strength and each motor's min/max, kept in the pad.
// The pad can't report min/max back, so the last applied values live here.
// Firmware defaults; measured best at 75 % (2026-12-19, 9513): motor 1 then stays below its ~130 knee even at max 255.
// At 100 % motor 1 flattens above 128 and max1 150 fits it better. 75 % also saves the phone's battery (user choice).
const TUNE0 = { level: 75, min0: 0, max0: 255, min1: 0, max1: 255 };
const tune = Object.assign({}, TUNE0, JSON.parse(localStorage.getItem('g8tune') || '{}'));
const motorValue = (s, min, max, level) => { // motor_set: 0 stays 0, else map(level * s, 0..255 -> min..max)
  const x = Math.floor(level * s / 100);
  return s === 0 ? 0 : x <= 0 ? min : x >= 255 ? max : min + Math.floor(x * (max - min) / 255);
};
function drawTune() {
  const cv = canvas($('#tuneChart'));
  const f = frame(cv, { min: 0, max: 255, map: lin, ticks: [0, 64, 128, 192, 255] },
    { min: 0, max: 255, ticks: [0, 64, 128, 192, 255] }, v => v, v => v);
  const { g } = cv;
  for (const [k, dash] of [['0', []], ['1', [5, 4]]]) {
    g.strokeStyle = C.trace; g.lineWidth = 2; g.setLineDash(dash); g.beginPath();
    for (let s = 0; s <= 255; s++) {
      const p = [f.X(s), f.Y(motorValue(s, tune['min' + k], tune['max' + k], tune.level))];
      s ? g.lineTo(...p) : g.moveTo(...p);
    }
    g.stroke();
  }
  g.setLineDash([]);
}
function tuneUi() {
  for (const k of ['min0', 'max0', 'min1', 'max1']) {
    const el = $('#' + k);
    el.value = tune[k]; $('#' + k + 'V').textContent = tune[k];
    el.style.setProperty('--p', (el.value - el.min) / (el.max - el.min) * 100 + '%');
  }
  $$('#tLevel button').forEach(b => b.classList.toggle('on', +b.dataset.level === tune.level));
  redraw();
}
function tuneStatus(text, err) { const el = $('#tStatus'); el.textContent = text || ''; el.classList.toggle('err', !!err); }
function tuneLead() {
  const u = JSON.parse(G8.state()).usb || {};
  $('#tuneLead').textContent = u.gcm
    ? L('Порог — с какой силы мотор трогается, предел — его максимум. Хранится в геймпаде, действует во всех режимах.',
      'Min is where the motor starts, max is its top. Stored in the controller, works in every mode.')
    : L('Настройка идёт через канал GameSir: он есть только в режиме Android. Переключи геймпад: M + Home + A.',
      'Tuning goes through the GameSir channel, which only Android mode has. Switch the controller: M + Home + A.');
}
async function tuneApply(vals) {
  Object.assign(tune, vals || {});
  for (const k of ['0', '1']) if (tune['max' + k] < tune['min' + k] + 16) tune['max' + k] = Math.min(255, tune['min' + k] + 16);
  tuneUi();
  tuneStatus(L('Подключаюсь к геймпаду…', 'Connecting to the controller…'));
  let r = await call('gcmConnect');
  if (!r.error) r = await call('gcmSet', JSON.stringify(tune));
  if (r.error) return tuneStatus(r.error, true);
  localStorage.setItem('g8tune', JSON.stringify(tune));
  tuneStatus(L('Сохранено в геймпаде. Проверь на экране «Замер» или в игре.', 'Saved in the controller. Check on the Measure screen or in a game.'));
}
for (const k of ['min0', 'max0', 'min1', 'max1']) $('#' + k).addEventListener('input', e => { tune[k] = +e.target.value; tuneUi(); });
$$('#tLevel button').forEach(b => b.onclick = () => { tune.level = +b.dataset.level; tuneUi(); });
$('#tApply').onclick = () => tuneApply();
$('#tReset').onclick = () => tuneApply(TUNE0);
$('#tSweep').onclick = () => { show('measure'); sweep('amp'); };

// ---- firmware: the 9516 edits ship with the app (assets/edits_9516.txt, from tools/mk9516.py)
const EDITS = (G8.asset('edits_9516.txt') || '').split('\n').map(l => l.split('#')[0].trim()).filter(Boolean).map(l => l.split(':'));
function stepState(sel, text, err) { const el = $(sel); el.textContent = text; el.classList.toggle('err', !!err); }
const mb = n => L((n / 1048576).toFixed(1).replace('.', ','), (n / 1048576).toFixed(1));

async function fwDownload() {
  $('#fwDl').disabled = true;
  stepState('#fwDlState', L('Скачиваю…', 'Downloading…'));
  const r = await callP('fwDownload', p => stepState('#fwDlState', L(`Скачано ${mb(p.progress)} из ${p.total > 0 ? mb(p.total) : '?'} МБ`, `Downloaded ${mb(p.progress)} of ${p.total > 0 ? mb(p.total) : '?'} MB`)));
  $('#fwDl').disabled = false;
  if (r.error) return stepState('#fwDlState', r.error + L('. Проверь интернет и попробуй ещё раз.', '. Check the internet connection and try again.'), true);
  fwReady(true);
}
function fwReady(ok) {
  $('#fwDl').closest('li').classList.toggle('done', ok);
  if (ok) { stepState('#fwDlState', L('Официальная 9011 скачана и проверена.', 'The official 9011 is downloaded and verified.')); $('#fwDl').textContent = L('Скачать заново', 'Download again'); }
  $('#fwBuild').disabled = !ok;
}
async function fwBuild() {
  const version = +$('#fwVer').value;
  if (!(version > 9011 && version <= 9999)) return stepState('#fwBuildState', L('Номер должен быть от 9012 до 9999 и больше установленного.', 'The number must be 9012 to 9999 and higher than the installed one.'), true);
  if (!EDITS.length) return stepState('#fwBuildState', L('В приложении нет файла правок: пересобери APK.', 'The app has no patch file: rebuild the APK.'), true);
  $('#fwBuild').disabled = true;
  const r = await call('fwBuild', JSON.stringify({ version, edits: EDITS }));
  $('#fwBuild').disabled = false;
  if (r.error) return stepState('#fwBuildState', r.error, true);
  stepState('#fwBuildState', L('Готово: ', 'Done: ') + r.path);
}

// ---- firmware gate: the pad's Android-mode USB id carries the firmware (bcdDevice 0x9516 = G8 Lab's 9516; 0x95xx = an older one).
// Not our firmware -> full screen: flash or quit. The flash itself is Main.flash() / Flasher.java.
const FW_MARK = 0x9516;
function gate(kind, r) {
  const g = $('#gate'), run = kind === 'run';
  g.hidden = !kind;
  if (!kind) return;
  const T = {
    update: RU ? ['Обновить прошивку пульта', 'Новая прошивка 9516: M + Home + A сама определяет телефон, Android или iPhone. Выбранный режим не сбрасывается после сна пульта. Настройки вибрации сохранятся. Около минуты.', 'Обновить']
      : ['Update the controller firmware', 'New firmware 9516: M + Home + A detects the phone, Android or iPhone. The mode you chose stays after the controller sleeps. Rumble settings stay. About a minute.', 'Update'],
    need: RU ? ['Нужна прошивка G8 Lab', 'В пульте другая прошивка. G8 Lab работает с 9516: вибрация в DualSense, режимы на M + Home, настройка моторов. Прошивка займёт около минуты.', 'Прошить']
      : ['G8 Lab needs its firmware', 'The controller runs other firmware. G8 Lab works with 9516: rumble in DualSense mode, modes on M + Home, motor tuning. Flashing takes about a minute.', 'Flash'],
    loader: RU ? ['Пульт ждёт прошивку', 'Пульт в режиме загрузчика: прошлая прошивка не закончилась. Прошей его заново.', 'Прошить']
      : ['The controller is waiting for firmware', 'The controller is in its loader: the last flash did not finish. Flash it again.', 'Flash'],
    run: RU ? ['Прошиваю', 'Не отключай пульт и не закрывай приложение. Android может спросить разрешение на USB: нажми «ОК».']
      : ['Flashing', 'Don\'t unplug the controller or close the app. Android may ask for USB access: tap OK.'],
    mismatch: RU ? ['Пульт ответил не так, как ждали', 'Совпало ' + (r && r.same) + ' из ' + (r && r.total) + ' блоков: в пульте сильно другая прошивка или это не G8+ MFi. Ничего не стёрто, пульт вернулся в обычный режим. Продолжай, только если это точно G8+ MFi.', 'Всё равно прошить']
      : ['The controller answered unexpectedly', 'Only ' + (r && r.same) + ' of ' + (r && r.total) + ' blocks match: the controller runs very different firmware or is not a G8+ MFi. Nothing was erased and it is back to normal. Go on only if it is surely a G8+ MFi.', 'Flash anyway'],
    error: RU ? ['Прошить не получилось', (r && r.error || '') + '. Если пульт остался в режиме загрузчика, G8 Lab предложит прошить его снова.', 'Повторить']
      : ['Flashing failed', (r && r.error || '') + '. If the controller stayed in its loader, G8 Lab will offer to flash it again.', 'Retry'],
  }[kind];
  g.classList.toggle('err', kind === 'error' || kind === 'mismatch');
  $('#gateTitle').textContent = T[0];
  $('#gateText').textContent = T[1];
  $('#gateRun').hidden = !run;
  $('#gateActs').hidden = run;
  if (run) return;
  $('#gateGo').textContent = T[2];
  $('#gateGo').onclick = () => gateFlash(kind === 'mismatch');
  $('#gateGo').focus();
}
function gateCheck() {
  if (st.flashing) return;
  const f = JSON.parse(G8.state()).fw || {};
  if (f.mode === 'loader') gate('loader');
  else if (f.mode === 'android' && f.g8 && f.ver !== FW_MARK) gate(f.ver >> 8 === 0x95 && f.ver < FW_MARK ? 'update' : 'need');
  else gate(null);
}
async function gateFlash(force) {
  st.flashing = true;
  gate('run');
  const bar = $('#gateBar');
  const prog = p => {
    bar.classList.toggle('wait', !(p.progress > 0));
    bar.firstElementChild.style.width = p.progress > 0 ? p.progress * 100 + '%' : '';
    $('#gatePct').textContent = p.progress > 0 ? Math.round(p.progress * 100) + '%' : '';
    $('#gateStep').textContent = p.step || '';
  };
  prog({ progress: 0, step: L('Готовлю прошивку', 'Preparing the firmware') });
  const r = await callP('fwFlash', prog, JSON.stringify({ edits: EDITS, force: !!force }));
  st.flashing = false;
  if (r.error) return gate('error', r);
  if (r.mismatch) return gate('mismatch', r);
  gateCheck();
  fwReady(true);
}

// ---- navigation: touch, and gamepad (D-pad focus, A press, B stop/back, X measure, LB/RB screens)
function show(id) {
  if (id === 'tune') tuneLead();
  $$('.screen').forEach(s => s.classList.toggle('on', s.id === id));
  $$('.nav button').forEach(b => b.classList.toggle('on', b.dataset.screen === id));
  redraw();
}
function focusables() {
  return $$($('#gate').hidden ? '.rail [data-f], .screen.on [data-f]' : '#gate [data-f]').filter(e => !e.disabled && e.offsetParent);
}
function move(dir) {
  const cur = document.activeElement;
  if (!cur || !cur.matches('[data-f]') || !cur.offsetParent) return ($('#gate').hidden ? $('.nav button.on') : focusables()[0] || cur).focus();
  const horiz = dir === 'left' || dir === 'right';
  if (horiz && (cur.type === 'range' || cur.type === 'number')) {
    const step = +(cur.dataset.step || cur.step || 1);
    cur.value = +cur.value + (dir === 'right' ? step : -step);
    return cur.dispatchEvent(new Event('input'));
  }
  const a = cur.getBoundingClientRect(), ax = a.x + a.width / 2, ay = a.y + a.height / 2;
  let best = null, bd = Infinity;
  for (const e of focusables()) {
    if (e === cur) continue;
    const b = e.getBoundingClientRect(), dx = b.x + b.width / 2 - ax, dy = b.y + b.height / 2 - ay;
    const along = { left: -dx, right: dx, up: -dy, down: dy }[dir], across = horiz ? Math.abs(dy) : Math.abs(dx);
    if (along <= 4) continue;
    const d = along + across * 2;
    if (d < bd) { bd = d; best = e; }
  }
  if (best) best.focus();
}
function padKey(k) {
  document.body.classList.add('padnav');
  if (!$('#gate').hidden && !['up', 'down', 'left', 'right', 'a'].includes(k)) return; // the gate has no way around
  const screens = $$('.nav button'), i = screens.findIndex(b => b.classList.contains('on'));
  if (['up', 'down', 'left', 'right'].includes(k)) move(k);
  else if (k === 'a') { const el = document.activeElement; if (el && el.matches('[data-f]')) el.click(); }
  else if (k === 'b') { if (st.busy) stop(); else screens[i].focus(); }
  else if (k === 'x') { show('measure'); runOne(); }
  else if (k === 'lb' || k === 'rb') { const n = screens[(i + (k === 'rb' ? 1 : screens.length - 1)) % screens.length]; n.click(); n.focus(); }
}
addEventListener('pointerdown', () => document.body.classList.remove('padnav'));

// ---- wiring
$$('.nav button').forEach(b => b.onclick = () => show(b.dataset.screen));
$$('.view').forEach(b => b.onclick = () => setView(b.dataset.view));
$$('.seg button').forEach(b => b.onclick = () => {
  st.motors = b.dataset.motors;
  $$('.seg button').forEach(x => x.classList.toggle('on', x === b));
  redraw();
});
for (const [id, out] of [['#amp', '#ampV'], ['#ms', '#msV']]) {
  const el = $(id), upd = () => { $(out).textContent = el.value; el.style.setProperty('--p', (el.value - el.min) / (el.max - el.min) * 100 + '%'); };
  el.addEventListener('input', upd); upd();
}
$('#amp').dataset.step = 8;
$('#go').onclick = runOne;
$('#sweepAmp').onclick = () => sweep('amp');
$('#sweepDur').onclick = () => sweep('dur');
$('#fwDl').onclick = fwDownload;
$('#fwBuild').onclick = fwBuild;
$('#fwFlash').onclick = () => gateFlash(false);
$('#gateExit').onclick = () => G8.exit();

tuneUi();
const s0 = JSON.parse(G8.state());
setPads(s0.pads || []);
fwReady(!!s0.fwCached);
gateCheck();
if (s0.sensor && !s0.sensor.name) status(L('В телефоне нет акселерометра: замер невозможен.', 'This phone has no accelerometer: measuring is not possible.'), true);
document.fonts.ready.then(redraw);
