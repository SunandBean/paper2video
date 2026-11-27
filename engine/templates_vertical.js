// Portrait (9:16) scene templates for shorts: a number hook, one key figure, an end card.
// Each returns a scene object { draw(ctx, S) } like the templates in templates.js, and is called from a short's scenes.js.
//
// Layout on a 1080x1920 frame. Platform UI (YouTube Shorts, Instagram Reels) covers the top 288 px, the bottom 672 px,
// the left 48 px and the right 192 px, so everything a viewer must read stays inside SAFE = 840x960 at (48, 288).
// The bottom of SAFE is the caption band (engine/main.js draws the captions there); these templates use ZONE, the part
// above it: 840x728 at (48, 288), centre x = 468 (not the frame centre 540). SAFE also lies inside the centred 4:5 crop
// Instagram shows in the feed. Backgrounds and decoration may fill the whole frame; text never leaves ZONE.
// Text sizes follow phone legibility: a 1080 px frame is shown about 390-430 pt wide, so 36 px (13-14 pt) is the floor
// for credits and 40 px and up is used for everything else.
// Numbers are never animated as counting digits: every string drawn is checked against claims.json.
import { W, H, C, FONT, SAFE, CAPTION_BAND, clamp, eo, seg, txt, rrect, panel, chip } from '/engine/core.js';

export const ZONE = { x: SAFE.x, y: SAFE.y, w: SAFE.w, h: SAFE.h - CAPTION_BAND, cx: SAFE.x + SAFE.w / 2 };

const need = (ok, msg) => { if (!ok) throw new Error(`template input: ${msg}`); };
const font = (ctx, size, weight) => { ctx.font = `${weight} ${size}px ${FONT}`; };
// Greedy word wrap; a word wider than the line is split by character (CJK runs, long tokens).
function lines(ctx, s, maxW, size, weight = 600) {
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
function fit(ctx, s, maxW, max, min, weight, maxLines = 1) {
  for (let size = max; size > min; size -= 2) if (lines(ctx, s, maxW, size, weight).length <= maxLines) return size;
  return min;
}
// Draw wrapped text; returns the y just below the last line. align: 'left' (x = left edge) or 'center' (x = centre).
function block(ctx, s, x, y, maxW, o) {
  const { size, weight = 600, lh = 1.22, align = 'left' } = o;
  const ls = lines(ctx, s, maxW, size, weight);
  ls.forEach((l, i) => txt(ctx, l, x, y + size * .82 + i * size * lh, { ...o, size, weight, align }));
  return y + ls.length * size * lh;
}
// Full-frame decoration behind the content (no text): a soft glow and two large rings that may bleed past the safe area.
function backdrop(ctx, color, cy, a = 1) {
  ctx.save();
  const g = ctx.createRadialGradient(ZONE.cx, cy, 40, ZONE.cx, cy, 980);
  g.addColorStop(0, color + '38'); g.addColorStop(.5, color + '12'); g.addColorStop(1, color + '00');
  ctx.globalAlpha = a; ctx.fillStyle = g; ctx.fillRect(0, 0, W, H);
  ctx.strokeStyle = color; ctx.lineWidth = 3;
  for (const [r, al] of [[520, .16], [760, .08]]) { ctx.globalAlpha = a * al; ctx.beginPath(); ctx.arc(ZONE.cx, cy, r, 0, Math.PI * 2); ctx.stroke(); }
  ctx.restore();
}
const tagChip = (ctx, tag, a) => { if (tag) chip(ctx, tag, ZONE.x + 4, ZONE.y + 48, '#ffffff', a, 36); };

// The number hook. value: the number exactly as the claim states it ("60.9", "3.2x", "400+"); unit: what follows it
// in smaller type ("%", "hours"); label: what the number is; qualifier: the paper's conditions for it (benchmark,
// comparison set, hardware) so the hook keeps them on screen; tag: short paper name.
// The number is on screen from the first frame (a feed shows that frame); label and qualifier follow.
export function hookCard({ value, unit = '', label, qualifier = '', tag = '', color = C.green }) {
  need(String(value ?? '').trim() && String(label ?? '').trim(), 'hookCard needs value and label');
  value = String(value);
  return {
    draw(ctx, S) {
      const pop = 1 + .06 * (1 - eo(seg(S.t, 0, .5))), a1 = eo(seg(S.t, .15, .7)), a2 = eo(seg(S.t, .5, 1.1));
      const top = ZONE.y + (tag ? 84 : 8);
      let bottom = ZONE.y + ZONE.h - 4;
      // from the bottom up: the qualifier panel, then the label; the number takes the room that is left
      let q = null;
      if (qualifier) {
        const qs = fit(ctx, qualifier, ZONE.w - 96, 40, 36, 600, 3), ph = lines(ctx, qualifier, ZONE.w - 96, qs, 600).length * qs * 1.22 + 36;
        q = { qs, ph, y: bottom - ph }; bottom = q.y - 26;
      }
      const ls = fit(ctx, label, ZONE.w - 40, 60, 44, 800, 2), lh = lines(ctx, label, ZONE.w - 40, ls, 800).length * ls * 1.22;
      // value and unit share one line, fitted to the zone width and to the height left above the label
      ctx.save(); font(ctx, 300, 800); const vw = ctx.measureText(value).width; font(ctx, 132, 800); const uw = unit ? ctx.measureText(' ' + unit).width : 0; ctx.restore();
      const room = bottom - top - lh - 70, k = Math.min(1, (ZONE.w - 40) / (vw + uw), room / (300 * .74)), vs = 300 * k, us = 132 * k, x0 = -(vw + uw) * k / 2;
      need(vs >= 110, 'hookCard: label and qualifier leave no room for the number (shorten them)');
      const group = vs * .74 + 70 + lh, y0 = top + Math.max(0, (bottom - top - group) / 2), base = y0 + vs * .74;
      backdrop(ctx, color, base - vs * .37);
      tagChip(ctx, tag, 1);
      ctx.save(); ctx.translate(ZONE.cx, base); ctx.scale(pop, pop);
      txt(ctx, value, x0, 0, { size: vs, weight: 800, color });
      if (unit) txt(ctx, ' ' + unit, x0 + vw * k, 0, { size: us, weight: 800, color: C.white });
      ctx.restore();
      rrect(ctx, ZONE.cx - 110 * a1, base + 36, 220 * a1, 8, 4, color, null, 0, a1);
      block(ctx, label, ZONE.cx, base + 70, ZONE.w - 40, { size: ls, weight: 800, align: 'center', alpha: a1 });
      if (q) {
        panel(ctx, ZONE.x + 4, q.y, ZONE.w - 8, q.ph, a2);
        rrect(ctx, ZONE.x + 4, q.y, 8, q.ph, 4, color, null, 0, a2);
        block(ctx, qualifier, ZONE.x + 44, q.y + 18, ZONE.w - 96, { size: q.qs, color: '#c3ccd8', alpha: a2 });
      }
    }
  };
}

// One key figure under a heading. kind:
//   'bars'   rows: [{ label, value, text, max, color, at }]  2-4 horizontal bars. `text` is the value as shown
//            (default: String(value)); `max` scales the bar (default: the largest value).
//   'steps'  steps: [{ text, sub, color, at }]               2-4 boxes top to bottom with arrows (a small flow diagram);
//            arrows: false makes them a plain stack of fact cards.
//   'custom' draw(ctx, S, box)                               the short draws its own diagram; it is clipped to
//            box = { x, y, w, h } so nothing can leave the safe area. Text must still use sizes of 36 px or more.
// `at` = the narration sentence (index in the scene) that brings a row or step in; without it they follow one another
// across `sentence`. footnote: the conditions that go with the figure (kept on screen for the whole scene).
export function keyFigure({ heading, kind = 'bars', rows = [], steps = [], draw = null, footnote = '', tag = '', sentence = 0, color = C.green, arrows = true }) {
  need(String(heading ?? '').trim(), 'keyFigure needs a heading');
  need(['bars', 'steps', 'custom'].includes(kind), `keyFigure kind "${kind}" is not bars, steps or custom`);
  if (kind === 'bars') {
    need(rows.length >= 2 && rows.length <= 4, 'keyFigure bars needs 2-4 rows');
    rows.forEach((r, i) => need(String(r.label ?? '').trim() && Number.isFinite(r.value) && r.value >= 0, `keyFigure row ${i} needs a label and a value >= 0`));
  }
  if (kind === 'steps') { need(steps.length >= 2 && steps.length <= 4, 'keyFigure steps needs 2-4 steps'); steps.forEach((s, i) => need(String(s.text ?? '').trim(), `keyFigure step ${i} needs text`)); }
  if (kind === 'custom') need(typeof draw === 'function', 'keyFigure custom needs draw(ctx, S, box)');
  const reveal = (S, i, n, at) => (Number.isInteger(at) ? eo(S.P(at, 0, .35)) : eo(seg(S.P(sentence), .04 + i * .6 / n, .22 + i * .6 / n)));
  return {
    draw(ctx, S) {
      backdrop(ctx, color, ZONE.y + ZONE.h / 2, .6);
      tagChip(ctx, tag, 1);
      const a0 = eo(seg(S.t, .1, .6)), top = ZONE.y + (tag ? 84 : 8);
      const hs = fit(ctx, heading, ZONE.w - 16, 60, 46, 800, 2);
      let y = block(ctx, heading, ZONE.x + 8, top, ZONE.w - 16, { size: hs, weight: 800, alpha: a0 }) + 20;
      let bottom = ZONE.y + ZONE.h - 4;
      if (footnote) {
        const fs = fit(ctx, footnote, ZONE.w - 16, 40, 36, 600, 2), n = lines(ctx, footnote, ZONE.w - 16, fs, 600).length;
        need(n <= 3, 'keyFigure: the footnote needs more than 3 lines (shorten it)');
        bottom -= n * fs * 1.22 + 8;
        block(ctx, footnote, ZONE.x + 8, bottom + 6, ZONE.w - 16, { size: fs, color: '#b4bfcc', alpha: eo(seg(S.t, .4, 1)) });   // the conditions: readable, not dimmed
        bottom -= 14;
      }
      const box = { x: ZONE.x, y, w: ZONE.w, h: bottom - y };
      if (kind === 'bars') {
        // Row metrics follow the room that heading and footnote leave; below 86 px a row cannot hold 36 px text.
        const n = rows.length, rh = Math.min(200, box.h / n), max = Math.max(...rows.map(r => r.max || 0), ...rows.map(r => r.value)) || 1;
        need(rh >= 86, `keyFigure bars: ${n} rows do not fit under this heading and footnote (shorten them or drop a row)`);
        const vs = clamp(rh * .40, 40, 68), lmax = clamp(rh * .30, 36, 46), bar = clamp(rh * .17, 14, 30), y0 = box.y + (box.h - rh * n) / 2;
        rows.forEach((r, i) => {
          const a = reveal(S, i, n, r.at), ry = y0 + i * rh, col = r.color || (i === n - 1 ? color : '#5d6878'), val = r.text ?? String(r.value);
          ctx.save(); font(ctx, vs, 800); const vw = ctx.measureText(val).width; ctx.restore();
          const ls = fit(ctx, r.label, box.w - vw - 56, lmax, 36, 700, 1);
          txt(ctx, r.label, box.x + 8, ry + rh * .48, { size: ls, weight: 700, alpha: a, maxW: box.w - vw - 56 });
          txt(ctx, val, box.x + box.w - 8, ry + rh * .48, { size: vs, weight: 800, color: col === '#5d6878' ? C.white : col, align: 'right', alpha: a });
          rrect(ctx, box.x + 8, ry + rh * .60, box.w - 16, bar, bar / 2, 'rgba(255,255,255,.07)', null, 0, a);
          rrect(ctx, box.x + 8, ry + rh * .60, Math.max(bar, (box.w - 16) * clamp(r.value / max) * a), bar, bar / 2, col, null, 0, a);
        });
      } else if (kind === 'steps') {
        // Each box: a title line and a detail line (38 px, 36 px if that makes it fit, else two lines of 36 px);
        // the stack is centred in the room that is left.
        const n = steps.length, gap = arrows ? 46 : 22, sw = box.w - 72;
        const cards = steps.map(s => {
          const ts = fit(ctx, s.text, sw, 50, 40, 800, 1), ss = s.sub ? fit(ctx, s.sub, sw, 38, 36, 600, 1) : 0, sub = s.sub ? lines(ctx, s.sub, sw, ss, 600).slice(0, 2) : [];
          return { s, ts, ss, sub, h: 24 + ts + (sub.length ? 8 + sub.length * ss * 1.2 : 0) + 20 };
        });
        const total = cards.reduce((a, c) => a + c.h, 0) + gap * (n - 1);
        need(total <= box.h, 'keyFigure steps: the boxes do not fit (shorten the texts or drop a step)');
        let by = box.y + (box.h - total) / 2;
        cards.forEach((c, i) => {
          const a = reveal(S, i, n, c.s.at), col = c.s.color || color, top = by + 24 * (1 - a);
          panel(ctx, box.x + 4, top, box.w - 8, c.h, a, col);
          txt(ctx, c.s.text, box.x + 36, top + 24 + c.ts * .80, { size: c.ts, weight: 800, color: col, alpha: a, maxW: sw });
          c.sub.forEach((l, j) => txt(ctx, l, box.x + 36, top + 24 + c.ts + 8 + c.ss * .82 + j * c.ss * 1.2, { size: c.ss, color: '#c3ccd8', alpha: a, maxW: sw }));
          if (arrows && i < n - 1) {   // arrow to the next step
            const ax = ZONE.cx, ay = by + c.h + 6;
            ctx.save(); ctx.globalAlpha = a; ctx.strokeStyle = C.gray; ctx.fillStyle = C.gray; ctx.lineWidth = 5; ctx.lineCap = 'round';
            ctx.beginPath(); ctx.moveTo(ax, ay); ctx.lineTo(ax, ay + gap - 22); ctx.stroke();
            ctx.beginPath(); ctx.moveTo(ax - 14, ay + gap - 24); ctx.lineTo(ax + 14, ay + gap - 24); ctx.lineTo(ax, ay + gap - 6); ctx.closePath(); ctx.fill(); ctx.restore();
          }
          by += c.h + gap;
        });
      } else {
        ctx.save(); ctx.beginPath(); ctx.rect(box.x, box.y, box.w, box.h); ctx.clip();
        draw(ctx, S, box); ctx.restore();
      }
    }
  };
}

// End card: points to the full video. title: the paper's title; cta: the pointer line ("Full video on this channel");
// lines: credits kept from the long video's end card (authors, arXiv id, license, "not affiliated with the authors",
// narration voice). It covers the frame, so it also works stacked after another template in the same scene.
export function shortEndCard({ title, cta = 'Full video on this channel', lines: credits = [], color = C.green, secs = 0 }) {
  need(String(title ?? '').trim() && String(cta ?? '').trim(), 'shortEndCard needs title and cta');
  return {
    draw(ctx, S) {
      const t0 = secs > 0 ? Math.max(0, S.dur - secs) : 0, ea = secs > 0 ? eo(seg(S.t, t0, t0 + .5)) : 1;
      if (ea <= 0) return;
      ctx.save(); ctx.globalAlpha = ea; ctx.fillStyle = C.bg; ctx.fillRect(0, 0, W, H); ctx.restore();
      backdrop(ctx, color, ZONE.y + 250, ea);
      const a1 = ea * eo(seg(S.t, t0 + .1, t0 + .6)), a2 = ea * eo(seg(S.t, t0 + .35, t0 + .9));
      // play badge (a shape, not text)
      const bx = ZONE.cx, by = ZONE.y + 96, r = 62;
      ctx.save(); ctx.globalAlpha = ea; ctx.fillStyle = color; ctx.beginPath(); ctx.arc(bx, by, r, 0, Math.PI * 2); ctx.fill();
      ctx.fillStyle = C.bg; ctx.beginPath(); ctx.moveTo(bx - 20, by - 30); ctx.lineTo(bx + 34, by); ctx.lineTo(bx - 20, by + 30); ctx.closePath(); ctx.fill(); ctx.restore();
      const cs = fit(ctx, cta, ZONE.w - 24, 62, 44, 800, 2);
      let y = block(ctx, cta, ZONE.cx, by + r + 34, ZONE.w - 24, { size: cs, weight: 800, color, align: 'center', alpha: a1 });
      const ts = fit(ctx, title, ZONE.w - 24, 56, 40, 800, 3);
      y = block(ctx, title, ZONE.cx, y + 22, ZONE.w - 24, { size: ts, weight: 800, align: 'center', alpha: a1 });
      // credits sit at the bottom of the zone, smallest type allowed (36 px)
      const cl = credits.flatMap(l => lines(ctx, l, ZONE.w - 24, 36, 500)), lh = 36 * 1.25;
      let cy = Math.max(y + 26, ZONE.y + ZONE.h - cl.length * lh - 6);
      cl.forEach((l, i) => txt(ctx, l, ZONE.cx, cy + 36 * .82 + i * lh, { size: 36, weight: 500, color: C.gray, align: 'center', alpha: a2 }));
    }
  };
}
