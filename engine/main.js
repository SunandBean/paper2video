// Generic timeline player for a job.
// URL: /engine/index.html?job=<jobId>[&capture=1 | &scan=1][&t=<sec>][&q=0.9]
// Loads jobs/<job>/build/timing.json (from scripts/tts.py), jobs/<job>/script.json (labels),
// and jobs/<job>/scenes.js (default export or named exports: sceneId -> factory()).
import { W, H, FPS, C, renderer, glc, txt, rrect, chip, seg, eo, FONT, PORTRAIT, SAFE, FEED, CAPTION_BAND, VARIANT, BRAND as BRAND_FILE } from '/engine/core.js';

const params = new URLSearchParams(location.search);
const JOB = params.get('job');
if (!JOB) throw new Error('missing ?job=<id>');
const base = `/jobs/${JOB}`;
const TIMING = await (await fetch(`${base}/build/timing.json`, { cache: 'no-store' })).json();
const SCRIPT = await (await fetch(`${base}/script.json`, { cache: 'no-store' })).json();
const mod = await import(`${base}/scenes.js?v=${Date.now()}`);
// The channel's mark on a short: <work folder>/brand/brand.json { "name": "...", "logo": "logo.png", "position": "top" | "bottom" }
// with the logo file beside it (served as /brand/*). No file, no mark. Portrait jobs only: the full video is unchanged.
let BRAND = null;
if (PORTRAIT && BRAND_FILE && (BRAND_FILE.name || BRAND_FILE.logo)) {
  const b = BRAND_FILE;
  BRAND = { name: String(b.name || '').trim(), position: b.position === 'bottom' ? 'bottom' : 'top', img: null, size: Math.min(160, Math.max(48, Number(b.size) || 100)) };
  if (b.logo) { const im = new Image(); im.src = '/brand/' + String(b.logo); try { await im.decode(); BRAND.img = im; } catch { console.warn('brand logo could not be loaded:', b.logo); } }
}
const factories = { ...(mod.default || {}), ...mod };
const LABELS = Object.fromEntries((SCRIPT.scenes || []).map(s => [s.id, s.label || '']));
const STYLE = SCRIPT.style || {};

// Record every string actually drawn (scripts/check_claims.py checks the numbers in it against claims.json).
// Template values passed as JS numbers (bar values, axis ticks) only become text here, so this is the reliable source.
// SEEN keeps where a string first showed: its scene and the time into that scene (`p2v check` compares it with the
// sentence that first names it, so a label does not get ahead of the narration).
const SEEN = new Map(), PX = new Map(); let REC = true, CUR = '', CURT = 0;
const CUES = new Map();   // beats of the motion plan drawn with cue(): where each first showed (scene, time into the scene)
// The size a string is drawn at, in output pixels (font size x canvas scale x the squeeze of fillText's maxWidth),
// the largest seen (text that grows in or zooms is read at the size it settles at): `p2v check` refuses a gloss, a
// condition or a line of text that is on screen but too small to read.
function drawnPx(c, s, maxW) {
  const size = parseFloat((/(\d+(?:\.\d+)?)px/.exec(c.font) || [])[1]) || 0, t = c.getTransform();
  let k = 1; if (maxW !== undefined && maxW > 0) { const w = c.measureText(s).width; if (w > maxW) k = maxW / w; }
  return Math.round(size * Math.hypot(t.b, t.d) * k * 10) / 10;
}
for (const fn of ['fillText', 'strokeText']) {
  const orig = CanvasRenderingContext2D.prototype[fn];
  CanvasRenderingContext2D.prototype[fn] = function (s, ...a) {
    if (REC && this.globalAlpha > 0.02) { const k = String(s).trim(); if (k) { if (!SEEN.has(k)) SEEN.set(k, [CUR, CURT]); const p = drawnPx(this, s, a[2]); if (!(PX.get(k) >= p)) PX.set(k, p); } if (k && PORTRAIT) auditText(this, k, s, a[0], a[1], a[2]); }
    return orig.call(this, s, ...a);
  };
}
window.onscreenText = () => [...SEEN].map(([text, [scene, t]]) => ({ text, scene, t: Math.round(t * 100) / 100, px: PX.get(text) || 0 }));
window.cues = () => [...CUES.values()].map(([id, scene, t]) => ({ id, scene, t: Math.round(t * 100) / 100 }));
// Portrait jobs only: every string drawn on the output canvas must lie inside SAFE, because platform UI covers the rest.
// Checked on every call (text can move), with the canvas transform and fillText's maxWidth applied. One record per
// string and scene keeps the largest overshoot in pixels. Shapes are not checked here: the verifier looks at the
// safe-zone sheets (window.sheet with { safe: true }) for those.
const UNSAFE = new Map(), BYSCENE = new Map(), FIRST = new Set(); let SMALLEST = null, AT0 = false;
function auditText(c, key, s, x, y, maxW) {
  if (c.canvas !== out) return;
  if (!BYSCENE.has(CUR)) BYSCENE.set(CUR, new Set());
  BYSCENE.get(CUR).add(key);   // every string of every scene: a paper figure needs its note and credit in each scene that shows it
  if (AT0 && c.globalAlpha >= .9) FIRST.add(key);   // what frame 0 says in full: a feed shows that frame as the still
  const m = c.measureText(s), k = maxW !== undefined && m.width > maxW ? maxW / m.width : 1, t = c.getTransform();
  const l = m.actualBoundingBoxLeft * k, r = m.actualBoundingBoxRight * k, up = m.actualBoundingBoxAscent, dn = m.actualBoundingBoxDescent;
  const P = [[x - l, y - up], [x + r, y - up], [x - l, y + dn], [x + r, y + dn]].map(([px, py]) => [t.a * px + t.c * py + t.e, t.b * px + t.d * py + t.f]);
  const x0 = Math.min(...P.map(p => p[0])), x1 = Math.max(...P.map(p => p[0])), y0 = Math.min(...P.map(p => p[1])), y1 = Math.max(...P.map(p => p[1]));
  const over = Math.max(SAFE.x - x0, SAFE.y - y0, x1 - (SAFE.x + SAFE.w), y1 - (SAFE.y + SAFE.h));
  const id = CUR + '\n' + key, old = UNSAFE.get(id);
  if (over > 1 && (!old || over > old.over)) UNSAFE.set(id, { text: key, scene: CUR, over: Math.round(over), box: [x0, y0, x1, y1].map(Math.round) });
  const px = parseFloat((/(\d+(?:\.\d+)?)px/.exec(c.font) || [])[1]) * Math.hypot(t.b, t.d);
  if (px && (!SMALLEST || px < SMALLEST.px)) SMALLEST = { px: Math.round(px), text: key, scene: CUR };
}
// Portrait jobs only: a short fills the frame. Backgrounds, figures and animation run edge to edge; only text is held
// inside SAFE. measureFill() looks at the frame just drawn and records, for the strip above SAFE and the strip below it,
// the share of the picture that is not the flat background colour or lies under a picture drawn with place() of
// engine/templates_vertical.js (a dark part of a real image is not an empty frame); the smallest share seen and its
// time are kept.
// scripts/check_short.py fails a short whose strips come out empty. Frames inside a cut's fade are skipped.
const FILL = { samples: 0, top: { min: 1, at: 0 }, bottom: { min: 1, at: 0 } }, FILL_W = 54, FILL_H = 96;
let fillCanvas = null;
function measureFill(T) {
  const sc = TIMING.find(s => T >= s.start && T < s.start + s.dur); if (!sc) return;
  const t = T - sc.start; if ((sc !== TIMING[0] && t < .25) || t > sc.dur - .25) return;
  if (!fillCanvas) { fillCanvas = document.createElement('canvas'); fillCanvas.width = FILL_W; fillCanvas.height = FILL_H; }
  const g = fillCanvas.getContext('2d', { willReadFrequently: true }); g.drawImage(out, 0, 0, FILL_W, FILL_H);
  const d = g.getImageData(0, 0, FILL_W, FILL_H).data, bg = [parseInt(C.bg.slice(1, 3), 16), parseInt(C.bg.slice(3, 5), 16), parseInt(C.bg.slice(5, 7), 16)];
  const cover = globalThis.__p2vCover || [];   // the rects that place() covered with a picture in this frame
  const share = (y0, y1) => { let n = 0, all = 0; for (let y = Math.ceil(y0 * FILL_H / H); y < Math.floor(y1 * FILL_H / H); y++) for (let x = 0; x < FILL_W; x++) { const i = (y * FILL_W + x) * 4, fx = (x + .5) * W / FILL_W, fy = (y + .5) * H / FILL_H; all++; if (Math.max(Math.abs(d[i] - bg[0]), Math.abs(d[i + 1] - bg[1]), Math.abs(d[i + 2] - bg[2])) > 20 || cover.some(r => fx >= r.x && fx < r.x + r.w && fy >= r.y && fy < r.y + r.h)) n++; } return all ? n / all : 1; };
  FILL.samples++;
  // Detail: the share of the frame where neighbouring pixels differ clearly (edges of shapes, a photo, text). A frame
  // that is only the backdrop has almost none. Kept for frame 0 (the still a feed shows) and at its lowest.
  let edges = 0, cells = 0;
  for (let y = 0; y < FILL_H - 1; y++) for (let x = 0; x < FILL_W - 1; x++) {
    const i = (y * FILL_W + x) * 4, r = i + 4, b = i + FILL_W * 4; cells++;
    if (Math.max(Math.abs(d[i] - d[r]), Math.abs(d[i + 1] - d[r + 1]), Math.abs(d[i + 2] - d[r + 2]), Math.abs(d[i] - d[b]), Math.abs(d[i + 1] - d[b + 1]), Math.abs(d[i + 2] - d[b + 2])) > 18) edges++;
  }
  const detail = Math.round(edges / cells * 1000) / 1000;
  if (T === 0) FILL.detail0 = detail;
  if (!FILL.detail || detail < FILL.detail.min) FILL.detail = { min: detail, at: Math.round(T * 100) / 100 };
  for (const [k, v] of [['top', share(0, SAFE.y)], ['bottom', share(SAFE.y + SAFE.h, H)]]) if (v < FILL[k].min) FILL[k] = { min: Math.round(v * 1000) / 1000, at: Math.round(T * 100) / 100 };
}
// null for a landscape job, so its onscreen.json keeps exactly the keys it always had.
window.textAudit = () => (PORTRAIT ? { violations: [...UNSAFE.values()], smallest: SMALLEST, scene_text: Object.fromEntries([...BYSCENE].map(([k, v]) => [k, [...v]])), first_frame: [...FIRST], fill: FILL, figure_scale: globalThis.__p2vScale || {}, figure_labels: globalThis.__p2vLabels || {},
  captions: Object.fromEntries(TIMING.flatMap(s => s.sents.map((x, k) => [`${s.id}.${k}`, chunkBounds(x).map(c => c.lines.join(' '))]))) } : null);

const out = document.getElementById('out'); out.width = W; out.height = H;
// index.html styles the canvas for 16:9; any other format sets its own shape (display only, capture uses the canvas pixels).
if (W * 9 !== H * 16) { out.style.aspectRatio = `${W} / ${H}`; if (H > W) { out.style.width = 'auto'; out.style.height = '100vh'; } }
const ctx = out.getContext('2d');
const built = {};
for (const s of TIMING) {
  const f = factories[s.id];
  if (typeof f !== 'function') throw new Error(`scenes.js has no factory for scene "${s.id}"`);
  built[s.id] = f();
}
const TOTAL = TIMING.reduce((a, s) => Math.max(a, s.start + s.dur), 0);
window.TOTAL = TOTAL; window.NFRAMES = Math.ceil(TOTAL * FPS); window.TIMING = TIMING;

function bg2d() {
  ctx.fillStyle = C.bg; ctx.fillRect(0, 0, W, H);
  if (PORTRAIT) return;   // a short's background is plain black: no grid
  ctx.save(); ctx.strokeStyle = 'rgba(255,255,255,.035)'; ctx.lineWidth = 1;
  for (let x = 0; x < W; x += 60) { ctx.beginPath(); ctx.moveTo(x, 0); ctx.lineTo(x, H); ctx.stroke(); }
  for (let y = 0; y < H; y += 60) { ctx.beginPath(); ctx.moveTo(0, y); ctx.lineTo(W, y); ctx.stroke(); }
  ctx.restore();
}
function wrap(s, maxW, size, weight = 600) {
  ctx.font = `${weight} ${size}px ${FONT}`;
  // A word wider than the line (long CJK run, URL) is split by character so it cannot run off the frame.
  const words = s.split(' ').flatMap(w => {
    if (ctx.measureText(w).width <= maxW) return [w];
    const parts = []; let p = '';
    for (const ch of Array.from(w)) { if (p && ctx.measureText(p + ch).width > maxW) { parts.push(p); p = ch; } else p += ch; }
    return p ? [...parts, p] : parts;
  });
  const lines = []; let cur = '';
  for (const w of words) { const t = cur ? cur + ' ' + w : w; if (ctx.measureText(t).width > maxW && cur) { lines.push(cur); cur = w; } else cur = t; }
  if (cur) lines.push(cur); return lines;
}
function subtitle(sc, t) {
  const size = STYLE.subtitleSize || 40;
  for (const s of sc.sents) {
    const a = Math.min(eo(seg(t, s.start - .15, s.start + .1)), 1 - eo(seg(t, s.start + s.dur + .15, s.start + s.dur + .4)));
    if (a <= 0) continue;
    const lines = wrap(s.sub, 1560, size);
    const lh = size * 1.35, h = lines.length * lh + 30, y0 = H - 48 - h;
    ctx.save(); ctx.font = `600 ${size}px ${FONT}`; const mw = Math.max(...lines.map(l => ctx.measureText(l).width)); ctx.restore();
    rrect(ctx, W / 2 - mw / 2 - 30, y0, mw + 60, h, 14, 'rgba(0,0,0,.66)', null, 0, a);
    lines.forEach((l, i) => txt(ctx, l, W / 2, y0 + 15 + lh * (i + 1) - size * .3, { size, align: 'center', weight: 600, alpha: a }));
  }
}
// Portrait captions: large, at most two lines, centred on the safe area and sitting in its bottom band (CAPTION_BAND).
// Phone legibility sets the size: a 1080 px wide frame is shown about 390-430 pt wide, so the default 64 px is 23-25 pt.
// A sentence that needs more than two lines is shown as successive chunks of about equal length. The TTS
// gives no word timings, so a chunk gets the share of the sentence's duration that its text has; a digit weighs as
// much as four letters ("60.9" is read as "sixty point nine"). chunkBounds() below then moves a boundary to a pause.
const CAP = { size: STYLE.subtitleSize || 64, pad: 36, lines: 2 }, CHUNKS = new Map();
function captionChunks(sub) {
  if (CHUNKS.has(sub)) return CHUNKS.get(sub);
  const maxW = SAFE.w - 2 * CAP.pad, fit = s => wrap(s, maxW, CAP.size, 700);
  const weight = s => Array.from(s).reduce((a, ch) => a + (/\d/.test(ch) ? 4 : 1), 0);
  const words = sub.split(' ').filter(Boolean), cum = []; let total = 0;
  for (const w of words) { total += weight(w) + 1; cum.push(total); }
  // Fewest chunks that each fit in two lines, cut into parts of about equal length. A cut right after punctuation wins
  // over a slightly better balanced one, and words (so numbers like 59.2) are never split.
  // The writer can force a break with " | " in the subtitle (it is not shown): each part is then cut on its own.
  if (sub.includes('|')) {
    const texts = sub.split('|').map(p => p.trim()).filter(Boolean).flatMap(p => captionChunks(p).map(c => c.lines.join(' ')));
    const sum = texts.reduce((a, s) => a + weight(s), 0) || 1; let acc = 0;
    const out = texts.map(s => { const a = acc / sum; acc += weight(s); return { lines: fit(s), a, b: acc / sum }; });
    CHUNKS.set(sub, out); return out;
  }
  let texts = [sub];
  for (let k = Math.ceil(fit(sub).length / CAP.lines); k > 1; k++) {
    if (k > words.length) { const ls = fit(sub); texts = []; for (let i = 0; i < ls.length; i += CAP.lines) texts.push(ls.slice(i, i + CAP.lines).join(' ')); break; }
    const cuts = [];
    for (let j = 1; j < k; j++) {
      let best = -1, cost = Infinity;
      for (let i = (cuts[cuts.length - 1] ?? -1) + 1; i < words.length - (k - j); i++) {
        const c = Math.abs(cum[i] - total * j / k) - (/[,;:.!?]$/.test(words[i]) ? total / k * .45 : 0);
        if (c < cost) { cost = c; best = i; }
      }
      cuts.push(best);
    }
    const parts = [...cuts, words.length - 1].map((c, j) => words.slice(j ? cuts[j - 1] + 1 : 0, c + 1).join(' '));
    if (parts.every(p => p && fit(p).length <= CAP.lines)) { texts = parts; break; }
  }
  const sum = texts.reduce((a, s) => a + weight(s), 0) || 1; let acc = 0;
  const chunks = texts.map(s => { const a = acc / sum; acc += weight(s); return { lines: fit(s), a, b: acc / sum }; });
  CHUNKS.set(sub, chunks); return chunks;
}
// The chunks of one sentence of TIMING with their time shares. A boundary that follows punctuation moves to the
// nearest pause the TTS left in that sentence (timing.json "pauses", written for portrait jobs), if one is close:
// a comma is where the voice actually stops, and the text share only estimates it.
const BOUNDS = new WeakMap();
function chunkBounds(s) {
  if (BOUNDS.has(s)) return BOUNDS.get(s);
  const chunks = captionChunks(s.sub), cut = chunks.slice(0, -1).map(c => c.b), ps = Array.isArray(s.pauses) ? s.pauses : [];
  const tol = Math.max(.08, Math.min(.2, .7 / (s.dur || 1)));   // up to 0.7 s, between 8% and 20% of the sentence
  cut.forEach((b, i) => {
    if (!/[,;:.!?]$/.test(chunks[i].lines[chunks[i].lines.length - 1])) return;
    const near = ps.filter(p => Math.abs(p - b) <= tol && p > (cut[i - 1] ?? 0) + .05 && p < (cut[i + 1] ?? 1) - .05).sort((p, q) => Math.abs(p - b) - Math.abs(q - b))[0];
    if (near !== undefined) cut[i] = near;
  });
  const out = chunks.map((c, i) => ({ ...c, a: i ? cut[i - 1] : 0, b: i < cut.length ? cut[i] : 1 }));
  BOUNDS.set(s, out); return out;
}
// A scene may move the band inside SAFE with `captionTop` (the y of the band's top edge), e.g. between two stacked images.
function caption(sc, t, top) {
  const lh = CAP.size * 1.3, cx = SAFE.x + SAFE.w / 2, band = Number.isFinite(top) ? Math.min(Math.max(top, SAFE.y), SAFE.y + SAFE.h - CAPTION_BAND) : SAFE.y + SAFE.h - CAPTION_BAND;
  for (const s of sc.sents) {
    const chunks = chunkBounds(s), end = s.start + s.dur;
    chunks.forEach((c, i) => {
      const t0 = s.start + c.a * s.dur, t1 = s.start + c.b * s.dur;
      // a sentence is gone before the next one comes in (0.35 s apart in a portrait job): two captions never overlap
      const a = Math.min(i === 0 ? eo(seg(t, t0 - .12, t0 + .08)) : seg(t, t0, t0 + .08),
        i === chunks.length - 1 ? 1 - eo(seg(t, end + .02, end + .2)) : 1 - seg(t, t1 - .08, t1));
      if (a <= 0) return;
      // In the default band a caption stands on the band's bottom line, so one line and two lines end at the same
      // place and the frame is used down to the safe area's edge; a scene that moves the band (captionTop) keeps it centred.
      const h = c.lines.length * lh + 40, y0 = Number.isFinite(top) ? band + (CAPTION_BAND - 16 - h) / 2 : band + CAPTION_BAND - 8 - h;
      ctx.save(); ctx.font = `700 ${CAP.size}px ${FONT}`; const mw = Math.max(...c.lines.map(l => ctx.measureText(l).width)); ctx.restore();
      rrect(ctx, cx - mw / 2 - CAP.pad, y0, mw + 2 * CAP.pad, h, 20, 'rgba(0,0,0,.72)', null, 0, a);
      c.lines.forEach((l, j) => txt(ctx, l, cx, y0 + 20 + lh * (j + 1) - CAP.size * .32, { size: CAP.size, align: 'center', weight: 700, alpha: a }));
    });
  }
}
// Times worth a preview still in a portrait job: the first frame (what the feed shows first), then every caption chunk.
window.captionTimes = () => [0, ...TIMING.flatMap(s => s.sents.flatMap(x => chunkBounds(x).map(c => s.start + x.start + x.dur * (c.a + (c.b - c.a) * .6))))];
export function renderAt(T) {
  let i = TIMING.findIndex(s => T >= s.start && T < s.start + s.dur); if (i < 0) i = TIMING.length - 1;
  const sc = TIMING[i], t = T - sc.start, obj = built[sc.id]; CUR = sc.id; CURT = t;
  if (PORTRAIT) { AT0 = T === 0; globalThis.__p2vCover = []; }
  const S = {
    t, dur: sc.dur, sents: sc.sents,
    // progress (0..1) through sentence k's window (sentence start -> next sentence start or scene end)
    P(k, a = 0, b = 1) { const n = sc.sents.length; if (k >= n) return 0; const s0 = sc.sents[k].start, s1 = k + 1 < n ? sc.sents[k + 1].start : sc.dur; return seg(t, s0 + a * (s1 - s0), s0 + b * (s1 - s0)); },
    mark(id) { const key = sc.id + '\n' + id; if (REC && !CUES.has(key)) CUES.set(key, [String(id), sc.id, t]); }   // core.js cue()
  };
  if (obj.update) obj.update(S);
  if (obj.scene) { renderer.render(obj.scene, obj.camera); ctx.drawImage(glc, 0, 0); } else bg2d();
  if (obj.draw) obj.draw(ctx, S);
  const lab = LABELS[sc.id];
  if (PORTRAIT) {
    // Label and captions inside the safe area; no progress bar (the platform draws its own over the bottom of the frame).
    if (lab) chip(ctx, lab, SAFE.x, SAFE.y + 46, '#ffffff', eo(seg(t, .2, .7)), 36);
    caption(sc, t, obj.captionTop);
  } else {
    if (lab) chip(ctx, lab, 60, 92, '#ffffff', eo(seg(t, .2, .7)), 28);
    subtitle(sc, t);
    rrect(ctx, 0, H - 6, Math.round(W * T / TOTAL), 6, 0, C.green, null, 0, .9);   // whole pixels: an anti-aliased tip can differ by render order
  }
  // Portrait: the very first frame is what a feed shows, so the video does not open on black; cuts are quicker too.
  const fade = PORTRAIT ? Math.max(i === 0 ? 0 : 1 - seg(t, 0, .2), seg(t, sc.dur - .2, sc.dur))
    : Math.max(i === 0 ? 1 - seg(t, 0, .6) : 1 - seg(t, 0, .35), seg(t, sc.dur - .3, sc.dur));
  if (fade > 0) { ctx.save(); ctx.globalAlpha = fade; ctx.fillStyle = '#000'; ctx.fillRect(0, 0, W, H); ctx.restore(); }
  // steady through the cuts between scenes, but it goes out with the picture at the very end of the video
  if (BRAND) brandMark(i === TIMING.length - 1 ? 1 - seg(t, sc.dur - .2, sc.dur) : 1);
}
// The channel's logo and name, centred just above the safe area (or just under it): steady through every cut, like a
// watermark, and fading out with the last frames of the video. It is the channel's, not the paper's: it is not recorded as text of the short, so the claim and
// safe-area checks do not see it. Above the safe area the middle of the frame is free of platform UI (its icons sit in
// the corners); under the safe area the platform writes the channel's name itself, so "top" is the default.
function brandMark(k = 1) {
  if (k <= 0) return;
  const size = BRAND.size, fs = Math.round(size * .5), gap = BRAND.img && BRAND.name ? Math.round(size * .26) : 0;   // "size" in brand.json: the logo's diameter (48-160 px, default 100); the name is half as tall
  ctx.save(); ctx.font = `700 ${fs}px ${FONT}`; const tw = BRAND.name ? ctx.measureText(BRAND.name).width : 0; ctx.restore();
  const w = (BRAND.img ? size : 0) + gap + tw, x0 = W / 2 - w / 2, cy = BRAND.position === 'bottom' ? SAFE.y + SAFE.h + 22 + size / 2 : SAFE.y - 22 - size / 2;
  const was = REC; REC = false;
  if (BRAND.img) { ctx.save(); ctx.globalAlpha = .95 * k; ctx.beginPath(); ctx.arc(x0 + size / 2, cy, size / 2, 0, 6.2832); ctx.clip(); ctx.drawImage(BRAND.img, x0, cy - size / 2, size, size); ctx.restore(); }
  if (BRAND.name) txt(ctx, BRAND.name, x0 + (BRAND.img ? size + gap : 0), cy + fs * .35, { size: fs, weight: 700, color: '#ffffff', alpha: .9 * k });
  REC = was;
}
window.renderAt = renderAt;

// Frame sink: POST each JPEG frame to the job server (scripts/serve.mjs).
// toBlob snapshots the canvas when called, so the next frame renders while up to `depth` earlier ones encode and upload.
window.capture = async function (f0, f1, q = 0.9, depth = 4) {
  const send = async f => {
    const blob = await new Promise(r => out.toBlob(r, 'image/jpeg', q));
    if (!blob) throw new Error(`frame ${f}: canvas.toBlob returned nothing`);
    const res = await fetch(`/frame/${encodeURIComponent(JOB)}/${f}`, { method: 'POST', body: blob });
    if (!res.ok) throw new Error(`frame ${f}: server answered ${res.status}`);
  };
  const busy = new Set();
  for (let f = f0; f < f1; f++) {
    renderAt(f / FPS);
    if (PORTRAIT && f % FPS === 0) measureFill(f / FPS);
    const p = send(f).then(() => busy.delete(p));
    busy.add(p);
    if (busy.size >= depth) await Promise.race(busy);
    window.__done = f;
  }
  await Promise.all(busy);
  return f1;
};
window.gpuInfo = () => {
  const gl = glc.getContext('webgl2') || glc.getContext('webgl'), ext = gl && gl.getExtension('WEBGL_debug_renderer_info');
  return gl ? (ext ? gl.getParameter(ext.UNMASKED_RENDERER_WEBGL) : gl.getParameter(gl.RENDERER)) : null;
};
// Contact sheet of given times (data URL), for quick visual QA.
// `safe: true` draws the portrait safe area on every tile: red = covered by platform UI, yellow = SAFE, cyan = the 4:5 feed crop.
window.sheet = (Ts, cols = 2, w = 960, { safe = false } = {}) => {
  const h = Math.round(w * H / W), c = document.createElement('canvas');
  c.width = w * cols; c.height = h * Math.ceil(Ts.length / cols); const g = c.getContext('2d');
  Ts.forEach((T, i) => {
    renderAt(T); g.drawImage(out, (i % cols) * w, Math.floor(i / cols) * h, w, h);
    if (safe) {
      const k = w / W, ox = (i % cols) * w, oy = Math.floor(i / cols) * h, R = (r, f) => f(ox + r.x * k, oy + r.y * k, r.w * k, r.h * k);
      g.save(); g.beginPath(); g.rect(ox, oy, w, h); R(SAFE, (x, y, a, b) => g.rect(x, y, a, b)); g.fillStyle = 'rgba(255,40,40,.28)'; g.fill('evenodd');
      g.lineWidth = 2; g.strokeStyle = '#00e5ff'; R(FEED, (x, y, a, b) => g.strokeRect(x, y, a, b));
      g.lineWidth = 3; g.strokeStyle = '#ffe600'; R(SAFE, (x, y, a, b) => g.strokeRect(x, y, a, b)); g.restore();
    }
    REC = false; g.fillStyle = '#ff0'; g.font = '22px sans-serif'; g.fillText(T.toFixed(1) + 's', (i % cols) * w + 10, Math.floor(i / cols) * h + h - 12); REC = true;
  });
  return c.toDataURL('image/jpeg', .82);
};
// Render every `step`-th frame without encoding and return the on-screen strings (fast text audit).
window.scanText = (step = 3) => { SEEN.clear(); CUES.clear(); for (let f = 0; f < window.NFRAMES; f += step) { renderAt(f / FPS); if (PORTRAIT && f % (step * 5) === 0) measureFill(f / FPS); } return window.onscreenText(); };
// Pops: a part of the picture that is still, changes completely from one frame to the next, and is still again, with
// nothing changing right next to it before or after (a bar growing or a line being drawn changes its neighbours: that
// is motion, not a pop). Read at quarter size, captions, the label chip and the progress bar left out.
window.scanPops = (opt = {}) => {
  const k = 4, w = W / k, h = H / k, n = w * h, JUMP = opt.jump || 60, STILL = opt.still || 12, MIN = opt.min || 24;
  const c = document.createElement('canvas'); c.width = w; c.height = h; const g = c.getContext('2d', { willReadFrequently: true });
  const top = PORTRAIT ? 0 : Math.round(130 / k), bottom = Math.round((PORTRAIT ? SAFE.y + SAFE.h - CAPTION_BAND : 870) / k);
  const lum = () => { g.drawImage(out, 0, 0, w, h); const d = g.getImageData(0, 0, w, h).data, L = new Uint8Array(n); for (let i = 0, j = 0; j < n; i += 4, j++) L[j] = (d[i] * 77 + d[i + 1] * 150 + d[i + 2] * 29) >> 8; return L; };
  const buf = [], found = [], mask = new Uint8Array(n);
  const was = REC; REC = false;
  for (let f = 0; f < window.NFRAMES; f++) {
    const T = f / FPS; renderAt(T);
    buf.push({ id: CUR, t: CURT, L: lum() }); if (buf.length > 7) buf.shift();
    if (buf.length < 7) continue;
    const [b0, b1, b2, b3, b4, b5, b6] = buf, sc = TIMING.find(s => s.id === b3.id);
    if (buf.some(b => b.id !== b3.id) || b0.t < .6 || b6.t > sc.dur - .4) continue;
    let cnt = 0, x0 = w, y0 = h, x1 = 0, y1 = 0, fromBg = 0, toBg = 0; mask.fill(0);
    // the background: the most common brightness of the frame before
    const hist = new Uint32Array(64); for (let p = top * w; p < bottom * w; p += 3) hist[b2.L[p] >> 2]++;
    const bg = (hist.indexOf(Math.max(...hist)) << 2) + 2;
    for (let y = top; y < bottom; y++) for (let x = 0, p = y * w; x < w; x++, p++) {
      const v = b3.L[p], u = b2.L[p];
      if (Math.abs(v - u) < JUMP) continue;
      if (Math.abs(u - b0.L[p]) >= STILL || Math.abs(u - b1.L[p]) >= STILL || Math.abs(v - b4.L[p]) >= STILL || Math.abs(v - b6.L[p]) >= STILL) continue;
      mask[p] = 1; cnt++; if (x < x0) x0 = x; if (x > x1) x1 = x; if (y < y0) y0 = y; if (y > y1) y1 = y;
      if (Math.abs(u - bg) < 10) fromBg++; if (Math.abs(v - bg) < 10) toBg++;
    }
    if (cnt < MIN) continue;
    // the ring of pixels around what jumped: if it moves too (before or after), the jump is the edge of something moving
    let ring = 0, moved = 0;
    for (let y = Math.max(top, y0 - 2); y <= Math.min(bottom - 1, y1 + 2); y++) for (let x = Math.max(0, x0 - 2); x <= Math.min(w - 1, x1 + 2); x++) {
      const p = y * w + x; if (mask[p]) continue;
      let near = false; for (let dy = -2; dy <= 2 && !near; dy++) for (let dx = -2; dx <= 2; dx++) { const q = p + dy * w + dx; if (q >= 0 && q < n && mask[q]) { near = true; break; } }
      if (!near) continue; ring++;
      if (Math.abs(b6.L[p] - b3.L[p]) >= JUMP || Math.abs(b2.L[p] - b0.L[p]) >= JUMP) moved++;
    }
    if (moved > ring * (opt.cont || .15)) continue;
    const last = found[found.length - 1], at = Math.round((b3.t) * 100) / 100, box = [x0 * k, y0 * k, (x1 - x0 + 1) * k, (y1 - y0 + 1) * k];
    const r2 = v => Math.round(100 * v) / 100;
    if (last && last.scene === b3.id && at - last.t < .3) { last.px += cnt * k * k; continue; }
    // from_bg: share that was empty background before (something appears), to_bg: share that is background after (it vanishes)
    found.push({ scene: b3.id, t: at, px: cnt * k * k, box, moved: ring ? r2(moved / ring) : 0, from_bg: r2(fromBg / cnt), to_bg: r2(toBg / cnt) });
  }
  REC = was; return found;
};
const postText = (mode, items) => VARIANT !== 'shorts' ? Promise.resolve() : fetch(`/text/${encodeURIComponent(JOB)}`, { method: 'POST', body: JSON.stringify({ mode, items, ...(window.textAudit() || {}), ...(CUES.size ? { cues: window.cues() } : {}) }) });
window.READY = true;

// Self-driving capture mode: any browser (Playwright, Aside tab, Chrome) can render the job.
if (params.get('capture') === '1') {
  const q = parseFloat(params.get('q') || '0.9');
  (async () => {
    try {
      for (let f = 0; f < window.NFRAMES; f += 150) await window.capture(f, Math.min(window.NFRAMES, f + 150), q);
      await postText('render', window.onscreenText());
      const res = await fetch(`/done/${encodeURIComponent(JOB)}?frames=${window.NFRAMES}`, { method: 'POST' });
      if (!res.ok) throw new Error(`done: server answered ${res.status}`);
      window.CAPTURE_DONE = true;
    } catch (e) { window.reportFailure('capture: ' + e.message); }
  })();
} else if (params.get('scan') === '1') {
  postText('scan', window.scanText(parseInt(params.get('step') || '3', 10))).then(() => { window.SCAN_DONE = true; document.title = 'scan done'; });
} else {
  renderAt(parseFloat(params.get('t') || '1.5'));
}
