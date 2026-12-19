#!/usr/bin/env node
// Thumbnails (1280x720 JPEG under 2 MB, a 320x180 copy for the phone) for a job whose video is verified. Everything is
// drawn locally from data: the words and the claims they rest on, the paper's tag, and a vector scene of known
// primitives (with optional local PNG/JPEG artwork). No model, account or network is used, and nothing is uploaded.
//   p2v thumbnail <job> --plan     check and show the 1-3 concepts of <job>/thumbnails/plan.json (a brief if there is none)
//   p2v thumbnail <job> <slug>     check, draw the preview, write the review brief; with a REVIEW.md that approves
//                                  exactly this image, copy it to approved/ as the release candidate
// The agent writes plan.json and thumb.json (references/thumbnails.md), a reviewer who did not make it writes REVIEW.md:
//   exit 0  approved candidate in <job>/thumbnails/<slug>/approved/   exit 1  a check failed, or the layout was refused
//   exit 2  usage, or the job is not verified as it is now           exit 4  write the plan or thumb.json first
//   exit 5  preview only: a reviewer has to act (build/review-<inputs>.md says what to look at)
// Every output is named by the inputs hash and created, never replaced: an existing file is kept (and must match).
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import crypto from 'node:crypto';
import { spawnSync } from 'node:child_process';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { isMain, jobsDir, resolveFfmpeg, parseRef, SLUG_RE, toolsRequire } from './lib.mjs';
import { THUMB, MOBILE } from '../engine/thumb_layout.mjs';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const USAGE = 'usage: p2v thumbnail <job> --plan\n       p2v thumbnail <job> <slug>';
export const MAX_BYTES = 2_000_000;   // YouTube's limit for a custom thumbnail is 2 MB
const PY = process.env.P2V_PY || 'python3';
const CHECK = path.join(ROOT, 'scripts', 'check_thumbnail.py');
const checker = (args, opt = {}) => spawnSync(PY, [CHECK, ...args], { stdio: 'inherit', ...opt });

// Size of a PNG or JPEG from its header: { kind, w, h }, or null.
export function imageSize(b) {
  if (b.length > 24 && b.readUInt32BE(0) === 0x89504e47 && b.toString('ascii', 12, 16) === 'IHDR') return { kind: 'png', w: b.readUInt32BE(16), h: b.readUInt32BE(20) };
  if (b.length > 4 && b[0] === 0xff && b[1] === 0xd8) {
    let i = 2;
    while (i + 9 < b.length) {
      if (b[i] !== 0xff) { i++; continue; }
      const m = b[i + 1];
      if (m === 0xd8 || m === 0x01 || (m >= 0xd0 && m <= 0xd7)) { i += 2; continue; }
      if ([0xc0, 0xc1, 0xc2, 0xc3, 0xc5, 0xc6, 0xc7, 0xc9, 0xca, 0xcb, 0xcd, 0xce, 0xcf].includes(m)) return { kind: 'jpeg', w: b.readUInt16BE(i + 7), h: b.readUInt16BE(i + 5) };
      i += 2 + b.readUInt16BE(i + 2);
    }
  }
  return null;
}
export const sha12 = b => crypto.createHash('sha256').update(b).digest('hex').slice(0, 12);
const inside = (p, base) => { const r = fs.realpathSync(p), b = fs.realpathSync(base); return r === b || r.startsWith(b + path.sep); };

// Create `file` with `data`, never replacing anything (O_EXCL also refuses a link left at that name). A file that is
// already there is kept when it holds the same bytes; different bytes are an error, not an overwrite.
export function createOnce(file, data) {
  try { fs.writeFileSync(file, data, { flag: 'wx' }); return 'written'; }
  catch (e) {
    if (e.code !== 'EEXIST') throw e;
    const st = fs.lstatSync(file);
    if (st.isFile() && fs.readFileSync(file).equals(Buffer.from(data))) return 'kept';
    throw new Error(`${file} exists with other content: it is not overwritten (move it away by hand to make it again)`);
  }
}
// A folder inside `base` (created when missing), and not a link out of it.
function ownDir(dir, base) {
  fs.mkdirSync(dir, { recursive: true });
  if (fs.lstatSync(dir).isSymbolicLink() || !inside(dir, base)) throw new Error(`${dir} is a link or lies outside ${base}: nothing is written there`);
  return dir;
}

// ffmpeg from a file to a file, as the rest of p2v uses it, in a folder of its own made for this one call and removed
// after it. (Through stdin and stdout pipes, spawnSync and ffmpeg sometimes waited on each other for good on macOS: the
// one in about 30 encodes stalled with ffmpeg blocked reading stdin and node's loop waiting in kevent.)
function encode(ffmpeg, png, filters, codec, extra = []) {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'p2v-thumb-'));
  try {
    const src = path.join(dir, 'in.png'), out = path.join(dir, codec === 'png' ? 'out.png' : 'out.jpg');
    fs.writeFileSync(src, png, { flag: 'wx' });
    const r = spawnSync(ffmpeg, ['-hide_banner', '-loglevel', 'error', '-nostdin', '-i', src, ...(filters ? ['-vf', filters] : []), '-frames:v', '1', ...extra, '-c:v', codec, '-update', '1', out],
      { stdio: ['ignore', 'ignore', 'pipe'], encoding: 'utf8', timeout: 60000, killSignal: 'SIGKILL' });
    if (r.error || r.status !== 0 || !fs.existsSync(out)) throw new Error(`ffmpeg failed: ${r.error ? r.error.message : String(r.stderr || '').slice(-400)}`);
    return fs.readFileSync(out);
  } finally { fs.rmSync(dir, { recursive: true, force: true }); }
}
// The release JPEG: 4:4:4 (coloured text keeps its edges), the best quality that stays under 2 MB.
export function jpegUnder(ffmpeg, png, max = MAX_BYTES) {
  for (const q of [2, 3, 4, 6, 8, 10]) {
    const jpg = encode(ffmpeg, png, 'format=yuvj444p', 'mjpeg', ['-q:v', String(q)]);
    if (jpg.length < max) return jpg;
  }
  throw new Error(`the thumbnail does not come under ${max} bytes even at low quality: simplify the picture`);
}

async function draw(spec) {
  const { startServer } = await import('./serve.mjs');
  const { CPU_LAUNCH } = await import('./gpu.mjs');
  let chromium;
  try { const pw = await import(pathToFileURL(toolsRequire(ROOT).resolve('playwright')).href); chromium = pw.chromium || pw.default.chromium; }
  catch { throw new Error('Playwright is not installed: run p2v setup'); }
  const read = f => (f ? `data:image/${/\.png$/i.test(f) ? 'png' : 'jpeg'};base64,${fs.readFileSync(f).toString('base64')}` : null);
  const assets = { art: read(spec.art?.path), logo: read(spec.brand?.logo) };
  let listening; const ready = new Promise(r => (listening = r));
  const srv = startServer(0, { onListen: listening });
  const extra = /^(1|true|yes)$/i.test(process.env.P2V_BROWSER_NO_SANDBOX || '') ? ['--no-sandbox', '--disable-setuid-sandbox'] : [];
  let browser;
  try {
    const port = await ready;
    browser = await chromium.launch({ headless: true, args: [...CPU_LAUNCH.args, ...extra], env: { ...process.env, ...CPU_LAUNCH.env } });
    const page = await (await browser.newContext({ viewport: { width: THUMB.w, height: THUMB.h } })).newPage();
    await page.goto(`http://127.0.0.1:${port}/engine/thumbnail.html`);
    await page.waitForFunction(() => window.READY || window.ERR, null, { timeout: 60000 });
    const err = await page.evaluate(() => window.ERR || null);
    if (err) throw new Error('page error: ' + err);
    const page_spec = { tag: spec.tag, headline: spec.headline, emphasis: spec.emphasis, accent: spec.accent, scene: spec.scene, art: spec.art ? { fit: spec.art.fit } : null, brand: spec.brand ? { name: spec.brand.name } : null };
    return await page.evaluate(([s, a]) => window.drawThumb(s, a), [page_spec, assets]);
  } finally {
    if (browser) await browser.close().catch(() => {});
    // close the page's keep-alive connections too, and wait until the server is down before encoding
    srv.closeAllConnections?.();
    await new Promise(r => srv.close(() => r()));
  }
}

export const outputs = (T, job, slug, h) => {
  const B = path.join(T, 'build');
  return { B, preview: path.join(B, `preview-${h}.jpg`), mobile: path.join(B, `mobile-${h}.png`), safe: path.join(B, `safe-${h}.jpg`),
    layout: path.join(B, `layout-${h}.json`), approved: path.join(T, 'approved', `${job}_${slug}-${h}.jpg`) };
};

async function build(job, slug) {
  const J = path.join(jobsDir(ROOT), job), T = path.join(J, 'thumbnails', slug);
  if (!fs.existsSync(path.join(T, 'thumb.json'))) return checker(['--new', job, slug]).status ?? 1;

  console.log(`== 1/4 check ${job}/thumbnails/${slug}`);
  const c = spawnSync(PY, [CHECK, '--check', job, slug, '--emit'], { stdio: ['ignore', 'pipe', 'inherit'], encoding: 'utf8', maxBuffer: 64 * 1024 * 1024 });
  if (c.status !== 0) return c.status ?? 1;
  const spec = JSON.parse(c.stdout.trim().split('\n').pop());
  const o = outputs(T, job, slug, spec.hash);

  console.log(`\n== 2/4 preview (inputs ${spec.hash})`);
  ownDir(o.B, T);
  // A hash in a filename is not evidence of its contents. Redraw even on a cache hit,
  // and compare the exact files before letting a review release the in-memory JPEG.
  let jpg;
  {
    let r;
    try { r = await draw(spec); } catch (e) { console.error(`not drawn: ${String(e.message || e).split('\n').slice(0, 3).join(' ')}`); return 1; }
    if (r.problems.length) { console.error(`refused: ${r.problems.join('; ')}`); return 1; }
    const png = Buffer.from(r.png.split(',')[1], 'base64'), safe = Buffer.from(r.safe.split(',')[1], 'base64');
    const ffmpeg = resolveFfmpeg(ROOT);
    jpg = jpegUnder(ffmpeg, png);
    const mobile = encode(ffmpeg, png, `scale=${MOBILE.w}:${MOBILE.h}:flags=lanczos`, 'png');
    const s1 = imageSize(jpg), s2 = imageSize(mobile);
    if (!s1 || s1.kind !== 'jpeg' || s1.w !== THUMB.w || s1.h !== THUMB.h) { console.error(`refused: the JPEG is ${JSON.stringify(s1)}, not ${THUMB.w}x${THUMB.h}`); return 1; }
    if (!s2 || s2.w !== MOBILE.w || s2.h !== MOBILE.h) { console.error(`refused: the mobile copy is ${JSON.stringify(s2)}, not ${MOBILE.w}x${MOBILE.h}`); return 1; }
    const layout = JSON.stringify({ job, slug, inputs: spec.hash, image: sha12(jpg), bytes: jpg.length, ...r.audit }, null, 1) + '\n';
    try {
      // the preview first: if it is there already with other bytes, nothing else of this set is written
      const files = [[o.preview, jpg], [o.mobile, mobile], [o.safe, jpegUnder(ffmpeg, safe)], [o.layout, layout]];
      const states = files.map(([f, d]) => { const state = createOnce(f, d); console.log(`${state} ${f}`); return state; });
      if (states.every(s => s === 'kept')) console.log(`kept: the preview of inputs ${spec.hash} matches the checked render`);
    } catch (e) { console.error(`refused: ${e.message}`); return 1; }
  }
  const size = imageSize(jpg);
  console.log(`preview ${size.w}x${size.h}, ${(jpg.length / 1024).toFixed(0)} KB, image ${sha12(jpg)}; 320x180 copy ${o.mobile}; boxes ${o.safe}`);

  console.log('\n== 3/4 review');
  const rc = checker(['--review', job, slug, o.preview, sha12(jpg)]).status ?? 1;
  if (rc !== 0) return rc;

  console.log('\n== 4/4 release candidate');
  try { ownDir(path.dirname(o.approved), T); console.log(`${createOnce(o.approved, jpg)} ${o.approved}`); }
  catch (e) { console.error(`refused: ${e.message}`); return 1; }
  console.log(JSON.stringify({ state: 'approved', candidate: o.approved, inputs: spec.hash, image: sha12(jpg), bytes: jpg.length, mobile: o.mobile, uploaded: false,
    note: 'approved locally for this image only; p2v uploads nothing. Set it as the custom thumbnail yourself.' }, null, 1));
  return 0;
}

export async function main(argv) {
  const [job, arg, ...rest] = argv, r = parseRef(job);
  if (!job || job.startsWith('-') || !r || r.slug || !arg || rest.length) { console.error(USAGE); return 2; }
  if (arg === '--plan') return checker(['--plan', job]).status ?? 1;
  if (arg.startsWith('-') || !SLUG_RE.test(arg)) { console.error(`p2v thumbnail: '${arg}' is not a slug (lowercase letters, digits and dashes)\n${USAGE}`); return 2; }
  return build(job, arg);
}

if (isMain(import.meta.url)) process.exit(await main(process.argv.slice(2)));
