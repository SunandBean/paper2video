#!/usr/bin/env node
// Tests for the motion pass (scripts/motion.mjs).
//   node tests/test_motion.mjs        (or: ./p2v test)
// The logic tests draw their own frames (no tools needed). The ones that encode a video are skipped when no ffmpeg is
// found, and the one that renders the fixture job is skipped when headless Chromium cannot start.
// Everything happens in a temp folder (P2V_JOBS points there), never in the real jobs folder.
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'p2vmotion-'));
const jobs = path.join(tmp, 'jobs'); fs.mkdirSync(jobs);
const env = { ...Object.fromEntries(Object.entries(process.env).filter(([k]) => !k.startsWith('P2V_') || k === 'P2V_TOOLS')), P2V_JOBS: jobs, P2V_OUT: path.join(tmp, 'videos') };
Object.assign(process.env, env);
const lib = await import('../scripts/lib.mjs');
const { Meter, diagnose, lintPlan, labels, layout, verdictOf, brief, CFG } = await import('../scripts/motion.mjs');

let failed = 0, skipped = 0;
async function t(name, fn) {
  try { const r = await fn(); console.log(r === 'skip' ? 'skip' : 'ok  ', name); if (r === 'skip') skipped++; }
  catch (e) { failed++; console.log('FAIL', name, '-', e.message); }
}
let ffmpeg = null; try { ffmpeg = lib.resolveFfmpeg(ROOT); if (spawnSync(ffmpeg, ['-version']).status !== 0) ffmpeg = null; } catch { /* skip video tests */ }

// ---------- a small picture machine: frames at quarter size, with the engine's fade through black at every scene edge ----------
const W = 480, H = 270, FPS = 30, BG = 14;
const seg = (x, a, b) => Math.max(0, Math.min(1, (x - a) / (b - a)));
// scenes: [{ id, sents: [seconds, ...] }] -> timing.json (0.4 s before the first sentence and between sentences)
function timingOf(scenes) {
  let T = 0;
  return scenes.map(sc => {
    let t = 0.4; const sents = sc.sents.map((d, k) => { const s = { start: +t.toFixed(3), dur: d, sub: (sc.subs || [])[k] || `${sc.id} sentence ${k}.` }; t += d + 0.4; return s; });
    const out = { id: sc.id, start: +T.toFixed(3), dur: +t.toFixed(3), sents }; T += t; return out;
  });
}
const scriptOf = (scenes, extra = {}) => ({ lang: 'en', scenes: scenes.map(sc => ({ id: sc.id, label: '', s: sc.sents.map((_, k) => { const sub = (sc.subs || [])[k] || `${sc.id} sentence ${k}.`; return [sub, (sc.voice || [])[k] || sub]; }) })), ...extra });
// draw(put, at): put(x, y, w, h, value, alpha) paints a rectangle; at = { id, t (into the scene), s(k) = seconds since sentence k started }
function frames(timing, draw) {
  const total = timing[timing.length - 1].start + timing[timing.length - 1].dur, n = Math.ceil(total * FPS), out = [];
  for (let f = 0; f < n; f++) {
    const T = f / FPS, i = Math.max(0, timing.findIndex(s => T >= s.start && T < s.start + s.dur)), sc = timing[i < 0 ? timing.length - 1 : i], t = T - sc.start;
    const Q = new Float32Array(W * H).fill(BG);
    const put = (x, y, w, h, v, a = 1) => { if (a <= 0) return; for (let yy = y; yy < y + h; yy++) for (let xx = x; xx < x + w; xx++) { const p = yy * W + xx; Q[p] = Q[p] + (v - Q[p]) * Math.min(1, a); } };
    draw(put, { id: sc.id, t, s: k => t - sc.sents[k].start, dur: sc.dur });
    const fade = Math.max(i === 0 ? 1 - seg(t, 0, .6) : 1 - seg(t, 0, .35), seg(t, sc.dur - .3, sc.dur));
    const out8 = new Uint8Array(W * H); for (let p = 0; p < W * H; p++) out8[p] = Math.round(Q[p] * (1 - fade));
    out.push(out8);
  }
  return out;
}
function read(timing, script, draw, { onscreen = null, plan = null } = {}) {
  const M = new Meter({ fps: FPS }); for (const Q of frames(timing, draw)) M.push(Q);
  return diagnose(M, timing, script, onscreen, plan);
}
const types = (R, dim) => R.candidates.filter(c => !dim || c.dim === dim).map(c => `${c.type}:${c.level}`).sort();
const has = (R, type, level) => R.candidates.some(c => c.type === type && (!level || c.level === level));
// three rectangles, one with each sentence of scene m (0.3 s fades); `still` changes what sentence 1 does
const three = (extra = () => {}) => (put, at) => {
  if (at.id !== 'm') { put(60, 90, 200, 60, 200, seg(at.s(0), 0, .3)); return; }
  put(40, 60, 120, 80, 190, seg(at.s(0), 0, .3)); put(190, 60, 120, 80, 150, seg(at.s(1), 0, .3)); put(340, 60, 100, 80, 220, seg(at.s(2), 0, .3));
  extra(put, at);
};
const SC = (mid, more = {}) => [{ id: 'open', sents: [1.6] }, { id: 'm', sents: mid, ...more }, { id: 'close', sents: [1.6] }];

// ---------- Visual Storytelling: holds ----------
await t('a short stillness after a reveal is nothing to report', () => {
  const sc = SC([4, 4, 4]), R = read(timingOf(sc), scriptOf(sc), three());
  assert.deepEqual(types(R), []);
  assert.equal(R.summary.sentences.reveal, 3);
});
await t('ten seconds of narration over an unchanged picture is a candidate', () => {
  const sc = SC([4, 10, 4]), R = read(timingOf(sc), scriptOf(sc), three());
  assert.deepEqual(types(R), ['hold:candidate']);
  const h = R.candidates[0]; assert.equal(h.dim, 'VS'); assert.equal(h.scene, 'm'); assert.ok(h.t1 - h.t0 >= 8 && h.t1 - h.t0 < 11);
  assert.ok(/no build and no new text/.test(h.evidence) && h.fix && h.ask && h.strip.length >= 4);
});
await t('a planned hold is not reported', () => {
  const sc = SC([4, 10, 4]);
  const plan = { version: 1, scenes: { m: { beats: [{ id: 'a', at: 'm.0', role: 'context', change: 'first box appears' }, { id: 'sit', at: 'm.1', role: 'hold', change: 'the second box sits while it is read' }, { id: 'c', at: 'm.2', role: 'context', change: 'third box appears' }] } } };
  // a hold beat still lets the sentence begin with its own reveal: only the stillness is exempt
  const R = read(timingOf(sc), scriptOf(sc), three(), { plan });
  assert.ok(!has(R, 'hold'), types(R).join());
});
await t('the title and end scenes may stand still', () => {
  const sc = [{ id: 'open', sents: [12] }, { id: 'm', sents: [4, 4, 4] }, { id: 'close', sents: [12] }], R = read(timingOf(sc), scriptOf(sc), three());
  assert.deepEqual(types(R), []);
});
await t('a picture that still changes slowly is a note, not a candidate, and a slow bar is not stillness', () => {
  const sc = SC([4, 10, 4]);
  const R = read(timingOf(sc), scriptOf(sc), three((put, at) => put(40, 170, Math.round(400 * seg(at.s(1), .5, 9.5)), 6, 120)));
  assert.ok(!has(R, 'hold', 'candidate'), types(R).join());
  const s1 = R.scenes[1].sentences[1]; assert.ok(s1.still_tail_s < 2, `still tail ${s1.still_tail_s}`);
});

// ---------- motion is not rewarded ----------
await t('more motion earns nothing: a loop under the same scene adds a note and there is no score', () => {
  const sc = SC([4, 4, 4]), tm = timingOf(sc), sp = scriptOf(sc);
  const plain = read(tm, sp, three());
  const busy = read(tm, sp, three((put, at) => put(60 + Math.round(170 + 160 * Math.sin(at.t * 2.2)), 180, 16, 16, 240)));
  assert.equal(plain.candidates.length, 0);
  assert.ok(busy.candidates.length > plain.candidates.length && has(busy, 'loop', 'note'), types(busy).join());
  const keys = []; JSON.stringify(busy, (k, v) => { keys.push(k); return v; });
  assert.ok(!keys.some(k => /score|grade|rank|points/i.test(k)), 'no score-like field');
  assert.ok(busy.diagnostic_only && /not a score/i.test(busy.note));
});
await t('a loop on a still picture is listed as a question', () => {
  const sc = SC([4, 7, 4]), R = read(timingOf(sc), scriptOf(sc), three((put, at) => put(60 + Math.round(170 + 160 * Math.sin(at.t * 2.2)), 180, 16, 16, 240)));
  const l = R.candidates.find(c => c.type === 'loop'); assert.ok(l && l.dim === 'MQ' && l.level === 'note' && /decoration/.test(l.ask));
});

// ---------- Motion Quality ----------
const withPop = kind => three((put, at) => {
  const x = at.s(1) - 1.5;   // 1.5 s into sentence 1
  if (kind === 'snap') put(200, 160, 70, 40, 230, x >= 0 ? 1 : 0);
  if (kind === 'fade') put(200, 160, 70, 40, 230, seg(x, 0, .3));
  if (kind === 'quick') put(200, 160, 70, 40, 230, seg(x, 0, .1));
});
await t('a one-frame appearance is a snap; one the engine already listed is only a note', () => {
  const sc = SC([4, 5, 4]), tm = timingOf(sc), R = read(tm, scriptOf(sc), withPop('snap'));
  const s = R.candidates.find(c => c.type === 'snap'); assert.ok(s && s.level === 'candidate' && s.dim === 'MQ' && /in one frame/.test(s.evidence), types(R).join());
  const at = s.t0 - tm[1].start, known = read(tm, scriptOf(sc), withPop('snap'), { onscreen: { items: [], pops: [{ scene: 'm', t: at, px: 9000 }] } });
  assert.equal(known.candidates.find(c => c.type === 'snap').level, 'note');
});
await t('a 0.3 s fade is neither a snap nor abrupt; a 0.1 s one is abrupt', () => {
  const sc = SC([4, 5, 4]), tm = timingOf(sc);
  assert.deepEqual(types(read(tm, scriptOf(sc), withPop('fade')), 'MQ'), []);
  assert.deepEqual(types(read(tm, scriptOf(sc), withPop('quick')), 'MQ'), ['abrupt:candidate']);
});
await t('the fades at scene edges are not flagged', () => {
  const sc = [{ id: 'open', sents: [2] }, { id: 'm', sents: [3, 3] }, { id: 'n', sents: [3, 3] }, { id: 'close', sents: [2] }];
  const R = read(timingOf(sc), scriptOf(sc), (put, at) => { put(40, 60, 380, 120, 200, 1); if (at.id === 'm' || at.id === 'n') put(40, 190, 200, 20, 120, seg(at.s(1), 0, .3)); });
  assert.deepEqual(types(R, 'MQ'), []);
});
await t('a picture that empties and comes back is a blank; one that is replaced is not', () => {
  const sc = SC([4, 6, 4]), tm = timingOf(sc);
  const blink = read(tm, scriptOf(sc), (put, at) => { const off = at.id === 'm' ? seg(at.s(1), 2, 2.15) * (1 - seg(at.s(1), 2.35, 2.5)) : 0; put(40, 60, 300, 80, 200, 1 - off); });   // under half of the band, so the dark page stays the background
  assert.ok(has(blink, 'blank', 'candidate'), types(blink).join());
  const swap = read(tm, scriptOf(sc), (put, at) => { const k = at.id === 'm' ? seg(at.s(1), 2, 2.4) : 0; put(40, 60, 200, 120, 200, 1 - k); put(260, 60, 180, 120, 170, k); });
  assert.ok(!has(swap, 'blank'), types(swap).join());
});

// ---------- text on screen ----------
await t('a wrapped caption line is not a label', () => {
  const sc = SC([4, 4, 4], { subs: ['First line of the scene.', 'None reads the type, so the reference and the candidate both pass.', 'Third.'] });
  const L = layout(timingOf(sc), scriptOf(sc))[1];
  const got = labels({ items: [{ text: 'pass.', scene: 'm', t: 4.9 }, { text: 'None reads the type, so the reference and', scene: 'm', t: 4.9 }, { text: 'PASS', scene: 'm', t: 5.2 }] }, L, scriptOf(sc));
  assert.deepEqual(got.map(x => x.text), ['PASS']);
});
const wordsOf = n => Array.from({ length: n }, (_, i) => `word${i}`).join(' ');
await t('a block of text at once, then a still picture, is a note; a planned hold or a growing bar is not', () => {
  const sc = SC([4, 8, 4]), tm = timingOf(sc), at1 = tm[1].sents[1].start;
  const onscreen = { items: [{ text: wordsOf(18), scene: 'm', t: at1 + 0.05 }, { text: wordsOf(17) + ' more', scene: 'm', t: at1 + 0.1 }] };
  const R = read(tm, scriptOf(sc), three(), { onscreen }), b = R.candidates.find(c => c.type === 'block');
  assert.ok(b && b.level === 'note' && b.dim === 'VS' && b.words >= 30, types(R).join());
  const plan = { version: 1, scenes: { m: { beats: [{ id: 'a', at: 'm.0', role: 'context', change: 'first box appears' }, { id: 'p', at: 'm.1', role: 'hold', change: 'the panel stands while it is read' }, { id: 'c', at: 'm.2', role: 'context', change: 'third box appears' }] } } };
  assert.ok(!has(read(tm, scriptOf(sc), three(), { onscreen, plan }), 'block'));
  const growing = read(tm, scriptOf(sc), three((put, at) => put(40, 170, Math.round(400 * seg(at.s(1), .5, 7.5)), 6, 120)), { onscreen });
  assert.ok(!has(growing, 'block'), types(growing).join());
});

// ---------- order: only a plan can say what is cause and what is result ----------
const verdictScene = (sc, failAt, blackAt) => {
  const tm = timingOf(sc), s1 = tm[1].sents[1].start, s2 = tm[1].sents[2].start, T = k => (k === 1 ? s1 : s2);
  return { tm, onscreen: { items: [{ text: 'FAIL', scene: 'm', t: T(failAt[0]) + failAt[1] }, { text: 'black frame', scene: 'm', t: T(blackAt[0]) + blackAt[1] }] } };
};
const orderPlan = (order, verdictAt = 'm.2') => ({ version: 1, scenes: { m: { order, ...(order === 'result_first' ? { why: 'the verdict is the hook of the scene' } : {}), beats: [
  { id: 'ctx', at: 'm.0', role: 'context', change: 'two panels appear' },
  { id: 'dip', at: 'm.1', role: 'cause', change: 'the candidate goes black', text: ['black frame'] },
  { id: 'verdict', at: verdictAt, role: 'result', ...(order === 'result_first' ? {} : { after: ['dip'] }), change: 'the badge turns to FAIL', text: ['FAIL'] }] } } });
await t('with a plan, a result shown before its cause is an order candidate with both times', () => {
  const sc = SC([4, 5, 4]), { tm, onscreen } = verdictScene(sc, [1, 0.1], [1, 3.0]);
  const R = read(tm, scriptOf(sc), three(), { onscreen, plan: orderPlan('cause_first') }), o = R.candidates.find(c => c.type === 'order');
  assert.ok(o && o.level === 'candidate' && o.dim === 'VS' && o.beat === 'verdict' && o.after === 'dip' && /before "dip"/.test(o.evidence), types(R).join());
  assert.ok(has(R, 'drift'), 'the verdict was planned for m.2 and showed in m.1');
});
await t('result first, planned as such, is silent', () => {
  const sc = SC([4, 5, 4]), { tm, onscreen } = verdictScene(sc, [1, 0.1], [1, 3.0]);
  const R = read(tm, scriptOf(sc), three(), { onscreen, plan: orderPlan('result_first', 'm.1') });
  assert.deepEqual(types(R, 'VS'), []);
});
await t('cause then result, as planned, is silent', () => {
  const sc = SC([4, 5, 4]), { tm, onscreen } = verdictScene(sc, [2, 0.1], [1, 1.0]);
  assert.deepEqual(types(read(tm, scriptOf(sc), three(), { onscreen, plan: orderPlan('cause_first') }), 'VS'), []);
});
await t('without a plan an outcome badge is a hint, never a candidate', () => {
  const sc = SC([4, 5, 4], { voice: ['Two edits.', 'The swap is rejected by the new check.', 'Here is why.'] }), { tm, onscreen } = verdictScene(sc, [1, 0.1], [2, 1.0]);
  const R = read(tm, scriptOf(sc), three(), { onscreen });
  assert.deepEqual(types(R, 'VS'), []);
  const h = R.scenes[1].outcome_labels; assert.equal(h.length, 1); assert.deepEqual(h[0].labels, ['FAIL']); assert.equal(h[0].narration_states_it, true); assert.equal(h[0].ref, 'm.1');
  const quiet = read(tm, scriptOf(SC([4, 5, 4])), three(), { onscreen });
  assert.equal(quiet.scenes[1].outcome_labels[0].narration_states_it, false); assert.deepEqual(types(quiet, 'VS'), []);
  assert.equal(verdictOf('Pass (reference)'), 1); assert.equal(verdictOf('pass to fail'), 0); assert.equal(verdictOf('Smooth blend'), 0);
});
await t('a planned beat that never shows is missing; a label a little early belongs to its sentence', () => {
  const sc = SC([4, 5, 4]), tm = timingOf(sc);
  const plan = { version: 1, scenes: { m: { beats: [{ id: 'a', at: 'm.0', role: 'context', change: 'first box appears' }, { id: 'b', at: 'm.1', role: 'cause', change: 'second box appears' }, { id: 'c', at: 'm.2', role: 'emphasis', change: 'a ring marks the box' }] } } };
  const R = read(tm, scriptOf(sc), (put, at) => { if (at.id === 'm') { put(40, 60, 120, 80, 190, seg(at.s(0), 0, .3)); put(190, 60, 120, 80, 150, seg(at.s(1), 0, .3)); } }, { plan });
  const m = R.candidates.find(c => c.type === 'missing'); assert.ok(m && m.beat === 'c' && m.dim === 'VS', types(R).join());
  const early = { items: [{ text: 'FAIL', scene: 'm', t: tm[1].sents[2].start - 0.2 }, { text: 'black frame', scene: 'm', t: tm[1].sents[1].start + 1 }] };
  assert.ok(!has(read(tm, scriptOf(sc), three(), { onscreen: early, plan: orderPlan('cause_first') }), 'drift'));
});

// ---------- the plan lint ----------
await t('plan lint: a result names its cause, beats sit on real sentences, result-first says why', () => {
  const script = scriptOf(SC([4, 5, 4])), ok = orderPlan('cause_first');
  assert.deepEqual(lintPlan(ok, script).errors, []);
  const e = p => lintPlan(p, script).errors.join(' | ');
  const noCause = structuredClone(ok); delete noCause.scenes.m.beats[2].after; assert.match(e(noCause), /names no cause/);
  const late = structuredClone(ok); late.scenes.m.beats[1].at = 'm.2'; late.scenes.m.beats[2].at = 'm.1'; assert.match(e(late), /planned before "dip"/);
  const bad = structuredClone(ok); bad.scenes.m.beats[0].at = 'm.7'; bad.scenes.m.beats[1].role = 'boom'; bad.scenes.zzz = { beats: [] }; assert.match(e(bad), /expected m\.0 to m\.2/); assert.match(e(bad), /role/); assert.match(e(bad), /no such scene/);
  const rf = structuredClone(orderPlan('result_first')); delete rf.scenes.m.why; assert.match(e(rf), /needs "why"/);
  assert.deepEqual(lintPlan(orderPlan('result_first'), script).errors, []);
  const gap = structuredClone(ok); gap.scenes.m.beats.pop(); assert.match(lintPlan(gap, script).notes.join(' | '), /m\.2: no beat/);
  assert.match(lintPlan({ version: 1, scenes: {} }, script).notes.join(' | '), /m: no beats planned/);
  assert.match(lintPlan([], script).errors[0], /expected an object/);
});

// ---------- the brief ----------
await t('the brief keeps the two questions apart and asks for a ruling, not a score', () => {
  const sc = SC([4, 10, 4]), md = brief(read(timingOf(sc), scriptOf(sc), withPop('snap')), { label: 'X' });
  for (const s of ['## Motion Quality candidates', '## Visual Storytelling candidates', 'REAL | INTENDED | FALSE-POSITIVE', 'not a score', '## What this pass cannot see', 'MQ-01', 'VS-01']) assert.ok(md.includes(s), s);
  assert.ok(!/\bPASS\b|\bFAIL\b/.test(md.replace(/passes or fails/g, '')), 'no verdict words about the video');
});

// ---------- through a real H.264 file and the command line ----------
const node = (script, args) => spawnSync(process.execPath, [path.join(ROOT, 'scripts', script), ...args], { env, encoding: 'utf8' });
function writeJob(id, sc, draw, extra = {}) {
  const J = path.join(jobs, id), B = path.join(J, 'build'), tm = timingOf(sc); fs.mkdirSync(B, { recursive: true });
  fs.writeFileSync(path.join(J, 'script.json'), JSON.stringify(scriptOf(sc, extra.script || {}))); fs.writeFileSync(path.join(B, 'timing.json'), JSON.stringify(tm));
  if (extra.onscreen) fs.writeFileSync(path.join(B, 'onscreen.json'), JSON.stringify(extra.onscreen));
  if (extra.plan) fs.writeFileSync(path.join(J, 'motion.json'), JSON.stringify(extra.plan));
  if (draw) {
    const raw = Buffer.concat(frames(tm, draw).map(q => Buffer.from(q)));
    const r = spawnSync(ffmpeg, ['-y', '-loglevel', 'error', '-f', 'rawvideo', '-pix_fmt', 'gray', '-s', `${W}x${H}`, '-r', String(FPS), '-i', 'pipe:0', '-vf', 'scale=1920:1080:flags=neighbor', '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '20', '-pix_fmt', 'yuv420p', path.join(B, `${id}.mp4`)], { input: raw, maxBuffer: 1 << 28 });
    if (r.status !== 0) throw new Error('ffmpeg: ' + String(r.stderr).slice(-200));
  }
  return J;
}
await t('p2v motion on an encoded MP4: same findings, files only under build/motion', () => {
  if (!ffmpeg) return 'skip';
  const sc = SC([4, 10, 4]), J = writeJob('enc1', sc, withPop('snap'), { onscreen: { mode: 'render', items: [] } });
  const before = fs.readdirSync(J).sort().join(), r = node('motion.mjs', ['enc1']);
  assert.equal(r.status, 0, r.stderr + r.stdout);
  assert.match(r.stdout, /diagnostic only, not a score/);
  const R = JSON.parse(fs.readFileSync(path.join(J, 'build', 'motion', 'motion.json'), 'utf8'));
  assert.ok(has(R, 'snap', 'candidate') && has(R, 'hold'), types(R).join());
  assert.ok(!has(R, 'cut') && !has(R, 'blank') && !has(R, 'abrupt'), types(R).join());
  for (const f of ['MOTION_brief.md', 'strip_02_m.jpg', 'cand_MQ-01.jpg', 'cand_VS-01.jpg']) assert.ok(fs.statSync(path.join(J, 'build', 'motion', f)).size > 500, f);
  assert.equal(fs.readdirSync(J).sort().join(), before); assert.deepEqual(fs.readdirSync(path.join(J, 'build')).sort(), ['enc1.mp4', 'motion', 'onscreen.json', 'timing.json']);
});
await t('p2v motion --out writes elsewhere and leaves the job folder alone; exit code is 0 with candidates', () => {
  if (!ffmpeg) return 'skip';
  const out = path.join(tmp, 'elsewhere'), r = node('motion.mjs', ['enc1', '--out', out, '--label', 'Video Q', '--no-strips']);
  assert.equal(r.status, 0, r.stderr); assert.match(fs.readFileSync(path.join(out, 'MOTION_brief.md'), 'utf8'), /^# Motion pass: Video Q/);
  assert.deepEqual(fs.readdirSync(out).sort(), ['MOTION_brief.md', 'motion.json']);
});
await t('p2v motion --plan: editorial exit codes, no media needed', () => {
  const sc = SC([4, 5, 4]); writeJob('plan1', sc, null, { plan: orderPlan('cause_first') });
  let r = node('motion.mjs', ['plan1', '--plan']); assert.equal(r.status, 0, r.stdout + r.stderr); assert.match(r.stdout, /0 error\(s\)/);
  const bad = orderPlan('cause_first'); delete bad.scenes.m.beats[2].after; writeJob('plan2', sc, null, { plan: bad });
  r = node('motion.mjs', ['plan2', '--plan']); assert.equal(r.status, 1); assert.match(r.stdout, /names no cause/);
  writeJob('plan3', sc, null); r = node('motion.mjs', ['plan3', '--plan']); assert.equal(r.status, 0); assert.match(r.stdout, /optional/);
  r = node('motion.mjs', ['plan3']); assert.equal(r.status, 2); assert.match(r.stderr, /no video|Render it first/);
});
await t('a short (portrait) is refused for now', () => {
  writeJob('tall', SC([4, 4]), null, { script: { format: { w: 1080, h: 1920, fps: 30 } } });
  fs.writeFileSync(path.join(jobs, 'tall', 'build', 'tall.mp4'), 'x');
  const r = node('motion.mjs', ['tall']); assert.equal(r.status, 2); assert.match(r.stderr, /landscape jobs only/);
});

// ---------- the engine records cue() ----------
await t('a render keeps the pops of the last preview, also a second render in a row', async () => {
  const { carryPops } = await import('../scripts/lib.mjs');
  const pops = [{ scene: 'a', t: 1.5, px: 1400 }], scan = { mode: 'scan', at: '2026-01-01T00:00:00.000Z', items: [], pops };
  const first = { mode: 'render', at: '2026-01-02T00:00:00.000Z', items: [], ...carryPops(scan) };
  assert.deepEqual(first.pops, pops); assert.equal(first.pops_at, scan.at);
  const second = { mode: 'render', at: '2026-01-03T00:00:00.000Z', items: [], ...carryPops(first) };
  assert.deepEqual(second.pops, pops); assert.equal(second.pops_at, scan.at, 'the time stays that of the preview that looked');
  assert.deepEqual(carryPops({ mode: 'scan', at: 'x', items: [], pops: [] }), { pops: [], pops_at: 'x' }, 'a preview that found none is kept as none');
  for (const none of [null, {}, { mode: 'render', items: [] }, { mode: 'scan', pops: 'no' }]) assert.deepEqual(carryPops(none), {}, 'no list: nothing is made up');
});

await t('fixture job: the engine records each cue(), and a scene without cue() keeps its onscreen.json keys', () => {
  const src = path.join(ROOT, 'tests', 'fixtures', 'motion'), mk = (id, edit = s => s) => {
    const J = path.join(jobs, id); fs.mkdirSync(path.join(J, 'build'), { recursive: true });
    for (const f of ['script.json', 'motion.json']) fs.copyFileSync(path.join(src, f), path.join(J, f));
    fs.writeFileSync(path.join(J, 'scenes.js'), edit(fs.readFileSync(path.join(src, 'scenes.js'), 'utf8')));
    fs.copyFileSync(path.join(src, 'timing.json'), path.join(J, 'build', 'timing.json')); return J;
  };
  assert.deepEqual(lintPlan(JSON.parse(fs.readFileSync(path.join(src, 'motion.json'), 'utf8')), JSON.parse(fs.readFileSync(path.join(src, 'script.json'), 'utf8'))), { errors: [], notes: [] });
  const J = mk('fxcue'), r = node('render.mjs', ['fxcue', '--preview']);
  if (r.status !== 0 && /could not start headless Chromium|Playwright not installed/.test(r.stderr + r.stdout)) return 'skip';
  assert.equal(r.status, 0, r.stderr);
  const on = JSON.parse(fs.readFileSync(path.join(J, 'build', 'onscreen.json'), 'utf8')), at = Object.fromEntries(on.cues.map(c => [c.id, c.t]));
  assert.ok(at.panels < at.dip && at.dip < at.verdict, JSON.stringify(on.cues));
  const J2 = mk('fxbad', s => s.replace('export { case_good as case };', 'export { case_bad as case };')); node('render.mjs', ['fxbad', '--preview']);
  const bad = Object.fromEntries(JSON.parse(fs.readFileSync(path.join(J2, 'build', 'onscreen.json'), 'utf8')).cues.map(c => [c.id, c.t])); assert.ok(bad.verdict < bad.dip);
  // beats inside templates: the title card, its picture (art gets S), a chart, its groups one by one, the end card
  const J4 = mk('fxtpl', s => s.replace("import { C, txt,", "import { titleCard, endCard, groupBars } from '/engine/templates.js';\nimport { C, txt,")
    .replace(/export const title = .*\n/, "export const title = () => titleCard({ title: 'Motion fixture', cue: 'title-card', art: (ctx, box, t, a, S) => { rrect(ctx, box.x, box.y, 200, 200, 8, '#7fc4e8', null, 0, cue(S, 'art', 0, .5, .7)); } });\n")
    .replace(/export const end = .*\n?/, "export const end = () => { const bars = groupBars({ groups: [{ label: 'a' }, { label: 'b' }], series: [{ name: 'x', color: '#7fc4e8' }], values: [[1], [2]], cue: 'chart', groupCues: ['ga', 'gb'], reveal: (S, gi) => gi === 0 ? 1 : (S.P(0) > .6 ? 1 : 0) }), card = endCard({ title: 'End', credits: false, cue: 'credits' }); return { draw(ctx, S) { card.draw(ctx, S); bars.draw(ctx, S); } }; };\n"));
  const r4 = node('render.mjs', ['fxtpl', '--preview']); assert.equal(r4.status, 0, r4.stderr);
  const tp = Object.fromEntries(JSON.parse(fs.readFileSync(path.join(J4, 'build', 'onscreen.json'), 'utf8')).cues.map(c => [c.scene + '/' + c.id, c.t]));
  for (const k of ['title/title-card', 'title/art', 'end/chart', 'end/ga', 'end/gb', 'end/credits']) assert.ok(k in tp, `${k} missing: ${JSON.stringify(tp)}`);
  assert.ok(tp['title/title-card'] < tp['title/art'] && tp['end/chart'] <= tp['end/ga'] && tp['end/ga'] < tp['end/gb'], JSON.stringify(tp));
  const J3 = mk('fxplain', s => s.replace(/cue\(S, '[a-z]+', /g, 'fade(S, ')); node('render.mjs', ['fxplain', '--preview']);
  assert.ok(!('cues' in JSON.parse(fs.readFileSync(path.join(J3, 'build', 'onscreen.json'), 'utf8'))));
});

fs.rmSync(tmp, { recursive: true, force: true });
console.log(failed ? `${failed} test(s) failed` : `motion tests passed${skipped ? ` (${skipped} skipped)` : ''}`);
process.exit(failed ? 1 : 0);
