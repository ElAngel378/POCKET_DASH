import { Level, drawLevel, drawOverview } from './level.js';
import { Emulator } from './emulator.js';

const $ = id => document.getElementById(id);
const view = $('view'), overview = $('overview'), ZOOMS = [0.5, 0.75, 1, 1.5, 2, 3, 4];
let game, sheet, level, handle = null, strip = null;      // handle: the file on the disk (browsers that give one)
let cam = { x: 0, y: 0, zoom: 1 }, rom = null, emulator = null, sound = true;

// ---- messages
const status = text => { $('status').textContent = text; };
function problem(text, details = '') {
  $('what').textContent = text;
  $('details').textContent = details;
  $('details').parentElement.hidden = !details;
  $('problem').hidden = false;
  $('ok').focus();
}
$('ok').onclick = () => { $('problem').hidden = true; };

// ---- the converter
const worker = new Worker('convert.worker.js'), waiting = new Map();
let nextId = 1, converterReady = false;
worker.onmessage = ({ data }) => {
  if (data.ready) { converterReady = true; if (level) buildAhead(); return; }
  if (data.failed) { status('The converter did not load'); fail(data.failed); return; }
  const w = waiting.get(data.id);
  waiting.delete(data.id);
  data.rom ? w.resolve(data.rom) : w.reject(Object.assign(new Error(data.error), { details: data.details }));
};
worker.onerror = e => { status('The converter did not load'); fail(e.message); };
function fail(why) {
  build = null;
  for (const w of waiting.values()) w.reject(Object.assign(new Error('The converter could not be downloaded. Check your internet connection and reload the page.'), { details: why }));
  waiting.clear();
}
function convert(text) {
  return new Promise((resolve, reject) => {
    waiting.set(nextId, { resolve, reject });
    worker.postMessage({ id: nextId++, tmx: text });
  });
}
// The level on screen is built as soon as the converter is free, so Play seldom has to wait
let build = null;          // { text, done, rom (a promise) }: the last one started
function buildLevel() {
  if (build?.text === level.text) return build.rom;
  const text = level.text, t = performance.now(), b = build = { text, done: false };
  status(converterReady ? 'Building the level…' : 'Loading the converter…');
  b.rom = convert(text).finally(() => {
    b.done = true;
    if (level.text !== text) buildAhead();
  });
  b.rom.then(() => { if (level.text === text) status(`Ready to play (built in ${((performance.now() - t) / 1000).toFixed(1)} s)`); },
    () => { if (level.text === text) status('This level has a problem: press Play to read it'); });
  return b.rom;
}
function buildAhead() {
  if (converterReady && (!build || build.done)) buildLevel().catch(() => {});
}
async function makeRom() {
  await reread();
  return rom = await buildLevel();
}
async function busy(button, work) {
  const buttons = [$('play'), $('rom')], label = button.textContent;
  buttons.forEach(b => { b.disabled = true; });
  button.textContent = 'Building…';
  try { await work(); } catch (e) { problem(e.message, e.details); }
  button.textContent = label;
  buttons.forEach(b => { b.disabled = false; });
}

// ---- levels
function show(text, name, keepPlace = false) {
  const next = new Level(text, name);       // (throws: the old level stays)
  level = next;
  document.title = `${level.title} - Pocket Dash levels`;
  $('title').textContent = level.title;
  $('facts').textContent = [`${level.width} columns`, level.props.Difficulty, level.props.Song && level.props.Song !== 'none' ? `Song: ${level.props.Song}` : 'No song'].filter(Boolean).join(', ');
  strip = null;
  if (!keepPlace) { cam.x = 0; cam.y = 1e9; }
  draw();
  buildAhead();
}
// a level that is open in Tiled too: its last save counts
async function reread() {
  if (!handle) return;
  let text;
  try { text = await (await handle.getFile()).text(); } catch { return; }
  if (text !== level.text) show(text, handle.name, true);
}
async function openBuiltIn(file) {
  const r = await fetch(`levels/${file}.bin`);
  if (!r.ok) throw new Error('That level could not be loaded.');
  const text = await new Response(r.body.pipeThrough(new DecompressionStream('gzip'))).text();
  handle = null;
  show(text, file + '.tmx');
}
async function openFile(file, fileHandle = null) {
  show(await file.text(), file.name);
  handle = fileHandle;
  const own = $('levels').querySelector('[value=""]') ?? $('levels').appendChild(new Option('', ''));
  own.textContent = file.name;
  $('levels').value = '';
}
const attempt = work => Promise.resolve().then(work).catch(e => { if (e.name !== 'AbortError') problem(e.message); });

$('levels').onchange = e => { if (e.target.value) attempt(() => openBuiltIn(e.target.value)); };
$('open').onclick = () => attempt(async () => {
  if (!window.showOpenFilePicker) { $('file').click(); return; }
  const [h] = await showOpenFilePicker({ types: [{ description: 'Tiled level', accept: { 'application/xml': ['.tmx', '.xml'] } }] });
  await openFile(await h.getFile(), h);
});
$('file').onchange = e => { const f = e.target.files[0]; e.target.value = ''; if (f) attempt(() => openFile(f)); };
addEventListener('focus', () => attempt(reread));
let over = 0;
addEventListener('dragenter', e => { e.preventDefault(); over++; document.querySelector('main').classList.add('drop'); });
addEventListener('dragleave', () => { if (--over <= 0) document.querySelector('main').classList.remove('drop'); });
addEventListener('dragover', e => e.preventDefault());
addEventListener('drop', e => {
  e.preventDefault();
  over = 0;
  document.querySelector('main').classList.remove('drop');
  const item = e.dataTransfer.items[0], file = e.dataTransfer.files[0];
  if (!file) return;
  const h = item?.getAsFileSystemHandle?.();       // (asked now: the drop is gone after an await)
  attempt(async () => openFile(file, await h));
});

// ---- the view
let queued = false;
function draw() {
  if (queued) return;
  queued = true;
  requestAnimationFrame(() => { queued = false; paint(); });
}
function fit(canvas) {
  const s = devicePixelRatio, w = Math.round(canvas.clientWidth * s), h = Math.round(canvas.clientHeight * s);
  if (canvas.width !== w || canvas.height !== h) { canvas.width = w; canvas.height = h; return true; }
}
function paint() {
  if (!level) return;
  fit(view);
  const zoom = cam.zoom * devicePixelRatio, w = view.width / zoom, h = view.height / zoom;
  const bottom = (level.height - game.rowsBelow) * 16 + 32;
  cam.x = Math.max(-16, Math.min(cam.x, level.width * 16 - w + 48));
  if (cam.x < -16) cam.x = -16;
  cam.y = h >= bottom ? bottom - h : Math.max(0, Math.min(cam.y, bottom - h));
  drawLevel(view.getContext('2d'), level, game, sheet, { x: cam.x, y: cam.y, zoom, w: view.width, h: view.height });

  if (fit(overview) || !strip) {
    strip = new OffscreenCanvas(overview.width, overview.height);
    drawOverview(strip.getContext('2d'), level, game, strip.width, strip.height);
  }
  const o = overview.getContext('2d'), k = overview.width / (level.width * 16);
  o.drawImage(strip, 0, 0);
  o.strokeStyle = '#7be01e';
  o.lineWidth = 2 * devicePixelRatio;
  o.strokeRect(Math.max(1, cam.x * k), 1, Math.max(6, w * k), overview.height - 2);
}
function zoomTo(i, px = view.clientWidth / 2, py = view.clientHeight / 2) {
  const z = ZOOMS[Math.max(0, Math.min(i, ZOOMS.length - 1))];
  cam.x += px / cam.zoom - px / z;
  cam.y += py / cam.zoom - py / z;
  cam.zoom = z;
  draw();
}
$('in').onclick = () => zoomTo(ZOOMS.indexOf(cam.zoom) + 1);
$('out').onclick = () => zoomTo(ZOOMS.indexOf(cam.zoom) - 1);
let grab = null;
view.onpointerdown = e => { view.setPointerCapture(e.pointerId); grab = { x: e.clientX, y: e.clientY, cx: cam.x, cy: cam.y }; };
view.onpointermove = e => {
  if (!grab) return;
  cam.x = grab.cx - (e.clientX - grab.x) / cam.zoom;
  cam.y = grab.cy - (e.clientY - grab.y) / cam.zoom;
  draw();
};
view.onpointerup = view.onpointercancel = () => { grab = null; };
view.addEventListener('wheel', e => {
  e.preventDefault();
  if (e.ctrlKey) { zoomTo(ZOOMS.indexOf(cam.zoom) + (e.deltaY < 0 ? 1 : -1), e.offsetX, e.offsetY); return; }
  cam.x += (e.deltaX || e.deltaY) / cam.zoom;
  draw();
}, { passive: false });
view.onkeydown = e => {
  const step = { ArrowLeft: [-64, 0], ArrowRight: [64, 0], ArrowUp: [0, -32], ArrowDown: [0, 32], PageUp: [-640, 0], PageDown: [640, 0], Home: [-1e6, 0], End: [1e6, 0] }[e.key];
  if (!step) return;
  e.preventDefault();
  cam.x += step[0]; cam.y += step[1];
  draw();
};
const seek = e => { cam.x = e.offsetX / overview.clientWidth * level.width * 16 - view.clientWidth / cam.zoom / 2; draw(); };
overview.onpointerdown = e => { overview.setPointerCapture(e.pointerId); seek(e); };
overview.onpointermove = e => { if (e.buttons) seek(e); };
new ResizeObserver(draw).observe(view);

// ---- playing
const KEYS = { Space: 'A', KeyX: 'A', KeyZ: 'B', Enter: 'start', ShiftLeft: 'select', ShiftRight: 'select', ArrowUp: 'up', ArrowDown: 'down', ArrowLeft: 'left', ArrowRight: 'right' };
let playing = 0;           // which start is the last one
async function start(bytes) {
  const mine = ++playing;
  emulator?.stop();
  emulator = null;
  $('player').hidden = false;
  document.activeElement?.blur();
  const e = await Emulator.start(bytes, $('screen'), { colour: document.querySelector('[name=machine]:checked').value === 'gbc', volume: sound ? 0.5 : 0 });
  if (mine !== playing) { e.stop(); return; }
  emulator = e;
}
function stop() {
  playing++;
  emulator?.stop();
  emulator = null;
  $('player').hidden = true;
  $('play').focus();
}
$('play').onclick = () => busy($('play'), async () => {
  const bytes = await makeRom();
  try { await start(bytes); } catch (e) { stop(); throw e; }
});
$('rom').onclick = () => busy($('rom'), async () => {
  const bytes = await makeRom(), a = document.createElement('a');
  a.href = URL.createObjectURL(new Blob([bytes], { type: 'application/octet-stream' }));
  a.download = `${level.title.replace(/[^A-Za-z0-9]+/g, '_') || 'level'}.gb`;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 10000);
});
$('again').onclick = () => attempt(() => start(rom));
$('close').onclick = stop;
$('sound').onclick = () => {
  sound = !sound;
  $('sound').textContent = sound ? 'Sound on' : 'Sound off';
  $('sound').setAttribute('aria-pressed', sound);
  if (emulator) emulator.volume = sound ? 0.5 : 0;
  $('sound').blur();       // (Space is the jump)
};
for (const [type, down] of [['keydown', true], ['keyup', false]])
  addEventListener(type, e => {
    if ($('player').hidden) return;
    if (e.code === 'Escape' && down) { stop(); return; }
    const onButton = document.activeElement?.closest?.('#player button');
    if (!KEYS[e.code] || !emulator || (onButton && down && ['Space', 'Enter'].includes(e.code))) return;
    e.preventDefault();
    if (!e.repeat) emulator.press(KEYS[e.code], down);
  });
addEventListener('blur', () => { if (emulator) for (const b of new Set(Object.values(KEYS))) emulator.press(b, false); });
const hold = (el, button) => {
  el.onpointerdown = e => { e.preventDefault(); el.setPointerCapture(e.pointerId); emulator?.press(button, true); };
  el.onpointerup = el.onpointercancel = () => emulator?.press(button, false);
  el.oncontextmenu = e => e.preventDefault();
};
hold($('screen'), 'A');
document.querySelectorAll('.pad [data-b]').forEach(b => hold(b, b.dataset.b));

// ---- start
status('Loading the converter…');
attempt(async () => {
  sheet = new Image();
  const loaded = new Promise((yes, no) => { sheet.onload = yes; sheet.onerror = () => no(new Error('The level art could not be loaded.')); });
  sheet.src = 'tiles.png';
  [game] = await Promise.all([fetch('game.json').then(r => r.json()), loaded]);
  const groups = Object.groupBy(game.levels, l => l.group);
  for (const [name, list] of Object.entries(groups)) {
    const g = document.createElement('optgroup');
    g.label = name;
    g.append(...list.map(l => new Option(l.group === 'New' ? 'Empty level' : l.title, l.file)));
    $('levels').append(g);
  }
  $('levels').value = 'stereomadness';
  cam.zoom = view.clientHeight > 700 ? 2 : view.clientHeight > 420 ? 1.5 : 1;
  await openBuiltIn('stereomadness');
  $('play').disabled = $('rom').disabled = $('open').disabled = false;
});
