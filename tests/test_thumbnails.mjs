#!/usr/bin/env node
// Regression tests for thumbnails: the fixed layout and its fitting rules (engine/thumb_layout.mjs), files that are
// created and never replaced, the command's usage and gates, and, when Playwright and ffmpeg are installed, one real
// render from a vector scene through review to the approved candidate (skipped without them).
//   node tests/test_thumbnails.mjs        (or: ./p2v test)
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'p2vthumbs-'));
const jobs = path.join(tmp, 'jobs');
const keepTools = process.env.P2V_TOOLS;
for (const k of Object.keys(process.env)) if (k.startsWith('P2V_')) delete process.env[k];
Object.assign(process.env, { P2V_JOBS: jobs, P2V_HOME: tmp, P2V_BRAND: path.join(tmp, 'brand') }, keepTools ? { P2V_TOOLS: keepTools } : {});

const L = await import('../engine/thumb_layout.mjs');
const thumb = await import('../scripts/thumbnail.mjs');
const lib = await import('../scripts/lib.mjs');
const PY = process.env.PYTHON || 'python3';

let failed = 0;
async function t(name, fn, skip = null) {
  if (skip) { console.log('skip', name, `(${skip})`); return; }
  try { await fn(); console.log('ok  ', name); } catch (e) { failed++; console.log('FAIL', name, '-', e.stack || e.message); }
}
const write = (f, s) => { fs.mkdirSync(path.dirname(f), { recursive: true }); fs.writeFileSync(f, typeof s === 'string' || Buffer.isBuffer(s) ? s : JSON.stringify(s, null, 1)); };
const run = (...args) => { const r = spawnSync(process.execPath, [path.join(ROOT, 'scripts', 'thumbnail.mjs'), ...args], { encoding: 'utf8', env: { ...process.env, P2V_PY: PY } }); return [r.status, r.stdout + r.stderr]; };
const digest = J => spawnSync(PY, ['-c', 'import sys; sys.path.insert(0, sys.argv[1]); import review; print(review.digest(sys.argv[2]))', path.join(ROOT, 'scripts'), J], { encoding: 'utf8' }).stdout.trim();

// A fake font: every character 0.6 em wide, caps 0.72 em high, no descenders.
const fake = (text, size) => ({ width: text.length * 0.6 * size, left: 0, right: text.length * 0.6 * size, ascent: 0.72 * size, descent: 0 });

const SCRIPT = { arxiv: '2601.00001', title: 'TestNet: Faster Things', scenes: [{ id: 'hook', s: [['TestNet reads memory far fewer times.', 'TestNet reads memory far fewer times.']] }] };
const CLAIMS = { paper: '2601.00001', claims: [{ id: 'c6', kind: 'quote', text: 'far fewer memory reads', quote: 'TestNet reads memory far fewer times', used_in: ['hook.0'] }] };
const PLAN = { job: 'j1', accent: '#ff9f43', accent_why: 'the warm colour of a hot chip',
  concepts: [{ slug: 'fewer-reads', hook: 'it is faster because it reads less', headline: 'FEWER MEMORY READS', emphasis: 2, claims: ['c6'], source: 'hook.0', metaphor: 'a tiny fast desk next to a huge slow archive' }] };
const SCENE = { bg: null, items: [
  { type: 'grid', x: 60, y: 420, cols: 6, rows: 6, w: 64, h: 64, gap: 12, r: 8, fill: 'dim', on: [[0, 0], [1, 0]], onFill: 'accent' },
  { type: 'rect', x: 600, y: 100, w: 300, h: 300, r: 28, fill: 'accent' },
  { type: 'arrow', x1: 200, y1: 400, x2: 590, y2: 280, stroke: 'accent', width: 24, head: 80 },
  { type: 'poly', points: [[600, 700], [900, 700], [750, 900]], fill: 'cyan', alpha: 0.8 },
  { type: 'ellipse', cx: 300, cy: 200, rx: 120, ry: 60, rotate: 20, stroke: 'white', width: 8, dash: [20, 12] },
  { type: 'arc', cx: 750, cy: 250, r: 220, from: 200, to: 340, stroke: 'yellow', width: 10 },
  { type: 'circle', cx: 120, cy: 120, r: 40, fill: 'pink' },
  { type: 'line', x1: 650, y1: 500, x2: 750, y2: 600, stroke: 'red', width: 20 }] };
function job(name, { verified = true } = {}) {
  const J = path.join(jobs, name);
  write(path.join(J, 'script.json'), SCRIPT); write(path.join(J, 'claims.json'), CLAIMS);
  if (verified) write(path.join(J, 'VERIFY.md'), `# Verification\ninputs: ${digest(J)}\n\noverall: PASS\n`);
  write(path.join(J, 'thumbnails', 'plan.json'), { ...PLAN, job: name });
  return J;
}
const thumbJson = (name, kw = {}) => ({ job: name, arxiv: '2601.00001', slug: 'fewer-reads', tag: 'TestNet · arXiv 2601.00001', headline: 'FEWER MEMORY READS', emphasis: 2,
  claims: ['c6'], source: 'hook.0', accent: '#ff9f43', metaphor: 'a tiny fast desk next to a huge slow archive',
  illustration: 'illustration, not paper data: a desk and an archive', brand: false, art: null, scene: SCENE, ...kw });

await t('layout: 1280x720 with a 320x180 copy; the words end above the duration badge, the mark left of it, the picture beside them', () => {
  assert.deepEqual([L.THUMB.w, L.THUMB.h, L.MOBILE.w, L.MOBILE.h], [1280, 720, 320, 180]);
  const canvas = { x: 0, y: 0, ...L.THUMB };
  for (const b of [L.ART, L.TAG, L.HEAD, L.BRAND, L.BADGE]) assert.ok(L.inside(canvas, b));
  for (const b of [L.TAG, L.HEAD, L.BRAND]) { assert.ok(!L.overlaps(b, L.BADGE), 'text box in the badge zone'); assert.ok(!L.overlaps(b, L.ART), 'text box over the picture'); }
  assert.ok(L.TAG.y + L.TAG.h <= L.HEAD.y, 'the tag is a line of its own above the words');
  assert.ok(L.SIZES.min * L.MOBILE.w / L.THUMB.w >= 15, 'the smallest headline is still 15 px on the phone copy');
});
await t('fitting: every breaking of 2-4 words, the largest size that fits, every line inside the box', () => {
  assert.deepEqual(L.breakings(['A', 'B', 'C']), [['A', 'B', 'C'], ['A', 'B C'], ['A B', 'C'], ['A B C']]);
  assert.equal(L.breakings(['A', 'B', 'C', 'D']).length, 8);
  const f = L.fitHeadline('MOVE LESS DATA', fake);
  assert.ok(f.size >= L.SIZES.min && f.size <= L.SIZES.max, String(f.size));
  assert.deepEqual(f.lines.map(l => l.text).join(' '), 'MOVE LESS DATA', 'no word lost or reordered');
  for (const l of f.lines) assert.ok(L.inside(L.HEAD, l.ink), JSON.stringify(l.ink));
  // the block keeps its line spacing inside the box, and one pixel more fits no breaking
  const fits = (lines, size) => size <= L.SIZES.max && size * (L.LINE * (lines.length - 1) + L.BLOCK_TAIL) <= L.HEAD.h && L.place(lines, size, fake).every(p => L.inside(L.HEAD, p.ink));
  assert.ok(fits(f.lines.map(l => l.text), f.size));
  assert.ok(L.breakings(L.words('MOVE LESS DATA')).every(lines => !fits(lines, f.size + 1)), 'a larger size would have fitted');
  const two = L.fitHeadline('HALF MEMORY', fake); assert.ok(two.size >= f.size, 'fewer words are set larger');
});
await t('fitting refuses words that do not fit and the wrong word count, instead of shrinking or cutting', () => {
  assert.throws(() => L.fitHeadline('SUPERCALIFRAGILISTIC WORDS', fake), /does not fit at 60 px or more \("SUPERCALIFRAGILISTIC" alone/);
  assert.throws(() => L.fitHeadline('ONE', fake), /1 word\(s\); it has 2-4/);
  assert.throws(() => L.fitHeadline('A B C D E', fake), /5 word\(s\)/);
  assert.throws(() => L.fitLine('x'.repeat(80), fake, L.TAG, L.SIZES.tagMax, L.SIZES.tagMin), /does not fit/);
  const p = L.layoutProblems([
    { role: 'headline', text: 'IN BADGE', size: 80, ink: { x: 1100, y: 640, w: 100, h: 40 } },
    { role: 'headline', text: 'OFF', size: 80, ink: { x: 1250, y: 100, w: 100, h: 40 } },
    { role: 'headline', text: 'CUT', size: 80, box: L.HEAD, ink: { x: 700, y: 200, w: 100, h: 40 } },
    { role: 'headline', text: 'TINY', size: 40, box: L.HEAD, ink: { x: 720, y: 200, w: 100, h: 40 } }]);
  assert.match(p.join('\n'), /"IN BADGE" reaches into the duration badge zone/);
  assert.match(p.join('\n'), /"OFF" runs off the thumbnail/);
  assert.match(p.join('\n'), /"CUT" is cut by its box/);
  assert.match(p.join('\n'), /"TINY" is 40 px/);
});
await t('image sizes from PNG and JPEG headers', () => {
  const png = Buffer.alloc(33); png.writeUInt32BE(0x89504e47, 0); png.write('IHDR', 12, 'ascii'); png.writeUInt32BE(320, 16); png.writeUInt32BE(180, 20);
  assert.deepEqual(thumb.imageSize(png), { kind: 'png', w: 320, h: 180 });
  const jpg = Buffer.from([0xff, 0xd8, 0xff, 0xe0, 0, 4, 0, 0, 0xff, 0xc0, 0, 17, 8, 0x02, 0xd0, 0x05, 0x00, 3, 0, 0, 0, 0, 0, 0]);
  assert.deepEqual(thumb.imageSize(jpg), { kind: 'jpeg', w: 1280, h: 720 });
  assert.equal(thumb.imageSize(Buffer.from('not an image at all, really')), null);
});
await t('outputs are created, never replaced: same bytes are kept, other bytes and links are refused', () => {
  const d = path.join(tmp, 'once'); fs.mkdirSync(d);
  const f = path.join(d, 'a.jpg');
  assert.equal(thumb.createOnce(f, Buffer.from('one')), 'written');
  assert.equal(thumb.createOnce(f, Buffer.from('one')), 'kept');
  assert.throws(() => thumb.createOnce(f, Buffer.from('two')), /is not overwritten/);
  assert.equal(fs.readFileSync(f, 'utf8'), 'one');
  const target = path.join(tmp, 'elsewhere.jpg'); fs.writeFileSync(target, 'theirs');
  fs.symlinkSync(target, path.join(d, 'link.jpg'));
  assert.throws(() => thumb.createOnce(path.join(d, 'link.jpg'), Buffer.from('theirs')), /is not overwritten/);
  assert.equal(fs.readFileSync(target, 'utf8'), 'theirs');
  const o = thumb.outputs('/j/2205.14135/thumbnails/x', '2205.14135', 'x', 'abcdef012345');
  assert.equal(path.basename(o.preview), 'preview-abcdef012345.jpg'); assert.equal(path.basename(o.approved), '2205.14135_x-abcdef012345.jpg');
  assert.equal(path.basename(path.dirname(o.approved)), 'approved', 'a release candidate is kept apart from the previews');
});
await t('p2v thumbnail: usage errors, jobs that are not verified, and the steps that need writing first (exit 2 / 4)', () => {
  for (const args of [[], ['j0'], ['j0', '--plan', 'x'], ['j0/shorts/demo', '--plan'], ['../x', '--plan'], ['j0', 'Bad_Slug'], ['j0', 'ok', '--force'], ['-x', '--plan']])
    assert.equal(run(...args)[0], 2, JSON.stringify(args));
  job('j0', { verified: false });
  let [code, out] = run('j0', '--plan');
  assert.equal(code, 2, out); assert.match(out, /not a verified video as it is now/);
  const J = job('j1'); fs.rmSync(path.join(J, 'thumbnails'), { recursive: true });
  [code, out] = run('j1', '--plan');
  assert.equal(code, 4, out); assert.match(out, /Thumbnail brief: j1/); assert.ok(!fs.existsSync(path.join(J, 'thumbnails')), 'planning writes nothing');
  write(path.join(J, 'thumbnails', 'plan.json'), { ...PLAN, job: 'j1' });
  [code, out] = run('j1', '--plan'); assert.equal(code, 0, out);
  [code, out] = run('j1', 'fewer-reads');
  assert.equal(code, 4, out); assert.ok(fs.existsSync(path.join(J, 'thumbnails', 'fewer-reads', 'thumb.json')));
  [code, out] = run('j1', 'fewer-reads');
  assert.equal(code, 1, out); assert.match(out, /the picture is empty/);
  assert.ok(!fs.existsSync(path.join(J, 'thumbnails', 'fewer-reads', 'build')), 'nothing is drawn from a thumbnail that fails its check');
});

let renderSkip = null;
try { lib.toolsRequire(ROOT).resolve('playwright'); lib.resolveFfmpeg(ROOT); } catch { renderSkip = 'no Playwright or ffmpeg'; }
await t('render: preview 1280x720 under 2 MB and a 320x180 copy; a second run keeps them; review, then the approved candidate', () => {
  const J = job('j2'), T = path.join(J, 'thumbnails', 'fewer-reads');
  write(path.join(T, 'thumb.json'), thumbJson('j2'));
  let [code, out] = run('j2', 'fewer-reads');
  assert.equal(code, 5, out); assert.match(out, /PREVIEW ONLY, not approved/);
  const h = /inputs ([0-9a-f]{12})/.exec(out)[1], o = thumb.outputs(T, 'j2', 'fewer-reads', h);
  const jpg = fs.readFileSync(o.preview), size = thumb.imageSize(jpg);
  assert.deepEqual([size.kind, size.w, size.h], ['jpeg', 1280, 720]); assert.ok(jpg.length < thumb.MAX_BYTES);
  assert.deepEqual(thumb.imageSize(fs.readFileSync(o.mobile)), { kind: 'png', w: 320, h: 180 });
  const layout = JSON.parse(fs.readFileSync(o.layout, 'utf8'));
  assert.equal(layout.headline.lines.join(' '), 'FEWER MEMORY READS'); assert.ok(layout.headline.size >= 60);
  assert.deepEqual(layout.strings.map(s => s.role), ['tag', ...layout.headline.lines.map(() => 'headline')], 'the tag and the words, nothing else');
  assert.ok(fs.existsSync(path.join(o.B, `review-${h}.md`))); assert.ok(!fs.existsSync(path.dirname(o.approved)), 'no candidate without a review');
  const before = fs.statSync(o.preview).mtimeMs;
  [code, out] = run('j2', 'fewer-reads');
  assert.equal(code, 5, out); assert.match(out, /kept: the preview of inputs/); assert.equal(fs.statSync(o.preview).mtimeMs, before);
  const image = /image ([0-9a-f]{12})/.exec(out)[1];
  write(path.join(T, 'REVIEW.md'), `reviewer: test, 2026-12-18\ninputs: ${h}\nimage: ${image}\n\n| item | verdict | note |\n|---|---|---|\n` +
    ['identity', 'headline', 'source', 'numbers', 'qualifiers', 'picture', 'rights', 'mobile', 'badge'].map(i => `| ${i} | ok | |`).join('\n') + '\n\nthumbnail: APPROVED\n');
  // An approval for the full-size JPEG must not silently bless a different phone preview.
  const mobile = fs.readFileSync(o.mobile);
  write(o.mobile, 'wrong mobile copy');
  [code, out] = run('j2', 'fewer-reads');
  assert.equal(code, 1, out); assert.ok(!fs.existsSync(o.approved));
  assert.equal(fs.readFileSync(o.mobile, 'utf8'), 'wrong mobile copy', 'no overwrite');
  write(o.mobile, mobile);
  [code, out] = run('j2', 'fewer-reads');
  assert.equal(code, 0, out); assert.ok(fs.readFileSync(o.approved).equals(jpg), 'the candidate is the reviewed image');
  assert.match(out, /"uploaded": false/);
  // a changed word is a new thumbnail: new inputs, the approval no longer applies, the old files stay
  write(path.join(T, 'thumb.json'), thumbJson('j2', { headline: 'FEWER SLOW READS' }));
  [code, out] = run('j2', 'fewer-reads');
  assert.equal(code, 5, out); assert.match(out, /REVIEW.md covers inputs/); assert.ok(fs.existsSync(o.preview) && fs.existsSync(o.approved));
  // words that do not fit are refused, not shrunk or cut
  write(path.join(T, 'thumb.json'), thumbJson('j2', { headline: 'INCOMPREHENSIBILITIES MEMORY', emphasis: 1 }));
  const n = fs.readdirSync(o.B).length;
  [code, out] = run('j2', 'fewer-reads');
  assert.equal(code, 1, out); assert.match(out, /does not fit at 60 px or more/); assert.equal(fs.readdirSync(o.B).length, n, 'nothing written');
}, renderSkip);

fs.rmSync(tmp, { recursive: true, force: true });
if (failed) { console.log(`thumbnail tests: ${failed} FAILED`); process.exit(1); }
console.log('thumbnail tests: ALL PASS');
