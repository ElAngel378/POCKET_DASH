// A level file (TMX, as Tiled saves it) and its picture
const FADES = { '0.3 s': 0.3, instant: 0, '0.5 s': 0.5, '1 s': 1, '2 s': 2, '4 s': 4, '10 s': 10 };
const PX_PER_SECOND = 166;          // at normal speed (tools/level_previews.py)
const BG_TRIGGER = 256, GROUND_TRIGGER = 257;
const FLIP_H = 0x80000000, FLIP_V = 0x40000000, FLIP_D = 0x20000000, GID = 0x1FFFFFFF;

const css = value => '#' + (value || '#ff155fd9').slice(-6);
const mix = (a, b, t) => '#' + [1, 3, 5].map(i => Math.round(parseInt(a.slice(i, i + 2), 16) * (1 - t) + parseInt(b.slice(i, i + 2), 16) * t)
  .toString(16).padStart(2, '0')).join('');

export class Level {
  constructor(text, name) {
    const doc = new DOMParser().parseFromString(text, 'text/xml'), map = doc.querySelector('map');
    if (!map || doc.querySelector('parsererror')) throw new Error(`${name} isn't a level file (.tmx).`);
    if (map.getAttribute('infinite') === '1') throw new Error('This is an infinite map. Turn that off in Tiled: Map > Map Properties > Infinite.');
    this.text = text;
    this.name = name;
    this.width = +map.getAttribute('width');
    this.height = +map.getAttribute('height');
    this.props = this.properties(map);
    this.tilesets = [...map.querySelectorAll(':scope > tileset')].map(t =>
      ({ first: +t.getAttribute('firstgid'), name: (t.getAttribute('source') || '').split('/').pop().replace('.tsx', '') })).sort((a, b) => b.first - a.first);
    this.layers = [...map.querySelectorAll('layer')].filter(l => l.getAttribute('visible') !== '0').map(l => {
      const data = l.querySelector('data');
      if (data.getAttribute('encoding') !== 'csv') throw new Error('The tile layers have to be saved as CSV. In Tiled: Map > Map Properties > Tile Layer Format.');
      return { x: +(l.getAttribute('offsetx') || 0), y: +(l.getAttribute('offsety') || 0), cells: Uint32Array.from(data.textContent.split(','), Number) };
    });
    this.objects = [...map.querySelectorAll('objectgroup > object[gid]')].filter(o => o.getAttribute('visible') !== '0').map(o =>
      ({ gid: +o.getAttribute('gid'), x: +o.getAttribute('x'), y: +o.getAttribute('y'), w: +o.getAttribute('width') || 16, h: +o.getAttribute('height') || 16, props: this.properties(o) }));
    this.sky = this.colours(BG_TRIGGER, css(this.props['BG colour']));
    this.ground = this.colours(GROUND_TRIGGER, css(this.props['Ground colour']));
  }

  properties(node) {
    return Object.fromEntries([...node.querySelectorAll(':scope > properties > property')].map(p => [p.getAttribute('name'), p.getAttribute('value') ?? p.textContent]));
  }

  get title() { return this.props.Title || this.name.replace(/\.tmx$/i, '').replace(/_/g, ' ').toUpperCase(); }

  tile(gid) {
    const id = gid & GID, set = this.tilesets.find(t => id >= t.first);
    return set && { set: set.name, id: id - set.first };
  }

  // [{ x, colour, fade (px) }]: the colours along the level
  colours(trigger, start) {
    const list = this.objects.filter(o => { const t = this.tile(o.gid); return t?.set === 'sprites' && t.id === trigger; }).sort((a, b) => a.x - b.x)
      .map(o => ({ x: o.x, colour: o.props.Colour ? css(o.props.Colour) : '#ffffff', fade: (FADES[o.props.Fade] ?? 0.3) * PX_PER_SECOND }));
    return [{ x: -1e6, colour: start, fade: 0 }, ...list];
  }
}

export function drawLevel(ctx, level, game, sheet, view) {
  const { x: left, y: top, zoom, w, h } = view, floor = (level.height - game.rowsBelow) * 16;
  const right = left + w / zoom, bottom = top + h / zoom;
  ctx.setTransform(1, 0, 0, 1, 0, 0);
  ctx.imageSmoothingEnabled = false;
  ctx.setTransform(zoom, 0, 0, zoom, Math.round(-left * zoom), Math.round(-top * zoom));

  const band = (list, y0, y1) => list.forEach((c, i) => {
    const x1 = Math.min(right, list[i + 1]?.x ?? 1e9), x0 = Math.max(left, c.x);
    if (x1 <= x0) return;
    ctx.fillStyle = c.colour;
    if (i && c.fade && left < c.x + c.fade) {
      const g = ctx.createLinearGradient(c.x, 0, c.x + c.fade, 0);
      g.addColorStop(0, list[i - 1].colour);
      g.addColorStop(1, c.colour);
      ctx.fillStyle = g;
    }
    ctx.fillRect(x0, y0, x1 - x0 + 1, y1 - y0);
  });
  band(level.sky, top, Math.min(bottom, floor));
  if (zoom >= 0.75) {                    // the squares of the sky
    ctx.fillStyle = 'rgba(0,0,0,.14)';
    const blocks = [[2, 2, 28, 28], [34, 2, 12, 12], [34, 18, 12, 12], [2, 34, 12, 12], [18, 34, 28, 12]];
    for (let x = Math.floor(left / 48) * 48; x < right; x += 48)
      for (let y = floor - Math.ceil((floor - top) / 48) * 48; y < floor; y += 48)
        for (const [bx, by, bw, bh] of blocks) ctx.fillRect(x + bx, y + by, bw, bh);
  }
  if (bottom > floor) {
    band(level.ground, floor, bottom + 1);
    ctx.fillStyle = 'rgba(0,0,0,.35)';
    for (let x = Math.floor(left / 48) * 48; x < right; x += 48) ctx.fillRect(x + 1, floor + 2, 46, bottom - floor);
    ctx.fillStyle = '#fff';
    ctx.fillRect(left, floor, right - left + 1, 1);
  }

  const put = (gid, x, y, fitW, fitH) => {     // (x, y): its bottom left corner, as in Tiled
    const t = level.tile(gid), at = t && game.tiles[t.set]?.[t.id];
    if (!at) return;
    const [sx, sy, sw, sh] = at, dw = fitW ?? sw, dh = fitH ?? sh;
    if (!(gid & (FLIP_H | FLIP_V | FLIP_D))) { ctx.drawImage(sheet, sx, sy, sw, sh, x, y - dh, dw, dh); return; }
    ctx.save();
    const turned = gid & FLIP_D, bw = turned ? dh : dw, bh = turned ? dw : dh;
    ctx.translate(x + bw / 2, y - bh / 2);
    ctx.scale(gid & FLIP_H ? -1 : 1, gid & FLIP_V ? -1 : 1);
    if (turned) ctx.transform(0, 1, 1, 0, 0, 0);
    ctx.drawImage(sheet, sx, sy, sw, sh, -dw / 2, -dh / 2, dw, dh);
    ctx.restore();
  };
  const W = level.width, c0 = Math.max(0, Math.floor(left / 16) - 6), c1 = Math.min(W - 1, Math.ceil(right / 16));
  const r0 = Math.max(0, Math.floor(top / 16) - 1), r1 = Math.min(level.height - 1, Math.ceil(bottom / 16) + 5);
  for (const l of level.layers)
    for (let r = r0; r <= r1; r++)
      for (let c = c0; c <= c1; c++) {
        const gid = l.cells[r * W + c];
        if (gid) put(gid, c * 16 + l.x, r * 16 + 16 + l.y);
      }
  for (const o of level.objects) if (o.x > left - 96 && o.x < right + 16) put(o.gid, o.x, o.y, o.w, o.h);

  // where the level ends
  const end = W * 16;
  if (right > end) { ctx.fillStyle = 'rgba(8,10,24,.72)'; ctx.fillRect(end, top, right - end + 1, bottom - top); }
}

// the whole level on one small strip
export function drawOverview(ctx, level, game, w, h) {
  const floor = level.height - game.rowsBelow, sx = w / level.width, sy = h / (floor + 1);
  ctx.setTransform(1, 0, 0, 1, 0, 0);
  for (let x = 0; x < w; x++) {
    const at = x / sx * 16, i = level.sky.findLastIndex(c => c.x <= at), c = level.sky[i];
    ctx.fillStyle = i && at < c.x + c.fade ? mix(level.sky[i - 1].colour, c.colour, (at - c.x) / c.fade) : c.colour;
    ctx.fillRect(x, 0, 1, h);
  }
  ctx.fillStyle = 'rgba(0,0,0,.35)';
  ctx.fillRect(0, 0, w, h);
  ctx.fillStyle = 'rgba(255,255,255,.6)';
  for (let c = 0; c < level.width; c++)
    for (let r = 0; r < floor; r++) {
      const from = r;                    // a run of cells in one go: no seams
      while (r < floor && level.layers.some(l => l.cells[r * level.width + c])) r++;
      if (r > from) ctx.fillRect(Math.floor(c * sx), from * sy, Math.max(1, Math.floor((c + 1) * sx) - Math.floor(c * sx)), (r - from) * sy);
    }
  ctx.fillRect(0, floor * sy, w, 1);
}
