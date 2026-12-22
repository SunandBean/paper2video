#!/usr/bin/env node
// Motion pass (experimental, v0.9 candidate): what changes on screen over time, and in which order.
// Diagnostic only. It never fails a job, changes no grader and writes nothing outside <job>/build/motion/ (or --out).
//
//   p2v motion <job> --plan              lint <job>/motion.json (the planned visual beats) against script.json; no media needed
//   p2v motion <job> [--out DIR] [--label NAME] [--no-strips] [--json]
//                                         read the finished MP4 frame by frame with build/timing.json and write
//                                         motion.json (measurements and candidates), time-ordered frame strips and
//                                         MOTION_brief.md (what a reviewer rules on)
//
// Two questions, kept apart:
//   Motion Quality (MQ)        how a change happens: in one frame, too fast, the picture blanking, motion that loops
//   Visual Storytelling (VS)   what the viewer is shown when: narration over an unchanged picture, a verdict shown
//                              before the picture that explains it, a planned beat that is missing or out of order
// Nothing here rewards the amount of motion: there is no score, only candidates a reviewer rules on
// (REAL / INTENDED / FALSE-POSITIVE), each with scene, time, the measurement behind it and a direction for the fix.
// A still picture is a candidate only when it lasts through whole sentences, and never when motion.json plans a hold.
//
// The preview sheets (render.mjs --preview) are one still per sentence, and scanPops (engine/main.js) finds what
// appears out of empty background in one frame. Neither sees order or duration; this pass reads every frame of the MP4.
// Landscape jobs only for now.
import fs from 'node:fs';
import path from 'node:path';
import { spawn, spawnSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import { isMain, jobsDir, resolveFfmpeg, toolsRequire, jobFormat, JOB_REF_RE, mp4Path } from './lib.mjs';
import { isPortrait } from '../engine/format.mjs';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const USAGE = 'usage: p2v motion <job> --plan | p2v motion <job> [--out DIR] [--label NAME] [--no-strips] [--json]';

// Every threshold in one place. Fractions are of the analysed picture (captions, label chip and progress bar left out).
export const CFG = {
  w: 480, h: 270,          // frames are read at quarter size, as scanPops does
  cell: 5,                 // and averaged into 5 x 5 cells (20 x 20 px of the video): compression noise averages out
  top: 130 / 1080, bottom: 870 / 1080,   // the band analysed (the same band scanPops reads)
  lagS: 0.27,              // a cell is "changing" when it differs from itself this long ago (a slow fade moves too little per frame)
  cellLag: 5, cellStep: 3, cellFast: 8, cellNet: 8,   // brightness steps (of 255) that count, per comparison
  quiet: 0.0012,           // below this share of cells changing: nothing moves
  build: 0.010,            // from this share: something is being drawn, faded or moved (a small cursor or pulse stays below)
  onset: 0.0015,           // frame-to-frame share that marks where a build really starts and ends
  mergeS: 0.25,            // builds this close together are one
  edge: [0.6, 0.4],        // seconds left out at the start and end of a scene: the engine fades every scene through black
  revealNet: 0.010,        // a sentence whose picture ends this different from how it began shows something new
  holdNoteS: 8,            // a stretch with no build and no new text this long is listed: a candidate if the picture is unchanged this long, a note if it still moves
  holdStillS: 7,           // ...and it is a candidate when the picture is the same for this long inside it (1 s is left for the tail and lead-in of its neighbours)
  holdNet: 0.003,          // ...unless the picture did change this much without a build (small marks)
  loopS: 6, loopNet: 0.010,      // motion that runs this long and ends where it began
  snap: { jump: 40, still: 12, minPx: 40, cont: 0.15, cut: 0.30, mergeS: 0.3 },   // one-frame changes (quarter-size pixels)
  abruptS: 0.17, abruptNet: 0.015,   // a build shorter than this (the authoring guide asks for 0.2-0.4 s)
  blank: { drop: 0.35, back: 0.8, withinS: 1.5, refS: [1.0, 0.4], minInk: 0.03 },
  demoNet: 0.05,           // a later change this large counts as "the picture that explains it" for a verdict label
  block: { withinS: 0.5, words: 30, stillS: 4 },   // this many words of new text at once, then a still picture this long
  onsetGapS: 1.0,          // changes this far apart in one sentence are separate steps
  slackS: 0.3,             // a label may come in this much before its sentence starts (REVEAL_SLACK in rules.py)
  settleS: 1.5, tailS: 3,  // "one change at the start, then still": settled within settleS and unchanged for tailS or more
};

// ---------- reading the video ----------

// One pass over the frames (Uint8Array, w*h luminance each). Keeps the cell grid of every frame and finds one-frame changes.
export class Meter {
  constructor({ fps = 30, cfg = CFG } = {}) {
    const { w, h, cell: c } = cfg;
    Object.assign(this, { fps, cfg, w, h, gw: w / c, gh: h / c });
    this.r0 = Math.ceil(cfg.top * h / c); this.r1 = Math.floor(cfg.bottom * h / c);
    this.cells = this.gw * this.gh; this.M = (this.r1 - this.r0) * this.gw;
    this.lag = Math.max(2, Math.round(cfg.lagS * fps));
    this.G = []; this.a1 = []; this.a1f = []; this.aL = []; this.mean = []; this.snaps = []; this.buf = []; this.n = 0;
  }
  grid(Q) {
    const { w, gw, gh, cfg: { cell: c } } = this, g = new Uint8Array(gw * gh), k = 1 / (c * c);
    for (let gy = 0; gy < gh; gy++) for (let gx = 0; gx < gw; gx++) {
      let s = 0; for (let y = gy * c; y < gy * c + c; y++) { const o = y * w + gx * c; for (let x = 0; x < c; x++) s += Q[o + x]; }
      g[gy * gw + gx] = Math.round(s * k);
    }
    return g;
  }
  share(a, b, thr) { const { gw, r0, r1 } = this; let n = 0; for (let i = r0 * gw, e = r1 * gw; i < e; i++) if (Math.abs(a[i] - b[i]) >= thr) n++; return n / this.M; }
  push(Q) {
    const { cfg, G, lag, gw, r0, r1 } = this, g = this.grid(Q), f = this.n++;
    G.push(g);
    const p = f > 0 ? G[f - 1] : g, q = f >= lag ? G[f - lag] : G[0];
    this.a1.push(this.share(g, p, cfg.cellStep)); this.a1f.push(this.share(g, p, cfg.cellFast)); this.aL.push(this.share(g, q, cfg.cellLag));
    let m = 0; for (let i = r0 * gw, e = r1 * gw; i < e; i++) m += g[i]; this.mean.push(m / this.M);
    this.buf.push({ f, Q: Uint8Array.from(Q) }); if (this.buf.length > 7) this.buf.shift();
    if (this.buf.length === 7 && this.a1[f - 3] > 0) this.snapAt();
  }
  // The scanPops test on decoded frames: pixels that are still, jump in one frame, and are still again, with nothing
  // moving right next to them (the edge of something that moves jumps too, and is motion, not a snap).
  snapAt() {
    const { w, h, cfg, fps } = this, S = cfg.snap, [b0, b1, b2, b3, b4, , b6] = this.buf.map(b => b.Q), f = this.buf[3].f;
    const top = Math.round(cfg.top * h), bottom = Math.round(cfg.bottom * h), n = w * h, mask = new Uint8Array(n);
    let cnt = 0, x0 = w, y0 = h, x1 = 0, y1 = 0, fromBg = 0, toBg = 0;
    const hist = new Uint32Array(64); for (let p = top * w; p < bottom * w; p += 3) hist[b2[p] >> 2]++;
    let bi = 0; for (let i = 1; i < 64; i++) if (hist[i] > hist[bi]) bi = i;
    const bg = (bi << 2) + 2;
    for (let y = top; y < bottom; y++) for (let x = 0, p = y * w; x < w; x++, p++) {
      const v = b3[p], u = b2[p];
      if (Math.abs(v - u) < S.jump) continue;
      if (Math.abs(u - b0[p]) >= S.still || Math.abs(u - b1[p]) >= S.still || Math.abs(v - b4[p]) >= S.still || Math.abs(v - b6[p]) >= S.still) continue;
      mask[p] = 1; cnt++; if (x < x0) x0 = x; if (x > x1) x1 = x; if (y < y0) y0 = y; if (y > y1) y1 = y;
      if (Math.abs(u - bg) < 10) fromBg++; if (Math.abs(v - bg) < 10) toBg++;
    }
    if (cnt < S.minPx) return;
    let ring = 0, moved = 0;
    for (let y = Math.max(top, y0 - 2); y <= Math.min(bottom - 1, y1 + 2); y++) for (let x = Math.max(0, x0 - 2); x <= Math.min(w - 1, x1 + 2); x++) {
      const p = y * w + x; if (mask[p]) continue;
      let near = false; for (let dy = -2; dy <= 2 && !near; dy++) for (let dx = -2; dx <= 2; dx++) { const q = p + dy * w + dx; if (q >= 0 && q < n && mask[q]) { near = true; break; } }
      if (!near) continue; ring++;
      if (Math.abs(b6[p] - b3[p]) >= S.jump || Math.abs(b2[p] - b0[p]) >= S.jump) moved++;
    }
    if (moved > ring * S.cont) return;
    const k = 1920 / w, last = this.snaps[this.snaps.length - 1], r2 = v => Math.round(100 * v) / 100;
    if (last && (f - last.f) / fps < S.mergeS) { last.px += Math.round(cnt * k * k); last.share = Math.max(last.share, cnt / ((bottom - top) * w)); return; }
    this.snaps.push({ f, px: Math.round(cnt * k * k), share: cnt / ((bottom - top) * w), box: [x0 * k, y0 * k, (x1 - x0 + 1) * k, (y1 - y0 + 1) * k].map(Math.round), from_bg: r2(fromBg / cnt), to_bg: r2(toBg / cnt) });
  }
  // share of cells whose value differs between two frames: what is different on screen, however it got there
  net(fa, fb) { const a = this.G[Math.max(0, Math.min(this.n - 1, fa))], b = this.G[Math.max(0, Math.min(this.n - 1, fb))]; return this.share(a, b, this.cfg.cellNet); }
  box(fa, fb) {
    const { gw, r0, r1, cfg } = this, a = this.G[Math.max(0, Math.min(this.n - 1, fa))], b = this.G[Math.max(0, Math.min(this.n - 1, fb))], k = cfg.cell * 1920 / this.w;
    let x0 = gw, y0 = r1, x1 = -1, y1 = -1;
    for (let y = r0; y < r1; y++) for (let x = 0; x < gw; x++) if (Math.abs(a[y * gw + x] - b[y * gw + x]) >= cfg.cellNet) { if (x < x0) x0 = x; if (x > x1) x1 = x; if (y < y0) y0 = y; if (y > y1) y1 = y; }
    return x1 < 0 ? null : [x0 * k, y0 * k, (x1 - x0 + 1) * k, (y1 - y0 + 1) * k].map(Math.round);
  }
}

// Frames of the MP4 as luminance, in order (ffmpeg decodes; flat graphics decode at well over real time).
export function decode(ffmpeg, mp4, { w, h }, onFrame) {
  return new Promise((resolve, reject) => {
    const p = spawn(ffmpeg, ['-v', 'error', '-nostdin', '-i', mp4, '-map', '0:v:0', '-vf', `scale=${w}:${h}:flags=area,format=gray`, '-f', 'rawvideo', '-pix_fmt', 'gray', 'pipe:1'], { stdio: ['ignore', 'pipe', 'pipe'] });
    const n = w * h; let parts = [], have = 0, err = '';
    p.stdout.on('data', d => {
      parts.push(d); have += d.length;
      if (have < n) return;
      let buf = parts.length === 1 ? parts[0] : Buffer.concat(parts), o = 0;
      for (; buf.length - o >= n; o += n) onFrame(buf.subarray(o, o + n));
      parts = o < buf.length ? [buf.subarray(o)] : []; have = buf.length - o;
    });
    p.stderr.on('data', d => { err += d; });
    p.on('error', reject);
    p.on('close', code => code === 0 ? resolve() : reject(new Error(`ffmpeg could not read ${mp4}: ${err.trim().split('\n').pop()}`)));
  });
}

// ---------- the script and the text on screen ----------

const r2 = v => Math.round(v * 100) / 100, r3 = v => Math.round(v * 1000) / 1000, pct = v => (v * 100).toFixed(v < 0.1 ? 1 : 0) + '%';
const words = s => String(s).toLowerCase().match(/[a-z][a-z'-]*[a-z]|[a-z]|\d+(?:\.\d+)?/g) || [];

// Words that state an outcome. Used only to find badge-like labels worth a reviewer's look, in jobs without a motion
// plan: a hint, not a judgement, and a weak one in a paper whose subject is passing and failing. A plan (motion.json)
// names its result beats itself and needs no word list.
const GOOD = /\b(?:pass(?:es|ed|ing)?|accept(?:s|ed)?|correct|caught|solved|wins?)\b|[✓✔]/i;
const BAD = /\b(?:fail(?:s|ed|ing|ure|ures)?|reject(?:s|ed)?|incorrect|wrong|missed|unsolved|broken|loses?)\b|[✗✘]/i;
// +1 / -1 for a label that states one outcome; 0 for none, and for one that names both ("pass to fail" is a category, not a verdict)
export const verdictOf = s => { const g = GOOD.test(s), b = BAD.test(s); return g === b ? 0 : g ? 1 : -1; };

// timing.json scenes with absolute sentence windows. Sentence k's window runs to the next sentence's start (S.P(k) in the engine).
export function layout(timing, script) {
  const pairs = Object.fromEntries((script?.scenes || []).map(s => [s.id, s.s || []]));
  return timing.map((sc, i) => {
    const sents = sc.sents.map((x, k) => {
      const start = sc.start + x.start, next = k + 1 < sc.sents.length ? sc.start + sc.sents[k + 1].start : sc.start + sc.dur;
      const pair = (pairs[sc.id] || [])[k] || [x.sub || '', x.sub || ''];
      return { ref: `${sc.id}.${k}`, k, start, end: start + x.dur, next, sub: pair[0], voice: pair[1] };
    });
    return { id: sc.id, i, start: sc.start, end: sc.start + sc.dur, dur: sc.dur, sents, bookend: i === 0 || i === timing.length - 1 };
  });
}

// On-screen strings of a scene with the time each first showed, captions and the scene's label chip left out.
export function labels(onscreen, scene, script) {
  const items = (onscreen?.items || []).filter(it => it.scene === scene.id && typeof it.t === 'number');
  const subs = scene.sents.map(s => s.sub.replace(/\s+/g, ' ').trim());
  const chip = String((script?.scenes || []).find(s => s.id === scene.id)?.label || '').trim();
  const caption = t => subs.some(s => s === t || s.endsWith(t) || (s.startsWith(t) && t.length >= 8) || (s.includes(t) && words(t).length >= 4));   // a wrapped caption's short last line ("pass.") is drawn too
  return items.map(it => ({ text: String(it.text).replace(/\s+/g, ' ').trim(), t: scene.start + it.t }))
    .filter(it => it.text && it.text !== chip && !caption(it.text)).sort((a, b) => a.t - b.t);
}

// ---------- the motion plan (motion.json) ----------

export const ROLES = ['context', 'cause', 'result', 'emphasis', 'hold'];

// Lint the plan against the script. Errors make the plan unusable; notes are for the writer.
export function lintPlan(plan, script) {
  const errors = [], notes = [], E = m => errors.push(m), N = m => notes.push(m);
  if (!plan || typeof plan !== 'object' || Array.isArray(plan)) return { errors: ['motion.json: expected an object'], notes };
  if (plan.version !== 1) E('version: expected 1');
  if (!plan.scenes || typeof plan.scenes !== 'object' || Array.isArray(plan.scenes)) { E('scenes: expected { "<scene id>": { "beats": [...] } }'); return { errors, notes }; }
  const scenes = script?.scenes || [], ids = scenes.map(s => s.id);
  for (const sid of Object.keys(plan.scenes)) if (!ids.includes(sid)) E(`${sid}: no such scene in script.json`);
  scenes.forEach((sc, i) => {
    const p = plan.scenes[sc.id], n = (sc.s || []).length, inner = i > 0 && i < scenes.length - 1;
    if (!p) { if (inner && n >= 2) N(`${sc.id}: no beats planned (${n} sentences). Say what the viewer sees change with each, or plan a hold.`); return; }
    const order = p.order ?? 'cause_first';
    if (!['cause_first', 'result_first'].includes(order)) E(`${sc.id}.order: use cause_first or result_first`);
    if (order === 'result_first' && !(typeof p.why === 'string' && p.why.trim().split(/\s+/).length >= 3)) E(`${sc.id}: result_first needs "why" (what the viewer gains from seeing the result first)`);
    if (!Array.isArray(p.beats) || !p.beats.length) { E(`${sc.id}.beats: expected a list`); return; }
    const seen = new Map(), at = b => Number(String(b.at).split('.').pop());
    p.beats.forEach((b, j) => {
      const here = `${sc.id}.beats[${j}]`;
      if (!b || typeof b !== 'object') { E(`${here}: expected an object`); return; }
      if (!(typeof b.id === 'string' && /^[a-z0-9][a-z0-9_-]*$/.test(b.id))) E(`${here}.id: lower-case letters, digits, - and _`);
      else if (seen.has(b.id)) E(`${here}.id: "${b.id}" is used twice in ${sc.id}`); else seen.set(b.id, b);
      const m = /^(.+)\.(\d+)$/.exec(String(b.at ?? ''));
      if (!m || m[1] !== sc.id || Number(m[2]) >= n) E(`${here}.at: expected ${sc.id}.0 to ${sc.id}.${Math.max(0, n - 1)}`);
      if (!ROLES.includes(b.role)) E(`${here}.role: one of ${ROLES.join(', ')}`);
      const change = typeof b.change === 'string' ? b.change.trim() : '';
      if (b.role !== 'hold' && change.split(/\s+/).filter(Boolean).length < 3) E(`${here}.change: say in a few words what the viewer sees change`);
      if (b.text !== undefined && !(Array.isArray(b.text) && b.text.every(t => typeof t === 'string' && t.trim()))) E(`${here}.text: a list of on-screen strings`);
      if (b.after !== undefined && !(Array.isArray(b.after) && b.after.every(t => typeof t === 'string'))) E(`${here}.after: a list of beat ids`);
    });
    for (const b of p.beats) {
      if (!b || typeof b !== 'object') continue;
      for (const dep of b.after || []) {
        const d = seen.get(dep);
        if (!d) E(`${sc.id}: beat "${b.id}" comes after "${dep}", which is not a beat of this scene`);
        else if (at(d) > at(b)) E(`${sc.id}: beat "${b.id}" (${b.at}) is planned before "${dep}" (${d.at}), which it comes after`);
      }
      if (b.role === 'result' && !(b.after || []).length && order !== 'result_first')
        E(`${sc.id}: result beat "${b.id}" names no cause. Add "after": [the beat that produces it], or set the scene's "order" to result_first with a "why".`);
    }
    const covered = new Set(p.beats.filter(b => b && typeof b === 'object').map(at));
    for (let k = 0; k < n; k++) if (!covered.has(k) && inner) N(`${sc.id}.${k}: no beat. The picture does not change while this sentence is said: plan a change or a hold.`);
    const per = {}; for (const b of p.beats) if (b && b.role !== 'hold') per[b.at] = (per[b.at] || 0) + 1;
    for (const [ref, c] of Object.entries(per)) if (c > 3) N(`${ref}: ${c} beats in one sentence. The eye follows one change at a time.`);
  });
  return { errors, notes };
}

// ---------- the diagnosis ----------

// Builds: runs of frames in which a share of the picture is changing, with where each really starts and ends.
export function builds(M, fa, fb) {
  const { cfg, fps, lag } = M, out = [], gap = Math.round(cfg.mergeS * fps);
  let run = null;
  const close = () => {
    let s = run.a, e = run.b;
    for (let f = Math.max(fa, run.a - lag); f <= run.a; f++) if (M.a1[f] >= cfg.onset) { s = f; break; }
    for (let f = run.b; f >= Math.max(s, run.b - lag); f--) if (M.a1[f] >= cfg.onset) { e = f; break; }
    if (e === run.b && M.a1[e] < cfg.onset) e = Math.max(s, run.b - lag);
    let peak = 0, fast = 0; for (let f = run.a; f <= run.b; f++) peak = Math.max(peak, M.aL[f]);
    for (let f = s; f <= e; f++) fast = Math.max(fast, M.a1f[f]);
    out.push({ f0: s, f1: e, t0: s / fps, t1: (e + 1) / fps, dur: (e - s + 1) / fps, peak, fast, net: M.net(s - 1, Math.min(fb, e + 2)), box: M.box(s - 1, Math.min(fb, e + 2)) });
    run = null;
  };
  for (let f = fa; f <= fb; f++) {
    if (M.aL[f] >= cfg.build) { if (run && f - run.b <= gap) run.b = f; else { if (run) close(); run = { a: f, b: f }; } }
  }
  if (run) close();
  return out;
}

// Share of the picture that differs from the scene's background, per frame: how full the frame is.
function inkSeries(M, f0, f1) {
  const { gw, r0, r1 } = M, hist = new Uint32Array(256), step = Math.max(1, Math.floor((f1 - f0) / 40));
  for (let f = f0; f <= f1; f += step) { const g = M.G[f]; for (let i = r0 * gw; i < r1 * gw; i++) hist[g[i]]++; }
  let bg = 0; for (let i = 1; i < 256; i++) if (hist[i] > hist[bg]) bg = i;
  const ink = new Float32Array(f1 - f0 + 1);
  for (let f = f0; f <= f1; f++) { const g = M.G[f]; let n = 0; for (let i = r0 * gw; i < r1 * gw; i++) if (Math.abs(g[i] - bg) >= 10) n++; ink[f - f0] = n / M.M; }
  return ink;
}

const median = a => { const s = [...a].sort((x, y) => x - y); return s.length ? s[s.length >> 1] : 0; };
const FIX = {
  snap: 'Give it its own short fade or growth (0.2-0.4 s: fade(S, k, a, b)), or lerp between the two colours, so the eye sees it arrive.',
  cut: 'Cross-fade the two states over 0.3 s or more, or split the scene where the picture changes.',
  abrupt: 'Stretch the change to 0.2-0.4 s so it reads as a move, not a flicker.',
  blank: 'Keep what stays in place on screen while the rest changes; fade only the part that leaves.',
  block: 'Bring each part in with the sentence (or clause) that names it: S.P(k, a, b) splits one sentence into steps. If the whole panel should stand, move a highlight to the part being said.',
  loop: 'If the motion says nothing the narration needs, hold the picture still. If it does, let it end in the state the next sentence talks about.',
  hold: 'Bring one piece in with the sentence that names it, or move a highlight to what is being said. If the stillness is the point (time to read, a result that should sit), plan it as a hold beat in motion.json.',
  drift: 'Move the change to the sentence the plan names, or change the plan if the scene is right.',
  order: 'Start the result only after its cause is on screen (e.g. fade(S, k, ...) of the later sentence, or a later part of the same one).',
  missing: 'Draw the planned change, or take the beat out of the plan.',
  moving_hold: 'Stop the motion for the hold, or plan what moves as a beat.',
};

export function diagnose(M, timing, script, onscreen = null, plan = null) {
  const { cfg, fps } = M, scenes = layout(timing, script), cands = [], out = [];
  const F = t => Math.max(0, Math.min(M.n - 1, Math.round(t * fps)));
  const sentAt = (sc, t) => sc.sents.find(s => t >= s.start - 1e-6 && t < s.next) || (t < sc.sents[0]?.start ? sc.sents[0] : sc.sents[sc.sents.length - 1]);
  const sentOf = (sc, t) => sentAt(sc, t + cfg.slackS);   // the sentence a label belongs to
  const add = (dim, type, level, sc, t0, t1, evidence, ask, strip, extra = {}) =>
    cands.push({ dim, type, level, scene: sc.id, t0: r2(t0), t1: r2(t1), ref: sentAt(sc, t0)?.ref || null, evidence, ask, fix: FIX[type], strip: [...strip].sort((a, b) => a - b).map(r2), ...extra });
  // how long the picture has been in the state it has at frame fe, looking back to fs at most
  const stillSince = (fs, fe) => { let f = fe; while (f - 3 >= fs && M.net(f - 3, fe) < cfg.holdNet) f -= 3; return f; };
  const drift = (fs, fe) => { let m = 0; for (let f = fs; f <= fe; f++) m += M.aL[f]; return m / Math.max(1, fe - fs + 1); };
  const pops = (onscreen?.pops || []);
  const story = script?.story || {};

  for (const sc of scenes) {
    const wa = sc.start + cfg.edge[0], wb = sc.end - cfg.edge[1], fa = F(wa), fb = F(wb);
    if (fb - fa < fps || !sc.sents.length) { out.push({ id: sc.id, start: r2(sc.start), end: r2(sc.end), bookend: sc.bookend, sentences: [], builds: [], holds: [], outcome_labels: [], text: [], note: 'too short to read' }); continue; }
    const P = plan?.scenes?.[sc.id] || null;
    const ev = builds(M, fa, fb), txt = labels(onscreen, sc, script);
    const snaps = M.snaps.filter(s => s.f >= fa && s.f <= fb).map(s => ({ ...s, t: s.f / fps }));

    // --- per sentence: what the picture did while it was said
    const sentences = sc.sents.map(s => {
      const a = Math.max(wa, s.start), b = Math.min(wb, s.next);
      const mine = ev.filter(e => e.t0 < b && e.t1 > a), neu = txt.filter(x => x.t >= s.start - cfg.slackS && x.t < s.next - cfg.slackS);
      const net = b > a ? M.net(F(a), F(b)) : 0, active = mine.reduce((n, e) => n + Math.max(0, Math.min(b, e.t1) - Math.max(a, e.t0)), 0);
      const first = Math.min(...mine.filter(e => e.t0 >= a - 0.05).map(e => e.t0), ...neu.map(x => x.t), Infinity);
      const kind = (net >= cfg.revealNet || neu.length || s.k === 0) ? 'reveal' : active >= 0.5 ? 'motion' : 'quiet';
      // separate steps inside the sentence, and how long the picture is still at its end
      const starts = [...mine.filter(e => e.t0 >= a - 0.05).map(e => e.t0), ...neu.map(x => x.t)].sort((x, y) => x - y), steps = [];
      for (const t of starts) if (!steps.length || t - steps[steps.length - 1] >= cfg.onsetGapS) steps.push(t);
      // the picture's final state in this sentence: from when on it no longer differs from how it ends (a slow bar counts as change)
      const settled = Math.max(a, stillSince(F(a), F(b)) / fps);
      return { ref: s.ref, start: r2(s.start), end: r2(s.end), next: r2(s.next), kind, net: r3(net), active_s: r2(active), first_change_s: Number.isFinite(first) ? r2(first - s.start) : null,
        steps: steps.map(t => r2(t - s.start)), settle_s: r2(Math.max(0, settled - a)), still_tail_s: r2(Math.max(0, b - settled)), new_text: neu.map(x => x.text) };
    });

    // --- Motion Quality
    for (const s of snaps) {
      const known = pops.some(p => p.scene === sc.id && Math.abs(sc.start + p.t - s.t) < 0.2);
      const isCut = s.share >= cfg.snap.cut, what = s.from_bg >= 0.5 ? 'appears' : s.to_bg >= 0.5 ? 'vanishes' : 'switches';
      add('MQ', isCut ? 'cut' : 'snap', known && !isCut ? 'note' : 'candidate', sc, s.t, s.t,
        `${s.px} px ${what} in one frame at ${s.t.toFixed(2)} s (box x${s.box[0]} y${s.box[1]} ${s.box[2]}x${s.box[3]}; ${pct(s.share)} of the picture)` + (known ? '; also in onscreen.json pops (p2v check lists it)' : '; not in onscreen.json pops'),
        isCut ? 'Does the picture jump to another state mid-scene?' : 'Does this read as a glitch, or as a switch the viewer expects (a step counter, a frame of a played clip)?',
        [s.t - 0.5, s.t - 2 / fps, s.t - 1 / fps, s.t, s.t + 1 / fps, s.t + 0.5], { px: s.px, known_pop: known, crop: isCut ? null : s.box });
    }
    for (const e of ev) {
      if (e.dur <= cfg.abruptS && e.net >= cfg.abruptNet && e.f0 > fa + 2 && e.f1 < fb - 2 && !snaps.some(s => Math.abs(s.t - e.t0) < 0.2))   // not the scene's own fade, cut off by the window
        add('MQ', 'abrupt', 'candidate', sc, e.t0, e.t1, `${pct(e.net)} of the picture changes in ${(e.dur * 1000).toFixed(0)} ms (${Math.round(e.dur * fps)} frames) from ${e.t0.toFixed(2)} s`,
          'Is this change long enough to be seen as a move?', [e.t0 - 0.4, e.t0 - 1 / fps, e.t0 + 1 / fps, e.t0 + 3 / fps, e.t1 + 1 / fps, e.t1 + 0.4]);
    }
    const ink = inkSeries(M, fa, fb), B = cfg.blank;
    for (let f = fa + Math.round(B.refS[0] * fps); f <= fb; f++) {
      const ref = median(ink.subarray(f - fa - Math.round(B.refS[0] * fps), f - fa - Math.round(B.refS[1] * fps)));
      if (ref < B.minInk || ink[f - fa] >= B.drop * ref) continue;
      let low = f, back = -1;
      for (let g = f; g <= Math.min(fb, f + Math.round(B.withinS * fps)); g++) { if (ink[g - fa] < ink[low - fa]) low = g; if (ink[g - fa] >= B.back * ref) { back = g; break; } }
      if (back < 0) { f += Math.round(B.withinS * fps); continue; }   // it left and did not come back: a change of picture, not a blank
      add('MQ', 'blank', 'candidate', sc, f / fps, back / fps, `the picture empties to ${pct(ink[low - fa])} filled (from ${pct(ref)}) at ${(low / fps).toFixed(2)} s and is back ${((back - f) / fps).toFixed(2)} s later`,
        'Does the scene wipe and redraw what was already there?', [f / fps - 0.5, f / fps - 0.1, low / fps, (low + back) / 2 / fps, back / fps, back / fps + 0.4]);
      f = back + Math.round(0.5 * fps);
    }
    // motion that runs long and leaves the picture as it was: stretches between builds in which something small keeps
    // moving and the picture ends (nearly) where it began. A slow bar ends different, so it is a build, not a loop.
    if (!sc.bookend) {
      const inBuild = f => ev.some(e => f >= e.f0 - 2 && f <= e.f1 + M.lag), gap = Math.round(0.5 * fps), runs = [];
      let a = -1, last = -1;
      for (let f = fa; f <= fb + 1; f++) {
        const on = f <= fb && !inBuild(f) && M.aL[f] >= cfg.quiet;
        if (on) { if (a < 0) a = f; last = f; } else if (a >= 0 && (f > fb || inBuild(f) || f - last > gap)) { runs.push([a, last]); a = -1; }
      }
      const loops = runs.filter(([s, e]) => (e - s) / fps >= 1 && M.net(s, e) < cfg.loopNet), total = loops.reduce((n, [s, e]) => n + (e - s + 1) / fps, 0);
      if (total >= cfg.loopS) {
        const [s0] = loops[0], e1 = loops[loops.length - 1][1]; let m = 0, c = 0; for (const [s, e] of loops) for (let f = s; f <= e; f++) { m += M.aL[f]; c++; }
        add('MQ', 'loop', 'note', sc, s0 / fps, (e1 + 1) / fps,
          `something small keeps moving for ${total.toFixed(1)} s of this scene outside its builds (${pct(m / c)} of the picture at a time), and each time the picture ends as it began`,
          'Does this motion show something the narration needs (a running example, a scan), or is it decoration?', Array.from({ length: 6 }, (_, i) => s0 / fps + (e1 - s0) / fps * i / 5), { seconds: r2(total) });
      }
    }

    // --- Visual Storytelling: a still picture under the narration
    const marks = [...ev.map(e => [e.t0, e.t1]), ...txt.map(x => [x.t, x.t]), ...snaps.map(s => [s.t, s.t])].sort((x, y) => x[0] - y[0]);
    const holds = []; let cur = wa;
    for (const [a, b] of [...marks, [wb, wb]]) { if (a - cur >= cfg.holdNoteS) holds.push([cur, a]); cur = Math.max(cur, b); }
    const planned = (P?.beats || []).filter(b => b.role === 'hold').map(b => sc.sents[Number(String(b.at).split('.').pop())]).filter(Boolean);
    const holdRows = holds.map(([a, b]) => {
      const inside = sc.sents.filter(s => s.start >= a - 0.05 && s.end <= b + 0.05), net = M.net(F(a) + 2, F(b) - 2), dur = b - a;
      const before = ev.filter(e => e.t1 <= a + 0.05).pop(), isPlanned = planned.some(s => Math.min(b, s.next) - Math.max(a, s.start) >= 0.5 * Math.min(dur, s.next - s.start));
      return { t0: r2(a), t1: r2(b), dur: r2(dur), whole_sentences: inside.map(s => s.ref), net: r3(net), after_build: before ? r3(before.net) : null, planned: isPlanned };
    });
    for (const h of holdRows) {
      if (sc.bookend || h.planned) continue;
      // A stretch between two detected changes still holds the tail of the one before and the slow start of the one
      // after, and a slow bar or a small mark moves the picture without being a "build". So look for the longest run
      // of frames inside it that are all the same picture, leaving 0.4 s out at each end.
      const trim = Math.round(0.4 * fps), f0 = F(h.t0) + trim, f1 = Math.max(f0 + 1, F(h.t1) - trim); let best = [f0, f0];
      for (let x = f0; x < f1 && f1 - x > best[1] - best[0]; x += 3) { let y = x; while (y + 3 <= f1 && M.net(x, y + 3) < cfg.holdNet) y += 3; if (y - x > best[1] - best[0]) best = [x, y]; }
      const from = best[0] / fps, to = best[1] / fps, stillS = to - from, moving = drift(best[0], best[1]) >= 2 * cfg.quiet, flag = stillS >= cfg.holdStillS && !moving;
      const whole = flag && stillS >= h.dur - 1.2, t0 = flag && !whole ? r2(from) : h.t0, t1 = flag && !whole ? r2(to) : h.t1;
      const inside = sc.sents.filter(s => s.start >= t0 - 0.05 && s.end <= t1 + 0.05).map(s => s.ref);
      add('VS', 'hold', flag ? 'candidate' : 'note', sc, t0, t1,
        `no build and no new text for ${h.dur.toFixed(1)} s (${h.t0.toFixed(1)}-${h.t1.toFixed(1)} s)` + (inside.length ? `, through all of ${inside.join(', ')}` : ', inside one sentence')
        + (whole ? '; the picture is unchanged for all of it' : flag ? `; the picture is unchanged for ${stillS.toFixed(1)} s of it (${from.toFixed(1)}-${to.toFixed(1)} s) and changes slowly in the rest`
          : moving ? '; something small keeps moving' : `; the picture keeps changing slowly (longest unchanged run ${stillS.toFixed(1)} s, ${from.toFixed(1)}-${to.toFixed(1)} s)`),
        'Is the stillness the point here (time to read, a result that should sit), or is the narration carrying the scene alone?',
        [t0 - 0.3, t0 + 0.2, t0 + (t1 - t0) / 3, t0 + 2 * (t1 - t0) / 3, t1 - 0.2, Math.min(sc.end - 0.45, t1 + 0.5)], { whole_sentences: inside, still_from: r2(from), still_s: r2(stillS) });
    }

    // --- Visual Storytelling: a block of text at once, then a still picture
    if (!sc.bookend) {
      const K = cfg.block, groups = [];
      for (const x of txt) { const g = groups[groups.length - 1]; if (g && x.t - g.t0 <= K.withinS) { g.items.push(x); g.t1 = x.t; } else groups.push({ t0: x.t, t1: x.t, items: [x] }); }
      for (const g of groups) {
        const nWords = g.items.reduce((n, x) => n + words(x.text).length, 0); if (nWords < K.words) continue;
        const here = sentOf(sc, g.t0), nextMark = Math.min(...ev.filter(e => e.t0 > g.t1 + 0.6).map(e => e.t0), ...txt.filter(x => x.t > g.t1 + K.withinS).map(x => x.t), wb);
        const settle = Math.max(g.t1, ...ev.filter(e => e.t0 <= g.t1 + 0.3 && e.t1 > g.t0).map(e => e.t1)), still = nextMark - settle;
        if (still < K.stillS) continue;
        if (M.net(F(settle) + 2, F(nextMark) - 2) >= cfg.holdNet || drift(F(settle) + 2, F(nextMark) - 2) >= 2 * cfg.quiet) continue;   // something still grows or moves: not a still panel
        const planHold = (P?.beats || []).some(b => b.role === 'hold' && b.at === here?.ref);
        if (planHold) continue;
        add('VS', 'block', 'note', sc, g.t0, nextMark,
          `${g.items.length} strings (${nWords} words) come on within ${Math.max(0.1, g.t1 - g.t0).toFixed(1)} s at ${g.t0.toFixed(2)} s (${here?.ref}); the picture is then still for ${still.toFixed(1)} s while the narration goes on`,
          'Is this a panel that is meant to come in whole and be walked through (then does anything point at the part being said)? Or should its pieces arrive as they are named?',
          [g.t0 - 0.3, settle + 0.2, settle + still / 3, settle + 2 * still / 3, nextMark - 0.2, Math.min(sc.end - 0.45, nextMark + 0.6)], { strings: g.items.length, words: nWords, still_s: r2(still) });
      }
    }

    // --- Outcome labels, as hints only (jobs without a plan). A blind reading of the six videos of 2612.25276 found every
    // candidate this word list produced to be a false alarm (a premise shown as context, the two outputs of a grader
    // box, a later change that was about something else), so it flags nothing: it lists where an outcome badge shows
    // a sentence or more before the next large change, and whether the narration has stated that outcome by then.
    const hints = [];
    if (!sc.bookend && !P) {
      const groups = [];
      for (const L of txt) {
        const pol = words(L.text).length <= 3 ? verdictOf(L.text) : 0; if (!pol) continue;   // a badge, not a phrase
        const g = groups[groups.length - 1]; if (g && L.t - g.t <= 0.3) { g.labels.push(L.text); g.pol.add(pol); } else groups.push({ t: L.t, labels: [L.text], pol: new Set([pol]) });
      }
      for (const g of groups) {
        const here = sentOf(sc, g.t), demo = ev.find(e => e.t0 >= here.next - 0.05 && e.net >= cfg.demoNet); if (!demo) continue;   // the next large change comes in a later sentence
        const heard = sc.sents.filter(s => s.k <= here.k).map(s => s.voice).join(' ');
        hints.push({ t: r2(g.t), ref: here.ref, labels: g.labels, narration_states_it: [...g.pol].every(p => (p > 0 ? GOOD : BAD).test(heard)), next_change: r2(demo.t0), next_ref: sentAt(sc, demo.t0)?.ref,
          story: ['payoff', 'problem'].filter(r => story[r] === here.ref), strip: [g.t - 0.5, g.t + 0.4, (g.t + demo.t0) / 2, demo.t0 + 0.2, (demo.t0 + demo.t1) / 2, demo.t1 + 0.2].sort((x, y) => x - y).map(r2) });
      }
    }

    // --- the plan against the picture
    const beats = [];
    if (P) {
      const cues = Object.fromEntries((onscreen?.cues || []).filter(c => c.scene === sc.id).map(c => [c.id, sc.start + c.t]));
      for (const b of P.beats || []) {
        const s = sc.sents[Number(String(b.at).split('.').pop())]; if (!s) continue;
        const anchors = (b.text || []).map(t => txt.find(x => x.text === t.trim())?.t).filter(v => v !== undefined);
        const onset = b.id in cues ? cues[b.id] : anchors.length ? Math.min(...anchors) : null, how = b.id in cues ? 'cue' : anchors.length ? 'text' : null;
        const row = sentences[s.k], a = Math.max(wa, s.start), e = Math.min(wb, s.next), moving = ev.filter(x => x.t0 < e && x.t1 > a + 0.3 && x.t0 >= a - 0.05);
        beats.push({ id: b.id, role: b.role, at: b.at, onset: onset === null ? null : r2(onset), measured_by: how });
        if (b.role === 'hold') { if (moving.length) add('VS', 'moving_hold', 'note', sc, moving[0].t0, moving[0].t1, `beat "${b.id}" plans a hold in ${b.at}, but ${pct(moving[0].net)} of the picture changes from ${moving[0].t0.toFixed(2)} s`, 'Is the planned hold really still?', [a, moving[0].t0, (moving[0].t0 + moving[0].t1) / 2, moving[0].t1, e - 0.2], { beat: b.id }); continue; }
        if (onset !== null && (onset < s.start - 0.3 || onset >= s.next))
          add('VS', 'drift', 'candidate', sc, onset, onset, `beat "${b.id}" is planned for ${b.at} (${s.start.toFixed(2)}-${s.next.toFixed(2)} s) and shows at ${onset.toFixed(2)} s (${sentAt(sc, onset)?.ref}; measured by ${how})`, 'Does the scene follow the plan here?', [onset - 0.5, onset + 0.1, onset + 0.6, s.start + 0.3], { beat: b.id });
        if (onset === null && row.kind === 'quiet')
          add('VS', 'missing', 'candidate', sc, s.start, s.next, `beat "${b.id}" (${b.role}: ${b.change}) is planned for ${b.at}, and nothing changes on screen in that sentence (${pct(row.net)} different, no build)`, 'Was the planned change drawn?', [s.start + 0.1, (s.start + s.next) / 2, s.next - 0.15], { beat: b.id });
      }
      if ((P.order ?? 'cause_first') !== 'result_first') for (const b of P.beats || []) for (const dep of b.after || []) {
        const x = beats.find(v => v.id === b.id), d = beats.find(v => v.id === dep);
        if (x && d && x.onset !== null && d.onset !== null && x.onset < d.onset)
          add('VS', 'order', 'candidate', sc, x.onset, d.onset, `"${b.id}" (${b.role}) shows at ${x.onset.toFixed(2)} s, ${(d.onset - x.onset).toFixed(2)} s before "${dep}" (${d.role}) at ${d.onset.toFixed(2)} s; the plan puts it after`, 'Does the viewer see the result before its cause?', [x.onset - 0.4, x.onset + 0.2, (x.onset + d.onset) / 2, d.onset + 0.2, d.onset + 0.8], { beat: b.id, after: dep });
      }
      for (const b of beats) if (b.onset === null && b.role !== 'hold') b.note = 'not measurable: give the beat a "text" anchor or draw it with cue()';
    }

    out.push({
      id: sc.id, start: r2(sc.start), end: r2(sc.end), bookend: sc.bookend, planned: !!P, sentences,
      builds: ev.map(e => ({ t0: r2(e.t0), t1: r2(e.t1), dur: r2(e.dur), net: r3(e.net), peak: r3(e.peak), ref: sentAt(sc, e.t0)?.ref, box: e.box })),
      holds: holdRows, outcome_labels: hints, text: txt.map(x => ({ t: r2(x.t), text: x.text })), ...(P ? { beats } : {}),
    });
  }
  cands.sort((a, b) => a.t0 - b.t0);
  const n = { MQ: 0, VS: 0 }; for (const c of cands) c.id = `${c.dim}-${String(++n[c.dim]).padStart(2, '0')}`;
  const all = out.flatMap(s => s.bookend ? [] : s.sentences), count = (dim, level) => cands.filter(c => c.dim === dim && c.level === level).length;
  return {
    diagnostic_only: true,
    note: 'Candidates for a reviewer to rule on. Not a score: more or less motion is not better, and counts do not rank videos.',
    fps, frames: M.n, seconds: r2(M.n / fps), planned: !!plan,
    summary: {
      motion_quality: { candidates: count('MQ', 'candidate'), notes: count('MQ', 'note') },
      visual_storytelling: { candidates: count('VS', 'candidate'), notes: count('VS', 'note') },
      sentences: { total: all.length, reveal: all.filter(s => s.kind === 'reveal').length, motion: all.filter(s => s.kind === 'motion').length, quiet: all.filter(s => s.kind === 'quiet').length },
      // How the picture keeps time with the voice. A description for the reviewer, not a target: a video is not better for a higher or lower value.
      cadence: {
        start_then_still: all.filter(s => s.settle_s <= cfg.settleS && s.still_tail_s >= cfg.tailS).length,   // the picture is final within 1.5 s of the sentence start and then unchanged for 3 s or more
        median_still_tail_s: r2(median(all.map(s => s.still_tail_s))),   // how long the picture has been final when a sentence ends
        several_steps: all.filter(s => s.steps.length >= 2).length,      // sentences in which builds or labels arrive at two or more separate times
        building_share: r3(all.reduce((n, s) => n + s.active_s, 0) / Math.max(1e-9, all.reduce((n, s) => n + (s.next - s.start), 0))),
      },
    },
    candidates: cands, scenes: out,
  };
}

// ---------- strips and the reviewer's brief ----------

// Frames at the given times, left to right, top to bottom, each stamped with its time.
// The time stamp on a strip needs ffmpeg's drawtext, which some builds leave out (Homebrew's ffmpeg has no freetype).
// Use the ffmpeg found if it has it, else the one in the tools folder, else write the strips without stamps.
export function stripFfmpeg(ffmpeg, root) {
  const has = ff => { const r = spawnSync(ff, ['-hide_banner', '-filters'], { encoding: 'utf8' }); return r.status === 0 && /\bdrawtext\b/.test(r.stdout || ''); };
  if (has(ffmpeg)) return { ffmpeg, stamp: true };
  try { const p = toolsRequire(root)('ffmpeg-static'); if (p && fs.existsSync(p) && has(p)) return { ffmpeg: p, stamp: true }; } catch { /* no tools folder */ }
  return { ffmpeg, stamp: false };
}

export function strip(ffmpeg, mp4, times, file, { cols = 6, w = 384, total = Infinity, stamp = true, crop = null } = {}) {
  let cropF = '', ar = 9 / 16;
  if (crop) { const m = 60, x = Math.max(0, crop[0] - m) & ~1, y = Math.max(0, crop[1] - m) & ~1, cw = Math.min(1920 - x, crop[2] + 2 * m) & ~1, ch = Math.min(1080 - y, crop[3] + 2 * m) & ~1; cropF = `crop=${cw}:${ch}:${x}:${y},`; ar = ch / cw; }
  const ts = times.map(t => Math.max(0, Math.min(total - 0.04, t))), h = Math.max(40, Math.round(w * ar) & ~1), n = ts.length, c = Math.min(cols, n), rows = Math.ceil(n / c);
  const font = path.join(ROOT, 'engine', 'fonts', 'LiberationSans-Bold.ttf').replace(/\\/g, '/').replace(/:/g, '\\:');
  const args = ['-y', '-v', 'error', '-nostdin'];
  for (const t of ts) args.push('-ss', t.toFixed(3), '-i', mp4);
  const one = i => `[${i}:v]${cropF}scale=${w}:${h}` + (stamp ? `,drawbox=x=0:y=0:w=118:h=30:color=black@0.75:t=fill,drawtext=fontfile='${font}':text='${ts[i].toFixed(2)}s':x=8:y=6:fontsize=20:fontcolor=white` : '') + `,pad=${w + 4}:${h + 4}:2:2:color=0x333333[s${i}]`;
  const layout = ts.map((_, i) => `${(i % c) * (w + 4)}_${Math.floor(i / c) * (h + 4)}`).join('|');
  const fc = ts.map((_, i) => one(i)).join(';') + ';' + (n === 1 ? '[s0]null[o]' : ts.map((_, i) => `[s${i}]`).join('') + `xstack=inputs=${n}:layout=${layout}:fill=black[o]`);
  const r = spawnSync(ffmpeg, [...args, '-filter_complex', fc, '-map', '[o]', '-frames:v', '1', '-q:v', '4', file], { encoding: 'utf8' });
  if (r.status !== 0) throw new Error(`strip ${path.basename(file)}: ${String(r.stderr).trim().split('\n').pop()}`);
  return { file, times: ts.map(r2), cols: c, rows };
}

// For each scene: three frames per sentence (start, middle, end of its window), one row per sentence.
export function sceneTimes(scene) { return scene.sentences.flatMap(s => { const d = s.next - s.start; return [s.start + Math.min(0.25, d * 0.1), s.start + d * 0.55, s.next - Math.min(0.12, d * 0.05)]; }); }

export function brief(R, { label = 'this video', strips = {} } = {}) {
  const L = [], S = R.summary, tick = v => v ? `\`${v}\`` : 'none';
  L.push(`# Motion pass: ${label}`, '',
    'Diagnostic only. This is not verification and not a score: nothing here passes or fails the video, and a video with more motion is not better.',
    'Each candidate is a place where the frames, read in order with the narration timing, suggest something a viewer may notice. Rule on each one in MOTION.md:', '',
    '    <id>  REAL | INTENDED | FALSE-POSITIVE  -  one line: what the frames show, and (for REAL) what to change', '',
    'Look at the strip before ruling. Frames run left to right in time; each is stamped with its time in the video.',
    'Rule the two parts separately. A scene can move well and tell its story in the wrong order, or the reverse.', '',
    '## Motion Quality: how changes happen',
    'Ask: does anything jump, flicker or blank that should arrive smoothly? Does anything move that says nothing?',
    'A switch the viewer expects (a counter stepping, a clip frame changing) is INTENDED. A still picture is not a motion fault.', '',
    '## Visual Storytelling: what is shown when',
    'Ask: does the viewer see the cause before the result, and does the picture change with the sentence that needs it?',
    'A result shown first on purpose (a hook, the payoff of the opening) is INTENDED when the narration states it there and the explanation follows at once.',
    'Without a plan this pass cannot tell cause from result: read the scene tables and strips for it yourself. The "outcome label" lines only point at places to look.',
    'A hold that gives time to read a result is INTENDED. A hold is REAL only when the narration moves on to things the picture never shows.', '',
    `Read: ${R.seconds} s, ${R.frames} frames at ${R.fps} fps. Plan (motion.json): ${R.planned ? 'yes' : 'none (legacy mode: order is hinted from labels only)'}.`,
    `Motion Quality: ${S.motion_quality.candidates} candidate(s), ${S.motion_quality.notes} note(s). Visual Storytelling: ${S.visual_storytelling.candidates} candidate(s), ${S.visual_storytelling.notes} note(s).`,
    `Sentences (title and end scenes left out): ${S.sentences.total}; the picture gains something in ${S.sentences.reveal}, only moves in ${S.sentences.motion}, and does not change in ${S.sentences.quiet}.`,
    `How the picture keeps time with the voice (a description, not a target): in ${S.cadence.start_then_still} of ${S.sentences.total} sentence(s) the picture is final within 1.5 s and then unchanged for 3 s or more; in ${S.cadence.several_steps} it arrives in several steps; when a sentence ends the picture has been final for ${S.cadence.median_still_tail_s.toFixed(1)} s (median); a build is running during ${pct(S.cadence.building_share)} of the narrated time.`, '');
  for (const [dim, title] of [['MQ', 'Motion Quality'], ['VS', 'Visual Storytelling']]) {
    const rows = R.candidates.filter(c => c.dim === dim);
    L.push(`## ${title} candidates`, '');
    if (!rows.length) { L.push('None found by the measurements. That is not a pass: look at the scene strips below.', ''); continue; }
    for (const c of rows) L.push(`### ${c.id} · ${c.type} · ${c.level} · scene \`${c.scene}\` · ${c.t0.toFixed(2)}${c.t1 > c.t0 ? `-${c.t1.toFixed(2)}` : ''} s (${c.ref})`,
      `- Evidence: ${c.evidence}.`, `- Question: ${c.ask}`, `- If REAL: ${c.fix}`, `- Strip: ${tick(strips[c.id])} (frames at ${c.strip.map(t => t.toFixed(2)).join(', ')} s)`, '');
  }
  L.push('## Scenes in time order', '', 'One row per sentence: what the picture did while it was said. `reveal` = something new is on screen at the end, `motion` = it moved and ended as it began, `quiet` = no change.', '');
  for (const sc of R.scenes) {
    L.push(`### \`${sc.id}\` ${sc.start.toFixed(1)}-${sc.end.toFixed(1)} s${sc.bookend ? ' (title or end scene: holds are not listed)' : ''}`, `Strip: ${tick(strips['scene:' + sc.id])} (one row per sentence: start, middle, end)`, '');
    if (!sc.sentences.length) { L.push(sc.note || '', ''); continue; }
    L.push('| sentence | said | picture | first change | new on screen |', '|---|---|---|---|---|');
    for (const s of sc.sentences) L.push(`| ${s.ref} | ${s.start.toFixed(1)}-${s.end.toFixed(1)} s | ${s.kind} (${pct(s.net)} different, ${s.active_s.toFixed(1)} s building) | ${s.first_change_s === null ? '-' : (s.first_change_s >= 0 ? '+' : '') + s.first_change_s.toFixed(1) + ' s'} | ${s.new_text.slice(0, 6).map(t => `"${t.replace(/\|/g, '/')}"`).join(', ')}${s.new_text.length > 6 ? ` (+${s.new_text.length - 6})` : ''} |`);
    for (const h of sc.outcome_labels || []) L.push('', `Outcome label (hint, not a candidate): ${h.labels.map(l => `"${l}"`).join(', ')} at ${h.t.toFixed(2)} s (${h.ref}); the narration ${h.narration_states_it ? 'has stated that outcome by then' : 'has not used an outcome word by then'}${h.story.length ? `; script.json story marks this sentence as the ${h.story.join(' and ')}` : ''}; the next large change starts at ${h.next_change.toFixed(2)} s (${h.next_ref}). If this is a verdict, is what produces it on screen yet?`);
    if (sc.beats) { L.push('', 'Planned beats:'); for (const b of sc.beats) L.push(`- ${b.id} (${b.role}, ${b.at}): ${b.onset === null ? (b.note || 'no onset measured') : `shows at ${b.onset.toFixed(2)} s (${b.measured_by})`}`); }
    L.push('');
  }
  L.push('## What this pass cannot see', '',
    '- It measures change, not meaning. Whether a picture explains the sentence is for the reviewer and the strips.',
    '- A small mark (an icon, a tick, a thin highlight under 1% of the picture) with no text can be missed, so a "quiet" sentence may have one.',
    '- Order is checked only where motion.json plans it (a result beat shown before the beat it comes after). Without a plan nothing is flagged for order: badge-like outcome labels (pass, fail, ...) are listed as places to look, and in a paper about passing and failing most of them are ordinary labels.',
    '- Word times inside a sentence are estimated (evenly spread), good to about a second.',
    '- It reads the MP4, so compression can hide a one-frame change that the engine drew; `p2v check` lists those from the engine itself (onscreen.json pops).', '');
  return L.join('\n');
}

// ---------- command line ----------

async function main(argv) {
  const job = argv[0];
  if (!job || job.startsWith('--')) { console.error(USAGE); return 2; }
  if (!JOB_REF_RE.test(job)) { console.error(`not a job id: ${job}`); return 2; }
  const flag = n => argv.includes(n), val = n => { const i = argv.indexOf(n); return i > 0 ? argv[i + 1] : null; };
  const J = path.join(jobsDir(ROOT), job), B = path.join(J, 'build');
  const load = f => JSON.parse(fs.readFileSync(f, 'utf8'));
  let script; try { script = load(path.join(J, 'script.json')); } catch (e) { console.error(`motion: cannot read script.json (${e.message})`); return 2; }
  const planFile = path.join(J, 'motion.json');
  let plan = null;
  if (fs.existsSync(planFile)) { try { plan = load(planFile); } catch (e) { console.error(`motion: motion.json is not valid JSON (${e.message})`); return 2; } }

  if (flag('--plan')) {
    if (!plan) { console.log(`no ${planFile}. The plan is optional: without it the pass runs in legacy mode (see references/motion.md).`); return 0; }
    const { errors, notes } = lintPlan(plan, script);
    errors.forEach(e => console.log('ERROR', e)); notes.forEach(n => console.log('note ', n));
    console.log(`motion plan: ${errors.length} error(s), ${notes.length} note(s). Editorial only: this does not gate check, verify or render.`);
    return errors.length ? 1 : 0;
  }

  let fmt; try { fmt = jobFormat(ROOT, job); } catch (e) { console.error(e.message); return 2; }
  if (isPortrait(fmt)) { console.error('motion: landscape jobs only for now (a short has its own safe area and caption band)'); return 2; }
  const mp4 = mp4Path(jobsDir(ROOT), job), timingFile = path.join(B, 'timing.json');
  if (!fs.existsSync(timingFile)) { console.error(`missing ${timingFile}. Run: p2v tts ${job}`); return 2; }
  if (!fs.existsSync(mp4) || !fs.statSync(mp4).size) { console.error(`no video at ${mp4}. Render it first (p2v render ${job}).`); return 2; }
  let ffmpeg; try { ffmpeg = resolveFfmpeg(ROOT); } catch (e) { console.error(e.message); return 2; }
  const timing = load(timingFile);
  let onscreen = null; try { onscreen = load(path.join(B, 'onscreen.json')); } catch { console.warn('[warn] no build/onscreen.json: label times are unknown, so holds and order are judged from pixels only'); }
  if (plan) { const { errors } = lintPlan(plan, script); if (errors.length) { console.warn(`[warn] motion.json has ${errors.length} error(s) (p2v motion ${job} --plan); running without the plan`); plan = null; } }
  if (fs.statSync(timingFile).mtimeMs > fs.statSync(mp4).mtimeMs + 1000) console.warn('[warn] timing.json is newer than the MP4: sentence windows may not match the video');

  const M = new Meter({ fps: fmt.fps });
  const t0 = Date.now();
  await decode(ffmpeg, mp4, CFG, Q => M.push(Q));
  const expect = Math.ceil(timing.reduce((a, s) => Math.max(a, s.start + s.dur), 0) * fmt.fps);
  if (Math.abs(M.n - expect) > fmt.fps * 0.5) console.warn(`[warn] the MP4 has ${M.n} frames and timing.json describes ${expect}`);
  const R = diagnose(M, timing, script, onscreen, plan);
  R.read_seconds = r2((Date.now() - t0) / 1000);

  const label = val('--label') || job, outDir = path.resolve(val('--out') || path.join(B, 'motion'));
  fs.mkdirSync(outDir, { recursive: true });
  // nothing is deleted here: images are overwritten by name, and motion.json lists the ones that belong to this run
  const strips = {};
  if (!flag('--no-strips')) {
    const total = M.n / fmt.fps;
    const SF = stripFfmpeg(ffmpeg, ROOT), unstamped = [];
    const put = (name, times, o) => { const r = strip(SF.ffmpeg, mp4, times, path.join(outDir, name), { ...o, total, stamp: SF.stamp }); if (!SF.stamp) unstamped.push(`- ${name}: ${r.times.map(t => t.toFixed(2)).join(', ')} s (left to right, ${r.cols} per row)`); };
    for (const sc of R.scenes) { if (!sc.sentences.length) continue; const name = `strip_${String(R.scenes.indexOf(sc) + 1).padStart(2, '0')}_${sc.id}.jpg`; put(name, sceneTimes(sc), { cols: 3 }); strips['scene:' + sc.id] = name; }
    for (const c of R.candidates) { const name = `cand_${c.id}.jpg`; put(name, c.strip, { cols: 6, crop: c.crop || null }); strips[c.id] = name; }
    if (!SF.stamp) {   // no drawtext in any ffmpeg here: the frames carry no time, so the times go in a file next to them
      fs.writeFileSync(path.join(outDir, 'strip_times.md'), '# Frame times of each strip (this ffmpeg cannot stamp them)\n\n' + unstamped.join('\n') + '\n');
      console.log('note: this ffmpeg has no drawtext filter, so the strips have no time stamps; the times are in strip_times.md');
    }
  }
  R.strips = strips;
  fs.writeFileSync(path.join(outDir, 'motion.json'), JSON.stringify(R, null, 1));
  fs.writeFileSync(path.join(outDir, 'MOTION_brief.md'), brief(R, { label, strips }));
  if (flag('--json')) { console.log(JSON.stringify(R, null, 1)); return 0; }
  const S = R.summary;
  console.log(`Motion pass (diagnostic only, not a score): ${label}, ${R.seconds} s read in ${R.read_seconds} s`);
  console.log(`  Motion Quality        ${S.motion_quality.candidates} candidate(s), ${S.motion_quality.notes} note(s)`);
  console.log(`  Visual Storytelling   ${S.visual_storytelling.candidates} candidate(s), ${S.visual_storytelling.notes} note(s)`);
  for (const c of R.candidates) console.log(`  ${c.id} ${c.level.padEnd(9)} ${c.type.padEnd(7)} ${c.scene} ${c.t0.toFixed(2)} s  ${c.evidence}`);
  console.log(`wrote ${path.join(outDir, 'MOTION_brief.md')} (rule on each candidate there), motion.json and ${Object.keys(strips).length} strip(s)`);
  return 0;
}

if (isMain(import.meta.url)) main(process.argv.slice(2)).then(c => process.exit(c), e => { console.error('motion: ' + (e.message || e)); process.exit(1); });
