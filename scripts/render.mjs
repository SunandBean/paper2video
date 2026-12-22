#!/usr/bin/env node
// Render a job to MP4, or make preview contact sheets.
//   ./p2v render <job>     (= node scripts/render.mjs <job>)            full render (frames -> mp4) via headless Chromium (Playwright)
//   node scripts/render.mjs <job> --preview  contact sheets at every sentence midpoint -> build/preview_*.jpg
//   node scripts/render.mjs <job> --manual   start server and print a capture URL to open in any browser
//   --keep-frames (P2V_KEEP_FRAMES=1)        keep build/frames after the MP4 is written (deleted by default)
//   --no-publish                             leave the MP4 in build/ only (p2v short links it into videos/ after its checks)
//   node scripts/render.mjs <job> --frames 0,450,900-930 --out <dir>
//                                            re-render only these frames as lossless PNG (no MP4; used by p2v frames --exact)
// Options (or env): --workers N (P2V_WORKERS; default: auto), --gpu auto|cpu|metal|vulkan|egl (P2V_GPU),
//   --gpu-device <n|/dev/dri/renderD129|pci|vid:did> (P2V_GPU_DEVICE, Linux). Device list: ./p2v gpus
// Frames render in parallel pages (scenes are a pure function of time); each page takes the next chunk of frames.
// Needs build/timing.json from scripts/tts.py first.
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { startServer } from './serve.mjs';
import { pathToFileURL } from 'node:url';
import os from 'node:os';
import { jobsDir, toolsRequire, mux, resolveFfmpeg, parseFrameSpec, jobFormat, JOB_REF_RE, variantSuffix } from './lib.mjs';
import { isPortrait } from '../engine/format.mjs';
import { gpuLaunch, CPU_LAUNCH, isSoftware } from './gpu.mjs';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const job = process.argv[2];
const preview = process.argv.includes('--preview');
if (process.argv.includes('--keep-frames')) process.env.P2V_KEEP_FRAMES = '1';
const manual = process.argv.includes('--manual');
const port = parseInt(process.env.PORT || '0', 10);  // 0 = any free port
const opt = (name, env) => { const i = process.argv.indexOf(name); return i > 0 ? process.argv[i + 1] : process.env[env]; };
const WORKERS_OPT = opt('--workers', 'P2V_WORKERS') || 'auto';
const GPU_MODE = opt('--gpu', 'P2V_GPU') || 'auto', GPU_DEVICE = opt('--gpu-device', 'P2V_GPU_DEVICE') || '';
const Q = parseFloat(opt('--quality', 'P2V_JPEG_Q') || '0.9');
const FRAMES_SPEC = opt('--frames'), FRAMES_OUT = opt('--out');
if (!job) { console.error('usage: node scripts/render.mjs <job> [--preview|--manual|--frames SPEC --out DIR] [--keep-frames] [--allow-stale] [--workers N] [--gpu MODE] [--gpu-device D]'); process.exit(2); }
if (!JOB_REF_RE.test(job)) { console.error(`not a job id: ${job}`); process.exit(2); }
let exactFrames = null;
if (FRAMES_SPEC !== undefined || FRAMES_OUT !== undefined) {
  if (!FRAMES_SPEC || !FRAMES_OUT) { console.error('--frames and --out go together'); process.exit(2); }
  if (preview || manual) { console.error('--frames cannot be combined with --preview or --manual'); process.exit(2); }
  try { exactFrames = parseFrameSpec(FRAMES_SPEC); } catch (e) { console.error(e.message); process.exit(2); }
}
const B = path.join(jobsDir(ROOT), job, 'build');
// Frame f is the picture at f / FPS seconds; the size and rate are the job's (script.json "format", engine/format.mjs).
let FPS, PORTRAIT;
try { const f = jobFormat(ROOT, job); FPS = f.fps; PORTRAIT = isPortrait(f); } catch (e) { console.error(e.message); process.exit(2); }
// Portrait jobs record a text audit next to the on-screen strings (engine/main.js textAudit): strings drawn outside the
// safe area, and the smallest text. Several pages each saw part of the video, so keep the worst case of each.
function mergeAudit(audits) {
  const a = audits.filter(Boolean); if (!a.length) return {};
  const worst = new Map();
  for (const v of a.flatMap(x => x.violations || [])) { const k = v.scene + '\n' + v.text; if (!worst.has(k) || v.over > worst.get(k).over) worst.set(k, v); }
  const small = a.map(x => x.smallest).filter(Boolean).sort((x, y) => x.px - y.px)[0] || null;
  // every string each scene drew, and how full the frame is above and below the safe area (smallest share any page saw)
  const text = {};
  for (const x of a) for (const [scene, list] of Object.entries(x.scene_text || {})) text[scene] = [...new Set([...(text[scene] || []), ...list])];
  const fills = a.map(x => x.fill).filter(f => f && f.samples), low = k => fills.map(f => f[k]).sort((x, y) => x.min - y.min)[0];
  const d0 = fills.map(f => f.detail0).find(v => typeof v === 'number'), dmin = fills.map(f => f.detail).filter(Boolean).sort((x, y) => x.min - y.min)[0];
  const fill = fills.length ? { samples: fills.reduce((n, f) => n + f.samples, 0), top: low('top'), bottom: low('bottom'), ...(d0 !== undefined ? { detail0: d0 } : {}), ...(dmin ? { detail: dmin } : {}) } : null;
  const first = [...new Set(a.flatMap(x => x.first_frame || []))];   // only the pass that drew frame 0 has any
  const scale = {};   // per paper figure: the largest enlargement any page drew it at
  for (const x of a) for (const [id, v] of Object.entries(x.figure_scale || {})) if (!scale[id] || v.scale > scale[id].scale) scale[id] = v;
  const labels = Object.assign({}, ...a.map(x => x.figure_labels || {}));   // chips drawn on paper figures: how much of the figure each one covers
  const captions = a.map(x => x.captions).find(c => c && Object.keys(c).length) || {};   // the caption chunks of every sentence, as shown
  return { violations: [...worst.values()], smallest: small, scene_text: text, first_frame: first, figure_scale: scale, figure_labels: labels, captions, ...(fill ? { fill } : {}) };
}
if (!fs.existsSync(path.join(B, 'timing.json'))) { console.error(`missing ${B}/timing.json. Run: ./p2v tts ${job}`); process.exit(2); }
// Refuse stale inputs: narration/timing must be newer than script.json (tts.py rewrites both).
{
  const m = f => fs.statSync(f).mtimeMs;
  const script = path.join(jobsDir(ROOT), job, 'script.json'), timing = path.join(B, 'timing.json'), wav = path.join(B, 'narration.wav');
  const stale = m(timing) < m(script) || (fs.existsSync(wav) && Math.abs(m(wav) - m(timing)) > 120000);
  if (stale && !process.argv.includes('--allow-stale')) {
    console.error(`stale narration: build/timing.json (${new Date(m(timing)).toLocaleString()}) is older than script.json or does not match narration.wav.\nRun ./p2v tts ${job} first (or pass --allow-stale).`);
    process.exit(2);
  }
  console.log(`timing.json from ${new Date(m(timing)).toLocaleString()}`);
}

let finish;
const finished = new Promise(r => (finish = r));
let listening;
const ready = new Promise(r => (listening = r));
const srv = startServer(port, { onDone: (j, st) => { if (j === job) finish(st); }, onListen: listening });
// a variant render (P2V_VARIANT) tells the player which end card to draw; the player then keeps its text audit to itself
const url = `http://127.0.0.1:${await ready}/engine/index.html?job=${encodeURIComponent(job)}` + (variantSuffix() ? `&variant=${variantSuffix().slice(1)}` : '');

if (!preview && !exactFrames) fs.rmSync(path.join(B, 'frames'), { recursive: true, force: true });

if (manual) {
  console.log(`Open this URL in a browser tab and keep it open until it finishes:\n  ${url}&capture=1`);
  const st = await finished; console.log(JSON.stringify(st, null, 1)); srv.close(); process.exit(st.state === 'done' ? 0 : 1);
}

let chromium, browser;
const bail = (msg, code = 1) => { console.error(msg); if (browser) browser.close().catch(() => {}); srv.close(); process.exit(code); };
try { const pw = await import(pathToFileURL(toolsRequire(ROOT).resolve('playwright')).href); chromium = pw.chromium || pw.default.chromium; }
catch { console.error('Playwright not installed. Run ./p2v setup, or use --manual and open the URL in any browser.'); srv.close(); process.exit(2); }

// GPU first; if the page reports a software renderer or no WebGL, fall back to SwiftShader (the old default).
let launch;
try { launch = gpuLaunch(GPU_MODE, GPU_DEVICE); } catch (e) { bail(String(e.message || e), 2); }
const openPage = async () => {
  const ctx = await browser.newContext({ viewport: { width: 1280, height: 720 } });
  const page = await ctx.newPage();
  page.on('console', m => { if (m.type() === 'error') console.error('[page]', m.text()); });
  await page.goto(url);
  await page.waitForFunction(() => window.READY || window.ERR, null, { timeout: 120000 }).catch(() => bail('page did not load within 120 s'));
  const err = await page.evaluate(() => window.ERR || null);
  if (err) bail('page error:\n' + err);
  return page;
};
const start = async l => {
  // P2V_BROWSER_NO_SANDBOX=1: for a caller that is itself sandboxed (an agent harness that confines its shell). Chromium
  // cannot start its own sandbox inside another one; the outer sandbox is then what confines it.
  const extra = /^(1|true|yes)$/i.test(process.env.P2V_BROWSER_NO_SANDBOX || '') ? ['--no-sandbox', '--disable-setuid-sandbox'] : [];
  browser = await chromium.launch({ headless: true, args: [...l.args, ...extra], env: { ...process.env, ...l.env } });
  const page = await openPage();
  return [page, await page.evaluate(() => window.gpuInfo())];
};
let page, renderer;
try {
  [page, renderer] = await start(launch);
  if (launch.mode !== 'cpu' && isSoftware(renderer)) {
    const why = `GPU mode "${launch.mode}" gave ${renderer || 'no WebGL'}`;
    if (GPU_MODE !== 'auto' || GPU_DEVICE) bail(`${why}. Check the driver or pick another device (./p2v gpus), or use --gpu cpu.`, 2);
    console.log(`${why}; falling back to CPU (SwiftShader)`);
    await browser.close(); launch = CPU_LAUNCH; [page, renderer] = await start(launch);
  }
} catch (e) { bail(`could not start headless Chromium: ${String(e.message || e).split('\n')[0]}\nTry ./p2v setup again, or render with --manual in any browser.`, 2); }
console.log(`gpu: ${launch.mode}${launch.device ? ' ' + launch.device.node : ''}  (${renderer})`);

if (preview) try {
  // Landscape: one still per sentence, 2 x 4 per sheet. Portrait: the first frame and one still per caption chunk,
  // 4 x 2 per sheet, each sheet also written with the safe area drawn on it (preview_safe_NN.jpg).
  const T = PORTRAIT ? await page.evaluate(() => window.captionTimes())
    : await page.evaluate(() => window.TIMING.flatMap(s => s.sents.length ? s.sents.map(x => s.start + x.start + x.dur * 0.75) : [s.start + s.dur / 2]));
  fs.mkdirSync(B, { recursive: true });
  for (const f of fs.readdirSync(B)) if (/^preview_(safe_)?\d+\.jpg$/.test(f)) fs.rmSync(path.join(B, f));   // no stale sheets from a longer script
  const save = (name, data) => { const f = path.join(B, name); fs.writeFileSync(f, Buffer.from(data.split(',')[1], 'base64')); console.log('wrote', f); };
  for (let i = 0; i < T.length; i += 8) {
    const n = String(i / 8 + 1).padStart(2, '0'), ts = T.slice(i, i + 8);
    if (PORTRAIT) {
      save(`preview_${n}.jpg`, await page.evaluate(ts => window.sheet(ts, 4, 480), ts));
      save(`preview_safe_${n}.jpg`, await page.evaluate(ts => window.sheet(ts, 4, 480, { safe: true }), ts));
    } else save(`preview_${n}.jpg`, await page.evaluate(ts => window.sheet(ts, 2, 960), ts));
  }
  // On-screen text audit for check_claims.py (every 3rd frame, no encoding).
  const items = await page.evaluate(() => window.scanText(3));
  const audit = mergeAudit([await page.evaluate(() => window.textAudit())]);
  // Pops (a part of the picture that appears or changes in a single frame): every frame, at quarter size.
  const pops = await page.evaluate(() => window.scanPops());
  const cues = await page.evaluate(() => window.cues());   // beats drawn with cue(): none in a job without a motion plan, and then no key
  fs.writeFileSync(path.join(B, 'onscreen.json'), JSON.stringify({ mode: 'scan', at: new Date().toISOString(), items, ...audit, pops, ...(cues.length ? { cues } : {}) }, null, 1));
  console.log(`wrote ${path.join(B, 'onscreen.json')} (${items.length} strings, ${pops.length} pop(s))`);
  await browser.close(); srv.close(); process.exit(0);
} catch (e) { bail('preview failed: ' + String(e.message || e).split('\n')[0]); }   // e.g. a template refusing its input

if (exactFrames) {
  // Lossless stills straight from the canvas. Frame f-1 is drawn first, as in the parallel capture below, so the
  // canvas state (and every anti-aliased edge) matches the frame the full render produced.
  const total = await page.evaluate(() => window.NFRAMES);
  const bad = exactFrames.filter(f => f >= total);
  if (bad.length) bail(`frames ${bad.slice(0, 5).join(', ')} are past the end (the job has ${total} frames, 0-${total - 1})`, 2);
  fs.mkdirSync(FRAMES_OUT, { recursive: true });
  for (const f of exactFrames) {
    const data = await page.evaluate(([f, fps]) => { if (f > 0) window.renderAt((f - 1) / fps); window.renderAt(f / fps); return document.getElementById('out').toDataURL('image/png'); }, [f, FPS]);
    const file = path.join(FRAMES_OUT, `f${String(f).padStart(5, '0')}_${(f / FPS).toFixed(2)}s_exact.png`);
    fs.writeFileSync(file, Buffer.from(data.split(',')[1], 'base64'));
    console.log('wrote', file);
  }
  await browser.close(); srv.close(); process.exit(0);
}

// Parallel capture: N pages share one browser (and its GPU process); each pulls the next chunk of frames.
const total = await page.evaluate(() => window.NFRAMES);
const auto = launch.mode === 'cpu' ? Math.max(1, Math.floor(os.cpus().length / 3)) : Math.max(1, Math.min(6, Math.floor(os.cpus().length / 3)));
const workers = Math.max(1, Math.min(WORKERS_OPT === 'auto' ? auto : parseInt(WORKERS_OPT, 10) || 1, Math.ceil(total / 30)));
const pages = [page, ...await Promise.all(Array.from({ length: workers - 1 }, openPage))];
const CHUNK = 90;
let next = 0, done = 0;
const t0 = Date.now();
const tick = () => { const rate = done / ((Date.now() - t0) / 1000); process.stdout.write(`\rframes ${done}/${total}  ${rate.toFixed(1)} fps  eta ${((total - done) / Math.max(rate, 0.01) / 60).toFixed(1)} min   `); };
const timer = setInterval(tick, 3000);
console.log(`workers: ${workers}`);
try {
  await Promise.all(pages.map(async p => {
    while (next < total) {
      const a = next, b = Math.min(total, a + CHUNK); next = b;
      // Draw frame a-1 first (not saved) so the chunk starts from the same canvas state as a sequential render:
      // otherwise anti-aliased edges (e.g. the progress bar tip) can differ by one level at chunk starts.
      await p.evaluate(([a, b, q, fps]) => { if (a > 0) window.renderAt((a - 1) / fps); return window.capture(a, b, q); }, [a, b, Q, FPS]);
      done += b - a;
    }
  }));
} catch (e) { clearInterval(timer); bail('\ncapture failed: ' + String(e.message || e).split('\n')[0]); }
clearInterval(timer); tick();
const tCap = (Date.now() - t0) / 1000;
// Every string any page drew, for check_claims.py. Keep the earliest scene for a string seen in several.
const order = Object.fromEntries((await page.evaluate(() => window.TIMING.map(s => s.id))).map((id, i) => [id, i]));
const seen = new Map();   // text -> {scene, t, px}: where it first showed, and the size, so `p2v check` judges a rendered job as it does a preview
for (const p of pages) for (const it of await p.evaluate(() => window.onscreenText())) {
  const old = seen.get(it.text), px = Math.max(it.px || 0, old ? old.px : 0);
  const first = !old || order[it.scene] < order[old.scene] || (it.scene === old.scene && (it.t ?? 0) < (old.t ?? 0));
  seen.set(it.text, { scene: first ? it.scene : old.scene, t: first ? it.t : old.t, px });
}
const items = [...seen].map(([text, v]) => ({ text, scene: v.scene, t: v.t, px: v.px })).sort((x, y) => order[x.scene] - order[y.scene]);
const audit = mergeAudit(await Promise.all(pages.map(p => p.evaluate(() => window.textAudit()))));
// beats drawn with cue(): each page saw part of the video, so keep the earliest time of each
const cueMap = new Map();
for (const p of pages) for (const c of await p.evaluate(() => window.cues())) { const k = c.scene + '\n' + c.id, old = cueMap.get(k); if (!old || c.t < old.t) cueMap.set(k, c); }
const cues = [...cueMap.values()].sort((x, y) => order[x.scene] - order[y.scene] || x.t - y.t);
// the pops come from the last preview (render does not look for them); `p2v check` already says when that preview is older than the files
let pops; try { const o = JSON.parse(fs.readFileSync(path.join(B, 'onscreen.json'), 'utf8')); if (o.mode === 'scan' && Array.isArray(o.pops)) pops = o.pops; } catch {}
if (!variantSuffix()) fs.writeFileSync(path.join(B, 'onscreen.json'), JSON.stringify({ mode: 'render', at: new Date().toISOString(), items, ...audit, ...(pops ? { pops } : {}), ...(cues.length ? { cues } : {}) }, null, 1));   // a variant differs only in its end card: the first render's audit stands
await browser.close();
const t1 = Date.now();
let r;
try { r = mux(ROOT, job, resolveFfmpeg(ROOT), total, { publish: !process.argv.includes('--no-publish') }); }
catch (e) { srv.close(); console.error(`\n[error] ${job}: ${e.message}`); process.exit(1); }
const tMux = (Date.now() - t1) / 1000;
console.log(`\n[done] ${job} -> ${r.shortcut || r.output}\ncapture ${tCap.toFixed(1)} s (${(total / tCap).toFixed(1)} fps, ${workers} workers, ${launch.mode})  mux ${tMux.toFixed(1)} s`);
console.log(JSON.stringify({ state: 'done', video: r.shortcut, output: r.output, contact: r.contact, ...(r.contactSafe ? { contact_safe: r.contactSafe } : {}), frames: total, frames_deleted: r.framesDeleted }, null, 1));
srv.close();
process.exit(0);
