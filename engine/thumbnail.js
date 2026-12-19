// Draws one thumbnail from its checked spec (scripts/check_thumbnail.py --check): a vector scene made of a fixed set of
// primitives, optional local artwork under it, the paper's tag, the 2-4 headline words and, when asked, the channel's
// mark. The spec is data: nothing in it is run, and an item of a type this file does not know stops the drawing.
//   window.drawThumb(spec, { art, logo }) -> { png, safe, audit, problems }   (data URLs; scripts/thumbnail.mjs encodes them)
import { THUMB, ART, TAG, HEAD, BRAND, BADGE, SIZES, SCENE_UNITS, colorOf, words, fitHeadline, fitLine, wordStarts, layoutProblems } from '/engine/thumb_layout.mjs';

const FONT = '"P2V Sans","Apple SD Gothic Neo","Noto Sans KR","Malgun Gothic",sans-serif';
const faces = [];
for (const [weight, file] of [['400', 'LiberationSans-Regular.ttf'], ['700', 'LiberationSans-Bold.ttf']]) {
  const face = new FontFace('P2V Sans', `url(/engine/fonts/${file})`, { weight });
  faces.push(face.load().then(f => document.fonts.add(f)));
}
await Promise.all(faces);   // a missing bundled font is an error: the layout must not depend on the machine's fonts

const canvas = document.getElementById('out');
canvas.width = THUMB.w; canvas.height = THUMB.h;
const ctx = canvas.getContext('2d');

const measurer = weight => (text, size) => {
  ctx.save(); ctx.font = `${weight} ${size}px ${FONT}`;
  const m = ctx.measureText(text); ctx.restore();
  return { width: m.width, left: m.actualBoundingBoxLeft, right: m.actualBoundingBoxRight, ascent: m.actualBoundingBoxAscent, descent: m.actualBoundingBoxDescent };
};
const bold = measurer(700);

const loadImage = src => new Promise((ok, fail) => { const i = new Image(); i.onload = () => ok(i); i.onerror = () => fail(new Error('an image could not be decoded')); i.src = src; });

function paint(c, it, accent) {
  c.globalAlpha = it.alpha ?? 1;
  if (it.dash) c.setLineDash(it.dash); else c.setLineDash([]);
  c.lineWidth = it.width ?? 4; c.lineCap = it.cap || 'round'; c.lineJoin = 'round';
  if (it.fill) { c.fillStyle = colorOf(it.fill, accent); c.fill(); }
  if (it.stroke) { c.strokeStyle = colorOf(it.stroke, accent); c.stroke(); }
}
function rounded(c, x, y, w, h, r) {
  r = Math.max(0, Math.min(r || 0, w / 2, h / 2));
  c.beginPath(); c.moveTo(x + r, y); c.arcTo(x + w, y, x + w, y + h, r); c.arcTo(x + w, y + h, x, y + h, r);
  c.arcTo(x, y + h, x, y, r); c.arcTo(x, y, x + w, y, r); c.closePath();
}
const rad = d => (d || 0) * Math.PI / 180;
function rotated(c, cx, cy, deg, fn) { c.save(); c.translate(cx, cy); c.rotate(rad(deg)); c.translate(-cx, -cy); fn(); c.restore(); }

// One primitive, in scene units (0..1000 across ART). Lines and radii are in the same units.
const DRAW = {
  rect: (c, it, a) => rotated(c, it.x + it.w / 2, it.y + it.h / 2, it.rotate, () => { rounded(c, it.x, it.y, it.w, it.h, it.r); paint(c, it, a); }),
  circle: (c, it, a) => { c.beginPath(); c.arc(it.cx, it.cy, it.r, 0, Math.PI * 2); paint(c, it, a); },
  ellipse: (c, it, a) => { c.beginPath(); c.ellipse(it.cx, it.cy, it.rx, it.ry, rad(it.rotate), 0, Math.PI * 2); paint(c, it, a); },
  arc: (c, it, a) => { c.beginPath(); c.arc(it.cx, it.cy, it.r, rad(it.from), rad(it.to)); paint(c, { ...it, fill: null, stroke: it.stroke || 'white' }, a); },
  line: (c, it, a) => { c.beginPath(); c.moveTo(it.x1, it.y1); c.lineTo(it.x2, it.y2); paint(c, { ...it, fill: null, stroke: it.stroke || 'white' }, a); },
  poly: (c, it, a) => {
    c.beginPath(); it.points.forEach(([x, y], i) => (i ? c.lineTo(x, y) : c.moveTo(x, y)));
    if (it.closed !== false) c.closePath();
    paint(c, it.closed === false ? { ...it, fill: null, stroke: it.stroke || 'white' } : it, a);
  },
  arrow: (c, it, a) => {
    const w = it.width ?? 6, head = it.head ?? w * 3.2, ang = Math.atan2(it.y2 - it.y1, it.x2 - it.x1);
    const bx = it.x2 - Math.cos(ang) * head * 0.8, by = it.y2 - Math.sin(ang) * head * 0.8;
    c.beginPath(); c.moveTo(it.x1, it.y1); c.lineTo(bx, by); paint(c, { ...it, fill: null, stroke: it.stroke || 'white', width: w }, a);
    c.beginPath(); c.moveTo(it.x2, it.y2);
    c.lineTo(it.x2 - Math.cos(ang - 0.45) * head, it.y2 - Math.sin(ang - 0.45) * head);
    c.lineTo(it.x2 - Math.cos(ang + 0.45) * head, it.y2 - Math.sin(ang + 0.45) * head); c.closePath();
    paint(c, { alpha: it.alpha, fill: it.stroke || 'white' }, a);
  },
  grid: (c, it, a) => {
    const gap = it.gap ?? 0, on = new Set((it.on || []).map(([x, y]) => `${x},${y}`));
    for (let row = 0; row < it.rows; row++) for (let col = 0; col < it.cols; col++) {
      rounded(c, it.x + col * (it.w + gap), it.y + row * (it.h + gap), it.w, it.h, it.r);
      paint(c, on.has(`${col},${row}`) ? { ...it, fill: it.onFill || 'accent' } : it, a);
    }
  },
};

function drawScene(c, spec, art) {
  c.save();
  c.beginPath(); c.rect(ART.x, ART.y, ART.w, ART.h); c.clip();    // the picture stays in its box
  const out = { art: null, items: 0 };
  if (spec.scene?.bg) { c.fillStyle = colorOf(spec.scene.bg, spec.accent); c.fillRect(ART.x, ART.y, ART.w, ART.h); }
  if (art) {
    const k = (spec.art?.fit === 'cover' ? Math.max : Math.min)(ART.w / art.width, ART.h / art.height), w = art.width * k, h = art.height * k;
    c.drawImage(art, ART.x + (ART.w - w) / 2, ART.y + (ART.h - h) / 2, w, h);
    out.art = { width: art.width, height: art.height, scale: +k.toFixed(3), fit: spec.art?.fit || 'contain' };
  }
  c.translate(ART.x, ART.y); c.scale(ART.w / SCENE_UNITS, ART.h / SCENE_UNITS);
  for (const it of spec.scene?.items || []) {
    const fn = DRAW[it.type];
    if (!fn) throw new Error(`scene item of unknown type ${JSON.stringify(it.type)}`);
    c.save(); fn(c, it, spec.accent); c.restore(); out.items++;
  }
  c.restore();
  return out;
}

function text(c, line, color, weight = 700) {
  c.save(); c.font = `${weight} ${line.size}px ${FONT}`; c.fillStyle = color; c.textBaseline = 'alphabetic';
  c.fillText(line.text, line.x, line.y); c.restore();
}

window.drawThumb = async (spec, assets = {}) => {
  if (!document.fonts.check(`700 60px "P2V Sans"`)) throw new Error('the bundled font is not loaded');
  const art = assets.art ? await loadImage(assets.art) : null, logo = assets.logo ? await loadImage(assets.logo) : null;
  const accent = spec.accent, items = [];
  ctx.setTransform(1, 0, 0, 1, 0, 0); ctx.globalAlpha = 1;
  ctx.fillStyle = colorOf('bg', accent); ctx.fillRect(0, 0, THUMB.w, THUMB.h);
  const scene = drawScene(ctx, spec, art);

  // the paper's tag: its own line above the words, in the paper's colour
  const tag = fitLine(spec.tag, bold, TAG, SIZES.tagMax, SIZES.tagMin);
  text(ctx, tag, accent); items.push({ role: 'tag', box: TAG, ...tag });

  // the headline, the emphasised word (an index into the words) in the accent colour
  const fit = fitHeadline(spec.headline, bold), ws = words(spec.headline);
  let k = 0;
  for (const line of fit.lines) {
    text(ctx, line, colorOf('white'));
    const lw = line.text.split(' '), xs = wordStarts(line.text, line.size, bold);
    lw.forEach((w, i) => { if (spec.emphasis === k + i) text(ctx, { ...line, text: w, x: line.x + xs[i] }, accent); });
    k += lw.length;
    items.push({ role: 'headline', box: HEAD, ...line });
  }
  if (k !== ws.length) throw new Error('the headline lines lost a word');

  // the channel's mark, only when the spec asks for it
  if (spec.brand) {
    let x = BRAND.x;
    if (logo) {
      const d = 44, y = BRAND.y + (BRAND.h - d) / 2;
      ctx.save(); ctx.beginPath(); ctx.arc(x + d / 2, y + d / 2, d / 2, 0, Math.PI * 2); ctx.clip();
      const k2 = Math.max(d / logo.width, d / logo.height);
      ctx.drawImage(logo, x + d / 2 - logo.width * k2 / 2, y + d / 2 - logo.height * k2 / 2, logo.width * k2, logo.height * k2); ctx.restore();
      x += d + 12;
    }
    if (spec.brand.name) {
      const box = { x, y: BRAND.y, w: BRAND.x + BRAND.w - x, h: BRAND.h };
      const line = fitLine(spec.brand.name, bold, box, SIZES.brand, 20);
      text(ctx, line, colorOf('gray')); items.push({ role: 'brand', box, ...line });
    }
  }
  const png = canvas.toDataURL('image/png');

  // the same picture with the boxes drawn on it: cyan = the picture, yellow = text boxes, red = the duration badge
  // zone with a badge and a progress bar as YouTube draws them
  ctx.save(); ctx.lineWidth = 3; ctx.setLineDash([10, 6]);
  ctx.strokeStyle = '#3fd0ff'; ctx.strokeRect(ART.x, ART.y, ART.w, ART.h);
  ctx.strokeStyle = '#ffd166'; for (const b of [TAG, HEAD, ...(spec.brand ? [BRAND] : [])]) ctx.strokeRect(b.x, b.y, b.w, b.h);
  ctx.setLineDash([]); ctx.fillStyle = 'rgba(255,82,82,0.35)'; ctx.fillRect(BADGE.x, BADGE.y, BADGE.w, BADGE.h);
  rounded(ctx, THUMB.w - 16 - 150, THUMB.h - 16 - 58, 150, 58, 8); ctx.fillStyle = 'rgba(0,0,0,0.82)'; ctx.fill();
  ctx.font = `700 36px ${FONT}`; ctx.fillStyle = '#ffffff'; ctx.textAlign = 'center'; ctx.fillText('12:34', THUMB.w - 16 - 75, THUMB.h - 16 - 17);
  ctx.fillStyle = '#ff0000'; ctx.fillRect(0, THUMB.h - 12, THUMB.w * 0.6, 12);
  ctx.restore();
  const safe = canvas.toDataURL('image/png');

  const audit = { size: { ...THUMB }, scene, headline: { size: fit.size, lines: fit.lines.map(l => l.text), mobile_px: +(fit.size * 0.25).toFixed(1) },
    strings: items.map(it => ({ role: it.role, text: it.text, px: it.size, ink: Object.fromEntries(Object.entries(it.ink).map(([a, v]) => [a, Math.round(v)])) })) };
  return { png, safe, audit, problems: layoutProblems(items) };
};
window.READY = true;
