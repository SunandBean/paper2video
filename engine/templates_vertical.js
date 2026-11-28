// Portrait (9:16) scene templates for shorts. Each returns a scene object { draw(ctx, S) } like the templates in
// templates.js, and is called from a short's scenes.js.
//
// A short is full bleed. On a 1080x1920 frame platform UI (YouTube Shorts, Instagram Reels) covers the top 288 px, the
// bottom 480 px, the left 48 px and the right 192 px (engine/format.mjs), so everything a viewer must READ (text,
// numbers, captions) stays inside SAFE = 840x1152 at (48, 288). Everything else (backgrounds, paper figures, charts,
// animation) fills the whole frame: a template that only draws inside SAFE leaves the rest of a phone screen empty.
//
//   y    0..288    picture only
//   y  288..1208   ZONE: text and numbers (x 48..888, centre x = 468, not the frame centre 540)
//   y 1208..1440   caption band (engine/main.js draws the captions there)
//   y 1440..1920   picture only: figures, columns and animation carry on down to the bottom edge
//
// Charts use the frame as their axis: columns stand on the bottom edge and only their labels sit in ZONE.
// Paper figures cover their part of the frame; whatever in them carries the point is kept inside SAFE.
// Text sizes follow phone legibility: a 1080 px frame is shown about 390-430 pt wide, so 36 px (13-14 pt) is the floor
// for notes and credits and 40 px and up is used for everything else.
// Numbers are never animated as counting digits: every string drawn is checked against claims.json.
import { W, H, C, ACCENT, FONT, SAFE, CAPTION_BAND, clamp, lerp, ease, eo, seg, rng, txt, rrect, panel, chip } from '/engine/core.js';

export const ZONE = { x: SAFE.x, y: SAFE.y, w: SAFE.w, h: SAFE.h - CAPTION_BAND, cx: SAFE.x + SAFE.w / 2 };
export const FRAME = { x: 0, y: 0, w: W, h: H };
// Where figureCompare puts the middle of its captions by default: the two images then get the same room in SAFE.
export const SEAM = Math.round(SAFE.y + SAFE.h / 2 - 5);

const need = (ok, msg) => { if (!ok) throw new Error(`template input: ${msg}`); };
const font = (ctx, size, weight) => { ctx.font = `${weight} ${size}px ${FONT}`; };
const rgb = hex => [1, 3, 5].map(i => parseInt(hex.slice(i, i + 2), 16));
export const rgba = (hex, a) => `rgba(${rgb(hex).join(',')},${a})`;
// `hex` laid over the background colour with weight k (0 = background, 1 = the colour).
export const tint = (hex, k) => { const a = rgb(C.bg), b = rgb(hex); return `rgb(${a.map((v, i) => Math.round(lerp(v, b[i], k))).join(',')})`; };
// Greedy word wrap; a word wider than the line is split by character (CJK runs, long tokens).
export function lines(ctx, s, maxW, size, weight = 600) {
  ctx.save(); font(ctx, size, weight);
  const words = String(s).split(' ').flatMap(w => {
    if (ctx.measureText(w).width <= maxW) return [w];
    const parts = []; let p = '';
    for (const ch of Array.from(w)) { if (p && ctx.measureText(p + ch).width > maxW) { parts.push(p); p = ch; } else p += ch; }
    return p ? [...parts, p] : parts;
  });
  const out = []; let cur = '';
  for (const w of words) { const t = cur ? cur + ' ' + w : w; if (ctx.measureText(t).width > maxW && cur) { out.push(cur); cur = w; } else cur = t; }
  if (cur) out.push(cur);
  ctx.restore(); return out;
}
// Largest size from `max` down to `min` at which `s` wraps into at most `maxLines` lines of width maxW.
export function fit(ctx, s, maxW, max, min, weight, maxLines = 1) {
  for (let size = max; size > min; size -= 2) if (lines(ctx, s, maxW, size, weight).length <= maxLines) return size;
  return min;
}
const width = (ctx, s, size, weight) => { ctx.save(); font(ctx, size, weight); const w = ctx.measureText(s).width; ctx.restore(); return w; };
// Draw wrapped text; returns the y just below the last line. align: 'left' (x = left edge) or 'center' (x = centre).
export function block(ctx, s, x, y, maxW, o) {
  const { size, weight = 600, lh = 1.22, align = 'left' } = o;
  const ls = lines(ctx, s, maxW, size, weight);
  ls.forEach((l, i) => txt(ctx, l, x, y + size * .82 + i * size * lh, { ...o, size, weight, align }));
  return y + ls.length * size * lh;
}
// Text on a dark rounded plate, readable over a picture. (x, y) is the plate's top left; returns its width.
export function pill(ctx, s, x, y, { size = 36, weight = 700, color = C.white, bg = 'rgba(8,12,18,.78)', alpha = 1, align = 'left' } = {}) {
  if (alpha <= 0) return 0;
  const w = width(ctx, s, size, weight) + size * .9, h = size * 1.42, x0 = align === 'right' ? x - w : align === 'center' ? x - w / 2 : x;
  rrect(ctx, x0, y, w, h, h * .32, bg, null, 0, alpha);
  txt(ctx, s, x0 + size * .45, y + size * 1.04, { size, weight, color, alpha });
  return w;
}
export const tagChip = (ctx, tag, a = 1) => (tag ? chip(ctx, tag, ZONE.x + 4, ZONE.y + 48, '#ffffff', a, 36) : 0);   // returns the chip's width

// ---------- full-frame layers (no text) ----------
// Animated backdrop that fills the frame: a colour wash, two slow glows, a perspective floor that scrolls in the
// bottom third and motes that rise through the frame. Scenes without a figure or chart behind them use it so that the
// strips above and below the safe area are never flat.
const MOTES = (() => { const r = rng(71); return Array.from({ length: 64 }, () => ({ x: r() * W, y: r() * (H + 200), v: 26 + r() * 60, s: 2 + r() * 6, p: r() * 6.28, a: .10 + r() * .32 })); })();
export function ambient(ctx, t, color = ACCENT, a = 1) {
  if (a <= 0) return;
  ctx.save(); ctx.globalAlpha = a;
  const g = ctx.createLinearGradient(0, 0, 0, H);
  g.addColorStop(0, tint(color, .22)); g.addColorStop(.34, tint(color, .08)); g.addColorStop(.6, tint(color, .10)); g.addColorStop(1, tint(color, .32));
  ctx.fillStyle = g; ctx.fillRect(0, 0, W, H);
  for (const [cx, cy, r, k, sp, ph] of [[.16, .07, 780, .30, .13, 0], [.86, .84, 940, .34, .09, 2.1]]) {
    const x = W * cx + Math.sin(t * sp + ph) * 140, y = H * cy + Math.cos(t * sp * .8 + ph) * 100, rg = ctx.createRadialGradient(x, y, 0, x, y, r);
    rg.addColorStop(0, rgba(color, k)); rg.addColorStop(1, rgba(color, 0)); ctx.fillStyle = rg; ctx.fillRect(0, 0, W, H);
  }
  // floor: lines to a vanishing point at the top of the bottom strip, cross lines scrolling toward the viewer
  const hy = SAFE.y + SAFE.h + 40, vx = W * .5;
  ctx.strokeStyle = color; ctx.lineWidth = 2;
  for (let i = -9; i <= 9; i++) { ctx.globalAlpha = a * .20; ctx.beginPath(); ctx.moveTo(vx + i * 14, hy); ctx.lineTo(vx + i * 260, H); ctx.stroke(); }
  for (let i = 0; i < 9; i++) { const u = (i + (t * .22) % 1) / 9, y = hy + (H - hy) * u * u; ctx.globalAlpha = a * (.06 + .30 * u); ctx.beginPath(); ctx.moveTo(0, y); ctx.lineTo(W, y); ctx.stroke(); }
  ctx.fillStyle = color;
  for (const m of MOTES) {
    const y = H + 60 - ((m.y + t * m.v) % (H + 120)), x = m.x + Math.sin(t * .5 + m.p) * 34;
    ctx.globalAlpha = a * m.a; ctx.beginPath(); ctx.arc(x, y, m.s, 0, 6.2832); ctx.fill();
  }
  ctx.restore();
}

// ---------- 3D scenes of the full video, reused in a short ----------
// A scene the full video built for 16:9 shows in a 9:16 frame only the middle third of its picture, at the same
// scale. portraitView() sets a perspective camera so that a chosen share of the 16:9 picture's width is visible and
// its centre lands where the short wants it. camera: a THREE.PerspectiveCamera; fov: the vertical field of view
// the scene was designed with (degrees); width: the share of the 16:9 picture's width that fits the frame (1 = all
// of it, as a band 608 px high; 0.32 = the full video's scale, sides cut off); at: where the centre of that picture
// lands, as a share of the frame height from the top (0.5 = the middle). The view above and below the 16:9 picture
// is more of the same 3D scene, so the frame stays full.
export function portraitView(camera, { fov = 45, width = .6, at = .5 } = {}) {
  const t = Math.tan(fov * Math.PI / 360) * (16 / 9) * clamp(width, .2, 1) / (W / H);   // tan of half the vertical view the frame needs
  const Hf = 2 * Math.max(at, 1 - at) * H;                                              // a taller virtual frame centred on the picture's centre
  camera.fov = Math.atan(t * Hf / H) * 360 / Math.PI; camera.aspect = W / Hf;
  camera.setViewOffset(W, Hf, 0, Hf / 2 - at * H, W, H);                                // also replaces a view offset the 16:9 scene set
  camera.updateProjectionMatrix();
}
// reuse3D(obj, opts) wraps what a factory of the job's own scenes.js returns ({ scene, camera, update }) for a short:
// the 3D scene and its animation are kept, the camera is reframed every frame with portraitView(), and the 16:9
// overlay of the full video is dropped (its text was laid out for 1920x1080). overlay(ctx, S): what the short draws
// on top (tag, labels: text inside ZONE). S.P(k) counts the short's sentences, so a scene whose animation follows
// sentences needs the short's scene to have as many. Import the job's scenes by URL:
//   import * as full from '/jobs/<id>/scenes.js';
//   export const hook = () => reuse3D(full.rig(), { fov: 40, width: .7, at: .42, overlay(ctx, S) { tagChip(ctx, TAG); } });
// glow, color: the short's animated backdrop is added over the scene as light (default on).
export function reuse3D(obj, { fov = null, width = .6, at = .5, overlay = null, captionTop, glow = true, color = ACCENT } = {}) {
  need(obj && obj.scene && obj.camera && obj.camera.isPerspectiveCamera, 'reuse3D needs a factory result with a 3D scene and a perspective camera (2D scenes of the full video are laid out for 16:9: draw them again for the short)');
  let design = fov ?? obj.camera.fov, set = null;
  return {
    scene: obj.scene, camera: obj.camera, ...(captionTop !== undefined ? { captionTop } : {}),
    update(S) {
      if (obj.update) obj.update(S);
      if (fov === null && set !== null && obj.camera.fov !== set) design = obj.camera.fov;   // the scene animates its own field of view
      portraitView(obj.camera, { fov: design, width, at }); set = obj.camera.fov;
    },
    draw(ctx, S) {
      // a 3D scene sits on the flat background colour: the short's backdrop is added as light, so the frame is full
      // to the edges and the scene stays visible through it (glow: false leaves the scene as it is)
      if (glow) { ctx.save(); ctx.globalCompositeOperation = 'lighter'; ambient(ctx, S.t, color, .8); ctx.restore(); }
      if (overlay) overlay(ctx, S);
    }
  };
}

// ---------- paper figures ----------
// Images of the paper come only through the job's figures.json (references/shorts.md, "Paper figures"): this loads the
// figures the short's script.json cites ("short": { "figures": { "<sentence>": ["<id>", ...] } }) and returns
// { id: canvas }. A figure the PDF stores upside down ("flip": "v") is turned upright here. Use with top-level await:
//   const FIG = await loadFigures();
export async function loadFigures() {
  const job = new URLSearchParams(location.search).get('job') || '', parent = job.split('/shorts/')[0];
  const get = async u => { const r = await fetch(u, { cache: 'no-store' }); if (!r.ok) throw new Error(`cannot read ${u} (HTTP ${r.status})`); return r.json(); };
  const cited = new Set(Object.values(((await get(`/jobs/${job}/script.json`)).short || {}).figures || {}).flat());
  if (!cited.size) return {};
  const reg = (await get(`/jobs/${parent}/figures.json`)).figures || [], out = {};
  for (const id of cited) {
    const f = reg.find(x => x.id === id); if (!f) throw new Error(`figure "${id}" is not in ${parent}/figures.json`);
    const img = new Image(); img.src = `/jobs/${parent}/${f.file}`;
    try { await img.decode(); } catch { throw new Error(`cannot load figure "${id}" (${f.file})`); }
    const c = document.createElement('canvas'); c.width = img.naturalWidth; c.height = img.naturalHeight;
    const g = c.getContext('2d'); if (f.flip === 'v') { g.translate(0, c.height); g.scale(1, -1); }
    g.drawImage(img, 0, 0); c.figureId = id; out[id] = c;
  }
  return out;
}
// A dim, blurred copy of an image (made once), used behind the sharp one where it does not reach the frame edge.
const SOFT = new WeakMap();
function soft(img) {
  if (!SOFT.has(img)) {
    const c = document.createElement('canvas'); c.width = 135; c.height = Math.max(1, Math.round(135 * img.height / img.width));
    const g = c.getContext('2d'); g.filter = 'blur(5px) brightness(.5) saturate(.9)'; g.drawImage(img, -8, -8, c.width + 16, c.height + 16);
    SOFT.set(img, c);
  }
  return SOFT.get(img);
}
// Draw `img` in rect r (clipped): its point `focus` ([0..1, 0..1] of the image) lands on the frame point `at` ([x, y]
// in px), and the image is `zoom` frame widths wide. An image that is at least as large as the rect always covers
// it: it is moved just far enough that no edge of the rect is left bare, so `focus` lands as near to `at` as that
// allows. Only where the image is smaller than the rect does a dim blurred copy fill in.
// Returns the placement { x, y, w, h } so marks can be put on image points.
export function place(ctx, img, r, { focus = [.5, .5], at = [r.x + r.w / 2, r.y + r.h / 2], zoom = 1, alpha = 1, fit = 'cover' } = {}) {
  const scaled = w => { if (img.figureId) { const m = (globalThis.__p2vScale ||= {}), k = Math.round(w / img.width * 100) / 100; if (!m[img.figureId] || k > m[img.figureId].scale) m[img.figureId] = { scale: k, stored: img.width, drawn: Math.round(w) }; } };
  if (fit === 'contain') {   // the whole image inside r, centred, nothing cut off: a plot or a diagram is read whole
    const k = Math.min(r.w / img.width, r.h / img.height), w = img.width * k, h = img.height * k, x = r.x + (r.w - w) / 2, y = r.y + (r.h - h) / 2;
    if (alpha > 0) { ctx.save(); ctx.globalAlpha = alpha; ctx.imageSmoothingEnabled = true; ctx.imageSmoothingQuality = 'high'; ctx.drawImage(img, x, y, w, h); ctx.restore(); scaled(w); }
    return { x, y, w, h };
  }
  let w = W * zoom, h = w * img.height / img.width;
  const grow = Math.max(1, r.w / w, r.h / h); w *= grow; h *= grow;   // a wide image in a tall rect is enlarged until it covers it
  let x = at[0] - focus[0] * w, y = at[1] - focus[1] * h;
  if (w >= r.w) x = clamp(x, r.x + r.w - w, r.x);
  if (h >= r.h) y = clamp(y, r.y + r.h - h, r.y);
  if (alpha > 0) {
    ctx.save(); ctx.globalAlpha = alpha; ctx.beginPath(); ctx.rect(r.x, r.y, r.w, r.h); ctx.clip();
    ctx.imageSmoothingEnabled = true; ctx.imageSmoothingQuality = 'high';
    if (x > r.x || y > r.y || x + w < r.x + r.w || y + h < r.y + r.h) { const s = soft(img), k = Math.max(r.w / s.width, r.h / s.height); ctx.drawImage(s, r.x + (r.w - s.width * k) / 2, r.y + (r.h - s.height * k) / 2, s.width * k, s.height * k); }
    ctx.drawImage(img, x, y, w, h); ctx.restore();
    if (alpha >= .99) (globalThis.__p2vCover ||= []).push({ x: r.x, y: r.y, w: r.w, h: r.h });   // engine/main.js: this rect holds a picture, however dark
    scaled(w);   // how far the image is enlarged (drawn width over stored width): a small panel blown up looks soft on a phone
  }
  return { x, y, w, h };
}

// Two paper images compared on the whole frame, one above the other, with the captions between them. `seam` is the
// middle of the caption band: `top` covers the frame above it, `bottom` the frame below it, down to the bottom edge.
// From the top of SAFE down: the tag (paper name) with an optional `aside` at the end of its row, the label of the
// upper image, the upper image's point of interest, the captions, the label of the lower image, the lower image's
// point of interest, then the figure note and the credit at the bottom of SAFE. Every label sits on the image it names.
// Each side: { frames: [canvas, ...] (two frames cross-fade: a "before" and an "after"), swap: S => 0..1 (how far the
// second frame has replaced the first; default: early in sentence 1), focus: [fx, fy] the image point that carries
// the point, at: [x, y] where it lands on the frame (default: the middle of the room its side has), zoom (multiplies
// the common zoom), label, verdict: { text, color, at, from } a second chip from sentence `at` on ("fail", "success";
// from 0..1 delays it within that sentence), ring: { at: [fx, fy], rx, ry, from, delay } an outline around an image
// region from sentence `from` on (delay 0..1: how far into that sentence) }.
// zoom: image width in frame widths at the start; push: how much it grows over the scene (a slow push-in).
// note and credit are required: the figure note ("selected example (paper Fig. 1) · cropped") and the credit
// ("K. Kim, arXiv 2610.35607 · CC BY 4.0"). heading: an optional box of up to two lines under the upper label from
// sentence headingAt on. labelInTagRow: true puts the upper label next to the tag instead of under it (a short label),
// which leaves the upper image more room. All text stays in SAFE; the images run to the frame edges.
export function figureCompare({ top, bottom, seam = SEAM, zoom = 1.18, push = .05, tag = '', aside = '', labelInTagRow = false, note, credit, heading = '', headingAt = 0, color = ACCENT }) {
  for (const [k, p] of [['top', top], ['bottom', bottom]]) need(p && Array.isArray(p.frames) && p.frames.length >= 1 && p.frames.length <= 2 && String(p.label ?? '').trim(), `figureCompare ${k} needs frames (1 or 2) and a label`);
  need(String(note ?? '').trim() && String(credit ?? '').trim(), 'figureCompare needs note and credit (a paper figure is shown with its source, license and changes)');
  const inRow = labelInTagRow && tag, half = CAPTION_BAND / 2, row = 58, yTop = SAFE.y + (tag ? 62 : 6), yBottom = seam + half + 8, yNote = SAFE.y + SAFE.h - 112;
  const roomTop = inRow ? yTop + 8 : yTop + row;   // where the upper image's own room starts
  need(seam - half - roomTop >= 200 && yNote - (yBottom + row) >= 200, 'figureCompare: the seam must leave both images at least 200 px between their label and the captions or the small print');
  const side = (ctx, S, p, r, at0, z) => {
    const sw = p.frames.length > 1 ? clamp(p.swap ? p.swap(S) : eo(S.P(1, .05, .3))) : 0, o = { focus: p.focus || [.5, .5], at: p.at || at0, zoom: (p.zoom || 1) * z };
    const box = place(ctx, p.frames[0], r, o);
    if (sw > 0) place(ctx, p.frames[1], r, { ...o, alpha: sw });
    if (p.ring) {
      const d = p.ring.delay ?? 0, a = eo(S.P(p.ring.from ?? 0, d, d + .2)); if (a > 0) {
        ctx.save(); ctx.beginPath(); ctx.rect(r.x, r.y, r.w, r.h); ctx.clip(); ctx.globalAlpha = a; ctx.strokeStyle = p.ring.color || C.yellow; ctx.lineWidth = 9; ctx.setLineDash([26, 16]); ctx.lineDashOffset = -S.t * 40;
        ctx.beginPath(); ctx.ellipse(box.x + p.ring.at[0] * box.w, box.y + p.ring.at[1] * box.h, p.ring.rx * box.w * (1.25 - .25 * a), p.ring.ry * box.h * (1.25 - .25 * a), 0, 0, 6.2832); ctx.stroke(); ctx.restore();
      }
    }
  };
  // the label of a side, and its verdict once that sentence starts
  const label = (ctx, S, p, y, x = SAFE.x + 6) => {
    const w = pill(ctx, p.label, x, y, { size: 40, weight: 800 });   // no fade-in: frame 0 already says what the picture is
    const full = x + width(ctx, p.label, 40, 800) + 36 + (p.verdict ? 12 + width(ctx, p.verdict.text, 40, 800) + 36 : 0);
    need(full <= SAFE.x + SAFE.w, `figureCompare: the label "${p.label}" does not fit its row (shorten it)`);
    if (p.verdict) { const f = p.verdict.from ?? 0, va = eo(S.P(p.verdict.at ?? 1, f, f + .15)); pill(ctx, p.verdict.text, x + w + 12, y, { size: 40, weight: 800, color: '#0b0f14', bg: p.verdict.color || color, alpha: va }); }
  };
  return {
    captionTop: seam - half,   // engine/main.js draws this scene's captions here, between the two images
    draw(ctx, S) {
      const z = zoom * (1 + push * ease(clamp(S.t / S.dur)));
      side(ctx, S, top, { x: 0, y: 0, w: W, h: seam }, [W / 2, (roomTop + seam - half) / 2], z);
      side(ctx, S, bottom, { x: 0, y: seam, w: W, h: H - seam }, [W / 2, (yBottom + row + yNote) / 2], z);
      rrect(ctx, 0, seam - 4, W, 8, 0, C.bg, null, 0, 1);
      const tw = tagChip(ctx, tag);
      if (aside) pill(ctx, aside, SAFE.x + SAFE.w - 6, SAFE.y + 6, { size: 36, weight: 600, color: '#dfe6ee', align: 'right' });
      if (inRow) label(ctx, S, top, SAFE.y + 8, SAFE.x + 4 + tw + 12); else label(ctx, S, top, yTop);
      if (heading) {
        const ha = eo(S.P(headingAt, 0, .2)), hs = fit(ctx, heading, SAFE.w - 60, 42, 36, 700, 2), ls = lines(ctx, heading, SAFE.w - 60, hs, 700);
        need(ls.length <= 2, 'figureCompare: the heading needs more than 2 lines (shorten it)');
        rrect(ctx, SAFE.x + 6, roomTop + 4, SAFE.w - 12, ls.length * hs * 1.22 + 24, 16, 'rgba(8,12,18,.78)', null, 0, ha);
        block(ctx, heading, SAFE.x + 28, roomTop + 15, SAFE.w - 60, { size: hs, weight: 700, alpha: ha });
      }
      label(ctx, S, bottom, yBottom);
      // the small print sits at the bottom of the safe area, on the lower image
      [note, credit].forEach((s, i) => {
        need(lines(ctx, s, SAFE.w - 44, 36, 600).length === 1, `figureCompare: "${s}" is ${Math.round(width(ctx, s, 36, 600))} px wide; one line holds ${SAFE.w - 44} px, about 45 characters (shorten it)`);
        pill(ctx, s, SAFE.x + 6, yNote + i * 56, { size: 36, weight: 600, color: '#dfe6ee' });   // on screen from frame 0, like the labels
      });
    }
  };
}

// One paper figure shown whole: a plot or a diagram is read as a whole (axes, legend, title), so it is not cropped to
// cover the frame the way figureCompare crops photos. The figure sits on a plate inside ZONE, as wide as the safe
// area, and the same figure, enlarged and dimmed, fills the frame behind it. frames: 1-3 of { img, label, at, marks }
// shown one after another in the same place (`at` = the sentence that brings a frame in; default: its index);
// label: what the figure is, in the paper's words; marks: [{ at: [fx, fy], rx, ry, from, delay, color }] dashed rings
// around a region of the image (fractions of its width and height) from sentence `from` on. note and credit as in
// figureCompare (one line each, on screen from frame 0); plate: the colour behind the figure (most plots: white).
// Under the captions the frame shows a close-up of the same figure, around its first mark (or its middle), so the
// lower frame is not left to the backdrop; a frame's `close: [fx, fy]` aims it elsewhere (at the data, never at a
// title or a legend). below: an image (another panel of the figure) is shown there whole instead; below: false
// leaves the strip to the backdrop.
export function figurePanel({ frames = [], tag = '', note, credit, plate = '#ffffff', color = ACCENT, below = true }) {
  need(frames.length >= 1 && frames.length <= 3 && frames.every(f => f && f.img && String(f.label ?? '').trim()), 'figurePanel needs 1-3 frames { img, label }');
  need(String(note ?? '').trim() && String(credit ?? '').trim(), 'figurePanel needs note and credit (a paper figure is shown with its source, license and changes)');
  const yLabel = SAFE.y + (tag ? 62 : 6), yNote = ZONE.y + ZONE.h - 122, area = { x: ZONE.x, y: yLabel + 68, w: ZONE.w, h: yNote - 14 - (yLabel + 68) };
  return {
    draw(ctx, S) {
      const shown = frames.map((f, i) => (i === 0 ? 1 : eo(S.P(f.at ?? i, 0, .18)))), cur = shown.reduce((m, a, i) => (a > .5 ? i : m), 0);
      // behind: a blurred, dimmed copy of the current figure over the whole frame, drifting slowly (its colours without
      // its text: nothing to read outside the plate), with the short's backdrop added as light
      const bg = soft(frames[cur].img), bk = Math.max(W / bg.width, H / bg.height) * (1.25 + .05 * ease(clamp(S.t / S.dur)));
      ctx.save(); ctx.imageSmoothingEnabled = true; ctx.imageSmoothingQuality = 'high';
      ctx.drawImage(bg, (W - bg.width * bk) / 2 + 30 * Math.sin(S.t * .2), (H - bg.height * bk) / 2, bg.width * bk, bg.height * bk); ctx.restore();
      rrect(ctx, 0, 0, W, H, 0, 'rgba(8,12,18,.45)', null, 0, 1);
      (globalThis.__p2vCover ||= []).push(FRAME);   // the frame holds a picture, dark as it is
      ctx.save(); ctx.globalCompositeOperation = 'lighter'; ambient(ctx, S.t, color, .5); ctx.restore();
      tagChip(ctx, tag);
      frames.forEach((f, i) => {
        const a = i < frames.length - 1 ? shown[i] * (1 - shown[i + 1]) : shown[i]; if (a <= 0) return;
        need(width(ctx, f.label, 40, 800) + 36 <= ZONE.w, `figurePanel: the label "${f.label}" does not fit its row (shorten it)`);
        pill(ctx, f.label, SAFE.x + 6, yLabel, { size: 40, weight: 800, alpha: a });
        const k = Math.min((area.w - 28) / f.img.width, (area.h - 28) / f.img.height), bw = f.img.width * k + 28, bh = f.img.height * k + 28, bx = area.x + (area.w - bw) / 2, by = area.y + (area.h - bh) / 2;
        rrect(ctx, bx, by, bw, bh, 18, plate, null, 0, a);
        const box = place(ctx, f.img, { x: bx + 14, y: by + 14, w: bw - 28, h: bh - 28 }, { fit: 'contain', alpha: a });
        for (const m of f.marks || []) {
          const d = m.delay ?? 0, ma = a * eo(S.P(m.from ?? 0, d, d + .2)); if (ma <= 0) continue;
          ctx.save(); ctx.globalAlpha = ma; ctx.strokeStyle = m.color || '#111111'; ctx.lineWidth = 7; ctx.setLineDash([22, 14]); ctx.lineDashOffset = -S.t * 40;
          ctx.beginPath(); ctx.ellipse(box.x + m.at[0] * box.w, box.y + m.at[1] * box.h, m.rx * box.w * (1.2 - .2 * ma), m.ry * box.h * (1.2 - .2 * ma), 0, 0, 6.2832); ctx.stroke(); ctx.restore();
        }
      });
      // under the captions: a close-up of the current figure (or another panel, whole), on the same plate colour
      if (below) {
        const r = { x: 0, y: SAFE.y + SAFE.h + 18, w: W, h: H - SAFE.y - SAFE.h - 18 }, f = frames[cur], m = (f.marks || [])[0];
        rrect(ctx, r.x, r.y, r.w, r.h + 40, 26, plate, null, 0, 1);
        // The close-up shows lines, dots and bars, not the figure's own text: a plot title cut off at caption size under
        // the safe area reads as a broken word (a verifier sent a short back for it). So it is centred on `close` of the
        // frame, or on the first mark, and by default kept to the middle band of the image, away from the title at the
        // top and the axis label at the bottom.
        const c = f.close || (m ? [m.at[0], clamp(m.at[1], .32, .68)] : [.5, .5]);
        if (below === true) place(ctx, f.img, r, { zoom: 1.7 * (1 + .05 * ease(clamp(S.t / S.dur))), focus: c });
        else place(ctx, below, { x: r.x + 20, y: r.y + 14, w: r.w - 40, h: r.h - 28 }, { fit: 'contain' });
        rrect(ctx, r.x, r.y, r.w, r.h, 0, 'rgba(8,12,18,.22)', null, 0, 1);   // a little dimmer than the plate above: the figure there is the one to read
      }
      [note, credit].forEach((s, i) => {
        need(lines(ctx, s, SAFE.w - 44, 36, 600).length === 1, `figurePanel: "${s}" is ${Math.round(width(ctx, s, 36, 600))} px wide; one line holds ${SAFE.w - 44} px, about 45 characters (shorten it)`);
        pill(ctx, s, SAFE.x + 6, yNote + i * 56, { size: 36, weight: 600, color: '#dfe6ee' });
      });
    }
  };
}

// ---------- columns: the frame is the axis ----------
// Columns stand on a floor line (value 0) at FLOOR and grow upward; under the floor each one continues as a dim base
// to the bottom edge of the frame. The floor lies inside the centred 4:5 crop of a feed and above most of the
// platform's rows, so the top of a small column (a fifth of the largest, or less) is still seen: on the bottom edge
// it would end under the UI. The largest column stops just under its
// label. Labels (value as shown, then the name) sit in ZONE: right above a column that reaches up there, otherwise
// docked at the bottom of ZONE with a dotted stem down to the column. rows: [{ label, value, text, color, max }].
// top: the y the labels may start at; grow(i): 0..1 how far column i has grown.
export const FLOOR = Math.round(H * 1595 / 1920);   // 40 px above the lower edge of the 4:5 crop (y 285..1635)
// x, w: the part of ZONE the group takes (default: all of it), for two groups side by side; line: false leaves the
// floor line to another group that already drew it.
export function columns(ctx, S, rows, { top, color = ACCENT, grow = () => 1, x: gx = ZONE.x + 6, w: gw = ZONE.w - 12, line = true }) {
  const n = rows.length, gap = Math.min(20, gw * .05), x0 = gx, cw = (gw - gap * (n - 1)) / n, dock = ZONE.y + ZONE.h - 10, F = FLOOR;
  const max = Math.max(...rows.map(r => r.max || 0), ...rows.map(r => r.value)) || 1;
  const L = rows.map(r => {
    const val = r.text ?? String(r.value), vs = fit(ctx, val, cw - 12, 68, 40, 800), nl = String(r.label).split('\n').flatMap(part => lines(ctx, part, cw - 8, 36, 700));   // "\n" in a label forces a line break
    need(nl.length <= 3 && width(ctx, val, vs, 800) <= cw, `columns: "${r.label}" / "${val}" does not fit a column ${Math.round(cw)} px wide (shorten it or drop a column)`);
    return { val, vs, nl, h: nl.length * 43 + 6 + vs };
  });
  const lh = Math.max(...L.map(l => l.h));
  need(top + lh <= dock, 'columns: no room left for the labels (shorten the text above them)');
  const K = (F - (top + lh + 16)) / max;
  // A column that ends behind the captions has its top hidden by the caption plate and its label docked above it.
  // For a value far below the others (15.4 against 54.5) the frame still says so. When a column that ends above the
  // captions is taller by less than twice that lift, the labels sit side by side and the frame shows equal values (a
  // verifier read 36 against 55 and 58 that way): refused. The plate of a two-line caption covers about 14 px below
  // the band's top to 32 px above its bottom.
  const band = SAFE.y + SAFE.h - CAPTION_BAND, hid = [band + 14, band + CAPTION_BAND - 32], name = r => `"${String(r.label).replace(/\n/g, ' ')}"`;
  rows.forEach((r, i) => {
    const yt = F - r.value * K, lift = yt - 14 - dock;
    if (!(yt > hid[0] && yt < hid[1])) return;
    for (const o of rows) {
      const gap = (o.value - r.value) * K;
      need(!(F - o.value * K <= band && gap < 2 * lift), `columns: ${name(r)} (${L[i].val}) ends behind the captions (its top at y ${Math.round(yt)}; they cover y ${hid[0]}-${hid[1]}), with its label docked ${Math.round(lift)} px above that top, and ${name(o)} is only ${Math.round(gap)} px taller: the two would look alike. Use rowBars (its bars sit above the captions), or shorten the text above the columns until ${name(r)} ends above y ${band}`);
    }
  });
  // the floor line (value 0), across the frame
  if (line) { ctx.save(); ctx.globalAlpha = .9; ctx.fillStyle = '#ffffff'; ctx.fillRect(0, F - 1, W, 5); ctx.restore(); }
  rows.forEach((r, i) => {
    const g = clamp(grow(i)), x = x0 + i * (cw + gap), cx = x + cw / 2, col = r.color || (i === n - 1 ? color : '#6b7686');
    const yTop = F - r.value * K * g, a = eo(seg(g, 0, .25));
    // the base under the floor: dim, the same for every column, so it reads as ground and not as part of the value
    // (a verifier read a base as bright as the column as part of its height: it is kept far dimmer than the column)
    ctx.save(); ctx.globalAlpha = .9; const bg = ctx.createLinearGradient(0, F, 0, H); bg.addColorStop(0, rgba(col, .16)); bg.addColorStop(1, rgba(col, .05));
    ctx.fillStyle = bg; ctx.fillRect(x, F + 4, cw, H - F); ctx.restore();
    if (g > 0 && F - yTop > .5) {
      const gr = ctx.createLinearGradient(0, yTop, 0, F); gr.addColorStop(0, col); gr.addColorStop(1, rgba(col, .62));
      ctx.save(); ctx.globalAlpha = .96; ctx.fillStyle = gr; ctx.beginPath(); ctx.roundRect(x, yTop, cw, F - yTop, [Math.min(18, (F - yTop) / 2), Math.min(18, (F - yTop) / 2), 0, 0]); ctx.fill();
      // a soft highlight travelling up the column
      const hy = F - ((S.t * 240 + i * 170) % (F - yTop + 200)); ctx.globalAlpha = .16; ctx.fillStyle = '#ffffff';
      ctx.beginPath(); ctx.rect(x, Math.max(yTop, hy), cw, Math.max(0, Math.min(46, F - Math.max(yTop, hy)))); ctx.fill(); ctx.restore();
    }
    const bottom = Math.min(yTop - 14, dock), l = L[i];
    if (yTop - 14 > dock + 4) {   // the column ends below ZONE: a stem ties the docked label to it
      ctx.save(); ctx.globalAlpha = a * .8; ctx.strokeStyle = col; ctx.lineWidth = 5; ctx.setLineDash([4, 14]); ctx.lineCap = 'round';
      ctx.beginPath(); ctx.moveTo(cx, bottom + 12); ctx.lineTo(cx, yTop - 10); ctx.stroke(); ctx.restore();
    }
    txt(ctx, l.val, cx, bottom - 4, { size: l.vs, weight: 800, color: col === '#6b7686' ? C.white : col, align: 'center', alpha: a, shadow: true });
    l.nl.forEach((s, j) => txt(ctx, s, cx, bottom - l.vs - 12 - (l.nl.length - 1 - j) * 43, { size: 36, weight: 700, color: '#dfe6ee', align: 'center', alpha: a, shadow: true }));
  });
}

// The payoff: the number the short was heading for, large, with the comparison as columns behind and below it.
// value: the number exactly as the claim states it ("15.4", "67.0"); unit: what follows it in smaller type ("s", "%");
// label: what the number is; qualifier: the paper's conditions for it (benchmark, comparison set, hardware) so they
// stay on screen with the number; rows: 2-4 columns { label, value, text, color } (the hero's own row included);
// race: true grows all columns at one speed, so a smaller value visibly stops first (good for times);
// sentence: the sentence that brings the columns in. The number itself is on screen from the scene's first frame.
// limit: { text, at, color } the condition or limit that goes with the number, shown from sentence `at` (default 1) on
// in a panel under the qualifier (at most two lines of 36 px).
export function payoffCard({ value, unit = '', label, qualifier = '', tag = '', rows = [], race = false, sentence = 0, limit = null, color = ACCENT }) {
  need(String(value ?? '').trim() && String(label ?? '').trim(), 'payoffCard needs value and label');
  need(rows.length >= 2 && rows.length <= 4, 'payoffCard needs 2-4 rows (the comparison the number belongs to)');
  rows.forEach((r, i) => need(String(r.label ?? '').trim() && Number.isFinite(r.value) && r.value >= 0, `payoffCard row ${i} needs a label and a value >= 0`));
  value = String(value);
  return {
    draw(ctx, S) {
      ambient(ctx, S.t, color);
      tagChip(ctx, tag);
      const pop = 1 + .07 * (1 - eo(seg(S.t, 0, .5))), a1 = eo(seg(S.t, .15, .7)), a2 = eo(seg(S.t, .45, 1.1));
      let y = ZONE.y + (tag ? 78 : 8);
      const vs0 = 168, k = Math.min(1, (ZONE.w - 40) / (width(ctx, value, vs0, 800) + (unit ? width(ctx, ' ' + unit, vs0 * .46, 800) : 0))), vs = vs0 * k, us = vs * .46;
      const vw = width(ctx, value, vs, 800), uw = unit ? width(ctx, ' ' + unit, us, 800) : 0, base = y + vs * .78;
      ctx.save(); ctx.translate(ZONE.cx, base); ctx.scale(pop, pop);
      txt(ctx, value, -(vw + uw) / 2, 0, { size: vs, weight: 800, color, shadow: true });
      if (unit) txt(ctx, ' ' + unit, -(vw + uw) / 2 + vw, 0, { size: us, weight: 800, color: C.white, shadow: true });
      ctx.restore();
      const ls = fit(ctx, label, ZONE.w - 40, 52, 42, 800, 2);
      y = block(ctx, label, ZONE.cx, base + 22, ZONE.w - 40, { size: ls, weight: 800, align: 'center', alpha: a1, shadow: true }) + 12;
      if (qualifier) {
        const qs = fit(ctx, qualifier, ZONE.w - 72, 38, 36, 600, 3), n = lines(ctx, qualifier, ZONE.w - 72, qs, 600).length;
        need(n <= 3, 'payoffCard: the qualifier needs more than 3 lines (shorten it)');
        const ph = n * qs * 1.22 + 28;
        panel(ctx, ZONE.x + 4, y, ZONE.w - 8, ph, a2); rrect(ctx, ZONE.x + 4, y, 8, ph, 4, color, null, 0, a2);
        block(ctx, qualifier, ZONE.x + 36, y + 14, ZONE.w - 72, { size: qs, color: '#cfd8e3', alpha: a2 });
        y += ph + 12;
      }
      if (limit && String(limit.text ?? '').trim()) {
        const n = lines(ctx, limit.text, ZONE.w - 72, 36, 700).length, ph = n * 36 * 1.22 + 24, la = eo(S.P(limit.at ?? 1, 0, .25)), lc = limit.color || C.orange;
        need(n <= 2, 'payoffCard: the limit needs more than 2 lines (shorten it)');
        panel(ctx, ZONE.x + 4, y, ZONE.w - 8, ph, la, lc); rrect(ctx, ZONE.x + 4, y, 8, ph, 4, lc, null, 0, la);
        block(ctx, limit.text, ZONE.x + 36, y + 12, ZONE.w - 72, { size: 36, weight: 700, color: lc, alpha: la });
        y += ph + 12;   // the room is kept from the first frame, so the columns do not jump when the limit comes in
      }
      const p = S.P(sentence, .04, race ? .7 : .5), max = Math.max(...rows.map(r => r.value)) || 1;
      columns(ctx, S, rows, { top: y, color, grow: i => (race ? clamp(p * max / (rows[i].value || max)) : eo(seg(p, i * .5 / rows.length, .5 + i * .5 / rows.length))) });
    }
  };
}

// Two results with different units side by side ("3 times faster" and "20 times less memory", an accuracy and a
// time): each half has its own number, label and 2-3 columns on its own scale, so neither is drawn against the
// other's axis. measures: exactly two { value, unit, label, rows: [{ label, value, text, color }], color, at };
// `value` is the number as the claim states it, `at` the sentence that brings the half in (default: the first half is
// there from the scene's first frame, the second comes with sentence `sentence` + 1). heading: an optional line over
// both; qualifier: the conditions both numbers share; limit: { text, at, color } as in payoffCard.
export function twoMeasures({ measures = [], heading = '', qualifier = '', tag = '', sentence = 0, limit = null, color = ACCENT }) {
  need(measures.length === 2, 'twoMeasures needs exactly 2 measures (one number: payoffCard)');
  measures.forEach((m, i) => {
    need(String(m.value ?? '').trim() && String(m.label ?? '').trim(), `twoMeasures measure ${i} needs value and label`);
    need(Array.isArray(m.rows) && m.rows.length >= 2 && m.rows.length <= 3, `twoMeasures measure ${i} needs 2-3 rows (the comparison its number belongs to)`);
    m.rows.forEach((r, j) => need(String(r.label ?? '').trim() && Number.isFinite(r.value) && r.value >= 0, `twoMeasures measure ${i} row ${j} needs a label and a value >= 0`));
  });
  return {
    draw(ctx, S) {
      ambient(ctx, S.t, color);
      tagChip(ctx, tag);
      let y = ZONE.y + (tag ? 84 : 8);
      if (heading) {
        const hs = fit(ctx, heading, ZONE.w - 16, 56, 44, 800, 2);
        need(lines(ctx, heading, ZONE.w - 16, hs, 800).length <= 2, 'twoMeasures: the heading needs more than 2 lines (shorten it)');
        y = block(ctx, heading, ZONE.x + 8, y, ZONE.w - 16, { size: hs, weight: 800, shadow: true }) + 12;
      }
      if (qualifier) {
        const qs = fit(ctx, qualifier, ZONE.w - 72, 38, 36, 600, 3), n = lines(ctx, qualifier, ZONE.w - 72, qs, 600).length, a = eo(seg(S.t, .3, .9));
        need(n <= 3, 'twoMeasures: the qualifier needs more than 3 lines (shorten it)');
        const ph = n * qs * 1.22 + 28;
        panel(ctx, ZONE.x + 4, y, ZONE.w - 8, ph, a); rrect(ctx, ZONE.x + 4, y, 8, ph, 4, color, null, 0, a);
        block(ctx, qualifier, ZONE.x + 36, y + 14, ZONE.w - 72, { size: qs, color: '#cfd8e3', alpha: a });
        y += ph + 12;
      }
      if (limit && String(limit.text ?? '').trim()) {
        const n = lines(ctx, limit.text, ZONE.w - 72, 36, 700).length, ph = n * 36 * 1.22 + 24, la = eo(S.P(limit.at ?? 1, 0, .25)), lc = limit.color || C.orange;
        need(n <= 2, 'twoMeasures: the limit needs more than 2 lines (shorten it)');
        panel(ctx, ZONE.x + 4, y, ZONE.w - 8, ph, la, lc); rrect(ctx, ZONE.x + 4, y, 8, ph, 4, lc, null, 0, la);
        block(ctx, limit.text, ZONE.x + 36, y + 12, ZONE.w - 72, { size: 36, weight: 700, color: lc, alpha: la });
        y += ph + 12;
      }
      const gap = 36, hw = (ZONE.w - 12 - gap) / 2, hx = i => ZONE.x + 6 + i * (hw + gap);
      const came = i => (Number.isInteger(measures[i].at) ? S.P(measures[i].at) : i === 0 ? 1 : S.P(sentence + 1));   // 0..1 through the sentence that brings half i in
      const col = i => measures[i].color || (i ? C.cyan : color);
      const tops = measures.map((m, i) => {
        const a = i === 0 && !Number.isInteger(m.at) ? 1 : eo(seg(came(i), 0, .2)), cx = hx(i) + hw / 2, value = String(m.value), unit = m.unit || '';
        const k = Math.min(1, (hw - 8) / (width(ctx, value, 112, 800) + (unit ? width(ctx, ' ' + unit, 52, 800) : 0))), vs = 112 * k, us = 52 * k;
        const vw = width(ctx, value, vs, 800), uw = unit ? width(ctx, ' ' + unit, us, 800) : 0, base = y + vs * .8;
        txt(ctx, value, cx - (vw + uw) / 2, base, { size: vs, weight: 800, color: col(i), alpha: a, shadow: true });
        if (unit) txt(ctx, ' ' + unit, cx - (vw + uw) / 2 + vw, base, { size: us, weight: 800, color: C.white, alpha: a, shadow: true });
        const ls = fit(ctx, m.label, hw - 8, 42, 36, 700, 3);
        need(lines(ctx, m.label, hw - 8, ls, 700).length <= 3, `twoMeasures: the label "${m.label}" needs more than 3 lines in a half ${Math.round(hw)} px wide (shorten it)`);
        return block(ctx, m.label, cx, base + 18, hw - 8, { size: ls, weight: 700, align: 'center', alpha: a, shadow: true });
      });
      const top = Math.max(...tops) + 14;
      // a divider between the halves, down to the floor: two axes, not one
      ctx.save(); ctx.globalAlpha = .4; ctx.strokeStyle = '#dfe6ee'; ctx.lineWidth = 3; ctx.setLineDash([6, 16]); ctx.lineCap = 'round';
      ctx.beginPath(); ctx.moveTo(hx(1) - gap / 2, y); ctx.lineTo(hx(1) - gap / 2, FLOOR); ctx.stroke(); ctx.restore();
      measures.forEach((m, i) => {
        const p = i === 0 && !Number.isInteger(m.at) ? S.P(sentence, .04, .5) : seg(came(i), .1, .6);
        columns(ctx, S, m.rows, { top, color: col(i), x: hx(i), w: hw, line: i === 0, grow: j => eo(seg(p, j * .4 / m.rows.length, .6 + j * .4 / m.rows.length)) });
      });
    }
  };
}

// Horizontal bars for a table of results with more rows than columns can hold (the full video's hBars, laid out for
// a phone): each row has its label and value on one line and its bar under it, across ZONE. rows: 2-6 of
// { label, value, text, hi, color, at }; `text` is the value as shown (default String(value)), `hi` marks the paper's own
// row, `color` gives a row its own colour (two methods under two settings: one colour per method), `at` the sentence that brings the row in (default: one after another across `sentence`). The axis is honest:
// min > 0 prints "axis starts at <min>", log: true prints "log scale", and the direction is always printed
// (lowerBetter); note replaces that line. footnote: the conditions. Under the captions the bars are drawn again as
// wide shapes on the same axis, from the left edge of the frame.
export function rowBars({ heading, rows = [], min = 0, max, log = false, lowerBetter = false, note, footnote = '', tag = '', sentence = 0, color = ACCENT }) {
  need(String(heading ?? '').trim(), 'rowBars needs a heading');
  need(rows.length >= 2 && rows.length <= 6, 'rowBars needs 2-6 rows');
  rows.forEach((r, i) => need(String(r.label ?? '').trim() && Number.isFinite(r.value), `rowBars row ${i} needs a label and a numeric value`));
  const hi = max ?? Math.max(...rows.map(r => r.value));
  need(hi > min && rows.every(r => r.value >= min) && (!log || min > 0), 'rowBars needs max > min and values >= min (log: min > 0)');
  const f = v => clamp(log ? (Math.log10(v) - Math.log10(min)) / (Math.log10(hi) - Math.log10(min)) : (v - min) / (hi - min));
  const axis = note ?? [log ? 'log scale' : '', min && !log ? `axis starts at ${min}` : '', lowerBetter ? 'lower is better' : 'higher is better'].filter(Boolean).join(' · ');
  const n = rows.length;
  return {
    draw(ctx, S) {
      ambient(ctx, S.t, color);
      tagChip(ctx, tag);
      const top = ZONE.y + (tag ? 84 : 8), hs = fit(ctx, heading, ZONE.w - 16, 56, 44, 800, 2), x = ZONE.x + 8, w = ZONE.w - 16;
      need(lines(ctx, heading, w, hs, 800).length <= 2, 'rowBars: the heading needs more than 2 lines (shorten it)');
      let y = block(ctx, heading, x, top, w, { size: hs, weight: 800, shadow: true }) + 8;
      for (const s of [axis, footnote]) if (s) { need(lines(ctx, s, w, 36, 600).length <= 2, `rowBars: "${s}" needs more than 2 lines (shorten it)`); y = block(ctx, s, x, y, w, { size: 36, color: '#cfd8e3', shadow: true }) + 6; }
      const room = ZONE.y + ZONE.h - 10 - y, unit = Math.min(190, room / n), bh = Math.min(60, unit - 66);
      need(unit >= 92, 'rowBars: the rows do not fit (drop a row or shorten the heading and notes)');
      const y2 = SAFE.y + SAFE.h + 26, u2 = (H - y2 - 20) / n;
      rows.forEach((r, i) => {
        const p = Number.isInteger(r.at) ? S.P(r.at) : seg(S.P(sentence), i * .6 / n, .4 + i * .6 / n), a = eo(seg(p, 0, .3)), g = eo(seg(p, .1, 1));
        const ry = y + i * unit, val = r.text ?? String(r.value), col = r.color || (r.hi ? color : '#6b7686'), vw = width(ctx, val, 44, 800);
        need(width(ctx, r.label, 40, r.hi ? 800 : 700) + 24 + vw <= w, `rowBars: "${r.label}" and "${val}" do not fit on one line (shorten the label)`);
        txt(ctx, r.label, x, ry + 40, { size: 40, weight: r.hi ? 800 : 700, color: r.hi ? C.white : '#dfe6ee', alpha: a, shadow: true });
        txt(ctx, val, x + w, ry + 42, { size: 44, weight: 800, color: r.hi || r.color ? col : C.white, align: 'right', alpha: a * clamp(g * 2 - .6), shadow: true });
        rrect(ctx, x, ry + 56, w, bh, 10, 'rgba(255,255,255,.09)', null, 0, a);
        rrect(ctx, x, ry + 56, Math.max(8, w * f(r.value) * g), bh, 10, col, null, 0, a);
        // the same row under the captions, as a shape on the same axis from the frame's left edge
        rrect(ctx, 0, y2 + i * u2, Math.max(8, W * f(r.value) * g), u2 - 14, 0, col, null, 0, a * (r.hi ? .62 : .42));
      });
    }
  };
}

// A curve under a heading (the full video's lineChart, laid out for a phone). points: [[x, y], ...] 2-12 values of
// the claims cited for the scene; labels: indexes whose y value is printed; highlight: an index drawn with a ring;
// logX, reverseX, yMin, yMax as in lineChart; xLabel / yLabel: what the axes are (required: a curve without them
// says nothing); footnote: the conditions. x values are printed for the first and last point and the labelled ones.
// The area under the curve runs on below the x axis to the bottom edge of the frame as a dim base.
// schematic: true is for a trend the paper shows only as a picture: no value is printed at all and the chart is
// marked "schematic · not paper data".
export function curveChart({ heading, points = [], labels = [], highlight = -1, logX = false, reverseX = false, yMin, yMax, xLabel = '', yLabel = '', footnote = '', tag = '', sentence = 0, color = ACCENT, schematic = false }) {
  need(String(heading ?? '').trim() && String(xLabel).trim() && String(yLabel).trim(), 'curveChart needs heading, xLabel and yLabel');
  need(points.length >= 2 && points.length <= 12 && points.every(p => Number.isFinite(p[0]) && Number.isFinite(p[1])), 'curveChart needs 2-12 points [[x, y], ...]');
  need(!logX || points.every(p => p[0] > 0), 'curveChart logX needs x > 0');
  const xs = points.map(p => (logX ? Math.log2(p[0]) : p[0])), x0 = Math.min(...xs), x1 = Math.max(...xs);
  const lo = yMin ?? Math.min(...points.map(p => p[1])), hi = yMax ?? Math.max(...points.map(p => p[1]));
  const shown = new Set(schematic ? [] : [0, points.length - 1, ...labels, ...(highlight >= 0 ? [highlight] : [])]);
  return {
    draw(ctx, S) {
      ambient(ctx, S.t, color);
      tagChip(ctx, tag);
      const top = ZONE.y + (tag ? 84 : 8), hs = fit(ctx, heading, ZONE.w - 16, 56, 44, 800, 2), x = ZONE.x + 8, w = ZONE.w - 16;
      need(lines(ctx, heading, w, hs, 800).length <= 2, 'curveChart: the heading needs more than 2 lines (shorten it)');
      let y = block(ctx, heading, x, top, w, { size: hs, weight: 800, shadow: true }) + 8;
      const notes = [schematic ? 'schematic · not paper data' : '', footnote, `${yLabel}${logX ? ' · x on a log scale' : ''}`].filter(Boolean);
      for (const s of notes) { need(lines(ctx, s, w, 36, 600).length <= 2, `curveChart: "${s}" needs more than 2 lines (shorten it)`); y = block(ctx, s, x, y, w, { size: 36, color: '#cfd8e3', shadow: true }) + 6; }
      const px0 = x + 30, px1 = x + w - 44, py0 = y + 64, py1 = ZONE.y + ZONE.h - 104;   // plot: left, right, top (room for a value label), x axis
      need(py1 - py0 >= 200, 'curveChart: no room left for the plot (shorten the heading and notes)');
      const gx = v => { const u = ((logX ? Math.log2(v) : v) - x0) / (x1 - x0 || 1); return px0 + (reverseX ? 1 - u : u) * (px1 - px0); };
      const gy = v => py1 - (v - lo) / (hi - lo || 1) * (py1 - py0);
      const p = S.P(sentence), prog = eo(seg(p, .05, .75)) * (points.length - 1), kf = Math.floor(prog), a = 1;
      const pts = points.slice(0, kf + 1).map(q => [gx(q[0]), gy(q[1])]);
      if (kf < points.length - 1) { const u = prog - kf, q0 = points[kf], q1 = points[kf + 1]; pts.push([lerp(gx(q0[0]), gx(q1[0]), u), lerp(gy(q0[1]), gy(q1[1]), u)]); }
      // the area under the curve: down to the x axis, then on to the bottom edge as a dim base
      if (pts.length > 1) for (const [yb, a0, a1] of [[py1, .34, .16], [H, .14, .05]]) {
        const gr = ctx.createLinearGradient(0, py0, 0, yb); gr.addColorStop(0, rgba(color, a0)); gr.addColorStop(1, rgba(color, a1));
        ctx.save(); ctx.fillStyle = gr; ctx.beginPath(); ctx.moveTo(pts[0][0], yb); pts.forEach(q => ctx.lineTo(q[0], Math.min(q[1], yb))); ctx.lineTo(pts[pts.length - 1][0], yb); ctx.closePath(); ctx.fill(); ctx.restore();
      }
      ctx.save(); ctx.globalAlpha = .9; ctx.fillStyle = '#ffffff'; ctx.fillRect(px0 - 14, py1, px1 - px0 + 28, 4); ctx.restore();   // the x axis
      ctx.save(); ctx.strokeStyle = color; ctx.lineWidth = 9; ctx.lineJoin = 'round'; ctx.lineCap = 'round'; ctx.beginPath(); pts.forEach((q, k) => (k ? ctx.lineTo(q[0], q[1]) : ctx.moveTo(q[0], q[1]))); ctx.stroke(); ctx.restore();
      points.forEach(([vx, vy], k) => {
        const al = clamp(prog - k + 1); if (al <= 0) return;
        rrect(ctx, gx(vx) - 11, gy(vy) - 11, 22, 22, 11, color, null, 0, al);
        if (k === highlight) rrect(ctx, gx(vx) - 22, gy(vy) - 22, 44, 44, 22, null, C.yellow, 5, al);
        if (shown.has(k)) txt(ctx, String(vx), clamp(gx(vx), px0 + 10, px1 - 10), py1 + 46, { size: 36, weight: 600, align: 'center', color: '#cfd8e3', alpha: a, shadow: true });
        if (!schematic && (labels.includes(k) || k === highlight)) txt(ctx, String(vy), clamp(gx(vx), px0 + 30, px1 - 30), gy(vy) - 26, { size: 44, weight: 800, align: 'center', color: k === highlight ? C.yellow : C.white, alpha: al, shadow: true });
      });
      txt(ctx, xLabel, x + w, py1 + 92, { size: 36, weight: 600, align: 'right', color: '#cfd8e3', alpha: a, shadow: true });
    }
  };
}

// One key figure under a heading, on a full-frame backdrop. kind:
//   'columns' rows: [{ label, value, text, color, at }]  2-4 columns standing on the bottom edge of the frame.
//             `text` is the value as shown (default: String(value)).
//   'steps'   steps: [{ text, sub, color, at }]           2-4 cards top to bottom with arrows (a small flow diagram);
//             arrows: false makes them a plain stack of fact cards. Under the captions a rail of one node per step
//             lights up with the steps; below: (ctx, S, box, shown) => {} paints that strip instead (shapes only;
//             box = the frame under the captions, shown[i] = 0..1 how far step i is in).
//   'custom'  draw(ctx, S, { zone, frame })               the short draws its own picture on the whole frame; text
//             must stay inside `zone` and use 36 px or more. `heading` is optional here: a hook picture that is
//             on screen from frame 0 usually has none (zone.top is where the room under tag and heading starts).
// `at` = the narration sentence (index in the scene) that brings a column or step in; without it they follow one
// another across `sentence`. footnote: the conditions that go with the figure, under the heading for the whole scene.
// stage: (ctx, S) => {} paints the backdrop instead of the default one (it must fill the frame).
export function keyFigure({ heading, kind = 'columns', rows = [], steps = [], draw = null, footnote = '', tag = '', sentence = 0, color = ACCENT, arrows = true, stage = null, below = null }) {
  need(['columns', 'steps', 'custom'].includes(kind), `keyFigure kind "${kind}" is not columns, steps or custom`);
  need(kind === 'custom' || String(heading ?? '').trim(), 'keyFigure needs a heading');
  if (kind === 'columns') {
    need(rows.length >= 2 && rows.length <= 4, 'keyFigure columns needs 2-4 rows');
    rows.forEach((r, i) => need(String(r.label ?? '').trim() && Number.isFinite(r.value) && r.value >= 0, `keyFigure row ${i} needs a label and a value >= 0`));
  }
  if (kind === 'steps') { need(steps.length >= 2 && steps.length <= 4, 'keyFigure steps needs 2-4 steps'); steps.forEach((s, i) => need(String(s.text ?? '').trim(), `keyFigure step ${i} needs text`)); }
  if (kind === 'custom') need(typeof draw === 'function', 'keyFigure custom needs draw(ctx, S, { zone, frame })');
  const reveal = (S, i, n, at) => (Number.isInteger(at) ? eo(S.P(at, 0, .35)) : eo(seg(S.P(sentence), .04 + i * .6 / n, .22 + i * .6 / n)));
  return {
    draw(ctx, S) {
      if (stage) stage(ctx, S); else ambient(ctx, S.t, color);
      const a0 = eo(seg(S.t, .1, .6)), top = ZONE.y + (tag ? 84 : 8), hs = heading ? fit(ctx, heading, ZONE.w - 16, 60, 46, 800, 2) : 0;
      const under = heading ? top + lines(ctx, heading, ZONE.w - 16, hs, 800).length * hs * 1.22 + 10 : top;
      if (kind === 'custom') draw(ctx, S, { zone: { ...ZONE, top: under }, frame: FRAME });
      tagChip(ctx, tag);
      let y = heading ? block(ctx, heading, ZONE.x + 8, top, ZONE.w - 16, { size: hs, weight: 800, alpha: a0, shadow: true }) + 10 : top;
      if (footnote) {
        const fs = fit(ctx, footnote, ZONE.w - 16, 40, 36, 600, 2), n = lines(ctx, footnote, ZONE.w - 16, fs, 600).length;
        need(n <= 3, 'keyFigure: the footnote needs more than 3 lines (shorten it)');
        y = block(ctx, footnote, ZONE.x + 8, y, ZONE.w - 16, { size: fs, color: '#cfd8e3', alpha: eo(seg(S.t, .4, 1)), shadow: true }) + 14;   // the conditions: readable, not dimmed
      }
      if (kind === 'columns') columns(ctx, S, rows, { top: y, color, grow: i => reveal(S, i, rows.length, rows[i].at) });
      else if (kind === 'steps') {
        // Each card: a title line and a detail line (38 px, 36 px if that makes it fit, else two lines of 36 px).
        // The stack fills ZONE from under the heading down to the captions.
        const n = steps.length, gap = arrows ? 46 : 20, sw = ZONE.w - 72, room = ZONE.y + ZONE.h - 6 - y;
        const cards = steps.map(s => {
          const ts = fit(ctx, s.text, sw, 50, 40, 800, 1), ss = s.sub ? fit(ctx, s.sub, sw, 38, 36, 600, 1) : 0, sub = s.sub ? lines(ctx, s.sub, sw, ss, 600).slice(0, 2) : [];
          return { s, ts, ss, sub, h: 24 + ts + (sub.length ? 8 + sub.length * ss * 1.2 : 0) + 20 };
        });
        const total = cards.reduce((a, c) => a + c.h, 0) + gap * (n - 1);
        need(total <= room, 'keyFigure steps: the cards do not fit (shorten the texts or drop a step)');
        const pad = Math.min(90, (room - total) / n);   // spare room goes into the cards, so the stack reaches the captions
        let by = y + (room - total - pad * n) / 2;
        cards.forEach((c, i) => {
          const a = reveal(S, i, n, c.s.at), col = c.s.color || color, ch = c.h + pad, ty = by + 24 * (1 - a);
          panel(ctx, ZONE.x + 4, ty, ZONE.w - 8, ch, a, col); rrect(ctx, ZONE.x + 4, ty, 10, ch, 5, col, null, 0, a);
          txt(ctx, c.s.text, ZONE.x + 36, ty + pad / 2 + 24 + c.ts * .80, { size: c.ts, weight: 800, color: col, alpha: a, maxW: sw });
          c.sub.forEach((l, j) => txt(ctx, l, ZONE.x + 36, ty + pad / 2 + 24 + c.ts + 8 + c.ss * .82 + j * c.ss * 1.2, { size: c.ss, color: '#cfd8e3', alpha: a, maxW: sw }));
          if (arrows && i < n - 1) {   // arrow to the next step
            const ax = ZONE.cx, ay = by + ch + 6;
            ctx.save(); ctx.globalAlpha = a; ctx.strokeStyle = C.white; ctx.fillStyle = C.white; ctx.lineWidth = 5; ctx.lineCap = 'round';
            ctx.beginPath(); ctx.moveTo(ax, ay); ctx.lineTo(ax, ay + gap - 22); ctx.stroke();
            ctx.beginPath(); ctx.moveTo(ax - 14, ay + gap - 24); ctx.lineTo(ax + 14, ay + gap - 24); ctx.lineTo(ax, ay + gap - 6); ctx.closePath(); ctx.fill(); ctx.restore();
          }
          by += ch + gap;
        });
        // Under the captions the flow goes on as shapes, so a long scene does not leave the lower frame to the backdrop:
        // `below(ctx, S, box, shown)` paints its own picture there (no text), or the default rail of one node per step
        // lights up as each step comes in, with a pulse running along the steps shown so far.
        const box = { x: 0, y: SAFE.y + SAFE.h, w: W, h: H - SAFE.y - SAFE.h }, shown = steps.map((st, i) => reveal(S, i, n, st.at));
        if (below) below(ctx, S, box, shown);
        else {
          const r = Math.min(76, (W - 160) / n / 2 - 34), ny = box.y + 20 + r + 8,   /* inside the 4:5 crop, right under the captions */ nx = i => W / 2 + (i - (n - 1) / 2) * Math.min(300, (W - 2 * r - 120) / Math.max(1, n - 1));
          ctx.save(); ctx.lineCap = 'round';
          for (let i = 0; i < n - 1; i++) {   // links: dim from the start, bright once the next step is in
            ctx.globalAlpha = .25 + .65 * shown[i + 1]; ctx.strokeStyle = '#dfe6ee'; ctx.lineWidth = 8; ctx.setLineDash(arrows ? [] : [4, 20]);
            ctx.beginPath(); ctx.moveTo(nx(i) + r + 14, ny); ctx.lineTo(nx(i + 1) - r - 14, ny); ctx.stroke();
          }
          ctx.setLineDash([]);
          steps.forEach((st, i) => {
            const a = shown[i], col = st.color || color, k = 1 + .05 * Math.sin(S.t * 2.2 + i * 1.3);
            ctx.globalAlpha = .28 + .72 * a; ctx.fillStyle = tint(col, .34 + .3 * a); ctx.strokeStyle = col; ctx.lineWidth = 8;
            ctx.beginPath(); ctx.roundRect(nx(i) - r * k, ny - r * k, 2 * r * k, 2 * r * k, 30); ctx.fill(); ctx.stroke();
            ctx.globalAlpha = a; ctx.fillStyle = col; ctx.beginPath(); ctx.arc(nx(i), ny, r * .3, 0, 6.2832); ctx.fill();
          });
          const last = shown.reduce((m, a, i) => (a > .5 ? i : m), 0);   // a pulse travels over the steps shown so far
          if (arrows && last > 0) { const u = (S.t * .45) % 1, px = nx(0) + (nx(last) - nx(0)) * u; ctx.globalAlpha = .9 * Math.sin(u * Math.PI); ctx.fillStyle = C.white; ctx.beginPath(); ctx.arc(px, ny, 15, 0, 6.2832); ctx.fill(); }
          ctx.restore();
        }
      }
    }
  };
}

// Two or three cards side by side that run from under the heading to the bottom edge of the frame. Each card has its
// text at the top (inside ZONE) and a picture below the caption band: cards: [{ title, text, color, at,
// draw(ctx, S, box, a) }]. `draw` paints the card's picture in box = { x, y, w, h } (the part of the card under the
// captions, down to the frame's bottom edge; a = the card's opacity); it must not draw text. footnote: conditions
// shown under the heading for the whole scene. `at` = the sentence that brings a card in.
export function tallCards({ heading, cards = [], footnote = '', tag = '', sentence = 0, color = ACCENT }) {
  need(String(heading ?? '').trim(), 'tallCards needs a heading');
  need(cards.length >= 2 && cards.length <= 3, 'tallCards needs 2-3 cards');
  cards.forEach((c, i) => need(String(c.title ?? '').trim(), `tallCards card ${i} needs a title`));
  return {
    draw(ctx, S) {
      ambient(ctx, S.t, color);
      tagChip(ctx, tag);
      const a0 = eo(seg(S.t, .1, .6)), n = cards.length, gap = 16, cw = (ZONE.w - 12 - gap * (n - 1)) / n;
      const hs = fit(ctx, heading, ZONE.w - 16, 60, 46, 800, 2);
      let y = block(ctx, heading, ZONE.x + 8, ZONE.y + (tag ? 84 : 8), ZONE.w - 16, { size: hs, weight: 800, alpha: a0, shadow: true }) + 10;
      if (footnote) {
        const fs = fit(ctx, footnote, ZONE.w - 16, 40, 36, 600, 2);
        need(lines(ctx, footnote, ZONE.w - 16, fs, 600).length <= 3, 'tallCards: the footnote needs more than 3 lines (shorten it)');
        y = block(ctx, footnote, ZONE.x + 8, y, ZONE.w - 16, { size: fs, color: '#cfd8e3', alpha: eo(seg(S.t, .4, 1)), shadow: true }) + 14;
      }
      cards.forEach((c, i) => {
        const a = Number.isInteger(c.at) ? eo(S.P(c.at, 0, .3)) : eo(seg(S.P(sentence), .04 + i * .5 / n, .24 + i * .5 / n)), col = c.color || color;
        const x = ZONE.x + 6 + i * (cw + gap), top = y + 40 * (1 - a), tw = cw - 44;
        rrect(ctx, x, top, cw, H - top + 40, 22, 'rgba(10,15,22,.80)', rgba(col, .9), 3, a); rrect(ctx, x, top, cw, 10, 5, col, null, 0, a);
        const ts = fit(ctx, c.title, tw, 54, 40, 800, 2);
        let ty = block(ctx, c.title, x + 22, top + 26, tw, { size: ts, weight: 800, color: col, alpha: a }) + 8;
        if (c.text) ty = block(ctx, c.text, x + 22, ty, tw, { size: 36, weight: 600, color: '#dfe6ee', alpha: a });
        need(ty <= ZONE.y + ZONE.h + 2, `tallCards: the text of card ${i} runs into the captions (shorten it)`);
        if (c.draw && a > 0) { const by = SAFE.y + SAFE.h + 18; ctx.save(); ctx.beginPath(); ctx.rect(x, by, cw, H - by); ctx.clip(); c.draw(ctx, S, { x, y: by, w: cw, h: H - by }, a); ctx.restore(); }
      });
    }
  };
}

// End card: points to the full video. title: the paper's title; cta: the pointer line ("Full video on this channel");
// lines: credits kept from the long video's end card (authors, arXiv id, license, "not affiliated with the authors",
// narration voice, and the credit of any paper figure the short showed). It covers the frame, so it also works
// stacked after another template in the same scene. The play mark and its rings fill the strip under the captions.
export function shortEndCard({ title, cta = 'Full video on this channel', lines: credits = [], color = ACCENT, secs = 0 }) {
  need(String(title ?? '').trim() && String(cta ?? '').trim(), 'shortEndCard needs title and cta');
  return {
    draw(ctx, S) {
      const t0 = secs > 0 ? Math.max(0, S.dur - secs) : 0, ea = secs > 0 ? eo(seg(S.t, t0, t0 + .5)) : 1;
      if (ea <= 0) return;
      ctx.save(); ctx.globalAlpha = ea; ctx.fillStyle = C.bg; ctx.fillRect(0, 0, W, H); ctx.restore();
      ambient(ctx, S.t, color, ea);
      const a1 = ea * eo(seg(S.t, t0 + .1, t0 + .6)), a2 = ea * eo(seg(S.t, t0 + .35, t0 + .9));
      // play mark (a shape, not text) under the caption band, with rings that widen out of it
      const bx = W / 2, by = SAFE.y + SAFE.h + (H - SAFE.y - SAFE.h) * .46, r = 150;
      ctx.save(); ctx.strokeStyle = color; ctx.lineWidth = 6;
      for (let i = 0; i < 4; i++) { const u = ((S.t * .32 + i / 4) % 1); ctx.globalAlpha = ea * .5 * (1 - u); ctx.beginPath(); ctx.arc(bx, by, r + u * 520, 0, 6.2832); ctx.stroke(); }
      ctx.globalAlpha = ea; ctx.fillStyle = color; ctx.beginPath(); ctx.arc(bx, by, r, 0, 6.2832); ctx.fill();
      ctx.fillStyle = C.bg; ctx.beginPath(); ctx.moveTo(bx - 48, by - 74); ctx.lineTo(bx + 84, by); ctx.lineTo(bx - 48, by + 74); ctx.closePath(); ctx.fill(); ctx.restore();
      // the pointer on one line when it fits at 52 px or more, else on two
      const c1 = fit(ctx, cta, ZONE.w - 24, 70, 52, 800, 1), cs = lines(ctx, cta, ZONE.w - 24, c1, 800).length === 1 ? c1 : fit(ctx, cta, ZONE.w - 24, 70, 48, 800, 2);
      let y = block(ctx, cta, ZONE.cx, ZONE.y + 30, ZONE.w - 24, { size: cs, weight: 800, align: 'center', alpha: a1, shadow: true });
      rrect(ctx, ZONE.cx - 120 * a1, y + 6, 240 * a1, 8, 4, color, null, 0, a1);
      // credits sit at the bottom of the zone on a dark plate, smallest type allowed (36 px); the title takes the
      // largest size (56 down to 40 px, at most three lines) that still leaves them room
      const cl = credits.flatMap(l => lines(ctx, l, ZONE.w - 56, 36, 500)), lh = 36 * 1.25, ph = cl.length * lh + 28;
      let ts = fit(ctx, title, ZONE.w - 24, 56, 40, 800, 3);
      const fits = size => y + 34 + lines(ctx, title, ZONE.w - 24, size, 800).length * size * 1.22 + 20 + ph <= ZONE.y + ZONE.h;
      while (ts > 40 && !fits(ts)) ts -= 2;
      need(fits(ts), 'shortEndCard: title and credits do not fit (shorten the credits)');
      y = block(ctx, title, ZONE.cx, y + 34, ZONE.w - 24, { size: ts, weight: 800, color: '#dfe6ee', align: 'center', alpha: a1, shadow: true });
      const cy = ZONE.y + ZONE.h - ph - 4;
      if (cl.length) panel(ctx, ZONE.x + 4, cy, ZONE.w - 8, ph, a2);
      cl.forEach((l, i) => txt(ctx, l, ZONE.cx, cy + 14 + 36 * .82 + i * lh, { size: 36, weight: 500, color: '#cfd8e3', align: 'center', alpha: a2 }));
    }
  };
}
