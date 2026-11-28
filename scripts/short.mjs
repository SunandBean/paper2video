#!/usr/bin/env node
// Vertical shorts (1080x1920, 30 fps, H.264 + AAC: one file for YouTube Shorts and Instagram Reels) from a job whose
// VERIFY.md ends in `overall: PASS`. A short is re-rendered for a phone, never cropped from the 16:9 video.
//   p2v short <job> --plan          check and show the 2-3 candidate angles of <job>/shorts/plan.json
//   p2v short <job> <slug> [opts]   build one angle -> <job>/shorts/<slug>/build/<job>_<slug>.mp4 and the videos folder
//                                   (script.json "short": { "rev": 2 } names both files ...-r2 and keeps the earlier MP4)
//   opts are passed to the renderer: --keep-frames, --workers N, --gpu MODE, --gpu-device D, --quality Q
// One short = one angle = jobs/<job>/shorts/<slug>/ (script.json, scenes.js, VERIFY.md, build/). At most 3 per job.
// The agent writes plan.json, script.json and scenes.js (SKILL.md, references/shorts.md) and a fresh-context verifier
// writes VERIFY.md; this command does the mechanical part and stops where one of them has to act:
//   exit 0  done            exit 1  a check failed          exit 2  usage, or the job may not have shorts
//   exit 4  needs writing (no plan.json yet, or the angle's files were just created from templates/short/)
//   exit 5  needs verification (build/VERIFY_brief.md says what the verifier reads and which line VERIFY.md must carry)
// Steps of a build: gate -> check (--strict) -> tts -> length 45-60 s -> preview -> check again (numbers on screen,
// text inside the safe area, frame filled) -> VERIFY.md is PASS for exactly these files -> render -> MP4 is 1080x1920, 30 fps,
// h264 + aac, 45-60 s -> check once more -> link into the videos folder. Re-running a slug rebuilds only that angle.
import fs from 'node:fs';
import path from 'node:path';
import crypto from 'node:crypto';
import { spawnSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import { isMain, jobsDir, resolveFfmpeg, parseRef, shortRef, SLUG_RE, mp4Path, mediaInfo, publish, shortRev } from './lib.mjs';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const USAGE = 'usage: p2v short <job> --plan\n       p2v short <job> <slug> [--no-reels] [--keep-frames] [--workers N] [--gpu MODE] [--gpu-device D] [--quality Q]';
export const MIN_SECONDS = 45, MAX_SECONDS = 60, MAX_SHORTS = 3;
const PY = process.env.P2V_PY || 'python3';
const py = (script, args, opt = {}) => spawnSync(PY, [path.join(ROOT, 'scripts', script), ...args], { stdio: 'inherit', ...opt }).status ?? 1;
const node = (script, args) => spawnSync(process.execPath, [path.join(ROOT, 'scripts', script), ...args], { stdio: 'inherit' }).status ?? 1;
const step = s => console.log(`\n== ${s}`);

// Verdict of a VERIFY.md: its last `overall:` line (earlier rounds may say FIX-AND-RERUN). null when there is none.
export function verifyOverall(file) {
  let text; try { text = fs.readFileSync(file, 'utf8'); } catch { return null; }
  const hits = [...text.matchAll(/^\s*overall:\s*([A-Za-z-]+)/gim)];
  return hits.length ? hits[hits.length - 1][1].toUpperCase() : null;
}
// The files a verifier judged: script.json and scenes*.js of the short, the job's claims.json and, when the short
// cites paper figures (short.figures), the figures.json entry and the image file of each cited figure (an entry
// another short uses is not an input of this one). VERIFY.md repeats this
// value on an `inputs:` line, so a change after verification sends the short back to the verifier.
export function inputsHash(jobDir, shortDir) {
  const h = crypto.createHash('sha256');
  const files = [path.join(shortDir, 'script.json'), ...fs.readdirSync(shortDir).filter(f => f.endsWith('.js')).sort().map(f => path.join(shortDir, f)), path.join(jobDir, 'claims.json')];
  // a short that reuses 3D scenes of the full video (reuse3D) imports the job's scenes: they are then part of what was judged
  const js = files.filter(f => f.endsWith('.js')).map(f => fs.readFileSync(f, 'utf8')).join('\n');
  if (/['"`]\/jobs\/[^'"`]*\/scenes[^'"`/]*\.js['"`]/.test(js.replace(/(^|\s)\/\/[^\n]*/g, '$1'))) for (const f of fs.readdirSync(jobDir).filter(f => /^scenes.*\.js$/.test(f)).sort()) files.push(path.join(jobDir, f));
  for (const f of files) { h.update(path.basename(f) + '\n'); h.update(fs.readFileSync(f)); }
  const cited = [...new Set(Object.values(readJson(path.join(shortDir, 'script.json'))?.short?.figures || {}).flat().map(String))].sort();
  if (cited.length) {
    const reg = path.join(jobDir, 'figures.json'), byId = Object.fromEntries((readJson(reg)?.figures || []).map(f => [f?.id, f]));
    h.update('figures.json\n');
    for (const id of cited) {
      const file = byId[id]?.file ? path.resolve(jobDir, String(byId[id].file)) : null;
      h.update(`figure ${id}\n${JSON.stringify(byId[id] ?? null)}\n`); if (file && fs.existsSync(file) && fs.statSync(file).isFile()) h.update(fs.readFileSync(file));
    }
  }
  return h.digest('hex').slice(0, 12);
}
export function verifiedInputs(file) {
  let text; try { text = fs.readFileSync(file, 'utf8'); } catch { return null; }
  const hits = [...text.matchAll(/^\s*inputs:\s*([0-9a-f]{12})\b/gim)];
  return hits.length ? hits[hits.length - 1][1] : null;
}
export const timingSeconds = timing => timing.reduce((a, s) => Math.max(a, s.start + s.dur), 0);
// Why an MP4 is not an upload-ready short, or [] when it is.
export function probeProblems(info) {
  const bad = [];
  if (info.width !== 1080 || info.height !== 1920) bad.push(`size is ${info.width}x${info.height}, not 1080x1920`);
  if (info.fps !== 30) bad.push(`frame rate is ${info.fps}, not 30`);
  if (info.vcodec !== 'h264') bad.push(`video codec is ${info.vcodec}, not h264`);
  if (info.acodec !== 'aac') bad.push(`audio codec is ${info.acodec}, not aac`);
  if (info.seconds === null || info.seconds < MIN_SECONDS || info.seconds > MAX_SECONDS) bad.push(`length is ${info.seconds === null ? 'unknown' : info.seconds.toFixed(2) + ' s'}, not ${MIN_SECONDS}-${MAX_SECONDS} s`);
  return bad;
}
const shortsOf = jobDir => { try { return fs.readdirSync(path.join(jobDir, 'shorts')).filter(d => SLUG_RE.test(d) && fs.existsSync(path.join(jobDir, 'shorts', d, 'script.json'))).sort(); } catch { return []; } };
function readJson(f) { try { return JSON.parse(fs.readFileSync(f, 'utf8')); } catch { return null; } }

function gate(job) {
  const J = path.join(jobsDir(ROOT), job);
  if (!fs.existsSync(J)) { console.error(`p2v short: no job '${job}' in ${jobsDir(ROOT)}`); process.exit(2); }
  const v = verifyOverall(path.join(J, 'VERIFY.md'));
  if (v !== 'PASS') { console.error(`p2v short: ${job}/VERIFY.md does not end in "overall: PASS" (found: ${v || 'no VERIFY.md or no overall line'}). Shorts are only made from verified jobs.`); process.exit(2); }
  if (!fs.existsSync(path.join(J, 'claims.json'))) { console.error(`p2v short: ${job} has no claims.json`); process.exit(2); }
  return J;
}

function plan(job) {
  const J = gate(job), file = path.join(J, 'shorts', 'plan.json');
  if (!fs.existsSync(file)) {
    py('check_short.py', ['--brief', job]);
    console.log(`\nNo plan yet. Write ${file} (2-3 angles, schema above), then run: p2v short ${job} --plan`);
    return 4;
  }
  return py('check_short.py', ['--plan', job]) === 0 ? 0 : 1;
}

// First run of an angle: script.json and scenes.js from templates/short/, filled with what the plan and the job already say.
function scaffold(job, J, slug, angle, planDoc) {
  const S = path.join(J, 'shorts', slug), T = path.join(ROOT, 'templates', 'short');
  const parent = readJson(path.join(J, 'script.json')) || {}, script = readJson(path.join(T, 'script.json'));
  Object.assign(script, { arxiv: parent.arxiv ?? '', title: parent.title ?? '', lang: parent.lang ?? 'en', tts: parent.tts ?? {} });
  // the plan's hook opens the short, its payoff sentence and payoff claims go where the template has the number
  const [scene, k] = String(script.short.payoff).split('.'), payoff = script.scenes.find(s => s.id === scene);
  script.short.payoff_claims = angle.payoff_claims || [];
  script.short.accent = planDoc.accent || '';   // the paper's colour, chosen once in the plan
  script.short.claims[script.short.payoff] = angle.payoff_claims || [];
  if ((angle.figures || []).length) script.short.figures['hook.0'] = angle.figures;
  script.scenes[0].s[0] = [angle.hook || '', angle.hook || ''];
  if (payoff && angle.payoff) payoff.s[Number(k)] = [angle.payoff, angle.payoff];
  fs.mkdirSync(S, { recursive: true });
  fs.writeFileSync(path.join(S, 'script.json'), JSON.stringify(script, null, 1) + '\n');
  if (!fs.existsSync(path.join(S, 'scenes.js'))) fs.copyFileSync(path.join(T, 'scenes.js'), path.join(S, 'scenes.js'));
  console.log(`created ${S}/script.json and scenes.js from templates/short/.\nWrite the script (6-9 sentences, 45-60 s, claims of this angle: ${(angle.claims || []).join(', ')}) and the scenes\n(the first two seconds: ${angle.visual || 'a paper figure with real results, or an original animation'}; everything full bleed), then run: p2v short ${job} ${slug}`);
  return 4;
}

function build(job, slug, pass) {
  const J = gate(job), ref = shortRef(job, slug), S = path.join(J, 'shorts', slug), B = path.join(S, 'build');
  const planDoc = readJson(path.join(J, 'shorts', 'plan.json'));
  if (!planDoc) { console.error(`p2v short: no ${job}/shorts/plan.json. Run: p2v short ${job} --plan`); return 2; }
  const angle = (planDoc.angles || []).find(a => a.slug === slug);
  if (!angle) { console.error(`p2v short: '${slug}' is not an angle of ${job}/shorts/plan.json (angles: ${(planDoc.angles || []).map(a => a.slug).join(', ') || 'none'})`); return 2; }
  const others = shortsOf(J).filter(d => d !== slug);
  if (others.length >= MAX_SHORTS) { console.error(`p2v short: ${job} already has ${others.length} shorts (${others.join(', ')}); the limit is ${MAX_SHORTS} per paper`); return 2; }
  if (!fs.existsSync(path.join(S, 'script.json'))) return scaffold(job, J, slug, angle, planDoc);

  step(`1/9 check ${ref}`);
  // What the last preview measured (text positions, fill, on-screen numbers) says nothing about the files as they are
  // now: a figure, an image or a scene may have changed since. Step 1 checks the files; step 4 measures again.
  fs.rmSync(path.join(B, 'onscreen.json'), { force: true });
  if (py('check_short.py', [ref, '--strict'])) return 1;

  step('2/9 narration');
  const timingFile = path.join(B, 'timing.json'), wav = path.join(B, 'narration.wav'), m = f => fs.statSync(f).mtimeMs;
  if (fs.existsSync(timingFile) && fs.existsSync(wav) && m(timingFile) >= m(path.join(S, 'script.json'))) console.log('timing.json is newer than script.json: kept');
  else if (py('tts.py', [ref])) return 1;

  step('3/9 length');
  const sec = timingSeconds(readJson(timingFile) || []);
  if (sec < MIN_SECONDS || sec > MAX_SECONDS) {
    console.error(`${ref} is ${sec.toFixed(1)} s; a short is ${MIN_SECONDS}-${MAX_SECONDS} s. ${sec < MIN_SECONDS ? 'Add' : 'Cut'} about ${Math.ceil(Math.abs(sec - (sec < MIN_SECONDS ? MIN_SECONDS + 3 : MAX_SECONDS - 3)) * 2.9)} words of narration (keep to claims of the job), then run this again.`);
    return 1;
  }
  console.log(`${sec.toFixed(1)} s`);

  step('4/9 preview');
  const gpu = []; for (const f of ['--gpu', '--gpu-device']) { const i = pass.indexOf(f); if (i >= 0 && pass[i + 1]) gpu.push(f, pass[i + 1]); }
  if (node('render.mjs', [ref, '--preview', ...gpu])) return 1;

  step('5/9 check again (numbers on screen, text inside the safe area, frame filled)');
  if (py('check_short.py', [ref, '--strict'])) return 1;

  step('6/9 verification');
  const digest = inputsHash(J, S), verdict = verifyOverall(path.join(S, 'VERIFY.md')), seen = verifiedInputs(path.join(S, 'VERIFY.md'));
  if (verdict !== 'PASS' || seen !== digest) {
    py('check_short.py', ['--verify-brief', ref, digest], { stdio: ['ignore', 'ignore', 'inherit'] });
    const why = verdict === null ? 'there is no VERIFY.md yet' : verdict !== 'PASS' ? `VERIFY.md says overall: ${verdict}` : `VERIFY.md covers inputs ${seen || '(no inputs line)'} but the files are now ${digest}`;
    console.log(`not rendered: ${why}.\nA fresh-context verifier (not the writer) follows ${B}/VERIFY_brief.md and writes ${S}/VERIFY.md with the lines\n  inputs: ${digest}\n  overall: PASS\nLook at ${B}/preview_*.jpg and preview_safe_*.jpg (text inside the yellow box, the frame filled outside it). Then run: p2v short ${job} ${slug}`);
    return 5;
  }
  console.log(`VERIFY.md: overall PASS for inputs ${digest}`);

  step('7/9 render');
  if (node('render.mjs', [ref, '--no-publish', ...pass])) return 1;

  step('8/9 the MP4');
  const mp4 = mp4Path(jobsDir(ROOT), ref), info = mediaInfo(mp4, resolveFfmpeg(ROOT));
  info.lines.forEach(l => console.log(l));
  const bad = probeProblems(info);
  if (bad.length) { console.error(`not published: ${bad.join('; ')}`); return 1; }

  step('9/9 final check (every frame\'s text)');
  if (py('check_short.py', [ref, '--strict'])) { console.error('not published: the final check failed'); return 1; }

  const video = publish(ROOT, ref, mp4);
  console.log(`\n[done] ${ref} -> ${video}`);
  // The same short for Instagram Reels: only the end card differs (no link to tap there, so it names the channel).
  // A second render into its own files; the checks above stand, because nothing else changes.
  let reels = null;
  if (!pass.includes('--no-reels')) {
    step('+ the Reels render (the end card names the channel instead of pointing to a link)');
    const env = { ...process.env, P2V_VARIANT: 'reels' };
    const r = spawnSync(process.execPath, [path.join(ROOT, 'scripts', 'render.mjs'), ref, '--no-publish', ...pass.filter(a => a !== '--no-reels')], { stdio: 'inherit', env });
    if (r.status === 0) { process.env.P2V_VARIANT = 'reels'; const out = mp4Path(jobsDir(ROOT), ref); reels = fs.existsSync(out) ? publish(ROOT, ref, out) : null; delete process.env.P2V_VARIANT; }
    if (!reels) console.error('the Reels render failed; the YouTube render above is complete');
    else console.log(`[done] ${ref} (reels) -> ${reels}`);
  }
  // third-party content of the paper figures that nobody has cleared yet: the user's call before anything is published
  const cited = new Set(Object.values((readJson(path.join(S, 'script.json'))?.short?.figures) || {}).flat());
  const open = [...new Set(((readJson(path.join(J, 'figures.json')) || {}).figures || []).filter(f => cited.has(f.id) && f.third_party?.status === 'open').map(f => f.third_party.open))];
  if (open.length) console.log(`\nBefore this short is published, the user decides on third-party content in its paper figures:\n${open.map(o => '  - ' + o).join('\n')}`);
  py('check_short.py', ['--credits', ref], { stdio: ['ignore', 'ignore', 'inherit'] });   // build/CREDITS.md: what a description has to credit
  // build/cover.jpg: the still to upload as the cover, at "short": { "cover": seconds } (default 0, the frame a feed shows anyway)
  const at = Number(readJson(path.join(S, 'script.json'))?.short?.cover) || 0, cover = path.join(B, 'cover.jpg');
  const shot = spawnSync(resolveFfmpeg(ROOT), ['-y', '-loglevel', 'error', '-ss', String(at), '-i', mp4, '-frames:v', '1', '-q:v', '2', cover]);
  if (shot.status !== 0 || !fs.existsSync(cover)) console.error(`no cover frame written (${String(shot.stderr || '').trim().slice(0, 200)})`);
  console.log(JSON.stringify({ state: 'done', video, video_reels: reels, output: mp4, rev: shortRev(S) || 1, seconds: info.seconds, size: `${info.width}x${info.height}`, fps: info.fps, video_codec: info.vcodec, audio_codec: info.acodec,
    contact: path.join(B, 'contact.jpg'), contact_safe: path.join(B, 'contact_safe.jpg'), cover: fs.existsSync(cover) ? cover : null, cover_at: at, credits: path.join(B, 'CREDITS.md'), verify: path.join(S, 'VERIFY.md') }, null, 1));
  return 0;
}

function main(argv) {
  const job = argv[0], rest = argv.slice(1);
  const r = parseRef(job);
  if (!job || job.startsWith('-') || !r || r.slug) { console.error(USAGE); return 2; }
  if (rest[0] === '--plan' && rest.length === 1) return plan(job);
  if (!rest.length || rest[0].startsWith('-') || !SLUG_RE.test(rest[0])) { console.error(rest[0] && !rest[0].startsWith('-') ? `p2v short: '${rest[0]}' is not a slug (lowercase letters, digits and dashes)\n${USAGE}` : USAGE); return 2; }
  return build(job, rest[0], rest.slice(1));
}

if (isMain(import.meta.url)) process.exit(main(process.argv.slice(2)));
