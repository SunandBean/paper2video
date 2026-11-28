#!/usr/bin/env node
// Regression tests for shorts: frame format, nested job refs, the portrait mux, clean/collect over shorts, and the
// gates of `p2v short` (no browser; tests that need ffmpeg are skipped without it).
//   node tests/test_shorts.mjs        (or: ./p2v test)
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'p2vshorts-'));
const jobs = path.join(tmp, 'jobs'), videos = path.join(tmp, 'videos');
for (const k of Object.keys(process.env)) if (k.startsWith('P2V_')) delete process.env[k];
process.env.P2V_JOBS = jobs; process.env.P2V_OUT = videos;

const { normalizeFormat, safeRect, feedCropRect, isPortrait } = await import('../engine/format.mjs');
const lib = await import('../scripts/lib.mjs');
const { planClean } = await import('../scripts/clean.mjs');
const short = await import('../scripts/short.mjs');

let ffmpeg = null; try { ffmpeg = lib.resolveFfmpeg(ROOT); } catch { /* video tests are skipped */ }
let failed = 0;
function t(name, fn, needsFfmpeg = false) {
  if (needsFfmpeg && !ffmpeg) { console.log('skip', name, '(no ffmpeg)'); return; }
  try { fn(); console.log('ok  ', name); } catch (e) { failed++; console.log('FAIL', name, '-', e.message); }
}
const write = (f, s) => { fs.mkdirSync(path.dirname(f), { recursive: true }); fs.writeFileSync(f, typeof s === 'string' ? s : JSON.stringify(s)); };
const PORTRAIT = { w: 1080, h: 1920, fps: 30 };
const runShort = (...args) => { const r = spawnSync(process.execPath, [path.join(ROOT, 'scripts', 'short.mjs'), ...args], { encoding: 'utf8', env: { ...process.env, P2V_PY: process.env.PYTHON || 'python3' } }); return [r.status, r.stdout + r.stderr]; };

t('format: landscape by default, portrait when the job says so, bad values refused', () => {
  assert.deepEqual(normalizeFormat(), { w: 1920, h: 1080, fps: 30 });
  assert.deepEqual(normalizeFormat(null), { w: 1920, h: 1080, fps: 30 });
  assert.deepEqual(normalizeFormat({ w: 1080, h: 1920 }), PORTRAIT);
  assert.ok(isPortrait(PORTRAIT) && !isPortrait(normalizeFormat()));
  for (const bad of [{ w: 1081, h: 1920 }, { w: 1080, h: 8000 }, { w: '1080', h: 1920 }, { fps: 0 }, { fps: 29.97 }, [1080, 1920], 'portrait'])
    assert.throws(() => normalizeFormat(bad), /script\.json/, JSON.stringify(bad));
});
t('safe area: 840x1212 at (120, 288) on 1080x1920, centred on the frame, inside the 4:5 feed crop; the whole frame in landscape', () => {
  assert.deepEqual(safeRect(PORTRAIT), { x: 120, y: 288, w: 840, h: 1212 });
  const c = feedCropRect(PORTRAIT), s = safeRect(PORTRAIT);
  assert.deepEqual(c, { x: 0, y: 285, w: 1080, h: 1350 });
  assert.ok(s.y >= c.y && s.y + s.h <= c.y + c.h);
  assert.deepEqual(safeRect(normalizeFormat()), { x: 0, y: 0, w: 1920, h: 1080 });
  assert.deepEqual(safeRect({ w: 540, h: 960, fps: 30 }), { x: 60, y: 144, w: 420, h: 606 });
  assert.equal(s.x + s.w / 2, PORTRAIT.w / 2, 'the safe area is centred on the frame');
});
t('job refs: <id> and <id>/shorts/<slug>, nothing else', () => {
  assert.deepEqual(lib.parseRef('2610.30340'), { ref: '2610.30340', id: '2610.30340', slug: null });
  assert.deepEqual(lib.parseRef('2610.30340/shorts/half-the-memory'), { ref: '2610.30340/shorts/half-the-memory', id: '2610.30340', slug: 'half-the-memory' });
  for (const bad of ['../x', 'a/b', 'a/shorts/', 'a/shorts/B', 'a/shorts/b/c', 'a/shorts/..', '.a', '', 'a/shorts/' + 'x'.repeat(41)]) assert.equal(lib.parseRef(bad), null, bad);
  assert.equal(lib.outBase('j1'), 'j1'); assert.equal(lib.outBase('j1/shorts/big-number'), 'j1_big-number');
  assert.equal(lib.mp4Path('/jobs', 'j1/shorts/demo'), path.join('/jobs', 'j1', 'shorts', 'demo', 'build', 'j1_demo.mp4'));
});
t('video names: a short takes its job\'s name plus _short-<slug>', () => {
  write(path.join(jobs, 'j1', 'script.json'), { title: 'Big Paper: a subtitle', lang: 'en' });
  write(path.join(jobs, 'j2_ko', 'script.json'), { title: 'Other Paper', lang: 'ko' });
  assert.equal(lib.videoName(ROOT, 'j1'), 'j1_Big-Paper.mp4');
  assert.equal(lib.videoName(ROOT, 'j1/shorts/demo'), 'j1_Big-Paper_short-demo.mp4');
  assert.equal(lib.videoName(ROOT, 'j2_ko/shorts/x'), 'j2_ko_Other-Paper_short-x.mp4');
});
t('a revised short (short.rev >= 2) gets -r<rev> in both file names; other values mean no revision', () => {
  const S = path.join(jobs, 'j1', 'shorts', 'revised');
  assert.equal(lib.shortRev(S), 0, 'no script.json yet');
  for (const [rev, want] of [[undefined, 0], [1, 0], ['2', 0], [2.5, 0], [2, 2], [12, 12]]) { write(path.join(S, 'script.json'), { short: { rev } }); assert.equal(lib.shortRev(S), want, String(rev)); }
  write(path.join(S, 'script.json'), { format: PORTRAIT, short: { rev: 2 } });
  assert.equal(lib.outBase('j1/shorts/revised'), 'j1_revised', 'without the jobs folder the name has no revision');
  assert.equal(lib.outBase('j1/shorts/revised', jobs), 'j1_revised-r2');
  assert.equal(lib.mp4Path(jobs, 'j1/shorts/revised'), path.join(S, 'build', 'j1_revised-r2.mp4'));
  assert.equal(lib.videoName(ROOT, 'j1/shorts/revised'), 'j1_Big-Paper_short-revised-r2.mp4');
  assert.equal(lib.mp4Path(jobs, 'j1'), path.join(jobs, 'j1', 'build', 'j1.mp4'));
  fs.rmSync(S, { recursive: true });
});
t('formatOf reads the format of a job folder; a short can be portrait while its job is landscape', () => {
  write(path.join(jobs, 'j1', 'shorts', 'demo', 'script.json'), { format: PORTRAIT });
  assert.deepEqual(lib.jobFormat(ROOT, 'j1'), { w: 1920, h: 1080, fps: 30 });
  assert.deepEqual(lib.jobFormat(ROOT, 'j1/shorts/demo'), PORTRAIT);
  assert.deepEqual(lib.formatOf(path.join(jobs, 'nothing-here')), { w: 1920, h: 1080, fps: 30 });
  assert.deepEqual(lib.listRefs(jobs), ['j1', 'j1/shorts/demo', 'j2_ko']);
});

// 20 black 1080x1920 frames and half a second of narration for the short j1/shorts/demo
function makeFrames(ref, n = 20) {
  const fr = path.join(jobs, ref, 'build', 'frames'); fs.mkdirSync(fr, { recursive: true });
  const r = spawnSync(ffmpeg, ['-y', '-loglevel', 'error', '-f', 'lavfi', '-i', 'color=c=black:s=1080x1920', '-frames:v', String(n), '-start_number', '0', path.join(fr, '%05d.jpg')]);
  assert.equal(r.status, 0, String(r.stderr));
  const pcm = Buffer.alloc(24000), h = Buffer.alloc(44);   // 0.5 s, 24 kHz mono 16-bit
  h.write('RIFF', 0); h.writeUInt32LE(36 + pcm.length, 4); h.write('WAVEfmt ', 8); h.writeUInt32LE(16, 16);
  h.writeUInt16LE(1, 20); h.writeUInt16LE(1, 22); h.writeUInt32LE(24000, 24); h.writeUInt32LE(48000, 28);
  h.writeUInt16LE(2, 32); h.writeUInt16LE(16, 34); h.write('data', 36); h.writeUInt32LE(pcm.length, 40);
  fs.writeFileSync(path.join(jobs, ref, 'build', 'narration.wav'), Buffer.concat([h, pcm]));
  return fr;
}
t('mux of a short: 1080x1920, 30 fps, h264 + stereo aac, safe-area sheet, frames deleted, published only on request', () => {
  const ref = 'j1/shorts/demo', fr = makeFrames(ref);
  const r = lib.mux(ROOT, ref, ffmpeg, 20, { publish: false });
  assert.equal(r.output, lib.mp4Path(jobs, ref));
  assert.equal(r.shortcut, null); assert.ok(!fs.existsSync(videos), 'not linked into videos/ yet');
  const i = lib.mediaInfo(r.output, ffmpeg);
  assert.deepEqual([i.width, i.height, i.fps, i.vcodec, i.acodec, i.sampleRate, i.channels], [1080, 1920, 30, 'h264', 'aac', 48000, 'stereo']);
  assert.equal(i.pixfmt, 'yuv420p'); assert.ok(i.lines.some(l => /tv, bt709/.test(l)), i.lines.join(' | '));
  assert.ok(fs.statSync(r.contact).size > 0 && fs.statSync(r.contactSafe).size > 0);
  assert.ok(r.framesDeleted && !fs.existsSync(fr), 'frames removed once the MP4 length matches');
  assert.equal(lib.publish(ROOT, ref, r.output), path.join(videos, 'j1_Big-Paper_short-demo.mp4'));
  assert.ok(fs.existsSync(path.join(videos, 'j1_Big-Paper_short-demo.mp4')));
  assert.deepEqual(short.probeProblems(i).map(s => s.replace(/[\d.]+ s/, 'N s')), ['length is N s, not 45-60 s']);
}, true);
t('revising a short writes new files and keeps the MP4 of the earlier revision', () => {
  const ref = 'j1/shorts/demo', S = path.join(jobs, ref), v1 = path.join(S, 'build', 'j1_demo.mp4'), pub1 = path.join(videos, 'j1_Big-Paper_short-demo.mp4');
  const before = [fs.readFileSync(v1), fs.readFileSync(pub1)];
  write(path.join(S, 'script.json'), { format: PORTRAIT, short: { rev: 2 } });
  makeFrames(ref);
  const r = lib.mux(ROOT, ref, ffmpeg, 20);
  assert.equal(r.output, path.join(S, 'build', 'j1_demo-r2.mp4')); assert.equal(r.shortcut, path.join(videos, 'j1_Big-Paper_short-demo-r2.mp4'));
  assert.ok(fs.statSync(r.output).size > 0 && fs.statSync(r.shortcut).size > 0);
  assert.ok(before[0].equals(fs.readFileSync(v1)) && before[1].equals(fs.readFileSync(pub1)), 'the first revision is untouched');
  fs.rmSync(r.output); fs.rmSync(r.shortcut); write(path.join(S, 'script.json'), { format: PORTRAIT });
}, true);
t('a landscape job still gets the 4x4 sheet, mono audio and no safe-area sheet', () => {
  const fr = path.join(jobs, 'j1', 'build', 'frames'); fs.mkdirSync(fr, { recursive: true });
  spawnSync(ffmpeg, ['-y', '-loglevel', 'error', '-f', 'lavfi', '-i', 'color=c=black:s=64x64', '-frames:v', '20', '-start_number', '0', path.join(fr, '%05d.jpg')]);
  fs.copyFileSync(path.join(jobs, 'j1', 'shorts', 'demo', 'build', 'narration.wav'), path.join(jobs, 'j1', 'build', 'narration.wav'));
  const r = lib.mux(ROOT, 'j1', ffmpeg, 20), i = lib.mediaInfo(r.output, ffmpeg);
  assert.deepEqual([i.width, i.height, i.channels, r.contactSafe], [64, 64, 'mono', null]);
  assert.equal(r.shortcut, path.join(videos, 'j1_Big-Paper.mp4'));
}, true);
t('clean lists a short on its own row and uses the short\'s MP4 name', () => {
  const ref = 'j1/shorts/demo', fr = makeFrames(ref);
  const old = new Date(Date.now() - 48 * 3600 * 1000);
  const touch = d => { for (const e of fs.readdirSync(d, { withFileTypes: true })) { const p = path.join(d, e.name); if (e.isDirectory()) touch(p); fs.utimesSync(p, old, old); } };
  touch(path.join(jobs, 'j1'));
  const rows = planClean(jobs, { ffmpeg });
  assert.deepEqual(rows.map(r => [r.job, r.frames, r.action]), [[ref, 20, 'delete']], JSON.stringify(rows));
  fs.rmSync(fr, { recursive: true });
}, true);
t('collect links shorts too', () => {
  fs.rmSync(videos, { recursive: true, force: true });
  const r = spawnSync(process.execPath, [path.join(ROOT, 'scripts', 'collect.mjs')], { encoding: 'utf8' });
  assert.equal(r.status, 0, r.stderr);
  assert.deepEqual(fs.readdirSync(videos).sort(), ['j1_Big-Paper.mp4', 'j1_Big-Paper_short-demo.mp4']);
}, true);

t('VERIFY.md: the last overall line is the verdict; the inputs line names the files that were judged', () => {
  const f = path.join(tmp, 'VERIFY.md');
  assert.equal(short.verifyOverall(f), null);
  fs.writeFileSync(f, '# V\noverall: FIX-AND-RERUN\n\n## Round 2\ninputs: 0123456789ab\n overall: PASS\n');
  assert.equal(short.verifyOverall(f), 'PASS'); assert.equal(short.verifiedInputs(f), '0123456789ab');
  fs.writeFileSync(f, 'overall: PASS\n## Round 2\noverall: BLOCKED (needs user)\n');
  assert.equal(short.verifyOverall(f), 'BLOCKED'); assert.equal(short.verifiedInputs(f), null);
  const J = path.join(tmp, 'h'), S = path.join(J, 'shorts', 's');
  write(path.join(J, 'claims.json'), '{"claims":[]}'); write(path.join(S, 'script.json'), '{}'); write(path.join(S, 'scenes.js'), '// a');
  const h0 = short.inputsHash(J, S);
  assert.match(h0, /^[0-9a-f]{12}$/); assert.equal(short.inputsHash(J, S), h0);
  write(path.join(S, 'scenes.js'), '// b'); const h1 = short.inputsHash(J, S); assert.notEqual(h1, h0);
  write(path.join(J, 'claims.json'), '{"claims":[1]}'); assert.notEqual(short.inputsHash(J, S), h1);
  write(path.join(S, 'build', 'timing.json'), '[]'); write(path.join(S, 'VERIFY.md'), 'x');
  write(path.join(J, 'claims.json'), '{"claims":[]}'); assert.equal(short.inputsHash(J, S), h1, 'build output and VERIFY.md are not inputs');
  // paper figures a short cites are inputs too: the registry and the image files
  write(path.join(J, 'figures.json'), { figures: [{ id: 'f1', file: 'paper/figures/a.jpg' }, { id: 'f2', file: 'paper/figures/b.jpg' }] });
  write(path.join(J, 'paper', 'figures', 'a.jpg'), 'A'); write(path.join(J, 'paper', 'figures', 'b.jpg'), 'B');
  assert.equal(short.inputsHash(J, S), h1, 'a figure the short does not cite is not an input');
  write(path.join(S, 'script.json'), { short: { figures: { 'hook.0': ['f1'] } } });
  const f0 = short.inputsHash(J, S);
  write(path.join(J, 'paper', 'figures', 'b.jpg'), 'B2'); assert.equal(short.inputsHash(J, S), f0);
  write(path.join(J, 'paper', 'figures', 'a.jpg'), 'A2'); const f1 = short.inputsHash(J, S); assert.notEqual(f1, f0, 'the cited image changed');
  write(path.join(J, 'figures.json'), { figures: [{ id: 'f1', file: 'paper/figures/a.jpg' }, { id: 'f2', file: 'paper/figures/b.jpg', shows: 'edited' }] });
  assert.equal(short.inputsHash(J, S), f1, 'the entry of a figure this short does not cite is not an input');
  write(path.join(J, 'figures.json'), { figures: [{ id: 'f1', file: 'paper/figures/a.jpg', shows: 'something else' }] }); assert.notEqual(short.inputsHash(J, S), f1, 'the cited entry changed');
  fs.rmSync(path.join(J, 'figures.json')); assert.match(short.inputsHash(J, S), /^[0-9a-f]{12}$/, 'a missing registry is hashed as missing, not a crash');
  // a short that reuses 3D scenes of the full video imports the job's scenes.js: then that file is an input too
  write(path.join(J, 'scenes.js'), '// full video'); const g0 = short.inputsHash(J, S);
  write(path.join(J, 'scenes.js'), '// full video, edited'); assert.equal(short.inputsHash(J, S), g0, 'the job\'s scenes are not an input unless the short imports them');
  write(path.join(S, 'scenes.js'), "import * as full from '/jobs/h/scenes.js';"); const g1 = short.inputsHash(J, S);
  write(path.join(J, 'scenes.js'), '// full video, edited again'); assert.notEqual(short.inputsHash(J, S), g1, 'imported scenes of the job are an input');
});
t('the brand folder is the work folder\'s brand/, or P2V_BRAND', () => {
  const was = process.env.P2V_BRAND; delete process.env.P2V_BRAND;
  assert.equal(lib.brandDir(ROOT), path.join(lib.workDir(ROOT), 'brand'));
  process.env.P2V_BRAND = path.join(tmp, 'my-brand'); assert.equal(lib.brandDir(ROOT), path.join(tmp, 'my-brand'));
  if (was === undefined) delete process.env.P2V_BRAND; else process.env.P2V_BRAND = was;
});
t('probe: what makes an MP4 not a short', () => {
  const good = { width: 1080, height: 1920, fps: 30, vcodec: 'h264', acodec: 'aac', seconds: 52 };
  assert.deepEqual(short.probeProblems(good), []);
  assert.equal(short.probeProblems({ ...good, width: 1920, height: 1080 }).length, 1);
  assert.equal(short.probeProblems({ ...good, seconds: 61, acodec: null, fps: 25 }).length, 3);
  assert.equal(short.timingSeconds([{ start: 0, dur: 10 }, { start: 10, dur: 42.5 }]), 52.5);
});

// the gates of `p2v short` (need python3 for scripts/check_short.py)
const hasPy = spawnSync(process.env.PYTHON || 'python3', ['-V']).status === 0;
function tPy(name, fn) { if (!hasPy) { console.log('skip', name, '(no python3)'); return; } t(name, fn); }
const G = path.join(jobs, 'g1');
write(path.join(G, 'script.json'), { title: 'Gate Paper', lang: 'en', scenes: [{ id: 'a', label: '', s: [['Our method reaches 60.9 accuracy.', 'x']] }] });
write(path.join(G, 'paper', 'paper.txt'), 'Our method reaches 60.9 accuracy. It runs in 15.4 seconds.\n');
write(path.join(G, 'claims.json'), { claims: [{ id: 'c1', kind: 'quote', text: '60.9', quote: 'Our method reaches 60.9 accuracy', used_in: ['a.0'] }, { id: 'c2', kind: 'quote', text: '15.4 s', quote: 'It runs in 15.4 seconds', used_in: [] }], allow_numbers: {} });
tPy('p2v short: usage errors and jobs that have not passed are refused (exit 2)', () => {
  assert.equal(runShort()[0], 2); assert.equal(runShort('g1')[0], 2); assert.equal(runShort('g1', 'Bad_Slug')[0], 2); assert.equal(runShort('g1/shorts/x', '--plan')[0], 2);
  assert.equal(runShort('nojob', '--plan')[0], 2);
  let [code, out] = runShort('g1', '--plan');
  assert.equal(code, 2); assert.match(out, /does not end in "overall: PASS"/);
  write(path.join(G, 'VERIFY.md'), 'overall: FIX-AND-RERUN\n');
  assert.equal(runShort('g1', 'speed')[0], 2);
});
tPy('p2v short --plan: a brief when there is no plan (exit 4), then the checked plan (exit 0), and nothing else is written', () => {
  write(path.join(G, 'VERIFY.md'), 'overall: FIX-AND-RERUN\n## Round 2\noverall: PASS\n');
  let [code, out] = runShort('g1', '--plan');
  assert.equal(code, 4, out); assert.match(out, /Planning brief/); assert.match(out, /c2 \| quote \| 15\.4/);
  assert.ok(!fs.existsSync(path.join(G, 'shorts')), 'the brief writes nothing');
  write(path.join(G, 'shorts', 'plan.json'), { job: 'g1', accent: '#3fd0ff', accent_why: 'the blue of the method in the plots', angles: [
    { slug: 'accuracy', hook: 'How accurate is it?', visual: 'the accuracy figure', payoff: 'It reaches 60.9 accuracy.', payoff_claims: ['c1'], claims: ['c1'], est_seconds: 50 },
    { slug: 'speed', hook: 'How long does it take?', visual: 'a clock animation', payoff: 'It runs in 15.4 seconds.', payoff_claims: ['c2'], claims: ['c2'], est_seconds: 50 }] });
  [code, out] = runShort('g1', '--plan');
  assert.equal(code, 0, out); assert.match(out, /plan: 2 angles, FAIL 0/);
  assert.deepEqual(fs.readdirSync(path.join(G, 'shorts')), ['plan.json']);
  assert.ok(!fs.existsSync(path.join(G, 'build')), 'no build output in the job');
});
tPy('p2v short <slug>: unknown angle refused; a new angle is created from the template (exit 4); a 4th short refused', () => {
  let [code, out] = runShort('g1', 'nope');
  assert.equal(code, 2); assert.match(out, /not an angle of g1\/shorts\/plan\.json/);
  [code, out] = runShort('g1', 'speed');
  assert.equal(code, 4, out);
  const s = JSON.parse(fs.readFileSync(path.join(G, 'shorts', 'speed', 'script.json'), 'utf8'));
  assert.deepEqual([s.title, s.format, s.short.payoff_claims, s.scenes[0].s[0][0]], ['Gate Paper', PORTRAIT, ['c2'], 'How long does it take?']);
  const [scene, k] = s.short.payoff.split('.');
  assert.equal(s.scenes.find(x => x.id === scene).s[Number(k)][0], 'It runs in 15.4 seconds.', 'the plan\'s payoff sentence sits where short.payoff points');
  assert.deepEqual(s.short.claims[s.short.payoff], ['c2']); assert.deepEqual(s.short.figures, {});
  assert.equal(s.short.accent, '#3fd0ff', 'the paper\'s colour comes from the plan');
  assert.ok(fs.existsSync(path.join(G, 'shorts', 'speed', 'scenes.js')));
  [code, out] = runShort('g1', 'speed');
  assert.equal(code, 1, 'the untouched template does not pass the check: ' + out);
  for (const d of ['b', 'c', 'd']) write(path.join(G, 'shorts', d, 'script.json'), {});
  [code, out] = runShort('g1', 'accuracy');
  assert.equal(code, 2); assert.match(out, /already has 4 shorts/);
});
t('scripts run when the skill folder is a symlink (~/.claude/skills/paper2video -> a clone): no silent exit 0', () => {
  // node resolves symlinks for import.meta.url but not for process.argv[1]; a plain comparison of the two skipped main()
  const link = path.join(tmp, 'skill-link'); fs.symlinkSync(ROOT, link, 'dir');
  const viaLink = path.join(link, 'scripts', 'short.mjs'), real = path.join(ROOT, 'scripts', 'short.mjs');
  assert.ok(lib.isMain(new URL(`file://${fs.realpathSync(real)}`).href, viaLink), 'isMain: the same file through a symlink');
  assert.ok(!lib.isMain(new URL(`file://${fs.realpathSync(real)}`).href, path.join(link, 'scripts', 'clean.mjs')), 'isMain: another script');
  assert.ok(!lib.isMain(new URL(`file://${fs.realpathSync(real)}`).href, undefined), 'isMain: imported, no script');
  for (const [script, want] of [['short.mjs', /usage: p2v short/], ['frames.mjs', /p2v frames|usage/i]]) {
    const r = spawnSync(process.execPath, [path.join(link, 'scripts', script)], { encoding: 'utf8', env: process.env });
    assert.notEqual(r.status, 0, `${script} through the symlink exits ${r.status} without running`); assert.match(r.stdout + r.stderr, want, script);
  }
});

fs.rmSync(tmp, { recursive: true, force: true });
console.log(failed ? `${failed} FAILED` : 'shorts tests: ALL PASS');
process.exit(failed ? 1 : 0);
