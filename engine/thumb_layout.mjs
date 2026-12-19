// Layout of a video thumbnail: 1280x720, one fixed arrangement for every paper. No imports: the browser page
// (engine/thumbnail.js) and the Node scripts and tests both load it, so the boxes and the fitting rules are defined once.
//
//   +----------------------------------------------------------------+
//   | ART 640x640 at (32, 40)        | TAG   one line, 24-32 px       |
//   | the picture: a vector scene     | HEAD  the 2-4 words, 60-150 px |
//   | of 1000x1000 units, and/or     |       sized to fill the box     |
//   | local PNG/JPEG artwork         |                                 |
//   |                                | BRAND (optional)  |  BADGE zone |
//   +----------------------------------------------------------------+
//
// BADGE: YouTube draws the video's length over the bottom right corner of every thumbnail (and a red progress bar
// along the bottom edge once someone has watched part of it). Nothing that has to be read goes there.
// MOBILE: the 320x180 copy is the size of a thumbnail in a phone's feed or in "up next"; at that scale (0.25) the
// smallest headline (60 px) is 15 px high, which is about the least a word can be and still read at a glance.
export const THUMB = Object.freeze({ w: 1280, h: 720 });
export const MOBILE = Object.freeze({ w: 320, h: 180 });
export const ART = Object.freeze({ x: 32, y: 40, w: 640, h: 640 });
export const TAG = Object.freeze({ x: 712, y: 48, w: 520, h: 48 });
export const HEAD = Object.freeze({ x: 712, y: 124, w: 520, h: 472 });
export const BRAND = Object.freeze({ x: 712, y: 624, w: 340, h: 56 });
export const BADGE = Object.freeze({ x: 1072, y: 616, w: 208, h: 104 });
export const SIZES = Object.freeze({ min: 60, max: 150, tagMin: 24, tagMax: 32, brand: 26 });
export const LINE = 1.08;        // line advance of the headline, in font sizes
export const ASCENT = 0.9;       // baseline of a line below its top, in font sizes (Liberation Sans: caps and accents)
export const BLOCK_TAIL = 1.12;  // height of the last line, ascent plus descenders
export const SCENE_UNITS = 1000; // a scene is drawn in a square of 1000 x 1000 units that fills ART
export const MIN_WORDS = 2, MAX_WORDS = 4;

// The palette a scene may name instead of "#rrggbb" (engine/core.js C, without its green: that is the full video's
// accent and a company's brand colour). "accent" is the paper's colour, "bg" the thumbnail's background.
export const PALETTE = Object.freeze({
  bg: '#0b0f14', white: '#f2f5f8', gray: '#8892a0', dim: '#3a4452', cyan: '#3fd0ff', orange: '#ff9f43',
  pink: '#ff5c8a', purple: '#a78bfa', yellow: '#ffd166', red: '#ff5252'
});
export const colorOf = (name, accent) => name === 'accent' ? accent : (PALETTE[name] || name);

export const words = headline => String(headline ?? '').trim().split(/\s+/).filter(Boolean);
export const inside = (outer, b) => b.x >= outer.x - 0.5 && b.y >= outer.y - 0.5 && b.x + b.w <= outer.x + outer.w + 0.5 && b.y + b.h <= outer.y + outer.h + 0.5;
export const overlaps = (a, b) => a.x < b.x + b.w && b.x < a.x + a.w && a.y < b.y + b.h && b.y < a.y + a.h;

// Every way to put the words on lines in order, one line per group: 4 words have 8.
export function breakings(ws) {
  const out = [];
  const go = (i, acc) => {
    if (i === ws.length) { out.push(acc); return; }
    for (let j = i + 1; j <= ws.length; j++) go(j, [...acc, ws.slice(i, j).join(' ')]);
  };
  go(0, []);
  return out;
}

// Ink box of one line set at `size` with its left edge at x and its baseline at y. `measure(text, size)` returns the
// canvas measureText fields { width, left, right, ascent, descent } (left/right/ascent/descent: the actualBoundingBox*).
function inkBox(m, x, y) {
  const left = Math.min(x, x - m.left), right = Math.max(x + m.width, x + m.right);
  return { x: left, y: y - m.ascent, w: right - left, h: m.ascent + m.descent };
}

// The headline: the largest size, from SIZES.max down to SIZES.min, at which one of the breakings fits HEAD, every
// line's ink inside it. Equal sizes win by fewer lines. Throws when no size fits: the words are too long for the box,
// and the fix is fewer or shorter words, never smaller type or a cut.
export function fitHeadline(headline, measure, { box = HEAD, min = SIZES.min, max = SIZES.max } = {}) {
  const ws = words(headline);
  if (ws.length < MIN_WORDS || ws.length > MAX_WORDS) throw new Error(`the headline has ${ws.length} word(s); it has ${MIN_WORDS}-${MAX_WORDS}`);
  let best = null;
  for (const lines of breakings(ws)) {
    // the size the widest line and the line count allow, then down in steps of 2 px until every ink box is inside
    const unit = lines.map(l => measure(l, 100));
    const byWidth = Math.min(...unit.map(m => box.w * 100 / Math.max(m.width, m.right + Math.max(0, m.left))));
    const byHeight = box.h / (LINE * (lines.length - 1) + BLOCK_TAIL);
    let size = Math.floor(Math.min(max, byWidth, byHeight));
    for (; size >= min; size -= 2) {
      const placed = place(lines, size, measure, box);
      if (placed.every(p => inside(box, p.ink))) {
        if (!best || size > best.size || (size === best.size && lines.length < best.lines.length)) best = { size, lines: placed };
        break;
      }
    }
  }
  if (!best) {
    const longest = ws.reduce((a, b) => (measure(b, 100).width > measure(a, 100).width ? b : a));
    const need = Math.floor(box.w * 100 / measure(longest, 100).width);
    throw new Error(`the headline "${ws.join(' ')}" does not fit at ${min} px or more ("${longest}" alone fits only up to ${need} px): use fewer or shorter words`);
  }
  return best;
}

// Lines of one size, the block centred in the box's height, each line left-aligned.
export function place(lines, size, measure, box = HEAD) {
  const blockH = size * (LINE * (lines.length - 1) + BLOCK_TAIL), top = box.y + (box.h - blockH) / 2;
  return lines.map((text, i) => {
    const y = top + size * (ASCENT + LINE * i), m = measure(text, size);
    return { text, x: box.x, y, size, ink: inkBox(m, box.x, y) };
  });
}

// One line of text (the tag, the channel's name): the largest size from max down to min whose ink fits the box.
export function fitLine(text, measure, box, max, min) {
  for (let size = max; size >= min; size--) {
    const m = measure(text, size), y = box.y + (box.h + m.ascent - m.descent) / 2, ink = inkBox(m, box.x, y);
    if (inside(box, ink)) return { text, x: box.x, y, size, ink };
  }
  throw new Error(`"${text}" does not fit in ${box.w}x${box.h} px at ${min} px or more: shorten it`);
}

// Where each word of a line starts, for the word drawn in the accent colour.
export function wordStarts(line, size, measure) {
  const ws = line.split(' '), xs = []; let x = 0;
  for (let i = 0; i < ws.length; i++) { xs.push(x); x += measure(ws[i] + ' ', size).width; }
  return xs;
}

// What the text of a finished layout must keep clear of: every ink box inside its own box and on the canvas, none
// in the badge zone. Returns the problems ([] when there are none).
export function layoutProblems(items) {
  const bad = [], canvas = { x: 0, y: 0, ...THUMB };
  for (const it of items) {
    if (!inside(canvas, it.ink)) bad.push(`"${it.text}" runs off the thumbnail`);
    else if (it.box && !inside(it.box, it.ink)) bad.push(`"${it.text}" is cut by its box (${it.role})`);
    if (overlaps(BADGE, it.ink)) bad.push(`"${it.text}" reaches into the duration badge zone (bottom right)`);
    if (it.role === 'headline' && it.size < SIZES.min) bad.push(`"${it.text}" is ${it.size} px; the headline is at least ${SIZES.min} px`);
  }
  return bad;
}
